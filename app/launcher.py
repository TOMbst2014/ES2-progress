"""One-click Web startup, Edge discovery, and managed local server lifecycle."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import urllib.request

from .paths import ROOT
from .server import Handler, ThreadingHTTPServer, WORKSPACE_ID


class LocalService:
    """A service owned by this process; closing it never stops another instance."""
    def __init__(self, port=0):
        self.server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True, name='verity-http')
        self.thread.start()
        self.port = self.server.server_port
        self.url = f'http://127.0.0.1:{self.port}'
        self.closed = False

    def close(self):
        if not self.closed:
            self.closed = True
            from .browser.manager import MANAGER
            MANAGER.close()
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=3)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def is_our_server(port):
    if not isinstance(port, int) or not 0 < port < 65536:
        return False
    try:
        # Local requests must not be sent through a system proxy.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f'http://127.0.0.1:{port}/api/health', timeout=.7) as response:
            obj = json.loads(response.read(8192))
        return obj.get('app') == 'verity' and obj.get('workspace') == WORKSPACE_ID
    except (OSError, ValueError, AttributeError):
        return False


def find_edge():
    candidates = []
    if os.environ.get('VERITY_EDGE_PATH'):
        candidates.append(Path(os.environ['VERITY_EDGE_PATH']))
    found = shutil.which('msedge')
    if found:
        candidates.append(Path(found))
    for variable in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'):
        if os.environ.get(variable):
            candidates.append(Path(os.environ[variable]) / 'Microsoft' / 'Edge' / 'Application' / 'msedge.exe')
    if os.name == 'nt':
        import winreg
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe') as key:
                    candidates.append(Path(winreg.QueryValue(key, None)))
            except OSError:
                pass
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise RuntimeError('未找到 Microsoft Edge。请安装 Edge，或将 VERITY_EDGE_PATH 设置为 msedge.exe 的完整路径。')


def open_edge(url):
    return subprocess.Popen([str(find_edge()), '--new-window', url], close_fds=True)


def prepare_web(port=8766, runtime_path=None):
    """Return (URL, owned service or None), reusing only this project's service."""
    runtime_path = runtime_path or ROOT / 'data' / 'web-runtime.json'
    candidates = [port] if port else []
    try:
        record = json.loads(runtime_path.read_text(encoding='utf-8'))
        if record.get('workspace') == WORKSPACE_ID:
            candidates.append(record.get('port'))
    except (OSError, ValueError, AttributeError):
        pass
    for candidate in candidates:
        if is_our_server(candidate):
            return f'http://127.0.0.1:{candidate}', None
    try:
        service = LocalService(port)
    except OSError:
        # A foreign service must never be opened as though it were this application.
        if port and is_our_server(port):
            return f'http://127.0.0.1:{port}', None
        if not port:
            raise
        service = LocalService(0)
    runtime_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        runtime_path.write_text(json.dumps({'workspace':WORKSPACE_ID, 'port':service.port, 'pid':os.getpid()}), encoding='utf-8')
    except OSError:
        service.close()
        raise
    return service.url, service


def main():
    parser = argparse.ArgumentParser(description='见真 Web 版：启动服务并自动打开 Microsoft Edge')
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--no-browser', action='store_true', help='只启动服务，不打开 Edge（用于测试或调试）')
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error('端口范围必须为0–65535；0表示自动分配')
    service = None
    try:
        url, service = prepare_web(args.port)
        print(f'Verity Web: {url}', flush=True)
        if not args.no_browser:
            open_edge(url)
        if service is None:
            print('已打开正在运行的同一项目，无需重复启动服务。', flush=True)
            return
        print('请保留这个服务窗口；按 Ctrl+C 停止。重复双击启动入口会重新打开 Edge。', flush=True)
        while service.thread.is_alive():
            service.thread.join(timeout=.5)
    except KeyboardInterrupt:
        pass
    finally:
        if service:
            service.close()
