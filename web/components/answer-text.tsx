// Turns an answer into paragraphs, lists, links and bold. It builds React elements only,
// so nothing the model writes can ever be run as HTML.
const PARTS = /(\[[^\]\n]+\]\(https?:\/\/[^\s)]+\)|\*\*[^*\n]+\*\*|https?:\/\/[^\s)\]]+)/g;
const ITEM = /^\s*(?:[-*•]|\d+[.)])\s+/;

function Inline({ text }: { text: string }) {
  return (
    <>
      {text.split(PARTS).map((part, i) => {
        if (i % 2 === 0) return part;
        if (part.startsWith("**")) return <strong key={i}>{part.slice(2, -2)}</strong>;
        const md = part.match(/^\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)$/);
        const label = md?.[1];
        const url = (md?.[2] ?? part).replace(/[.,;:!?'"]+$/, "");
        return (
          <span key={i}>
            <a href={url} target="_blank" rel="noopener noreferrer">
              {label ?? url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "")}
            </a>
            {md ? "" : part.slice(url.length)}
          </span>
        );
      })}
    </>
  );
}

export default function AnswerText({ text }: { text: string }) {
  const blocks: { list: boolean; lines: string[] }[] = [];
  for (const line of text.split("\n")) {
    if (!line.trim()) {
      blocks.push({ list: false, lines: [] }); // a blank line ends the block
      continue;
    }
    const list = ITEM.test(line);
    const last = blocks[blocks.length - 1];
    if (last && last.lines.length && last.list === list) last.lines.push(line);
    else blocks.push({ list, lines: [line] });
  }
  return (
    <>
      {blocks
        .filter((b) => b.lines.length)
        .map((b, i) =>
          b.list ? (
            <ul key={i}>
              {b.lines.map((l, j) => (
                <li key={j}>
                  <Inline text={l.replace(ITEM, "")} />
                </li>
              ))}
            </ul>
          ) : (
            <p key={i}>
              <Inline text={b.lines.join(" ")} />
            </p>
          ),
        )}
    </>
  );
}
