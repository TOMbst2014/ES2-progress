from pathlib import Path
p=Path('static/app.js');s=p.read_text(encoding='utf-8')
s=s.replace("mode:'demo'","mode:'live'")
a=s.index('<button class="text-button" data-action="example">');b=s.index('</button>',a)+9;s=s[:a]+s[b:]
a=s.index('<select id="mode-select"');b=s.index('<button class="evidence-button"',a);s=s[:a]+s[b:]
a=s.index("  case 'example':");b=s.index('\n',a);s=s[:a]+s[b:]
a=s.index('const [boot,report]=await Promise.all(');b=s.index('await refreshWebModels();',a)
s=s[:a]+"const boot=await api('/api/bootstrap');state.token=boot.csrf_token;state.config=boot.config;state.text='';state.report=null;"+s[b:]
s=s.replace('离线演示始终使用内置资料。','')
s=s.replace("state.mode=state.report.mode;", "state.mode='live';")
s=s.replace("state.history=await api('/api/history');", "state.history=(await api('/api/history')).filter(r=>r.mode!=='demo');")
s=s.replace("${state.report?reportView():''}","${state.report?reportView():'<div class=\"card empty-state\">输入问题并选择模型，开始后在这里查看真实结果。</div>'}")
p.write_text(s,encoding='utf-8')
p=Path('app/server.py');s=p.read_text(encoding='utf-8')
s=s.replace('from .demo import demo_report, DEMO_INPUT\n','')
s=s.replace(', "demo_input": DEMO_INPUT','')
s=s.replace('            if path == "/api/demo":\n                return self.send(200, demo_report())\n','')
s=s.replace('query.get("id", ["demo-preview"])[0]','query.get("id", [""])[0]').replace('demo_report() if rid == "demo-preview" else storage.get(rid)','storage.get(rid)')
s=s.replace('payload.get("mode", "demo")','payload.get("mode", "live")').replace('if mode not in ("demo", "live"):', 'if mode != "live":')
a=s.index('            if mode == "demo":');b=s.index('            model_source =',a);s=s[:a]+s[b:]
p.write_text(s,encoding='utf-8')
