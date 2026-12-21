"""Collect natural-language website answers, then organize them locally.
No internal instructions or evidence packets are sent to websites.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import re
import time
import uuid

from .core import assess_claim, clean_sources, merge_claims, summarize
from .providers import Budget, news_collection_text


def split_answer(text):
    # Candidate sentences, NOT semantic fact extraction or verified facts.
    sentences=re.split(r'(?<=[。！？!?])\s*|(?<=\.)\s+(?=[A-Z])|\n+',text)
    return [{'text':s.strip()[:600],'kind':'待核查语句'} for s in sentences if len(s.strip())>=8][:16]


def collect_web(payload,cfg,progress):
    from .browser.manager import MANAGER
    started=time.perf_counter()
    models=MANAGER.models(payload.get('web_model_ids',[]))
    budget=Budget(cfg['max_calls'])
    events=[]
    statuses={model['id']:{'name':model['name'],'status':'等待发送','message':'正在排队'} for model in models}
    def log(stage,message,percentage=None):
        events.append({'stage':stage,'message':message})
        progress(stage,message,percentage,dict(statuses))
    sent_text = news_collection_text(payload,cfg)
    log('发送原文','已在原文末尾附加保存的收集提示，每个网页发送一次。' if sent_text!=payload['text'] else '每个选中网页发送一次原文。',10)
    results=[]
    def call(model):
        budget.reserve()
        def notify(message):
            statuses[model['id']].update(status='处理中',message=message)
            completed=sum(value['status'] in ('已回答','失败') for value in statuses.values())
            percent=10+round(35*completed/len(models))
            log('网页回答',f'{model["name"]}：{message}',percent)
        statuses[model['id']].update(status='正在发送',message='正在打开聊天页')
        notify('正在打开聊天页')
        return MANAGER.call(model['web_id'],'',{'input':sent_text},timeout=180,progress_callback=notify)
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures={pool.submit(call,m):m for m in models}
        for future in as_completed(futures):
            model=futures[future]
            try:
                reply,metrics=future.result()
                answer=reply.get('answer','')
                if not isinstance(answer,str) or not answer.strip():raise ValueError('网页没有返回可收集的回答')
                statuses[model['id']].update(status='已回答',message=f'收到回答，用时 {metrics["latency_ms"]/1000:.1f} 秒')
                results.append({'id':model['id'],'name':model['name'],'model':model['model'],'transport':'web',
                                'status':'success','answer':answer,'links':reply.get('links',[]),
                                'received_at':datetime.now(timezone.utc).isoformat(),**metrics})
            except Exception as error:
                statuses[model['id']].update(status='失败',message=str(error) if isinstance(error,ValueError) else '网页调用中断，请查看 Edge 中该网页')
                results.append({'id':model['id'],'name':model['name'],'model':model['model'],'transport':'web',
                                'status':'error','answer':str(error) if isinstance(error,ValueError) else '网页收集失败，请查看 Edge',
                                'links':[],'tokens':0,'latency_ms':None,'received_at':datetime.now(timezone.utc).isoformat()})
            done=sum(value['status'] in ('已回答','失败') for value in statuses.values())
            log('网页回答',f'网页回答已返回 {done}/{len(models)}。',10+round(35*done/len(models)))
    results.sort(key=lambda m:m['id'])
    successful=[r for r in results if r['status']=='success']
    log('本地整理',f'已收到 {len(successful)}/{len(models)} 份自然语言回答；本地分句、去重并收集回答中的链接。',50)
    outputs=[{'model_id':r['id'],'claims':split_answer(r['answer'])} for r in successful]
    claims=merge_claims(outputs)
    sources=clean_sources([{**s,'provenance':'user_provided','authority':.5} for s in payload.get('sources',[])])
    # Website answers and unvisited links must never masquerade as independently checked evidence.
    assessed=[assess_claim(c,[],sources) for c in claims]
    for result in results:result['claims']=[c['id'] for c in claims if result['id'] in c['models']]
    links=[];seen=set()
    for r in results:
        for link in r['links']:
            key = (r['id'],link['url'])
            if key not in seen:
                links.append({**link,'model_id':r['id'],'model_name':r['name'],'verified':False});seen.add(key)
    log('收集完成','保留各网页完整回答和出处线索；未追加网页审核请求，未调用 API 审核器。')
    summary=summarize(assessed)
    summary['requires_review']=True
    limitations=[
        '本模式仅收集网页的自然语言回答，并在本地规则分句、精确去重；不是已完成的语义核查。',
        '是否实际联网搜索由网站和用户已选择的搜索模式决定，程序不将普通回答宣称为搜索结果。',
        '回答中提到的链接只是待核验线索，未抓取原文、核对真实性或判断其是否支持候选语句。',
        '没有外部证据复核，不因多个模型说法相同而提高证据分数。原始回答请在“模型对比”中阅读。',
        '网页模型版本与配额由网站控制；拒答、验证码、额度限制会停止该网页本轮收集，不自动改写或重复发送。',
        '完成判断依据新增回答区域、生成状态和文本稳定窗口，网站无完成信号时仍可能存在流式停顿误判。',
    ]
    if any(r.get('conversation_isolation')=='existing_conversation' for r in results):
        limitations.append('部分网页复用了当前对话，可能受到已有上下文影响。')
    limitations += [r['name']+'：'+r['answer'] for r in results if r['status']=='error']
    return {'id':uuid.uuid4().hex,'mode':'live','model_source':'web','report_type':'web_collection',
            'task':payload['task'],'input':payload['text'],'sent_text':sent_text,
            'created_at':datetime.now(timezone.utc).isoformat(),'claims':assessed,'summary':summary,
            'sources':sources,'collected_links':links,'models':results,'reviews':[],'audit':None,
            'answer':f'已收集 {len(successful)}/{len(models)} 份回答及 {len(links)} 条出处线索。请在“模型对比”查看完整回答；本地整理出的语句和链接尚未核实。',
            'events':events,'duration_ms':round((time.perf_counter()-started)*1000),
            'usage':{'available':False,'total_tokens':0,'calls':budget.calls,'note':'网页未提供 Token 用量；0为占位值'},
            'limitations':limitations,'degraded':len(successful)!=len(models),
            'config_snapshot':{'models':[{'id':m['id'],'model':m['model'],'transport':'web'} for m in models],
                               'strategy':'original_text_once_then_local_collection','quorum':2,'max_calls':cfg['max_calls']}}
