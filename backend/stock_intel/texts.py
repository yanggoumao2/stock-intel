"""All user-facing Chinese copy produced by the backend for the structured brief (v3).

Kept in one module so the wording can be reviewed in one place (risk reviews it against docs/v3-copy-rules.md).
Rules for this file: describe facts only; never say buy/sell/hold, target price, support/resistance or stop-loss;
the headline fallback contains no digits.
"""

# ---------- shared ----------
STALE = "行情截至 {as_of}，非最新（最近交易日 {expected}）"
AS_OF = "行情截至 {as_of}"

# ---------- fact: relative to the market (rel_20d) ----------
REL_BAND = {"strong": "比大盘强", "weak": "比大盘弱", "similar": "和大盘差不多"}
REL_TEXT = "近20日{stock_dir} {stock_abs}%，同期{bench}{bench_dir} {bench_abs}%，{band}"
REL_DETAIL = "个股近20日涨跌幅 − 同期{bench}涨跌幅；高于 +5 个百分点为比大盘强，低于 −5 为比大盘弱。"

# ---------- fact: volume vs. the 20-day average ----------
VOL_BAND = {"very_low": "明显比平时少", "low": "比平时少", "normal": "和平时差不多",
            "high": "比平时多", "very_high": "明显比平时多"}
VOL_TEXT = "成交量是近20日平均的 {ratio} 倍（{band}）"
VOL_DETAIL = "最新成交量 ÷ 前20日平均成交量；分档 0.5 / 0.7 / 1.3 / 2 倍。"

# ---------- fact: position in the 60-day range ----------
RANGE_TEXT = "股价位于近3个月区间的 {pos}%"
RANGE_NARROW_TEXT = "近3个月窄幅波动（区间宽 {width}%）"
RANGE_DETAIL = "（收盘价 − 近60日最低价）÷（最高价 − 最低价），前复权；区间宽度小于 10% 记为窄幅波动。"

# glossary keys the frontend resolves (web/src/content/glossary.json)
TERM = {"rel_20d": "rel_20d", "volume": "volume", "range_60d": "range_60d"}

# ---------- financials (finsummary.plain_facts) ----------
FIN_YOY = "{label} {cur}，比上年同期{word} {pct}%"
FIN_VS_PREV = "{label} {cur}，上年同期 {prev}"
FIN_NO_PREV = "{label} {cur}（没有找到上年同期数据）"
FIN_UP, FIN_DOWN = "增长", "下降"
FIN_FLAT = "{label} {cur}，和上年同期基本持平"
FIN_STILL_LOSS, FIN_TURN_LOSS, FIN_TURN_PROFIT = "仍亏损", "由盈利转为亏损", "由亏损转为盈利"

# ---------- key levels ----------
LEVEL_LOW = "近60日最低"
LEVEL_HIGH = "近60日最高"

# ---------- headline fallback (no digits, no advice) ----------
FALLBACK_REL = {"strong": "近一个月走势比大盘强", "weak": "近一个月走势比大盘弱", "similar": "近一个月走势和大盘差不多"}
FALLBACK_VOL = {"very_low": "成交明显比平时少", "low": "成交比平时少", "normal": "成交和平时差不多",
                "high": "成交比平时多", "very_high": "成交明显比平时多"}
FALLBACK_REV = {1: "{label}比上年同期增长", -1: "{label}比上年同期下降"}
FALLBACK_LOSS = "最近一期财报显示亏损"  # based on 归母净利润 < 0 (not the deducted figure)
FALLBACK_EVENTS = "近期有重要公告"
FALLBACK_NO_EVENTS = "近期没有找到重要公告"
FALLBACK_NO_DATA = "暂无足够行情数据"

# ---------- events ----------
TAG_TEXT = {"good": "利好", "bad": "利空", "none": "未分类"}
ROUTINE = "另有 {n} 条例行公告"

# ---------- gaps ("资料不足说明") ----------
GAP_NO_BARS = "暂无行情数据"
GAP_NO_BENCH = "没有{bench}数据，无法和大盘比较"
GAP_NO_EVENTS = "近90天没有找到重要公告"
GAP_NO_RESEARCH = "近半年没有找到研报"
GAP_NO_OWN_NEWS = "近30天没有点名该公司的新闻"
GAP_NO_FIN = "没有找到财务数据"

# ---------- API messages ----------
LLM_DOWN = "本地模型暂时不可用，请稍后再试"
NOT_WATCHED = "还没加自选，加自选后稍后再生成简报"

# ---------- alert notifications (alerts.py) ----------
ALERT_PRICE_ABOVE = "{who} 最新价 {last}，到了你设的 {threshold} 或以上"
ALERT_PRICE_BELOW = "{who} 最新价 {last}，到了你设的 {threshold} 或以下"
ALERT_UP = "{who} 当天涨了 {chg}%，超过你设的 {threshold}%"
ALERT_DOWN = "{who} 当天跌了 {chg}%，超过你设的 {threshold}%"
# change_pct_below rules saved with a positive number before v3 fire almost daily; not migrated, the text just
# states what happened and what was checked
ALERT_LEGACY_BELOW = "{who} 当天{move}，满足你设的旧条件（涨跌幅低于 +{threshold}%）"
ALERT_BODY = "最新价 {last}（{pct}），行情时间 {ts}"

# ---------- words the model must not use (docs/v3-copy-rules.md section 2) ----------
# Listed in the system prompt and checked on the model output; a hit fails the headline (-> retry, then fallback)
# or drops the event note, and is recorded in extra.validation.dropped. Single characters like 贵 are not listed
# because they occur in names (贵州茅台); "持有" only as advice.
BANNED_WORDS = (
    "买入", "卖出", "加仓", "减仓", "建仓", "清仓", "建议持有", "继续持有", "上车", "下车", "抄底", "逃顶", "低吸",
    "高抛", "追涨", "止盈", "止损", "割肉", "补仓",
    "支撑", "压力位", "阻力位", "目标价", "合理价", "安全边际", "突破", "破位", "跌破",
    "看多", "看空", "看涨", "看跌", "利好兑现", "有望", "预计上涨", "预计下跌", "反弹在即", "见底", "见顶", "拐点",
    "机会", "风险释放",
    "便宜", "偏贵", "低估", "高估", "值得", "优质", "强烈", "偏热", "偏冷", "危险",
    "推荐", "建议", "重点关注", "信号", "评分", "胜率", "准确率", "综合评级", "诊股", "大概率",
    "量比", "换手", "放量", "缩量", "分位", "反弹", "阻力",
    # position judgements (copy rules: no "接近高点/低点"; dry run 2026-12-11 produced "处于低位区间")
    "低位", "高位", "底部", "顶部", "接近高点", "接近低点",
)
PREDICT_PATTERN = r"(将|会|有望|可能|预计)\S{0,4}(上涨|下跌|反弹|回落|走高|走低|上行|下行)"
ADVICE_PATTERN = r"(可以|可|应该|应当|宜|不妨|最好|赶紧|及时)\S{0,3}(买|卖|持有|入手|离场|出手)"

# ---------- technicals (technicals.py / indicators.py, 2026-12-12) ----------
# Fact cards for the brief: numbers and phenomena only. Rule states (indicators.py) never reach the model.
TECH_COLOR = {"red": "红柱", "green": "绿柱"}
TECH_MACD_TEXT = "MACD 柱：{color}已连续 {days} 天，今天 {hist}，前一天 {prev}（{cmp}）"
TECH_MACD_DETAIL = ("MACD(12,26,9)：DIF = 12日指数平均 − 26日指数平均，DEA = DIF 的 9日指数平均，柱 = 2×(DIF−DEA)。"
                    "柱大于 0 为红柱，小于 0 为绿柱。")
TECH_ACT_TEXT = ("近5日平均振幅 {amp5}%，是之前20日平均（{amp20}%）的 {ax} 倍；"
                 "近5日平均成交量是之前20日平均的 {vx} 倍")
TECH_ACT_DETAIL = "振幅 =（最高价 − 最低价）÷ 前一天收盘价；倍数 = 近5日平均 ÷ 之前20日平均。"
TECH_TAIL_TEXT = "{date} 尾盘（{window}）{side} {amt}{ratio}"
TECH_TAIL_DETAIL = "按新浪成交明细的主动买卖方向统计（约 3 秒一条），不含 14:57 后的收盘集合竞价。"
TECH_TAIL_DETAIL_5M = "按 5 分钟线统计尾盘半小时成交额和价格变化（含收盘集合竞价），无买卖方向。"
TECH_TAIL_5M_TOTAL = "{date} 尾盘半小时（{window}）成交 {amt}"
TECH_TAIL_5M_SHARE = "占全天 {share}%"
TECH_TAIL_5M_PCT = "这半小时价格{dir} {pct}"
TECH_TAIL_5M_TAG = "（5分钟线估算）"

# ---------- rule alerts (alerts.evaluate_rules) ----------
ALERT_RULE_TITLE = "{who}：{label}"
ALERT_RULE_BODY = "{detail}。行情截至 {as_of}"
