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
  sourcePublishedOn: string | null;
  sourceRetrievedAt: string | null;
  sourceSha256: string | null;
  verifiedAt: string;
};
type NoticeHistory = {
  id: string;
  status: string;
  datePrecision: string;
  dateCertainty: "UNKNOWN" | "TENTATIVE" | "CONFIRMED";
  examStart: string | null;
  examEnd: string | null;
  sourceUrl: string;
  sourcePublishedOn: string | null;
  sourceRetrievedAt: string;
  sourceSha256: string | null;
  verifiedAt: string;
  reviewedAt: string;
  correctionReason: string | null;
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
const CYCLE_STATUSES = [
  "PLANNED", "ANNOUNCED", "APPLICATION_OPEN", "APPLICATION_CLOSED", "PREPARATION",
  "EXAM_NEAR", "POSTPONED", "CANCELLED", "EXAM_HELD", "ANSWER_KEY", "RESULT", "ARCHIVED",
];

export default function ExamsPage() {
  const { user, loading } = useFirebaseAuth();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [countryInput, setCountryInput] = useState("");
  const [country, setCountry] = useState("");
  const [statusInput, setStatusInput] = useState("");
  const [status, setStatus] = useState("");
  const [followingInput, setFollowingInput] = useState(false);
  const [following, setFollowing] = useState(false);
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [catalogueOwner, setCatalogueOwner] = useState<string | null>(null);
  const [catalogueLoading, setCatalogueLoading] = useState(true);
  const [catalogueError, setCatalogueError] = useState("");
  const [catalogueRetry, setCatalogueRetry] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [goals, setGoals] = useState<GoalsState | null>(null);
  const [goalError, setGoalError] = useState("");
  const [goalRetry, setGoalRetry] = useState(0);
  const [busyCycle, setBusyCycle] = useState<string | null>(null);
  const [noticeHistory, setNoticeHistory] = useState<Record<string, NoticeHistory[]>>({});
  const [historyOpen, setHistoryOpen] = useState<Record<string, boolean>>({});
  const [historyLoading, setHistoryLoading] = useState<Record<string, boolean>>({});
  const [historyErrors, setHistoryErrors] = useState<Record<string, string>>({});
  const generation = useRef(0);
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.uid ?? null;
  const myGoals = user && goals?.uid === user.uid ? goals.ids : null;
  const shownCatalogue = catalogueOwner === (following ? user?.uid : null) ? catalogue : null;

  useEffect(() => {
    const controller = new AbortController();
    const activeGeneration = ++generation.current;
    const base = API_BASE_URL;
    setCatalogueLoading(true);
    setCatalogue(null);
    setCatalogueOwner(null);
    setCatalogueError("");
    setLoadingMore(false);
    if (following && !user) {
      setCatalogueLoading(false);
      return () => {
        controller.abort();
        generation.current++;
      };
    }
    async function loadCatalogue() {
      try {
        if (!base) throw new Error("The exam service is not configured.");
        const params = new URLSearchParams();
        if (query) params.set("q", query);
        if (country) params.set("country", country);
        if (status) params.set("status", status);
        const headers: Record<string, string> = {};
        if (following && user) {
          headers.Authorization = `Bearer ${await user.getIdToken()}`;
          const bootstrap = await fetch(`${base}/me/bootstrap`, {
            method: "POST", headers, signal: controller.signal,
          });
          if (!bootstrap.ok) throw new Error("Could not load your account. Please retry.");
        }
        const response = await fetch(`${base}${following ? "/me/exams" : "/exams"}?${params}`, {
          headers, signal: controller.signal, cache: "no-store",
        });
        if (!response.ok) throw new Error("Could not load exams. Please retry.");
        const data = (await response.json()) as Catalogue;
        if (!controller.signal.aborted && generation.current === activeGeneration
          && (!following || currentUser.current === user?.uid)) {
          setCatalogueOwner(following ? user?.uid ?? null : null);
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
  }, [query, country, status, following, user, catalogueRetry]);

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
    setCountry(countryInput.toUpperCase());
    setStatus(statusInput);
    setFollowing(followingInput);
  }

  async function loadMore() {
    if (!shownCatalogue?.nextCursor || !API_BASE_URL || loadingMore || (following && !user)) return;
    const activeGeneration = generation.current;
    const uid = user?.uid;
    setLoadingMore(true);
    setCatalogueError("");
    try {
      const params = new URLSearchParams({ cursor: shownCatalogue.nextCursor });
      if (query) params.set("q", query);
      if (country) params.set("country", country);
      if (status) params.set("status", status);
      const headers: Record<string, string> = {};
      if (following && user) headers.Authorization = `Bearer ${await user.getIdToken()}`;
      const response = await fetch(`${API_BASE_URL}${following ? "/me/exams" : "/exams"}?${params}`, {
        headers, cache: "no-store",
      });
      if (!response.ok) throw new Error("Could not load more exams. Please retry.");
      const data = (await response.json()) as Catalogue;
      if (generation.current === activeGeneration && (!following || currentUser.current === uid)) {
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

  async function toggleGoal(cycle: Cycle, wasFollowing: boolean) {
    if (!user || !API_BASE_URL || !myGoals || busyCycle) return;
    const uid = user.uid;
    setBusyCycle(cycle.id);
    setGoalError("");
    try {
      const token = await user.getIdToken();
      const response = await fetch(`${API_BASE_URL}/me/exam-goals/${cycle.id}`, {
        method: wasFollowing ? "DELETE" : "PUT",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        ...(wasFollowing ? {} : { body: JSON.stringify({}) }),
      });
      if (!response.ok) throw new Error("Could not update your exam goal. Please retry.");
      if (currentUser.current !== uid) return;
      setGoals((previous) => previous?.uid === uid
        ? {
            uid,
            ids: wasFollowing
              ? previous.ids.filter((id) => id !== cycle.id)
              : [...previous.ids, cycle.id],
          }
        : previous);
      if (following) setCatalogueRetry((value) => value + 1);
    } catch (error) {
      if (currentUser.current === uid) {
        setGoalError(error instanceof Error ? error.message : "Could not update your exam goal.");
      }
    } finally {
      setBusyCycle(null);
    }
  }

  async function toggleNoticeHistory(cycle: Cycle) {
    if (historyOpen[cycle.id] && !historyErrors[cycle.id]) {
      setHistoryOpen((previous) => ({ ...previous, [cycle.id]: false }));
      return;
    }
    setHistoryOpen((previous) => ({ ...previous, [cycle.id]: true }));
    if (noticeHistory[cycle.id] || historyLoading[cycle.id]) return;
    if (!API_BASE_URL) {
      setHistoryErrors((previous) => ({
        ...previous,
        [cycle.id]: "The exam service is not configured.",
      }));
      return;
    }

    setHistoryLoading((previous) => ({ ...previous, [cycle.id]: true }));
    setHistoryErrors((previous) => ({ ...previous, [cycle.id]: "" }));
    try {
      const response = await fetch(
        `${API_BASE_URL}/exam-cycles/${cycle.id}/history`,
        { cache: "no-store" },
      );
      if (!response.ok) throw new Error("Could not load notice history. Please retry.");
      const history = (await response.json()) as NoticeHistory[];
      setNoticeHistory((previous) => ({ ...previous, [cycle.id]: history }));
    } catch (error) {
      setHistoryErrors((previous) => ({
        ...previous,
        [cycle.id]: error instanceof Error ? error.message : "Could not load notice history.",
      }));
    } finally {
      setHistoryLoading((previous) => ({ ...previous, [cycle.id]: false }));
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
          </div>
          <div className="exam-filter-fields">
            <label>
              Country code (optional)
              <input value={countryInput} onChange={(event) => setCountryInput(event.target.value)}
                maxLength={2} pattern="[A-Za-z]{2}" placeholder="e.g. IN" />
            </label>
            <label>
              Cycle status
              <select value={statusInput} onChange={(event) => setStatusInput(event.target.value)}>
                <option value="">All statuses</option>
                {CYCLE_STATUSES.map((value) => (
                  <option value={value} key={value}>{value.replaceAll("_", " ")}</option>
                ))}
              </select>
            </label>
          </div>
          <label className="exam-followed-filter">
            <input type="checkbox" checked={followingInput} disabled={!user && !followingInput}
              onChange={(event) => setFollowingInput(event.target.checked)} />
            Only exams I follow
          </label>
          {!user ? <p>Sign in to filter by followed exams.</p> : null}
          <button type="submit">Apply filters</button>
        </form>

        {following && !user && !loading ? (
          <p><Link className="exam-signin" href="/signin">Sign in to view followed exams</Link></p>
        ) : null}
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
            <button type="button" onClick={() => shownCatalogue?.nextCursor
              ? void loadMore()
              : setCatalogueRetry((value) => value + 1)}>Retry</button>
          </div>
        ) : null}
        {!catalogueLoading && !catalogueError && shownCatalogue?.items.length === 0 ? (
          <div className="exam-empty">
            <h2>{query || country || status || following ? "No matching exams" : "No reviewed exams published yet"}</h2>
            <p>{query || country || status || following
              ? "Try different filters, or follow an available exam cycle."
              : "Exam tracks and cycles will appear after official sources have been reviewed."}</p>
          </div>
        ) : null}
        <div className="exam-list">
          {shownCatalogue?.items.map((track) => (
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
                      <p>
                        <Link href={`/?examCycleId=${cycle.id}#practice`}>
                          View quizzes and topics
                        </Link>
                      </p>
                      <p><Link href={`/exams/${cycle.id}/series`}>View practice series</Link></p>
                      <p><Link href={`/exams/${cycle.id}/mocks`}>View timed mocks</Link></p>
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
                      {cycle.sourcePublishedOn
                        ? ` · Published ${cycle.sourcePublishedOn}`
                        : ""}
                      {cycle.sourceRetrievedAt
                        ? ` · Retrieved ${new Date(cycle.sourceRetrievedAt).toLocaleString()}`
                        : ""}
                    </p>
                    <button
                      className="exam-history-toggle"
                      type="button"
                      disabled={Boolean(historyLoading[cycle.id])}
                      aria-expanded={Boolean(historyOpen[cycle.id])}
                      onClick={() => void toggleNoticeHistory(cycle)}
                    >
                      {historyLoading[cycle.id]
                        ? "Loading notice history..."
                        : historyOpen[cycle.id]
                          ? "Hide notice history"
                          : historyErrors[cycle.id]
                            ? "Retry notice history"
                            : "View notice history"}
                    </button>
                    {historyOpen[cycle.id] ? (
                      <div className="exam-cycle-history">
                        {historyErrors[cycle.id] ? (
                          <p role="alert">{historyErrors[cycle.id]}</p>
                        ) : historyLoading[cycle.id] ? (
                          <p role="status">Loading verified notice snapshots...</p>
                        ) : noticeHistory[cycle.id]?.length ? (
                          <ol>
                            {noticeHistory[cycle.id].map((entry) => (
                              <li key={entry.id}>
                                <strong>{entry.status.replaceAll("_", " ")}</strong>
                                {entry.examStart
                                  ? ` · ${entry.examStart}${entry.examEnd ? ` to ${entry.examEnd}` : ""}`
                                  : " · Date not confirmed"}
                                <p>
                                  Published: {entry.sourcePublishedOn ?? "Not recorded"} ·
                                  {" "}Retrieved: {new Date(entry.sourceRetrievedAt).toLocaleString()} ·
                                  {" "}Checked: {new Date(entry.verifiedAt).toLocaleString()}
                                </p>
                                <p>
                                  <a href={entry.sourceUrl} target="_blank" rel="noopener noreferrer">
                                    Verified source ↗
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
                        ) : (
                          <p>No verified notice history has been recorded yet.</p>
                        )}
                      </div>
                    ) : null}
                  </section>
                );
              })}
            </article>
          ))}
        </div>
        {shownCatalogue?.nextCursor ? (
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
