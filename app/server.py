from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import secrets
import threading
import time
from urllib.parse import urlsplit, parse_qs
import uuid

from . import storage
from .core import render_markdown
from .evaluation import run_evaluation
from .pipeline import run_pipeline
from .providers import load_config, public_config, save_config

from .paths import ROOT, STATIC

WORKSPACE_ID = hashlib.sha256(str(ROOT.resolve()).encode("utf-8")).hexdigest()
TOKEN = secrets.token_urlsafe(32)
JOBS = {}
CACHE = {}
LOCK = threading.Lock()
SLOTS = threading.BoundedSemaphore(2)


class Handler(BaseHTTPRequestHandler):
    server_version = "Verity/1.0"

    def log_message(self, fmt, *args):
        # Do not log user texts, keys, or remote response bodies.
        if args and str(args[1] if len(args) > 1 else "") not in ("200", "202"):
            super().log_message(fmt, *args)

    def trusted_host(self):
        return self.headers.get("Host", "") in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

    def send(self, status, body, mime="application/json; charset=utf-8", headers=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        for key, value in {"Content-Type": mime, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'", **(headers or {})}.items():
            self.send_header(key, value)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass

    def do_GET(self):
        if not self.trusted_host():
            return self.send(403, {"error": "只允许本机访问"})
        path = urlsplit(self.path).path
        try:
            if path == "/api/health":
                return self.send(200, {"app": "verity", "workspace": WORKSPACE_ID, "pid": os.getpid()})
            if path == "/api/bootstrap":
                return self.send(200, {"csrf_token": TOKEN, "config": public_config(load_config())})
            if path == "/api/sources":
                return self.send(200, storage.library())
            if path == "/api/history":
                return self.send(200, storage.history())
            if path == "/api/config":
                return self.send(200, public_config(load_config()))
            if path == "/api/ollama/status":
                from .ollama_local import status
                return self.send(200, status(load_config()['auditor']))
            if path == "/api/web-models":
                from .browser.manager import MANAGER
                return self.send(200, MANAGER.status())
            if path.startswith("/api/web-models/jobs/"):
                from .browser.manager import MANAGER
                try: return self.send(200, MANAGER.job(path.rsplit("/", 1)[1]))
                except ValueError as error: return self.send(404, {"error":str(error)})
            if path.startswith("/api/jobs/"):
                with LOCK:
                    job = dict(JOBS.get(path.rsplit("/", 1)[1], {}))
                return self.send(200 if job else 404, job or {"error": "任务不存在"})
            if path.startswith("/api/reports/"):
                report = storage.get(path.rsplit("/", 1)[1])
                return self.send(200 if report else 404, report or {"error": "报告不存在"})
            if path == "/api/export":
                query = parse_qs(urlsplit(self.path).query)
                rid = query.get("id", [""])[0]
                report = storage.get(rid)
                if not report:
                    return self.send(404, {"error": "报告不存在"})
                from .exports import report_text, docx_bytes
                fmt=query.get('format',['txt'])[0]
                if fmt not in ('txt','docx'):
                    return self.send(400, {'error':'仅支持 TXT 或 Word 导出'})
                content=docx_bytes(report) if fmt=='docx' else report_text(report).encode('utf-8-sig')
                mime='application/vnd.openxmlformats-officedocument.wordprocessingml.document' if fmt=='docx' else 'text/plain; charset=utf-8'
                return self.send(200,content,mime,{'Content-Disposition':f'attachment; filename="ES2-report.{fmt}"'})
            if path.startswith("/api/"):
                return self.send(404, {"error": "接口不存在"})
            target = (STATIC / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
            if not target.is_relative_to(STATIC) or not target.is_file():
                return self.send(404, "Not found", "text/plain")
            mime = mimetypes.guess_type(target)[0] or "application/octet-stream"
            return self.send(200, target.read_bytes(), mime + ("; charset=utf-8" if mime.startswith("text/") or "javascript" in mime else ""))
        except Exception:
            return self.send(500, {"error": "读取失败，请检查本地配置文件是否有效"})

    def do_POST(self):
        if not self.trusted_host() or self.headers.get("X-Verity-Token") != TOKEN:
            return self.send(403, {"error": "会话校验失败，请刷新页面"})
        origin = self.headers.get("Origin")
        if origin and origin not in {f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"}:
            return self.send(403, {"error": "拒绝跨站请求"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 250_000:
                return self.send(413, {"error": "请求体为空或超过250KB"})
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("请求体必须为JSON对象")
            path = urlsplit(self.path).path
            if path == "/api/ollama/start":
                from .ollama_local import start
                return self.send(200, start(load_config()['auditor']))
            if path.startswith("/api/web-models/"):
                from .browser.manager import MANAGER
                return self.send(202, MANAGER.action(path.rsplit("/", 1)[1], payload))
            if path == "/api/sources/save":
                storage.store_sources(payload.get("sources"))
                return self.send(200, {"ok":True})
            if path == "/api/sources/remove":
                storage.remove_source(payload["id"])
                return self.send(200, {"ok":True})
            if path == "/api/history/remove":
                storage.remove_report(payload["id"])
                with LOCK:
                    for key,value in list(CACHE.items()):
                        if value[1]["id"]==payload["id"]:
                            CACHE.pop(key,None)
                return self.send(200, {"ok":True})
            if path == "/api/news/draft":
                from .news import draft_claims
                if not SLOTS.acquire(blocking=False):
                    return self.send(429, {"error":"任务正在运行，请稍后再试。"})
                try:
                    return self.send(200, {"claims":draft_claims(payload.get('text'),load_config())})
                finally:
                    SLOTS.release()
            if path == "/api/collection-hints":
                from .providers import save_collection_hints
                return self.send(200, {"hints":save_collection_hints(payload.get("hints"))})
            if path == "/api/config":
                return self.send(200, save_config(payload))
            if path == "/api/evaluation":
                return self.send(200, run_evaluation())
            if path != "/api/analyze":
                return self.send(404, {"error": "接口不存在"})
            mode = payload.get("mode", "live")
            if mode != "live":
                raise ValueError("未知评估模式")
            text = str(payload.get("text", ""))
            if not text.strip() or len(text) > 5000:
                raise ValueError("请输入1–5000字的待核查文本")
            task = payload.get("task", "verify")
            if task not in ("verify", "answer", "news"):
                raise ValueError("未知任务类型")
            model_source = payload.get("model_source", "api")
            if model_source not in (("api", "web", "sources") if task == "news" else ("api", "web")):
                raise ValueError("未知模型调用方式")
            web_model_ids = payload.get("web_model_ids", [])
            if model_source == "web":
                from .browser.manager import MANAGER
                MANAGER.models(web_model_ids)
            sources = payload.get("sources", [])
            if not isinstance(sources, list) or len(sources) > 20 or any(not isinstance(s, dict) for s in sources):
                raise ValueError("来源必须是最多20条的JSON数组")
            news_data = {}
            if task == "news":
                from .news import validate_news
                claims, article = validate_news(text, payload.get("news_claims"), payload.get("article", {}))
                news_data = {"article":article,"news_claims":claims,"specialist":payload.get("specialist",True) is True}
            if not SLOTS.acquire(blocking=False):
                return self.send(429, {"error": "已有2个任务正在运行，请稍后再试"})
            try:
                cfg = load_config()
                job_id = uuid.uuid4().hex
                request_data = {"text": text, "task": task, "sources": sources, "model_source": model_source, "web_model_ids":web_model_ids, **news_data}
                cache_key = hashlib.sha256(json.dumps([request_data, cfg], sort_keys=True).encode()).hexdigest()
                cached = CACHE.get(cache_key)
                if model_source != "web" and cfg.get("cache_minutes", 0) and cached and time.time()-cached[0] < cfg["cache_minutes"]*60:
                    SLOTS.release()
                    return self.send(200, {"report": {**cached[1], "cache_hit": True}})
                with LOCK:
                    if len(JOBS) >= 100:
                        for jid in list(JOBS):
                            if JOBS[jid]["status"] != "running":
                                del JOBS[jid]
                                break
                    JOBS[job_id] = {"status": "running", "stage": "准备核查", "message": "正在启动核查流程", "progress": 3, "details": {}}
                threading.Thread(target=work, args=(job_id, request_data, cfg, cache_key), daemon=True).start()
            except Exception:
                SLOTS.release()
                raise
            return self.send(202, {"job_id": job_id})
        except (ValueError, TypeError, KeyError, OverflowError) as e:
            return self.send(400, {"error": str(e)[:300]})
        except Exception:
            return self.send(500, {"error": "本地服务处理失败，请检查配置"})


def work(job_id, payload, cfg, cache_key):
    stage_progress = {
        "确认原文": 5, "发送原文": 8, "收集模型回答": 10, "网页回答": 10,
        "本地整理": 50, "读取出处": 58, "取得正文": 64, "检索资料": 65,
        "独立审核": 70, "事实与投票审核": 72, "证据审核": 75,
        "专用模型复核": 92, "生成报告": 97,
    }
    def progress(stage, message, percentage=None, details=None):
        with LOCK:
            update = {"stage": stage, "message": message}
            current = JOBS[job_id].get("progress", 5)
            update["progress"] = max(current, percentage if percentage is not None else stage_progress.get(stage, current))
            if details is not None:
                update["details"] = details
            JOBS[job_id].update(**update)
    try:
        report = run_pipeline(payload, cfg, progress)
        from .assessment import finalize
        report = finalize(report, cfg, progress)
        storage.save(report)
        with LOCK:
            JOBS[job_id].update(progress=100, stage="完成", message="核查报告已生成")
            JOBS[job_id].update(status="complete", report=report)
            if payload.get("model_source") != "web" and cfg.get("cache_minutes", 0):
                if len(CACHE) >= 30:
                    CACHE.pop(next(iter(CACHE)))
                CACHE[cache_key] = (time.time(), report)
    except Exception as e:
        with LOCK:
            JOBS[job_id].update(status="error", error=str(e)[:500] if isinstance(e, ValueError) else "任务失败，请检查模型服务与返回格式")
    finally:
        SLOTS.release()


def main():
    from .launcher import main as launch
    launch()


if __name__ == "__main__":
    main()
