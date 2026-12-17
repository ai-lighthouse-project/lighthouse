// AN AGENT'S FILES as its Chat shows them -- a picture its message shows (`![..](/path.png)`), a path in it made a link
// -- read on the agent's machine, as the agent's own tools read them. The system tier's, under `chat`:
//
//     agents.paths       {channel, paths, group?} -> {machine, paths: [{path, type}]}: what is at each of `paths` on the
//                        agent's machine -- `path` as written there (a relative one from its executor's folder, `~`
//                        its user's home), `type` "file", "folder" or "other" (a link: what it points to), null where
//                        nothing is, or where the agent may not reach
//     agents.image_file  {channel, path, group?} -> {type, data, path}: a picture file on the agent's machine, its media
//                        type by its name, its path as there (as agents.paths says it) -- refused: not a picture a
//                        browser shows, bigger than MOST_IMAGE_BYTES, not there
//
// WHERE: the agent's executor (DESIGN.md, step 25), as the executor rule finds it open (relationships/' executorFor:
// serving.ts's heldExecutor -- its own window, else its task's, else its Local one at its folder), its `stat` and
// `read` asked by the platform itself, for no agent: on that executor's machine, only what it may reach (its folder,
// the temporary folder), and nothing written to the agent's history. None open -- an agent whose harness runs its own
// tools, one not started here -- this machine's files, read by the platform (a relative path from the agent's folder).
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { AppError, type Answer, type CallContext } from "../interfaces/dispatch.ts";
import type { AgentsParts, Row } from "../interfaces/agents.ts";
import type { Instance, ToolResult } from "../interfaces/apps.ts";
import { LOCAL } from "../interfaces/machines.ts";
import { mediaTypeOf } from "../shared/media_types.ts";
import { asText, textOf as textIn } from "../shared/text.ts";
import { notFound } from "./errors.ts";

/** The most paths one agents.paths asks of (the executor's `stat` answers as many at once: MOST_STATS). */
export const MOST_PATHS = 64;
/** The biggest picture shown: the most one executor `read` gives (its READ_MOST). */
export const MOST_IMAGE_BYTES = 8 << 20;
/** The pictures shown: those a browser draws in an <img>. */
export const PICTURE_TYPES: ReadonlySet<string> = new Set([
  "image/png",
  "image/jpeg",
  "image/gif",
  "image/webp",
  "image/svg+xml",
  "image/bmp",
  "image/x-icon",
  "image/avif",
]);

/** What is at a path: as said there, and its kind (null: nothing, or not reached). */
export interface PathSeen {
  path: string;
  type: string | null;
}

type Parts = Pick<AgentsParts, "agents" | "executorFor" | "callTool">;

export class AgentFiles {
  private p: Parts;

  constructor(parts: Parts) {
    this.p = parts;
  }

  /** agents.paths (module doc). */
  async paths(_c: CallContext, a: Row): Promise<Row> {
    const channel = channelOf(a);
    const asked = a.paths;
    if (!Array.isArray(asked) || !asked.every((x) => typeof x === "string" && x.trim()))
      throw new AppError("paths: a list of paths", 400);
    if (asked.length > MOST_PATHS) throw new AppError(`paths: ${MOST_PATHS} at most`, 400);
    const paths = asked as string[];
    const [session, window] = await this.whereOf(channel);
    if (window === null) return { machine: LOCAL, paths: paths.map((p) => seenHere(p, folderOf(session))) };
    const got = await this.ask(window, "stat", { paths });
    const stats = Array.isArray(got.stats) ? (got.stats as Row[]) : [];
    return { machine: window.machine || LOCAL, paths: paths.map((p, i) => seenThere(p, stats[i])) };
  }

  /** agents.image_file (module doc). */
  async imageFile(_c: CallContext, a: Row): Promise<Row> {
    const channel = channelOf(a);
    const file = textIn(a.path).trim();
    if (!file) throw new AppError("path: which file?", 400);
    const type = mediaTypeOf(file) ?? "";
    if (!PICTURE_TYPES.has(type)) throw new AppError(`${file}: not a picture (${type || "no known type"})`, 400);
    const [session, window] = await this.whereOf(channel);
    if (window === null) return { type, ...readHere(file, folderOf(session)) };
    const got = await this.ask(window, "read", { path: file });
    if (typeof got.cut === "number" && got.cut > 0) throw tooBig(file, Number(got.size));
    const content = typeof got.content === "string" ? got.content : "";
    return {
      type,
      data: Buffer.from(content, got.encoding === "base64" ? "base64" : "utf8"),
      path: typeof got.path === "string" ? got.path : file,
    };
  }

  /** Its answers, as agents/ registers them with the gate. */
  answers(): Record<string, Answer> {
    return {
      "agents.paths": (c, a) => this.paths(c, a),
      "agents.image_file": (c, a) => this.imageFile(c, a),
    };
  }

  /** The agent's session (null: none of the platform's) and the executor window that runs its machine tools now (null:
   * none open). */
  private async whereOf(channel: string): Promise<[Row | null, Instance | null]> {
    let session: Row | null = null;
    try {
      session = (await this.p.agents.call("session", { agent: channel })) as Row;
    } catch (err) {
      if (!notFound(err)) throw err;
    }
    const window = session && this.p.executorFor ? await this.p.executorFor(session) : null;
    return [session, window];
  }

  /** Tool `tool` of executor window `window`, asked for no agent -> its JSON answer; its refusal an AppError in its
   * words. */
  private async ask(window: Instance, tool: string, args: Row): Promise<Row> {
    if (!this.p.callTool) throw new AppError("this platform asks no executor", 404);
    const got = await this.p.callTool(window, tool, args);
    const text = textOf(got);
    if (got.isError) throw new AppError(text || `${tool} failed`, 404);
    try {
      const answer = JSON.parse(text) as unknown;
      if (answer && typeof answer === "object") return answer as Row;
    } catch {
      // (not JSON: said below)
    }
    throw new AppError(`${tool}: the executor answered no JSON`, 502);
  }
}

const channelOf = (a: Row): string => {
  const c = textIn(a.channel).trim();
  if (!c) throw new AppError("channel: which agent?", 400);
  return c;
};

/** The folder a relative path is from, where the platform reads this machine's files: the agent's (null: none known). */
const folderOf = (session: Row | null): string | null =>
  session && typeof session.cwd === "string" && session.cwd ? session.cwd : null;

/** A tool result's text: its first text part. */
function textOf(got: ToolResult): string {
  for (const part of got.content)
    if (part && typeof part === "object" && (part as Row).type === "text") return asText((part as Row).text);
  return "";
}

/** What the executor's `stat` said of one path (none, or refused: nothing reached). */
function seenThere(given: string, s: Row | undefined): PathSeen {
  if (!s || s.refused || !s.exists) return { path: given, type: null };
  const kind = s.type === "link" ? s.points_to : s.type;
  return { path: typeof s.path === "string" ? s.path : given, type: typeof kind === "string" ? kind : null };
}

/** `file` on this machine: `~` its user's home, a relative one from `folder` (none: not reached). */
function here(file: string, folder: string | null): string | null {
  const p = file === "~" ? os.homedir() : file.startsWith("~/") ? path.join(os.homedir(), file.slice(2)) : file;
  if (path.isAbsolute(p)) return path.normalize(p);
  return folder ? path.join(folder, p) : null;
}

/** What is at `given` on this machine. */
function seenHere(given: string, folder: string | null): PathSeen {
  const p = here(given, folder);
  if (p === null) return { path: given, type: null };
  try {
    const st = fs.statSync(p);
    return { path: p, type: st.isDirectory() ? "folder" : st.isFile() ? "file" : "other" };
  } catch {
    return { path: p, type: null };
  }
}

/** A picture file on this machine, whole, and its path. */
function readHere(file: string, folder: string | null): { data: Buffer; path: string } {
  const p = here(file, folder);
  if (p === null) throw new AppError(`${file}: a relative path, and the agent's folder isn't known`, 400);
  let st: fs.Stats;
  try {
    st = fs.statSync(p);
  } catch {
    throw new AppError(`${file}: no such file`, 404);
  }
  if (!st.isFile()) throw new AppError(`${file}: not a file`, 404);
  if (st.size > MOST_IMAGE_BYTES) throw tooBig(file, st.size);
  return { data: fs.readFileSync(p), path: p };
}

const tooBig = (file: string, size: number): AppError =>
  new AppError(
    `${file}: too big to show (${(size / (1 << 20)).toFixed(1)} MB; ${MOST_IMAGE_BYTES >> 20} MB at most)`,
    413,
  );
