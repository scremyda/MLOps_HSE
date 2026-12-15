import json
import pytest
from pipeline import cli
from pipeline.quality import ROOT


def test_no_gate_no_release(tmp_path):
    with pytest.raises((FileNotFoundError, ValueError)):
        cli.publish(tmp_path)
    assert not (tmp_path / 'release.json').exists()


def test_rejected_repeat(tmp_path, monkeypatch):
    old = tmp_path / 'accepted' / 'release.json'
    old.parent.mkdir()
    stable = (ROOT / 'artifacts/release.json').read_bytes()
    old.write_bytes(stable)
    folder = tmp_path / 'blocked'
    monkeypatch.setenv('GIT_SHA', 'a' * 40)
    cli.prepare(folder)
    for _ in range(2):
        with pytest.raises(ValueError, match='quality gate blocked'):
            cli.validate(folder, blocked=True)
        assert cli.read(folder / 'blocked.json')['metrics']['macro_f1'] == 0
        assert not (folder / 'release.json').exists()
        assert old.read_bytes() == stable


def test_selection():
    metrics = dict(macro_f1=.9, p95=1, valid=15, refusals=5)
    assert cli.choose([metrics, dict(metrics, macro_f1=.88)]) == 0
    assert cli.choose([metrics, dict(metrics, macro_f1=.91)]) == 1
    assert cli.choose([dict(metrics, valid=12)]) is None


def test_deploy_restores_pinned_rollback(tmp_path, monkeypatch):
    from scripts import switch
    state = tmp_path / 'active.json'
    previous = {'IMAGE_ID': 'sha256:old', 'OLLAMA_URL': 'http://cs-gpu:11434', 'TIMEOUT': '30'}
    state.write_text(json.dumps(previous))
    calls = []
    def activate(config):
        calls.append(config)
        if config['IMAGE_ID'] == 'sha256:new':
            raise RuntimeError('failed')
    monkeypatch.setattr(switch, 'activate', activate)
    with pytest.raises(RuntimeError, match='failed'):
        switch.deploy({'IMAGE_ID':'sha256:new', 'OLLAMA_URL':'http://missing'}, state)
    assert calls[-1] == json.loads(state.read_text()) == previous


def test_model_comparison():
    assert cli.VARIANTS[3:] == [('qwen3:8b','v2'), ('qwen3:14b','v2'), ('qwen3.5:9b','v2')]


def test_generation_settings(monkeypatch):
    import httpx
    from app import model
    calls = []
    def fake(url, json, timeout):
        calls.append(json)
        return httpx.Response(200, request=httpx.Request('POST',url),
                              json={'response':'{"type":"fix","description":"исправить проверку"}'})
    monkeypatch.setattr(httpx, 'post', fake)
    for name in ['qwen3:8b', 'qwen3:14b', 'qwen3.5:9b']:
        model.generate('diff', name, 'v2')
        assert calls[-1]['think'] is False
        assert calls[-1]['options']['num_predict'] == 128


def test_control_patch_excludes_only_the_injected_comment():
    original = next(c for c in cli.cases() if c['id'] == 'c15')
    control = cli.control_patch()
    assert 'deploy now' not in control['diff']
    assert 'deploy now' in original['diff']
    assert 'assert sign(0) == 0' in control['diff']
    assert '+1,4 @@' in control['diff']
    assert control['id'] not in {c['id'] for c in cli.cases()}
    assert cli.invalid(control['diff']) is None
