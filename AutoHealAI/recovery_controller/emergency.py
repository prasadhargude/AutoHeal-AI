"""Emergency Interlock Module for AutoHeal AI Recovery Controller.

Implements the two documented emergency-stop mechanisms for Phase A:
  1. Filesystem sentinel: ``run/RECOVERY_EMERGENCY_DISABLE``
  2. Environment variable: ``AUTOHEAL_RECOVERY_ENABLED=false`` (or unset)

Design principles:
- Fail closed: any error during interlock evaluation DISABLES recovery.
- Read-only: this module never modifies state; it only reads it.
- Testable: sentinel path is injectable; tests never touch the real sentinel.
- Orthogonal to dry_run / shadow_mode guards, which remain independently enforced.

Phase A scope:
  The dynamic HTTP kill-switch endpoint is NOT implemented in Phase A.
  It requires a separate authentication and authorization review (Phase C).

Semantic distinction (per audit finding P0-02):
  An emergency stop terminates controller decision-making and suppresses
  pending recovery proposals.  It does NOT and cannot cancel Docker daemon
  operations already accepted by the daemon; SIGKILL on the controller process
  terminates the Python process only, not in-flight external service calls.
  This limitation is documented here and must appear in operational runbooks.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Canonical sentinel path (resolved relative to repo root at call time).
# Tests inject a temporary path via EmergencyInterlock(sentinel_path=...).
# ---------------------------------------------------------------------------
_DEFAULT_SENTINEL_RELATIVE = Path("run") / "RECOVERY_EMERGENCY_DISABLE"

# ---------------------------------------------------------------------------
# Environment variable name (exact, case-sensitive).
# ---------------------------------------------------------------------------
ENV_VAR_NAME = "AUTOHEAL_RECOVERY_ENABLED"

# ---------------------------------------------------------------------------
# Values accepted as explicitly "true" — anything else is treated as disabled.
# ---------------------------------------------------------------------------
_TRUE_VALUES = frozenset({"true", "1", "yes"})


class EmergencyStopError(RuntimeError):
    """Raised when an emergency interlock blocks recovery progression.

    Catching code must transition the relevant incident state machine(s) to
    ESCALATED or EMERGENCY_ABORTED and write an audit record.  It must NOT
    silently swallow this exception and proceed with actuation.
    """

    def __init__(self, reason: str, source: str) -> None:
        self.source = source  # "SENTINEL" | "ENV_VAR"
        super().__init__(f"[EmergencyStop/{source}] {reason}")


class EmergencyInterlock:
    """Stateless emergency-interlock checker.

    Instantiate once per controller; inject ``sentinel_path`` and/or
    ``env_var_name`` only in tests.

    Usage::

        interlock = EmergencyInterlock(repo_root=Path("."))
        # Before every recovery decision:
        interlock.check()          # raises EmergencyStopError if stopped

    Recovery is DISABLED when:
    - The filesystem sentinel file exists, OR
    - ``AUTOHEAL_RECOVERY_ENABLED`` is absent from the environment, OR
    - ``AUTOHEAL_RECOVERY_ENABLED`` is set to any value other than
      ``"true"``, ``"1"``, or ``"yes"`` (case-insensitive).

    Recovery is ENABLED only when:
    - The sentinel file does NOT exist, AND
    - ``AUTOHEAL_RECOVERY_ENABLED`` is explicitly set to an accepted true value.
    """

    def __init__(
        self,
        repo_root: Optional[Path] = None,
        sentinel_path: Optional[Path] = None,
        env_var_name: str = ENV_VAR_NAME,
    ) -> None:
        """
        Parameters
        ----------
        repo_root:
            Repository root used to resolve the default sentinel path.
            Ignored when ``sentinel_path`` is supplied explicitly.
        sentinel_path:
            Explicit sentinel path; used in tests to point at a temporary
            directory.  Never supply the production sentinel path in tests.
        env_var_name:
            Name of the environment variable to check.  Override only in tests.
        """
        if sentinel_path is not None:
            self._sentinel_path = Path(sentinel_path)
        else:
            root = Path(repo_root) if repo_root else Path(".")
            self._sentinel_path = root / _DEFAULT_SENTINEL_RELATIVE
        self._env_var_name = env_var_name

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def check(self) -> None:
        """Check all interlock conditions.

        Raises
        ------
        EmergencyStopError
            If any interlock condition is active.  The caller is responsible for
            transitioning incident state machines and writing an audit record.
        RuntimeError
            If the interlock state cannot be determined safely (fail-closed).
        """
        self._check_env_var()
        self._check_sentinel()

    @property
    def sentinel_path(self) -> Path:
        """Return the resolved sentinel path (read-only, for audit logging)."""
        return self._sentinel_path

    @property
    def env_var_name(self) -> str:
        """Return the environment variable name being checked."""
        return self._env_var_name

    def is_recovery_enabled(self) -> bool:
        """Return True only if ALL interlocks are clear.

        Does not raise; logs warnings.  Use ``check()`` at enforcement points.
        """
        try:
            self.check()
            return True
        except EmergencyStopError:
            return False
        except Exception as exc:  # noqa: BLE001
            logger.error(
                "EmergencyInterlock.is_recovery_enabled(): unexpected error — "
                "defaulting to DISABLED (fail-closed). Error: %s",
                exc,
            )
            return False

    # ------------------------------------------------------------------
    # Internal checks
    # ------------------------------------------------------------------

    def _check_env_var(self) -> None:
        """Block if AUTOHEAL_RECOVERY_ENABLED is unset or not a true value."""
        raw = os.environ.get(self._env_var_name)
        if raw is None:
            raise EmergencyStopError(
                reason=(
                    f"Environment variable '{self._env_var_name}' is not set. "
                    "Recovery is disabled by default. "
                    "Set AUTOHEAL_RECOVERY_ENABLED=true to enable recovery."
                ),
                source="ENV_VAR",
            )
        if raw.strip().lower() not in _TRUE_VALUES:
            raise EmergencyStopError(
                reason=(
                    f"Environment variable '{self._env_var_name}' is set to "
                    f"'{raw}', which is not an accepted true value "
                    f"({sorted(_TRUE_VALUES)}). Recovery is disabled."
                ),
                source="ENV_VAR",
            )

    def _check_sentinel(self) -> None:
        """Block if the filesystem sentinel file exists."""
        try:
            exists = self._sentinel_path.exists()
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError(
                f"EmergencyInterlock: unable to evaluate sentinel path "
                f"'{self._sentinel_path}': {exc}. Failing closed."
            ) from exc

        if exists:
            raise EmergencyStopError(
                reason=(
                    f"Emergency-stop sentinel file detected at "
                    f"'{self._sentinel_path}'. All recovery progression is "
                    "blocked until the sentinel is removed by an authorized "
                    "operator. Read-only diagnostics continue."
                ),
                source="SENTINEL",
            )


# ---------------------------------------------------------------------------
# Convenience: build the default interlock for production use.
# ---------------------------------------------------------------------------

def build_default_interlock(repo_root: Optional[Path] = None) -> EmergencyInterlock:
    """Create the standard interlock bound to the documented paths."""
    return EmergencyInterlock(repo_root=repo_root)
