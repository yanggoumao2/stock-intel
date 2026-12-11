"""Rule-based grading and tagging of documents for the structured brief (v3).

tier 1 = important (goes to "发生了什么"), tier 2 = other, tier 3 = routine (only counted).
tag good/bad is "通常被视为利好/利空" by announcement type and title keywords; anything unmatched is "none"
(shown as "未分类"). The language model never assigns tags.

Rules are checked in order and the first match wins, so exclusions (e.g. "回购注销" before "回购") come first.
"""
from dataclasses import dataclass

from . import texts


@dataclass(frozen=True)
class Rule:
    id: str
    tier: int
    tag: str  # good / bad / none
    explainer: str | None  # key of one of the 8 frontend explainer cards
    any_of: tuple[str, ...]  # title must contain one of these
    none_of: tuple[str, ...] = ()  # ... and none of these
    all_of: tuple[str, ...] = ()  # ... and all of these
    also_any: tuple[str, ...] = ()  # ... and at least one of these (a second keyword group)
    desc: str = ""  # shown behind the "?" next to the tag


@dataclass(frozen=True)
class Grade:
    tier: int
    tag: str
    explainer: str | None
    rule_id: str
    rule: str  # human-readable rule description


def _r(*a, **k) -> Rule:
    return Rule(*a, **k)


# A-share announcements (title based). Order matters: first match wins.
CN_RULES: tuple[Rule, ...] = (
    # --- documents that merely accompany something else, governance and financing paperwork ---
    _r("routine", 3, "none", None,
       ("法律意见书", "核查意见", "会议资料", "会议材料", "章程", "议事规则", "管理制度", "工作制度", "实施细则",
        "工作细则", "制度", "英文版", "摘要", "独立董事", "提名人声明", "候选人声明", "述职报告", "审计报告",
        "内部控制", "社会责任", "可持续发展报告", "ESG", "鉴证报告", "专项说明", "持续督导", "股东大会", "股东会",
        "董事会决议", "监事会决议", "会议决议", "审计委员会", "薪酬与考核",
        "前十名股东", "前十名无限售", "投资者关系活动", "投资者关系管理", "中期票据", "公司债", "受托管理事务",
        "债券持有人会议", "委托理财", "现金管理", "闲置自有资金", "闲置募集资金", "授信额度", "募集资金专户",
        "三方监管协议", "四方监管协议", "H股公告", "翌日披露", "内幕信息知情人", "自查报告", "独立财务顾问报告",
        "财务顾问核查", "评估报告", "转股", "回售", "赎回",
        # documents written by intermediaries (accountants, lawyers, sponsors) about the company
        "(特殊普通合伙)", "（特殊普通合伙）", "律师事务所", "证券股份有限公司关于", "承销保荐有限责任公司关于"),
       desc="例行公告，只计数"),
    # --- regulators (before periodic reports: "年报问询函" is a letter, not a report) ---
    _r("wenxun_reply", 1, "none", "wenxun", ("问询函", "关注函", "监管函", "监管工作函"), all_of=("回复",),
       desc="对交易所问询的回复：内容各异，不分类"),
    _r("wenxun", 1, "bad", "wenxun", ("问询函", "关注函", "监管函", "监管工作函"),
       desc="收到交易所问询函/关注函，通常被视为利空"),
    _r("lian", 1, "bad", "lian", ("立案",), desc="被证监会立案调查，通常被视为利空"),
    _r("chufa", 1, "bad", None, ("行政处罚", "处罚决定", "警示函", "纪律处分", "公开谴责"),
       desc="收到处罚或监管措施，通常被视为利空"),
    _r("delist", 1, "bad", None, ("退市风险", "终止上市", "其他风险警示"), desc="退市或风险警示，通常被视为利空"),
    # --- other important, direction depends on content ---
    _r("susong", 1, "none", None, ("诉讼", "仲裁"), desc="诉讼或仲裁：影响取决于具体内容，不分类"),
    _r("pochan", 1, "none", None, ("破产", "重整"), desc="公司或子公司破产、重整：不分类，内容见原文"),
    _r("kuaiji_staff", 2, "none", None, ("会计师事务所", "审计机构", "会计师"),
       also_any=("项目合伙人", "复核", "签字"), desc="审计机构内部人员变动，不分类"),
    _r("kuaiji", 1, "none", None, ("会计师事务所", "审计机构"), also_any=("变更", "改聘"),
       desc="更换会计师事务所：不分类，原因见原文"),
    _r("chazuo", 1, "none", None, ("会计差错更正",), desc="更正以前的财务数据：不分类，内容见原文"),
    _r("dingzeng", 1, "none", None, ("向特定对象发行", "非公开发行"),
       also_any=("预案", "同意注册", "批复", "审核意见", "审核通过", "终止"),
       none_of=("募集说明书", "保荐书", "修订", "提示性"), desc="定向增发的方案或审批结果：不分类"),
    _r("dingzeng_doc", 3, "none", None, ("向特定对象发行", "非公开发行"), desc="定向增发的申报文件，只计数"),
    _r("huopi", 1, "none", None, ("药品注册证书", "注册证书", "获得批准", "获批", "临床试验", "医疗器械注册"),
       desc="药品或产品获得批准：不分类"),
    # --- results (direction from title words, see grade_cn_announcement) ---
    _r("yjyg", 1, "none", "yjyg", ("业绩预告", "业绩预增", "业绩预盈", "业绩预亏", "业绩预减", "业绩预警"),
       desc="业绩预告"),
    _r("yjkb", 1, "none", "yjkb", ("业绩快报",), desc="业绩快报：标题不含方向，不分类"),
    _r("periodic", 1, "none", None, ("年度报告", "半年度报告", "季度报告"), desc="定期报告：不分利好利空"),
    # --- shares coming to market / holders selling ---
    _r("jiejin", 1, "bad", "jiejin", ("解除限售", "上市流通", "解禁"),
       desc="限售股解禁上市流通，通常被视为利空（可以上市交易的股份变多）"),
    _r("jianchi_end", 1, "none", "jianchi", ("终止减持", "提前终止减持", "不减持", "减持计划实施完毕", "减持结果", "期限届满"),
       desc="减持终止或结束，标题不能说明影响方向，不分类"),
    _r("jianchi", 1, "bad", "jianchi", ("减持",), desc="股东或高管减持股份，通常被视为利空"),
    _r("quanyi_doc", 3, "none", None, ("简式权益变动报告书", "详式权益变动报告书"), desc="权益变动报告书，只计数"),
    _r("quanyi_step", 2, "none", None, ("权益变动",), also_any=("1%", "１%", "百分之一"),
       none_of=("控制权",), desc="股东持股比例跨过 1% 整数倍的例行披露，不分类"),
    _r("kongzhiquan", 1, "none", None, ("控制权", "实际控制人变更", "实际控制人拟发生变更", "控股股东变更", "权益变动",
                                         "协议转让"),
       desc="控股股东、实际控制人或大股东持股变化：不分类"),
    # --- buying back / increasing holdings: only the plan is tier 1; progress notices repeat for months ---
    _r("huigou_cancel", 2, "none", None,
       ("回购注销", "注销部分限制性股票", "回购并注销", "注销回购", "回购股份用途", "用于注销", "通知债权人"),
       desc="回购股份注销或变更用途，属于常规操作，不分类"),
    _r("zengchi_progress", 2, "none", "zengchi",
       ("进展", "实施结果", "完成", "比例达到", "累计", "首次回购", "首次增持", "实施完毕", "结果暨", "期限届满"),
       also_any=("增持", "回购"), desc="增持或回购的进展、结果公告：同一计划会连续发布多次，不分类"),
    _r("zengchi", 1, "good", "zengchi",
       ("回购股份方案", "回购方案", "回购报告书", "回购公司股份方案", "回购股份的方案", "提议回购", "增持计划",
        "增持股份计划", "增持公司股份计划"),
       none_of=("终止",), desc="公司回购股份方案或股东增持计划，通常被视为利好"),
    _r("zengchi_other", 2, "none", "zengchi", ("增持", "回购"), desc="其他增持或回购公告，不分类"),
    # --- business ---
    _r("zhongbiao", 1, "good", None, ("中标", "重大合同", "签订重大"), desc="中标或签订重大合同，通常被视为利好"),
    _r("chongzu", 1, "none", None, ("重大资产", "资产重组", "发行股份购买资产", "收购", "重大事项停牌"),
       desc="重组或收购：影响取决于具体方案，不分类"),
    _r("fenhong", 2, "none", None, ("权益分派", "分红", "利润分配"), desc="分红派息，不分类"),
    _r("yidong", 2, "none", None, ("交易异常波动", "严重异常波动"), desc="股价异常波动公告，不分类"),
)

# per-keyword direction for 业绩预告 titles
YJYG_GOOD = ("预增", "扭亏", "增长", "上升", "预盈", "同向上升")
YJYG_BAD = ("预减", "预亏", "首亏", "续亏", "下降", "亏损", "预警")

US_PERIODIC = {"10-K", "10-Q", "20-F", "10-K/A", "10-Q/A"}


def _match(rule: Rule, title: str) -> bool:
    return (any(k in title for k in rule.any_of) and not any(k in title for k in rule.none_of)
            and all(k in title for k in rule.all_of)
            and (not rule.also_any or any(k in title for k in rule.also_any)))


def _grade(rule: Rule, tag: str | None = None, desc: str | None = None) -> Grade:
    return Grade(rule.tier, tag or rule.tag, rule.explainer, rule.id, desc if desc is not None else rule.desc)


def grade_cn_announcement(title: str) -> Grade:
    for rule in CN_RULES:
        if not _match(rule, title):
            continue
        if rule.id == "yjyg":  # direction comes from the title words, never guessed
            if any(k in title for k in YJYG_BAD):
                return Grade(1, "bad", "yjyg", "yjyg_bad", "业绩预告标题含“预减/预亏/下降/亏损”，通常被视为利空")
            if any(k in title for k in YJYG_GOOD):
                return Grade(1, "good", "yjyg", "yjyg_good", "业绩预告标题含“预增/扭亏/增长/上升/预盈”，通常被视为利好")
            return Grade(1, "none", "yjyg", "yjyg", "业绩预告：标题没写方向，不分类")
        return _grade(rule)
    return Grade(2, "none", None, "other", "其他公告，不分类")


def grade(kind: str, title: str, extra: dict | None = None) -> Grade:
    """Grade one stored Document by its kind."""
    extra = extra or {}
    if kind == "announcement":
        return grade_cn_announcement(title)
    if kind == "filing":
        form = str(extra.get("form") or title.split(" ")[0])
        if form in US_PERIODIC:
            return Grade(1, "none", None, "us_periodic", "美股定期报告（10-K/10-Q 等），不分类")
        if form == "8-K":
            return Grade(2, "none", None, "us_8k", "美股临时报告 8-K，不分类")
        return Grade(3, "none", None, "us_other", "其他美股文件")
    if kind == "lhb":
        return Grade(1, "none", "lhb", "lhb", "上了龙虎榜：说明当天交易异常活跃，不分类")
    return Grade(2, "none", None, kind, "")


def tag_text(tag: str) -> str:
    return texts.TAG_TEXT.get(tag, texts.TAG_TEXT["none"])
