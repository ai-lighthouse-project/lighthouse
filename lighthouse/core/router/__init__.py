"""The server's router (DESIGN.md, step 43, I2): how the Lighthouse instances of one server reach one another -- every
request from one instance to another through it, even on one machine; never one instance to another directly.

    server.py   the router: a small service under the server's supervisor (beside the log service and db-watch, on the
                data folder's run/router.sock), each instance's connection to it kept, a request passed to the instance it
                names and its answer back
    link.py     an instance's side: its connection made as it starts and kept -- made again by itself, with backoff,
                after the router restarts -- what the router passes to it answered, and its requests to another instance
                sent
    router.json the interface: join, call, instances (and the call back `serve`, an instance's)

Standard library, lighthouse.core and lighthouse.utils alone."""
