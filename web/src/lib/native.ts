/**
 * Bridges to the Capacitor Android shell (mobile/). Everything here is a no-op in a
 * normal browser: the plugins only exist when the page runs inside the app's WebView.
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

function plugins(): Plugins {
  return (window as unknown as { Capacitor?: { Plugins?: Plugins } }).Capacitor?.Plugins ?? {};
}

export const canSwitchServer = () => Boolean(plugins().ServerConfig);

/** Forget the saved server address; the app returns to its setup page. */
export function switchServer() {
  plugins().ServerConfig?.reset();
}

const SEEN_KEY = "stockintel.notified-max-id";

/**
 * Inside the app: whenever the unread count changes, show a system notification for each
 * unread site notification not shown before (tracked by highest id), and open the stock
 * (or the alerts page) when one is tapped.
 */
export function useNativeNotifications(unread: number) {
  const nav = useNavigate();
  const ready = useRef<Promise<boolean> | null>(null);

  useEffect(() => {
    const ln = plugins().LocalNotifications;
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
    const ln = plugins().LocalNotifications;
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
