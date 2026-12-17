// What connections/ offers the other parts besides HTTP (DESIGN.md, step 15, section 2: `Agents`, `Log`, the calls
// back's registry): the agent service's calls as a part makes them, the log service's, and the calls back a part
// answers -- and (step 23) a machine's supervisor's, as apps/ starts and reaches an app's backend through it; and
// ("Step 15b", step 5: the network in connections/ alone, a process the supervisor's alone) a program run as a job of
// the home's supervisor (connections/services/jobs.ts: Jobs, the one way a part runs a program), and a port of another
// machine forwarded to the home (connections/forwards/: PortForwarding, machines/' `machines.port`).
import type { Duplex, Readable } from "node:stream";

/** A feed's items as they come; `cancel()` when no longer wanted. */
export interface Feed<T = unknown> extends AsyncIterable<T> {
  cancel(): void;
}

/** The agent service's calls (agent_api.json's ops), over the connection now: a read asked again on the next connection
 * where the one it was asked on ends first. */
export interface AgentCalls {
  /** `signal`: aborted, the call no longer wanted -- cancelled at the agent service (its request `stopped()`) */
  call(
    op: string,
    args?: Record<string, unknown>,
    options?: { timeoutMs?: number; signal?: AbortSignal },
  ): Promise<unknown>;
  feed(op: string, args?: Record<string, unknown>): Promise<Feed>;
}

/** A call back's answer: its value (a promise's); an error thrown its error. */
export type CallbackAnswer = (args: Record<string, unknown>) => unknown;

/** The calls back a part answers: `service` ("application", "contributions") and its calls, by name. */
export interface Callbacks {
  answer(service: string, calls: Record<string, CallbackAnswer>): void;
}

/** A process as a supervisor's `list` says it (lighthouse/core/supervisor/supervisor.py, protocol 2). */
export interface Supervised {
  name: string;
  pid: number;
  owner: string;
  state: string;
  code: number | null;
  labels: Record<string, unknown>;
  restart: string;
  output: string;
  stream: boolean;
}

/** A machine's supervisor, as the platform is its client (connections/services/supervisor.ts): what it starts is its
 * own, and it reaches only that. Each refusal a SupervisorError: "refused" (what the supervisor said) or "gone". */
export interface SupervisorCalls {
  start(spec: Record<string, unknown>): Promise<{ pid: number; name: string }>;
  list(): Promise<Supervised[]>;
  stop(name: string, wait?: number | null): Promise<void>;
  restart(name: string, spec?: Record<string, unknown> | null): Promise<number>;
  label(name: string, labels: Record<string, unknown>): Promise<void>;
  /** its exit code once it has exited, waited for up to `timeout` seconds (null: not in time) */
  wait(name: string, timeout: number): Promise<number | null>;
  collect(name: string): Promise<number | null>;
  /** what a process of output "ring" printed after byte `after` (at most `max`) -- a window's reads (step 27.2) */
  output?(name: string, after?: number, max?: number): Promise<Buffer>;
  /** the process's stdin and stdout, a connection of its own (its output "stream") -> [it, the process's pid] */
  stream(name: string): Promise<[Duplex, number]>;
  /** a raw stream to a port (127.0.0.1) or a Unix socket on its machine, a connection of its own */
  connect(to: { port: number } | { path: string }): Promise<Duplex>;
}

/** The machines service's calls (lighthouse/core/machines/machines.json's ops: add, remove, list, state, watch). */
export interface MachinesCalls {
  call(op: string, args?: Record<string, unknown>): Promise<unknown>;
  feed(op: string, args?: Record<string, unknown>): Promise<Feed>;
}

/** The log service's calls (log.json's ops). */
export interface LogCalls {
  call(op: string, args?: Record<string, unknown>): Promise<unknown>;
  feed(op: string, args?: Record<string, unknown>): Promise<Feed>;
}

/** The forwards from the home to ports of other machines (connections/forwards/forwards.ts), as machines/ opens them. */
export interface PortForwarding {
  /** the forward to `port` on `machine` through its supervisor `sup` -> its address on the home ("127.0.0.1:<port>"):
   * one per machine and port, the one open already if there is one */
  open(machine: string, port: number, sup: SupervisorCalls): Promise<string>;
  /** a machine's forwards closed */
  closeMachine(machine: string): void;
  /** every forward closed */
  close(): void;
}

/** How a job is run: `wait` seconds at most (then it is killed: `timedOut`), in `env` (whole: the platform's own,
 * none given) and `cwd` (the platform's, none given). */
export interface JobOptions {
  wait: number;
  env?: NodeJS.ProcessEnv;
  cwd?: string;
}

/** How a job ended, and what it said on stderr. `code`: its exit status, null where a signal ended it. */
export interface JobEnd {
  code: number | null;
  stderr: string;
  timedOut: boolean;
}

/** What a job said, and how it ended. */
export interface Ran extends JobEnd {
  stdout: string;
}

/** Programs run as jobs of the home's supervisor (connections/services/jobs.ts): the one way a part runs one -- none
 * imports node:child_process. A program not found on the PATH it is given: an Error, its `code` "ENOENT"; a platform
 * running under no supervisor runs none: an Error saying so (NO_SUPERVISOR). */
export interface Jobs {
  /** `argv` run to its end -> its exit status, stdout and stderr */
  run(argv: readonly string[], o: JobOptions): Promise<Ran>;
  /** `argv` run, its stdout read as it prints (`stdout`, ending with it) -> that, and `done`: how it ended */
  stream(argv: readonly string[], o: JobOptions): Promise<{ stdout: Readable; done: Promise<JobEnd> }>;
  /** (step 33) `argv` run, talked with: its stdin and stdout one stream (`io`), `done` how it ended, `stop()` killing
   * it at once -- a lighthouse_exec program's (agents/exec.ts). None: jobs that talk with no program. */
  talk?(argv: readonly string[], o: JobOptions): Promise<Talk>;
}

/** A job talked with (Jobs' `talk`): what is written to `io` goes to its stdin, what it prints comes from it. */
export interface Talk {
  io: Duplex;
  done: Promise<JobEnd>;
  stop(): Promise<void>;
}

/** Why a platform with no supervisor (one started on its own) runs no program and starts no app's backend. */
export const NO_SUPERVISOR = "no supervisor: this platform runs no processes (lighthouse start runs it under one)";
