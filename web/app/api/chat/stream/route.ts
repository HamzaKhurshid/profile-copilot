// Streams the answer from the Python API to the browser as it is written (Server-Sent Events).
import { API_URL, apiHeaders } from "@/lib/api";

export const maxDuration = 60; // seconds a hosted answer may take
const MAX_BODY_CHARS = 40_000;

function sse(event: string, data: unknown) {
  return new Response(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`, {
    headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache" },
  });
}

export async function POST(request: Request) {
  const body = await request.text();
  if (body.length > MAX_BODY_CHARS) return sse("error", { message: "That message is too long." });

  try {
    const reply = await fetch(`${API_URL}/api/v1/chat/stream`, {
      method: "POST",
      headers: apiHeaders({ "Content-Type": "application/json" }),
      body,
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(180_000)]),
    });
    if (!reply.ok || !reply.body) {
      console.error("Chat API returned", reply.status);
      return sse("error", { message: "The assistant is unavailable right now." });
    }
    return new Response(reply.body, {
      headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no" },
    });
  } catch (error) {
    console.error("Chat API unreachable", error);
    return sse("error", { message: "The assistant is unavailable right now." });
  }
}
