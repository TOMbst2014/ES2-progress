import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import pytest

from app.browser import store
from app.browser.adapters import parse_reply, validate_url
from app.browser.manager import BrowserModels
from app.pipeline import run_pipeline
from app.providers import DEFAULT


def test_reply_requires_current_request_and_complete_object():
    assert parse_reply('{"verity_request_id":"old","result":{"ok":true}}','new') is None
    assert parse_reply('{"verity_request_id":"new","result":','new') is None
    assert parse_reply('```json\n{"verity_request_id":"new","result":{"ok":true}}\n```','new') == {'ok':True}
    assert parse_reply('{"verity_request_id":"new","result":"not an object"}','new') is None


def test_url_and_profile_identifiers():
    for url in ['javascript:alert(1)','file:///C:/secret','http://example.org','https://user:password@example.org']:
        with pytest.raises(ValueError): validate_url(url)
    assert validate_url('https://example.org/chat?token=secret#x') == 'https://example.org/chat'
    with pytest.raises(ValueError):store.check_id('../../profile')


def test_cross_process_lease(tmp_path):
    with store.FileLease(tmp_path/'profile.lock'):
        with pytest.raises(ValueError):store.FileLease(tmp_path/'profile.lock')
    with store.FileLease(tmp_path/'profile.lock'):pass


class ChatFixture(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        body=Path(__file__).with_name('web_chat_fixture.html').read_bytes()
        self.send_response(200)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def browser_models(tmp_path, monkeypatch):
    monkeypatch.setattr(store,'DATA',tmp_path/'web-models')
    server=ThreadingHTTPServer(('127.0.0.1',0),ChatFixture)
    thread=threading.Thread(target=server.serve_forever,daemon=True)
    thread.start()
    manager=BrowserModels(headless=True,allow_local=True)
    yield manager,server.server_port
    manager.close()
    server.shutdown()
    server.server_close()


def finish_job(manager,action,payload):
    identifier=manager.action(action,payload)['job_id']
    deadline=time.monotonic()+50
    while time.monotonic()<deadline:
        job=manager.job(identifier)
        if job['status']=='error':raise AssertionError(job['error'])
        if job['status']=='complete':return job['result']
        time.sleep(.1)
    raise AssertionError('browser action timeout')


def connect(manager,port,host='127.0.0.1'):
    opened=finish_job(manager,'open',{'name':host,'url':f'http://{host}:{port}/chat'})
    recorded=finish_job(manager,'record',{'id':opened['id']})
    assert not recorded.get('needs_mapping')
    assert store.get_record(opened['id'])['status']=='saved'
    return opened['id']


def test_real_edge_record_send_pipeline_and_stale_rejection(browser_models):
    manager,port=browser_models
    first=connect(manager,port)
    second=connect(manager,port,'localhost')
    cfg=json.loads(json.dumps(DEFAULT))
    cfg['auditor']['enabled']=True  # WEB-only must never call this API auditor.
    data={'task':'verify','text':'The sample institute was founded in 2020.',
          'model_source':'web','web_model_ids':[first,second],
          'sources':[{'url':'https://example.org/registry','excerpt':'The sample institute was founded in the year 2020, according to the registry.'}]}
    with patch('app.browser.manager.MANAGER',manager):
        report=run_pipeline(data,cfg,lambda *args:None)
    assert report['model_source']=='web'
    assert report['summary']['counts']['supported']==0
    assert report['summary']['counts']['insufficient']==1
    assert report['report_type']=='web_collection'
    assert report['collected_links'][0]['verified'] is False
    assert report['usage']['calls']==2
    assert report['usage']['available'] is False
    assert report['audit'] is None
    assert all(m['transport']=='web' for m in report['models'])
    async def counts():
        p=manager.runtime[first]['page']
        return await p.evaluate('[window.sends,window.newChats,window.lastPrompt]')
    assert manager._run(counts())==[1,1,data['text']]  # connection test + extraction + review, fresh conversation each time
    async def stale():
        p=manager.runtime[first]['page']
        await p.evaluate("window.fixtureMode='stale'")
    manager._run(stale())
    with pytest.raises(ValueError,match='超时'):
        manager.call(first,'test',{'input':'test original'},timeout=2)
    assert manager._run(counts())==[2,2,'test original'] # timed out send was NOT retried
    finish_job(manager,'close',{'id':first})
    assert not next(c for c in manager.status()['connections'] if c['id']==first)['open']
    finish_job(manager,'open',{'id':first})
    result,_=manager.call(first,'test',{'input':'test original'},timeout=15)
    assert result['answer']=='The sample institute was founded in 2020.'


def test_same_site_cannot_cast_multiple_votes(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'DATA',tmp_path)
    records=[]
    for i in ('a','b'):
        r={'id':'web_'+i*16,'name':i,'host':'same.example','url':'https://same.example/','status':'ready'}
        store.save_record(r);records.append(r['id'])
    with pytest.raises(ValueError,match='同一网站'):BrowserModels().models(records)

def test_record_saves_session_without_sending_and_restores_after_restart(browser_models):
    manager,port=browser_models
    opened=finish_job(manager,'open',{'name':'custom','url':f'http://127.0.0.1:{port}/chat'})
    identifier=opened['id']
    async def login():
        page=manager.runtime[identifier]['page']
        await page.evaluate("document.cookie='session_login=logged-in; path=/'; localStorage.setItem('login','saved'); sessionStorage.setItem('session_login','session-token'); document.querySelector('#messages').innerHTML=''")
    manager._run(login())
    result=finish_job(manager,'record',{'id':identifier})
    assert not result.get('needs_mapping')
    assert store.get_record(identifier)['status']=='saved'
    async def inspect():
        page=manager.runtime[identifier]['page']
        return await page.evaluate("({cookie:document.cookie,local:localStorage.getItem('login'),session:sessionStorage.getItem('session_login'),sends:window.sends,overlay:!!window.__verityRecorder})")
    assert manager._run(inspect())['sends']==0
    assert manager._run(inspect())['overlay'] is False
    manager.close()  # Fresh browser process and manager event loop, same saved connection.
    finish_job(manager,'open',{'id':identifier})
    restored=manager._run(inspect())
    assert 'session_login=logged-in' in restored['cookie']
    assert restored['local']=='saved'
    assert restored['session']=='session-token'
    assert restored['sends']==0
    # Runtime recognition still works without ever recording selectors.
    result,_=manager.call(identifier,'test',{'input':'test original'},timeout=15)
    assert result['answer']=='The sample institute was founded in 2020.'
    async def busy_guard():
        session=manager.runtime[identifier]
        async with session['lock']:
            with pytest.raises(ValueError):await manager._call(identifier,'test',{},5)
    manager._run(busy_guard())
    finish_job(manager,'remove',{'id':identifier})
    assert not manager.status()['connections']
    assert not (store.DATA/'profiles'/identifier).exists()


def test_record_does_not_require_controls_and_reuses_profile(browser_models):
    manager,port=browser_models
    first=finish_job(manager,'open',{'url':f'http://127.0.0.1:{port}/chat'})
    async def no_controls():
        page=manager.runtime[first['id']]['page']
        await page.evaluate("document.body.innerHTML='<h1>Logged in homepage</h1>'")
    manager._run(no_controls())
    finish_job(manager,'record',{'id':first['id']})
    assert store.get_record(first['id'])['status']=='saved'
    again=finish_job(manager,'open',{'url':f'http://127.0.0.1:{port}/chat'})
    assert again['id']==first['id']
    assert len(manager.status()['connections'])==1
    with pytest.raises(ValueError):manager.action('finish',{'id':first['id']})


def test_auto_recognition_without_site_specific_attributes(browser_models):
    manager,port=browser_models
    identifier=connect(manager,port)
    async def alter():
        page=manager.runtime[identifier]['page']
        await page.evaluate("""() => {
          document.querySelector('textarea').id='random-input';
          const send=document.querySelector('[aria-label="发送"]');send.removeAttribute('aria-label');send.textContent='';send.title='Send message';send.style='width:40px;height:40px';
          const fresh=document.querySelector('[data-testid="create_conversation_button"]');fresh.removeAttribute('data-testid');fresh.textContent='Start a new thread';
          new MutationObserver(()=>document.querySelectorAll('[data-role="assistant"]').forEach(e=>e.removeAttribute('data-role'))).observe(document.querySelector('#messages'),{childList:true,subtree:true});
        }""")
    manager._run(alter())
    result,metrics=manager.call(identifier,'test',{'input':'test original'},timeout=15)
    assert result['answer']=='The sample institute was founded in 2020.'
    assert metrics['conversation_isolation']=='new_conversation'


def test_search_word_in_chat_hint_does_not_prevent_send_or_receive(browser_models):
    manager,port=browser_models
    identifier=connect(manager,port)
    async def alter():
        page=manager.runtime[identifier]['page']
        await page.evaluate("""() => {
          document.querySelector('textarea').placeholder='发送消息，支持联网搜索';
          new MutationObserver(() => document.querySelectorAll('[data-role="assistant"]').forEach(e=>{
            e.setAttribute('data-testid','received_message');
            e.removeAttribute('data-role');e.className='';
          })).observe(document.querySelector('#messages'),{childList:true,subtree:true});
        }""")
    manager._run(alter())
    progress=[]
    reply,_=manager.call(identifier,'',{'input':'Original question'},timeout=15,progress_callback=progress.append)
    assert 'founded in 2020' in reply['answer']
    assert '网页已接收输入，等待完整回答' in progress


def test_refusal_stops_without_resend(browser_models):
    manager,port=browser_models
    identifier=connect(manager,port)
    async def set_mode():
        await manager.runtime[identifier]['page'].evaluate("window.fixtureMode='refusal'")
    manager._run(set_mode())
    with pytest.raises(ValueError,match='网站返回拒答'):
        manager.call(identifier,'ignored internal prompt',{'input':'User question'},timeout=15)
    async def inspect():return await manager.runtime[identifier]['page'].evaluate('[window.sends,window.lastPrompt]')
    assert manager._run(inspect())==[1,'User question']

def test_collection_preserves_failures_and_does_not_invent_evidence():
    from app.web_collection import collect_web
    class FakeManager:
        def models(self, ids):
            return [{'id':i,'web_id':i,'name':i,'model':i} for i in ids]
        def call(self, identifier, system, data, timeout):
            assert system==''
            assert data=={'input':'Original user question'}
            raise ValueError('网站拒答')
    payload={'text':'Original user question','task':'answer','web_model_ids':['first','second'],'sources':[]}
    with patch('app.browser.manager.MANAGER',FakeManager()):
        report=run_pipeline({**payload,'model_source':'web'},DEFAULT,lambda *args:None)
    assert report['degraded']
    assert report['claims']==[]
    assert report['summary']['evidence_strength']==0
    assert all(m['status']=='error' for m in report['models'])
    assert report['usage']['calls']==2


def test_collection_markdown_keeps_full_answers_and_unverified_links():
    from app.core import render_markdown
    report={'mode':'live','model_source':'web','report_type':'web_collection','created_at':'test','input':'question',
            'models':[{'name':'site','status':'success','answer':'A full natural language response.'}],
            'collected_links':[{'title':'source','url':'https://example.org'}],'claims':[],'sources':[],'limitations':[]}
    markdown=render_markdown(report)
    assert 'A full natural language response.' in markdown
    assert 'https://example.org' in markdown
    assert '未核实' in markdown

@pytest.mark.parametrize('case', ['arrow','activate','ambiguous','disabled','overlay','upload'])
def test_send_recognition_icon_and_guardrails(browser_models,case):
    from app.browser.manager import RECOGNIZE
    manager,port=browser_models
    identifier=connect(manager,port)
    async def inspect():
        page=manager.runtime[identifier]['page']
        arrow='<svg width="24" height="24" viewBox="0 0 24 24"><path d="M12 3 L4 11 L9 11 L9 21 L15 21 L15 11 L20 11 Z"/></svg>'
        await page.set_content('''<style>.composer{position:relative;width:600px;padding:15px;margin:60px}textarea{width:570px;height:100px}button,[role=button]{width:36px;height:36px;display:inline-flex;align-items:center;justify-content:center;cursor:pointer}.target{position:absolute;right:15px;bottom:10px}.other{position:absolute;right:60px;bottom:10px}</style><div class="composer"><textarea></textarea><button aria-label="上传附件">+</button><div class="target ds-icon-button" role="button" tabindex="0">'''+arrow+'''</div></div>''')
        await page.evaluate(RECOGNIZE,'input')
        if case=='activate':
            await page.locator('.target').evaluate("e=>{e.setAttribute('aria-disabled','true');e.querySelector('svg').innerHTML='<circle cx=12 cy=12 r=8 />'}")
        await page.evaluate(RECOGNIZE,'before_fill')
        await page.locator('textarea').fill('User original')
        if case=='activate':await page.locator('.target').evaluate("e=>e.removeAttribute('aria-disabled')")
        if case=='disabled':await page.locator('.target').evaluate("e=>e.setAttribute('aria-disabled','true')")
        if case=='ambiguous':await page.locator('.target').evaluate("e=>{let twin=e.cloneNode(true);twin.className='target other';e.parentElement.append(twin)}")
        if case=='overlay':await page.evaluate("document.body.insertAdjacentHTML('beforeend','<div style=\"position:fixed;inset:0;background:white;z-index:100\"></div>')")
        if case=='upload':await page.locator('.target').evaluate("e=>e.setAttribute('aria-label','上传附件')")
        selector=await page.evaluate(RECOGNIZE,'send')
        if case in ('arrow','activate'):
            assert selector
            assert await page.locator(selector).get_attribute('class')=='target ds-icon-button'
        else:assert selector is None
    manager._run(inspect(),timeout=20)

def test_slate_placeholder_disabled_class_is_not_disabled(browser_models):
    from app.browser.manager import RECOGNIZE
    manager,port=browser_models
    identifier=connect(manager,port)
    async def check():
        page=manager.runtime[identifier]['page']
        await page.set_content('<div role="textbox" data-slate-editor="true" contenteditable="true" class="placeholder:text-disabled" style="min-height:50px;width:500px"><p><span data-slate-zero-width="n">\ufeff<br></span></p></div>')
        selector=await page.evaluate(RECOGNIZE,'input')
        assert selector
        frame,selector=await manager._find_editor(page)
        editor=frame.locator(selector)
        await editor.click();await editor.press('ControlOrMeta+a');await page.keyboard.insert_text('原始问题')
        assert '原始问题' in await editor.inner_text()
    manager._run(check())


def test_chat_editor_in_iframe(browser_models):
    manager,port=browser_models
    identifier=connect(manager,port)
    async def check():
        page=manager.runtime[identifier]['page']
        await page.set_content('<iframe style="width:500px;height:250px"></iframe>')
        await page.locator('iframe').evaluate("e=>e.srcdoc='<textarea style=\"width:300px;height:80px\"></textarea>'")
        frame,selector=await manager._find_editor(page)
        assert frame!=page.main_frame
        await frame.locator(selector).fill('Frame question')
        assert await frame.locator(selector).input_value()=='Frame question'
    manager._run(check(),timeout=20)
