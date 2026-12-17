const layouts = ["bubbles", "transcript"] as const;
const fonts = ["system", "mono"] as const;
const densities = ["comfortable", "compact"] as const;
const tools = ["individual", "grouped"] as const;
const fields = ["model", "directory", "permissions", "shortcuts"] as const;
const colors = ["surface", "text", "muted", "rule", "prompt", "accent", "success", "error", "running"] as const;

type Color = (typeof colors)[number];
type FooterField = (typeof fields)[number];
type Palette = Partial<Record<Color, string>>;

export interface ChatStyle {
  version: 1;
  name: string;
  layout: (typeof layouts)[number];
  font?: (typeof fonts)[number];
  density?: (typeof densities)[number];
  prompt?: string;
  tools?: (typeof tools)[number];
  outputPreview?: number;
  turnDivider?: boolean;
  footer?: FooterField[];
  light?: Palette;
  dark?: Palette;
}

export const chatStylePresets = ["Chat view", "Terminal view"] as const;

const chat: ChatStyle = { version: 1, name: "Chat view", layout: "bubbles" };
const terminal: ChatStyle = {
  version: 1,
  name: "Terminal view",
  layout: "transcript",
  font: "mono",
  density: "compact",
  prompt: "›",
  tools: "grouped",
  outputPreview: 3,
  turnDivider: true,
  footer: ["model", "directory", "permissions"],
};

export function chatStylePreset(value: unknown): (typeof chatStylePresets)[number] | undefined {
  switch (value) {
    case "Chat view":
    case "Lighthouse":
      return "Chat view";
    case "Terminal view":
    case "Claude Code–inspired":
    case "Codex-inspired":
      return "Terminal view";
  }
}

export function terminalBackground(value: unknown): string | undefined {
  return typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value) ? value : undefined;
}

function luminance(color: number[]): number {
  const [r, g, b] = color.map((channel) => {
    const c = channel / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function backgroundPalette(value: unknown): Palette | undefined {
  const surface = terminalBackground(value);
  if (!surface) return undefined;
  const channels = [1, 3, 5].map((i) => Number.parseInt(surface.slice(i, i + 2), 16));
  const background = luminance(channels);
  // Use the foreground with the higher WCAG contrast ratio.
  const foreground = background > Math.sqrt(0.0525) - 0.05 ? 0 : 255;
  const text = foreground ? "#ffffff" : "#000000";
  const shade = (amount: number, target = foreground) =>
    channels.map((c) => Math.round(c * (1 - amount) + target * amount));
  const hex = (rgb: number[]) => "#" + rgb.map((c) => c.toString(16).padStart(2, "0")).join("");
  const contrast = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  const prompt = shade(0.14);
  const muted = shade(0.66);
  return {
    surface,
    text,
    muted: contrast(luminance(muted), background) >= 4.5 ? hex(muted) : text,
    prompt: hex(contrast(luminance(prompt), foreground / 255) >= 4.5 ? prompt : shade(0.14, 255 - foreground)),
    rule: hex(shade(0.19)),
  };
}

export function chatStyle(value: unknown, lightBackground?: unknown, darkBackground?: unknown): ChatStyle {
  const preset = chatStylePreset(value);
  if (preset === "Terminal view") {
    const light = backgroundPalette(lightBackground);
    const dark = backgroundPalette(darkBackground);
    return { ...terminal, ...(light && { light }), ...(dark && { dark }) };
  }
  if (preset === "Chat view") return chat;
  try {
    return readChatStyle(value);
  } catch {
    return chat;
  }
}

function record(value: unknown, field: string): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error(`${field} must be an object.`);
  return value as Record<string, unknown>;
}

function knownKeys(value: Record<string, unknown>, keys: readonly string[], prefix = "") {
  for (const key of Object.keys(value)) if (!keys.includes(key)) throw new Error(`Unknown field ${prefix}${key}.`);
}

function choice<T extends string>(value: unknown, options: readonly T[], field: string): T {
  if (!options.includes(value as T)) throw new Error(`${field} must be one of ${options.join(", ")}.`);
  return value as T;
}

/** Whether `c` is a control character (U+0000 to U+001F, U+007F). */
const control = (c: string) => c < " " || c === "\u007f";

function shortText(value: unknown, max: number, field: string): string {
  if (typeof value !== "string" || !value.trim() || [...value].length > max || [...value].some(control))
    throw new Error(`${field} must be text from 1 to ${max} characters.`);
  return value.trim();
}

function palette(value: unknown, field: string): Palette {
  const input = record(value, field);
  knownKeys(input, colors, `${field}.`);
  const result: Palette = {};
  for (const key of colors) {
    if (!(key in input)) continue;
    const color = terminalBackground(input[key]);
    if (!color) throw new Error(`${field}.${key} must be a six-digit hex color.`);
    result[key] = color;
  }
  return result;
}

export function readChatStyle(source: unknown): ChatStyle {
  if (typeof source !== "string" || !source.trim() || source.length > 16_384)
    throw new Error("Choose a Chat style JSON file.");
  let parsed: unknown;
  try {
    parsed = JSON.parse(source);
  } catch {
    throw new Error("The style file must contain valid JSON.");
  }
  const input = record(parsed, "Style");
  knownKeys(input, [
    "version",
    "name",
    "layout",
    "font",
    "density",
    "prompt",
    "tools",
    "outputPreview",
    "turnDivider",
    "footer",
    "light",
    "dark",
  ]);
  if (input.version !== 1) throw new Error("Style version must be 1.");
  const style: ChatStyle = {
    version: 1,
    name: shortText(input.name, 60, "name"),
    layout: choice(input.layout, layouts, "layout"),
  };
  if ("font" in input) style.font = choice(input.font, fonts, "font");
  if ("density" in input) style.density = choice(input.density, densities, "density");
  if ("prompt" in input) style.prompt = shortText(input.prompt, 8, "prompt");
  if ("tools" in input) style.tools = choice(input.tools, tools, "tools");
  if ("outputPreview" in input) {
    const count = input.outputPreview;
    if (typeof count !== "number" || !Number.isInteger(count) || count < 0 || count > 10)
      throw new Error("outputPreview must be a whole number from 0 to 10.");
    style.outputPreview = count;
  }
  if ("turnDivider" in input) {
    if (typeof input.turnDivider !== "boolean") throw new Error("turnDivider must be true or false.");
    style.turnDivider = input.turnDivider;
  }
  if ("footer" in input) {
    if (!Array.isArray(input.footer)) throw new Error("footer must be a list.");
    style.footer = [...new Set(input.footer.map((key: unknown) => choice(key, fields, "footer entry")))];
  }
  for (const mode of ["light", "dark"] as const) if (mode in input) style[mode] = palette(input[mode], mode);
  return style;
}

/** Show a small preview of stored output without changing what can be read when expanded. */
export function previewRows(output: string | undefined, count = 0): string {
  return count > 0 && output ? output.trimEnd().split("\n", count).join("\n").slice(0, 600) : "";
}
