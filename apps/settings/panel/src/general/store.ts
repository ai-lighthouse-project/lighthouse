// ag's settings (config.toml), as Settings shows and changes them: through its `lighthouse`, the system tier's `config`
// (application_layer/server/apps/config.py); and the harnesses a new agent can start on here (agents.harnesses: the
// default first), of which [start] harness picks the default (step 25).
import { create } from "zustand";
import { lighthouse } from "../lighthouse";
import type { Harness, Settings } from "./types";

const config = () => lighthouse().system.config;

interface SettingsState {
  settings: Settings | null;
  /** Each time the settings are read again: the forms start over from them (their `key`). */
  rev: number;
  /** What the server last said about the model just set (settings.py's `said`). */
  said: string;
  /** Said under the defaults once they are saved. */
  savedDefaults: string;
  /** The config.toml dialog: open, its last error, and each opening's number (the form starts over each time). */
  file: { open: boolean; error: string; rev: number };
  /** Read again -- one read at a time: asked while one is under way, that one's -- or `asked`, a read already asked
   * (the page's head asks one as the panel connects: main.tsx). */
  load: (asked?: Promise<unknown> | null) => Promise<Settings>;
  take: (settings: Settings, said?: string) => void;
  setModel: (model: string, apiBase: string, keyEnv: string) => Promise<Settings>;
  setDefaults: (policy: string | null, pollers: string[], gatherer: string) => Promise<Settings>;
  /** The harnesses a new agent can start on here, the default first (agents.harnesses); null: not read yet. */
  harnesses: Harness[] | null;
  readHarnesses: () => Promise<void>;
  /** [start] harness set (config.defaults' `harness`): the one a new agent starts on -> the settings now. */
  setHarness: (name: string) => Promise<Settings>;
  openFile: () => Promise<void>;
  closeFile: () => void;
  saveFile: (text: string) => Promise<void>;
}

/** Whether `a` and `b` say the same, whatever the server said with either. */
const same = (a: Settings | null, b: Settings): boolean =>
  !!a && JSON.stringify({ ...a, said: null }) === JSON.stringify({ ...b, said: null });

let reading: Promise<Settings> | null = null;

export const useSettings = create<SettingsState>()((set, getState) => ({
  settings: null,
  rev: 0,
  said: "",
  savedDefaults: "",
  file: { open: false, error: "", rev: 0 },
  harnesses: null,
  readHarnesses: async () => {
    try {
      const got = (await lighthouse().agents.harnesses()) as unknown as Harness[];
      set({ harnesses: Array.isArray(got) ? got : [] });
    } catch {
      set({ harnesses: [] });
    }
  },
  setHarness: async (name) => {
    const hs = getState().harnesses || [];
    const chosen = hs.find((h) => h.name === name);
    if (chosen) set({ harnesses: [chosen, ...hs.filter((h) => h !== chosen)] }); // (shown at once)
    const got = (await config().defaults(getState().settings?.version ?? "", {
      harness: name,
    })) as unknown as Settings;
    set((st) => ({ settings: got, said: "", rev: st.rev + 1 }));
    await getState().readHarnesses(); // (the default first: the one set, where it runs)
    return got;
  },
  load: (asked) =>
    (reading ||= (async () => {
      try {
        const s = ((asked && (await asked)) || (await config().read())) as unknown as Settings;
        getState().take(s);
        void getState().readHarnesses();
        return s;
      } finally {
        reading = null;
      }
    })()),
  take: (settings, said = "") =>
    set((st) =>
      // the same as held (read again to open config.toml, say): the forms kept as they are, with what is typed in them
      same(st.settings, settings)
        ? { settings, said: said || st.said }
        : { settings, said, savedDefaults: "", rev: st.rev + 1 },
    ),
  setModel: async (model, apiBase, keyEnv) => {
    const got = (await config().model(model, { api_base: apiBase, key_env: keyEnv })) as unknown as Settings;
    getState().take(got, got.said ?? "");
    return got;
  },
  setDefaults: async (policy, pollers, gatherer) => {
    const got = (await config().defaults(getState().settings?.version ?? "", {
      policy: policy ?? undefined,
      pollers,
      group: gatherer,
    })) as unknown as Settings;
    set((st) => ({ settings: got, said: "", savedDefaults: "Saved: for new groups", rev: st.rev + 1 }));
    return got;
  },
  openFile: async () => {
    await getState()
      .load()
      .catch(() => {});
    if (getState().settings) set((st) => ({ file: { open: true, error: "", rev: st.file.rev + 1 } }));
  },
  closeFile: () => set((st) => ({ file: { ...st.file, open: false, error: "" } })),
  saveFile: async (text) => {
    try {
      const got = (await config().save(text, getState().settings?.version ?? "")) as unknown as Settings;
      set((st) => ({ settings: got, said: "", rev: st.rev + 1, file: { ...st.file, open: false, error: "" } }));
    } catch (e) {
      set((st) => ({ file: { ...st.file, open: true, error: (e as Error).message } }));
    }
  },
}));

/** Whether no model is set, in the file or for this platform (LIGHTHOUSE_LLM_MODEL): every Gatherer call fails until one is. */
export const unset = (s: Settings | null) => !!s && !s.llm.model && !(s.env || {}).LIGHTHOUSE_LLM_MODEL;
