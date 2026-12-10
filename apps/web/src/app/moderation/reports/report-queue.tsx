"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { SiteHeader } from "../../components/site-header";
import { useFirebaseAuth } from "../../providers/firebase-auth";

type ModerationReport = {
  id: string;
  targetType: "QUIZ" | "COMMENT" | "USER";
  targetId: string;
  reason: "ABUSE" | "SPAM" | "PRIVACY" | "MISLEADING" | "OTHER";
  details: string | null;
  status: string;
  targetBody: string | null;
};

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

async function responseError(response: Response, fallback: string): Promise<Error> {
  if (response.status === 403) return new Error("Moderator access is required.");
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return new Error(body.detail);
  } catch {
    return new Error(fallback);
  }
  return new Error(fallback);
}

export function ReportReviewQueue() {
  const { user, loading } = useFirebaseAuth();
  const [reports, setReports] = useState<ModerationReport[] | null>(null);
  const [removalReasons, setRemovalReasons] = useState<Record<string, string>>({});
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.uid ?? null;

  const loadReports = useCallback(async (signal?: AbortSignal) => {
    if (!user) return;
    if (!API_BASE_URL) throw new Error("The moderation service is not configured.");
    const uid = user.uid;
    const headers = { Authorization: `Bearer ${await user.getIdToken()}` };
    const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, {
      method: "POST",
      headers,
      signal,
    });
    if (!bootstrap.ok) throw await responseError(bootstrap, "Could not load your account.");
    const response = await fetch(`${API_BASE_URL}/admin/reports?limit=50`, {
      headers,
      cache: "no-store",
      signal,
    });
    if (!response.ok) throw await responseError(response, "Could not load reports.");
    const items = (await response.json()) as ModerationReport[];
    if (!signal?.aborted && currentUser.current === uid) setReports(items);
  }, [user]);

  useEffect(() => {
    const controller = new AbortController();
    setReports(null);
    setError("");
    if (!user) return () => controller.abort();
    async function load() {
      try {
        await loadReports(controller.signal);
      } catch (caught) {
        if (!controller.signal.aborted) {
          setError(caught instanceof Error ? caught.message : "Could not load reports.");
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [loadReports, retry, user]);

  useEffect(() => {
    setRemovalReasons({});
  }, [user?.uid]);

  async function resolve(report: ModerationReport, removeComment: boolean) {
    if (!user || !API_BASE_URL || busy) return;
    const removalReason = removalReasons[report.id]?.trim() ?? "";
    if (removeComment && (!removalReason || report.targetType !== "COMMENT")) return;

    const uid = user.uid;
    let commentRemoved = false;
    setBusy(report.id);
    setError("");
    try {
      if (removeComment) {
        const removal = await fetch(
          `${API_BASE_URL}/admin/comments/${encodeURIComponent(report.targetId)}/remove`,
          {
            method: "POST",
            headers: {
              Authorization: `Bearer ${await user.getIdToken()}`,
              "Content-Type": "application/json",
            },
            body: JSON.stringify({ reason: removalReason }),
          },
        );
        if (!removal.ok) {
          throw await responseError(removal, "Could not remove the reported comment.");
        }
        commentRemoved = true;
      }

      const response = await fetch(
        `${API_BASE_URL}/admin/reports/${encodeURIComponent(report.id)}/resolve`,
        {
          method: "POST",
          headers: { Authorization: `Bearer ${await user.getIdToken()}` },
        },
      );
      if (!response.ok) {
        const resolutionError = await responseError(response, "Could not resolve the report.");
        if (commentRemoved) {
          throw new Error(
            `Comment removed, but the report's resolution could not be confirmed: ${resolutionError.message}`,
          );
        }
        throw resolutionError;
      }
      if (currentUser.current !== uid) return;
      setReports((previous) => previous?.filter((item) => item.id !== report.id) ?? null);
      setRemovalReasons((previous) => {
        const next = { ...previous };
        delete next[report.id];
        return next;
      });
    } catch (caught) {
      if (currentUser.current === uid) {
        setError(caught instanceof Error ? caught.message : "Could not save the report decision.");
      }
    } finally {
      setBusy(null);
    }
  }

  return (
    <main className="page-shell">
      <SiteHeader />
      <section className="exam-page creator-review-queue" aria-labelledby="report-queue-title">
        <p className="eyebrow">SAFETY REVIEW</p>
        <h1 id="report-queue-title">Reported content</h1>
        <p>
          Review saved report details and comment snapshots. Only moderators can load or act on
          this queue; up to 50 open reports are shown oldest first.
        </p>
        <p><Link className="text-link" href="/moderation/creator-submissions">Review creator submissions</Link></p>
        <p><Link className="text-link" href="/moderation/exam-cycles">Review exam cycles</Link></p>
        {loading ? <p role="status">Loading account...</p> : !user ? (
          <p><Link className="exam-signin" href="/signin">Sign in to review reports</Link></p>
        ) : (
          <>
            {error ? <p className="feed-message" role="alert">{error}</p> : null}
            {!reports && !error ? <p role="status">Loading reports...</p> : null}
            {reports ? (
              <button
                className="creator-secondary-button"
                type="button"
                disabled={Boolean(busy)}
                onClick={() => setRetry((value) => value + 1)}
              >
                Refresh queue
              </button>
            ) : null}
            {reports?.length === 0 ? <p>No reports are waiting for review.</p> : null}
            <div className="creator-review-list">
              {reports?.map((report) => (
                <article className="creator-review-card report-review-card" key={report.id}>
                  <div className="creator-draft-heading">
                    <span className="preview-label">{report.targetType} REPORT</span>
                    <span>{report.reason}</span>
                  </div>
                  <p><strong>Target ID:</strong> <code>{report.targetId}</code></p>
                  {report.targetBody ? (
                    <blockquote className="report-target-snapshot">
                      <strong>Reported comment snapshot</strong>
                      <br />
                      {report.targetBody}
                    </blockquote>
                  ) : (
                    <p className="creator-preview-note">No content snapshot was stored for this target.</p>
                  )}
                  {report.details ? <p><strong>Reporter details:</strong> {report.details}</p> : null}
                  {report.targetType === "COMMENT" ? (
                    <label htmlFor={`removal-reason-${report.id}`}>
                      Removal reason (required to remove this comment)
                      <textarea
                        id={`removal-reason-${report.id}`}
                        maxLength={240}
                        value={removalReasons[report.id] ?? ""}
                        onChange={(event) => setRemovalReasons((previous) => ({
                          ...previous,
                          [report.id]: event.target.value,
                        }))}
                      />
                    </label>
                  ) : null}
                  <div className="creator-form-actions">
                    {report.targetType === "COMMENT" ? (
                      <button
                        type="button"
                        disabled={Boolean(busy) || !removalReasons[report.id]?.trim()}
                        onClick={() => void resolve(report, true)}
                      >
                        {busy === report.id ? "Saving..." : "Remove comment and resolve"}
                      </button>
                    ) : null}
                    <button
                      className="creator-secondary-button"
                      type="button"
                      disabled={Boolean(busy)}
                      onClick={() => void resolve(report, false)}
                    >
                      {busy === report.id ? "Saving..." : "Mark reviewed"}
                    </button>
                  </div>
                </article>
              ))}
            </div>
            {error ? (
              <button
                className="creator-secondary-button"
                type="button"
                onClick={() => setRetry((value) => value + 1)}
              >
                Retry loading
              </button>
            ) : null}
          </>
        )}
      </section>
    </main>
  );
}
