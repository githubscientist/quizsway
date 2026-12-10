async function fingerprint(key: string, quizId: string, parentId: number | null, body: string) {
  const data = new TextEncoder().encode(JSON.stringify([key, quizId, parentId, body]));
  const digest = await crypto.subtle.digest("SHA-256", data);
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export async function prepareCommentRetry(
  storage: Storage, storageKey: string, quizId: string, parentId: number | null, body: string,
) {
  const saved = storage.getItem(storageKey);
  if (saved !== null) {
    const pending: unknown = JSON.parse(saved);
    if (
      !pending || typeof pending !== "object"
      || !("key" in pending) || typeof pending.key !== "string"
      || !("fingerprint" in pending) || typeof pending.fingerprint !== "string"
    ) throw new Error("The saved comment retry could not be read.");
    if (pending.fingerprint !== await fingerprint(pending.key, quizId, parentId, body)) {
      throw new Error(
        "An earlier comment may already have posted. Retry its original text or check the discussion before discarding its retry.",
      );
    }
    return pending.key;
  }
  const key = crypto.randomUUID();
  storage.setItem(storageKey, JSON.stringify({
    key, fingerprint: await fingerprint(key, quizId, parentId, body),
  }));
  return key;
}
