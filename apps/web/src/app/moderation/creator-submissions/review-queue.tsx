"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { SiteHeader } from "../../components/site-header";
import { useFirebaseAuth } from "../../providers/firebase-auth";

type ReviewSubmission = {
  quizId: string;
  versionId: string;
  status: string;
  stem: string;
  options: Array<{ id: string; text: string }>;
  correctOptionId: string | null;
  explanation: string | null;
  language: string;
  difficulty: string | null;
  sourceTitle: string | null;
  sourceUrl: string | null;
  rightsStatement: string | null;
  submittedAt: string | null;
  reviewedAt: string | null;
  reviewNotes: string | null;
  creatorId: string;
  creatorLabel: string;
};

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

async function responseError(response: Response, fallback: string): Promise<Error> {
  if (response.status === 403) return new Error("Moderator access is required.");
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return new Error(body.detail);
    if (Array.isArray(body.detail)) {
      const messages = body.detail.flatMap((item: unknown) => {
        if (typeof item === "object" && item !== null && "msg" in item
          && typeof item.msg === "string") return [item.msg];
        return [];
      });
      if (messages.length) return new Error(messages.join(" "));
    }
  } catch {
    return new Error(fallback);
  }
  return new Error(fallback);
}

export function CreatorReviewQueue() {
  const { user, loading } = useFirebaseAuth();
  const [submissions, setSubmissions] = useState<ReviewSubmission[] | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [reviewNotes, setReviewNotes] = useState<Record<string, string>>({});
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.uid ?? null;

  const loadSubmissions = useCallback(async (signal?: AbortSignal) => {
    if (!user || !API_BASE_URL) return;
    const uid = user.uid;
    const headers = { Authorization: `Bearer ${await user.getIdToken()}` };
    const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, {
      method: "POST",
      headers,
      signal,
    });
    if (!bootstrap.ok) throw await responseError(bootstrap, "Could not load your account.");
    const response = await fetch(`${API_BASE_URL}/admin/creator-submissions`, {
      headers,
      cache: "no-store",
      signal,
    });
    if (!response.ok) throw await responseError(response, "Could not load submissions.");
    const items = (await response.json()) as ReviewSubmission[];
    if (!signal?.aborted && currentUser.current === uid) setSubmissions(items);
  }, [user]);

  useEffect(() => {
    const controller = new AbortController();
    setSubmissions(null);
    setError("");
    if (!user) return () => controller.abort();
    async function load() {
      try {
        if (!API_BASE_URL) throw new Error("The review service is not configured.");
        await loadSubmissions(controller.signal);
      } catch (caught) {
        if (!controller.signal.aborted) {
          setError(caught instanceof Error ? caught.message : "Could not load submissions.");
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [loadSubmissions, retry, user]);

  async function review(submission: ReviewSubmission, action: "approve" | "reject") {
    if (!user || !API_BASE_URL || busy) return;
    const note = reviewNotes[submission.versionId]?.trim() ?? "";
    if (action === "reject" && note.length < 5) {
      setError("Add a rejection reason of at least five characters.");
      return;
    }
    const uid = user.uid;
    setBusy(submission.versionId);
    setError("");
    try {
      const response = await fetch(
        `${API_BASE_URL}/admin/creator-submissions/${submission.versionId}/${action}`,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${await user.getIdToken()}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ reviewNote: note || null }),
        },
      );
      if (!response.ok) throw await responseError(response, "Could not save the review decision.");
      if (currentUser.current !== uid) return;
      setReviewNotes((previous) => {
        const next = { ...previous };
        delete next[submission.versionId];
        return next;
      });
      try {
        await loadSubmissions();
      } catch (caught) {
        setError(caught instanceof Error
          ? `Decision saved, but the queue could not refresh: ${caught.message}`
          : "Decision saved, but the queue could not refresh.");
      }
    } catch (caught) {
      if (currentUser.current === uid) {
        setError(caught instanceof Error ? caught.message : "Could not save the review decision.");
      }
    } finally {
      setBusy(null);
    }
  }

  return (
    <main className="page-shell">
      <SiteHeader />
      <section className="exam-page creator-review-queue" aria-labelledby="review-queue-title">
        <p className="eyebrow">EDITORIAL REVIEW</p>
        <h1 id="review-queue-title">Creator submissions</h1>
        <p>Approval publishes a quiz immediately. Check its answer, explanation, source, and rights statement.</p>
        <p><Link className="text-link" href="/moderation/reports">Review reported content</Link></p>
        {loading ? <p role="status">Loading account...</p> : !user ? (
          <p><Link className="exam-signin" href="/signin">Sign in to review submissions</Link></p>
        ) : (
          <>
            {error ? <p className="feed-message" role="alert">{error}</p> : null}
            {!submissions && !error ? <p role="status">Loading submissions...</p> : null}
            {submissions?.length === 0 ? <p>No submissions are waiting for review.</p> : null}
            <div className="creator-review-list">
              {submissions?.map((submission) => (
                <article className="creator-review-card" key={submission.versionId}>
                  <div className="creator-draft-heading">
                    <span className="preview-label">SUBMITTED</span>
                    <span>{submission.creatorLabel}</span>
                  </div>
                  <h2>{submission.stem}</h2>
                  <ol className="creator-review-options">
                    {submission.options.map((option) => (
                      <li key={option.id}>
                        {option.text}
                        {option.id === submission.correctOptionId ? " (answer)" : ""}
                      </li>
                    ))}
                  </ol>
                  <p><strong>Explanation:</strong> {submission.explanation}</p>
                  <p><strong>Rights statement:</strong> {submission.rightsStatement || "Not provided"}</p>
                  {submission.sourceTitle && submission.sourceUrl ? (
                    <p>
                      <strong>Source:</strong> {submission.sourceTitle}{" "}
                      <a href={submission.sourceUrl} rel="noreferrer" target="_blank">
                        Open HTTPS source
                      </a>
                    </p>
                  ) : <p>No external source supplied.</p>}
                  <label htmlFor={`review-note-${submission.versionId}`}>
                    Review note (required when rejecting)
                  </label>
                  <textarea
                    id={`review-note-${submission.versionId}`}
                    maxLength={1000}
                    value={reviewNotes[submission.versionId] ?? ""}
                    onChange={(event) => setReviewNotes((previous) => ({
                      ...previous,
                      [submission.versionId]: event.target.value,
                    }))}
                  />
                  <div className="creator-form-actions">
                    <button type="button" disabled={Boolean(busy)}
                      onClick={() => void review(submission, "approve")}>
                      {busy === submission.versionId ? "Saving..." : "Approve and publish"}
                    </button>
                    <button className="creator-secondary-button" type="button"
                      disabled={Boolean(busy) || (reviewNotes[submission.versionId]?.trim().length ?? 0) < 5}
                      onClick={() => void review(submission, "reject")}>
                      Reject with note
                    </button>
                  </div>
                </article>
              ))}
            </div>
            {error ? <button className="creator-secondary-button" type="button"
              onClick={() => setRetry((value) => value + 1)}>
              Retry loading
            </button> : null}
          </>
        )}
      </section>
    </main>
  );
}
