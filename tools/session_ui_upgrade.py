from pathlib import Path
p=Path('static/web-models.js');s=p.read_text(encoding='utf-8')
s=s.replace('state.webNeedsMapping=new Set();','state.webDrafts={};\nstate.webSlotCount=3;')
a=s.index('function webModelsPanel(){');b=s.index('function webModelSelection()',a)
s=s[:a]+'''function webModelsPanel(){
  const w=state.webModels;
  const count=Math.max(3,state.webSlotCount,w.connections.length);
  const rows=Array.from({length:count},(_,index)=>{
    const c=w.connections[index];
    const value=state.webDrafts[index]??c?.url??'';
    return `<article class="web-session-row" data-web-slot="${index}"><label class="field"><span>聊天网页地址 ${index+1}</span><input type="url" data-web-url="${index}" value="${esc(value)}" placeholder="输入聊天网页地址，如 https://…" ${state.webBusy?'disabled':''}></label><div class="web-session-actions"><button type="button" class="secondary" data-web-action="slot-open" data-slot="${index}" ${state.webBusy||c?.busy?'disabled':''}>${icon('external')}打开 Edge</button><button type="button" class="primary" data-web-action="record" data-web-id="${esc(c?.id||'')}" ${!c||state.webBusy||c.busy?'disabled':''}>${textHtml('web.record','记录')}</button>${c?`<button type="button" class="text-button" data-web-action="remove-confirm" data-web-id="${esc(c.id)}" ${state.webBusy||c.busy?'disabled':''}>移除</button>`:''}</div><p class="help-text web-session-state">${c?.ready?'已记录会话 · 下次打开复用登录状态（网站让登录过期时需重新登录）':c?'Edge 已准备好，请自行登录到对话界面，然后点击记录。':'填入网址 → 打开 Edge → 登录 → 记录'}${c?.busy?' · 正在执行任务':''}</p>${c?.last_error?`<p class="web-inline-error">${esc(c.last_error)}</p>`:''}</article>`;
  }).join('');
  return `<section class="card web-models-panel" id="web-models-panel"><div class="section-heading"><div><div class="eyebrow">BROWSER SESSION</div><h2>${textHtml('web.title','第三方 WEB 对话端模型调用')}</h2></div><button type="button" class="secondary" data-web-action="refresh" ${state.webBusy?'disabled':''}>${icon('history')}刷新状态</button></div><p class="web-description">${textHtml('web.description','输入网页地址，打开 Edge 自行登录，点击记录保存当前会话。以后复用登录状态，发送任务时自动识别聊天页面。')}</p><div class="web-session-list">${rows}</div><button type="button" class="text-button" data-web-action="add-slot">＋ 添加网页地址</button>${state.webNotice?`<div class="alert info" role="status">${state.webBusy?'处理中… ':''}${esc(state.webNotice)}</div>`:''}${!w.available?'<div class="alert error">请运行 install_web_models.bat 安装网页组件，然后重启。</div>':''}<p class="help-text">记录只保存浏览器会话，不发送消息、不需要点选位置。核查时会将任务发送到选中的网站；无法识别的页面会提示暂不兼容，不再要求录制操作。</p><div class="settings-actions"><button type="button" class="secondary" data-web-action="use">${icon('check')}只使用网页模型核查</button></div></section>`;
}
'''+s[b:]
s=s.replace('还没有通过测试的网页模型。','还没有已记录的网页会话。').replace('每个核查阶段自动新建对话，发送后请不要手动操作这些聊天页。','自动识别页面并优先新建对话；识别不到新建入口时复用当前对话，报告会注明。执行时请不要手动操作这些聊天页。')
s=s.replace("action==='record'||action==='finish'||action==='check'?'正在记录并验证收发能力，通常需要等待网页回复。请保持 Edge 打开。'", "action==='record'?'正在保存当前登录会话，不会发送消息…'")
s=s.replace("    if(result.needs_mapping)state.webNeedsMapping.add(result.id);\n    else if(result.id)state.webNeedsMapping.delete(result.id);\n",'')
s=s.replace("  if(el.id==='web-site-preset')$('#web-site-url').value=el.value;",'')
a=s.index("    if(action==='add'){");b=s.index("    if(action==='remove-confirm')",a)
s=s[:a]+'''    if(action==='add-slot'){state.webSlotCount=Math.max(state.webSlotCount,state.webModels.connections.length)+1;render();return;}
    if(action==='slot-open'){
      const index=Number(el.dataset.slot);
      let url=document.querySelector(`[data-web-url="${index}"]`).value.trim();
      if(!url)throw Error('请先填写聊天网页地址');
      if(!/^https?:\\/\\//i.test(url))url='https://'+url;
      const existing=state.webModels.connections[index];
      if(existing && url!==existing.url)throw Error('这行已有会话。若要更换网站，请先移除，或在空白地址栏添加，避免丢失原登录。');
      await webAction('open',existing?{id:existing.id}:{url,name:new URL(url).hostname});
      delete state.webDrafts[index];render();return;
    }
'''+s[b:]
s=s.replace("    if(action==='remove')closeModal();", "    if(action==='remove'){closeModal();state.webDrafts={};}")
s += "\ndocument.addEventListener('input',event=>{if(event.target.dataset.webUrl!==undefined)state.webDrafts[event.target.dataset.webUrl]=event.target.value;});\n"
p.write_text(s,encoding='utf-8')
p=Path('static/ui-text.json');import json
c=json.loads(p.read_text(encoding='utf-8-sig'));c['web.description']='输入聊天网页地址，打开 Edge 自行登录，点击记录保存当前会话。以后复用登录状态，发送任务时自动识别聊天页面。'
p.write_text(json.dumps(c,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
p=Path('app/pipeline.py');s=p.read_text(encoding='utf-8')
s=s.replace('    if transport == "web":\n        log("网页模型",', '''    if transport == "web":
        if any(m.get('conversation_isolation') == 'existing_conversation' for m in model_results):
            errors.append('部分网页未识别到新建对话入口，抽取阶段复用了当前对话，可能受历史上下文影响。')
        log("网页模型",''')
s=s.replace('reviews.append({"model_id": m["id"], "judgments": judgments})','reviews.append({"model_id": m["id"], "judgments": judgments})\n                    if transport == "web" and _.get("conversation_isolation") == "existing_conversation":\n                        errors.append(m["name"]+"：复核阶段复用当前网页对话，可能受历史上下文影响。")')
p.write_text(s,encoding='utf-8')
