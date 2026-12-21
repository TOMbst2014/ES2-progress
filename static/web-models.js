'use strict';
// Third-party web-chat settings and connection recording. API form remains unchanged.
state.modelSource='api';
state.webIds=[];
state.webModels={connections:[],presets:[],available:true};
state.webBusy=false;
state.webNotice='';
state.webDrafts={};
state.webSlotCount=3;

async function refreshWebModels(){
  state.webModels=await api('/api/web-models');
  const ready=state.webModels.connections.filter(c=>c.ready);
  state.webIds=state.webIds.filter(id=>ready.some(c=>c.id===id));
  if(!state.webIds.length)state.webIds=ready.slice(0,5).map(c=>c.id);
}
function webModelsPanel(){
  const w=state.webModels;
  const count=Math.max(3,state.webSlotCount,w.connections.length);
  const rows=Array.from({length:count},(_,index)=>{
    const c=w.connections[index];
    const value=state.webDrafts[index]??c?.url??'';
    return `<article class="web-session-row" data-web-slot="${index}"><label class="field"><span>聊天网页地址 ${index+1}</span><input type="url" data-web-url="${index}" value="${esc(value)}" placeholder="输入聊天网页地址，如 https://…" ${state.webBusy?'disabled':''}></label><div class="web-session-actions"><button type="button" class="secondary" data-web-action="slot-open" data-slot="${index}" ${state.webBusy||c?.busy?'disabled':''}>${icon('external')}打开 Edge</button><button type="button" class="primary" data-web-action="record" data-web-id="${esc(c?.id||'')}" ${!c||state.webBusy||c.busy?'disabled':''}>${textHtml('web.record','记录')}</button>${c?`<button type="button" class="text-button" data-web-action="remove-confirm" data-web-id="${esc(c.id)}" ${state.webBusy||c.busy?'disabled':''}>移除</button>`:''}</div><p class="help-text web-session-state">${c?.ready?'已记录会话 · 下次打开复用登录状态（网站让登录过期时需重新登录）':c?'Edge 已准备好，请自行登录到对话界面，然后点击记录。':'填入网址 → 打开 Edge → 登录 → 记录'}${c?.busy?' · 正在执行任务':''}</p>${c?.last_error?`<p class="web-inline-error">${esc(c.last_error)}</p>`:''}</article>`;
  }).join('');
  return `<section class="card web-models-panel" id="web-models-panel"><div class="section-heading"><div><div class="eyebrow">BROWSER SESSION</div><h2>${textHtml('web.title','第三方 WEB 对话端模型调用')}</h2></div><button type="button" class="secondary" data-web-action="refresh" ${state.webBusy?'disabled':''}>${icon('history')}刷新状态</button></div><p class="web-description">${textHtml('web.description','输入网页地址，打开 Edge 自行登录，点击记录保存当前会话。以后复用登录状态，发送任务时自动识别聊天页面。')}</p><div class="web-session-list">${rows}</div><button type="button" class="text-button" data-web-action="add-slot">＋ 添加网页地址</button>${state.webNotice?`<div class="alert info" role="status">${state.webBusy?'处理中… ':''}${esc(state.webNotice)}</div>`:''}${!w.available?'<div class="alert error">请运行 install_web_models.bat 安装网页组件，然后重启。</div>':''}<p class="help-text">记录只保存浏览器会话，不发送消息、不需要点选位置。核查时会将任务发送到选中的网站；无法识别的页面会提示暂不兼容，不再要求录制操作。</p><div class="settings-actions"><button type="button" class="secondary" data-web-action="use">${icon('check')}使用网页回答并分析</button></div></section>`;
}
function webModelSelection(){
  const connections=state.webModels.connections.filter(c=>c.ready);
  const selected=connections.filter(c=>state.webIds.includes(c.id));
  return `<section class="web-selection"><div class="web-choice"><span>调用方式</span><select id="model-source-select" aria-label="模型调用方式" ${state.busy?'disabled':''}>${state.task==='news'?`<option value="sources" ${state.modelSource==='sources'?'selected':''}>使用已配置模型核查事实</option>`:''}<option value="api" ${state.modelSource==='api'?'selected':''}>原有 API / 本地模型</option><option value="web" ${state.modelSource==='web'?'selected':''}>聊天网页</option></select>${state.task==="news"&&state.modelSource!=="sources"?`<button type="button" class="secondary" data-web-action="hints" ${state.busy?"disabled":""}>收集提示词</button>`:""}</div>${state.modelSource==='web'?`<details class="web-selected-details"><summary>聊天网页：已选择 ${selected.length} 个</summary><div class="web-selected-list">${connections.map(c=>`<label><input type="checkbox" data-web-select="${esc(c.id)}" ${state.webIds.includes(c.id)?'checked':''} ${state.busy?'disabled':''}>${esc(c.name)}</label>`).join('')||'<span class="help-text">还没有已记录的聊天网页。请先到模型设置添加地址并登录。</span>'}<button class="text-button" data-page="settings">管理聊天网页</button></div><p class="help-text">原文和已保存的收集提示会一起发送一次。网页回答收集完成后，系统再用已配置的独立审核器核查证据；网页模型未响应时会显示具体失败原因。</p></details>`:''}</section>`;
}
async function webAction(action,payload){
  if(state.webBusy)return;
  state.webBusy=true;
  state.webNotice=action==='open'?'正在打开专用 Edge，请稍候…':action==='record'?'正在保存当前登录会话，不会发送消息…':'正在处理连接…';
  render();
  try{
    const response=await api('/api/web-models/'+action,payload);
    let result;
    for(;;){
      await new Promise(resolve=>setTimeout(resolve,800));
      const job=await api('/api/web-models/jobs/'+response.job_id);
      if(job.status==='error')throw Error(job.error);
      if(job.status==='complete'){result=job.result;break;}
    }
    state.webNotice=result.message;
    await refreshWebModels();
  }catch(error){state.webNotice=error.message;toast(error.message);try{await refreshWebModels();}catch{}}
  finally{state.webBusy=false;render();}
}
document.addEventListener('change',event=>{
  const el=event.target;

  if(el.id==='model-source-select'){state.modelSource=el.value;render();}
  if(el.dataset.webSelect){
    state.webIds=el.checked?[...new Set([...state.webIds,el.dataset.webSelect])]:state.webIds.filter(id=>id!==el.dataset.webSelect);
    render();
  }
});
document.addEventListener('click',async event=>{
  const el=event.target.closest('[data-web-action]');if(!el)return;
  const action=el.dataset.webAction;
  try{
    if(action==='hints'){
      showModal('收集提示词',`<label class="field"><span>每行一条，保存后自动追加到每次新闻收集的提问末尾。清空可只发送原文。</span><textarea id="collection-hints" rows="6">${esc((state.config.collection_hints||[]).join('\n'))}</textarea></label>`,
        '<button type="button" class="primary" data-web-action="save-hints">保存提示词</button>');return;
    }
    if(action==='save-hints'){
      const hints=$('#collection-hints').value.split(/\r?\n/).map(line=>line.trim()).filter(Boolean);
      const result=await api('/api/collection-hints',{hints});
      state.config.collection_hints=result.hints;closeModal();toast('收集提示词已保存');return;
    }
    if(action==='refresh'){await refreshWebModels();render();toast('网页状态已刷新');return;}
    if(action==='use'){await refreshWebModels();state.webIds=state.webModels.connections.filter(c=>c.ready).slice(0,5).map(c=>c.id);state.modelSource='web';state.mode='live';location.hash='workspace';render();return;}
    if(action==='add-slot'){state.webSlotCount=Math.max(state.webSlotCount,state.webModels.connections.length)+1;render();return;}
    if(action==='slot-open'){
      const index=Number(el.dataset.slot);
      let url=document.querySelector(`[data-web-url="${index}"]`).value.trim();
      if(!url)throw Error('请先填写聊天网页地址');
      if(!/^https?:\/\//i.test(url))url='https://'+url;
      const existing=state.webModels.connections[index];
      if(existing && url!==existing.url)throw Error('这行已有会话。若要更换网站，请先移除，或在空白地址栏添加，避免丢失原登录。');
      await webAction('open',existing?{id:existing.id}:{url,name:new URL(url).hostname});
      delete state.webDrafts[index];render();return;
    }
    if(action==='remove-confirm'){
      const id=el.dataset.webId;
      showModal('移除网页连接', '<p class="modal-description">这会移除此连接，并清除见真专用 Edge 中该网站的登录数据。日常 Edge 的浏览记录不受影响。</p>',`<button class="secondary" data-action="close-modal">取消</button><button class="primary" data-web-action="remove" data-web-id="${esc(id)}">确认移除</button>`);return;
    }
    if(action==='remove'){closeModal();state.webDrafts={};}
    await webAction(action,{id:el.dataset.webId});
  }catch(error){toast(error.message);}
});

document.addEventListener('input',event=>{if(event.target.dataset.webUrl!==undefined)state.webDrafts[event.target.dataset.webUrl]=event.target.value;});
