// The link to the machines service (lighthouse/core/machines, DESIGN.md "Step 23", 5): the home's run/machines.sock,
// machines.json's calls (the generated client, machines_service_client.gen.ts, over utils/rpc's client.ts) -- the
// machines listed, each one's link as it is now, and `watch`, each one's state as it changes -- connected on its first
// call, and again on the next once its connection has ended (the service restarted).
import { RpcError } from "../../../../utils/rpc/client.ts";
import type { Feed, MachinesCalls } from "../../interfaces/services.ts";
import { MachinesClient } from "./machines_service_client.gen.ts";

export class MachinesService implements MachinesCalls {
  readonly client: MachinesClient;

  constructor(socket: string) {
    this.client = MachinesClient.connect(socket, { connectMs: 2000 });
  }

  call(op: string, args: Record<string, unknown> = {}): Promise<unknown> {
    return this.client.rpc.call(op, args);
  }

  async feed(op: string, args: Record<string, unknown> = {}): Promise<Feed> {
    const got = await this.client.rpc.call(op, args);
    if (!got || typeof got !== "object" || !(Symbol.asyncIterator in got))
      throw new RpcError("invalid", `${op} answered no feed`);
    return got as Feed;
  }

  close(): void {
    this.client.rpc.close();
  }
}
