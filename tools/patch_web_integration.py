from pathlib import Path
p=Path('static/index.html')
s=p.read_text(encoding='utf-8').replace('<span class="avatar-small">研</span>','').replace('<span class="topbar-divider"></span><span class="user-avatar">研</span>','')
s=s.replace('<script src="/app.js" defer></script>','<script src="/app.js" defer></script>\n  <script src="/web-models.js" defer></script>')
p.write_text(s,encoding='utf-8')
p=Path('app/providers.py')
s=p.read_text(encoding='utf-8')
s=s.replace('    started = time.perf_counter()\n    key =', '''    if model.get("transport") == "web":
        from .browser.manager import MANAGER
        budget.reserve()
        return MANAGER.call(model["web_id"], system, data, timeout=180)
    started = time.perf_counter()
    key =''')
p.write_text(s,encoding='utf-8')
p=Path('app/pipeline.py')
s=p.read_text(encoding='utf-8')
start=s.index('    models = [m for m in public_config')
end=s.index('    events = []',start)
old=s[start:end]
s=s[:start]+'''    transport = payload.get("model_source", "api")
    if transport == "web":
        from .browser.manager import MANAGER
        models = MANAGER.models(payload.get("web_model_ids", []))
    elif transport == "api":
'''+''.join('    '+line+'\n' for line in old.rstrip().splitlines())+'''    else:
        raise ValueError("未知模型调用方式")
    identities = {(m["base_url"].rstrip("/"), m["model"]) for m in models}
'''+s[end:]
s=s.replace('if cfg["auditor"].get("enabled") and sources:', 'if transport == "api" and cfg["auditor"].get("enabled") and sources:')
s=s.replace('    return {"id": uuid.uuid4().hex,', '''    if transport == "web":
        log("网页模型", "本次只使用所选网页；未调用 API 审核器。网页版本与用量由网站决定，未伪造 Token 统计。")
    return {"id": uuid.uuid4().hex, "model_source": transport,''')
s=s.replace('"model": m["model"], "status":', '"model": m["model"], "transport": transport, "status":')
s=s.replace('"models": [{"id": m["id"], "model": m["model"]} for m in models]', '"models": [{"id": m["id"], "model": m["model"], "transport": transport} for m in models]')
s=s.replace('"usage": {"total_tokens": budget.tokens, "calls": budget.calls, "note":', '"usage": {**({"available":False} if transport == "web" else {}), "total_tokens": budget.tokens, "calls": budget.calls, "note":')
p.write_text(s,encoding='utf-8')
p=Path('app/server.py')
s=p.read_text(encoding='utf-8')
s=s.replace('            if path == "/api/config":\n                return self.send(200, public_config(load_config()))','''            if path == "/api/config":
                return self.send(200, public_config(load_config()))
            if path == "/api/web-models":
                from .browser.manager import MANAGER
                return self.send(200, MANAGER.status())
            if path.startswith("/api/web-models/jobs/"):
                from .browser.manager import MANAGER
                try: return self.send(200, MANAGER.job(path.rsplit("/", 1)[1]))
                except ValueError as error: return self.send(404, {"error":str(error)})''')
s=s.replace('            if path == "/api/config":\n                return self.send(200, save_config(payload))','''            if path.startswith("/api/web-models/"):
                from .browser.manager import MANAGER
                return self.send(202, MANAGER.action(path.rsplit("/", 1)[1], payload))
            if path == "/api/config":
                return self.send(200, save_config(payload))''')
s=s.replace('            sources = payload.get("sources", [])','''            model_source = payload.get("model_source", "api")
            if model_source not in ("api", "web"):
                raise ValueError("未知模型调用方式")
            web_model_ids = payload.get("web_model_ids", [])
            if model_source == "web":
                from .browser.manager import MANAGER
                MANAGER.models(web_model_ids)
            sources = payload.get("sources", [])''')
s=s.replace('request_data = {"text": text, "task": task, "sources": sources}', 'request_data = {"text": text, "task": task, "sources": sources, "model_source": model_source, "web_model_ids":web_model_ids}')
s=s.replace('if cfg.get("cache_minutes", 0) and cached', 'if model_source != "web" and cfg.get("cache_minutes", 0) and cached')
s=s.replace('if cfg.get("cache_minutes", 0):\n                if len(CACHE)', 'if payload.get("model_source") != "web" and cfg.get("cache_minutes", 0):\n                if len(CACHE)')
p.write_text(s,encoding='utf-8')
p=Path('app/launcher.py')
s=p.read_text(encoding='utf-8').replace('            self.closed = True\n            self.server.shutdown()', '            self.closed = True\n            from .browser.manager import MANAGER\n            MANAGER.close()\n            self.server.shutdown()')
p.write_text(s,encoding='utf-8')
