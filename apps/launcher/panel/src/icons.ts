// The marks a new tab's page draws, each an SVG path in a 16x16 box (StrokeIcon's): the page's own (its
// core/page/icons.ts's) -- the list's top, a group, a folder, an actor, an app -- and the message box's, as chat apps
// draw a composer's: attach, the machine it runs on, the directory it works in, send, and a drop-down's caret.
export const ICONS = {
  top: "M8 2.25l6 3-6 3-6-3zM2 8l6 3 6-3M2 10.75l6 3 6-3",
  group:
    "M5.75 3.5a1.75 1.75 0 1 1 0 3.5a1.75 1.75 0 1 1 0-3.5zM10.25 3.5a1.75 1.75 0 1 1 0 3.5a1.75 1.75 0 1 1 0-3.5zM2.5 12.5c0-1.9 1.4-3.25 3.25-3.25S9 10.6 9 12.5M7 12.5c0-1.9 1.4-3.25 3.25-3.25s3.25 1.35 3.25 3.25",
  folder: "M1.75 4a1 1 0 0 1 1-1h3.4l1.5 1.6h5.6a1 1 0 0 1 1 1v6.65a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1z",
  agent:
    "M4.75 5.25h6.5A1.75 1.75 0 0 1 13 7v4.5a1.75 1.75 0 0 1-1.75 1.75h-6.5A1.75 1.75 0 0 1 3 11.5V7a1.75 1.75 0 0 1 1.75-1.75z" +
    "M8 2.5v2.75M6.25 8.25v1.5M9.75 8.25v1.5M1.25 8.5v2.5M14.75 8.5v2.5",
  app:
    "M3.5 2.5h3a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1zM9.5 2.5h3a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-3" +
    "a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1zM3.5 8.5h3a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1zM9.5 8.5h3" +
    "a1 1 0 0 1 1 1v3a1 1 0 0 1-1 1h-3a1 1 0 0 1-1-1v-3a1 1 0 0 1 1-1z",
  attach:
    "M13.25 7.6 8.1 12.75a3.4 3.4 0 0 1-4.8-4.8l5.4-5.4a2.25 2.25 0 0 1 3.2 3.2l-5.35 5.35a1.1 1.1 0 0 1-1.55-1.55L9.9 4.7",
  machine:
    "M2.75 2.75h10.5a1 1 0 0 1 1 1v6.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-6.5a1 1 0 0 1 1-1zM5.5 13.75h5M8 11.25v2.5",
  dir: "M2.75 2.75h10.5a1 1 0 0 1 1 1v8.5a1 1 0 0 1-1 1H2.75a1 1 0 0 1-1-1v-8.5a1 1 0 0 1 1-1zM4.75 6.25 6.75 8l-2 1.75M8.5 10h2.75",
  send: "M8 13V3.25M3.75 7.5 8 3.25l4.25 4.25",
  caret: "M4.5 6.25 8 9.75l3.5-3.5",
};
