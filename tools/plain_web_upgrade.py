from pathlib import Path
p=Path('app/pipeline.py');s=p.read_text(encoding='utf-8')
s=s.replace('    start = time.perf_counter()\n    transport',"    if payload.get('model_source') == 'web':\n        from .web_collection import collect_web\n        return collect_web(payload,cfg,progress)\n    start = time.perf_counter()\n    transport",1)
p.write_text(s,encoding='utf-8')
p=Path('app/browser/manager.py');s=p.read_text(encoding='utf-8')
s=s.replace("RECOGNIZE =", "READ_RESPONSES=(Path(__file__).with_name('read_responses.js')).read_text(encoding='utf-8-sig')\n\nRECOGNIZE =",1)
a=s.index('        old=await self._reply_texts(page)',s.index('    async def _exchange'))
b=s.index('        if len(prompt)>60000',a)
s=s[:a]+'''        before=await page.evaluate(READ_RESPONSES)
        old={item['id']:item['text'] for item in before}
        prompt=data.get('input')
        if not isinstance(prompt,str) or not prompt.strip():
            raise ValueError('网页收集仅接受用户原文，不接收内部审核任务')
'''+s[b:]
a=s.index('            texts=await self._reply_texts(page)',s.index('    async def _exchange'))
b=s.index('    async def _call(',a)
s=s[:a]+'''            responses=await page.evaluate(READ_RESPONSES)
            candidates=[r for r in responses if r['text'].strip() and r['text'].strip()!=prompt.strip()
                        and old.get(r['id'])!=r['text']]
            candidate=candidates[-1] if candidates else None
            busy=await self._locate(page,BUSY)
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
                    for link in candidate['links']:
                        parsed=urlsplit(link['url'])
                        if parsed.scheme in ('http','https') and parsed.hostname and not parsed.username and not parsed.password:
                            links.append({'url':link['url'],'title':link['title'][:500]})
                    return {'answer':candidate['text'],'links':links,'completion':'text_stable_and_no_busy_control'}
            else:stable_since=None;previous=None
        raise ValueError('等待网页自然语言回答超时。可能没有回复、尚在生成或回复区域无法识别；请在 Edge 查看。本次不会自动重发。')

'''+s[b:]
s=s.replace("                expected='judgments' if 'claims' in data else 'claims'\n                result=await asyncio.wait_for(self._exchange(record,session,system,data,timeout,expected),timeout=timeout+12)","                result=await asyncio.wait_for(self._exchange(record,session,'',data,timeout),timeout=timeout+12)")
s=s.replace("'check':self._check, ","")
# Remove obsolete structured test and response parsers from live manager.
a=s.index('    async def _check(');b=s.index('    async def _visible(',a);s=s[:a]+s[b:]
a=s.index('    async def _reply_texts(');b=s.index('    async def _guard(',a);s=s[:a]+s[b:]
s=s.replace(', parse_reply','')
p.write_text(s,encoding='utf-8')
