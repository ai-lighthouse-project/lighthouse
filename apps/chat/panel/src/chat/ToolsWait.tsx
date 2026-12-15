// What Chat says of an actor's tools (the view's `waiting_for`, `native_only`: AgentAPI's AgentNow): that a message
// held for it waits for the tools its run was started with, and that a run started while the server was away has none
// of Lighthouse's.
import { useChat } from "./context";

/** The message waits for the run's tools, said once it has for a while (the runtime's words: "waiting for its tools:
 * ..."). Nothing while none waits. */
export function ToolsWaiting() {
  const { feed } = useChat();
  const what = feed.view?.waiting_for;
  if (!what) return null;
  return (
    <div className="fl-pending fl-tools-wait">
      <span className="lbl">
        Not sent yet: {what}. It is sent once they are ready, and returned as not sent if they do not come.
      </span>
    </div>
  );
}

/** The actor's run was started while the server was not reached: it has its harness's own tools alone, for the whole
 * run -- the server coming back does not give it Lighthouse's. Gone once it is started again with them. */
export function NativeOnly() {
  const { feed } = useChat();
  if (!feed.view?.native_only) return null;
  return (
    <div className="fl-pending fl-native-only">
      <span className="lbl">
        Started offline: this run has no Lighthouse tools, only the agent's own. Close and reopen it once the server is
        back to get them.
      </span>
    </div>
  );
}
