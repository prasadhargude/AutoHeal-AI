"""Lightweight Disposable HTTP Target Server for AutoHeal AI Isolated Live Demo.

Provides:
- GET /health -> 200 OK {"status": "UP", "service": "autoheal-demo-target"} (healthy)
              or 503 Service Unavailable {"status": "DOWN", "error": "Fault active"} (when faulted)
- POST /fault/inject -> validates target and fault_type, triggers fault state (returns 503 on subsequent /health probes)
- POST /fault/clear -> validates target, clears fault state (returns 200 on subsequent /health probes)
- GET /status -> returns current operational state and process ID
- Ephemeral in-memory state: container restart restores nominal 200 OK baseline.
- Network isolation: strictly rejects unvalidated faults or non-local requests.
"""

from __future__ import annotations

import json
import logging
import os
import sys
from http.server import HTTPServer, BaseHTTPRequestHandler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] autoheal-demo-target: %(message)s",
)
logger = logging.getLogger("demo-target")

# Ephemeral process state (cleared upon container restart)
IS_FAULTED = False
TARGET_NAME = "autoheal-demo-target"
ALLOWED_FAULTS = {"HTTP_503_OUTAGE", "SERVICE_CRASH", "DATABASE_UNAVAILABLE"}


class DemoTargetHandler(BaseHTTPRequestHandler):
    """HTTP request handler for disposable demonstration service."""

    def log_message(self, format: str, *args) -> None:
        """Standardized clean logging."""
        logger.info("%s - %s", self.address_string(), format % args)

    def _is_client_allowed(self) -> bool:
        """Check if request comes from loopback or internal Docker network."""
        client_ip = self.client_address[0]
        # Allow 127.0.0.1, ::1, or standard private RFC1918 addresses used by Docker bridge
        if client_ip in ("127.0.0.1", "::1", "localhost"):
            return True
        if client_ip.startswith("172.") or client_ip.startswith("10.") or client_ip.startswith("192.168."):
            return True
        return False

    def do_GET(self) -> None:
        global IS_FAULTED

        flag_file_fault = os.path.exists("/tmp/demo_fault.flag")
        effective_fault = IS_FAULTED or flag_file_fault

        if self.path in ("/health", "/actuator/health"):
            if effective_fault:
                payload = {
                    "status": "DOWN",
                    "service": TARGET_NAME,
                    "error": "Simulated connection pool saturation / thread starvation",
                    "code": 503,
                }
                body = json.dumps(payload).encode("utf-8")
                self.send_response(503)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                payload = {
                    "status": "UP",
                    "service": TARGET_NAME,
                    "version": "1.0.0-demo",
                    "checks": {"database": "UP", "thread_pool": "HEALTHY"},
                    "code": 200,
                }
                body = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            return

        if self.path == "/status":
            payload = {
                "service": TARGET_NAME,
                "faulted": effective_fault,
                "pid": os.getpid(),
            }
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:
        global IS_FAULTED

        # Enforce network client check for administrative mutation endpoints
        if not self._is_client_allowed():
            logger.warning("Rejected unauthorized POST request from client: %s", self.client_address[0])
            self.send_response(403)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error": "Forbidden: Administrative endpoints only accessible via local/internal network"}')
            return

        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length) if content_length > 0 else b"{}"

        try:
            req_data = json.loads(raw_body.decode("utf-8")) if raw_body else {}
        except json.JSONDecodeError:
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"error": "Bad Request: JSON body required"}')
            return

        if self.path in ("/fault/inject", "/inject-fault"):
            # Enforce validation of target and fault type
            target = req_data.get("target", TARGET_NAME)
            fault_type = req_data.get("fault_type", "HTTP_503_OUTAGE")

            if target != TARGET_NAME:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                err_msg = json.dumps({"error": f"Invalid target '{target}'. Allowed target is '{TARGET_NAME}'."})
                self.wfile.write(err_msg.encode("utf-8"))
                return

            if fault_type not in ALLOWED_FAULTS:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                err_msg = json.dumps({"error": f"Invalid fault_type '{fault_type}'. Allowed faults: {sorted(list(ALLOWED_FAULTS))}"})
                self.wfile.write(err_msg.encode("utf-8"))
                return

            IS_FAULTED = True
            logger.warning("VALIDATED FAULT INJECTED on target '%s' (type: %s): Service responding with HTTP 503", target, fault_type)
            payload = {"status": "FAULT_INJECTED", "target": target, "fault_type": fault_type, "current_health": "DOWN"}
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if self.path in ("/fault/clear", "/clear-fault"):
            target = req_data.get("target", TARGET_NAME)
            if target != TARGET_NAME:
                self.send_response(400)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                err_msg = json.dumps({"error": f"Invalid target '{target}'."})
                self.wfile.write(err_msg.encode("utf-8"))
                return

            IS_FAULTED = False
            if os.path.exists("/tmp/demo_fault.flag"):
                try:
                    os.remove("/tmp/demo_fault.flag")
                except OSError:
                    pass
            logger.info("FAULT CLEARED on target '%s': Service responding with HTTP 200", target)
            payload = {"status": "FAULT_CLEARED", "target": target, "current_health": "UP"}
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        self.send_response(404)
        self.end_headers()


def run(host: str = "0.0.0.0", port: int = 8081) -> None:
    server_address = (host, port)
    httpd = HTTPServer(server_address, DemoTargetHandler)
    logger.info("Disposable demo target server listening on http://%s:%d (internal)", host, port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        logger.info("Server interrupted. Shutting down cleanly.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8081"))
    run(port=port)
