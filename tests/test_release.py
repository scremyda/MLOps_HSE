import pytest
from pipeline.release import replay_data, verify
from pipeline.quality import cases


def test_replay_only_known_inputs():
    record = dict(params={'model':'demo', 'prompt':'v1'}, rows=[
        {'id':'c1', 'type':'feat', 'status':200, 'title':'feat: добавить JSON'},
        {'id':'n1', 'status':422}])
    replay = replay_data(record)
    assert len(replay['answers']) == 1
    assert all(len(key) == 64 for key in replay['answers'])


def test_wrong_manifest():
    with pytest.raises(ValueError):
        verify([{}], {'decision': {'index':None}})

def test_saved_reports():
    from pipeline.cli import reports_in, read
    from pipeline.quality import ROOT
    path = ROOT / "artifacts"
    reports = reports_in(path)
    release = read(path / "release.json")
    assert verify(reports, release)["run_id"] == release["run_id"]
    reports[0]["rows"][0]["seconds"] = 88
    with pytest.raises(ValueError):
        verify(reports, release)


def test_archived_release():
    from pipeline.cli import ORIGINAL, read, reports_in
    from pipeline.quality import ROOT
    path = ROOT / "artifacts/previous"
    old = verify(reports_in(path, ORIGINAL), read(path / "release.json"), ORIGINAL)
    assert old["params"]["model"] == "qwen2.5-coder:14b"
    assert replay_data(old) == read(path / "replay.json")


def test_no_mixed_experiments():
    from pipeline.cli import ORIGINAL, checked, reports_in
    from pipeline.quality import ROOT
    reports = reports_in(ROOT / "artifacts/previous", ORIGINAL)
    reports[1]['params']['num_ctx'] = 16384
    with pytest.raises(ValueError, match='Incompatible'):
        checked(reports, ORIGINAL)
