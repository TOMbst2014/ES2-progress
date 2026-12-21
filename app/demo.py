from datetime import datetime, timezone
from .core import assess_claim, summarize

DEMO_INPUT = "韦布空间望远镜于2021年12月25日发射，主镜直径为6.5米。它在距离地球约550公里的近地轨道运行，并且已经发现了外星生命。"
DEMO_SOURCES = [
    {"id": "S1", "title": "James Webb Space Telescope · 任务概览", "url": "https://science.nasa.gov/mission/webb/", "publisher": "NASA", "origin_group": "Webb mission", "authority": .95,
     "excerpt": "【人工整理的演示摘要，非网页原文】韦布空间望远镜于2021年12月25日发射。任务围绕日地系统第二拉格朗日点运行，距离地球约150万公里。", "published_at": "", "provenance": "curated_demo"},
    {"id": "S2", "title": "Webb · 望远镜与主镜", "url": "https://science.nasa.gov/mission/webb/overview/", "publisher": "NASA", "origin_group": "Webb mission", "authority": .95,
     "excerpt": "【人工整理的演示摘要，非网页原文】韦布的主镜由18块镜面组成，直径约为6.5米。它用于红外天文观测。", "published_at": "", "provenance": "curated_demo"},
    {"id": "S3", "title": "Webb · 欧洲空间局任务资料", "url": "https://www.esa.int/Science_Exploration/Space_Science/Webb", "publisher": "ESA", "origin_group": "Webb mission", "authority": .95,
     "excerpt": "【人工整理的演示摘要，非网页原文】韦布于2021年12月25日搭乘阿丽亚娜5号火箭发射，主镜直径为6.5米。", "published_at": "", "provenance": "curated_demo"},
]
DEMO_CLAIMS = [
    {"id": "C1", "text": "韦布空间望远镜于2021年12月25日发射。", "kind": "时间", "models": ["m1", "m2", "m3"]},
    {"id": "C2", "text": "韦布空间望远镜的主镜直径为6.5米。", "kind": "数值", "models": ["m1", "m2", "m3"]},
    {"id": "C3", "text": "韦布空间望远镜在距地球约550公里的近地轨道运行。", "kind": "地点", "models": ["m1", "m2", "m3"]},
    {"id": "C4", "text": "韦布空间望远镜已经发现了外星生命。", "kind": "事件", "models": ["m1", "m2", "m3"]},
]
LIMITATIONS = [
    "证据强度是可解释的启发式评分，未经校准，不代表结论正确的概率。",
    "多模型可能有共同偏差；模型数量和来源数量不等同于独立证据数量。",
    "引文逐字匹配只验证片段存在；语义支持关系由模型辅助判断，仍需人工复核。",
    "当前按文本规范化精确去重；未实现训练后的语义聚类、NLI模型或微调审核器。",
    "缺失发布日期时不推断时效性；当前评分不含未经验证的时间与模型校准权重。",
]


def demo_report():
    reviews = []
    for index in range(3):
        evidence = [
            [{"source_id": "S1", "relation": "supports", "quote": "韦布空间望远镜于2021年12月25日发射。"}, {"source_id": "S3", "relation": "supports", "quote": "韦布于2021年12月25日搭乘阿丽亚娜5号火箭发射，主镜直径为6.5米。"}],
            [{"source_id": "S2", "relation": "supports", "quote": "韦布的主镜由18块镜面组成，直径约为6.5米。"}, {"source_id": "S3", "relation": "supports", "quote": "韦布于2021年12月25日搭乘阿丽亚娜5号火箭发射，主镜直径为6.5米。"}],
            [{"source_id": "S1", "relation": "refutes", "quote": "任务围绕日地系统第二拉格朗日点运行，距离地球约150万公里。"}], []]
        reviews.append({"model_id": f"m{index+1}", "judgments": [{"claim_id": f"C{i+1}", "evidence": ev} for i, ev in enumerate(evidence)]})
    claims = [assess_claim(c, reviews, DEMO_SOURCES) for c in DEMO_CLAIMS]
    now = datetime.now(timezone.utc).isoformat()
    return {"id": "demo-preview", "mode": "demo", "task": "verify", "input": DEMO_INPUT, "created_at": now,
            "claims": claims, "summary": summarize(claims), "sources": [{**s, "retrieved_at": "", "snapshot_note": "内置教学摘要；运行时不联网"} for s in DEMO_SOURCES],
            "models": [{"id": f"m{i+1}", "name": name, "model": "预设数据 / 未调用模型", "status": "demo", "latency_ms": None,
                        "tokens": 0, "answer": answer, "claims": [c["id"] for c in claims]} for i, (name, answer) in enumerate([
                            ("核查视角 A", "发射日期和主镜直径与演示资料一致。轨道描述与任务资料冲突，外星生命一项缺少支持证据。"),
                            ("核查视角 B", "应区分韦布的日地 L2 任务轨道与近地轨道。观测研究不能直接等同于发现外星生命。"),
                            ("核查视角 C", "三份资料关联同一任务，不能视作三份独立观测证据。对缺少证据的主张保留判断。")])],
            "reviews": reviews, "audit": None, "duration_ms": 0, "usage": {"total_tokens": 0, "calls": 0},
            "answer": "演示资料支持发射日期和主镜直径。轨道描述需要修正：资料给出的是日地 L2 附近、距地球约150万公里。关于发现外星生命，本次证据不足以作出肯定结论。",
            "limitations": ["本报告为离线预设演示，来源片段是人工整理摘要，不是本次网页抓取或真实模型推理结果。"] + LIMITATIONS,
            "events": [{"stage": s, "message": m} for s, m in [("输入解析", "4 条示例原子事实"), ("多模型分析", "3 组预设核查视角"), ("证据对齐", "3 份资料 · 1 个来源组"), ("共识汇总", "保留反驳与证据不足项")]]}
