r"""The path every model call takes (execution's: DESIGN.md, "Step 22: the agent layer by its parts"): how each harness
reaches the context service -- over its interface alone (lighthouse/agents/protocols/context.json, its generated clients:
reach.py, reach.ts) -- and what is recorded of each call. It imports nothing of context management (lighthouse/agents/
context/), which names no harness.

    relay.py, trace.py   the HTTP relay between a harness that has no hook of its own and its model (one per harness
                         kind and upstream), and the providers' answers read as they stream
    relays.py            what starts a relay: declared through the supervisor ("hook-<port>"), or detached
    hook.py              ProxyHook, the base of the relay's hooks (Claude Code's, codex's, agy's): what it records of
                         each call -- the call, its answer's parts and end, a failure, asks and tasks, the harness's
                         own record followed
    turn.py              a turn's context read (ProxyHook's context part): the read kept for `measured`, counted
                         exactly near the budget, withdrawn on a hang-up
    call.py, call.ts     one call through the adaptor and the context service (`call_ag`)
    recording.ts         what a plugin records of its calls (pi's, opencode's), as hook.py does
    adaptor.py, .ts      the adaptor contract (and protocol.ts, the shapes a plugin's adaptor speaks)
    counting.py          the provider's own counts of what calls hold: one implementation, each hook its provider's half
    measured.ts          a plugin's report of each call's own count

Connecting a new harness takes three pieces:

- An **adaptor** turns the harness's messages into events, and the context back into messages.
- A **hook** in the harness calls the context model before each model call.
- A **launcher** starts the harness with that hook in place, for one run.

The hook is the harness's own, if it has one; otherwise a proxy stands in for it. Nothing
the harness reads on disk is changed: each change (an environment variable, a flag, a local
proxy) applies to that one run, and the same command without `ag` behaves as it always did.
If the context model fails or times out, the harness sends its own messages unchanged.

Hook-based harnesses
--------------------

A harness with a plugin system that can change the messages before each model call is
connected through a **hook**: a plugin that `ag` loads into the harness. Pi (an extension)
and OpenCode (a plugin) are connected this way.

- The launcher loads the plugin for this run only: a command-line flag for Pi, and the
  configuration passed in the environment for OpenCode.
- Before every model call, the harness calls the plugin's hook with the messages. The plugin
  runs the adaptor, sends the events to the context model, and gives the harness back the context
  to send instead.
- The group is passed to the plugin as an option, and the channel is the harness's session.
- The harness's own compaction is turned off while the context model answers, since the context model
  now decides what the context holds. Set `LIGHTHOUSE_PI_COMPACTION=allow` or
  `LIGHTHOUSE_OPENCODE_COMPACTION=allow` to keep it on.

Proxy-based harnesses
---------------------

A harness without such a hook is connected through a **proxy**: a local server that sits
between the harness and its model's API, and changes each model call on its way there. This
works for any harness that calls its model over HTTP and lets you change where those calls
go. Claude Code and Codex are connected this way.

- The launcher points the harness's API base URL at the proxy, for this run only. The proxy
  relays to wherever the harness pointed before (the *upstream*).
- On every request that is a model call, the proxy runs the adaptor on the request's
  messages, sends the events to the context model, and forwards the request with the context in
  place of the messages. Every other request passes through untouched, and the answer
  streams back unchanged.
- The group is passed in the URL path, `/h/<group>/`, and the channel is the harness's
  session (a Claude Code session, a Codex thread), read from the request.
- Relays outlive the run that started them: the first run with a given upstream starts one (through the home's
  supervisor, else detached: relays.py), and later runs and other sessions reuse it. `lighthouse status` lists them.

Counting tokens
---------------

The context model sizes every context -- when it builds, where it cuts the running task, what it
leaves out -- against a budget the model's provider counts. ag's own tokenizer (o200k_base)
only estimates that count: Anthropic's and OpenAI's come within a few percent of it, Gemini's
about 20% over it. A harness whose context is sized by ag's estimate alone gets built for too
late, or over and over. Give the context model the provider's counts:

- **Report each call's own count.** Once the answer is back, its input tokens go to the read
  the call came from (the proxy's `measured`; Pi's and OpenCode's `measured.ts`). Every
  harness should do this. The context model then scales its own counts by how far the last call's
  count ran over them (up to 1.5 times), so even a harness that does nothing more is sized
  about right.
- **Replace ag's counts with the provider's.** A proxied harness whose provider has a count
  endpoint subclasses the shared counter (`lighthouse/agents/execution/model_calls/counting.py`;
  its doc's "A NEW HARNESS" lists what to supply). After each call, it counts each new step,
  the context model's own items and the preamble with the endpoint. Near the budget, it counts the
  request before sending it. Claude Code (Anthropic's `count_tokens`), Codex (OpenAI's `input_tokens`) and
  Antigravity (Gemini's `countTokens`) use it.
- **Check it on real calls.** Rebuild calls from their reads, count each whole with the
  endpoint, and compare with the calls' own counts, for calls with and without reasoning, tool
  calls and images. An endpoint can count a part as nothing that the call is still charged for:
  Codex's encrypted reasoning, and Gemini's thought signatures (about 0.11 tokens a character).
  Such a part is costed from each call's own count (`COSTS_HIDDEN`). Before its counter,
  Antigravity's calls ran 10-21% over ag's count, and its builds repeated without shrinking
  anything; with it, the stored counts come within 0.25% of each call's own.
"""
