from pathlib import Path
p=Path('app/browser/store.py');s=p.read_text(encoding='utf-8-sig')
s=s.replace("        records = [r for r in records if r['id'] != record['id']]\n        records.append(record)","        position=next((i for i,r in enumerate(records) if r['id']==record['id']),None)\n        if position is None:records.append(record)\n        else:records[position]=record")
p.write_text(s,encoding='utf-8')
p=Path('tests/test_web_models.py');s=p.read_text(encoding='utf-8-sig')
s=s.replace("assert store.get_record(opened['id'])['status']=='ready'", "assert store.get_record(opened['id'])['status']=='saved'")
s=s.replace("assert manager._run(counts())==[3,3]", "assert manager._run(counts())==[2,2]").replace("assert manager._run(counts())==[4,4]", "assert manager._run(counts())==[3,3]")
a=s.index('def test_manual_click_recording_and_busy_isolation(')
s=s[:a]+'''def test_record_saves_session_without_sending_and_restores_after_restart(browser_models):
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
    result,_=manager.call(identifier,'test',{'task':'verify'},timeout=15)
    assert result['claims']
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
          const send=document.querySelector('[aria-label="发送"]');send.removeAttribute('aria-label');send.textContent='';send.title='Send message';
          const fresh=document.querySelector('[data-testid="create_conversation_button"]');fresh.removeAttribute('data-testid');fresh.textContent='Start a new thread';
          new MutationObserver(()=>document.querySelectorAll('[data-role="assistant"]').forEach(e=>e.removeAttribute('data-role'))).observe(document.querySelector('#messages'),{childList:true,subtree:true});
        }""")
    manager._run(alter())
    result,metrics=manager.call(identifier,'test',{'task':'verify'},timeout=15)
    assert result['claims']
    assert metrics['conversation_isolation']=='new_conversation'
'''
p.write_text(s,encoding='utf-8')
p=Path('tests/web_models_ui_smoke.py');s=p.read_text(encoding='utf-8-sig')
s=s.replace("        for index,host", "        expect(page.locator('[data-web-url]')).to_have_count(3)\n        expect(page.locator('#web-site-preset')).to_have_count(0)\n        for index,host")
s=s.replace("            page.select_option('#web-site-preset','')\n            page.fill('#web-site-url',f'http://{host}:{fixture.server_port}/chat')\n            page.locator('[data-web-action=add]').click()\n            expect(page.locator('.web-connection')).to_have_count(index+1,timeout=20000)\n            card=page.locator('.web-connection').nth(index)","            page.fill(f'[data-web-url=\"{index}\"]',f'http://{host}:{fixture.server_port}/chat')\n            page.locator(f'[data-web-action=slot-open][data-slot=\"{index}\"]').click()\n            card=page.locator('.web-session-row').nth(index)")
s=s.replace("expect(card.locator('.label.green')).to_be_visible(timeout=30000)","expect(card.locator('.web-session-state')).to_contain_text('已记录会话',timeout=30000)")
p.write_text(s,encoding='utf-8')
p=Path('tests/browser_smoke.py');s=p.read_text(encoding='utf-8').replace('[data-web-action=add]','[data-web-action=slot-open]');s=s.replace("expect(page.locator('[data-web-action=slot-open]')).to_be_visible()", "expect(page.locator('[data-web-action=slot-open]').first).to_be_visible()")
p.write_text(s,encoding='utf-8')
