import io
import pytest
from cli.commitsense import run


def test_pipe():
    sent = []
    def submit(data):
        sent.append(data)
        return {'title': 'fix: проверить длину'}
    assert run(io.StringIO('patch'), submit) == 'fix: проверить длину'
    assert sent == [{'diff': 'patch'}]
    with pytest.raises(ValueError):
        run(io.StringIO(''), submit)
    assert len(sent) == 1
