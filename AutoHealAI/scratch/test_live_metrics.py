import urllib.request
import urllib.parse
import json

PROM_URL = "http://localhost:9090"

def query_prom(expr):
    url = f"{PROM_URL}/api/v1/query?query={urllib.parse.quote(expr)}"
    try:
        with urllib.request.urlopen(url, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data["status"] == "success":
                return data["data"]["result"]
            return f"Prometheus error: {data}"
    except Exception as e:
        return f"Request failed: {e}"

queries = [
    # Gateway
    ("gw_up", 'up{job="api-gateway"}'),
    ("gw_req", 'http_requests_total{job="api-gateway"}'),
    ("gw_cpu", 'process_cpu_seconds_total{job="api-gateway"}'),
    ("gw_mem", 'process_resident_memory_bytes{job="api-gateway"}'),
    # Web Service
    ("web_up", 'up{job="web-service"}'),
    ("web_req", 'http_server_requests_seconds_count{job="web-service"}'),
    ("web_cpu", 'process_cpu_usage{job="web-service"}'),
    ("web_jvm_mem", 'sum(jvm_memory_used_bytes{job="web-service"})'),
    ("web_logback", 'logback_events_total{job="web-service",level="error"}'),
    # AI Service
    ("ai_up", 'up{job="ai-service"}'),
    ("ai_req", 'http_requests_total{job="ai-service"}'),
    ("ai_cpu", 'process_cpu_seconds_total{job="ai-service"}'),
    ("ai_mem", 'process_resident_memory_bytes{job="ai-service"}'),
]

print("=== PROMETHEUS LIVE QUERY TEST ===")
for name, q in queries:
    res = query_prom(q)
    if isinstance(res, list) and len(res) > 0:
        val = res[0].get("value", [None, None])[1]
        print(f"PASS: {name:<12} | query: {q:<55} | sample: {val}")
    else:
        print(f"WARN/EMPTY: {name:<12} | query: {q:<55} | result: {res}")
