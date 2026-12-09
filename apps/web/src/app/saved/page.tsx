"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { SiteHeader } from "../components/site-header";
import { useFirebaseAuth } from "../providers/firebase-auth";

type Quiz = {
  id: string;
  questionVersionId: string;
  stem: string;
  options: Array<{ id: string; text: string }>;
  isDemo: boolean;
};
type SavedQuiz = { quiz: Quiz; bookmarkId: number };
type SavedResponse = { items: SavedQuiz[]; nextCursor: string | null };
type SavedState = SavedResponse & { uid: string };
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;
const PAGE_SIZE = 20;

export default function SavedPage() {
  const { user, loading: authLoading } = useFirebaseAuth();
  const [saved, setSaved] = useState<SavedState | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [busyBookmarkId, setBusyBookmarkId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [moreError, setMoreError] = useState("");
  const [retry, setRetry] = useState(0);
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.uid ?? null;
  const userSaved = user && saved?.uid === user.uid ? saved : null;

  useEffect(() => {
    if (authLoading) return;
    const controller = new AbortController();
    async function loadSaved() {
      setError("");
      setMoreError("");
      if (!user) {
        setSaved(null);
        setLoading(false);
        return;
      }
      setLoading(true);
      setSaved(null);
      try {
        if (!API_BASE_URL) throw new Error("The saved-quizzes service is not configured.");
        const token = await user.getIdToken();
        const headers = { Authorization: `Bearer ${token}` };
        const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, {
          method: "POST", headers, signal: controller.signal,
        });
        if (!bootstrap.ok) throw new Error("Could not load your account. Please retry.");
        const response = await fetch(`${API_BASE_URL}/me/bookmarks?limit=${PAGE_SIZE}`, {
          headers, signal: controller.signal, cache: "no-store",
        });
        if (!response.ok) throw new Error("Could not load saved quizzes. Please retry.");
        const data = (await response.json()) as SavedResponse;
        if (!controller.signal.aborted) setSaved({ ...data, uid: user.uid });
      } catch (caught) {
        if (!controller.signal.aborted) {
          setError(caught instanceof Error ? caught.message : "Could not load saved quizzes.");
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    }
    void loadSaved();
    return () => controller.abort();
  }, [authLoading, user, retry]);

  async function loadMore() {
    if (!user || !userSaved?.nextCursor || !API_BASE_URL || loadingMore) return;
    const uid = user.uid;
    setLoadingMore(true);
    setMoreError("");
    try {
      const token = await user.getIdToken();
      const query = new URLSearchParams({
        limit: String(PAGE_SIZE),
        cursor: userSaved.nextCursor,
      });
      const response = await fetch(`${API_BASE_URL}/me/bookmarks?${query}`, {
        headers: { Authorization: `Bearer ${token}` },
        cache: "no-store",
      });
      if (!response.ok) throw new Error("Could not load more saved quizzes. Please retry.");
      const data = (await response.json()) as SavedResponse;
      if (currentUser.current === uid) {
        setSaved((previous) => previous?.uid === uid
          ? {
              ...previous,
              items: [...previous.items, ...data.items],
              nextCursor: data.nextCursor,
            }
          : previous);
      }
    } catch (caught) {
      if (currentUser.current === uid) {
        setMoreError(caught instanceof Error
          ? caught.message : "Could not load more saved quizzes.");
      }
    } finally {
      setLoadingMore(false);
    }
  }

  async function removeBookmark(item: SavedQuiz) {
    if (!user || !API_BASE_URL || busyBookmarkId !== null) return;
    const uid = user.uid;
    setBusyBookmarkId(item.bookmarkId);
    setError("");
    try {
      const token = await user.getIdToken();
      const response = await fetch(`${API_BASE_URL}/quizzes/${item.quiz.id}/bookmark`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error("Could not remove this saved quiz. Please retry.");
      if (currentUser.current === uid) {
        setSaved((previous) => previous?.uid === uid
          ? {
              ...previous,
              items: previous.items.filter((savedItem) =>
                savedItem.bookmarkId !== item.bookmarkId),
            }
          : previous);
      }
    } catch (caught) {
      if (currentUser.current === uid) {
        setError(caught instanceof Error
          ? caught.message : "Could not remove this saved quiz.");
      }
    } finally {
      setBusyBookmarkId(null);
    }
  }

  return (
    <main className="page-shell">
      <SiteHeader />
      <section className="exam-page" aria-labelledby="saved-title">
        <p className="eyebrow">YOUR LIBRARY</p>
        <h1 id="saved-title">Saved quizzes</h1>
        <p>Only you can see the quizzes you save.</p>
        {authLoading || loading ? <p role="status">Loading saved quizzes...</p> : null}
        {!authLoading && !user ? (
          <p><Link className="text-link" href="/signin">Sign in</Link> to view your saved quizzes.</p>
        ) : null}
        {error ? (
          <div className="feed-message" role="alert">
            <p>{error}</p>
            <button type="button" onClick={() => setRetry((value) => value + 1)}>Retry</button>
          </div>
        ) : null}
        {user && !loading && !error && userSaved?.items.length === 0 ? (
          <div className="exam-empty">
            <h2>No saved quizzes yet</h2>
            <p>Save a quiz from the practice feed and it will appear here.</p>
            <Link href="/#practice">Browse practice quizzes</Link>
          </div>
        ) : null}
        {userSaved?.items.length ? (
          <div className="feed-list">
            {userSaved.items.map((item) => (
              <article className="question-card" key={item.bookmarkId}>
                <div className="card-topline">
                  <span className="topic-label">
                    {item.quiz.isDemo ? "SAMPLE QUESTION" : "SAVED QUIZ"}
                  </span>
                  <span className="preview-label">PRIVATE TO YOU</span>
                </div>
                <h2>{item.quiz.stem}</h2>
                <ol aria-label="Quiz answer options" className="answer-list">
                  {item.quiz.options.map((option) => (
                    <li key={option.id}>
                      <button type="button" disabled>
                        <span>{option.id.toUpperCase()}</span> {option.text}
                      </button>
                    </li>
                  ))}
                </ol>
                <div className="filter-list" aria-label={`Actions for ${item.quiz.stem}`}>
                  <button
                    type="button"
                    disabled={busyBookmarkId !== null}
                    aria-pressed="true"
                    onClick={() => void removeBookmark(item)}
                  >
                    {busyBookmarkId === item.bookmarkId ? "Removing..." : "Unsave"}
                  </button>
                </div>
              </article>
            ))}
          </div>
        ) : null}
        {moreError ? (
          <div className="feed-message" role="alert">
            <p>{moreError}</p>
            <button type="button" disabled={loadingMore} onClick={() => void loadMore()}>
              Retry
            </button>
          </div>
        ) : null}
        {userSaved?.nextCursor ? (
          <button
            className="load-more"
            type="button"
            disabled={loadingMore || busyBookmarkId !== null}
            onClick={() => void loadMore()}
          >
            {loadingMore ? "Loading..." : "Load more saved quizzes"}
          </button>
        ) : null}
      </section>
    </main>
  );
}
