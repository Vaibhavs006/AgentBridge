"""FastAPI app: POST /analyze, GET /reports/{id}, POST /playbook/{report_id}, GET /health.

Run:  uvicorn agentbridge.api.main:app --reload --port 8000
"""

import json
import logging
import os
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator

from agentbridge.config import Settings, get_settings
from agentbridge.ingestion.repo_source import is_git_url
from agentbridge.ml.labels import Label, add_labels, load_labels, load_sample
from agentbridge.pipeline import build_playbook, run_analysis
from agentbridge.recommendation.codegen import NotRecommended, generate_scaffold
from agentbridge.recommendation.recommender import Playbook
from agentbridge.storage import NotFound, Storage, new_id

logger = logging.getLogger("agentbridge.api")


class AnalyzeRequest(BaseModel):
    source: str = Field(default="", description="Git URL (https/ssh) or absolute local folder path")
    repo_url: str | None = None
    path: str | None = None
    wait: bool = Field(default=False, description="Run synchronously and return the finished report")

    @model_validator(mode="after")
    def _one_source(self) -> "AnalyzeRequest":
        self.source = (self.source or self.repo_url or self.path or "").strip()
        if not self.source:
            raise ValueError("Provide `source` (or `repo_url` / `path`)")
        return self


class LabelRequest(BaseModel):
    item_id: str
    label: bool
    reviewer: str = Field(min_length=1, max_length=60)
    note: str = Field(default="", max_length=500)


def _validate_source(source: str) -> None:
    if is_git_url(source):
        return
    p = Path(source).expanduser()
    if not p.is_absolute():
        raise HTTPException(400, "That doesn't look like a GitHub link or a full folder path. Try https://github.com/owner/project")
    if not p.is_dir():
        raise HTTPException(400, f"There is no folder at {source}")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    storage = Storage(settings.data_dir)
    app = FastAPI(title="AgentBridge", version="0.1.0")
    origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "llm_configured": bool(settings.gemini_api_key),
            "gemini_model": settings.gemini_model,
            "complexity_threshold": settings.complexity_threshold,
            "data_dir": str(settings.data_dir),
        }

    @app.post("/analyze", status_code=202)
    def analyze(req: AnalyzeRequest, background: BackgroundTasks) -> dict:
        _validate_source(req.source)
        report_id = new_id()
        logger.info("Analysis %s requested for %s", report_id, req.source)
        if req.wait:
            report = run_analysis(report_id, req.source, settings, storage)
            return {"id": report_id, "status": report.status, "error": report.error}
        # Persist a "running" stub before returning so GET /reports/{id} works immediately.
        storage.save("reports", report_id, {"id": report_id, "source": req.source, "status": "running", "stage": "download"})
        background.add_task(run_analysis, report_id, req.source, settings, storage)
        return {"id": report_id, "status": "running"}

    @app.get("/reports")
    def list_reports(limit: int = 50) -> list[dict]:
        return storage.list_reports(limit)

    @app.get("/reports/{report_id}")
    def get_report(report_id: str) -> dict:
        try:
            return storage.load("reports", report_id)
        except NotFound:
            raise HTTPException(404, "Report not found") from None

    @app.post("/playbook/{report_id}")
    def create_playbook(report_id: str) -> dict:
        try:
            playbook = build_playbook(report_id, settings, storage)
        except NotFound:
            raise HTTPException(404, "Report not found") from None
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        return playbook.model_dump(mode="json")

    @app.get("/playbook/{report_id}")
    def get_playbook(report_id: str) -> dict:
        try:
            return storage.load("playbooks", report_id)
        except NotFound:
            raise HTTPException(404, "Playbook not found; POST /playbook/{report_id} to create it") from None

    @app.get("/scaffold/{report_id}")
    def get_scaffold(report_id: str, function_id: str) -> dict:
        """Starter agent code for one recommended function (returned as text, never written to disk)."""
        try:
            playbook = Playbook.model_validate(storage.load("playbooks", report_id))
        except NotFound:
            raise HTTPException(404, "Playbook not found; create it first") from None
        entry = next((e for e in playbook.entries if e.function_id == function_id), None)
        if entry is None:
            raise HTTPException(404, "That function is not in the playbook")
        try:
            return generate_scaffold(entry, settings.gemini_model).model_dump()
        except NotRecommended as exc:
            raise HTTPException(409, str(exc)) from None

    @app.get("/labelling")
    def labelling(reviewer: str) -> dict:
        """Next function for this person. Rule scores and LLM opinions are withheld to avoid bias."""
        sample = load_sample(settings.labels_dir)
        done = {lb.item_id for lb in load_labels(settings.labels_dir)
                if lb.source == "human" and lb.reviewer == reviewer.strip()}
        code_file = settings.data_dir / "labelling" / "code.json"
        code = json.loads(code_file.read_text()) if code_file.is_file() else {}
        item = next((i for i in sample if i.item_id not in done), None)
        return {
            "total": len(sample), "done": sum(i.item_id in done for i in sample),
            "item": None if item is None else {
                **item.model_dump(include={"item_id", "repo", "function_id", "language", "signature", "url"}),
                "code": code.get(item.item_id),
            },
        }

    @app.post("/labelling")
    def save_label(req: LabelRequest) -> dict:
        if req.item_id not in {i.item_id for i in load_sample(settings.labels_dir)}:
            raise HTTPException(404, "That function is not in the sample")
        note = " ".join(req.note.split())
        add_labels(settings.labels_dir, [Label(item_id=req.item_id, label=req.label, source="human",
                                               reviewer=req.reviewer.strip(), note=note)])
        return {"saved": True}

    return app


app = create_app()
