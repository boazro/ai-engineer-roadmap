import pytest

from p07_evals_from_logs.__main__ import main


def test_entrypoint_runs(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert "p07-evals-from-logs" in capsys.readouterr().out
