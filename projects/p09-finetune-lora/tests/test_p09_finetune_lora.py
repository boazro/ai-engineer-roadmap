import pytest

from p09_finetune_lora.__main__ import main


def test_entrypoint_runs(capsys: pytest.CaptureFixture[str]) -> None:
    main()
    assert "p09-finetune-lora" in capsys.readouterr().out
