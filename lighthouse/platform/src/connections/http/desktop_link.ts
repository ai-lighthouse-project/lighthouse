// The desktop app's link (application_layer/server/api/apps.py's `desktop_link`; desktop.py's `app_token`): one
// WebSocket the desktop app opens to its platform, /api/desktop, over which it plays the browser for the native pages
// of the apps that ask `native_view` (apps/'s, step 15.5) until either side closes. Only the desktop app may use it:
// its first message is the home's token, which it reads from the home and no web page can; and a page's socket always
// says where the page is (Origin), where the desktop app's says nothing -- refused before it opens otherwise.
import { randomBytes, timingSafeEqual } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type { WebSocket } from "ws";

/** seconds the desktop app's token is waited for */
export const FIRST_WAIT = 10;

/** What the desktop app proves itself with: a secret in the home, readable by its user alone, made on first use. */
export function appToken(file: string): string {
  try {
    const token = fs.readFileSync(file, "utf8").trim();
    if (token) return token;
  } catch {
    // (none yet: made)
  }
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const token = randomBytes(32).toString("base64url");
  fs.writeFileSync(file, token, { mode: 0o600 });
  return token;
}

/** The link once its token is the home's: the apps' native pages' traffic (apps/: a sink until step 15.5). */
export type NativeLink = (send: (text: string) => void, close: () => void) => (text: string | null) => void;

export const NO_NATIVE_LINK: NativeLink = () => () => {};

/** An accepted link: its first message the home's token within FIRST_WAIT, else closed (1000; another token, 1008);
 * then each message handed to `link`, and what it sends sent, until either side closes. */
export function desktopLink(ws: WebSocket, tokenFile: string, link: NativeLink): void {
  let got: ((text: string | null) => void) | null = null;
  const timer = setTimeout(() => ws.close(1000), FIRST_WAIT * 1000);
  ws.on("message", (data, isBinary) => {
    const text = isBinary
      ? null
      : (Array.isArray(data) ? Buffer.concat(data) : Buffer.from(data as ArrayBuffer)).toString("utf8");
    if (got) {
      if (text !== null) got(text);
      return;
    }
    clearTimeout(timer);
    const want = Buffer.from(appToken(tokenFile), "utf8");
    const given = Buffer.from(text ?? "", "utf8");
    if (given.length !== want.length || !timingSafeEqual(given, want)) {
      ws.close(1008);
      return;
    }
    got = link(
      (t) => ws.send(t),
      () => ws.close(1000),
    );
  });
  ws.on("close", () => {
    clearTimeout(timer);
    got?.(null);
  });
  ws.on("error", () => {});
}
