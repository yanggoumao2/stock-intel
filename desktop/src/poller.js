"use strict";
/**
 * Background alert checks run by the main process: the page's own polling stops while the
 * window is hidden (usePoll skips when document.visibilityState is "hidden"), so the shell
 * asks the server itself and shows Windows notifications. Pure logic is exported for tests;
 * network, notifications and storage are injected.
 */

const NORMAL_MS = 60_000;
const LOGGED_OUT_MS = 5 * 60_000;
const FIRST_RUN_MAX = 3; // first time for a server+user: show only the newest few, not a backlog

/** Unread notifications newer than `seen`, oldest first. With no record yet, only the newest few. */
function pickFresh(notes, seen) {
  const sorted = [...notes].sort((a, b) => a.id - b.id);
  if (seen == null) return sorted.slice(-FIRST_RUN_MAX);
  return sorted.filter((n) => n.id > seen);
}

/** Path inside the site that a notification should open. */
function notePath(n) {
  return n.symbol ? `/s/${encodeURIComponent(n.symbol)}` : "/alerts";
}

/** Compare dotted versions numerically; returns 1 if a > b, -1 if a < b, 0 if equal. */
function compareVersions(a, b) {
  const pa = String(a).split(/[.+-]/).map((x) => parseInt(x, 10) || 0);
  const pb = String(b).split(/[.+-]/).map((x) => parseInt(x, 10) || 0);
  for (let i = 0; i < Math.max(pa.length, pb.length, 3); i++) {
    const d = (pa[i] || 0) - (pb[i] || 0);
    if (d) return d > 0 ? 1 : -1;
  }
  return 0;
}

class Poller {
  /**
   * @param deps.getJson(path) -> Promise<{status, body}> request to the configured server with its cookie
   * @param deps.notify(note, path) shows one system notification
   * @param deps.onState({ state: "ok"|"loggedOut"|"offline", unread }) updates tray / taskbar
   * @param deps.loadSeen(key) / deps.saveSeen(key, id) persist the highest notified id
   */
  constructor(deps) {
    this.d = deps;
    this.timer = null;
    this.running = false;
    this.lastCount = -1;
    this.state = "unknown";
  }

  start() { this.stopped = false; this.schedule(0); }

  stop() { this.stopped = true; clearTimeout(this.timer); this.timer = null; }

  /** Check now (after login, marking read, or showing the window). */
  poke() { if (!this.stopped) this.schedule(0); }

  schedule(ms) {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.tick(), ms);
  }

  async tick() {
    if (this.running) { this.schedule(1000); return; }
    this.running = true;
    let next = NORMAL_MS;
    try {
      next = await this.check();
    } catch {
      this.setState("offline", this.lastCount < 0 ? 0 : this.lastCount);
    } finally {
      this.running = false;
      if (!this.stopped) this.schedule(next);
    }
  }

  setState(state, unread) {
    this.state = state;
    this.d.onState({ state, unread });
  }

  /** One round; returns the delay before the next. */
  async check() {
    const r = await this.d.getJson("/api/notifications/unread_count");
    if (r.status === 401 || r.status === 403) {
      this.lastCount = -1;
      this.setState("loggedOut", 0);
      return LOGGED_OUT_MS;
    }
    if (r.status !== 200 || typeof r.body?.count !== "number") {
      this.setState("offline", Math.max(this.lastCount, 0));
      return NORMAL_MS;
    }
    const count = r.body.count;
    if (count > 0 && count !== this.lastCount) await this.notifyNew();
    this.lastCount = count;
    this.setState("ok", count);
    return NORMAL_MS;
  }

  async notifyNew() {
    const me = await this.d.getJson("/api/me");
    if (me.status !== 200 || !me.body?.username) return;
    const list = await this.d.getJson("/api/notifications?unread_only=true&limit=20");
    if (list.status !== 200 || !Array.isArray(list.body)) return;
    const key = me.body.username;
    const fresh = pickFresh(list.body, this.d.loadSeen(key));
    if (fresh.length === 0) return;
    this.d.saveSeen(key, fresh[fresh.length - 1].id);
    for (const n of fresh) this.d.notify(n, notePath(n));
  }
}

module.exports = { Poller, pickFresh, notePath, compareVersions, NORMAL_MS, LOGGED_OUT_MS };
