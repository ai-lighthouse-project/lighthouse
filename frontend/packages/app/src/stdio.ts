// The process an app's backend runs in, as the platform starts it (the interface's README, "An app's process"): its
// stdin and stdout the protocol's, its stderr its log; marked LIGHTHOUSE_APP (its name); its clock held behind the
// computer's by LIGHTHOUSE_CLOCK_BEHIND seconds, where set (a test harness's fixed clock). As lighthouse_app's take_stdio and
// held_clock, both done as @lighthouse/app is first imported in such a process -- before the app's own modules run -- so
// that what is printed from then on, the app's or a library's, lands in its log:
//
//   - the protocol's pipes are held on descriptors of their own, which no child process inherits (Node opens each
//     close-on-exec); descriptor 1 is then the log (stderr's), so console.log and a child given the process's stdout
//     write there; descriptor 0 is /dev/null. Where that cannot be done (no /dev/fd: Windows), the protocol keeps 0 and
//     1, and process.stdout writes to stderr.
//   - the mark is taken out of its environment, which its children inherit: a child that imports @lighthouse/app is no app.
import fs from "node:fs";
import net from "node:net";
import type { Readable, Writable } from "node:stream";

/** The app's name, which the platform starts its process with. */
export const NAME_ENV = "LIGHTHOUSE_APP";
/** Seconds the app's clock is behind the computer's: a test harness's fixed clock, which its apps keep too. */
export const CLOCK_ENV = "LIGHTHOUSE_CLOCK_BEHIND";

let taken: { input: Readable; output: Writable } | null = null;
let startedAs = "";
let held = false;

/** The name the platform started this process with ("" for none: not an app's process). */
export const startedName = (): string => startedAs || process.env[NAME_ENV] || "";

/** A new descriptor of what `fd` is, close-on-exec: null where there is no /dev/fd. */
function copyOf(fd: number, flags: number): number | null {
  try {
    return fs.openSync(`/dev/fd/${fd}`, flags);
  } catch {
    return null;
  }
}

/** `fd` (open) made `path` by closing it and opening `path`, which takes the lowest descriptor free: whether it did
 * (if not, `fd` is left closed). */
function reopenAs(fd: number, path: string, flags: number): boolean {
  try {
    fs.closeSync(fd);
    const got = fs.openSync(path, flags);
    if (got === fd) return true;
    fs.closeSync(got);
  } catch {
    // (left closed: nothing reads or writes it)
  }
  return false;
}

const reader = (fd: number): Readable => {
  try {
    return new net.Socket({ fd, readable: true, writable: false }); // a pipe: read as it comes
  } catch {
    return fs.createReadStream("", { fd }); // a file
  }
};
const writer = (fd: number): Writable => {
  try {
    return new net.Socket({ fd, readable: false, writable: true });
  } catch {
    return fs.createWriteStream("", { fd });
  }
};

/** The process's real stdin and stdout, the protocol's from now on -> {input, output}; once: taken again, the same. */
export function takeStdio(): { input: Readable; output: Writable } {
  if (taken) return taken;
  startedAs = process.env[NAME_ENV] || startedAs;
  delete process.env[NAME_ENV];
  if (startedAs) process.env.LIGHTHOUSE_APP_PARENT = startedAs; // (its children: no app of their own, step 28)
  const { O_RDONLY, O_WRONLY } = fs.constants;
  let inFd = 0,
    outFd = 1,
    logged = false; // descriptor 1 the log's
  if (process.platform !== "win32") {
    const o = copyOf(1, O_WRONLY);
    if (o !== null) {
      outFd = o;
      logged = reopenAs(1, "/dev/fd/2", O_WRONLY);
    }
    const i = copyOf(0, O_RDONLY);
    if (i !== null) {
      inFd = i;
      reopenAs(0, "/dev/null", O_RDONLY);
    }
  }
  if (!logged) {
    // (descriptor 1 is the protocol's still, or none: what is printed goes to the log all the same)
    const err = process.stderr;
    process.stdout.write = err.write.bind(err) as typeof process.stdout.write;
  }
  taken = { input: reader(inFd), output: writer(outFd) };
  return taken;
}

/** Date held behind the computer's clock by CLOCK_ENV's seconds, when it says some: `Date.now()` and `new Date()`. */
export function heldClock(): void {
  const behind = Number(process.env[CLOCK_ENV] || 0);
  if (held || !behind) return;
  held = true;
  const Real = Date,
    real = Date.now.bind(Date);
  const now = () => real() - behind * 1000;
  globalThis.Date = new Proxy(Real, {
    construct: (target, args, made) => Reflect.construct(target, args.length ? args : [now()], made),
    apply: () => new Real(now()).toString(),
    get: (target, key, receiver) => (key === "now" ? now : Reflect.get(target, key, receiver)),
  });
}
