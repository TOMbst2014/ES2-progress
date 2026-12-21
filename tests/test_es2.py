import copy
from io import BytesIO
from zipfile import ZipFile
from unittest.mock import patch
import xml.etree.ElementTree as ET

from app.demo import demo_report
from app.providers import DEFAULT
from app.assessment import finalize
from app.exports import docx_bytes,report_text


def raw_report():
    r=demo_report();r.update(mode='live',model_source='web',report_type='web_collection')
    r['models']=[{'id':'m1','name':'A','model':'web','status':'success','answer':'The institute was founded in 2020.','claims':[]},
                 {'id':'m2','name':'B','model':'web','status':'success','answer':'The institute was founded in 2020.','claims':[]}]
    r['claims']=[{'id':'C1','text':'The institute was founded in 2020.','kind':'sentence','models':['m1','m2'],'status':'insufficient','label':'证据不足','evidence_strength':0,'evidence':[]}]
    r['sources']=[{'id':'S1','title':'Registry','url':'https://example.org/registry','excerpt':'The institute was founded in 2020.','authority':.5,'provenance':'user_provided'}]
    r['reviews']=[];r['audit']=None;r['usage']={'calls':2,'total_tokens':0};return r


def test_no_auditor_is_unscored_but_has_comparison_and_report():
    report=finalize(raw_report(),copy.deepcopy(DEFAULT))
    assert report['summary']['evidence_strength'] is None
    assert report['summary']['agreement_count']==1
    assert report['claims'][0]['vote']['method']=='local_text'
    assert report['claims'][0]['vote']['support']==2
    assert report['claims'][0]['source_matches']==['S1']
    assert '未评分' in report['analysis_text']


def test_auditor_pipeline_produces_attributed_votes_and_evidence_score():
    cfg=copy.deepcopy(DEFAULT)
    cfg['auditor'].update(enabled=True,base_url='http://127.0.0.1:9000/v1',model='audit',api_key_env='')
    calls=[]
    def fake(model,system,data,cfg,budget):
        budget.reserve();calls.append(data)
        if 'answers' in data:
            return {'claims':[{'text':'The institute was founded in 2020.','positions':[{'model_id':m,'stance':'supports','quote':'The institute was founded in 2020.'} for m in ('m1','m2')]}]},{}
        return {'judgments':[{'claim_id':'C1','evidence':[{'source_id':'S1','relation':'supports','quote':'The institute was founded in 2020.'}]}]},{}
    with patch('app.assessment.call_model',side_effect=fake):report=finalize(raw_report(),cfg)
    assert len(calls)==2
    assert report['claims'][0]['vote']['method']=='auditor_attribution'
    assert report['claims'][0]['status']=='supported'
    assert report['summary']['evidence_strength']>0
    assert report['summary']['scored_claims']==1
    assert report['auditor_run']['calls']==2


def test_invalid_auditor_quote_does_not_create_votes():
    cfg=copy.deepcopy(DEFAULT);cfg['auditor'].update(enabled=True,base_url='https://example.org',model='audit',api_key_env='')
    with patch('app.assessment.call_model',return_value=({'claims':[{'text':'fake','positions':[{'model_id':'m1','stance':'supports','quote':'fabricated quote absent from answer'}]}]},{})):
        report=finalize(raw_report(),cfg)
    assert report['summary']['evidence_strength'] is None
    assert report['auditor_run']['status']=='failed'


def test_docx_has_real_ooxml_and_same_report_body():
    report=finalize(raw_report(),copy.deepcopy(DEFAULT))
    with ZipFile(BytesIO(docx_bytes(report))) as z:
        xml=ET.fromstring(z.read('word/document.xml'))
        text=''.join(xml.itertext())
        assert '模型原始回答' in text
        assert '未评分' in text
        assert 'The institute was founded in 2020.' in text
        assert 'word/styles.xml' in z.namelist()
    assert report_text(report)==report['analysis_text']
