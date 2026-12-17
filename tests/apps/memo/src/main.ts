// Memo's program: what its manifest's command runs, built (build.mjs) into dist/backend.mjs. Connected over its stdin
// and stdout, its handlers registered, served until the platform closes the connection.
import { connect } from "@lighthouse/app";
import { setup } from "./backend.ts";

const lighthouse = await connect(); // the hello; every later connect() gives the same object
setup(lighthouse);
await lighthouse.run(); // served until the platform closes the connection; what follows is the program's cleanup
