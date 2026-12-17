// What the panel follows once it has connected (main.tsx, or a test with a fake's `lighthouse`): the home (home.ts), the
// apps found (read again as each new tab comes in sight: an app installed meanwhile), and the new tab the page has it
// draw (layout.new_tab: with this browser's start pick) -> what stops them.
import { setLighthouse, type PanelLighthouse } from "./lighthouse";
import { readApps, readLaunchOptions } from "./home";
import { focusBox } from "./MessageBox";
import { tabTold, useLauncher, type NewTab } from "./store";
import { movedOnce, takeDir } from "./where";

export function start(g: PanelLighthouse): () => void {
  setLighthouse(g);
  const stopDir = useLauncher.subscribe(takeDir); // (the directory suggested: taken once for each place)
  void readLaunchOptions();
  void readApps();
  let first = true;
  const tab = g.system.layout.newTab((item) => {
    const t = item as unknown as NewTab;
    const { tab: was, focus } = useLauncher.getState().tab;
    const early = tabTold({
      tab: t.tab ?? null,
      draft: String(t.draft || ""),
      focus: Number(t.focus) || 0,
      selected: t.selected ?? null,
      desktop: !!t.desktop,
      start: { place: t.start?.place ?? null, harness: t.start?.harness ?? null },
    });
    if (first) {
      first = false;
      movedOnce(t.start); // (a pick kept by an earlier Launcher, in its own storage: the page's now)
    }
    if (early) void g.system.layout.setDraft(useLauncher.getState().text).catch(() => {}); // (kept with its tab)
    if (t.tab && (t.tab !== was || Number(t.focus) !== focus)) focusBox(); // (the keyboard given it: at once)
    if (t.tab && t.tab !== was) {
      void readLaunchOptions();
      void readApps();
    }
  });
  return () => {
    tab.close();
    stopDir();
  };
}
