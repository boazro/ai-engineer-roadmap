import pytest

from p08_semantic_cache.__main__ import main


def test_entrypoint_runs(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert "p08-semantic-cache" in capsys.readouterr().out
