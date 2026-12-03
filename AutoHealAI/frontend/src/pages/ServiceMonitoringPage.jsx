import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { StatusBadge } from '../components/StatusBadge';
import { TimeSeriesChart } from '../components/TimeSeriesChart';

export function ServiceMonitoringPage({ selectedService, onNavigate }) {
  const [servicesData, setServicesData] = useState(null);
  const [detailData, setDetailData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [confirmToggle, setConfirmToggle] = useState(false);
  const [busyToggle, setBusyToggle] = useState(false);

  const activeName = selectedService || servicesData?.services?.[0]?.name || 'web-service';

  const loadData = async () => {
    try {
      const listRes = await api.getServices();
      setServicesData(listRes);
      const target = selectedService || listRes?.services?.[0]?.name;
      if (target) {
        const det = await api.getServiceDetail(target);
        setDetailData(det);
      }
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    const run = async () => {
      try {
        const listRes = await api.getServices();
        if (!active) return;
        setServicesData(listRes);
        const target = selectedService || listRes?.services?.[0]?.name;
        if (target) {
          const det = await api.getServiceDetail(target);
          if (active) setDetailData(det);
        }
        if (active) setError(null);
      } catch (err) {
        if (active) setError(err);
      } finally {
        if (active) setLoading(false);
      }
    };
    run();
    return () => {
      active = false;
    };
  }, [selectedService]);

  const handleToggleMonitor = async () => {
    setBusyToggle(true);
    try {
      if (servicesData?.monitor_running) {
        await api.stopMonitor();
      } else {
        await api.startMonitor();
      }
      setConfirmToggle(false);
      await loadData();
    } catch (err) {
      setError(err);
    } finally {
      setBusyToggle(false);
    }
  };

  if (error) {
    return (
      <div className="banner-alert error">
        <span>Failed to load service monitoring: {error.message}</span>
        <button className="btn btn-sm" onClick={loadData}>Retry</button>
      </div>
    );
  }

  const monitorRunning = Boolean(servicesData?.monitor_running);
  const cfg = detailData?.config || {};
  const st = detailData?.status || {};
  const history = detailData?.probe_history || [];

  const latencyPoints = history.map((h) => ({
    label: String(h.timestamp_utc || '').substring(11, 19),
    value: Number(h.latency_ms || 0),
  }));

  const availPoints = history.map((h) => ({
    label: String(h.timestamp_utc || '').substring(11, 19),
    value: h.is_healthy ? 1 : 0,
  }));

  return (
    <div className="stack-v">
      {/* Monitor Lifecycle Control Banner */}
      <div className="panel">
        <div className="panel-body" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
            <StatusBadge
              status={monitorRunning ? 'UP' : 'DEGRADED'}
              label={monitorRunning ? 'MONITOR LOOP ACTIVE' : 'MONITOR STANDBY'}
            />
            <span style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
              Configured Interval: <b>{cfg.polling_interval_seconds ?? 5.0}s</b> • Failure Threshold:{' '}
              <b>{cfg.consecutive_failure_threshold ?? 3} checks</b> • Recovery Threshold:{' '}
              <b>{cfg.consecutive_recovery_threshold ?? 3} healthy checks</b>
            </span>
          </div>
          <div style={{ display: 'flex', gap: 8 }}>
            <span className="source-tag">GET /api/services/{activeName}</span>
            <button
              className={`btn btn-sm ${monitorRunning ? 'btn-danger' : 'btn-primary'}`}
              onClick={() => setConfirmToggle(true)}
            >
              {monitorRunning ? 'Stop Background Monitor' : 'Start Background Monitor'}
            </button>
          </div>
        </div>
      </div>

      {/* Inventory + Service Detail Split */}
      <div className="grid-sidebar-split">
        <div className="panel" style={{ alignSelf: 'start' }}>
          <div className="panel-header">
            <h3 className="panel-title">Registered Services ({servicesData?.total ?? 0})</h3>
          </div>
          <div>
            {(servicesData?.services || []).map((svc) => {
              const isSelected = svc.name === activeName;
              const svcStatus = svc.status || {};
              return (
                <div
                  key={svc.name}
                  onClick={() => onNavigate(`/services/${encodeURIComponent(svc.name)}`)}
                  style={{
                    padding: '12px 16px',
                    borderBottom: '1px solid var(--border-subtle)',
                    cursor: 'pointer',
                    background: isSelected ? 'var(--accent-muted)' : 'transparent',
                    borderLeft: isSelected ? '3px solid var(--accent-primary)' : '3px solid transparent',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 }}>
                    <strong style={{ fontSize: 13 }}>{svc.name}</strong>
                    <StatusBadge status={svcStatus.current_state || 'UNKNOWN'} />
                  </div>
                  <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
                    {svc.runtime} • {svc.config?.probe_type}
                  </div>
                  {svcStatus.last_probe_time_utc && (
                    <div className="mono" style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 4 }}>
                      Latency: {Number(svcStatus.last_latency_ms || 0).toFixed(1)} ms
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        {/* Service Detail Workspace */}
        {loading && !detailData ? (
          <div className="panel"><div className="panel-body">Loading service telemetry...</div></div>
        ) : detailData ? (
          <div className="stack-v">
            <div className="panel">
              <div className="panel-header">
                <div>
                  <h3 className="panel-title">{detailData.service_name}</h3>
                  <span className="panel-subtitle mono">{cfg.probe_type} endpoint: {cfg.endpoint_url}</span>
                </div>
                <StatusBadge status={st.current_state || 'UNKNOWN'} />
              </div>
              <div className="panel-body">
                <div className="kv-grid">
                  <div className="kv-item">
                    <div className="kv-label">Consecutive Failure Counter</div>
                    <div className="kv-val">{st.consecutive_failures ?? 0} / {cfg.consecutive_failure_threshold ?? 3}</div>
                  </div>
                  <div className="kv-item">
                    <div className="kv-label">Consecutive Recovery Counter</div>
                    <div className="kv-val">{st.consecutive_successes ?? 0} / {cfg.consecutive_recovery_threshold ?? 3}</div>
                  </div>
                  <div className="kv-item">
                    <div className="kv-label">Last Successful Probe</div>
                    <div className="kv-val mono" style={{ fontSize: 12 }}>
                      {st.last_success_time_utc ? st.last_success_time_utc.substring(0, 19).replace('T', ' ') + ' UTC' : 'NOT RECORDED'}
                    </div>
                  </div>
                  <div className="kv-item">
                    <div className="kv-label">Last Failed Probe</div>
                    <div className="kv-val mono" style={{ fontSize: 12 }}>
                      {st.last_failure_time_utc ? st.last_failure_time_utc.substring(0, 19).replace('T', ' ') + ' UTC' : 'NONE'}
                    </div>
                  </div>
                  <div className="kv-item">
                    <div className="kv-label">Latest Response Latency</div>
                    <div className="kv-val mono">
                      {st.last_probe_time_utc ? `${Number(st.last_latency_ms || 0).toFixed(2)} ms` : 'NOT PROBED'}
                    </div>
                  </div>
                  <div className="kv-item">
                    <div className="kv-label">Criticality &amp; Auto-Recovery</div>
                    <div className="kv-val">
                      {cfg.criticality} • {cfg.recovery_enabled ? 'Opt-In Permitted' : 'Observe Only'}
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Historical Health & Latency Charts */}
            <div className="grid-2">
              <TimeSeriesChart
                title="Probe Response Latency Trend"
                unit=" ms"
                points={latencyPoints}
                sourceLabel="SERVICE_MONITOR"
                unavailableReason={
                  latencyPoints.length === 0
                    ? 'No live probe observations recorded yet. Start monitor or run probes.'
                    : null
                }
              />
              <TimeSeriesChart
                title="Probe Availability Timeline (1=UP, 0=FAIL)"
                points={availPoints}
                color="var(--status-up)"
                sourceLabel="SERVICE_MONITOR"
                unavailableReason={
                  availPoints.length === 0
                    ? 'No probe history accumulated yet.'
                    : null
                }
              />
            </div>

            {/* Dependency Map & Permitted Actions */}
            <div className="grid-2">
              <div className="panel">
                <div className="panel-header">
                  <h4 className="panel-title">Dependency Topology Map</h4>
                </div>
                <div className="panel-body stack-v" style={{ gap: 10 }}>
                  <div>
                    <div className="kv-label">Upstream Callers</div>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
                      {(detailData.dependencies?.upstream || []).length === 0 ? (
                        <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Edge / No upstream callers</span>
                      ) : (
                        detailData.dependencies.upstream.map((u) => (
                          <button
                            key={u}
                            className="btn btn-sm"
                            onClick={() => onNavigate(`/services/${encodeURIComponent(u)}`)}
                          >
                            {u} →
                          </button>
                        ))
                      )}
                    </div>
                  </div>
                  <div>
                    <div className="kv-label">Downstream Dependencies</div>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 4 }}>
                      {(detailData.dependencies?.downstream || []).length === 0 ? (
                        <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>Leaf service (No downstream dependencies)</span>
                      ) : (
                        detailData.dependencies.downstream.map((d) => (
                          <button
                            key={d}
                            className="btn btn-sm"
                            onClick={() => onNavigate(`/services/${encodeURIComponent(d)}`)}
                          >
                            → {d}
                          </button>
                        ))
                      )}
                    </div>
                  </div>
                </div>
              </div>

              <div className="panel">
                <div className="panel-header">
                  <h4 className="panel-title">Allowed Recovery Actions &amp; Configuration</h4>
                </div>
                <div className="panel-body stack-v" style={{ gap: 8 }}>
                  <div className="kv-label">Allowlisted Actions</div>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    {(cfg.approved_action_types || []).length === 0 ? (
                      <span className="status-badge status-down">NONE — PROTECTED INFRASTRUCTURE</span>
                    ) : (
                      cfg.approved_action_types.map((a) => (
                        <code key={a} className="source-tag">{a}</code>
                      ))
                    )}
                  </div>
                  <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 4 }}>
                    Timeout: {cfg.timeout_seconds}s • Failure Threshold: {cfg.consecutive_failure_threshold} • Recovery Threshold: {cfg.consecutive_recovery_threshold}
                  </div>
                </div>
              </div>
            </div>

            {/* Related Incidents */}
            <div className="panel">
              <div className="panel-header">
                <h4 className="panel-title">Related Incidents ({(detailData.related_incidents || []).length})</h4>
              </div>
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Incident ID</th>
                      <th>Detected (UTC)</th>
                      <th>Fault</th>
                      <th>Status</th>
                      <th>Execution Mode</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(detailData.related_incidents || []).length === 0 ? (
                      <tr>
                        <td colSpan={5} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 18 }}>
                          No historical incidents for {detailData.service_name}.
                        </td>
                      </tr>
                    ) : (
                      detailData.related_incidents.map((inc) => (
                        <tr
                          key={inc.incident_id}
                          className="clickable"
                          onClick={() => onNavigate(`/incidents/${encodeURIComponent(inc.incident_id)}`)}
                        >
                          <td className="mono">{inc.incident_id}</td>
                          <td className="mono" style={{ fontSize: 11.5 }}>{String(inc.created_at_utc || '').substring(0, 19).replace('T', ' ')}</td>
                          <td>{inc.predicted_fault}</td>
                          <td><StatusBadge status={inc.status} /></td>
                          <td><StatusBadge status={inc.execution_mode} /></td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        ) : null}
      </div>

      <ConfirmDialog
        open={confirmToggle}
        title={monitorRunning ? 'Stop Background Service Monitor?' : 'Start Background Service Monitor?'}
        description={
          monitorRunning
            ? 'Stopping the monitor halts continuous 5-second liveness probes and incident detection.'
            : 'Starting the monitor enables 5-second non-intrusive health probing across registered endpoints.'
        }
        confirmLabel={monitorRunning ? 'Stop Monitor' : 'Start Monitor'}
        danger={monitorRunning}
        busy={busyToggle}
        onConfirm={handleToggleMonitor}
        onCancel={() => setConfirmToggle(false)}
      />
    </div>
  );
}

