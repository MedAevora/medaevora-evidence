"""Route-specific protocol, evidence, analytical unit, and form definitions."""

import re

STEPS = [
    "研究问题与路线",
    "研究方案与统计计划",
    "检索策略",
    "检索与导入",
    "去重与研究识别",
    "题名摘要筛选",
    "全文资格审查",
    "提取与核验",
    "偏倚风险",
    "数据校验",
    "主分析",
    "补充分析与证据",
    "集中复核",
    "图形与成果",
]
LABELS = dict(
    study_id="研究 ID",
    report_id="报告 ID",
    year="年份",
    design="研究设计",
    cohort="队列或注册号",
    timepoint="时间点",
    unit="单位",
    subgroup="亚组",
    moderator="协变量",
    arm="干预臂",
    n="人数",
    events="事件人数",
    events_t="干预事件",
    n_t="干预总数",
    events_c="对照事件",
    n_c="对照总数",
    mean_t="干预均值",
    mean_c="对照均值",
    sd_t="干预 SD",
    sd_c="对照 SD",
    mean="均值",
    sd="标准差",
    estimate="估计值",
    se="分析尺度 SE",
    lo="95% CI 下限",
    hi="95% CI 上限",
    scale="尺度 raw/log/logit",
    tp="TP",
    fp="FP",
    fn="FN",
    tn="TN",
    threshold="阈值",
    standard="参考标准",
    test="检测方法",
    person_time="观察人时",
    time_t="干预人时",
    time_c="对照人时",
    adjusted="调整因素",
    exposure="暴露定义",
    level="暴露单位",
    severity="严重等级",
    ascertainment="监测方式",
    origin="随访起点",
    endpoint="结局定义",
    followup="随访时长",
    source="来源与定位",
    quote="原文摘录",
    rob="总体评价",
    rationale="评价依据",
    dose="剂量",
    population="研究人群",
    comparison="比较或参考组",
    instrument="评价工具",
    model_name="预测模型",
    measurement="测量定义",
    sampling="抽样方法",
    period="调查时期",
    country="地区",
    modifier="效应修饰因素",
)
FIELDS = {m: "events_t n_t events_c n_c" for m in ("OR", "RR", "RD")}
FIELDS.update(
    MD="mean_t sd_t n_t mean_c sd_c n_c",
    SMD_HEDGES="mean_t sd_t n_t mean_c sd_c n_c",
    DTA="threshold tp fp fn tn test standard",
    PROP="events n",
    PROP_IV="estimate scale se lo hi",
    RATE="events person_time",
    MEAN="mean sd n",
    IRR_RAW="events_t time_t events_c time_c",
)
NAMES = dict(
    PROP="单组比例",
    PROP_IV="已报告比例（原尺度逆方差）",
    RATE="人时发生率",
    MEAN="单组均值",
    DTA="诊断四格表",
    SURV="固定时点生存率",
    CINDEX="外部验证 C-index",
    IRR_RAW="人时发生率比",
    SMD_HEDGES="Hedges’ g",
)
DOMAINS = {
    "RoB 2": "随机化过程|偏离既定干预|结局缺失|结局测量|报告结果选择",
    "ROBINS-I": "混杂|选择|干预分类|干预偏离|缺失|结局测量|结果选择",
    "ROBINS-E": "混杂|暴露测量|研究选择|暴露后干预|缺失|结局测量|结果选择",
    "QUADAS-3": "参与者|待评价试验|参考标准|流程与时间|适用性",
    "QUADAS-2": "病例选择|待评价试验|参考标准|流程与时间",
    "JBI": "样本框|抽样|样本量|研究对象|覆盖率|测量|一致性|分析|应答",
    "QUIPS": "研究参与|失访|预后因素测量|结局测量|混杂|统计与报告",
    "PROBAST": "参与者|预测因素|结局|分析",
    "其他": "评价记录",
}
# Labels here are prompts for evidence notes, not reproductions of official instruments.
ROUTES = {}


def register(
    key,
    title,
    framework,
    question,
    metrics,
    extra,
    protocol,
    sources,
    tool,
    steps,
    patterns,
):
    r = dict(
        id=key,
        title=title,
        framework=framework,
        example=question,
        extra=extra.split(),
        protocol=protocol.split(),
        sources=sources.split(),
        tool=tool,
        steps=STEPS[:],
        patterns=patterns,
        metrics={},
    )
    r["steps"][7:12] = steps.split()
    for m in metrics.split():
        fields = FIELDS.get(m, "estimate scale se lo hi")
        if key == "B":
            fields = "arm n " + ("mean sd" if m == "MD" else "events")
        if key == "E":
            fields = "estimate scale se lo hi"
        cols = list(
            dict.fromkeys(
                ["study_id"]
                + fields.split()
                + extra.split()
                + "timepoint unit design cohort year subgroup moderator report_id source quote".split()
            )
        )
        r["metrics"][m] = dict(name=NAMES.get(m, m), cols=cols, core=fields.split())
    ROUTES[key] = r


register(
    "A",
    "两两比较",
    "PICOS",
    "腹腔镜与开放手术相比，术后出血风险有何差异？",
    "RR OR RD MD SMD_HEDGES HR IRR_RAW",
    "comparison",
    "人群 干预 对照 结局 研究设计",
    "pubmed embase cochrane clinicaltrials",
    "RoB 2",
    "双臂数据提取 偏倚风险 方向与单位 两两比较 预设亚组与稳健性",
    "比较|相比|对照|versus|vs[.]?|随机",
)
register(
    "B",
    "网状比较",
    "PICOS + 节点",
    "多种降糖药的疗效与安全性如何排名？",
    "RR OR MD",
    "dose modifier",
    "人群 干预节点 参考干预 结局 研究设计 效应修饰因素",
    "pubmed embase cochrane clinicaltrials",
    "RoB 2",
    "多臂提取 偏倚风险 网络与可传递性 网状分析 一致性与排名",
    "网状|网络meta|多种|三种|排名|network|nma",
)
register(
    "C",
    "诊断准确性",
    "PIRD",
    "CA19-9 对胰腺癌的诊断准确性如何？",
    "DTA",
    "",
    "人群 待评价试验 参考标准 目标疾病 阈值 诊断场景",
    "pubmed embase wos",
    "QUADAS-3",
    "四格表提取 诊断质量 阈值与分母 双变量模型 SROC与精度",
    "诊断|敏感度|灵敏度|特异度|准确性|sensitivity|specificity|dta",
)
register(
    "D",
    "患病率与单组",
    "CoCoPop / 单组",
    "社区老年人肌少症的患病率是多少？",
    "PROP RATE MEAN PROP_IV",
    "measurement sampling country period",
    "疾病或事件 研究场景 目标人群 抽样及分母",
    "pubmed embase cnki wanfang",
    "JBI",
    "分母与人时提取 研究质量 观察窗口 单组合并 分布与异质性",
    "患病率|流行率|单组|单臂|发生率|prevalence|incidence",
)
register(
    "E",
    "病因与风险",
    "PECO",
    "糖尿病暴露与胰腺癌发病风险有何关联？",
    "OR RR HR IRR",
    "adjusted exposure level comparison",
    "人群 暴露 参考组 结局 混杂因素",
    "pubmed embase wos scopus",
    "ROBINS-E",
    "调整效应提取 暴露偏倚 混杂与重复队列 风险因素合并 关联稳健性",
    "暴露|风险因素|危险因素|发病风险|病因|exposure|risk factor",
)
register(
    "F",
    "不良反应与安全性",
    "PICOS / PECO + 伤害",
    "治疗是否增加严重不良事件发生风险？",
    "OR RR RD PROP RATE IRR_RAW",
    "severity ascertainment",
    "人群 干预或暴露 对照 不良事件 严重程度 安全性分母",
    "pubmed embase clinicaltrials chictr",
    "RoB 2",
    "安全事件提取 报告完整性 零事件与分母 安全性分析 稀有事件敏感性",
    "不良|安全性|毒性|adverse|safety|sae",
)
register(
    "G",
    "预后与预测",
    "PICOTS",
    "肿瘤标志物高表达与总生存期的关系如何？",
    "HR SURV CINDEX",
    "origin endpoint followup adjusted model_name",
    "人群 预后因素或模型 对照 结局 随访起点 研究场景",
    "pubmed embase wos",
    "QUIPS",
    "生存与预测提取 预后偏倚 随访与删失 预后汇总 预后证据",
    "预后|生存|复发|预测模型|prognos|survival|c-index",
)


def recommend(question):
    hits = [
        key
        for key in "CBGFE DA".replace(" ", "")
        if re.search(ROUTES[key]["patterns"], question, re.I)
    ]
    return dict(route=(hits or ["A"])[0], alternatives=hits[1:], matched=bool(hits))


def specification(raw):
    key = raw["route"]
    route = ROUTES[key]
    m = raw.get("metric") or next(iter(route["metrics"]))
    if m not in route["metrics"]:
        raise ValueError("该路线不支持所选指标")
    default = (
        "GLMM"
        if m in ("PROP", "RATE", "IRR_RAW", "DTA")
        else (
            "MH" if key == "F" and m == "OR" else "common" if m == "PROP_IV" else "REML"
        )
    )
    models = [default] if default == "GLMM" else ["REML", "common"]
    if key != "B" and default != "GLMM":
        models += ["DL", "REML_HK", "REML_WALD"]
    if key not in ("B", "E") and m == "OR":
        models += ["MH", "Peto", "GLMM"]
    if key in ("A", "F") and m == "RR":
        models += ["MH_RR_DL"]
    model = raw.get("model") or default
    if model not in models:
        raise ValueError(f"当前方法不可用，可选 {models}")
    zero = raw.get("zero") or "reject"
    if zero not in ("reject", "0.5_all_cells"):
        raise ValueError("零格策略错误")
    result = dict(
        route=key,
        metric=m,
        model=model,
        zero=zero,
        lower=raw.get("lower", True) is True,
    )
    if key == "E" and raw.get("independent_cohorts") is True:
        result["independent_cohorts"] = True
    for name in (
        "outcome",
        "timepoint",
        "reference",
        "unit",
        "moderator",
        "population",
        "comparison",
        "basis",
        "subtype",
        "note",
    ):
        result[name] = str(raw.get(name) or "").strip()
    result["tool"] = raw.get("tool") or (
        "PROBAST" if m == "CINDEX" else "其他" if m == "SURV" else route["tool"]
    )
    if result["tool"] not in DOMAINS:
        raise ValueError("未知评价工具")
    scenarios = raw.get("sensitivity", [])
    if not isinstance(scenarios, list) or len(scenarios) > 3:
        raise ValueError("最多登记三项敏感性分析")
    if scenarios:
        result["sensitivity"] = []
    names = set()
    for scenario in scenarios:
        if not isinstance(scenario, dict):
            raise ValueError("敏感性分析情景应为结构化记录")
        name = str(scenario.get("name") or "").strip()
        reason = str(scenario.get("reason") or "").strip()
        studies = scenario.get("exclude")
        if not name or len(name) > 48 or not reason or len(reason) > 500:
            raise ValueError("请填写情景名称（最多 48 字）和排除依据（最多 500 字）")
        if name.casefold() in names:
            raise ValueError("敏感性分析的情景名称不能重复")
        names.add(name.casefold())
        if (
            not isinstance(studies, list)
            or not studies
            or not all(
                isinstance(s, str) and 0 < len(s.strip()) <= 200 for s in studies
            )
        ):
            raise ValueError("请逐行填写需要排除的研究 ID")
        ids = sorted({s.strip().casefold() for s in studies})
        item = dict(name=name, reason=reason, exclude=ids)
        if scenario.get("registered") in ("before_first_run", "after_first_run"):
            item["registered"] = scenario["registered"]
        result["sensitivity"].append(item)
    return result
