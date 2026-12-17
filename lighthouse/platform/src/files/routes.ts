// files/' routes (application_layer/server/api/apps.py's /api/apps/guard, api/files.py's /api/files/changes):
//
//   POST /api/apps/guard?gatherer=G&channel=C {path}    an agent of G (C) about to change `path` with its harness's own
//                                                       edit tools, asked by its guard (the agent layer's
//                                                       edit_guard.py) -> {deny: why} when an app it is attached to
//                                                       refuses it (an app asking `edit_guard`), else {}; asked with
//                                                       C's run token (step 32.2b), else 403 {error} where its run
//                                                       has one
//   GET  /api/files/changes?gatherer&channel&path&since[&cwd]   Chat's backend's changes of the actor's to the file
//                                                       since S (seconds): its answer; 502 {error} where it could not
//                                                       make one
//
// A query's name it needs and does not have, or a number that is none, is no route of its own (app.py's `_not_valid`:
// 404 "not found", as http.server's handler found none) -- once a POST's body is read (a JSON object, else 400).
import type { DocsNeeds } from "../interfaces/files.ts";
import type { Req, Routes } from "../interfaces/http.ts";
import { answer, jsonBody, notFound } from "../shared/http_answers.ts";
import { changesOf } from "./calls.ts";

const PART = "files";

/** Digits, with one point at most (common.py's Decimal). */
const decimal = (v: string): boolean => /^[0-9]*\.?[0-9]*$/.test(v) && /[0-9]/.test(v);

export function addRoutes(routes: Routes, needs: DocsNeeds): void {
  routes.add(
    "POST",
    "/api/apps/guard",
    async (req: Req) => {
      const q = req.query;
      const lack = ["gatherer", "channel"].filter((k) => q[k] === undefined);
      const body = jsonBody(req.body); // (a body not a JSON object: 400, as Body reads it)
      if (lack.length) return notFound();
      await needs.runs.check(q.channel, req); // (C's run's token: an HttpError, answered as it says, else)
      let why: string | null = null;
      if (typeof body.path === "string" && body.path) {
        try {
          why = await needs.guard(q.gatherer, q.channel, body.path);
        } catch {
          why = null;
        }
      }
      return answer(why ? { deny: why } : {});
    },
    PART,
  );
  routes.add(
    "GET",
    "/api/files/changes",
    async (req: Req) => {
      const q = req.query;
      if (["gatherer", "channel", "path", "since"].some((k) => q[k] === undefined) || !decimal(q.since))
        return notFound();
      const got = await changesOf(needs, q.gatherer, q.channel, q.path, Number(q.since), q.cwd ?? "");
      const only = !!got && typeof got === "object" && Object.keys(got).length === 1 && "error" in got;
      return answer(got, only ? 502 : 200);
    },
    PART,
  );
}
