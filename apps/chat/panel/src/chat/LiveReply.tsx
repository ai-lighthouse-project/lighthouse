import { Markdown } from "@lighthouse/ui/Markdown";
import { create } from "zustand";
import { FaceDot, faceOf } from "./Bubble";
import { useChat } from "./context";
import { msgKind, useShown } from "./shown";
import type { Turn } from "./types";

import { visiblePreview, type Preview } from "@lighthouse/turns/live";

const useLiveReplies = create(() => new Map<string, Preview>());

export function takeLiveReply(actor: string, preview: unknown): void {
  const old = useLiveReplies.getState();
  const next = new Map(old);
  const p = preview as Partial<Preview> | null | undefined;
  if (typeof p?.part === "string" && typeof p.text === "string")
    next.set(actor, {
      part: p.part,
      text: p.text,
      saved: typeof p.saved === "number" ? p.saved : undefined,
      message_type: typeof p.message_type === "string" ? p.message_type : undefined,
    });
  else if (!next.delete(actor)) return;
  useLiveReplies.setState(next, true);
}

export function LiveReply({ turn }: { turn?: Turn }) {
  const { feed } = useChat();
  const streamed = useLiveReplies((replies) => replies.get(feed.key));
  const messages = useShown((s) => s.on.messages);
  const hidden = useShown((s) => s.hiddenMsgs);
  const current = visiblePreview(streamed, feed.view?.version?.[0], turn?.replies);
  if (!feed.view || !messages || !current || hidden.has(msgKind(current))) return null;
  return (
    <div className="fl-reply main fl-live-reply">
      <div className="fl-live-face" aria-hidden="true">
        <FaceDot src={faceOf(feed.info)} />
      </div>
      <Markdown text={current.text} />
    </div>
  );
}
