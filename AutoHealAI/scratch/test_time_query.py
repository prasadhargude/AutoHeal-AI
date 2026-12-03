import urllib.request
import urllib.parse
import json
import time

now = time.time()
t_start = now - 5.0
t_end = now

def q(expr, t=None):
    params = {"query": expr}
    if t is not None:
        params["time"] = str(t)
    u = f"http://localhost:9090/api/v1/query?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(u, timeout=3) as r:
        return json.loads(r.read().decode("utf-8"))["data"]["result"]

res1 = q('http_requests_total{job="api-gateway"}', t_start)
res2 = q('http_requests_total{job="api-gateway"}', t_end)

print(f"t_start ({t_start:.1f}):", res1[0]["value"] if res1 else "None")
print(f"t_end   ({t_end:.1f}):", res2[0]["value"] if res2 else "None")
