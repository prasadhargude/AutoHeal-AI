"""AutoHeal AI Recovery Controller Package (Phase 6.1: Foundation & Dry-Run).

Auditable, safety-first autonomous recovery controller operating strictly
in dry-run mode, consuming Phase 5 ML diagnostic models.
"""

from recovery_controller.contracts import (
    ActionRequest,
    ActionResult,
    IncidentLifecycleState,
    IncidentStateMachine,
    IllegalLifecycleTransitionError,
    RecoveryActionType,
    RecoveryActionStatus,
    RecoveryProposal,
    ApprovalStatus,
    VerificationOutcome,
    VerificationStatus,
)
from recovery_controller.registry import ActionRegistry, RegistrySecurityViolation
from recovery_controller.orchestrator import ModelOrchestrator, IncidentInferenceSummary
from recovery_controller.intake import IncidentCorrelator, IncidentContext
from recovery_controller.policy import RecoveryPolicyEngine, PolicyEvaluationResult
from recovery_controller.executor import (
    DryRunActionExecutor,
    DryRunExecutionResult,
    DryRunPhaseViolationError,
    ShadowModeActuatorViolationError,
    ExecutionAdapter,
    SimulatedExecutionAdapter,
    DockerExecutionAdapter,
    RecoveryExecutor,
)
from recovery_controller.k8s_adapter import KubernetesExecutionAdapter
from recovery_controller.verification import (
    RecoveryVerifier,
    VerificationEvaluationResult,
)
from recovery_controller.knowledge_base import (
    KnowledgeRecordType,
    KnowledgeBaseRecord,
    IncidentKnowledgeBase,
)
from recovery_controller.audit import RecoveryAuditLogger, LedgerIntegrityError
from recovery_controller.budget import (
    RecoveryBudgetGuard,
    InMemoryBudgetStore,
    SqliteBudgetStore,
    RecoveryOperationLock,
    CooldownActiveError,
    BudgetExhaustedError,
    LockAcquisitionError,
    StorageError,
)
from recovery_controller.approval import (
    ApprovalGate,
    ApprovalRequest,
    ApprovalToken,
    OperatorIdentity,
    ApprovalDecision,
    ApprovalTokenStore,
    FakeApprovalProvider,
    ApprovalError,
    TokenExpiredError,
    TokenForgedError,
    TokenReplayError,
    TokenRevokedError,
    TokenParameterMismatchError,
    OperatorAuthenticationError,
    ApprovalTimeoutError,
)
from recovery_controller.snapshot import (
    PreActionSnapshot,
    SnapshotManager,
    validate_snapshot,
    SnapshotError,
    SnapshotValidationError,
)
from recovery_controller.rollback import (
    RollbackCoordinator,
    RollbackExecutionResult,
    ActionRollbackSpec,
    ROLLBACK_FEASIBILITY_MATRIX,
    evaluate_blast_radius,
    BlastRadiusEvaluation,
)
from recovery_controller.health_probe import (
    LivenessProber,
    FakeLivenessProber,
    HealthProbeStatus,
    HealthProbeType,
    HealthProbeEvaluationResult,
    ServiceEndpointConfig,
    DEFAULT_ENDPOINT_CONFIGS,
    DatabaseReadinessState,
)
from recovery_controller.controller import RecoveryController, IncidentReport
from recovery_controller.telemetry_adapter import PrometheusTelemetryAdapter, TelemetrySnapshot
from recovery_controller.shadow_runner import ShadowRunner
from recovery_controller.diagnosis_client import DiagnosisClient

__all__ = [
    "DiagnosisClient",
    "IncidentLifecycleState",
    "IncidentStateMachine",
    "IllegalLifecycleTransitionError",
    "RecoveryActionType",
    "RecoveryActionStatus",
    "RecoveryProposal",
    "ApprovalStatus",
    "ActionRegistry",
    "RegistrySecurityViolation",
    "ModelOrchestrator",
    "IncidentInferenceSummary",
    "IncidentCorrelator",
    "IncidentContext",
    "RecoveryPolicyEngine",
    "PolicyEvaluationResult",
    "DryRunActionExecutor",
    "DryRunExecutionResult",
    "DryRunPhaseViolationError",
    "ShadowModeActuatorViolationError",
    "RecoveryVerifier",
    "VerificationEvaluationResult",
    "RecoveryAuditLogger",
    "LedgerIntegrityError",
    "RecoveryBudgetGuard",
    "InMemoryBudgetStore",
    "SqliteBudgetStore",
    "RecoveryOperationLock",
    "CooldownActiveError",
    "BudgetExhaustedError",
    "LockAcquisitionError",
    "StorageError",
    "ApprovalGate",
    "ApprovalRequest",
    "ApprovalToken",
    "OperatorIdentity",
    "ApprovalDecision",
    "ApprovalTokenStore",
    "FakeApprovalProvider",
    "ApprovalError",
    "TokenExpiredError",
    "TokenForgedError",
    "TokenReplayError",
    "TokenRevokedError",
    "TokenParameterMismatchError",
    "OperatorAuthenticationError",
    "ApprovalTimeoutError",
    "PreActionSnapshot",
    "SnapshotManager",
    "validate_snapshot",
    "SnapshotError",
    "SnapshotValidationError",
    "RollbackCoordinator",
    "RollbackExecutionResult",
    "ActionRollbackSpec",
    "ROLLBACK_FEASIBILITY_MATRIX",
    "evaluate_blast_radius",
    "BlastRadiusEvaluation",
    "LivenessProber",
    "FakeLivenessProber",
    "HealthProbeStatus",
    "HealthProbeType",
    "HealthProbeEvaluationResult",
    "ServiceEndpointConfig",
    "DEFAULT_ENDPOINT_CONFIGS",
    "DatabaseReadinessState",
    "RecoveryController",
    "IncidentReport",
    "PrometheusTelemetryAdapter",
    "TelemetrySnapshot",
    "ShadowRunner",
    "ActionRequest",
    "ActionResult",
    "VerificationStatus",
    "VerificationOutcome",
    "ExecutionAdapter",
    "SimulatedExecutionAdapter",
    "DockerExecutionAdapter",
    "KubernetesExecutionAdapter",
    "RecoveryExecutor",
    "KnowledgeRecordType",
    "KnowledgeBaseRecord",
    "IncidentKnowledgeBase",
]
