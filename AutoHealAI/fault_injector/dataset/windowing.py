"""Temporal Window Builder.

Partitions the experiment timeline into 5.0-second discrete tumbling windows
matching the Prometheus scrape interval, assigning deterministic temporal phase labels.
"""

from __future__ import annotations

import datetime
from typing import Any, Dict, List, Tuple


class TemporalWindow:
    """Represents a discrete 5.0-second observation window for one service."""

    def __init__(
        self,
        experiment_id: str,
        window_index: int,
        start_ts: float,
        end_ts: float,
        service_name: str,
        phase: str,  # BASELINE, PRE_FAULT, FAULT_ACTIVE, POST_FAULT
    ) -> None:
        self.experiment_id = experiment_id
        self.window_index = window_index
        self.start_ts = start_ts
        self.end_ts = end_ts
        self.service_name = service_name
        self.phase = phase

    @property
    def start_utc_iso(self) -> str:
        return datetime.datetime.fromtimestamp(self.start_ts, tz=datetime.timezone.utc).isoformat()

    @property
    def end_utc_iso(self) -> str:
        return datetime.datetime.fromtimestamp(self.end_ts, tz=datetime.timezone.utc).isoformat()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "experiment_id": self.experiment_id,
            "window_index": self.window_index,
            "window_start_utc": self.start_utc_iso,
            "window_end_utc": self.end_utc_iso,
            "start_ts": round(self.start_ts, 3),
            "end_ts": round(self.end_ts, 3),
            "service_name": self.service_name,
            "phase": self.phase,
        }


class WindowBuilder:
    """Builds aligned windows across the experiment timeline."""

    SERVICES = ["api-gateway", "web-service", "ai-service", "postgres"]
    DEFAULT_WINDOW_SECONDS = 5.0

    @classmethod
    def generate_windows(
        cls,
        experiment_id: str,
        start_utc_iso: str,
        end_utc_iso: str,
        fault_start_utc_iso: str,
        fault_end_utc_iso: str,
        window_seconds: float = DEFAULT_WINDOW_SECONDS,
        target_service: Optional[str] = None,
    ) -> List[TemporalWindow]:
        """Discretizes the timeline into aligned windows with phase labels."""
        t_start = datetime.datetime.fromisoformat(start_utc_iso).timestamp()
        t_end = datetime.datetime.fromisoformat(end_utc_iso).timestamp()
        f_start = datetime.datetime.fromisoformat(fault_start_utc_iso).timestamp()
        f_end = datetime.datetime.fromisoformat(fault_end_utc_iso).timestamp()

        services = list(cls.SERVICES)
        if target_service and target_service not in services and target_service != "NONE":
            services.append(target_service)

        windows: List[TemporalWindow] = []
        current_t = t_start
        window_idx = 0

        while current_t + window_seconds <= t_end + 0.001:
            w_start = current_t
            w_end = current_t + window_seconds
            w_mid = (w_start + w_end) / 2.0

            # Determine phase label based on midpoint intersection
            if w_mid < f_start - 2.0:
                phase = "BASELINE"
            elif w_mid < f_start:
                phase = "PRE_FAULT"
            elif w_mid <= f_end:
                phase = "FAULT_ACTIVE"
            else:
                phase = "POST_FAULT"

            for svc in services:
                windows.append(TemporalWindow(
                    experiment_id=experiment_id,
                    window_index=window_idx,
                    start_ts=w_start,
                    end_ts=w_end,
                    service_name=svc,
                    phase=phase,
                ))

            window_idx += 1
            current_t += window_seconds

        return windows
