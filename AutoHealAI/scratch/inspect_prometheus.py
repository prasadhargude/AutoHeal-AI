import urllib.request
import json

targets_url = 'http://localhost:9090/api/v1/targets'
res = urllib.request.urlopen(targets_url)
data = json.loads(res.read())
print('=== ACTIVE TARGETS ===')
for t in data['data']['activeTargets']:
    print(f"job: {t['labels'].get('job')}, instance: {t['labels'].get('instance')}, health: {t['health']}, scrapeUrl: {t['scrapeUrl']}")

label_url = 'http://localhost:9090/api/v1/label/__name__/values'
res2 = urllib.request.urlopen(label_url)
names = json.loads(res2.read())['data']
print(f'\n=== TOTAL METRICS COUNT: {len(names)} ===')

# Filter and list metrics relevant to our services
for kw in ['up', 'http', 'jvm', 'cpu', 'memory', 'log', 'span', 'postgres', 'gateway', 'ai', 'web']:
    matched = [m for m in names if kw in m.lower()]
    print(f"Keyword '{kw}' ({len(matched)}): {matched[:6]}")
