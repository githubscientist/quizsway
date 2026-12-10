export async function responseError(response: Response, fallback: string) {
  let message = fallback;
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === "string") message = data.detail;
  } catch {
    // Keep the fallback when the server does not return JSON.
  }
  const retryAfter = response.headers.get("Retry-After");
  if (response.status === 429 && retryAfter && /^\d+$/.test(retryAfter)) {
    const seconds = Number(retryAfter);
    if (Number.isSafeInteger(seconds) && seconds > 0) {
      return `${message} Try again in about ${seconds} second${seconds === 1 ? "" : "s"}.`;
    }
  }
  return message;
}
