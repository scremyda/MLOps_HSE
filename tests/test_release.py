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
