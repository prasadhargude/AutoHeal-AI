import React from 'react';
import { StatusBadge } from '../components/StatusBadge';
import { TimeSeriesChart } from '../components/TimeSeriesChart';
import { IconAlertTriangle, IconFileText, IconServer, IconWorkflow } from '../components/Icons';

function formatUtc(ts) {
  if (!ts) return 'NOT RECORDED';
  return String(ts).substring(0, 19).replace('T', ' ') + ' UTC';
}

export function OverviewPage({ overview, telemetry, loading, error, onRetry, onNavigate }) {
  if (error) {
    return (
      <div className="banner-alert error">
        <div>
          <strong>Unable to load operational overview:</strong> {error.message}
        </div>
        <button className="btn btn-sm" onClick={onRetry}>Retry</button>
      </div>
    );
  }

  if (loading && !overview) {
    return (
      <div className="stack-v">
        <div className="kpi-grid">
          {[1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="kpi-card">
              <div className="skeleton-line" style={{ width: '60%' }} />
              <div className="skeleton-line" style={{ width: '40%', height: 24 }} />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (!overview) return null;

  const svcSum = overview.service_summary || {};
  const incSum = overview.incident_summary || {};
  const rptSum = overview.report_summary || {};
  const prom = telemetry?.prometheus || {};
  const promSeries = prom.series || {};

  const toChartPoints = (seriesArr, scale = 1) =>
    (seriesArr?.[0]?.values || [])
      .map(([ts, val]) => ({
        label: new Date(ts * 1000).toISOString().substring(11, 19),
        value: Number(val) * scale,
      }))
      .filter((pt) => Number.isFinite(pt.value));

  // Build real Prometheus latency p95, p50, 5xx, and resident memory points or unavailable
  const p95Points = toChartPoints(promSeries.latency_p95_ms);
  const p50Points = toChartPoints(promSeries.latency_p50_ms);
  const latencyPoints = p95Points.length > 0 ? p95Points : p50Points;
  const err5xxPoints = toChartPoints(promSeries.http_5xx_ratio, 100);
  const memMbPoints = toChartPoints(promSeries.process_memory_mb);

  // Build real KB recovery duration trend points
  const recDurationPoints = (telemetry?.incident_trends?.items || [])
    .filter((i) => i.duration_seconds !== null && i.duration_seconds !== undefined)
    .map((i) => ({
      label: i.incident_id.slice(-8),
      value: Number(i.duration_seconds),
    }));

  // Build real ServiceMonitor probe latency series (from web-service or first service with samples)
  const monitorServices = telemetry?.service_monitor_series?.services || {};
  const firstSvcWithSamples = Object.keys(monitorServices).find(
    (k) => (monitorServices[k] || []).length > 0
  );
  const monitorLatencyPoints = firstSvcWithSamples
    ? monitorServices[firstSvcWithSamples].map((p) => ({
        label: String(p.timestamp_utc || '').substring(11, 19),
        value: Number(p.latency_ms || 0),
      }))
    : [];

  return (
    <div className="stack-v">
      {!overview.interlock_recovery_enabled && (
        <div className="banner-alert warning">
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <IconAlertTriangle size={16} />
            <span>
              <strong>Emergency Interlock Active:</strong> <code>AUTOHEAL_RECOVERY_ENABLED</code> is disabled or sentinel active. Controller fails closed on live mutations.
            </span>
          </div>
          <button className="btn btn-sm" onClick={() => onNavigate('/settings')}>
            Inspect Safety State
          </button>
        </div>
      )}

      {/* Top-Level Operational KPIs */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <span className="kpi-label">Environment Health</span>
          <div>
            <StatusBadge status={overview.environment_health} />
          </div>
          <span className="kpi-foot">{overview.environment}</span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Monitored Services</span>
          <div className="kpi-value">{svcSum.total ?? 0}</div>
          <span className="kpi-foot">
            UP: {svcSum.up ?? 0} • DEG: {svcSum.degraded ?? 0} • DOWN: {svcSum.down ?? 0}
          </span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Active Incidents</span>
          <div className="kpi-value">{incSum.active ?? 0}</div>
          <span className="kpi-foot">Awaiting action: {incSum.awaiting_action ?? 0}</span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">Verified Recoveries</span>
          <div className="kpi-value">{incSum.verified_recoveries ?? 0}</div>
          <span className="kpi-foot">Failed / Escalated: {incSum.failed_or_escalated ?? 0}</span>
        </div>

        <div className="kpi-card">
          <span className="kpi-label">PDF Reports Ready</span>
          <div className="kpi-value">{rptSum.total_reports ?? 0}</div>
          <span className="kpi-foot">Pending: {rptSum.pending ?? 0} • Failed: {rptSum.failed ?? 0}</span>
        </div>
      </div>

      {/* Service Health Summary & Recent Incidents */}
      <div className="grid-2">
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">
              <IconServer size={15} />
              <span>Service Health Summary</span>
            </h3>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
              <span className="source-tag">GET /api/overview</span>
              <button className="btn btn-sm" onClick={() => onNavigate('/services')}>
                All Services
              </button>
            </div>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Service</th>
                  <th>Status</th>
                  <th>Probes (Fail)</th>
                  <th>Latency</th>
                  <th>Last Checked</th>
                  <th>Dependencies</th>
                </tr>
              </thead>
              <tbody>
                {(svcSum.services || []).map((svc) => (
                  <tr
                    key={svc.service_name}
                    className="clickable"
                    onClick={() => onNavigate(`/services/${encodeURIComponent(svc.service_name)}`)}
                  >
                    <td>
                      <strong>{svc.service_name}</strong>
                      {svc.active_incident_id && (
                        <div style={{ fontSize: 11, color: 'var(--status-down)' }}>
                          Active: <code>{svc.active_incident_id}</code>
                        </div>
                      )}
                    </td>
                    <td><StatusBadge status={svc.current_state} /></td>
                    <td className="mono">
                      {svc.total_probes > 0 ? `${svc.total_probes} (${svc.total_failures})` : '0'}
                    </td>
                    <td className="mono">
                      {svc.last_probe_time_utc ? `${Number(svc.last_latency_ms || 0).toFixed(1)} ms` : 'NOT PROBED'}
                    </td>
                    <td className="mono" style={{ fontSize: 11 }}>{formatUtc(svc.last_probe_time_utc)}</td>
                    <td style={{ fontSize: 11.5, color: 'var(--text-secondary)' }}>
                      {svc.dependencies && svc.dependencies.length > 0 ? svc.dependencies.join(', ') : 'None'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Report Summary Card (Strict separation: links to Reports Center only) */}
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">
              <IconFileText size={15} />
              <span>Reports Summary</span>
            </h3>
            <button className="btn btn-primary btn-sm" onClick={() => onNavigate('/reports')}>
              Open Reports Center
            </button>
          </div>
          <div className="panel-body stack-v">
            <div className="kv-grid">
              <div className="kv-item">
                <div className="kv-label">Generated Reports</div>
                <div className="kv-val">{rptSum.total_reports ?? 0}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Pending Generation</div>
                <div className="kv-val">{rptSum.pending ?? 0}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Generation Failures</div>
                <div className="kv-val">{rptSum.failed ?? 0}</div>
              </div>
            </div>

            <div>
              <div className="kv-label" style={{ marginBottom: 8 }}>Recent Official Reports</div>
              {(rptSum.recent_reports || []).length === 0 ? (
                <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                  No generated PDF reports found yet.
                </div>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Report ID</th>
                        <th>Service</th>
                        <th>Outcome</th>
                        <th>Mode</th>
                        <th>Open</th>
                      </tr>
                    </thead>
                    <tbody>
                      {rptSum.recent_reports.map((r) => (
                        <tr key={r.incident_id}>
                          <td className="mono">{r.report_id}</td>
                          <td>{r.service_name}</td>
                          <td><StatusBadge status={r.terminal_outcome} /></td>
                          <td><StatusBadge status={r.execution_mode} /></td>
                          <td>
                            <button
                              className="btn btn-sm"
                              onClick={() => onNavigate(`/reports/${encodeURIComponent(r.incident_id)}`)}
                            >
                              Preview
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* Real Health & Trends Section */}
      <div className="grid-2">
        <TimeSeriesChart
          title={latencyPoints.length > 0 ? 'Gateway / Service Latency (p95 & p50)' : 'AI Service Resident Memory (MB)'}
          unit={latencyPoints.length > 0 ? ' ms' : ' MB'}
          points={latencyPoints.length > 0 ? latencyPoints : memMbPoints}
          sourceLabel={
            prom.prometheus_available && (latencyPoints.length > 0 || memMbPoints.length > 0)
              ? 'PROMETHEUS'
              : 'NOT AVAILABLE'
          }
          unavailableReason={
            !prom.prometheus_available
              ? `Prometheus telemetry endpoint unreachable (${prom.error || 'offline'}). Start Prometheus stack or inspect ServiceMonitor probes.`
              : latencyPoints.length === 0 && memMbPoints.length === 0
                ? 'Prometheus reachable, but no latency or process memory samples recorded in the last 15m window.'
                : null
          }
        />
        <TimeSeriesChart
          title="HTTP 5xx Error Ratio"
          unit="%"
          points={err5xxPoints}
          color="var(--status-down)"
          sourceLabel={prom.prometheus_available && err5xxPoints.length > 0 ? 'PROMETHEUS' : 'NOT AVAILABLE'}
          unavailableReason={
            !prom.prometheus_available
              ? 'HTTP 5xx ratio requires live Prometheus metrics scraping.'
              : err5xxPoints.length === 0
                ? 'Prometheus connected — http_requests_total{status_code=~"5.."} ratio series is currently unpopulated in the 15m window (not fabricated).'
                : null
          }
        />
        <TimeSeriesChart
          title={
            firstSvcWithSamples
              ? `Active Probe Latency (${firstSvcWithSamples})`
              : 'Active Probe Latency (ServiceMonitor)'
          }
          unit=" ms"
          points={monitorLatencyPoints}
          color="var(--status-up)"
          sourceLabel="SERVICE_MONITOR_PROBE_HISTORY"
          unavailableReason={
            monitorLatencyPoints.length === 0
              ? 'ServiceMonitor has not recorded probe samples yet. Start the monitor on Service Monitoring.'
              : null
          }
        />
        <TimeSeriesChart
          title="Incident Recovery Duration Trend"
          unit=" s"
          points={recDurationPoints}
          color="var(--status-sim)"
          sourceLabel="INCIDENT_KNOWLEDGE_BASE"
          unavailableReason={
            recDurationPoints.length === 0
              ? 'No closed incidents with duration recorded in Knowledge Base yet.'
              : null
          }
        />
      </div>

      {/* Recent Incident Activity & Compact System Event Timeline */}
      <div className="grid-2">
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">Recent Incident Activity</h3>
            <button className="btn btn-sm" onClick={() => onNavigate('/incidents')}>
              View All ({incSum.total ?? 0})
            </button>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Incident ID</th>
                  <th>Service</th>
                  <th>Fault Class</th>
                  <th>State</th>
                  <th>Outcome</th>
                  <th>Report</th>
                </tr>
              </thead>
              <tbody>
                {(incSum.recent || []).length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 20 }}>
                      No incidents recorded in Knowledge Base.
                    </td>
                  </tr>
                ) : (
                  incSum.recent.map((inc) => (
                    <tr
                      key={inc.incident_id}
                      className="clickable"
                      onClick={() => onNavigate(`/incidents/${encodeURIComponent(inc.incident_id)}`)}
                    >
                      <td className="mono">{inc.incident_id}</td>
                      <td>{inc.service_name}</td>
                      <td>{inc.predicted_fault}</td>
                      <td><StatusBadge status={inc.status} /></td>
                      <td><StatusBadge status={inc.terminal_outcome} /></td>
                      <td><StatusBadge status={inc.report_status} /></td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">
              <IconWorkflow size={15} />
              <span>System Activity Timeline</span>
            </h3>
            <button className="btn btn-sm" onClick={() => onNavigate('/audit')}>
              Full Audit &amp; Logs
            </button>
          </div>
          <div className="panel-body" style={{ padding: 0 }}>
            {(overview.recent_events || []).length === 0 ? (
              <div className="empty-state" style={{ padding: 24 }}>
                No system events recorded yet.
              </div>
            ) : (
              <div>
                {overview.recent_events.slice(0, 8).map((ev, idx) => (
                  <div
                    key={idx}
                    style={{
                      padding: '10px 16px',
                      borderBottom: '1px solid var(--border-subtle)',
                      display: 'flex',
                      justifyContent: 'space-between',
                      gap: 10,
                      alignItems: 'flex-start',
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
                        <code style={{ fontSize: 11.5, fontWeight: 600 }}>{ev.event_type}</code>
                        <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                          ({ev.service_name} • {ev.component})
                        </span>
                      </div>
                      <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>
                        {ev.message}
                      </div>
                      {ev.incident_id && (
                        <a
                          href={`/incidents/${ev.incident_id}`}
                          onClick={(e) => {
                            e.preventDefault();
                            onNavigate(`/incidents/${ev.incident_id}`);
                          }}
                          style={{ fontSize: 11 }}
                          className="mono"
                        >
                          {ev.incident_id}
                        </a>
                      )}
                    </div>
                    <span className="mono" style={{ fontSize: 10.5, color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>
                      {String(ev.timestamp_utc || '').substring(11, 19)} UTC
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

