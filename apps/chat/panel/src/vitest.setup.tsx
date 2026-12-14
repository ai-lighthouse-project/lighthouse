// Each test file's own React root for what the page's mounts draw (core/ui/mounts.tsx): in the page, the App renders
// them (app/App.tsx); a test draws a feature's part without the App, so this root renders them for it.
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { Mounts } from "./core/ui/mounts";
import { statusHold } from "./chat/hold";

// The lines under a working turn say each change at once in tests, as they did before they were kept a while once
// shown (hold.ts): hold.test.tsx puts the hold back to look at it.
statusHold.ms = 0;

const root = createRoot(document.createElement("div"));
flushSync(() => root.render(<Mounts />));
