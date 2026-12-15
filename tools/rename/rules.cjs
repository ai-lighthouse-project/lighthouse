// The visible-name pass's two rules, shared by the TypeScript side (ts_replace.cjs) and mirrored in rename_b.py's
// word() and repo(): keep them the same.

// "Galaxia" the word -> "Lighthouse", unless it is code: right after a "." (x.Galaxia), inside a hyphenated name
// (X-Galaxia-Panel, a header), after `case "` (an old saved value), or right before ".<letter>" (Galaxia.connect), "!",
// "?.", "[", "(" or "<" (window.Galaxia!.connect, Galaxia<T>); in backticks (a Markdown code span: `Galaxia`).
const WORD = /(?<![.\w$`-])(?<!case ["'])Galaxia(?![\w$`-])(?!\.[A-Za-z_$]|!|\?\.|\[|\(|<)/g;
const word = (s) => s.replace(WORD, "Lighthouse");

// a repository's name, galaxia-<app> -> lighthouse-<app>, not inside another name (x-galaxia-files, galaxia:galaxia-notes)
const REPO = /(?<![-:\/.\w])galaxia-(browser|mail|slack|paper-news|terminal|docwriter|notes|latex|files|fileedit|calendar|file-activity)(?![\w-])/g;
const repo = (s) => s.replace(REPO, "lighthouse-$1");

// A string that is the word alone ("Galaxia") is code -- a name in __all__, a property's, an old saved value -- but in
// these files, where it is a label people see.
const WHOLE = /^(["'`])Galaxia\1$/;
const VISIBLE_WHOLE = new Set([
  "apps/chat/panel/src/chat/Bubble.tsx", "apps/chat/panel/src/details/Details.test.tsx",
  "frontend/compositor/e2e/details-agent.spec.ts", "frontend/compositor/src/app/Update.tsx",
  "frontend/packages/ui/src/ExecutorPicker.tsx", "galaxia/platform/test/app_tools_waits.test.ts",
  "tests/test_galaxia_agent_tools.py",
]);

module.exports = { word, repo, WORD, REPO, WHOLE, VISIBLE_WHOLE };
