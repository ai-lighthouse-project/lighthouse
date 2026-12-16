// A NEW TAB's "Run on" chip with a SSH or backend machine (1.28): its commands run there, in the folder picked there
// (commands_folder), while the agent starts in this Lighthouse's own folder. The chip's commands machines are offered
// apart from the other Lighthouses; no app opens on one (its folder is not this Lighthouse's).
import { expect, PASS, test } from "./test";
import { launcher } from "./launcher";
import { panelRouted } from "./panel-as";
import { box, chip, newTabHome, type Home } from "./new-tab-home";

test("a SSH machine's commands run there: the agent starts here, its commands in the folder picked there", async ({
  page,
}) => {
  await newTabHome(page);
  const routed = await panelRouted(page, "launcher");
  routed.replies.push((call, _args, value) =>
    call === "home.launch_options"
      ? {
          ...(value as Home),
          machines: [{ name: "vm1", state: "reachable", used: true, home_dir: "/home/vm" }],
        }
      : value,
  );
  routed.answers["agents.create"] = () => PASS;
  await page.goto("/");
  await page.getByRole("button", { name: "New tab", exact: true }).click();
  const run = launcher(page).locator('.nt-chip[data-pop="nt:machine"]');
  await run.click();
  await launcher(page)
    .getByRole("menuitem", { name: /vm1 · commands/ })
    .click();
  await expect(chip(page, "dir")).toHaveText("~");
  await box(page).fill("Check the build");
  await box(page).press("Enter");
  await expect.poll(() => routed.calls.filter((c) => c.call === "agents.create").length).toBeGreaterThan(0);
  const created = routed.calls.find((c) => c.call === "agents.create")!.args as Record<string, unknown>;
  expect(created.commands_on).toBe("vm1");
  expect(created.commands_folder).toBe("~");
  expect(created.machine).toBeUndefined();
  expect(created.cwd).not.toBe("~");
});
