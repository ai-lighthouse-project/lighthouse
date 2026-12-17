// A file pasted or dropped into a message, kept in the home for its agent to read (its media type by its name:
// shared/media_types.ts): agents.upload's -- what agents/ keeps, `<home>/uploads`.
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { mediaTypeOf } from "../shared/media_types.ts";

/** What a picture's media type is kept as. */
export const IMAGE_TYPES: Readonly<Record<string, string>> = {
  "image/png": ".png",
  "image/jpeg": ".jpg",
  "image/gif": ".gif",
  "image/webp": ".webp",
};

/** A name's media type, by its ending ("": none known). */
export function guessType(name: string): string {
  return mediaTypeOf(name) ?? "";
}

/** A picture's bytes (`data`) kept where the agent can read it -> {path}. ValueError (a caller's mistake): not a
 * picture of a type kept. */
export function saveUpload(folder: string, mime: string, data: Uint8Array, prefix = ""): { path: string } {
  const ext = IMAGE_TYPES[mime];
  if (ext === undefined) {
    const err = new Error(`unsupported image type: ${mime || "unknown"}`);
    err.name = "ValueError";
    throw err;
  }
  fs.mkdirSync(folder, { recursive: true });
  const file = path.join(folder, prefix + crypto.randomUUID().replace(/-/g, "") + ext);
  fs.writeFileSync(file, data);
  return { path: file };
}
