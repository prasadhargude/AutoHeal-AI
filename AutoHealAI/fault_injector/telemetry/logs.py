"""Docker Container Log Collector with Security Redaction.

Collects bounded logs for allowlisted application containers during the
experiment interval, redacting sensitive credentials and computing error counts.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional


class DockerLogCollector:
    """Collects bounded, sanitized container logs."""

    ALLOWLISTED_CONTAINERS = [
        "autoheal-api-gateway",
        "autoheal-web-service",
        "autoheal-ai-service",
        "autoheal-postgres",
    ]

    SECRET_PATTERN = re.compile(
        r"(password|secret|token|credential|key|authorization|bearer)\s*[:=]\s*[^\s,;]+",
        re.IGNORECASE,
    )

    def sanitize_log_line(self, line: str) -> str:
        """Redacts sensitive values matching credentials patterns."""
        return self.SECRET_PATTERN.sub(r"\1=[REDACTED]", line)

    def collect_container_logs(
        self,
        container_name: str,
        since_iso: Optional[str] = None,
        until_iso: Optional[str] = None,
        max_lines: int = 500,
    ) -> List[str]:
        """Pulls bounded log lines from a specific container."""
        if container_name not in self.ALLOWLISTED_CONTAINERS:
            return []

        cmd = ["docker", "logs", "--timestamps"]
        if since_iso:
            cmd.extend(["--since", since_iso])
        if until_iso:
            cmd.extend(["--until", until_iso])
        cmd.extend(["--tail", str(max_lines), container_name])

        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        output = (res.stdout or "") + (res.stderr or "")
        lines = output.splitlines()
        return [self.sanitize_log_line(l) for l in lines]

    def collect_experiment_logs(
        self,
        experiment_id: str,
        since_iso: Optional[str] = None,
        until_iso: Optional[str] = None,
        raw_output_dir: Path | str = "datasets/raw",
    ) -> Dict[str, Any]:
        """Collects logs for all application containers during the experiment window."""
        log_records: Dict[str, Any] = {
            "experiment_id": experiment_id,
            "since_iso": since_iso,
            "until_iso": until_iso,
            "containers": {},
            "summary": {"total_lines": 0, "error_lines": 0},
        }

        error_re = re.compile(r"(error|exception|fail|503|down)", re.IGNORECASE)

        for container in self.ALLOWLISTED_CONTAINERS:
            lines = self.collect_container_logs(container, since_iso, until_iso)
            err_count = sum(1 for l in lines if error_re.search(l))
            log_records["containers"][container] = {
                "line_count": len(lines),
                "error_count": err_count,
                "lines": lines,
            }
            log_records["summary"]["total_lines"] += len(lines)
            log_records["summary"]["error_lines"] += err_count

        out_dir = Path(raw_output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{experiment_id}_logs.json"
        with out_file.open("w", encoding="utf-8") as f:
            json.dump(log_records, f, indent=2)

        return log_records["summary"]
