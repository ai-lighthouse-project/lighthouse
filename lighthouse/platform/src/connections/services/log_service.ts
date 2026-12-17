// The link to the log service (DESIGN.md, step 15, section 2): the home's run/log.sock, log.json's calls (the
// generated client, log_client.gen.ts, over utils/rpc's client.ts) -- an app's events written by group, read, and
// what is written followed as it commits (`follow`: the Python platform's hub.py's LogChanges) -- connected on its
// first call, and again on the next once its connection has ended (the log service restarted).
import { RpcError } from "../../../../utils/rpc/client.ts";
import type { Feed, LogCalls } from "../../interfaces/services.ts";
import type { Home } from "../../shared/home_folder.ts";
import { LogClient } from "./log_service_client.gen.ts";

/** How long a write waits for its answer (core/clients/log.py's WRITE_WAIT, the same): past the 30 s of any other call,
 * at least 3x an index's build on a log from before it (the log service's first commit after a restart that brings one;
 * step 39's, 10-15 s on a log of 5.5 GB) -- a write timed out is held and sent again (event_writes.ts), while the one
 * sent first is still committed (utils/rpc's server runs it on): an event with no id written twice. */
export const WRITE_WAIT_MS = 120_000;
/** A lost feed followed again (`commits`): after `first` ms, doubled each time it ends again to `most`; followed again
 * for good once it has held `held` ms (or brought a commit). */
export const FEED_RETRY = { first: 1000, most: 10_000, held: 3000 };
export const WRITES = new Set(["open", "declare", "insert", "withdraw", "counts"]);

export class LogService implements LogCalls {
  readonly client: LogClient;

  constructor(home: Home) {
    this.client = LogClient.connect(home.logSocket, { connectMs: 2000 }); // (log.json names no callers)
  }

  async call(op: string, args: Record<string, unknown> = {}): Promise<unknown> {
    if (!WRITES.has(op)) return this.client.rpc.call(op, args, {});
    let until: number | undefined;
    for (;;) {
      if (until !== undefined) {
        try {
          await this.client.rpc.ping({ timeoutMs: 500 });
        } catch (err) {
          if (performance.now() >= until) throw err;
          await new Promise((resolve) => setTimeout(resolve, 100));
          continue;
        }
      }
      try {
        return await this.client.rpc.call(op, args, { timeoutMs: WRITE_WAIT_MS });
      } catch (err) {
        // Replay only after the server explicitly said it did not admit this write.
        if (!(err instanceof RpcError) || err.kind !== "refused" || err.details.server_move !== true) throw err;
        until ??= performance.now() + 30_000;
        const left = until - performance.now();
        if (left <= 0) throw err;
        await new Promise((resolve) => setTimeout(resolve, Math.min(left, 100)));
      }
    }
  }

  async feed(op: string, args: Record<string, unknown> = {}): Promise<Feed> {
    const got = await this.client.rpc.call(op, args);
    if (!got || typeof got !== "object" || !(Symbol.asyncIterator in got))
      throw new RpcError("invalid", `${op} answered no feed`);
    return got as Feed;
  }

  /** Each commit's group told (`told`: null, a change of no one group's, or the feed followed again after it was
   * lost) as the log service's `follow` feed gives it -> what stops it. A feed that ends is followed again after
   * FEED_RETRY.first ms, then twice as long each time it ends again, FEED_RETRY.most at most; and it counts as followed
   * again only once it has held FEED_RETRY.held ms or brought a commit: an instance whose server is not reached has
   * its copy service take the feed and end it at once, each time -- said, and the whole home rung (`told(null)`), once
   * a second for as long as the server stayed away, every page's home read again each time. Its loss is said once,
   * and its return once. */
  commits(
    told: (group: string | null) => void,
    say: (line: string) => void,
    timing: { first: number; most: number; held: number } = FEED_RETRY,
  ): () => void {
    let following = true;
    let feed: { cancel(): void } | null = null;
    void (async () => {
      let lost = false;
      let wait = timing.first;
      const back = () => {
        if (!lost) return;
        lost = false;
        wait = timing.first;
        say("platform: the log service's feed followed again");
        told(null);
      };
      while (following) {
        let held: ReturnType<typeof setTimeout> | null = null;
        try {
          const f = await this.feed("follow", {});
          feed = f;
          if (lost) held = setTimeout(back, timing.held);
          else wait = timing.first;
          for await (const c of f as AsyncIterable<Record<string, unknown>>) {
            back();
            if (["rows", "revived", "withdrawn"].includes(String(c.kind))) {
              const tag = c.tag && typeof c.tag === "object" ? (c.tag as Record<string, unknown>) : {};
              told(typeof tag.gatherer === "string" ? tag.gatherer : null);
            }
          }
        } catch (err) {
          if (!lost && following)
            say(`platform: the log service's feed ended (${(err as Error).message}): followed again as it answers`);
          lost = true;
        } finally {
          if (held) clearTimeout(held);
        }
        if (!following) break;
        await new Promise((r) => setTimeout(r, wait));
        if (lost) wait = Math.min(wait * 2, timing.most);
      }
    })();
    return () => {
      following = false;
      feed?.cancel();
    };
  }

  close(): void {
    this.client.rpc.close();
  }
}
