import { useState } from "react";
import { lighthouse } from "../../core/features";
import type { CardProps } from "./Cards";

type Notice = { call: string } | { source: "stop" | "failure"; at: number };

/** A dismissal hides only the selected notice. The actor stream supplies the resulting status. */
export function useDismissNotice({ info, group, snapshot, host }: CardProps, notice: Notice | null, disabled = false) {
  const key = notice && JSON.stringify(notice);
  const [pendingKey, setPending] = useState<string | null>(null);
  const [failure, setFailure] = useState<{ key: string; text: string } | null>(null);
  const pending = key !== null && pendingKey === key;
  const available = !!(key && group && !snapshot);
  const run = async () => {
    if (!notice || !key || !group || pending || disabled) return;
    setPending(key);
    setFailure(null);
    try {
      await lighthouse.system.agents.dismissNotice(info.channel, notice, { group });
      await host.answered(info.channel);
    } catch (err) {
      setFailure({ key, text: err instanceof Error ? err.message : String(err) });
    } finally {
      setPending((current) => (current === key ? null : current));
    }
  };
  return {
    available,
    pending,
    button: available ? (
      <button type="button" disabled={disabled || pending} onClick={run}>
        {pending ? "Dismissing…" : "Dismiss"}
      </button>
    ) : null,
    error:
      failure && failure.key === key ? (
        <span className="say err" role="alert">
          Couldn’t dismiss. {failure.text}
        </span>
      ) : null,
  };
}
