"use client";

import { useEffect, useRef, useState } from "react";
import AnswerText from "./answer-text";
import type { Profile } from "@/lib/profile";

type Link = { name: string; url: string };
type Turn = {
  id: number;
  question: string;
  status: "waiting" | "streaming" | "done" | "failed";
  answer?: string;
  links?: Link[];
};

// The API keeps no memory, so the last few turns go along with each question.
function historyFrom(turns: Turn[]) {
  return turns
    .filter((t) => t.status === "done")
    .slice(-6)
    .flatMap((t) => [
      { role: "user", content: t.question.slice(0, 2000) },
      { role: "assistant", content: (t.answer ?? "").slice(0, 3900) },
    ]);
}

// A random name for one conversation, so its questions can be grouped. It says nothing about the visitor.
// (crypto.randomUUID is missing on plain http pages, getRandomValues is not.)
function newSessionId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
}

type Source = { name: string; url: string | null };

// One link per source page, named after the repository.
function linksFrom(sources: Source[] = []): Link[] {
  const seen = new Set<string>();
  const links: Link[] = [];
  for (const s of sources) {
    const url = s.url?.replace(/\/blob\/[^/]+\/README\.md$/i, "");
    if (!url || seen.has(url)) continue;
    seen.add(url);
    links.push({ name: s.name || "GitHub", url });
  }
  return links.slice(0, 4);
}

function Arrow({ d }: { d: string }) {
  return (
    <svg viewBox="0 0 24 24" width="1em" height="1em" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} />
    </svg>
  );
}
const UP = "M12 19V5m-6 6 6-6 6 6";
const OUT = "M7 17 17 7M8 7h9v9";

export default function Chat({ profile }: { profile: Profile }) {
  const { name, heading_object, heading_possessive } = profile;
  const possessive = `${name}’s`;
  const suggestions = [
    `What has ${name} built?`,
    `What is ${possessive} tech stack?`,
    `Tell me about ${possessive} latest project`,
  ];
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const nextId = useRef(0);
  const conversation = useRef(0);
  const session = useRef(""); // made with the first question of a conversation
  const scroller = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const busy = turns.some((t) => t.status === "waiting" || t.status === "streaming");
  const started = turns.length > 0;

  useEffect(() => {
    scroller.current?.scrollTo({ top: scroller.current.scrollHeight });
  }, [turns]);

  async function ask(question: string, earlier: Turn[] = turns) {
    const text = question.trim();
    if (!text || busy) return;
    const id = nextId.current++;
    const thisConversation = conversation.current;
    setTurns([...earlier, { id, question: text, status: "waiting" }]);
    setDraft("");
    if (profile.questions_recorded) session.current ||= newSessionId();

    const update = (change: Partial<Turn>) => {
      if (conversation.current !== thisConversation) return; // "New chat" was pressed meanwhile
      setTurns((current) => current.map((t) => (t.id === id ? { ...t, ...change } : t)));
    };

    let answer = "";
    let links: Link[] = [];
    let finished = false;
    try {
      const reply = await fetch("/api/chat/stream", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, history: historyFrom(earlier), session_id: session.current || undefined }),
      });
      if (!reply.ok || !reply.body) throw new Error(`status ${reply.status}`);

      // Server-Sent Events: blocks of "event: name" and "data: {json}" separated by a blank line.
      const reader = reply.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += value;
        const blocks = buffer.split("\n\n");
        buffer = blocks.pop() ?? "";
        for (const block of blocks) {
          const event = /^event: (.+)$/m.exec(block)?.[1];
          const data = JSON.parse(/^data: (.+)$/m.exec(block)?.[1] ?? "{}");
          if (event === "sources") links = linksFrom(data.sources);
          else if (event === "token") {
            answer += data.text;
            update({ status: "streaming", answer });
          } else if (event === "error") throw new Error(data.message);
          else if (event === "done") {
            finished = true;
            update({ status: "done", answer, links }); // now, not when the connection closes: the API may still be saving its record
          }
        }
      }
      if (!finished && !answer) throw new Error("empty answer");
      if (!finished) update({ status: "done", answer, links });
    } catch {
      update(answer ? { status: "done", answer, links } : { status: "failed" }); // keep what was already written
    }
  }

  function reset() {
    conversation.current++;
    session.current = "";
    setTurns([]);
    setDraft("");
    input.current?.focus();
  }

  const composer = (
    <form
      className="composer"
      onSubmit={(e) => {
        e.preventDefault();
        ask(draft);
      }}
    >
      <label htmlFor="question" className="visually-hidden">
        Your question about {name}
      </label>
      <textarea
        id="question"
        ref={input}
        value={draft}
        maxLength={500}
        rows={started ? 1 : 2}
        placeholder={started ? "Ask a follow-up…" : `Ask anything about ${name}’s work…`}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            ask(draft);
          }
        }}
      />
      <button type="submit" className="send" disabled={busy || !draft.trim()} aria-label="Send question">
        <Arrow d={UP} />
      </button>
    </form>
  );
  const notice = profile.questions_recorded && (
    <p className="notice">Questions are recorded to improve answers. Please don’t share personal details.</p>
  );

  return (
    <div className={started ? "app chatting" : "app"}>
      <div className="aurora" aria-hidden="true">
        <i />
        <i />
        <i />
      </div>

      <header>
        <button type="button" className="brand" onClick={reset} title="Start a new chat">
          <span className="mark" aria-hidden="true" />
          Ask about {name}
        </button>
        <nav>
          {started && (
            <button type="button" className="glass pill" onClick={reset}>
              New chat
            </button>
          )}
          {profile.contact_url && (
            <a className="glass pill" href={profile.contact_url} target="_blank" rel="noopener noreferrer">
              <span>
                <span className="wide">Connect on </span>
                {profile.contact_label}
              </span>
              <Arrow d={OUT} />
            </a>
          )}
        </nav>
      </header>

      {!started ? (
        <main className="welcome">
          <h1>
            Don’t just read about {heading_object}. <em>Talk to {heading_possessive} AI.</em>
          </h1>
          <p className="sub">An assistant that answers for {possessive} work.</p>
          {composer}
          {notice}
          <ul className="suggestions">
            {suggestions.map((s) => (
              <li key={s}>
                <button type="button" className="glass pill" onClick={() => ask(s)}>
                  {s}
                </button>
              </li>
            ))}
          </ul>
        </main>
      ) : (
        <>
          <main className="feed" ref={scroller}>
            <div className="column" role="log" aria-label="Conversation">
              {turns.map((turn, i) => (
                <div className="turn" key={turn.id}>
                  <p className="question">{turn.question}</p>
                  {turn.status === "waiting" && (
                    <div className="answer waiting">
                      <i />
                      <i />
                      <i />
                      <span>Looking through {possessive} work…</span>
                    </div>
                  )}
                  {(turn.status === "streaming" || turn.status === "done") && (
                    <div className="answer">
                      <AnswerText text={turn.answer ?? ""} />
                      {turn.status === "done" && !!turn.links?.length && (
                        <ul className="sources">
                          {turn.links.map((link) => (
                            <li key={link.url}>
                              <a href={link.url} target="_blank" rel="noopener noreferrer">
                                {link.name} <Arrow d={OUT} />
                              </a>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}
                  {turn.status === "failed" && (
                    <div className="answer failed">
                      <p>
                        I can’t answer right now. Please try again
                        {profile.contact_url && (
                          <>
                            , or reach {name} on{" "}
                            <a href={profile.contact_url} target="_blank" rel="noopener noreferrer">
                              {profile.contact_label}
                            </a>
                          </>
                        )}
                        .
                      </p>
                      {i === turns.length - 1 && (
                        <button type="button" className="retry" onClick={() => ask(turn.question, turns.slice(0, -1))}>
                          Try again
                        </button>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          </main>
          <footer>
            {composer}
            {notice}
          </footer>
        </>
      )}
    </div>
  );
}
