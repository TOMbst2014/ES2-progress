from __future__ import annotations

import json
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import urlparse

LABELS = {"supported": "有证据支持", "refuted": "存在反驳证据", "disputed": "证据有分歧", "insufficient": "证据不足"}


def normalize(text):
    return re.sub(r"[\s，。！？、；：,.!?;:]+", "", unicodedata.normalize("NFKC", text)).lower()


def source_group(source):
    # Exact host is a conservative fallback, not an assertion of independence.
    host = (urlparse(source.get("url", "")).hostname or "").lower().removeprefix("www.")
    return source.get("origin_group") or host or "unknown"


def clean_sources(raw, limit=20):
    sources, seen = [], set()
    for item in raw[:limit]:
        url = str(item.get("url", "")).strip()
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            continue
        excerpt = str(item.get("excerpt", "")).strip()[:10000]
        key = (url.rstrip("/"), normalize(excerpt))
        if not excerpt or key in seen:
            continue
        seen.add(key)
        sources.append({"id": f"S{len(sources)+1}", "title": str(item.get("title", parsed.hostname))[:300],
                        "url": url, "excerpt": excerpt, "publisher": str(item.get("publisher") or "")[:100],
                        "origin_group": str(item.get("origin_group", ""))[:100],
                        "published_at": str(item.get("published_at", ""))[:40],
                        "retrieved_at": datetime.now(timezone.utc).isoformat(),
                        "provenance": item.get("provenance", "user_provided"),
                        "authority": max(0.0, min(1.0, float(item.get("authority", 0.5))))})
    return sources


def merge_claims(model_outputs):
    merged = {}
    for output in model_outputs:
        for claim in output.get("claims", [])[:16]:
            text = str(claim.get("text", "")).strip()[:600]
            if not text:
                continue
            key = normalize(text)
            if key not in merged:
                merged[key] = {"id": f"C{len(merged)+1}", "text": text, "kind": str(claim.get("kind", "事实"))[:20], "models": []}
            if output["model_id"] not in merged[key]["models"]:
                merged[key]["models"].append(output["model_id"])
    return list(merged.values())[:24]


def assess_claim(claim, reviews, sources, quorum=2):
    """No probability claim: an explicit, reproducible evidence-strength heuristic."""
    source_map = {s["id"]: s for s in sources}
    votes = {}
    invalid = 0
    for review in reviews:
        model_id = review["model_id"]
        for item in review.get("judgments", []):
            if item.get("claim_id") != claim["id"]:
                continue
            for ev in item.get("evidence", []):
                source = source_map.get(ev.get("source_id"))
                relation = ev.get("relation")
                quote = str(ev.get("quote", "")).strip()
                # Match original excerpt exactly; fabricated quotes never contribute.
                if source is None or relation not in ("supports", "refutes") or len(quote) < 12 or quote not in source["excerpt"]:
                    invalid += 1
                    continue
                key = (source["id"], relation)
                bucket = votes.setdefault(key, {"voters": set(), "quotes": []})
                bucket["voters"].add(model_id)
                if quote not in bucket["quotes"]:
                    bucket["quotes"].append(quote)
    evidence = []
    for (source_id, relation), entry in votes.items():
        evidence.append({"source_id": source_id, "relation": relation, "quote": entry["quotes"][0],
                         "reviewers": sorted(entry["voters"]), "accepted": len(entry["voters"]) >= quorum,
                         "group": source_group(source_map[source_id])})
    support = [e for e in evidence if e["accepted"] and e["relation"] == "supports"]
    refute = [e for e in evidence if e["accepted"] and e["relation"] == "refutes"]
    status = "disputed" if support and refute else "supported" if support else "refuted" if refute else "insufficient"
    groups = {e["group"] for e in support + refute}
    accepted = support + refute
    group_authority = {}
    for ev in accepted:
        group_authority[ev["group"]] = max(group_authority.get(ev["group"], 0), source_map[ev["source_id"]].get("authority", .5))
    # Multiple URLs from one organization cannot multiply the source-diversity term.
    diversity = min(len(groups) / 3, 1)
    authority = sum(group_authority.values()) / len(group_authority) if group_authority else 0
    agreement = sum(len(e["reviewers"]) / max(len({r["model_id"] for r in reviews}), 1) for e in accepted) / len(accepted) if accepted else 0
    completeness = min(len(accepted), 2) / 2
    strength = round(100 * (.35 * diversity + .30 * authority + .25 * agreement + .10 * completeness)) if accepted else 0
    if status == "disputed":
        strength = min(strength, 49)
    fresh_count = sum(bool(source_map[e["source_id"]].get("published_at")) for e in accepted)
    return {**claim, "status": status, "label": LABELS[status], "evidence_strength": strength,
            "evidence": evidence, "source_groups": len(groups), "invalid_citations": invalid,
            "dimensions": {"source_diversity": round(diversity * 100), "source_authority": round(authority * 100),
                           "reviewer_agreement": round(agreement * 100), "citation_completeness": round(completeness * 100)},
            "date_coverage": round(fresh_count / len(accepted) * 100) if accepted else 0,
            "caveat": "来源分组仅近似独立性；逐字引文核验不等于语义蕴含已获人工确认。"}


def summarize(claims):
    counts = {key: sum(c["status"] == key for c in claims) for key in LABELS}
    total = len(claims)
    covered = total - counts["insufficient"]
    return {"total": total, "counts": counts, "coverage": round(100 * covered / total) if total else 0,
            "support_rate": round(100 * counts["supported"] / total) if total else 0,
            "evidence_strength": round(sum(c["evidence_strength"] for c in claims) / total) if total else 0,
            "requires_review": bool(counts["refuted"] or counts["disputed"] or counts["insufficient"]),
            "score_type": "启发式证据强度，非真实性概率"}


def render_markdown(report):
    rows = ["# 见真 · 短文本可信度辅助评估报告", "", f"- 模式：{'离线演示（预设数据）' if report['mode'] == 'demo' else '真实模型调用'}",
            f"- 时间：{report['created_at']}", f"- 输入：{report['input']}", "",
            "> 证据强度为未校准的启发式指标，不代表真实性概率；本系统用于辅助核查。", "", "## 逐条核查", ""]
    if report.get("model_source") == "web":
        rows.extend(["调用方式：第三方 WEB 对话端模型；本报告未调用 API 模型或 API 审核器。", ""])
    if report.get("report_type") == "web_collection":
        rows.extend(["## 网页原始回答（未核实）", ""])
        for model in report["models"]:
            rows.extend([f"### {model['name']} · {model['status']}", model['answer'], ""])
        rows.extend(["## 出处线索（未核实）", ""])
        for link in report.get("collected_links",[]): rows.append(f"- {link['title']} — {link['url']}")
        rows.append("")
    for claim in report["claims"]:
        rows.extend([f"### {claim['id']} · {claim['label']}", claim["text"], "",
                     f"证据强度：{claim['evidence_strength']}/100；来源分组：{claim['source_groups']}", ""])
        for ev in claim["evidence"]:
            rows.append(f"- [{ev['source_id']}] {'支持' if ev['relation'] == 'supports' else '反驳'}（{'达到复核门槛' if ev['accepted'] else '待复核'}）：{ev['quote']}")
        rows.append("")
    rows.extend(["## 来源", ""])
    for source in report["sources"]:
        rows.append(f"- [{source['id']}] {source['title']} — {source['url']}（{source['provenance']}）")
    rows.extend(["", "## 局限", ""] + [f"- {x}" for x in report["limitations"]])
    return "\n".join(rows)
