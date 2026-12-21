import json
import socket
from unittest.mock import patch

from app.launcher import LocalService, prepare_web, is_our_server, open_edge


def test_owned_service_health_and_close():
    with LocalService(0) as service:
        port=service.port
        assert is_our_server(port)
    assert not is_our_server(port)


def test_reuses_own_service(tmp_path):
    with LocalService(0) as existing:
        url, owned=prepare_web(existing.port, tmp_path/'runtime.json')
        assert url==existing.url
        assert owned is None
        assert is_our_server(existing.port)


def test_foreign_port_falls_back_to_free_port(tmp_path):
    occupied=socket.socket()
    occupied.bind(('127.0.0.1',0))
    occupied.listen()
    port=occupied.getsockname()[1]
    try:
        url, owned=prepare_web(port, tmp_path/'runtime.json')
        try:
            assert owned.port != port
            assert is_our_server(owned.port)
            again, second=prepare_web(port, tmp_path/'runtime.json')
            assert again==url
            assert second is None
        finally:
            owned.close()
    finally:
        occupied.close()


def test_edge_uses_explicit_browser_and_new_window():
    with patch('app.launcher.find_edge', return_value='C:/Edge/msedge.exe'), patch('app.launcher.subprocess.Popen') as popen:
        open_edge('http://127.0.0.1:8765')
    assert popen.call_args.args[0] == ['C:/Edge/msedge.exe','--new-window','http://127.0.0.1:8765']
