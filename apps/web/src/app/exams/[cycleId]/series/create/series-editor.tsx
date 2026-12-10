"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { SiteHeader } from "../../../../components/site-header";
import { useFirebaseAuth } from "../../../../providers/firebase-auth";

type Quiz = { id: string; stem: string };
type Feed = { items: Array<{ quiz: Quiz }>; nextCursor: string | null };
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

export function SeriesEditor({ cycleId }: { cycleId: string }) {
  const { user, loading } = useFirebaseAuth();
  const [quizzes, setQuizzes] = useState<Quiz[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadingFeed, setLoadingFeed] = useState(true);
  const [error, setError] = useState("");
  const [feedError, setFeedError] = useState("");
  const [retry, setRetry] = useState(0);
  const [publishedId, setPublishedId] = useState("");
  const requestId = useRef<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        if (!API_BASE_URL) throw new Error("The practice service is not configured.");
        const query = new URLSearchParams({ examCycleId: cycleId, limit: "50" });
        const response = await fetch(`${API_BASE_URL}/feed?${query}`, {
          signal: controller.signal, cache: "no-store",
        });
        if (!response.ok) throw new Error("Could not load reviewed exam quizzes.");
        const data = (await response.json()) as Feed;
        if (!controller.signal.aborted) {
          setQuizzes(data.items.map((item) => item.quiz));
          setCursor(data.nextCursor);
          setFeedError("");
        }
      } catch (reason) {
        if (!controller.signal.aborted) {
          setFeedError(reason instanceof Error ? reason.message : "Could not load quizzes.");
        }
      } finally {
        if (!controller.signal.aborted) setLoadingFeed(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [cycleId, retry]);

  async function loadMore() {
    if (!cursor || !API_BASE_URL || busy) return;
    setBusy(true);
    setFeedError("");
    try {
      const query = new URLSearchParams({ examCycleId: cycleId, limit: "50", cursor });
      const response = await fetch(`${API_BASE_URL}/feed?${query}`, { cache: "no-store" });
      if (!response.ok) throw new Error("Could not load more quizzes.");
      const data = (await response.json()) as Feed;
      setQuizzes((previous) => [...previous, ...data.items.map((item) => item.quiz)]);
      setCursor(data.nextCursor);
    } catch (reason) {
      setFeedError(reason instanceof Error ? reason.message : "Could not load more quizzes.");
    } finally {
      setBusy(false);
    }
  }

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!user || !API_BASE_URL || busy) return;
    setBusy(true);
    setError("");
    try {
      const token = await user.getIdToken();
      const headers = { Authorization: `Bearer ${token}` };
      const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, { method: "POST", headers });
      if (!bootstrap.ok) throw new Error("Could not load your account.");
      requestId.current ??= crypto.randomUUID();
      const response = await fetch(`${API_BASE_URL}/admin/practice-series`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ requestId: requestId.current, cycleId, title, quizIds: selected }),
      });
      if (response.status === 403) throw new Error("Moderator access is required.");
      if (response.status === 422) {
        throw new Error("Choose at least two distinct, reviewed quizzes mapped to this exam.");
      }
      if (!response.ok) throw new Error("Could not publish the practice series.");
      const result = (await response.json()) as { id: string };
      setPublishedId(result.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not publish the series.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <h1>Curate an exam practice series</h1>
        <p>Moderator access is required. Select 2–100 reviewed questions in the order to display.</p>
        <p><Link href={`/exams/${encodeURIComponent(cycleId)}/series`}>Back to series</Link></p>
        {loading ? <p role="status">Loading account...</p> : !user ? (
          <p><Link href="/signin">Sign in</Link> to curate a series.</p>
        ) : publishedId ? (
          <p role="status">Series published.{" "}
            <Link href={`/practice-series/${publishedId}`}>View series</Link>
          </p>
        ) : (
          <form onSubmit={publish}>
            <p><label>Series title{" "}
              <input value={title} disabled={busy} onChange={(event) => {
                requestId.current = null;
                setTitle(event.target.value);
              }}
                required maxLength={200} />
            </label></p>
            <p>{selected.length} selected</p>
            {loadingFeed ? <p role="status">Loading reviewed questions...</p> : null}
            {feedError ? <p role="alert">{feedError}{" "}
              <button type="button" disabled={busy} onClick={() => {
                if (quizzes.length && cursor) void loadMore();
                else setRetry((value) => value + 1);
              }}>Retry</button>
            </p> : null}
            {!loadingFeed && !feedError && quizzes.length === 0
              ? <p>No reviewed questions are available for this exam.</p> : null}
            <fieldset>
              <legend>Questions</legend>
              {quizzes.map((quiz) => <p key={quiz.id}>
                <label>
                  <input type="checkbox" checked={selected.includes(quiz.id)}
                    disabled={busy || (!selected.includes(quiz.id) && selected.length >= 100)}
                    onChange={(event) => {
                      const checked = event.target.checked;
                      requestId.current = null;
                      setSelected((previous) => checked
                        ? [...previous, quiz.id] : previous.filter((id) => id !== quiz.id));
                    }} />
                  {" "}{quiz.stem}
                  {selected.includes(quiz.id) ? ` (${selected.indexOf(quiz.id) + 1})` : ""}
                </label>
              </p>)}
            </fieldset>
            {cursor ? <button type="button" disabled={busy} onClick={() => void loadMore()}>
              Load more questions
            </button> : null}
            <p><button type="submit" disabled={busy || selected.length < 2}>
              {busy ? "Working..." : "Publish series"}
            </button></p>
            {error ? <p role="alert">{error}</p> : null}
          </form>
        )}
      </main>
    </>
  );
}
