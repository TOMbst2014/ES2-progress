'use strict';
// ES2 shared desktop/Web presentation. Workflow details and report text come from the server.
const es2SummaryLegacy=summaryView;
summaryView=function(r){
 const s=r.summary,score=s.evidence_strength;
 const auditStage=(r.stages||[]).find(x=>x.name==='证据与审核');
 const stage=s.review_completed?`已审核 ${s.review_completed}/${r.claims.length} 条`:auditStage?.detail||'尚未审核';
 return `<aside class="summary-column"><div class="card summary-card es2-summary"><div class="summary-title">可信度辅助结论</div><div class="es2-score">${score==null?'未评分':score+'<small>/100</small>'}</div><p class="score-caption">${score==null?'缺少已审核证据，不将未知记作零分':'已匹配证据的强度，不是正确概率'}</p><div class="stat-row"><div class="stat"><strong>${s.agreement_count??0}</strong><small>一致表述</small></div><div class="stat refuted"><strong>${s.conflict_count??0}</strong><small>分歧线索</small></div><div class="stat unknown"><strong>${s.scored_claims??0}/${r.claims.length}</strong><small>证据覆盖主张</small></div></div><p class="summary-label">${stage}</p><p class="summary-copy">${esc(r.answer)}</p><p class="score-footnote">模型意见一致不等于事实正确。仅将已核对的来源纳入证据强度；未评分原因见上方流程状态。</p></div></aside>`;
};
const es2ClaimLegacy=claimView;
claimView=function(c){return es2ClaimLegacy({...c,evidence_strength:c.evidence_strength==null?'未评分':c.evidence_strength});};
const es2ReportLegacy=reportView;
reportView=function(){
 const r=state.report;
 if(r.task==='news')return newsReport(r);
 const stages=(r.stages||[]).map(s=>`<div class="stage-item ${s.status}"><strong>${esc(s.name)}</strong><span>${{complete:'已完成',partial:'部分完成',pending:'待完成',not_started:'未启动',not_found:'未取得来源',not_configured:'未配置审核器',failed:'未完成'}[s.status]||esc(s.status)}</span><p>${esc(s.detail)}</p></div>`).join('');
 const votes=r.claims.map(c=>`<article class="vote-card"><div class="vote-title"><span>${esc(c.id)}</span><h3>${esc(c.text)}</h3></div><p class="vote-method">${esc(c.vote?.method_label||'未完成比较')}</p><div class="vote-tally">${c.vote?.method==='local_text'?'相同表述':'支持'} <b>${c.vote?.support||0}</b> · ${c.vote?.method==='local_text'?'数值冲突':'反对'} <b>${c.vote?.refute||0}</b> · 未形成可核验立场 <b>${c.vote?.uncertain||0}</b> · 总模型 ${c.vote?.total||r.models.length}</div><div class="vote-positions">${(c.vote?.positions||[]).map(p=>`<details><summary><span>${esc(p.model_name||p.name)}</span><span class="label ${p.stance==='supports'?'green':p.stance==='refutes'?'red':'gray'}">${esc(p.label)}</span></summary><p>${esc(p.quote||'没有连续引文，不能据此形成支持或反驳票。')}</p></details>`).join('')}</div><p class="review-note">审核结果：${esc(c.review_note||'尚未完成')}</p>${c.source_matches?.length?`<p class="help-text">原文匹配线索 ${esc(c.source_matches.join('、'))}；仅为检索线索，不自动当作支持。</p>`:''}</article>`).join('');
 return `<div class="workflow-stages">${stages}</div><section class="card analysis-preview"><div class="section-heading"><h2>分析报告预览</h2><button class="secondary" data-action="report-copy">复制全文</button></div><pre id="analysis-report-text" tabindex="0">${esc(r.analysis_text||'报告正在整理。')}</pre></section><section class="card votes-panel"><div class="section-heading"><h2>模型投票与审核</h2><small>点击模型行展开原文依据</small></div>${votes||'<p class="help-text">尚未收到可比较的回答，请查看下方模型结果和错误。</p>'}</section>`+es2ReportLegacy();
};
const es2SettingsLegacy=settingsView;
settingsView=function(){return `<div class="card onboarding"><h2>先连接模型，再选择审核方式</h2><ol><li>在下方填写网页地址，打开 Edge 登录并记录；也可配置原有 API 模型。</li><li>只收集回答也能看到比较和报告；要做语义事实审核，启用下方“独立审核器”。</li><li>补充证据片段，或开启有密钥的检索服务。没有证据时保留“未评分”。</li></ol><p>独立审核器是额外的 API 或本地模型。启用后会接收问题、模型回答和证据；网页仍只收到原文。审核器会额外调用最多两次。</p></div>`+es2SettingsLegacy();};
document.addEventListener('click',async e=>{
 if(e.target.closest('[data-action=report-copy]')){
  try{await navigator.clipboard.writeText(state.report.analysis_text||'');toast('分析报告已复制');}catch{toast('请在预览窗口选中文字复制，或导出 TXT。');}
 }
});

