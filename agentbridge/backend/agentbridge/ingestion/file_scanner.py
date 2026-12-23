"""Layer 1 - Ingestion: find source files under a root, honouring .gitignore.

The scanner is strictly read-only: it never writes to the scanned tree.
"""

import logging
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pathspec

logger = logging.getLogger(__name__)

# Directories that are never interesting, whether or not a .gitignore says so.
DEFAULT_EXCLUDED_DIRS: frozenset[str] = frozenset(
    {
        ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
        ".tox", ".nox", ".mypy_cache", ".pytest_cache", ".ruff_cache",
        "site-packages", ".eggs", ".idea", ".vscode",
    }
)

SOURCE_EXTENSIONS: dict[str, str] = {
    ".py": "python",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".ts": "typescript", ".tsx": "typescript",
    ".java": "java", ".kt": "kotlin", ".scala": "scala", ".go": "go", ".rb": "ruby",
    ".php": "php", ".cs": "csharp", ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hh": "cpp",
    ".rs": "rust", ".swift": "swift",
}


@dataclass(frozen=True)
class SourceFile:
    path: Path          # absolute path on disk
    rel_path: str       # POSIX path relative to the scan root
    language: str
    size_bytes: int


@dataclass
class ScanResult:
    root: Path
    files: list[SourceFile] = field(default_factory=list)
    ignored_count: int = 0          # files skipped because of .gitignore / default excludes
    oversized: list[str] = field(default_factory=list)

    @property
    def python_files(self) -> list[SourceFile]:
        return [f for f in self.files if f.language == "python"]

    @property
    def language_counts(self) -> dict[str, int]:
        return dict(Counter(f.language for f in self.files))


class FileScanner:
    """Recursively find source files, respecting nested .gitignore files."""

    def __init__(
        self,
        root: str | Path,
        max_file_bytes: int = 2_000_000,
        extra_excluded_dirs: frozenset[str] | set[str] = frozenset(),
    ) -> None:
        self.root = Path(root).resolve()
        if not self.root.is_dir():
            raise NotADirectoryError(f"Scan root is not a directory: {self.root}")
        self.max_file_bytes = max_file_bytes
        self.excluded_dirs = DEFAULT_EXCLUDED_DIRS | frozenset(extra_excluded_dirs)

    @staticmethod
    def _load_gitignore(directory: Path) -> pathspec.GitIgnoreSpec | None:
        gi = directory / ".gitignore"
        if not gi.is_file():
            return None
        try:
            lines = gi.read_text(encoding="utf-8", errors="replace").splitlines()
            return pathspec.GitIgnoreSpec.from_lines(lines)
        except Exception:  # malformed pattern files should not abort a scan
            logger.exception("Could not parse %s; ignoring it", gi)
            return None

    @staticmethod
    def _is_ignored(path: Path, is_dir: bool, specs: list[tuple[Path, pathspec.GitIgnoreSpec]]) -> bool:
        """Apply .gitignore specs from the root down; the deepest matching rule wins."""
        ignored = False
        for base, spec in specs:
            rel = path.relative_to(base).as_posix()
            if is_dir:
                rel += "/"
            result = spec.check_file(rel)
            if result.include is not None:
                ignored = result.include
        return ignored

    def scan(self) -> ScanResult:
        result = ScanResult(root=self.root)
        # Map each directory to the list of specs that apply to it.
        specs_for: dict[Path, list[tuple[Path, pathspec.GitIgnoreSpec]]] = {}

        for dirpath_str, dirnames, filenames in os.walk(self.root, topdown=True, followlinks=False):
            dirpath = Path(dirpath_str)
            inherited = specs_for.get(dirpath.parent, []) if dirpath != self.root else []
            own = self._load_gitignore(dirpath)
            specs = inherited + [(dirpath, own)] if own else list(inherited)
            specs_for[dirpath] = specs

            kept_dirs = []
            for d in sorted(dirnames):
                full = dirpath / d
                if d in self.excluded_dirs or full.is_symlink() or self._is_ignored(full, True, specs):
                    result.ignored_count += 1
                    continue
                kept_dirs.append(d)
            dirnames[:] = kept_dirs  # prune in place so os.walk skips ignored trees

            for name in sorted(filenames):
                full = dirpath / name
                language = SOURCE_EXTENSIONS.get(full.suffix.lower())
                if language is None or full.is_symlink():
                    continue
                if self._is_ignored(full, False, specs):
                    result.ignored_count += 1
                    continue
                try:
                    size = full.stat().st_size
                except OSError:
                    logger.warning("Could not stat %s; skipping", full)
                    continue
                rel = full.relative_to(self.root).as_posix()
                if size > self.max_file_bytes:
                    result.oversized.append(rel)
                    continue
                result.files.append(SourceFile(path=full, rel_path=rel, language=language, size_bytes=size))

        logger.info(
            "Scanned %s: %d source files (%d python), %d ignored",
            self.root, len(result.files), len(result.python_files), result.ignored_count,
        )
        return result


def fingerprint_tree(root: Path, files: list[SourceFile]) -> dict[str, tuple[int, int]]:
    """(size, mtime_ns) per file - used to prove the analysis never modified the source."""
    out: dict[str, tuple[int, int]] = {}
    for f in files:
        try:
            st = f.path.stat()
            out[f.rel_path] = (st.st_size, st.st_mtime_ns)
        except OSError:
            out[f.rel_path] = (-1, -1)
    return out
