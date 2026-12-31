// Where the Python API is, and the key it asks for when it is hosted. Server-side only: neither ever reaches the browser.
export const API_URL = process.env.CHAT_API_URL ?? "http://127.0.0.1:8000";

export function apiHeaders(extra: Record<string, string> = {}): Record<string, string> {
  const key = process.env.CHAT_API_KEY;
  return key ? { ...extra, "X-API-Key": key } : extra;
}
