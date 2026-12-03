"""Fault Scenario Registry and Taxonomy Definitions.

Maintains the authoritative catalogue of all supported, experimental,
and blocked fault scenarios, including their preconditions, bounds, and adapters.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional
from pydantic import BaseModel, Field
from fault_injector.core.config import ExperimentConfig, FaultType


class ScenarioDefinition(BaseModel):
    """Metadata describing a recognized fault scenario in the taxonomy."""

    scenario_id: str
    fault_type: FaultType
    title: str
    description: str
    allowed_targets: List[str]
    default_duration_seconds: float = 20.0
    max_duration_seconds: float = 60.0
    status: str = "SUPPORTED"  # SUPPORTED, EXPERIMENTAL, BLOCKED
    status_reason: Optional[str] = None
    expected_root_cause_service: str
    expected_affected_services: List[str] = Field(default_factory=list)
    adapter_class_name: str


class ScenarioRegistry:
    """Singleton registry holding all scenario definitions."""

    def __init__(self) -> None:
        self._definitions: Dict[str, ScenarioDefinition] = {}

    def register(self, definition: ScenarioDefinition) -> None:
        self._definitions[definition.scenario_id] = definition

    def get(self, scenario_id: str) -> Optional[ScenarioDefinition]:
        return self._definitions.get(scenario_id)

    def list_all(self) -> List[ScenarioDefinition]:
        return list(self._definitions.values())


# Global registry initialized with the AutoHeal AI fault taxonomy
registry = ScenarioRegistry()

# 1. Service Crash — Web Service
registry.register(ScenarioDefinition(
    scenario_id="SCN_SVC_CRASH_WEB",
    fault_type=FaultType.SERVICE_CRASH,
    title="Spring Boot Web Service Outage",
    description="Simulates unavailability of the Spring Boot backend service via controlled graceful Docker container stop and restart.",
    allowed_targets=["web-service"],
    default_duration_seconds=20.0,
    max_duration_seconds=60.0,
    status="SUPPORTED",
    expected_root_cause_service="web-service",
    expected_affected_services=["api-gateway", "web-service"],
    adapter_class_name="ServiceCrashAdapter",
))

# 2. Service Crash — AI Service
registry.register(ScenarioDefinition(
    scenario_id="SCN_SVC_CRASH_AI",
    fault_type=FaultType.SERVICE_CRASH,
    title="FastAPI AI Diagnostic Service Outage",
    description="Simulates unavailability of the FastAPI AI service via controlled graceful Docker container stop and restart.",
    allowed_targets=["ai-service"],
    default_duration_seconds=20.0,
    max_duration_seconds=60.0,
    status="SUPPORTED",
    expected_root_cause_service="ai-service",
    expected_affected_services=["api-gateway", "ai-service"],
    adapter_class_name="ServiceCrashAdapter",
))

# 3. CPU Overload
registry.register(ScenarioDefinition(
    scenario_id="SCN_CPU_STRESS",
    fault_type=FaultType.CPU_OVERLOAD,
    title="Controlled Bounded CPU Stress",
    description="Spawns an isolated, bounded worker container with hard CPU limits to generate measurable host/container CPU pressure.",
    allowed_targets=["dedicated-worker"],
    default_duration_seconds=25.0,
    max_duration_seconds=60.0,
    status="SUPPORTED",
    expected_root_cause_service="dedicated-worker",
    expected_affected_services=["dedicated-worker"],
    adapter_class_name="CpuStressAdapter",
))

# 4. Memory Pressure
registry.register(ScenarioDefinition(
    scenario_id="SCN_MEM_PRESSURE",
    fault_type=FaultType.MEMORY_PRESSURE,
    title="Controlled Bounded Memory Pressure",
    description="Allocates bounded memory within a constrained worker container without exceeding safe host headroom or triggering OS swap.",
    allowed_targets=["dedicated-worker"],
    default_duration_seconds=25.0,
    max_duration_seconds=60.0,
    status="SUPPORTED",
    expected_root_cause_service="dedicated-worker",
    expected_affected_services=["dedicated-worker"],
    adapter_class_name="MemoryPressureAdapter",
))

# 5. Database Outage
registry.register(ScenarioDefinition(
    scenario_id="SCN_DB_OUTAGE",
    fault_type=FaultType.DATABASE_UNAVAILABLE,
    title="PostgreSQL Database Availability Fault",
    description="Interrupts PostgreSQL availability under strict duration bounds while preserving volumes and independent host logging.",
    allowed_targets=["postgres"],
    default_duration_seconds=15.0,
    max_duration_seconds=30.0,
    status="SUPPORTED",
    expected_root_cause_service="postgres",
    expected_affected_services=["postgres", "web-service"],
    adapter_class_name="DatabaseOutageAdapter",
))

# 6. Traffic Burst / Overload
registry.register(ScenarioDefinition(
    scenario_id="SCN_TRAFFIC_BURST",
    fault_type=FaultType.TRAFFIC_OVERLOAD,
    title="Controlled Local HTTP Traffic Load",
    description="Generates bounded concurrent HTTP requests to allowlisted local gateway routes to measure latency degradation.",
    allowed_targets=["api-gateway"],
    default_duration_seconds=20.0,
    max_duration_seconds=45.0,
    status="SUPPORTED",
    expected_root_cause_service="api-gateway",
    expected_affected_services=["api-gateway", "web-service"],
    adapter_class_name="TrafficLoadAdapter",
))

# 7. Normal Baseline Observational Control
registry.register(ScenarioDefinition(
    scenario_id="SCN_NORMAL_BASELINE",
    fault_type=FaultType.NONE,
    title="Healthy Observational Baseline Control",
    description="Observational control episode with zero fault injection, measuring nominal healthy Golden Signals under background traffic.",
    allowed_targets=["api-gateway"],
    default_duration_seconds=30.0,
    max_duration_seconds=60.0,
    status="SUPPORTED",
    expected_root_cause_service="NONE",
    expected_affected_services=[],
    adapter_class_name="BaselineAdapter",
))

# 8. Network Latency (Blocked / Needs dedicated proxy)
registry.register(ScenarioDefinition(
    scenario_id="SCN_NET_DELAY",
    fault_type=FaultType.NETWORK_LATENCY,
    title="Network Latency and Packet Loss",
    description="Requires dedicated network proxy (e.g. Toxiproxy) to inject deterministic latency without unreviewed host privilege escalation.",
    allowed_targets=["api-gateway"],
    default_duration_seconds=15.0,
    max_duration_seconds=30.0,
    status="BLOCKED",
    status_reason="Requires isolated network proxy adapter; raw tc on host bridge disallowed by safety policy.",
    expected_root_cause_service="network",
    expected_affected_services=["api-gateway"],
    adapter_class_name="NetworkLatencyAdapter",
))

# 9. Bad Deployment
registry.register(ScenarioDefinition(
    scenario_id="SCN_BAD_DEPLOY",
    fault_type=FaultType.BAD_DEPLOYMENT,
    title="Known-Bad Configuration Deployment",
    description="Applies a temporary, non-destructive configuration override that introduces an invalid port or downstream URL.",
    allowed_targets=["web-service"],
    default_duration_seconds=20.0,
    max_duration_seconds=45.0,
    status="EXPERIMENTAL",
    status_reason="Requires isolated temporary compose override fixture.",
    expected_root_cause_service="web-service",
    expected_affected_services=["api-gateway", "web-service"],
    adapter_class_name="BadDeploymentAdapter",
))
