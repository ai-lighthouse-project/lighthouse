import { chat, chatAs, expect, test } from "./test";
import { CLAUDE, openActor } from "./home";

for (const paged of [false, true])
  test(`open historical turn in ${paged ? "older page" : "watch window"} follows withdrawals and rejects late bodies`, async ({
    page,
  }) => {
    let revision = "before";
    let header: Record<string, unknown> = {};
    let replay = false;
    let all: Record<string, unknown>[] = [];
    let tail = "Latest";
    const replies = {
      before: ["Stored answer", "Withdraw this note"],
      changed: ["Stored answer", "Temporary report"],
      final: ["Stored answer", "Final report"],
    };
    const body = (r: keyof typeof replies): Record<string, unknown> => ({
      ...header,
      bare: false,
      replies: replies[r].map((text) => ({ kind: "text", text, message_type: "persistent_message" })),
    });
    const frame = await chatAs(page, (v) => {
      const turns = (v.turns as Record<string, unknown>[]).map((t) => {
        if (t.n === 12) {
          header = { ...t, bare: true, text: "Historical question", calls: 0, more: [], replies: [], replied: true };
          return replay ? body("final") : header;
        }
        return t.n === 15 ? { ...t, text: tail } : t;
      });
      all = turns;
      return {
        ...v,
        history_revision: revision,
        turns: paged && !replay ? turns.filter((t) => Number(t.n) >= 13) : turns,
        turns_from: paged && !replay ? 13 : v.turns_from,
      };
    });
    const requests: string[] = [];
    let release!: () => void;
    const delayed = new Promise<void>((done) => (release = done));
    let returned = false;
    await page.route(/\/api\/chat\/[^/?]+\?/, async (route) => {
      const q = new URL(route.request().url()).searchParams;
      if (paged && q.has("summaries")) {
        const from = Number(q.get("from")),
          to = Number(q.get("to"));
        // Supply summaries even for rows outside the five-turn fixture watch window.
        const turns = Array.from(
          { length: to - from },
          (_, i) =>
            all.find((t) => t.n === from + i) ?? {
              ...header,
              n: from + i,
              row_id: 1000 + from + i,
              text: "Question " + (from + i),
            },
        );
        return route.fulfill({ json: { history_revision: revision, turns, turns_from: from, turns_count: 16 } });
      }
      if (q.get("from") !== "12" || q.get("to") !== "13") return route.fallback();
      const at = revision as keyof typeof replies;
      requests.push(at);
      if (at === "changed") await delayed;
      await route.fulfill({ json: { history_revision: at, turns: [body(at)], turns_from: 12, turns_count: 16 } });
      if (at === "changed") returned = true;
    });
    try {
      await openActor(page, CLAUDE);
      const old = chat(page).locator("#fl-turn-12");
      await old.locator(".fl-head").click();
      await expect(old).toContainText("Withdraw this note");
      tail = "Unrelated tail append";
      frame.again();
      await expect(chat(page).locator("#fl-turn-15")).toContainText(tail);
      await expect(old).toContainText("Withdraw this note");
      expect(requests).toEqual(["before"]);
      const tall = (await old.boundingBox())!.height;
      revision = "changed";
      frame.again();
      await expect(old).not.toContainText("Withdraw this note");
      await expect.poll(() => requests).toContain("changed");
      // read again (its answer held back): "Loading" in its place, held at the height it was drawn at -- nothing under it
      // moved -- and none of its old words
      await expect(old).toContainText("Loading");
      expect(Math.abs((await old.boundingBox())!.height - tall)).toBeLessThanOrEqual(1);
      revision = "final";
      frame.again();
      await expect(old).toContainText("Final report");
      release();
      await expect.poll(() => returned).toBe(true);
      // Let the panel process the superseded response and the next frame.
      tail = "After the late response";
      frame.again();
      await expect(chat(page).locator("#fl-turn-15")).toContainText(tail);
      await expect(old).not.toContainText("Temporary report");
      await expect(old).not.toContainText("Withdraw this note");
      await expect(old).toContainText("Final report");
      expect(requests).toEqual(["before", "changed", "final"]);
      const visible = await old.innerText();
      replay = true;
      revision = "replayed";
      tail = "Fresh replay";
      frame.again();
      await expect(chat(page).locator("#fl-turn-15")).toContainText(tail);
      expect(await old.innerText()).toBe(visible);
    } finally {
      release();
    }
  });
