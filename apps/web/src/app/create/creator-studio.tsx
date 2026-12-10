"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { SiteHeader } from "../components/site-header";
import { useFirebaseAuth } from "../providers/firebase-auth";
import { CategoryPicker, type DraftExamMapping, type DraftTopic } from "./category-picker";

type Option = { id: string; text: string };
type CreatorDraft = {
  quizId: string;
  versionId: string;
  status: string;
  stem: string;
  options: Option[];
  correctOptionId: string | null;
  explanation: string | null;
  language: "en" | "ta";
  difficulty: "BEGINNER" | "INTERMEDIATE" | "ADVANCED" | null;
  sourceTitle: string | null;
  sourceUrl: string | null;
  rightsStatement: string | null;
  submittedAt: string | null;
  reviewedAt: string | null;
  reviewNotes: string | null;
  topics: DraftTopic[];
  examMappings: DraftExamMapping[];
};
type DraftForm = {
  stem: string;
  options: Option[];
  correctOptionId: string;
  explanation: string;
  language: "en" | "ta";
  difficulty: "BEGINNER" | "INTERMEDIATE" | "ADVANCED" | "";
  sourceTitle: string;
  sourceUrl: string;
  rightsStatement: string;
  topics: DraftTopic[];
  examMappings: DraftExamMapping[];
};
type DraftPayload = {
  stem: string;
  options: Option[];
  correctOptionId: string;
  explanation: string;
  language: "en" | "ta";
  difficulty: "BEGINNER" | "INTERMEDIATE" | "ADVANCED" | null;
  sourceTitle: string | null;
  sourceUrl: string | null;
  rightsStatement: string | null;
  topicIds: string[];
  examNodeIds: string[];
};

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;
const OPTION_IDS = ["a", "b", "c", "d"];
const EMPTY_FORM: DraftForm = {
  stem: "",
  options: OPTION_IDS.map((id) => ({ id, text: "" })),
  correctOptionId: "a",
  explanation: "",
  language: "en",
  difficulty: "BEGINNER",
  sourceTitle: "",
  sourceUrl: "",
  rightsStatement: "",
  topics: [],
  examMappings: [],
};

function formFromDraft(draft: CreatorDraft): DraftForm {
  return {
    stem: draft.stem,
    options: OPTION_IDS.map((id) => ({
      id,
      text: draft.options.find((option) => option.id === id)?.text ?? "",
    })),
    correctOptionId: draft.correctOptionId ?? "a",
    explanation: draft.explanation ?? "",
    language: draft.language,
    difficulty: draft.difficulty ?? "",
    sourceTitle: draft.sourceTitle ?? "",
    sourceUrl: draft.sourceUrl ?? "",
    rightsStatement: draft.rightsStatement ?? "",
    topics: draft.topics,
    examMappings: draft.examMappings,
  };
}

async function responseError(response: Response, fallback: string): Promise<Error> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") return new Error(body.detail);
    if (Array.isArray(body.detail)) {
      const messages = body.detail.flatMap((item: unknown) => {
        if (typeof item === "object" && item !== null && "msg" in item
          && typeof item.msg === "string") return [item.msg];
        return [];
      });
      if (messages.length) return new Error(messages.join(" "));
    }
  } catch {
    return new Error(fallback);
  }
  return new Error(fallback);
}

export function CreatorStudio() {
  const { user, loading } = useFirebaseAuth();
  const [drafts, setDrafts] = useState<CreatorDraft[] | null>(null);
  const [draftsLoading, setDraftsLoading] = useState(false);
  const [form, setForm] = useState<DraftForm>(EMPTY_FORM);
  const [activeQuizId, setActiveQuizId] = useState<string | null>(null);
  const [editorMode, setEditorMode] = useState<"new" | "edit" | "revise">("new");
  const [rightsAttested, setRightsAttested] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const currentUser = useRef<string | null>(null);
  currentUser.current = user?.uid ?? null;

  const loadDrafts = useCallback(async (signal?: AbortSignal) => {
    if (!user || !API_BASE_URL) return;
    const uid = user.uid;
    const headers = { Authorization: `Bearer ${await user.getIdToken()}` };
    const bootstrap = await fetch(`${API_BASE_URL}/me/bootstrap`, {
      method: "POST",
      headers,
      signal,
    });
    if (!bootstrap.ok) throw await responseError(bootstrap, "Could not load your account.");
    const response = await fetch(`${API_BASE_URL}/me/creator-drafts`, {
      headers,
      cache: "no-store",
      signal,
    });
    if (!response.ok) throw await responseError(response, "Could not load your quizzes.");
    const result = (await response.json()) as CreatorDraft[];
    if (!signal?.aborted && currentUser.current === uid) setDrafts(result);
  }, [user]);

  useEffect(() => {
    const controller = new AbortController();
    setDrafts(null);
    setError("");
    if (!user) {
      setDraftsLoading(false);
      return () => controller.abort();
    }
    setDraftsLoading(true);
    async function load() {
      try {
        if (!API_BASE_URL) throw new Error("The creator service is not configured.");
        await loadDrafts(controller.signal);
      } catch (caught) {
        if (!controller.signal.aborted) {
          setError(caught instanceof Error ? caught.message : "Could not load your quizzes.");
        }
      } finally {
        if (!controller.signal.aborted) setDraftsLoading(false);
      }
    }
    void load();
    return () => controller.abort();
  }, [loadDrafts, retry, user]);

  function resetEditor() {
    setForm(EMPTY_FORM);
    setActiveQuizId(null);
    setEditorMode("new");
    setRightsAttested(false);
    setNotice("");
  }

  function editDraft(draft: CreatorDraft, mode: "edit" | "revise") {
    setForm(formFromDraft(draft));
    setActiveQuizId(draft.quizId);
    setEditorMode(mode);
    setRightsAttested(false);
    setNotice("");
    setError("");
  }

  function payloadFromForm(): DraftPayload {
    const options = form.options.filter((option) => option.text.trim());
    const correctOptionId = options.some((option) => option.id === form.correctOptionId)
      ? form.correctOptionId
      : options[0]?.id ?? form.correctOptionId;
    return {
      stem: form.stem,
      options,
      correctOptionId,
      explanation: form.explanation,
      language: form.language,
      difficulty: form.difficulty || null,
      sourceTitle: form.sourceTitle.trim() || null,
      sourceUrl: form.sourceUrl.trim() || null,
      rightsStatement: form.rightsStatement.trim() || null,
      topicIds: form.topics.map((topic) => topic.id),
      examNodeIds: form.examMappings.map((mapping) => mapping.nodeId),
    };
  }

  async function persistDraft(): Promise<CreatorDraft> {
    if (!user || !API_BASE_URL) throw new Error("Sign in to save a quiz draft.");
    const uid = user.uid;
    const token = await user.getIdToken();
    const headers = {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    };
    const isRevision = editorMode === "revise" && activeQuizId;
    const path = isRevision
      ? `/me/creator-drafts/${activeQuizId}/revise`
      : activeQuizId
        ? `/me/creator-drafts/${activeQuizId}`
        : "/me/creator-drafts";
    const method = isRevision ? "POST" : activeQuizId ? "PUT" : "POST";
    const response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: JSON.stringify(payloadFromForm()),
    });
    if (!response.ok) throw await responseError(response, "Could not save your draft.");
    const saved = (await response.json()) as CreatorDraft;
    if (currentUser.current !== uid) throw new Error("Your account changed; please retry.");
    setActiveQuizId(saved.quizId);
    setEditorMode("edit");
    return saved;
  }

  async function saveDraft() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await persistDraft();
      setNotice("Draft saved privately.");
      try {
        await loadDrafts();
      } catch (caught) {
        setError(caught instanceof Error
          ? `Draft saved, but the list could not refresh: ${caught.message}`
          : "Draft saved, but the list could not refresh.");
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not save your draft.");
    } finally {
      setBusy(false);
    }
  }

  async function submitForReview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!rightsAttested) {
      setError("Confirm that you have the right to publish this question before submitting.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const saved = await persistDraft();
      if (!user || !API_BASE_URL) throw new Error("Sign in to submit a quiz.");
      const response = await fetch(
        `${API_BASE_URL}/me/creator-drafts/${saved.quizId}/submit`,
        {
          method: "POST",
          headers: {
            Authorization: `Bearer ${await user.getIdToken()}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({ rightsAttested: true }),
        },
      );
      if (!response.ok) throw await responseError(response, "Could not submit your quiz.");
      resetEditor();
      setNotice("Submitted for editorial review. It will stay private until approved.");
      try {
        await loadDrafts();
      } catch (caught) {
        setError(caught instanceof Error
          ? `Submitted successfully, but the list could not refresh: ${caught.message}`
          : "Submitted successfully, but the list could not refresh.");
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not submit your quiz.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="page-shell">
      <SiteHeader />
      <section className="exam-page creator-studio" aria-labelledby="creator-studio-title">
        <p className="eyebrow">CREATOR STUDIO</p>
        <h1 id="creator-studio-title">Write a quiz</h1>
        <p>
          Draft one multiple-choice question. Submissions stay private until a moderator
          reviews the answer, explanation, source, and rights statement.
        </p>
        {loading ? <p role="status">Loading account...</p> : !user ? (
          <p><Link className="exam-signin" href="/signin">Sign in to create a quiz</Link></p>
        ) : (
          <>
            {error ? <p className="feed-message" role="alert">{error}</p> : null}
            {notice ? <p className="creator-notice" role="status">{notice}</p> : null}
            {draftsLoading ? <p role="status">Loading your quizzes...</p> : null}
            <section className="creator-studio-layout" aria-label="Quiz drafts and editor">
              <form
                className="creator-studio-form"
                onSubmit={(event) => void submitForReview(event)}
              >
                <h2>{editorMode === "revise" ? "Revise rejected quiz" : activeQuizId ? "Edit draft" : "New draft"}</h2>
                {editorMode === "revise" && activeQuizId ? (
                  <p className="creator-review-note">
                    Previous review: {drafts?.find((draft) => draft.quizId === activeQuizId)?.reviewNotes}
                  </p>
                ) : null}
                <label htmlFor="creator-stem">Question</label>
                <textarea
                  id="creator-stem"
                  required
                  minLength={10}
                  maxLength={2000}
                  value={form.stem}
                  onChange={(event) => setForm({ ...form, stem: event.target.value })}
                />
                <fieldset className="creator-option-fieldset">
                  <legend>Answer options (at least two)</legend>
                  {form.options.map((option, index) => (
                    <label className="creator-option-row" key={option.id}>
                      <span>Option {index + 1}</span>
                      <input
                        required={index < 2}
                        maxLength={500}
                        value={option.text}
                        onChange={(event) => setForm({
                          ...form,
                          options: form.options.map((item) => item.id === option.id
                            ? { ...item, text: event.target.value }
                            : item),
                        })}
                      />
                    </label>
                  ))}
                </fieldset>
                <label htmlFor="creator-answer">Correct answer</label>
                <select
                  id="creator-answer"
                  value={form.correctOptionId}
                  onChange={(event) => setForm({ ...form, correctOptionId: event.target.value })}
                >
                  {form.options.map((option, index) => (
                    <option disabled={!option.text.trim()} key={option.id} value={option.id}>
                      Option {index + 1}{option.text.trim() ? `: ${option.text}` : ""}
                    </option>
                  ))}
                </select>
                <label htmlFor="creator-explanation">Explanation</label>
                <textarea
                  id="creator-explanation"
                  required
                  maxLength={3000}
                  value={form.explanation}
                  onChange={(event) => setForm({ ...form, explanation: event.target.value })}
                />
                <div className="creator-form-grid">
                  <label>
                    Language
                    <select
                      value={form.language}
                      onChange={(event) => setForm({
                        ...form,
                        language: event.target.value as DraftForm["language"],
                      })}
                    >
                      <option value="en">English</option>
                      <option value="ta">Tamil</option>
                    </select>
                  </label>
                  <label>
                    Difficulty
                    <select
                      value={form.difficulty}
                      onChange={(event) => setForm({
                        ...form,
                        difficulty: event.target.value as DraftForm["difficulty"],
                      })}
                    >
                      <option value="">Not set</option>
                      <option value="BEGINNER">Beginner</option>
                      <option value="INTERMEDIATE">Intermediate</option>
                      <option value="ADVANCED">Advanced</option>
                    </select>
                  </label>
                </div>
                <label htmlFor="creator-source-title">Source title (optional)</label>
                <input
                  id="creator-source-title"
                  maxLength={300}
                  value={form.sourceTitle}
                  onChange={(event) => setForm({ ...form, sourceTitle: event.target.value })}
                />
                <label htmlFor="creator-source-url">Source URL (HTTPS only)</label>
                <input
                  id="creator-source-url"
                  type="url"
                  value={form.sourceUrl}
                  onChange={(event) => setForm({ ...form, sourceUrl: event.target.value })}
                />
                <label htmlFor="creator-rights">Rights and attribution statement</label>
                <textarea
                  id="creator-rights"
                  required
                  minLength={8}
                  maxLength={1000}
                  value={form.rightsStatement}
                  onChange={(event) => setForm({ ...form, rightsStatement: event.target.value })}
                />
                <CategoryPicker topics={form.topics} examMappings={form.examMappings}
                  onTopicsChange={(topics) => setForm((previous) => ({ ...previous, topics }))}
                  onExamMappingsChange={(examMappings) => setForm((previous) => ({
                    ...previous, examMappings,
                  }))} />
                <label className="creator-attestation">
                  <input
                    type="checkbox"
                    checked={rightsAttested}
                    onChange={(event) => setRightsAttested(event.target.checked)}
                  />
                  I created this question or have permission to publish it.
                </label>
                <div className="creator-form-actions">
                  <button disabled={busy} type="button" onClick={() => void saveDraft()}>
                    {busy ? "Saving..." : "Save draft"}
                  </button>
                  <button
                    disabled={busy}
                    type="submit"
                  >
                    {busy ? "Submitting..." : "Submit for review"}
                  </button>
                  {activeQuizId ? (
                    <button className="creator-secondary-button" disabled={busy} type="button"
                      onClick={resetEditor}>
                      Cancel
                    </button>
                  ) : null}
                </div>
              </form>

              <section className="creator-draft-list" aria-labelledby="my-quizzes-title">
                <h2 id="my-quizzes-title">My quizzes</h2>
                {drafts?.length === 0 ? <p>No drafts or submissions yet.</p> : null}
                {drafts?.map((draft) => (
                  <article className="creator-draft-card" key={draft.quizId}>
                    <div className="creator-draft-heading">
                      <span className="preview-label">{draft.status}</span>
                      <span>{draft.language.toUpperCase()}</span>
                    </div>
                    <h3>{draft.stem}</h3>
                    {draft.reviewNotes ? (
                      <p className="creator-review-note">Review note: {draft.reviewNotes}</p>
                    ) : null}
                    {draft.status === "DRAFT" ? (
                      <button className="creator-secondary-button" type="button"
                        disabled={busy} onClick={() => editDraft(draft, "edit")}>
                        Edit draft
                      </button>
                    ) : null}
                    {draft.status === "REJECTED" ? (
                      <button className="creator-secondary-button" type="button"
                        disabled={busy} onClick={() => editDraft(draft, "revise")}>
                        Create revision
                      </button>
                    ) : null}
                  </article>
                ))}
                {error ? (
                  <button className="creator-secondary-button" type="button"
                    onClick={() => setRetry((value) => value + 1)}>
                    Retry loading
                  </button>
                ) : null}
              </section>
            </section>
            <p className="creator-preview-note">
              Approval publishes the quiz immediately. Scheduling, withdrawal, and
              corrections are not available yet.
            </p>
          </>
        )}
      </section>
    </main>
  );
}
