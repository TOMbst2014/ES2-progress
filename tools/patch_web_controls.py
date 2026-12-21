from pathlib import Path
p=Path('static/web-models.js')
s=p.read_text(encoding='utf-8-sig').replace('id="model-source-select" aria-label="模型调用方式"','id="model-source-select" aria-label="模型调用方式" ${state.busy?\'disabled\':\'\'}')
s=s.replace('data-web-select="${esc(c.id)}" ${state.webIds.includes(c.id)?\'checked\':\'\'}','data-web-select="${esc(c.id)}" ${state.webIds.includes(c.id)?\'checked\':\'\'} ${state.busy?\'disabled\':\'\'}')
s=s.replace('没登录', '没登录')
p.write_text(s,encoding='utf-8')
