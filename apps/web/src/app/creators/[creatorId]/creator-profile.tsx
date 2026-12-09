"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { SiteHeader } from "../../components/site-header";
import { useFirebaseAuth } from "../../providers/firebase-auth";

type CreatorProfile = {
  id: string;
  displayName: string;
  quizCount: number;
  followerCount: number;
};

type FollowState = { uid: string; ids: string[] };

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

export function CreatorProfilePage({ creatorId }: { creatorId: string }) {
  const { user, loading } = useFirebaseAuth();
  const [profile, setProfile] = useState<{ id: string; data: CreatorProfile } | null>(null);
  const [follows, setFollows] = useState<FollowState | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState(false);
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.uid ?? null;
  const currentProfile = profile?.id === creatorId ? profile.data : null;
  const followedIds = user && follows?.uid === user.uid ? follows.ids : null;
  const isFollowing = Boolean(currentProfile && followedIds?.includes(currentProfile.id));

  useEffect(() => {
    const controller = new AbortController();
    setProfile(null);
    setFollows(null);
    setError("");

    async function load() {
      try {
        if (!API_BASE_URL) throw new Error("The creator service is not configured.");
        const response = await fetch(`${API_BASE_URL}/users/${creatorId}`, {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("Could not load this creator. Please retry.");
        const data = (await response.json()) as CreatorProfile;
        if (controller.signal.aborted) return;
        setProfile({ id: creatorId, data });

        if (!user) return;
        const uid = user.uid;
        const headers = { Authorization: `Bearer ${await user.getIdToken()}` };
        const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, {
          method: "POST",
          headers,
          signal: controller.signal,
        });
        if (!bootstrap.ok) throw new Error("Could not load your account. Please retry.");
        const followedResponse = await fetch(`${API_BASE_URL}/me/creators`, {
          headers,
          signal: controller.signal,
          cache: "no-store",
        });
        if (!followedResponse.ok) throw new Error("Could not load followed creators. Please retry.");
        const ids = (await followedResponse.json()) as string[];
        if (!controller.signal.aborted && currentUser.current === uid) {
          setFollows({ uid, ids });
        }
      } catch (caught) {
        if (!controller.signal.aborted) {
          setError(caught instanceof Error ? caught.message : "Could not load this creator.");
        }
      }
    }

    void load();
    return () => controller.abort();
  }, [creatorId, user, retry]);

  async function toggleFollow() {
    if (!user || !API_BASE_URL || !currentProfile || followedIds === null || busy) return;
    const uid = user.uid;
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE_URL}/users/${currentProfile.id}/follow`, {
        method: isFollowing ? "DELETE" : "PUT",
        headers: { Authorization: `Bearer ${await user.getIdToken()}` },
      });
      if (!response.ok) {
        throw new Error(response.status === 403
          ? "This creator cannot be followed because of a block."
          : "Could not update your follow. Please retry.");
      }
      const state = (await response.json()) as { following: boolean; followerCount: number };
      if (currentUser.current === uid) {
        setFollows({
          uid,
          ids: state.following
            ? followedIds.includes(currentProfile.id)
              ? followedIds
              : [...followedIds, currentProfile.id]
            : followedIds.filter((id) => id !== currentProfile.id),
        });
        setProfile((previous) => previous?.id === currentProfile.id
          ? {
            ...previous,
            data: {
              ...previous.data,
              followerCount: state.followerCount,
            },
          }
          : previous);
      }
    } catch (caught) {
      if (currentUser.current === uid) {
        setError(caught instanceof Error ? caught.message : "Could not update your follow.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page-shell">
      <SiteHeader />
      <section className="exam-page creator-profile" aria-labelledby="creator-title">
        <p className="eyebrow">CREATOR</p>
        {currentProfile ? (
          <>
            <h1 id="creator-title">{currentProfile.displayName}</h1>
            <p className="creator-stats">
              {currentProfile.quizCount} public {currentProfile.quizCount === 1 ? "quiz" : "quizzes"}
              {" · "}{currentProfile.followerCount} {currentProfile.followerCount === 1 ? "follower" : "followers"}
            </p>
            {loading ? <p role="status">Loading account...</p> : user ? (
              <button
                type="button"
                disabled={followedIds === null || busy}
                aria-pressed={isFollowing}
                onClick={() => void toggleFollow()}
              >
                {busy ? "Saving..." : isFollowing ? "Following" : "Follow"}
              </button>
            ) : <Link className="exam-signin" href="/signin">Sign in to follow</Link>}
            <p className="feed-hint">
              Follow creators to see their public quizzes in your Following feed.
            </p>
          </>
        ) : !error ? <p role="status">Loading creator...</p> : null}
        {error ? (
          <div className="feed-message" role="alert">
            <p>{error}</p>
            <button type="button" onClick={() => setRetry((value) => value + 1)}>Retry</button>
          </div>
        ) : null}
        <p><Link className="text-link" href="/#practice">Back to practice</Link></p>
      </section>
    </main>
  );
}
