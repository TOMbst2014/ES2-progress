'use strict';
function newsMetadata(){
  const fields=[['title','新闻标题','text'],['url','原文链接','url'],['published_at','发布日期','date'],['as_of','仅采用此日期及以前发布的资料','date']];
  return '<details class="news-meta"><summary>新闻出处与日期（选填）</summary>'+fields.map(([key,label,type])=>
    `<label class="field"><span>${label}</span><input data-article="${key}" type="${type}" value="${esc(state.article[key]||'')}" ${state.busy?'disabled':''}></label>`).join('')+'</details>';
}
function sourceFields(s){
  return `<fieldset class="news-source"><legend>来源资料</legend>${[['title','资料标题'],['url','来源网址'],['publisher','发布方'],['published_at','发布日期'],['origin_group','同源转载分组（选填）'],['excerpt','证据原文']].map(([key,label])=>
    `<label class="field"><span>${label}</span>${key==='excerpt'?`<textarea data-key="excerpt">${esc(s.excerpt||'')}</textarea>`:`<input data-key="${key}" type="${key==='published_at'?'date':key==='url'?'url':'text'}" value="${esc(s[key]||'')}">`}</label>`).join('')}<button class="text-button" data-news="remove">移除此来源</button></fieldset>`;
}
function newsSources(){
  showModal('补充本次核查的来源','<div id="news-sources">'+(state.sources.length?state.sources:[{}]).map(sourceFields).join('')+'</div><button class="secondary" data-news="add">添加来源</button>',
    '<button class="secondary" data-action="close-modal">取消</button><button class="primary" data-news="save">仅用于本次</button>');
}
document.addEventListener('input',e=>{if(e.target.dataset.article)state.article[e.target.dataset.article]=e.target.value;});
document.addEventListener('click',async e=>{
  const btn=e.target.closest('[data-news]');if(!btn)return;
  try{
    switch(btn.dataset.news){
      case 'recheck':{
        const box=$('#news-facts'),message=$('#fact-message');
        const lines=box.value.split(/\n+/).map(s=>s.trim()).filter(Boolean);
        if(!lines.length||lines.length>30||lines.some(s=>!state.report.input.includes(s))){
          message.textContent='每行一条，请填写 1 至 30 条来自新闻原文的连续片段。';return;
        }
        if(state.text!==state.report.input){message.textContent='输入区已换成另一篇新闻，请先核查当前新闻。';return;}
        state.newsDraft=lines;await analyze(true);break;
      }
      case 'add':if(document.querySelectorAll('.news-source').length<20)$('#news-sources').insertAdjacentHTML('beforeend',sourceFields({}));break;
      case 'remove':btn.closest('fieldset').remove();break;
      case 'delete-report':{
        if(!confirm('从本机删除这份核查记录？'))return;
        await api('/api/history/remove',{id:btn.dataset.id});
        if(state.report?.id===btn.dataset.id)state.report=null;
        await route();break;
      }
      case 'save':{
        const items=Array.from(document.querySelectorAll('.news-source'),el=>Object.fromEntries(Array.from(el.querySelectorAll('[data-key]'),input=>[input.dataset.key,input.value.trim()]))).filter(s=>Object.values(s).some(Boolean));
        if(items.some(s=>!s.url||safeUrl(s.url)==='#'||!s.excerpt))throw Error('每份资料需要来源网址和证据原文。');
        state.sources=items;closeModal();render();break;
      }
    }
  }catch(err){toast(err.message);}
});
function opinionCounts(v){
  const uncertain=v.uncertain??(v.positions.length-v.support-v.refute-(v.failed||0));
  const missing=v.positions.filter(p=>p.stance==='uncertain'||p.stance==='failed'||!['支持','反驳','反对'].includes(p.label));
  const reasons=missing.map(p=>esc(p.name||p.model_name)+'（'+esc(p.label||'未形成可核验立场')+'）').join('、');
  return `<div class="news-counts"><b>支持 ${v.support} 票</b><b>反驳 ${v.refute} 票</b><span>未形成可核验立场 ${uncertain} 个</span>${(v.failed||0)?`<span>收集失败 ${v.failed} 个</span>`:''}</div>
    ${reasons?`<p class="help-text">${reasons}。这些结果不算支持或反驳票；它们只表示相关资料不足以形成可核验立场。</p>`:''}`;
}

function auditVerdict(c){
  const entries=(c.evidence||[]).filter(e=>e.accepted);
  const groups=new Set(entries.map(e=>e.group||e.source_id)).size;
  const split=c.conflict||new Set(entries.map(e=>e.relation)).size>1;
  const support=c.status==='supported'&&entries.some(e=>e.relation==='supports');
  const refute=c.status==='refuted'&&entries.some(e=>e.relation==='refutes');
  const hasScore=!split&&(support||refute)&&Number.isFinite(c.evidence_strength);
  const value=hasScore?Math.min(100,Math.max(0,Math.round(c.evidence_strength))):null;
  const verdict=split?'证据冲突，暂时无法判断':refute?'已有反驳证据，暂不建议采信':
    support?(groups>1?'多组证据支持，较可信':'有证据支持，初步可信'):'证据不足，暂时无法判断';
  const note=hasScore?`已采纳 ${entries.length} 条${refute?'反驳':'支持'}引文，来自 ${groups} 个来源组。${groups===1?'建议再核对其他独立来源。':''}`:'';
  return `<div class="fact-verdict ${hasScore?(support?'positive':'negative'):'unrated'}">
    <div class="fact-ring" style="--fill:${value??0}%" role="img" aria-label="证据强度 ${value===null?'未评分':value+' 分，满分 100 分'}">
      <div>${value===null?'<strong>未评分</strong>':`<strong>${value}<small> / 100</small></strong>`}<span>证据强度</span></div>
    </div><div><strong>${verdict}</strong><p>${note}${esc(c.review_note||'')}</p></div></div>`;
}
function newsReport(r){
  const claimTitle=c=>`<h4>${esc(c.id)} · ${esc(c.text)}</h4>`;
  const link=(url,title)=>`<a class="news-link" href="${safeUrl(url)}" target="_blank" rel="noopener noreferrer">${esc(title||url)}</a>`;
  const src=Object.fromEntries(r.sources.map(s=>[s.id,s]));
  const showDate=s=>s?esc(s):'未知';
  const sourceMeta=s=>s?`<dl class="news-source-meta"><dt>标题</dt><dd>${esc(s.title||'未知')}</dd><dt>发布方</dt><dd>${esc(s.publisher||'未知')}</dd><dt>发布时间</dt><dd>${showDate(s.published_at)}</dd><dt>检索时间</dt><dd>${showDate(s.retrieved_at)}</dd><dt>原始来源组</dt><dd>${esc(s.origin_group||'未知（暂按网址主机分组）')}</dd><dt>取得方式</dt><dd>${esc(provenance[s.provenance]||s.provenance||'未知')}</dd><dt>URL</dt><dd>${link(s.url)}</dd></dl>`:'';
  const panel=(id,title,body)=>`<section class="card news-panel news-panel-${id}"><h3>${id} · ${title}</h3>${body}</section>`;
  const factRows=r.claims.map(c=>`<article class="news-row">${claimTitle(c)}${Object.entries(c.fields||{}).filter(([,v])=>v.length).map(([k,v])=>`<span class="label gray">${esc(k)}：${esc(v.join('、'))}</span>`).join(' ')}</article>`).join('');
  const facts=`<p class="news-article">${esc(r.input)}</p>${r.article?.url?link(r.article.url):''}<p class="help-text">${r.extraction==='fallback'?'模型拆分未完成，以下是按标点保留的候选句。':r.extraction==='edited'?'使用你修改后的原文事实。':'系统按原文拆分。'} 未显示的字段表示未提取。</p>${factRows||'<p>没有提取到可核查的事实。</p>'}<label class="field"><span>修改拆分结果（每行一条原文事实）</span><textarea id="news-facts" rows="3" spellcheck="false" ${state.busy?'disabled':''}>${esc(r.claims.map(c=>c.text).join('\n'))}</textarea></label><button class="secondary" data-news="recheck" ${state.busy?'disabled':''}>按修改结果重新核查</button><p id="fact-message" role="status"></p>`;
  const models=r.models.map(m=>{const links=m.links?.length?m.links:(r.collected_links||[]).filter(l=>l.model_id===m.id||l.model_name===m.name);return `<article class="news-row"><strong>${esc(m.name)}</strong> <span class="label ${m.status==='success'?'green':'red'}">${m.status==='success'?'已收到回答':'收集失败'}</span><p>${showDate(m.received_at)}${m.latency_ms!=null?` · ${(m.latency_ms/1000).toFixed(1)} 秒`:''}</p>${m.status==='success'?`<details><summary>查看原始回答</summary><p class="news-article">${esc(m.answer)}</p></details>`:`<p>${esc(m.answer)}</p>`}${links.length?`<ul>${links.map(l=>`<li>${link(l.url,l.title)} · 出处线索</li>`).join('')}</ul>`:''}</article>`;}).join('');
  const votes=r.claims.map(c=>{const v=c.vote;if(!v||!v.positions.length)return '';return `<article class="news-row">${claimTitle(c)}${opinionCounts(v)}${v.positions.map(p=>`<p><strong>${esc(p.name)}</strong> · ${esc(p.label)}${p.quote?`<span class="quote">${esc(p.quote)}</span>`:''}</p>`).join('')}</article>`;}).join('');
  const collect=`<p>${r.models.filter(m=>m.status==='success').length} / ${r.models.length} 个模型返回。意见票按原回答归纳，仅用于比较，链接须读到原文后才能审核。</p>${votes}${models||'<p>本轮没有网页或 API 收集模型结果。</p>'}`;
  const ar=r.auditor_run||{}, nli=r.specialist;
  const auditState=ar.candidates===0?'没有匹配的来源片段，本轮跳过证据审核。':ar.ready===false?'独立审核器未配置或与收集模型重复。':ar.candidates!=null?`已审核 ${ar.completed}/${ar.candidates} 条有候选资料的事实。`:'见逐条审核结果。';
  const evidence=r.claims.map(c=>`<article class="news-row">${claimTitle(c)}${auditVerdict(c)}${(c.evidence||[]).map(e=>`<div class="evidence-line"><strong>${esc(e.source_id)} · 审核器：${e.relation==='refutes'?'反驳':'支持'}</strong><blockquote class="quote">${esc(e.quote)}</blockquote>${e.nli?`<p>NLI：${esc(e.nli)}${e.needs_review?' · 与审核器方向相反，建议对照完整来源复核。':''}</p>`:''}</div>`).join('')}${(c.candidate_passages||[]).map(p=>`<div class="news-passage"><strong>${esc(p.source_id)} · 候选来源片段</strong>${sourceMeta(src[p.source_id])}<blockquote class="quote">${esc(p.excerpt)}</blockquote></div>`).join('')||'<p class="help-text">没有匹配的来源片段。</p>'}</article>`).join('');
  const used=new Set(r.claims.flatMap(c=>(c.candidate_passages||[]).map(p=>p.source_id)));
  const otherSources=r.sources.filter(s=>!used.has(s.id)).map(s=>`<article class="news-row"><strong>${esc(s.id)} · 本轮未送审的资料</strong>${sourceMeta(s)}<blockquote class="quote">${esc(s.excerpt)}</blockquote></article>`).join('');
  const audit=`<p><strong>${esc(ar.model||r.audit?.model||'独立审核器')}</strong> · ${esc(auditState)}</p>${ar.ollama?`<p>${esc(ar.ollama.message)}</p>`:''}${ar.fetched!=null?`<p>网页链接线索读到 ${ar.fetched} 份正文；其他资料见来源标记。</p>`:''}${nli?`<p>NLI · ${esc(nli.status)}。判读 ${nli.pairs} 对；支持完整主张 ${nli.agreements??'—'} 对；引文相关但不完整 ${nli.neutral??0} 对；把握不足 ${nli.uncertain??'—'} 对；明确相反 ${nli.disagreements} 对。</p><p class="help-text">NLI 只检查引文能否覆盖完整主张。引文相关但不完整不等于新闻为假；明确相反时才暂不采纳该引文。</p>`:''}<p class="help-text">圆环表示支持或反驳该事实的证据有多充分。分数不代表事实为真的概率，模型票数不参与计算。</p>${evidence}${otherSources}`;
  const exp=fmt=>`<a class="secondary" download href="/api/export?id=${encodeURIComponent(r.id)}&format=${fmt}">${fmt==='txt'?'导出 TXT':'导出 Word'}</a>`;
  const report=`<p><strong>${esc(r.answer)}</strong></p><p>证据覆盖 ${r.summary.coverage}% · ${r.usage.calls} 次调用 · ${(r.duration_ms/1000).toFixed(1)} 秒</p>${r.claims.map(c=>`<article class="news-row">${claimTitle(c)}<p>${esc(c.label)} · ${esc(c.review_note)}</p></article>`).join('')}<ul>${r.limitations.map(msg=>`<li>${esc(msg)}</li>`).join('')}</ul><div class="news-export">${exp('txt')} ${exp('docx')} <button class="secondary" data-action="report-copy">复制全文</button></div>`;
  return `<section aria-label="新闻核查结果" class="news-results"><h2>新闻核查结果</h2>${r.article?.title?`<p>${esc(r.article.title)}</p>`:''}<div class="news-grid">${panel(1,'新闻原文与事实拆分',facts)}${panel(2,'信息收集模型',collect)}${panel(3,'独立审核器与证据',audit)}${panel(4,'核查报告',report)}</div></section>`;
}

