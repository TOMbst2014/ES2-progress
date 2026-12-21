from __future__ import annotations
import asyncio
import concurrent.futures
import importlib.util
import json
from pathlib import Path
import re
import threading
import time
import uuid
from urllib.parse import urlsplit

from . import store
from .adapters import INPUTS, SENDS, ANSWERS, NEW_CHATS, BUSY, validate_url, origin, preset_for

READ_RESPONSES=(Path(__file__).with_name('read_responses.js')).read_text(encoding='utf-8-sig')

RECOGNIZE = (Path(__file__).with_name('recognize.js')).read_text(encoding='utf-8-sig')


class BrowserModels:
    """Playwright objects live only on one async event loop, across all HTTP threads."""
    def __init__(self, headless=False, allow_local=False):
        self.headless = headless
        self.allow_local = allow_local
        self.loop = None
        self.thread = None
        self.lock = threading.Lock()
        self.runtime = {}
        self.jobs = {}
        self.pw = None
        self.closed = False
        self._access = None
        self._browser_lock = None
        self._session_locks = {}

    def _ensure_loop(self):
        with self.lock:
            if self.closed: raise ValueError('网页连接服务已关闭，请重新启动见真')
            if self.thread: return
            if not importlib.util.find_spec('playwright'):
                raise ValueError('当前 Python 缺少网页调用组件，请运行 install_web_models.bat 后重启见真。')
            event = threading.Event()
            def worker():
                self.loop = asyncio.new_event_loop()
                asyncio.set_event_loop(self.loop)
                event.set()
                self.loop.run_forever()
                self.loop.close()
            self.thread = threading.Thread(target=worker,daemon=True,name='verity-browser')
            self.thread.start()
            event.wait(5)

    def _submit(self, coroutine):
        try: self._ensure_loop()
        except Exception:
            coroutine.close()
            raise
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop)

    def _run(self, coroutine, timeout=12):
        future = self._submit(coroutine)
        try: return future.result(timeout)
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise ValueError('网页操作超时，请检查 Edge 窗口后重试') from None

    def action(self, name, payload):
        handlers = {'open':self._open_action, 'record':self._record,
                    'remove':self._remove, 'close':self._close_action}
        if name not in handlers: raise ValueError('未知网页连接操作')
        if name not in ('open',): store.check_id(payload.get('id'))
        if name == 'open' and not payload.get('id'):
            validate_url(payload.get('url',''), self.allow_local)
        job_id = uuid.uuid4().hex
        with self.lock:
            self.jobs[job_id] = {'status':'running','message':'正在处理网页连接…','created':time.time()}
            if len(self.jobs)>100:
                stale=next((key for key,val in self.jobs.items() if val['status']!='running'),None)
                if stale:self.jobs.pop(stale)
        async def execute():
            try:
                result = await asyncio.wait_for(handlers[name](payload), timeout=240)
                with self.lock: self.jobs[job_id].update(status='complete', result=result)
            except Exception as error:
                message = str(error) if isinstance(error,ValueError) else '网页操作失败。请检查登录状态和页面布局，再重新记录；原 API 配置不受影响。'
                with self.lock: self.jobs[job_id].update(status='error',error=message)
        self._submit(execute())
        return {'job_id':job_id}

    def job(self, identifier):
        with self.lock:
            item=self.jobs.get(identifier)
            if not item: raise ValueError('网页连接操作不存在')
            return dict(item)

    def status(self):
        records = store.all_records()
        # Snapshot plain state only. Do not touch Playwright objects on HTTP threads.
        with self.lock:
            sessions={key:{'busy':val.get('busy',False),'open':val.get('open',False),'last_error':val.get('last_error','')} for key,val in list(self.runtime.items())}
        return {'available':bool(importlib.util.find_spec('playwright')), 'connections':[
            {key:r.get(key) for key in ('id','name','url','host','status','recorded_at','tested_at','adapter')} |
            {'open':sessions.get(r['id'],{}).get('open',False), 'busy':sessions.get(r['id'],{}).get('busy',False),
             'last_error':sessions.get(r['id'],{}).get('last_error',''), 'ready':r.get('status') in ('saved','ready')} for r in records]}

    def models(self, identifiers):
        if not isinstance(identifiers,list) or not 1<=len(identifiers)<=5 or len(set(identifiers))!=len(identifiers):
            raise ValueError('请选择 1 至 5 个不同的已记录网站。可先单独测试豆包。')
        records = [store.get_record(i) for i in identifiers]
        if any(r.get('status') not in ('saved','ready') for r in records):
            raise ValueError('所选网页尚未保存登录会话，请登录后点击记录')
        # One website cannot vote multiple times under duplicate browser records.
        hosts={r['host'].lower().removeprefix('www.') for r in records}
        if len(hosts)!=len(records):raise ValueError('同一网站的多个记录不能作为多个独立模型，请选择不同网站')
        return [{'id':r['id'],'name':r['name'],'model':r['name']+'（网页会话）','base_url':r['url'],
                 'transport':'web','enabled':True,'ready':True,'web_id':r['id']} for r in records]

    def call(self, identifier, system, data, timeout=180, progress_callback=None):
        return self._run(self._call(identifier,system,data,timeout,progress_callback),timeout=timeout+20)

    async def _ensure_browser(self):
        if self._browser_lock is None: self._browser_lock=asyncio.Lock()
        async with self._browser_lock:
            if not self._access:
                self._access=store.FileLease(store.DATA/'controller.lock')
            if not self.pw:
                from playwright.async_api import async_playwright
                self.pw=await async_playwright().start()

    async def _session(self, record):
        identifier=record['id']
        lock=self._session_locks.setdefault(identifier,asyncio.Lock())
        async with lock:
            return await self._create_session(record)

    async def _create_session(self, record):
        identifier=record['id']
        session=self.runtime.get(identifier)
        if session and session.get('open'): return session
        await self._ensure_browser()
        try:
            context=await self.pw.chromium.launch_persistent_context(
                str(store.DATA/'profiles'/identifier),channel='msedge',headless=self.headless,
                no_viewport=True,accept_downloads=False,args=['--no-first-run'])
        except Exception:
            raise ValueError('无法打开专用 Edge。请确认已安装 Edge，并关闭另一端占用的网页连接。') from None
        session={'context':context,'open':True,'busy':False,'lock':asyncio.Lock(),'last_error':'','page':None}
        self.runtime[identifier]=session
        def closed(*args): session['open']=False
        context.on('close',closed)
        await self._restore_auth(record,context)
        page=context.pages[0] if context.pages else await context.new_page()
        session['page']=page
        try:
            await page.goto(record['url'],wait_until='domcontentloaded',timeout=45000)
        except Exception:
            # Keep the browser available for the user to finish navigation/login manually.
            session['last_error']='页面尚未载入，请在 Edge 中自行打开聊天网站后点击记录。'
        return session

    async def _page(self,session):
        pages=[p for p in session['context'].pages if not p.is_closed() and p.url.startswith(('https://','http://'))]
        if not pages: raise ValueError('未找到聊天页面，请先在专用 Edge 中打开并登录网页')
        for page in reversed(pages):
            try:
                if await page.evaluate('document.visibilityState === "visible"'): return page
            except Exception: pass
        if len(pages)==1:return pages[0]
        page=session.get('page')
        if page in pages:return page
        raise ValueError('请把需要记录的聊天网页切换到 Edge 当前标签页，再点击记录')

    async def _open_action(self,payload):
        if payload.get('id'):
            record=store.get_record(payload['id'])
        else:
            url=validate_url(payload.get('url',''),self.allow_local)
            record={'id':'web_'+uuid.uuid4().hex[:16], 'url':url, 'name':str(payload.get('name') or urlsplit(url).hostname)[:80],
                    'host':urlsplit(url).hostname, 'status':'draft','adapter':preset_for(url)['id']}
            existing=next((r for r in store.all_records() if origin(r['url'])==origin(url)),None)
            if existing: record=existing
            else: store.save_record(record)
        session=await self._session(record)
        page=await self._page(session)
        await page.bring_to_front()
        return {'id':record['id'],'message':'Edge 已打开。请自行登录并进入聊天页面，完成后回见真点击「记录」。'}

    async def _locate(self,page,selectors,editable=False):
        for selector in selectors:
            try:
                locator=page.locator(selector)
                for i in reversed(range(min(await locator.count(),30))):
                    item=locator.nth(i)
                    if await item.is_visible() and (not editable or await item.is_editable()): return selector
            except Exception: pass
        return None

    async def _detect(self,page):
        return {'input':await self._locate(page,INPUTS,True),'send':await self._locate(page,SENDS),
                'reply':await self._locate(page,ANSWERS),'new_chat':await self._locate(page,NEW_CHATS)}

    async def _save_auth(self,record,session,page=None):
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
        payload=json.dumps({'state':{'origins':[{'origin':o['origin'],'localStorage':o.get('localStorage',[])} for o in snapshot.get('state',{}).get('origins',[])]},'session':snapshot.get('session',{})},ensure_ascii=True)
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

    async def _visible(self,page,selector,editable=False):
        if not selector: raise ValueError('网页位置尚未记录')
        locator=page.locator(selector)
        for i in reversed(range(min(await locator.count(),100))):
            item=locator.nth(i)
            if await item.is_visible() and (not editable or await item.is_editable()):return item
        raise ValueError('网页布局或登录状态发生变化，请打开 Edge 处理后重新记录')

    async def _texts(self,page,selector):
        items=page.locator(selector)
        values=[]
        count=await items.count()
        for i in range(max(0,count-12),count):
            item=items.nth(i)
            if await item.is_visible(): values.append((await item.inner_text(timeout=3000))[:160000])
        return values

    async def _guard(self,page,record):
        if page.is_closed(): raise ValueError('Edge 聊天页已关闭，请重新打开连接')
        if origin(page.url)!=origin(record['url']):raise ValueError('网页已跳转到其他网站或登录页，请自行登录后重新记录')
        # Stop at challenges; never solve captchas, bypass blocks, or retry sends blindly.
        if await self._locate(page,['iframe[src*="captcha"]','iframe[src*="challenges.cloudflare"]','[data-testid="captcha"]']):
            raise ValueError('网页要求安全验证，请在 Edge 中自行完成后重新核查')

    async def _find_editor(self,page):
        # Wait for hydration and inspect visible frames. Keep browser navigation guard on top page.
        for attempt in range(40):
            for frame in page.frames:
                try:
                    if frame != page.main_frame:
                        element=await frame.frame_element()
                        if not await element.is_visible():continue
                    selector=await frame.evaluate(RECOGNIZE,'input')
                    if selector:
                        locator=frame.locator(selector)
                        if await locator.count()==1 and await locator.is_editable():return frame,selector
                except Exception:continue
            await page.wait_for_timeout(300)
        raise ValueError('页面加载后仍未识别到聊天输入框，请确认已进入对话页面；当前页面可能暂不兼容。')

    async def _exchange(self,record,session,system,data,timeout=180,expected=None,progress_callback=None):
        def notify(message):
            if progress_callback:
                try: progress_callback(message)
                except Exception: pass
        notify('正在打开或恢复登录会话')
        page=session.get('page')
        if page is None or page.is_closed():
            page=await self._page(session)
            session['page']=page
        await self._guard(page,record)
        # Locate controls afresh for each request. Recording never saves DOM coordinates.
        new_selector=await self._locate(page,NEW_CHATS) or await page.evaluate(RECOGNIZE,'new_chat')
        if new_selector:
            await (await self._visible(page,new_selector)).click(timeout=8000)
            await page.wait_for_timeout(700)
            session['isolation']='new_conversation'
        else:
            session['isolation']='existing_conversation'
        await self._guard(page,record)
        ui,input_selector=await self._find_editor(page)
        notify('已找到聊天输入框')
        editor=await self._visible(ui,input_selector,True)
        before=await ui.evaluate(READ_RESPONSES)
        old={item['id']:item['text'] for item in before}
        prompt=data.get('input')
        if not isinstance(prompt,str) or not prompt.strip():
            raise ValueError('网页收集仅接受用户原文，不接收内部审核任务')
        if len(prompt)>60000:raise ValueError('本次内容超过网页发送长度上限，请缩短输入或证据片段')
        await ui.evaluate(RECOGNIZE,'before_fill')
        rich=await editor.evaluate('(e)=>e.hasAttribute("data-slate-editor")||e.classList.contains("ProseMirror")||e.classList.contains("ql-editor")')
        if rich:
            await editor.click(timeout=10000)
            await editor.press('ControlOrMeta+a')
            await page.keyboard.insert_text(prompt)
        else:
            await editor.fill(prompt,timeout=10000)
        actual=await editor.evaluate('(e)=>e.value === undefined ? e.innerText : e.value')
        if ''.join(actual.replace('\ufeff','').replace('\u200b','').split())!=''.join(prompt.split()):
            raise ValueError('网页未完整接受输入内容，已停止发送，请确认网页允许输入此长度的文本')
        await self._guard(page,record)
        send_selector=None
        for attempt in range(12):
            send_selector=await ui.evaluate(RECOGNIZE,'send')
            if send_selector:break
            await page.wait_for_timeout(250)
        if not send_selector:raise ValueError('已填入任务，但无法可靠识别发送按钮，已停止自动发送。此页面暂不兼容；登录会话保留。')
        send=await self._visible(ui,send_selector)
        if not await send.is_enabled():raise ValueError('网页发送按钮不可用，请检查登录状态、使用额度或页面提示')
        await send.click(timeout=8000)  # exactly once: a timeout never triggers an automatic resend
        notify('已点击发送，正在等待网页确认')
        deadline=time.monotonic()+timeout
        stable_since=None
        previous=None
        last_status=time.monotonic()
        submitted=False
        saw_response=False
        while time.monotonic()<deadline:
            await page.wait_for_timeout(700)
            await self._guard(page,record)
            responses=await ui.evaluate(READ_RESPONSES)
            candidates=[r for r in responses if r['text'].strip() and (r.get('assistant') or r['text'].strip()!=prompt.strip())
                        and old.get(r['id'])!=r['text']]
            candidate=candidates[-1] if candidates else None
            busy=await self._locate(ui,BUSY)
            if candidate is not None:
                saw_response=True
            if not submitted:
                current=await editor.evaluate('(e)=>e.value === undefined ? e.innerText : e.value',timeout=700) if await editor.count() else ''
                submitted=bool(candidate or busy or not current.strip())
                if submitted: notify('网页已接收输入，等待完整回答')
            if candidate is not None:
                content=candidate['text']
                refusal=('涉嫌违反','违反使用规范','违反社区规范','无法回答该问题','无法回答这个问题',
                         '不能回答这个问题','无法提供此类','无法协助该请求','达到使用上限','请求过于频繁',
                         "I cannot assist with", "I can't help with that request")
                if any(phrase.casefold() in content.casefold() for phrase in refusal):
                    raise ValueError('网站返回拒答或使用限制，本轮已停止，不自动改写重发。网站提示：'+content[:400])
            if candidate is not None and not busy:
                signature=(candidate['id'],candidate['text'])
                if signature!=previous:stable_since=time.monotonic();previous=signature
                elif stable_since and time.monotonic()-stable_since>=5:
                    if len(candidate['text'])>160000:
                        raise ValueError('网页回答过长，未截断伪装成完整结果，请在网页查看')
                    links=[]
                    seen=set()
                    plain = [{'url':u.rstrip('.,;:!?)]}'), 'title':''} for u in
                             re.findall(r'https?://[^\s<>"`，。；、！？）】]+',candidate['text'])]
                    for link in candidate['links'] + plain:
                        url=link['url']
                        try: parsed=urlsplit(url)
                        except ValueError: continue
                        if (parsed.scheme in ('http','https') and parsed.hostname and not parsed.username
                                and not parsed.password and url not in seen):
                            seen.add(url)
                            links.append({'url':url,'title':(link['title'] or url)[:500]})
                    return {'answer':candidate['text'],'links':links,'completion':'text_stable_and_no_busy_control'}
            else:stable_since=None;previous=None
            if time.monotonic()-last_status>=8:
                elapsed=round(timeout-(deadline-time.monotonic()))
                phase = '网页正在生成' if busy else '已读到回复，正在等待内容稳定' if candidate else '网页已接收，但尚未读到回复' if submitted else '尚未确认网页接收输入'
                notify(f'{phase}，已等待 {elapsed} 秒')
                last_status=time.monotonic()
        phase = ('读到了内容，但未能确认回答完成' if saw_response else
                 '网页已接收，但未读到回复；若 Edge 中已显示回复，则该页面的回复区域暂未识别' if submitted else
                 '点击后未确认提交成功，请在 Edge 检查输入框和网站提示')
        raise ValueError(f'{phase}。本次等待超时，未自动重发。')

    async def _call(self,identifier,system,data,timeout,progress_callback=None):
        record=store.get_record(identifier)
        if record.get('status') not in ('saved','ready'):raise ValueError('请先打开网页，登录后点击记录')
        session=await self._session(record)
        if session['lock'].locked():raise ValueError('这个网页正在执行其他核查，请等待完成后再试')
        async with session['lock']:
            session['busy']=True
            started=time.perf_counter()
            try:
                result=await asyncio.wait_for(self._exchange(record,session,'',data,timeout,progress_callback=progress_callback),timeout=timeout+12)
                session['last_error']=''
                return result,{'latency_ms':round((time.perf_counter()-started)*1000),'tokens':0,'transport':'web','usage_available':False,'conversation_isolation':session.get('isolation')}
            except Exception as error:
                message=str(error) if isinstance(error,ValueError) else '网页调用中断，请检查 Edge 中的登录、网络和回复状态'
                session['last_error']=message
                raise ValueError(message) from None
            finally:session['busy']=False

    async def _close_action(self,payload):
        identifier=payload['id']
        session=self.runtime.get(identifier)
        if session:
            if session['lock'].locked():raise ValueError('网页正在核查中，完成后才能关闭')
            try:await self._save_auth(store.get_record(identifier),session)
            except Exception:pass
            await session['context'].close()
            self.runtime.pop(identifier,None)
        return {'message':'已关闭专用 Edge，登录状态保留在本机'}

    async def _remove(self,payload):
        identifier=payload['id']
        store.get_record(identifier)
        await self._ensure_browser()
        await self._close_action(payload)
        # Explicit remove clears this connection's isolated login profile, not ordinary Edge data.
        import shutil
        target=(store.DATA/'profiles'/identifier).resolve()
        parent=(store.DATA/'profiles').resolve()
        if not target.is_relative_to(parent) or target==parent:raise ValueError('登录目录不合法')
        if target.exists():shutil.rmtree(target)
        store.delete_record(identifier)
        return {'message':'已移除网页记录及该专用窗口的登录数据'}

    async def _shutdown(self):
        for identifier,session in list(self.runtime.items()):
            try:
                if session.get('open'):await self._save_auth(store.get_record(identifier),session)
            except Exception:pass
            try:await session['context'].close()
            except Exception:pass
        self.runtime.clear()
        if self.pw:await self.pw.stop()
        if self._access:self._access.close()

    def close(self):
        if self.closed:return
        if self.thread and self.loop:
            try:self._run(self._shutdown(),timeout=15)
            except Exception:pass
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join(timeout=3)
        self.thread=None
        self.loop=None
        self.pw=None
        self._access=None
        self._browser_lock=None
        self._session_locks={}
        self.closed=False


MANAGER = BrowserModels()
