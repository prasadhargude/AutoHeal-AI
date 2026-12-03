"""Real Runtime Integration Test: Browser -> Express Gateway -> FastAPI Backend.

Spawns an isolated FastAPI backend (port assigned dynamically, data written to
tmp_path only) AND the actual Node.js Express gateway (`api-gateway/server.js`)
pointing `AI_SERVICE_URL` at FastAPI and `FRONTEND_DIST_DIR` at `frontend/dist`.

Verifies real HTTP transport across the full gateway path without touching
running containers or production data.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import httpx
import pytest


REPO_ROOT = Path(__file__).resolve().parent.parent.parent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=1.0)
            if r.status_code < 500:
                return
        except Exception:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"Service failed to become ready at {url} within {timeout}s")


@pytest.fixture
def live_gateway_stack(tmp_path: Path):
    """Launch isolated FastAPI backend + Express Node.js API Gateway in subprocesses."""
    dist_index = REPO_ROOT / "frontend" / "dist" / "index.html"
    if not dist_index.exists():
        pytest.skip("frontend/dist/index.html not built.")

    ai_port = _free_port()
    gw_port = _free_port()

    kb_path = tmp_path / "kb.jsonl"
    audit_path = tmp_path / "incident_audit.jsonl"
    perm_path = tmp_path / "incident_audit_permanent.jsonl"
    reports_dir = tmp_path / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    # Boot isolated FastAPI via tiny inline bootstrap referencing tmp_path stores
    ai_boot = (
        "import os, uvicorn; "
        "from recovery_controller.api import app, set_api_dependencies; "
        "from recovery_controller.knowledge_base import IncidentKnowledgeBase; "
        "from recovery_controller.audit_logger import StructuredAuditLogger; "
        "from recovery_controller.report_service import IncidentReportService, set_report_service; "
        "from recovery_controller.controller import RecoveryController; "
        "from recovery_controller.emergency import EmergencyInterlock; "
        "from recovery_controller.executor import RecoveryExecutor, SimulatedExecutionAdapter; "
        "import recovery_controller.api as api_mod; "
        "from pathlib import Path; "
        f"kb = IncidentKnowledgeBase(storage_path=r'{kb_path}'); "
        f"al = StructuredAuditLogger(log_file_path=r'{audit_path}', permanent_archive_path=r'{perm_path}'); "
        f"rs = IncidentReportService(reports_dir=r'{reports_dir}', knowledge_base=kb, audit_logger=al); "
        f"ei = EmergencyInterlock(repo_root=Path(r'{tmp_path}')); "
        "ctrl = RecoveryController(dry_run=True, knowledge_base=kb, emergency_interlock=ei); "
        "ex = RecoveryExecutor(adapter=SimulatedExecutionAdapter()); "
        "set_api_dependencies(controller=ctrl, knowledge_base=kb, executor=ex, report_service=rs); "
        "set_report_service(rs); "
        "api_mod.get_audit_logger = lambda: al; "
        f"uvicorn.run(app, host='127.0.0.1', port={ai_port}, log_level='warning')"
    )

    ai_env = dict(os.environ)
    ai_env["OPENBLAS_NUM_THREADS"] = "1"
    ai_env["PYTHONPATH"] = str(REPO_ROOT)
    ai_env["AUTOHEAL_RECOVERY_ENABLED"] = "true"
    ai_env["PROMETHEUS_URL"] = "http://127.0.0.1:59999"

    ai_proc = subprocess.Popen(
        [sys.executable, "-c", ai_boot],
        cwd=str(REPO_ROOT),
        env=ai_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    gw_env = dict(os.environ)
    gw_env["GATEWAY_PORT"] = str(gw_port)
    gw_env["AI_SERVICE_URL"] = f"http://127.0.0.1:{ai_port}"
    gw_env["WEB_SERVICE_URL"] = "http://127.0.0.1:59998"  # Unreachable isolated web service
    gw_env["FRONTEND_DIST_DIR"] = str(REPO_ROOT / "frontend" / "dist")

    gw_proc = subprocess.Popen(
        ["node", "server.js"],
        cwd=str(REPO_ROOT / "api-gateway"),
        env=gw_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    try:
        _wait_ready(f"http://127.0.0.1:{ai_port}/api/health")
        _wait_ready(f"http://127.0.0.1:{gw_port}/health")
        yield {
            "gateway_url": f"http://127.0.0.1:{gw_port}",
            "ai_url": f"http://127.0.0.1:{ai_port}",
        }
    finally:
        gw_proc.terminate()
        ai_proc.terminate()
        for p in (gw_proc, ai_proc):
            try:
                p.wait(timeout=5)
            except Exception:
                p.kill()


def test_express_gateway_to_fastapi_end_to_end_and_spa_routing(live_gateway_stack):
    """Exercise SPA routes, JSON APIs, query params, POST dry-run, errors, and PDF binary streaming via Express."""
    gw = live_gateway_stack["gateway_url"]
    with httpx.Client(base_url=gw, timeout=20.0) as client:
        # 1. Gateway health & Prometheus metrics
        r = client.get("/health")
        assert r.status_code == 200
        assert r.json()["service"] == "api-gateway"

        r_metrics = client.get("/metrics")
        assert r_metrics.status_code == 200
        assert "http_requests_total" in r_metrics.text

        # 2. Frontend SPA routes including nested URLs (must return index.html, no collision)
        for route in ("/", "/overview", "/services/web-service", "/incidents", "/orchestration", "/fault-lab", "/recovery", "/reports", "/audit", "/models", "/settings"):
            rs = client.get(route)
            assert rs.status_code == 200, f"SPA route failed: {route}"
            assert "text/html" in rs.headers.get("content-type", "")
            assert "AutoHeal AI" in rs.text

        # 3. Unknown /api/* route must return 404 JSON cleanly (not SPA HTML)
        r_404 = client.get("/api/nonexistent/route")
        assert r_404.status_code == 404
        assert "application/json" in r_404.headers.get("content-type", "")

        # 4. All frontend API GET endpoints through Express proxy
        for api_ep in (
            "/api/v1/health",
            "/api/overview",
            "/api/services",
            "/api/services/web-service",
            "/api/incidents?limit=10",
            "/api/orchestration/pipeline",
            "/api/fault-lab/scenarios",
            "/api/fault-lab/history",
            "/api/recovery/operations",
            "/api/reports",
            "/api/audit/events?limit=20",
            "/api/models/evaluation",
            "/api/telemetry/metrics",
            "/api/settings",
        ):
            ra = client.get(api_ep)
            assert ra.status_code == 200, f"Gateway proxy GET failed: {api_ep} -> {ra.status_code} {ra.text}"

        # 5. Error forwarding from FastAPI (400 when isolated_live requested over browser API)
        r_err = client.post(
            "/api/incidents/simulate-dry-run",
            json={"scenario_id": "SCN_SVC_CRASH_WEB", "target_service": "web-service", "mode": "isolated_live"},
        )
        assert r_err.status_code == 400
        assert "browser mode" in r_err.json()["detail"].lower()

        # 6. End-to-end Fault Lab dry-run via Express -> FastAPI -> PDF -> Express binary response
        r_sim = client.post(
            "/api/incidents/simulate-dry-run",
            json={"scenario_id": "SCN_SVC_CRASH_WEB", "target_service": "web-service", "mode": "dry_run"},
        )
        assert r_sim.status_code == 200
        sim_data = r_sim.json()
        assert sim_data["infrastructure_mutated"] is False
        inc_id = sim_data["incident_id"]

        # Nested incident SPA route & API lookup
        assert client.get(f"/incidents/{inc_id}").status_code == 200
        assert client.get(f"/reports/{inc_id}").status_code == 200

        r_ver = client.get(f"/api/reports/{inc_id}/verify")
        assert r_ver.status_code == 200
        assert r_ver.json()["verified"] is True
        assert r_ver.json()["valid_pdf_header"] is True

        # Inline PDF binary & Attachment download through Express Gateway
        r_pdf_inline = client.get(f"/api/incidents/{inc_id}/report?inline=true")
        assert r_pdf_inline.status_code == 200
        assert r_pdf_inline.headers.get("content-type") == "application/pdf"
        assert "inline;" in r_pdf_inline.headers.get("content-disposition", "")
        assert r_pdf_inline.content[:5] == b"%PDF-"

        r_pdf_dl = client.get(f"/api/incidents/{inc_id}/report")
        assert r_pdf_dl.status_code == 200
        assert "attachment;" in r_pdf_dl.headers.get("content-disposition", "")
        assert len(r_pdf_dl.content) == len(r_pdf_inline.content)

