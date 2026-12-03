# AutoHeal AI — Kubernetes & Minikube Deployment Guide (Phase 18)

## 1. Overview & Architectural Demarcation

Phase 18 extends the AutoHeal AI recovery framework to operate against dedicated, test-isolated Kubernetes resources in a local Minikube cluster (`autoheal-lab`).

### What Kubernetes Handles Automatically vs. What AutoHeal AI Adds

| Capability | Kubernetes Built-In Behavior | AutoHeal AI Intelligent Operations Layer |
|:---|:---|:---|
| **Process Crash** | Restarts container (`RestartPolicy: Always`); enters `CrashLoopBackOff` on persistent failure. | Analyzes error logs, correlates with database state, identifies root-cause service. |
| **Liveness Probe Failure** | Kills and restarts the failing Pod container. | Identifies why probe failed (e.g., dependency pool exhaustion vs. deadlocked thread). |
| **Readiness Probe Failure** | Removes Pod from Service endpoint routing. | Evaluates multi-service health, detects cascading failures, proposes policy-governed remediation. |
| **Rollback Execution** | Manual `kubectl rollout undo` to an unvalidated previous revision. | Automated, policy-gated rollback to an independently verified **known-good revision** with blast radius checks. |
| **Replica Scaling** | Static HPA rules based strictly on raw CPU/Memory utilization. | Anomaly-driven, bounded scaling with error budget tracking and circuit-breaker isolation. |
| **Verification** | Assumes success if Pod reaches `Running` state. | **Multi-sample sustained verification** requiring consecutive healthy application telemetry windows. |

---

## 2. Minikube Lab Setup Instructions

### 2.1 Prerequisites
- Docker Desktop (WSL 2 backend on Windows)
- Minikube $\ge 1.32.0$
- `kubectl` CLI matching cluster version

### 2.2 Start Disposable Lab Cluster
```bash
# Start Minikube with the Docker driver and dedicated resource allocation
minikube start --driver=docker --cpus=4 --memory=6144 --namespace=autoheal-lab
```

### 2.3 Build and Load Local Application Images
To ensure Minikube uses locally built images without contacting external registries:
```bash
# 1. Build images locally in repository root
docker compose build web-service ai-service api-gateway frontend

# 2. Load images directly into Minikube's Docker runtime cache
minikube image load autoheal-web-service:latest
minikube image load autoheal-ai-service:latest
minikube image load autoheal-api-gateway:latest
minikube image load autoheal-frontend:latest

# 3. Verify images are present in Minikube
minikube image list | grep autoheal
```

### 2.4 Deploy Manifests to `autoheal-lab`
```bash
# Deploy all namespace, rbac, config, workload, and monitoring manifests via Kustomize
kubectl apply -k k8s/

# Verify that all resources are created strictly within 'autoheal-lab'
kubectl get all -n autoheal-lab
```

For complete architecture, service mapping, fault scenarios, and telemetry signals, see [TOPOLOGY_MAPPING.md](file:///c:/WT_EDI/AutoHeal-AI/AutoHealAI/k8s/TOPOLOGY_MAPPING.md).

---

## 3. Rollout and Health Verification Approach

### 3.1 Watch Rollout Status
```bash
kubectl rollout status deployment/postgres -n autoheal-lab
kubectl rollout status deployment/web-service -n autoheal-lab
kubectl rollout status deployment/ai-service -n autoheal-lab
kubectl rollout status deployment/api-gateway -n autoheal-lab
```

### 3.2 Access Application Health Endpoints
```bash
# Option A: Direct port-forwarding to local host
kubectl port-forward -n autoheal-lab svc/api-gateway 3000:3000

# Option B: Minikube service URL
minikube service api-gateway -n autoheal-lab --url
```

### 3.3 Verify Probes
```bash
# Probe API Gateway health
curl -s http://localhost:3000/health | jq .

# Probe Web Service health via cluster DNS
kubectl exec -it -n autoheal-lab deploy/api-gateway -- curl -s http://web-service:8080/health | jq .
```

---

## 4. Least-Privilege RBAC & Security Boundary

- **Zero `cluster-admin`:** The recovery controller is bound strictly to `Role` (`autoheal-recovery-role`) inside namespace `autoheal-lab`.
- **Prohibited Targets:** The controller cannot list, inspect, modify, or delete resources in `default`, `kube-system`, or any non-lab namespace.
- **Auditable Credentials:** AI models never receive Kubernetes credentials or execute arbitrary CLI strings. Operations are executed strictly through the typed, parameter-validated `KubernetesExecutionAdapter`.
