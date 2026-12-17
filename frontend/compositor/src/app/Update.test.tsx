import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { fakeLighthouse } from "../core/lighthouse/testing";
import { useChrome } from "../core/store/chrome";
import { About } from "./About";
import { checkSaid } from "./Update";
import { page, RELOAD_AFTER, resetUpdate, type Plan, type Progress } from "../features/update/store";

const commit = (c: string, subject = "") => ({ commit: c.padEnd(40, "0"), short: c, subject });

const planOf = (more: Partial<Plan> = {}): Plan => ({
  can: true,
  why_not: null,
  up_to_date: false,
  live: commit("aaaa1111"),
  target: commit("bbbb2222"),
  changes: [commit("bbbb2222", "Machines: a change"), commit("cccc3333", "Chat: another")],
  more: 0,
  files: 7,
  restarts: [
    { name: "machines", label: "the machines service", closes: "Links reconnect.", why: "x" },
    { name: "web", label: "the platform", closes: "The page reloads.", why: "" },
    { name: "hooks", label: "the hook servers", closes: "A reply streaming at that moment is cut.", why: "y" },
  ],
  full: null,
  backends: [{ name: "chat", label: "Chat", closes: "Its open windows reconnect.", why: "its code changes" }],
  stops: [{ name: "sandboxes", label: "Sandboxes", closes: "Its app is no longer shipped or installed." }],
  install: { python: false, packages: false },
  running: null,
  agents: [
    { agent: "a1aaaaaaaaaa", name: "Writer", group: "g", status: "running" },
    { agent: "a2aaaaaaaaaa", name: null, group: "g", status: "idle" },
  ],
  apps: [
    { name: "notes", label: "Notes", commit: "c0ffee", open: 2 },
    { name: "slack", label: "Slack", commit: "beef", open: 0 },
  ],
  ...more,
});

const progressOf = (more: Partial<Progress> = {}): Progress => ({
  state: "running",
  said: "",
  log: "/h/logs/update-1.log",
  from: commit("aaaa1111"),
  to: commit("bbbb2222"),
  full: false,
  apps: ["notes"],
  steps: [
    { name: "check", label: "Running the tests these changes can affect", state: "done", said: "passed" },
    { name: "code", label: "Updating the code to bbbb2222", state: "running", said: "" },
    { name: "restart", label: "Restarting the platform", state: "waiting", said: "" },
  ],
  step: "code",
  started: 0,
  ...more,
});

const flush = async () => {
  for (let i = 0; i < 5; i++) await act(async () => await Promise.resolve());
};

describe("Settings' Update, in the logo's menu", () => {
  let root: Root;
  let host: HTMLElement;
  const q = <T extends HTMLElement = HTMLElement>(s: string) => host.querySelector<T>(s);
  const draw = () => act(() => root.render(<About />));

  beforeEach(() => {
    resetUpdate();
    useChrome.setState({ about: true, settings: true });
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });
  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    resetUpdate();
    vi.useRealTimers();
  });

  it("has its button at the head's right, beside the ×, and none in a snapshot", () => {
    fakeLighthouse({ answers: { "update.progress": () => null } });
    draw();
    const end = q(".about-head .about-head-end")!;
    expect([...end.children].map((e) => e.id)).toEqual(["update-btn", "about-x"]);
    expect(q("#update")).toBeNull(); // (the card: once pressed)
    act(() => useChrome.setState({ settings: false }));
    expect(q("#update-btn")).toBeNull();
  });

  it("says what updating changes and closes, the tests first, and the apps with a newer version, ticked", async () => {
    const fake = fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": (a: Record<string, unknown>) =>
          a.tests ? { ...planOf(), check: { tests: 40, of: 300, suites: {}, minutes: 4, everything: "" } } : planOf(),
      },
    });
    draw();
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    expect(q("#update")!.textContent).toContain("Checking for updates…");
    await flush();
    const card = q("#update")!;
    expect(card.querySelector("summary")!.textContent).toBe("Lighthouse aaaa1111 → bbbb2222 · 2 changes");
    expect([...card.querySelectorAll(".upd-changes li")].map((li) => li.textContent)).toEqual([
      "bbbb2222 Machines: a change",
      "cccc3333 Chat: another",
    ]);
    expect([...card.querySelectorAll(".upd-closes li")].map((li) => li.textContent)).toEqual([
      "The machines service. Links reconnect.",
      "The platform. The page reloads.",
      "Chat's backend. Its open windows reconnect.",
      "Sandboxes' backend stops. Its app is no longer shipped or installed.",
      "The hook servers. A reply streaming at that moment is cut. Running now: Writer.", // (last, as the run does)
    ]);
    expect(card.querySelector('[data-backend="chat"]')!.getAttribute("title")).toBe("its code changes");
    expect(card.querySelector(".upd-check")!.textContent).toBe(
      "First, 40 of 300 tests these changes can affect run, about 4 minutes. If one fails, nothing changes.",
    );
    expect(fake.made("update.plan")).toEqual([{}, { tests: true }]);
    const boxes = [...card.querySelectorAll<HTMLInputElement>(".upd-app input")];
    expect(boxes.map((b) => [b.dataset.app, b.checked])).toEqual([
      ["notes", true],
      ["slack", true],
    ]);
    expect(card.querySelector(".upd-app")!.textContent).toContain("2 open panels reload");
    expect(q("#update-go")!.textContent).toBe("Update Lighthouse and 2 apps");
    expect(q("#update-force")!.textContent).toBe("Update without the tests");
  });

  it("warns of a full restart, naming every agent it ends", async () => {
    fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": () =>
          planOf({ full: { why: "lighthouse/core/supervisor/supervisor.py", closes: "Every agent ends." } }),
      },
    });
    draw();
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    const full = q(".upd-full")!;
    expect(full.getAttribute("role")).toBe("alert");
    expect(full.textContent).toBe("A full restart. Every agent ends.2 agents end: Writer, a2aaaaaa.");
    expect(q("[data-restart]")).toBeNull();
    expect(q("#update-go")!.className).toBe("primary danger");
  });

  it("can update the data server when this replica is already current", async () => {
    const current = commit("aaaa1111");
    const fake = fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": () =>
          planOf({
            can: false,
            up_to_date: true,
            live: current,
            target: current,
            backends: [],
            stops: [],
            apps: [],
            server_update: { state: "update", machine: "vm", commit: "old", restarts: ["log"], full: false },
          }),
        "update.start": () => ({ started: true }),
      },
    });
    draw();
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    expect(q("#update")!.textContent).toContain("The data server on vm updates first.");
    expect(q("#update-go")!.textContent).toBe("Update the data server");
    act(() => q<HTMLButtonElement>("#update-go")!.click());
    await flush();
    expect(fake.made("update.start")).toEqual([{ to: current.commit, force: false, apps: [] }]);
  });

  it("says the desktop app is built again and relaunches, where it is: after the backends, a full restart's too", async () => {
    const desktop = { label: "the desktop app", closes: "It relaunches.", why: "frontend/desktop/src/main.ts" };
    let full = false;
    fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": () =>
          planOf({ desktop, ...(full ? { full: { why: "s", closes: "Every agent ends." }, agents: [] } : {}) }),
      },
    });
    draw();
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    const said = [...q("#update")!.querySelectorAll(".upd-closes li")].map((li) => li.textContent);
    // as the update runs them: the platform, the backends, the hook servers (their replies' wait not the update's),
    // then the desktop app
    expect(said[1]).toBe("The platform. The page reloads.");
    expect(said[2]).toBe("Chat's backend. Its open windows reconnect.");
    expect(said[said.length - 2]).toMatch(/^The hook servers\./);
    expect(said[said.length - 1]).toBe("The desktop app. It relaunches.");
    act(() => q<HTMLButtonElement>("#update-btn")!.click()); // (closed)
    full = true;
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    expect(q('.upd-full [data-restart="desktop"]')!.textContent).toBe("The desktop app. It relaunches.");
  });

  it("says this machine's clients restart after the hook servers, and offers them alone with Lighthouse up to date", async () => {
    const clients = [
      {
        server: "gcpt",
        restarts: ["machines", "window-gcpt"],
        full: "",
        why: "lighthouse/core/machines/service.py",
        closes: "Its window onto gcpt's page reloads and its link to gcpt reconnects in a few seconds.",
      },
    ];
    const desktop = { label: "the desktop app", closes: "It relaunches.", why: "frontend/desktop/src/main.ts" };
    let upToDate = false;
    fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": () =>
          upToDate
            ? planOf({
                up_to_date: true,
                target: commit("aaaa1111"),
                changes: [],
                apps: [],
                backends: [],
                stops: [],
                clients,
              })
            : planOf({ clients, desktop }),
      },
    });
    draw();
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    const said = [...q("#update")!.querySelectorAll(".upd-closes li")].map((li) => li.textContent);
    // as the update runs them: the hook servers, then the clients (neither waited for), then the desktop app
    expect(said[said.length - 3]).toMatch(/^The hook servers\./);
    expect(said[said.length - 2]).toBe(`The client here of gcpt. ${clients[0].closes}`);
    expect(said[said.length - 1]).toBe("The desktop app. It relaunches.");
    act(() => q<HTMLButtonElement>("#update-btn")!.click()); // (closed)
    resetUpdate();
    upToDate = true;
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    expect(q('[data-client="gcpt"]')!.textContent).toBe(`The client here of gcpt. ${clients[0].closes}`);
    expect(q("#update-go")!.textContent).toBe("Restart 1 client");
    expect(q<HTMLButtonElement>("#update-go")!.disabled).toBe(false);
  });

  it("starts the update with the apps ticked, follows it, and loads the page again once it is done", async () => {
    vi.useFakeTimers();
    let progress: Progress | null = null;
    const fake = fakeLighthouse({
      answers: {
        "update.progress": () => progress,
        "update.plan": () => planOf(),
        "update.start": () => {
          progress = progressOf();
          return { started: true, log: progress.log };
        },
      },
    });
    const reload = vi.spyOn(page, "reload").mockImplementation(() => {});
    draw();
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    act(() => q<HTMLInputElement>('.upd-app input[data-app="slack"]')!.click());
    expect(q("#update-go")!.textContent).toBe("Update Lighthouse and 1 app");
    act(() => q<HTMLButtonElement>("#update-force")!.click());
    await flush();
    expect(fake.made("update.start")).toEqual([{ to: "bbbb2222".padEnd(40, "0"), force: true, apps: ["notes"] }]);
    expect(q("#update-btn")!.textContent).toBe("Updating…");
    expect(q(".upd-run .upd-line")!.textContent).toBe("Updating Lighthouse to bbbb2222");
    expect([...host.querySelectorAll(".upd-steps li")].map((li) => li.getAttribute("data-state"))).toEqual([
      "done",
      "running",
      "waiting",
    ]);
    // the platform restarting: its reads fail, and are made again
    fake.answers["update.progress"] = () => {
      throw new Error("gone");
    };
    await act(async () => await vi.advanceTimersByTimeAsync(3000));
    expect(q(".upd-run")!.getAttribute("data-state")).toBe("running");
    fake.answers["update.progress"] = () => progressOf({ state: "done", said: "Lighthouse is updated to bbbb2222" });
    await act(async () => await vi.advanceTimersByTimeAsync(1000));
    expect(q(".upd-run")!.textContent).toContain("Lighthouse is updated to bbbb2222. Loading the page again…");
    expect(reload).not.toHaveBeenCalled();
    await act(async () => await vi.advanceTimersByTimeAsync(RELOAD_AFTER));
    expect(reload).toHaveBeenCalledOnce();
  });

  it("shows an update under way as the menu opens, and one that stopped with what it said", async () => {
    fakeLighthouse({
      answers: {
        "update.progress": () => progressOf({ state: "running" }),
        "update.plan": () => planOf(),
      },
    });
    draw();
    await flush();
    expect(q("#update")!.querySelector(".upd-run")).not.toBeNull();
    expect(q("#update-btn")!.getAttribute("aria-expanded")).toBe("true");
    resetUpdate();
    fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": () => planOf(),
        "update.start": () => ({ started: false, why: "an update is running already" }),
      },
    });
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    act(() => q<HTMLButtonElement>("#update-go")!.click());
    await flush();
    expect(q("#update")!.querySelector(".err")!.textContent).toBe("Not started: an update is running already");
  });

  it("with Lighthouse up to date, offers the backends and the apps alone; with neither, nothing", async () => {
    const fake = fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": () => planOf({ up_to_date: true, target: commit("aaaa1111"), changes: [] }),
        "update.start": () => ({ started: true, log: "/l" }),
      },
    });
    draw();
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    expect(q(".upd-line")!.textContent).toBe("Lighthouse is up to date aaaa1111");
    expect(q("#update-force")).toBeNull();
    expect(
      [...q("#update")!.querySelectorAll(".upd-closes li")].map(
        (li) => li.getAttribute("data-backend") ?? li.getAttribute("data-stop"),
      ),
    ).toEqual(["chat", "sandboxes"]);
    expect(q("[data-restart]")).toBeNull(); // (no service: Lighthouse's code the same)
    expect(q("#update-go")!.textContent).toBe("Restart 1 backend and update 2 apps");
    act(() => q<HTMLButtonElement>("#update-go")!.click());
    await flush();
    expect(fake.made("update.start")[0]).toEqual({
      to: "aaaa1111".padEnd(40, "0"),
      force: false,
      apps: ["notes", "slack"],
    });
    expect(fake.made("update.plan")).toEqual([{}]); // (no tests to plan)
    resetUpdate();
    fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": () => planOf({ up_to_date: true, apps: [], backends: [] }),
      },
    });
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    expect(q("#update-go")!.textContent).toBe("Stop 1 backend");
    resetUpdate();
    fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": () => planOf({ up_to_date: true, apps: [], backends: [], stops: [] }),
      },
    });
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    expect(q("#update")!.textContent).toContain("Every app is up to date.");
    expect(q(".upd-closes")).toBeNull();
    expect(q<HTMLButtonElement>("#update-go")!.disabled).toBe(true);
  });

  it("lists the agents without a run token, each with what that means and why, and nothing where there are none", async () => {
    const since = "2026-12-07T00:00:00+00:00";
    let oldRule = [
      { agent: "a1aaaaaaaaaa", name: "Writer", group: "g", state: "waiting", why: "", since },
      { agent: "c9cccccccccc", name: null, group: "g", state: "kept", why: "started outside Lighthouse", since },
      { agent: "f0ffffffffff", name: "Tests", group: "g", state: "failed", why: "claude is not installed", since },
      {
        agent: "d1dddddddddd",
        name: "Codex",
        group: "g",
        state: "asking",
        why: "waiting on you: answer it in its Chat or its terminal -- Update available",
        since,
      },
      { agent: "e2eeeeeeeeee", name: "Reviewer", group: "g", state: "stored", why: "", since },
    ];
    fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": () => planOf({ up_to_date: true, apps: [], backends: [], stops: [], old_rule: oldRule }),
      },
    });
    draw();
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    expect(q("[data-old-rule] h4")!.textContent).toBe("Agents from before run tokens");
    expect([...q("[data-old-rule]")!.querySelectorAll("li")].map((li) => li.textContent)).toEqual([
      "Writer. Starts again with a run token once its turn is over, its conversation kept.",
      "c9cccccc. Keeps the old rule until it ends. Started outside Lighthouse.",
      "Tests. Its terminal didn't start again with a run token. Claude is not installed.",
      "Codex. Started again with a run token. Waiting on you: answer it in its Chat or its terminal -- Update available.",
      "Reviewer. Launched before its tools carried its run token: starts again once its turn is over, its conversation kept.",
    ]);
    act(() => q<HTMLButtonElement>("#update-btn")!.click()); // (closed)
    resetUpdate();
    oldRule = [];
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    expect(q("[data-old-rule]")).toBeNull();
  });

  it("says why Lighthouse can't update", async () => {
    fakeLighthouse({
      answers: {
        "update.progress": () => null,
        "update.plan": () => planOf({ can: false, why_not: "/g has changes of its own", apps: [] }),
      },
    });
    draw();
    act(() => q<HTMLButtonElement>("#update-btn")!.click());
    await flush();
    expect(q(".cfg-note.bad")!.textContent).toBe("Lighthouse can't update: /g has changes of its own");
    expect(q("[data-restart]")).toBeNull();
  });

  it("says the go-live check as it is known", () => {
    expect(checkSaid("asking")).toBe("First, the tests these changes can affect run (working out which…).");
    expect(checkSaid({ tests: 0, of: 9, suites: {}, minutes: 0, everything: "" })).toBe(
      "No test is affected by these changes.",
    );
    expect(checkSaid({ tests: 1, of: 9, suites: {}, minutes: 1, everything: "" })).toContain("about 1 minute.");
  });
});
