// THE HOME'S FIELDS THE SIDEBAR READS (home.watch's topics): frame/home.ts follows them, and the panel's head asks them
// as its script still loads (index.html: vite.config.ts writes them in) -- no import of anything, so the build's config
// reads it too.

/** The home's fields the list reads: its groups, their actors and apps' notifications; what the reader keeps of them
 * (saved; the list's tree -- its folders, groups, tasks, titles and hidden marks, and where each item is --; seen); the
 * harnesses and the one a new agent starts on (step 25); the group each open app is
 * in and every open instance -- each its machine and the agent whose own it is --, and the machines (step 25.3: an
 * agent's executor, in its card); the apps installed's version; where a new actor starts; whether the home is merged;
 * the avatar an actor started on its own is given (the list head's "+"); (step 35) while the list waits to be made plain
 * folders, why (`list_update`). */
export const TOPICS = [
  "merged",
  "gatherers",
  "saved",
  "nodes",
  "items",
  "seen",
  "harness_info",
  "harness_default",
  "harnesses",
  "start_harness",
  "start_group",
  "app_groups",
  "instances",
  "machines",
  "launch_instances",
  "this_instance",
  "apps_version",
  "cwd",
  "home_dir",
  "next_avatar_alone",
  "list_update",
];
