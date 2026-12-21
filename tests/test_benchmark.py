import copy
import json
from pathlib import Path
import pytest
from experiments.benchmark import load_dataset,evaluate,metrics,gate,majority

ROOT=Path(__file__).resolve().parent.parent

def fixtures():
    rows=load_dataset(ROOT/'experiments/synthetic.jsonl')
    records=[json.loads(s) for s in (ROOT/'experiments/synthetic_outputs.jsonl').read_text(encoding='utf-8').splitlines()]
    return rows,records

def test_baselines_and_group_ablation():
    rows,records=fixtures();result,predictions=evaluate(rows,records)
    assert len(result['variants'])==8
    assert result['synthetic']
    assert result['variants']['B2_majority']['macro_f1']==1
    assert result['variants']['A1_grouped']['macro_f1']<1
    assert result['actual_total_calls']==20
    assert result['variants']['B1_single_1']['logical_calls']==5
    assert result['variants']['A3_grouped_auditor']['logical_calls']==20

def test_failed_auditor_veto_and_failed_calls_not_successful_abstention():
    rows,records=fixtures();records[3]['auditor'].update(ok=False,result=None)
    result,_=evaluate(rows,records)
    m=result['variants']['A2_auditor']
    assert m['failure_rate']==.2
    assert m['insufficient_abstention_rate']==0

def test_fabricated_quote_cannot_satisfy_gate():
    rows,records=fixtures()
    for o in records[0]['models']:
        o['result']['evidence'][0]['quote']='This quotation is not in the provided source.'
        o['result']['evidence'][1]['quote']='Another fabricated quotation absent from the source.'
    assert gate(rows[0],records[0]['models'])[0]=='insufficient'

def test_hash_and_duplicate_ids_rejected():
    rows,records=fixtures();rows[0]['question']='Changed question'
    with pytest.raises(ValueError):evaluate(rows,records)
    rows,records=fixtures();records[0]['models'][1]['model_id']='m0'
    with pytest.raises(ValueError):evaluate(rows,records)

def test_majority_failure_and_tie():
    outputs=[{'ok':True,'result':{'label':label}} for label in ('supported','refuted','insufficient')]
    assert majority(outputs)=='insufficient'
    outputs[2]={'ok':False,'result':None}
    assert majority(outputs)=='insufficient'

def test_precision_recall_macro_by_hand():
    rows,records=fixtures();_,pred=evaluate(rows,records)
    one=[p for p in pred if p['variant']=='B2_majority']
    one[0]['predicted']='refuted'
    m=metrics(one)
    assert m['per_class']['supported']['precision']==1
    assert m['per_class']['supported']['recall']==.5
    assert m['per_class']['refuted']['precision']==.5
    assert m['per_class']['refuted']['recall']==1
    assert m['macro_f1']==pytest.approx(5/6)

def test_no_citations_is_undefined_not_perfect():
    rows,records=fixtures();_,pred=evaluate(rows,records)
    none=[p for p in pred if p['variant']=='B2_majority' and p['gold']=='insufficient']
    assert metrics(none)['citation_precision'] is None


def dev_row():
    row = fixtures()[0][0]
    row.update(split='dev', as_of='2026-02-01', annotation_status='adjudicated')
    for s in row['sources']:
        s.update(gold_relation='supports', retrieved_at='2026-02-02')
    return row


def test_formal_validation_and_blinding(tmp_path):
    from experiments.benchmark import model_input
    path = tmp_path/'dev.jsonl'
    row = dev_row()
    def check():
        path.write_text(json.dumps(row), encoding='utf8')
        return load_dataset(path)
    src = row['sources'][0]
    src['notes'] = 'private'
    payload = model_input(check()[0])
    assert not {'notes','origin_group','gold_relation'} & payload['sources'][0].keys()
    assert 'gold_label' not in payload
    for field, value in [('origin_group','待人工分组-新闻'), ('gold_relation','neutral'),
                         ('url', row['sources'][1]['url'])]:
        old = src[field]
        src[field] = value
        with pytest.raises(ValueError): check()
        src[field] = old
    row['gold_evidence'][0]['quote'] = src['excerpt'][:12]
    check()
    row['gold_evidence'][0]['quote'] = src['excerpt'][:11] + ' '
    with pytest.raises(ValueError): check()


def test_thresholds_reuse_predictions_and_count_abstentions():
    from experiments.nli_sweep import sweep
    row = dev_row()
    outputs = iter([('entailment', .75), ('too_long', 0)])
    result = sweep([row], lambda *_: next(outputs))
    grid = {r['threshold']:r for r in result['results']}
    assert len(grid)==9 and grid[.75]['coverage']==.5 and grid[.8]['coverage']==0
    assert grid[.75]['per_class']['supports']['f1']==pytest.approx(2/3)
    row['split']='test'
    with pytest.raises(ValueError): sweep([row], lambda *_: pytest.fail())


def test_budget_and_order():
    rows, records = fixtures()
    records[1]['models'].reverse()
    with pytest.raises(ValueError): evaluate(rows, records)
    records[1]['models'].reverse()
    records[0]['models'][0]['calls']=2
    with pytest.raises(ValueError): evaluate(rows, records)
