// A NEW TAB's page (the Launcher's panel, the screen's new_tab slot), drawn as chat apps draw a new chat: a question, the
// message box under it, as the tab's draft left it, in focus; in the box, its line -- attach an image, In (the list's top,
// or a folder: where it is filed), Group (the group it starts in, or on its own), Run on, each its mark alone, said on
// hover; Directory and On (a harness), their marks and values; send -- each choice's drop-down or box a click away;
// why nothing started; the apps to open here instead, a tile each, and "Apps…". What it does is actions.ts's;
// where things start, where.ts's.
import * as Popover from "@radix-ui/react-popover";
import { useLayoutEffect, useRef, useState } from "react";
import { GlyphIcon, StrokeIcon } from "@galaxia/ui/Icon";
import { FolderBrowser, listingVia, listVia, type ListFolders } from "@galaxia/ui/FolderBrowser";
import { filesMachinesOffered, peerLaunch, peerLaunches, thisInstanceLabel } from "@galaxia/ui/home/instances";
import { LOCAL, machinesOffered } from "@galaxia/ui/home/executors";
import { ago } from "@galaxia/ui/format";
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
import { ICONS } from "./icons";
import { focusBox, MessageBox } from "./MessageBox";
import { useLauncher, type AppFound, type LauncherState } from "./store";
import { aloneOk, cwdOf, groupOf, groupOfStart, harnessOf, harnesses, keep, placeGroup, placeOf } from "./where";
import { ALONE } from "@galaxia/ui/home/folder-groups";

export function Launcher() {
  const s = useLauncher();
  const p = s.home ? placeOf(s) : null;
  return (
    <div className="nt-page">
      <h1 className="nt-title">What should a new agent work on?</h1>
      <MessageBox>{s.home ? <Line s={s} p={p} /> : null}</MessageBox>
      <div className="nt-err" role="alert">
        {s.error}
      </div>
      <div className="nt-apps">{s.home ? <Apps s={s} p={p} /> : null}</div>
    </div>
  );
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

/** In, Group, Run on, Directory, On: a chip each -- the first three their marks alone. */
function Line({ s, p }: { s: LauncherState; p: Place | null }) {
  if (s.busy) return <span className="nt-busy">{s.busy}</span>;
  const home = s.home!,
    hs = harnesses(s),
    h = harnessOf(s),
    cwd = cwdOf(s, p);
  const machines = peerLaunches(home);
  // (1.28) the SSH and backend machines this home reaches, whose commands a start runs there (the agent stays here)
  const commands = machinesOffered(home, ago).filter((m) => m.name !== LOCAL && !peerLaunch(m.name));
  const selected = machines.find((choice) => choice.name === s.machine);
  const onCommands = commands.find((choice) => choice.name === s.commandsOn);
  // a peer run and a commands machine are apart: the one picked clears the other, the folder there starts at ~
  const chooseMachine = (machine: string | null) => () =>
    useLauncher.setState({ machine, commandsOn: null, cwd: machine ? "~" : null });
  const chooseCommands = (name: string) => () => useLauncher.setState({ machine: null, commandsOn: name, cwd: "~" });
  const inTitle = `Filed in ${placeName(home, p)}`;
  const at = (q: Place) => (p && q.folder === p.folder ? "chosen" : "");
  const pick = (q: Place) => () => {
    useLauncher.setState({ place: q, cwd: s.machine || s.commandsOn ? "~" : null, group: null });
    keep({ place: q });
  };
  const places: Item[] = placesOf(home).map((x) => ({
    mark: <StrokeIcon d={ICONS.folder} size={16} />,
    text: x.name,
    note: at(x.place),
    depth: x.depth,
    run: pick(x.place),
  }));
  return (
    <>
      <MenuChip
        onClose={focusBox}
        pop="nt:in"
        label="In"
        mark={<StrokeIcon d={ICONS.folder} size={16} />}
        tip={inTitle}
        bare
        head="Start in"
        items={places}
      >
        <span className="val">{placeName(home, p)}</span>
      </MenuChip>
      <GroupChip s={s} p={p} />
      {machines.length || commands.length || s.machine || s.commandsOn ? (
        <MenuChip
          onClose={focusBox}
          pop="nt:machine"
          label="Run on"
          mark={<StrokeIcon d={ICONS.machine} size={16} />}
          tip={`Runs on ${selected?.label ?? onCommands?.label ?? (s.machine ? "a Lighthouse that is unavailable" : thisInstanceLabel(home))}`}
          bare={!s.machine && !s.commandsOn}
          head="Run on"
          items={[
            { mark: null, text: thisInstanceLabel(home), run: chooseMachine(null) },
            ...machines.map(({ name, label, trouble }) => ({
              mark: null,
              text: label,
              note: trouble,
              disabled: !!trouble,
              run: chooseMachine(name),
            })),
            ...commands.map(({ name, label, trouble }) => ({
              mark: null,
              text: `${label} · commands`,
              note: trouble,
              disabled: !!trouble,
              run: chooseCommands(name),
            })),
          ]}
        >
          <span className="val">
            {selected?.label ??
              onCommands?.label ??
              (s.machine || s.commandsOn ? "Unavailable" : thisInstanceLabel(home))}
          </span>
        </MenuChip>
      ) : null}
      <DirChip s={s} p={p} cwd={cwd} />
      {hs.length ? (
        <MenuChip
          onClose={focusBox}
          pop="nt:on"
          label="On"
          mark={<HarnessMark h={h} />}
          tip={`Harness: ${harnessLabel(home, h)}`}
          end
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

/** A folder's folders, as the Directory box's Browse… shows them (docs.listing): on This Mac. */
const listFolders = listVia((dir, root) => galaxia().docs.listing(dir, root));
/** The same on `machine` (none, or This Mac: listFolders; another: machines.listing, its folders only, nothing placed). */
const listFoldersOn = (machine?: string | null): ListFolders =>
  !machine || machine === LOCAL
    ? listFolders
    : listingVia((dir) => galaxia().system.machines.listing(machine, { dir }));

/** "Directory": its chip, and its box a click away -- the directory typed, the ones the place's actors work in a click
 * away, Browse…: this machine's folders walked (none for a start on another machine); Use, or Enter, takes it. */
function DirChip({ s, p, cwd }: { s: LauncherState; p: Place | null; cwd: string }) {
  const [open, setOpen] = useState(false);
  const home = s.home!;
  const alone = groupOfStart(s, p) === ALONE;
  const g: { agents: StartActor[] } | null =
    p && !s.commandsOn && (!s.machine || s.machine === LOCAL) && !peerLaunch(s.machine ?? undefined)
      ? alone
        ? everyActor(home)
        : groupOf(s, p)
      : null;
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
          mark={<StrokeIcon d={ICONS.dir} size={16} />}
          tip={cwd ? `Working directory: ${cwd}` : "Choose a working directory"}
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
            browse={s.commandsOn ? "~" : peerLaunch(s.machine ?? undefined) ? "" : home.home_dir || ""}
            machine={s.commandsOn ?? undefined}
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
  /** Browse…'s home folder ("": none) */
  browse: string;
  /** the machine the start runs on (none: This Mac), whose folders Browse… walks */
  machine?: string;
  onUse: (dir: string) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [value, setValue] = useState(props.dir);
  const [err, setErr] = useState("");
  const [browsing, setBrowsing] = useState(false);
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
      <div className="head">Working directory</div>
      <div className="dir-field">
        <label>
          Path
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
        {props.browse ? (
          <button
            type="button"
            className="browse-btn"
            aria-expanded={browsing}
            title="Pick a folder on this machine"
            onClick={() => setBrowsing(!browsing)}
          >
            Browse…
          </button>
        ) : null}
      </div>
      {browsing && props.browse ? (
        <FolderBrowser
          from={value}
          home={props.browse}
          list={listFoldersOn(props.machine)}
          onPick={(d) => {
            setValue(d);
            setErr("");
          }}
        />
      ) : null}
      {folders.length ? (
        <div className="folders">
          <div className="lbl">{props.alone ? "Where agents work" : "Where its agents work"}</div>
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
    off = !p || alone || !!s.busy || !!s.commandsOn; // (apps start on This Mac or a Lighthouse, not a commands machine)
  const tooled = tooledOf(s.home, harnesses(s));
  const fileMachines = s.home ? filesMachinesOffered(s.home) : [];
  const apps = s.apps.filter((a) => !a.failed).sort(byLabel); // (a group's "+ ⋯" order)
  const why = alone
    ? "Apps open in a group. Pick one under Group."
    : !p
      ? "Make a group first"
      : s.commandsOn
        ? "Apps open on This Mac or a Lighthouse: pick one of those under Run on."
        : "";
  const markOf = (a: AppFound) =>
    a.mark ? (
      <img
        className="app-mark"
        src={`${galaxia().origin}/apps/mark/${encodeURIComponent(a.name)}.svg`}
        alt=""
        draggable={false}
      />
    ) : (
      <StrokeIcon d={ICONS.app} size={20} />
    );
  return (
    <>
      <div className="nt-lbl">Or open an app</div>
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
              <span className="nt-ico">{markOf(a)}</span>
              <span className="nm">{a.label}</span>
            </button>
          ),
        )}
        <button type="button" className="nt-app manage" title="Manage apps" onClick={manageApps}>
          <span className="nt-ico">
            <GlyphIcon name="plus" size={20} />
          </span>
          <span className="nm">Apps…</span>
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
      mark={<StrokeIcon d={now === ALONE ? ICONS.agent : ICONS.group} size={16} />}
      tip={
        now === ALONE
          ? "On its own: shares context with no group"
          : `Group ${named(now ?? def)}: shares context with its agents`
      }
      bare
      head="Starts in"
      items={items}
    >
      <span className="val">{named(now ?? def)}</span>
    </MenuChip>
  );
}
