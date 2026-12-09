"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { SiteHeader } from "../components/site-header";
import { useFirebaseAuth } from "../providers/firebase-auth";

type Cycle = {
  id: string;
  title: string;
  status: string;
  timezone: string;
  dateCertainty: "UNKNOWN" | "TENTATIVE" | "CONFIRMED";
  examStart: string | null;
  examEnd: string | null;
  sourceUrl: string;
  verifiedAt: string;
};
type Track = {
  id: string;
  title: string;
  authority: string;
  country: string;
  officialUrl: string;
  cycles: Cycle[];
};
type Catalogue = { items: Track[]; nextCursor: string | null };
type Goal = { cycleId: string };
type GoalsState = { uid: string; ids: string[] };

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

export default function ExamsPage() {
  const { user, loading } = useFirebaseAuth();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [catalogueLoading, setCatalogueLoading] = useState(true);
  const [catalogueError, setCatalogueError] = useState("");
  const [catalogueRetry, setCatalogueRetry] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [goals, setGoals] = useState<GoalsState | null>(null);
  const [goalError, setGoalError] = useState("");
  const [goalRetry, setGoalRetry] = useState(0);
  const [busyCycle, setBusyCycle] = useState<string | null>(null);
  const generation = useRef(0);
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.uid ?? null;
  const myGoals = user && goals?.uid === user.uid ? goals.ids : null;

  useEffect(() => {
    const controller = new AbortController();
    const activeGeneration = ++generation.current;
    const base = API_BASE_URL;
    setCatalogueLoading(true);
    setCatalogue(null);
    setCatalogueError("");
    setLoadingMore(false);
    async function loadCatalogue() {
      try {
        if (!base) throw new Error("The exam service is not configured.");
        const params = new URLSearchParams();
        if (query) params.set("q", query);
        const response = await fetch(`${base}/exams?${params}`, { signal: controller.signal });
        if (!response.ok) throw new Error("Could not load exams. Please retry.");
        const data = (await response.json()) as Catalogue;
        if (!controller.signal.aborted && generation.current === activeGeneration) {
          setCatalogue(data);
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setCatalogueError(error instanceof Error ? error.message : "Could not load exams.");
        }
      } finally {
        if (!controller.signal.aborted) setCatalogueLoading(false);
      }
    }
    void loadCatalogue();
    return () => {
      controller.abort();
      generation.current++;
    };
  }, [query, catalogueRetry]);

  useEffect(() => {
    if (!user) return;
    const controller = new AbortController();
    const base = API_BASE_URL;
    setGoalError("");
    async function loadGoals() {
      try {
        if (!base) throw new Error("The exam service is not configured.");
        const token = await user!.getIdToken();
        const headers = { Authorization: `Bearer ${token}` };
        const bootstrap = await fetch(`${base}/me/bootstrap`, {
          method: "POST", headers, signal: controller.signal,
        });
        if (!bootstrap.ok) throw new Error("Could not load your account. Please retry.");
        const response = await fetch(`${base}/me/exam-goals`, {
          headers, signal: controller.signal, cache: "no-store",
        });
        if (!response.ok) throw new Error("Could not load your exam goals. Please retry.");
        const data = (await response.json()) as Goal[];
        if (!controller.signal.aborted) {
          setGoals({ uid: user!.uid, ids: data.map((goal) => goal.cycleId) });
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setGoalError(error instanceof Error ? error.message : "Could not load your exam goals.");
        }
      }
    }
    void loadGoals();
    return () => controller.abort();
  }, [user, goalRetry]);

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setQuery(search.trim());
  }

  async function loadMore() {
    if (!catalogue?.nextCursor || !API_BASE_URL || loadingMore) return;
    const activeGeneration = generation.current;
    setLoadingMore(true);
    setCatalogueError("");
    try {
      const params = new URLSearchParams({ cursor: catalogue.nextCursor });
      if (query) params.set("q", query);
      const response = await fetch(`${API_BASE_URL}/exams?${params}`);
      if (!response.ok) throw new Error("Could not load more exams. Please retry.");
      const data = (await response.json()) as Catalogue;
      if (generation.current === activeGeneration) {
        setCatalogue((previous) => previous
          ? { items: [...previous.items, ...data.items], nextCursor: data.nextCursor }
          : previous);
      }
    } catch (error) {
      if (generation.current === activeGeneration) {
        setCatalogueError(error instanceof Error ? error.message : "Could not load more exams.");
      }
    } finally {
      if (generation.current === activeGeneration) setLoadingMore(false);
    }
  }

  async function toggleGoal(cycle: Cycle, following: boolean) {
    if (!user || !API_BASE_URL || !myGoals || busyCycle) return;
    const uid = user.uid;
    setBusyCycle(cycle.id);
    setGoalError("");
    try {
      const token = await user.getIdToken();
      const response = await fetch(`${API_BASE_URL}/me/exam-goals/${cycle.id}`, {
        method: following ? "DELETE" : "PUT",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        ...(following ? {} : { body: JSON.stringify({}) }),
      });
      if (!response.ok) throw new Error("Could not update your exam goal. Please retry.");
      if (currentUser.current !== uid) return;
      setGoals((previous) => previous?.uid === uid
        ? {
            uid,
            ids: following
              ? previous.ids.filter((id) => id !== cycle.id)
              : [...previous.ids, cycle.id],
          }
        : previous);
    } catch (error) {
      if (currentUser.current === uid) {
        setGoalError(error instanceof Error ? error.message : "Could not update your exam goal.");
      }
    } finally {
      setBusyCycle(null);
    }
  }

  return (
    <main className="page-shell">
      <SiteHeader />
      <section className="exam-page" aria-labelledby="exams-title">
        <p className="eyebrow">EXAM PREPARATION</p>
        <h1 id="exams-title">Explore exams</h1>
        <p>Find an exam and follow its available cycles. Your goals are private.</p>
        <p className="demo-notice">
          Independent preparation platform. Always check the official source for current details.
        </p>
        <p>Looking for general aptitude? <Link href="/#practice">Try sample practice</Link>.</p>
        <form className="exam-search" onSubmit={submitSearch}>
          <label htmlFor="exam-search">Search by exam, abbreviation, or authority</label>
          <div>
            <input id="exam-search" value={search} onChange={(event) => setSearch(event.target.value)} />
            <button type="submit">Search</button>
          </div>
        </form>

        {user && goalError ? (
          <div className="feed-message" role="alert">
            <p>{goalError}</p>
            <button type="button" onClick={() => setGoalRetry((value) => value + 1)}>
              Retry loading goals
            </button>
          </div>
        ) : null}
        {catalogueLoading ? <p className="feed-message" role="status">Loading exams...</p> : null}
        {catalogueError ? (
          <div className="feed-message" role="alert">
            <p>{catalogueError}</p>
            <button type="button" onClick={() => catalogue?.nextCursor
              ? void loadMore()
              : setCatalogueRetry((value) => value + 1)}>Retry</button>
          </div>
        ) : null}
        {!catalogueLoading && !catalogueError && catalogue?.items.length === 0 ? (
          <div className="exam-empty">
            <h2>{query ? "No matching exams" : "No reviewed exams published yet"}</h2>
            <p>{query
              ? "Try another search."
              : "Exam tracks and cycles will appear after official sources have been reviewed."}</p>
          </div>
        ) : null}
        <div className="exam-list">
          {catalogue?.items.map((track) => (
            <article className="exam-card" key={track.id}>
              <p className="eyebrow">{track.authority} · {track.country}</p>
              <h2>{track.title}</h2>
              <a href={track.officialUrl} target="_blank" rel="noopener noreferrer">Official authority ↗</a>
              {track.cycles.length === 0 ? (
                <p>No reviewed cycles are available yet.</p>
              ) : track.cycles.map((cycle) => {
                const following = Boolean(myGoals?.includes(cycle.id));
                const postponed = cycle.status === "POSTPONED" || cycle.status === "CANCELLED";
                return (
                  <section className="exam-cycle" key={cycle.id} aria-labelledby={`cycle-${cycle.id}`}>
                    <div className="exam-cycle-heading">
                      <div>
                        <h3 id={`cycle-${cycle.id}`}>{cycle.title}</h3>
                        <p>{cycle.status.replaceAll("_", " ")} · {cycle.timezone}</p>
                      </div>
                      {loading ? <span>Loading account...</span> : user ? (
                        <button
                          type="button"
                          disabled={!myGoals || Boolean(busyCycle)}
                          aria-pressed={following}
                          onClick={() => void toggleGoal(cycle, following)}
                        >
                          {busyCycle === cycle.id ? "Saving..." : following ? "Unfollow" : "Follow"}
                        </button>
                      ) : <Link className="exam-signin" href="/signin">Sign in to follow</Link>}
                    </div>
                    <p>{postponed
                      ? "Dates may have changed; check the official source."
                      : cycle.examStart
                        ? `${cycle.dateCertainty === "TENTATIVE"
                          ? "Tentative exam date"
                          : cycle.dateCertainty === "CONFIRMED"
                            ? "Exam date"
                            : "Exam date (certainty unverified)"}: ${cycle.examStart}${cycle.examEnd ? ` to ${cycle.examEnd}` : ""}. Check the official source for updates.`
                        : "Exam date not confirmed."}</p>
                    <p>
                      <a href={cycle.sourceUrl} target="_blank" rel="noopener noreferrer">Official source ↗</a>
                      {" · "}Last checked {new Date(cycle.verifiedAt).toLocaleDateString()}
                    </p>
                  </section>
                );
              })}
            </article>
          ))}
        </div>
        {catalogue?.nextCursor ? (
          <button className="load-more" type="button" disabled={loadingMore} onClick={() => void loadMore()}>
            {loadingMore ? "Loading..." : "Load more exams"}
          </button>
        ) : null}
      </section>
      <footer className="footer">
        <span>Social Quiz · Development preview</span>
        <span>Learn something new today.</span>
      </footer>
    </main>
  );
}
