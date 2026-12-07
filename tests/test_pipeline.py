import json
import pytest
from pipeline import cli
from pipeline.quality import cases


def test_no_gate_no_release(tmp_path):
    with pytest.raises((FileNotFoundError, ValueError)):
        cli.publish(tmp_path)
    assert not (tmp_path / 'release.json').exists()


def test_rejected_repeat(tmp_path):
    old = tmp_path / 'previous.json'
    old.write_text('stable')
    for _ in range(2):
        with pytest.raises(ValueError):
            cli.validate(tmp_path, blocked=True)
        assert not (tmp_path / 'release.json').exists()
        assert old.read_text() == 'stable'


def test_selection():
    metrics = dict(macro_f1=.9, p95=1, valid=15, refusals=5)
    assert cli.choose([metrics, dict(metrics, macro_f1=.88)]) == 0
    assert cli.choose([metrics, dict(metrics, macro_f1=.91)]) == 1
    assert cli.choose([dict(metrics, valid=12)]) is None
