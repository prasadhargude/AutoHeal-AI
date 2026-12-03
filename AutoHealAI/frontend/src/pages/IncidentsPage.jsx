import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';

export function IncidentsPage({ onNavigate }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [severityFilter, setSeverityFilter] = useState('ALL');
  const [serviceFilter, setServiceFilter] = useState('ALL');
  const [faultFilter, setFaultFilter] = useState('ALL');
  const [modeFilter, setModeFilter] = useState('ALL');
  const [dateFrom, setDateFrom] = useState('');
  const [sortKey, setSortKey] = useState('created_at_utc');
  const [sortAsc, setSortAsc] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.getIncidents({ limit: 100 });
      setData(res);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    api.getIncidents({ limit: 100 })
      .then((res) => {
        if (!active) return;
        setData(res);
        setError(null);
      })
      .catch((err) => {
        if (active) setError(err);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const rows = useMemo(() => {
    const raw = data?.incidents || [];
    const filtered = raw.filter((r) => {
      if (statusFilter !== 'ALL' && r.status !== statusFilter) return false;
      if (severityFilter !== 'ALL' && r.severity !== severityFilter) return false;
      if (serviceFilter !== 'ALL' && r.service_name !== serviceFilter) return false;
      if (faultFilter !== 'ALL' && r.predicted_fault !== faultFilter) return false;
      if (modeFilter !== 'ALL' && r.execution_mode !== modeFilter) return false;
      if (dateFrom && String(r.created_at_utc || '') < dateFrom) return false;
      if (search) {
        const q = search.toLowerCase();
        if (
          !String(r.incident_id).toLowerCase().includes(q) &&
          !String(r.correlation_id || '').toLowerCase().includes(q) &&
          !String(r.service_name || '').toLowerCase().includes(q)
        ) {
          return false;
        }
      }
      return true;
    });

    return [...filtered].sort((a, b) => {
      const va = a[sortKey] ?? '';
      const vb = b[sortKey] ?? '';
      if (va < vb) return sortAsc ? -1 : 1;
      if (va > vb) return sortAsc ? 1 : -1;
      return 0;
    });
  }, [data, statusFilter, severityFilter, serviceFilter, faultFilter, modeFilter, dateFrom, search, sortKey, sortAsc]);

  const toggleSort = (key) => {
    if (sortKey === key) setSortAsc(!sortAsc);
    else {
      setSortKey(key);
      setSortAsc(false);
    }
  };

  const uniqueServices = [...new Set((data?.incidents || []).map((i) => i.service_name))];

  return (
    <div className="stack-v">
      {error && (
        <div className="banner-alert error">
          <span>Error fetching incidents: {error.message}</span>
          <button className="btn btn-sm" onClick={load}>Retry</button>
        </div>
      )}

      <div className="panel">
        <div className="panel-header">
          <div className="filter-toolbar">
            <input
              type="text"
              className="input-control"
              placeholder="Search Incident ID or Correlation ID..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ minWidth: 230 }}
            />
            <select className="select-control" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="ALL">All States</option>
              <option value="RESOLVED">RESOLVED</option>
              <option value="SIMULATED_RECOVERY">SIMULATED_RECOVERY</option>
              <option value="ESCALATED">ESCALATED</option>
              <option value="BLOCKED">BLOCKED</option>
              <option value="FAILED">FAILED</option>
              <option value="DETECTED">DETECTED</option>
            </select>
            <select className="select-control" value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)}>
              <option value="ALL">All Severities</option>
              <option value="CRITICAL">CRITICAL</option>
              <option value="HIGH">HIGH</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="LOW">LOW</option>
            </select>
            <select className="select-control" value={serviceFilter} onChange={(e) => setServiceFilter(e.target.value)}>
              <option value="ALL">All Services</option>
              {uniqueServices.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
            <select className="select-control" value={faultFilter} onChange={(e) => setFaultFilter(e.target.value)}>
              <option value="ALL">All Fault Classes</option>
              <option value="SERVICE_CRASH">SERVICE_CRASH</option>
              <option value="DATABASE_UNAVAILABLE">DATABASE_UNAVAILABLE</option>
              <option value="NORMAL">NORMAL</option>
            </select>
            <select className="select-control" value={modeFilter} onChange={(e) => setModeFilter(e.target.value)}>
              <option value="ALL">All Modes (Live &amp; Simulated)</option>
              <option value="ISOLATED_LIVE_LAB">Isolated Live Lab</option>
              <option value="DRY_RUN_SIMULATION">Dry-Run Simulation</option>
              <option value="POLICY_GATED">Policy Gated</option>
              <option value="OBSERVE_ONLY">Observe Only</option>
            </select>
            <input
              type="date"
              className="input-control"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              title="Filter detected on or after UTC date"
            />
          </div>
          <span className="source-tag">GET /api/incidents ({rows.length})</span>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th className="sortable" onClick={() => toggleSort('incident_id')}>Incident ID</th>
                <th className="sortable" onClick={() => toggleSort('created_at_utc')}>First Detected (UTC)</th>
                <th className="sortable" onClick={() => toggleSort('service_name')}>Affected Service</th>
                <th>Fault Class</th>
                <th>Severity</th>
                <th>Predicted Root Cause</th>
                <th>AI Confidence</th>
                <th>Current State</th>
                <th>Recovery Result</th>
                <th>Report Status</th>
              </tr>
            </thead>
            <tbody>
              {loading && !data ? (
                <tr><td colSpan={10} style={{ padding: 24, textAlign: 'center' }}>Loading incident inventory...</td></tr>
              ) : rows.length === 0 ? (
                <tr>
                  <td colSpan={10}>
                    <div className="empty-state">
                      <h4>No Incidents Matching Criteria</h4>
                      <p>No recorded incidents match your active filters. Visit the Fault &amp; Recovery Lab to execute a controlled dry-run simulation.</p>
                      <button className="btn btn-primary btn-sm" onClick={() => onNavigate('/fault-lab')}>
                        Open Fault &amp; Recovery Lab
                      </button>
                    </div>
                  </td>
                </tr>
              ) : (
                rows.map((r) => (
                  <tr
                    key={r.incident_id}
                    className="clickable"
                    onClick={() => onNavigate(`/incidents/${encodeURIComponent(r.incident_id)}`)}
                  >
                    <td className="mono">
                      <strong>{r.incident_id}</strong>
                      {r.correlation_id && (
                        <div style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>{r.correlation_id}</div>
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 11.5 }}>
                      {String(r.created_at_utc || '').substring(0, 19).replace('T', ' ')}
                    </td>
                    <td><strong>{r.service_name}</strong></td>
                    <td>{r.predicted_fault}</td>
                    <td><StatusBadge status={r.severity} /></td>
                    <td className="mono">{r.top_root_cause}</td>
                    <td className="mono">
                      {r.fault_confidence !== null && r.fault_confidence !== undefined
                        ? `${(Number(r.fault_confidence) * 100).toFixed(1)}%`
                        : 'NOT AVAILABLE'}
                    </td>
                    <td><StatusBadge status={r.status} /></td>
                    <td>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 3 }}>
                        <StatusBadge status={r.terminal_outcome} />
                        <span style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                          {r.infrastructure_mutated
                            ? (r.is_historical_run ? 'Historical Live Lab (2026-11-17)' : 'Isolated Live Lab')
                            : r.execution_mode}
                        </span>
                      </div>
                    </td>
                    <td><StatusBadge status={r.report_status} /></td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
