import pytest

from p01_observability_baseline.__main__ import main


def test_entrypoint_runs(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert "p01-observability-baseline" in capsys.readouterr().out
