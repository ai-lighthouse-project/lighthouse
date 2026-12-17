// What wants the reader, in words and with a face, as the list names and draws each (its tasks.ts, groups.ts, faces.ts):
// a group by the reader's name for it, an actor by its name or what it was last asked, an app instance by the user's
// name for it or its kind and what it shows -- read from the home and the apps found, and the faces from the platform's
// own origin (`origin`: an avatar, an app's mark) or the home's harnesses (a harness's mark).
import { askedFrom } from "@lighthouse/ui/asked";
import { askedOf } from "@lighthouse/ui/envelope";
import { firstLine } from "@lighthouse/ui/format";
import { avatarUrl, frameOf } from "@lighthouse/ui/stage/model";
import type { Want } from "./want";
import type { Actor, AppFound, Ask, Group, Home, Instance } from "./types";

/** A face: an actor's avatar, a harness's mark (its SVG, as harness_kit has it; none: a "?"), an app's mark, or the
 * apps' own icon. */
export type Face =
  | { kind: "avatar"; src: string }
  | { kind: "harness"; svg: string | null; label: string }
  | { kind: "mark"; src: string; title: string }
  | { kind: "app"; title: string };

export class Words {
  constructor(
    private home: Home,
    private apps: readonly AppFound[],
    private origin: string,
  ) {}

  /** The reader's name for a group, shown in place of its own; an actor on its own's. */
  titleOf(g: Group): string {
    return g.alone ? "On its own" : g.title || g.name;
  }

  /** An actor by its name, else what it was last asked (an app's words in a message it wrote: their own; another
   * actor's message, from it) -- by the record where it says who sent it (step 30), else as the words say. */
  actorTitle(a: Actor): string {
    const asked = askedOf(askedFrom(this.apps, a.last_user_message, a.last_user_by) ?? null, a.last_user_by);
    return (a.name && a.name.text) || (asked ? firstLine(asked, 120) : "No message yet");
  }

  private instance(id: string): Instance | null {
    return (this.home.instances || {})[id] || null;
  }
  private app(name: string | null | undefined): AppFound | null {
    return (name && this.apps.find((x) => x.name === name)) || null;
  }

  /** An app instance as said (the list's appTitle): the user's name for it, else its kind and what it shows. */
  private appTitle(i: Instance, label: string): string {
    const says = i.title && i.title !== i.gatherer ? i.title : "";
    return i.name || (says ? `${label} · ${says}` : label);
  }

  /** The app instance a notification is of, as said where it is: by its kind, or as the list names it where it has a
   * name or shows something of its own. */
  private appLabel(w: Want): string {
    const i = this.instance(w.id as string),
      app = this.app((i && i.app) || w.app),
      kind = (app && app.label) || w.app || "An app";
    return i && (i.name || (i.title && i.title !== kind)) ? this.appTitle(i, kind) : kind;
  }

  /** What it says: [title, line, where it is]. */
  said(w: Want): [string, string, string] {
    if (w.n) return [w.n.title || "", w.n.text || "", `${this.appLabel(w)} · ${this.titleOf(w.g)}`];
    const a = w.a as Actor;
    const who = this.actorTitle(a),
      ask: Partial<Ask> = a.asking || {};
    if (w.why === "error")
      return [
        `Stopped on an error: ${who}`,
        (a.stopped && a.stopped.text) || (a.failing && a.failing.error) || "",
        this.titleOf(w.g),
      ];
    const q = Array.isArray(ask.questions) ? ask.questions[0] : null;
    return [
      `Waiting for you: ${who}`,
      ask.kind === "plan" ? "A plan to approve" : (q && (q.question || q.header)) || "A question for you",
      this.titleOf(w.g),
    ];
  }

  /** Its face: an actor's avatar (its harness's mark with none), an app's mark (the apps' icon with none). */
  face(w: Want): Face {
    if (w.a) {
      if (w.a.avatar) return { kind: "avatar", src: avatarUrl(w.a.avatar, frameOf(w.a), this.origin) };
      const h = w.a.harness || this.home.harness_default || "",
        info = (this.home.harness_info || {})[h];
      return { kind: "harness", svg: (info && info.mark) || null, label: (info && info.label) || h };
    }
    const i = this.instance(w.id as string),
      app = this.app((i && i.app) || w.app),
      title = this.appLabel(w);
    return app && app.mark
      ? { kind: "mark", src: `${this.origin}/apps/mark/${encodeURIComponent(app.name)}.svg`, title }
      : { kind: "app", title };
  }
}
