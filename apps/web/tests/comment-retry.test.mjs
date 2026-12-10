import assert from "node:assert/strict";
import { test } from "node:test";

import { prepareCommentRetry } from "../src/app/components/comment-retry.ts";

function createStorage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  };
}

test("reuses a saved retry without storing the comment text", async () => {
  const storage = createStorage();
  const key = await prepareCommentRetry(storage, "account:quiz", "quiz", 1, "Private comment");
  assert.equal(await prepareCommentRetry(storage, "account:quiz", "quiz", 1, "Private comment"), key);
  assert.equal(storage.getItem("account:quiz").includes("Private comment"), false);
  await assert.rejects(
    prepareCommentRetry(storage, "account:quiz", "quiz", 1, "Changed"),
    /earlier comment may already have posted/,
  );
  await assert.rejects(
    prepareCommentRetry(storage, "account:quiz", "quiz", null, "Private comment"),
    /earlier comment may already have posted/,
  );
  storage.removeItem("account:quiz");
  assert.notEqual(await prepareCommentRetry(storage, "account:quiz", "quiz", null, "Changed"), key);
});

test("rejects malformed or unavailable retry storage", async () => {
  const storage = createStorage();
  storage.setItem("account:quiz", "{}");
  await assert.rejects(
    prepareCommentRetry(storage, "account:quiz", "quiz", null, "Comment"),
    /saved comment retry could not be read/,
  );
  storage.removeItem("account:quiz");
  storage.setItem = () => { throw new Error("storage unavailable"); };
  await assert.rejects(
    prepareCommentRetry(storage, "account:quiz", "quiz", null, "Comment"),
    /storage unavailable/,
  );
});
