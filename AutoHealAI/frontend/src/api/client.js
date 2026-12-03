/* ==========================================================================
   AutoHeal AI — Centralized Backend API Client
   ========================================================================== */

const API_BASE = import.meta.env.VITE_API_BASE_URL || '';
const DEFAULT_TIMEOUT_MS = 12000;

export class ApiClientError extends Error {
  constructor(message, status, endpoint, details = null) {
    super(message);
    this.name = 'ApiClientError';
    this.status = status;
    this.endpoint = endpoint;
    this.details = details;
  }
}

function generateCorrelationId() {
  const rand = Math.random().toString(16).slice(2, 10);
  return `ui-${Date.now().toString(36)}-${rand}`;
}

async function request(path, options = {}) {
  const { method = 'GET', body = null, timeoutMs = DEFAULT_TIMEOUT_MS, retries = method === 'GET' ? 1 : 0 } = options;
  const url = `${API_BASE}${path}`;
  let lastError = null;

  for (let attempt = 0; attempt <= retries; attempt += 1) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);

    try {
      const headers = {
        Accept: 'application/json',
        'X-Correlation-ID': generateCorrelationId(),
        ...(body ? { 'Content-Type': 'application/json' } : {}),
      };

      const resp = await fetch(url, {
        method,
        headers,
        body: body ? JSON.stringify(body) : undefined,
        signal: controller.signal,
      });

      clearTimeout(timer);

      const contentType = resp.headers.get('content-type') || '';
      const payload = contentType.includes('application/json')
        ? await resp.json().catch(() => null)
        : await resp.text().catch(() => null);

      if (!resp.ok) {
        const msg =
          (payload && (payload.detail || payload.message || payload.error)) ||
          `HTTP ${resp.status} from ${path}`;
        throw new ApiClientError(msg, resp.status, path, payload);
      }

      return payload;
    } catch (err) {
      clearTimeout(timer);
      if (err instanceof ApiClientError) {
        // Do not retry 4xx client errors
        if (err.status >= 400 && err.status < 500) {
          throw err;
        }
        lastError = err;
      } else if (err.name === 'AbortError') {
        lastError = new ApiClientError(`Request timed out after ${timeoutMs}ms`, 408, path);
      } else {
        lastError = new ApiClientError(err.message || 'Network connection error', 0, path);
      }
    }
  }

  throw lastError;
}

function buildQuery(params = {}) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '' && v !== 'ALL') {
      qs.set(k, String(v));
    }
  });
  const str = qs.toString();
  return str ? `?${str}` : '';
}

export const api = {
  // Overview & Health
  getHealth: () => request('/api/health'),
  getOverview: () => request('/api/overview'),

  // Service Monitoring
  getServices: () => request('/api/services'),
  getServiceDetail: (serviceName) => request(`/api/services/${encodeURIComponent(serviceName)}`),
  getMonitorStatus: () => request('/api/monitor/status'),
  startMonitor: () => request('/api/monitor/start', { method: 'POST', retries: 0 }),
  stopMonitor: () => request('/api/monitor/stop', { method: 'POST', retries: 0 }),

  // Incidents
  getIncidents: (filters = {}) => request(`/api/incidents${buildQuery(filters)}`),
  getIncidentDetail: (incidentId) => request(`/api/incidents/${encodeURIComponent(incidentId)}`),
  getIncidentLogs: (incidentId) => request(`/api/incidents/${encodeURIComponent(incidentId)}/logs`),

  // AI Orchestration
  getOrchestrationPipeline: (incidentId = null) =>
    request(`/api/orchestration/pipeline${buildQuery({ incident_id: incidentId })}`),

  // Fault & Recovery Lab
  getFaultLabScenarios: () => request('/api/fault-lab/scenarios'),
  getFaultLabHistory: () => request('/api/fault-lab/history'),
  simulateDryRun: (payload) =>
    request('/api/incidents/simulate-dry-run', { method: 'POST', body: payload, timeoutMs: 25000, retries: 0 }),

  // Recovery Operations
  getRecoveryOperations: () => request('/api/recovery/operations'),
  getRecoveryHistory: (limit = 50) => request(`/api/recovery/history${buildQuery({ limit })}`),

  // Reports Center
  getReports: () => request('/api/reports'),
  getReportStatus: (incidentId) => request(`/api/incidents/${encodeURIComponent(incidentId)}/report/status`),
  verifyReportChecksum: (incidentId) => request(`/api/reports/${encodeURIComponent(incidentId)}/verify`),
  regenerateReport: (incidentId) =>
    request(`/api/incidents/${encodeURIComponent(incidentId)}/report/regenerate`, { method: 'POST', retries: 0 }),
  getReportUrl: (incidentId, inline = false) =>
    `${API_BASE}/api/incidents/${encodeURIComponent(incidentId)}/report${inline ? '?inline=true' : ''}`,

  // Audit & Logs
  getAuditEvents: (filters = {}) => request(`/api/audit/events${buildQuery(filters)}`),

  // Models & Research Evaluation
  getModelsEvaluation: () => request('/api/models/evaluation'),

  // Telemetry & Trends
  getTelemetryMetrics: () => request('/api/telemetry/metrics'),

  // System Configuration
  getSettings: () => request('/api/settings'),
};

