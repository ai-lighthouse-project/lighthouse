// What an agent made for the user to look at, as Chat shows it (chat/artifacts/): a page it published a card among its
// turn's replies, a link the page opens (in a Browser: frame/links.ts); each kind by its display (registry.ts) -- a
// visualization a button to where its reply draws it, one deleted neither, a kind with no display by its title; a list
// one line each; a live page found by its key, as the agent layer keys it.
import { act, render } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { replyOf } from "../../core/api/testing";
import { loadVendored } from "@lighthouse/ui/testing";
import type { Artifact } from "../types";
import { AT, showEveryKind, testPage, turn, withTurns } from "../testing";
import { useSide } from "../side/store";
import { ArtifactCard } from "./ArtifactCard";
import { ArtifactList } from "./ArtifactList";
import { displayOf, liveBlockOf, titleOf } from "./registry";

const URL = "https://claude.ai/artifact/PY6pvhQbA3y95JFVp1rkod";
const art = (more: Partial<Artifact> = {}): Artifact => ({
  kind: "page",
  key: "b680b2ae",
  title: "Platform file map",
  action: "made",
  version: "1796328478-a79d",
  show: { url: URL },
  at: AT,
  row: 12,
  n: 0,
  ...more,
});

beforeAll(() => loadVendored());
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime((AT + 60) * 1000);
  showEveryKind();
});
afterEach(() => {
  vi.useRealTimers();
  document.body.replaceChildren();
});

describe("a turn's artifact", () => {
  it("is a card among its replies, under its message, a link to the page", () => {
    const t = turn(0, {
      replies: [replyOf({ kind: "text", text: "Published it." }), replyOf({ kind: "artifact", artifact: art() })],
    });
    const node = testPage([t]).page.draw();
    const card = node.querySelector<HTMLAnchorElement>("#fl-turn-0 a.art-card")!;
    expect(card.getAttribute("href")).toBe(URL);
    expect(card.querySelector(".art-kind")!.textContent).toBe("Page");
    expect(card.querySelector(".art-title")!.textContent).toBe("Platform file map");
    // after the message it came with
    const message = node.querySelector("#fl-turn-0 .fl-reply")!;
    expect(message.compareDocumentPosition(card) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("the session's artifacts, under the conversation", () => {
  it("folded to their count; opened, one line each, the latest said first as the view gives them", () => {
    useSide.getState().openArtifacts(false);
    const t = turn(0, { replies: [replyOf({ kind: "text", text: "Done." })] });
    const { page } = testPage([t]);
    page.draw(withTurns([t], { artifacts: [art({ kind: "doc", key: "d1", title: "Design" }), art()] }));
    const head = document.querySelector<HTMLButtonElement>(".fl-below .art-sec > .fl-h")!;
    expect(head.textContent).toBe("▶2 artifacts");
    act(() => head.click());
    expect(
      [...document.querySelectorAll(".fl-below .art-sec .art-list .art-card.line .art-title")].map(
        (x) => x.textContent,
      ),
    ).toEqual(["Design", "Platform file map"]);
    act(() => useSide.getState().openArtifacts(false));
    page.draw(withTurns([t]));
    expect(document.querySelector(".art-sec")).toBeNull(); // none: no section
  });
});

describe("an artifact's card, by its kind", () => {
  it("a page changed: what was done beside its kind; deleted: crossed out, nothing to open", () => {
    const { container } = render(
      <>
        <ArtifactCard a={art({ action: "changed" })} />
        <ArtifactCard a={art({ action: "deleted", title: "" })} />
      </>,
    );
    const [changed, gone] = [...container.querySelectorAll(".art-card")];
    expect(changed.tagName).toBe("A");
    expect(changed.querySelector(".art-kind")!.textContent).toBe("Page · Updated");
    expect(gone.tagName).toBe("SPAN");
    expect(gone.classList.contains("gone")).toBe(true);
    expect(gone.querySelector(".art-title")!.textContent).toBe("A page"); // (no title: its display's words)
  });

  it("a visualization: a button to where its reply draws it; a kind with no display, by its title and link", () => {
    const { container } = render(
      <>
        <ArtifactCard a={art({ kind: "html", key: "html:41abc0e87fd4ab1d", title: "", show: { index: 0 } })} />
        <ArtifactCard a={art({ kind: "slides", title: "Q3 review" })} />
      </>,
    );
    const [chart, other] = [...container.querySelectorAll(".art-card")];
    expect(chart.tagName).toBe("BUTTON");
    expect(chart.textContent).toBe("VisualizationA visualization");
    expect(other.tagName).toBe("A");
    expect(other.getAttribute("href")).toBe(URL);
    expect(other.querySelector(".art-kind")!.textContent).toBe("Artifact");
    expect([displayOf("slides").word, titleOf(art({ kind: "slides", title: "" }))]).toEqual([
      "Artifact",
      "An artifact",
    ]);
  });
});

describe("a list of artifacts", () => {
  it("one line each in the order given; none, what it was given for none", () => {
    const { container, rerender } = render(
      <ArtifactList artifacts={[art(), art({ kind: "doc", key: "d1", title: "Design" })]} />,
    );
    expect(
      [...container.querySelectorAll(".art-list > li > .art-card.line .art-title")].map((t) => t.textContent),
    ).toEqual(["Platform file map", "Design"]);
    rerender(<ArtifactList artifacts={[]} empty={<p className="none">Nothing yet.</p>} />);
    expect(container.querySelector(".art-list")).toBeNull();
    expect(container.querySelector(".none")!.textContent).toBe("Nothing yet.");
  });
});

describe("a live page, found by its key", () => {
  it("the block whose source's SHA-1 the key begins with (the agent layer's `html:` and 16 hex)", async () => {
    const box = document.createElement("div");
    for (const source of ["<p>A note.</p>", "<svg><rect/></svg>"]) {
      const b = box.appendChild(document.createElement("div"));
      b.className = "md-html";
      b.dataset.html = encodeURIComponent(source);
    }
    document.body.append(box);
    let found: HTMLElement | null = null;
    await act(async () => {
      found = await liveBlockOf(art({ kind: "html", key: "html:41abc0e87fd4ab1d" }));
    });
    expect(found).toBe(box.children[1]);
    expect(await liveBlockOf(art({ kind: "html", key: "html:0000000000000000" }))).toBeNull();
  });
});
