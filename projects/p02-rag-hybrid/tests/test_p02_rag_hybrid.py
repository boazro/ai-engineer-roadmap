import pytest

from p02_rag_hybrid.__main__ import main


def test_entrypoint_runs(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert "p02-rag-hybrid" in capsys.readouterr().out
