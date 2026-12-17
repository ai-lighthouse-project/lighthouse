// A NEW TAB's page (the Launcher's panel, the screen's new_tab slot), drawn as chat apps draw a new chat: a question, the
// message box under it, as the tab's draft left it, in focus; in the box, its line -- attach an image, In (the list's top,
// or a folder: where it is filed), Group (the group it starts in, or on its own), each its mark alone, said on hover;
// Where (the machine it runs on and the folder there, one box: @lighthouse/ui's WhereBox) and On (a harness), their marks
// and values; send -- each choice's drop-down or box a click away;
// why nothing started; the apps to open here instead, a tile each, and "Apps…". What it does is actions.ts's;
// where things start, where.ts's.
import * as Popover from "@radix-ui/react-popover";
import { useLayoutEffect, useRef, useState } from "react";
import { GlyphIcon, StrokeIcon } from "@lighthouse/ui/Icon";
import { listingVia, listVia, type ListFolders } from "@lighthouse/ui/FolderBrowser";
import { WhereBox, type Where, type WhereChoice } from "@lighthouse/ui/WhereBox";
import { filesMachinesOffered, peerLaunch, peerLaunches, thisInstanceLabel } from "@lighthouse/ui/home/instances";
import { LOCAL, machinesOffered } from "@lighthouse/ui/home/executors";
import { ago } from "@lighthouse/ui/format";
import {
  byLabel,
  everyActor,
  folderPicks,
  foldersOf,
  groupSaid,
  groupTitle,
  harnessLabel,
  noHarness,
  opensWithAgent,
  placeName,
  placesOf,
  shortDir,
  tooledOf,
  type Place,
  type StartActor,
} from "@lighthouse/ui/start-rules";
import type { LauncherHome } from "./store";
import { Chip } from "./Chip";
import { MenuChip, type Item } from "./MenuChip";
import { FilesPicker } from "./FilesPicker";
import { lighthouse } from "./lighthouse";
import { readLaunchOptions } from "./home";
import { manageApps, openApp } from "./actions";
import { ICONS } from "./icons";
import { focusBox, MessageBox } from "./MessageBox";
import { useLauncher, type AppFound, type LauncherState } from "./store";
import {
  aloneOk,
  cwdOf,
  groupOf,
  groupOfStart,
  harnessOf,
  harnesses,
  keep,
  localDirOf,
  placeGroup,
  placeOf,
} from "./where";
import { ALONE } from "@lighthouse/ui/home/folder-groups";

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

/** In, Group, Where, On: a chip each -- the first two their marks alone. */
function Line({ s, p }: { s: LauncherState; p: Place | null }) {
  if (s.busy) return <span className="nt-busy">{s.busy}</span>;
  const home = s.home!,
    hs = harnesses(s),
    h = harnessOf(s);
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
      <WhereChip s={s} p={p} />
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

/** A folder's folders, as Browse… shows them (docs.listing): on This Mac. */
const listFolders = listVia((dir, root) => lighthouse().docs.listing(dir, root));

/** Where a start may run, as Where's Machine offers it: this Lighthouse first, then each other Lighthouse of this server
 * (the agent itself runs there), then (1.28) each SSH or backend machine this home reaches (`· commands`: the agent
 * stays here, its commands run there) -- each what is wrong with reaching it now. */
function whereChoices(home: LauncherHome): WhereChoice[] {
  const commands = machinesOffered(home, ago).filter((m) => m.name !== LOCAL && !peerLaunch(m.name));
  return [
    { value: LOCAL, label: thisInstanceLabel(home) },
    ...peerLaunches(home).map(({ name, label, trouble }) => ({ value: name, label, trouble })),
    ...commands.map(({ name, label, trouble }) => ({ value: name, label: `${label} · commands`, trouble })),
  ];
}
/** The machine Where says now: another Lighthouse's run, a commands machine, else this Lighthouse. */
const machineOf = (s: LauncherState): string => s.machine ?? s.commandsOn ?? LOCAL;
/** The tab's choices for a machine picked under Where: another Lighthouse runs the agent; any other machine runs its
 * commands alone (the two never both); this Lighthouse, neither. */
const picked = (m: string): Pick<LauncherState, "machine" | "commandsOn"> =>
  m === LOCAL
    ? { machine: null, commandsOn: null }
    : peerLaunch(m)
      ? { machine: m, commandsOn: null }
      : { machine: null, commandsOn: m };

/** "Where": its chip -- the machine it runs on (but for this Lighthouse) and the folder there -- and its box a click away
 * (@lighthouse/ui's WhereBox): the machine picked, the folder typed, the folders the place's agents work in a click away
 * (this Lighthouse's), Browse…: the folders of the machine picked walked (another Lighthouse's listed there, for a start
 * in the group this one starts in: router-checked as a launch); Use, or Enter, takes both. */
function WhereChip({ s, p }: { s: LauncherState; p: Place | null }) {
  const [open, setOpen] = useState(false);
  const home = s.home!;
  const cwd = cwdOf(s, p),
    machine = machineOf(s);
  const choices = whereChoices(home);
  const on = choices.find((c) => c.value === machine);
  const where = machine === LOCAL ? "" : (on?.label ?? "Unavailable");
  const shown = shortDir(cwd) || "Choose one";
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
          pop="nt:where"
          label="Where"
          mark={<StrokeIcon d={machine === LOCAL ? ICONS.dir : ICONS.machine} size={16} />}
          tip={
            (where ? `Runs on ${where}` : `Runs on ${thisInstanceLabel(home)}`) +
            (cwd ? ` · in ${cwd}` : " · choose a working directory")
          }
          on={!!p}
        >
          <span className="val dir">{where ? `${where} · ${shown}` : shown}</span>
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
            const input = (ev.currentTarget as HTMLElement | null)?.querySelector<HTMLInputElement>(".dir-field input");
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
          <WherePop
            s={s}
            p={p}
            choices={choices}
            start={{ machine, dir: cwd }}
            onUse={(w) => {
              useLauncher.setState({ ...picked(w.machine), cwd: w.dir });
              setOpen(false);
            }}
          />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

function WherePop({
  s,
  p,
  choices,
  start,
  onUse,
}: {
  s: LauncherState;
  p: Place | null;
  choices: WhereChoice[];
  start: Where;
  onUse: (w: Where) => void;
}) {
  const home = s.home!;
  const [w, setW] = useState(start);
  const [err, setErr] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const alone = groupOfStart(s, p) === ALONE;
  // the folders the place's agents work in (this Lighthouse's alone: never a suggestion for another machine)
  const g: { agents: StartActor[] } | null = p ? (alone ? everyActor(home) : groupOf(s, p)) : null;
  // the group a start here goes in: another Lighthouse's folders are listed for it (as its launch is checked)
  const group = groupOf(s, p)?.name;
  const use = () => {
    const dir = w.dir.trim();
    if (!dir) {
      setErr("Which directory?");
      input.current?.focus();
      return;
    }
    onUse({ machine: w.machine, dir });
  };
  return (
    <div className="start-box" role="dialog" aria-label="Where it works">
      <div className="head">Where it works</div>
      <WhereBox
        choices={choices}
        value={w}
        onChange={(next) => {
          setW(next);
          setErr("");
        }}
        dirOn={(m) => (m === LOCAL ? localDirOf(s, p) : "~")}
        homeOn={(m) => (m === LOCAL ? home.home_dir || "" : "~")}
        listOn={(m): ListFolders =>
          m === LOCAL
            ? listFolders
            : listingVia((dir) =>
                lighthouse().system.machines.listing(m, {
                  dir,
                  ...(peerLaunch(m) && group ? { group, ...(alone ? { alone: true } : {}) } : {}),
                }),
              )
        }
        picksOn={(m) => (m === LOCAL && g ? folderPicks(foldersOf(g, home.home_dir), w.dir) : [])}
        picksLabel={alone ? "Where agents work" : "Where its agents work"}
        onEnter={use}
        inputRef={input}
        label="Working directory"
      />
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
    ? "Apps open in a group. Pick one under Context Group."
    : !p
      ? "Make a group first"
      : s.commandsOn
        ? "Apps open on This Mac or a Lighthouse: pick one of those under Run on."
        : "";
  const markOf = (a: AppFound) =>
    a.mark ? (
      <img
        className="app-mark"
        src={`${lighthouse().origin}/apps/mark/${encodeURIComponent(a.name)}.svg`}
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
      label="Context Group"
      mark={<StrokeIcon d={now === ALONE ? ICONS.agent : ICONS.group} size={16} />}
      tip={
        now === ALONE
          ? "On its own: shares context with no group"
          : `Context Group: ${named(now ?? def)} · shares context with its agents`
      }
      bare
      head="Context Group:"
      items={items}
    >
      <span className="val">{named(now ?? def)}</span>
    </MenuChip>
  );
}
