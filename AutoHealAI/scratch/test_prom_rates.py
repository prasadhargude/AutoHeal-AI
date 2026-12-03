import urllib.request
import urllib.parse
import json

def q(expr):
    u = f'http://localhost:9090/api/v1/query?query={urllib.parse.quote(expr)}'
    with urllib.request.urlopen(u, timeout=3) as r:
        return json.loads(r.read().decode('utf-8'))['data']['result']

print('rate(gw_req[30s]):', q('sum(rate(http_requests_total{job="api-gateway"}[30s]))'))
print('rate(web_req[30s]):', q('sum(rate(http_server_requests_seconds_count{job="web-service"}[30s]))'))
print('rate(gw_cpu[30s]):', q('sum(rate(process_cpu_seconds_total{job="api-gateway"}[30s]))'))
print('rate(ai_cpu[30s]):', q('sum(rate(process_cpu_seconds_total{job="ai-service"}[30s]))'))
