"use client";

import { useState } from "react";

export function ShareQuizButton({ quizId, stem }: { quizId: string; stem: string }) {
  const [message, setMessage] = useState("");

  async function share() {
    const url = new URL(`/quizzes/${quizId}`, window.location.origin).toString();
    if (typeof navigator.share === "function") {
      try {
        await navigator.share({ title: "Social Quiz", text: stem, url });
        setMessage("Share sheet opened.");
        return;
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") return;
      }
    }
    try {
      await navigator.clipboard.writeText(url);
      setMessage("Quiz link copied.");
    } catch {
      setMessage("Could not copy the link. Open the quiz preview to copy its address.");
    }
  }

  return (
    <span className="quiz-share-control">
      <button type="button" onClick={() => void share()}>Share</button>
      {message ? <span role="status">{message}</span> : null}
    </span>
  );
}
