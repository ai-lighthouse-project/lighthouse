// A file on disk served as it is, its ranges as asked for -- Starlette's FileResponse, as the Python server served a
// file an app's backend named (application_layer/server/api/apps.py; lighthouse_app's Response.file_at): its type (a
// text/* one with "; charset=utf-8"), its length, when it was last changed and its etag (md5 of "<mtime>-<size>", as
// Python writes the float), `accept-ranges: bytes`, its content-disposition (inline or attachment; its name quoted, or
// as filename*=utf-8''... where quoting changes it); a GET's Range -- one range 206 with its content-range, several
// 206 multipart/byteranges, merged where they overlap; a malformed one 400, one past the end 416 `bytes */<size>`;
// more than MAX_RANGES, or If-Range naming another version, the whole file.
import { createHash, randomBytes } from "node:crypto";
import fs from "node:fs";
import type http from "node:http";
import type { Res } from "../../interfaces/http.ts";

export const CHUNK = 64 * 1024;
export const MAX_RANGES = 100;

class Malformed extends Error {}
class NotSatisfiable extends Error {
  readonly size: number;
  constructor(size: number) {
    super("");
    this.size = size;
  }
}

/** Python's repr(float) of a stat's mtime (seconds, as a float), for the etag. */
function pyFloat(n: number): string {
  if (Number.isInteger(n)) return `${n}.0`;
  return String(n);
}

/** RFC 1123 time, as email.utils.formatdate(usegmt=True). */
function httpDate(seconds: number): string {
  return new Date(Math.floor(seconds) * 1000).toUTCString();
}

/** urllib.parse.quote's safe characters: letters, digits, "_.-~" and "/". */
function quote(s: string): string {
  return Array.from(Buffer.from(s, "utf8"))
    .map((b) => {
      const c = String.fromCharCode(b);
      return /[A-Za-z0-9_.\-~/]/.test(c) ? c : `%${b.toString(16).toUpperCase().padStart(2, "0")}`;
    })
    .join("");
}

function parseRanges(range: string, size: number): [number, number][] {
  const at = range.indexOf("=");
  if (at < 0) throw new Malformed("Malformed range header.");
  const units = range.slice(0, at).trim().toLowerCase();
  if (units !== "bytes") throw new Malformed("Only support bytes range");
  const rest = range.slice(at + 1);
  if (rest.split(",").length > MAX_RANGES) return [];
  const ranges: [number, number][] = [];
  for (let part of rest.split(",")) {
    part = part.trim();
    if (!part || part === "-" || !part.includes("-")) continue;
    const dash = part.indexOf("-");
    const a = part.slice(0, dash).trim(),
      b = part.slice(dash + 1).trim();
    const int = (x: string) => {
      if (!/^[+-]?\d+$/.test(x)) throw new Error("not a number");
      return Number.parseInt(x, 10);
    };
    try {
      const start = a ? int(a) : Math.max(size - int(b), 0);
      const end = a && b && int(b) < size ? int(b) + 1 : size;
      ranges.push([start, end]);
    } catch {
      continue;
    }
  }
  if (!ranges.length) throw new Malformed("Range header: range must be requested");
  if (ranges.some(([s]) => !(s >= 0 && s < size))) throw new NotSatisfiable(size);
  if (ranges.some(([s, e]) => s >= e)) throw new Malformed("Range header: start must be less than end");
  if (ranges.length === 1) return ranges;
  ranges.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
  const out: [number, number][] = [ranges[0]];
  for (const [s, e] of ranges.slice(1)) {
    const last = out[out.length - 1];
    if (s <= last[1]) last[1] = Math.max(last[1], e);
    else out.push([s, e]);
  }
  return out;
}

function plain(res: http.ServerResponse, status: number, text: string, more: Record<string, string> = {}): void {
  const body = Buffer.from(text, "utf8");
  res.statusCode = status;
  for (const [k, v] of Object.entries(more)) res.setHeader(k, v);
  res.setHeader("content-length", body.length);
  res.setHeader("content-type", "text/plain; charset=utf-8");
  res.end(body);
}

async function pipeRange(res: http.ServerResponse, file: string, start: number, end: number): Promise<void> {
  if (end <= start) return;
  await new Promise<void>((resolve, reject) => {
    const s = fs.createReadStream(file, { start, end: end - 1, highWaterMark: CHUNK });
    s.on("error", reject);
    s.on("end", () => resolve());
    res.on("close", () => {
      s.destroy();
      resolve();
    });
    s.pipe(res, { end: false });
  });
}

/** The file of `answer` (its `file`) served to `req` (module doc). */
export function serveFile(req: http.IncomingMessage, res: http.ServerResponse, answer: Res): Promise<void> {
  const f = answer.file as NonNullable<Res["file"]>;
  const st = fs.statSync(f.path);
  return serveRanges(req, res, answer, st.size, st.mtimeMs / 1000, (start, end) => pipeRange(res, f.path, start, end));
}

/** Serve the same HTTP ranges from a local file or a file stream on a linked machine. */
export async function serveRanges(
  req: http.IncomingMessage,
  res: http.ServerResponse,
  answer: Res,
  size: number,
  mtime: number,
  pipe: (start: number, end: number) => Promise<void>,
): Promise<void> {
  const f = answer.file as NonNullable<Res["file"]>;
  const kind =
    f.mediaType.startsWith("text/") && !f.mediaType.toLowerCase().includes("charset=")
      ? `${f.mediaType}; charset=utf-8`
      : f.mediaType;
  const headers: Record<string, string> = { ...answer.headers };
  const set = (k: string, v: string) => {
    if (!(k in headers)) headers[k] = v;
  };
  if (!("content-type" in headers)) headers["content-type"] = kind;
  set("accept-ranges", "bytes");
  if (f.filename !== null) {
    const q = quote(f.filename);
    set(
      "content-disposition",
      q !== f.filename ? `${f.disposition}; filename*=utf-8''${q}` : `${f.disposition}; filename="${f.filename}"`,
    );
  }
  set("content-length", String(size));
  set("last-modified", httpDate(mtime));
  set(
    "etag",
    `"${createHash("md5")
      .update(`${pyFloat(mtime)}-${size}`)
      .digest("hex")}"`,
  );
  const head = (req.method || "GET").toUpperCase() === "HEAD";
  const range = req.headers.range;
  const ifRange = req.headers["if-range"] as string | undefined;
  const useRange =
    range !== undefined &&
    ["GET", "HEAD"].includes((req.method || "GET").toUpperCase()) &&
    (ifRange === undefined ||
      (!ifRange.startsWith("W/") && (ifRange === headers["last-modified"] || ifRange === headers.etag)));
  let ranges: [number, number][] = [];
  if (useRange) {
    try {
      ranges = parseRanges(range as string, size);
    } catch (err) {
      if (err instanceof NotSatisfiable) return plain(res, 416, "", { "content-range": `bytes */${err.size}` });
      return plain(res, 400, (err as Error).message);
    }
  }
  const write = (status: number, h: Record<string, string>) => {
    res.statusCode = status;
    for (const [k, v] of Object.entries(h)) res.setHeader(k, v);
  };
  if (ranges.length === 0) {
    write(answer.status, headers);
    if (head) return void res.end();
    await pipe(0, size);
    res.end();
    return;
  }
  if (ranges.length === 1) {
    const [start, end] = ranges[0];
    write(206, {
      ...headers,
      "content-range": `bytes ${start}-${end - 1}/${size}`,
      "content-length": String(end - start),
    });
    if (head) return void res.end();
    await pipe(start, end);
    res.end();
    return;
  }
  const boundary = randomBytes(13).toString("hex");
  const type = headers["content-type"];
  const partHead = (s: number, e: number) =>
    Buffer.from(
      `--${boundary}\r\nContent-Type: ${type}\r\nContent-Range: bytes ${s}-${e - 1}/${size}\r\n\r\n`,
      "latin1",
    );
  let length = 0;
  for (const [s, e] of ranges) length += partHead(s, e).length + (e - s) + 2;
  length += Buffer.byteLength(`--${boundary}--`);
  write(206, {
    ...headers,
    "content-type": `multipart/byteranges; boundary=${boundary}`,
    "content-length": String(length),
  });
  if (head) return void res.end();
  for (const [s, e] of ranges) {
    res.write(partHead(s, e));
    await pipe(s, e);
    res.write("\r\n");
  }
  res.end(`--${boundary}--`);
}
