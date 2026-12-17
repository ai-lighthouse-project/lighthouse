// The cards under the conversation (Cards.tsx, Asking.tsx): which shows, what each says, and what an answer sends --
// questions one at a time with a click advancing to the next, a permission allowed or denied, a plan's choices, a dialog's
// option -- each answer agents.answer, through the page's `lighthouse` (a fake's); the error the turn stopped on; an answer
// recorded otherwise, dismissed. And the old page's node of them (mount.tsx): one node by what it is for, the card's box
// itself.
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  actorOf,
  askOf,
  failingOf,
  fakeLighthouse,
  harnessInfoOf,
  homeOf,
  optionOf,
  questionOf,
  sessionOf,
} from "../../core/api/testing";
import type { Home } from "../../core/api/types";
import type { Actor } from "../types";
import type { Ask } from "./ask";
import { useAnswers } from "./answers";
import { Cards, type CardsHost } from "./Cards";
import { drawCards } from "./mount";

const AT = 1790874000;
const home: Home = homeOf({
  now: AT,
  harness_info: {
    h1: harnessInfoOf({
      label: "Harness One",
      ask_says: {
        plan_verb: "review",
        plan_choices: [
          { id: "yes", label: "Yes, go", title: null, primary: true },
          { id: "no", label: "No", title: null, primary: false },
        ],
        plan_change: { label: "Or say what to change", title: null },
        own_answer: "Or type your own answer",
      },
    }),
  },
});

let posted: [string, unknown][];
let host: CardsHost & { views: string[] };
beforeEach(() => {
  posted = [];
  useAnswers.setState({ drafts: new Map(), seen: new Set() });
  fakeLighthouse().answers["agents.answer"] = (a: Record<string, unknown>) => {
    posted.push(["agents.answer", a]);
    return null;
  };
  const views: string[] = [];
  host = {
    views,
    icons: { terminal: "M1 1h14" },
    setChatView: (id) => views.push(id),
    permissionVerb: () => "run a command",
    PermissionCall: ({ ask }) => <div className="perm">{`${ask.tool}`}</div>,
    answered: async () => {},
  };
});
afterEach(() => {
  cleanup();
});

const actor = (over: Partial<Actor>): Actor =>
  actorOf("c1", {
    harness: "h1",
    status: "asking",
    session: sessionOf({ session_id: "s1", terminal: true, status: "terminal" }),
    ...over,
  });
const asking = (ask: Partial<Ask>, over: Partial<Actor> = {}) =>
  actor({ asking: askOf({ at: AT, harness: "h1", ...ask }), ...over });
const show = (info: Actor, answerable = true) =>
  render(<Cards info={info} home={home} answerable={answerable} snapshot={false} terminalView host={host} />);
const settle = () => act(async () => {});

const FRUIT = questionOf({ question: "Which fruit?", header: "Fruit", options: [optionOf("Apple"), optionOf("Pear")] });
const COLOURS = questionOf({
  question: "Which colours?",
  multiSelect: true,
  options: [optionOf("Red"), optionOf("Green")],
});

describe("dismissing a Chat notice", () => {
  const noticeCard = (info: Actor) => (
    <Cards info={info} group="g1" home={home} answerable snapshot={false} terminalView host={host} />
  );

  it("names the failed call and refreshes the agent after dismissal", async () => {
    const dismissed = vi.fn();
    fakeLighthouse().answers["agents.dismiss_notice"] = dismissed;
    host.answered = vi.fn(async () => {});
    render(noticeCard(actor({ status: "running", failing: failingOf({ at: AT, retrying: true }) })));
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await settle();
    expect(dismissed).toHaveBeenCalledWith({ channel: "c1", group: "g1", notice: { source: "failure", at: AT } });
    expect(host.answered).toHaveBeenCalledWith("c1");
  });

  it("dismisses a waiting question without calling the answer action", async () => {
    const dismissed = vi.fn();
    fakeLighthouse().answers["agents.dismiss_notice"] = dismissed;
    render(noticeCard(asking({ kind: "question", call: "q1", questions: [FRUIT] })));
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await settle();
    expect(dismissed).toHaveBeenCalledWith({ channel: "c1", group: "g1", notice: { call: "q1" } });
    expect(posted).toEqual([]);
  });

  it("does not show an old dismissal failure under a newer question", async () => {
    let reject!: (reason: Error) => void;
    fakeLighthouse().answers["agents.dismiss_notice"] = () => new Promise((_, no) => (reject = no));
    const { rerender } = render(noticeCard(asking({ kind: "question", call: "q1", questions: [FRUIT] })));
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.getByRole("button", { name: "Dismissing…" })).toHaveProperty("disabled", true);
    await settle();
    rerender(noticeCard(asking({ kind: "question", call: "q2", questions: [COLOURS] })));
    await act(async () => reject(new Error("the question is closed")));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("button", { name: "Dismiss" })).toHaveProperty("disabled", false);
  });
});

describe("a question", () => {
  it("is answered here, one option picked or words of the reader's own, and sent as the server takes it", async () => {
    const { container } = show(asking({ kind: "question", call: "q1", questions: [FRUIT] }));
    const card = container.querySelector(".asking-note")!;
    expect(card.getAttribute("role")).toBe("group");
    expect(card.getAttribute("aria-label")).toBe("Waiting for you: Harness One asked you a question");
    expect(screen.getByRole("radiogroup", { name: "Which fruit?" })).toBeTruthy();
    const answer = screen.getByRole("button", { name: "Answer" }) as HTMLButtonElement;
    expect(answer.disabled).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "Pear" }));
    expect(screen.getByRole("radio", { name: "Pear" }).getAttribute("aria-checked")).toBe("true");
    fireEvent.change(screen.getByRole("textbox", { name: "Or type your own answer" }), { target: { value: "Mango" } });
    expect(screen.getByRole("radio", { name: "Pear" }).getAttribute("aria-checked")).toBe("false"); // words in its place
    fireEvent.click(answer);
    await settle();
    expect(posted).toEqual([
      ["agents.answer", { channel: "s1", call: "q1", choice: { answers: [{ text: "Mango" }] } }],
    ]);
  });

  it("asks several one at a time, a click moving to the next not answered, and counts them", async () => {
    show(asking({ kind: "question", call: "q2", questions: [FRUIT, COLOURS] }));
    expect(screen.getAllByRole("tab").map((t) => t.getAttribute("aria-selected"))).toEqual(["true", "false"]);
    fireEvent.click(screen.getByRole("radio", { name: "Apple" }));
    expect(screen.getAllByRole("tab").map((t) => t.getAttribute("aria-selected"))).toEqual(["false", "true"]);
    expect(screen.getByText("1 of 2 answered")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: "Red" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Green" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Red" })); // picked again: put back
    fireEvent.click(screen.getByRole("button", { name: "Answer" }));
    await settle();
    expect(posted[0][1]).toMatchObject({ choice: { answers: [{ options: [0] }, { options: [1] }] } });
  });

  it("says where it is answered when not here: a view to read by, or no terminal of the platform's", () => {
    const { unmount } = show(asking({ kind: "question", call: "q3", questions: [FRUIT] }), false);
    expect(screen.queryByRole("radio")).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("Answer it in Chat or in the terminal.");
    unmount();
    show(asking({ kind: "question", call: "q3", questions: [FRUIT] }, { session: sessionOf({ terminal: false }) }));
    expect(screen.getByRole("status").textContent).toBe("Answer it in the terminal that runs the session.");
  });

  it("is answered here where the platform runs the agent headless: its process, no terminal", () => {
    show(
      asking(
        { kind: "question", call: "q3", questions: [FRUIT] },
        { session: sessionOf({ terminal: false, pid: 42 }) },
      ),
    );
    expect(screen.queryAllByRole("radio").length).toBeGreaterThan(0);
  });

  it("says an answer on its way, then lost once it has not come through for a while", () => {
    vi.useFakeTimers({ toFake: ["Date", "setTimeout"] });
    vi.setSystemTime(AT * 1000 + 5000);
    show(
      asking(
        { kind: "question", call: "q4", questions: [FRUIT] },
        { answer: { call: "q4", at: AT, summary: "Pear", expect: [], result: null, recorded: null } },
      ),
    );
    expect(screen.getByRole("status").textContent).toBe("Typing your answer into the terminal: Pear");
    act(() => {
      vi.advanceTimersByTime(8000);
    });
    expect(screen.getByRole("alert").textContent).toBe(
      "Your answer (Pear) hasn't reached Harness One. Answer it in the terminal.",
    );
    vi.useRealTimers();
  });

  it("sends the reader to the terminal", () => {
    show(asking({ kind: "question", call: "q5", questions: [FRUIT] }));
    fireEvent.click(screen.getByRole("button", { name: "Open the terminal" }));
    expect(host.views).toEqual(["terminal"]);
  });
});

describe("a permission, a plan, a dialog", () => {
  it("allows a call, or denies it with what to do instead", async () => {
    const ask: Partial<Ask> = { kind: "permission", id: "p1", call: "c9", tool: "Bash" };
    show(asking(ask));
    expect(screen.getByRole("group").getAttribute("aria-label")).toBe(
      "Waiting for you: Harness One asks to run a command",
    );
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "use ls" } });
    fireEvent.click(screen.getByRole("button", { name: "Deny with this" }));
    await settle();
    expect(posted[0][1]).toEqual({ channel: "s1", call: "p1", choice: { allow: false, text: "use ls" } });
  });

  it("offers a plan's choices as its harness has them", async () => {
    show(asking({ kind: "plan", call: "pl", plan: "1. a" }));
    expect(screen.getByText("Harness One has a plan for you to review")).toBeTruthy();
    expect(screen.getByText("The plan")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Yes, go" }));
    await settle();
    expect(posted[0][1]).toMatchObject({ choice: { plan: "yes" } });
  });

  it("picks a dialog's option in its terminal", async () => {
    show(asking({ kind: "dialog", call: "d1", options: ["Yes", "No"], restarts: [0], cursor: 1, said: "Update?" }));
    expect(screen.getByText("Harness One closes to update, then starts again with your message")).toBeTruthy();
    expect(screen.getByText("Selected in its terminal")).toBeTruthy();
    fireEvent.click(screen.getByTitle("Pick “No” in its terminal"));
    await settle();
    expect(posted[0][1]).toMatchObject({ choice: { pick: 1 } });
  });
});

describe("a panel made on the fly for what a terminal asks", () => {
  const panel = (more: Partial<Ask> = {}, over: Partial<Actor> = {}) =>
    asking(
      {
        kind: "dialog",
        id: "dialog:1",
        menu: true,
        panel: true,
        title: "Select model",
        said: "Select model",
        lines: ["Select model", " > 1. Opus", "   2. Haiku"],
        options: ["Opus", "Haiku", "Cancel"],
        details: ["For complex work", "", ""],
        ...more,
      },
      over,
    );

  it("offers the options a model read, picked by their place, with the screen they came from", async () => {
    const { container } = show(panel());
    expect(screen.getByText("Harness One's terminal asks something before your message goes in")).toBeTruthy();
    expect(screen.getByText("For complex work")).toBeTruthy();
    expect(container.querySelector(".panel-screen pre")!.textContent).toContain("2. Haiku");
    expect(container.querySelector(".menu-line")).toBeNull();
    fireEvent.click(screen.getByTitle("Pick “Haiku” in its terminal"));
    await settle();
    expect(posted[0][1]).toMatchObject({ call: "dialog:1", choice: { pick: 1 } });
  });

  it("sends the words typed into its field, a secret not shown", async () => {
    show(panel({ options: ["Back"], details: [""], field: "API key", secret: true }));
    const box = screen.getByLabelText("API key") as HTMLInputElement;
    expect(box.type).toBe("password");
    expect((screen.getByRole("button", { name: "Type it in" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(box, { target: { value: "sk-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Type it in" }));
    await settle();
    expect(posted[0][1]).toMatchObject({ choice: { text: "sk-1" } });
    expect((screen.getByLabelText("API key") as HTMLInputElement).value).toBe(""); // not kept on the page
  });

  it("says to answer in the terminal what does not fit a panel", () => {
    show(panel({ options: [], details: [] }));
    expect(screen.getByText("This is more than a quick panel can answer. Answer it in the terminal.")).toBeTruthy();
  });
});

describe("the call the turn stopped on, and an answer recorded otherwise", () => {
  it("says why the model call failed, what it likely means, and what comes next", () => {
    const { container, rerender } = show(
      actor({ status: "running", failing: failingOf({ at: AT, first: AT, attempts: 1, error: "Connection refused" }) }),
    );
    const card = container.querySelector(".asking-note")!;
    expect(card.className).toBe("asking-note error-note retrying");
    expect(card.textContent).toContain("No answer from the model's endpoint: Connection refused");
    expect(card.textContent).toContain("Nothing is listening at the endpoint's address.");
    expect(card.textContent).toContain("Harness One will try again.");
    rerender(
      <Cards
        info={actor({ status: "error", stopped: { kind: "error", at: AT, text: "gave up" } })}
        home={home}
        answerable
        snapshot={false}
        terminalView
        host={host}
      />,
    );
    expect(container.querySelector(".asking-note")!.getAttribute("role")).toBe("alert");
    expect(container.textContent).toContain("Harness One stopped trying. Send a message to try again.");
  });

  it("shows an answer recorded otherwise than picked until dismissed", () => {
    const info = actor({
      status: "idle",
      answer: { call: "x", at: AT, summary: "Pear", expect: [], recorded: false, result: "Apple" },
    });
    const { container } = show(info);
    expect(container.textContent).toContain("Harness One recorded");
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(container.querySelector(".asking-note")).toBeNull();
  });
});

describe("the old page's node", () => {
  it("is the card's box, the same node from draw to draw, none while there is no card", () => {
    const props = { home, answerable: true, snapshot: false, terminalView: true, host };
    const info = actor({
      status: "idle",
      answer: { call: "y", at: AT, summary: "A", expect: [], recorded: false, result: "B" },
    });
    const node = drawCards("c1", { ...props, info })!;
    expect(node.className).toBe("asking-note answered");
    expect(node.firstElementChild!.className).toBe("head");
    expect(drawCards("c1", { ...props, info })).toBe(node);
    expect(drawCards("c1", { ...props, info }, "error")).toBeNull();
    act(() => {
      fireEvent.click(node.querySelector("button")!);
    });
    expect(node.hidden).toBe(true); // dismissed between the page's draws: its box hidden
    expect(drawCards("c1", { ...props, info })).toBeNull();
  });
});
