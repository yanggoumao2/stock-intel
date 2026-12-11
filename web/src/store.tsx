import { createContext, useContext } from "react";
import type { Me, WatchQuote, WatchRow } from "./api";

export type AppState = {
  me: Me;
  watch: WatchRow[];
  /** null while loading; falls back to [] when /api/watchlist/quotes is unavailable */
  quotes: WatchQuote[] | null;
  unread: number;
  reloadWatch: () => void;
  reloadUnread: () => void;
  logout: () => void;
};

export const AppCtx = createContext<AppState | null>(null);

export function useApp(): AppState {
  const s = useContext(AppCtx);
  if (!s) throw new Error("AppCtx missing");
  return s;
}

/** True when the page runs inside the Capacitor Android shell. */
export const inApp = typeof window !== "undefined" &&
  (Boolean((window as unknown as { Capacitor?: { isNativePlatform?: () => boolean } }).Capacitor?.isNativePlatform?.()) ||
    /StockIntelApp/i.test(navigator.userAgent));

export const isCN = (market: string) => ["SH", "SZ", "BJ"].includes(market);
