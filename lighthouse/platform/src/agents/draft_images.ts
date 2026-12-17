// Move Lighthouse-managed image uploads and replace their references after the destination confirms storage.
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { AppError } from "../interfaces/dispatch.ts";
import { IMAGE_TYPES } from "./uploads.ts";

type Row = Record<string, unknown>;
export type ImageUpload = { type: string; data: string };
type StoreImages = (images: ImageUpload[]) => Promise<Row | null>;

// Bound each remote batch to the platform's usual app body size before encoding it for the peer router.
const MAX_BYTES = 40_000_000;
const TYPES = new Map(Object.entries(IMAGE_TYPES).map(([mime, ext]) => [ext, mime]));

export function draftUploadPrefix(draft: string): string {
  if (!/^[A-Za-z0-9_-]{1,100}$/.test(draft)) throw new AppError("Invalid Launcher draft.", 400);
  return "draft-" + draft + "-";
}

/** Chat's upload is attached to one channel across reloads and retries. */
export function chatUploadPrefix(channel: string): string {
  return "chat-" + createHash("sha256").update(channel).digest("hex") + "-";
}

function tooLarge(): AppError {
  return new AppError("Images sent to another machine can be up to 40 MB per message.", 400);
}

/** Only recognize generated upload references scoped to this draft. Other image tags stay as typed. */
export async function stageDraftImages(
  folder: string,
  draft: string,
  text: string,
  send: StoreImages,
): Promise<{ text: string }> {
  return stageUploadedImages(folder, draftUploadPrefix(draft), text, () => Promise.resolve(send));
}

export async function stageUploadedImages(
  folder: string,
  namePrefix: string,
  text: string,
  destination: () => Promise<StoreImages | null>,
  check?: (uploads: string) => void,
): Promise<{ text: string }> {
  const base = path.resolve(folder);
  const uploads = (base.endsWith(path.sep) ? base : base + path.sep).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  check?.(uploads);
  const prefix = uploads + namePrefix;
  const tag = new RegExp("\\[Image: " + prefix + "([a-f0-9]{32}(\\.png|\\.jpg|\\.gif|\\.webp))\\]", "g");
  const files = new Map<string, { name: string; type: string }>();
  for (const match of text.matchAll(tag)) {
    files.set(match[0], { name: namePrefix + match[1], type: TYPES.get(match[2])! });
  }
  if (!files.size) return { text };
  const send = await destination();
  if (!send) return { text };

  let remaining = MAX_BYTES;
  const images = [...files.values()].map(({ name, type }) => {
    let data: Buffer;
    try {
      const fd = fs.openSync(
        path.join(folder, name),
        fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW | fs.constants.O_NONBLOCK,
      );
      try {
        const stat = fs.fstatSync(fd);
        if (!stat.isFile() || !stat.size) throw new Error("not a stored image");
        if (stat.size > remaining) throw tooLarge();
        data = fs.readFileSync(fd);
      } finally {
        fs.closeSync(fd);
      }
    } catch (error) {
      if (error instanceof AppError) throw error;
      throw new AppError("An attached image is unavailable. Attach it again in this draft.", 400);
    }
    remaining -= data.length;
    if (remaining < 0) throw tooLarge();
    return { type, data: data.toString("base64") };
  });

  const result = await send(images);
  const paths = result?.paths;
  if (
    !Array.isArray(paths) ||
    paths.length !== files.size ||
    paths.some((name) => typeof name !== "string" || !path.isAbsolute(name) || /[\r\n\]]/.test(name))
  ) {
    throw new AppError("The selected Lighthouse didn't confirm image storage.", 502);
  }
  const replacements = new Map([...files.keys()].map((tag, index) => [tag, "[Image: " + paths[index] + "]"]));
  return { text: text.replace(tag, (match) => replacements.get(match)!) };
}

/** The peer router has authorized the group for both ends. Names are generated on this destination. */
export function storeDraftImages(folder: string, body: Row, from?: string): { paths: string[] } {
  if (body.discardAttempt !== undefined) {
    fs.rmSync(attemptFolder(folder, body.discardAttempt, from, body.gatherer), { recursive: true, force: true });
    return { paths: [] };
  }
  const attempt = body.attempt === undefined ? null : attemptFolder(folder, body.attempt, from, body.gatherer);
  if (!Array.isArray(body.images) || !body.images.length) throw new AppError("Expected attached images.", 400);
  let remaining = MAX_BYTES;
  const images = body.images.map((image: { type?: string; data?: string } | null) => {
    const ext = typeof image?.type === "string" && Object.hasOwn(IMAGE_TYPES, image.type) && IMAGE_TYPES[image.type];
    const encoded = image?.data;
    if (!ext || typeof encoded !== "string" || !encoded) throw new AppError("Invalid attached image.", 400);
    if (encoded.length > 4 * Math.ceil(remaining / 3)) throw tooLarge();
    const bytes = Buffer.from(encoded, "base64");
    if (!bytes.length || bytes.toString("base64") !== encoded) throw new AppError("Invalid attached image bytes.", 400);
    remaining -= bytes.length;
    if (remaining < 0) throw tooLarge();
    const key = createHash("sha256")
      .update(JSON.stringify([body.gatherer, ext]))
      .update(bytes)
      .digest("hex");
    return { name: path.join(folder, "peer-" + key + ext), bytes };
  });
  fs.mkdirSync(folder, { recursive: true });
  if (attempt) {
    // An attempt owns its own paths, so discarding it cannot break another accepted send.
    fs.mkdirSync(attempt, { mode: 0o700 });
    try {
      const paths = images.map(({ name, bytes }) => {
        const staged = path.join(attempt, path.basename(name));
        fs.writeFileSync(staged, bytes, { mode: 0o600 });
        return staged;
      });
      return { paths };
    } catch (err) {
      fs.rmSync(attempt, { recursive: true, force: true });
      throw err;
    }
  }
  return {
    paths: images.map(({ name, bytes }) => {
      // Retrying the same upload writes the same path, and nobody sees a partially written image.
      const temporary = fs.mkdtempSync(path.join(folder, ".image-"));
      try {
        const staged = path.join(temporary, "image");
        fs.writeFileSync(staged, bytes, { mode: 0o600 });
        fs.renameSync(staged, name);
      } finally {
        fs.rmSync(temporary, { recursive: true, force: true });
      }
      return name;
    }),
  };
}

function attemptFolder(folder: string, attempt: unknown, from: string | undefined, group: unknown): string {
  if (!from || typeof attempt !== "string" || !/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(attempt))
    throw new AppError("Invalid Chat attachment attempt.", 400);
  const key = createHash("sha256")
    .update(JSON.stringify([from, group, attempt]))
    .digest("hex");
  return path.join(folder, "chat-attempt-" + key);
}
