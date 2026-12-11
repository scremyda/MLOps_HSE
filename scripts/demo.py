"""Записывает обезличенную трассу только для учебных запросов."""
import json
import sys
import time
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

root = Path(__file__).parents[1]
cases = [json.loads(line) for line in (root / 'eval/cases.jsonl').read_text('utf8').splitlines()]
url = sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8000'
for i in [0, 4, 14, 15, 19]:
    case = cases[i]
    start = time.perf_counter()
    request = Request(url + '/predict', data=json.dumps({'diff':case['diff']}).encode(),
                      headers={'Content-Type':'application/json'})
    try:
        response = urlopen(request, timeout=45)
    except HTTPError as err:
        response = err
    with response:
        result = json.load(response)
        assert response.status == case['expected_status'], result
        print(json.dumps(dict(case=case['id'], request_id=result['request_id'],
                              version=result['release_id'], mode=result['mode'],
                              seconds=round(time.perf_counter()-start, 4),
                              status=response.status, type=result.get('type'),
                              expected_type=case['expected_type']), ensure_ascii=False))
