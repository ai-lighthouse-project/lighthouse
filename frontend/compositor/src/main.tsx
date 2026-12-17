// The platform's page: its one React root, made once, in a box of its own with no box (index.html's #app: what it draws
// there is the page's own level's, core/ui/FrameHost.tsx's PAGE), the App drawn in it at once (app/App.tsx), which
// starts the page. The page's own parts -- the top bar, the list's column,
// the work area -- are there already, as the page's build drew them into index.html (app/Chrome.tsx, by
// vite.config.ts's chromeInHtml) and the browser's parser drew them: the App draws what changes into them (app/Live.tsx).
// App is imported first, but for old-keys.ts (no styles: the keys kept under the platform's old name moved before any
// module reads one): it brings the page's modules in the order their styles cascade (app/start.ts).
import "@lighthouse/ui/old-keys"; // first: the keys this browser kept under the old name moved, before any is read
import { App } from "./app/App";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";

const root = createRoot(document.getElementById("app")!);
flushSync(() => root.render(<App />));
