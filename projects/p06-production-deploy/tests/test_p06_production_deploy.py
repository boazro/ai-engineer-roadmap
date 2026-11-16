import pytest

from p06_production_deploy.__main__ import main


def test_entrypoint_runs(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert "p06-production-deploy" in capsys.readouterr().out
