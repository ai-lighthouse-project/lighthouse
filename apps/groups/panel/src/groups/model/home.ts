// What Groups works out of the home: the home's rules (@lighthouse/ui/home/*), the same as the Sidebar's list --
//
//   keys        an app's instance as an item ("app:<id>")
//   tree        the list's folders (one tree: step 35), and where each item is filed
//   status      an actor's, as the list puts it in a group of its rows (groupOf): closed and saved are "shut"; an app's
//               own agent's role (roleOf)
//   groups      named (their titles), an actor on its own, the coordinator agents
//   tasks       what moves whole, an actor as named
export { APP, appItem, isApp } from "@lighthouse/ui/home/keys";
export * from "@lighthouse/ui/home/tree";
export * from "@lighthouse/ui/home/status";
export type { RowGroup as Group } from "@lighthouse/ui/home/status";
export * from "@lighthouse/ui/home/groups";
export * from "@lighthouse/ui/home/tasks";
