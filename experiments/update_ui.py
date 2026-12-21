from pathlib import Path
p=Path('static/es2.js');s=p.read_text(encoding='utf-8')
s += '''\nconst es2ExperimentsLegacy=experimentsView;
experimentsView=function(){return `<section class="card onboarding"><h2>基线与消融实验</h2><p>已提供单模型 A/B/C、三模型多数、三模型证据门槛，以及来源分组与独立审核器的四组合对照。正式运行使用冻结证据与人工标签；下方规则检查不是模型评测。</p><p>打开项目目录中的 experiments/实验执行说明.txt 查看数据格式、运行命令和指标定义。</p><pre style="white-space:pre-wrap">python -m experiments.benchmark --dataset experiments/test.jsonl --live --out artifacts/benchmark-real-001</pre><p>真实结果写入指定目录中的 metrics.json、predictions.jsonl 和结果说明.txt。目前没有默认人工测试集，不显示虚构的模型准确率。</p></section>`+es2ExperimentsLegacy();};
'''
p.write_text(s,encoding='utf-8')
