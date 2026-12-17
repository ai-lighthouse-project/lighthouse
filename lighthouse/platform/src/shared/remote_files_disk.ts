import { randomBytes } from "node:crypto";
import type { Duplex } from "node:stream";
import { AppError } from "../interfaces/dispatch.ts";
import type { MachinesOffered } from "../interfaces/machines.ts";
import { WORKER } from "./remote_files_worker.ts";

const WAIT = 30;
const MAX_REPLY = 24 * 1024 * 1024;

export class HeadlessDisk {
  private readonly machines: () => MachinesOffered | null | undefined;
  constructor(machines: () => MachinesOffered | null | undefined) {
    this.machines = machines;
  }

  async answer<T>(machine: string, op: string, args: Record<string, unknown> = {}): Promise<T> {
    const chunks: Buffer[] = [];
    let size = 0;
    for await (const chunk of this.stream(machine, op, args)) {
      size += chunk.length;
      if (size > MAX_REPLY) throw new AppError(`Files: ${machine} sent too much data`, 502);
      chunks.push(chunk);
    }
    let result: { value?: T; status?: number; message?: string };
    try {
      result = JSON.parse(Buffer.concat(chunks).toString("utf8")) as typeof result;
    } catch {
      throw new AppError(`Files: ${machine} did not return a file response`, 502);
    }
    if (result.status) throw new AppError(result.message || `Files: ${machine} refused the request`, result.status);
    return result.value as T;
  }

  async *stream(
    machine: string,
    op: string,
    args: Record<string, unknown>,
    signal?: AbortSignal,
  ): AsyncGenerator<Buffer> {
    const machines = this.machines();
    const entry = machines?.list().find((entry) => entry.name === machine);
    // (a machine not used as a client of this home -- step 34's `used: false` -- read as any other: Files shows every
    // machine this home is connected to; only a short-lived worker runs there, nothing is placed)
    if (!entry) throw new AppError(`Files: ${machine}: no machine connection`, 503, "gone");
    const why = machines?.unreachable(machine) ?? null;
    const sup = machines?.supervisor(machine);
    if (why !== null || !sup)
      throw new AppError(`Files: ${machine}: ${why ?? "no supervisor connection"}`, 503, "gone");
    const name = `files-${randomBytes(8).toString("hex")}`;
    let io: Duplex | undefined;
    let timer: NodeJS.Timeout | undefined;
    const abort = () => io?.destroy();
    try {
      if (signal?.aborted) return;
      await sup.start({
        name,
        argv: ["python3", "-c", WORKER],
        env: { PATH: "/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin" },
        cwd: "/",
        output: "stream",
        restart: "never",
      });
      [io] = await sup.stream(name);
      signal?.addEventListener("abort", abort, { once: true });
      if (signal?.aborted) return;
      io.write(JSON.stringify({ ...args, op }) + "\n");
      const alive = () => {
        clearTimeout(timer);
        timer = setTimeout(() => io?.destroy(new Error(`no file data for ${WAIT} s`)), WAIT * 1000);
      };
      alive();
      for await (const chunk of io) {
        clearTimeout(timer);
        yield Buffer.from(chunk);
        alive();
      }
      if ((await sup.wait(name, WAIT)) !== 0) throw new Error("file operation failed");
    } catch (err) {
      if (signal?.aborted) return;
      throw new AppError(`Files: ${machine}: ${(err as Error).message}`, 502);
    } finally {
      clearTimeout(timer);
      signal?.removeEventListener("abort", abort);
      io?.destroy();
      await sup.stop(name).catch(() => undefined);
      await sup.collect(name).catch(() => null);
    }
  }
}
