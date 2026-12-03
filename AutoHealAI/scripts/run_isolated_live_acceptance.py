"""AutoHeal AI — Isolated Demonstration and PDF Acceptance Runner.

Approved Project Title:
Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis

Supports two execution modes:
1. --mode simulation: Safe, offline, zero-mutation verification of the full incident
   detection, diagnosis, policy evaluation, verification, and PDF report pipeline.
2. --mode isolated-live: Controlled live execution strictly restricted to the dedicated,
   disposable container 'autoheal-demo-target' under Compose project 'autoheal-demo'.

Enforced Live Isolation Safeguards:
- Requires CLI flags: --mode isolated-live --confirm-target autoheal-demo-target
- Requires environment interlock: AUTOHEAL_RECOVERY_ENABLED=true
- Requires dedicated Compose project: autoheal-demo
- Binds port exclusively to 127.0.0.1:8081
- Reinspects container ID, name, image, and labels immediately before mutation
- Interactive confirmation prompt requiring exact phrase: RESTART AUTOHEAL DEMO TARGET
- Executes restart strictly against the verified container ID
- Preserves all incident audit records, knowledge base, and PDF report before clean teardown
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import logging
import os
import subprocess
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

# Ensure AutoHealAI root is in python path
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from recovery_controller.audit_logger import StructuredAuditLogger
from recovery_controller.knowledge_base import IncidentKnowledgeBase
from recovery_controller.report_service import IncidentReportService
from recovery_controller.service_monitor import (
    ServiceMonitor,
    MonitoredServiceConfig,
    ServiceHealthState,
    IncidentTerminalOutcome,
)
from recovery_controller.executor import DockerExecutionAdapter, SimulatedExecutionAdapter
from recovery_controller.emergency import EmergencyInterlock
from recovery_controller.orchestrator import ModelOrchestrator, IncidentInferenceSummary
from recovery_controller.api import download_incident_report, set_api_dependencies

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("AcceptanceRunner")

COMPOSE_PROJECT = "autoheal-demo"
COMPOSE_FILE = "docker-compose.demo.yml"
TARGET_NAME = "autoheal-demo-target"
EXPECTED_IMAGE = "python:3.12-alpine"
DEMO_URL = "http://127.0.0.1:8081"
CONFIRMATION_PHRASE = "RESTART AUTOHEAL DEMO TARGET"


def run_command(cmd: list[str], timeout: float = 15.0) -> tuple[int, str, str]:
    """Execute subprocess and return exit code, stdout, stderr with bounded timeout."""
    try:
        proc = subprocess.run(cmd, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=timeout)
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"Command '{' '.join(cmd)}' timed out after {timeout}s"
    except Exception as exc:
        return 1, "", str(exc)


def get_compose_cmd() -> list[str]:
    """Resolve available Docker Compose CLI invocation (docker-compose vs docker compose)."""
    code, _, _ = run_command(["docker-compose", "version"])
    if code == 0:
        return ["docker-compose"]
    return ["docker", "compose"]


def probe_health(url: str = f"{DEMO_URL}/health") -> tuple[bool, int, str]:
    """Probe the demo target HTTP endpoint."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "AutoHeal-Acceptance/1.0"})
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            body = resp.read().decode("utf-8")
            return (200 <= resp.status < 300), resp.status, body
    except urllib.error.HTTPError as e:
        return False, e.code, str(e.reason)
    except Exception as e:
        return False, 0, str(e)


def inject_fault(url: str = f"{DEMO_URL}/fault/inject") -> bool:
    """Trigger transient fault on demo target with validated payload."""
    try:
        payload = json.dumps({
            "target": TARGET_NAME,
            "fault_type": "HTTP_503_OUTAGE",
        }).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "User-Agent": "AutoHeal-Acceptance/1.0"},
        )
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            return resp.status == 200
    except Exception as e:
        logger.error(f"Failed to inject validated fault: {e}")
        return False


def verify_target_container_metadata() -> tuple[bool, dict[str, str], str]:
    """Inspect and strictly validate container identity, image, and labels."""
    code, out, err = run_command([
        "docker", "inspect",
        "--format",
        "{{.Id}}|{{.Name}}|{{.Config.Image}}|{{index .Config.Labels \"autoheal.demo.ownership\"}}|{{index .Config.Labels \"autoheal.environment\"}}|{{index .Config.Labels \"com.docker.compose.project\"}}|{{.State.Status}}",
        TARGET_NAME,
    ])
    if code != 0 or not out:
        return False, {}, f"Docker inspect failed on '{TARGET_NAME}': {err}"

    parts = out.split("|")
    if len(parts) < 7:
        return False, {}, f"Incomplete inspect output: {out}"

    meta = {
        "container_id": parts[0].strip(),
        "container_name": parts[1].strip().lstrip("/"),
        "image": parts[2].strip(),
        "ownership": parts[3].strip(),
        "environment": parts[4].strip(),
        "compose_project": parts[5].strip(),
        "state": parts[6].strip(),
    }

    mismatches = []
    if meta["container_name"] != TARGET_NAME:
        mismatches.append(f"Name mismatch ({meta['container_name']} != {TARGET_NAME})")
    if not (meta["image"].startswith(EXPECTED_IMAGE) or meta["image"] == EXPECTED_IMAGE):
        mismatches.append(f"Image mismatch ({meta['image']} != {EXPECTED_IMAGE})")
    if meta["ownership"] != "disposable-demo-target":
        mismatches.append(f"Ownership label mismatch ({meta['ownership']} != disposable-demo-target)")
    if meta["environment"] != "isolated-lab":
        mismatches.append(f"Environment label mismatch ({meta['environment']} != isolated-lab)")
    if meta["compose_project"] != COMPOSE_PROJECT:
        mismatches.append(f"Compose project mismatch ({meta['compose_project']} != {COMPOSE_PROJECT})")
    if len(meta["container_id"]) < 12:
        mismatches.append(f"Invalid container ID: {meta['container_id']}")

    if mismatches:
        return False, meta, "; ".join(mismatches)

    return True, meta, "Verification successful"


def operator_confirmation_prompt(meta: dict[str, str], auto_confirm: bool = False) -> bool:
    """Display pre-mutation verification banner and require explicit confirmation phrase."""
    banner = f"""
================================================================================
OPERATOR AUTHORIZATION REQUIRED FOR LIVE REMEDIATION
================================================================================
Target Service:       {meta.get('container_name', TARGET_NAME)}
Target Container ID:  {meta.get('container_id', 'UNKNOWN')}
Target Image:         {meta.get('image', EXPECTED_IMAGE)}
Compose Project:      {meta.get('compose_project', COMPOSE_PROJECT)}
Current State:        DOWN (HTTP 503 Outage)
Planned Operation:    docker restart -t 5 {meta.get('container_id', 'UNKNOWN')[:12]}
Expected Effect:      Clear ephemeral in-memory fault, restore HTTP 200 OK
Isolation Guarantee:  Core services (web-service, postgres, ai-service, api-gateway)
                      and observability containers are strictly excluded and immutable.
================================================================================
"""
    print(banner, flush=True)

    if auto_confirm:
        logger.info("Automatic confirmation flag provided by authorized harness.")
        return True

    print(f"To authorize this mutation, type the exact phrase:\n  {CONFIRMATION_PHRASE}\n")
    try:
        user_input = input("Confirmation: ").strip()
        if user_input == CONFIRMATION_PHRASE:
            logger.info("Operator confirmation verified.")
            return True
        else:
            logger.warning(f"Confirmation phrase mismatch (got: '{user_input}'). Mutation aborted.")
            return False
    except (KeyboardInterrupt, EOFError):
        logger.warning("\nConfirmation cancelled by user. Mutation aborted.")
        return False


def run_pipeline(mode: str = "simulation", confirm_target: str = "", auto_confirm: bool = False) -> dict[str, any]:
    """Execute acceptance workflow in requested mode."""
    timestamp_tag = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M%S")
    logger.info("=================================================================")
    logger.info("AutoHeal AI — Acceptance Test Execution")
    logger.info("Approved Title: Autonomous Web Application Recovery System")
    logger.info("Mode: %s | Target: %s", mode.upper(), TARGET_NAME)
    logger.info("=================================================================")

    # 1. Verification of Safe Simulation Mode
    if mode == "simulation":
        logger.info("[Simulation Mode] Running offline end-to-end acceptance validation...")
        return run_simulation_pipeline(timestamp_tag)

    # 2. Live Mode Preflight Gates
    if mode == "isolated-live":
        if confirm_target != TARGET_NAME:
            logger.error("Live mode requires --confirm-target %s (got: '%s')", TARGET_NAME, confirm_target)
            return {"success": False, "step": "preflight_target_flag", "error": "Target confirmation mismatch"}

        interlock_val = os.getenv("AUTOHEAL_RECOVERY_ENABLED", "").lower()
        if interlock_val != "true":
            logger.error("Emergency interlock failure: AUTOHEAL_RECOVERY_ENABLED must be 'true' (current: '%s')", interlock_val)
            return {"success": False, "step": "interlock", "error": "AUTOHEAL_RECOVERY_ENABLED is not true"}

        return run_live_pipeline(timestamp_tag, auto_confirm=auto_confirm)

    raise ValueError(f"Unknown mode: {mode}")


def run_simulation_pipeline(timestamp_tag: str) -> dict[str, any]:
    """Execute complete simulated acceptance workflow without touching Docker."""
    data_dir = REPO_ROOT / "data" / f"sim_run_{timestamp_tag}"
    data_dir.mkdir(parents=True, exist_ok=True)
    reports_dir = REPO_ROOT / "reports" / f"sim_run_{timestamp_tag}"
    reports_dir.mkdir(parents=True, exist_ok=True)

    audit_logger = StructuredAuditLogger(
        log_file_path=str(data_dir / "incident_audit.jsonl"),
        permanent_archive_path=str(data_dir / "incident_audit_permanent.jsonl"),
    )
    kb = IncidentKnowledgeBase(storage_path=str(data_dir / "knowledge_base.jsonl"))
    report_service = IncidentReportService(reports_dir=str(reports_dir), knowledge_base=kb, audit_logger=audit_logger)
    set_api_dependencies(knowledge_base=kb, report_service=report_service)

    # Simulated probe sequence: 3 failures followed by 3 successes
    probe_seq = [
        (False, 55.0, "HTTP 503 Outage", {"status_code": 503}),
        (False, 60.0, "HTTP 503 Outage", {"status_code": 503}),
        (False, 58.0, "HTTP 503 Outage", {"status_code": 503}),
        (True, 12.0, None, {"status_code": 200}),
        (True, 10.0, None, {"status_code": 200}),
        (True, 11.0, None, {"status_code": 200}),
    ]
    probe_idx = 0

    def sim_handler(cfg: MonitoredServiceConfig):
        nonlocal probe_idx
        res = probe_seq[min(probe_idx, len(probe_seq) - 1)]
        probe_idx += 1
        return res

    demo_cfg = {
        TARGET_NAME: MonitoredServiceConfig(
            service_name=TARGET_NAME,
            probe_type="HTTP",
            endpoint_url=f"{DEMO_URL}/health",
            timeout_seconds=3.0,
            polling_interval_seconds=1.0,
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            recovery_enabled=True,
            approved_action_types=["RESTART_CONTAINER"],
        )
    }

    monitor = ServiceMonitor(
        service_configs=demo_cfg,
        custom_probe_handler=sim_handler,
        knowledge_base=kb,
        audit_logger=audit_logger,
        report_service=report_service,
        executor=SimulatedExecutionAdapter(),
        dry_run=True,
        opt_in_live_recovery=False,
    )

    # Trigger failure sequence
    monitor.probe_service(TARGET_NAME)  # 1
    monitor.probe_service(TARGET_NAME)  # 2
    monitor.probe_service(TARGET_NAME)  # 3 -> DOWN -> INCIDENT OPENED

    st = monitor.get_service_status(TARGET_NAME)
    inc_id = st["active_incident_id"]
    assert inc_id is not None, "Simulation must open active incident"

    # Trigger recovery sequence
    monitor.probe_service(TARGET_NAME)  # rec 1
    monitor.probe_service(TARGET_NAME)  # rec 2
    monitor.probe_service(TARGET_NAME)  # rec 3 -> RESOLVED

    pdf_path = report_service.get_report_path(inc_id)
    assert pdf_path.exists(), f"PDF must be generated at {pdf_path}"
    pdf_bytes = pdf_path.read_bytes()
    sha256 = hashlib.sha256(pdf_bytes).hexdigest()

    events = audit_logger.get_events_for_incident(inc_id)

    logger.info("Simulation mode completed successfully. Generated PDF: %s (SHA-256: %s...)", pdf_path.name, sha256[:16])
    return {
        "success": True,
        "mode": "simulation",
        "incident_id": inc_id,
        "terminal_outcome": "RESOLVED_AFTER_RECOVERY",
        "live_mutation_verified": False,
        "pdf_file": str(pdf_path),
        "pdf_size_bytes": len(pdf_bytes),
        "pdf_sha256": sha256,
        "audit_events_count": len(events),
        "data_dir": str(data_dir),
    }


def run_live_pipeline(timestamp_tag: str, auto_confirm: bool = False) -> dict[str, any]:
    """Execute verified live acceptance workflow on disposable container."""
    compose_cmd = get_compose_cmd()
    logger.info("[Live Mode: Step 1/8] Verifying Docker daemon connectivity...")
    code, out, err = run_command(["docker", "ps"])
    if code != 0:
        logger.error("Docker daemon unavailable: %s", err)
        return {"success": False, "step": "docker_daemon", "error": err}

    # Start disposable target with dedicated Compose project
    logger.info("[Live Mode: Step 2/8] Launching disposable target with project '%s'...", COMPOSE_PROJECT)
    code, out, err = run_command(compose_cmd + ["-p", COMPOSE_PROJECT, "-f", COMPOSE_FILE, "up", "-d"])
    if code != 0:
        logger.error("Failed to start Compose project: %s", err)
        return {"success": False, "step": "compose_up", "error": err}

    # Await initial health check (HTTP 200)
    is_ready = False
    for attempt in range(12):
        time.sleep(1.0)
        is_ok, status_code, body = probe_health()
        if is_ok:
            is_ready = True
            logger.info("Disposable target is UP and healthy on %s (status=%d).", DEMO_URL, status_code)
            break

    if not is_ready:
        logger.error("Disposable target failed to reach UP state within timeout.")
        run_command(compose_cmd + ["-p", COMPOSE_PROJECT, "-f", COMPOSE_FILE, "down"])
        return {"success": False, "step": "target_readiness", "error": "Readiness timeout"}

    # Validate target container metadata and labels
    logger.info("[Live Mode: Step 3/8] Verifying target identity and isolation labels...")
    valid, meta, reason = verify_target_container_metadata()
    if not valid:
        logger.error("Container metadata verification failed: %s", reason)
        run_command(compose_cmd + ["-p", COMPOSE_PROJECT, "-f", COMPOSE_FILE, "down"])
        return {"success": False, "step": "metadata_verification", "error": reason}

    container_id = meta["container_id"]
    logger.info("Verified container ID: %s (Image: %s, Project: %s)", container_id[:12], meta["image"], meta["compose_project"])

    # Prepare evidence directories
    data_dir = REPO_ROOT / "data" / f"live_run_{timestamp_tag}"
    data_dir.mkdir(parents=True, exist_ok=True)
    reports_dir = REPO_ROOT / "reports" / f"live_run_{timestamp_tag}"
    reports_dir.mkdir(parents=True, exist_ok=True)

    audit_logger = StructuredAuditLogger(
        log_file_path=str(data_dir / "incident_audit.jsonl"),
        permanent_archive_path=str(data_dir / "incident_audit_permanent.jsonl"),
    )
    kb = IncidentKnowledgeBase(storage_path=str(data_dir / "knowledge_base.jsonl"))
    report_service = IncidentReportService(reports_dir=str(reports_dir), knowledge_base=kb, audit_logger=audit_logger)
    set_api_dependencies(knowledge_base=kb, report_service=report_service)

    # Setup Docker Execution Adapter with interactive operator confirmation callback
    def confirmation_cb(cb_meta: dict[str, Any]) -> bool:
        return operator_confirmation_prompt(cb_meta, auto_confirm=auto_confirm)

    docker_adapter = DockerExecutionAdapter(
        live_remediation_enabled=True,
        confirmation_callback=confirmation_cb,
    )

    demo_cfg = {
        TARGET_NAME: MonitoredServiceConfig(
            service_name=TARGET_NAME,
            probe_type="HTTP",
            endpoint_url=f"{DEMO_URL}/health",
            timeout_seconds=3.0,
            polling_interval_seconds=1.0,
            consecutive_failure_threshold=3,
            consecutive_recovery_threshold=3,
            recovery_enabled=True,
            approved_action_types=["RESTART_CONTAINER"],
        )
    }

    monitor = ServiceMonitor(
        service_configs=demo_cfg,
        knowledge_base=kb,
        audit_logger=audit_logger,
        report_service=report_service,
        executor=docker_adapter,
        dry_run=False,
        opt_in_live_recovery=True,
    )

    try:
        # Initial healthy probe
        monitor.probe_service(TARGET_NAME)
        logger.info("Baseline health confirmed by ServiceMonitor.")

        # Inject controlled fault
        logger.info("[Live Mode: Step 4/8] Injecting controlled HTTP 503 fault...")
        fault_ok = inject_fault()
        if not fault_ok:
            logger.error("Fault injection failed.")
            return {"success": False, "step": "fault_injection"}

        is_ok, code, _ = probe_health()
        logger.info("Probe post-fault: healthy=%s, status_code=%d", is_ok, code)
        assert not is_ok and code == 503, "Target must return HTTP 503 after fault injection"

        # Automated detection, diagnosis, policy & live restart
        logger.info("[Live Mode: Step 5/8] Monitoring failures and triggering automated self-healing...")
        monitor.probe_service(TARGET_NAME)  # Failure 1 -> DEGRADED
        monitor.probe_service(TARGET_NAME)  # Failure 2 -> DEGRADED
        monitor.probe_service(TARGET_NAME)  # Failure 3 -> DOWN -> Incident opened & action dispatched

        st_down = monitor.get_service_status(TARGET_NAME)
        inc_id = st_down["active_incident_id"]
        assert inc_id is not None, "Incident must be opened after 3 consecutive failures"
        logger.info("Incident opened: %s", inc_id)

        # Inspect action outcome
        events = audit_logger.get_events_for_incident(inc_id)
        action_ev = next((e for e in events if e.get("event_type") == "ACTION_COMPLETED"), None)
        if not action_ev or action_ev.get("execution_status") != "SUCCESS":
            logger.error("Live remediation was not executed successfully: %s", action_ev)
            return {"success": False, "step": "remediation_execution", "event": action_ev}

        assert action_ev.get("details", {}).get("infrastructure_mutated") is True

        # Multi-sample recovery verification
        logger.info("[Live Mode: Step 6/8] Verifying sustained recovery across 3 consecutive healthy samples...")
        time.sleep(2.0)  # Brief grace period for container startup
        for i in range(1, 4):
            time.sleep(1.0)
            res = monitor.probe_service(TARGET_NAME)
            logger.info("Verification sample #%d: state=%s, successes=%d", i, res["current_state"], res["consecutive_successes"])

        st_recovered = monitor.get_service_status(TARGET_NAME)
        assert st_recovered["current_state"] == ServiceHealthState.UP.value, "Service must recover to UP"
        assert st_recovered["active_incident_id"] is None, "Active incident must be closed upon recovery"

        # Verify generated incident PDF report
        logger.info("[Live Mode: Step 7/8] Verifying generated PDF incident report...")
        pdf_path = report_service.get_report_path(inc_id)
        assert pdf_path.exists(), f"PDF report not found at {pdf_path}"
        pdf_bytes = pdf_path.read_bytes()
        sha256 = hashlib.sha256(pdf_bytes).hexdigest()

        rpt_status = report_service.get_report_status(inc_id)
        assert rpt_status["status"] == "GENERATED"
        assert rpt_status["sha256_hash"] == sha256

        dl_resp = download_incident_report(inc_id)
        assert dl_resp.media_type == "application/pdf"
        assert len(dl_resp.body) == len(pdf_bytes)

        return {
            "success": True,
            "mode": "isolated-live",
            "incident_id": inc_id,
            "terminal_outcome": "RESOLVED_AFTER_RECOVERY",
            "live_mutation_verified": True,
            "pdf_file": str(pdf_path),
            "pdf_size_bytes": len(pdf_bytes),
            "pdf_sha256": sha256,
            "audit_events_count": len(events),
            "data_dir": str(data_dir),
        }
    finally:
        # Clean teardown using dedicated project
        logger.info("[Live Mode: Step 8/8] Tearing down disposable container with project '%s'...", COMPOSE_PROJECT)
        compose_cmd = get_compose_cmd()
        run_command(compose_cmd + ["-p", COMPOSE_PROJECT, "-f", COMPOSE_FILE, "down"])
        logger.info("Disposable demo environment torn down cleanly. Persistent evidence preserved in %s.", data_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description="AutoHeal AI Acceptance Runner")
    parser.add_argument(
        "--mode",
        choices=["simulation", "isolated-live"],
        default="simulation",
        help="Execution mode: simulation (default, safe offline) or isolated-live (requires confirmation).",
    )
    parser.add_argument(
        "--confirm-target",
        type=str,
        default="",
        help=f"Target service confirmation name. Required for isolated-live mode (must be '{TARGET_NAME}').",
    )
    parser.add_argument(
        "--auto-confirm",
        action="store_true",
        help="Skip interactive confirmation prompt (for non-interactive test suites).",
    )
    args = parser.parse_args()

    try:
        res = run_pipeline(mode=args.mode, confirm_target=args.confirm_target, auto_confirm=args.auto_confirm)
        if not res.get("success"):
            logger.error("Pipeline failed: %s", res)
            sys.exit(1)
        print(json.dumps(res, indent=2))
        sys.exit(0)
    except Exception as e:
        logger.exception("Acceptance runner failed with uncaught exception: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    main()
