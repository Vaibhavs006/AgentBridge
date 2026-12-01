"""FastAPI app: POST /analyze, GET /reports/{id}, POST /playbook/{report_id}, GET /health.

Run:  uvicorn agentbridge.api.main:app --reload --port 8000
"""

import logging
import os
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field, model_validator

from agentbridge.config import Settings, get_settings
from agentbridge.ingestion.repo_source import is_git_url
from agentbridge.pipeline import build_playbook, run_analysis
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


def _validate_source(source: str) -> None:
    if is_git_url(source):
        return
    p = Path(source).expanduser()
    if not p.is_absolute():
        raise HTTPException(400, "Source must be a Git URL (https://..., git@...) or an absolute folder path")
    if not p.is_dir():
        raise HTTPException(400, f"Folder not found: {source}")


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
        storage.save("reports", report_id, {"id": report_id, "source": req.source, "status": "running"})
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

    return app


app = create_app()
