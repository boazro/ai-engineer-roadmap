import pytest

from p04_agent_memory_hitl.__main__ import main


def test_entrypoint_runs(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert "p04-agent-memory-hitl" in capsys.readouterr().out
