"""Regression cases taken from 3397 real A-share announcement titles in the workstation DB (2026-12-11,
CageArchives/stock-intel/probes/titles-20261211.json). Each expected value was checked by hand."""
import pytest

from stock_intel import events

CASES = [
    # buybacks / increases: only plans are tier 1 "good"; progress, completion and cancellation are not
    ("湘佳股份:关于公司高级管理人员增持股份计划的公告", "zengchi", 1, "good"),
    ("正川股份:关于以集中竞价交易方式回购股份的回购报告书", "zengchi", 1, "good"),
    ("南网数字:关于董事长提议回购公司股份的提示性公告", "zengchi", 1, "good"),
    ("德力佳:关于以集中竞价交易方式首次回购股份的公告", "zengchi_progress", 2, "none"),
    ("恺英网络:关于公司股份回购完成暨股份变动的公告", "zengchi_progress", 2, "none"),
    ("天秦装备:关于回购股份实施结果暨股份变动的公告", "zengchi_progress", 2, "none"),
    ("浙江医药:浙江医药关于回购股份比例达到总股本1%暨回购进展公告", "zengchi_progress", 2, "none"),
    ("普瑞眼科:关于注销回购股份、减少注册资本暨通知债权人的公告", "huigou_cancel", 2, "none"),
    ("舒华体育:舒华体育股份有限公司关于回购注销部分股票减少注册资本及通知债权人的公告", "huigou_cancel", 2, "none"),
    ("华懋科技:华懋科技关于取得股票回购专项贷款承诺函的公告", "zengchi_other", 2, "none"),
    ("花园生物:关于回购股份事项前十名股东和前十名无限售条件股东持股情况的公告", "routine", 3, "none"),
    # routine paperwork
    ("中集车辆:2026年11月20日至12月11日投资者关系活动记录表", "routine", 3, "none"),
    ("金达威:002626金达威投资者关系管理信息20261211", "routine", 3, "none"),
    ("富恒新材:董事会秘书工作细则", "routine", 3, "none"),
    ("重药控股:关于控股子公司2026年度第二期中期票据发行结果公告", "routine", 3, "none"),
    ("中裕科技:关于使用闲置自有资金进行现金管理的公告", "routine", 3, "none"),
    ("睿智医药:关于签订募集资金三方监管协议的公告", "routine", 3, "none"),
    ("先导智能:H股公告-翌日披露报表", "routine", 3, "none"),
    ("华大基因:关于2026年限制性股票激励计划内幕信息知情人买卖公司股票情况的自查报告", "routine", 3, "none"),
    ("立高食品:关于实施权益分派期间立高转债暂停转股的公告", "routine", 3, "none"),
    ("山西焦化:山西焦化股份有限公司关于召开2026年第二次临时股东会的通知", "routine", 3, "none"),
    ("上海凯宝:第七届董事会第一次会议决议公告", "routine", 3, "none"),
    ("神州信息:信永中和会计师事务所(特殊普通合伙)关于神州数码信息服务集团股份有限公司申请向特定对象发行股票的"
     "审核问询函的回复(修订稿)", "routine", 3, "none"),  # written by the auditor, not the company
    # important, no direction
    ("众泰汽车:关于重大诉讼事项的公告", "susong", 1, "none"),
    ("华塑控股:关于拟变更会计师事务所的公告", "kuaiji", 1, "none"),
    ("药石科技:关于变更签字注册会计师的公告", "kuaiji_staff", 2, "none"),
    ("乐凯胶片:乐凯胶片股份有限公司关于审计机构变更项目合伙人的公告", "kuaiji_staff", 2, "none"),
    ("银禧科技:关于变更审计机构项目合伙人及质量控制复核人的公告", "kuaiji_staff", 2, "none"),
    ("浩云科技:关于拟变更2026年度审计机构的公告", "kuaiji", 1, "none"),  # only the signing accountant changes
    ("捷邦科技:关于续聘2026年度会计师事务所的公告", "other", 2, "none"),  # renewal is routine business
    ("杰创智能:关于前期会计差错更正后的财务报表及相关附注", "chazuo", 1, "none"),
    ("上海合晶:上海合晶2026年度向特定对象发行A股股票申请收到上海证券交易所审核意见通知的公告", "dingzeng", 1, "none"),
    ("龙磁科技:安徽龙磁科技股份有限公司2026年度向特定对象发行股票并在创业板上市募集说明书(注册稿)", "dingzeng_doc", 3,
     "none"),
    ("海南橡胶:关于控股股东部分股份无偿划转暨权益变动的公告", "kongzhiquan", 1, "none"),
    ("常铝股份:关于控股股东股份解除质押及协议转让公司股份完成过户登记暨公司控制权发生变更的公告", "kongzhiquan", 1, "none"),
    ("珠城科技:关于公司控股股东、实际控制人及其一致行动人股份权益变动触及1%整数倍的公告", "quanyi_step", 2, "none"),
    ("闽发铝业:闽发铝业简式权益变动报告书(受让方)", "quanyi_doc", 3, "none"),
    ("ST人福:关于盐酸纳布啡注射液增加适应症获得药品注册证书的公告", "huopi", 1, "none"),
    ("ST龙元:龙元建设关于招募预重整投资人的进展公告", "pochan", 1, "none"),
    ("2-1重大资产重组报告书(上会稿)(上海雅创电子集团股份有限公司)", "chongzu", 1, "none"),
    ("无线传媒:2026年第三季度权益分派实施公告", "fenhong", 2, "none"),
    # tagged
    ("飞沃科技:关于首次公开发行前已发行股份上市流通的提示性公告", "jiejin", 1, "bad"),
    ("*ST发展:关于公司股票存在可能因股价低于面值被终止上市的风险提示公告", "delist", 1, "bad"),
    ("重庆建工:重庆建工关于工程项目中标的公告", "zhongbiao", 1, "good"),
    ("洁雅股份:关于持股5%以上股东及其一致行动人权益变动触及1%及5%整数倍暨减持计划期限届满的公告", "jianchi_end", 1, "none"),
]


@pytest.mark.parametrize("title,rule_id,tier,tag", CASES)
def test_real_titles(title, rule_id, tier, tag):
    g = events.grade_cn_announcement(title)
    assert (g.rule_id, g.tier, g.tag) == (rule_id, tier, tag), g
