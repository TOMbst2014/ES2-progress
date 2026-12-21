"""Score frozen dev pairs once; abstention is a miss, not a neutral prediction."""
import argparse
import json
from pathlib import Path
from app import news_nli, protocol
from .benchmark import digest, load_dataset

MAP = {'entailment':'supports', 'contradiction':'refutes', 'neutral':'neutral', 'too_long':None}


def sweep(rows, predict=news_nli.predict):
    if not rows or any(r['split'] != 'dev' or r['annotation_status'] != 'adjudicated' for r in rows):
        raise ValueError('阈值比较只允许已仲裁的 dev 集')
    pairs = []
    for row in rows:
        for source in row['sources']:
            label, score = predict(source['excerpt'], row['claim'])
            pairs.append(dict(id=row['id'], source_id=source['id'], gold=source['gold_relation'],
                              predicted=MAP[label], score=score))
    if not pairs:
        raise ValueError('开发集没有来源片段')
    results = []
    for threshold in protocol.NLI_GRID:
        kept = [p for p in pairs if p['predicted'] and p['score'] >= threshold]
        classes = {}
        for label in protocol.RELATIONS:
            tp = sum(p['gold'] == p['predicted'] == label for p in kept)
            actual = sum(p['gold'] == label for p in pairs)
            predicted = sum(p['predicted'] == label for p in kept)
            classes[label] = dict(support=actual, f1=2*tp/(actual+predicted) if actual+predicted else 0)
        results.append(dict(threshold=threshold, coverage=len(kept)/len(pairs), abstained=len(pairs)-len(kept),
                            macro_f1=sum(c['f1'] for c in classes.values())/len(classes), per_class=classes))
    return dict(version=protocol.VERSION, model=news_nli.MODEL, dataset_hash=digest(rows), results=results, pairs=pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    report = sweep(load_dataset(args.dataset))
    with Path(args.out).open('x', encoding='utf-8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    for r in report['results']:
        print(f"{r['threshold']:.2f}  Macro-F1={r['macro_f1']:.4f}  coverage={r['coverage']:.1%}")


if __name__ == '__main__':
    main()
