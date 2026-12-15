// @galaxia/app: what an app's backend in TypeScript is written with (README.md), as galaxia_app is a Python one's.
export { connect, connectOver, LIBRARY, VERSION, type ConnectOptions } from "./app.ts";
export {
  Link,
  Request,
  Response,
  ToolResult,
  type Caller,
  type Content,
  type EventItem,
  type FileAt,
  type FrameItem,
  type Instance,
  type ToolAnswer,
} from "./answers.ts";
export { FRAMES, PROTOCOL, UNBOUND } from "./calls.gen.ts";
export type * from "./calls.gen.ts";
export { asGalaxiaError, Busy, errorOf, GalaxiaError, Gone, Invalid, NotFound, Refused, STATUS } from "./errors.ts";
// (RENAME.md, stage C1) by their names since the rename to Lighthouse: the same
export { GalaxiaError as LighthouseError } from "./errors.ts";
export { CLOCK_ENV, NAME_ENV, takeStdio } from "./stdio.ts";
export { PLATFORM_PID_ENV, platformPid } from "./platform.ts";
export type {
  Following,
  Galaxia,
  GalaxiaEvent,
  Here,
  JobEnded,
  JobOptions,
  Maybe,
  RouteValues,
  TellOptions,
} from "./types.ts";
export type { GalaxiaStream } from "@galaxia/protocol";
export type { Galaxia as Lighthouse } from "./types.ts";
