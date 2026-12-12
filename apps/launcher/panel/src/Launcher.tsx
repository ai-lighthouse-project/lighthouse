// A NEW TAB's page (the Launcher's panel, the screen's new_tab slot): the message box, as the tab's draft left it, in
// focus; under it, its line -- In (the list's top, or a folder: where it is filed), Group (the group it starts in, or on
// its own), Directory, On (a harness): a chip each, its
// drop-down or box a click away -- why nothing started; the apps to open here instead, and "Apps…"; a hint. What it
// does is actions.ts's; where things start, where.ts's.
import * as Popover from "@radix-ui/react-popover";
import { useLayoutEffect, useRef, useState } from "react";
import { StrokeIcon } from "@galaxia/ui/Icon";
import { instancesOffered, peerLaunch, peerLaunches } from "@galaxia/ui/home/instances";
import {
  byLabel,
  everyActor,
  folderPicks,
  foldersOf,
  groupSaid,
  groupTitle,
  harnessLabel,
  lastPart,
  noHarness,
  opensWithAgent,
  placeName,
  placesOf,
  shortDir,
  tooledOf,
  type Place,
  type StartActor,
} from "@galaxia/ui/start-rules";
import { Chip } from "./Chip";
import { MenuChip, type Item } from "./MenuChip";
import { FilesPicker } from "./FilesPicker";
import { galaxia } from "./galaxia";
import { readLaunchOptions } from "./home";
import { manageApps, openApp } from "./actions";
import { focusBox, MessageBox } from "./MessageBox";
import { useLauncher, type AppFound, type LauncherState } from "./store";
import { aloneOk, cwdOf, groupOf, groupOfStart, harnessOf, harnesses, keep, placeGroup, placeOf } from "./where";
import { ALONE } from "@galaxia/ui/home/folder-groups";

/** The marks of the page's own (its core/page/icons.ts's): the list's top, a group, a folder, an actor, an app. */
const ICONS = {
  top: "M8 2.25l6 3-6 3-6-3zM2 8l6 3 6-3M2 10.75l6 3 6-3",
  group:
    "M5.75 3.5a1.75 1.75 0 1 1 0 3.5a1.75 1.75 0 1 1 0-3.5zM10.25 3.5a1.75 1.75 0 1 1 0 3.5a1.75 1.75 0 1 1 0-3.5zM2.5 12.5c0-1.9 1.4-3.25 3.25-3.25S9 10.6 9 12.5M7 12.5c0-1.9 1.4-3.25 3.25-3.25s3.25 1.35 3.25 3.25",
  folder: "M1.75 4a1 1 0 0 1 1-1h3.4l1.5 1.6h5.6a1 1 0 0 1 1 1v6.65a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1z",
  agent:
    "M4.75 5.25h6.5A1.75 1.75 0 0 1 13 7v4.5a1.75 1.75 0 0 1-1.75 1.75h-6.5A1.75 1.75 0 0 1 3 11.5V7a1.75 1.75 0 0 1 1.75-1.75z" +
    "M8 2.5v2.75M6.25 8.25v1.5M9.75 8.25v1.5M1.25 8.5v2.5M14.75 8.5v2.5",
  app:
    "M3.5 2.5h3a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1zM9.5 2.5h3a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-3" +
    "a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1zM3.5 8.5h3a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1zM9.5 8.5h3" +
    "a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1z",
};
const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || "");

export function Launcher() {
  const s = useLauncher();
  const p = s.home ? placeOf(s) : null;
  return (
    <div className="nt-page">
      <MessageBox>{s.home ? <Line s={s} p={p} /> : null}</MessageBox>
      <div className="nt-err" role="alert">
        {s.error}
      </div>
      <div className="nt-apps">{s.home ? <Apps s={s} p={p} /> : null}</div>
      <div className="nt-hint">{`Or click a task in the list to open it here.${keysSaid(s.tab.desktop)}`}</div>
    </div>
  );
}

function keysSaid(desktop: boolean): string {
  if (desktop)
    return IS_MAC
      ? " ⌘T opens a new tab, ⌘W closes the current one."
      : " Ctrl+T opens a new tab, Ctrl+W closes the current one.";
  return IS_MAC ? " ⌃T opens a new tab, ⌃W closes the current one." : "";
}

/** A harness's mark (harness_kit/marks/<name>.svg, as the home has it: its `mark`): a badge; a grey "?" for none. */
function HarnessMark({ h }: { h: string | null }) {
  const home = useLauncher((x) => x.home);
  const ref = useRef<HTMLSpanElement>(null);
  const mark = home?.harness_info?.[h || ""]?.mark || "",
    name = harnessLabel(home, h);
  useLayoutEffect(() => {
    const at = ref.current;
    if (!at) return;
    const root = mark ? new DOMParser().parseFromString(mark, "image/svg+xml").documentElement : null;
    if (root && root.nodeName === "svg") {
      const svg = document.importNode(root, true) as unknown as SVGSVGElement;
      svg.querySelectorAll("title, script").forEach((t) => t.remove());
      svg.setAttribute("class", "badge");
      svg.setAttribute("role", "img");
      svg.setAttribute("aria-label", name);
      at.replaceChildren(svg);
    } else at.replaceChildren();
  }, [mark, name]);
  return mark ? (
    <span ref={ref} className="mark" />
  ) : (
    <svg className="badge" viewBox="0 0 24 24" role="img" aria-label={name}>
      <circle cx="12" cy="12" r="12" fill="#898781" />
      <text x="12" y="16" textAnchor="middle" fill="#fff" fontSize="12" fontWeight="700" fontFamily="system-ui">
        ?
      </text>
    </svg>
  );
}

/** In, Directory, On: a chip each. */
function Line({ s, p }: { s: LauncherState; p: Place | null }) {
  if (s.busy) return <span className="nt-busy">{s.busy}</span>;
  const home = s.home!,
    hs = harnesses(s),
    h = harnessOf(s),
    cwd = cwdOf(s, p);
  const machines = peerLaunches(home);
  const selected = machines.find((choice) => choice.name === s.machine);
  const chooseMachine = (machine: string | null) => () => useLauncher.setState({ machine, cwd: machine ? "~" : null });
  const inTitle = `Filed in ${placeName(home, p)}`;
  const at = (q: Place) => (p && q.folder === p.folder ? "chosen" : "");
  const pick = (q: Place) => () => {
    useLauncher.setState({ place: q, cwd: s.machine ? "~" : null, group: null });
    keep({ place: q });
  };
  const places: Item[] = placesOf(home).map((x) => ({
    mark: <StrokeIcon d={x.folder ? ICONS.folder : ICONS.top} size={16} />,
    text: x.name,
    note: at(x.place),
    depth: x.depth,
    run: pick(x.place),
  }));
  return (
    <>
      <MenuChip onClose={focusBox} pop="nt:in" label="In" title={inTitle} head="Start in" items={places}>
        <span className="val">{placeName(home, p)}</span>
      </MenuChip>
      <GroupChip s={s} p={p} />
      {machines.length || s.machine ? (
        <MenuChip
          onClose={focusBox}
          pop="nt:machine"
          label="Run on"
          title="Choose where the new agent or app runs"
          head="Run on"
          items={[
            { mark: null, text: "This Galaxia", run: chooseMachine(null) },
            ...machines.map(({ name, label, trouble }) => ({
              mark: null,
              text: label,
              note: trouble,
              disabled: !!trouble,
              run: chooseMachine(name),
            })),
          ]}
        >
          <span className="val">{selected?.label ?? (s.machine ? "Unavailable" : "This Galaxia")}</span>
        </MenuChip>
      ) : null}
      <DirChip s={s} p={p} cwd={cwd} />
      {hs.length ? (
        <MenuChip
          onClose={focusBox}
          pop="nt:on"
          label="On"
          title={`Harness: ${harnessLabel(home, h)}`}
          head="Run on"
          items={
            hs.length > 1
              ? hs.map((x, i) => ({
                  mark: <HarnessMark h={x} />,
                  text: harnessLabel(home, x),
                  note: x === h ? "chosen" : i === 0 ? "default" : "", // (the home's: Settings -> General)
                  run: () => useLauncher.setState({ harness: x }),
                }))
              : []
          }
        >
          <HarnessMark h={h} />
          <span className="val">{harnessLabel(home, h)}</span>
        </MenuChip>
      ) : (
        <span className="nt-none" title={noHarness(home)}>
          No harness here
        </span>
      )}
    </>
  );
}

/** "Directory": its chip, and its box a click away -- the directory typed, the ones the place's actors work in a click
 * away; Use, or Enter, takes it. */
function DirChip({ s, p, cwd }: { s: LauncherState; p: Place | null; cwd: string }) {
  const [open, setOpen] = useState(false);
  const home = s.home!;
  const alone = groupOfStart(s, p) === ALONE;
  const g: { agents: StartActor[] } | null =
    p && !peerLaunch(s.machine ?? undefined) ? (alone ? everyActor(home) : groupOf(s, p)) : null;
  return (
    <Popover.Root
      open={open}
      onOpenChange={(shown) => {
        setOpen(shown);
        if (shown) void readLaunchOptions(true);
      }}
    >
      <Popover.Trigger asChild disabled={!p}>
        <Chip
          pop="nt:dir"
          label="Directory"
          title={cwd ? `Working directory: ${cwd}` : "Choose a working directory"}
          on={!!p}
        >
          <span className="val dir">{shortDir(cwd) || "Choose one"}</span>
        </Chip>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          className="pop-box"
          side="bottom"
          align="start"
          sideOffset={4}
          collisionPadding={8}
          onOpenAutoFocus={(ev) => {
            ev.preventDefault();
            const input = (ev.currentTarget as HTMLElement | null)?.querySelector("input");
            if (!input) return;
            input.focus({ preventScroll: true });
            input.setSelectionRange(input.value.length, input.value.length);
            input.scrollLeft = input.scrollWidth;
          }}
          onCloseAutoFocus={(ev) => {
            ev.preventDefault();
            focusBox();
          }}
        >
          <DirBox
            dir={cwd}
            g={g}
            alone={alone}
            home={home.home_dir}
            onUse={(v) => {
              useLauncher.setState({ cwd: v });
              setOpen(false);
            }}
          />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

function DirBox(props: {
  dir: string;
  g: { agents: StartActor[] } | null;
  alone: boolean;
  home: string | undefined;
  onUse: (dir: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(props.dir);
  const [err, setErr] = useState("");
  const use = () => {
    const v = value.trim();
    if (!v) {
      setErr("Which directory?");
      input.current?.focus();
      return;
    }
    props.onUse(v);
  };
  const folders = props.g ? folderPicks(foldersOf(props.g, props.home), props.dir) : [];
  return (
    <div className="start-box" role="dialog" aria-label="Working directory">
      <div className="head">Where the new actor works</div>
      <label>
        Working directory
        <input
          ref={input}
          type="text"
          value={value}
          spellCheck={false}
          aria-label="Working directory"
          placeholder="~/projects/my-project"
          onChange={(ev) => {
            setValue(ev.target.value);
            setErr("");
          }}
          onKeyDown={(ev) => {
            if (ev.key !== "Enter") return;
            ev.preventDefault();
            use();
          }}
        />
      </label>
      {folders.length ? (
        <div className="folders">
          <div className="lbl">{props.alone ? "Where actors work" : "Where its actors work"}</div>
          {folders.map((d) => (
            <button
              key={d}
              type="button"
              title={d}
              onClick={() => {
                setValue(d);
                setErr("");
                input.current?.focus();
              }}
            >
              <span className="nm">{lastPart(d)}</span>
              <span className="at">{d}</span>
            </button>
          ))}
        </div>
      ) : null}
      <div className="on">
        <button type="button" className="go" onClick={use}>
          Use
        </button>
      </div>
      <div className="err" role="alert">
        {err}
      </div>
    </div>
  );
}

/** The apps to open here instead -- each once, in the place's group; one that opens with an agent of its own started
 * with it -- and "Apps…": the apps installed and to install. */
function Apps({ s, p }: { s: LauncherState; p: Place | null }) {
  const alone = groupOfStart(s, p) === ALONE,
    off = !p || alone || !!s.busy;
  const tooled = tooledOf(s.home, harnesses(s));
  const fileMachines = s.home ? [...instancesOffered(s.home), ...peerLaunches(s.home)] : [];
  const apps = s.apps.filter((a) => !a.failed).sort(byLabel); // (a group's "+ ⋯" order)
  const why = alone ? "Apps open in a group. Pick one under Group." : !p ? "Make a group first" : "";
  const markOf = (a: AppFound) =>
    a.mark ? (
      <img
        className="app-mark"
        src={`${galaxia().origin}/apps/mark/${encodeURIComponent(a.name)}.svg`}
        alt=""
        draggable={false}
      />
    ) : (
      <StrokeIcon d={ICONS.app} size={16} />
    );
  return (
    <>
      <div className="nt-lbl">Or open</div>
      <div className="nt-row">
        {apps.map((a) =>
          a.name === "files" && fileMachines.length > 1 ? (
            <FilesPicker key={a.name} app={a} machines={fileMachines} cwd={cwdOf(s, p)} disabled={off} title={why}>
              {markOf(a)}
            </FilesPicker>
          ) : (
            <button
              key={a.name}
              type="button"
              className="nt-app"
              title={
                why ||
                (opensWithAgent(a, tooled)
                  ? `${a.description || a.label} · with its own agent`
                  : a.description || a.label)
              }
              disabled={off}
              onClick={() => void openApp(a)}
            >
              {markOf(a)}
              <span>{a.label}</span>
            </button>
          ),
        )}
        <button type="button" className="nt-app manage" title="Manage apps" onClick={manageApps}>
          <StrokeIcon d={ICONS.app} size={16} />
          <span>Apps…</span>
        </button>
      </div>
    </>
  );
}

/** (Step 35) "Group": the group the new actor starts in -- the place's to begin with (its folder's setting, the start
 * group at the top) -- another, or on its own, for this start alone. */
function GroupChip({ s, p }: { s: LauncherState; p: Place | null }) {
  const home = s.home!;
  const def = placeGroup(s, p),
    now = groupOfStart(s, p);
  if (!p || def === null) return null;
  const named = (g: string) => groupSaid(home, g);
  const items: Item[] = [
    ...home.gatherers
      .filter((g) => !g.alone)
      .map((g) => ({
        mark: <StrokeIcon d={ICONS.group} size={16} />,
        text: groupTitle(g),
        note: g.name === now ? "chosen" : g.name === def ? "this folder's" : "",
        run: () => useLauncher.setState({ group: g.name === def ? null : g.name }),
      }))
      .sort((x, y) => x.text.localeCompare(y.text)),
    ...(aloneOk(s) || def === ALONE
      ? [
          {
            mark: <StrokeIcon d={ICONS.agent} size={16} />,
            text: "On its own",
            note: now === ALONE ? "chosen" : "shares context with no group",
            run: () => useLauncher.setState({ group: def === ALONE ? null : ALONE }),
          },
        ]
      : []),
  ];
  return (
    <MenuChip
      onClose={focusBox}
      pop="nt:group"
      label="Group"
      title={`Starts in ${named(now ?? def)}: it shares context with its actors`}
      head="Starts in"
      items={items}
    >
      <span className="val">{named(now ?? def)}</span>
    </MenuChip>
  );
}
