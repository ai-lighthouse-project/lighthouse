import { chatStyle } from "@lighthouse/ui/chat-style";
import { create } from "zustand";
import { useShown } from "./shown";

export const useChatStyle = create(() => ({ style: chatStyle("Chat view") }));

export function setChatStyle(value: unknown, lightBackground?: unknown, darkBackground?: unknown): boolean {
  const style = chatStyle(value, lightBackground, darkBackground);
  if (JSON.stringify(useChatStyle.getState().style) === JSON.stringify(style)) return false;
  useShown.getState().transcript(style.layout === "transcript");
  useChatStyle.setState({ style });
  return true;
}
