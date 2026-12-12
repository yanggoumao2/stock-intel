"use strict";
/** Small JSON settings file in the app's user-data folder (written atomically). */
const fs = require("fs");
const path = require("path");

const MAX_RECENT = 5;

const DEFAULTS = {
  server: null,          // current origin, e.g. "https://example.com"
  recent: [],            // up to 5 origins, most recent first
  window: null,          // { x, y, width, height, maximized }
  zoom: 1,
  seen: {},              // "origin|username" -> highest notified id
  closeHintShown: false,
  updateNotified: null,  // last shell version we told the user about
};

class Store {
  constructor(dir) {
    this.file = path.join(dir, "state.json");
    this.data = { ...DEFAULTS };
    try {
      const raw = JSON.parse(fs.readFileSync(this.file, "utf8"));
      if (raw && typeof raw === "object") this.data = { ...DEFAULTS, ...raw };
    } catch { /* first run or unreadable: start fresh */ }
    if (!Array.isArray(this.data.recent)) this.data.recent = [];
    if (!this.data.seen || typeof this.data.seen !== "object") this.data.seen = {};
  }

  get(key) { return this.data[key]; }

  set(key, value) { this.data[key] = value; this.save(); }

  /** Make `origin` current and move it to the front of the recent list. */
  useServer(origin) {
    this.data.server = origin;
    this.data.recent = [origin, ...this.data.recent.filter((o) => o !== origin)].slice(0, MAX_RECENT);
    this.save();
  }

  forgetRecent(origin) {
    this.data.recent = this.data.recent.filter((o) => o !== origin);
    this.save();
  }

  seenFor(origin, user) {
    const v = this.data.seen[`${origin}|${user}`];
    return typeof v === "number" ? v : null;
  }

  setSeen(origin, user, id) {
    this.data.seen[`${origin}|${user}`] = id;
    this.save();
  }

  save() {
    try {
      fs.mkdirSync(path.dirname(this.file), { recursive: true });
      const tmp = this.file + ".tmp";
      fs.writeFileSync(tmp, JSON.stringify(this.data, null, 2));
      fs.renameSync(tmp, this.file);
    } catch { /* a settings write failure must never crash the app */ }
  }
}

module.exports = { Store, MAX_RECENT };
