/**
 * One bridge for every place the site runs: a normal browser, the Android app (Capacitor,
 * mobile/) and the Windows app (Electron, desktop/). The rest of the site only calls
 * `shell()` and the hooks below; in a normal browser everything here is a no-op.
 *
 * Who shows system notifications differs: in the Android app the page does it (the app has
 * no push service, so only while it is open); in the Windows app the shell's main process
 * polls in the background and the page must not notify as well, or every alert shows twice.
 */
import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";

type Listener = { remove: () => void };
type LocalNotifications = {
  checkPermissions: () => Promise<{ display: string }>;
  requestPermissions: () => Promise<{ display: string }>;
  schedule: (o: { notifications: unknown[] }) => Promise<unknown>;
  addListener: (ev: string, cb: (e: { notification: { extra?: { path?: string } } }) => void) => Promise<Listener> | Listener;
};
type ServerConfig = { reset: () => Promise<void>; get: () => Promise<{ url: string }> };
type Plugins = { LocalNotifications?: LocalNotifications; ServerConfig?: ServerConfig };

/** What desktop/src/preload.js exposes on the configured server's pages. */
export type DesktopBridge = {
  kind: "desktop";
  version: string;
  server: string;
  canSwitchServer: boolean;
  notifications: "shell";
  switchServer: () => void;
  poke: () => void;
  openExternal: (url: string) => void;
  updateInfo: () => Promise<UpdateInfo | null>;
  onNavigate: (cb: (path: string) => void) => () => void;
};

export type UpdateInfo = { current: string; latest: string; url: string | null; newer: boolean };

export type Shell = {
  kind: "browser" | "android" | "desktop";
  /** Shell version, e.g. "0.1.0"; empty when unknown. */
  version: string;
  canSwitchServer: boolean;
  switchServer: () => void;
  /** "page": this page shows system notifications; "shell": the app does; "none": nobody. */
  notifications: "none" | "page" | "shell";
  /** Ask the shell to re-check unread alerts now (after login or marking read). */
  poke: () => void;
  /** Called with a site path when the shell wants the page to go somewhere (notification click). */
  onNavigate: (cb: (path: string) => void) => () => void;
  /** Open a link in the system browser (falls back to a new tab). */
  openExternal: (url: string) => void;
  /** Newer shell version available for download, or null. */
  updateInfo: () => Promise<UpdateInfo | null>;
};

type Win = {
  StockIntelDesktop?: DesktopBridge;
  Capacitor?: { Plugins?: Plugins };
  navigator?: { userAgent?: string };
  open?: (url: string, target?: string, features?: string) => unknown;
};

const noop = () => undefined;
const noUnsub = () => noop;
const noUpdate = () => Promise.resolve(null);

function currentWindow(): Win {
  return typeof window === "undefined" ? {} : (window as unknown as Win);
}

function capacitorPlugins(w: Win): Plugins {
  return w.Capacitor?.Plugins ?? {};
}

/** Detect where the page runs. Pass a window-like object in tests. */
export function shell(w: Win = currentWindow()): Shell {
  const openInTab = (url: string) => { w.open?.(url, "_blank", "noopener"); };
  const d = w.StockIntelDesktop;
  if (d && d.kind === "desktop") {
    return {
      kind: "desktop",
      version: d.version || "",
      canSwitchServer: Boolean(d.canSwitchServer),
      switchServer: () => d.switchServer(),
      notifications: "shell",
      poke: () => d.poke(),
      onNavigate: (cb) => d.onNavigate(cb),
      openExternal: (url) => d.openExternal(url),
      updateInfo: () => d.updateInfo().catch(() => null),
    };
  }
  const p = capacitorPlugins(w);
  if (p.ServerConfig || p.LocalNotifications) {
    const ua = w.navigator?.userAgent ?? "";
    return {
      kind: "android",
      version: /StockIntelApp\/([\w.]+)/.exec(ua)?.[1] ?? "",
      canSwitchServer: Boolean(p.ServerConfig),
      switchServer: () => { p.ServerConfig?.reset(); },
      notifications: p.LocalNotifications ? "page" : "none",
      poke: noop,
      onNavigate: noUnsub,
      openExternal: openInTab,
      updateInfo: noUpdate,
    };
  }
  return {
    kind: "browser", version: "", canSwitchServer: false, switchServer: noop, notifications: "none",
    poke: noop, onNavigate: noUnsub, openExternal: openInTab, updateInfo: noUpdate,
  };
}

export const canSwitchServer = () => shell().canSwitchServer;

/** Forget / change the server address; the app returns to its setup page. */
export function switchServer() {
  shell().switchServer();
}

const SEEN_KEY = "stockintel.notified-max-id";

/**
 * Alerts as system notifications, whichever shell the page runs in:
 * - Windows app: tell the shell when the unread count changes (so its tray and badge update
 *   at once) and follow its "open this page" requests from notification clicks;
 * - Android app: show a notification for each unread alert not shown before (tracked by
 *   highest id) and open the stock (or the alerts page) when one is tapped.
 */
export function useNativeNotifications(unread: number) {
  const nav = useNavigate();
  const ready = useRef<Promise<boolean> | null>(null);

  // Windows app
  useEffect(() => {
    const s = shell();
    if (s.notifications !== "shell") return;
    return s.onNavigate((path) => nav(path));
  }, [nav]);

  useEffect(() => {
    const s = shell();
    if (s.notifications === "shell") s.poke();
  }, [unread]);

  // Android app
  useEffect(() => {
    if (shell().notifications !== "page") return;
    const ln = capacitorPlugins(currentWindow()).LocalNotifications;
    if (!ln) return;
    let sub: Listener | undefined;
    let gone = false;
    // The plugin injected by the app shell returns the handle directly, while @capacitor/core
    // returns a Promise: accept both, and never let a notification problem break the page.
    try {
      Promise.resolve(ln.addListener("localNotificationActionPerformed",
                                     (e) => nav(e.notification.extra?.path || "/alerts")))
        .then((l) => { if (gone) l?.remove?.(); else sub = l; })
        .catch(() => undefined);
    } catch {
      return;
    }
    return () => { gone = true; try { sub?.remove?.(); } catch { /* ignore */ } };
  }, [nav]);

  useEffect(() => {
    if (shell().notifications !== "page") return;
    const ln = capacitorPlugins(currentWindow()).LocalNotifications;
    if (!ln || unread <= 0) return;
    ready.current ??= Promise.resolve()
      .then(() => ln.checkPermissions())
      .then((p) => (p.display === "granted" ? p : ln.requestPermissions()))
      .then((p) => p.display === "granted")
      .catch(() => false);
    let cancelled = false;
    (async () => {
      if (!(await ready.current)) return;
      const notes = await api.notifications(true, 20);
      const seen = Number(localStorage.getItem(SEEN_KEY) || 0);
      const fresh = notes.filter((n) => n.id > seen).sort((a, b) => a.id - b.id);
      if (cancelled || fresh.length === 0) return;
      localStorage.setItem(SEEN_KEY, String(fresh[fresh.length - 1].id));
      await ln.schedule({
        notifications: fresh.map((n) => ({
          id: n.id % 2147483647,
          title: n.title,
          body: n.body,
          extra: { path: n.symbol ? `/s/${n.symbol}` : "/alerts" },
        })),
      });
    })().catch(() => undefined);
    return () => { cancelled = true; };
  }, [unread]);
}
