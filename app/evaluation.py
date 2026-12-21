"""Small synthetic regression set. This is NOT a model or real-world benchmark."""
from .core import assess_claim


def run_evaluation():
    claim = {"id": "C1", "text": "样例机构于2020年成立。", "models": ["a", "b", "c"], "kind": "时间"}
    source = {"id": "S1", "url": "https://example.org/a", "excerpt": "该机构的登记记录显示，其正式成立日期为2020年。", "origin_group": "registry", "authority": .5}
    def review(model, relation="supports", quote=None, sid="S1"):
        return {"model_id": model, "judgments": [{"claim_id": "C1", "evidence": [{"source_id": sid, "relation": relation, "quote": quote or source["excerpt"]}]}]}
    cases = [
        ("无证据，即使模型一致", [], [], "insufficient"),
        ("一名审核者，未达到门槛", [source], [review("a")], "insufficient"),
        ("两名审核者核对到原文", [source], [review("a"), review("b")], "supported"),
        ("明确反驳", [source], [review("a", "refutes"), review("b", "refutes")], "refuted"),
        ("同时存在支持和反驳", [source], [review("a"), review("b"), review("a", "refutes"), review("b", "refutes")], "disputed"),
        ("伪造引文被排除", [source], [review("a", quote="这是一条在来源片段中完全不存在的伪造引文。"), review("b", quote="这是一条在来源片段中完全不存在的伪造引文。")], "insufficient"),
        ("不存在的来源编号被排除", [source], [review("a", sid="S404"), review("b", sid="S404")], "insufficient"),
        ("重复同一审核者不增加票数", [source], [review("a"), review("a")], "insufficient"),
    ]
    rows = []
    for name, sources, reviews, expected in cases:
        actual = assess_claim(claim, reviews, sources)["status"]
        rows.append({"name": name, "expected": expected, "actual": actual, "passed": expected == actual})
    return {"dataset": "内置合成规则回归集 v1", "scope": "仅检查程序规则，不评估真实模型准确率、检索质量或事实真伪", "total": len(rows),
            "passed": sum(x["passed"] for x in rows), "cases": rows}
