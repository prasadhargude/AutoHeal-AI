import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from fault_injector.core.ground_truth import ExperimentManifest
from fault_injector.dataset.windowing import WindowBuilder
from fault_injector.dataset.features import FeatureExtractor

raw_dir = Path("datasets/raw")
manifest_dir = Path("datasets/manifests")

burst_manifests = sorted(list(manifest_dir.glob("exp_scn_traffic_burst_*_manifest.json")))
print(f"Total SCN_TRAFFIC_BURST episodes found: {len(burst_manifests)}")

results = []

for mf in burst_manifests:
    with mf.open() as f:
        m = ExperimentManifest(**json.load(f))
    eid = m.experiment_id
    pf = raw_dir / f"{eid}_prometheus.json"
    tf = raw_dir / f"{eid}_tempo.json"
    lf = raw_dir / f"{eid}_logs.json"
    
    with pf.open() as f:
        raw_prom = json.load(f)
    with tf.open() as f:
        raw_tempo = json.load(f)
    with lf.open() as f:
        raw_logs = json.load(f)
        
    windows = WindowBuilder.generate_windows(
        experiment_id=eid,
        start_utc_iso=m.baseline_started_at_utc,
        end_utc_iso=m.completed_at_utc,
        fault_start_utc_iso=m.fault_started_at_utc,
        fault_end_utc_iso=m.fault_ended_at_utc,
        target_service=m.target_service,
    )
    
    gw_windows = [w for w in windows if w.service_name == "api-gateway"]
    baseline_reqs = []
    baseline_cpus = []
    fault_reqs = []
    fault_cpus = []
    
    for w in gw_windows:
        feat = FeatureExtractor.extract_features(w, raw_prom, raw_tempo, raw_logs)
        req = feat["request_rate"]
        cpu = feat["cpu_utilization"]
        if w.phase in ("BASELINE", "PRE_FAULT"):
            baseline_reqs.append(req)
            baseline_cpus.append(cpu)
        elif w.phase == "FAULT_ACTIVE":
            fault_reqs.append(req)
            fault_cpus.append(cpu)
            
    b_mean_req = sum(baseline_reqs)/len(baseline_reqs) if baseline_reqs else 0
    f_mean_req = sum(fault_reqs)/len(fault_reqs) if fault_reqs else 0
    b_mean_cpu = sum(baseline_cpus)/len(baseline_cpus) if baseline_cpus else 0
    f_mean_cpu = sum(fault_cpus)/len(fault_cpus) if fault_cpus else 0
    
    req_delta_pct = ((f_mean_req - b_mean_req) / b_mean_req * 100) if b_mean_req > 0 else 0
    cpu_delta_pct = ((f_mean_cpu - b_mean_cpu) / b_mean_cpu * 100) if b_mean_cpu > 0 else 0
    
    results.append({
        "eid": eid,
        "b_req": round(b_mean_req, 2),
        "f_req": round(f_mean_req, 2),
        "req_delta_pct": round(req_delta_pct, 1),
        "b_cpu": round(b_mean_cpu, 4),
        "f_cpu": round(f_mean_cpu, 4),
        "cpu_delta_pct": round(cpu_delta_pct, 1),
    })

print(f"{'Experiment ID':<35} | {'Base Req':<8} | {'Fault Req':<9} | {'Req Delta %':<11} | {'Base CPU':<8} | {'Fault CPU':<9} | {'CPU Delta %'}")
print("-" * 110)
for r in results:
    print(f"{r['eid']:<35} | {r['b_req']:<8} | {r['f_req']:<9} | {r['req_delta_pct']:<11} | {r['b_cpu']:<8} | {r['f_cpu']:<9} | {r['cpu_delta_pct']}")

all_req_deltas = [r["req_delta_pct"] for r in results]
all_cpu_deltas = [r["cpu_delta_pct"] for r in results]
print("-" * 110)
print(f"Mean Req Delta across all 20 reps: {sum(all_req_deltas)/len(all_req_deltas):.1f}% (Min: {min(all_req_deltas):.1f}%, Max: {max(all_req_deltas):.1f}%)")
print(f"Mean CPU Delta across all 20 reps: {sum(all_cpu_deltas)/len(all_cpu_deltas):.1f}% (Min: {min(all_cpu_deltas):.1f}%, Max: {max(all_cpu_deltas):.1f}%)")
