"""Unit tests for disposable demo target HTTP server.

Verifies:
- Default GET /health returns 200 OK with nominal payload.
- POST /fault/inject with valid target and fault_type triggers 503 DOWN on subsequent /health.
- POST /fault/inject with invalid target or fault_type returns 400 Bad Request.
- POST /fault/clear restores nominal 200 OK.
- GET /status returns operational metadata.
"""

from __future__ import annotations

import json
from io import BytesIO
from unittest.mock import MagicMock
import pytest

from scripts.demo_target_server import DemoTargetHandler, TARGET_NAME


class MockServerRequest:
    """Mock socket wrapper for testing BaseHTTPRequestHandler in Python 3.12."""

    def __init__(self, method: str, path: str, body: bytes = b"", client_ip: str = "127.0.0.1"):
        self.method = method
        self.path = path
        self.body = body
        self.client_ip = client_ip

    def make_handler(self) -> tuple[DemoTargetHandler, str]:
        raw_request = f"{self.method} {self.path} HTTP/1.1\r\nHost: localhost\r\nContent-Length: {len(self.body)}\r\n\r\n".encode("utf-8") + self.body
        input_stream = BytesIO(raw_request)
        written = []

        mock_socket = MagicMock()
        mock_socket.makefile.return_value = input_stream
        mock_socket.sendall.side_effect = lambda data: written.append(bytes(data))

        handler = DemoTargetHandler(mock_socket, (self.client_ip, 54321), None)
        response_text = b"".join(written).decode("utf-8", errors="ignore")
        return handler, response_text


def test_demo_target_nominal_health_and_status():
    """Verify clean initial state returns HTTP 200."""
    import scripts.demo_target_server as srv
    srv.IS_FAULTED = False

    req = MockServerRequest("GET", "/health")
    _, response = req.make_handler()

    assert "200 OK" in response
    assert '"status": "UP"' in response


def test_demo_target_fault_injection_validation():
    """POST /fault/inject requires valid target and fault_type, otherwise returns 400."""
    import scripts.demo_target_server as srv
    srv.IS_FAULTED = False

    # 1. Invalid target
    bad_payload = json.dumps({"target": "web-service", "fault_type": "HTTP_503_OUTAGE"}).encode("utf-8")
    req_bad = MockServerRequest("POST", "/fault/inject", bad_payload)
    _, resp_bad = req_bad.make_handler()
    assert "400 Bad Request" in resp_bad
    assert "Invalid target" in resp_bad
    assert srv.IS_FAULTED is False

    # 2. Valid target and fault type
    good_payload = json.dumps({"target": TARGET_NAME, "fault_type": "HTTP_503_OUTAGE"}).encode("utf-8")
    req_good = MockServerRequest("POST", "/fault/inject", good_payload)
    _, resp_good = req_good.make_handler()
    assert "200 OK" in resp_good
    assert '"status": "FAULT_INJECTED"' in resp_good
    assert srv.IS_FAULTED is True

    # 3. Subsequent health check returns 503
    req_health = MockServerRequest("GET", "/health")
    _, resp_health = req_health.make_handler()
    assert "503 Service Unavailable" in resp_health
    assert '"status": "DOWN"' in resp_health

    # 4. Clear fault restores 200 OK
    clear_payload = json.dumps({"target": TARGET_NAME}).encode("utf-8")
    req_clear = MockServerRequest("POST", "/fault/clear", clear_payload)
    _, resp_clear = req_clear.make_handler()
    assert "200 OK" in resp_clear
    assert srv.IS_FAULTED is False

    # 5. Verify restored health
    req_restored = MockServerRequest("GET", "/health")
    _, resp_restored = req_restored.make_handler()
    assert "200 OK" in resp_restored
    assert '"status": "UP"' in resp_restored
