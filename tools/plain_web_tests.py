from pathlib import Path
p=Path('tests/web_chat_fixture.html');s=p.read_text(encoding='utf-8-sig');a=s.index(' const request=');b=s.index(' stop.hidden=false;',a)
s=s[:a]+''' window.lastPrompt=prompt;
 const user=document.createElement('div');user.setAttribute('data-role','user');user.textContent=prompt;messages.append(user);
 if(window.fixtureMode==='stale')return;
 const answer=document.createElement('div');answer.setAttribute('data-role','assistant');answer.className='markdown-body';messages.append(answer);
 if(window.fixtureMode==='refusal'){answer.textContent='该内容涉嫌违反使用规范，请在网页反馈。';return;}
 const value='The sample institute was founded in 2020.';
'''+s[b:]
s=s.replace("setTimeout(()=>{answer.textContent=value;},100);", "setTimeout(()=>{answer.textContent=value;const link=document.createElement('a');link.href='https://example.org/registry';link.title='Registry';answer.append(link);},100);")
p.write_text(s,encoding='utf-8')
p=Path('tests/test_web_models.py');s=p.read_text(encoding='utf-8')
s=s.replace("assert report['summary']['counts']['supported']==1", "assert report['summary']['counts']['supported']==0\n    assert report['summary']['counts']['insufficient']==1\n    assert report['report_type']=='web_collection'\n    assert report['collected_links'][0]['verified'] is False")
s=s.replace("assert report['usage']['calls']==4","assert report['usage']['calls']==2")
s=s.replace("[window.sends,window.newChats]","[window.sends,window.newChats,window.lastPrompt]")
s=s.replace("==[2,2]", "==[1,1,data['text']]").replace("==[3,3]", "==[2,2,'test original']")
s=s.replace("{'task':'verify'},timeout=", "{'input':'test original'},timeout=")
s=s.replace("assert result['claims']", "assert result['answer']=='The sample institute was founded in 2020.'")
s += '''\n\ndef test_refusal_stops_without_resend(browser_models):
    manager,port=browser_models
    identifier=connect(manager,port)
    async def set_mode():
        await manager.runtime[identifier]['page'].evaluate("window.fixtureMode='refusal'")
    manager._run(set_mode())
    with pytest.raises(ValueError,match='网站返回拒答'):
        manager.call(identifier,'ignored internal prompt',{'input':'User question'},timeout=15)
    async def inspect():return await manager.runtime[identifier]['page'].evaluate('[window.sends,window.lastPrompt]')
    assert manager._run(inspect())==[1,'User question']
'''
p.write_text(s,encoding='utf-8')
p=Path('tests/web_models_ui_smoke.py');s=p.read_text(encoding='utf-8-sig').replace("assert page.locator('.claim-row .label.green').count()==1", "assert page.locator('.claim-row .label.gray').count()==1\n        expect(page.locator('.collection-notice')).to_be_visible()")
p.write_text(s,encoding='utf-8')
p=Path('static/app.js');s=p.read_text(encoding='utf-8')
s=s.replace("${state.report?reportView():''}","${state.report?.report_type==='web_collection'?'<div class=\"alert info collection-notice\">网页信息收集：只发送了你的原文。回答和链接尚未核实；请在「模型对比」查看完整回答，在「证据来源」查看出处线索。</div>':''}${state.report?reportView():''}")
s=s.replace('function tabContent(){const r=state.report;', '''function tabContent(){const r=state.report;
 if(state.tab==='evidence'&&r.report_type==='web_collection')return `<div class="panel-content"><div class="help-text">以下是回答区域中的链接线索，未访问原文或核实支持关系。</div>${(r.collected_links||[]).map(link=>`<div class="source-card"><h3>${esc(link.title||link.url)}</h3><p>${esc(link.model_name)} · 未核实</p><a href="${safeUrl(link.url)}" target="_blank" rel="noopener noreferrer">${esc(link.url)}</a></div>`).join('')||'<div class="empty-state">回答中没有提取到出处链接。</div>'}${r.sources.map(sourceCard).join('')}</div>`;
''')
s=s.replace("r.sources.length],['models'", "r.sources.length+(r.collected_links?.length||0)],['models'")
s=s.replace('<p class="model-answer">','<p class="model-answer" style="white-space:pre-wrap">')
p.write_text(s,encoding='utf-8')
p=Path('static/web-models.js');s=p.read_text(encoding='utf-8').replace('自动识别页面并优先新建对话；识别不到新建入口时复用当前对话，报告会注明。执行时请不要手动操作这些聊天页。','每个网页只发送你的原文一次，然后收集自然语言回答。是否联网搜索由网站当前模式决定；收集结果在本地整理，不再下发额外审核指令。')
p.write_text(s,encoding='utf-8')
p=Path('app/core.py');s=p.read_text(encoding='utf-8');needle='    for claim in report["claims"]:\n'
s=s.replace(needle,'''    if report.get("report_type") == "web_collection":
        rows.extend(["## 网页原始回答（未核实）", ""])
        for model in report["models"]:
            rows.extend([f"### {model['name']} · {model['status']}", model['answer'], ""])
        rows.extend(["## 出处线索（未核实）", ""])
        for link in report.get("collected_links",[]): rows.append(f"- {link['title']} — {link['url']}")
        rows.append("")
'''+needle,1)
p.write_text(s,encoding='utf-8')
