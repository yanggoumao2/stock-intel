"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { checkServerUrl, isPrivateHost, sameOrigin, isLegacyMe } = require("../src/urlpolicy");

test("private hosts: loopback, RFC1918, Tailscale CGNAT", () => {
  for (const h of ["127.0.0.1", "localhost", "::1", "[::1]", "10.1.2.3", "192.168.1.20", "172.16.0.1", "172.31.9.9", "100.64.0.1", "100.127.255.1"]) {
    assert.ok(isPrivateHost(h), h);
  }
  for (const h of ["172.32.0.1", "100.128.0.1", "47.100.1.1", "example.com", "my-pc.example-tailnet.ts.net", "127.0.0.1.evil.com"]) {
    assert.ok(!isPrivateHost(h), h);
  }
});

test("Kunyu's local test address is accepted as insecure http", () => {
  assert.deepStrictEqual(checkServerUrl("http://127.0.0.1:8600"), { ok: true, origin: "http://127.0.0.1:8600", insecure: true });
  assert.deepStrictEqual(checkServerUrl("127.0.0.1:8600/"), { ok: true, origin: "http://127.0.0.1:8600", insecure: true });
});

test("public addresses must be https; scheme-less defaults to https", () => {
  assert.strictEqual(checkServerUrl("http://47.100.1.1").ok, false);
  assert.strictEqual(checkServerUrl("http://example.com").ok, false);
  assert.deepStrictEqual(checkServerUrl("example.com/some/path?x=1"), { ok: true, origin: "https://example.com", insecure: false });
  assert.deepStrictEqual(checkServerUrl(" https://my-pc.example-tailnet.ts.net:8600/ "), { ok: true, origin: "https://my-pc.example-tailnet.ts.net:8600", insecure: false });
});

test("rejects junk, other schemes and embedded credentials", () => {
  for (const bad of ["", "   ", "ftp://x.com", "javascript:alert(1)", "file:///C:/x", "https://user:pw@example.com", "http://"]) {
    assert.strictEqual(checkServerUrl(bad).ok, false, bad);
  }
});

test("sameOrigin compares scheme, host and port", () => {
  const o = "http://127.0.0.1:8600";
  assert.ok(sameOrigin("http://127.0.0.1:8600/s/600519?x=1", o));
  assert.ok(!sameOrigin("http://127.0.0.1:8601/", o));
  assert.ok(!sameOrigin("https://127.0.0.1:8600/", o));
  assert.ok(!sameOrigin("http://127.0.0.1:8600.evil.com/", o));
  assert.ok(!sameOrigin("not a url", o));
});

test("QA cases: public http refused, Tailscale IP without scheme becomes http, ::1 allowed", () => {
  assert.strictEqual(checkServerUrl("http://8.8.8.8").ok, false);
  assert.deepStrictEqual(checkServerUrl("100.100.1.1:8600"), { ok: true, origin: "http://100.100.1.1:8600", insecure: true });
  assert.strictEqual(checkServerUrl("http://172.32.0.1").ok, false);
  assert.deepStrictEqual(checkServerUrl("http://[::1]:8600"), { ok: true, origin: "http://[::1]:8600", insecure: true });
});

test("old servers are recognised only by our exact /api/me answers", () => {
  assert.ok(isLegacyMe({ status: 401, body: { detail: "未登录" } }));
  assert.ok(isLegacyMe({ status: 200, body: { username: "kunyu", is_admin: true } }));
  assert.ok(!isLegacyMe({ status: 401, body: { detail: "Not authenticated" } }));
  assert.ok(!isLegacyMe({ status: 401, body: null }));
  assert.ok(!isLegacyMe({ status: 200, body: { ok: true } }));
  assert.ok(!isLegacyMe({ status: 403, body: { detail: "未登录" } }));
});
