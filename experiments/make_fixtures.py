"""Create explicitly synthetic fixtures, never claimed to be real facts or model outputs."""
from pathlib import Path
import json
from experiments.benchmark import digest

root=Path(__file__).resolve().parent
rows=[];records=[]
for index,(label,relation) in enumerate([('supported','supports'),('refuted','refutes'),('disputed','supports'),('insufficient',None),('supported','supports')]):
    sources=[];gold=[]
    for j in range(4 if label=='disputed' else 2):
        rel='refutes' if label=='disputed' and j>=2 else relation
        quote=f'Synthetic evidence passage number {j} about example {index}.'
        sid=f'S{j+1}'
        sources.append({'id':sid,'url':f'https://example.org/{index}/{j}','excerpt':quote,'origin_group':('shared' if index==4 else f'origin-{j}'),'published_at':'2026-01-01'})
        if rel:gold.append({'source_id':sid,'relation':rel,'quote':quote})
    row={'id':f'synthetic-{index}','event_group':f'event-{index}','split':'test','question':'Synthetic question, no real-world claim.',
         'claim':f'Synthetic claim {index}.','sources':sources,'gold_label':label,'gold_evidence':gold,'annotation_status':'synthetic'}
    rows.append(row)
    outputs=[{'model_id':f'm{i}','ok':True,'result':{'label':label,'evidence':gold},'calls':1,'tokens':100,'latency_ms':10+i,'error_type':None} for i in range(3)]
    auditor={**outputs[0],'model_id':'auditor','latency_ms':15}
    records.append({'id':row['id'],'example_hash':digest(row),'models':outputs,'auditor':auditor,'actual_elapsed_ms':27})
(root/'synthetic.jsonl').write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in rows)+'\n',encoding='utf-8')
(root/'synthetic_outputs.jsonl').write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in records)+'\n',encoding='utf-8')
