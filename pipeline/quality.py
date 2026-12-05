"""Контрольная выборка и критерии выпуска. Не требует ML-библиотек."""
import json
import math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'eval/cases.jsonl'
LABELS = ('feat', 'fix', 'refactor', 'docs', 'test')


def cases():
    data = [json.loads(line) for line in DATA.read_text('utf8').splitlines()]
    counts = Counter(c['expected_type'] for c in data)
    if counts != {**dict.fromkeys(LABELS, 3), None: 5} or len({c['id'] for c in data}) != 20:
        raise ValueError('Некорректная выборка v1')
    return data


def score(rows):
    predictions = {r['id']: r for r in rows}
    expected = cases()
    if len(rows) != len(predictions) or predictions.keys() != {c['id'] for c in expected}:
        raise ValueError('Состав выборки не совпадает')
    matrix = {label: dict.fromkeys((*LABELS, 'error'), 0) for label in LABELS}
    delays, refusals, valid = [], 0, 0
    for c in expected:
        r = predictions[c['id']]
        target = c['expected_type']
        if target is None:
            refusals += r['status'] == c['expected_status']
            continue
        t = r['seconds']
        if not math.isfinite(t) or t < 0:
            raise ValueError('Недопустимая задержка')
        delays.append(t)
        label, title = r.get('type'), r.get('title') or ''
        prefix = f'{label}: '
        ok = (r['status'] == 200 and label in LABELS and title.startswith(prefix)
              and title[len(prefix):].strip() and len(title) <= 72 and len(title.splitlines()) == 1)
        valid += int(bool(ok))
        matrix[target][label if ok else 'error'] += 1
    f1 = []
    for label in LABELS:
        actual = sum(matrix[label].values())
        predicted = sum(row[label] for row in matrix.values())
        f1.append(2 * matrix[label][label] / (actual + predicted))
    return dict(macro_f1=sum(f1) / len(f1), p95=sorted(delays)[math.ceil(.95 * len(delays)) - 1],
                valid=valid, refusals=refusals, matrix=matrix)


def accept(metrics, baseline=None):
    return (metrics['macro_f1'] >= max(.75, (baseline or {}).get('macro_f1', 0))
            and metrics['p95'] <= 10 and metrics['valid'] == 15 and metrics['refusals'] == 5)
