# The ag desktop app: design

Status: design agreed (2026-11-04). Steps 1 to 4 built: the app shows the home's platform; its Browsers' tabs are
native pages ag drives over the app's link; what the platform draws over the screen elsewhere, Pick and Area, and the
user's own input there work on them; and so do find, downloads, sites' permission asks and page dialogs. Step 5
(signing and shipping) is next.
A throwaway prototype (an Electron shell around a test platform, kept outside the repo) tried each risky part on
2026-11-04; what it showed is below.

**Since the Browser became an app (2026-11-07, DESIGN.md, "Apps: the platform"):** the Browser's code is
the Browser app's -- since 2026-11-25 a repository of its own, github.com/ai-lighthouse-project/lighthouse-browser (its package
`lighthouse_browser/`: `core.py` was `ag_dashboard/browser.py`, `video.py` was `browser_video.py`) -- its view a panel in
an iframe on its own origin above its actor. The app's end-to-end tests that drive it (browser, links and tasks specs)
take it from a clone, `LIGHTHOUSE_BROWSER_APP` (e2e/apps.ts), and are skipped without one (spelling's, Notes: `LIGHTHOUSE_NOTES_APP`). What below names those files means
them there. Three things work differently, and generally -- for any app that asks the `native_view` capability, not the
Browser alone:
- **Where a page goes:** the page no longer marks its panes for the preload to scan. The app's panel reports where its
  screen is (the panel kit's `lighthouse.ui.nativePlace`), the page offsets that by the panel's frame, checks the
  platform's own overlays over it, and hands the list to the preload (`agApp.place`); a still picture goes back through
  the page to the panel (`lighthouse.ui.nativeStills`), which says once it is drawn (`lighthouse.ui.nativeDrawn`; the
  preload's `agApp.onStill`, `agApp.stillDrawn`). Since the Browser runs in a process of its own (lighthouse_app), the
  platform relays the link to that process as its `native` stream.
- **The link** (`/api/desktop`) is the app host's (application_layer/server/api/apps.py, `desktop.py`'s token): it hands it to each
  such app, every message tagged with its app ("app"). The desktop app keeps each app's pages apart -- made, seen,
  driven and placed for that app alone -- each app in a profile of its own; the Browser's is `persist:browsers`, as
  before, so its logins stay. A message naming no app is the Browser's.
- **Hiding a page:** closing its panel, not switching the actor's view; clicking its actor opens the panel again.

The app is the platform in a window of its own, with one difference: a Browser's page is a real, native Chromium
page inside the Browser pane, not a streamed picture of a hidden Chrome tab.

**Otherwise the app works exactly as the platform does now** (decided 2026-11-04). It shows the same page, from the
same server, with the same views, panels, settings and keys. Nothing else gets an app-only version, and `lighthouse`
stays as it is. Everything below is about the Browser, or about running the platform in a window.

## Why

- **The Browser is a picture today.** ag's own Chrome runs headless and the platform streams its tab as video (or
  JPEG frames). A click shows 20–40 ms later; scrolling costs CPU; text can go soft while frames catch up.
- **A lot of code exists only because the page is a picture.** `browser.py` and `browser_video.py` (about 4,900
  lines) include the capture extension and its windows, UI_JS (pointer shape, tooltips, drop-down lists, date and color
  pickers, the right-click menu, Cmd+F), the clipboard bridge and the key-beep fix. A native page does all of these
  itself.
- **A web page can't hold one.** The platform is a page in your browser, and a page can only show another site in an
  iframe: most sites refuse that (Google Docs, Figma, GitHub), logins break in it, and the platform's scripts can't
  reach into it for the agent. Only a native app can put a real page inside its window.

## What the prototype showed

| Tried | Result |
|---|---|
| A native page (Electron `WebContentsView`) kept over the Browser pane | Works: placed from the pane's position, moved with it (tab strip, resize), hidden when another view shows |
| ag's Browser code driving it, unchanged | Works: snapshot, type, select, click; new tabs; through a relay that played the browser's part |
| A sign-in popup ("Continue with Google" on Figma) | Broke at first: the prototype opened popups as new tabs, which cut `window.opener`, so the result never reached the page that asked. Fixed by opening them as real popups (shown in the pane as tabs); checked with a test popup that reports back and closes itself |
| Google sign-in with a debugging port open (Electron `--remote-debugging-port`; CEF too) | Refused: "This browser or app may not be secure" |
| Google sign-in with the browser's name faked (Chrome, then Google Chrome, hints included) | Refused |
| Google sign-in with **no debugging port**, the app's **honest name** (`… Electron/45.0.0`) and ag's connection attached the whole time | **Passed** (reached Google's 2-step prompt). The user's own `~/workspace/mini-browser` (plain Electron, no port) passes too |
| Platform HTML over the native page | Hidden: a native view is drawn above the page's HTML |

So Google refuses a browser it can see is remote-controlled through an open port, or one claiming to be what it isn't,
not Electron as such, and not ag's agent being connected.

## Rules the app keeps

1. **No debugging port, ever.** No `--remote-debugging-port`, no `--inspect`. ag reaches each page through Electron's
   in-app connection to it (`webContents.debugger`), as it reaches its own Chrome through a private pipe today.
2. **No faked name.** The app tells sites what it is.
3. **Popups open as real popups,** `window.opener` kept, and are shown in the pane as tabs of the Browser's. Each
   outlives its opener, as a tab does in Chrome (`outlivesOpener`): Electron's default closed it with its opener's
   page, so a doc Drive opened went when Drive's tab was closed or unloaded.
4. **A web page asked for away from the platform's page opens in Lighthouse's Browser** (29.6: main.ts's `away`), never
   the system's browser: a popup or a navigation to another origin's http(s) page is handed to the page
   (ag:open-url, the preload's `onOpenUrl`), which opens it as a click on it would be; only one no app of its takes
   comes back (ag:outside) for `shell.openExternal` -- Google's OAuth consent too (an app's sign-in to Google, finished
   by its backend's listener on 127.0.0.1, in the user's Google session) -- and mailto: and other schemes go there at
   once.

## How it fits together

```
the ag app (Electron)                                     the platform server (Python, as today)
┌──────────────────────────────────────────┐              ┌─────────────────────────────────┐
│ window                                   │              │                                 │
│  ├─ the platform page (as served) ◀─────┼── HTTP, WS ──┤ api/  (unchanged for the page)  │
│  └─ Browser tabs: native views,          │              │                                 │
│     each kept over its pane              │              │ browser.py: Browsers, the tools │
│ main process                             │              │   └─ AppCdp (new): the app link │
│  ├─ places views where the page says     │              │                                 │
│  └─ the app link: the views' CDP ────────┼── one WS ───▶│                                 │
└──────────────────────────────────────────┘              └─────────────────────────────────┘
                                                                   ▲ the agent's tools (MCP), as today
```

### The app

- Electron, a pinned version, in `frontend/desktop/` (TypeScript: the main process and a preload), built with the repo's pnpm.
- **Starting:** it finds the home's running platform the way `lighthouse --open` does (`_serves_this_home`: its
  `/api/home`), and if none is running, starts `lighthouse start --no-open` detached, so actors outlive the app as they outlive a
  browser tab today. It needs Lighthouse installed (`lighthouse` on the PATH); bundling Python comes later, if at all. So
  relaunching the app never restarts the platform: `lighthouse restart` does
  (lighthouse/cli/restart.py), and the app's link reconnects by itself. Its own note, "Starting the
  platform…", shows meanwhile, and the platform's page loads only once the note's load is over (`src/shown.ts`, since
  2026-11-28): Electron settles a load by the window's next one finishing or failing, whichever load it is, so the page
  of a platform found at once, loaded over the note still loading, took the note's cut-off load (ERR_ABORTED, -3) for
  its own failing and showed "(-3) loading 'data:…'" and "Try again" in its place, in about half of such starts. A load
  cut off by a newer one is never an error.
- **The window** loads the page the server serves, not a copy of it, so a platform update needs no app update.
- **In the app, a Browser is always a native page** (decided 2026-11-04). There is no setting for it, and the app
  never shows a streamed Browser.
- **Browsers pause when the app quits** (decided 2026-11-04). A page runs inside the app, so quitting closes it;
  nothing moves to another browser. Each tab's address is kept (in `dashboard.db`, as today), so the tabs reopen at
  those pages when the app starts again, as ag's own Chrome's do today after it stops. Logins are in the app's
  profile, so they last; what a page held only in memory (a half-filled form, where it was scrolled, a sign-in kept
  only until the browser closes) does not. Closing the window is not quitting: like other Mac apps, it stays open in
  the Dock until Cmd+Q. Closed in full screen, the window leaves full screen before it is hidden and goes back to it
  when the Dock icon shows it again (`src/away.ts`, since 2026-12-13): hidden while in full screen, macOS kept its
  Space, black and empty, as one more "Lighthouse" in Mission Control that no click opened.

### Its windows

Every window of the app is opened in one place, `src/main.ts`'s `openWindow`, by what it shows:
- **this home's Lighthouse** (`home`): the main window, its place kept between runs; closed on a Mac, hidden;
- **another machine's Lighthouse** (`server`, DESIGN.md's Step 27.2): a window per server, each its own Pages and Link;
- **a window of either's page's own** (`window`, DESIGN.md's Steps 29 and 29.3): something the page took out of its
  window (dragged out, or "Open in new window": the preload's `agApp.openWindow`) -- an actor's pane, an app's panel, a
  screen tab -- in a window that is a whole Lighthouse again, its list, top bar and tabs, starting with that as its one
  tab: the platform's page at the address its spec makes (`src/windows.ts`), sharing the Pages and Link of the
  platform's main window. A Browser's native page is drawn in whichever window shows its panel (`Pages.addWindow`,
  `dropWindow`). Closing it closes its tabs (its last tab closed, it closes); its pages go back to the main window, kept
  open. Quitting, or closing the main window elsewhere than on a Mac, closes them first; started again, only the main
  window comes back.

The windows of a platform together (Step 29.3): each page tells what it holds (`agApp.tellHolds`) and is told what the
others hold (`ag:elsewhere`); a click on something another holds goes there (`agApp.goTo`: that window in front, told
`ag:go` -- since 29.4 with what its app's panel there is handed, a link clicked, passed along as it came); each is told
which is in front (`ag:front`: only that one pops up what wants the reader); a tab dropped on
another window's bar is closed where it came from (`agApp.tabIn` -> `ag:tab-taken`).

While a pane, a row or a tab is dragged (the preload's `agApp.dragOut`, DESIGN.md's Step 29.2), a snapshot of it --
a frameless window that takes neither keys nor the mouse (`src/drag-out.ts`), made the first time the pointer is out of
the window -- follows the system's pointer, looked at every 16 ms (`src/drags.ts`), and the window it would open loads
out of sight, kept from the Browsers' pages till shown; let go out there, that window is shown with what was dragged
where the snapshot is, its list and bars around it (as much as the window it came from has: the drag's `around`). Over
another window's tabs' bar, which would take a tab, the snapshot is out of sight (`agApp.tabOver`).
The end-to-end tests play the pointer (`app.agPointer`: `e2e/page.ts` sets it over the window). Every way the drag ends
(`agApp.dragOutEnd`, the window it came from closed, hidden or no longer in front) stops the following and closes the
snapshot and any window loaded for nothing.

A window onto another machine's Lighthouse is made out of sight and shown in front once its page says it is drawn (the
preload's `agApp.windowDrawn`: what it starts with laid out, its panels in sight drawn), so none of its start is seen in
stages -- 1.2 s after its page first painted at most, a page that never says, 3 s after it was made in any case
(`src/drawn.ts`, DESIGN.md's Step 29.5). A drag's window, shown where it was let go, waits on the same word. A window of
a page's own asked for from a menu or a link (DESIGN.md's Step 29.7) is shown in front at once, as a browser's new
window is -- as big as the window it is opened from, 24 points down and right of it (`src/windows.ts`'s `nextTo`) --
its page covered by a plain view of its background till it says it is drawn, so its start is not seen either. The main
window is shown as it is made, its notes in sight while its platform starts.

Its code changed -- its build, `dist/`, made again: by `lighthouse update` where the commits change it, or by hand -- the app
relaunches itself once the build has settled and the user isn't dragging or answering a site's permission ask; its
server windows and its pages' own windows -- each with its tabs, read from its page -- are kept and opened again
(`src/relaunch.ts`; DESIGN.md's Steps 29.1 and 29.3).

### Which Browsers live in the app

- **A home's Browsers live in the app once the app has run on that home.** The app's link marks the home when it first
  connects (the file `desktop-browsers` in the Browser's data folder, `<home>/apps/browser/data/`). Deleting it undoes that; a switch for it in Settings is not
  built yet. Homes that never use the app keep today's Browser: ag's own
  Chrome, streamed (or your own Chrome: the Browser's setting `profile`, "mine").
- **While the app is open,** the same Browser opened in an ordinary browser (another tab, another computer) streams
  from the app's page.
- **While the app is closed,** a Browser of that home is paused: the agent's tools answer that it is paused until the
  ag app is open again and to ask the user to open it, and the pane in an ordinary browser says the same.

### The app link

The prototype's relay, made permanent and turned around: the app opens no port of its own.

- The app opens one WebSocket to the server, `/api/desktop` (in `api/browser.py`: only the Browser's own code names
  it, the platform's rule 3), its first message a token in the home (`<home>/desktop-token`, mode 0600,
  made by whichever side needs it first). A web page can't read it, and its socket would say where it is (Origin),
  which the app's never does: either is refused.
- The app tells ag of its pages as they come, change and go, unasked: ag asks a Chrome for that only in some modes, and
  a popup ag isn't told of is one it opens again itself, its opener lost.
- Over it go Chrome DevTools Protocol messages, exactly as Chrome's own connection carries them. The app plays the
  browser's part: `Target.*` over its views (create, attach, close, info, the target events), each session one view's
  `webContents.debugger`. The prototype's version of this is about 100 lines.
- In `browser.py`, a third kind of Chrome connection, `AppCdp` (a `Cdp` like `WsCdp`, but the app connects to the
  server rather than the other way round), used for a home the app has marked, and only while the app is connected.
  Target ids are Chrome's real ones: ag compares a main frame's id with its tab's.
- What `browser.py` does today only because its Chrome has no window becomes per mode. In app mode: no screencast to
  the app's own page, no page size override, no UI_JS, no file-chooser interception, no WebAuthn test mode. The
  prototype's relay answered these without passing them on; the real version doesn't send them.

### A tab in its pane

- The preload tells the page it is in the app (`window.agApp`). The page then reports, for each Browser pane it
  shows, where the pane is and which tab it shows, by target id (the Browser's state gains each tab's target id). The
  prototype matched by address, which breaks with two tabs on the same page.
- The app puts that view there and hides the rest, and follows each report: resizing, splits, the Editor opening
  above, switching views or actors.
- A hidden page is laid out at its pane's size (or, for a tab no pane has shown yet, the size ag asks for in
  `Target.createTarget`: its view's) by DevTools emulation (`Emulation.setDeviceMetricsOverride` on its own
  connection), taken off when it is shown. A hidden page has no size of its own until it has been shown: a tab the
  agent opened while its pane showed something else would be laid out at 0 x 0 for the agent's tools, and Chrome would
  leave a screenshot's clip scale (ag's are at 1/dpr) on it, drawing it at half size when shown. Emulation lays the
  page out without drawing it: nothing hidden costs more than before. Keeping hidden pages drawn outside the window
  would do it too, at a few percent of a core for each animating page.
- In the app, the Browser view takes only the stream's state, not its frames.
- A tab no pane has shown for the Browser's setting `unload` (minutes, 10 by default) is unloaded by the Browser, as
  Chrome discards tabs: its page closed, its tab kept in the Browser's strip, dimmed, and opened again as a new page
  when a pane shows it or its agent uses it. Every Browser's pages share one profile, so Chromium's six connections to a
  site: hidden pages each holding a request open (a live reload's) stalled the next page of their site until one ended
  (e2e/unload.spec.ts).
- The same Browser opened in an ordinary browser (another tab, another computer) keeps streaming: the server
  screencasts from the app's view. To be checked: a hidden view may draw too rarely for that.

### What the platform draws over the page

A native view is drawn above the page's HTML, so anything the platform draws over the pane is hidden behind it.

- **Menus and popovers that overlap the pane** (the activity list, Settings, hover cards, dialogs): the preload sees
  something of the platform's at points of the pane (`elementFromPoint`), and the app swaps the view for a still
  picture of it (`capturePage`, shown in the pane's own image) until the overlay closes. A page hidden when its pane
  is covered (a tab switched to under a menu) has nothing drawn to capture, or only an old drawing: its picture is
  Chrome's own (`Page.captureScreenshot`, which draws the page for it). A page that leaves its pane drops its picture,
  so a tab switched back to under the overlay gets its own, not the other tab's.
- **A bar between panes dragged** (2026-11-28; live since 2026-12-02): the page stays shown over its pane and is resized
  with it each frame (its view's bounds and its emulated size: `place`, `emulate`), as a window's page is. The panels'
  frames let the pointer by meanwhile, so a look at a point of a pane finds what holds its frame, not the frame: the
  page counts that as nothing over it (frontend/compositor/src/features/apps/native.ts, while a drag of the page's own
  goes on). Until then it counted as covered, and the page was hidden under a still picture of it: a picture at the
  pane's new size came only some 300-400 ms after each change (`restill`), so all through a drag the pane showed an
  older one -- cut short as the pane shrank, stretched, or with nothing past it as it grew. Meanwhile the panels' frames
  beside the bar are held larger than their panes, each panel laid out to what its pane shows of it
  (frontend/compositor/src/features/layout/stretch.ts: a frame resized at every move made the platform's page wait for
  it, every second frame of a drag): the page is placed from where its panel says it is, in the panel's pane -- its
  place kept as far from the pane's edges, as much larger as the pane has grown since the panel told it (the Browser's
  screen stretches with its pane) -- and clipped to the pane, so it follows the pane at each move without waiting for
  the panel. (Frames held at their old sizes while the pointer moved, 2026-12-01 to 12-02, left a panel's content as it
  was, with a band of its colour beside it, until the pointer stopped.) Shown, the page doesn't
  take the drag: the Mac sends a drag's moves and its release to the view the button went down in, the platform's
  page, wherever the pointer goes (checked with a real pointer, 2026-12-02: the page over the pane heard nothing). A
  picture of a covered page whose pane changes size (`restill`) is drawn at its own size, from the screen's top left,
  never stretched; past it, the page's colour at its bottom right corner (the Browser's panel.js, `nativeStill`). The
  drag must end however the button goes up: a release over a native page is that page's, which the platform's page
  never hears, so the app tells the page of it (`onRelease`, the preload's `agApp.onReleased`), and the page ends any
  drag of its own then -- and as the window loses the keys, the pointer's capture is lost, or the pointer moves with no
  button held (frontend/compositor/src/core/page/press-drag.ts). A drag left going had kept the resize cursor, the frames not
  clickable and the page hidden, until the page was loaded again. A panel's own drag in its frame -- Chat's pane by its
  head, a row out of the Sidebar, the line in a minimized Chat, rows picked in History -- never hears that release
  either: the page tells every panel (`released`), and the panel kit ends the presses it follows (its
  `lighthouse.ui.followPress`, which ends them on the same signs in the frame's own window; ui.drag follows its press so).
  e2e/drag.spec.ts: a bar, and Chat's pane by its head, let go over a native page; a bar beside a Browser dragged,
  stacked and side by side, what the window draws in the pane looked at each step: the page as laid out at the pane's
  size then.
- **The agent's cues** (its outline, about to act, acting, done or not; its pointer and the ripple of a click; the key
  cap; the scroll arrow): drawn in the page itself by `CUES_JS` (browser.py), which ag adds to each page in a world of
  its own, as UI_JS is in its own Chrome, told what to draw as the Browser's state changes (`_draw_cues`). Its marks are
  in a closed shadow root under one `<ag-cues>` element that never takes the pointer: a page's scripts can see that
  element, not into it. (The plan was Chrome's `Overlay` domain for the outline; one script for all of it is simpler,
  and the outline's fade and the pointer's glide match the platform's.)
- **Pick:** Chrome's own inspector (`Overlay.setInspectMode`, then `inspectNodeRequested`): the element under the
  pointer outlined, the page given no input, a click picks. **Area:** a layer of `CUES_JS`'s, for that moment only,
  that takes the drag. The platform's Pick and Area buttons ask for either (`/browser/w/<key>/mode`); the state says
  which is on. After a pick the platform's message box has the keys again.

### Your input

- Your clicks, keys, scrolling and typing go straight into the view; none of it passes through the server.
- **What you did, for the agent** ("clicked button Pay", "typed into Email", never what was typed): `CUES_JS` reports
  clicks and typing, as `log` does from the platform's input today. The agent's own clicks reach it too: ag leaves
  out what comes while its action is under way (they arrive before its tool answers). In the app, ag finds the element
  at a point as a click does, passing through what the pointer passes through (its marks among them).
- **Holding your input while the agent acts** (its `expect` checks): ag tells the app (`App.hold`, a message of its own
  on the link, no answer); a transparent view over the page for that moment takes clicks, and its keys are held with
  `before-input-event`. Neither touches the agent's input, which goes to the page another way: Electron's keyboard hook
  never sees it, and a view over the page doesn't stop it (both checked).
- **Design mode inside a page's frames of other sites:** each such iframe is a child session of the page's debugger
  (the Browser asks for them: `Target.setAutoAttach`). By default the app hands their messages to ag as the page's own,
  as before. Once the Browser turns design mode on in a page it tells the app (`App.frames`, no answer), and from then
  on, for that page only, its frames' sessions pass through as sessions of their own, both ways: their events under
  their own session id, ag's commands to them sent with it (`webContents.debugger.sendCommand`'s `sessionId`).
- **Esc stops the agent, or ends a Pick or Area:** ag tells the app when the user's Esc on a page is ag's
  (`App.esc`); the app's keyboard hook takes it then and tells ag (`App.escape`).
- **A page has the keys only when you give them** (a press on it): Chromium also gives a page the keys when a
  navigation commits in it (a new site's page) and when it is sent `Page.bringToFront` (the agent switching tabs).
  Chrome has only the tab shown in its window; the app has every Browser's every page, shown or not, so an agent at
  work in another task's Browser took the keys from you typing in the platform. A page that takes them unasked hands
  them straight back to where you had them (`Pages.tookKeys`, keys.ts's `keepsKeys`); with the window behind another
  app's, once it is in front again, as focusing the platform would bring it there.

### What Electron leaves to the app

| | In the app (built in step 4 unless said) |
|---|---|
| Right-click menu | Back, Forward, Reload, cut/copy/paste, copy link, Find in Page… |
| Find (Cmd+F) | A Cmd+F the page doesn't take itself (`CUES_JS`; Google Docs has its own) opens the platform's find bar, which finds with Chrome's own find in the page (`App.find`: `findInPage`), "n of m" as today |
| Downloads | Into the app's downloads folder, in its data folder (`<home>/apps/<app>/data/downloads`, named as Chrome names a second one), told to the app as Chrome tells it (`Browser.downloadWillBegin`; `downloadProgress` as it goes, at most every 250 ms, and at its end -- one cut off told as canceled with `interrupted`), and canceled when it asks (`Browser.cancelDownload`). The Browser lists them in its bar's downloads list |
| Site permissions (camera, notifications, …) | Asked by the app's own dialog over the window, once per site, kept (`<home>/desktop/permissions.json`); what Chrome grants unasked, granted; anything else refused. Full screen is refused for now |
| Page dialogs (alert, confirm, prompt) | Electron's own can't be closed when ag answers them, and it has no prompt. So `page-preload.cts` hands the page's to the app, which tells ag as Chrome would (`Page.javascriptDialogOpening`); the platform's dialog card (over the page's still picture) or the agent's `dialog` tool answers. The page is held still meanwhile, so whatever else ag asks of it is refused at once. "Leave site?": left, unasked (the agent's navigations would wait on no one) |
| File choosers | Native, nothing to build |
| Passkeys, Touch ID | Step 5: `app.configureWebAuthn` (Electron 44–45), in a signed app only |
| Protected video (Netflix, …) | None: it needs a Widevine license from Google |

The platform's dialog card took the pane's input handling until now (its prompt's text went to the page, its OK click
was lost): it is shielded as the pane's other panels are, in a browser tab too.

### Logins

The app keeps its own profile, in Lighthouse's home (`<home>/desktop/`), separate from your Chrome, from ag's own
Chrome and from actor-gatherer's desktop app's. You sign in once per site,
and it's kept. The Settings import from your Chrome can copy logins into it, but not Google's: Google drops copied
sign-ins (tested 2026-11-03).

## Running it

From `frontend/desktop/`, after `pnpm install` at the repository's root (the front end's workspace: it also downloads
Electron's app, this package's postinstall -- which the page's build, installing with `--ignore-scripts`, does not):

    pnpm start                          # the app, on Lighthouse's home (LIGHTHOUSE_HOME, else ~/.lighthouse), its platform on port 4200
    pnpm start -- --home DIR --port N   # another home, or port
    pnpm test                           # unit tests (CI runs these, with the types)
    LIGHTHOUSE_PYTHON=<a Python with ag's platform packages> pnpm e2e   # the app end to end, with real platforms

The end-to-end tests take the Browser and Notes apps from clones, `LIGHTHOUSE_BROWSER_APP` and `LIGHTHOUSE_NOTES_APP`
(`e2e/apps.ts`; a spec without its app is skipped), and listen on `AG_E2E_PORT` and the ports after it if it is given
(`e2e/ports.ts`: each spec a block of its own, its homes' apps' panels' ports too), else on free ones the system gives.
They reach the platform's page as its own browser tests do: the list is the Sidebar's, in its frame
(`lighthouse/testing/e2e/sidebar.ts`, through `e2e/page.ts`), an actor's pane Chat's.

### Its end-to-end tests, out of sight

The apps the tests start never come in front of the app the user is in, so the tests run while the user works on the
same Mac, and several runs side by side don't take the front from one another. `e2e/apps.ts` starts each with
`LIGHTHOUSE_DESKTOP_UNSEEN=1`, and `src/unseen.ts` then keeps the app out of the way:

- it has no Dock icon and is never the active app (macOS's "accessory" policy);
- its windows are shown without activating it, transparent, letting the pointer through, and above other apps'
  windows. A window that another covers gets no new sizes, because Chromium's occlusion holds them back;
- it keeps which of its windows is in front itself, since the OS gives the keys to no window of an app that isn't
  active. That is the one last shown or focused (or that a test emits `focus` on), until it is blurred, hidden,
  minimized or closed. `isFocused()` and `BrowserWindow.getFocusedWindow()` read it, and `focus` and `blur` are emitted
  as it changes;
- `app.focus()` and `app.show()` do nothing;
- the user's own pointer reaches none of its pages. macOS still gives a window's pages the moves, leaves and wheel turns
  of a pointer over it, even a window that is transparent and lets clicks through. So the user, at work under it, would
  hover, scroll, or let go of a button a test holds. A mouse event at the system's pointer is the user's, and is dropped
  before the page or the app sees it. A test's own events (`page.mouse`, `sendInputEvent`) are elsewhere.

`unseen.ts` puts its own functions in place of Electron's (`BaseWindow`'s `show`, `showInactive`, `focus`, `blur` and
`isFocused`, `BrowserWindow.getFocusedWindow`, the app's `focus` and `show`, and each page's `emit` of its mouse
events). The app and the tests call Electron as they always do, and `main.ts` only makes its windows hidden in this
mode, then shows them. Without the variable nothing changes. To watch a run, its windows shown and brought in front as
before, set `LIGHTHOUSE_E2E_FRONT=1`. A test of what only the OS's own focus shows runs only then, and is skipped
otherwise (`FRONT` in `e2e/apps.ts`: `browser.spec.ts`'s test of where the keys go).

The app's own files (its window's place, the sites' permissions, the Browsers' profiles) are in Lighthouse's home,
`<home>/desktop/` (`src/profile.ts`). A platform it starts writes to `<home>/logs/desktop.log`.

On a Mac, `pnpm start` runs the app as **Lighthouse** (`scripts/bundle.mjs`). macOS takes an app's name in the Dock, Cmd+Tab
and the menu bar, and its icon, from the bundle it runs from, which for `electron .` is Electron's own. So the script
makes `out/Lighthouse.app` the first time and again after Electron, the icon or the script changes:
- Electron's app, cloned so it takes almost no disk, with Lighthouse's name, its own bundle id
  (`io.github.ai-lighthouse-project.lighthouse`; the app made before the rename, with its own name and id, left as
  it was) and `icon.icns`;
- its code a link to this folder, so it always runs this checkout's `dist/`;
- signed ad hoc, for this Mac only.

You can keep `out/Lighthouse.app` in the Dock. Opened from there, it runs `dist/` as last built. (Until 2026-11-28 it was
`out/AGUI.app`, `io.github.ucbepic.agui` -- actor-gatherer's app's name and id too: macOS took them for one app. A
checkout from before keeps that bundle in `out/`, unused: taken out of the Dock and deleted, the new one kept there
instead. Its profile is the same, `<home>/desktop/`.) The icons are drawn by
`frontend/packages/ui/art/logo.py`. This is not the shipped app (step 5).

## Steps

1. **The app:** the window, finding or starting the platform, a development run. The Browser still streams.
2. **App mode:** the app link, `AppCdp`, views placed by target id, popups, the tools unchanged. Tests: `browser.py`
   against a fake app link (unit); the app itself through Playwright's Electron runner (end to end). Playwright opens a
   debugging port to drive Electron: tests only, never in the app we ship.
3. **Over the page:** the covered-pane picture, the agent's cues, Pick and Area, your actions told to the agent, the
   input hold, Esc.
4. **Electron's gaps:** find, downloads, permissions, dialogs.
5. **Shipping:** a signed, notarized macOS app (an Apple Developer ID), updates, passkeys. Linux and Windows after.

## Decisions

Made (2026-11-04):
- **The app is the platform as it is now,** but for the Browser: no app-only versions of anything else.
- **Native only in the app:** no streamed Browser and no Browser setting there.
- **Browsers pause when the app quits:** their pages close, and reopen at the same pages when the app starts again.
- **The app shows the home's running platform, else starts one,** and quitting the app leaves that server and the
  actors running, as closing the platform's browser tab does today. This follows from the app being the platform as
  it is now.
- **Mac first, unsigned builds first.** Signing, for anyone else to run it, comes with step 5.

## Risks

- **Google can change its check.** What passes today is no port and an honest name; sign-in can't be tested
  automatically (it needs a real account), so it is checked by hand at each Electron update.
- **Electron updates.** A new major every 8 weeks and security releases between them: bumping a dependency, not
  maintaining a fork, but it has to be done.
- **Two kinds of home.** Homes the app has marked keep their Browsers in the app; the rest keep ag's own Chrome. A
  Browser never moves between them, but both kinds have to keep working, so both are tested.
