// What the host's browser tests of apps share: a project to open -- a git repository the test makes, with a script that
// draws an SVG -- an intent raised from a panel (Notepad's, a test app: tests/apps/notepad), as a page's link raises
// it, and an app's pane and panel by its name.
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import type { Page } from "@playwright/test";
import { appFrame, chat, expect, homeAs } from "./test";
import { GATHERER } from "./home";
import { popupPage, openAppsMenu } from "./sidebar";

/** Keep test apps in the seeded group when launched from Apps. */
export async function useAppStartGroup(page: Page): Promise<void> {
  await homeAs(page, (home) => ({ ...home, start_group: GATHERER }));
}

export function project(): { repo: string; plot: string } {
  const repo = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), "ag-preview-")));
  const plot = path.join(repo, "plot.py");
  fs.writeFileSync(
    plot,
    'print(\'drawing\')\nopen(\'out.svg\', \'w\').write(\'<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40"><rect width="40" height="40" fill="#3a7"/></svg>\')\n',
  );
  const env = {
    ...process.env,
    GIT_AUTHOR_NAME: "t",
    GIT_AUTHOR_EMAIL: "t@t",
    GIT_COMMITTER_NAME: "t",
    GIT_COMMITTER_EMAIL: "t@t",
  };
  execFileSync("git", ["init", "-q"], { cwd: repo, env });
  execFileSync("git", ["add", "."], { cwd: repo, env });
  execFileSync("git", ["commit", "-qm", "init"], { cwd: repo, env });
  return { repo, plot };
}

/** An intent raised from a panel, as a page's link raises it: through the test app's SDK (tests/apps/notepad). */
export async function raise(page: Page, kind: string, data: Record<string, unknown>) {
  if (!(await page.locator("#top-row > .app-pane[data-app=notepad]").count())) {
    await openAppsMenu(page);
    await popupPage(page).locator(".row-menu[role=menu]").getByText("Notepad", { exact: true }).click();
    await expect(
      page.locator("#top-row > .app-pane[data-app=notepad]").frameLocator("iframe").locator("body[data-ready='1']"),
    ).toHaveCount(1);
  }
  const notes = appFrame(page, "notepad")!;
  type Notes = { notes: { ui: { intent: (k: string, o: { data: object }) => Promise<unknown> } } };
  await notes.evaluate(
    ([k, d]) => (window as unknown as Notes).notes.ui.intent(k as string, { data: d as object }),
    [kind, data],
  );
}

/** App `app`'s pane above the panes (each of its instances' shown: one, mostly), and its panel. */
export const appPane = (page: Page, app: string) => page.locator(`#top-row > .app-pane[data-app=${app}]`);
export const appPanel = (page: Page, app: string) => appPane(page, app).frameLocator("iframe");

/** A message's words in the actor's pane, drawn as Chat draws them (@lighthouse/ui's md.ts, in Chat's panel: its frame):
 * its link. */
export async function says(page: Page, id: string, md: string) {
  await chat(page)
    .locator("#pane-here")
    .evaluate(
      (here, [id, text]) => {
        const ag = (window as unknown as { agChat: { ui: { markdown: (t: string) => HTMLElement } } }).agChat;
        const box = ag.ui.markdown(text);
        box.id = id;
        Object.assign(box.style, { position: "absolute", left: "40px", top: "60px", zIndex: "50" });
        here.append(box);
      },
      [id, md],
    );
  return chat(page).locator(`#${id} a`);
}
