"""JSON-file storage under data/ (no database)."""

import json
import logging
import os
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_ID_RE = re.compile(r"^[a-f0-9]{12}$")


class NotFound(Exception):
    pass


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def valid_id(value: str) -> bool:
    return bool(_ID_RE.match(value))


class Storage:
    KINDS = ("reports", "slices", "playbooks")

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        for kind in self.KINDS:
            (data_dir / kind).mkdir(parents=True, exist_ok=True)

    def workspace(self, report_id: str) -> Path:
        return self.data_dir / "workspace" / report_id

    def _path(self, kind: str, item_id: str) -> Path:
        if kind not in self.KINDS or not valid_id(item_id):
            raise NotFound(f"{kind}/{item_id}")
        return self.data_dir / kind / f"{item_id}.json"

    def save(self, kind: str, item_id: str, payload: dict[str, Any]) -> Path:
        path = self._path(kind, item_id)
        fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=1, default=str)
            os.replace(tmp, path)   # atomic: readers never see half-written JSON
        except Exception:
            Path(tmp).unlink(missing_ok=True)
            logger.exception("Failed to write %s", path)
            raise
        return path

    def load(self, kind: str, item_id: str) -> dict[str, Any]:
        path = self._path(kind, item_id)
        if not path.is_file():
            raise NotFound(f"{kind}/{item_id}")
        return json.loads(path.read_text(encoding="utf-8"))

    def exists(self, kind: str, item_id: str) -> bool:
        try:
            return self._path(kind, item_id).is_file()
        except NotFound:
            return False

    def _review_counts(self, report_id: str) -> dict[str, Any]:
        try:
            entries = self.load("playbooks", report_id).get("entries", [])
        except (NotFound, ValueError):
            entries = []
        reviewed = [e for e in entries if e.get("framework_source") == "llm"]
        return {"ai_reviewed": bool(reviewed), "suitable": sum(bool(e.get("recommended")) for e in reviewed),
                "confirmed": not any(e.get("by_backup") for e in reviewed)}

    def list_reports(self, limit: int = 50) -> list[dict[str, Any]]:
        files = sorted((self.data_dir / "reports").glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        out = []
        for f in files[:limit]:
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                logger.warning("Skipping unreadable report file %s", f)
                continue
            out.append({k: data.get(k) for k in ("id", "source", "status", "created_at", "stats")}
                       | {"has_playbook": self.exists("playbooks", data.get("id", "")), **self._review_counts(data.get("id", ""))})
        return out
