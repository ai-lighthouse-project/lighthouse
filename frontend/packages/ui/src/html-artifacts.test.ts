// The ```html blocks Chat draws live are the ones the agent layer's finder reads as pages (html-artifacts.cases.json:
// lighthouse/agents/knowledge/history/artifacts.py's `live_blocks` holds to the same cases, tests/test_agent_artifacts.py).
import { beforeAll, describe, expect, it } from "vitest";
import cases from "./html-artifacts.cases.json";
import { markdownHtml, replyBlocksFrom } from "./md";
import { HARNESS_INFO, loadVendored } from "./testing";

beforeAll(() => {
  loadVendored();
  replyBlocksFrom(() => HARNESS_INFO);
});

/** The live blocks a reply's markdown marks, each its source. */
function liveOf(text: string): string[] {
  const box = document.createElement("div");
  box.innerHTML = markdownHtml(text) ?? "";
  return [...box.querySelectorAll<HTMLElement>("[data-html]")].map((b) => decodeURIComponent(b.dataset.html || ""));
}

describe("the ```html blocks drawn live", () => {
  for (const c of cases.cases)
    it(c.name, () => {
      expect(liveOf(c.text)).toEqual(c.live);
    });
});
