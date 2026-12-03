# AutoHeal AI — Phase 4 Dataset Schema & Data Dictionary
**Features, Labels, Manifest Specifications, and Leakage Prevention Rules**  
**Version:** 1.0.0  
**Status:** Canonical Reference  

---

## 1. Decoupled Data Model Architecture

To guarantee strict prevention of target leakage in future machine learning models, Phase 4 outputs three completely decoupled artifacts for every experiment:

1. `features.csv`: Contains strictly observable telemetry and resource metrics. **Zero ground-truth labels.**
2. `labels.csv`: Contains the ground truth and target variables for Tasks A, B, and C.
3. `manifest.json`: Full experiment provenance, configuration parameters, and SHA-256 hashes.

---

## 2. Features Schema (`features.csv`)

| Column Name | Type | Unit | Description | Source |
|---|---|---|---|---|
| `experiment_id` | String | — | Unique identifier for grouping and cross-validation | Metadata |
| `window_index` | Integer | — | Sequential 5-second window index within run | WindowBuilder |
| `window_start_utc` | String | ISO8601 | Start of observation window (UTC) | Clock |
| `window_end_utc` | String | ISO8601 | End of observation window (UTC) | Clock |
| `service_name` | String | — | Service producing or associated with the metrics | Topology |
| `service_up` | Float | 0.0 / 1.0 | Availability indicator (1.0 = UP, 0.0 = DOWN) | Prometheus (`up`) |
| `http_request_rate` | Float | req/sec | Incoming request rate in window | Prometheus (`http_requests_total`) |
| `gateway_downstream_503_rate` | Float | req/sec | 503 error rate from Gateway to target | Prometheus (`gateway_downstream_duration_seconds_count`) |
| `http_error_rate` | Float | 0.0 - 1.0 | Ratio of 5xx errors to total requests | Calculated |
| `cpu_seconds_rate` | Float | sec/sec | Rate of CPU time consumed | Prometheus (`process_cpu_*`) |
| `memory_resident_bytes` | Float | Bytes | Resident Set Size (RSS) memory | Prometheus (`process_resident_memory_bytes`) |
| `jvm_memory_used_bytes` | Float | Bytes | JVM memory used (for `web-service`) | Prometheus (`jvm_memory_used_bytes`) |
| `trace_span_count` | Integer | Count | Distributed trace spans in Tempo for this service | Tempo (`/api/search`) |
| `log_error_count` | Integer | Count | Log lines containing error/exception keywords | Docker Logs |
| `telemetry_missing` | Integer | 0 / 1 | Flag indicating whether telemetry was imputed or unavailable | QualityValidator |

---

## 3. Labels Schema (`labels.csv`)

| Column Name | Type | Values | Target Task | Description |
|---|---|---|---|---|
| `experiment_id` | String | e.g. `exp_scn_svc_crash_web_...` | Grouping | Used to group whole episodes in GroupKFold |
| `window_index` | Integer | 0, 1, 2... | Temporal Key | Joins with `features.csv` |
| `service_name` | String | `api-gateway`, `web-service`, etc. | Key | Target service identity |
| `phase` | String | `BASELINE`, `PRE_FAULT`, `FAULT_ACTIVE`, `POST_FAULT` | Analysis | Temporal phase ground truth |
| `is_anomaly` | Integer | `0` (Normal) or `1` (Anomalous) | **Task A (Anomaly Detection)** | Binary anomaly target |
| `fault_type` | String | `NORMAL`, `SERVICE_CRASH`, `CPU_OVERLOAD`, etc. | **Task B (Fault Classification)** | Multi-class fault family |
| `root_cause_service` | String | `NONE`, `web-service`, `ai-service`, `postgres` | **Task C (RCA Localization)** | Root cause candidate service |

---

## 4. Leakage Prevention Verification

- Columns `fault_type`, `is_anomaly`, and `root_cause_service` are strictly forbidden from appearing in `features.csv`.
- `LeakageGuard.validate_features()` validates every feature dictionary before CSV export and raises `DataLeakageError` on any violation.
- All unit and integration tests enforce this separation.
