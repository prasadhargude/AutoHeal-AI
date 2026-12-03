"""Traffic Load Fault Adapter.

Generates bounded, controlled HTTP traffic bursts to approved local endpoints
to observe downstream service latency, thread saturation, and queue build-up.
"""

from __future__ import annotations

import concurrent.futures
import threading
import time
import urllib.parse
from typing import Any, Dict
import requests
from fault_injector.adapters.base import FaultAdapter
from fault_injector.core.config import ExperimentConfig


class TrafficLoadAdapter(FaultAdapter):
    """Spawns controlled worker threads that dispatch HTTP requests to local endpoints."""

    ALLOWED_HOSTS = {"localhost:3000", "127.0.0.1:3000"}
    MAX_CONCURRENCY = 10
    MAX_RPS = 50

    def __init__(self, config: ExperimentConfig) -> None:
        super().__init__(config)
        self.target_url = self.config.fault_parameters.get(
            "target_url", "http://localhost:3000/api/web/health"
        )
        self.rps = min(int(self.config.fault_parameters.get("requests_per_second", 20)), self.MAX_RPS)
        self.concurrency = min(int(self.config.fault_parameters.get("concurrency", 4)), self.MAX_CONCURRENCY)
        self._stop_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self._stats = {"requests": 0, "success": 0, "errors": 0}

        # URL validation against external addresses
        parsed = urllib.parse.urlparse(self.target_url)
        if parsed.netloc not in self.ALLOWED_HOSTS:
            raise ValueError(f"Prohibited traffic target: '{self.target_url}'. Allowed hosts: {sorted(self.ALLOWED_HOSTS)}")

    def verify_preconditions(self) -> bool:
        """Verifies that the target endpoint responds before load is applied."""
        try:
            r = requests.get(self.target_url, timeout=3.0)
            return r.status_code in (200, 503)
        except Exception:
            return False

    def _load_worker(self) -> None:
        """Background thread dispatching requests according to the configured rate."""
        delay_between_requests = 1.0 / self.rps
        while not self._stop_event.is_set():
            start_t = time.monotonic()
            try:
                r = requests.get(self.target_url, timeout=2.0)
                self._stats["requests"] += 1
                if r.status_code < 400:
                    self._stats["success"] += 1
                else:
                    self._stats["errors"] += 1
            except Exception:
                self._stats["requests"] += 1
                self._stats["errors"] += 1

            elapsed = time.monotonic() - start_t
            sleep_time = max(0.0, delay_between_requests - elapsed)
            time.sleep(sleep_time)

    def activate(self) -> bool:
        """Starts the traffic generator."""
        self._stop_event.clear()
        self._stats = {"requests": 0, "success": 0, "errors": 0}
        self._worker_thread = threading.Thread(target=self._load_worker, daemon=True)
        self._worker_thread.start()
        return True

    def terminate(self) -> bool:
        """Signals the generator to stop and joins the worker thread."""
        self._stop_event.set()
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=5.0)
        return True

    def verify_cleanup(self) -> bool:
        """Verifies that the worker thread is terminated."""
        if self._worker_thread:
            return not self._worker_thread.is_alive()
        return True

    def emergency_cleanup(self) -> bool:
        return self.terminate()

    def get_status(self) -> Dict[str, Any]:
        return {
            "active": self._worker_thread.is_alive() if self._worker_thread else False,
            "stats": self._stats,
        }
