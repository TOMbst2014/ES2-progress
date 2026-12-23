"""Optional second reading of evidence with a pretrained multilingual XNLI classifier."""
from functools import lru_cache
import json
from pathlib import Path
import sys

from .paths import ROOT
from .protocol import NLI_DEFAULT

MODEL = 'multilingual-MiniLMv2-L6-mnli-xnli (INT8)'
DIRECTORY = ROOT / 'data/models/news-nli'


@lru_cache(maxsize=1)
def load():
    import onnxruntime as ort
    vendor = str(ROOT / 'vendor/nli-python')
    if Path(vendor).is_dir() and vendor not in sys.path:
        sys.path.insert(0,vendor)
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(str(DIRECTORY/'tokenizer.json'))
    labels = json.loads((DIRECTORY/'config.json').read_text(encoding='utf-8'))['id2label']
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(DIRECTORY/'model_int8.onnx'),options,providers=['CPUExecutionProvider'])
    return tokenizer,labels,session


def predict(premise,hypothesis):
    import numpy as np
    tokenizer,labels,session = load()
    enc = tokenizer.encode(premise,hypothesis)
    if len(enc.ids)>512:
        return 'too_long', 0.0
    arrays = {'input_ids':enc.ids,'attention_mask':enc.attention_mask,'token_type_ids':enc.type_ids}
    inputs = {node.name:np.array([arrays[node.name]],dtype=np.int64) for node in session.get_inputs()}
    logits = session.run(None,inputs)[0][0]
    probabilities = np.exp(logits - np.max(logits))
    index = int(np.argmax(probabilities))
    label = labels[str(index)].lower()
    return label, float(probabilities[index] / probabilities.sum())


def relation(premise, hypothesis):
    label, score = predict(premise, hypothesis)
    return label if label == 'too_long' or score >= NLI_DEFAULT else 'uncertain'


def cross_check(claims):
    count = 0
    disagreements = 0
    agreements = 0
    uncertain = 0
    neutral = 0
    for c in claims:
        for e in c['evidence']:
            try:
                excerpt = next((p['excerpt'] for p in c.get('candidate_passages', [])
                                if p['source_id'] == e['source_id']), e['quote'])
                label = relation(excerpt,c['text'])
            except Exception:
                return {'model':MODEL,'pairs':count,'agreements':agreements,'uncertain':uncertain,
                        'disagreements':disagreements,'status':'模型或依赖不可用'}
            e['nli_code'] = label
            e['nli'] = {'entailment':'支持完整主张','contradiction':'与主张方向相反',
                        'neutral':'引文相关，但不足以覆盖完整主张',
                        'uncertain':'把握不足','too_long':'片段过长，未判读'}.get(label,'未识别的输出')
            if label=='too_long':
                continue
            count += 1
            expected = {'supports':'entailment','refutes':'contradiction'}[e['relation']]
            if label == expected:
                agreements += 1
            elif label in ('entailment','contradiction'):
                disagreements += 1
                e['needs_review'] = True
                e['accepted'] = False
            elif label == 'neutral':
                neutral += 1
                e['nli_neutral'] = True
            else:
                uncertain += 1
    return {'model':MODEL,'pairs':count,'agreements':agreements,'uncertain':uncertain,'neutral':neutral,
            'disagreements':disagreements,'status':'完成' if count else '无可判读引文'}
