// lighthouse/utils/rpc/client.ts, and the echo interface's generated client over it, against the Python server
// tests/test_rpc_ts.py serves (RPC_ECHO_SOCKET): calls side by side, large bodies, feeds and their cancel, errors by
// kind, a timeout, a call's signal aborted, the hello's refusal, and a connection made again. Run by tests/test_rpc_ts.py: node --test.

import assert from "node:assert/strict";
import { test } from "node:test";

const { RpcClient, RpcError, RpcFeed } = await import("../../lighthouse/utils/rpc/client.ts");
const { EchoClient } = await import("./echo_client.ts");

const path = process.env.RPC_ECHO_SOCKET || "";

test("calls go side by side, each answered by its id", async () => {
	const c = EchoClient.connect(path);
	try {
		const sums = await Promise.all(Array.from({ length: 50 }, (_, n) => c.add({ a: n, b: n })));
		assert.deepEqual(sums, Array.from({ length: 50 }, (_, n) => 2 * n));
		assert.equal(await c.add({ a: 7 }), 7); // its default put in by the server
		assert.equal(c.rpc.server.interface, "echo");
	} finally {
		c.rpc.close();
	}
});

test("large bodies there and back", async () => {
	const c = EchoClient.connect(path);
	try {
		for (const size of [160_000, 1_600_000, 16_000_000]) {
			const text = "é".repeat(size / 2);
			assert.equal(await c.echo({ data: text, key: "k", lane: "l" }), text);
		}
		const rows = Array.from({ length: 20_000 }, (_, n) => ({ n, text: "x".repeat(100) }));
		assert.deepEqual(await c.echo({ data: rows }), rows);
	} finally {
		c.rpc.close();
	}
});

test("a feed's items, and its cancel", async () => {
	const c = EchoClient.connect(path);
	try {
		const all: number[] = [];
		for await (const n of await c.count({ n: 5 })) all.push(n);
		assert.deepEqual(all, [0, 1, 2, 3, 4]);
		const some: number[] = [];
		for await (const n of await c.count({ n: 10_000, every: 0.005 })) {
			some.push(n);
			if (n === 2) break; // its return(): cancelled at the server
		}
		assert.deepEqual(some, [0, 1, 2]);
		const feed = await c.count({ n: 10_000, every: 0.005 });
		assert.ok(feed instanceof RpcFeed);
		feed.cancel();
		assert.equal(await c.add({ a: 1, b: 1 }), 2); // the connection goes on
	} finally {
		c.rpc.close();
	}
});

test("errors come back by their kinds; a timeout cancels the call", async () => {
	const c = EchoClient.connect(path, { caller: "test" });
	try {
		await assert.rejects(c.fail({ kind: "busy" }), (e: InstanceType<typeof RpcError>) => e.kind === "busy" && e.details.retry === 1);
		await assert.rejects(c.fail({ kind: "not_found" }), (e: InstanceType<typeof RpcError>) => e.kind === "not_found");
		await assert.rejects(c.rpc.call("add", { a: "x" }), (e: InstanceType<typeof RpcError>) => e.kind === "invalid");
		await assert.rejects(c.wait({ seconds: 5 }, { timeoutMs: 200 }), (e: InstanceType<typeof RpcError>) => e.kind === "timeout");
		assert.equal(await c.secret(), "the test's");
		const shape = { tag: "circle" as const, r: 1.5, color: "green" as const };
		assert.deepEqual(await c.shape({ shape }), ["it", shape]);
	} finally {
		c.rpc.close();
	}
});

test("a call whose signal is aborted is cancelled at the server, which its request's stopped() tells", async () => {
	const c = EchoClient.connect(path);
	try {
		const before = (await c.waits()).length; // (the waits of the tests before)
		const control = new AbortController();
		const begun = Date.now();
		const waiting = c.wait({ seconds: 5, key: "aborted" }, { signal: control.signal });
		setTimeout(() => control.abort(), 150);
		await assert.rejects(waiting, (e: InstanceType<typeof RpcError>) => e.kind === "cancelled");
		assert.ok(Date.now() - begun < 2000);
		let seen: { stopped: boolean; why: string }[] = [];
		for (let i = 0; i < 200 && !seen.length; i++) {
			seen = (await c.waits()).slice(before);
			if (!seen.length) await new Promise((ok) => setTimeout(ok, 10));
		}
		assert.ok(Date.now() - begun < 2000);
		assert.deepEqual(
			seen.map((w) => [w.stopped, w.why]),
			[[true, "cancelled"]],
		); // the server's wait ended by the cancel, not its 5 s
		await assert.rejects(c.add({ a: 1 }, { signal: AbortSignal.abort() }), (e: InstanceType<typeof RpcError>) => e.kind === "cancelled");
		const kept = new AbortController();
		assert.equal(await c.add({ a: 3 }, { signal: kept.signal }), 3); // answered: its signal never aborted
		kept.abort(); // (after its answer: nothing)
	} finally {
		c.rpc.close();
	}
});

test("a server that does not serve its version refuses it; nothing there is lost", async () => {
	const c = new RpcClient(path, { interface: "echo", version: "2.0" });
	await assert.rejects(c.ping(), (e: InstanceType<typeof RpcError>) => e.kind === "mismatch" && /2\.0/.test(e.message));
	const none = new RpcClient(`${path}.none`, { connectMs: 100 });
	await assert.rejects(none.ping(), (e: InstanceType<typeof RpcError>) => e.kind === "lost");
});

test("a closed connection is made again on the next call", async () => {
	const c = EchoClient.connect(path);
	try {
		assert.equal(await c.add({ a: 1 }), 1);
		const waiting = c.wait({ seconds: 5 });
		await new Promise((ok) => setTimeout(ok, 50)); // (sent)
		c.rpc.close();
		await assert.rejects(waiting, (e: InstanceType<typeof RpcError>) => e.kind === "lost");
		assert.equal(await c.add({ a: 2 }), 2);
	} finally {
		c.rpc.close();
	}
});

test("what the server asks back is answered by its handler: a value, a promise's, an error of its kind", async () => {
	const asked: string[] = [];
	const c = EchoClient.connect(path, {
		handlers: {
			double: async (args, a) => {
				asked.push(a.op);
				const x = Number(args.x);
				if (x < 0) throw new RpcError("busy", "not now", { retry: 2 });
				if (x === 99) throw new Error("unlucky");
				await new Promise((ok) => setTimeout(ok, 5));
				return 2 * x;
			},
		},
	});
	try {
		assert.equal(await c.ask_back({ x: 21 }), 42);
		const many = await Promise.all(Array.from({ length: 20 }, (_, n) => c.ask_back({ x: n })));
		assert.deepEqual(many, Array.from({ length: 20 }, (_, n) => 2 * n));
		await assert.rejects(c.ask_back({ x: -1 }), (e: InstanceType<typeof RpcError>) => e.kind === "busy" && /not now/.test(e.message));
		await assert.rejects(c.ask_back({ x: 99 }), (e: InstanceType<typeof RpcError>) => e.kind === "error" && /unlucky/.test(e.message));
		assert.equal(asked[0], "double");
	} finally {
		c.rpc.close();
	}
	const none = EchoClient.connect(path); // no handler: the server is told "invalid"
	try {
		await assert.rejects(none.ask_back({ x: 1 }), (e: InstanceType<typeof RpcError>) => e.kind === "invalid" && /no op 'double'/.test(e.message));
	} finally {
		none.rpc.close();
	}
});

test("its hello's own words go with it; ended() says when its connection ends; reconnect: false stays lost", async () => {
	const c = new RpcClient(path, { interface: "echo", version: "1.2", hello: { side: "application", services: ["app"] } });
	assert.equal(c.isConnected, false);
	await c.ping();
	assert.equal(c.isConnected, true);
	const end = c.ended();
	c.close();
	assert.match(await end, /closed by its client/);
	assert.equal(c.isConnected, false);
	assert.ok((await c.ping()).pong); // connected again
	c.close();
	const once = new RpcClient(path, { reconnect: false });
	await once.ping();
	once.close();
	await assert.rejects(once.ping(), (e: InstanceType<typeof RpcError>) => e.kind === "lost");
});
