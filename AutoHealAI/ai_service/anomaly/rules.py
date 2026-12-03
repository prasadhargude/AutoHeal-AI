"""Rule-based anomaly detection baseline for AutoHeal AI.

Explicit SRE Heuristic Rules:
1. RULE_SERVICE_DOWN: Any monitored core service (Gateway, Web, AI) reports availability < 1.0.
   - Meaning: A container has crashed, become unresponsive, or failed readiness probes.
2. RULE_HTTP_5XX_ELEVATED: Any service exhibits an HTTP 5xx error rate > 0.05 req/s.
   - Meaning: Internal server errors, database connection dropouts, or unhandled exceptions.
3. RULE_ERROR_LOGS: PostgreSQL error log count > 0 or application error logs > 0.
   - Meaning: Database connection errors, fatal queries, or application crash stack traces.
4. RULE_TRAFFIC_SPIKE: Gateway request rate > 15.0 req/s.
   - Meaning: External traffic surge or overload exceeding nominal 5-10 req/s baseline.
"""

from typing import Any, Dict, List, Tuple


class RuleBasedAnomalyDetector:
    """Baseline rule-based detector implementing standard SRE heuristic thresholding."""

    RULE_SERVICE_DOWN = "RULE_SERVICE_DOWN"
    RULE_HTTP_5XX_ELEVATED = "RULE_HTTP_5XX_ELEVATED"
    RULE_ERROR_LOGS = "RULE_ERROR_LOGS"
    RULE_TRAFFIC_SPIKE = "RULE_TRAFFIC_SPIKE"

    def __init__(
        self,
        availability_threshold: float = 1.0,
        http_5xx_threshold: float = 0.05,
        error_log_threshold: float = 0.0,
        traffic_spike_threshold: float = 15.0,
    ) -> None:
        self.availability_threshold = availability_threshold
        self.http_5xx_threshold = http_5xx_threshold
        self.error_log_threshold = error_log_threshold
        self.traffic_spike_threshold = traffic_spike_threshold

    @staticmethod
    def _parse_float(val: Any, default: float) -> float:
        if val is None or val == "":
            return default
        try:
            return float(val)
        except (ValueError, TypeError):
            return default

    def evaluate_window(self, window: Dict[str, Any]) -> Dict[str, Any]:
        """Evaluate a single telemetry window dictionary against the explicit SRE rules.

        Args:
            window: Dictionary mapping metric column names to numerical values.

        Returns:
            Dictionary containing:
                - is_anomaly: 1 if any rule triggered, 0 otherwise
                - triggered_rules: list of triggered rule identifier strings
                - details: mapping of triggered rule to observed values
        """
        triggered_rules: List[str] = []
        details: Dict[str, Any] = {}

        # 1. Check Service Availability (Gateway, Web, AI)
        gw_up = self._parse_float(window.get("gw_availability"), 1.0)
        web_up = self._parse_float(window.get("web_availability"), 1.0)
        ai_up = self._parse_float(window.get("ai_availability"), 1.0)

        if gw_up < self.availability_threshold or web_up < self.availability_threshold or ai_up < self.availability_threshold:
            triggered_rules.append(self.RULE_SERVICE_DOWN)
            details[self.RULE_SERVICE_DOWN] = {
                "gw_availability": gw_up,
                "web_availability": web_up,
                "ai_availability": ai_up,
                "threshold": f"< {self.availability_threshold}",
            }

        # 2. Check HTTP 5xx Error Rates
        gw_5xx = self._parse_float(window.get("gw_http_5xx_rate"), 0.0)
        web_5xx = self._parse_float(window.get("web_http_5xx_rate"), 0.0)
        ai_5xx = self._parse_float(window.get("ai_http_5xx_rate"), 0.0)

        if gw_5xx > self.http_5xx_threshold or web_5xx > self.http_5xx_threshold or ai_5xx > self.http_5xx_threshold:
            triggered_rules.append(self.RULE_HTTP_5XX_ELEVATED)
            details[self.RULE_HTTP_5XX_ELEVATED] = {
                "gw_http_5xx_rate": gw_5xx,
                "web_http_5xx_rate": web_5xx,
                "ai_http_5xx_rate": ai_5xx,
                "threshold": f"> {self.http_5xx_threshold}",
            }

        # 3. Check Error Logs (PostgreSQL, Web, AI)
        pg_err = self._parse_float(window.get("pg_error_log_count"), 0.0)
        web_err = self._parse_float(window.get("web_error_log_count"), 0.0)
        ai_err = self._parse_float(window.get("ai_error_log_count"), 0.0)

        if pg_err > self.error_log_threshold or web_err > self.error_log_threshold or ai_err > self.error_log_threshold:
            triggered_rules.append(self.RULE_ERROR_LOGS)
            details[self.RULE_ERROR_LOGS] = {
                "pg_error_log_count": pg_err,
                "web_error_log_count": web_err,
                "ai_error_log_count": ai_err,
                "threshold": f"> {self.error_log_threshold}",
            }

        # 4. Check Traffic Spike
        gw_req = self._parse_float(window.get("gw_request_rate"), 0.0)
        if gw_req > self.traffic_spike_threshold:
            triggered_rules.append(self.RULE_TRAFFIC_SPIKE)
            details[self.RULE_TRAFFIC_SPIKE] = {
                "gw_request_rate": gw_req,
                "threshold": f"> {self.traffic_spike_threshold}",
            }

        is_anomaly = 1 if len(triggered_rules) > 0 else 0
        return {
            "is_anomaly": is_anomaly,
            "triggered_rules": triggered_rules,
            "details": details,
        }

    def predict(self, windows: List[Dict[str, Any]]) -> List[int]:
        """Predict anomaly labels for a list of window records.

        Returns:
            List of binary predictions (1 = anomaly, 0 = healthy).
        """
        return [self.evaluate_window(w)["is_anomaly"] for w in windows]
