"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { QuizComments } from "./quiz-comments";
import { ShareQuizButton } from "./share-quiz-button";
import { SiteHeader } from "./site-header";
import { useFirebaseAuth } from "../providers/firebase-auth";

type Quiz = {
  id: string;
  authorId: string | null;
  authorLabel: string | null;
  questionVersionId: string;
  stem: string;
  options: Array<{ id: string; text: string }>;
  isDemo: boolean;
};

type Attempt = {
  attemptId: string;
  questionVersionId: string;
  selectedOptionId: string;
  correct: boolean;
  explanation: string | null;
};

type FeedItem = {
  quiz: Quiz;
  attempt: Attempt | null;
  likeCount: number;
  likedByMe: boolean;
  bookmarkedByMe: boolean;
  commentCount: number;
  topics: Array<{ slug: string; name: string }>;
  exams: Array<{ cycleId: string; title: string }>;
};
type FeedResponse = { items: FeedItem[]; nextCursor: string | null };
type Filter = "all" | "unattempted" | "completed" | "incorrect";
type FeedScope = "all" | "following";
type FeedState = FeedResponse & {
  owner: string | null;
  filter: Filter;
  scope: FeedScope;
  cycleId: string;
  nodeId: string;
  quizId: string;
};
type Progress = {
  firstAttempts: number;
  correct: number;
  accuracyPercent: number | null;
  firstAttemptAt: string | null;
  lastAttemptAt: string | null;
};
type ExamChoice = { id: string; title: string };
type SyllabusNode = { id: string; title: string; children: SyllabusNode[] };
type Syllabus = {
  id: string; scope: string; isComplete: boolean; sourceUrl: string; nodes: SyllabusNode[];
};
type ExamProgress = {
  syllabusVersionId: string; scope: string; isComplete: boolean;
  eligibleTopics: number; coveredTopics: number; firstAttempts: number; correct: number;
  accuracyPercent: number | null;
  topics: Array<{ nodeId: string; title: string; mappedQuestions: number; firstAttempts: number; correct: number }>;
};

function topicOptions(nodes: SyllabusNode[], depth = 0): Array<{ id: string; label: string }> {
  return nodes.flatMap((node) => [
    { id: node.id, label: `${"— ".repeat(depth)}${node.title}` },
    ...topicOptions(node.children, depth + 1),
  ]);
}

function updatePracticeUrl(cycleId: string, nodeId: string, quizId?: string) {
  const url = new URL(window.location.href);
  if (cycleId) url.searchParams.set("examCycleId", cycleId);
  else url.searchParams.delete("examCycleId");
  if (nodeId) url.searchParams.set("nodeId", nodeId);
  else url.searchParams.delete("nodeId");
  if (quizId !== undefined) {
    if (quizId) url.searchParams.set("quizId", quizId);
    else url.searchParams.delete("quizId");
  }
  window.history.replaceState(null, "", url);
}

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;
const filters: Array<{ value: Filter; label: string }> = [
  { value: "all", label: "All" },
  { value: "unattempted", label: "Unattempted" },
  { value: "completed", label: "Completed" },
  { value: "incorrect", label: "Incorrect" },
];

export function PracticeHome({ topicSlug }: { topicSlug?: string }) {
  const { user, loading } = useFirebaseAuth();
  const [topicName, setTopicName] = useState("");
  const [topicError, setTopicError] = useState("");
  const [account, setAccount] = useState<{
    uid: string; userId: string; ready: boolean; error: string;
  }>({
    uid: "", userId: "", ready: false, error: "",
  });
  const [accountRetry, setAccountRetry] = useState(0);
  const [filter, setFilter] = useState<Filter>("all");
  const [scope, setScope] = useState<FeedScope>("all");
  const [examChoices, setExamChoices] = useState<ExamChoice[]>([]);
  const [examError, setExamError] = useState("");
  const [examRetry, setExamRetry] = useState(0);
  const [cycleId, setCycleId] = useState("");
  const [nodeId, setNodeId] = useState("");
  const [quizId, setQuizId] = useState("");
  const [topicNotice, setTopicNotice] = useState("");
  const [syllabus, setSyllabus] = useState<{ cycleId: string; data: Syllabus | null } | null>(null);
  const [syllabusError, setSyllabusError] = useState("");
  const [syllabusRetry, setSyllabusRetry] = useState(0);
  const [examProgress, setExamProgress] = useState<{
    uid: string; cycleId: string; data: ExamProgress;
  } | null>(null);
  const [examProgressError, setExamProgressError] = useState("");
  const [feed, setFeed] = useState<FeedState | null>(null);
  const [feedLoading, setFeedLoading] = useState(true);
  const [feedError, setFeedError] = useState("");
  const [moreError, setMoreError] = useState(false);
  const [feedRetry, setFeedRetry] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [busyQuizId, setBusyQuizId] = useState<string | null>(null);
  const [quizErrors, setQuizErrors] = useState<Record<string, string>>({});
  const [likeBusyId, setLikeBusyId] = useState<string | null>(null);
  const [likeErrors, setLikeErrors] = useState<Record<string, string>>({});
  const [bookmarkBusyId, setBookmarkBusyId] = useState<string | null>(null);
  const [bookmarkErrors, setBookmarkErrors] = useState<Record<string, string>>({});
  const [progress, setProgress] = useState<{ uid: string; data: Progress } | null>(null);
  const [progressError, setProgressError] = useState("");
  const [progressVersion, setProgressVersion] = useState(0);
  const requestKeys = useRef<Record<string, string>>({});
  const feedGeneration = useRef(0);
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.uid ?? null;
  const currentNode = useRef("");
  currentNode.current = nodeId;

  const owner = user?.uid ?? null;
  const effectiveFilter = user ? filter : "all";
  const effectiveScope = user ? scope : "all";
  const currentFilter = useRef<Filter>(effectiveFilter);
  currentFilter.current = effectiveFilter;
  const accountReady = !user || (account.uid === user.uid && account.ready);
  const currentSyllabus = syllabus?.cycleId === cycleId ? syllabus.data : null;
  const syllabusReady = !cycleId || syllabus?.cycleId === cycleId;
  const visibleFeed = feed?.owner === owner && feed.filter === effectiveFilter
    && feed.scope === effectiveScope && feed.cycleId === cycleId && feed.nodeId === nodeId
    && feed.quizId === quizId ? feed : null;
  const visibleProgress = progress?.uid === owner ? progress.data : null;
  const visibleExamProgress = examProgress?.uid === owner && examProgress.cycleId === cycleId
    && examProgress.data.syllabusVersionId === currentSyllabus?.id ? examProgress.data : null;

  useEffect(() => {
    if (!topicSlug || !API_BASE_URL) return;
    const controller = new AbortController();
    async function loadTopic() {
      try {
        setTopicError("");
        const response = await fetch(`${API_BASE_URL}/topics`, { signal: controller.signal });
        if (!response.ok) throw new Error("Could not load topic.");
        const topics = (await response.json()) as Array<{ slug: string; name: string }>;
        if (!controller.signal.aborted) {
          setTopicName(topics.find((topic) => topic.slug === topicSlug)?.name ?? "");
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setTopicName("");
          setTopicError(error instanceof Error ? error.message : "Could not load topic.");
        }
      }
    }
    void loadTopic();
    return () => controller.abort();
  }, [topicSlug]);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const cycle = params.get("examCycleId") ?? "";
    setCycleId(cycle);
    setNodeId(cycle ? params.get("nodeId") ?? "" : "");
    setQuizId(params.get("quizId") ?? "");
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const base = API_BASE_URL;
    setExamError("");
    async function loadExams() {
      try {
        if (!base) throw new Error("The exam service is not configured.");
        const choices: ExamChoice[] = [];
        let cursor: string | null = null;
        do {
          const query = new URLSearchParams({ limit: "50" });
          if (cursor) query.set("cursor", cursor);
          const response = await fetch(`${base}/exams?${query}`, { signal: controller.signal });
          if (!response.ok) throw new Error("Could not load exams. Please retry.");
          const data: {
            items: Array<{ title: string; cycles: Array<{ id: string; title: string }> }>;
            nextCursor: string | null;
          } = await response.json();
          choices.push(...data.items.flatMap((track) =>
            track.cycles.map((cycle) => ({ id: cycle.id, title: cycle.title }))));
          cursor = data.nextCursor;
        } while (cursor);
        if (!controller.signal.aborted) setExamChoices(choices);
      } catch (error) {
        if (!controller.signal.aborted) {
          setExamError(error instanceof Error ? error.message : "Could not load exams.");
        }
      }
    }
    void loadExams();
    return () => controller.abort();
  }, [examRetry]);

  useEffect(() => {
    if (!cycleId) return;
    const controller = new AbortController();
    const base = API_BASE_URL;
    setSyllabusError("");
    setSyllabus(null);
    async function loadSyllabus() {
      try {
        if (!base) throw new Error("The exam service is not configured.");
        const response = await fetch(`${base}/exam-cycles/${cycleId}/syllabus`, {
          signal: controller.signal,
        });
        if (response.status === 404) {
          if (!controller.signal.aborted) setSyllabus({ cycleId, data: null });
          return;
        }
        if (!response.ok) throw new Error("Could not load exam topics. Please retry.");
        const data = (await response.json()) as Syllabus;
        if (!controller.signal.aborted) {
          setSyllabus({ cycleId, data });
          if (currentNode.current && !topicOptions(data.nodes).some((node) => node.id === currentNode.current)) {
            setNodeId("");
            updatePracticeUrl(cycleId, "");
            setTopicNotice("The selected topic is no longer available. Showing all available topics.");
          }
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setSyllabusError(error instanceof Error ? error.message : "Could not load exam topics.");
        }
      }
    }
    void loadSyllabus();
    return () => controller.abort();
  }, [cycleId, syllabusRetry]);

  useEffect(() => {
    requestKeys.current = {};
    setQuizErrors({});
    if (!user) return;
    const controller = new AbortController();
    const base = API_BASE_URL;
    async function bootstrap() {
      try {
        if (!base) throw new Error("The practice service is not configured.");
        const token = await user!.getIdToken();
        const response = await fetch(`${base}/me/bootstrap`, {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        });
        if (!response.ok) throw new Error("Could not load your account. Please retry.");
        const data = (await response.json()) as { id?: unknown };
        if (typeof data.id !== "string") throw new Error("Your learner profile is incomplete. Please retry.");
        if (!controller.signal.aborted) {
          setAccount({ uid: user!.uid, userId: data.id, ready: true, error: "" });
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setAccount({
            uid: user!.uid,
            userId: "",
            ready: false,
            error: error instanceof Error ? error.message : "Could not load your account.",
          });
        }
      }
    }
    void bootstrap();
    return () => controller.abort();
  }, [user, accountRetry]);

  useEffect(() => {
    if (loading || !accountReady || !syllabusReady || (cycleId && !currentSyllabus)) return;
    const controller = new AbortController();
    const generation = ++feedGeneration.current;
    const base = API_BASE_URL;
    setFeedLoading(true);
    setFeedError("");
    setMoreError(false);
    setLoadingMore(false);
    async function loadFeed() {
      try {
        if (!base) throw new Error("The practice service is not configured.");
        const headers: HeadersInit = user
          ? { Authorization: `Bearer ${await user.getIdToken()}` }
          : {};
        const query = new URLSearchParams({ mode: effectiveFilter });
        if (effectiveScope === "following") query.set("scope", "following");
        if (cycleId) query.set("examCycleId", cycleId);
        if (nodeId) query.set("nodeId", nodeId);
        if (quizId) query.set("quizId", quizId);
        if (topicSlug) query.set("topic", topicSlug);
        const response = await fetch(`${base}/feed?${query}`, {
          headers, signal: controller.signal, cache: "no-store",
        });
        if (response.status === 404 && topicSlug) throw new Error("This topic is unavailable.");
        if (!response.ok) throw new Error("Could not load practice questions. Please retry.");
        const data = (await response.json()) as FeedResponse;
        if (!controller.signal.aborted && feedGeneration.current === generation) {
          setFeed({
            ...data,
            owner,
            filter: effectiveFilter,
            scope: effectiveScope,
            cycleId,
            nodeId,
            quizId,
          });
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setFeedError(error instanceof Error ? error.message : "Could not load practice questions.");
        }
      } finally {
        if (!controller.signal.aborted) setFeedLoading(false);
      }
    }
    void loadFeed();
    return () => {
      controller.abort();
      feedGeneration.current++;
    };
  }, [loading, user, owner, accountReady, effectiveFilter, effectiveScope, feedRetry,
    cycleId, nodeId, quizId, syllabusReady, currentSyllabus, topicSlug]);

  useEffect(() => {
    if (!user || !accountReady) return;
    const controller = new AbortController();
    const base = API_BASE_URL;
    setProgressError("");
    async function loadProgress() {
      try {
        if (!base) throw new Error("The practice service is not configured.");
        const token = await user!.getIdToken();
        const response = await fetch(`${base}/me/progress`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
          cache: "no-store",
        });
        if (!response.ok) throw new Error("Could not load your progress. Please retry.");
        const data = (await response.json()) as Progress;
        if (!controller.signal.aborted) setProgress({ uid: user!.uid, data });
      } catch (error) {
        if (!controller.signal.aborted) {
          setProgressError(error instanceof Error ? error.message : "Could not load your progress.");
        }
      }
    }
    void loadProgress();
    return () => controller.abort();
  }, [user, accountReady, progressVersion]);

  useEffect(() => {
    if (!user || !accountReady || !cycleId || !currentSyllabus) return;
    const controller = new AbortController();
    const base = API_BASE_URL;
    setExamProgressError("");
    async function loadExamProgress() {
      try {
        if (!base) throw new Error("The exam service is not configured.");
        const token = await user!.getIdToken();
        const response = await fetch(`${base}/me/exams/${cycleId}/dashboard`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal, cache: "no-store",
        });
        if (!response.ok) throw new Error("Could not load exam progress. Please retry.");
        const data = (await response.json()) as ExamProgress;
        if (data.syllabusVersionId !== currentSyllabus!.id) {
          throw new Error("The syllabus has changed. Reload the exam topics.");
        }
        if (!controller.signal.aborted) setExamProgress({ uid: user!.uid, cycleId, data });
      } catch (error) {
        if (!controller.signal.aborted) {
          setExamProgressError(error instanceof Error ? error.message : "Could not load exam progress.");
        }
      }
    }
    void loadExamProgress();
    return () => controller.abort();
  }, [user, accountReady, cycleId, currentSyllabus, progressVersion]);

  async function loadMore() {
    if (!visibleFeed?.nextCursor || !API_BASE_URL || loadingMore) return;
    const generation = feedGeneration.current;
    setLoadingMore(true);
    setFeedError("");
    setMoreError(false);
    try {
      const headers: HeadersInit = user
        ? { Authorization: `Bearer ${await user.getIdToken()}` }
        : {};
      const query = new URLSearchParams({ mode: effectiveFilter, cursor: visibleFeed.nextCursor });
      if (effectiveScope === "following") query.set("scope", "following");
      if (cycleId) query.set("examCycleId", cycleId);
      if (nodeId) query.set("nodeId", nodeId);
      if (quizId) query.set("quizId", quizId);
      if (topicSlug) query.set("topic", topicSlug);
      const response = await fetch(`${API_BASE_URL}/feed?${query}`, {
        headers, cache: "no-store",
      });
      if (!response.ok) throw new Error("Could not load more questions. Please retry.");
      const data = (await response.json()) as FeedResponse;
      if (feedGeneration.current === generation) {
        setFeed((previous) => {
          if (!previous) return previous;
          const existingIds = new Set(previous.items.map((item) => item.quiz.id));
          return {
            ...previous,
            items: [...previous.items, ...data.items.filter((item) => !existingIds.has(item.quiz.id))],
            nextCursor: data.nextCursor,
          };
        });
      }
    } catch (error) {
      if (feedGeneration.current === generation) {
        setFeedError(error instanceof Error ? error.message : "Could not load more questions.");
        setMoreError(true);
      }
    } finally {
      if (feedGeneration.current === generation) setLoadingMore(false);
    }
  }

  async function submit(quiz: Quiz, optionId: string) {
    if (!user || !API_BASE_URL || !accountReady || busyQuizId) return;
    const uid = user.uid;
    setBusyQuizId(quiz.id);
    setQuizErrors((previous) => ({ ...previous, [quiz.id]: "" }));
    try {
      const token = await user.getIdToken();
      const key = `${quiz.id}:${optionId}`;
      const requestKey = requestKeys.current[key] ?? crypto.randomUUID();
      requestKeys.current[key] = requestKey;
      const headers = { Authorization: `Bearer ${token}`, "Content-Type": "application/json" };
      let response = await fetch(`${API_BASE_URL}/quizzes/${quiz.id}/attempt`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          questionVersionId: quiz.questionVersionId,
          optionId,
          idempotencyKey: requestKey,
        }),
      });
      if (response.status === 409) {
        response = await fetch(`${API_BASE_URL}/quizzes/${quiz.id}/attempt`, { headers });
      }
      if (!response.ok) throw new Error("Could not save your answer. Please retry.");
      const attempt = (await response.json()) as Attempt;
      if (currentUser.current !== uid) return;
      setFeed((previous) => previous?.owner === uid
        ? {
            ...previous,
            items: previous.items.map((item) => item.quiz.id === quiz.id ? { ...item, attempt } : item),
          }
        : previous);
      setProgressVersion((value) => value + 1);
      if (currentFilter.current === "unattempted") {
        setFilter("all");
      } else if (currentFilter.current !== effectiveFilter) {
        setFeedRetry((value) => value + 1);
      }
    } catch (error) {
      if (currentUser.current === uid) {
        setQuizErrors((previous) => ({
          ...previous,
          [quiz.id]: error instanceof Error ? error.message : "Could not save your answer.",
        }));
      }
    } finally {
      setBusyQuizId(null);
    }
  }

  async function toggleLike(item: FeedItem) {
    if (!user || !API_BASE_URL || likeBusyId) return;
    const uid = user.uid;
    setLikeBusyId(item.quiz.id);
    setLikeErrors((previous) => ({ ...previous, [item.quiz.id]: "" }));
    try {
      const token = await user.getIdToken();
      const response = await fetch(`${API_BASE_URL}/quizzes/${item.quiz.id}/like`, {
        method: item.likedByMe ? "DELETE" : "PUT",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error("Could not update your like. Please retry.");
      const state = (await response.json()) as { liked: boolean; likeCount: number };
      if (currentUser.current !== uid) return;
      setFeed((previous) => previous?.owner === uid
        ? {
            ...previous,
            items: previous.items.map((feedItem) => feedItem.quiz.id === item.quiz.id
              ? { ...feedItem, likedByMe: state.liked, likeCount: state.likeCount }
              : feedItem),
          }
        : previous);
    } catch (error) {
      if (currentUser.current === uid) {
        setLikeErrors((previous) => ({
          ...previous,
          [item.quiz.id]: error instanceof Error ? error.message : "Could not update your like.",
        }));
      }
    } finally {
      setLikeBusyId(null);
    }
  }

  async function toggleBookmark(item: FeedItem) {
    if (!user || !API_BASE_URL || bookmarkBusyId) return;
    const uid = user.uid;
    setBookmarkBusyId(item.quiz.id);
    setBookmarkErrors((previous) => ({ ...previous, [item.quiz.id]: "" }));
    try {
      const token = await user.getIdToken();
      const response = await fetch(`${API_BASE_URL}/quizzes/${item.quiz.id}/bookmark`, {
        method: item.bookmarkedByMe ? "DELETE" : "PUT",
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!response.ok) throw new Error("Could not update your saved quizzes. Please retry.");
      const state = (await response.json()) as { bookmarked: boolean };
      if (currentUser.current !== uid) return;
      setFeed((previous) => previous?.owner === uid
        ? {
            ...previous,
            items: previous.items.map((feedItem) => feedItem.quiz.id === item.quiz.id
              ? { ...feedItem, bookmarkedByMe: state.bookmarked }
              : feedItem),
          }
        : previous);
    } catch (error) {
      if (currentUser.current === uid) {
        setBookmarkErrors((previous) => ({
          ...previous,
          [item.quiz.id]: error instanceof Error
            ? error.message : "Could not update your saved quizzes.",
        }));
      }
    } finally {
      setBookmarkBusyId(null);
    }
  }

  return (
    <main className="page-shell">
      <SiteHeader />

      <section className="feed-intro" aria-labelledby="hero-title">
        <p className="eyebrow">A LITTLE LEARNING, EVERY DAY</p>
        <h1 id="hero-title">{topicSlug ? topicName || "Topic quizzes" : (
          <>A little practice.<br /><span>Real progress.</span></>
        )}</h1>
        <p>{topicSlug
          ? "Explore quizzes in this topic, answer, and follow your progress."
          : "Explore practice questions, save your first answers, and follow your progress."}</p>
        {topicError ? <p role="alert">{topicError}</p> : null}
        <p className="demo-notice">Development preview: sample questions are not reviewed exam content.</p>
      </section>

      <div className="learning-layout">
        <section id="practice" aria-labelledby="practice-title">
          <div className="section-heading">
            <div>
              <p className="eyebrow">YOUR PRACTICE</p>
              <h2 id="practice-title">{topicSlug ? "Topic quizzes" : "Knowledge feed"}</h2>
            </div>
            <div className="filter-list" aria-label="Choose feed">
              <button type="button" aria-pressed={effectiveScope === "all"} onClick={() => setScope("all")}>
                All quizzes
              </button>
              <button type="button" aria-pressed={effectiveScope === "following"} disabled={!user}
                onClick={() => setScope("following")}>
                Following
              </button>
            </div>
            <p className="feed-hint">Following shows quizzes from creators, topics, and exams you follow.{" "}
              <Link href="/topics">Explore topics</Link>.
            </p>
          </div>
          {quizId ? (
            <p className="feed-hint" role="status">
              Showing the shared quiz only.{" "}
              <button
                className="feed-inline-button"
                type="button"
                onClick={() => {
                  setQuizId("");
                  updatePracticeUrl(cycleId, nodeId, "");
                }}
              >
                Show all quizzes
              </button>
            </p>
          ) : null}
          <div className="practice-selectors">
            <label>
              Exam cycle
              <select value={cycleId} onChange={(event) => {
                setCycleId(event.target.value);
                setNodeId("");
                setTopicNotice("");
                setFeedError("");
                setMoreError(false);
                updatePracticeUrl(event.target.value, "");
              }}>
                <option value="">All practice</option>
                {examChoices.map((exam) => <option key={exam.id} value={exam.id}>{exam.title}</option>)}
              </select>
            </label>
            {currentSyllabus ? (
              <label>
                Topic
                <select value={nodeId} onChange={(event) => {
                  setNodeId(event.target.value);
                  setTopicNotice("");
                  updatePracticeUrl(cycleId, event.target.value);
                }}>
                  <option value="">All available topics</option>
                  {topicOptions(currentSyllabus.nodes).map((topic) =>
                    <option key={topic.id} value={topic.id}>{topic.label}</option>)}
                </select>
              </label>
            ) : null}
          </div>
          {examError ? (
            <div className="feed-message" role="alert">
              <p>{examError}</p>
              <button type="button" onClick={() => setExamRetry((value) => value + 1)}>Retry</button>
            </div>
          ) : null}
          {cycleId && !syllabusReady && !syllabusError ? (
            <p className="feed-hint" role="status">Loading exam topics...</p>
          ) : null}
          {cycleId && syllabusError ? (
            <div className="feed-message" role="alert">
              <p>{syllabusError}</p>
              <button type="button" onClick={() => setSyllabusRetry((value) => value + 1)}>Retry</button>
            </div>
          ) : null}
          {cycleId && syllabusReady && !currentSyllabus ? (
            <p className="feed-hint">No reviewed syllabus is available for this cycle yet.</p>
          ) : null}
          {currentSyllabus ? (
            <p className="feed-hint">
              {currentSyllabus.isComplete ? "Syllabus" : "Partial pilot"}: {currentSyllabus.scope}.{" "}
              <a href={currentSyllabus.sourceUrl} target="_blank" rel="noopener noreferrer">Check the official syllabus for updates.</a>
            </p>
          ) : null}
          {topicNotice ? <p className="feed-hint" role="status">{topicNotice}</p> : null}
          <div className="filter-list" aria-label="Filter practice questions">
            {filters.map((item) => (
              <button
                type="button"
                key={item.value}
                aria-pressed={effectiveFilter === item.value}
                disabled={!user && item.value !== "all"}
                onClick={() => setFilter(item.value)}
              >
                {item.label}
              </button>
            ))}
          </div>
          {!user && !loading ? (
            <p className="feed-hint"><Link href="/signin">Sign in</Link> to answer and filter your progress.</p>
          ) : null}
          {effectiveFilter === "incorrect" ? (
            <p className="feed-hint">Review incorrect first answers. Revision attempts are not available yet.</p>
          ) : null}
          {user && !accountReady && account.uid === user.uid && account.error ? (
            <div className="feed-message" role="alert">
              <p>{account.error}</p>
              <button type="button" onClick={() => setAccountRetry((value) => value + 1)}>Retry</button>
            </div>
          ) : null}
          {loading || (accountReady && syllabusReady && (!cycleId || currentSyllabus) && feedLoading)
            || (user && !accountReady && (account.uid !== user.uid || !account.error)) ? (
            <p className="feed-message" role="status">Loading practice questions...</p>
          ) : null}
          {feedError ? (
            <div className="feed-message" role="alert">
              <p>{feedError}</p>
              <button type="button" onClick={() => moreError ? void loadMore() : setFeedRetry((value) => value + 1)}>
                Retry
              </button>
            </div>
          ) : null}
          {!feedLoading && visibleFeed?.items.length === 0 && !feedError ? (
            <p className="feed-message">{quizId
              ? "This quiz is unavailable or is no longer public."
              : effectiveScope === "following"
              ? "No quizzes match your followed creators, topics, exams, and filters yet. Explore topics or change filters."
              : effectiveFilter === "incorrect"
              ? "No incorrect first answers in this selection."
              : "No questions in this filter yet."}</p>
          ) : null}
          <div className="feed-list">
            {visibleFeed?.items.map((item) => {
              const { quiz, attempt } = item;
              return (
              <article aria-labelledby={`quiz-${quiz.id}`} className="question-card" key={quiz.id}>
                <div className="card-topline">
                  <span className="topic-label">{quiz.isDemo ? "SAMPLE QUESTION" : "PRACTICE"}</span>
                  <span className="preview-label">{attempt ? "COMPLETED" : "UNATTEMPTED"}</span>
                </div>
                {quiz.authorId && quiz.authorLabel ? (
                  <p className="creator-byline">
                    By <Link href={`/creators/${quiz.authorId}`}>{quiz.authorLabel}</Link>
                  </p>
                ) : null}
                {item.topics.length || item.exams.length ? (
                  <div className="quiz-discovery-labels" aria-label="Quiz topics and exams">
                    {item.topics.map((topic) => (
                      <Link key={topic.slug} href={`/topics/${encodeURIComponent(topic.slug)}`}>
                        {topic.name}
                      </Link>
                    ))}
                    {item.exams.map((exam) => (
                      <Link key={exam.cycleId} href={`/?examCycleId=${exam.cycleId}#practice`}>
                        {exam.title}
                      </Link>
                    ))}
                  </div>
                ) : null}
                <h3 id={`quiz-${quiz.id}`}>{quiz.stem}</h3>
                <ol aria-label="Answer options" className="answer-list">
                  {quiz.options.map((option) => (
                    <li key={option.id}>
                      <button
                        type="button"
                        disabled={!user || !accountReady || Boolean(busyQuizId) || Boolean(attempt)}
                        aria-pressed={attempt?.selectedOptionId === option.id}
                        onClick={() => void submit(quiz, option.id)}
                      >
                        <span>{option.id.toUpperCase()}</span> {option.text}
                      </button>
                    </li>
                  ))}
                </ol>
                {attempt ? (
                  <p className="preview-note result-note" role="status">
                    <strong>{attempt.correct ? "Correct." : "Not quite."}</strong> {attempt.explanation}
                  </p>
                ) : quizErrors[quiz.id] ? (
                  <p className="preview-note auth-error" role="alert">{quizErrors[quiz.id]}</p>
                ) : (
                  <p className="preview-note">
                    {busyQuizId === quiz.id ? "Saving your answer..." : user
                      ? "Choose an answer to record your first attempt."
                      : "Sign in to record an answer."}
                  </p>
                )}
                <div className="filter-list" aria-label={`Quiz actions for ${quiz.stem}`}>
                  <button
                    type="button"
                    disabled={!user || Boolean(likeBusyId)}
                    aria-pressed={item.likedByMe}
                    onClick={() => void toggleLike(item)}
                  >
                    {likeBusyId === quiz.id ? "Saving..." : item.likedByMe ? "Unlike" : "Like"}
                    {" · "}{item.likeCount}
                  </button>
                  <button
                    type="button"
                    disabled={!user || Boolean(bookmarkBusyId)}
                    aria-pressed={item.bookmarkedByMe}
                    onClick={() => void toggleBookmark(item)}
                  >
                    {bookmarkBusyId === quiz.id
                      ? "Saving..." : item.bookmarkedByMe ? "Unsave" : "Save"}
                  </button>
                  <ShareQuizButton quizId={quiz.id} stem={quiz.stem} />
                </div>
                {likeErrors[quiz.id] ? (
                  <p className="preview-note auth-error" role="alert">{likeErrors[quiz.id]}</p>
                ) : !user ? (
                  <p className="preview-note">
                    <Link href="/signin">Sign in</Link> to like or save this quiz.
                  </p>
                ) : null}
                {bookmarkErrors[quiz.id] ? (
                  <p className="preview-note auth-error" role="alert">
                    {bookmarkErrors[quiz.id]}
                  </p>
                ) : null}
                <QuizComments
                  key={`${quiz.id}:${user?.uid ?? "anonymous"}`}
                  quizId={quiz.id}
                  attempted={Boolean(attempt)}
                  currentUserId={account.uid === user?.uid ? account.userId : ""}
                  commentCount={item.commentCount}
                />
              </article>
              );
            })}
          </div>
          {visibleFeed?.nextCursor ? (
            <button className="load-more" type="button" disabled={loadingMore} onClick={() => void loadMore()}>
              {loadingMore ? "Loading..." : "Load more questions"}
            </button>
          ) : null}
        </section>

        <aside id="dashboard" className="dashboard" aria-labelledby="dashboard-title">
          <p className="eyebrow">PRIVATE TO YOU</p>
          <h2 id="dashboard-title">Your progress</h2>
          {!user && !loading ? (
            <p><Link href="/signin">Sign in</Link> to see your progress.</p>
          ) : user && !accountReady && account.uid === user.uid && account.error ? (
            <p role="alert">{account.error}</p>
          ) : !cycleId && progressError ? (
            <div role="alert">
              <p>{progressError}</p>
              <button type="button" onClick={() => setProgressVersion((value) => value + 1)}>Retry</button>
            </div>
          ) : cycleId && !syllabusReady ? (
            <p>Exam topics must be loaded before progress is available.</p>
          ) : cycleId && !currentSyllabus ? (
            <p>No reviewed syllabus is available for this cycle yet.</p>
          ) : cycleId && examProgressError ? (
            <div role="alert">
              <p>{examProgressError}</p>
              <button type="button" onClick={() => {
                setSyllabusRetry((value) => value + 1);
                setProgressVersion((value) => value + 1);
              }}>Retry</button>
            </div>
          ) : cycleId && visibleExamProgress ? (
            <>
              <p>{visibleExamProgress.isComplete ? "Syllabus" : "Partial pilot"}: {visibleExamProgress.scope}</p>
              <p>
                Topics practised: {visibleExamProgress.coveredTopics} of {visibleExamProgress.eligibleTopics}
                {visibleExamProgress.isComplete ? "." : " in this pilot, not the full syllabus."}
              </p>
              <dl className="progress-stats">
                <div><dt>Answered</dt><dd>{visibleExamProgress.firstAttempts}</dd></div>
                <div><dt>Correct</dt><dd>{visibleExamProgress.correct}</dd></div>
                <div><dt>Accuracy</dt><dd>{visibleExamProgress.accuracyPercent === null ? "—" : `${visibleExamProgress.accuracyPercent}%`}</dd></div>
              </dl>
              <ul className="topic-progress">
                {visibleExamProgress.topics.map((topic) => (
                  <li key={topic.nodeId}>
                    <strong>{topic.title}</strong>: {topic.firstAttempts} answered, {topic.correct} correct
                    {" · "}{topic.mappedQuestions} available
                    {topic.firstAttempts > 0 && topic.firstAttempts < 5 ? " · small sample" : ""}
                  </li>
                ))}
              </ul>
              <p>
                {visibleExamProgress.firstAttempts > 0 && visibleExamProgress.firstAttempts < 5
                  ? "Small sample: fewer than five answers. " : ""}
                Counts are first attempts, not a measure of mastery.
              </p>
            </>
          ) : cycleId ? <p role="status">Loading exam progress...</p> : visibleProgress ? (
            <>
              <p>All-time first attempts, including sample questions.</p>
              <dl className="progress-stats">
                <div><dt>Answered</dt><dd>{visibleProgress.firstAttempts}</dd></div>
                <div><dt>Correct</dt><dd>{visibleProgress.correct}</dd></div>
                <div><dt>Accuracy</dt><dd>{visibleProgress.accuracyPercent === null ? "—" : `${visibleProgress.accuracyPercent}%`}</dd></div>
              </dl>
              {visibleProgress.firstAttemptAt && visibleProgress.lastAttemptAt ? (
                <p className="progress-period">
                  {new Date(visibleProgress.firstAttemptAt).toLocaleDateString()} – {new Date(visibleProgress.lastAttemptAt).toLocaleDateString()}
                </p>
              ) : <p>Answer a question to start tracking your progress.</p>}
            </>
          ) : <p role="status">Loading your progress...</p>}
        </aside>
      </div>
      <footer className="footer">
        <span>Social Quiz · Development preview</span>
        <span>Learn something new today.</span>
      </footer>
    </main>
  );
}
