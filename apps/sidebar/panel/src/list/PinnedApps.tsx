import type { ReactNode } from "react";
import { Html } from "../page/PageNode";
import type { ListHost } from "./host";
import { PageMenu } from "./Menus";
import { NameBox } from "./Parts";
import { drags } from "./RowViews";

export type DockHost = Pick<
  ListHost,
  | "snapshot"
  | "listButtons"
  | "dockApps"
  | "openDockApp"
  | "dockMenu"
  | "launcherMark"
  | "icon"
  | "closePops"
  | "saveIcon"
  | "closeIcon"
  | "setSaved"
  | "togglePick"
  | "cardHide"
  | "dragItems"
  | "dragEnd"
  | "startItemRename"
  | "renaming"
  | "nameRef"
  | "nameTyped"
  | "endRename"
  | "nameBlur"
>;

export function AppDock({ host, rail = false, children }: { host: DockHost; rail?: boolean; children?: ReactNode }) {
  const apps = host.snapshot ? [] : host.dockApps();
  if (!apps.length && !children) return null;
  return (
    <div className="app-dock" role="group" aria-label="App Dock">
      {apps.map(({ card, editing, ...entry }) => {
        const { app, instances, focused, status, primary, notified, background } = entry;
        const single = instances.length === 1 ? instances[0] : null;
        const label = status?.[1] ?? (background ? "Running in the background" : primary ? "Open" : null);
        const unread = notified && status?.[0] !== "notified";
        return (
          <div
            key={app.name}
            className="dock-entry"
            data-dock-app={app.name}
            data-card={card}
            data-instance={primary?.id}
            {...(single && !editing
              ? drags(host, (ev) => host.dragItems(ev, single.g, ["app:" + single.item.id]))
              : {})}
          >
            <PageMenu
              host={host}
              trigger={{
                className: "dock-app",
                "data-pop": "pin:" + app.name,
                title: [
                  app.label,
                  label,
                  unread ? "Unread notification" : null,
                  instances.length > 1 ? instances.length + " instances" : null,
                ]
                  .filter(Boolean)
                  .join(" · "),
                "aria-label": "Open " + app.label,
              }}
              buttonProps={{
                "aria-current": focused || undefined,
                "data-open": (!!primary && !background) || undefined,
                "data-background": background || undefined,
                "data-status": status?.[0],
                onKeyDown: (ev) => {
                  if (ev.key !== "F2" || !single) return;
                  ev.preventDefault();
                  host.startItemRename(single.g, "app:" + single.item.id);
                },
              }}
              activate={(ev) => host.openDockApp(entry, ev)}
              opening={() => {
                host.cardHide();
                host.closePops();
              }}
              menu={() => host.dockMenu(entry)}
            >
              <Html node={host.launcherMark(app)} />
              {status ? <span className={"dock-status " + status[0]} role="img" aria-label={status[1]} /> : null}
              {unread ? (
                <span className="dock-status notified dock-unread" role="img" aria-label="Unread notification" />
              ) : null}
            </PageMenu>
            {editing && rail === (host.listButtons().mode === "folded") ? (
              <div className="dock-rename">
                <NameBox host={host} />
              </div>
            ) : null}
          </div>
        );
      })}
      {children}
    </div>
  );
}
