import json
import threading
import urllib.error
import urllib.request

import pytest

from app import server, storage
from app.demo import DEMO_INPUT


@pytest.fixture
def local_server(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, 'DB', tmp_path / 'test.sqlite3')
    service = server.ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
    thread = threading.Thread(target=service.serve_forever, daemon=True)
    thread.start()
    yield f'http://127.0.0.1:{service.server_port}'
    service.shutdown()
    service.server_close()


def request(base, path, payload=None, token=None, headers=None):
    combined = dict(headers or {})
    if token:
        combined['X-Verity-Token'] = token
    if payload is not None:
        combined['Content-Type'] = 'application/json'
    req = urllib.request.Request(base+path, data=json.dumps(payload).encode() if payload is not None else None, headers=combined)
    try:
        with urllib.request.urlopen(req) as res:
            return res.status, res.read(), res.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def test_same_origin_and_session_required(local_server):
    status, _, _ = request(local_server, '/api/evaluation', {})
    assert status == 403
    status, _, _ = request(local_server, '/api/evaluation', {}, server.TOKEN, {'Origin':'https://untrusted.example'})
    assert status == 403
    status, _, _ = request(local_server, '/api/demo', headers={'Host':'untrusted.example'})
    assert status == 403


def test_demo_input_not_silently_replaced(local_server):
    status, body, _ = request(local_server, '/api/analyze', {'text':'Some other statement', 'mode':'demo', 'task':'verify'}, server.TOKEN)
    assert status == 400
    assert 'error' in json.loads(body)
    assert storage.history() == []


def test_report_persist_and_export_roundtrip(local_server):
    from app.demo import demo_report
    report=demo_report()
    report['id']='export-fixture'
    report['mode']='live'
    from app.assessment import finalize
    from app.providers import DEFAULT
    report=finalize(report,DEFAULT)
    storage.save(report)
    rid=report['id']
    assert storage.get(rid) == report
    status, exported, headers = request(local_server, '/api/export?id='+rid+'&format=txt')
    assert status == 200
    assert report['input'] in exported.decode('utf-8-sig')
    assert 'attachment' in headers['Content-Disposition']
    status, exported, _ = request(local_server, '/api/export?id='+rid+'&format=docx')
    assert status == 200
    assert exported.startswith(b'PK')


def test_unknown_paths_and_invalid_payload(local_server):
    status, _, _ = request(local_server, '/api/missing')
    assert status == 404
    status, _, _ = request(local_server, '/api/analyze', ['invalid'], server.TOKEN)
    assert status == 400
    status, _, _ = request(local_server, '/api/analyze', {'text':'x'*5001}, server.TOKEN)
    assert status == 400


def test_demo_removed(local_server):
    status,_,_=request(local_server,'/api/demo')
    assert status==404
    status,body,_=request(local_server,'/api/bootstrap')
    assert 'demo_input' not in json.loads(body)
