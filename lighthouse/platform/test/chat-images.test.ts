import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { describe, it } from "node:test";
import { Calls } from "../src/agents/calls.ts";
import { Pane } from "../src/agents/pane/pane.ts";
import { chatUploadPrefix, storeDraftImages } from "../src/agents/draft_images.ts";
import { saveUpload } from "../src/agents/uploads.ts";
import type { AgentsParts, Row } from "../src/interfaces/agents.ts";
import type { CallContext } from "../src/interfaces/dispatch.ts";

const ctx = (): CallContext => ({
  who: {
    name: "chat",
    manifest: { name: "chat", label: "Chat", capabilities: { chat: true } },
    firstParty: true,
    instanced: true,
    serves: null,
  },
  instance: null,
  seat: "s",
  panel: null,
  signal: new AbortController().signal,
});

function parts(o: { calls: Record<string, (a: Row) => unknown>; uploads: string }) {
  const asked: [string, Row][] = [];
  const p = {
    uploads: o.uploads,
    now: () => 1000, // (the platform's one now: AgentsParts', which a send reads)
    agents: {
      call: async (op: string, args: Row = {}) => {
        asked.push([op, args]);
        return o.calls[op]?.(args);
      },
    },
  } as AgentsParts;
  return { p, asked };
}

describe("Chat follow-up attachments", () => {
  it("copies only Chat uploads to a remote executor before sending a follow-up", async (t) => {
    const uploads = fs.mkdtempSync(path.join(os.tmpdir(), "chat-image-uploads-"));
    t.after(() => fs.rmSync(uploads, { recursive: true, force: true }));
    const png = Buffer.from("89504e470d0a1a0a", "hex");
    const image = (file: string) => "[Image: " + file + "]";
    const typedPath = path.join(uploads, "notes.png");
    const session = { session_id: "a", gatherer: "g", terminal: true };
    const { p, asked } = parts({ calls: { session: () => session, send: () => ({ queued: true }) }, uploads });
    const dir = "/tmp/lighthouse-chat-images.a123456789";
    const executor = {
      id: "e",
      app: "executor",
      gatherer: "g",
      machine: "vm",
      folder: "/project",
      title: "",
      data: {},
      name: "",
    };
    p.executorFor = async () => executor;
    const copied = new Map<string, Buffer>();
    p.callTool = async (inst, tool, args) => {
      assert.equal(inst, executor);
      assert.equal(
        asked.some(([op]) => op === "send"),
        false,
      );
      let reply: Row;
      if (tool === "run") reply = { code: 0, output: dir + "\n" };
      else {
        assert.equal(tool, "write");
        assert.equal(args.encoding, "base64");
        copied.set(String(args.path), Buffer.from(String(args.content), "base64"));
        reply = { path: args.path };
      }
      return { content: [{ type: "text", text: JSON.stringify(reply) }], isError: false };
    };
    const send = new Calls(p, new Pane(p)).answers()["agents.send"];
    const source = (
      (await new Pane(p).answers()["agents.upload"](ctx(), {
        channel: "a",
        type: "image/png",
        data: png,
      })) as { path: string }
    ).path;
    assert.match(path.basename(source), /^chat-[a-f0-9]{64}-[a-f0-9]{32}\.png$/);
    const text = ["Look", image(source), "again", image(source), "and", image(typedPath)].join(" ");
    assert.deepEqual(await send(ctx(), { channel: "a", cid: "page:1", text }), {
      channel: "a",
      queued: true,
      terminal: true,
    });
    assert.equal(copied.size, 1);
    const [[target, bytes]] = [...copied];
    assert.equal(path.dirname(target), dir);
    assert.deepEqual(bytes, png);
    assert.deepEqual(fs.readFileSync(source), png);
    const sent = asked.find(([op]) => op === "send")?.[1];
    assert.equal(sent?.text, ["Look", image(target), "again", image(target), "and", image(typedPath)].join(" "));
    assert.equal(sent?.cid, "page:1");
  });

  it("keeps a local Chat upload path and leaves unrelated text alone", async (t) => {
    const uploads = fs.mkdtempSync(path.join(os.tmpdir(), "chat-image-local-"));
    t.after(() => fs.rmSync(uploads, { recursive: true, force: true }));
    const source = saveUpload(uploads, "image/png", Buffer.from("png"), chatUploadPrefix("a")).path;
    const { p, asked } = parts({ calls: { session: () => ({ session_id: "a" }), send: () => ({}) }, uploads });
    let lookups = 0;
    p.executorFor = async () => {
      lookups++;
      return {
        id: "e",
        app: "executor",
        gatherer: "g",
        machine: "local",
        folder: "/project",
        title: "",
        data: {},
        name: "",
      };
    };
    p.callTool = async () => assert.fail("nothing needs to be copied");
    const send = new Calls(p, new Pane(p)).answers()["agents.send"];
    const attachment = "[Image: " + source + "]";
    await send(ctx(), { channel: "a", text: attachment });
    await send(ctx(), { channel: "a", text: "An unrelated [Image: /tmp/example.png]" });
    assert.equal(lookups, 1);
    assert.deepEqual(
      asked.filter(([op]) => op === "send").map(([, args]) => args.text),
      [attachment, "An unrelated [Image: /tmp/example.png]"],
    );
  });

  it("stages attachments on the agent's Lighthouse when it has no executor window", async (t) => {
    const uploads = fs.mkdtempSync(path.join(os.tmpdir(), "chat-image-peer-"));
    t.after(() => fs.rmSync(uploads, { recursive: true, force: true }));
    const png = Buffer.from("89504e470d0a1a0a", "hex");
    const source = saveUpload(uploads, "image/png", png, chatUploadPrefix("a")).path;
    const session = { session_id: "a", gatherer: "g" };
    const { p, asked } = parts({ calls: { session: () => session, send: () => ({}) }, uploads });
    p.executorFor = async () => null;
    p.agentPeer = async (row) => {
      assert.equal(row, session);
      return "lighthouse:peer";
    };
    const peerUploads = path.join(uploads, "peer");
    const destinationCalls: Row[] = [];
    let busy = false;
    const original = p.agents.call.bind(p.agents);
    p.agents.call = async (op, args) => {
      if (op === "send" && busy) {
        throw Object.assign(new Error("busy"), { name: "RpcError", kind: "refused", details: { box: "" } });
      }
      return original(op, args);
    };
    p.stageImagesThere = async (body) => {
      destinationCalls.push(body);
      assert.equal(body.machine, "lighthouse:peer");
      assert.equal(body.gatherer, "g");
      return storeDraftImages(peerUploads, body, "from");
    };
    const send = new Calls(p, new Pane(p)).answers()["agents.send"];
    const text = "Look [Image: " + source + "]";
    await send(ctx(), { channel: "a", text });
    const sent = String(asked.find(([op]) => op === "send")?.[1].text);
    const target = sent.slice("Look [Image: ".length, -1);
    assert.deepEqual(fs.readFileSync(target), png);
    const first = destinationCalls[0].attempt;
    storeDraftImages(peerUploads, { gatherer: "g", discardAttempt: first }, "someone else");
    assert.deepEqual(fs.readFileSync(target), png);
    busy = true;
    await assert.rejects(async () => send(ctx(), { channel: "a", text }), /busy/);
    assert.ok(destinationCalls[1].attempt);
    assert.equal(destinationCalls[2].discardAttempt, destinationCalls[1].attempt);
    assert.deepEqual(fs.readdirSync(peerUploads), [path.basename(path.dirname(target))]);
    assert.deepEqual(fs.readFileSync(target), png);
  });

  it("refuses a pasted reference from another Chat before a copy or send", async (t) => {
    const uploads = fs.mkdtempSync(path.join(os.tmpdir(), "chat-image-other-"));
    t.after(() => fs.rmSync(uploads, { recursive: true, force: true }));
    const source = saveUpload(uploads, "image/png", Buffer.from("original"), chatUploadPrefix("other")).path;
    const { p, asked } = parts({ calls: { session: () => ({ session_id: "a", gatherer: "g" }) }, uploads });
    p.executorFor = async () => assert.fail("the foreign attachment cannot be resolved");
    const send = new Calls(p, new Pane(p)).answers()["agents.send"];
    await assert.rejects(
      async () => send(ctx(), { channel: "a", text: "Look [Image: " + source + "]" }),
      /belongs to another Chat/,
    );
    assert.equal(
      asked.some(([op]) => op === "send"),
      false,
    );
    assert.equal(fs.readFileSync(source, "utf8"), "original");
  });

  it("cleans up a busy refusal and retains the copy when delivery is uncertain", async (t) => {
    const uploads = fs.mkdtempSync(path.join(os.tmpdir(), "chat-image-send-"));
    t.after(() => fs.rmSync(uploads, { recursive: true, force: true }));
    const source = saveUpload(uploads, "image/png", Buffer.from("png"), chatUploadPrefix("a")).path;
    const dir = "/tmp/lighthouse-chat-images.c123456789";
    for (const [error, remove] of [
      [Object.assign(new Error("message box busy"), { name: "RpcError", kind: "refused", details: { box: "" } }), true],
      [Object.assign(new Error("peer went away during send"), { name: "RpcError", kind: "refused" }), false],
    ] as const) {
      const { p } = parts({
        calls: {
          session: () => ({ session_id: "a" }),
          send: () => {
            throw error;
          },
        },
        uploads,
      });
      p.executorFor = async () => ({
        id: "e",
        app: "executor",
        gatherer: "g",
        machine: "vm",
        folder: "/project",
        title: "",
        data: {},
        name: "",
      });
      const tools: string[] = [];
      p.callTool = async (_executor, tool, args) => {
        tools.push(tool);
        const reply = tool === "run" ? { code: 0, output: dir + "\n" } : { path: args.path };
        return { content: [{ type: "text", text: JSON.stringify(reply) }], isError: false };
      };
      const send = new Calls(p, new Pane(p)).answers()["agents.send"];
      await assert.rejects(async () => send(ctx(), { channel: "a", text: "[Image: " + source + "]" }), {
        message: error.message,
      });
      assert.deepEqual(tools, remove ? ["run", "write", "remove"] : ["run", "write"]);
    }
    assert.equal(fs.readFileSync(source, "utf8"), "png");
  });

  it("keeps the follow-up unsent when the executor refuses an image", async (t) => {
    const uploads = fs.mkdtempSync(path.join(os.tmpdir(), "chat-image-error-"));
    t.after(() => fs.rmSync(uploads, { recursive: true, force: true }));
    const source = saveUpload(uploads, "image/png", Buffer.from("png"), chatUploadPrefix("a")).path;
    const { p, asked } = parts({
      calls: { session: () => ({ session_id: "a" }), send: () => assert.fail("image failed") },
      uploads,
    });
    const dir = "/tmp/lighthouse-chat-images.b123456789";
    p.executorFor = async () => ({
      id: "e",
      app: "executor",
      gatherer: "g",
      machine: "vm",
      folder: "/project",
      title: "",
      data: {},
      name: "",
    });
    const tools: string[] = [];
    p.callTool = async (_executor, tool, args) => {
      tools.push(tool);
      if (tool === "remove") assert.deepEqual(args, { path: dir, recursive: true });
      const text = tool === "write" ? "executor offline" : JSON.stringify({ code: 0, output: dir + "\n" });
      return { content: [{ type: "text", text }], isError: tool === "write" };
    };
    const send = new Calls(p, new Pane(p)).answers()["agents.send"];
    await assert.rejects(
      async () => send(ctx(), { channel: "a", text: "[Image: " + source + "]" }),
      /executor offline/,
    );
    assert.equal(
      asked.some(([op]) => op === "send"),
      false,
    );
    assert.deepEqual(tools, ["run", "write", "remove"]);
    assert.equal(fs.readFileSync(source, "utf8"), "png");
  });
});
