// Stage C1's rule for the TypeScript side (ts_replace.cjs, RULES=./rules_c1.cjs), mirrored in rename_c1.py's CMD: keep
// them the same.

// The command named in prose -- `galaxia <subcommand>` -> `lighthouse <subcommand>` -- not inside another name
// (x-galaxia, galaxia_app, galaxia/cli), and not `galaxia actors` (the command's name before the agent rename: what
// is left of it is history), nor a line matching the messages stored before (you asked with / answer it with).
const SUBS = "start|stop|restart|status|home|agents|apps|ls|tasks|groups|config|attach|machines|client|update|server|" +
  "help|claude|codex|agy|opencode|pi|--home|--help";
const CMD = new RegExp(`(?<![\\w./$@:-])galaxia(?= (?:(?:${SUBS})(?![\\w-])|\\[|<[a-z]))`, "g"); // (and [start], <harness>)
const STORED = /you asked with|answer it with/;
const word = (s) => (STORED.test(s) ? s : s.replace(CMD, "lighthouse"));
const repo = (s) => s;
const WHOLE = /(?!)/; // (no string is left whole for being the bare name: the rule never matches a bare name)
const VISIBLE_WHOLE = new Set();

module.exports = { word, repo, CMD, WHOLE, VISIBLE_WHOLE };
