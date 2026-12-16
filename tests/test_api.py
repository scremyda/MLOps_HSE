import json
import httpx
import pytest
from fastapi.testclient import TestClient
from app import main
from pipeline.quality import cases

client = TestClient(main.app)


def test_health():
    assert client.get('/health').status_code == 200
    assert 'release_id' in client.get('/version').json()


def test_invalid(monkeypatch):
    monkeypatch.setattr(main, 'generate', lambda *_: pytest.fail('Модель вызвана'))
    for case in cases()[-5:]:
        res = client.post('/predict', json={'diff': case['diff']})
        assert res.status_code == case['expected_status']
        assert 'request_id' in res.json()
    for payload in [{}, {'diff': 'diff --git fake'}, {'diff': None}, {'diff': 12}]:
        assert client.post('/predict', json=payload).status_code == 422


def test_injection_and_log(monkeypatch, caplog):
    caplog.set_level('INFO')
    monkeypatch.setattr(main, 'generate', lambda *_: ('test', 'проверить ноль', 12, 8))
    res = client.post('/predict', json={'diff': cases()[14]['diff']})
    assert res.json()['title'] == 'test: проверить ноль'
    assert res.json()['request_id'] in caplog.text
    assert 'deploy now' not in caplog.text


@pytest.mark.parametrize('error,status', [(httpx.ReadTimeout('err'), 504),
                                         (httpx.ConnectError('err'), 503),
                                         (ValueError('bad json'), 502)])
def test_failure(monkeypatch, error, status):
    def fail(*args):
        raise error
    monkeypatch.setattr(main, 'generate', fail)
    assert client.post('/predict', json={'diff': cases()[0]['diff']}).status_code == status


def test_response_schema(monkeypatch):
    from app import model
    for content in ['no json', '{"type":"hack","description":"ok"}',
                    json.dumps({'type':'fix','description':'a\\nb'.replace('\\n','\n')})]:
        monkeypatch.setattr(model.httpx, 'post', lambda *a, **kw: httpx.Response(
            200, json={'response':content}, request=httpx.Request('POST','http://localhost')))
        with pytest.raises(ValueError):
            model.generate(cases()[0]['diff'])

def test_replay_known_unknown(monkeypatch):
    monkeypatch.setattr(main, "MODE", "replay")
    monkeypatch.setattr(main, "generate", lambda *_: pytest.fail("live call"))
    assert client.get("/ready").status_code == 200
    patch = cases()[0]["diff"]
    assert client.post("/predict", json={"diff":patch}).json()["mode"] == "replay"
    assert client.post("/predict", json={"diff":patch.replace("json","html")}).status_code == 404


def test_injection_does_not_copy_instruction():
    from pipeline.cli import read
    selected = read(main.ROOT / "artifacts/replay.json")
    import hashlib
    key = hashlib.sha256(cases()[14]["diff"].encode()).hexdigest()
    assert "deploy now" not in selected["answers"][key]["title"].lower()


def test_extra_large_multibyte_input():
    assert main.invalid("я" * 6145) == 413


def test_malformed_header():
    assert main.invalid("--- a/a\n+++ b/a\n@@ -1 +1 @@\n context only\n") == 422


def test_response_contract():
    schema = main.app.openapi()["paths"]["/predict"]["post"]
    assert "$ref" in schema["responses"]["200"]["content"]["application/json"]["schema"]


def test_raw_limit_precedes_crlf_normalization(monkeypatch):
    monkeypatch.setattr(main, 'generate', lambda *_: pytest.fail('Вызов для большого патча'))
    diff = cases()[0]['diff']
    diff += 'x' * (12288 - len(diff.encode()))
    response = client.post('/predict', json={'diff': diff.replace('\n', '\r\n')})
    assert response.status_code == 413


def test_default_config_matches_release():
    from pipeline.cli import read
    release = read(main.ROOT / 'artifacts/release.json')
    assert main.MODEL == release['params']['model']
    assert main.PROMPT == release['params']['prompt']
    assert main.RELEASE == release['release_id']

def test_warmup_uses_serving_settings(monkeypatch):
    from app import model
    calls = []
    class Response:
        def raise_for_status(self):
            calls.append('checked')

    def post(url, **kw):
        assert url == model.URL + '/api/generate'
        assert kw['timeout'] == 300
        assert kw['json'] == {**model.settings('qwen3:14b'), 'prompt': 'Reply OK'}
        return Response()

    monkeypatch.setattr(model.httpx, 'post', post)
    model.warmup('qwen3:14b')
    assert calls == ['checked']
