// The page's shared parts (core/page/): its state in its store, the nodes it builds, what it looks up in its home, an
// actor's avatar as it draws it.
import { afterEach, describe, expect, it } from "vitest";
import { actorOf, gathererOf, homeOf } from "../lighthouse/testing";
import { useHome } from "../store/home";
import { useLayout } from "../store/layout";
import { avatarMode, bareAvatar, keepAvatarMode } from "./avatar";
import { el, signature, svgEl } from "./dom";
import { gathererNamed } from "./home";
import { state } from "./state";
import { resetFrames } from "./frames";
import type { PageHome } from "./types";

const home: PageHome = homeOf({
  now: 100,
  home_dir: "/Users/me",
  gatherers: [
    gathererOf("g", { agents: [actorOf("c1", { avatar: "fox", avatar_hue: "red", avatar_motion: "bob glow" })] }),
  ],
});

afterEach(() => {
  useHome.setState({ home: null, paused: false });
  useLayout.setState({ selected: null });
  resetFrames();
  keepAvatarMode("acting");
});

describe("the page's state", () => {
  it("is its stores' -- the home's, the layout's selection -- read and set as fields", () => {
    state.selected = ["g", "c1"];
    expect(useLayout.getState().selected).toEqual(["g", "c1"]);
    useHome.setState({ paused: true });
    expect(state.paused).toBe(true);
    expect(Object.keys(state)).toEqual(["home", "selected", "paused", "stream"]);
  });
});

describe("the nodes it builds", () => {
  it("sets class, text, listeners and attributes, and leaves out what is none", () => {
    let pressed = 0;
    const b = el("button", { class: "x", title: "T", hidden: null, onclick: () => pressed++ }, "a", null, el("i"));
    b.click();
    expect(b.outerHTML).toBe('<button class="x" title="T">a<i></i></button>');
    expect(pressed).toBe(1);
    expect(el("span", { text: "<b>" }).innerHTML).toBe("&lt;b&gt;");
    expect(svgEl("path", { d: "M0 0" }).namespaceURI).toBe("http://www.w3.org/2000/svg");
    expect(signature([1, "a"])).toBe('[1,"a"]');
  });
});

describe("what it looks up in its home", () => {
  it("a gatherer by its name", () => {
    expect(gathererNamed("g")).toBeNull();
    state.home = home;
    expect(gathererNamed("g")?.agents.length).toBe(1);
    expect(gathererNamed("h")).toBeNull();
  });
});

describe("an agent's avatar", () => {
  // drawn by the stage (@lighthouse/ui's stage: its tests in stage.test.tsx and step.test.ts)
  const fox = home.gatherers[0].agents[0];
  it("its picture alone, and how one at work is drawn: acting, or simple", () => {
    expect(bareAvatar(fox)).toBe("/avatars/fox.svg?bare=1");
    expect(bareAvatar(actorOf("x"))).toBeNull();
    keepAvatarMode("simple");
    expect(avatarMode).toBe("simple");
    keepAvatarMode("acting");
    expect(avatarMode).toBe("acting");
  });
});
