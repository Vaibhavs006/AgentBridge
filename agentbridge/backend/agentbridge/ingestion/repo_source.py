"""Resolve an analysis source (Git URL or local folder) to a readable directory.

Git URLs are shallow-cloned into a private workspace under data/; the user's
original repository is never touched. Local folders are only ever read.
"""

import logging
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_GIT_URL = re.compile(r"^(https://|ssh://|git@)[\w.@:/~+-]+?(\.git)?/?$")


class SourceError(Exception):
    """The analysis source could not be resolved."""


@dataclass
class ResolvedSource:
    root: Path
    kind: str                 # "git" | "local"
    original: str
    commit: str | None = None
    cleanup_dir: Path | None = None   # clone dir to delete once analysis is done

    def cleanup(self) -> None:
        if self.cleanup_dir and self.cleanup_dir.exists():
            shutil.rmtree(self.cleanup_dir, ignore_errors=True)


def is_git_url(source: str) -> bool:
    return bool(_GIT_URL.match(source.strip()))


def _git_head(path: Path) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=15, check=True,
        )
        return out.stdout.strip() or None
    except Exception:
        return None


def resolve_source(source: str, workspace_dir: Path, clone_timeout: int = 300) -> ResolvedSource:
    source = source.strip()
    if not source:
        raise SourceError("Empty source")

    if is_git_url(source):
        workspace_dir.mkdir(parents=True, exist_ok=True)
        if workspace_dir.exists():
            shutil.rmtree(workspace_dir)
        cmd = ["git", "clone", "--depth", "1", "--quiet", "--", source, str(workspace_dir)]
        logger.info("Cloning %s into %s", source, workspace_dir)
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=clone_timeout)
        except subprocess.TimeoutExpired as exc:
            shutil.rmtree(workspace_dir, ignore_errors=True)
            raise SourceError(f"git clone timed out after {clone_timeout}s: {source}") from exc
        if proc.returncode != 0:
            shutil.rmtree(workspace_dir, ignore_errors=True)
            logger.error("git clone failed for %s: %s", source, proc.stderr.strip())
            raise SourceError(f"git clone failed: {proc.stderr.strip()[:500]}")
        return ResolvedSource(
            root=workspace_dir, kind="git", original=source,
            commit=_git_head(workspace_dir), cleanup_dir=workspace_dir,
        )

    path = Path(source).expanduser()
    if not path.is_absolute():
        raise SourceError("Local paths must be absolute")
    path = path.resolve()
    if not path.is_dir():
        raise SourceError(f"Not a directory: {path}")
    return ResolvedSource(root=path, kind="local", original=source, commit=_git_head(path))
