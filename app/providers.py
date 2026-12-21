from __future__ import annotations
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse
from pathlib import Path

from .paths import ROOT
DEFAULT_COLLECTION_HINTS = [
    "请查找与这条新闻直接相关的原始报道或官方公告，给出文章标题、发布日期和可直接打开的完整网址。请说明资料能确认哪些细节，找不到出处的部分请注明。"
]
CONFIG_LOCK = threading.RLock()
DEFAULT = {
    "models": [
        {"id": "m1", "name": "模型 A", "base_url": "http://127.0.0.1:11434/v1", "model": "", "api_key_env": "", "enabled": True},
        {"id": "m2", "name": "模型 B", "base_url": "", "model": "", "api_key_env": "MODEL_B_API_KEY", "enabled": True},
        {"id": "m3", "name": "模型 C", "base_url": "", "model": "", "api_key_env": "MODEL_C_API_KEY", "enabled": True}],
    "auditor": {"enabled": False, "id": "auditor", "name": "独立审核器", "base_url": "", "model": "", "api_key_env": "AUDITOR_API_KEY"},
    "timeout_seconds": 60, "max_output_tokens": 2400, "max_calls": 9, "search_enabled": False,
    "search_api_key_env": "TAVILY_API_KEY", "cache_minutes": 0,
}


def load_config():
    path = ROOT / "config.local.json"
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else json.loads(json.dumps(DEFAULT))


def validate_model(model):
    result = {key: str(model.get(key, "")).strip() for key in ("id", "name", "base_url", "model", "api_key_env")}
    result["enabled"] = bool(model.get("enabled", True))
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", result["id"]):
        raise ValueError("模型 ID 只允许字母、数字、短横线和下划线")
    if result["base_url"]:
        url = urlparse(result["base_url"])
        if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("模型地址必须是无凭据、无查询参数的 HTTP(S) URL")
        if url.scheme == "http" and url.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("远程模型必须使用 HTTPS；HTTP 只允许本机")
    if result["api_key_env"] and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,100}", result["api_key_env"]):
        raise ValueError("密钥环境变量名格式错误")
    return result


def save_config(data):
    with CONFIG_LOCK:
        return _save_config(data, load_config().get("collection_hints", DEFAULT_COLLECTION_HINTS))


def save_collection_hints(lines):
    if not isinstance(lines, list) or len(lines)>12 or any(not isinstance(s,str) or len(s)>800 for s in lines):
        raise ValueError("提示词最多 12 条，每条最多 800 字。")
    hints = list(dict.fromkeys(s.strip() for s in lines if s.strip()))
    with CONFIG_LOCK:
        cfg = load_config()
        cfg["collection_hints"] = hints
        write_config(cfg)
    return hints


def write_config(cfg):
    path = ROOT / "config.local.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def news_collection_text(payload, cfg):
    lines = cfg.get("collection_hints", DEFAULT_COLLECTION_HINTS) if payload.get("task")=="news" else []
    return "\n\n".join([payload["text"], "\n".join(lines)]) if lines else payload["text"]


def _save_config(data, hints):
    models = [validate_model(m) for m in data.get("models", [])]
    if not 3 <= len(models) <= 5 or len({m["id"] for m in models}) != len(models):
        raise ValueError("请配置 3–5 个具有不同 ID 的模型")
    auditor = validate_model(data.get("auditor", DEFAULT["auditor"]))
    if auditor["id"] in {m["id"] for m in models}:
        raise ValueError("审核器 ID 必须独立")
    cfg = {**DEFAULT, "models": models, "auditor": auditor,
           "timeout_seconds": max(5, min(120, int(data.get("timeout_seconds", 60)))),
           "max_output_tokens": max(512, min(6000, int(data.get("max_output_tokens", 2400)))),
           "max_calls": max(6, min(20, int(data.get("max_calls", 9)))),
           "search_enabled": bool(data.get("search_enabled", False)),
           "cache_minutes": max(0, min(60, int(data.get("cache_minutes", 0))))}
    cfg["collection_hints"] = hints
    write_config(cfg)
    return public_config(cfg)


def public_config(cfg):
    result = json.loads(json.dumps(cfg))
    result.setdefault("collection_hints", DEFAULT_COLLECTION_HINTS.copy())
    for m in result["models"] + [result["auditor"]]:
        m["key_available"] = not m.get("api_key_env") or bool(os.getenv(m["api_key_env"]))
        m["ready"] = bool(m.get("base_url") and m.get("model") and m["key_available"] and m.get("enabled"))
    result["search_ready"] = bool(os.getenv(cfg["search_api_key_env"]))
    return result


class Budget:
    def __init__(self, max_calls):
        self.lock = threading.Lock()
        self.calls = 0
        self.tokens = 0
        self.max_calls = max_calls

    def reserve(self):
        with self.lock:
            if self.calls >= self.max_calls:
                raise ValueError("已达到本次请求次数上限")
            self.calls += 1

    def add_tokens(self, tokens):
        with self.lock:
            self.tokens += tokens


def post_json(url, payload, headers=None, timeout=60):
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json", **(headers or {})}, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read(3_000_001)
        if len(body) > 3_000_000:
            raise ValueError("远端响应过大")
        return json.loads(body)


def extract_json(text):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("模型必须返回 JSON 对象")
    return obj


def call_model(model, system, data, cfg, budget):
    if model.get("transport") == "web":
        from .browser.manager import MANAGER
        budget.reserve()
        return MANAGER.call(model["web_id"], system, data, timeout=180)
    started = time.perf_counter()
    key = os.getenv(model.get("api_key_env", ""), "") if model.get("api_key_env") else ""
    if model.get("api_key_env") and not key:
        raise ValueError(f"{model['name']} 的密钥环境变量未设置")
    from .ollama_local import local_auditor, start
    if model.get('id') == cfg.get('auditor',{}).get('id') and local_auditor(model):
        start(model)
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    payload = {"model": model["model"], "temperature": 0,
               "max_tokens": cfg["max_output_tokens"],
               "messages": [{"role": "system", "content": system}, {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]}
    for attempt in range(2):
        budget.reserve()
        try:
            response = post_json(model["base_url"].rstrip("/") + "/chat/completions", payload, headers, cfg["timeout_seconds"])
            usage = response.get("usage", {})
            tokens = int(usage.get("total_tokens") or 0)
            budget.add_tokens(tokens)
            obj = extract_json(response["choices"][0]["message"]["content"])
            return obj, {"latency_ms": round((time.perf_counter()-started)*1000), "tokens": tokens}
        except urllib.error.HTTPError as e:
            if attempt == 0 and e.code in (429, 502, 503, 504):
                time.sleep(.6)
                continue
            raise ValueError(f"{model['name']} 调用失败（HTTP {e.code}）") from None
        except (urllib.error.URLError, TimeoutError):
            raise ValueError(f"{model['name']} 连接失败或超时，请检查地址和服务状态") from None
        except (KeyError, TypeError, json.JSONDecodeError):
            raise ValueError(f"{model['name']} 返回格式不符合约定，请换用支持 JSON 指令的模型") from None


def search(query, cfg):
    key = os.getenv(cfg["search_api_key_env"], "")
    if not key:
        raise ValueError("检索已启用，但 TAVILY_API_KEY 未设置")
    result = post_json("https://api.tavily.com/search", {"query": query, "max_results": 6, "search_depth": "basic", "include_answer": False},
                       {"Authorization": f"Bearer {key}"}, cfg["timeout_seconds"])
    return [{"url": r["url"], "title": r["title"], "excerpt": r.get("content", ""), "provenance": "search_excerpt", "authority": .5} for r in result.get("results", [])]
