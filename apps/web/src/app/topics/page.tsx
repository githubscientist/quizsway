"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { SiteHeader } from "../components/site-header";
import { useFirebaseAuth } from "../providers/firebase-auth";

type Topic = { id: string; slug: string; name: string };
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

export default function TopicsPage() {
  const { user, loading } = useFirebaseAuth();
  const [topics, setTopics] = useState<Topic[] | null>(null);
  const [follows, setFollows] = useState<{ uid: string; ids: string[] } | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.uid ?? null;
  const followedIds = user && follows?.uid === user.uid ? follows.ids : null;

  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      try {
        setError("");
        if (!API_BASE_URL) throw new Error("The topic service is not configured.");
        const response = await fetch(`${API_BASE_URL}/topics`, { signal: controller.signal });
        if (!response.ok) throw new Error("Could not load topics. Please retry.");
        const data = (await response.json()) as Topic[];
        if (!controller.signal.aborted) setTopics(data);
        if (!user) return;
        const headers = { Authorization: `Bearer ${await user.getIdToken()}` };
        const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, {
          method: "POST", headers, signal: controller.signal,
        });
        if (!bootstrap.ok) throw new Error("Could not load your account. Please retry.");
        const followed = await fetch(`${API_BASE_URL}/me/topics`, {
          headers, signal: controller.signal, cache: "no-store",
        });
        if (!followed.ok) throw new Error("Could not load followed topics. Please retry.");
        const ids = (await followed.json()) as string[];
        if (!controller.signal.aborted) setFollows({ uid: user.uid, ids });
      } catch (caught) {
        if (!controller.signal.aborted) {
          setError(caught instanceof Error ? caught.message : "Could not load topics.");
        }
      }
    }
    void load();
    return () => controller.abort();
  }, [user, retry]);

  async function toggle(topic: Topic) {
    if (!user || !API_BASE_URL || !followedIds || busy) return;
    const uid = user.uid;
    const following = followedIds.includes(topic.id);
    setBusy(topic.id);
    setError("");
    try {
      const token = await user.getIdToken();
      const response = await fetch(`${API_BASE_URL}/topics/${topic.id}/follow`, {
        method: following ? "DELETE" : "PUT", headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error("Could not update your follow. Please retry.");
      if (currentUser.current === uid) {
        setFollows({ uid, ids: following
          ? followedIds.filter((id) => id !== topic.id) : [...followedIds, topic.id] });
      }
    } catch (caught) {
      if (currentUser.current === uid) {
        setError(caught instanceof Error ? caught.message : "Could not update your follow.");
      }
    } finally {
      setBusy(null);
    }
  }

  return (
    <main className="page-shell">
      <SiteHeader />
      <section className="exam-page" aria-labelledby="topics-title">
        <p className="eyebrow">DISCOVER</p>
        <h1 id="topics-title">Explore topics</h1>
        <p>Follow topics to see their quizzes in your Following feed.</p>
        <p className="demo-notice">Development preview: some topics contain sample questions.</p>
        {error ? <div className="feed-message" role="alert">
          <p>{error}</p><button type="button" onClick={() => setRetry((value) => value + 1)}>Retry</button>
        </div> : null}
        {!topics && !error ? <p role="status">Loading topics...</p> : null}
        {topics?.length === 0 ? <p>No topics are available yet.</p> : null}
        <div className="exam-list">
          {topics?.map((topic) => (
            <article className="exam-card" key={topic.id}>
              <div className="exam-cycle-heading">
                <h2><Link href={`/topics/${encodeURIComponent(topic.slug)}`}>{topic.name}</Link></h2>
                {loading ? <span>Loading account...</span> : user ? (
                  <button type="button" disabled={!followedIds || Boolean(busy)}
                    aria-pressed={Boolean(followedIds?.includes(topic.id))}
                    onClick={() => void toggle(topic)}>
                    {busy === topic.id ? "Saving..." : followedIds?.includes(topic.id) ? "Unfollow" : "Follow"}
                  </button>
                ) : <Link className="exam-signin" href="/signin">Sign in to follow</Link>}
              </div>
              <Link className="text-link" href={`/topics/${encodeURIComponent(topic.slug)}`}>
                View quizzes
              </Link>
            </article>
          ))}
        </div>
        <p><Link className="text-link" href="/#practice">Go to the knowledge feed</Link></p>
      </section>
    </main>
  );
}
