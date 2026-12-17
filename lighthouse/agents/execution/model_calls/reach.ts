/**
 * The context service as a harness's plugin asks it, in Node or Bun (reach.py is the same for the hooks in Python):
 * lighthouse/agents/protocols/context.json's generated ContextClient, one connection for every group, over a transport
 * whose calls never reject.
 *
 *   const context = new Context();
 *   const answer = await context.rewrite({ group, properties, cwd, events });
 *   answer.error          // the call failed: the harness sends its own messages
 *
 * Where LIGHTHOUSE_CONTEXT_SOCKET names the context service of the home LIGHTHOUSE_HOME is in -- never another's
 * (`contextSocket`: a test run in an agent's shell, on a home of its own, never reaches the agent's) -- it connects
 * there, on its first call and again once its connection has ended; where none is named, each call answers {error}.
 *
 * A call never rejects: it resolves with the op's value, or with `{error, error_kind}` -- the rpc error's words and
 * kind -- when the service is not there (nothing answers within CONNECT_WAIT_MS), goes away, or does not answer in
 * time, or the worker answering it is gone (the pool's front answers "lost"), so a broken service never blocks a model
 * call. A read (`rewrite`, `read`, `compaction`) answered "lost" -- cut off under it -- is told as a gap in the group's
 * read log (`gap`): at once, and where that fails too (the whole service gone) after the next call answered. How long
 * a call waits is the constructor's `timeoutMs` (default 300000 ms).
 */

import { createHash } from "node:crypto";
import { realpathSync } from "node:fs";
import { homedir, tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { type CallOptions, RpcClient, RpcError } from "../../../utils/rpc/client.ts";
import { ContextClient, INTERFACE, VERSION } from "../../protocols/context_client.ts";

export const SOCKET_ENV = "LIGHTHOUSE_CONTEXT_SOCKET"; // the home's context service (the doc above)
const TIMEOUT_MS = 300_000;
const CONNECT_WAIT_MS = 1_000;
const READS = new Set(["read", "rewrite", "compaction"]); // what is told as a gap when cut off
const GAPS_KEPT = 100;
const SOCKET_MAX = 104; // sun_path's size on macOS (Linux: 108), its NUL among them

/** The home's context service's socket, where LIGHTHOUSE_CONTEXT_SOCKET names it and it is the one of the home LIGHTHOUSE_HOME is
 * in (its socket where lighthouse/core/home.py's `context_socket` puts it); else "". */
export function contextSocket(env: NodeJS.ProcessEnv = process.env): string {
	const given = env[SOCKET_ENV] || "";
	if (!given || !env.LIGHTHOUSE_HOME) return "";
	const home = resolve(env.LIGHTHOUSE_HOME.replace(/^~(?=$|\/)/, homedir()));
	const sock = join(home, "run", "context.sock");
	let real = home;
	try {
		real = realpathSync(home);
	} catch {
		return "";
	}
	let expected = sock;
	if (Buffer.byteLength(join(real, "run", "context.sock")) >= SOCKET_MAX) {
		const key = createHash("sha256").update(real).digest("hex").slice(0, 16);
		expected = join(tmpdir(), `lighthouse-${key}-context.sock`);
	} else if (Buffer.byteLength(sock) >= SOCKET_MAX) expected = join(real, "run", "context.sock");
	return given === expected ? given : "";
}

/** A failed call's answer: the rpc error's words and kind. */
export type Failed = { error: string; error_kind: string };

/** client.ts's RpcClient whose calls never reject (the doc above). */
export class Answering extends RpcClient {
	private gaps: Record<string, unknown>[] = [];
	private telling?: Promise<void>;

	override async call(op: string, args: object = {}, options: CallOptions = {}): Promise<unknown> {
		if (!this.path) return { error: `no context service is named here (${SOCKET_ENV})`, error_kind: "unavailable" };
		const asked = new Date().toISOString();
		try {
			const got = await super.call(op, args, options);
			if (this.gaps.length && !this.telling) this.tell();
			return got;
		} catch (err) {
			const kind = err instanceof RpcError ? err.kind : "error";
			if (READS.has(op) && kind === "lost") this.cutOff(op, args as Record<string, unknown>, asked);
			return { error: (err as Error).message || kind, error_kind: kind } satisfies Failed;
		}
	}

	private cutOff(op: string, args: Record<string, unknown>, at: string): void {
		const gap: Record<string, unknown> = {};
		for (const k of ["group", "properties", "process", "run"]) if (args[k] !== undefined && args[k] !== null) gap[k] = args[k];
		this.gaps = [...this.gaps, { ...gap, at, lost: op }].slice(-GAPS_KEPT);
		if (!this.telling) this.tell();
	}

	private tell(): void {
		this.telling = (async () => {
			const gaps = this.gaps;
			this.gaps = [];
			for (let n = 0; n < gaps.length; n++) {
				try {
					await super.call("gap", gaps[n], { key: String(gaps[n].group ?? ""), timeoutMs: 30_000 });
				} catch (err) {
					if (err instanceof RpcError && err.kind === "lost") {
						this.gaps = [...gaps.slice(n), ...this.gaps].slice(-GAPS_KEPT); // (told after a call answers)
						return;
					}
				}
			}
		})().finally(() => {
			this.telling = undefined;
		});
	}
}

/** The context service's ops, typed (ContextClient), over Answering: each resolves with its value or {error, error_kind}. */
export class Context extends ContextClient {
	constructor(timeoutMs: number = TIMEOUT_MS, path: string = contextSocket()) {
		super(new Answering(path, { interface: INTERFACE, version: VERSION, timeoutMs, connectMs: CONNECT_WAIT_MS }));
	}

	/** Its connection closed (the service left running). */
	stop(): void {
		this.rpc.close();
	}
}
