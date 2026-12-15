// The visible-name pass for TypeScript/JavaScript files named on stdin (one path a line): in their prose only --
// comments, string literals, template strings' literal parts, JSX text -- the word "Galaxia" becomes "Lighthouse", and in
// comments a repository's name galaxia-<app> becomes lighthouse-<app>. A code name is left alone: window.Galaxia,
// Galaxia.connect(...), type Galaxia (those are the code stage's, with aliases). Prints "changed <path> <count>" a file.
const ts = require(process.env.TYPESCRIPT || "typescript");
const fs = require("fs");
// RULES: the rules module to apply (rules.cjs, stage B's, by default; rules_c1.cjs for stage C1's command names)
const { word, repo, WHOLE, VISIBLE_WHOLE } = require(process.env.RULES || "./rules.cjs");

function prose(path, text) {
  const kind = /\.tsx$/.test(path) ? ts.ScriptKind.TSX : /\.jsx$/.test(path) ? ts.ScriptKind.JSX
    : /\.(m|c)?js$/.test(path) ? ts.ScriptKind.JS : ts.ScriptKind.TS;
  const sf = ts.createSourceFile(path, text, ts.ScriptTarget.Latest, true, kind);
  const out = new Map(); // start -> [end, isComment]
  const comments = (pos) => {
    for (const get of [ts.getLeadingCommentRanges, ts.getTrailingCommentRanges])
      for (const c of get(text, pos) || []) out.set(c.pos, [c.end, true]);
  };
  const PROSE = [ts.SyntaxKind.StringLiteral, ts.SyntaxKind.NoSubstitutionTemplateLiteral, ts.SyntaxKind.JsxText,
    ts.SyntaxKind.TemplateHead, ts.SyntaxKind.TemplateMiddle, ts.SyntaxKind.TemplateTail,
    ts.SyntaxKind.RegularExpressionLiteral];
  // every token, punctuation too (getChildren), so a comment after a comma or inside a JSX {/* */} is found: the
  // comments before a token (its leading trivia) and after it on its line (trailing)
  const walk = (node) => {
    comments(node.getFullStart());
    comments(node.getEnd());
    if (PROSE.includes(node.kind)) out.set(node.getStart(sf), [node.getEnd(), false]);
    for (const child of node.getChildren(sf)) walk(child);
  };
  walk(sf);
  comments(sf.endOfFileToken.getFullStart());
  return [...out.entries()].map(([s, [e, c]]) => [s, e, c]).sort((a, b) => a[0] - b[0]);
}

const paths = fs.readFileSync(0, "utf8").split("\n").filter(Boolean);
for (const p of paths) {
  const text = fs.readFileSync(p, "utf8");
  let parts = [], last = 0, n = 0;
  for (const [s, e, isComment] of prose(p, text)) {
    if (s < last) continue; // nested (a JSX text inside a range already taken)
    parts.push(text.slice(last, s));
    let piece = text.slice(s, e);
    const before = piece;
    if (!isComment && WHOLE.test(piece) && !VISIBLE_WHOLE.has(p)) { parts.push(piece); last = e; continue; }
    // a template string's delimiters -- its backticks, and the `}` and `${` around what it puts in -- are not a
    // Markdown code span: the rule reads what is between them
    const [, open, inner, close] = isComment ? [null, "", piece, ""] : /^(`|\})?([\s\S]*?)(`|\$\{)?$/.exec(piece);
    piece = (open || "") + word(inner) + (close || "");
    if (isComment) piece = repo(piece);
    if (piece !== before) n++;
    parts.push(piece);
    last = e;
  }
  parts.push(text.slice(last));
  const after = parts.join("");
  if (after !== text) {
    fs.writeFileSync(p, after);
    process.stdout.write(`changed ${p} ${n}\n`);
  }
}
