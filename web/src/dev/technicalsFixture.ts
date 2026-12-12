/** Dev/test-only sample of GET /api/securities/{raw}/technicals (made-up numbers, NOT market data).
 * Shape, labels and values/params keys follow the backend as implemented (reader: technicals.py; data: tail.py).
 * Variants: tech (normal) | tech-short (fewer than 120 bars) | tech-stale | tech-approx (5-minute fallback) | tech-notail */
const QUOTES = {
  green: "绿柱开始缩买，红柱开始缩卖",
  redLong: "红柱拉得有几天较长了就卖，不等缩，卖就提前点",
  activity: "活跃度看两个，一是振幅变大，二是量比前面平均有放大，一段时间同时出现这2个现象，说明活跃度开始增大",
  lt10: "maCd 可以买时，如果一红指标小于10，是标准介入信号",
};
const SHORT = "只有 64 天行情，少于计算 MACD 需要的 120 天";

export function technicalsFixture(variant = "tech"): Record<string, unknown> {
  const short = variant === "tech-short";
  const ins = (k: string) => (short ? "insufficient" : k);
  const base = {
    symbol: "600519.SH", as_of: "2026-12-11", stale: variant === "tech-stale", bars_used: short ? 64 : 640,
    source: "新浪日线（前复权）", origin: "长辈转述的看盘规则（个人经验，未经验证）",
    macd: short ? null : { dif: 1.23, dea: 1.1, hist: 0.26, hist_prev: 0.31, streak: { color: "red", days: 5 } },
    rules: [
      { key: "green_shrink", label: "绿柱开始缩短", status: ins("not_met"), detail: short ? SHORT : "现在是红柱，不适用",
        formula: "MACD 柱 = 2 ×（DIF − DEA），DIF = 12 日 EMA − 26 日 EMA，DEA = DIF 的 9 日 EMA。条件：之前至少连续 3 天绿柱，今天的绿柱比昨天短。",
        quote: QUOTES.green, alert_kind: "macd_green_shrink",
        values: short ? {} : { hist: 0.26, hist_prev: 0.31, green_days_before: 0, shrink_days: 0 }, params: short ? {} : { min_green_days: 3 } },
      { key: "red_shrink", label: "红柱开始缩短", status: ins("met"), detail: short ? SHORT : "连续 5 天红柱后，今天红柱由 0.31 缩到 0.26",
        formula: "今天是红柱，且今天的红柱比昨天短、昨天不比前天短（今天是第一天变短）。",
        quote: QUOTES.green, alert_kind: "macd_red_shrink",
        values: short ? {} : { hist: 0.26, hist_prev: 0.31, red_days: 5, shrink_days: 1 }, params: {} },
      { key: "red_long", label: "红柱已连续较长，且变长的速度放慢", status: ins("not_met"),
        detail: short ? SHORT : "已连续 5 天红柱，今天红柱不短于近120日红柱里的 62%，不算“较长”",
        formula: "同时满足：至少连续 4 天红柱；今天红柱不短于近 120 个交易日里 80% 的红柱；红柱还在变长，但今天变长的幅度比昨天小。",
        quote: QUOTES.redLong, alert_kind: "macd_red_long",
        values: short ? {} : { hist: 0.26, red_days: 5, red_samples: 58, long_share: 0.62, growth: -0.05, growth_prev: 0.04 },
        params: short ? {} : { min_red_days: 4, long_lookback: 120, long_frac: 0.8, require_slowdown: true } },
      { key: "activity_up", label: "振幅和成交量同时变大", status: ins("met"),
        detail: short ? "行情天数不够，或缺少成交量" : "近5日平均振幅是前20日的 1.59 倍，平均成交量是前20日的 1.70 倍，已连续 2 天",
        formula: "近 5 日平均振幅 ÷ 前 20 日平均振幅 ≥ 1.5，并且近 5 日平均成交量 ÷ 前 20 日平均成交量 ≥ 1.5（前 20 日不含近 5 日），只在刚出现的 3 天内算。振幅 =（最高 − 最低）÷ 昨收。",
        quote: QUOTES.activity, alert_kind: "activity_up",
        values: short ? {} : { amp_ratio_5_20: 1.59, vol_ratio_5_20: 1.7, days_in_row: 2 },
        params: { act_recent: 5, act_base: 20, amp_ratio: 1.5, vol_ratio: 1.5, act_max_days: 3 } },
      { key: "first_red_lt10", label: "“一红指标小于10”（含义待长辈确认）", status: "pending",
        detail: "原话里的“指标小于10”指哪个数还没问清楚，暂不检查", formula: "待长辈确认后再定。",
        quote: QUOTES.lt10, alert_kind: null, values: {}, params: {} },
    ],
    activity: short ? { amp_5d_avg: 5.1, amp_20d_avg: null, amp_ratio_5_20: null, vol_ratio_5_20: null, amp_ge7_days_5: 2, turnover_5d_avg: null }
      : { amp_5d_avg: 5.1, amp_20d_avg: 3.2, amp_ratio_5_20: 1.59, vol_ratio_5_20: 1.7, amp_ge7_days_5: 2, turnover_5d_avg: null },
    tail: { date: "2026-12-11", window: "14:30-14:57", method: "bill", net_active: 12345678.0, net_ratio: 0.12,
      net_active_big: -2345678.0, big_threshold: 200000, buy: 57600000, sell: 45254322, total: 102854322, auction_amt: 31200000,
      note: "按新浪成交明细的买卖方向推算，约 3 秒合并一条，不是主力资金；14:57 以后的收盘集合竞价没有买卖方向，不计入" } as Record<string, unknown> | null,
  };
  if (variant === "tech-approx") base.tail = { date: "2026-12-11", window: "14:30-15:00", method: "5m_approx", net_active: null, net_ratio: null,
    net_active_big: null, big_threshold: null, buy: null, sell: null, total: 123400000, auction_amt: null, share_of_day: 0.18, price_change_pct: 1.2,
    note: "当天没有成交明细，只能用 5 分钟线看尾盘半小时的成交额和涨跌，分不出主动买卖，所以不给买卖差；不是主力资金" };
  if (variant === "tech-notail") base.tail = null;
  return base;
}
