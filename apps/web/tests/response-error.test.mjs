import assert from "node:assert/strict";
import { test } from "node:test";

import { responseError } from "../src/app/components/response-error.ts";

test("shows retry delay when a limit response provides it", async () => {
  const response = new Response(JSON.stringify({ detail: "Too many comment edits." }), {
    status: 429, headers: { "Retry-After": "30" },
  });
  assert.equal(
    await responseError(response, "Could not update your comment."),
    "Too many comment edits. Try again in about 30 seconds.",
  );
});

test("falls back safely when the server omits valid error information", async () => {
  const response = new Response("Not JSON", { status: 429, headers: { "Retry-After": "unknown" } });
  assert.equal(await responseError(response, "Could not update your comment."), (
    "Could not update your comment."
  ));
});
