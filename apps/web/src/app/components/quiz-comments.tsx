"use client";

import Link from "next/link";
import { FormEvent, useEffect, useRef, useState } from "react";
import { useFirebaseAuth } from "../providers/firebase-auth";
import { prepareCommentRetry } from "./comment-retry";
import { responseError } from "./response-error";

type QuizComment = {
  id: number;
  quizId: string;
  authorId: string;
  authorLabel: string;
  parentId: number | null;
  body: string | null;
  status: string;
  editRevision: number;
};

type CommentPage = { items: QuizComment[]; nextCursor: string | null };
type Guidelines = { version: string; guidelines: string[] };
type ReportTarget = "QUIZ" | "COMMENT" | "USER";
type ReportReason = "ABUSE" | "SPAM" | "PRIVACY" | "MISLEADING" | "OTHER";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL;
const reportReasons: Array<{ value: ReportReason; label: string }> = [
  { value: "ABUSE", label: "Abuse or harassment" },
  { value: "SPAM", label: "Spam" },
  { value: "PRIVACY", label: "Private information" },
  { value: "MISLEADING", label: "Misleading content" },
  { value: "OTHER", label: "Other" },
];

export function QuizComments({
  quizId,
  attempted,
  currentUserId,
  commentCount,
}: {
  quizId: string;
  attempted: boolean;
  currentUserId: string;
  commentCount: number;
}) {
  const { user } = useFirebaseAuth();
  const [count, setCount] = useState(commentCount);
  const [comments, setComments] = useState<QuizComment[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [commentsLoading, setCommentsLoading] = useState(false);
  const [commentsError, setCommentsError] = useState("");
  const [commentsRefresh, setCommentsRefresh] = useState(0);
  const [acceptedGuidelines, setAcceptedGuidelines] = useState<boolean | null>(null);
  const [guidelines, setGuidelines] = useState<Guidelines | null>(null);
  const [guidelinesError, setGuidelinesError] = useState("");
  const [blockedUserIds, setBlockedUserIds] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [replyTo, setReplyTo] = useState<QuizComment | null>(null);
  const [editing, setEditing] = useState<QuizComment | null>(null);
  const [editDraft, setEditDraft] = useState("");
  const [reason, setReason] = useState<ReportReason>("OTHER");
  const [busyAction, setBusyAction] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [canDiscardPending, setCanDiscardPending] = useState(false);
  const postingComment = useRef(false);

  useEffect(() => setCount(commentCount), [commentCount]);

  useEffect(() => {
    if (!attempted || !user || !currentUserId) {
      setComments([]);
      setNextCursor(null);
      setCommentsError("");
      setCommentsLoading(false);
      return;
    }

    const controller = new AbortController();
    const activeUser = user;
    setCommentsLoading(true);
    setCommentsError("");

    async function loadComments() {
      try {
        if (!API_BASE_URL) throw new Error("The discussion service is not configured.");
        const token = await activeUser.getIdToken();
        const response = await fetch(`${API_BASE_URL}/quizzes/${quizId}/comments`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
          cache: "no-store",
        });
        if (!response.ok) {
          throw new Error(await responseError(response, "Could not load comments."));
        }
        const page = (await response.json()) as CommentPage;
        if (!controller.signal.aborted) {
          setComments(page.items);
          setNextCursor(page.nextCursor);
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setCommentsError(error instanceof Error ? error.message : "Could not load comments.");
        }
      } finally {
        if (!controller.signal.aborted) setCommentsLoading(false);
      }
    }

    void loadComments();
    return () => controller.abort();
  }, [quizId, attempted, user, currentUserId, commentsRefresh]);

  useEffect(() => {
    if (!attempted || !user || !currentUserId) {
      setAcceptedGuidelines(null);
      setGuidelines(null);
      setGuidelinesError("");
      setBlockedUserIds([]);
      return;
    }

    const controller = new AbortController();
    const activeUser = user;

    async function loadSafetySettings() {
      try {
        if (!API_BASE_URL) throw new Error("The discussion service is not configured.");
        const token = await activeUser.getIdToken();
        const headers = { Authorization: `Bearer ${token}` };
        const [acceptanceResponse, blocksResponse] = await Promise.all([
          fetch(`${API_BASE_URL}/me/community-guidelines`, {
            headers, signal: controller.signal, cache: "no-store",
          }),
          fetch(`${API_BASE_URL}/me/blocks`, {
            headers, signal: controller.signal, cache: "no-store",
          }),
        ]);
        if (!acceptanceResponse.ok) {
          throw new Error(await responseError(acceptanceResponse, "Could not check the guidelines."));
        }
        if (!blocksResponse.ok) {
          throw new Error(await responseError(blocksResponse, "Could not load blocked learners."));
        }
        const acceptance = (await acceptanceResponse.json()) as { accepted: boolean };
        const blockIds = (await blocksResponse.json()) as string[];
        if (controller.signal.aborted) return;
        setAcceptedGuidelines(acceptance.accepted);
        setBlockedUserIds(blockIds);
        if (!acceptance.accepted) {
          const guidelinesResponse = await fetch(`${API_BASE_URL}/community-guidelines`, {
            signal: controller.signal, cache: "no-store",
          });
          if (!guidelinesResponse.ok) {
            throw new Error("Could not load the community guidelines.");
          }
          const data = (await guidelinesResponse.json()) as Guidelines;
          if (!controller.signal.aborted) setGuidelines(data);
        }
      } catch (error) {
        if (!controller.signal.aborted) {
          setGuidelinesError(error instanceof Error
            ? error.message : "Could not load comment safety settings.");
        }
      }
    }

    void loadSafetySettings();
    return () => controller.abort();
  }, [attempted, user, currentUserId]);

  useEffect(() => {
    if (!user) return;
    const activeUser = user;
    function handleGuidelinesAccepted(event: Event) {
      const { uid } = (event as CustomEvent<{ uid: string }>).detail;
      if (uid === activeUser.uid) {
        setAcceptedGuidelines(true);
        setGuidelines(null);
      }
    }
    window.addEventListener("quizsway:community-guidelines-accepted", handleGuidelinesAccepted);
    return () => window.removeEventListener(
      "quizsway:community-guidelines-accepted", handleGuidelinesAccepted,
    );
  }, [user]);

  async function authHeaders(json = false) {
    if (!user) throw new Error("Sign in to use discussion controls.");
    const headers: Record<string, string> = {
      Authorization: `Bearer ${await user.getIdToken()}`,
    };
    if (json) headers["Content-Type"] = "application/json";
    return headers;
  }

  async function submitComment(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!user || !currentUserId || !API_BASE_URL || !acceptedGuidelines || postingComment.current) {
      return;
    }
    postingComment.current = true;
    setBusyAction("comment");
    setActionError("");
    setNotice("");
    try {
      const body = draft.trim();
      const parentId = replyTo?.id ?? null;
      const storageKey = `quizsway:pending-comment:${currentUserId}:${quizId}`;
      if (sessionStorage.getItem(storageKey) !== null) setCanDiscardPending(true);
      const key = await prepareCommentRetry(sessionStorage, storageKey, quizId, parentId, body);
      setCanDiscardPending(true);
      const response = await fetch(`${API_BASE_URL}/quizzes/${quizId}/comments`, {
        method: "POST",
        headers: await authHeaders(true),
        body: JSON.stringify({
          body,
          ...(parentId !== null ? { parentId } : {}),
          idempotencyKey: key,
        }),
      });
      if (!response.ok) throw new Error(await responseError(response, "Could not post your comment."));
      sessionStorage.removeItem(storageKey);
      setCanDiscardPending(false);
      setDraft("");
      setReplyTo(null);
      setCommentsRefresh((value) => value + 1);
      setNotice(response.status === 200 ? "Your comment was already posted." : "Comment posted.");
      try {
        const countResponse = await fetch(`${API_BASE_URL}/quizzes/${quizId}/comments/count`, {
          cache: "no-store",
        });
        if (!countResponse.ok) throw new Error("Could not refresh the comment count.");
        const data = (await countResponse.json()) as { count: number };
        setCount(data.count);
      } catch {
        setActionError("Your comment was saved, but the comment count could not be refreshed.");
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : "Could not post your comment.";
      setActionError(`${message} If the response was lost, retry the same text in this tab.`);
    } finally {
      postingComment.current = false;
      setBusyAction("");
    }
  }

  function discardCommentRetry() {
    try {
      sessionStorage.removeItem(`quizsway:pending-comment:${currentUserId}:${quizId}`);
      setCanDiscardPending(false);
      setActionError("");
      setNotice("The pending retry was discarded. Check the discussion before posting again.");
      setCommentsRefresh((value) => value + 1);
    } catch {
      setActionError("Could not discard the saved comment retry.");
    }
  }

  async function acceptGuidelines() {
    if (!API_BASE_URL || !user) return;
    setBusyAction("guidelines");
    setActionError("");
    try {
      const response = await fetch(`${API_BASE_URL}/me/community-guidelines/accept`, {
        method: "POST",
        headers: await authHeaders(),
      });
      if (!response.ok) throw new Error(await responseError(response, "Could not accept the guidelines."));
      setAcceptedGuidelines(true);
      window.dispatchEvent(new CustomEvent("quizsway:community-guidelines-accepted", {
        detail: { uid: user.uid },
      }));
      setNotice("Guidelines accepted. You can now join the discussion.");
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Could not accept the guidelines.");
    } finally {
      setBusyAction("");
    }
  }

  async function report(targetType: ReportTarget, targetId: string) {
    if (!API_BASE_URL) return;
    setBusyAction(`report-${targetType}-${targetId}`);
    setActionError("");
    setNotice("");
    try {
      const response = await fetch(`${API_BASE_URL}/reports`, {
        method: "POST",
        headers: await authHeaders(true),
        body: JSON.stringify({ targetType, targetId, reason }),
      });
      if (!response.ok) throw new Error(await responseError(response, "Could not submit the report."));
      setNotice("Report received. Thank you for helping keep the community safe.");
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Could not submit the report.");
    } finally {
      setBusyAction("");
    }
  }

  async function toggleBlock(authorId: string) {
    if (!API_BASE_URL) return;
    const isBlocked = blockedUserIds.includes(authorId);
    setBusyAction(`block-${authorId}`);
    setActionError("");
    setNotice("");
    try {
      const response = await fetch(`${API_BASE_URL}/users/${authorId}/block`, {
        method: isBlocked ? "DELETE" : "PUT",
        headers: await authHeaders(),
      });
      if (!response.ok) throw new Error(await responseError(response, "Could not update blocked learners."));
      setBlockedUserIds((previous) => isBlocked
        ? previous.filter((id) => id !== authorId)
        : [...previous, authorId]);
      setCommentsRefresh((value) => value + 1);
      setNotice(isBlocked ? "Learner unblocked." : "Learner blocked; their comments are hidden from you.");
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Could not update blocked learners.");
    } finally {
      setBusyAction("");
    }
  }

  async function saveEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editing || !API_BASE_URL) return;
    setBusyAction(`edit-${editing.id}`);
    setActionError("");
    setNotice("");
    try {
      if (!Number.isSafeInteger(editing.editRevision) || editing.editRevision < 0) {
        throw new Error("Cannot safely edit this comment. Reload after the service is updated.");
      }
      const response = await fetch(`${API_BASE_URL}/comments/${editing.id}`, {
        method: "PATCH",
        headers: await authHeaders(true),
        body: JSON.stringify({ body: editDraft, expectedRevision: editing.editRevision }),
      });
      if (response.status === 409) {
        throw new Error(
          "This comment changed elsewhere. Copy your changes, then reload to review the latest version.",
        );
      }
      if (!response.ok) throw new Error(await responseError(response, "Could not update your comment."));
      const updated = (await response.json()) as QuizComment;
      setComments((previous) => previous.map((item) => item.id === updated.id ? updated : item));
      setEditing(null);
      setNotice("Comment updated.");
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Could not update your comment.");
    } finally {
      setBusyAction("");
    }
  }

  async function deleteComment(commentId: number) {
    if (!API_BASE_URL) return;
    setBusyAction(`delete-${commentId}`);
    setActionError("");
    try {
      const response = await fetch(`${API_BASE_URL}/comments/${commentId}`, {
        method: "DELETE",
        headers: await authHeaders(),
      });
      if (!response.ok) throw new Error(await responseError(response, "Could not delete your comment."));
      setCount((value) => Math.max(0, value - 1));
      setCommentsRefresh((value) => value + 1);
      setNotice("Comment deleted.");
    } catch (error) {
      setActionError(error instanceof Error ? error.message : "Could not delete your comment.");
    } finally {
      setBusyAction("");
    }
  }

  async function loadMore() {
    if (!user || !API_BASE_URL || !nextCursor || commentsLoading) return;
    setCommentsLoading(true);
    setCommentsError("");
    try {
      const query = new URLSearchParams({ cursor: nextCursor });
      const response = await fetch(
        `${API_BASE_URL}/quizzes/${quizId}/comments?${query}`,
        { headers: await authHeaders(), cache: "no-store" },
      );
      if (!response.ok) throw new Error(await responseError(response, "Could not load more comments."));
      const page = (await response.json()) as CommentPage;
      setComments((previous) => [...previous, ...page.items]);
      setNextCursor(page.nextCursor);
    } catch (error) {
      setCommentsError(error instanceof Error ? error.message : "Could not load more comments.");
    } finally {
      setCommentsLoading(false);
    }
  }

  return (
    <section className="quiz-discussion" aria-label="Quiz discussion">
      <div className="discussion-heading">
        <h4>Discussion</h4>
        <span>{count}</span>
      </div>
      {!user ? (
        <p className="discussion-hint">
          {attempted
            ? <> <Link href="/signin">Sign in</Link> to join the discussion or report content.</>
            : <>Answer to unlock comments. <Link href="/signin">Sign in</Link> to report this quiz.</>}
        </p>
      ) : null}
      {user && !attempted ? (
        <p className="discussion-hint">Answer this quiz to unlock comment text and replies.</p>
      ) : null}
      {user && attempted && !currentUserId ? (
        <p className="discussion-hint" role="status">Loading your learner profile…</p>
      ) : null}
      {user && currentUserId ? (
        <div className="discussion-actions">
          <label>
            Report reason
            <select value={reason} onChange={(event) => setReason(event.target.value as ReportReason)}>
              {reportReasons.map((item) => (
                <option key={item.value} value={item.value}>{item.label}</option>
              ))}
            </select>
          </label>
          <button
            type="button"
            disabled={Boolean(busyAction)}
            onClick={() => void report("QUIZ", quizId)}
          >
            Report quiz
          </button>
        </div>
      ) : null}
      {user && currentUserId && blockedUserIds.length > 0 ? (
        <div className="blocked-learners">
          <p>Blocked learners</p>
          <ul>
            {blockedUserIds.map((id) => (
              <li key={id}>
                Learner-{id.replace(/-/g, "").slice(0, 6)}
                <button type="button" disabled={Boolean(busyAction)}
                  onClick={() => void toggleBlock(id)}>Unblock</button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {user && attempted && currentUserId ? (
        <>
          {guidelinesError ? <p className="auth-error" role="alert">{guidelinesError}</p> : null}
          {acceptedGuidelines === null && !guidelinesError ? (
            <p className="discussion-hint" role="status">Loading community guidelines…</p>
          ) : null}
          {acceptedGuidelines === false && guidelines ? (
            <div className="guidelines-box">
              <h5>Community guidelines</h5>
              <ul>
                {guidelines.guidelines.map((item) => <li key={item}>{item}</li>)}
              </ul>
              <button
                type="button"
                disabled={Boolean(busyAction)}
                onClick={() => void acceptGuidelines()}
              >
                {busyAction === "guidelines" ? "Saving…" : "Accept guidelines"}
              </button>
            </div>
          ) : null}
          {acceptedGuidelines ? (
            <form className="comment-form" onSubmit={(event) => void submitComment(event)}>
              {replyTo ? (
                <p className="discussion-hint">
                  Replying to {replyTo.authorLabel}.{" "}
                  <button type="button" disabled={Boolean(busyAction)}
                    onClick={() => setReplyTo(null)}>Cancel reply</button>
                </p>
              ) : null}
              <label htmlFor={`comment-${quizId}`}>Your comment</label>
              <textarea
                id={`comment-${quizId}`}
                value={draft}
                maxLength={1000}
                required
                disabled={Boolean(busyAction)}
                onChange={(event) => setDraft(event.target.value)}
                placeholder="Share a helpful explanation or question…"
              />
              <div className="comment-submit-row">
                <span>{draft.length}/1000</span>
                <button type="submit" disabled={Boolean(busyAction) || !draft.trim()}>
                  {busyAction === "comment" ? "Posting…" : replyTo ? "Post reply" : "Post comment"}
                </button>
              </div>
            </form>
          ) : null}
          {commentsLoading && comments.length === 0 ? (
            <p className="discussion-hint" role="status">Loading comments…</p>
          ) : null}
          {commentsError ? <p className="auth-error" role="alert">{commentsError}</p> : null}
          {comments.length === 0 && !commentsLoading && !commentsError ? (
            <p className="discussion-hint">No comments yet. Be the first to contribute.</p>
          ) : null}
          <div className="comment-list">
            {comments.map((comment) => (
              <article
                className={comment.parentId ? "comment-item comment-reply" : "comment-item"}
                key={comment.id}
              >
                <p className="comment-author">
                  <Link href={`/creators/${comment.authorId}`}>{comment.authorLabel}</Link>
                </p>
                {editing?.id === comment.id ? (
                  <form className="comment-form" onSubmit={(event) => void saveEdit(event)}>
                    <label htmlFor={`edit-comment-${comment.id}`}>Edit comment</label>
                    <textarea
                      id={`edit-comment-${comment.id}`}
                      value={editDraft}
                      maxLength={1000}
                      required
                      onChange={(event) => setEditDraft(event.target.value)}
                    />
                    <div className="comment-submit-row">
                      <span>{editDraft.length}/1000</span>
                      <button type="submit" disabled={Boolean(busyAction) || !editDraft.trim()}>
                        {busyAction === `edit-${comment.id}` ? "Saving…" : "Save"}
                      </button>
                      <button type="button" onClick={() => setEditing(null)}>Cancel</button>
                    </div>
                  </form>
                ) : (
                  <p className="comment-body">
                    {comment.body ?? "This comment is no longer available."}
                  </p>
                )}
                <div className="comment-tools">
                  {comment.status === "VISIBLE" && !comment.parentId ? (
                    <button type="button" disabled={Boolean(busyAction)} onClick={() => {
                      setReplyTo(comment);
                      setDraft("");
                    }}>Reply</button>
                  ) : null}
                  {comment.authorId === currentUserId && comment.status === "VISIBLE" ? (
                    <>
                      <button type="button" onClick={() => {
                        setEditing(comment);
                        setEditDraft(comment.body ?? "");
                      }}>Edit</button>
                      <button
                        type="button"
                        disabled={Boolean(busyAction)}
                        onClick={() => void deleteComment(comment.id)}
                      >
                        {busyAction === `delete-${comment.id}` ? "Deleting…" : "Delete"}
                      </button>
                    </>
                  ) : null}
                  {comment.authorId !== currentUserId ? (
                    <>
                      <button
                        type="button"
                        disabled={Boolean(busyAction)}
                        onClick={() => void report("COMMENT", String(comment.id))}
                      >Report</button>
                      <button
                        type="button"
                        disabled={Boolean(busyAction)}
                        onClick={() => void report("USER", comment.authorId)}
                      >Report learner</button>
                      <button
                        type="button"
                        disabled={Boolean(busyAction)}
                        onClick={() => void toggleBlock(comment.authorId)}
                      >
                        Block learner
                      </button>
                    </>
                  ) : null}
                </div>
              </article>
            ))}
          </div>
          {nextCursor ? (
            <button type="button" className="discussion-more" disabled={commentsLoading}
              onClick={() => void loadMore()}>
              {commentsLoading ? "Loading…" : "Load more comments"}
            </button>
          ) : null}
        </>
      ) : null}
      {actionError ? <p className="auth-error" role="alert">{actionError}</p> : null}
      {canDiscardPending ? (
        <button type="button" disabled={Boolean(busyAction)} onClick={discardCommentRetry}>
          Discard pending comment retry
        </button>
      ) : null}
      {notice ? <p className="discussion-hint" role="status">{notice}</p> : null}
    </section>
  );
}
