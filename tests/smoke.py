"""Проверка запущенного API без сторонних зависимостей."""
import json
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen

base = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8000'
case = json.loads((Path(__file__).parents[1] / 'eval/cases.jsonl').read_text('utf8').splitlines()[0])


def call(path, payload=None):
    body = json.dumps(payload).encode() if payload else None
    req = Request(base + path, data=body, headers={'Content-Type': 'application/json'})
    with urlopen(req, timeout=45) as response:
        return json.load(response)


for attempt in range(15):
    try:
        assert call('/health')['ok']
        break
    except OSError:
        if attempt == 14:
            raise
        time.sleep(1)
assert call('/ready')['ready']
version = call('/version')
result = call('/predict', {'diff': case['diff']})
assert result['request_id'] and result['release_id'] == version['release_id']
assert result['title'].startswith(result['type'] + ': ')
print(json.dumps(result, ensure_ascii=False))
