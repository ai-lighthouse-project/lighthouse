// The theme's names, and what is made of its sheet (theme.css, the one source of its colours): the colours an app's
// panel is given (PANEL_VARS), the panel kit's kit.css (panelCss), a terminal's colours (ansiTheme). No DOM and nothing
// of Node's: the page, the kit's build and a server alike use it.

export const terminalFont = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";
export const terminalFontSize = 13; // (written out too in apps/chat/panel/src/chat/style.css: a transcript's .fl-talk)

/** The colours of the page's an app's panel is given, as the page has them now (lighthouse.ui.theme's `vars`, and
 * kit.css's): every one a panel's stylesheet may read -- each falls back to its light value where it is not given, so
 * one left out would stay light in the dark theme -- the terminal's among them. */
export const PANEL_VARS: readonly string[] = [
  "--page",
  "--surface",
  "--side",
  "--ink",
  "--ink-2",
  "--muted",
  "--grid",
  "--axis",
  "--ring",
  "--wash",
  "--good",
  "--warning",
  "--critical",
  "--selected",
  "--md-link",
  "--md-code",
  "--hl-com",
  "--hl-kw",
  "--hl-str",
  "--hl-num",
  "--hl-fn",
  "--hl-prop",
  "--hl-meta",
  "--hl-bg",
  "--scroll",
  "--s1",
  "--s2",
  "--s3",
  "--s4",
  "--s5",
  "--s6",
  "--s7",
  "--term-bg",
  "--term-ink",
  "--term-dim",
  "--term-link",
  "--term-accent",
  "--term-bash",
  "--term-code",
  "--term-err",
  "--term-ok",
  "--term-rule",
  "--term-run",
];

/** A terminal's colours as xterm.js's theme names them, in order: its 16 and its selection. */
export const ANSI = [
  "black",
  "red",
  "green",
  "yellow",
  "blue",
  "magenta",
  "cyan",
  "white",
  "brightBlack",
  "brightRed",
  "brightGreen",
  "brightYellow",
  "brightBlue",
  "brightMagenta",
  "brightCyan",
  "brightWhite",
  "selectionBackground",
] as const;
export type AnsiName = (typeof ANSI)[number];

/** The variable of one of a terminal's colours: --ansi-black, --ansi-bright-black, ..., --ansi-selection. */
export const ansiVar = (name: AnsiName): string =>
  name === "selectionBackground"
    ? "--ansi-selection"
    : `--ansi-${name.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`)}`;

/** Every colour a panel is given: PANEL_VARS, and the terminal's 16 and its selection. */
export const PANEL_COLOURS: readonly string[] = [...PANEL_VARS, ...ANSI.map(ansiVar)];

/** An xterm.js theme, from the theme's colours as `value` reads them now (a computed style's getPropertyValue): its
 * 16 colours and selection, its background and ink -- the cursor the ink. */
export function ansiTheme(
  value: (name: string) => string,
): Record<AnsiName | "background" | "foreground" | "cursor" | "cursorAccent", string> {
  const v = (n: string) => value(n).trim();
  const ink = v("--term-ink"),
    bg = v("--term-bg");
  const out = Object.fromEntries(ANSI.map((n) => [n, v(ansiVar(n))])) as Record<AnsiName, string>;
  return { ...out, background: bg, foreground: ink, cursor: ink, cursorAccent: bg };
}

/** The selectors theme.css's two sets are under: light, and dark (the page's data-theme). */
export const LIGHT = ":root";
export const DARK = ':root[data-theme="dark"]';
/** Dark, as a panel's page is marked (the panel kit's applyTheme: data-ag-theme). */
export const PANEL_DARK = ':root[data-ag-theme="dark"]';

/** A sheet's custom properties in the rule of `selector` (at a line's start), in order: name -> value. */
export function declared(css: string, selector: string): Map<string, string> {
  const text = `\n${css.replace(/\/\*[\s\S]*?\*\//g, "")}`;
  const at = text.indexOf(`\n${selector} {`);
  if (at < 0) return new Map();
  const block = text.slice(at, text.indexOf("}", at));
  return new Map([...block.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)].map((m) => [m[1], m[2].trim()]));
}

/** The panel kit's colours (kit.css's), from theme.css: each colour a panel is given (PANEL_COLOURS), light on :root,
 * and those dark changes on :root[data-ag-theme="dark"] -- so a panel reads var(--ink) with no fallback of its own and
 * is drawn right before the page hands it its theme, in the dark theme too. */
export function panelCss(theme: string): string {
  const light = declared(theme, LIGHT),
    dark = declared(theme, DARK);
  const missing = PANEL_COLOURS.filter((n) => !light.has(n));
  if (missing.length) throw new Error(`theme.css: no light value for ${missing.join(", ")}`);
  const rule = (selector: string, scheme: string, from: Map<string, string>) =>
    [
      `${selector} {`,
      `  color-scheme: ${scheme};`,
      ...PANEL_COLOURS.filter((n) => from.has(n)).map((n) => `  ${n}: ${from.get(n)};`),
      "}",
    ].join("\n");
  return `${rule(LIGHT, "light", light)}\n${rule(PANEL_DARK, "dark", dark)}\n`;
}
