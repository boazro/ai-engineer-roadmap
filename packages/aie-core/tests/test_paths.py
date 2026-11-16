from pathlib import Path

import pytest

from aie_core import paths


def test_documents_dir_is_inside_repo_data() -> None:
    docs = paths.documents_dir()
    assert docs == paths.repo_root() / "data" / "documents"
    assert docs.is_dir()


def test_document_path_returns_existing_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "documents").mkdir()
    (tmp_path / "documents" / "report.pdf").write_bytes(b"%PDF-1.7")
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path))

    assert paths.document_path("report.pdf") == tmp_path / "documents" / "report.pdf"


def test_document_path_missing_lists_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "documents").mkdir()
    (tmp_path / "documents" / "other.pdf").write_bytes(b"%PDF-1.7")
    monkeypatch.setenv(paths.DATA_DIR_ENV, str(tmp_path))

    with pytest.raises(FileNotFoundError, match=r"Available: other\.pdf"):
        paths.document_path("missing.pdf")
