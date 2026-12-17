// What a lighthouse_exec program printed and showed (agents/exec.ts's module doc: "What it printed" and "What it showed"):
// its answer's text, kept to LIMITS.output characters (`Printed`), and its images (`Shown`, lighthouse.show's).
import { KEPT_OUTPUT } from "./exec_names.ts";

/** The images a program may show (lighthouse.show's), as MCP's image parts carry them. */
export const IMAGE_TYPES: readonly string[] = ["image/png", "image/jpeg", "image/gif", "image/webp"];

/** A size in bytes, as an agent reads it. */
export const sized = (n: number): string =>
  n >= 1024 ** 3 ? `${n / 1024 ** 3} GB` : n >= 1024 ** 2 ? `${Math.round(n / 1024 ** 2)} MB` : `${n} bytes`;

/** What a program printed, kept to `most` characters: its start and its end, what was between them counted. */
export class Printed {
  private head = "";
  private tail = "";
  private cut = 0;
  private readonly most: number;
  constructor(most: number) {
    this.most = most;
  }

  add(text: string): void {
    const half = Math.floor(this.most / 2);
    if (this.head.length < half) {
      const room = half - this.head.length;
      this.head += text.slice(0, room);
      text = text.slice(room);
    }
    this.tail += text;
    if (this.tail.length > half) {
      this.cut += this.tail.length - half;
      this.tail = this.tail.slice(this.tail.length - half);
    }
  }

  text(): string {
    return this.cut ? `${this.head}\n... [${this.cut} characters cut] ...\n${this.tail}` : this.head + this.tail;
  }
}

/** An image part of an answer (MCP's). */
interface ImagePart {
  type: "image";
  data: string;
  mimeType: string;
}

/** The images a program showed (lighthouse.show's {"show": {mime, data}}), each its answer's image part after its text:
 * `most` at most, of IMAGE_TYPES, each `bytes` at most -- one past them said in what it printed instead. */
export class Shown {
  readonly parts: ImagePart[] = [];
  /** its program answered (lighthouse.answer_now): an image shown after, said, never shown */
  answered = false;
  private readonly most: number;
  private readonly bytes: number;
  private readonly printed: { add(text: string): void };
  constructor(most: number, bytes: number, printed: { add(text: string): void }) {
    this.most = most;
    this.bytes = bytes;
    this.printed = printed;
  }

  take(given: unknown): void {
    const g = (given && typeof given === "object" ? given : {}) as { mime?: unknown; data?: unknown };
    const mime = typeof g.mime === "string" ? g.mime : "";
    const data = typeof g.data === "string" ? g.data : "";
    const size = Buffer.from(data, "base64").length;
    const why = this.answered
      ? "the program had answered already (lighthouse.answer_now)"
      : !IMAGE_TYPES.includes(mime)
        ? `not one of ${IMAGE_TYPES.join(", ")}`
        : size === 0
          ? "no bytes"
          : size > this.bytes
            ? `${sized(size)}, past the ${sized(this.bytes)} an image may be`
            : this.parts.length >= this.most
              ? `a program shows ${this.most} images at most`
              : "";
    if (why) return this.printed.add(`(lighthouse.show: an image not shown: ${why})\n`);
    this.parts.push({ type: "image", data, mimeType: mime });
  }
}

/** `text` kept to KEPT_OUTPUT characters, what was cut said. */
export function kept(text: string): string {
  return text.length <= KEPT_OUTPUT
    ? text
    : `${text.slice(0, KEPT_OUTPUT)}\n... [${text.length - KEPT_OUTPUT} characters cut] ...`;
}
