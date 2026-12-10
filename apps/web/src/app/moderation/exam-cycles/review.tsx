"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { SiteHeader } from "../../components/site-header";
import { useFirebaseAuth } from "../../providers/firebase-auth";

type CycleStatus =
  | "PLANNED"
  | "ANNOUNCED"
  | "APPLICATION_OPEN"
  | "APPLICATION_CLOSED"
  | "PREPARATION"
  | "EXAM_NEAR"
  | "POSTPONED"
  | "CANCELLED"
  | "EXAM_HELD"
  | "ANSWER_KEY"
  | "RESULT"
  | "ARCHIVED";

type ReviewCycle = {
  id: string;
  trackSlug: string;
  trackTitle: string;
  title: string;
  status: CycleStatus;
  timezone: string;
  datePrecision: "UNKNOWN" | "DAY";
  dateCertainty: "UNKNOWN" | "TENTATIVE" | "CONFIRMED";
  examStart: string | null;
  examEnd: string | null;
  sourceUrl: string;
  sourcePublishedOn: string | null;
  sourceRetrievedAt: string | null;
  sourceSha256: string | null;
  verifiedAt: string;
  reviewedBy: string;
  reviewedAt: string;
};

type ReviewHistoryEntry = {
  id: string;
  status: string;
  examStart: string | null;
  examEnd: string | null;
  sourceUrl: string;
  sourcePublishedOn: string | null;
  sourceRetrievedAt: string;
  sourceSha256: string | null;
  verifiedAt: string;
  reviewedAt: string;
  reviewedBy: string;
  correctionReason: string | null;
};

type CycleForm = {
  status: CycleStatus;
  datePrecision: "UNKNOWN" | "DAY";
  dateCertainty: "UNKNOWN" | "TENTATIVE" | "CONFIRMED";
  examStart: string;
  examEnd: string;
  sourceUrl: string;
  sourcePublishedOn: string;
  sourceRetrievedAt: string;
  sourceSha256: string;
  correctionReason: string;
};

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;
const CYCLE_STATUSES: CycleStatus[] = [
  "PLANNED",
  "ANNOUNCED",
  "APPLICATION_OPEN",
  "APPLICATION_CLOSED",
  "PREPARATION",
  "EXAM_NEAR",
  "POSTPONED",
  "CANCELLED",
  "EXAM_HELD",
  "ANSWER_KEY",
  "RESULT",
  "ARCHIVED",
];

function localDateTime(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
    .toISOString()
    .slice(0, 16);
}

function cycleForm(cycle: ReviewCycle): CycleForm {
  return {
    status: cycle.status,
    datePrecision: cycle.datePrecision,
    dateCertainty: cycle.dateCertainty,
    examStart: cycle.examStart ?? "",
    examEnd: cycle.examEnd ?? "",
    sourceUrl: cycle.sourceUrl,
    sourcePublishedOn: cycle.sourcePublishedOn ?? "",
    sourceRetrievedAt: localDateTime(cycle.sourceRetrievedAt ?? cycle.verifiedAt),
    sourceSha256: cycle.sourceSha256 ?? "",
    correctionReason: "",
  };
}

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

export function ExamCycleReview() {
  const { user, loading } = useFirebaseAuth();
  const [cycles, setCycles] = useState<ReviewCycle[] | null>(null);
  const [selectedId, setSelectedId] = useState("");
  const [form, setForm] = useState<CycleForm | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState(false);
  const [reviewHistory, setReviewHistory] = useState<ReviewHistoryEntry[] | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [historyError, setHistoryError] = useState("");
  const currentUser = useRef<string | null>(null);
  const selectedIdRef = useRef("");
  currentUser.current = user?.uid ?? null;
  selectedIdRef.current = selectedId;
  const selectedCycle = cycles?.find((cycle) => cycle.id === selectedId) ?? null;

  const loadCycles = useCallback(async (signal?: AbortSignal) => {
    if (!user) return;
    if (!API_BASE_URL) throw new Error("The exam review service is not configured.");
    const uid = user.uid;
    const headers = { Authorization: `Bearer ${await user.getIdToken()}` };
    const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, {
      method: "POST",
      headers,
      signal,
    });
    if (!bootstrap.ok) throw await responseError(bootstrap, "Could not load your account.");
    const response = await fetch(`${API_BASE_URL}/admin/exam-cycles`, {
      headers,
      cache: "no-store",
      signal,
    });
    if (!response.ok) throw await responseError(response, "Could not load exam cycles.");
    const items = (await response.json()) as ReviewCycle[];
    if (signal?.aborted || currentUser.current !== uid) return;
    const selected = items.find((cycle) => cycle.id === selectedIdRef.current) ?? items[0] ?? null;
    setCycles(items);
    setSelectedId(selected?.id ?? "");
    setForm(selected ? cycleForm(selected) : null);
  }, [user]);

  useEffect(() => {
    const controller = new AbortController();
    setCycles(null);
    setForm(null);
    setError("");
    setSuccess("");
    setReviewHistory(null);
    setHistoryOpen(false);
    setHistoryError("");
    if (!user) return () => controller.abort();
    async function load() {
      try {
        await loadCycles(controller.signal);
      } catch (caught) {
        if (!controller.signal.aborted) {
          setError(caught instanceof Error ? caught.message : "Could not load exam cycles.");
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [loadCycles, retry, user]);

  function changeField<K extends keyof CycleForm>(field: K, value: CycleForm[K]) {
    setForm((previous) => previous ? { ...previous, [field]: value } : previous);
    setError("");
    setSuccess("");
  }

  async function toggleReviewHistory() {
    if (historyOpen && !historyError) {
      setHistoryOpen(false);
      return;
    }
    setHistoryOpen(true);
    if (!user || !API_BASE_URL || !selectedCycle || reviewHistory || historyLoading) return;
    const uid = user.uid;
    setHistoryLoading(true);
    setHistoryError("");
    try {
      const response = await fetch(
        `${API_BASE_URL}/admin/exam-cycles/${selectedCycle.id}/history`,
        {
          headers: { Authorization: `Bearer ${await user.getIdToken()}` },
          cache: "no-store",
        },
      );
      if (!response.ok) throw await responseError(response, "Could not load review history.");
      const history = (await response.json()) as ReviewHistoryEntry[];
      if (currentUser.current === uid) setReviewHistory(history);
    } catch (caught) {
      if (currentUser.current === uid) {
        setHistoryError(caught instanceof Error ? caught.message : "Could not load review history.");
      }
    } finally {
      setHistoryLoading(false);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!user || !API_BASE_URL || !form || !selectedCycle || busy) return;
    const retrievedAt = new Date(form.sourceRetrievedAt);
    if (Number.isNaN(retrievedAt.getTime())) {
      setError("Enter when the official notice was retrieved.");
      return;
    }

    const uid = user.uid;
    setBusy(true);
    setError("");
    setSuccess("");
    try {
      const response = await fetch(
        `${API_BASE_URL}/admin/exam-cycles/${selectedCycle.id}/notice`,
        {
          method: "PUT",
          headers: {
            Authorization: `Bearer ${await user.getIdToken()}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            status: form.status,
            datePrecision: form.datePrecision,
            dateCertainty: form.dateCertainty,
            examStart: form.examStart || null,
            examEnd: form.examEnd || null,
            sourceUrl: form.sourceUrl,
            sourcePublishedOn: form.sourcePublishedOn || null,
            sourceRetrievedAt: retrievedAt.toISOString(),
            sourceSha256: form.sourceSha256,
            correctionReason: form.correctionReason || null,
          }),
        },
      );
      if (!response.ok) {
        throw await responseError(response, "Could not record this exam-cycle update.");
      }
      const updated = (await response.json()) as ReviewCycle;
      if (currentUser.current !== uid) return;
      setCycles((previous) => previous?.map((cycle) =>
        cycle.id === updated.id ? updated : cycle
      ) ?? [updated]);
      setForm(cycleForm(updated));
      setReviewHistory(null);
      setHistoryOpen(false);
      setSuccess("Verified notice recorded. The prior notice and status remain in history.");
    } catch (caught) {
      if (currentUser.current === uid) {
        setError(caught instanceof Error ? caught.message : "Could not record this update.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page-shell">
      <SiteHeader />
      <section className="exam-page creator-review-queue" aria-labelledby="cycle-review-title">
        <p className="eyebrow">EXAM NOTICE REVIEW</p>
        <h1 id="cycle-review-title">Exam-cycle updates</h1>
        <p>
          Manually verify the official notice before recording changes. No source is fetched or
          published automatically; changed dates or status require a correction reason.
        </p>
        <p>
          <Link className="text-link" href="/moderation/reports">Reported content</Link>
          {" · "}
          <Link className="text-link" href="/moderation/creator-submissions">
            Creator submissions
          </Link>
        </p>
        {loading ? <p role="status">Loading account...</p> : !user ? (
          <p><Link className="exam-signin" href="/signin">Sign in to review exam cycles</Link></p>
        ) : (
          <>
            {error ? <p className="feed-message" role="alert">{error}</p> : null}
            {success ? <p className="feed-message" role="status">{success}</p> : null}
            {!cycles && !error ? <p role="status">Loading exam cycles...</p> : null}
            {cycles?.length === 0 ? <p>No approved exam cycles are available to update.</p> : null}
            {cycles && cycles.length > 0 && form ? (
              <>
                <label className="cycle-review-selector" htmlFor="cycle-review-select">
                  Exam cycle
                  <select
                    id="cycle-review-select"
                    value={selectedId}
                    onChange={(event) => {
                      const next = cycles.find((cycle) => cycle.id === event.target.value);
                      setSelectedId(event.target.value);
                      setForm(next ? cycleForm(next) : null);
                      setReviewHistory(null);
                      setHistoryOpen(false);
                      setHistoryError("");
                      setError("");
                      setSuccess("");
                    }}
                  >
                    {cycles.map((cycle) => (
                      <option key={cycle.id} value={cycle.id}>
                        {cycle.trackTitle} · {cycle.title}
                      </option>
                    ))}
                  </select>
                </label>
                <p className="cycle-review-current">
                  Last verified {new Date(selectedCycle?.verifiedAt ?? "").toLocaleString()}
                  {selectedCycle?.reviewedAt
                    ? ` · Last reviewed ${new Date(selectedCycle.reviewedAt).toLocaleString()}`
                    : ""}
                </p>
                <button
                  className="creator-secondary-button"
                  type="button"
                  disabled={historyLoading}
                  aria-expanded={historyOpen}
                  onClick={() => void toggleReviewHistory()}
                >
                  {historyLoading
                    ? "Loading review history..."
                    : historyOpen
                      ? "Hide review history"
                      : historyError
                        ? "Retry review history"
                        : "View reviewer and correction history"}
                </button>
                {historyOpen ? (
                  <div className="exam-cycle-history">
                    {historyError ? <p role="alert">{historyError}</p> : null}
                    {!historyError && historyLoading
                      ? <p role="status">Loading verified snapshots...</p>
                      : null}
                    {!historyError && !historyLoading && reviewHistory?.length === 0
                      ? <p>No review history is available.</p>
                      : null}
                    {reviewHistory?.length ? (
                      <ol>
                        {reviewHistory.map((entry) => (
                          <li key={entry.id}>
                            <strong>{entry.status.replaceAll("_", " ")}</strong>
                            {entry.examStart
                              ? ` · ${entry.examStart}${entry.examEnd ? ` to ${entry.examEnd}` : ""}`
                              : " · Date not confirmed"}
                            <p>
                              Reviewer: <code>{entry.reviewedBy}</code> · Reviewed:{" "}
                              {new Date(entry.reviewedAt).toLocaleString()} · Verified:{" "}
                              {new Date(entry.verifiedAt).toLocaleString()}
                            </p>
                            <p>
                              Published: {entry.sourcePublishedOn ?? "Not recorded"} · Retrieved:{" "}
                              {new Date(entry.sourceRetrievedAt).toLocaleString()}
                            </p>
                            <p>
                              <a href={entry.sourceUrl} target="_blank" rel="noopener noreferrer">
                                Official notice ↗
                              </a>
                              {entry.sourceSha256 ? (
                                <> · SHA-256 <code>{entry.sourceSha256}</code></>
                              ) : " · Checksum not recorded"}
                            </p>
                            {entry.correctionReason ? (
                              <p><strong>Correction:</strong> {entry.correctionReason}</p>
                            ) : null}
                          </li>
                        ))}
                      </ol>
                    ) : null}
                  </div>
                ) : null}
                <form className="creator-studio-form cycle-review-form" onSubmit={submit}>
                  <h2>Record verified notice</h2>
                  <label>
                    Lifecycle status
                    <select
                      value={form.status}
                      onChange={(event) => changeField("status", event.target.value as CycleStatus)}
                    >
                      {CYCLE_STATUSES.map((status) => (
                        <option key={status} value={status}>{status.replaceAll("_", " ")}</option>
                      ))}
                    </select>
                  </label>
                  <div className="creator-form-grid">
                    <label>
                      Date precision
                      <select
                        value={form.datePrecision}
                        onChange={(event) => changeField(
                          "datePrecision", event.target.value as CycleForm["datePrecision"],
                        )}
                      >
                        <option value="UNKNOWN">Unknown</option>
                        <option value="DAY">Day</option>
                      </select>
                    </label>
                    <label>
                      Date certainty
                      <select
                        value={form.dateCertainty}
                        onChange={(event) => changeField(
                          "dateCertainty", event.target.value as CycleForm["dateCertainty"],
                        )}
                      >
                        <option value="UNKNOWN">Unknown</option>
                        <option value="TENTATIVE">Tentative</option>
                        <option value="CONFIRMED">Confirmed</option>
                      </select>
                    </label>
                  </div>
                  <div className="creator-form-grid">
                    <label>
                      Exam start
                      <input
                        type="date"
                        value={form.examStart}
                        onChange={(event) => changeField("examStart", event.target.value)}
                      />
                    </label>
                    <label>
                      Exam end
                      <input
                        type="date"
                        value={form.examEnd}
                        onChange={(event) => changeField("examEnd", event.target.value)}
                      />
                    </label>
                  </div>
                  <label>
                    Official notice URL (HTTPS)
                    <input
                      required
                      type="url"
                      value={form.sourceUrl}
                      onChange={(event) => changeField("sourceUrl", event.target.value)}
                    />
                  </label>
                  <div className="creator-form-grid">
                    <label>
                      Notice publication date
                      <input
                        type="date"
                        value={form.sourcePublishedOn}
                        onChange={(event) => changeField("sourcePublishedOn", event.target.value)}
                      />
                    </label>
                    <label>
                      Notice retrieval time
                      <input
                        required
                        type="datetime-local"
                        value={form.sourceRetrievedAt}
                        onChange={(event) => changeField("sourceRetrievedAt", event.target.value)}
                      />
                    </label>
                  </div>
                  <label>
                    Source SHA-256 checksum
                    <input
                      required
                      maxLength={64}
                      minLength={64}
                      pattern="[a-f0-9]{64}"
                      value={form.sourceSha256}
                      onChange={(event) => changeField("sourceSha256", event.target.value)}
                    />
                  </label>
                  <label>
                    Correction reason (required when changing source, dates, or status)
                    <textarea
                      maxLength={500}
                      value={form.correctionReason}
                      onChange={(event) => changeField("correctionReason", event.target.value)}
                    />
                  </label>
                  <div className="creator-form-actions">
                    <button type="submit" disabled={busy}>
                      {busy ? "Saving verification..." : "Verify and record update"}
                    </button>
                  </div>
                </form>
                <p><Link className="text-link" href="/exams">View public exam list</Link></p>
              </>
            ) : null}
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
