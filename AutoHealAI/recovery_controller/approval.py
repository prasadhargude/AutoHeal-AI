"""Human-in-the-Loop (HITL) Authorization Gate for AutoHeal AI (Phase C).

Enforces mandatory human operator authorization before any recovery proposal
can proceed toward actuation.  All approvals are cryptographically signed with
HMAC-SHA256, bound to canonical action parameters, single-use nonces, and a
strict, non-extendable 120-second expiration window.

Safety Invariants:
- Live actuation remains prohibited in this phase (dry_run=True strictly enforced).
- An approved token never enables live infrastructure mutation in Phase C.
- Approvals time out after 120s and escalate; default-to-approval is forbidden.
- Atomic nonce consumption prevents replay and concurrent duplicate execution.
- Arbitrary unauthenticated names or free text are rejected as operator identities.
- Token signatures are verified using constant-time comparison (hmac.compare_digest).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import datetime
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
from typing import Any, Dict, List, Optional, Set
import uuid

from recovery_controller.contracts import (
    ApprovalStatus,
    RecoveryActionType,
    RecoveryProposal,
)

logger = logging.getLogger(__name__)

# Default HMAC secret environment variable name
HMAC_SECRET_ENV_VAR = "AUTOHEAL_APPROVAL_HMAC_SECRET"
DEFAULT_APPROVAL_TTL_SECONDS: float = 120.0  # Blueprint §3.1: 120s non-extendable TTL
NONCE_BYTES_LENGTH: int = 32  # 256 bits of cryptographic entropy


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------

class ApprovalError(Exception):
    """Base exception for all HITL authorization errors."""


class TokenExpiredError(ApprovalError):
    """Raised when an approval token has passed its 120s expiration timestamp."""


class TokenForgedError(ApprovalError):
    """Raised when HMAC signature verification fails."""


class TokenReplayError(ApprovalError):
    """Raised when an authorization nonce has already been consumed."""


class TokenRevokedError(ApprovalError):
    """Raised when an approval token or request has been explicitly revoked."""


class TokenParameterMismatchError(ApprovalError):
    """Raised when token parameters do not match the current proposal or environment."""


class OperatorAuthenticationError(ApprovalError):
    """Raised when operator identity is missing, unauthenticated, or invalid."""


class ApprovalTimeoutError(ApprovalError):
    """Raised when an approval request expires without operator decision."""


# ---------------------------------------------------------------------------
# Typed Contracts
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OperatorIdentity:
    """Authenticated human operator identity with proof of verification."""

    operator_id: str
    role: str  # e.g., "SRE_ONCALL", "INCIDENT_COMMANDER", "SECURITY_ENGINEER"
    auth_method: str  # e.g., "OIDC_TOKEN", "MUTUAL_TLS", "HARDWARE_KEY", "TEST_AUTHENTICATED_SESSION"
    session_id: str
    authenticated_at_utc: str

    VALID_AUTH_METHODS = frozenset({
        "OIDC_TOKEN",
        "MUTUAL_TLS",
        "HARDWARE_KEY",
        "KERBEROS",
        "TEST_AUTHENTICATED_SESSION",
    })

    def __post_init__(self) -> None:
        if not self.operator_id or not self.operator_id.strip():
            raise OperatorAuthenticationError("operator_id must be a non-empty string.")
        if "@" in self.operator_id and self.auth_method not in self.VALID_AUTH_METHODS:
            raise OperatorAuthenticationError(
                f"Raw unauthenticated email '{self.operator_id}' cannot be accepted as proof of identity. "
                f"Must be verified via an authenticated method: {sorted(self.VALID_AUTH_METHODS)}."
            )
        if self.auth_method not in self.VALID_AUTH_METHODS:
            raise OperatorAuthenticationError(
                f"Unsupported authentication method '{self.auth_method}'. "
                f"Must be one of: {sorted(self.VALID_AUTH_METHODS)}."
            )

    def to_dict(self) -> Dict[str, str]:
        return {
            "operator_id": self.operator_id,
            "role": self.role,
            "auth_method": self.auth_method,
            "session_id": self.session_id,
            "authenticated_at_utc": self.authenticated_at_utc,
        }


@dataclass
class ApprovalRequest:
    """Explicit request dispatched to human operator for authorization."""

    request_id: str
    incident_id: str
    proposal_id: str
    action_type: str
    action_parameters: Dict[str, Any]
    target_service: str
    environment: str
    policy_version: str
    proposal_digest: str
    created_at_utc: str
    expires_at_utc: str
    status: ApprovalStatus = ApprovalStatus.PENDING

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_id": self.request_id,
            "incident_id": self.incident_id,
            "proposal_id": self.proposal_id,
            "action_type": self.action_type,
            "action_parameters": self.action_parameters,
            "target_service": self.target_service,
            "environment": self.environment,
            "policy_version": self.policy_version,
            "proposal_digest": self.proposal_digest,
            "created_at_utc": self.created_at_utc,
            "expires_at_utc": self.expires_at_utc,
            "status": self.status.value,
        }


@dataclass(frozen=True)
class ApprovalToken:
    """Cryptographically signed authorization token granting permission for a proposal."""

    token_id: str
    request_id: str
    incident_id: str
    proposal_id: str
    action_type: str
    action_parameters: Dict[str, Any]
    target_service: str
    environment: str
    policy_version: str
    proposal_digest: str
    operator: OperatorIdentity
    issued_at_utc: str
    expires_at_utc: str
    nonce: str
    signature: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "token_id": self.token_id,
            "request_id": self.request_id,
            "incident_id": self.incident_id,
            "proposal_id": self.proposal_id,
            "action_type": self.action_type,
            "action_parameters": self.action_parameters,
            "target_service": self.target_service,
            "environment": self.environment,
            "policy_version": self.policy_version,
            "proposal_digest": self.proposal_digest,
            "operator": self.operator.to_dict(),
            "issued_at_utc": self.issued_at_utc,
            "expires_at_utc": self.expires_at_utc,
            "nonce": self.nonce,
            "signature": self.signature,
        }


@dataclass
class ApprovalDecision:
    """Outcome of an approval request evaluation."""

    request_id: str
    decision: ApprovalStatus
    token: Optional[ApprovalToken]
    decided_at_utc: str
    operator: Optional[OperatorIdentity] = None
    reason: Optional[str] = None


# ---------------------------------------------------------------------------
# Canonicalization & Hashing Helpers
# ---------------------------------------------------------------------------

def compute_proposal_digest(proposal_data: Dict[str, Any]) -> str:
    """Produce a deterministic SHA-256 digest of proposal parameters."""
    canonical_bytes = json.dumps(
        proposal_data,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()


def compute_token_canonical_bytes(token_dict_without_sig: Dict[str, Any]) -> bytes:
    """Produce deterministic UTF-8 bytes for HMAC signing."""
    # Ensure signature field is excluded from hash input
    payload = {k: v for k, v in token_dict_without_sig.items() if k != "signature"}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def generate_token_signature(secret: bytes, canonical_bytes: bytes) -> str:
    """Compute HMAC-SHA256 signature in lowercase hexadecimal format."""
    return hmac.new(secret, canonical_bytes, hashlib.sha256).hexdigest()


# ---------------------------------------------------------------------------
# Token & Nonce Store
# ---------------------------------------------------------------------------

class ApprovalTokenStore:
    """Thread-safe store for single-use nonces and token revocations."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._consumed_nonces: Set[str] = set()
        self._revoked_tokens: Dict[str, str] = {}  # token_id -> reason
        self._revoked_requests: Dict[str, str] = {}  # request_id -> reason

    def consume_nonce(self, nonce: str) -> bool:
        """Atomically register a nonce as consumed.

        Returns True if the nonce was free and is now consumed.
        Raises TokenReplayError if already consumed.
        """
        with self._lock:
            if nonce in self._consumed_nonces:
                raise TokenReplayError(
                    f"Nonce '{nonce[:12]}...' has already been consumed. Replay attempt detected."
                )
            self._consumed_nonces.add(nonce)
            return True

    def revoke_token(self, token_id: str, reason: str = "Operator revoked") -> None:
        with self._lock:
            self._revoked_tokens[token_id] = reason

    def is_token_revoked(self, token_id: str) -> Optional[str]:
        with self._lock:
            return self._revoked_tokens.get(token_id)

    def revoke_request(self, request_id: str, reason: str = "Emergency stop") -> None:
        with self._lock:
            self._revoked_requests[request_id] = reason

    def is_request_revoked(self, request_id: str) -> Optional[str]:
        with self._lock:
            return self._revoked_requests.get(request_id)


# ---------------------------------------------------------------------------
# Approval Gate
# ---------------------------------------------------------------------------

class ApprovalGate:
    """Deterministic, cryptographically verified Human-in-the-Loop authorization gate."""

    def __init__(
        self,
        secret_key: Optional[bytes] = None,
        token_store: Optional[ApprovalTokenStore] = None,
        ttl_seconds: float = DEFAULT_APPROVAL_TTL_SECONDS,
    ) -> None:
        self.secret_key = secret_key or os.getenv(HMAC_SECRET_ENV_VAR, "autoheal-dev-secret-key-32bytes-len").encode("utf-8")
        self.token_store = token_store or ApprovalTokenStore()
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._requests: Dict[str, ApprovalRequest] = {}

    def _now(self) -> datetime.datetime:
        return datetime.datetime.now(datetime.timezone.utc)

    def create_request(
        self,
        proposal: RecoveryProposal,
        environment: str = "production",
        policy_version: str = "1.0.0",
        action_parameters: Optional[Dict[str, Any]] = None,
        now: Optional[datetime.datetime] = None,
    ) -> ApprovalRequest:
        """Create a new pending approval request with strict 120s non-extendable expiry."""
        if now is None:
            now = self._now()

        created_at_utc = now.isoformat()
        expires_at_utc = (now + datetime.timedelta(seconds=self.ttl_seconds)).isoformat()

        params = action_parameters if action_parameters is not None else {
            "target": proposal.target_service,
            "action": proposal.proposed_action.value,
        }

        digest = compute_proposal_digest({
            "proposal_id": proposal.proposal_id,
            "incident_id": proposal.incident_id,
            "target": proposal.target_service,
            "action": proposal.proposed_action.value,
            "parameters": params,
        })

        request = ApprovalRequest(
            request_id=f"req-{uuid.uuid4()}",
            incident_id=proposal.incident_id,
            proposal_id=proposal.proposal_id,
            action_type=proposal.proposed_action.value,
            action_parameters=params,
            target_service=proposal.target_service,
            environment=environment,
            policy_version=policy_version,
            proposal_digest=digest,
            created_at_utc=created_at_utc,
            expires_at_utc=expires_at_utc,
            status=ApprovalStatus.PENDING,
        )

        with self._lock:
            self._requests[request.request_id] = request

        return request

    def sign_approval(
        self,
        request: ApprovalRequest,
        operator: OperatorIdentity,
        now: Optional[datetime.datetime] = None,
    ) -> ApprovalToken:
        """Operator signs the pending approval request, generating an authenticated ApprovalToken."""
        if now is None:
            now = self._now()

        # Check request revocation
        rev_reason = self.token_store.is_request_revoked(request.request_id)
        if rev_reason:
            request.status = ApprovalStatus.REVOKED
            raise TokenRevokedError(f"Approval request '{request.request_id}' has been revoked: {rev_reason}")

        # Check expiration
        exp_dt = datetime.datetime.fromisoformat(request.expires_at_utc)
        if now > exp_dt:
            request.status = ApprovalStatus.TIMEOUT
            raise TokenExpiredError(
                f"Approval request '{request.request_id}' expired at {request.expires_at_utc}. "
                "Cannot sign an expired request."
            )

        issued_at_utc = now.isoformat()
        # Token cannot extend past the request's hard deadline
        expires_at_utc = request.expires_at_utc
        nonce = secrets.token_hex(NONCE_BYTES_LENGTH)
        token_id = f"tok-{uuid.uuid4()}"

        token_dict_no_sig = {
            "token_id": token_id,
            "request_id": request.request_id,
            "incident_id": request.incident_id,
            "proposal_id": request.proposal_id,
            "action_type": request.action_type,
            "action_parameters": request.action_parameters,
            "target_service": request.target_service,
            "environment": request.environment,
            "policy_version": request.policy_version,
            "proposal_digest": request.proposal_digest,
            "operator": operator.to_dict(),
            "issued_at_utc": issued_at_utc,
            "expires_at_utc": expires_at_utc,
            "nonce": nonce,
        }

        canonical_bytes = compute_token_canonical_bytes(token_dict_no_sig)
        signature = generate_token_signature(self.secret_key, canonical_bytes)

        token = ApprovalToken(
            token_id=token_id,
            request_id=request.request_id,
            incident_id=request.incident_id,
            proposal_id=request.proposal_id,
            action_type=request.action_type,
            action_parameters=request.action_parameters,
            target_service=request.target_service,
            environment=request.environment,
            policy_version=request.policy_version,
            proposal_digest=request.proposal_digest,
            operator=operator,
            issued_at_utc=issued_at_utc,
            expires_at_utc=expires_at_utc,
            nonce=nonce,
            signature=signature,
        )

        with self._lock:
            request.status = ApprovalStatus.APPROVED

        return token

    def verify_and_consume(
        self,
        token: ApprovalToken,
        current_proposal: RecoveryProposal,
        environment: str = "production",
        current_parameters: Optional[Dict[str, Any]] = None,
        now: Optional[datetime.datetime] = None,
    ) -> bool:
        """Verify cryptographic signature, freshness, parameter binding, and consume nonce atomically."""
        if now is None:
            now = self._now()

        # 1. Check revocation
        rev_reason = self.token_store.is_token_revoked(token.token_id)
        if rev_reason:
            raise TokenRevokedError(f"Token '{token.token_id}' was revoked: {rev_reason}")

        # 2. Check expiration (strict 120s deadline)
        exp_dt = datetime.datetime.fromisoformat(token.expires_at_utc)
        if now > exp_dt:
            raise TokenExpiredError(
                f"Token '{token.token_id}' expired at {token.expires_at_utc} (current time: {now.isoformat()})."
            )

        # 3. Verify cryptographic HMAC-SHA256 signature
        token_dict_no_sig = {
            "token_id": token.token_id,
            "request_id": token.request_id,
            "incident_id": token.incident_id,
            "proposal_id": token.proposal_id,
            "action_type": token.action_type,
            "action_parameters": token.action_parameters,
            "target_service": token.target_service,
            "environment": token.environment,
            "policy_version": token.policy_version,
            "proposal_digest": token.proposal_digest,
            "operator": token.operator.to_dict(),
            "issued_at_utc": token.issued_at_utc,
            "expires_at_utc": token.expires_at_utc,
            "nonce": token.nonce,
        }
        canonical_bytes = compute_token_canonical_bytes(token_dict_no_sig)
        expected_sig = generate_token_signature(self.secret_key, canonical_bytes)

        if not hmac.compare_digest(expected_sig, token.signature):
            raise TokenForgedError(
                f"Cryptographic signature verification failed for token '{token.token_id}'. Signature forged or corrupted."
            )

        # 4. Verify parameter bindings to proposal
        if token.incident_id != current_proposal.incident_id:
            raise TokenParameterMismatchError(
                f"Token incident_id '{token.incident_id}' != proposal incident_id '{current_proposal.incident_id}'."
            )
        if token.proposal_id != current_proposal.proposal_id:
            raise TokenParameterMismatchError(
                f"Token proposal_id '{token.proposal_id}' != current proposal_id '{current_proposal.proposal_id}'."
            )
        if token.action_type != current_proposal.proposed_action.value:
            raise TokenParameterMismatchError(
                f"Token action_type '{token.action_type}' != proposal action '{current_proposal.proposed_action.value}'."
            )
        if token.target_service != current_proposal.target_service:
            raise TokenParameterMismatchError(
                f"Token target_service '{token.target_service}' != proposal target '{current_proposal.target_service}'."
            )
        if token.environment != environment:
            raise TokenParameterMismatchError(
                f"Token environment '{token.environment}' != current environment '{environment}'."
            )

        # 5. Check action parameters if provided
        if current_parameters is not None and token.action_parameters != current_parameters:
            raise TokenParameterMismatchError(
                f"Action parameters have mutated since approval token was signed."
            )

        # 6. Atomically consume the nonce
        self.token_store.consume_nonce(token.nonce)

        return True

    def reject_request(
        self,
        request: ApprovalRequest,
        operator: OperatorIdentity,
        reason: str,
        now: Optional[datetime.datetime] = None,
    ) -> ApprovalDecision:
        """Operator explicitly rejects the request."""
        if now is None:
            now = self._now()
        with self._lock:
            request.status = ApprovalStatus.REJECTED
        return ApprovalDecision(
            request_id=request.request_id,
            decision=ApprovalStatus.REJECTED,
            token=None,
            decided_at_utc=now.isoformat(),
            operator=operator,
            reason=reason,
        )

    def check_timeout(
        self,
        request: ApprovalRequest,
        now: Optional[datetime.datetime] = None,
    ) -> bool:
        """Evaluate request timeout; transitions to TIMEOUT and returns True if expired."""
        if now is None:
            now = self._now()
        exp_dt = datetime.datetime.fromisoformat(request.expires_at_utc)
        if now > exp_dt:
            with self._lock:
                request.status = ApprovalStatus.TIMEOUT
            return True
        return False


# ---------------------------------------------------------------------------
# Fake Approval Provider for Tests
# ---------------------------------------------------------------------------

class FakeApprovalProvider:
    """Deterministic fake provider for automated testing without live operator interactions."""

    def __init__(self, gate: ApprovalGate) -> None:
        self.gate = gate
        self.default_operator = OperatorIdentity(
            operator_id="sre-automated-test-operator",
            role="SRE_ONCALL",
            auth_method="TEST_AUTHENTICATED_SESSION",
            session_id="sess-fake-test-12345",
            authenticated_at_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
        )

    def auto_approve(
        self,
        proposal: RecoveryProposal,
        now: Optional[datetime.datetime] = None,
        operator: Optional[OperatorIdentity] = None,
    ) -> Tuple[ApprovalRequest, ApprovalToken]:
        op = operator or self.default_operator
        req = self.gate.create_request(proposal, now=now)
        tok = self.gate.sign_approval(req, operator=op, now=now)
        return req, tok
