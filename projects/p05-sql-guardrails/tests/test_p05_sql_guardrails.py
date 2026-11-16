import pytest

from p05_sql_guardrails.__main__ import main


def test_entrypoint_runs(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert "p05-sql-guardrails" in capsys.readouterr().out
