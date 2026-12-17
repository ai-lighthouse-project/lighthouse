// Links to actors in a message drawn (actor-links.ts): an agent's `[words](ag://actors/<id>)`, and an actor's id named
// bare, each drawn with the actor's avatar and its name on hover -- words that are only its id named instead, an id in
// a longer span of code kept -- and drawn again as the actors change.
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { actorNamed, actorsVersion, linkActors, onActors, setActors, type KnownActor } from "./actor-links";
import { markdown, replyBlocksFrom } from "./md";
import { HARNESS_INFO, loadVendored } from "./testing";

const PARSER = "8a8c9673-3755-42ff-97b1-2a00e2882cfe",
  SPAWN = "019a1f2b-3c4d-7e5f-8a9b-0c1d2e3f4a5b",
  TWIN = "019a1f2b-ffff-7e5f-8a9b-0c1d2e3f4a5b";
let actors: KnownActor[] = [];
const be = (list: KnownActor[]) => {
  actors = list;
  setActors(() => actors);
};

beforeAll(() => {
  loadVendored();
  replyBlocksFrom(() => HARNESS_INFO);
});
afterEach(() => be([]));

describe("an agent named by a link or its id", () => {
  it("is the one whose id it is, else the one alone whose id starts with it (8 characters at least)", () => {
    be([
      { channel: PARSER, name: "Parser fixes" },
      { channel: SPAWN, name: "Spawn one" },
      { channel: TWIN, name: "Its twin" },
    ]);
    expect(actorNamed(PARSER)?.name).toBe("Parser fixes");
    expect(actorNamed("8A8C9673")?.name).toBe("Parser fixes");
    expect(actorNamed("8a8c967")).toBeNull(); // too short
    expect(actorNamed("019a1f2b")).toBeNull(); // two start so
    expect(actorNamed("019a1f2b-3c4d")?.name).toBe("Spawn one");
    expect(actorNamed("deadbeef")).toBeNull();
  });
});

describe("a link to an agent", () => {
  const link = (md: string) => markdown(md).querySelector("a")!;

  it("is kept for the page to open, its avatar before its words and its name, group and status on hover", () => {
    be([{ channel: PARSER, name: "Parser fixes", avatar: "hamster", group: "making_ag", status: "Running" }]);
    const a = link(`Ask [the parser's actor](ag://actors/${PARSER}).`);
    expect(a.getAttribute("href")).toBe(`ag://actors/${PARSER}`);
    expect(a.classList.contains("ag-link")).toBe(true);
    expect(a.classList.contains("ag-actor")).toBe(true);
    expect(a.dataset.actor).toBe(PARSER);
    expect(a.hasAttribute("target")).toBe(false);
    expect(a.style.getPropertyValue("--ag-mark")).toBe('url("/avatars/hamster.svg")');
    expect(a.title).toBe("Parser fixes · 8a8c9673 · in making_ag · Running");
    expect(a.textContent).toBe("the parser's actor"); // its words, as written
  });

  it("whose words are only the agent's id shows its name instead, and its words again once it is no agent here", () => {
    be([{ channel: PARSER, name: "Parser fixes", avatar: "hamster" }]);
    const box = markdown(`Done by [8a8c9673](ag://actors/8a8c9673).`);
    const a = box.querySelector("a")!;
    expect(a.textContent).toBe("Parser fixes");
    be([]);
    linkActors(box);
    expect(a.textContent).toBe("8a8c9673");
    expect(a.classList.contains("ag-unknown")).toBe(true);
    expect(a.title).toBe("No agent 8a8c9673 here");
  });

  it("whose words are only the id in code shows its name too, its words as written back once renamed", () => {
    be([{ channel: PARSER, name: "Parser fixes" }]);
    const box = markdown(`Done by [\`8a8c9673\`](ag://actors/${PARSER}).`);
    const a = box.querySelector("a")!;
    expect(a.textContent).toBe("Parser fixes");
    be([{ channel: PARSER, name: "Parser, renamed" }]);
    linkActors(box);
    expect(a.textContent).toBe("Parser, renamed");
    be([]);
    linkActors(box);
    expect(a.innerHTML).toBe("<code>8a8c9673</code>"); // its words as written, code and all
  });

  it("whose words say more than the id keeps them", () => {
    be([{ channel: PARSER, name: "Parser fixes" }]);
    expect(link(`[the actor 8a8c9673](ag://actors/${PARSER})`).textContent).toBe("the actor 8a8c9673");
  });

  it("to a coordinator agent draws its avatar in its hexagon, as every view does", () => {
    be([
      { channel: PARSER, name: "Coordinator agent", avatar: "owl", role: "coordinator" },
      { channel: SPAWN, name: "Spawn one", avatar: "hamster", role: null },
    ]);
    const [lead, other] = [
      ...markdown(`[it](ag://actors/${PARSER}) and [the other](ag://actors/${SPAWN})`).querySelectorAll("a"),
    ];
    expect(lead.style.getPropertyValue("--ag-mark")).toBe('url("/avatars/owl.svg?frame=hexagon")');
    expect(other.style.getPropertyValue("--ag-mark")).toBe('url("/avatars/hamster.svg")');
  });

  it("to no agent known keeps its words, marked as such, with no avatar", () => {
    const a = link("[someone](ag://actors/deadbeef00)");
    expect(a.classList.contains("ag-actor")).toBe(true);
    expect(a.classList.contains("ag-unknown")).toBe(true);
    expect(a.classList.contains("ag-no-mark")).toBe(true);
    expect(a.textContent).toBe("someone");
  });
});

describe("a link to an agent as written before the rename", () => {
  it("is the same agent's, ag://actors/<id> as ag://agents/<id>", () => {
    be([{ channel: PARSER, name: "Parser fixes", avatar: "hamster", group: "making_ag", status: "Running" }]);
    const [then, now] = [
      ...markdown(`[it](ag://actors/${PARSER}) and [it](ag://agents/${PARSER})`).querySelectorAll("a"),
    ];
    expect([then.dataset.actor, now.dataset.actor]).toEqual([PARSER, PARSER]);
    expect([then.title, then.classList.contains("ag-actor")]).toEqual([now.title, true]);
  });
});

describe("an agent's id named bare", () => {
  it("is a link to it showing its name, where it names one agent known", () => {
    be([{ channel: PARSER, name: "Parser fixes", avatar: "hamster" }]);
    const box = markdown(`Tell agent 8a8c9673 and \`${PARSER}\`; not 2b8bba82, nor x8a8c9673, nor 8a8c9673x.`);
    const links = [...box.querySelectorAll("a")];
    expect(links.map((a) => [a.textContent, a.getAttribute("href")])).toEqual([
      ["Parser fixes", "ag://agents/8a8c9673"],
      ["Parser fixes", `ag://agents/${PARSER}`],
    ]);
    expect(links[0].title).toBe("Parser fixes · 8a8c9673");
    expect(links[1].parentElement?.tagName).toBe("P"); // inline code that was only the id: the link in its place
    expect(box.querySelector("code")).toBeNull();
    expect(box.textContent?.trim()).toBe(
      "Tell agent Parser fixes and Parser fixes; not 2b8bba82, nor x8a8c9673, nor 8a8c9673x.",
    );
  });

  it("keeps its id in a longer span of code, a command copied saying the id still", () => {
    be([{ channel: PARSER, name: "Parser fixes" }]);
    const box = markdown("Run `lighthouse actors send 8a8c9673 hi` to ask it.");
    const a = box.querySelector("code a.ag-actor") as HTMLAnchorElement;
    expect(a.textContent).toBe("8a8c9673");
    expect(a.title).toBe("Parser fixes · 8a8c9673");
    expect(box.querySelector("code")?.textContent).toBe("lighthouse actors send 8a8c9673 hi");
  });

  it("shows its words again once the agent is no longer known, and its id where it has no name", () => {
    be([{ channel: PARSER, name: "Parser fixes" }]);
    const box = markdown("Ask 8a8c9673.");
    const a = box.querySelector("a")!;
    expect(a.textContent).toBe("Parser fixes");
    be([{ channel: PARSER, name: "" }]);
    linkActors(box);
    expect(a.textContent).toBe("8a8c9673");
    expect(a.title).toBe(PARSER);
    be([]);
    linkActors(box);
    expect(a.textContent).toBe("8a8c9673");
    expect(a.classList.contains("ag-unknown")).toBe(true);
  });

  it("is left as words in a block of code, and in a link already", () => {
    be([{ channel: PARSER, name: "Parser fixes" }]);
    const box = markdown(
      "```\nlighthouse actors send 8a8c9673 hi\n```\n\n[see 8a8c9673](https://example.org/8a8c9673)",
    );
    expect(box.querySelectorAll("a.ag-actor")).toHaveLength(0);
  });

  it("is made a link once the agent is known, as the agents change", () => {
    const box = markdown("Ask 8a8c9673.");
    expect(box.querySelector("a")).toBeNull();
    let told = 0;
    const stop = onActors(() => told++);
    const was = actorsVersion();
    be([{ channel: PARSER, name: "Parser fixes" }]);
    stop();
    expect(told).toBe(1);
    expect(actorsVersion()).toBe(was + 1);
    linkActors(box);
    linkActors(box); // (again: the same one link)
    expect(box.querySelectorAll("a.ag-actor")).toHaveLength(1);
  });
});
