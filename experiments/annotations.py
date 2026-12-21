"""Developer CLI: create blind annotation drafts from local news reports."""
import argparse
from datetime import date, datetime, timezone
import json
from pathlib import Path


def drafts(report, event_group, split, as_of):
    if report.get('report_type') != 'news':
        raise ValueError('请选择新闻事实核查报告。')
    cutoff = date.fromisoformat(as_of)
    if report.get('article',{}).get('as_of') and report['article']['as_of'] > as_of:
        raise ValueError('标注截点不得早于或晚于核查实际采用的新闻来源截点。')
    sources = {s['id']:s for s in report['sources']}
    rows = []
    for claim in report['claims']:
        frozen = []
        for passage in claim.get('candidate_passages', []):
            s = sources[passage['source_id']]
            try:
                if date.fromisoformat(s['published_at'][:10]) > cutoff:
                    continue
            except (TypeError, ValueError):
                continue
            frozen.append({**s, 'excerpt':passage['excerpt']})
            # Leave provenance for review, but require human-confirmed origin groups.
            frozen[-1]['origin_group'] = s.get('origin_group') or ''
        normalized_sources = []
        for index,s in enumerate(frozen,1):
            group = s['origin_group'] or f'待人工分组-{s.get("publisher") or "未知发布方"}'
            normalized_sources.append({'id':f'S{index}','url':s['url'],'title':s.get('title',''),
                'gold_relation':None,'publisher':s.get('publisher',''),'origin_group':group,'published_at':s.get('published_at',''),
                'retrieved_at':s.get('retrieved_at',''),'excerpt':s['excerpt']})
        rows.append({'id':report['id']+'-'+claim['id'],'event_group':event_group,'split':split,
                     'as_of':as_of,'question':report['input'],'claim':claim['text'],'sources':normalized_sources,
                     'gold_label':None,'gold_evidence':[],'annotation_status':'pending'})
    if not rows:
        raise ValueError('报告没有可作为标注起点的事实。')
    return rows


def main():
    parser = argparse.ArgumentParser(description='导出盲标草稿，或验证已仲裁的冻结样本。')
    sub = parser.add_subparsers(dest='action',required=True)
    draft = sub.add_parser('draft')
    draft.add_argument('--report',required=True,help='核查报告 ID，可从报告导出地址中查看')
    draft.add_argument('--event',required=True)
    draft.add_argument('--as-of',required=True,help='发布日期截点 YYYY-MM-DD')
    draft.add_argument('--split',default='test',choices=['train','dev','test'])
    draft.add_argument('--out',required=True)
    check = sub.add_parser('validate')
    check.add_argument('--dataset',required=True)
    args = parser.parse_args()
    try:
        if args.action == 'validate':
            from .benchmark import load_dataset
            print(f'标注校验通过：{len(load_dataset(args.dataset))} 条。')
        else:
            from app.storage import get
            report = get(args.report)
            if not report:
                raise ValueError('找不到该报告。')
            rows = drafts(report,args.event,args.split,args.as_of)
            with Path(args.out).open('x',encoding='utf-8') as stream:
                stream.writelines(json.dumps(row,ensure_ascii=False)+'\n' for row in rows)
            print(f'已写入 {len(rows)} 条待标注事实：{args.out}')
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__=='__main__':
    main()
