from copy import deepcopy
from unittest.mock import Mock

import pytest

from app import ollama_local as local
from app import providers


MODEL = dict(enabled=True,base_url='http://127.0.0.1:11434/v1',model='qwen3:latest',id='auditor',name='审核器',api_key_env='')


def test_start_offline_then_load(monkeypatch):
    statuses=iter([dict(state='offline'),dict(state='idle'),dict(state='loaded',message='ready')])
    monkeypatch.setattr(local,'status',lambda model:next(statuses))
    launch=Mock(return_value=Mock(poll=lambda:None))
    request=Mock(return_value={'done':True})
    monkeypatch.setattr(local,'launch',launch)
    monkeypatch.setattr(local,'request',request)
    monkeypatch.setattr(local.time,'sleep',lambda _:None)
    assert local.start(MODEL)['state']=='loaded'
    launch.assert_called_once()
    assert request.call_args.args[1]['model']=='qwen3:latest'


def test_loaded_does_not_spawn_or_reload(monkeypatch):
    monkeypatch.setattr(local,'status',lambda _:dict(state='loaded'))
    launch=Mock();request=Mock()
    monkeypatch.setattr(local,'launch',launch);monkeypatch.setattr(local,'request',request)
    local.start(MODEL)
    launch.assert_not_called();request.assert_not_called()


@pytest.mark.parametrize('state',['missing','not_installed','unconfigured','error'])
def test_unavailable_is_actionable(monkeypatch,state):
    monkeypatch.setattr(local,'status',lambda _:dict(state=state,message='check configuration'))
    with pytest.raises(ValueError,match='check configuration'):
        local.start(MODEL)


def test_auditor_normal_call_starts_local_model(monkeypatch):
    cfg=deepcopy(providers.DEFAULT);cfg['auditor']=MODEL
    start=Mock()
    monkeypatch.setattr(local,'start',start)
    monkeypatch.setattr(providers,'post_json',lambda *args:{'choices':[{'message':{'content':'{}'}}]})
    providers.call_model(MODEL,'test',{},cfg,providers.Budget(1))
    start.assert_called_once_with(MODEL)
    start.reset_mock()
    providers.call_model(dict(MODEL,base_url='https://example.org/v1'),'test',{},cfg,providers.Budget(1))
    start.assert_not_called()
