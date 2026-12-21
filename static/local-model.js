'use strict';
let localModelBusy=false;
let localModelMessage='点击刷新，检查已保存的本地审核器配置。';
let localModelCheck=0;

function localModelPanel(){
  return `<section class="card onboarding" id="local-model-panel"><h2>本地审核模型</h2><p>核查时会自动启动本机 Ollama 并加载已安装的审核模型，也可在这里提前启动。</p><p id="local-model-status" role="status">${esc(localModelMessage)}</p><div class="settings-actions"><button type="button" class="primary" data-local-model="start" ${localModelBusy?'disabled':''}>${localModelBusy?'正在启动和加载…':'启动本地模型'}</button><button type="button" class="secondary" data-local-model="refresh" ${localModelBusy?'disabled':''}>刷新状态</button></div><p>使用下方独立审核器已保存的地址与模型名称。首次加载可能需要一两分钟；闲置释放后会在下次审核时重新加载。</p></section>`;
}

function paintLocalModel(){
  const panel=document.querySelector('#local-model-panel');
  if(panel)panel.outerHTML=localModelPanel();
}

async function refreshLocalModel(){
  if(localModelBusy)return;
  const check=++localModelCheck;
  try{
    const result=await api('/api/ollama/status');
    if(check!==localModelCheck)return;
    localModelMessage=result.message;
  }catch(error){if(check!==localModelCheck)return;localModelMessage=error.message;}
  paintLocalModel();
}

document.addEventListener('click',async event=>{
  const button=event.target.closest('[data-local-model]');
  if(!button||localModelBusy)return;
  if(button.dataset.localModel==='refresh'){await refreshLocalModel();return;}
  localModelCheck++;
  localModelBusy=true;
  localModelMessage='正在启动 Ollama 并加载审核模型，请稍候…';
  paintLocalModel();
  try{localModelMessage=(await api('/api/ollama/start',{})).message;}
  catch(error){localModelMessage=error.message;}
  finally{localModelBusy=false;paintLocalModel();}
});
