// The browser talks only to this route, which passes the question to the Python API.
// That keeps the API private to the server and avoids cross-origin (CORS) setup.
import { API_URL, apiHeaders } from "@/lib/api";

export const maxDuration = 60; // seconds a hosted answer may take
const MAX_BODY_CHARS = 40_000;

function problem(status: number, detail: string) {
  return Response.json({ detail }, { status });
}

export async function POST(request: Request) {
  const body = await request.text();
  if (body.length > MAX_BODY_CHARS) return problem(413, "That message is too long.");

  try {
    const reply = await fetch(`${API_URL}/api/v1/chat`, {
      method: "POST",
      headers: apiHeaders({ "Content-Type": "application/json" }),
      body,
      signal: AbortSignal.timeout(120_000),
    });
    if (reply.ok) return Response.json(await reply.json());
    console.error("Chat API returned", reply.status, await reply.text().catch(() => ""));
    return problem(reply.status === 422 ? 422 : 503, "The assistant is unavailable right now.");
  } catch (error) {
    console.error("Chat API unreachable", error);
    return problem(503, "The assistant is unavailable right now.");
  }
}
