(kind) => {
 const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>8&&r.height>8&&s.visibility!=='hidden'&&s.display!=='none'&&Number(s.opacity)>.05};
 const label=e=>[e.getAttribute('aria-label'),e.getAttribute('title'),e.getAttribute('data-testid'),e.getAttribute('placeholder'),e.getAttribute('data-placeholder'),e.innerText,e.className].filter(x=>typeof x==='string').join(' ').toLowerCase();
 const disabled=e=>e.disabled||e.getAttribute('aria-disabled')==='true'||e.hasAttribute('disabled')||[...e.classList].some(c=>/^(disabled|is-disabled|ds-button--disabled|ds-icon-button--disabled)$/.test(c))||getComputedStyle(e).pointerEvents==='none';
 const mark=(e,k=kind)=>{document.querySelectorAll('[data-verity-auto="'+k+'"]').forEach(x=>x.removeAttribute('data-verity-auto'));e.setAttribute('data-verity-auto',k);return '[data-verity-auto="'+k+'"]'};
 const roots=[document];
 for(let i=0;i<roots.length;i++)for(const e of roots[i].querySelectorAll('*'))if(e.shadowRoot)roots.push(e.shadowRoot);
 const query=s=>roots.flatMap(root=>[...root.querySelectorAll(s)]);
 if(kind==='input'){
  const options=query('textarea,[contenteditable="true"],[role="textbox"]').filter(e=>{
   const name=label(e), chat=/chat.input|message|composer|发消息|发送消息|输入消息|提问|聊一聊|问问/.test(name);
   return visible(e)&&!disabled(e)&&!e.readOnly&&e.getAttribute('contenteditable')!=='false'
      &&!e.closest('[role="search"],[role="searchbox"]')&&!/手机号|验证码|password|email/.test(name)
      &&(!/search|搜索/.test(name)||chat);
  });
  const scored=options.map(e=>({e,score:(e.tagName==='TEXTAREA'?20:10)+(/message|chat|prompt|输入|发送|提问|聊|询问/.test(label(e))?50:0)+Math.min(e.getBoundingClientRect().width/30,25)+e.getBoundingClientRect().top/innerHeight*15})).sort((a,b)=>b.score-a.score);
  window.__verityEditor=scored[0]?.e;
  return scored.length?mark(scored[0].e):null;
 }
 const nodes=[...new Set(query('button,[role="button"],a,[tabindex="0"],.ds-icon-button').concat(query('svg').map(e=>e.closest('button,[role="button"],[tabindex],.ds-icon-button')||e.parentElement).filter(e=>e&&getComputedStyle(e).cursor==='pointer')))].filter(visible);
 if(kind==='new_chat'){
  const found=nodes.find(e=>!disabled(e)&&/新建对话|开启新对话|新对话|新聊天|new chat|new conversation|create.conversation|start a new thread/.test(label(e))&&!/删除|delete/.test(label(e)));
  return found?mark(found):null;
 }
 if(kind==='before_fill'){
  window.__verityDisabled=new WeakMap(nodes.map(e=>[e,disabled(e)]));return null;
 }
 const editor=window.__verityEditor;
 if(!editor||!editor.isConnected)return null;
 const r=editor.getBoundingClientRect();
 let container=editor.parentElement;
 while(container&&container!==document.body){
  const cr=container.getBoundingClientRect();
  if(cr.width>=r.width&&cr.height<=Math.max(360,r.height+200)&&container.querySelector('button,[role="button"],.ds-icon-button,svg'))break;
  container=container.parentElement;
 }
 if(container===document.body)container=null;
 function arrowUp(e){
  // Geometry rather than generated CSS class names: a pointed head and narrow lower shaft.
  const svg=e.querySelector('svg');if(!svg)return false;
  const points=[];
  try{
   for(const path of svg.querySelectorAll('path,polyline,line,polygon')){
    if(!path.getTotalLength)continue;
    const n=path.getTotalLength();if(!n)continue;
    for(let i=0;i<=48;i++){const p=path.getPointAtLength(n*i/48);points.push([p.x,p.y]);}
   }
  }catch{return false;}
  if(points.length<20)return false;
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]),x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
  if(x1-x0<3||y1-y0<5)return false;
  const normalized=points.map(([x,y])=>[(x-x0)/(x1-x0),(y-y0)/(y1-y0)]);
  const top=normalized.filter(p=>p[1]<.12),bottom=normalized.filter(p=>p[1]>.72);
  const left=normalized.some(p=>p[0]<.12&&p[1]>.15&&p[1]<.65),right=normalized.some(p=>p[0]>.88&&p[1]>.15&&p[1]<.65);
  return top.length>0&&bottom.length>0&&top.every(p=>p[0]>.23&&p[0]<.77)&&bottom.every(p=>p[0]>.25&&p[0]<.75)&&left&&right;
 }
 const candidates=nodes.map(e=>{
  const l=label(e),b=e.getBoundingClientRect(),reasons=[];let score=0;
  if(disabled(e)||/停止|stop|上传|upload|attach|附件|语音|voice|mic|搜索|search|登录|login|分享|share|验证码|verify|删除|delete|新对话|new.chat/.test(l))return null;
  const nearby=Math.abs(b.bottom-r.bottom)<190&&b.right>r.left&&b.left<r.right+160;
  const right=nearby&&b.left+b.width/2>r.left+r.width*.68;
  const inComposer=container&&container.contains(e);
  const semantic=/(^|\W)(send|submit)(\W|$)|发送|提交|send.button|send_button|icon-send/.test(l);
  const svg=e.querySelector('svg');
  const arrow=arrowUp(e),namedIcon=svg&&/send|arrow-up|arrow_up|paper.?plane/.test(svg.outerHTML.toLowerCase());
  const activated=window.__verityDisabled?.get(e)===true;
  if(semantic){score+=100;reasons.push('发送语义');}
  if(arrow||namedIcon){score+=65;reasons.push(arrow?'上箭头几何':'发送图标');}
  if(inComposer){score+=20;reasons.push('同一输入容器');}
  if(right){score+=20;reasons.push('输入区右侧');}
  if(activated){score+=50;reasons.push('输入后启用');}
  if(e.type==='submit'&&editor.closest('form')&&e.closest('form')===editor.closest('form')){score+=85;reasons.push('同表单提交');}
  const positive=semantic||arrow||namedIcon||activated||reasons.includes('同表单提交');
  if(!positive||!nearby&&!inComposer)return null;
  // Hit-test: do not click buttons obscured by dialogs/overlays.
  const hit=e.getRootNode().elementFromPoint?.(b.left+b.width/2,b.top+b.height/2);
  if(hit&&!e.contains(hit)&&hit!==e)return null;
  return {e,score,reasons};
 }).filter(Boolean).sort((a,b)=>b.score-a.score);
 window.__veritySendDiagnostic=candidates.slice(0,5).map(c=>({score:c.score,reasons:c.reasons}));
 if(!candidates.length||candidates[0].score<85||candidates[1]&&candidates[0].score-candidates[1].score<15)return null;
 return mark(candidates[0].e,'send');
}
