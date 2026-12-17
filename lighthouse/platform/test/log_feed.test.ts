// The log service's feed followed through an outage (log_service.ts's `commits`): an instance whose server is not reached
// has its copy service take the feed and end it at once, each time. Before, every end was said and rung as the whole
// home changed (`told(null)`), once a second for the whole outage; now its loss is said once and its return once, the
// retries back off to FEED_RETRY.most, and the home is rung once, as the feed holds again.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { FEED_RETRY, LogService } from "../src/connections/services/log_service.ts";
import { Home } from "../src/shared/home_folder.ts";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/** A feed that ends at once, as a copy's whose server is not reached; or, the server back, one that holds and brings
 * a commit of group g. */
function feedOf(down: () => boolean) {
  let cancelled = false;
  return {
    cancel: () => void (cancelled = true),
    async *[Symbol.asyncIterator]() {
      if (down()) throw new Error("the server's log service is not reached from this machine");
      await sleep(5);
      yield { kind: "rows", tag: { gatherer: "g" } };
      while (!cancelled) await sleep(5);
    },
  };
}

describe("the log service's feed through an outage", () => {
  it("says its loss and its return once each, backs off, and rings the whole home once it holds again", async () => {
    const log = new LogService(new Home(fs.mkdtempSync(path.join(os.tmpdir(), "gx-feed-"))));
    let down = true;
    let opened = 0;
    log.feed = async () => (opened++, feedOf(() => down)) as never;
    const said: string[] = [];
    const told: (string | null)[] = [];
    // (time scaled 1:100: first 1 s, most 10 s, held 3 s -- a 5-minute outage in 3 s)
    const scale = { first: FEED_RETRY.first / 100, most: FEED_RETRY.most / 100, held: FEED_RETRY.held / 100 };
    const stop = log.commits(
      (g) => void told.push(g),
      (l) => void said.push(l),
      scale,
    );
    await sleep(3000); // the outage
    const during = { said: said.length, rung: told.filter((g) => g === null).length, opened };
    down = false;
    await sleep(Math.max(scale.most, scale.held) + 200); // the server back: its next retry holds
    stop();
    log.close();
    assert.deepEqual(during.said, 1, said.join("\n")); // its loss, once
    assert.equal(during.rung, 0); // no whole-home ring while it stays lost
    assert.ok(during.opened <= 3000 / scale.most + 6, `opened ${during.opened} times`); // backed off: ~1 a "10 s"
    assert.deepEqual(said.slice(1), ["platform: the log service's feed followed again"]);
    assert.deepEqual(told, [null, "g"]); // rung once as it is back, then its commits as before
  });
});
