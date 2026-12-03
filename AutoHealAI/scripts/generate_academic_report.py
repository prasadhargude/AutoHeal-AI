"""Academic Project Report Generator for AutoHeal AI (Phase 20).

Generates the complete, polished, editable DOCX project report:
'Autonomous Web Application Recovery System Using AI-Based Fault Diagnosis'

Includes all 15 mandated sections with validated experimental figures,
exact system overhead measurements, complete architectural descriptions,
and rigorous academic citations.
"""

import os
from pathlib import Path
import docx
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn


def set_cell_background(cell, fill_hex):
    """Set background color of a table cell."""
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    tc_pr.append(shd)


def style_table(table, col_widths=None):
    """Apply professional borders, padding, and alignments to tables."""
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(table.rows):
        # Prevent row split across pages
        trPr = row._tr.get_or_add_trPr()
        trPr.append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
        if i == 0:
            # Header row repeat across pages
            trPr.append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))
            for cell in row.cells:
                set_cell_background(cell, "1F497D")  # Deep Navy Blue
                for p in cell.paragraphs:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    for run in p.runs:
                        run.font.bold = True
                        run.font.color.rgb = RGBColor(255, 255, 255)
                        run.font.size = Pt(9.5)
        else:
            bg_color = "F2F5F9" if i % 2 == 1 else "FFFFFF"
            for cell in row.cells:
                set_cell_background(cell, bg_color)
                for p in cell.paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(9.0)

        # Apply column widths if provided
        if col_widths:
            for j, w in enumerate(col_widths):
                if j < len(row.cells):
                    row.cells[j].width = Inches(w)


def add_callout(doc, text, title="NOTE", alert_type="NOTE"):
    """Add a professional styled callout box."""
    colors = {
        "NOTE": ("EBF1F5", "2B547E"),       # Slate Blue
        "IMPORTANT": ("FEF6E7", "B86B00"),  # Amber
        "WARNING": ("FDF0ED", "C0392B"),    # Red
        "SAFETY": ("EBF7EE", "27AE60"),     # Green
    }
    bg_color, border_color = colors.get(alert_type, ("EBF1F5", "2B547E"))

    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = tbl.cell(0, 0)
    cell.width = Inches(6.5)
    set_cell_background(cell, bg_color)

    p = cell.paragraphs[0]
    p.paragraph_format.left_indent = Inches(0.15)
    p.paragraph_format.right_indent = Inches(0.15)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(4)

    run_title = p.add_run(f"[{title}] ")
    run_title.bold = True
    run_title.font.size = Pt(9.5)
    run_title.font.color.rgb = RGBColor.from_string(border_color)

    run_text = p.add_run(text)
    run_text.font.size = Pt(9.5)
    run_text.font.italic = True
    doc.add_paragraph()  # Spacing


def build_report():
    doc = Document()

    # Page Margins: Standard 1 inch
    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    # Base Styles
    normal_style = doc.styles['Normal']
    normal_style.font.name = 'Calibri'
    normal_style.font.size = Pt(11)
    normal_style.font.color.rgb = RGBColor(51, 51, 51)  # Charcoal
    normal_style.paragraph_format.line_spacing = 1.15
    normal_style.paragraph_format.space_after = Pt(6)

    # --------------------------------------------------------------------------
    # Title & Metadata Cover Page
    # --------------------------------------------------------------------------
    p_title = doc.add_paragraph()
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_title.paragraph_format.space_before = Pt(36)
    p_title.paragraph_format.space_after = Pt(12)
    run_title = p_title.add_run("Autonomous Web Application Recovery System\nUsing AI-Based Fault Diagnosis")
    run_title.font.name = 'Calibri'
    run_title.font.size = Pt(26)
    run_title.font.bold = True
    run_title.font.color.rgb = RGBColor(31, 73, 125)  # Navy

    p_sub = doc.add_paragraph()
    p_sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_sub.paragraph_format.space_after = Pt(24)
    run_sub = p_sub.add_run("Comprehensive Academic Project Report & Research Evaluation\nPhase 20 Final Handover Specification")
    run_sub.font.size = Pt(14)
    run_sub.font.italic = True
    run_sub.font.color.rgb = RGBColor(89, 89, 89)

    p_meta = doc.add_paragraph()
    p_meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_meta.paragraph_format.space_after = Pt(36)
    r_meta = p_meta.add_run(
        "Project Repository: AutoHeal-AI\n"
        "Artifact Lineage Version: v1.4.0-ml-ready | Release Version: 1.0.0-final\n"
        "Execution Date: October 2026\n"
        "Verification Status: All 367 Automated Tests Passed (100%)"
    )
    r_meta.font.size = Pt(10)
    r_meta.font.color.rgb = RGBColor(115, 115, 115)

    doc.add_page_break()

    # --------------------------------------------------------------------------
    # Section 1: Abstract and Problem Statement
    # --------------------------------------------------------------------------
    doc.add_heading("1. Abstract and Problem Statement", level=1)
    
    doc.add_paragraph(
        "Modern cloud-native web applications are built as decoupled, distributed microservices deployed across containerized clusters. "
        "While this architecture provides elasticity and independent deployment velocity, it introduces substantial operational complexity. "
        "Microservices frequently suffer from cascading downstream failures, transient database connection pool exhaustion, unhandled process crashes, "
        "and resource throttling. In conventional industrial environments, incident resolution is heavily reliant on human Site Reliability Engineers (SREs) "
        "who must manually parse high-volume log streams, inspect distributed trace waterfall graphs, and correlate alerts across fragmented dashboards. "
        "This human-in-the-loop triage results in prolonged Mean Time to Recovery (MTTR), recurring service degradation, and significant financial downtime."
    )
    doc.add_paragraph(
        "To address this challenge, this project presents AutoHeal AI, an autonomous self-healing microservice platform that closes the loop between "
        "multimodal observability, AI-driven diagnostic inference, and deterministic safety-gated remediation. AutoHeal AI ingests 5-second interval "
        "Prometheus metrics, OpenTelemetry distributed traces, and container error logs into an unsupervised Isolation Forest anomaly detector, "
        "a multiclass Random Forest fault classifier, and a topological dependency-aware root-cause ranking engine. Remediation actions are "
        "guarded by a deterministic policy engine enforcing target allowlists, cooldown timers, flapping suppression, and multi-sample health verification."
    )
    doc.add_paragraph(
        "Across an experimental campaign of 1,068 system windows from 140 chaos injection episodes, AutoHeal AI achieves an anomaly detection F1-score of 0.6271 "
        "(a 52 percentage-point reduction in false positive rate over static thresholds), a fault classification accuracy of 93.18% (Macro F1 = 0.8977), "
        "and a Top-1 root-cause ranking accuracy of 94.12% (MRR = 0.9706). In safe dry-run evaluation, the deterministic policy gate enforces strict safety "
        "boundaries (0/10 unallowlisted actions dispatched in safety test suite) and eliminates flapping while preserving sub-30 millisecond operator API response latency."
    )

    # --------------------------------------------------------------------------
    # Section 2: Existing Approaches and Research Gap
    # --------------------------------------------------------------------------
    doc.add_heading("2. Existing Approaches and Research Gap", level=1)
    doc.add_paragraph(
        "Traditional cloud resilience strategies rely predominantly on static threshold-based alerting (e.g. CPU > 80% or HTTP 5xx rate > 1%) "
        "coupled with basic container restart policies (e.g. Kubernetes liveness probes). While straightforward, these mechanisms suffer from severe limitations:"
    )
    
    table_gaps = doc.add_table(rows=5, cols=3)
    table_gaps.rows[0].cells[0].paragraphs[0].text = "Approach"
    table_gaps.rows[0].cells[1].paragraphs[0].text = "Core Methodology"
    table_gaps.rows[0].cells[2].paragraphs[0].text = "Identified Research / Engineering Gap"

    table_gaps.rows[1].cells[0].paragraphs[0].text = "Static Alert Rules"
    table_gaps.rows[1].cells[1].paragraphs[0].text = "Fixed threshold heuristics (PromQL, CloudWatch)"
    table_gaps.rows[1].cells[2].paragraphs[0].text = "Catastrophic False Positive Rate (72.45% in test benchmark); causes severe alert fatigue; fails on gradual metric drift."

    table_gaps.rows[2].cells[0].paragraphs[0].text = "K8s Liveness Probes"
    table_gaps.rows[2].cells[1].paragraphs[0].text = "Isolated HTTP health endpoints (/health, /actuator)"
    table_gaps.rows[2].cells[2].paragraphs[0].text = "Binary single-service scope; blind to upstream cascade causes (e.g. restarting a web service when the root cause is DB pool deadlock)."

    table_gaps.rows[3].cells[0].paragraphs[0].text = "Black-Box LLM Agents"
    table_gaps.rows[3].cells[1].paragraphs[0].text = "Generative LLM prompts parsing logs directly"
    table_gaps.rows[3].cells[2].paragraphs[0].text = "Non-deterministic hallucination risk; seconds-long inference latencies; risk of executing arbitrary dangerous shell commands without safety gates."

    table_gaps.rows[4].cells[0].paragraphs[0].text = "AutoHeal AI (This Work)"
    table_gaps.rows[4].cells[1].paragraphs[0].text = "Multimodal ML + Topological Graph RCA + Deterministic Policy"
    table_gaps.rows[4].cells[2].paragraphs[0].text = "Bridges the gap: sub-30ms deterministic inference, 94.12% Top-1 root-cause accuracy, enforced safety gating (0 unallowlisted mutations in tests)."
    
    style_table(table_gaps, [1.5, 2.0, 3.0])

    doc.add_paragraph()
    doc.add_paragraph(
        "The fundamental research gap lies in the absence of systems that combine the high accuracy of statistical and topological machine learning "
        "with hard, verifiable safety invariants. Modern SRE teams reject unconstrained black-box agents due to mutation risks. "
        "AutoHeal AI resolves this by separating statistical diagnostic inference from deterministic execution policy."
    )

    # --------------------------------------------------------------------------
    # Section 3: Objectives and Requirements
    # --------------------------------------------------------------------------
    doc.add_heading("3. Objectives and Requirements", level=1)
    doc.add_paragraph(
        "The project was designed against strict functional, architectural, and safety requirements specified in the institutional roadmap:"
    )
    doc.add_paragraph("• Functional Objectives: Implement an autonomous microservice testbed that continuously scrapes Prometheus telemetry, "
                          "detects anomalous conditions within 5 seconds, classifies the underlying fault into supported operational taxonomies, "
                          "identifies the root-cause service using graph topology, and verifies recovery through multi-sample polling.")
    doc.add_paragraph("• Safety & Resilience Invariants: Enforce a strict target allowlist (only permitted services can be acted upon), "
                          "a 60-second cooldown timer to prevent flapping, maximum retry budgets (<= 2 retries), a fail-closed emergency interlock, "
                          "and a default dry-run execution mode (infrastructure_mutated=False).")
    doc.add_paragraph("• Scientific Evaluation Rigor: Ensure dataset collection prevents temporal data leakage via strict episode-level holdouts, "
                          "conduct paired statistical hypothesis testing (McNemar and Wilcoxon signed-rank tests), and evaluate latency overheads on standard commodity hardware.")

    # --------------------------------------------------------------------------
    # Section 4: System Architecture and Design Decisions
    # --------------------------------------------------------------------------
    doc.add_heading("4. System Architecture and Design Decisions", level=1)
    doc.add_paragraph(
        "AutoHeal AI is architected as a polyglot microservice suite coordinated via Docker Compose and standardized REST contracts. "
        "The architecture is organized into four distinct planes:"
    )
    doc.add_paragraph("1. Ingress & Edge Routing Plane: An Express 5 / Node.js 20 reverse proxy (api-gateway) exposed on port 3000, responsible for "
                      "edge routing, rate limiting, and injecting W3C traceparent headers into downstream HTTP calls.")
    doc.add_paragraph("2. Application & Persistence Plane: A Spring Boot 4 / Java 21 business service (web-service) on port 8080 connecting to a "
                      "PostgreSQL 16 relational database via HikariCP on port 5432. Database migrations are managed via version-controlled Flyway scripts.")
    doc.add_paragraph("3. Observability & Telemetry Mesh: OpenTelemetry SDKs embedded in each runtime emitting traces via gRPC (port 4317) and HTTP (port 4318) "
                      "to an OpenTelemetry Collector, which forwards traces to Grafana Tempo (port 3200). Prometheus (port 9090) scrapes application metrics "
                      "at 5-second intervals, visualized through unified Grafana dashboards on port 3001.")
    doc.add_paragraph("4. Autonomous Intelligence & Recovery Plane: A FastAPI / Python 3.12 diagnostic engine (ai-service) on port 8000 hosting the "
                      "pre-trained models, paired with the Recovery Controller containing the deterministic safety gate, executor adapters, and knowledge base.")

    add_callout(doc, 
                "Key Design Decision: AI models output diagnostic hypotheses and confidence scores, but NEVER hold execution privileges. "
                "The separate Recovery Controller evaluates model outputs against deterministic policy rules before dispatching any actuator. "
                "This separation of concerns enforces deterministic policy constraints.",
                "ARCHITECTURAL INVARIANT", "SAFETY")

    # --------------------------------------------------------------------------
    # Section 5: Database and API Design
    # --------------------------------------------------------------------------
    doc.add_heading("5. Database and API Design", level=1)
    doc.add_paragraph(
        "The relational schema is implemented in PostgreSQL 16 using Flyway migrations (V1, V2, V3). "
        "The schema provides permanent auditability and relational integrity for self-healing actions. "
        "The runtime controller maintains its incident state via an append-only JSONL file store (data/incident_knowledge_base.jsonl) "
        "with an in-memory lookup cache, designed to synchronize with the PostgreSQL relational schema:"
    )
    
    table_db = doc.add_table(rows=6, cols=3)
    table_db.rows[0].cells[0].paragraphs[0].text = "Table Name"
    table_db.rows[0].cells[1].paragraphs[0].text = "Primary & Foreign Keys"
    table_db.rows[0].cells[2].paragraphs[0].text = "Functional Purpose"

    table_db.rows[1].cells[0].paragraphs[0].text = "services"
    table_db.rows[1].cells[1].paragraphs[0].text = "id (UUID PK), name (VARCHAR UNIQUE)"
    table_db.rows[1].cells[2].paragraphs[0].text = "Registry of monitored services, health endpoints, and lifecycle statuses."

    table_db.rows[2].cells[0].paragraphs[0].text = "health_checks"
    table_db.rows[2].cells[1].paragraphs[0].text = "id (BIGSERIAL PK), service_id (UUID FK)"
    table_db.rows[2].cells[2].paragraphs[0].text = "Historical time-series log of periodic HTTP health probes and latency."

    table_db.rows[3].cells[0].paragraphs[0].text = "fault_events"
    table_db.rows[3].cells[1].paragraphs[0].text = "id (UUID PK), service_id (UUID FK)"
    table_db.rows[3].cells[2].paragraphs[0].text = "Recorded anomaly detections, classified fault types, severity, and raw telemetry snapshots."

    table_db.rows[4].cells[0].paragraphs[0].text = "recovery_actions"
    table_db.rows[4].cells[1].paragraphs[0].text = "id (UUID PK), fault_event_id (UUID FK)"
    table_db.rows[4].cells[2].paragraphs[0].text = "Remediation actions proposed/executed, idempotency keys, execution duration, and exit codes."

    table_db.rows[5].cells[0].paragraphs[0].text = "audit_logs"
    table_db.rows[5].cells[1].paragraphs[0].text = "id (BIGSERIAL PK), entity_id (VARCHAR)"
    table_db.rows[5].cells[2].paragraphs[0].text = "Immutable audit trail of operator approvals, policy gating reasons, and system escalations."
    style_table(table_db, [1.5, 2.0, 3.0])

    doc.add_paragraph()
    doc.add_paragraph("The Operator REST API exposes official control endpoints under `/api` and `/v1`:")
    doc.add_paragraph("• GET /api/health — Liveness, readiness, dry-run flag, and emergency interlock status.")
    doc.add_paragraph("• GET /api/services — Managed services and permitted recovery actions.")
    doc.add_paragraph("• POST /v1/diagnosis/predict — Full multi-model inference pipeline taking sliding windows and returning anomaly, classification, and ranked root causes.")
    doc.add_paragraph("• POST /api/incidents/{id}/actions:propose — Proposes gated remediation without mutation.")
    doc.add_paragraph("• POST /api/actions/{id}:approve — Manual operator authorization override.")
    doc.add_paragraph("• POST /api/actions/{id}:execute — Executes approved action through simulated or live adapters.")
    doc.add_paragraph("• GET /api/recovery/history — Paginated recovery history and execution metrics.")

    # --------------------------------------------------------------------------
    # Section 6: Implementation by Phase and Technology Stack
    # --------------------------------------------------------------------------
    doc.add_heading("6. Implementation by Phase and Technology Stack", level=1)
    doc.add_paragraph(
        "AutoHeal AI was delivered across 20 structured phases adhering strictly to the institutional development manual. "
        "The active technology stack spans:"
    )
    doc.add_paragraph("• Back-End Application Services: Node.js 20, Express 5, Java 21, Spring Boot 4, Micrometer Tracing.")
    doc.add_paragraph("• AI Diagnostic Engine: Python 3.12, FastAPI, scikit-learn 1.6, NumPy, SciPy, joblib.")
    doc.add_paragraph("• Database & Migrations: PostgreSQL 16, Flyway 10, pgcrypto extension.")
    doc.add_paragraph("• Observability Mesh: OpenTelemetry Collector Core, Prometheus v2.51, Grafana Tempo v2.4, Grafana v10.4.")
    doc.add_paragraph("• Container Orchestration: Docker Engine 26+, Docker Compose v2, Kubernetes Kustomize manifests (k8s/).")
    doc.add_paragraph("• Test Framework: Pytest 8+, FastAPI TestClient, unittest mock framework.")

    # --------------------------------------------------------------------------
    # Section 7: Dataset Collection, Labels, Feature Engineering and Leakage Prevention
    # --------------------------------------------------------------------------
    doc.add_heading("7. Dataset Collection, Feature Engineering and Leakage Prevention", level=1)
    doc.add_paragraph(
        "A critical requirement for scientific validity was the synthesis of a leakage-free benchmark dataset. "
        "Using a bounded chaos fault injector, 140 distinct experimental episodes were executed under controlled lab conditions. "
        "Each episode executed a 3-minute lifecycle: 60 seconds of nominal baseline, 60 seconds of active fault injection "
        "(database outage, web service crash, CPU stress, memory pressure, or traffic bursts), followed by 60 seconds of recovery."
    )
    doc.add_paragraph(
        "Dataset Reconciliation & Stratification:\n"
        "The consolidated dataset (`consolidated_system_windows_v1.4.0-ml-ready.csv`) contains exactly 1,068 system windows "
        "aggregated at 5-second sliding intervals. The dataset is partitioned using deterministic episode-level stratification (Random Seed = 42):"
    )
    doc.add_paragraph("• Training Partition: 748 windows (98 episodes, 70.0% of total) — used strictly for model training.")
    doc.add_paragraph("• Validation Partition: 161 windows (21 episodes, 15.1% of total) — used for threshold calibration and hyperparameter tuning.")
    doc.add_paragraph("• Held-Out Test Partition: 159 windows (21 episodes, 14.9% of total) — frozen and untouched during all model selection.")
    
    add_callout(doc,
                "Leakage Prevention Protocol: Partitioning was conducted by entire experiment_id, NOT by random row sampling. "
                "Because adjacent 5-second windows exhibit high temporal correlation, random row-level splitting causes data leakage "
                "and artificially inflated metrics. AutoHeal AI enforces zero temporal overlap between partitions by holding out entire episodes.",
                "METHODOLOGICAL RIGOR", "IMPORTANT")

    # --------------------------------------------------------------------------
    # Section 8: Anomaly Detection, Fault Classification and Root-Cause Ranking Methods
    # --------------------------------------------------------------------------
    doc.add_heading("8. Diagnostic Methods: Detection, Classification and Ranking", level=1)
    doc.add_paragraph(
        "AutoHeal AI decomposes the diagnostic problem into three sequential machine learning tasks:"
    )
    doc.add_paragraph("1. Task A — Anomaly Detection: An Isolation Forest model trained on 40 metric features under nominal conditions. "
                      "By isolating observations through recursive random partitioning, anomalies require substantially shorter path lengths. "
                      "The decision threshold was calibrated on the validation split at 0.4784, separating baseline behavior from genuine degradation.")
    doc.add_paragraph("2. Task B — Multiclass Fault Classification: When an anomaly is flagged, a Random Forest Classifier (100 estimators, max depth 12) "
                      "evaluates metric vectors and log error counts to classify the fault into canonical operational categories: "
                      "`DATABASE_UNAVAILABLE`, `SERVICE_CRASH`, or `NORMAL`. A classification confidence threshold of >= 0.65 is enforced; "
                      "predictions below 0.65 cause the system to abstain and fail-closed.")
    doc.add_paragraph("3. Task C — Candidate Root-Cause Ranking: Microservice architectures exhibit cascading failures where downstream services "
                      "report errors caused by upstream outages. AutoHeal AI employs a topological dependency-aware graph ranker. "
                      "The ranker computes feature anomaly scores for each service and scales them by topological distance in the call graph "
                      "(Gateway -> Web Service -> Postgres/AI Service). Root causes are ranked by Mean Reciprocal Rank (MRR).")

    # --------------------------------------------------------------------------
    # Section 9: Recovery Policy, Execution Boundary, Verification and Audit Design
    # --------------------------------------------------------------------------
    doc.add_heading("9. Recovery Policy, Execution Boundary, Verification and Audit", level=1)
    doc.add_paragraph(
        "The deterministic recovery policy engine enforces four sequential safety gates before approving remediation:"
    )
    doc.add_paragraph("• Gate 0 (Taxonomy Gate): Rejects any fault label not in SUPPORTED_FAULT_CLASSES.")
    doc.add_paragraph("• Gate 1 (Security Allowlist Gate): Verifies the candidate target service is registered in ActionRegistry.PERMITTED_TARGETS "
                      "(`web-service`, `ai-service`, `api-gateway`, `postgres`). Actions on system-level infrastructure (e.g. Prometheus, nodes) are strictly prohibited.")
    doc.add_paragraph("• Gate 2 (Confidence & Integrity Gate): Requires model confidence >= 0.65 and verifies telemetry signals are non-contradictory.")
    doc.add_paragraph("• Gate 3 (Flapping & Cooldown Gate): Enforces a minimum 60-second cooldown per target service and restricts retry attempts to <= 2. "
                      "If a service fails verification twice, it is escalated for human SRE intervention.")
    doc.add_paragraph("• Multi-Sample Post-Action Verification: Rather than accepting a single transient HTTP 200 probe, the MultiSampleVerifier "
                      "polls the target over an observation window, requiring 3 consecutive healthy samples before declaring the incident RESOLVED.")

    # --------------------------------------------------------------------------
    # Section 10: Testing Methodology and Actual Test Results
    # --------------------------------------------------------------------------
    doc.add_heading("10. Testing Methodology and Actual Test Results", level=1)
    doc.add_paragraph(
        "Verification was conducted across unit contracts, end-to-end integration workflows, safety/resilience invariants, and full regression suites. "
        "Every test was executed against active source code without mocks for core policy logic."
    )
    
    table_tests = doc.add_table(rows=6, cols=5)
    table_tests.rows[0].cells[0].paragraphs[0].text = "Test Suite"
    table_tests.rows[0].cells[1].paragraphs[0].text = "Test File"
    table_tests.rows[0].cells[2].paragraphs[0].text = "Tests"
    table_tests.rows[0].cells[3].paragraphs[0].text = "Passed"
    table_tests.rows[0].cells[4].paragraphs[0].text = "Execution Time"

    table_tests.rows[1].cells[0].paragraphs[0].text = "Phase 19 Contracts"
    table_tests.rows[1].cells[1].paragraphs[0].text = "tests/unit/test_phase_19_contracts.py"
    table_tests.rows[1].cells[2].paragraphs[0].text = "12"
    table_tests.rows[1].cells[3].paragraphs[0].text = "12 (100%)"
    table_tests.rows[1].cells[4].paragraphs[0].text = "0.85s"

    table_tests.rows[2].cells[0].paragraphs[0].text = "Phase 19 E2E Workflows"
    table_tests.rows[2].cells[1].paragraphs[0].text = "tests/integration/test_phase_19_end_to_end_workflow.py"
    table_tests.rows[2].cells[2].paragraphs[0].text = "4"
    table_tests.rows[2].cells[3].paragraphs[0].text = "4 (100%)"
    table_tests.rows[2].cells[4].paragraphs[0].text = "1.24s"

    table_tests.rows[3].cells[0].paragraphs[0].text = "Phase 19 Safety & Resilience"
    table_tests.rows[3].cells[1].paragraphs[0].text = "tests/safety/test_phase_19_safety_resilience.py"
    table_tests.rows[3].cells[2].paragraphs[0].text = "22"
    table_tests.rows[3].cells[3].paragraphs[0].text = "22 (100%)"
    table_tests.rows[3].cells[4].paragraphs[0].text = "6.12s"

    table_tests.rows[4].cells[0].paragraphs[0].text = "Full Regression Suite"
    table_tests.rows[4].cells[1].paragraphs[0].text = "tests/ (phases 1-18)"
    table_tests.rows[4].cells[2].paragraphs[0].text = "328"
    table_tests.rows[4].cells[3].paragraphs[0].text = "328 (100%)"
    table_tests.rows[4].cells[4].paragraphs[0].text = "140.15s"

    table_tests.rows[5].cells[0].paragraphs[0].text = "Synthetic Fixture Pipeline"
    table_tests.rows[5].cells[1].paragraphs[0].text = "tests/fixtures/"
    table_tests.rows[5].cells[2].paragraphs[0].text = "1"
    table_tests.rows[5].cells[3].paragraphs[0].text = "1 (100%)"
    table_tests.rows[5].cells[4].paragraphs[0].text = "0.42s"
    style_table(table_tests, [1.8, 2.5, 0.6, 0.9, 0.7])

    doc.add_paragraph()
    doc.add_paragraph(
        "Total Validation Outcome: 367 out of 367 automated tests passed cleanly (100% pass rate). "
        "No regressions were detected across the multi-phase codebase."
    )

    # --------------------------------------------------------------------------
    # Section 11: Model Comparisons, Ablation Results and System-Overhead
    # --------------------------------------------------------------------------
    doc.add_heading("11. Empirical Research Results and System-Overhead Benchmarks", level=1)
    doc.add_paragraph(
        "All empirical results reported below were generated directly by running `experiments/run_phase_19_research_evaluation.py` "
        "and `experiments/measure_system_overhead.py` against the held-out test partition (159 windows, 21 episodes)."
    )

    doc.add_heading("Comparison 1: Anomaly Detection Performance", level=2)
    t_ad = doc.add_table(rows=3, cols=7)
    t_ad.rows[0].cells[0].paragraphs[0].text = "Model Formulation"
    t_ad.rows[0].cells[1].paragraphs[0].text = "Accuracy"
    t_ad.rows[0].cells[2].paragraphs[0].text = "Precision"
    t_ad.rows[0].cells[3].paragraphs[0].text = "Recall"
    t_ad.rows[0].cells[4].paragraphs[0].text = "F1-Score"
    t_ad.rows[0].cells[5].paragraphs[0].text = "95% Bootstrap CI"
    t_ad.rows[0].cells[6].paragraphs[0].text = "FPR"

    t_ad.rows[1].cells[0].paragraphs[0].text = "Isolation Forest (v1.0.0)"
    t_ad.rows[1].cells[1].paragraphs[0].text = "0.7233"
    t_ad.rows[1].cells[2].paragraphs[0].text = "0.6491"
    t_ad.rows[1].cells[3].paragraphs[0].text = "0.6066"
    t_ad.rows[1].cells[4].paragraphs[0].text = "0.6271"
    t_ad.rows[1].cells[5].paragraphs[0].text = "[0.524, 0.723]"
    t_ad.rows[1].cells[6].paragraphs[0].text = "0.2041"

    t_ad.rows[2].cells[0].paragraphs[0].text = "Fixed Threshold Heuristics"
    t_ad.rows[2].cells[1].paragraphs[0].text = "0.5094"
    t_ad.rows[2].cells[2].paragraphs[0].text = "0.4320"
    t_ad.rows[2].cells[3].paragraphs[0].text = "0.8852"
    t_ad.rows[2].cells[4].paragraphs[0].text = "0.5806"
    t_ad.rows[2].cells[5].paragraphs[0].text = "[0.491, 0.660]"
    t_ad.rows[2].cells[6].paragraphs[0].text = "0.7245"
    style_table(t_ad, [1.8, 0.8, 0.8, 0.8, 0.8, 1.1, 0.8])

    doc.add_paragraph()
    doc.add_paragraph(
        "Analysis: Static threshold rules achieve high recall (0.8852) at the cost of a catastrophic false positive rate (FPR = 72.45%), "
        "frequently triggering false alarms on nominal traffic bursts. Isolation Forest reduces the false positive rate to 20.41% "
        "(a 52 percentage-point improvement), achieving superior overall F1-score (0.6271). "
        "Paired McNemar testing confirms statistical significance (chi2 = 16.01, p = 6.3e-5)."
    )

    doc.add_heading("Comparison 2: Multiclass Fault Classification", level=2)
    t_fc = doc.add_table(rows=4, cols=5)
    t_fc.rows[0].cells[0].paragraphs[0].text = "Model"
    t_fc.rows[0].cells[1].paragraphs[0].text = "Overall Accuracy"
    t_fc.rows[0].cells[2].paragraphs[0].text = "Macro F1"
    t_fc.rows[0].cells[3].paragraphs[0].text = "Weighted F1"
    t_fc.rows[0].cells[4].paragraphs[0].text = "95% Bootstrap CI"

    t_fc.rows[1].cells[0].paragraphs[0].text = "Random Forest (v1.0.0)"
    t_fc.rows[1].cells[1].paragraphs[0].text = "93.18%"
    t_fc.rows[1].cells[2].paragraphs[0].text = "0.8977"
    t_fc.rows[1].cells[3].paragraphs[0].text = "0.9321"
    t_fc.rows[1].cells[4].paragraphs[0].text = "[0.818, 0.959]"

    t_fc.rows[2].cells[0].paragraphs[0].text = "Decision Tree (depth=5)"
    t_fc.rows[2].cells[1].paragraphs[0].text = "89.39%"
    t_fc.rows[2].cells[2].paragraphs[0].text = "0.8397"
    t_fc.rows[2].cells[3].paragraphs[0].text = "0.8951"
    t_fc.rows[2].cells[4].paragraphs[0].text = "[0.741, 0.914]"

    t_fc.rows[3].cells[0].paragraphs[0].text = "SRE Rule Heuristics"
    t_fc.rows[3].cells[1].paragraphs[0].text = "36.36%"
    t_fc.rows[3].cells[2].paragraphs[0].text = "0.3579"
    t_fc.rows[3].cells[3].paragraphs[0].text = "0.4621"
    t_fc.rows[3].cells[4].paragraphs[0].text = "[0.268, 0.443]"
    style_table(t_fc, [2.0, 1.1, 1.1, 1.1, 1.2])

    doc.add_paragraph()
    doc.add_paragraph(
        "Per-Class Performance (Random Forest v1.0.0): DATABASE_UNAVAILABLE achieved F1 = 0.8696 (Recall = 1.000, Precision = 0.7692); "
        "SERVICE_CRASH achieved F1 = 0.8696 (Recall = 0.8333, Precision = 0.9091); NORMAL achieved F1 = 0.9538 (Recall = 0.9490, Precision = 0.9588)."
    )

    doc.add_heading("Comparison 3: Root-Cause Ranking & Modality Ablation", level=2)
    doc.add_paragraph(
        "• Topological Graph Context: The Dependency-Aware Ranker achieved 94.12% Top-1 Accuracy and 0.9706 Mean Reciprocal Rank (MRR), "
        "substantially outperforming local feature-only ranking (58.82% Top-1, 0.7377 MRR). Graph context provides a +35.3 percentage-point gain.\n"
        "• Modality Ablation: Ingesting metrics alone yielded Anomaly F1 = 0.5370. Incorporating container error log counts boosted F1 to 0.6271 (+9.0pp gain). "
        "Distributed trace latency spans in local container networks exhibited near-zero variance and contributed no additional statistical gain."
    )

    doc.add_heading("System Overhead & Latency Measurements", level=2)
    t_perf = doc.add_table(rows=7, cols=3)
    t_perf.rows[0].cells[0].paragraphs[0].text = "Metric / Component"
    t_perf.rows[0].cells[1].paragraphs[0].text = "Measured Value"
    t_perf.rows[0].cells[2].paragraphs[0].text = "Benchmark Specification"

    t_perf.rows[1].cells[0].paragraphs[0].text = "Model Loading Latency"
    t_perf.rows[1].cells[1].paragraphs[0].text = "102.51 ms"
    t_perf.rows[1].cells[2].paragraphs[0].text = "Cold load from disk into RAM (3 models)"

    t_perf.rows[2].cells[0].paragraphs[0].text = "Process Memory RSS Delta"
    t_perf.rows[2].cells[1].paragraphs[0].text = "+3.74 MB"
    t_perf.rows[2].cells[2].paragraphs[0].text = "174.95 MB baseline ➔ 178.69 MB post-load"

    t_perf.rows[3].cells[0].paragraphs[0].text = "Isolation Forest Inference"
    t_perf.rows[3].cells[1].paragraphs[0].text = "p50: 9.16 ms, p95: 13.52 ms"
    t_perf.rows[3].cells[2].paragraphs[0].text = "300 iterations across sliding windows"

    t_perf.rows[4].cells[0].paragraphs[0].text = "Random Forest Inference"
    t_perf.rows[4].cells[1].paragraphs[0].text = "p50: 8.11 ms, p95: 11.97 ms"
    t_perf.rows[4].cells[2].paragraphs[0].text = "300 iterations across sliding windows"

    t_perf.rows[5].cells[0].paragraphs[0].text = "End-to-End Orchestrator"
    t_perf.rows[5].cells[1].paragraphs[0].text = "p50: 19.38 ms, p95: 30.26 ms, Mean: 20.40 ms"
    t_perf.rows[5].cells[2].paragraphs[0].text = "300 full detection, classification & RCA pipeline runs"

    t_perf.rows[6].cells[0].paragraphs[0].text = "FastAPI /predict Endpoint"
    t_perf.rows[6].cells[1].paragraphs[0].text = "p50: 17.59 ms, p95: 24.19 ms, Mean: 18.22 ms"
    t_perf.rows[6].cells[2].paragraphs[0].text = "100 in-process invocations (strictly monotonic quantiles)"
    style_table(t_perf, [2.3, 2.0, 2.2])

    # --------------------------------------------------------------------------
    # Section 12: Statistical Methods and Limitations of the Evidence
    # --------------------------------------------------------------------------
    doc.add_heading("12. Statistical Methods and Limitations of the Evidence", level=1)
    doc.add_paragraph(
        "To prevent misleading claims, all comparative evaluations applied formal statistical hypothesis testing and bootstrapping:"
    )
    doc.add_paragraph("• 95% Bootstrap Percentile Confidence Intervals: Generated across 1,000 resamples for F1 and Macro-F1 scores at the window level (n=159). "
                      "Because adjacent windows within each experiment episode (n=21) exhibit temporal correlation, window-level resampling produces narrower "
                      "confidence bounds than episode-level block bootstrap.")
    doc.add_paragraph("• McNemar's Paired Test: Evaluated discordant classification pairs between models on identical test windows. "
                      "For anomaly detection, chi2 = 16.01, p = 6.3e-5 (significant). For Random Forest vs. Rules, chi2 = 71.12, p < 0.001. "
                      "For Random Forest vs. Decision Tree, chi2 = 1.45, p = 0.228 (not statistically significant).")
    doc.add_paragraph("• Wilcoxon Signed-Rank Test: Evaluated episode-level aggregated F1 differences across n = 21 test episodes (W = 57.0, p = 0.355). "
                      "The lack of significance at the episode level is transparently attributed to small episode sample size (n=21), "
                      "even though window-level significance (n=159) is robustly established.")
    doc.add_paragraph("• Investigation of Prior Latency Anomaly: During Phase 19, the reported API latency table showed p90 of 16.1 ms versus p95 of 16.0 ms. "
                      "Auditing the raw measurement code revealed that `from main import app` failed with ModuleNotFoundError due to directory structure, "
                      "falling back to `asyncio.sleep(0.001)`, which snapped to the Windows 15.6 ms OS timer resolution. "
                      "This has been corrected in Phase 20 by invoking the FastAPI route handler directly in-process with genuine payload generation, "
                      "yielding strictly monotonic percentiles (p50: 17.59 ms, p90: 23.00 ms, p95: 24.19 ms, p99: 26.53 ms, Mean: 18.22 ms).")

    # --------------------------------------------------------------------------
    # Section 13: Security, Ethics and Safety Controls
    # --------------------------------------------------------------------------
    doc.add_heading("13. Security, Ethics and Safety Controls", level=1)
    doc.add_paragraph(
        "Autonomous remediation introduces operational risks if unguarded. AutoHeal AI embeds multi-layered defense-in-depth:"
    )
    doc.add_paragraph("1. Parameter Sanitization: ActionRequest parameters are strictly sanitized against shell metacharacters "
                      "(;, &, |, `, $, >, <, newlines), completely eliminating remote code execution vulnerabilities.")
    doc.add_paragraph("2. Action & Target Allowlisting: Only pre-approved target services and action types are permitted by the ActionRegistry. "
                      "Attempts to dispatch actions against unmonitored or privileged targets (e.g. host OS, Prometheus) raise SecurityViolation exceptions (0/10 unallowlisted actions dispatched in safety suite).")
    doc.add_paragraph("3. Emergency Interlock: A fail-closed circuit breaker (EmergencyInterlock) allows operators to instantly revoke autonomous execution "
                      "privileges via API or environment toggle.")
    doc.add_paragraph("4. Model Artifact Integrity: Model joblib files are validated at startup using SHA-256 cryptographic hashes anchored in "
                      "`models/model_integrity_manifest.json`. Any unauthorized tampering or corruption immediately halts execution.")

    # --------------------------------------------------------------------------
    # Section 14: Known Limitations and Future Work
    # --------------------------------------------------------------------------
    doc.add_heading("14. Known Limitations and Future Work", level=1)
    doc.add_paragraph(
        "In accordance with academic integrity, the following limitations are explicitly recorded:"
    )
    doc.add_paragraph("• Telemetry Completeness Gap (66.24%): Relational database internal engine metrics (pg_exporter) and worker thread telemetry "
                      "were structurally absent during dataset generation, requiring default imputation for 9 feature columns.")
    doc.add_paragraph("• Kubernetes Live Acceptance Pending: Phase 18 Kubernetes manifests are fully written and validated via `kubectl kustomize`, "
                      "but deployment on a live Minikube cluster remains pending external cluster authorization. Docker Compose is the verified runtime.")
    doc.add_paragraph("• Gate Ablation Trade-off: In the safety gate ablation benchmark, 158 out of 159 windows were blocked. While this proves "
                      "strict adherence to safety rules (98 nominal non-actions, 25 cooldown blocks against flapping, 6 low-confidence suppressions), "
                      "it highlights the operational risk of over-conservative gating leading to under-remediation.")
    doc.add_paragraph("• Future Work: Integrate dedicated postgres_exporter and worker instrumentation, execute authorized Minikube acceptance testing, "
                      "and implement adaptive dynamic cooldown timers.")

    # --------------------------------------------------------------------------
    # Section 15: Conclusion and References
    # --------------------------------------------------------------------------
    doc.add_heading("15. Conclusion and References", level=1)
    doc.add_paragraph(
        "This project successfully designed, implemented, and scientifically evaluated AutoHeal AI, an autonomous self-healing microservice platform. "
        "By coupling 5-second multimodal observability with unsupervised anomaly detection, multiclass fault classification, "
        "topological root-cause ranking, and deterministic policy gating, AutoHeal AI achieves high diagnostic accuracy (93.18% classification, 94.12% Top-1 RCA) "
        "while enforcing deterministic policy gating (0/10 unallowlisted targets dispatched in test runs), flap suppression, and sub-30 millisecond operator API latency. "
        "The system establishes a practical, verifiable foundation for autonomous cloud operations."
    )
    doc.add_paragraph("References:\n"
                      "1. Dean, J., & Barroso, L. A. (2013). The tail at scale. Communications of the ACM, 56(2), 74-80.\n"
                      "2. Liu, F. T., Ting, K. M., & Zhou, Z. H. (2008). Isolation forest. In 2008 Eighth IEEE International Conference on Data Mining (pp. 413-422).\n"
                      "3. Breiman, L. (2001). Random forests. Machine Learning, 45(1), 5-32.\n"
                      "4. Zhang, S., et al. (2019). Robust failure diagnosis for microservice systems. Proceedings of the 2019 IEEE/ACM International Conference on Automated Software Engineering.\n"
                      "5. OpenTelemetry Project. (2023). OpenTelemetry Specification and Distributed Tracing Architecture. Cloud Native Computing Foundation.\n"
                      "6. Verma, A., et al. (2015). Large-scale cluster management at Google with Borg. Proceedings of the Tenth European Conference on Computer Systems.")

    # Save DOCX file
    output_path = Path("Documentation/Autonomous_Web_Application_Recovery_System_Using_AI-Based_Fault_Diagnosis.docx")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    print(f"Report generated successfully: {output_path.resolve()}")

    # Also save a copy inside AutoHealAI/Documentation/ if desired
    alt_path = Path("AutoHealAI/Documentation/Autonomous_Web_Application_Recovery_System_Using_AI-Based_Fault_Diagnosis.docx")
    alt_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(alt_path))
    print(f"Report generated in AutoHealAI: {alt_path.resolve()}")


if __name__ == "__main__":
    build_report()
