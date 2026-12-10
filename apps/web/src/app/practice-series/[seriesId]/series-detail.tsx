"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { SiteHeader } from "../../components/site-header";
import { useFirebaseAuth } from "../../providers/firebase-auth";

type Series = {
  cycleId: string;
  title: string;
  quizzes: Array<{ id: string; stem: string }>;
};
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

export function SeriesDetail({ seriesId }: { seriesId: string }) {
  const { user, loading } = useFirebaseAuth();
  const [result, setResult] = useState<{ owner: string | null; data: Series } | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const series = !loading && result?.owner === (user?.uid ?? null) ? result.data : null;

  useEffect(() => {
    if (loading) return;
    const controller = new AbortController();
    async function load() {
      try {
        if (!API_BASE_URL) throw new Error("The practice service is not configured.");
        const headers: HeadersInit = user
          ? { Authorization: `Bearer ${await user.getIdToken()}` }
          : {};
        if (user) {
          const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, {
            method: "POST", headers, signal: controller.signal,
          });
          if (!bootstrap.ok) throw new Error("Could not load your account.");
        }
        const response = await fetch(`${API_BASE_URL}/practice-series/${encodeURIComponent(seriesId)}`, {
          headers, signal: controller.signal, cache: "no-store",
        });
        if (!response.ok) throw new Error("This practice series is unavailable.");
        const data = (await response.json()) as Series;
        if (!controller.signal.aborted) {
          setResult({ owner: user?.uid ?? null, data });
          setError("");
        }
      } catch (reason) {
        if (!controller.signal.aborted) {
          setResult(null);
          setError(reason instanceof Error ? reason.message : "Could not load the series.");
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [seriesId, retry, user, loading]);

  return (
    <>
      <SiteHeader />
      <main className="page-shell">
        {error ? <p role="alert">{error}{" "}
          <button type="button" onClick={() => setRetry((value) => value + 1)}>Retry</button>
        </p> : null}
        {!series && !error ? <p role="status">Loading series...</p> : null}
        {series ? <>
          <h1>{series.title}</h1>
          <p>Untimed practice. Open each quiz to answer it; your first attempt is saved as usual.</p>
          <p><Link href={`/exams/${series.cycleId}/series`}>Back to practice series</Link></p>
          <ol>
            {series.quizzes.map((quiz) => <li key={quiz.id}>
              <Link href={`/?quizId=${quiz.id}#practice`}>{quiz.stem}</Link>
            </li>)}
          </ol>
        </> : null}
      </main>
    </>
  );
}
