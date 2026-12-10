"use client";

import Link from "next/link";
import { useRef, useState, type FormEvent } from "react";
import { SiteHeader } from "../../../../components/site-header";
import { useFirebaseAuth } from "../../../../providers/firebase-auth";

type Question = { stem: string; options: string[]; correct: string; explanation: string };
const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;
const optionIds = ["a", "b", "c", "d"];

function blankQuestion(): Question {
  return { stem: "", options: ["", "", "", ""], correct: "a", explanation: "" };
}

function pointUnits(value: string): number | null {
  const match = /^(\d+)(?:\.(\d{1,2}))?$/.exec(value);
  if (!match) return null;
  const result = Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
  return Number.isSafeInteger(result) && result <= 100000 ? result : null;
}

export function MockEditor({ cycleId }: { cycleId: string }) {
  const { user, loading } = useFirebaseAuth();
  const [title, setTitle] = useState("");
  const [minutes, setMinutes] = useState("30");
  const [correctPoints, setCorrectPoints] = useState("1");
  const [penalty, setPenalty] = useState("0");
  const [rights, setRights] = useState(false);
  const [questions, setQuestions] = useState<Question[]>([blankQuestion(), blankQuestion()]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [publishedId, setPublishedId] = useState("");
  const requestId = useRef<string | null>(null);

  function updateQuestion(index: number, patch: Partial<Question>) {
    requestId.current = null;
    setQuestions((previous) => previous.map((question, current) => (
      current === index ? { ...question, ...patch } : question
    )));
  }

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!user || !API_BASE_URL || busy) return;
    const correct = pointUnits(correctPoints);
    const incorrect = pointUnits(penalty);
    const duration = Number(minutes);
    if (correct === null || correct === 0 || incorrect === null
      || !Number.isInteger(duration) || duration < 1 || duration > 240) {
      setError("Enter 1–240 minutes and valid points with at most two decimal places.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const token = await user.getIdToken();
      const headers = { Authorization: `Bearer ${token}` };
      const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, { method: "POST", headers });
      if (!bootstrap.ok) throw new Error("Could not load your account.");
      requestId.current ??= crypto.randomUUID();
      const response = await fetch(`${API_BASE_URL}/admin/timed-mocks`, {
        method: "POST",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({
          requestId: requestId.current, cycleId, title, durationSeconds: duration * 60,
          correctPoints: correct, incorrectPenalty: incorrect, rightsAttested: rights,
          questions: questions.map((question) => ({
            stem: question.stem, correctOptionId: question.correct,
            explanation: question.explanation,
            options: question.options.map((text, index) => ({ id: optionIds[index], text })),
          })),
        }),
      });
      if (response.status === 403) throw new Error("Moderator access is required.");
      if (response.status === 404) throw new Error("Timed mocks are unavailable for this exam.");
      if (response.status === 422) throw new Error("Check the questions, scoring and rights confirmation.");
      if (!response.ok) throw new Error("Could not publish the mock.");
      const result = (await response.json()) as { id: string };
      setPublishedId(result.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not publish the mock.");
    } finally {
      setBusy(false);
    }
  }

  return <>
    <SiteHeader />
    <main className="page-shell">
      <h1>Publish a timed mock</h1>
      <p>Moderator access is required. Enter original or properly licensed questions.
        The mock cannot be edited after publication. Results and answers are released
        after each learner submits or their time expires.</p>
      <p><Link href={`/exams/${encodeURIComponent(cycleId)}/mocks`}>Back to timed mocks</Link></p>
      {loading ? <p role="status">Loading account...</p> : !user ? (
        <p><Link href="/signin">Sign in</Link> to publish a mock.</p>
      ) : publishedId ? (
        <p role="status">Mock published.{" "}
          <Link href={`/timed-mocks/${publishedId}`}>View mock</Link>
        </p>
      ) : <form onSubmit={publish}>
        <fieldset disabled={busy}>
          <legend>Mock details</legend>
          <p><label>Title{" "}
            <input required maxLength={200} value={title} onChange={(event) => {
              requestId.current = null;
              setTitle(event.target.value);
            }} />
          </label></p>
          <p><label>Duration in minutes{" "}
            <input type="number" min="1" max="240" required value={minutes} onChange={(event) => {
              requestId.current = null;
              setMinutes(event.target.value);
            }} />
          </label></p>
          <p><label>Points per correct answer{" "}
            <input type="number" min="0.01" max="1000" step="0.01" required value={correctPoints}
              onChange={(event) => {
                requestId.current = null;
                setCorrectPoints(event.target.value);
              }} />
          </label></p>
          <p><label>Points deducted per incorrect answer{" "}
            <input type="number" min="0" max="1000" step="0.01" required value={penalty}
              onChange={(event) => {
                requestId.current = null;
                setPenalty(event.target.value);
              }} />
          </label></p>
          {questions.map((question, index) => <fieldset key={index}>
            <legend>Question {index + 1}</legend>
            <p><label>Question text{" "}
              <textarea required minLength={10} maxLength={2000} value={question.stem}
                onChange={(event) => updateQuestion(index, { stem: event.target.value })} />
            </label></p>
            {question.options.map((option, optionIndex) => <p key={optionIds[optionIndex]}>
              <label>Option {optionIds[optionIndex].toUpperCase()}{" "}
                <input required maxLength={500} value={option} onChange={(event) => {
                  const options = [...question.options];
                  options[optionIndex] = event.target.value;
                  updateQuestion(index, { options });
                }} />
              </label>
            </p>)}
            <p><label>Correct option{" "}
              <select value={question.correct}
                onChange={(event) => updateQuestion(index, { correct: event.target.value })}>
                {optionIds.map((id) => <option key={id} value={id}>{id.toUpperCase()}</option>)}
              </select>
            </label></p>
            <p><label>Explanation{" "}
              <textarea required maxLength={3000} value={question.explanation}
                onChange={(event) => updateQuestion(index, { explanation: event.target.value })} />
            </label></p>
            {questions.length > 2 ? <button type="button" onClick={() => {
              requestId.current = null;
              setQuestions((previous) => previous.filter((_, current) => current !== index));
            }}>Remove question {index + 1}</button> : null}
          </fieldset>)}
          <p><button type="button" disabled={questions.length >= 100} onClick={() => {
            requestId.current = null;
            setQuestions((previous) => [...previous, blankQuestion()]);
          }}>Add question</button></p>
          <p><label>
            <input type="checkbox" required checked={rights} onChange={(event) => {
              requestId.current = null;
              setRights(event.target.checked);
            }} />{" "}I confirm these questions are original or properly licensed for publication.
          </label></p>
          <button type="submit">{busy ? "Publishing..." : "Publish mock"}</button>
        </fieldset>
        {error ? <p role="alert">{error}</p> : null}
      </form>}
    </main>
  </>;
}
