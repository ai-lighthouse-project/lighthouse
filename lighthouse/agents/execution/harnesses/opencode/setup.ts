/**
 * Setting the context manager up in opencode: the plugin opencode loads. It
 * registers the context manager as opencode's hook (context_manager.ts) and
 * adds what opencode needs besides:
 *
 *   experimental.chat.messages.transform
 *                opencode runs it before every model call and builds the request from the
 *                array it hands it: the context manager's messages are spliced into that
 *                array, and nothing opencode stores changes
 *   event        each assistant message, once it has completed: kept as pending until the
 *                session's next call stores it
 *   config       opencode's own automatic compaction and pruning of old tool outputs are
 *                switched off: condensing the history is the context manager's job
 *                (LIGHTHOUSE_OPENCODE_COMPACTION=allow leaves them as configured)
 *
 * Load it from opencode's config (opencode.json):
 *
 *   "plugin": ["file:///path/to/clone/lighthouse/agents/execution/harnesses/opencode/setup.ts"]
 *   "plugin": [["file:///…/setup.ts", { "gatherer": "demo" }]]      a named gatherer (or LIGHTHOUSE_GROUP)
 *
 * Environment: LIGHTHOUSE_CONTEXT_SOCKET (the home's context service), LIGHTHOUSE_HOME, LIGHTHOUSE_GROUP,
 * LIGHTHOUSE_OPENCODE_TIMEOUT_MS (how long a call waits for the manager, default 300000), LIGHTHOUSE_OPENCODE_COMPACTION. What
 * each call came to goes to the gatherer's server.log.
 */

import { loadAdaptor } from "../../model_calls/adaptor.ts";
import { OpencodeContextManager } from "./context_manager.ts";
import type { Message } from "./to_events.ts";

const TIMEOUT_MS = Number(process.env.LIGHTHOUSE_OPENCODE_TIMEOUT_MS) || undefined;

async function server(input: { directory: string }, options?: Record<string, unknown>) {
	const named = (typeof options?.gatherer === "string" && options.gatherer) || process.env.LIGHTHOUSE_GROUP;
	// The adaptor ag names (LIGHTHOUSE_ADAPTOR, "path.ts:Export"); opencode's own without it. One that fails to
	// load turns the context manager off rather than run another than ag checked.
	let adaptor;
	if (process.env.LIGHTHOUSE_ADAPTOR) {
		try {
			adaptor = await loadAdaptor<Message>(process.env.LIGHTHOUSE_ADAPTOR);
		} catch (err) {
			console.error(`context manager off: adaptor ${process.env.LIGHTHOUSE_ADAPTOR}: ${(err as Error).message}`);
			return {};
		}
	}
	const ag = new OpencodeContextManager({ named, timeoutMs: TIMEOUT_MS, adaptor });

	return {
		config: async (cfg: { compaction?: Record<string, unknown> }) => {
			if (process.env.LIGHTHOUSE_OPENCODE_COMPACTION === "allow") return;
			cfg.compaction = { ...cfg.compaction, auto: false, prune: false };
		},

		event: async ({ event }: { event: unknown }) => {
			await ag.event(event, input.directory); // the model's answers, once each has completed
		},

		"experimental.chat.system.transform": async (input: { sessionID?: string }, output: { system: string[] }) => {
			ag.system(input.sessionID, output.system); // the system prompt, for this session's calls
		},

		"tool.definition": async (input: { toolID: string }, output: { description: string; parameters: unknown }) => {
			ag.tool(input.toolID, output); // each tool's definition, as opencode sends it
		},

		"chat.params": async (params: { sessionID?: string; model?: unknown }) => {
			ag.params(params.sessionID, params.model); // the model's limit, for this session's calls
		},

		"experimental.chat.messages.transform": async (_input: {}, output: { messages: Message[] }) => {
			const messages = await ag.transform(output.messages, input.directory);
			if (!messages) return; // opencode sends its own
			output.messages.splice(0, output.messages.length, ...messages);
		},
	};
}

export default { id: "context-manager", server };
