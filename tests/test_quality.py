import pytest
from pipeline.quality import cases, score, accept


def perfect():
    return [dict(id=c['id'], type=c['expected_type'], status=c['expected_status'],
                 title=f"{c['expected_type']}: пример", seconds=1) for c in cases()]


def test_thresholds():
    rows = perfect()
    m = score(rows)
    assert m['macro_f1'] == 1 and accept(m)
    rows[0]['type'] = 'test'
    rows[0]['title'] = 'test: ошибка'
    assert not accept(score(rows), m)
    assert not accept(dict(m, p95=11))
    assert not accept(dict(m, refusals=4))


@pytest.mark.parametrize('change', ['duplicate', 'missing', 'unknown'])
def test_case_ids(change):
    rows = perfect()
    if change == 'duplicate':
        rows.append(rows[0])
    elif change == 'missing':
        rows.pop()
    else:
        rows[0]['id'] = 'unknown'
    with pytest.raises(ValueError):
        score(rows)
