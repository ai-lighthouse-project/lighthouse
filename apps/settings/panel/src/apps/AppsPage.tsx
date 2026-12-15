// THE APP MANAGER, Settings' Apps (DESIGN.md, "Apps: the platform"; galaxia/platform/src/installer/catalog.ts): every
// app installed -- each on in every group, there being no turning one off in a group -- with what it gives agents and
// costs them, where it came from and its windows open; the apps that can be installed (Lighthouse's index: those a new
// home installs on its first run said installing, or failed with why and a Retry -- app_first_run.py); the folders that
// couldn't load. A row clicked shows its details beside the list; its ⋯ opens it, updates it (one from git) or
// uninstalls it (not one that comes with Lighthouse), each asked in a dialog first (Dialogs.tsx). Its state is the
// store's (store.ts).
import * as Menu from "@radix-ui/react-dropdown-menu";
import { useRef, type KeyboardEvent, type ReactNode } from "react";
import { GlyphIcon } from "@galaxia/ui/Icon";
import { Meta, Mark, Tokens } from "./Parts";
import { Choice, Setting } from "./Choice";
import { connected, kb, said, shipped, who, whoGets, windows } from "./said";
import {
  busy,
  chooseBackground,
  chooseLinks,
  chooseOpens,
  confirmUninstall,
  fromSource,
  openApp,
  retry,
  select,
  stageUpdate,
  useCatalog,
} from "./store";
import type { Broken, CatalogApp, LinksOpen } from "./types";
import { Adds } from "./Adds";

export function AppsPage() {
  const s = useCatalog();
  const sel = s.sel ? s.got?.installed.find((a) => a.name === s.sel) || null : null;
  return (
    <div className="ap-page">
      <div className="ap-main">
        <Head />
        <Body />
      </div>
      {sel ? <Details app={sel} /> : null}
    </div>
  );
}

function Head() {
  const q = useCatalog((s) => s.q),
    note = useCatalog((s) => s.note),
    error = useCatalog((s) => s.error);
  return (
    <>
      <div className="ap-head">
        <h1>Apps</h1>
        <input
          className="ap-search"
          type="search"
          placeholder="Search apps and their tools"
          aria-label="Search apps"
          value={q}
          onChange={(ev) => useCatalog.setState({ q: ev.target.value })}
        />
        <button type="button" className="ap-btn" onClick={() => fromSource()}>
          + Install from a folder or git URL…
        </button>
      </div>
      <p className="ap-lede">Installed apps are on in every folder. Agents get new tools when they next start.</p>
      {note ? (
        <div className="ap-note" role="status">
          {note}
        </div>
      ) : null}
      {error ? (
        <div className="ap-error" role="alert">
          {error}
        </div>
      ) : null}
    </>
  );
}

const matches = (q: string, a: { name: string; label?: string; description?: string; tools?: string[] }): boolean =>
  !q || [a.name, a.label, a.description, ...(a.tools || [])].join(" ").toLowerCase().includes(q.toLowerCase());

function Body() {
  const got = useCatalog((s) => s.got),
    q = useCatalog((s) => s.q),
    error = useCatalog((s) => s.error);
  if (!got) return error ? null : <p className="ap-quiet">Loading apps…</p>;
  const inst = got.installed.filter((a) => matches(q, a)),
    av = got.available.filter((a) => matches(q, a)),
    br = got.broken.filter((b) => matches(q, b));
  if (q && !inst.length && !av.length && !br.length) return <p className="ap-quiet">{`No app matches “${q}”.`}</p>;
  return (
    <>
      {inst.length || !q ? (
        <Section title="Installed" n={inst.length} none="No app is installed." hint="on in every folder">
          {inst.map((a) => (
            <InstalledRow key={a.name} app={a} />
          ))}
        </Section>
      ) : null}
      {av.length || !q ? (
        <Section title="Available to install" n={av.length} none="Nothing else to install yet.">
          {av.map((a) => (
            <AvailableRow key={a.name} app={a} />
          ))}
        </Section>
      ) : null}
      {br.length ? (
        <Section title="Couldn't load" n={br.length} none="">
          {br.map((b) => (
            <BrokenRow key={b.folder} broken={b} />
          ))}
        </Section>
      ) : null}
    </>
  );
}

function Section({
  title,
  n,
  none,
  hint,
  children,
}: {
  title: string;
  n: number;
  none: string;
  hint?: string;
  children: ReactNode[];
}) {
  return (
    <>
      <div className="ap-sec">
        <span>{title}</span>
        <span className="n">{String(n)}</span>
        {hint ? <span className="hint">{hint}</span> : null}
      </div>
      <div className="ap-rows">{children.length ? children : <div className="ap-none">{none}</div>}</div>
    </>
  );
}

function Badges({ app: a }: { app: CatalogApp }) {
  const update = useCatalog((s) => !!s.updates[a.name]),
    n = windows(a);
  return (
    <>
      <span className={`ap-badge ${a.origin === "home" && a.kind === "git" ? "git" : ""}`}>{said.where(a)}</span>
      {n ? <span className="ap-badge open">{`${n} open`}</span> : null}
      {update ? <span className="ap-badge upd">update</span> : null}
      {a.failed ? <span className="ap-badge bad">failed to start</span> : null}
    </>
  );
}

function InstalledRow({ app: a }: { app: CatalogApp }) {
  const picked = useCatalog((s) => s.sel === a.name),
    flash = useCatalog((s) => s.flash === a.name);
  const ref = useRef<HTMLDivElement>(null);
  const key = (ev: KeyboardEvent) => {
    if (ev.target === ref.current && (ev.key === "Enter" || ev.key === " ")) {
      ev.preventDefault();
      select(a.name);
    }
  };
  return (
    <div
      ref={ref}
      className={`ap-row${picked ? " sel" : ""}${flash ? " flash" : ""}`}
      tabIndex={0}
      data-app={a.name}
      onClick={() => select(a.name)}
      onKeyDown={key}
      onAnimationEnd={() => flash && useCatalog.setState({ flash: "" })} // (flashed once)
    >
      <Mark app={a} size={30} />
      <div className="ap-txt">
        <div className="ap-t1">
          <span className="ap-name">{a.label}</span>
          <Badges app={a} />
        </div>
        <div className="ap-desc">{a.description}</div>
        <Meta
          parts={[
            whoGets(a),
            said.count((a.tools || []).length, "tool"),
            <Tokens n={a.tokens || 0} tail="per agent" />,
            (a.schedules || []).length ? "runs on a schedule" : null,
          ]}
        />
      </div>
      <More app={a} />
    </div>
  );
}

// One of Lighthouse's index: to install (asked first, as any app from git); being installed in the background -- a new
// home's first run, or a Retry -- said so; or failed there, with why and a Retry
function AvailableRow({ app: a }: { app: CatalogApp }) {
  const working = busy(a),
    failed = a.state === "failed";
  const install = (): void => {
    if (!working) fromSource(a.source || "", true);
  };
  return (
    <div className={`ap-row${failed ? " broken" : ""}`} data-app={a.name} data-state={a.state || ""} onClick={install}>
      <Mark app={a} size={30} />
      <div className="ap-txt">
        <div className="ap-t1">
          <span className="ap-name">{a.label}</span>
          <span className="ap-badge">{said.where(a)}</span>
          {working ? (
            <span className="ap-badge upd">{a.state === "installing" ? "installing…" : "waiting"}</span>
          ) : null}
          {failed ? <span className="ap-badge bad">couldn&apos;t install</span> : null}
        </div>
        <div className={`ap-desc${failed ? " err" : ""}`}>{failed ? a.error : a.description}</div>
        <Meta
          parts={[
            a.default ? "comes with a new home" : "Lighthouse's index",
            a.tools ? said.count(a.tools.length, "tool") : null,
            a.tokens ? <Tokens n={a.tokens} tail="per agent" /> : null,
            a.needs || null,
          ]}
        />
      </div>
      {failed ? (
        <button
          type="button"
          className="ap-btn"
          data-retry={a.name}
          onClick={(ev) => {
            ev.stopPropagation();
            void retry(a);
          }}
        >
          Retry
        </button>
      ) : (
        <button
          type="button"
          className="ap-btn"
          data-install={a.name}
          disabled={working}
          onClick={(ev) => {
            ev.stopPropagation();
            install();
          }}
        >
          {working ? "Installing…" : "Install"}
        </button>
      )}
    </div>
  );
}

function BrokenRow({ broken: b }: { broken: Broken }) {
  const gone: CatalogApp = {
    name: b.name,
    label: b.name,
    description: "",
    origin: b.origin,
    data: { path: b.folder, bytes: 0, there: false },
  };
  return (
    <div className="ap-row broken">
      <span className="ap-mark bad" aria-hidden="true">
        !
      </span>
      <div className="ap-txt">
        <div className="ap-t1">
          <span className="ap-name">{b.name}</span>
        </div>
        <div className="ap-desc err">{b.error}</div>
        <Meta parts={[<span className="mono">{b.folder}</span>]} />
      </div>
      {b.origin === "home" ? (
        <button type="button" className="ap-btn ghost" onClick={() => confirmUninstall(gone, true)}>
          Uninstall…
        </button>
      ) : null}
    </div>
  );
}

// its ⋯: Open (the way chosen in its details: with an agent of its own, or on its own), Details, Update (one from git
// with a newer commit), Uninstall -- of one that comes with Lighthouse, Details alone; of one that connected (step 28),
// Open only where it has a panel (C4b), and Forget
function More({ app: a }: { app: CatalogApp }) {
  const update = useCatalog((s) => !!s.updates[a.name]);
  const items: [string, () => void][] = [
    ...(shipped(a) || (connected(a) && !a.panel) // (a connected app's UI is its own, but a panel it has: step 28, C4b)
      ? []
      : ([["Open", () => openApp(a, !!a.opens_with_agent)]] as [string, () => void][])),
    ["Details", () => select(a.name, true)],
    ...(update ? ([["Update…", () => void stageUpdate(a)]] as [string, () => void][]) : []),
    ...(shipped(a)
      ? []
      : ([[connected(a) ? "Forget…" : "Uninstall…", () => confirmUninstall(a)]] as [string, () => void][])),
  ];
  return (
    <Menu.Root modal={false}>
      <Menu.Trigger asChild>
        <button
          type="button"
          className="ap-more"
          aria-label={`More for ${a.label}`}
          onClick={(ev) => ev.stopPropagation()}
          onKeyDown={(ev) => ev.stopPropagation()}
        >
          ⋯
        </button>
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content className="ap-menu" align="end" sideOffset={4} onClick={(ev) => ev.stopPropagation()}>
          {items.map(([label, run]) => (
            <Menu.Item key={label} className="ap-it" onSelect={run}>
              {label}
            </Menu.Item>
          ))}
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}

// (step 29.4) where a link to something in it opens, clicked in a conversation or another app: its words, what it does
const LINKS: [LinksOpen, string, string][] = [
  ["window", "New window", "In a new window of the desktop app (in a browser: this tab)."],
  ["tab", "New tab", "In a screen tab: the one showing its agents, else a tab of its own."],
  ["here", "This tab", "Above what the tab shows."],
];

// ITS DETAILS, beside the list: how it opens, what agents get, what it may do, when it works on
// its own, its windows, its data
function Details({ app: a }: { app: CatalogApp }) {
  const allTools = useCatalog((s) => s.allTools),
    update = useCatalog((s) => !!s.updates[a.name]);
  const tools = allTools ? a.tools || [] : (a.tools || []).slice(0, 5),
    more = (a.tools || []).length - 5;
  const art = /^[aeiou]/i.test(a.label) ? "an" : "a";
  const openNow = Object.entries(a.open || {}).filter(([, n]) => n);
  return (
    <aside className="ap-side" aria-label={`${a.label}'s details`}>
      <div className="ap-dtop">
        <Mark app={a} size={38} />
        <div>
          <h2>{a.label}</h2>
          <div className="ap-sub">{said.from(a)}</div>
        </div>
        <button type="button" className="ap-close" aria-label="Close details" onClick={() => select(null)}>
          <GlyphIcon name="x" size={16} />
        </button>
      </div>
      <p>{said.sentence(a.description ?? "")}</p>
      {a.failed ? <p className="err">{`Backend failed to start: ${a.failed}`}</p> : null}
      {shipped(a) || (connected(a) && !a.panel) ? null : ( // (Lighthouse's own: the page's own controls; C4b, above)
        <div className="ap-acts">
          <button type="button" className="ap-btn primary" onClick={() => openApp(a, !!a.opens_with_agent)}>
            {a.instances === "one" ? `Open ${a.label}` : `Open ${art} ${a.label}`}
          </button>
        </div>
      )}
      {a.with_agent ? (
        <Choice
          label="Opens"
          group={`How ${a.label} opens`}
          value={!!a.opens_with_agent}
          options={[
            [true, "With its own agent"],
            [false, "On its own"],
          ]}
          pick={(agent) => void chooseOpens(a, agent)}
        />
      ) : null}
      {a.panel && a.links_open && !shipped(a) ? ( // (Lighthouse's own: Settings in its tab, the page's own slots)
        <Choice
          label="Links open"
          className=" ap-links"
          group={`Where a link to something in ${a.label} opens`}
          value={a.links_open}
          options={LINKS}
          pick={(v) => void chooseLinks(a, v)}
          note={LINKS.find(([v]) => v === a.links_open)?.[2]}
        />
      ) : null}
      {a.background ? (
        <Choice
          label="When closed"
          group={`What ${a.label} does when none of its windows is open`}
          value={a.background !== "off"}
          options={[
            [false, "Stops"],
            [true, "Keeps running"],
          ]}
          pick={(keep) => void chooseBackground(a, keep)}
          note={
            a.background === "off"
              ? "It runs only while a window of it is open."
              : a.background === "stopped"
                ? "Stopped from the Dock: it runs again once you open it."
                : "Closing its window leaves it running, with its notifications, in the Dock. Stop it from its Dock menu."
          }
        />
      ) : null}
      {(a.settings || []).length ? (
        <>
          <h3>Settings</h3>
          {(a.settings || []).map((x) => (
            <Setting key={x.name} app={a} setting={x} />
          ))}
        </>
      ) : null}
      <h3>What agents get</h3>
      <div className="ap-kv">
        <span>Who</span>
        <span>{who(a)}</span>
        <span>Tools</span>
        <span>
          {`${(a.tools || []).length}, `}
          <Tokens n={a.tokens || 0} tail="per agent" />
        </span>
      </div>
      <div className="ap-tools">
        {tools.map((t) => (
          <code key={t}>{t}</code>
        ))}
        {more > 0 ? (
          <button type="button" onClick={() => useCatalog.setState({ allTools: !allTools })}>
            {allTools ? "fewer" : `+${more}`}
          </button>
        ) : null}
      </div>
      <h3>What it can do</h3>
      <ul>
        {said.can(a).map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ul>
      <Adds app={a} />
      {(a.schedules || []).length ? (
        <>
          <h3>Schedule</h3>
          <ul>
            {(a.schedules || []).map((s) => (
              <li key={s}>{said.sentence(s)}</li>
            ))}
          </ul>
        </>
      ) : null}
      <h3>Open now</h3>
      {openNow.length ? (
        <div className="ap-kv">
          {openNow.flatMap(([g, n]) => [<span key={`${g}-g`}>{g}</span>, <span key={`${g}-n`}>{`${n} open`}</span>])}
        </div>
      ) : (
        <p className="ap-quiet">Nothing open.</p>
      )}
      <h3>Data</h3>
      <div className="mono">
        {a.data ? `${a.data.path}${a.data.there ? ` · ${kb(a.data.bytes)}` : " (none yet)"}` : "—"}
      </div>
      <div className="ap-foot">
        {update ? (
          <button type="button" className="ap-btn primary" onClick={() => void stageUpdate(a)}>
            Update…
          </button>
        ) : (
          <span className="ap-quiet">{said.upToDate(a)}</span>
        )}
        {shipped(a) ? null : (
          <button type="button" className="ap-btn" onClick={() => confirmUninstall(a)}>
            {connected(a) ? "Forget…" : "Uninstall…"}
          </button>
        )}
      </div>
    </aside>
  );
}
