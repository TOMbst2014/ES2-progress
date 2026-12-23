from copy import deepcopy

import pytest

from app import news, storage
from app.providers import DEFAULT
from experiments.benchmark import classification


CLAIM = '北河博物馆于六月正式对外开放。'
SUPPORT = '市政公报记载，北河博物馆于六月正式对外开放。'
REFUTE = '北河博物馆六月仍在施工，七月才首次对外开放。'


def test_news_keeps_original_and_rejects_out_of_scope_claim():
    with pytest.raises(ValueError):
        news.validate_news(CLAIM,['北河博物馆于七月正式对外开放。'],{})
    assert news.validate_news(CLAIM,[CLAIM,CLAIM],{})[0]==[CLAIM]


def test_news_hints_survive_config_save_and_clear(tmp_path,monkeypatch):
    from app import providers
    monkeypatch.setattr(providers,'ROOT',tmp_path)
    payload={'task':'news','text':CLAIM}
    providers.save_collection_hints(['请给出处','注明日期'])
    providers.save_config(deepcopy(DEFAULT))
    cfg=providers.load_config()
    assert providers.news_collection_text(payload,cfg)==CLAIM+'\n\n请给出处\n注明日期'
    providers.save_collection_hints([])
    assert providers.news_collection_text(payload,providers.load_config())==CLAIM


def test_previous_year_alone_cannot_disprove_undated_first_crossing():
    text='广东成为我国首个外贸规模超10万亿元的省份'
    quote='2025年广东外贸进出口总额为9.49万亿元。'
    c=news.assess({'id':'C1','text':text},{'claim_id':'C1','evidence':[
        {'source_id':'S1','quote':quote,'relation':'refutes'}]},
        [{'source_id':'S1','excerpt':quote}],[{'id':'S1','url':'https://example.org','excerpt':quote}])
    assert c['status']=='insufficient' and '统计期' in c['review_note']


@pytest.mark.parametrize('pair,expected,conflict',[
    ([(SUPPORT,'supports')],'supported',False),
    ([(REFUTE,'refutes')],'refuted',False),
    ([(SUPPORT,'supports'),(REFUTE,'refutes')],'insufficient',True)])
def test_news_evidence_relations(monkeypatch,pair,expected,conflict):
    cfg = deepcopy(DEFAULT)
    cfg['auditor'].update(base_url='http://localhost/v1',model='aud',api_key_env='',enabled=True)
    raw = [dict(url=f'https://site{i}.org',excerpt=q) for i,(q,_) in enumerate(pair)]
    def call(model,system,data,cfg,budget):
        budget.reserve()
        assert len(data['items'])==1
        return {'judgments':[{'claim_id':'C1','evidence':[dict(source_id=f'S{i}',quote=q,relation=rel) for i,(q,rel) in enumerate(pair,1)]}]},{}
    monkeypatch.setattr(news,'call_model',call)
    r=news.run_news(dict(model_source='sources',text=CLAIM,news_claims=[CLAIM],sources=raw,specialist=False),cfg,lambda *args:None)
    c=r['claims'][0]
    assert (c['status'],c['conflict'],c['text'])==(expected,conflict,CLAIM)
    assert all(q in r['analysis_text'] for q,_ in pair)


def test_unknown_dates_and_self_citations_are_excluded():
    raw=[dict(url='https://press.org',excerpt=SUPPORT,published_at='2024-02-01'),
         dict(url='https://late.org',excerpt=REFUTE,published_at='2025-02-01'),
         dict(url='https://unknown.org',excerpt=REFUTE)]
    r=news.run_news(dict(model_source='sources',text=CLAIM,news_claims=[CLAIM],sources=raw,
                         article=dict(url='https://press.org',as_of='2024-05-01')),DEFAULT,lambda *args:None)
    assert r['claims'][0]['candidate_passages']==[] and '未评分' in r['analysis_text']


def test_audit_cannot_cite_outside_retrieved_passage():
    c={'id':'C1','text':CLAIM}
    full=[dict(id='S1',url='https://example.org',excerpt=SUPPORT+REFUTE)]
    checked=news.assess(c,dict(claim_id='C1',evidence=[dict(source_id='S1',quote=REFUTE,relation='refutes')]),[dict(source_id='S1',excerpt=SUPPORT)],full)
    assert checked['status']=='insufficient' and checked['invalid_citations']==1


def test_library_duplicate_and_remove(tmp_path,monkeypatch):
    monkeypatch.setattr(storage,'DB',tmp_path/'test.sqlite3')
    s={'url':'https://example.org','excerpt':SUPPORT}
    storage.store_sources([s,s])
    items=storage.library()
    assert len(items)==1
    storage.remove_source(items[0]['library_id'])
    assert storage.library()==[]


def test_news_three_class_metrics_map_conflicts_on_both_axes():
    rows=[dict(gold='disputed',predicted='insufficient'),dict(gold='supported',predicted='disputed')]
    m=classification(rows,('supported','refuted','insufficient'),True)
    assert m['accuracy']==.5 and m['confusion_matrix']['supported']['insufficient']==1


@pytest.mark.parametrize('nli_label,status,blocked',[
    ('neutral','supported',False),('uncertain','supported',False),
    ('contradiction','insufficient',True)])
def test_one_click_extracts_fields_and_only_opposite_nli_blocks(monkeypatch,nli_label,status,blocked):
    cfg = deepcopy(DEFAULT)
    cfg['auditor'].update(base_url='http://localhost/v1',model='aud',api_key_env='',enabled=True)
    def call(model,system,data,cfg,budget):
        budget.reserve()
        if 'article' in data:
            return {'claims':[{'text':CLAIM,'fields':{'时间':['六月','虚构的七月'],'机构':['北河博物馆']}}]},{}
        return {'judgments':[{'claim_id':'C1','evidence':[dict(source_id='S1',quote=SUPPORT,relation='supports')]}]},{}
    monkeypatch.setattr(news,'call_model',call)
    def relation(premise,hypothesis):
        assert premise==SUPPORT and hypothesis==CLAIM
        return nli_label
    monkeypatch.setattr('app.news_nli.relation',relation)
    r = news.run_news(dict(text=CLAIM,model_source='sources',sources=[
        dict(url='https://example.org/notice',excerpt=SUPPORT)]),cfg,lambda *args:None)
    c, = r['claims']
    assert r['extraction']=='auditor' and c['fields']['时间']==['六月']
    assert c['status']==status and c['evidence'][0]['accepted'] is not blocked
    assert r['specialist']['disagreements']==int(blocked)
    if nli_label == 'neutral':
        assert c['evidence'][0]['nli_neutral'] is True
        assert '不足以覆盖完整主张' in c['evidence'][0]['nli']


def test_votes_preserve_collection_opinions_without_changing_missing_evidence(monkeypatch):
    cfg = deepcopy(DEFAULT)
    cfg['auditor'].update(base_url='http://localhost/v1',model='aud',api_key_env='',enabled=True)
    models = [dict(id='M1',name='示例',status='success',answer=SUPPORT),
              dict(id='M2',name='失败站点',status='error',answer='未收到回答')]
    monkeypatch.setattr(news,'collect',lambda *args:(models,[]))
    def call(model,system,data,cfg,budget):
        assert 'answers' in data
        return {'positions':[dict(claim_id='C1',model_id='M1',relation='supports',quote=SUPPORT),
                             dict(claim_id='C1',model_id='M2',relation='refutes',quote=REFUTE)]},{}
    monkeypatch.setattr(news,'call_model',call)
    r = news.run_news(dict(text=CLAIM,news_claims=[CLAIM],model_source='web'),cfg,lambda *args:None)
    c, = r['claims']
    assert c['vote']['support']==1 and c['vote']['refute']==0
    assert c['vote']['uncertain']==0 and c['vote']['failed']==1
    assert c['vote']['positions'][0]['stance']=='supports'
    assert c['vote']['positions'][1]['stance']=='failed'
    assert c['status']=='insufficient' and c['evidence']==[]


def test_collection_uncertain_is_visible_but_never_a_vote(monkeypatch):
    cfg = deepcopy(DEFAULT)
    cfg['auditor'].update(base_url='http://localhost/v1',model='aud',api_key_env='',enabled=True)
    models = [dict(id='M1',name='资料模型',status='success',answer='找到相关报道，但无法确认报道中的数字。')]
    monkeypatch.setattr(news,'collect',lambda *args:(models,[]))
    monkeypatch.setattr(news,'call_model',lambda *args:({'positions':[dict(claim_id='C1',model_id='M1',relation='uncertain',quote='')]},{}))
    r = news.run_news(dict(text=CLAIM,news_claims=[CLAIM],model_source='web'),cfg,lambda *args:None)
    vote = r['claims'][0]['vote']
    assert (vote['support'],vote['refute'],vote['uncertain']) == (0,0,1)
    assert vote['positions'][0]['label']=='未形成可核验立场'


@pytest.mark.parametrize('attribution', [
    {'positions':[dict(claim_id='C1',model_id='wrong-id',relation='supports',quote=SUPPORT)]},
    None,
])
def test_vote_tally_matches_unresolved_collector_rows(monkeypatch, attribution):
    cfg = deepcopy(DEFAULT)
    cfg['auditor'].update(base_url='http://localhost/v1',model='aud',api_key_env='',enabled=True)
    models = [dict(id='M1',name='DeepSeek',status='success',answer=SUPPORT),
              dict(id='M2',name='Kimi',status='success',answer=SUPPORT)]
    monkeypatch.setattr(news,'collect',lambda *args:(models,[]))
    if attribution is None:
        def fail(*args): raise ValueError('mock attribution unavailable')
        monkeypatch.setattr(news,'call_model',fail)
    else:
        monkeypatch.setattr(news,'call_model',lambda *args:(attribution,{}))
    r = news.run_news(dict(text=CLAIM,news_claims=[CLAIM],model_source='web'),cfg,lambda *args:None)
    vote = r['claims'][0]['vote']
    assert (vote['support'],vote['refute'],vote['uncertain'],vote['failed']) == (0,0,2,0)
    assert sum(p['stance']=='uncertain' for p in vote['positions']) == vote['uncertain']


def test_annotation_drafts_freeze_passages_and_keep_pending_labels():
    from experiments.annotations import drafts
    report={'report_type':'news','id':'R1','input':CLAIM,'sources':[{
        'id':'S9','url':'https://city.gov/report','title':'公告','publisher':'北河市政府',
        'origin_group':'city.gov','published_at':'2025-06-02','retrieved_at':'2026-12-13T00:00:00Z'}],
        'claims':[{'id':'C1','text':CLAIM,'candidate_passages':[{'source_id':'S9','excerpt':SUPPORT}],
                   'evidence':[{'relation':'supports'}]}]}
    row,=drafts(report,'event-1','test','2026-12-01')
    assert row['sources'][0]['id']=='S1' and row['sources'][0]['excerpt']==SUPPORT
    assert row['sources'][0]['retrieved_at']=='2026-12-13T00:00:00Z'
    assert row['annotation_status']=='pending' and row['gold_label'] is None and row['gold_evidence']==[]
