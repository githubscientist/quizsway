"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { SiteHeader } from "../../components/site-header";
import { durationText, points, type MockAttempt, type MockSummary } from "../../components/timed-mock-types";
import { useFirebaseAuth } from "../../providers/firebase-auth";

type MockState = {
  owner: string | null;
  mock: MockSummary;
  attempt: MockAttempt | null;
  receivedAt: number;
};
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;

export function MockPractice({ mockId }: { mockId: string }) {
  const { user, loading } = useFirebaseAuth();
  const [state, setState] = useState<MockState | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmSubmit, setConfirmSubmit] = useState(false);
  const [tick, setTick] = useState(0);
  const busyRef = useRef(false);
  const requestVersion = useRef(0);
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.uid ?? null;
  const owner = user?.uid ?? null;
  const visible = !loading && state?.owner === owner ? state : null;
  const attempt = visible?.attempt ?? null;
  const remaining = attempt && visible
    ? Math.max(0, Math.ceil((
      Date.parse(attempt.deadlineAt) - Date.parse(attempt.serverTime)
      - Math.max(0, tick - visible.receivedAt)
    ) / 1000))
    : 0;

  const load = useCallback(async (signal?: AbortSignal) => {
    const uid = user?.uid ?? null;
    const version = ++requestVersion.current;
    try {
      if (!API_BASE_URL) throw new Error("The practice service is not configured.");
      let existing: MockAttempt | null = null;
      if (user) {
        const headers = { Authorization: `Bearer ${await user.getIdToken()}` };
        const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, {
          method: "POST", headers, signal,
        });
        if (!bootstrap.ok) throw new Error("Could not load your account.");
        const response = await fetch(`${API_BASE_URL}/timed-mocks/${mockId}/attempt`, {
          headers, signal, cache: "no-store",
        });
        if (response.status !== 404 && !response.ok) throw new Error("Could not load your attempt.");
        if (response.ok) existing = (await response.json()) as MockAttempt;
      }
      let mock = existing?.mock;
      if (!mock) {
        const response = await fetch(`${API_BASE_URL}/timed-mocks/${mockId}`, {
          signal, cache: "no-store",
        });
        if (!response.ok) throw new Error("This timed mock is unavailable.");
        mock = (await response.json()) as MockSummary;
      }
      if (!signal?.aborted && currentUser.current === uid && requestVersion.current === version) {
        const receivedAt = performance.now();
        setState({ owner: uid, mock, attempt: existing, receivedAt });
        setTick(receivedAt);
        setError("");
      }
    } catch (reason) {
      if (!signal?.aborted && currentUser.current === uid && requestVersion.current === version) {
        setError(reason instanceof Error ? reason.message : "Could not load the mock.");
      }
    }
  }, [mockId, user]);

  useEffect(() => {
    if (loading) return;
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, loading]);

  useEffect(() => {
    if (!attempt || attempt.status !== "IN_PROGRESS") return;
    const timer = window.setInterval(() => setTick(performance.now()), 1000);
    return () => window.clearInterval(timer);
  }, [attempt]);

  useEffect(() => {
    if (!attempt || attempt.status !== "IN_PROGRESS" || !visible || busy) return;
    const delay = Math.max(0, Date.parse(attempt.deadlineAt) - Date.parse(attempt.serverTime)
      - (performance.now() - visible.receivedAt));
    const timer = window.setTimeout(() => {
      if (!busyRef.current) void load();
    }, delay);
    return () => window.clearTimeout(timer);
  }, [attempt, visible, load, busy]);

  async function action(path: string, method: "POST" | "PUT", body?: object) {
    if (!user || !API_BASE_URL || busyRef.current) return;
    const uid = user.uid;
    const version = ++requestVersion.current;
    busyRef.current = true;
    setBusy(true);
    setError("");
    try {
      const token = await user.getIdToken();
      const response = await fetch(`${API_BASE_URL}/timed-mocks/${mockId}/attempt${path}`, {
        method,
        headers: {
          Authorization: `Bearer ${token}`,
          ...(body ? { "Content-Type": "application/json" } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
        cache: "no-store",
      });
      if (response.status === 409) throw new Error("The attempt changed elsewhere. Reload it.");
      if (!response.ok) throw new Error("Could not save your mock attempt. Reload and retry.");
      const data = (await response.json()) as MockAttempt;
      if (currentUser.current === uid && requestVersion.current === version) {
        const receivedAt = performance.now();
        setState({ owner: uid, mock: data.mock, attempt: data, receivedAt });
        setTick(receivedAt);
      }
    } catch (reason) {
      if (currentUser.current === uid && requestVersion.current === version) {
        setError(reason instanceof Error ? reason.message : "Could not save your attempt.");
      }
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  return <>
    <SiteHeader />
    <main className="page-shell">
      {error ? <p role="alert">{error}{" "}
        <button type="button" disabled={busy} onClick={() => void load()}>Reload</button>
      </p> : null}
      {busy ? <p role="status">Saving your attempt...</p> : null}
      {!visible && !error ? <p role="status">Loading timed mock...</p> : null}
      {visible ? <>
        <h1>{visible.mock.title}</h1>
        <p><Link href={`/exams/${visible.mock.cycleId}/mocks`}>Back to timed mocks</Link></p>
        <p>{visible.mock.questionCount} questions · {durationText(visible.mock.durationSeconds)} ·{" "}
          +{points(visible.mock.correctPoints)} / −{points(visible.mock.incorrectPenalty)} points.
          Unanswered questions receive zero points.</p>
        {!user ? <p><Link href="/signin">Sign in</Link> to start this mock.</p>
          : !attempt ? <>
            <p>One attempt only. The timer continues if you leave or reload. Saved answers are
              submitted when time expires. This is not a proctored exam.</p>
            <button type="button" disabled={busy || Boolean(error)}
              onClick={() => void action("", "POST")}>Start timed mock</button>
          </> : <>
            {attempt.status === "IN_PROGRESS" ? <>
              <p role="status">Time remaining: {Math.floor(remaining / 60)}:
                {String(remaining % 60).padStart(2, "0")}. Answers save as you select them.</p>
              <p>Submit when ready. Results and answers are released after submission or expiry.</p>
            </> : typeof attempt.score === "number" && typeof attempt.maximumScore === "number"
              ? <p role="status">Submitted. Score: {points(attempt.score)} /{" "}
                {points(attempt.maximumScore)} points.</p>
              : <p role="alert">Your score is unavailable. Reload the attempt.</p>}
            {attempt.questions.map((question) => {
              const correctOption = question.options.find(
                (option) => option.id === question.correctOptionId,
              );
              return <fieldset key={question.index}
              disabled={busy || Boolean(error) || remaining === 0 || attempt.status === "SUBMITTED"}>
              <legend>{question.index + 1}. {question.stem}</legend>
              {question.options.map((option) => <p key={option.id}><label>
                <input type="radio" name={`question-${question.index}`} value={option.id}
                  checked={question.selectedOptionId === option.id}
                  onChange={() => void action(`/answers/${question.index}`, "PUT", {
                    revision: attempt.revision, optionId: option.id, flagged: question.flagged,
                  })} />{" "}{option.text}
              </label></p>)}
              {attempt.status === "IN_PROGRESS" ? <>
                <button type="button" onClick={() => void action(`/answers/${question.index}`, "PUT", {
                  revision: attempt.revision, optionId: null, flagged: question.flagged,
                })}>Clear answer</button>{" "}
                <label><input type="checkbox" checked={question.flagged}
                  onChange={(event) => void action(`/answers/${question.index}`, "PUT", {
                    revision: attempt.revision, optionId: question.selectedOptionId ?? null,
                    flagged: event.target.checked,
                  })} /> Flag for review</label>
              </> : correctOption && question.explanation
                ? <p>Correct option: {correctOption.text}. {question.explanation}</p>
                : <p role="alert">Answer details are unavailable. Reload the attempt.</p>}
            </fieldset>;
            })}
            {attempt.status === "IN_PROGRESS" ? <div>
              {confirmSubmit ? <p>Submit your saved answers? You cannot change them afterward.{" "}
                <button type="button" disabled={busy || Boolean(error)}
                  onClick={() => void action("/submit", "POST")}>Confirm submission</button>{" "}
                <button type="button" disabled={busy} onClick={() => setConfirmSubmit(false)}>
                  Cancel
                </button>
              </p> : <p><button type="button" disabled={busy || Boolean(error)}
                onClick={() => setConfirmSubmit(true)}>Submit saved answers</button></p>}
            </div> : null}
          </>}
      </> : null}
    </main>
  </>;
}
