import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest

from app.core import assess_claim, clean_sources, render_markdown
from app.demo import demo_report
from app.evaluation import run_evaluation
from app.pipeline import run_pipeline
from app.providers import DEFAULT


def test_regression_cases():
    result = run_evaluation()
    assert result['passed'] == result['total'] == 8


def test_same_origin_does_not_multiply_diversity():
    claim = {'id':'C1', 'text':'A test claim', 'models':['a','b']}
    excerpt = 'An exact excerpt with sufficient length.'
    sources = [{'id':f'S{i}', 'url':f'https://example.org/{i}', 'excerpt':excerpt, 'origin_group':'one-original-source', 'authority':.5} for i in range(1,5)]
    reviews = [{'model_id':m,'judgments':[{'claim_id':'C1','evidence':[{'source_id':s['id'],'relation':'supports','quote':excerpt} for s in sources]}]} for m in ('a','b')]
    assessed = assess_claim(claim,reviews,sources)
    assert assessed['source_groups'] == 1
    assert assessed['dimensions']['source_diversity'] == 33


def test_invalid_sources_and_duplicates():
    raw = [{'url':'javascript:alert(1)','excerpt':'bad'}, {'url':'https://example.org/a','excerpt':'An excerpt'}, {'url':'https://example.org/a','excerpt':'An excerpt'}]
    sources = clean_sources(raw)
    assert len(sources) == 1
    assert sources[0]['authority'] == .5
    assert sources[0]['provenance'] == 'user_provided'


def test_demo_is_explicit_and_export_preserves_sources():
    report = demo_report()
    assert report['mode'] == 'demo'
    assert report['usage']['calls'] == 0
    assert report['summary']['counts'] == {'supported':2,'refuted':1,'disputed':0,'insufficient':1}
    assert all(s['provenance'] == 'curated_demo' for s in report['sources'])
    assert all(m['latency_ms'] is None for m in report['models'])
    md = render_markdown(report)
    assert all(s['url'] in md for s in report['sources'])


class MockProvider(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        if self.path != '/v1/chat/completions':
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if request['model'] == 'failed-model':
            self.send_error(401)
            return
        data = json.loads(request['messages'][1]['content'])
        if 'claims' in data:
            result = {'judgments':[{'claim_id':c['id'], 'evidence':[{'source_id':s['id'], 'relation':'supports', 'quote':s['excerpt']} for s in data['sources']]} for c in data['claims']]}
        else:
            result = {'answer':'Fixture response', 'claims':[{'text':'The sample institute was founded in 2020.', 'kind':'date'}]}
        body = json.dumps({'choices':[{'message':{'content':json.dumps(result)}}], 'usage':{'total_tokens':100}}).encode()
        self.send_response(200)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def provider():
    server = ThreadingHTTPServer(('127.0.0.1',0),MockProvider)
    thread = threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{server.server_port}/v1'
    server.shutdown()
    server.server_close()


def config(base):
    return {**DEFAULT,'models':[{'id':f'm{i}', 'name':f'Model {i}','enabled':True,'base_url':base,'model':f'model-{i}','api_key_env':''} for i in range(3)], 'timeout_seconds':5}


def payload(sources=True):
    return {'task':'verify','text':'The sample institute was founded in 2020.','sources':[{'url':'https://example.org/registry','excerpt':'The registry states that the sample institute was founded in 2020.'}] if sources else []}


def test_real_protocol_pipeline_with_controlled_provider(provider):
    events=[]
    report=run_pipeline(payload(),config(provider),lambda *args:events.append(args))
    assert report['mode']=='live'
    assert report['usage']=={'total_tokens':600,'calls':6,'note':report['usage']['note']}
    assert report['summary']['counts']['supported']==1
    assert report['summary']['total']==1
    assert len(report['reviews'])==3
    assert len(events)==4
    assert not report['degraded']


def test_unanimity_without_evidence_stays_insufficient(provider):
    report=run_pipeline(payload(False),config(provider),lambda *args:None)
    assert report['usage']['calls']==3
    assert report['summary']['counts']['insufficient']==1
    assert report['summary']['evidence_strength']==0


def test_one_provider_failure_preserves_degraded_state(provider):
    cfg=config(provider)
    cfg['models'][2]['model']='failed-model'
    report=run_pipeline(payload(),cfg,lambda *args:None)
    assert report['degraded']
    assert sum(m['status']=='error' for m in report['models'])==1
    assert report['summary']['counts']['supported']==1
    assert len(report['reviews'])==2


def test_same_model_configuration_rejected(provider):
    cfg=config(provider)
    for m in cfg['models']:
        m['model']='same-model'
    with pytest.raises(ValueError):
        run_pipeline(payload(),cfg,lambda *args:None)


def test_auditor_separate_from_votes(provider):
    cfg=config(provider)
    cfg['auditor']={'id':'auditor','name':'auditor','enabled':True,'base_url':provider,'model':'audit-model','api_key_env':''}
    report=run_pipeline(payload(),cfg,lambda *args:None)
    assert report['usage']['calls']==7
    assert report['audit'] is not None
    assert len(report['reviews'])==3
    assert not report['claims'][0]['audit_disagrees']


def test_budget_enforced(provider):
    cfg=config(provider)
    cfg['max_calls']=3
    report=run_pipeline(payload(),cfg,lambda *args:None)
    assert report['usage']['calls']==3
    assert report['degraded']
    assert report['summary']['counts']['insufficient']==1

def test_user_cannot_label_pasted_text_as_verified_search(provider):
    data = payload()
    data['sources'][0].update(provenance='search_excerpt', authority=1)
    report = run_pipeline(data, config(provider), lambda *args:None)
    assert report['sources'][0]['provenance'] == 'user_provided'
    assert report['sources'][0]['authority'] == .5
