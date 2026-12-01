from pathlib import Path

import pytest

from agentbridge.ingestion.file_scanner import FileScanner, fingerprint_tree
from agentbridge.ingestion.repo_source import SourceError, is_git_url, resolve_source


def _write(root: Path, rel: str, text: str = "x = 1\n") -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    _write(tmp_path, ".gitignore", "*.log\nbuild/\ngenerated_*.py\n")
    _write(tmp_path, "app/main.py")
    _write(tmp_path, "app/generated_models.py")
    _write(tmp_path, "app/web/ui.ts", "export const a = 1;\n")
    _write(tmp_path, "build/out.py")
    _write(tmp_path, "node_modules/lib/index.js")
    _write(tmp_path, "notes.log")
    _write(tmp_path, "README.md", "# readme\n")
    # nested .gitignore with a negation that re-includes one file
    _write(tmp_path, "pkg/.gitignore", "*.py\n!keep.py\n")
    _write(tmp_path, "pkg/drop.py")
    _write(tmp_path, "pkg/keep.py")
    return tmp_path


def test_scanner_respects_gitignore_and_defaults(tree: Path) -> None:
    result = FileScanner(tree).scan()
    rels = {f.rel_path for f in result.files}
    assert rels == {"app/main.py", "app/web/ui.ts", "pkg/keep.py"}
    assert {f.rel_path for f in result.python_files} == {"app/main.py", "pkg/keep.py"}
    assert result.language_counts == {"python": 2, "typescript": 1}
    assert result.ignored_count >= 3


def test_scanner_skips_oversized_files(tmp_path: Path) -> None:
    _write(tmp_path, "big.py", "x = 1\n" * 1000)
    result = FileScanner(tmp_path, max_file_bytes=100).scan()
    assert result.files == []
    assert result.oversized == ["big.py"]


def test_scanner_rejects_non_directory(tmp_path: Path) -> None:
    with pytest.raises(NotADirectoryError):
        FileScanner(tmp_path / "missing")


def test_scan_is_read_only(tree: Path) -> None:
    files = FileScanner(tree).scan().files
    before = fingerprint_tree(tree, files)
    FileScanner(tree).scan()
    assert fingerprint_tree(tree, files) == before


def test_is_git_url() -> None:
    assert is_git_url("https://github.com/pallets/flask")
    assert is_git_url("https://github.com/pallets/flask.git")
    assert is_git_url("git@github.com:pallets/flask.git")
    assert not is_git_url("/home/me/project")
    assert not is_git_url("--upload-pack=evil")


def test_resolve_local_requires_absolute(tmp_path: Path) -> None:
    with pytest.raises(SourceError):
        resolve_source("relative/path", tmp_path / "ws")
    resolved = resolve_source(str(tmp_path), tmp_path / "ws")
    assert resolved.kind == "local" and resolved.root == tmp_path.resolve()
