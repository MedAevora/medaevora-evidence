"""Evidence review proposals and versioned decisions for the interactive workflow."""

import re
from collections import Counter, defaultdict

from . import evidence, store


def duplicate_pairs(p):
    """Block on title fragments and author/year so large imports stay tractable."""
    groups = defaultdict(list)
    scores = Counter()
    decided = {tuple(item["ids"]) for item in p.get("dedup_decisions", [])}
    for r in p["reports"]:
        title = evidence.norm(r["title"])
        fragments = {title[i : i + 5] for i in range(0, min(len(title), 180) - 4, 2)}
        year = r.get("year", "")
        names = re.findall(r"[\w]{2,}", str(r.get("authors", "")).casefold())[:6]
        keys = [(part, 1) for part in sorted(fragments)]
        keys.extend((year + "|" + name, 4) for name in set(names) if year)
        if year:
            # Same-year cross-language records may have transliterated authors.
            language = bool(re.search(r"[\u3400-\u9fff]", r["title"]))
            groups[("year", year, language)].append(r["id"])
        for key, weight in keys:
            groups[(weight, key)].append(r["id"])
    for key, ids in groups.items():
        if key[0] == "year" or len(ids) > 24:
            continue
        for i, right in enumerate(ids):
            for left in ids[:i]:
                scores[tuple(sorted((left, right)))] += key[0]
    for key, ids in groups.items():
        if key[0] != "year" or key[-1] is not True:
            continue
        others = groups.get(("year", key[1], False), [])
        if len(ids) * len(others) <= 36:
            for left in ids:
                for right in others:
                    scores[tuple(sorted((left, right)))] += 4
    pairs = [
        (ids, score)
        for ids, score in scores.most_common()
        if score >= 4 and ids not in decided
    ]
    return pairs[:150], max(0, len(pairs) - 150)


def duplicate_review(p, ai, check, commit):
    pairs, remaining = duplicate_pairs(p)
    reports = {r["id"]: r for r in p["reports"]}
    proposals = p.setdefault("dedup_candidates", {})
    for i in range(0, len(pairs), 10):
        check(f"识别相似报告 {i + 1} / {len(pairs)}", 5)
        batch = pairs[i : i + 10]
        payload = []
        for j, (ids, _) in enumerate(batch):
            payload.append(
                dict(
                    id=j,
                    reports=[
                        {
                            **{
                                k: r.get(k, "")
                                for k in (
                                    "id",
                                    "title",
                                    "year",
                                    "authors",
                                    "doi",
                                    "pmid",
                                )
                            },
                            "abstract": r.get("abstract", "")[:900],
                        }
                        for r in (reports[rid] for rid in ids)
                    ],
                )
            )
        result = ai(
            "判断每对报告是否为同一报告（duplicate，如明确的翻译版本）、"
            "同一研究的独立报告（same_study）、不同研究（distinct）或不确定（uncertain）。"
            "同题材或同一作者不足以认定。须引用元数据中的依据。"
            "输出 {results:[{id,decision,reason,confidence:high|low}]}。",
            {"pairs": payload},
        )
        replies = result_map(result)
        for j, (ids, _) in enumerate(batch):
            reply = replies.get(j, {})
            decision = reply.get("decision")
            if decision not in ("duplicate", "same_study", "distinct") or not reply.get(
                "reason"
            ):
                decision = "uncertain"
            proposals["/".join(ids)] = dict(
                ids=list(ids),
                decision=decision,
                reason=str(reply.get("reason") or "依据不足，需人工判断")[:500],
                confidence=reply.get("confidence")
                if decision != "uncertain"
                else "low",
            )
        commit("AI 相似与跨语言报告复核")
    p["dedup_scan"] = dict(stamp=store.now(), pairs=len(pairs), remaining=remaining)
    commit("完成 AI 重复报告检查")


def confirm_duplicates(p, decisions, confirm=True):
    by_id = {r["id"]: r for r in p["reports"]}
    numbers = [int(k[1:]) for k in by_id if re.fullmatch(r"R\d+", k)]
    p["next_report_num"] = max(p.get("next_report_num", 1), max(numbers, default=0) + 1)
    proposals = p.setdefault("dedup_candidates", {})
    log = p.setdefault("dedup_decisions", [])
    aliases = {}
    for item in decisions:
        ids = item.get("ids")
        if (
            not isinstance(ids, list)
            or len(ids) != 2
            or any(
                not isinstance(rid, str) or (rid not in by_id and rid not in aliases)
                for rid in ids
            )
            or ids[0] == ids[1]
        ):
            raise ValueError("请选择两条不同的有效报告")
        ids = sorted(ids)
        decision = item.get("decision")
        if decision not in ("duplicate", "same_study", "distinct"):
            raise ValueError("请完成存疑报告的人工判断")
        left, right = [by_id[aliases.get(rid, rid)] for rid in ids]
        if left is right:
            if decision == "distinct":
                raise ValueError("同一组合同时被标记为重复和不同，请核对处理决定")
            proposals.pop("/".join(ids), None)
            continue
        if decision == "duplicate":
            if any(
                r["screen"] != "pending" or r["full"] != "pending" or r.get("ai_full")
                for r in (left, right)
            ) or any(
                row.get("report_id") in ids
                for t in p["tasks"]
                for row in t["rows"] + [x["row"] for x in t["candidates"]]
            ):
                raise ValueError(
                    "报告已有筛选或提取记录。请核对后登记为同一研究的不同报告。"
                )
            left.setdefault("aliases", []).append(
                {
                    k: right.get(k)
                    for k in ("id", "title", "doi", "pmid", "authors", "year")
                }
            )
            left["aliases"].extend(right.get("aliases", []))
            for key in ("records", "files", "studies"):
                left[key].extend(
                    v for v in right[key] if v not in left[key] or key == "records"
                )
            for key in ("doi", "pmid", "pmcid", "authors"):
                left[key] = left.get(key) or right.get(key, "")
            if len(right.get("abstract", "")) > len(left.get("abstract", "")):
                left["abstract"] = right["abstract"]
            left.pop("ai_screen", None)
            p["reports"].remove(right)
            del by_id[right["id"]]
            for key in list(aliases):
                if aliases[key] == right["id"]:
                    aliases[key] = left["id"]
            aliases[right["id"]] = left["id"]
        if decision == "same_study":
            existing = set(left["studies"]) | set(right["studies"])
            if len(existing) > 1:
                raise ValueError("两篇已有不同的研究 ID。请先核对既有研究映射。")
            sid = next(iter(existing), left["id"])
            left["studies"] = right["studies"] = [sid]
        reason = item.get("reason") or proposals.get("/".join(ids), {}).get(
            "reason", ""
        )
        log.append(
            dict(
                ids=ids, decision=decision, reason=str(reason)[:500], stamp=store.now()
            )
        )
        proposals.pop("/".join(ids), None)
    p["dedup_candidates"] = {
        key: item
        for key, item in proposals.items()
        if all(rid in by_id for rid in item["ids"])
    }
    if confirm:
        if p["dedup_candidates"]:
            raise ValueError("尚有相似报告需要确认")
        p["dedup_confirmed"] = store.now()


def result_map(reply):
    rows = reply.get("results", [])
    return (
        {
            item["id"]: item
            for item in rows
            if isinstance(item, dict) and isinstance(item.get("id"), (str, int))
        }
        if isinstance(rows, list)
        else {}
    )


def start_round(p, job, opts):
    rounds = p.setdefault("screen_rounds", {})
    current = rounds.get(job["id"])
    if current is not None:
        return current
    eligible = [
        r["id"]
        for r in p["reports"]
        if opts["scope"] == "pending"
        and r["screen"] == "pending"
        or opts["scope"] == "included"
        and r["screen"] == "include"
        and r["full"] == "pending"
        or opts["scope"] == "all"
        and r["full"] == "pending"
    ]
    if not eligible:
        raise ValueError("此范围没有可筛选的文献")
    current = dict(
        id=job["id"],
        number=len(rounds) + 1,
        scope=opts["scope"],
        instruction=opts["instruction"],
        stamp=store.now(),
        reports=eligible,
        status="running",
    )
    rounds[job["id"]] = current
    return current


def screen_round(p, job, opts, ai, check, commit):
    current = start_round(p, job, opts)
    ids = set(current["reports"])
    todo = [
        r
        for r in p["reports"]
        if r["id"] in ids and r.get("ai_screen", {}).get("round") != job["id"]
    ]
    commit("启动 AI 筛选轮次")
    for i in range(0, len(todo), 12):
        check(f"题名摘要筛选 {i + 1} / {len(todo)}", 6)
        batch = todo[i : i + 12]
        reply = ai(
            "逐篇核对题名摘要与方案。仅明确不符时排除，信息不足时标 uncertain。"
            "若符合人群、设计和核心干预或指标，摘要只报告其他主要终点、时点或统计量，不能据此断定目标数据不存在。"
            "若研究报告多个物种、亚组或诊断参考标准，可能有可分的数据时保留待全文核对。"
            "多篇同试验报告可能有补充数据，不能凭报告为合并分析就断定没有资格。"
            "理由必须区分摘要明确报告的信息与推断。"
            "本轮补充指示只用于当前筛选，保留具体依据。输出 {results:[{id,decision:include/exclude/uncertain,reason}]}。",
            dict(
                question=p["question"],
                protocol=p["protocol"],
                instruction=current["instruction"],
                records=[
                    {
                        **{k: r[k] for k in ("id", "title", "abstract")},
                        "previous": r.get("ai_screen"),
                    }
                    for r in batch
                ],
            ),
        )
        opinions = result_map(reply)
        for r in batch:
            item = opinions.get(r["id"], {})
            decision = item.get("decision")
            reason = item.get("reason")
            if (
                decision not in ("include", "exclude", "uncertain")
                or not isinstance(reason, str)
                or not reason.strip()
            ):
                decision, reason = "uncertain", "缺少可靠模型意见，待人工核对。"
            result = dict(decision=decision, reason=reason[:800], round=job["id"])
            r["ai_screen"] = result
            r.setdefault("screen_opinions", {})[job["id"]] = result
        commit("保存本轮 AI 题名摘要建议")
    current["status"] = "done"
    commit("结束 AI 筛选轮次")
