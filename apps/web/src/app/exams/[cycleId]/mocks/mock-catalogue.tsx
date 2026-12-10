"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { SiteHeader } from "../../../components/site-header";
import { durationText, points, type MockSummary } from "../../../components/timed-mock-types";
import { useFirebaseAuth } from "../../../providers/firebase-auth";

type MockPage = { items: MockSummary[]; nextCursor: string | null };
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

export function MockCatalogue({ cycleId }: { cycleId: string }) {
  const { user } = useFirebaseAuth();
  const [page, setPage] = useState<MockPage | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        if (!API_BASE_URL) throw new Error("The practice service is not configured.");
        const response = await fetch(
          `${API_BASE_URL}/exam-cycles/${encodeURIComponent(cycleId)}/timed-mocks`,
          { signal: controller.signal, cache: "no-store" },
        );
        if (response.status === 404) throw new Error("Timed mocks are unavailable for this exam.");
        if (!response.ok) throw new Error("Could not load timed mocks.");
        const data = (await response.json()) as MockPage;
        if (!controller.signal.aborted) {
          setPage(data);
          setError("");
        }
      } catch (reason) {
        if (!controller.signal.aborted) {
          setError(reason instanceof Error ? reason.message : "Could not load timed mocks.");
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [cycleId, retry]);

  async function loadMore() {
    if (!page?.nextCursor || !API_BASE_URL || busy) return;
    setBusy(true);
    setError("");
    try {
      const query = new URLSearchParams({ cursor: page.nextCursor });
      const response = await fetch(
        `${API_BASE_URL}/exam-cycles/${encodeURIComponent(cycleId)}/timed-mocks?${query}`,
        { cache: "no-store" },
      );
      if (!response.ok) throw new Error("Could not load more timed mocks.");
      const data = (await response.json()) as MockPage;
      setPage({ items: [...page.items, ...data.items], nextCursor: data.nextCursor });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load more timed mocks.");
    } finally {
      setBusy(false);
    }
  }

  return <>
    <SiteHeader />
    <main className="page-shell">
      <h1>Timed mocks</h1>
      <p>Practice assessments, not proctored exams. One attempt per mock; results appear after
        submission or expiry. Individual quiz attempts are unchanged.</p>
      <p><Link href="/exams">Back to exams</Link></p>
      {user ? <p><Link href={`/exams/${encodeURIComponent(cycleId)}/mocks/create`}>
        Publish a mock (moderators)
      </Link></p> : null}
      {error ? <p role="alert">{error}{" "}
        <button type="button" onClick={() => setRetry((value) => value + 1)}>Retry</button>
      </p> : null}
      {!page && !error ? <p role="status">Loading timed mocks...</p> : null}
      {page?.items.length === 0 ? <p>No timed mocks have been published yet.</p> : null}
      {page?.items.map((mock) => <article className="exam-card" key={mock.id}>
        <h2><Link href={`/timed-mocks/${mock.id}`}>{mock.title}</Link></h2>
        <p>{mock.questionCount} questions · {durationText(mock.durationSeconds)} ·{" "}
          +{points(mock.correctPoints)} / −{points(mock.incorrectPenalty)} points</p>
      </article>)}
      {page?.nextCursor ? <button type="button" disabled={busy} onClick={() => void loadMore()}>
        {busy ? "Loading..." : "Load more"}
      </button> : null}
    </main>
  </>;
}
