// The database service's `file_initial`, asked on a connection of its own (relationships/tree/initial_filing.ts's
// queue): a retry while the server is away never waits behind, or holds up, the platform's other statements.
import path from "node:path";
import { RpcClient } from "../../../../utils/rpc/client.ts";
import type { Home } from "../../shared/home_folder.ts";
import { socketFor } from "./db_client.ts";

export interface FilingClient {
  call(op: string, args: Record<string, unknown>): Promise<unknown>;
  close(): void;
}

export function filingClient(home: Home): FilingClient {
  return new RpcClient(socketFor(path.join(home.data, "lighthouse.db"), home.folder), {
    interface: "db",
    version: "1.2",
    connectMs: 1500,
    timeoutMs: 6000,
  });
}
