// SETTINGS, the panel: its four parts, one shown at a time -- General (the page's look; Lighthouse's settings: the
// Gatherer's model, a new group's defaults, the harnesses it runs, config.toml itself), Apps (the app manager),
// Machines (the machines Lighthouse reaches: machines/) and (step 34) Lighthouses (the servers and their clients found on
// them: machines/LighthousesPage.tsx) -- picked in its bar, or by a link to a place in it (links.ts:
// `ag://settings/<where>`), and the app manager's dialogs over them.
import { useEffect, type ReactNode } from "react";
import { closeDialog, reload, select, useCatalog } from "./apps/store";
import { AgSettings } from "./general/AgSettings";
import { Look } from "./general/Look";
import { useSettings } from "./general/store";
import { LighthousesPage } from "./machines/LighthousesPage";
import { MachinesPage } from "./machines/MachinesPage";
import { again, look } from "./machines/store";
import { create } from "zustand";

export type Part = "general" | "apps" | "machines" | "lighthouses";

// The app manager (its page and dialogs, and what they are built with) loaded apart: General drawn first, without it --
// what opening Settings waits on -- then the app manager fetched while the panel is idle, ready for its first showing.
// (Not React's lazy: a lazy part shown waits for the next of React's reveals, up to 300 ms.)
type AppsParts = { AppsPage: () => ReactNode; Dialogs: () => ReactNode };
const useAppsParts = create<{ parts: AppsParts | null }>()(() => ({ parts: null }));
let loading: Promise<void> | null = null;
/** The app manager fetched ahead (main.tsx, once General is drawn), or as it is first shown. */
export function appsAhead(): Promise<void> {
  loading ||= Promise.all([import("./apps/AppsPage"), import("./apps/Dialogs")])
    .then(([a, d]) => useAppsParts.setState({ parts: { AppsPage: a.AppsPage, Dialogs: d.Dialogs } }))
    .catch((e: unknown) => {
      loading = null;
      console.error(e);
    });
  return loading;
}

/** The part shown. */
export const useShown = create<{ part: Part }>()(() => ({ part: "general" }));

/** Part `part` shown, read again: the app manager's apps (and whether any has an update), the machines (once their
 * page is drawn, which reads them: machines/store.ts), ag's settings. */
export function show(part: Part): void {
  useShown.setState({ part });
  if (part === "apps") void reload(true);
  else if (part === "machines") again();
  else if (part === "lighthouses") {
    again();
    void look();
  } else
    void useSettings
      .getState()
      .load()
      .catch(() => {});
}

function Bar() {
  const part = useShown((s) => s.part);
  const tab = (id: Part, label: string) => (
    <button
      type="button"
      id={`nav-${id}`}
      role="tab"
      aria-selected={part === id}
      aria-controls={`part-${id}`}
      className={part === id ? "on" : ""}
      onClick={() => show(id)}
    >
      {label}
    </button>
  );
  return (
    <div className="st-bar">
      <h1>Settings</h1>
      <div className="st-tabs" role="tablist" aria-label="Settings">
        {tab("general", "General")}
        {tab("apps", "Apps")}
        {tab("machines", "Machines")}
        {tab("lighthouses", "Instances")}
      </div>
    </div>
  );
}

function General() {
  return (
    <div className="st-general" id="part-general" role="tabpanel" aria-labelledby="nav-general">
      <section className="st-sec">
        <h2 className="st-h">This page</h2>
        <Look />
      </section>
      <section className="st-sec">
        <h2 className="st-h">Lighthouse</h2>
        <section className="cfg" id="cfg">
          <AgSettings />
        </section>
      </section>
    </div>
  );
}

export function Settings() {
  const part = useShown((s) => s.part);
  const parts = useAppsParts((s) => s.parts);
  const dialogs = useCatalog((s) => !!s.dialog) || part === "apps";
  useEffect(() => {
    if (dialogs && !parts) void appsAhead();
  }, [dialogs, parts]);
  useEffect(() => {
    // Esc: the dialog open closed (Radix's own, first), else an app's details; else the page's (the kit passes it on)
    const key = (ev: KeyboardEvent) => {
      if (ev.key !== "Escape" || ev.defaultPrevented) return;
      if (closeDialog()) return ev.preventDefault();
      if (useShown.getState().part === "apps" && useCatalog.getState().sel) {
        select(null);
        ev.preventDefault();
      }
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  return (
    <div className="st-panel">
      <Bar />
      <div className="st-body">
        {part === "general" ? (
          <General />
        ) : part === "machines" ? (
          <div className="st-machines" id="part-machines" role="tabpanel" aria-labelledby="nav-machines">
            <MachinesPage />
          </div>
        ) : part === "lighthouses" ? (
          <div className="st-machines" id="part-lighthouses" role="tabpanel" aria-labelledby="nav-lighthouses">
            <LighthousesPage />
          </div>
        ) : (
          <div className="st-apps" id="part-apps" role="tabpanel" aria-labelledby="nav-apps">
            {parts ? <parts.AppsPage /> : null}
          </div>
        )}
      </div>
      {dialogs && parts ? <parts.Dialogs /> : null}
    </div>
  );
}
