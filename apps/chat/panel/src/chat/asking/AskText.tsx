// The words of what an agent asks (a question, an option's description), as it wrote them. An agent writes them for
// its harness's terminal, which shows them as typed in one width of letter -- so what it lines up in columns (a table
// drawn with " | ", a diagram, anything spaced to line up) is drawn as that, not read as markdown, which would take a
// "#" column for a heading and close up its spaces. Anything else is markdown, its line breaks kept.
import { Markdown } from "@lighthouse/ui/Markdown";

export type Shaped =
  { kind: "table"; rows: string[][] } | { kind: "pre"; text: string } | { kind: "markdown"; text: string };

const RULE = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/; // a markdown table's row of dashes
const cells = (line: string) =>
  line
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((c) => c.trim());

/** How `text` is drawn: rows split by "|" alike on every line, with no markdown rule under the first: a table; lines
 * spaced to line up, or drawn with box characters: as typed; else markdown. */
export function shaped(text: string): Shaped {
  const lines = text.replace(/\s+$/, "").split("\n");
  const full = lines.filter((l) => l.trim());
  if (full.length >= 2) {
    const ruled = full.some((l) => RULE.test(l));
    const counts = full.map((l) => cells(l).length);
    if (!ruled && counts[0] >= 2 && counts.every((n) => n === counts[0]) && full.every((l) => l.includes("|")))
      return { kind: "table", rows: full.map(cells) };
    if (!ruled && full.some((l) => /\S {2,}\S/.test(l.trimStart()) || /[─│┌┐└┘├┤┬┴┼═║]/.test(l)))
      return { kind: "pre", text: lines.join("\n") };
  }
  return { kind: "markdown", text };
}

export function AskText({ text }: { text: string }) {
  const s = shaped(text);
  if (s.kind === "table")
    return (
      <table className="ask-table">
        <thead>
          <tr>
            {s.rows[0].map((c, i) => (
              <th key={i}>{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {s.rows.slice(1).map((r, j) => (
            <tr key={j}>
              {r.map((c, i) => (
                <td key={i}>{c}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    );
  if (s.kind === "pre") return <pre className="ask-pre">{s.text}</pre>;
  return <Markdown text={s.text} breaks />;
}
