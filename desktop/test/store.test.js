"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { Store, MAX_RECENT } = require("../src/store");

test("recent servers: most recent first, unique, capped; settings survive a restart", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "si-store-"));
  const s = new Store(dir);
  for (let i = 0; i < 7; i++) s.useServer(`https://s${i}.example`);
  s.useServer("https://s3.example");
  assert.strictEqual(s.get("recent").length, MAX_RECENT);
  assert.strictEqual(s.get("recent")[0], "https://s3.example");
  s.setSeen("https://s3.example", "kunyu", 42);
  const again = new Store(dir);
  assert.strictEqual(again.get("server"), "https://s3.example");
  assert.strictEqual(again.seenFor("https://s3.example", "kunyu"), 42);
  assert.strictEqual(again.seenFor("https://s4.example", "kunyu"), null);
  fs.rmSync(dir, { recursive: true });
});

test("a corrupt settings file does not crash the app", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "si-store-"));
  fs.writeFileSync(path.join(dir, "state.json"), "{not json");
  const s = new Store(dir);
  assert.strictEqual(s.get("server"), null);
  assert.deepStrictEqual(s.get("recent"), []);
  fs.rmSync(dir, { recursive: true });
});
