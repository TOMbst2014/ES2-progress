"""Frozen-evidence claim evaluation. All strategies share the same stored outputs."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import statistics
import time

from urllib.parse import urlsplit
from app import protocol as rules

LABELS = tuple(rules.LABELS)
PROMPT = rules.RULES + """
输出 {"label":"supported/refuted/disputed/insufficient","evidence":[{"source_id":"实际ID","relation":"supports/refutes","quote":"连续原文"}]}。
仅支持用 supported，仅反驳用 refuted，双方都有用 disputed，均无用 insufficient。"""
AUDITOR_PROMPT = '/no_think\n请独立复核每个来源，逐一排除条件不一致的引文。' + PROMPT


def model_input(row):
    fields = ('id', 'title', 'url', 'publisher', 'published_at', 'excerpt')
    return {**{k: row[k] for k in ('question', 'claim', 'as_of') if k in row},
            'sources': [{k: src[k] for k in fields if k in src} for src in row['sources']]}


def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True).encode()).hexdigest()


def load_dataset(path):
    rows=[json.loads(line) for line in Path(path).read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    if not rows:raise ValueError('数据集为空')
    ids=set();events={};origins={}
    for row in rows:
        for key in ('id','event_group','split','question','claim','sources','gold_label','gold_evidence','annotation_status'):
            if key not in row:raise ValueError(f'缺少字段 {key}')
        if row['split'] not in ('train','dev','test') or not all(isinstance(row[k], str) and row[k].strip() for k in ('id','event_group','claim','question')):
            raise ValueError('请填写有效的划分、ID、事件、主张与问题')
        if row['id'] in ids:raise ValueError('样例ID重复')
        ids.add(row['id'])
        if row['gold_label'] not in LABELS:raise ValueError('gold_label无效；待标注数据不能评测')
        if row['annotation_status'] not in ('adjudicated','synthetic'):raise ValueError('样例尚未完成标注仲裁')
        cutoff = date.fromisoformat(row.get('as_of','')) if row['annotation_status']=='adjudicated' else None
        if row['event_group'] in events and events[row['event_group']]!=row['split']:raise ValueError('同一事件跨split，可能泄漏')
        events[row['event_group']]=row['split']
        sources={s['id']:s for s in row['sources']}
        if len(sources)!=len(row['sources']):raise ValueError('来源ID重复')
        for s in sources.values():
            group = rules.confirmed_group(s.get('origin_group'))
            url = urlsplit(s.get('url', '').strip())
            if not group or not s.get('excerpt','').strip() or not s['id'].strip() or url.scheme not in ('http','https') or not url.hostname:
                raise ValueError('来源需含已确认分组、ID、URL与冻结片段')
            key = (url.netloc.lower(), url.path.rstrip('/'), url.query)
            if origins.setdefault(key, group) != group:
                raise ValueError('同一 URL 的来源分组不一致')
            if cutoff:
                if s.get('gold_relation') not in rules.RELATIONS:
                    raise ValueError('每个来源都需标注 gold_relation')
                published = date.fromisoformat(s.get('published_at','')[:10])
                retrieved = datetime.fromisoformat(s.get('retrieved_at','').replace('Z','+00:00')).date()
                if published > cutoff or retrieved < published:
                    raise ValueError('请核对发布日期、截点与检索时间')
        cited = set()
        for ev in row['gold_evidence']:
            if not valid_quote(row, ev) or (cutoff and sources[ev['source_id']]['gold_relation'] != ev['relation']):
                raise ValueError('金标准引用不合法或与来源关系不符')
            cited.add(ev['source_id'])
        if cutoff and cited != {sid for sid, src in sources.items() if src['gold_relation'] != 'neutral'}:
            raise ValueError('每个直接支持或反驳来源都需要引文')
        directions = {ev['relation'] for ev in row['gold_evidence']}
        if row['gold_label'] != rules.claim_label('supports' in directions, 'refutes' in directions):
            raise ValueError('主张标签与人工证据方向不一致')
    if len({r['annotation_status'] for r in rows}) != 1:
        raise ValueError('合成与正式数据不能混合')
    if len({r["split"] for r in rows})!=1:raise ValueError("本次评测只能使用同一个 split 的冻结样本")
    return rows


def validate_output(obj):
    if not isinstance(obj,dict) or obj.get('label') not in LABELS or not isinstance(obj.get('evidence'),list):raise ValueError('模型返回格式无效')
    for ev in obj['evidence']:
        if not isinstance(ev,dict) or not all(isinstance(ev.get(k),str) for k in ('source_id','relation','quote')):raise ValueError('引用格式无效')
    return obj


def majority(outputs):
    # Failures never count as a fabricated NEI vote. Missing majority abstains.
    count=Counter(o['result']['label'] for o in outputs if o['ok'])
    return next((label for label,n in count.items() if n>=rules.MODEL_QUORUM),'insufficient')


def citations(outputs):
    return [(o['model_id'],ev) for o in outputs if o['ok'] for ev in o['result']['evidence']]


def valid_quote(row,ev):
    s=next((s for s in row['sources'] if s['id']==ev['source_id']),None)
    return bool(s and ev['relation'] in ('supports','refutes') and rules.exact_quote(ev['quote'], s['excerpt']))


def gate(row,outputs,grouped=False,auditor=None):
    votes={}
    for model,ev in citations(outputs):
        if valid_quote(row,ev):votes.setdefault((ev['source_id'],ev['relation']),set()).add(model)
    accepted=[key for key,v in votes.items() if len(v)>=rules.MODEL_QUORUM]
    if auditor is not None:
        if not auditor['ok']:accepted=[]  # conservative veto; failed audit is a failure, not a negative vote
        else:
            endorsed={(ev['source_id'],ev['relation']) for ev in auditor['result']['evidence'] if valid_quote(row,ev)}
            accepted=[key for key in accepted if key in endorsed]
    relation_count={}
    for relation in ('supports','refutes'):
        groups={next(rules.confirmed_group(s['origin_group']) for s in row['sources'] if s['id']==sid) if grouped else sid for sid,rel in accepted if rel==relation}
        relation_count[relation]=len(groups)
    # Fixed threshold in both ablation branches; only the deduplication unit changes.
    support=relation_count['supports']>=rules.SOURCE_QUORUM;refute=relation_count['refutes']>=rules.SOURCE_QUORUM
    label=rules.claim_label(support, refute)
    used=[ev for _,ev in citations(outputs) if (ev['source_id'],ev['relation']) in accepted and valid_quote(row,ev) and relation_count[ev['relation']]>=rules.SOURCE_QUORUM]
    unique={digest(ev):ev for ev in used}
    return label,list(unique.values())


def variants(row,record):
    outputs=record['models'];audit=record.get('auditor')
    result=[]
    for i in range(3):
        o=outputs[i]
        result.append((f'B1_single_{i+1}',o['result']['label'] if o['ok'] else 'insufficient',[o],o['result']['evidence'] if o['ok'] else [],False))
    result.append(('B2_majority',majority(outputs),outputs,[ev for _,ev in citations(outputs)],True))
    for grouped,audited,name in [(False,False,'B3_evidence'),(True,False,'A1_grouped'),(False,True,'A2_auditor'),(True,True,'A3_grouped_auditor')]:
        if audited and audit is None:continue
        label,ev=gate(row,outputs,grouped,audit if audited else None)
        result.append((name,label,outputs+([audit] if audited else []),ev,True))
    derived=[]
    for name,label,calls,ev,parallel in result:
        models=calls[:3] if parallel else calls
        delay=max(o['latency_ms'] for o in models) if parallel else calls[0]['latency_ms']
        if len(calls)>3:delay+=calls[3]['latency_ms']
        # Semantic correctness requires human annotated evidence; existence alone is separate.
        correct=sum(valid_quote(row,e) and any(g['source_id']==e['source_id'] and g['relation']==e['relation'] and g['quote'].strip() in e['quote'].strip() for g in row['gold_evidence']) for e in ev)
        derived.append({'variant':name,'id':row['id'],'gold':row['gold_label'],'predicted':label,
                        'failed':any(not o['ok'] for o in calls),'estimated_latency_ms':delay,
                        'logical_calls':sum(o['calls'] for o in calls),'tokens':sum(o['tokens'] for o in calls),
                        'call_failures':sum(not o['ok'] for o in calls),'model_requests':len(calls),
                        'citations':len(ev),'valid_citations':sum(valid_quote(row,e) for e in ev),'correct_citations':correct})
    return derived


def ratio(a,b):return a/b if b else None


def classification(rows, labels, merge_conflicts=False):
    per={};matrix={g:{p:0 for p in labels} for g in labels}
    def mapped(label):
        return 'insufficient' if merge_conflicts and label=='disputed' else label
    for r in rows:
        matrix[mapped(r['gold'])][mapped(r['predicted'])]+=1
    for label in labels:
        tp=matrix[label][label];fp=sum(matrix[g][label] for g in labels if g!=label);fn=sum(matrix[label][p] for p in labels if p!=label)
        precision=tp/(tp+fp) if tp+fp else 0;recall=tp/(tp+fn) if tp+fn else 0
        per[label]={'precision':precision,'recall':recall,'f1':2*precision*recall/(precision+recall) if precision+recall else 0,'support':tp+fn}
    return {'accuracy':sum(matrix[k][k] for k in labels)/len(rows),'per_class':per,
            'macro_f1':sum(v['f1'] for v in per.values())/len(labels),'confusion_matrix':matrix}


def metrics(rows):
    lat=sorted(r['estimated_latency_ms'] for r in rows);n=len(rows)
    nei=[r for r in rows if r['gold']=='insufficient']
    return {'n':n,**classification(rows,LABELS),
            'news_three_class':classification(rows,('supported','refuted','insufficient'),True),
            'mean_latency_ms':statistics.mean(lat),'failed_cases':sum(r['failed'] for r in rows),
            'citation_precision':ratio(sum(r['correct_citations'] for r in rows),sum(r['citations'] for r in rows)),
            'quote_existence_rate':ratio(sum(r['valid_citations'] for r in rows),sum(r['citations'] for r in rows)),
            'insufficient_abstention_rate':ratio(sum(r['predicted']=='insufficient' and not r['failed'] for r in nei),len(nei)),
            'overall_abstention_rate':ratio(sum(r['predicted']=='insufficient' and not r['failed'] for r in rows),n),
            'failure_rate':ratio(sum(r['failed'] for r in rows),n),'call_failure_rate':ratio(sum(r['call_failures'] for r in rows),sum(r['model_requests'] for r in rows)),
            'logical_calls':sum(r['logical_calls'] for r in rows),'reported_tokens':sum(r['tokens'] for r in rows),
            'latency_p50_ms':statistics.median(lat),'latency_p95_ms':lat[max(0,__import__('math').ceil(.95*n)-1)]}


def collect(rows,cfg,path):
    from app.providers import Budget,call_model,public_config
    models=[m for m in public_config(cfg)['models'] if m['ready']]
    if len(models)!=3 or len({(m['base_url'],m['model']) for m in models})!=3:raise ValueError('正式实验需恰好三个不同且已就绪的模型')
    audit=public_config(cfg)['auditor']
    if audit.get('enabled') and not audit['ready']:raise ValueError('审核器配置不完整')
    if audit['ready'] and (audit['base_url'],audit['model']) in {(m['base_url'],m['model']) for m in models}:raise ValueError('审核器需独立接口/模型组合')
    active = models + ([audit] if audit['ready'] else [])
    if len({m['id'] for m in active}) != len(active):raise ValueError('模型 ID 重复')
    def invoke(model,data):
        budget=Budget(1);started=time.perf_counter()
        try:
            obj,_=call_model(model,AUDITOR_PROMPT if model is audit else PROMPT,data,cfg,budget)
            result=validate_output(obj);ok=True;error=None
        except Exception as exc:result=None;ok=False;error=type(exc).__name__
        return {'model_id':model['id'],'ok':ok,'result':result,'error_type':error,'calls':budget.calls,'tokens':budget.tokens,'latency_ms':round((time.perf_counter()-started)*1000)}
    with path.open('w',encoding='utf-8') as stream:
        for row in rows:
            # Never send gold labels, gold evidence, event tags or annotations to the model.
            data=model_input(row)
            start=time.perf_counter()
            with ThreadPoolExecutor(max_workers=3) as pool:outputs=list(pool.map(lambda m:invoke(m,data),models))
            audit_result=invoke(audit,data) if audit['ready'] else None
            record={'id':row['id'],'example_hash':digest(row),'models':outputs,'auditor':audit_result,'actual_elapsed_ms':round((time.perf_counter()-start)*1000)}
            stream.write(json.dumps(record,ensure_ascii=False)+'\n');stream.flush()


def evaluate(rows,records):
    indexed={r['id']:r for r in records}
    if len(indexed)!=len(records) or set(indexed)!={r['id'] for r in rows}:raise ValueError('输出样例不完整/重复或与数据集不一致')
    if len({bool(r.get("auditor")) for r in records})>1:raise ValueError("所有样本的审核器配置须一致")
    if len({tuple(m['model_id'] for m in r['models']) + ((r['auditor']['model_id'],) if r.get('auditor') else ()) for r in records}) != 1:
        raise ValueError('各样例的模型及顺序必须一致')
    predictions=[]
    for row in rows:
        record=indexed[row['id']]
        if record.get('example_hash')!=digest(row):raise ValueError('数据快照哈希不匹配，不能混用检索结果')
        if len(record['models'])!=3 or len({m['model_id'] for m in record['models']})!=3:raise ValueError('需要三个不同模型ID')
        if record.get('auditor') and record['auditor']['model_id'] in {m['model_id'] for m in record['models']}:raise ValueError('审核器 ID 与收集模型重复')
        for output in record['models']+([record['auditor']] if record.get('auditor') else []):
            if type(output['calls']) is not int or output['calls'] not in (0,1) or (output['ok'] and not output['calls']):
                raise ValueError('每个角色每条主张最多调用一次，成功必须有调用记录')
            if output['ok']:validate_output(output['result'])
        predictions.extend(variants(row,record))
    names=sorted({r['variant'] for r in predictions})
    report={'dataset_hash':digest(rows),'synthetic':any(r['annotation_status']=='synthetic' for r in rows),
            'variants':{name:metrics([r for r in predictions if r['variant']==name]) for name in names},
            'actual_total_calls':sum(o['calls'] for r in records for o in r['models']+([r['auditor']] if r.get('auditor') else [])),
            'actual_elapsed_ms':sum(r.get('actual_elapsed_ms',0) for r in records),
            'notes':['策略时延为模型实测耗时推导的并发关键路径，非独立重跑实测端到端时延。',
                     '失败样例按insufficient占位进入全量分类指标，但不计成功拒答；失败率单独列出。',
                     '引用精确率按人工金标准支持跨度保守匹配；无引用时为null。',
                     'macro-F1固定四类，无定义precision/recall/F1设为0；请同时查看各类support。']}
    return report,predictions


def plan(models, audit=None, count=1):
    ids = [m['id'] for m in models]
    groups = {f'B1_single_{i}': [mid] for i, mid in enumerate(ids, 1)}
    groups.update({key: ids for key in ('B2_majority','B3_evidence','A1_grouped')})
    if audit:
        groups.update({key: ids + [audit['id']] for key in ('A2_auditor','A3_grouped_auditor')})
    return {'version': rules.VERSION, 'labels': rules.LABELS, 'relations': rules.RELATIONS,
            'min_quote': rules.MIN_QUOTE, 'grouping': rules.GROUP_RULE,
            'model_quorum': rules.MODEL_QUORUM, 'source_quorum': rules.SOURCE_QUORUM,
            'nli_candidates': rules.NLI_GRID, 'nli_default': rules.NLI_DEFAULT,
            'groups': {k: {'models': v, 'calls_per_claim': len(v), 'max_calls': count * len(v)} for k,v in groups.items()},
            'shared_max_calls': count * (len(ids) + bool(audit))}


def live_manifest(cfg, count):
    from app.providers import public_config
    public = public_config(cfg)
    def describe(m):
        return {k: m.get(k) for k in ('id','model','enabled','ready')}
    models = [describe(m) for m in public['models']]
    audit = describe(public['auditor'])
    selected = [m for m in models if m['ready']]
    return {**plan(selected if len(selected)==3 else models, audit if audit['enabled'] else None, count),
            'models': models, 'auditor': audit, 'prompt': PROMPT, 'auditor_prompt': AUDITOR_PROMPT,
            'timeout': cfg['timeout_seconds'], 'max_tokens': cfg['max_output_tokens'], 'temperature':0, 'retries':0}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--dataset');parser.add_argument('--out');parser.add_argument('--plan',action='store_true')
    parser.add_argument('--replay');parser.add_argument('--live',action='store_true');parser.add_argument('--config',default='config.local.json')
    args=parser.parse_args()
    if args.plan:
        if args.live or args.replay:parser.error('--plan 仅预览配置')
        cfg=json.loads(Path(args.config).read_text(encoding='utf-8-sig'))
        print(json.dumps(live_manifest(cfg,len(load_dataset(args.dataset)) if args.dataset else 1),ensure_ascii=False,indent=2))
        return
    if not args.dataset or not args.out:parser.error('需要 --dataset 和 --out')
    if bool(args.replay)==bool(args.live):parser.error('选择 --live 或 --replay 二者之一')
    rows=load_dataset(args.dataset);out=Path(args.out)
    out.mkdir(parents=True,exist_ok=False) # Never overwrite an earlier experiment.
    if args.live:
        cfg=json.loads(Path(args.config).read_text(encoding='utf-8-sig'))
        manifest={**live_manifest(cfg,len(rows)), 'mode':'live', 'timestamp':datetime.now(timezone.utc).isoformat(), 'dataset_hash':digest(rows)}
        (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
        collect(rows,cfg,out/'raw.jsonl');raw=out/'raw.jsonl'
    else:raw=Path(args.replay)
    records=[json.loads(line) for line in raw.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    result,predictions=evaluate(rows,records)
    if args.replay:
        first = records[0]
        manifest = plan([{'id':m['model_id']} for m in first['models']],
                        {'id':first['auditor']['model_id']} if first.get('auditor') else None, len(rows))
        manifest.update(mode='replay', dataset_hash=digest(rows), outputs_hash=digest(records),
                        note='仅记录本次重算规则，原始模型参数与提示词请查原始运行清单。')
        (out/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'metrics.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    (out/'predictions.jsonl').write_text('\n'.join(json.dumps(p,ensure_ascii=False) for p in predictions)+'\n',encoding='utf-8')
    text=['实验结果 '+('合成规则验收 非模型效果' if result['synthetic'] else '已标注集评测'),'']
    for name,m in result['variants'].items():
        text += [name,f'Macro-F1={m["macro_f1"]:.4f}；引用精确率={m["citation_precision"]}；缺证拒答率={m["insufficient_abstention_rate"]}；失败率={m["failure_rate"]}',
                 f'逻辑调用={m["logical_calls"]}；推导P50/P95毫秒={m["latency_p50_ms"]}/{m["latency_p95_ms"]}',json.dumps(m['per_class'],ensure_ascii=False),'']
    text+=result['notes']
    (out/'结果说明.txt').write_text('\n'.join(text),encoding='utf-8-sig')
    print('Saved:',out)


if __name__=='__main__':main()
