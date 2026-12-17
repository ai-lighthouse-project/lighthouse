import { act, fireEvent, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { failure } from "@lighthouse/protocol";
import { useLauncher } from "./store";
import { NEW, box, enter, fake, home, homeIs, order, tab } from "./Launcher.testing";

describe("image attachments in New Tab", () => {
  it.each(["paste", "drop"])("attaches an image on %s before it can send the first message", async (method) => {
    homeIs(home());
    tab({ draft: "Look at this" });
    let finish!: (value: { path: string }) => void;
    fake.answers["agents.upload"] = () => new Promise((resolve) => (finish = resolve));
    const file = new File([new Uint8Array([137, 80, 78, 71])], "shot.png", { type: "image/png" });
    box().setSelectionRange(box().value.length, box().value.length);
    await act(async () => {
      if (method === "paste") fireEvent.paste(box(), { clipboardData: { files: [file] } });
      else fireEvent.drop(box(), { dataTransfer: { types: ["Files"], files: [file] } });
    });
    await vi.waitFor(() => expect(fake.made("agents.upload")).toHaveLength(1));
    expect(fake.made("agents.upload")[0]).toMatchObject({ type: "image/png", name: "shot.png", draft: "t1" });
    await enter();
    expect(fake.made("agents.create")).toHaveLength(0);

    const path = "/home/u/.lighthouse/uploads/shot.png";
    await act(async () => finish({ path }));
    expect(fake.made("layout.set_draft")).toEqual([
      { text: `Look at this [Image: ${path}] `, tab: "t1", previous: "Look at this" },
    ]);
    expect(box().value).toBe(`Look at this [Image: ${path}] `);
    await enter();
    expect(fake.made("agents.stage_images")).toHaveLength(0);
    expect(fake.made("agents.send")).toEqual([
      { channel: NEW, text: `Look at this [Image: ${path}]`, group: "demo", fullscreen: true },
    ]);
  });

  it("retains the draft on failed remote delivery and stages it on the newly selected Lighthouse", async () => {
    homeIs(home());
    const source = "Look [Image: /origin/uploads/draft-t1-shot.png] ";
    const destination = "Look [Image: /second/uploads/peer-shot.png]";
    tab({ draft: source });
    act(() => useLauncher.setState({ machine: "lighthouse:first", cwd: "/first/work" }));
    fake.answers["agents.stage_images"] = () => {
      throw failure("unavailable", "the first Lighthouse is offline");
    };

    await enter();
    expect(screen.getByRole("alert").textContent).toContain("the first Lighthouse is offline");
    expect(box().value).toBe(source);
    expect(box().disabled).toBe(false);
    expect(fake.made("agents.create")).toHaveLength(0);
    expect(fake.made("agents.send")).toHaveLength(0);
    expect(fake.made("layout.set_draft")).toHaveLength(0);

    act(() => useLauncher.setState({ machine: "lighthouse:second", cwd: "/second/work" }));
    fake.answers["agents.stage_images"] = { text: destination };
    await enter();
    expect(fake.made("agents.stage_images")).toEqual([
      { draft: "t1", text: source.trim(), group: "demo", machine: "lighthouse:first", alone: false },
      { draft: "t1", text: source.trim(), group: "demo", machine: "lighthouse:second", alone: false },
    ]);
    expect(fake.made("agents.create")).toEqual([
      { group: "demo", cwd: "/second/work", harness: "claude", machine: "lighthouse:second" },
    ]);
    expect(fake.made("agents.send")).toEqual([{ channel: NEW, text: destination, group: "demo", fullscreen: true }]);
    expect(order().filter((call) => call.startsWith("agents."))).toEqual([
      "agents.stage_images",
      "agents.stage_images",
      "agents.create",
      "agents.send",
    ]);
  });

  it("keeps the message editable when an attachment fails", async () => {
    homeIs(home());
    tab({ draft: "Keep these words" });
    fake.answers["agents.upload"] = () => {
      throw failure("invalid", "unsupported image type");
    };
    const file = new File(["<svg/>"], "shot.svg", { type: "image/svg+xml" });
    await act(async () => void fireEvent.paste(box(), { clipboardData: { files: [file] } }));
    await vi.waitFor(() => expect(screen.getByRole("alert").textContent).toContain("unsupported image type"));
    expect(box().value).toBe("Keep these words");
    expect(box().readOnly).toBe(false);
    expect(fake.made("layout.set_draft")).toHaveLength(0);
  });
});
