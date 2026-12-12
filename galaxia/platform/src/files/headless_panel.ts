import path from "node:path";
import type { Instance, RemoteFilesPanel, ToolResult } from "../interfaces/apps.ts";
import type { BackendResponse } from "../interfaces/http.ts";
import type { MachinesOffered } from "../interfaces/machines.ts";
import { AppError } from "../interfaces/dispatch.ts";
import { classifyFile } from "./file_kinds.ts";
import { HeadlessDisk } from "../shared/remote_files_disk.ts";
import { type Entries, withWriters } from "./listing.ts";
import { MAX_BYTES } from "./reads.ts";

function json(data: unknown): BackendResponse {
  return { status: 200, headers: { "content-type": "application/json" }, body: Buffer.from(JSON.stringify(data)) };
}

interface FileInfo {
  path: string;
  real: string;
  size: number;
  mtime: number;
  version: string;
  head: string;
  kind?: "folder";
}

/** The installed Files panel uses the same plain-file routes when its disk is reached through a supervisor. */
export class HeadlessFilesPanel implements RemoteFilesPanel {
  private readonly disk: HeadlessDisk;
  private readonly now: () => number;

  constructor(machines: MachinesOffered, now: () => number) {
    this.disk = new HeadlessDisk(() => machines);
    this.now = now;
  }

  async folder(machine: string, folder: string): Promise<{ folder: string; made: boolean }> {
    const resolved = await this.disk.answer<{ path: string }>(machine, "folder", { path: folder, root: "/" });
    return { folder: resolved.path, made: false };
  }

  async open(
    instance: Instance & { machine: string },
    args: Record<string, unknown>,
    show: (path: string, line: number) => void,
  ): Promise<ToolResult> {
    const asked = typeof args.path === "string" ? args.path.trim() : "";
    if (!asked) throw new AppError("Files: give a file or folder path");
    const target =
      asked.startsWith("/") || asked === "~" || asked.startsWith("~/")
        ? asked
        : path.posix.resolve(instance.folder || "/", asked);
    const found = await this.disk.answer<{ path: string; dir: boolean }>(instance.machine, "target", {
      path: target,
      root: "/",
    });
    const line = found.dir ? 0 : Number(args.line ?? 0);
    if (!Number.isSafeInteger(line) || line < 0) throw new AppError("Files: give a line number");
    show(found.path, line);
    return {
      isError: false,
      content: [
        { type: "text", text: `Shown in Files on ${instance.machine}: ${found.path}${line ? `, line ${line}` : ""}.` },
      ],
    };
  }

  async request(
    instance: Instance & { machine: string },
    method: string,
    rest: string,
    query: Record<string, string>,
    body: Buffer,
  ): Promise<BackendResponse> {
    const { machine } = instance;
    if (method === "GET" || method === "HEAD") {
      const args = { path: query.path, root: query.root || "", have: query.have };
      switch (rest) {
        // The shared editor also asks for these defaults when it runs in plain-file mode.
        case "mode":
          return json({ mode: "live", modes: [] });
        case "on_disk":
          return json({ on_disk: "zone", choices: [] });
        case "edit/home":
          return json(await this.disk.answer(machine, "home"));
        case "edit/list": {
          const entries = await this.disk.answer<Entries>(machine, "list", { ...args, path: query.dir });
          // History's writers index is keyed by bare paths and cannot distinguish the same path on two machines.
          return json({ ...(await withWriters(query.dir, entries, null, null, this.now)), choose: null });
        }
        case "edit/files":
          return json(await this.disk.answer(machine, "files", { ...args, path: query.dir }));
        case "edit/text":
          return json(await this.disk.answer(machine, "text", args));
        case "edit/about": {
          const info = await this.disk.answer<FileInfo>(machine, "about", args);
          return json(info.kind === "folder" ? info : this.classify(info));
        }
      }
      const prefix = "edit/raw/";
      if (rest.startsWith(prefix)) {
        const file = "/" + rest.slice(prefix.length).replace(/^\/+/, "");
        const info = await this.disk.answer<FileInfo>(machine, "about", { path: file, root: args.root });
        if (info.kind === "folder") throw new AppError(`${file} is a folder`);
        const media = this.classify(info);
        return {
          status: 200,
          headers: {
            "cache-control": "no-cache",
            "x-content-type-options": "nosniff",
            "content-security-policy": "sandbox",
          },
          body: Buffer.alloc(0),
          file: {
            path: file,
            mediaType: media.type,
            filename: media.name,
            download: !!query.download,
            there: {
              machine,
              path: file,
              folders: [args.root],
              refused: `Files: ${file} is outside ${args.root}`,
              supervisorFile: { size: info.size, mtime: info.mtime, version: info.version },
            },
          },
        };
      }
    }
    if (method === "POST" && (rest === "edit/put" || rest === "edit/create")) {
      let args: Record<string, unknown>;
      try {
        args = JSON.parse(body.toString("utf8")) as Record<string, unknown>;
        if (!args || typeof args.path !== "string" || typeof args.root !== "string") throw new Error();
      } catch {
        throw new AppError("Files: give a path and root");
      }
      return json(await this.disk.answer(machine, rest === "edit/put" ? "put" : "create", args));
    }
    throw new AppError(`Files: ${rest} is unavailable on ${machine}`, 404);
  }

  private classify(info: FileInfo) {
    return classifyFile(info.path, info.real, info.size, info.mtime, Buffer.from(info.head, "base64"), MAX_BYTES);
  }
}
