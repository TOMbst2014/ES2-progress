from pathlib import Path
p=Path('app/server.py');s=p.read_text(encoding='utf-8').replace('??? TXT ? Word ??','仅支持 TXT 或 Word 导出');p.write_text(s,encoding='utf-8')
p=Path('app/browser/manager.py');s=p.read_text(encoding='utf-8').replace('?????????????????????????????????????????','页面加载后仍未识别到聊天输入框，请确认已进入对话页面；当前页面可能暂不兼容。');p.write_text(s,encoding='utf-8')
p=Path('tests/web_models_ui_smoke.py');s=p.read_text(encoding='utf-8').replace("to_have_text('???')","to_have_text('未评分')").replace("to_contain_text('??????')","to_contain_text('模型原始回答')");p.write_text(s,encoding='utf-8')
p=Path('desktop/Client.cs');s=p.read_text(encoding='utf-8').replace('报告文件 (*.md;*.json)|*.md;*.json|所有文件 (*.*)|*.*','分析报告 (*.txt;*.docx)|*.txt;*.docx|所有文件 (*.*)|*.*');p.write_text(s,encoding='utf-8')
