// The page's stores (zustand): its home -- the home it follows, each handed to it as a copy of its own by `HomeCopies`,
// paused, the follow (./home.ts) -- what it lays out (./layout.ts) and its theme (./theme.ts).
import { replyBlocksFrom } from "@lighthouse/ui/md";
import { useHome } from "./home";

export { HomeCopies, useHome } from "./home";
export { useLayout } from "./layout";

// The harnesses' reply blocks a message's Markdown draws as cards (@lighthouse/ui's md.ts): the home's harness_info.
replyBlocksFrom(() => useHome.getState().home?.harness_info || {});
