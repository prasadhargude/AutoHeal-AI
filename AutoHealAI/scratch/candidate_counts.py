import csv
from pathlib import Path

lbl_path = Path("datasets/processed/consolidated_labels_v1.2.0-full.csv")
with lbl_path.open() as f:
    rows = list(csv.DictReader(f))

by_svc = {}
for r in rows:
    svc = r["service_name"]
    irc = r.get("is_root_cause", "0")
    isanom = r.get("is_anomaly", "0")
    by_svc.setdefault(svc, {"total": 0, "is_root_cause_1": 0, "is_root_cause_0": 0, "is_anomaly_1": 0, "is_anomaly_0": 0})
    by_svc[svc]["total"] += 1
    by_svc[svc][f"is_root_cause_{irc}"] += 1
    by_svc[svc][f"is_anomaly_{isanom}"] += 1

print(f"{'Service Candidate':<20} | {'Total Rows':<10} | {'is_root_cause=1':<16} | {'is_root_cause=0':<16} | {'is_anomaly=1':<14} | {'is_anomaly=0'}")
print("-" * 95)
for svc, c in sorted(by_svc.items()):
    print(f"{svc:<20} | {c['total']:<10} | {c['is_root_cause_1']:<16} | {c['is_root_cause_0']:<16} | {c['is_anomaly_1']:<14} | {c['is_anomaly_0']}")
