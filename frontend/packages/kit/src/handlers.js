// The panel's handlers (lighthouse.js): what Lighthouse asks of the panel -- a tool its manifest says the panel answers, an
// intent, a link opened, a notice clicked -- each registered by the definition's name (@lighthouse/protocol's HANDLERS),
// for what it is for (a tool's name, an intent's kind); a call that comes before one is registered for it held, and
// given once one is.
import { failure, HANDLERS, handlerArgs, handlerKey, raiseApart, toolResult } from "@lighthouse/protocol";

const registered = new Map(); // a handler's name -> Map(key -> [{fn, raw}]); key "" for a handler of no key
const held = new Map(); // a handler's name -> its calls with none registered for them yet: [{args, done}]
export function register(name, key, fn, raw) {
  if (typeof fn !== "function") throw new TypeError(`${HANDLERS[name].as}: a function, please`);
  if (!registered.has(name)) registered.set(name, new Map());
  const byKey = registered.get(name);
  const k = key || "";
  if (HANDLERS[name].answers)
    byKey.set(k, [{ fn, raw }]); // one answers: the last registered
  else byKey.set(k, [...(byKey.get(k) || []), { fn, raw }]);
  const waited = held.get(name) || [];
  held.set(
    name,
    waited.filter((h) => handlerKey(HANDLERS[name], h.args) !== k),
  );
  for (const h of waited) if (handlerKey(HANDLERS[name], h.args) === k) handle(name, h.args).then(h.done, h.done);
}
/** A handler's call: its answer (a tool's result), or null once each handler registered for it was given it. */
export async function handle(name, args) {
  const def = HANDLERS[name];
  if (!def) throw failure("not_found", `${name}: no handler of a panel's`);
  const fns = (registered.get(name) || new Map()).get(handlerKey(def, args)) || [];
  if (!def.answers) {
    // told, not asked: each registered one, or held
    if (!fns.length)
      return new Promise((done) => {
        if (!held.has(name)) held.set(name, []);
        held.get(name).push({ args, done: () => done(null) });
      });
    for (const { fn, raw } of fns) {
      try {
        await (raw ? fn(args) : fn(...handlerArgs(def, args)));
      } catch (e) {
        raiseApart(e);
      }
    }
    return null;
  }
  try {
    if (!fns.length) throw new Error(`${handlerKey(def, args)}: this panel answers no such ${def.key || name}`);
    const { fn, raw } = fns[0];
    const got = await (raw ? fn(args) : fn(...handlerArgs(def, args)));
    return name === "panel_tool" ? toolResult(got) : got;
  } catch (e) {
    if (name !== "panel_tool") throw e;
    return { content: [{ type: "text", text: String((e && e.message) || e) }], isError: true };
  }
}
