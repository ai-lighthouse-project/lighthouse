// connections/http/'s router and own-page rules (connections/http/router.ts, connections/http/ownpage.ts): the query
// read as the page's routes read it, routes by method and path, their pieces; every request held to the own-page rules
// -- each case the Python server's (application_layer/server/app.py's OwnPage, api/common.py's `named_here`), as the
// conformance suite's front scenarios hold them over HTTP.
import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { decimal, firstValues, Router, whole } from "../src/connections/http/router.ts";
import { MAX_BODY, namedHere, ownPage, ownPageSocket, refusal } from "../src/connections/http/own_page.ts";
import { answer, dumps } from "../src/shared/http_answers.ts";
import type { Req } from "../src/interfaces/http.ts";

const req = (method: string, path: string, query: Record<string, string> = {}): Req => ({
  method,
  path,
  query,
  headers: {},
  params: {},
  body: Buffer.alloc(0),
  port: 1,
  client: "127.0.0.1",
});

describe("the query, as the page's routes read it", () => {
  it("keeps a name's first value, drops a value left blank, decodes + and %-escapes", () => {
    assert.deepEqual(firstValues("gatherer=nope&gatherer=g"), {
      gatherer: "nope",
    });
    assert.deepEqual(firstValues("a=&b=1&c"), { b: "1" });
    assert.deepEqual(firstValues("q=a+b%20c&x=%E2%9C%93"), {
      q: "a b c",
      x: "✓",
    });
    assert.deepEqual(firstValues("a=1;b=2"), { a: "1;b=2" }); // (";" no separator, as Python's parse_qsl now)
  });
  it("holds numbers as the Python routes held them", () => {
    assert.ok(whole("12") && whole(undefined) && !whole("x") && !whole("-1") && !whole("1_000") && !whole(" 1"));
    assert.ok(decimal("1.5") && decimal("3") && !decimal("1.2.3") && !decimal("x") && !decimal("."));
  });
});

describe("routes", () => {
  it("takes a path's pieces, a {name:path} piece holding slashes; no route, 404 'not found'", async () => {
    const r = new Router();
    r.add("GET", "/avatars/{name:path}.svg", (q) => answer({ name: q.params.name }));
    r.add("POST", "/api/actors/{op:path}", (q) => answer({ op: q.params.op }));
    r.add("GET", "/icons/{name}", (q) => answer({ icon: q.params.name }));
    const got = async (m: string, p: string) => {
      const a = await r.handle(req(m, p));
      return [a.status, a.body.toString()];
    };
    assert.deepEqual(await got("GET", "/avatars/robots/ada.svg"), [200, '{"name":"robots/ada"}']);
    assert.deepEqual(await got("POST", "/api/actors/folders/new"), [200, '{"op":"folders/new"}']);
    assert.deepEqual(await got("GET", "/icons/a/b"), [404, "not found"]);
    assert.deepEqual(await got("POST", "/icons/x"), [404, "not found"]); // (not for its method)
    assert.deepEqual(await got("GET", "/nope"), [404, "not found"]);
  });
});

describe("answers as the page reads them", () => {
  it("writes JSON", () => {
    assert.equal(dumps({ a: [1, 2.5, null, Infinity], é: "ü", t: true }), '{"a":[1,2.5,null,null],"é":"ü","t":true}');
    assert.equal(dumps("😀"), '"😀"');
    assert.deepEqual(answer({}).headers, {
      "content-type": "application/json",
      "cache-control": "no-store",
    });
  });
});

describe("the own-page rules", () => {
  const host = { host: "127.0.0.1:4200" };
  const json = { ...host, "content-type": "application/json" };
  it("names this host as it is named: localhost, 127.0.0.1, ::1, the address listened on; not a name rebound", () => {
    for (const h of ["localhost:4200", "127.0.0.1:4200", "[::1]:4200", "LOCALHOST", "10.0.0.5:4200"])
      assert.ok(namedHere(h, "10.0.0.5"), h);
    for (const h of ["rebound.example:80", "", undefined, "127.0.0.2:4200"])
      assert.ok(!namedHere(h, "127.0.0.1"), String(h));
  });
  it("answers a read only to this host as named", () => {
    assert.equal(refusal("GET", host, "127.0.0.1"), null);
    assert.deepEqual(refusal("GET", { host: "rebound.example:80" }, "127.0.0.1"), {
      status: 403,
      json: "only the platform's own page may do that",
    });
  });
  it("takes a write from the platform's own page alone: POST, JSON, no other origin, this host as named", () => {
    assert.equal(refusal("POST", json, "127.0.0.1"), null);
    assert.equal(refusal("POST", { ...json, origin: "http://127.0.0.1:4200" }, "127.0.0.1"), null);
    for (const headers of [
      { ...json, origin: "https://evil.example" },
      { ...host, "content-type": "text/plain" },
      { ...json, host: "rebound.example:80" },
    ])
      assert.equal(refusal("POST", headers, "127.0.0.1")?.status, 403);
    for (const method of ["PUT", "PATCH", "DELETE"]) assert.equal(refusal(method, json, "127.0.0.1")?.status, 403);
    assert.deepEqual(refusal("OPTIONS", json, "127.0.0.1"), {
      status: 501,
      text: "Unsupported method: OPTIONS",
    });
    assert.ok(ownPage(json, true) && !ownPage(json, false));
  });
  it("a body too large: from the page 400, from elsewhere 403 -- its connection not used again", () => {
    const large = { ...json, "content-length": String(MAX_BODY + 1) };
    assert.deepEqual(refusal("POST", large, "127.0.0.1"), {
      status: 400,
      json: "a JSON object, please",
      close: true,
    });
    assert.deepEqual(refusal("POST", { ...large, origin: "https://evil.example" }, "127.0.0.1")?.close, true);
    assert.equal(refusal("POST", { ...json, "content-length": "x" }, "127.0.0.1")?.status, 400); // (not a number: too large, as int() fails)
  });
  it("lets in the page's socket from its own origin alone", () => {
    assert.ok(ownPageSocket({ ...host, origin: "http://127.0.0.1:4200" }, "127.0.0.1"));
    assert.ok(!ownPageSocket(host, "127.0.0.1"));
    assert.ok(!ownPageSocket({ ...host, origin: "http://127.0.0.1:1" }, "127.0.0.1"));
    assert.ok(!ownPageSocket({ host: "rebound.example:80", origin: "http://rebound.example:80" }, "127.0.0.1"));
  });
});
