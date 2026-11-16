import pytest

from p03_mcp_server.__main__ import main


def test_entrypoint_runs(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert "p03-mcp-server" in capsys.readouterr().out
