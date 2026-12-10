"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { SiteHeader } from "../../../components/site-header";
import { useFirebaseAuth } from "../../../providers/firebase-auth";

type Series = { id: string; title: string; questionCount: number };
type SeriesPage = { items: Series[]; nextCursor: string | null };
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

export function SeriesCatalogue({ cycleId }: { cycleId: string }) {
  const { user } = useFirebaseAuth();
  const [page, setPage] = useState<SeriesPage | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        if (!API_BASE_URL) throw new Error("The practice service is not configured.");
        const response = await fetch(
          `${API_BASE_URL}/exam-cycles/${encodeURIComponent(cycleId)}/practice-series`,
          { signal: controller.signal, cache: "no-store" },
        );
        if (!response.ok) throw new Error("Could not load practice series.");
        const data = (await response.json()) as SeriesPage;
        if (!controller.signal.aborted) {
          setPage(data);
          setError("");
        }
      } catch (reason) {
        if (!controller.signal.aborted) {
          setError(reason instanceof Error ? reason.message : "Could not load practice series.");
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
        `${API_BASE_URL}/exam-cycles/${encodeURIComponent(cycleId)}/practice-series?${query}`,
        { cache: "no-store" },
      );
      if (!response.ok) throw new Error("Could not load more series.");
      const data = (await response.json()) as SeriesPage;
      setPage({ items: [...page.items, ...data.items], nextCursor: data.nextCursor });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load more series.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        <h1>Exam practice series</h1>
        <p>Curated, untimed sets of reviewed quiz posts. Your existing first attempts are preserved.</p>
        <p><Link href="/exams">Back to exams</Link></p>
        {user ? <p><Link href={`/exams/${encodeURIComponent(cycleId)}/series/create`}>
          Curate a series (moderators)
        </Link></p> : null}
        {error ? <p role="alert">{error}{" "}
          <button type="button" onClick={() => setRetry((value) => value + 1)}>Retry</button>
        </p> : null}
        {!page && !error ? <p role="status">Loading series...</p> : null}
        {page && page.items.length === 0 ? <p>No practice series have been published yet.</p> : null}
        {page?.items.map((series) => (
          <article className="exam-card" key={series.id}>
            <h2><Link href={`/practice-series/${series.id}`}>{series.title}</Link></h2>
            <p>{series.questionCount} questions</p>
          </article>
        ))}
        {page?.nextCursor ? <button type="button" disabled={busy} onClick={() => void loadMore()}>
          {busy ? "Loading..." : "Load more"}
        </button> : null}
      </main>
    </>
  );
}
