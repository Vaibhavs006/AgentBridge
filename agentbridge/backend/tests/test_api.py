import dataclasses
import time

import pytest
from fastapi.testclient import TestClient

from agentbridge.api.main import create_app
from agentbridge.config import get_settings
from agentbridge.ingestion.file_scanner import FileScanner, fingerprint_tree


@pytest.fixture
def client(tmp_path):
    settings = dataclasses.replace(get_settings(), data_dir=tmp_path / "data", gemini_api_key=None)
    return TestClient(create_app(settings))


def test_health(client) -> None:
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["llm_configured"] is False


def test_full_flow_on_fixture(client, sample_root) -> None:
    files = FileScanner(sample_root).scan().files
    before = fingerprint_tree(sample_root, files)

    r = client.post("/analyze", json={"path": str(sample_root)})
    assert r.status_code == 202
    rid = r.json()["id"]
    for _ in range(50):
        report = client.get(f"/reports/{rid}").json()
        if report["status"] != "running":
            break
        time.sleep(0.05)
    assert report["status"] == "completed", report.get("error")
    assert report["stage"] == "score"
    assert report["source_unchanged"] is True
    assert report["stats"]["python_files"] == 5
    assert report["stats"]["candidates"] == 2
    assert report["graph"]["cyclic_components"]
    assert report["functions"][0]["qualname"] == "OrderManager.process_order"

    pb = client.post(f"/playbook/{rid}").json()
    assert pb["mode"] == "heuristics-only" and "GEMINI_API_KEY" in pb["fallback_reason"]
    assert client.get(f"/playbook/{rid}").json()["report_id"] == rid
    assert client.get("/reports").json()[0]["has_playbook"] is True

    assert fingerprint_tree(sample_root, files) == before   # original code untouched


def test_validation_errors(client) -> None:
    assert client.post("/analyze", json={}).status_code == 422
    assert client.post("/analyze", json={"source": "relative/dir"}).status_code == 400
    assert client.post("/analyze", json={"source": "/definitely/not/here"}).status_code == 400
    assert client.get("/reports/abc").status_code == 404
    assert client.get("/reports/../../etc").status_code == 404
    assert client.post("/playbook/0123456789ab").status_code == 404
