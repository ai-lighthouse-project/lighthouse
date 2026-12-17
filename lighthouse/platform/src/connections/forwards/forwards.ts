// A port of another machine reached from the home (DESIGN.md, step 23, 6; "Step 15b", step 5: the network in
// connections/ alone): a forward, a listener on the home (127.0.0.1, a port the system chooses), each connection to it
// a supervisor `connect` to that port on the machine, the two piped together until either closes. machines/ decides
// which machine and which supervisor (its `machines.port`); this keeps the listeners. Decides nothing.
//
//     PortForwards                  the forwards open, one per machine and port, kept while the platform runs
//     open(machine, port, sup)      the forward to `port` on `machine` through its supervisor `sup` -> its address on
//                                   the home ("127.0.0.1:<port>"); the one open already, if there is one
//     closeMachine(machine)         a machine's forwards closed (it is no longer listed)
//     close()                       every forward closed (the platform ending)
import net from "node:net";
import type { PortForwarding, SupervisorCalls } from "../../interfaces/services.ts";

export class PortForwards implements PortForwarding {
  private forwards = new Map<string, { server: net.Server; address: string }>();

  async open(machine: string, port: number, sup: SupervisorCalls): Promise<string> {
    const key = `${machine}:${port}`;
    const had = this.forwards.get(key);
    if (had) return had.address;
    const server = net.createServer((client) => {
      client.pause();
      sup.connect({ port }).then(
        (there) => {
          client.pipe(there);
          there.pipe(client);
          client.resume();
          const end = () => {
            client.destroy();
            there.destroy();
          };
          client.on("error", end).on("close", end);
          there.on("error", end).on("close", end);
        },
        () => client.destroy(),
      );
    });
    await new Promise<void>((ok, fail) => {
      server.once("error", fail);
      server.listen(0, "127.0.0.1", () => ok());
    });
    const address = `127.0.0.1:${(server.address() as net.AddressInfo).port}`;
    this.forwards.set(key, { server, address });
    return address;
  }

  closeMachine(machine: string): void {
    for (const [key, f] of [...this.forwards])
      if (key.startsWith(`${machine}:`)) {
        f.server.close();
        this.forwards.delete(key);
      }
  }

  close(): void {
    for (const f of this.forwards.values()) f.server.close();
    this.forwards.clear();
  }
}
