from pathlib import Path
p=Path('app/browser/manager.py')
s=p.read_text(encoding='utf-8')
s=s.replace("RECORDER = (Path(__file__).with_name('recorder.js')).read_text(encoding='utf-8-sig')", "RECOGNIZE = (Path(__file__).with_name('recognize.js')).read_text(encoding='utf-8-sig')")
s=s.replace("'record':self._record, 'finish':self._finish,", "'record':self._record,")
s=s.replace("'presets':PRESETS, ", '')
s=s.replace("r.get('status')=='ready'", "r.get('status') in ('saved','ready')")
s=s.replace("r.get('status')!='ready'", "r.get('status') not in ('saved','ready')")
s=s.replace('所选网页尚未完成记录和测试，请到模型设置完成记录','所选网页尚未保存登录会话，请登录后点击记录')
s=s.replace("record.get('status')!='ready'", "record.get('status') not in ('saved','ready')")
s=s.replace('网页尚未完成连接测试','请先打开网页，登录后点击记录')
s=s.replace("'name':str(payload.get('name') or preset_for(url)['name'])[:80]", "'name':str(payload.get('name') or urlsplit(url).hostname)[:80]")
# Reuse a URL's existing profile instead of creating a new login requirement on every open.
s=s.replace("            store.save_record(record)\n        session=await self._session(record)", "            existing=next((r for r in store.all_records() if origin(r['url'])==origin(url)),None)\n            if existing: record=existing\n            else: store.save_record(record)\n        session=await self._session(record)",1)
s=s.replace("        page=context.pages[0] if context.pages else await context.new_page()", "        await self._restore_auth(record,context)\n        page=context.pages[0] if context.pages else await context.new_page()")
start=s.index('    async def _record(self,payload):')
end=s.index('    async def _check(self,payload):',start)
s=s[:start]+'''    async def _save_auth(self,record,session,page=None):
        page=page or session.get('page')
        state=await session['context'].storage_state(indexed_db=True)
        session_data={}
        if page and not page.is_closed():
            try:
                session_data=await page.evaluate('({origin:location.origin,values:Object.fromEntries(Object.entries(sessionStorage))})')
            except Exception: pass
        folder=store.DATA/'profiles'/record['id']
        folder.mkdir(parents=True,exist_ok=True)
        target=folder/'verity-session.json'
        temp=folder/'verity-session.tmp'
        temp.write_text(json.dumps({'state':state,'session':session_data},ensure_ascii=False),encoding='utf-8')
        temp.replace(target)

    async def _restore_auth(self,record,context):
        target=store.DATA/'profiles'/record['id']/'verity-session.json'
        if not target.exists():return
        snapshot=json.loads(target.read_text(encoding='utf-8'))
        # Persistent profile retains IndexedDB/local storage; explicitly restore session cookies
        # because browser shutdown otherwise discards cookies without an expiration date.
        cookies=[c for c in snapshot.get('state',{}).get('cookies',[]) if c.get('expires',-1)<0 or c.get('expires',0)>time.time()]
        if cookies:await context.add_cookies(cookies)
        payload=json.dumps(snapshot,ensure_ascii=True)
        await context.add_init_script(script="""(snapshot => {
          const local=(snapshot.state.origins||[]).find(o=>o.origin===location.origin);
          if(local) for(const item of local.localStorage||[]) if(localStorage.getItem(item.name)===null)localStorage.setItem(item.name,item.value);
          const session=snapshot.session;
          if(session&&session.origin===location.origin&&!sessionStorage.getItem('__verity_restored')){
            for(const [key,value] of Object.entries(session.values||{})) if(sessionStorage.getItem(key)===null)sessionStorage.setItem(key,value);
            sessionStorage.setItem('__verity_restored','1');
          }
        })("""+payload+")")

    async def _record(self,payload):
        record=store.get_record(payload['id'])
        session=await self._session(record)
        if session['lock'].locked():raise ValueError('网页正在核查中，请完成后再记录')
        async with session['lock']:
            page=await self._page(session)
            url=validate_url(page.url,self.allow_local)
            # Remove an old overlay if the user kept a pre-upgrade browser tab open.
            await page.evaluate('window.__verityRecorder && window.__verityRecorder.remove()')
            record.update(url=url,host=urlsplit(url).hostname,status='saved',recorded_at=time.time(),adapter='auto')
            record.pop('selectors',None)
            session['page']=page
            await self._save_auth(record,session,page)
            store.save_record(record)
            session['last_error']=''
            return {'id':record['id'],'message':'已记录当前网页和登录会话。下次打开会复用此会话；开始任务时自动识别聊天输入框，无需点选，也未发送测试消息。'}

'''+s[end:]
s=s.replace("        if not record.get('selectors'): raise ValueError('请先记录网页位置')", "        if record.get('status') not in ('saved','ready'): raise ValueError('请先登录后点击记录')")
s=s.replace("record.update(status='ready',recorded_at=time.time(),tested_at=time.time())", "record.update(status='saved',tested_at=time.time())")
s=s.replace("'记录成功：已验证自动发送和回复提取，可以选择此网页参与核查。'", "'自动识别测试成功，可以使用此网页核查。'")
s=s.replace("'网页测试没有返回约定内容，请重新记录回复区域'", "'网页未返回约定内容，当前页面暂不支持自动提取；登录会话已保留'")
start=s.index('        mapping=record.get(\'selectors\',{})',s.index('    async def _exchange'))
end=s.index('        request_id=uuid.uuid4().hex',start)
s=s[:start]+'''        # Locate controls afresh for each request. Recording never saves DOM coordinates.
        new_selector=await self._locate(page,NEW_CHATS) or await page.evaluate(RECOGNIZE,'new_chat')
        if new_selector:
            await (await self._visible(page,new_selector)).click(timeout=8000)
            await page.wait_for_timeout(700)
            session['isolation']='new_conversation'
        else:
            session['isolation']='existing_conversation'
        await self._guard(page,record)
        input_selector=await page.evaluate(RECOGNIZE,'input')
        if not input_selector:
            raise ValueError('当前页面没有识别到可编辑的聊天输入框。请打开 Edge，确认已登录并进入对话页面；不需要重新录制。')
        editor=await self._visible(page,input_selector,True)
        old=await self._reply_texts(page)
'''+s[end:]
s=s.replace('请重新记录输入框','请确认网页允许输入此长度的文本')
s=s.replace("        send=await self._visible(page,mapping.get('send'))", "        send_selector=await self._locate(page,SENDS) or await page.evaluate(RECOGNIZE,'send')\n        if not send_selector:raise ValueError('已填入任务，但无法可靠识别发送按钮，已停止自动发送。此页面暂不兼容；登录会话保留。')\n        send=await self._visible(page,send_selector)")
s=s.replace("texts=await self._texts(page,mapping['reply'])", "texts=await self._reply_texts(page)")
s=s.replace("'usage_available':False}", "'usage_available':False,'conversation_isolation':session.get('isolation')}")
s=s.replace("            await session['context'].close()\n            self.runtime.pop(identifier,None)", "            try:await self._save_auth(store.get_record(identifier),session)\n            except Exception:pass\n            await session['context'].close()\n            self.runtime.pop(identifier,None)")
s=s.replace("        for session in list(self.runtime.values()):\n            try:await session['context'].close()", "        for identifier,session in list(self.runtime.items()):\n            try:\n                if session.get('open'):await self._save_auth(store.get_record(identifier),session)\n            except Exception:pass\n            try:await session['context'].close()")
# Changed content with exact request ID is considered only outside editable/user containers.
pos=s.index('    async def _guard(')
s=s[:pos]+'''    async def _reply_texts(self,page):
        values=[]
        for selector in ANSWERS:
            values.extend(await self._texts(page,selector))
        discovered=await page.evaluate("""() => {
          const options=[...document.querySelectorAll('pre,article,[role="article"],p,div')];
          return options.filter(e=>{
            if(e.closest('[contenteditable="true"],textarea,[role="textbox"],[data-role="user"],[data-message-author-role="user"]'))return false;
            if(!e.getBoundingClientRect().height)return false;
            const t=e.innerText||'';
            if(t.length>160000||!t.includes('verity_request_id')||t.includes('任务规则：'))return false;
            return ![...e.children].some(c=>(c.innerText||'').includes('verity_request_id'));
          }).slice(-16).map(e=>e.innerText);
        }""")
        return list(dict.fromkeys(values+discovered))

'''+s[pos:]
p.write_text(s,encoding='utf-8')
# Remove product choices; domain-specific DOM candidates remain invisible implementation details.
p=Path('app/browser/adapters.py');s=p.read_text(encoding='utf-8-sig')
a=s.index('PRESETS = [');b=s.index('INPUTS =',a);s=s[:a]+'PRESETS = []\n'+s[b:]
a=s.index('def preset_for(');b=s.index('\n\ndef parse_reply',a)
s=s[:a]+"def preset_for(url):\n    return {'id':'auto','name':urlsplit(url).hostname or '网页模型','url':url}\n"+s[b:]
p.write_text(s,encoding='utf-8')
