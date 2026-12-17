// WHAT EACH PART OF THE PANE DOES FOR THE OTHERS: Chat, Details and the Messages view's feed, the Transcript, the
// Terminal, and the frame around them (../../frame/: the one pane the panel draws) -- the calls one makes of another,
// typed here, each filled whole by the part it is named after (its provide.ts), as the panel starts and before any
// part starts (main.tsx). A part calls another's as `chat.chatView(p)`, reading it when it calls, never before. A test
// fills what it needs of a part itself (Object.assign).

/** `part` filled with `given`, whole: what its part does for the others. */
export function provide<T extends object>(part: T, given: T): void {
  Object.defineProperties(part, Object.getOwnPropertyDescriptors(given));
}

export { shell, type Shell } from "./shell";
export { chat, type Chat, type ChatViewDef, type ChatFeed, type AddedView, type AddedFeed } from "./chat";
export { terminal, type Terminal } from "./terminal";
export { details, type Details, type DetailsFeed } from "./details";
export { transcript, type Transcript, type Followed } from "./transcript";
export { lighthouse, type PanelLighthouse, type PageLighthouse } from "./lighthouse";
