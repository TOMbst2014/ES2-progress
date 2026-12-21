# ES2 可信度辅助评估工作台

本目录是从 ES 独立建立的第二版。原 ES 保留，运行数据、浏览器会话与数据库分别存放。

先阅读 [ES2可行性分析与使用说明.txt](ES2可行性分析与使用说明.txt)。

启动：双击 `start_client.bat` 打开原生 Windows 客户端，或双击 `start_web.bat` 自动打开 Edge。Web 默认端口8766，冲突时自动选择空闲端口。

## 当前流程

1. 网页模型只收到用户原文一次；API模式保留原有模型抽取与复核。
2. 自动显示本地文本比较、原始回答与分歧线索。
3. 可选独立审核器：抽取原子事实与模型立场，必须附可逐字匹配的原回答引文。
4. 提供来源片段或开启已配置检索后，审核器判断支持/反驳，系统验证引用。
5. 展示阶段状态、模型票的来源与方法、审核说明、证据覆盖和报告全文。
6. 报告导出只支持TXT和真正的Word DOCX。

没有已审核证据时显示“未评分”，不把未知显示为0分。网页模式的本地比较不是实际模型投票；审核器归因也与API模型独立复核票明确区分。

## 部署条件

- Python 3.10+；网页自动化需要Playwright和已安装Edge。
- Windows客户端需要WebView2 Runtime。客户端Python位置在 `desktop/python-path.txt`。
- 首次使用ES2需要在其专用Edge登录；没有复制原ES可能处于占用状态的浏览器登录配置。
- 要做语义审核，在模型设置启用独立审核器并填写可调用接口。未配置时仅做本地规则比较。
- 本地生成TXT/DOCX只使用Python标准库，不依赖Office安装。Office仅用于本次导出验收。

## 验证

`python -m pytest -q -p no:cacheprovider --basetemp=artifacts/pytest-new-run`

`python tests/web_models_ui_smoke.py`：受控聊天页端到端，包含原文发送、比较、报告、Word下载、历史。

`python tests/browser_smoke.py`：设置 `VERITY_TEST_URL` 指向运行服务后验证桌面/移动页面。

`client/Verity.exe --smoke-test`：原生窗口检查，结束后自动退出并在artifacts记录结果。

千问公开页面实际识别与填字已验证，未发送消息；真实账号、实际审核服务和正式数据集效果仍需用户环境验收。

客户端已加入PerMonitorV2和WinForms DPI配置，验收环境记录为96DPI，其他屏幕比例仍需实机检查。

## 主要代码

- `app/assessment.py`：比较、审核与可解释评分状态。
- `app/exports.py`：TXT/DOCX生成。
- `static/es2.js`：流程状态、投票、报告预览。
- `app/browser/recognize.js`、`manager.py`：富文本、延迟加载和iframe识别。
- `desktop/Client.cs`、`app.manifest`、`app.config`：DPI与原生客户端。

旧 docs 中的历次交付说明仅为开发历史，以本README、先读我.txt及ES2可行性分析TXT为当前使用说明。

## 基线与消融评测

已加入 `experiments/benchmark.py`。详见 `experiments/实验执行说明.txt`。三份单模型、三模型多数、证据门槛及来源分组/独立审核器2×2消融共8项策略输出，复用冻结问题证据与模型输出。正式评测需要人工仲裁标签和三个真实模型配置；合成验收不代表模型准确率。
