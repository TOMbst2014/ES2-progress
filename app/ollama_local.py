"""Start the local auditor on demand, using the user's existing Ollama installation."""
import http.client
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time


HOST = '127.0.0.1'
PORT = 11434
_lock = threading.Lock()


def local_auditor(model):
    return model.get('enabled') and model.get('base_url','').rstrip('/') in {
        f'http://{HOST}:{PORT}/v1', f'http://localhost:{PORT}/v1'
    } and bool(model.get('model'))


def executable():
    filename = 'ollama.exe' if os.name == 'nt' else 'ollama'
    for variable in ('LOCALAPPDATA','ProgramFiles'):
        if value := os.environ.get(variable):
            root = Path(value)
            path = (root/'Programs'/'Ollama' if variable=='LOCALAPPDATA' else root/'Ollama')/filename
            if path.is_file():
                return str(path)
    return shutil.which(filename)


def request(path, body=None, timeout=2):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    try:
        conn.request('POST' if body is not None else 'GET', path,
                     json.dumps(body).encode() if body is not None else None,
                     {'Content-Type':'application/json'})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f'Ollama 接口返回 HTTP {response.status}，请检查服务或模型。')
        data = json.loads(response.read(2_000_001))
        if not isinstance(data, dict):
            raise ValueError('本机端口没有返回有效的 Ollama 数据。')
        return data
    finally:
        conn.close()


def names(path):
    data = request(path)
    models = data.get('models')
    if not isinstance(models,list):
        raise ValueError('本机端口没有返回 Ollama 模型列表。')
    return {m['name'] for m in models if isinstance(m,dict) and isinstance(m.get('name'),str)}


def model_tag(model):
    return model if ':' in model.rsplit('/',1)[-1] else model+':latest'


def status(model):
    if not local_auditor(model):
        return {'state':'unconfigured','message':'请先启用独立审核器，保存本机 Ollama 地址及模型名称。'}
    tag = model_tag(model['model'])
    try:
        if tag not in names('/api/tags'):
            return {'state':'missing','message':f'Ollama 已运行，本机模型列表中没有 {tag}。请核对已保存的模型名称。'}
        if tag in names('/api/ps'):
            return {'state':'loaded','message':f'{tag} 已加载，可进行本地审核。'}
        return {'state':'idle','message':f'Ollama 已运行，{tag} 尚未加载。'}
    except ConnectionRefusedError:
        if not executable():
            return {'state':'not_installed','message':'未找到 Ollama。请先安装 Ollama 并下载审核模型。'}
        return {'state':'offline','message':f'Ollama 尚未启动。审核模型为 {tag}。'}
    except (OSError, ValueError, http.client.HTTPException):
        return {'state':'error','message':'无法读取 Ollama 状态，请检查本机 11434 端口及 Ollama 服务。'}


def launch():
    path = executable()
    if not path:
        raise ValueError('本机未找到 Ollama 程序。')
    try:
        return subprocess.Popen([path,'serve'], env={**os.environ,'OLLAMA_HOST':f'{HOST}:{PORT}'},
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except OSError as exc:
        raise ValueError('启动 Ollama 失败，请检查安装路径和运行权限。') from exc


def start(model):
    with _lock:
        current = status(model)
        if current['state']=='offline':
            child = launch()
            deadline = time.monotonic()+25
            while time.monotonic()<deadline:
                time.sleep(.3)
                current = status(model)
                if current['state'] not in ('offline','error'):
                    break
                if child.poll() is not None and current['state']=='offline':
                    # Another ES2 process may already be starting the shared service.
                    time.sleep(.5)
            if current['state']=='offline':
                raise ValueError('Ollama 未在 25 秒内就绪，请查看服务状态后重试。')
        if current['state']=='loaded':
            return current
        if current['state']!='idle':
            raise ValueError(current['message'])
        try:
            response = request('/api/generate',{'model':model['model'],'stream':False,'keep_alive':'5m'},timeout=120)
            if response.get('done') is not True:
                raise ValueError('Ollama 未确认模型加载完成。')
        except (OSError,http.client.HTTPException) as exc:
            raise ValueError('加载审核模型失败或超时，请检查本机可用内存后重试。') from exc
        current = status(model)
        if current['state']!='loaded':
            raise ValueError(current['message'])
        return current
