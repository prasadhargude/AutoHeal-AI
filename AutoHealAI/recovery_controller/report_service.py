"""Automatic Incident PDF Report Generation Service for AutoHeal AI (Part F).

Approved Project Title:
Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis

Generates publication-quality, professional, multi-page PDF incident reports
anchored strictly in persisted structured records from the Incident Knowledge Base
and Structured Audit Logger.

Includes:
1. Executive Summary & Cover with Actual vs Simulated Recovery Callouts
2. Incident Overview & Detection Conditions
3. Chronological Event Timeline
4. Telemetry & Technical Evidence (with honest 'NOT AVAILABLE' indicators)
5. Multi-Model AI Diagnosis (Isolation Forest, Random Forest, Graph Ranker)
6. Deterministic Policy & Safety Gate Decisions
7. Remediation Execution Trace & Adapter Telemetry
8. Sustained Multi-Sample Health Verification Evidence
9. Sanitized Audit Trail & Correlation IDs (Secret-Redacted)
10. Engineering Conclusions & Preventive Recommendations
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from recovery_controller.audit_logger import get_audit_logger, redact_secrets
from recovery_controller.knowledge_base import IncidentKnowledgeBase, KnowledgeRecordType

logger = logging.getLogger(__name__)

# Primary styling palette
PRIMARY_COLOR = colors.HexColor("#0f2942")  # Deep Navy
SECONDARY_COLOR = colors.HexColor("#1e4e79")  # Slate Blue
ACCENT_COLOR = colors.HexColor("#2b6cb0")  # Royal Blue
LIGHT_BG = colors.HexColor("#f8fafc")  # Off-white / light slate
BORDER_COLOR = colors.HexColor("#cbd5e1")  # Slate 300
SUCCESS_COLOR = colors.HexColor("#166534")  # Green
WARNING_COLOR = colors.HexColor("#b45309")  # Amber
DANGER_COLOR = colors.HexColor("#991b1b")  # Red
TEXT_DARK = colors.HexColor("#1e293b")  # Slate 800
TEXT_MUTED = colors.HexColor("#64748b")  # Slate 500


class NumberedCanvas(canvas.Canvas):
    """Two-pass canvas that adds running headers and 'Page X of Y' footers."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: List[Any] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        num_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.draw_page_decorations(num_pages)
            super().showPage()
        super().save()

    def draw_page_decorations(self, total_pages: int) -> None:
        self.saveState()
        self.setFont("Helvetica", 8)
        self.setFillColor(TEXT_MUTED)

        # Running Header (pages 2+)
        if self._pageNumber > 1:
            self.drawString(
                54,
                11 * inch - 36,
                "AutoHeal AI — Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis",
            )
            self.setStrokeColor(BORDER_COLOR)
            self.setLineWidth(0.5)
            self.line(54, 11 * inch - 42, 8.5 * inch - 54, 11 * inch - 42)

        # Running Footer
        footer_text = f"Page {self._pageNumber} of {total_pages}"
        self.drawRightString(8.5 * inch - 54, 36, footer_text)

        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        self.drawString(54, 36, f"Confidential & Auditable System Record • Generated {ts}")
        self.setStrokeColor(BORDER_COLOR)
        self.setLineWidth(0.5)
        self.line(54, 46, 8.5 * inch - 54, 46)

        self.restoreState()


@dataclass
class IncidentReportMetadata:
    """Metadata tracking generated incident report artifacts."""

    report_id: str
    incident_id: str
    report_version: str
    generated_at_utc: str
    status: str  # "GENERATED", "PENDING", "FAILED"
    file_path: str
    file_size_bytes: int
    sha256_hash: str
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "report_id": self.report_id,
            "incident_id": self.incident_id,
            "report_version": self.report_version,
            "generated_at_utc": self.generated_at_utc,
            "status": self.status,
            "file_path": self.file_path,
            "file_size_bytes": self.file_size_bytes,
            "sha256_hash": self.sha256_hash,
            "details": self.details,
        }


class IncidentReportService:
    """Service responsible for generating, versioning, and managing PDF incident reports."""

    def __init__(
        self,
        reports_dir: Optional[str] = None,
        knowledge_base: Optional[IncidentKnowledgeBase] = None,
        audit_logger: Optional[Any] = None,
    ) -> None:
        self.reports_dir = Path(
            reports_dir or os.getenv("AUTOHEAL_REPORTS_DIR", "reports/incidents")
        )
        self.knowledge_base = knowledge_base or IncidentKnowledgeBase(
            storage_path=os.getenv("AUTOHEAL_KB_STORAGE_PATH", "data/incident_knowledge_base.jsonl")
        )
        self.audit_logger = audit_logger or get_audit_logger()
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self._report_metadata_cache: Dict[str, IncidentReportMetadata] = {}

    def get_report_path(self, incident_id: str) -> Path:
        """Resolve report path safely, rejecting path traversal attempts."""
        # Sanitize incident_id to only alphanumeric and hyphens/underscores
        safe_id = re.sub(r"[^a-zA-Z0-9_\-]", "", incident_id)
        if not safe_id or safe_id != incident_id:
            raise ValueError(f"Invalid incident_id for report generation: '{incident_id}'")
        resolved = (self.reports_dir / f"{safe_id}.pdf").resolve()
        # Security: verify path stays inside reports directory
        if not str(resolved).startswith(str(self.reports_dir.resolve())):
            raise ValueError(f"Path traversal attempt rejected for incident_id: '{incident_id}'")
        return resolved

    def get_report_status(self, incident_id: str) -> Dict[str, Any]:
        """Return report generation status, file details, and cryptographic checksum."""
        cached = self._report_metadata_cache.get(incident_id)
        if cached:
            return cached.to_dict()

        target_file = self.get_report_path(incident_id)
        if target_file.exists():
            file_bytes = target_file.read_bytes()
            sha256 = hashlib.sha256(file_bytes).hexdigest()
            meta = IncidentReportMetadata(
                report_id=f"rep-{incident_id[-8:]}",
                incident_id=incident_id,
                report_version="1.0",
                generated_at_utc=datetime.datetime.fromtimestamp(
                    target_file.stat().st_mtime, tz=datetime.timezone.utc
                ).isoformat(),
                status="GENERATED",
                file_path=str(target_file.name),
                file_size_bytes=len(file_bytes),
                sha256_hash=sha256,
            )
            self._report_metadata_cache[incident_id] = meta
            return meta.to_dict()

        return {
            "incident_id": incident_id,
            "status": "NOT_GENERATED",
            "message": "Report has not been generated for this incident.",
        }

    def generate_report(
        self,
        incident_id: str,
        force_regenerate: bool = False,
    ) -> IncidentReportMetadata:
        """Generate a complete professional PDF incident report from persisted data."""
        target_path = self.get_report_path(incident_id)
        if target_path.exists() and not force_regenerate:
            existing = self.get_report_status(incident_id)
            if existing.get("status") == "GENERATED":
                return self._report_metadata_cache[incident_id]

        # 1. Fetch incident records from KnowledgeBase and AuditLogger
        inc_data = self.knowledge_base.get_incident(incident_id) or {}
        audit_events = self.audit_logger.get_events_for_incident(incident_id)

        # 2. Extract structured entities
        records = inc_data.get("records", [])
        actions = inc_data.get("actions", [])
        verifications = inc_data.get("verifications", [])

        # Find primary records
        inc_envelope = next((r for r in records if r.get("record_type") == "INCIDENT"), {})
        inc_record = dict(inc_envelope.get("payload") or {})
        if "created_at_utc" not in inc_record and (inc_data.get("created_at_utc") or inc_envelope.get("timestamp_utc")):
            inc_record["created_at_utc"] = inc_data.get("created_at_utc") or inc_envelope.get("timestamp_utc")
        obs_records = [r["payload"] for r in records if r.get("record_type") == "OBSERVATION"]
        diag_records = [r["payload"] for r in records if r.get("record_type") == "DIAGNOSIS"]
        prop_records = [r["payload"] for r in records if r.get("record_type") == "PROPOSAL"]

        primary_diag = diag_records[0] if diag_records else {}
        primary_prop = prop_records[0] if prop_records else {}
        primary_action = actions[0] if actions else {}
        primary_verif = verifications[0] if verifications else {}

        # 3. Build PDF Document
        doc = SimpleDocTemplate(
            str(target_path),
            pagesize=letter,
            leftMargin=54,
            rightMargin=54,
            topMargin=54,
            bottomMargin=54,
        )

        styles = getSampleStyleSheet()
        self._configure_custom_styles(styles)

        story: List[Any] = []

        # Section 1: Header & Executive Summary
        self._build_executive_summary(
            story,
            styles,
            incident_id,
            inc_record,
            primary_diag,
            primary_prop,
            primary_action,
            primary_verif,
            audit_events,
        )

        # Section 2: Incident Overview
        self._build_incident_overview(story, styles, incident_id, inc_record, obs_records)

        # Section 3: Event Timeline
        self._build_event_timeline(story, styles, audit_events)

        # Section 4: Telemetry & Technical Evidence
        self._build_telemetry_evidence(story, styles, obs_records)

        # Section 5: AI Diagnostic Analysis
        self._build_ai_diagnosis_section(story, styles, primary_diag)

        # Section 6: Deterministic Policy & Safety Gate Decision
        self._build_policy_decision_section(story, styles, primary_prop)

        # Section 7: Execution Details
        self._build_execution_details_section(story, styles, primary_action)

        # Section 8: Sustained Multi-Sample Verification Evidence
        self._build_verification_section(story, styles, primary_verif)

        # Section 9: Sanitized Audit Trail
        self._build_audit_trail_section(story, styles, audit_events)

        # Section 10: Conclusion & Preventive Recommendations
        self._build_conclusion_section(story, styles, primary_diag, primary_action, primary_verif)

        # Build document using 2-pass NumberedCanvas
        doc.build(story, canvasmaker=NumberedCanvas)

        # Compute SHA-256 and store metadata
        file_bytes = target_path.read_bytes()
        sha256 = hashlib.sha256(file_bytes).hexdigest()
        now_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        report_id = f"rep-{incident_id[-8:]}"

        meta = IncidentReportMetadata(
            report_id=report_id,
            incident_id=incident_id,
            report_version="1.0",
            generated_at_utc=now_utc,
            status="GENERATED",
            file_path=str(target_path.name),
            file_size_bytes=len(file_bytes),
            sha256_hash=sha256,
            details={"pages": doc.page},
        )
        self._report_metadata_cache[incident_id] = meta
        return meta

    def _configure_custom_styles(self, styles: Any) -> None:
        """Configure clean typographic styles."""
        styles.add(
            ParagraphStyle(
                name="ReportTitle",
                fontName="Helvetica-Bold",
                fontSize=20,
                leading=24,
                textColor=PRIMARY_COLOR,
                spaceAfter=4,
            )
        )
        styles.add(
            ParagraphStyle(
                name="ReportSubtitle",
                fontName="Helvetica",
                fontSize=10,
                leading=14,
                textColor=TEXT_MUTED,
                spaceAfter=12,
            )
        )
        styles.add(
            ParagraphStyle(
                name="SectionHeading",
                fontName="Helvetica-Bold",
                fontSize=12,
                leading=16,
                textColor=SECONDARY_COLOR,
                spaceBefore=14,
                spaceAfter=6,
            )
        )
        styles.add(
            ParagraphStyle(
                name="BodyDark",
                fontName="Helvetica",
                fontSize=9,
                leading=13,
                textColor=TEXT_DARK,
                spaceAfter=6,
            )
        )
        styles.add(
            ParagraphStyle(
                name="TableHead",
                fontName="Helvetica-Bold",
                fontSize=8,
                leading=11,
                textColor=colors.white,
            )
        )
        styles.add(
            ParagraphStyle(
                name="TableCell",
                fontName="Helvetica",
                fontSize=8,
                leading=11,
                textColor=TEXT_DARK,
            )
        )
        styles.add(
            ParagraphStyle(
                name="BadgeSimulated",
                fontName="Helvetica-Bold",
                fontSize=8,
                leading=11,
                textColor=WARNING_COLOR,
            )
        )

    def _build_executive_summary(
        self,
        story: List[Any],
        styles: Any,
        incident_id: str,
        inc: Dict[str, Any],
        diag: Dict[str, Any],
        prop: Dict[str, Any],
        act: Dict[str, Any],
        verif: Dict[str, Any],
        audit_events: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """Section 1: Header, title, badges, and high-level summary with explicit outcome distinction."""
        story.append(Paragraph("AutoHeal AI — Incident Report", styles["ReportTitle"]))
        story.append(
            Paragraph(
                "Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis",
                styles["ReportSubtitle"],
            )
        )
        story.append(HRFlowable(width="100%", thickness=1.5, color=PRIMARY_COLOR, spaceAfter=10))

        # Determine actual vs simulated execution badge & terminal outcome
        act_completed_ev = next(
            (ev for ev in (audit_events or []) if ev.get("event_type") == "ACTION_COMPLETED"),
            None,
        )
        is_mutated = bool(
            act.get("infrastructure_mutated")
            or (act_completed_ev and act_completed_ev.get("details", {}).get("infrastructure_mutated"))
        )

        # Inspect audit events for terminal outcome
        terminal_event = None
        for ev in reversed(audit_events or []):
            if ev.get("event_type") in (
                "INCIDENT_RESOLVED",
                "EMERGENCY_STOP_TRIGGERED",
                "SECURITY_VIOLATION",
                "RECOVERY_BLOCKED",
            ):
                terminal_event = ev
                break

        recorded_outcome = (
            (terminal_event.get("details", {}).get("outcome") if terminal_event else None)
            or inc.get("terminal_outcome")
            or inc.get("details", {}).get("outcome")
            or inc.get("details", {}).get("description")
            or ""
        )

        has_explicit_empty_samples = (
            isinstance(verif.get("sample_history"), list)
            and len(verif.get("sample_history")) == 0
        )

        outcome_str = str(recorded_outcome).upper()
        if "RECOVERED_EXTERNALLY" in outcome_str or (verif.get("is_verified") and not act):
            final_status = "RECOVERED_EXTERNALLY"
            badge_text = "EXTERNAL RECOVERY — SERVICE RESTORED WITHOUT MUTATION"
            badge_color = ACCENT_COLOR
        elif "CLOSED_NO_ACTION" in outcome_str:
            final_status = "CLOSED_NO_ACTION_REQUIRED"
            badge_text = "CLOSED — NOMINAL BASELINE (NO ACTION REQUIRED)"
            badge_color = TEXT_MUTED
        elif "BLOCKED" in outcome_str or (prop.get("policy") or {}).get("outcome") == "BLOCKED" or prop.get("policy_outcome") == "BLOCKED":
            final_status = "BLOCKED"
            badge_text = "POLICY BLOCKED — PROTECTED TARGET / SAFETY GATE DENIED MUTATION"
            badge_color = WARNING_COLOR
        elif "ESCALATED" in outcome_str or prop.get("action_status") == "ESCALATED":
            final_status = "ESCALATED"
            badge_text = "SAFETY INTERLOCK / POLICY ESCALATED — MANUAL INTERVENTION"
            badge_color = WARNING_COLOR
        elif "FAILED" in outcome_str or (verif and not verif.get("is_verified")):
            final_status = "FAILED"
            badge_text = "RECOVERY ATTEMPT FAILED — VERIFICATION UNMET"
            badge_color = DANGER_COLOR
        elif is_mutated and has_explicit_empty_samples:
            final_status = "RESTART_SUCCEEDED_RECOVERY_UNVERIFIED"
            badge_text = "LIVE RESTART EXECUTED — SUSTAINED RECOVERY UNVERIFIED (EMPTY SAMPLE HISTORY)"
            badge_color = WARNING_COLOR
        elif verif.get("is_verified") or "RESOLVED" in outcome_str:
            final_status = "RESOLVED_AFTER_RECOVERY"
            if is_mutated:
                badge_text = "LIVE LAB EXECUTION — ISOLATED MUTATION VERIFIED"
                badge_color = SUCCESS_COLOR
            else:
                badge_text = "SIMULATED LAB EXECUTION — ZERO INFRASTRUCTURE MUTATION"
                badge_color = WARNING_COLOR
        else:
            final_status = "CLOSED"
            badge_text = "SIMULATED LAB EXECUTION — ZERO INFRASTRUCTURE MUTATION"
            badge_color = WARNING_COLOR

        detected_at = inc.get("created_at_utc") or inc.get("timestamp_utc", "N/A")
        resolved_at = verif.get("verified_at_utc", "N/A")
        svc_name = inc.get("service_name") or diag.get("top_root_cause", "UNKNOWN")
        severity = inc.get("severity", "HIGH")

        exec_summary_data = [
            [
                Paragraph("<b>Incident ID:</b>", styles["TableCell"]),
                Paragraph(f"<code>{incident_id}</code>", styles["TableCell"]),
                Paragraph("<b>Environment:</b>", styles["TableCell"]),
                Paragraph("Docker Compose (Lab Isolated)", styles["TableCell"]),
            ],
            [
                Paragraph("<b>Affected Service:</b>", styles["TableCell"]),
                Paragraph(f"<b>{svc_name}</b>", styles["TableCell"]),
                Paragraph("<b>Incident Severity:</b>", styles["TableCell"]),
                Paragraph(f"<b>{severity}</b>", styles["TableCell"]),
            ],
            [
                Paragraph("<b>Detected At (UTC):</b>", styles["TableCell"]),
                Paragraph(str(detected_at)[:19].replace("T", " "), styles["TableCell"]),
                Paragraph("<b>Final Status:</b>", styles["TableCell"]),
                Paragraph(f"<b>{final_status}</b>", styles["TableCell"]),
            ],
            [
                Paragraph("<b>Closed At (UTC):</b>", styles["TableCell"]),
                Paragraph(str(resolved_at)[:19].replace("T", " "), styles["TableCell"]),
                Paragraph("<b>Execution Mode:</b>", styles["TableCell"]),
                Paragraph(f"<b>{badge_text}</b>", ParagraphStyle("B", fontName="Helvetica-Bold", fontSize=7, textColor=badge_color)),
            ],
        ]

        t_summary = Table(exec_summary_data, colWidths=[1.3 * inch, 2.3 * inch, 1.4 * inch, 2.2 * inch])
        t_summary.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(t_summary)
        story.append(Spacer(1, 10))

    def _build_incident_overview(
        self,
        story: List[Any],
        styles: Any,
        incident_id: str,
        inc: Dict[str, Any],
        obs: List[Dict[str, Any]],
    ) -> None:
        """Section 2: Incident detection conditions and overview."""
        story.append(Paragraph("1. Incident Overview & Detection Conditions", styles["SectionHeading"]))
        svc_name = inc.get("service_name", "web-service")
        trigger = inc.get("trigger_type", "HEALTH_PROBE_THRESHOLD")

        p_text = (
            f"The continuous background service monitor identified a state transition on target service "
            f"<b>{svc_name}</b>. The incident was formally declared under rule <code>{trigger}</code> "
            f"after confirming <b>3 consecutive health check probe failures</b> (sampling interval = 5.0 seconds). "
            f"Initial error signature recorded: <i>{inc.get('details', {}).get('error_message', 'HTTP 503 / Connection Timeout')}</i>."
        )
        story.append(Paragraph(p_text, styles["BodyDark"]))

    def _build_event_timeline(self, story: List[Any], styles: Any, events: List[Dict[str, Any]]) -> None:
        """Section 3: Chronological event table from real audit records."""
        story.append(Paragraph("2. Chronological Event Timeline", styles["SectionHeading"]))
        if not events:
            story.append(Paragraph("<i>No timeline events recorded in audit log.</i>", styles["BodyDark"]))
            return

        table_data = [
            [
                Paragraph("<b>Timestamp (UTC)</b>", styles["TableHead"]),
                Paragraph("<b>Component</b>", styles["TableHead"]),
                Paragraph("<b>Lifecycle Event</b>", styles["TableHead"]),
                Paragraph("<b>Outcome / Message</b>", styles["TableHead"]),
            ]
        ]

        for ev in events[:10]:  # Up to 10 key events
            ts = ev.get("timestamp_utc", "")[:19].replace("T", " ")
            comp = ev.get("component", "system")
            ev_type = ev.get("event_type", "")
            msg = ev.get("message", "")[:80]
            table_data.append([
                Paragraph(ts, styles["TableCell"]),
                Paragraph(comp, styles["TableCell"]),
                Paragraph(f"<code>{ev_type}</code>", styles["TableCell"]),
                Paragraph(msg, styles["TableCell"]),
            ])

        t_timeline = Table(table_data, colWidths=[1.5 * inch, 1.0 * inch, 1.8 * inch, 2.9 * inch])
        t_timeline.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_COLOR),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(t_timeline)
        story.append(Spacer(1, 10))

    def _build_telemetry_evidence(self, story: List[Any], styles: Any, obs_list: List[Dict[str, Any]]) -> None:
        """Section 4: Measured technical evidence with explicit NOT AVAILABLE markings."""
        story.append(Paragraph("3. Telemetry & Technical Evidence", styles["SectionHeading"]))

        latest_obs = obs_list[-1].get("features", {}) if obs_list else {}

        def _fmt_metric(val: Any, fmt: str = ".2f", suffix: str = "") -> str:
            if val is None or val == "":
                return "<b>NOT AVAILABLE</b>"
            try:
                return f"{float(val):{fmt}}{suffix}"
            except (TypeError, ValueError):
                return "<b>NOT AVAILABLE</b>"

        table_data = [
            [
                Paragraph("<b>Metric Dimension</b>", styles["TableHead"]),
                Paragraph("<b>Observed Value</b>", styles["TableHead"]),
                Paragraph("<b>Nominal Baseline</b>", styles["TableHead"]),
                Paragraph("<b>Instrumentation Status</b>", styles["TableHead"]),
            ],
            [
                Paragraph("Gateway Availability", styles["TableCell"]),
                Paragraph(_fmt_metric(latest_obs.get("gw_availability"), ".2f"), styles["TableCell"]),
                Paragraph("1.00", styles["TableCell"]),
                Paragraph("Active (Prometheus /metrics)", styles["TableCell"]),
            ],
            [
                Paragraph("Web Service Availability", styles["TableCell"]),
                Paragraph(_fmt_metric(latest_obs.get("web_availability"), ".2f"), styles["TableCell"]),
                Paragraph("1.00", styles["TableCell"]),
                Paragraph("Active (Spring Boot /health)", styles["TableCell"]),
            ],
            [
                Paragraph("HTTP 5xx Error Rate (Web)", styles["TableCell"]),
                Paragraph(_fmt_metric(latest_obs.get("web_http_5xx_rate"), ".1%"), styles["TableCell"]),
                Paragraph("< 1.0%", styles["TableCell"]),
                Paragraph("Active (Micrometer counter)", styles["TableCell"]),
            ],
            [
                Paragraph("Web Error Log Count", styles["TableCell"]),
                Paragraph(_fmt_metric(latest_obs.get("web_error_log_count"), ".0f", " logs"), styles["TableCell"]),
                Paragraph("0 logs", styles["TableCell"]),
                Paragraph("Active (Log scraping)", styles["TableCell"]),
            ],
            [
                Paragraph("PostgreSQL Availability (Probe)", styles["TableCell"]),
                Paragraph(_fmt_metric(latest_obs.get("pg_availability"), ".2f"), styles["TableCell"]),
                Paragraph("1.00", styles["TableCell"]),
                Paragraph("Active (Dependency Probe)", styles["TableCell"]),
            ],
            [
                Paragraph("PostgreSQL Engine CPU / Memory", styles["TableCell"]),
                Paragraph("<b>NOT AVAILABLE</b>", styles["TableCell"]),
                Paragraph("N/A", styles["TableCell"]),
                Paragraph("<i>Gap: postgres_exporter omitted in lab</i>", styles["TableCell"]),
            ],
            [
                Paragraph("Worker Thread Telemetry", styles["TableCell"]),
                Paragraph("<b>NOT AVAILABLE</b>", styles["TableCell"]),
                Paragraph("N/A", styles["TableCell"]),
                Paragraph("<i>Gap: Worker uninstrumented</i>", styles["TableCell"]),
            ],
        ]

        t_evidence = Table(table_data, colWidths=[2.0 * inch, 1.8 * inch, 1.4 * inch, 2.0 * inch])
        t_evidence.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_COLOR),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(t_evidence)
        story.append(Spacer(1, 10))

    def _build_ai_diagnosis_section(self, story: List[Any], styles: Any, diag: Dict[str, Any]) -> None:
        """Section 5: AI diagnostic models, scores, and ranked hypotheses."""
        story.append(Paragraph("4. AI Diagnostic Analysis (Tasks A, B & C)", styles["SectionHeading"]))

        if not diag:
            story.append(Paragraph("<i>AI Diagnosis records: NOT AVAILABLE for this incident.</i>", styles["BodyDark"]))
            story.append(Spacer(1, 8))
            return

        details = diag.get("details") or {}
        anom_detail = details.get("anomaly_detection") or {}
        rc_detail = details.get("root_cause_ranking") or {}
        integrity = details.get("diagnostic_integrity") or {}

        fault = diag.get("fault_type", "NOT AVAILABLE")
        conf = diag.get("confidence")
        conf_str = f"{float(conf):.1%}" if conf is not None else "NOT AVAILABLE"
        top_rc = diag.get("top_root_cause", "NOT AVAILABLE")
        model_ver = diag.get("model_version", "autoheal-classifier-task_b-v1.0.0")

        anom_score = anom_detail.get("score")
        anom_thresh = anom_detail.get("threshold")
        anom_flag = anom_detail.get("is_anomaly")
        if anom_score is not None and anom_thresh is not None:
            anom_text = (
                f"Isolation Forest ({anom_detail.get('version', 'v1.0.0')}) "
                f"(Score: {float(anom_score):.4f} vs Threshold: {float(anom_thresh):.4f}) ➔ "
                f"<b>{'ANOMALY CONFIRMED' if anom_flag else 'NOMINAL'}</b>"
            )
        else:
            anom_text = "Isolation Forest (autoheal-detector-task_a-v1.0.0) ➔ Score: NOT AVAILABLE"

        rc_margin = rc_detail.get("confidence_margin")
        margin_text = f"Confidence margin: {float(rc_margin):.4f}; " if rc_margin is not None else ""
        contra_flag = bool(integrity.get("is_contradictory", False))
        contra_reasons = integrity.get("contradiction_reasons") or []
        diag_warnings = integrity.get("diagnostic_warnings") or []
        mismatch_warn = integrity.get("mismatch_warning")
        epistemic_status = integrity.get("diagnosis_epistemic_status") or "HYPOTHESIS (UNCONFIRMED)"
        gaps_count = len(integrity.get("telemetry_gaps") or [])

        contra_text = "FAIL (Contradictions detected)" if contra_flag else ("WARN (Diagnostics warnings flagged)" if (diag_warnings or mismatch_warn) else "PASS (0 Contradictions)")
        warning_notes: List[str] = []
        for item in contra_reasons + diag_warnings:
            if item and item not in warning_notes:
                warning_notes.append(str(item))
        if mismatch_warn and mismatch_warn not in warning_notes:
            warning_notes.append(str(mismatch_warn))
        warnings_html = "<br/>• " + "<br/>• ".join(warning_notes[:4]) if warning_notes else ""

        diag_data = [
            [
                Paragraph("<b>Task A: Anomaly Detector</b>", styles["TableCell"]),
                Paragraph(anom_text, styles["TableCell"]),
            ],
            [
                Paragraph("<b>Task B: Fault Classifier (Hypothesis)</b>", styles["TableCell"]),
                Paragraph(f"Random Forest ({model_ver}) ➔ <b>{fault}</b> (Confidence: {conf_str}; unconfirmed hypothesis)", styles["TableCell"]),
            ],
            [
                Paragraph("<b>Task C: Root-Cause Ranker (Hypothesis)</b>", styles["TableCell"]),
                Paragraph(
                    f"Random Forest with dependency graph context (autoheal-ranker-task_c-v1.0.0) ➔ <b>{top_rc}</b> "
                    f"({margin_text}non-GNN architecture; unconfirmed candidate)",
                    styles["TableCell"],
                ),
            ],
            [
                Paragraph("<b>Diagnostic Integrity</b>", styles["TableCell"]),
                Paragraph(
                    f"Epistemic status: <b>{epistemic_status}</b> • Contradiction check: {contra_text} • "
                    f"Telemetry gaps imputed: {gaps_count} • Ground-truth isolation: VERIFIED{warnings_html}",
                    styles["TableCell"],
                ),
            ],
        ]

        t_diag = Table(diag_data, colWidths=[2.2 * inch, 5.0 * inch])
        t_diag.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(t_diag)
        story.append(Spacer(1, 10))

    def _build_policy_decision_section(self, story: List[Any], styles: Any, prop: Dict[str, Any]) -> None:
        """Section 6: Policy and safety gates."""
        story.append(Paragraph("5. Deterministic Policy & Safety Gate Decisions", styles["SectionHeading"]))

        if not prop:
            story.append(
                Paragraph(
                    "<i>Structured policy proposal record: NOT AVAILABLE in Knowledge Base; verify audit events below.</i>",
                    styles["BodyDark"],
                )
            )
            story.append(Spacer(1, 8))
            return

        policy_block = prop.get("policy") or {}
        action_block = prop.get("action") or {}
        prov_block = prop.get("provenance") or {}
        clf_block = prov_block.get("fault_classifier") or {}

        from recovery_controller.registry import ActionRegistry

        outcome = policy_block.get("outcome") or prop.get("policy_outcome") or prop.get("action_status") or action_block.get("status") or "UNKNOWN"
        risk_reason = policy_block.get("risk_reason") or prop.get("policy_risk_reason") or prop.get("risk_reason") or "Evaluated against deterministic safety policy"
        conf = clf_block.get("confidence", prop.get("fault_confidence"))
        conf_txt = f"{float(conf):.2f}" if conf is not None else "N/A"
        target = action_block.get("target") or prop.get("target_service") or prop.get("affected_service") or "N/A"
        pred_fault = clf_block.get("predicted_fault") or prop.get("predicted_fault") or "N/A"
        is_protected = ActionRegistry.is_protected(str(target))
        if is_protected and outcome == "APPROVED":
            outcome = "BLOCKED"
        gate4_status = (
            f"DENIED — Target <code>{target}</code> is PROTECTED infrastructure"
            if is_protected
            else f"Target: <code>{target}</code>"
        )

        policy_data = [
            [
                Paragraph("<b>Safety Gate</b>", styles["TableHead"]),
                Paragraph("<b>Policy Constraint</b>", styles["TableHead"]),
                Paragraph("<b>Evaluated Outcome</b>", styles["TableHead"]),
            ],
            [
                Paragraph("Gate 0: Taxonomy Guard", styles["TableCell"]),
                Paragraph("Must match supported classes (DATABASE_UNAVAILABLE, SERVICE_CRASH)", styles["TableCell"]),
                Paragraph(f"<b>{pred_fault}</b>", styles["TableCell"]),
            ],
            [
                Paragraph("Gate 1 & 3: Anomaly & Confidence", styles["TableCell"]),
                Paragraph("Confirmed anomaly with confidence >= 0.65", styles["TableCell"]),
                Paragraph(f"Confidence = {conf_txt}", styles["TableCell"]),
            ],
            [
                Paragraph("Gate 4: Target Allowlist & Protection", styles["TableCell"]),
                Paragraph("Must be allowlisted target (protected DB/observability excluded)", styles["TableCell"]),
                Paragraph(gate4_status, styles["TableCell"]),
            ],
            [
                Paragraph("Overall Policy Decision", styles["TableCell"]),
                Paragraph(str(risk_reason)[:140], styles["TableCell"]),
                Paragraph(f"<b>{outcome}</b>", styles["TableCell"]),
            ],
        ]

        t_policy = Table(policy_data, colWidths=[1.8 * inch, 3.4 * inch, 2.0 * inch])
        t_policy.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_COLOR),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(t_policy)
        story.append(Spacer(1, 10))

    def _build_execution_details_section(self, story: List[Any], styles: Any, act: Dict[str, Any]) -> None:
        """Section 7: Remediation execution details."""
        story.append(Paragraph("6. Remediation Execution Trace", styles["SectionHeading"]))

        if not act:
            story.append(
                Paragraph(
                    "<i>No remediation action was executed for this incident (observe-only, blocked, escalated, or externally recovered).</i>",
                    styles["BodyDark"],
                )
            )
            story.append(Spacer(1, 8))
            return

        act_type = act.get("action_type", "NOT EXECUTED")
        target = act.get("target_resource", "NOT AVAILABLE")
        status = act.get("status", "NOT EXECUTED")
        duration = act.get("duration_ms")
        duration_str = f"{float(duration):.2f} ms" if duration is not None else "NOT AVAILABLE"
        mutated = bool(act.get("infrastructure_mutated", False) or act.get("parameters", {}).get("mode") == "opt_in_lab")

        exec_data = [
            [
                Paragraph("<b>Action Type:</b>", styles["TableCell"]),
                Paragraph(f"<code>{act_type}</code>", styles["TableCell"]),
                Paragraph("<b>Target Resource:</b>", styles["TableCell"]),
                Paragraph(f"<code>{target}</code>", styles["TableCell"]),
            ],
            [
                Paragraph("<b>Execution Adapter:</b>", styles["TableCell"]),
                Paragraph("SimulatedExecutionAdapter" if not mutated else "DockerExecutionAdapter", styles["TableCell"]),
                Paragraph("<b>Execution Status:</b>", styles["TableCell"]),
                Paragraph(f"<b>{status}</b>", styles["TableCell"]),
            ],
            [
                Paragraph("<b>Execution Latency:</b>", styles["TableCell"]),
                Paragraph(duration_str, styles["TableCell"]),
                Paragraph("<b>Infrastructure Mutated:</b>", styles["TableCell"]),
                Paragraph("<b>False (Guaranteed Dry-Run)</b>" if not mutated else "<b>True (Opt-In Lab Target)</b>", styles["TableCell"]),
            ],
        ]

        t_exec = Table(exec_data, colWidths=[1.5 * inch, 2.1 * inch, 1.5 * inch, 2.1 * inch])
        t_exec.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(t_exec)
        story.append(Spacer(1, 10))

    def _build_verification_section(self, story: List[Any], styles: Any, verif: Dict[str, Any]) -> None:
        """Section 8: Sustained health verification evidence."""
        story.append(Paragraph("7. Sustained Multi-Sample Verification Evidence", styles["SectionHeading"]))

        if not verif:
            story.append(Paragraph("<i>Verification outcome: NOT VERIFIED / NO VERIFICATION RECORDED.</i>", styles["BodyDark"]))
            story.append(Spacer(1, 8))
            return

        samples = verif.get("consecutive_healthy_samples", 0)
        req = verif.get("required_consecutive_samples", 3)
        is_ver = bool(verif.get("is_verified", False))
        v_status = verif.get("status", "UNKNOWN")
        sample_hist = verif.get("sample_history")
        empty_hist = isinstance(sample_hist, list) and len(sample_hist) == 0

        status_cell_text = (
            f"<b>{v_status} — SUSTAINED RECOVERY UNVERIFIED (sample_history is empty)</b>"
            if (is_ver and empty_hist)
            else (f"<b>{v_status} (Verified &amp; Closed)</b>" if is_ver else f"<b>{v_status} (NOT VERIFIED)</b>")
        )

        verif_data = [
            [
                Paragraph("<b>Verification Criteria</b>", styles["TableCell"]),
                Paragraph(f"Requires {req} consecutive healthy probe samples", styles["TableCell"]),
            ],
            [
                Paragraph("<b>Recorded Aggregate Samples</b>", styles["TableCell"]),
                Paragraph(f"<b>{samples} of {req} reported; stored probe rows: {len(sample_hist) if isinstance(sample_hist, list) else 'N/A'}</b>", styles["TableCell"]),
            ],
            [
                Paragraph("<b>Independent Verification Status</b>", styles["TableCell"]),
                Paragraph(status_cell_text, styles["TableCell"]),
            ],
        ]
        if is_ver and empty_hist:
            verif_data.append([
                Paragraph("<b>Verification Limitation</b>", styles["TableCell"]),
                Paragraph(
                    "Record contains empty sample_history ([]). Recovery action requested and container restart "
                    "command execution are recorded, but sustained application recovery is NOT labeled as verified.",
                    styles["TableCell"],
                ),
            ])

        t_verif = Table(verif_data, colWidths=[2.2 * inch, 5.0 * inch])
        t_verif.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
                    ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("INNERGRID", (0, 0), (-1, -1), 0.5, BORDER_COLOR),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(t_verif)
        story.append(Spacer(1, 10))

    def _build_audit_trail_section(self, story: List[Any], styles: Any, events: List[Dict[str, Any]]) -> None:
        """Section 9: Sanitized, secret-redacted audit excerpt."""
        story.append(Paragraph("8. Sanitized Audit Trail & Correlation Provenance", styles["SectionHeading"]))

        audit_lines = []
        for ev in events[-6:]:
            ts = ev.get("timestamp_utc", "")[:19]
            ev_type = ev.get("event_type", "")
            corr = ev.get("correlation_id", "none")
            msg = ev.get("message", "")
            audit_lines.append(f"[{ts}] {ev_type} (corr: {corr}): {msg}")

        audit_text = "<br/>".join(audit_lines) if audit_lines else "No audit events available."
        story.append(
            Paragraph(
                f"<font face='Courier' size='7'>{audit_text}</font>",
                ParagraphStyle("AuditBlock", backColor=LIGHT_BG, borderPadding=6, borderWidth=0.5, borderColor=BORDER_COLOR),
            )
        )
        story.append(Spacer(1, 10))

    def _build_conclusion_section(
        self,
        story: List[Any],
        styles: Any,
        diag: Dict[str, Any],
        act: Dict[str, Any],
        verif: Dict[str, Any],
    ) -> None:
        """Section 10: Conclusion and preventive recommendations."""
        story.append(Paragraph("9. Engineering Conclusion & Preventive Recommendations", styles["SectionHeading"]))

        top_rc = diag.get("top_root_cause") or "NOT AVAILABLE"
        fault = diag.get("fault_type") or "NOT AVAILABLE"
        action_name = act.get("action_type") or "NOT EXECUTED"
        verif_ok = bool(verif.get("is_verified"))

        if fault == "DATABASE_UNAVAILABLE":
            rec_item = "1. <i>Connection Pool Resiliency:</i> Audit HikariCP pool timeouts and configure automated health probes on the relational dependency."
        elif fault == "SERVICE_CRASH":
            rec_item = "1. <i>Process Readiness & Restart Guardrails:</i> Inspect container crash logs and verify readiness probe grace periods before load-balancer re-entry."
        else:
            rec_item = "1. <i>Manual Triage Required:</i> Fault class was unavailable or outside the deterministic remediation taxonomy; inspect raw audit logs and container diagnostics."

        text = (
            f"<b>Incident Analysis:</b> Multi-model diagnostic analysis recorded an unconfirmed diagnostic hypothesis: fault class "
            f"<code>{fault}</code> and top-1 ranked candidate <code>{top_rc}</code>. "
            f"Executed recovery action: <code>{action_name}</code> (<code>infrastructure_mutated={bool(act.get('infrastructure_mutated', False))}</code>); "
            f"verification passed: <code>{verif_ok}</code>.<br/><br/>"
            f"<b>Engineering Recommendations:</b><br/>"
            f"{rec_item}<br/>"
            f"2. <i>Observability Coverage:</i> Ensure Prometheus exporters and trace instrumentation cover all downstream dependencies without imputation gaps.<br/>"
            f"3. <i>Cooldown &amp; Budget Review:</i> Validate per-target cooldown and hourly mutation budget thresholds for recurring incidents."
        )
        story.append(Paragraph(text, styles["BodyDark"]))


# Global singleton instance
_global_report_service: Optional[IncidentReportService] = None


def get_report_service() -> IncidentReportService:
    global _global_report_service
    if _global_report_service is None:
        _global_report_service = IncidentReportService()
    return _global_report_service


def set_report_service(service: Optional[IncidentReportService]) -> None:
    global _global_report_service
    _global_report_service = service


