// Live HTML in an agent's reply (html-blocks.ts): a closed ```html block marked, drawn only where asked (`live`), in a
// frame sandboxed with scripts but no origin of its own; its height taken only from its own frame; drawn again in a
// new theme; kept as its reply is drawn again. (jsdom runs no frame's page, has no IntersectionObserver -- a block is
// drawn at once -- and no moveBefore: stood in for where keeping is tested.)
import { act, cleanup, fireEvent, render } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import {
  ERROR_CHARS,
  errorOf,
  htmlFence,
  isLiveHtml,
  MAX_ERRORS,
  MAX_PX,
  MIN_PX,
  pageOf,
  SANDBOX,
  setKeeping,
  START_PX,
  type LiveOptions,
  type PageError,
} from "./html-blocks";
import { Markdown } from "./Markdown";
import { markdownHtml, replyBlocksFrom } from "./md";
import { HARNESS_INFO, loadVendored } from "./testing";

beforeAll(() => {
  loadVendored();
  replyBlocksFrom(() => HARNESS_INFO);
});
afterEach(() => {
  cleanup();
  document.documentElement.dataset.theme = "dark";
});

const PAGE = '<div id="plot">a plot</div>\n<script>document.getElementById("plot").textContent = "drawn";</script>';
const REPLY = "Here it is:\n\n```html\n" + PAGE + "\n```\n";
const frameIn = (c: HTMLElement) => c.querySelector<HTMLIFrameElement>("iframe.md-html-frame");

/** moveBefore as a browser with it moves (keeping a frame's page there; here, only where it goes). */
function withMoveBefore(run: () => void): void {
  const proto = Element.prototype as unknown as { moveBefore?: (n: Node, c: Node | null) => void };
  const had = proto.moveBefore;
  proto.moveBefore = function (this: Element, n: Node, c: Node | null) {
    this.insertBefore(n, c);
  };
  try {
    run();
  } finally {
    if (had) proto.moveBefore = had;
    else delete proto.moveBefore;
  }
}

describe("a ```html block", () => {
  it("is marked to be drawn once it is closed; one still streaming in, or ```html source, is code", () => {
    const done = markdownHtml(REPLY) ?? "";
    expect(done).toContain('class="md-html"');
    expect(done).toContain(`data-html="${encodeURIComponent(PAGE)}"`);
    expect(markdownHtml("```html\n<div>half a pa") ?? "").not.toContain("md-html");
    const source = markdownHtml("```html source\n" + PAGE + "\n```") ?? "";
    expect(source).not.toContain("md-html");
    expect(source).toContain("code-box");
    expect(source).toContain("&lt;script&gt;"); // (its code, shown)
    expect(isLiveHtml("HTML")).toBe(true);
    expect(isLiveHtml("html source")).toBe(false);
    expect(isLiveHtml("xhtml")).toBe(false);
    expect(htmlFence("  \n", "```html\n  \n```")).not.toContain("md-html");
  });

  it("is code wherever a box isn't an agent's reply", () => {
    const { container } = render(<Markdown text={REPLY} />);
    expect(frameIn(container)).toBeNull();
    expect(container.querySelector(".md-html .code-box")).not.toBeNull();
  });

  it("in an agent's reply, is a page in a frame: scripts run, but on no origin of its own", () => {
    const { container } = render(<Markdown text={REPLY} live />);
    const f = frameIn(container)!;
    expect(f).not.toBeNull();
    expect(f.getAttribute("sandbox")).toBe(SANDBOX);
    expect(SANDBOX.split(" ").sort()).toEqual(["allow-popups", "allow-popups-to-escape-sandbox", "allow-scripts"]);
    expect(f.getAttribute("allow")).toBeNull();
    expect(f.style.height).toBe(`${START_PX}px`);
    expect(f.srcdoc).toContain(PAGE);
    expect(f.srcdoc).toContain('<html data-theme="dark">');
    expect(f.srcdoc.indexOf('<base target="_blank">')).toBeLessThan(f.srcdoc.indexOf(PAGE));
    expect(f.style.colorScheme).toBe("dark");
  });

  it("flips to its code and back", () => {
    const { container } = render(<Markdown text={REPLY} live />);
    const block = container.querySelector<HTMLElement>(".md-html")!;
    const b = block.querySelector<HTMLButtonElement>(".md-html-flip")!;
    expect(b.textContent).toBe("Source");
    fireEvent.click(b);
    expect(block.classList.contains("show-source")).toBe(true);
    expect(b.textContent).toBe("Page");
    fireEvent.click(b);
    expect(block.classList.contains("show-source")).toBe(false);
  });

  it("takes its height only from its own frame, clamped", () => {
    const { container } = render(<Markdown text={REPLY} live />);
    const f = frameIn(container)!;
    const say = (height: unknown, source: MessageEventSource | null) =>
      window.dispatchEvent(new MessageEvent("message", { data: { said: "lighthouse-html-height", height }, source }));
    say(321, f.contentWindow);
    expect(f.style.height).toBe("321px");
    say(5, f.contentWindow);
    expect(f.style.height).toBe(`${MIN_PX}px`);
    say(1e9, f.contentWindow);
    expect(f.style.height).toBe(`${MAX_PX}px`);
    say(200, window); // (another window's)
    say("200", f.contentWindow); // (not a number)
    expect(f.style.height).toBe(`${MAX_PX}px`);
  });

  it("is drawn again in the theme's colours when the theme changes", async () => {
    const { container } = render(<Markdown text={REPLY} live />);
    const f = frameIn(container)!;
    expect(f.srcdoc).toContain('data-theme="dark"');
    document.documentElement.dataset.theme = "light";
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0)); // (the MutationObserver's turn)
    });
    expect(f.srcdoc).toContain('<html data-theme="light">');
    expect(f.srcdoc).toContain(":root{color-scheme:light}");
    expect(f.style.colorScheme).toBe("light");
  });

  it("keeps its frame as its reply streams on after it", () => {
    withMoveBefore(() => {
      const { container, rerender } = render(<Markdown text={REPLY} live />);
      const f = frameIn(container)!;
      rerender(<Markdown text={REPLY + "\nAnd **more** after it."} live />);
      expect(frameIn(container)).toBe(f); // (the same frame: its page not loaded again)
      expect(container.textContent).toContain("more after it");
      rerender(<Markdown text={"Another reply, no page in it."} live />);
      expect(frameIn(container)).toBeNull();
    });
  });

  it("without moveBefore, is drawn anew as its reply streams on", () => {
    const { container, rerender } = render(<Markdown text={REPLY} live />);
    const f = frameIn(container)!;
    rerender(<Markdown text={REPLY + "\nMore."} live />);
    const g = frameIn(container)!;
    expect(g).not.toBeNull();
    expect(g).not.toBe(f);
    expect(g.srcdoc).toContain(PAGE);
  });

  it("set by setKeeping: two blocks of the same page each keep one frame", () => {
    withMoveBefore(() => {
      const holder = document.createElement("div");
      const box = document.createElement("div");
      holder.append(box);
      document.body.append(holder);
      const two = (markdownHtml(REPLY + "\n" + REPLY) ?? "").trim();
      box.innerHTML = two;
      for (const el of box.querySelectorAll<HTMLElement>(".md-html")) {
        el.dataset.asked = "1";
        el.classList.add("is-drawn");
        el.prepend(document.createElement("iframe"));
      }
      const before = [...box.querySelectorAll("iframe")];
      setKeeping(box, two + "<p>after</p>");
      const after = [...box.querySelectorAll("iframe")];
      expect(after).toEqual(before);
      expect(holder.children.length).toBe(1); // (what held them gone)
    });
  });
});

describe("a page's errors", () => {
  const say = (m: Record<string, unknown>, source: MessageEventSource | null) =>
    window.dispatchEvent(new MessageEvent("message", { data: { said: "lighthouse-html-error", ...m }, source }));

  it("are reported by the page's own script: a script's, a file not loaded, a promise left failing", () => {
    const p = pageOf("<p>x</p>", { theme: "dark", color: "#fff", font: "sans-serif" });
    expect(p).toContain('addEventListener("error"');
    expect(p).toContain("couldn't load");
    expect(p).toContain('addEventListener("unhandledrejection"');
    expect(p).toContain(`.slice(0,${ERROR_CHARS})`);
    expect(p.indexOf("unhandledrejection")).toBeLessThan(p.indexOf("<p>x</p>")); // (before any of the block's)
  });

  it("are read as they were posted: a kind, words cut and without 'Uncaught', a line", () => {
    expect(errorOf({ kind: "error", message: "Uncaught SyntaxError: x", line: 32 })).toEqual({
      kind: "error",
      message: "SyntaxError: x",
      line: 32,
    });
    expect(errorOf({ kind: "load", message: "couldn't load https://cdn.example/x.js" })!.kind).toBe("load");
    expect(errorOf({ kind: "odd", message: "m", line: -3 })).toEqual({ kind: "error", message: "m", line: 0 });
    expect(errorOf({ message: "y".repeat(ERROR_CHARS + 50) })!.message.length).toBe(ERROR_CHARS);
    expect(errorOf({ message: "  " })).toBeNull();
    expect(errorOf(null)).toBeNull();
  });

  it("are shown once each under the page, handed to the box's options, an action offered beside", async () => {
    const seen: [PageError, string][] = [];
    const run = vi.fn(() => true);
    const options: LiveOptions = {
      onError: (err, block) => {
        seen.push([err, block.html]);
        return { label: "Ask to fix", done: "Asked", run };
      },
    };
    const { container } = render(<Markdown text={REPLY} live={options} />);
    const f = frameIn(container)!;
    say(
      { kind: "error", message: "Uncaught SyntaxError: Identifier 'top' has already been declared", line: 2 },
      f.contentWindow,
    );
    say(
      { kind: "error", message: "Uncaught SyntaxError: Identifier 'top' has already been declared", line: 2 },
      f.contentWindow,
    );
    say({ kind: "load", message: "couldn't load https://cdn.example/lib.js" }, f.contentWindow);
    say({ kind: "error", message: "from elsewhere" }, window); // (not its frame's window)
    const rows = [...container.querySelectorAll(".md-html .md-html-errors .md-html-error")];
    expect(rows.map((r) => r.querySelector(".md-html-error-text")!.textContent)).toEqual([
      "Page error: SyntaxError: Identifier 'top' has already been declared · line 2",
      "Page error: couldn't load https://cdn.example/lib.js",
    ]);
    expect(seen.map(([e, h]) => [e.kind, h])).toEqual([
      ["error", PAGE],
      ["load", PAGE],
    ]);
    const b = rows[0].querySelector<HTMLButtonElement>("button.md-html-act")!;
    expect(b.textContent).toBe("Ask to fix");
    await act(async () => {
      fireEvent.click(b);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(run).toHaveBeenCalledTimes(1);
    expect(b.textContent).toBe("Asked");
    expect(b.disabled).toBe(true);
  });

  it("say beside an error what was done with it, once, its words as given", () => {
    let marks: ((w: string) => void)[] = [];
    const { container } = render(
      <Markdown text={REPLY} live={{ onError: (_e, block) => void marks.push(block.mark) }} />,
    );
    const f = frameIn(container)!;
    say({ kind: "error", message: "boom" }, f.contentWindow);
    marks[0]("the agent was told");
    marks[0]("the agent was told");
    const row = container.querySelector(".md-html-error")!;
    expect([...row.querySelectorAll(".md-html-error-mark")].map((m) => m.textContent)).toEqual([
      "· the agent was told",
    ]);
    expect(row.textContent).toBe("Page error: boom· the agent was told");
    marks = [];
  });

  it("an action not done is offered again; a box with no options shows the error alone", async () => {
    const { container } = render(
      <>
        <Markdown text={REPLY} live={{ onError: () => ({ label: "Ask to fix", run: () => false }) }} />
        <Markdown text={REPLY} live />
      </>,
    );
    const [f, g] = [...container.querySelectorAll<HTMLIFrameElement>("iframe.md-html-frame")];
    say({ kind: "error", message: "boom" }, f.contentWindow);
    say({ kind: "error", message: "boom" }, g.contentWindow);
    const b = container.querySelector<HTMLButtonElement>("button.md-html-act")!;
    await act(async () => {
      fireEvent.click(b);
      await Promise.resolve();
      await Promise.resolve();
    });
    expect(b.disabled).toBe(false);
    expect(container.querySelectorAll("button.md-html-act").length).toBe(1);
    expect(container.querySelectorAll(".md-html-error").length).toBe(2);
  });

  it("are at most MAX_ERRORS a load, and start over as the page loads again", async () => {
    const { container } = render(<Markdown text={REPLY} live />);
    const f = frameIn(container)!;
    for (let i = 0; i < MAX_ERRORS + 3; i++) say({ kind: "error", message: `e${i}` }, f.contentWindow);
    expect(container.querySelectorAll(".md-html-error").length).toBe(MAX_ERRORS);
    document.documentElement.dataset.theme = "light"; // (loaded again in its colours)
    await act(async () => {
      await new Promise((r) => setTimeout(r, 0));
    });
    expect(container.querySelector(".md-html-errors")).toBeNull();
    say({ kind: "error", message: "e0" }, f.contentWindow);
    expect(container.querySelectorAll(".md-html-error").length).toBe(1);
  });
});

describe("the page a block is drawn as", () => {
  it("is told Chat's look, nothing in it able to close its style", () => {
    const p = pageOf("<p>x</p>", {
      theme: "light",
      color: "rgb(1, 2, 3)",
      font: '"Inter</style><script>", sans-serif',
    });
    expect(p.startsWith('<!doctype html><html data-theme="light">')).toBe(true);
    expect(p).toContain("color:rgb(1, 2, 3)");
    expect(p).not.toContain("Inter</style>");
    expect(p.endsWith("<p>x</p>")).toBe(true);
  });
});
