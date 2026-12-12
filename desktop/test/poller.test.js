"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { Poller, pickFresh, notePath, compareVersions, LOGGED_OUT_MS, NORMAL_MS } = require("../src/poller");

const note = (id, symbol = null) => ({ id, symbol, title: `t${id}`, body: "" });

test("pickFresh: only ids above the record, oldest first; first run shows the newest three", () => {
  const notes = [note(5), note(9), note(7), note(2), note(8)];
  assert.deepStrictEqual(pickFresh(notes, 7).map((n) => n.id), [8, 9]);
  assert.deepStrictEqual(pickFresh(notes, 9), []);
  assert.deepStrictEqual(pickFresh(notes, null).map((n) => n.id), [7, 8, 9]);
});

test("notePath opens the stock or the alerts page", () => {
  assert.strictEqual(notePath(note(1, "600519")), "/s/600519");
  assert.strictEqual(notePath(note(1, "HK.00700")), "/s/HK.00700");
  assert.strictEqual(notePath(note(1)), "/alerts");
});

test("compareVersions is numeric, not lexical", () => {
  assert.strictEqual(compareVersions("0.10.0", "0.9.9"), 1);
  assert.strictEqual(compareVersions("0.1.0", "0.1"), 0);
  assert.strictEqual(compareVersions("1.0.0", "1.0.1"), -1);
});

function fakeServer(routes) {
  const calls = [];
  return {
    calls,
    getJson: async (p) => { calls.push(p); const r = routes[p.split("?")[0]]; return typeof r === "function" ? r() : r; },
  };
}

function makePoller(routes, seen = {}) {
  const srv = fakeServer(routes);
  const shown = [];
  const states = [];
  const p = new Poller({
    getJson: srv.getJson,
    loadSeen: (u) => (u in seen ? seen[u] : null),
    saveSeen: (u, id) => { seen[u] = id; },
    notify: (n, path) => shown.push([n.id, path]),
    onState: (s) => states.push(s),
  });
  return { p, srv, shown, states, seen };
}

test("new unread alerts are notified once and the record advances", async () => {
  let count = 2;
  const list = [note(11, "600519"), note(10)];
  const t = makePoller({
    "/api/notifications/unread_count": () => ({ status: 200, body: { count } }),
    "/api/me": { status: 200, body: { username: "kunyu" } },
    "/api/notifications": () => ({ status: 200, body: list }),
  }, { kunyu: 9 });
  assert.strictEqual(await t.p.check(), NORMAL_MS);
  assert.deepStrictEqual(t.shown, [[10, "/alerts"], [11, "/s/600519"]]);
  assert.strictEqual(t.seen.kunyu, 11);
  // same count next round: no extra requests, nothing shown again
  await t.p.check();
  assert.strictEqual(t.shown.length, 2);
  assert.strictEqual(t.srv.calls.filter((c) => c === "/api/me").length, 1);
  // one more arrives
  count = 3;
  list.unshift(note(12, "AAPL"));
  await t.p.check();
  assert.deepStrictEqual(t.shown.at(-1), [12, "/s/AAPL"]);
  assert.deepStrictEqual(t.states.at(-1), { state: "ok", unread: 3 });
});

test("logged out: no notifications, tray says so, and polling slows down", async () => {
  const t = makePoller({ "/api/notifications/unread_count": { status: 401, body: { detail: "未登录" } } });
  assert.strictEqual(await t.p.check(), LOGGED_OUT_MS);
  assert.deepStrictEqual(t.states.at(-1), { state: "loggedOut", unread: 0 });
  assert.deepStrictEqual(t.shown, []);
});

test("server answering 5xx is reported offline, without touching the record", async () => {
  const t = makePoller({ "/api/notifications/unread_count": { status: 502, body: null } }, { kunyu: 4 });
  await t.p.check();
  assert.strictEqual(t.states.at(-1).state, "offline");
  assert.strictEqual(t.seen.kunyu, 4);
});

test("a network failure inside tick does not stop polling", async () => {
  const t = makePoller({ "/api/notifications/unread_count": () => { throw new Error("ECONNREFUSED"); } });
  let scheduled = null;
  t.p.schedule = (ms) => { scheduled = ms; };
  await t.p.tick();
  assert.strictEqual(t.states.at(-1).state, "offline");
  assert.strictEqual(scheduled, NORMAL_MS);
});
