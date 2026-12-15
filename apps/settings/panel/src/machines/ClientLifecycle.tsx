import { useState } from "react";
import { useClientGroups } from "./ClientGroups";
import { Asking, field } from "./GalaxiaActions";
import type { InstanceRow } from "./galaxias";
import { homeMachine, nameOf, reachable } from "./model";
import type { StartAsk } from "./store";
import { LOCAL, type Machine, type RegisteredClient } from "./types";

const direct = (m: Machine) => !m.local && m.listed && !m.dialed && reachable(m);

export function AddClientGroups({ client, all }: { client: RegisteredClient & { groups: string[] }; all: Machine[] }) {
  const [open, setOpen] = useState(false);
  const sharing = useClientGroups(true, client.groups);
  if (!sharing.available) return null;
  if (!open)
    return (
      <button type="button" className="mc-btn" onClick={() => setOpen(true)}>
        Add groups…
      </button>
    );
  return (
    <Asking
      label="Add groups"
      confirm="Add groups"
      all={all}
      close={() => setOpen(false)}
      ready={sharing.ready}
      ask={() => ({
        what: "client-add-groups",
        machine: client.machine,
        path: client.id,
        client: {
          groups: sharing.selected ?? [],
        },
      })}
      fields={sharing.field}
    />
  );
}

export function DirectClientUpgrade({ machine, data, all }: { machine: string; data: string; all: Machine[] }) {
  const [open, setOpen] = useState(false);
  const [folder, setFolder] = useState("~/.galaxia-clients/" + machine + "-full");
  const sharing = useClientGroups(true);
  const available = all.some((m) => m.name === machine && direct(m));
  if (!available) return null;
  const label = "Upgrade to full client…";
  if (!open)
    return (
      <button type="button" className="mc-btn" onClick={() => setOpen(true)}>
        {label}
      </button>
    );
  return (
    <Asking
      label={label}
      confirm="Upgrade"
      ready={sharing.ready}
      all={all}
      close={() => setOpen(false)}
      ask={() => ({
        what: sharing.selected ? "client-copy-direct" : "client-direct",
        machine,
        path: data,
        folder: folder.trim(),
        ...(sharing.selected ? { client: { groups: sharing.selected } } : {}),
      })}
      fields={
        <div className="mc-client-setup">
          <h4>Upgrade to full client</h4>
          <div className="mc-client-target">
            <span>Data server on {machine}</span>
            <div>
              <code>{data}</code>
            </div>
          </div>
          <div className="mc-client-fields">{field("folder", "Client folder", folder, setFolder, 0)}</div>
          {sharing.field}
          <p className="mc-quiet">Existing work can finish on the old connection.</p>
        </div>
      }
    />
  );
}

/** A full client of `server`. Where `server` is this Lighthouse and its data server runs on another machine (`data`), a
 * client on that machine starts there and joins the data server directly (client-direct): no alias, no route back. */
export function FullClientForm({
  server,
  all,
  replace,
  data,
}: {
  server: InstanceRow;
  all: Machine[];
  replace?: string;
  data?: { machine?: string | null; path: string };
}) {
  const choices = all.filter((m) => direct(m) && m.name !== server.machine && (!replace || m.name === replace));
  const [open, setOpen] = useState(false);
  const [machine, setMachine] = useState("");
  const [alias, setAlias] = useState(server.here ? "" : server.machine);
  const [name, setName] = useState(replace ? replace + "-full" : "");
  const [reach, setReach] = useState("");
  const [folder, setFolder] = useState("");
  const picked = choices.find((m) => m.name === machine) ?? choices[0];
  const directData = !replace && data && data.machine === picked?.name && !picked?.client ? data : undefined;
  const sharing = useClientGroups(!!directData || !!server.canCopyGroups);
  const label = replace ? "Upgrade to full client…" : "Add a full client…";
  if (!picked || !server.path || !server.id) return null;
  if (!open)
    return (
      <button type="button" className="mc-btn" onClick={() => setOpen(true)}>
        {label}
      </button>
    );
  const machineField = !replace ? (
    <label className="mc-field">
      <span>Client machine</span>
      <select value={picked.name} onChange={(e) => setMachine(e.currentTarget.value)}>
        {choices.map((m) => (
          <option key={m.name} value={m.name}>
            {nameOf(m)}
          </option>
        ))}
      </select>
    </label>
  ) : null;
  if (directData) {
    const directFolder = folder || "~/.galaxia-clients/" + picked.name + "-full";
    return (
      <Asking
        label={label}
        confirm="Connect client"
        ready={sharing.ready}
        all={all}
        close={() => setOpen(false)}
        ask={() => ({
          what: sharing.selected ? "client-copy-direct" : "client-direct",
          machine: picked.name,
          path: directData.path,
          folder: directFolder.trim(),
          ...(sharing.selected ? { client: { groups: sharing.selected } } : {}),
        })}
        fields={
          <div className="mc-client-setup">
            <h4>Add a full client</h4>
            <div className="mc-client-target">
              <span>Data server on {picked.name}</span>
              <div>
                <code>{directData.path}</code>
              </div>
            </div>
            <div className="mc-client-fields">
              {machineField}
              {field("folder", "Client folder", directFolder, setFolder, 0)}
            </div>
            {sharing.field}
            {picked.used !== false ? (
              <p className="mc-quiet">
                Replaces {picked.name}’s backend-only connection. Existing work can finish on it.
              </p>
            ) : null}
          </div>
        }
      />
    );
  }
  const clientName = name || picked.name + "-full";
  const folderName = sharing.selected ? clientName : alias;
  const clientFolder = folder || (folderName ? "~/.galaxia-clients/" + folderName : "");
  const endpoint = server.here ? homeMachine(all) : server.machine;
  return (
    <Asking
      label={label}
      confirm={replace ? "Upgrade" : "Connect client"}
      ready={sharing.ready}
      all={all}
      close={() => setOpen(false)}
      ask={() => ({
        what: sharing.selected ? "client-copy" : "client-connect",
        machine: picked.name,
        path: server.path ?? "",
        folder: clientFolder.trim(),
        client: sharing.selected
          ? { id: server.id ?? "", name: clientName.trim(), groups: sharing.selected, replace: !!replace }
          : {
              id: server.id ?? "",
              server: alias.trim(),
              name: clientName.trim(),
              reach: reach.trim(),
              replace: !!replace,
            },
      })}
      fields={
        <>
          <div className="mc-client-setup">
            <h4>{replace ? "Upgrade to full client" : "Add a full client"}</h4>
            <div className="mc-client-target">
              <span>Connection target</span>
              <div>
                {endpoint} <code>{server.path}</code>
              </div>
            </div>
            <div className="mc-client-fields">{machineField}</div>
            {sharing.field}
            {!sharing.selected ? (
              <div className="mc-client-fields">
                {field("server", "Server alias on the client", alias, setAlias, 0)}
                <label className={replace ? "mc-field" : "mc-field mc-reach"}>
                  <span>Command to reach the server from the client</span>
                  <input
                    name="reach"
                    value={reach}
                    onChange={(e) => setReach(e.currentTarget.value)}
                    placeholder="ssh server python3"
                    spellCheck={false}
                    autoComplete="off"
                  />
                </label>
              </div>
            ) : null}
            <details className="mc-details">
              <summary>Client name and folder</summary>
              <div className="mc-client-fields">
                {field("name", "Client name on the server", clientName, setName, 0)}
                {field("folder", "Client folder", clientFolder, setFolder, 0)}
              </div>
            </details>
            {replace ? <p className="mc-quiet">Existing work can finish on the old connection.</p> : null}
          </div>
        </>
      }
    />
  );
}

type ClientAction = Extract<StartAsk["what"], "client-upgrade" | "client-disconnect" | "client-unlist">;

const actionWords: Record<ClientAction, { label: string; impact: string }> = {
  "client-upgrade": { label: "Enable window", impact: "Reconnects this client with a window onto its Lighthouse." },
  "client-disconnect": {
    label: "Disconnect",
    impact:
      "Ends this client’s server workloads and keeps its files. The result reports whether its server registration was cleared.",
  },
  "client-unlist": {
    label: "Remove registration",
    impact: "Removes the server’s connection. The client process and its files stay on its machine.",
  },
};

export function ClientLifecycle({ r, all }: { r: InstanceRow; all: Machine[] }) {
  const [action, setAction] = useState<ClientAction | null>(null);
  const managed = r.what === "client" && (r.here || all.some((m) => m.name === r.machine && direct(m)));
  if (!r.path || (!r.registration && !(managed && r.clientAlias))) return null;
  const actions: ClientAction[] = r.registration ? ["client-unlist"] : [];
  if (managed && r.clientAlias) {
    if (r.noWindow && r.running) actions.push("client-upgrade");
    if (r.running) actions.push("client-disconnect");
  }
  if (action && actions.includes(action)) {
    const { label, impact } = actionWords[action];
    return (
      <Asking
        label={label}
        confirm={label}
        all={all}
        close={() => setAction(null)}
        ask={() => ({
          what: action,
          machine: r.here ? LOCAL : r.machine,
          path: action === "client-unlist" ? r.registration : (r.path ?? undefined),
          folder: r.clientAlias,
        })}
        fields={<span>{impact}</span>}
      />
    );
  }
  return (
    <>
      {actions.map((a) => (
        <button key={a} type="button" className="mc-btn" onClick={() => setAction(a)}>
          {actionWords[a].label}…
        </button>
      ))}
    </>
  );
}
