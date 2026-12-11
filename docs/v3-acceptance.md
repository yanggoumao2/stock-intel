# v3 第一批验收

两部分：自动指标（看 `extra.validation`），以及 Kunyu 本人的 5 分钟任务。两部分都过才算第一批完成。
证据等级：自动指标只证明“输出合规、管线正常”；“小白看得懂”只以 Kunyu 的任务结果为准。

## 一、自动指标

### 字段含义（`Document(kind="brief").extra.validation`）
| 字段 | 含义 | 合格 |
|---|---|---|
| `schema_first_pass` | 模型第一次输出就通过 JSON schema 和 pydantic 校验 | 首过率 ≥95% |
| `retries` | 重试次数（0 或 1） | — |
| `dropped` | 被删掉的句子及原因（越界引用、含数字、命中禁止词…） | 看原因分布；同一原因反复出现就改 prompt |
| `cite_ok` | 留下的引用全部在 D1..Dn / 行情 / 财务之内 | 100% |
| `headline_has_digits` | 最终显示的一句话结论含数字 | 0%（必须为 false） |
| `tier1_covered` | 输入里的一级事件全部出现在 `structured.events` 里 | 100% |

另外检查 `structured.headline_source`：`fallback` 的比例要单独报告（模型失败率）；fallback 本身不算不合格，但比例 >10% 要查原因。

### 怎么跑
1. 在工作站对全部自选股连续生成简报（收盘后的定时任务，加上手动触发），样本至少 30 篇。部署和手动批量生成都需要 Kunyu 同意。
2. 只读统计（SQLite，库在 `$P/data/stock_intel.db`；只读打开，不写库）：
```bash
sqlite3 "file:$P/data/stock_intel.db?mode=ro" "
SELECT count(*) AS n,
  round(avg(json_extract(extra,'$.validation.schema_first_pass')),3)   AS first_pass,
  sum(json_extract(extra,'$.validation.cite_ok')=0)                   AS cite_bad,
  sum(json_extract(extra,'$.validation.headline_has_digits')=1)       AS headline_digits,
  sum(json_extract(extra,'$.validation.tier1_covered')=0)             AS tier1_missed,
  sum(json_extract(extra,'$.structured.headline_source')='fallback')  AS fallback
FROM documents
WHERE kind='brief' AND json_extract(extra,'$.validation') IS NOT NULL
  AND published_at >= '2026-12-12';"
# 被删句子的原因
sqlite3 "file:$P/data/stock_intel.db?mode=ro" "
SELECT d.value, count(*) FROM documents, json_each(json_extract(extra,'$.validation.dropped')) d
WHERE kind='brief' AND published_at >= '2026-12-12' GROUP BY 1 ORDER BY 2 DESC LIMIT 20;"
```
3. 另外人工抽查 5 篇：最终显示的文字（headline、events[].note、facts[].text）里有没有 v3-copy-rules.md 第二节的禁止词（用该文的 grep 正则检查导出的 JSON）。命中 0 条才算过。
4. 过期场景：挑一只日线落后的股票（或在测试库里构造），确认 `structured.stale=true`，页面显示“行情截至 X，可能不是最新”。
5. 未自选场景：对一只没加自选的股票点“生成简报”，应看到友好提示（见 copy-rules 空状态），不是英文报错，也不生成简报。

## 二、Kunyu 的 5 分钟任务单

**准备**（组长做）：自选里有 000547 航天发展、603602 纵横通信，再加一只美股或港股（建议 AAPL）；三只都已回填行情和公告，并在当天收盘后生成过新版简报。
**方式**：Kunyu 用手机 App（或手机浏览器）打开，每只股票计时 5 分钟，只看简报区域和它链接出去的内容，不看其他网站。组员在旁边只记录，不提示。

### 每只股票的三个问题（口头回答，组员记录原话）
1. 这只股票**最近发生了什么**？（说出至少一件具体事，并说出在哪里看到的）
2. 它最近**比大盘强还是弱**？现在的价格在近 3 个月里**偏高还是偏低**？
3. 如果你想盯着它，**会盯哪个价位或哪个日期**？请当场设一个提醒（设完后组员在提醒页确认已保存）。

### 勾选项（Kunyu 自己勾）
| # | 项目 | 000547 | 603602 | 美/港股 |
|---|---|---|---|---|
| 1 | 一句话结论看得懂，没有看不懂的词 | ☐ | ☐ | ☐ |
| 2 | 三张事实卡都看得懂（不懂的词点一下“?”就懂了也算） | ☐ | ☐ | ☐ |
| 3 | “发生了什么”里的事件我能说清是什么（必要时点了“这是什么？”） | ☐ | ☐ | ☐ |
| 4 | 没漏掉我知道的重大公告（漏了就写下是哪条） | ☐ | ☐ | ☐ |
| 5 | 能找到“行情截至哪天” | ☐ | ☐ | ☐ |
| 6 | 5 分钟内自己设好了一个价位或日期提醒 | ☐ | ☐ | ☐ |
| 7 | 页面上有没有哪句话让我觉得“它在叫我买或卖”（有就写下原句） | 无☐ / 有：____ | | |
| 8 | 最想加的一样东西：____ | | | |

### 通过标准
- 三只股票里，问题 1–3 至少答对两只（组员按简报内容判断），且勾选项 1–3、5、6 全部打勾。
- 第 7 项必须为“无”；有的话不论其他结果都算不通过，先改文案。
- 第 4 项漏了的公告记下来，交给 data 检查分级规则。
- 结果（原话、勾选、用时）写进项目记忆 `memory/projects/` 的 stock-intel 条目；这是“真实使用者结果”级证据；前面的自动指标只算“正式指标”级。

### 不在本次验收范围
预测准不准（简报不做预测，不能用涨跌对错来评）；第二批新数据；持仓、提问、推送。
