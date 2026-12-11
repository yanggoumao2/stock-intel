import type { AlertKind } from "../api";

/** The backend compares change_pct_below as `change_pct <= threshold`, so "跌 5% 以上" must be stored as -5.
 * Users always type a positive size; these two helpers convert at the form boundary. */
export function toStored(kind: AlertKind, typed: number): number {
  return kind === "change_pct_below" ? -Math.abs(typed) : typed;
}

export function toTyped(kind: AlertKind, stored: number): number {
  return kind === "change_pct_below" ? Math.abs(stored) : stored;
}

/** Plain-language condition for lists and confirmations. */
export function conditionText(kind: AlertKind, threshold: number | null): string {
  switch (kind) {
    case "price_above": return `价格涨到 ${threshold} 或以上`;
    case "price_below": return `价格跌到 ${threshold} 或以下`;
    case "change_pct_above": return `当天涨幅达到 ${threshold}% 或以上`;
    case "change_pct_below":
      // older rules saved before this form existed may hold a positive number; show what the backend really checks
      return threshold != null && threshold > 0 ? `当天涨跌幅低于 +${threshold}%（旧规则，几乎每天都会触发，建议删除重设）`
        : `当天跌幅达到 ${Math.abs(threshold ?? 0)}% 或以上`;
    case "new_announcement": return "有新公告";
  }
}
