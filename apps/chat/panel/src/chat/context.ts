// What every part of the turn list draws from: the feed of this draw and the old page's host (types.ts), and the folds
// (store.ts) as the frame read them (ChatMain.tsx).
import { createContext, useContext } from "react";
import type { Folds } from "./store";
import { inkOf } from "@lighthouse/ui/stage/model";
import type { Actor, ChatFeed, TurnsHost } from "./types";

export interface Chat {
  feed: ChatFeed;
  host: TurnsHost;
  folds: Folds;
}

export const ChatContext = createContext<Chat | null>(null);

export function useChat(): Chat {
  const chat = useContext(ChatContext);
  if (!chat) throw new Error("the turn list draws inside its ChatContext (mount.tsx)");
  return chat;
}

/** The actor's words in its hue (@lighthouse/ui's stage's inkOf), as React takes a style. */
export const inkStyle = (a: Actor): { color: string } | undefined => {
  const ink = inkOf(a);
  return ink ? { color: ink } : undefined;
};
