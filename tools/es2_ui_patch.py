from pathlib import Path
import json
p=Path('static/app.js');s=p.read_text(encoding='utf-8')
a=s.index('<h2 class="section-subtitle">建议的毕业设计实验路线');b=s.index('`;}',a)
s=s[:a]+s[b:]
s=s.replace('format=md" download>Markdown 报告','format=txt" download>TXT 文本报告').replace('format=json" download>JSON 完整数据','format=docx" download>Word 文档')
s=s.replace("task:'verify'","task:'answer'")
s=s.replace("state.tab='claims';state.filter='all';state.open.clear();state.busy=false;", "state.tab='models';state.filter='all';state.open.clear();state.busy=false;")
s=s.replace("${r.summary.evidence_strength}<span> / 100</span>","${r.summary.evidence_strength==null?'待审核':r.summary.evidence_strength}<span>${r.summary.evidence_strength==null?'':' / 100'}</span>")
s=s.replace('网页信息收集：只发送了你的原文。回答和链接尚未核实；请在「模型对比」查看完整回答，在「证据来源」查看出处线索。','网页只收到你的原文。下方按流程显示比较、证据审核与分析报告；未完成的阶段会明确标注。')
p.write_text(s,encoding='utf-8')
p=Path('static/web-models.js');s=p.read_text(encoding='utf-8').replace('只走网页模式，不调用原有 API 模型或 API 审核器。','回答生成只使用网页模型；启用独立审核器时，收集后会调用它进行审核。').replace('只使用网页模型核查','使用网页回答并分析')
p.write_text(s,encoding='utf-8')
p=Path('static/ui-text.json');c=json.loads(p.read_text(encoding='utf-8-sig'))
c.update({'app.title':'ES2 可信度辅助评估','desktop.title':'ES2 可信度辅助评估客户端','brand.name':'ES2','brand.english':'EVIDENCE REVIEW','workspace.name':'信息核查工作空间','workspace.title':'提问、比较，再核查证据。','workspace.description':'先收集回答，再查看模型分歧、审核依据和完整分析报告。','input.start':'开始分析','report.title':'审查结果','footer.name':'ES2','page.experiments.description':'检查系统规则是否按预期运行。这些结果不代表真实模型准确率。'})
p.write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding='utf-8')
