import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import { IconScrollText } from '../components/Icons';

export function AuditLogsPage({ initialIncidentId = null, onNavigate }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [expandedKey, setExpandedKey] = useState(null);

  const [incidentId, setIncidentId] = useState(initialIncidentId || '');
  const [actionId, setActionId] = useState('');
  const [correlationId, setCorrelationId] = useState('');
  const [service, setService] = useState('ALL');
  const [level, setLevel] = useState('ALL');
  const [component, setComponent] = useState('ALL');
  const [source, setSource] = useState('all');

  const runSearch = async (overrides = {}) => {
    setLoading(true);
    try {
      const res = await api.getAuditEvents({
        incident_id: overrides.incidentId !== undefined ? overrides.incidentId : incidentId,
        action_id: actionId,
        correlation_id: correlationId,
        service,
        level,
        component,
        source,
        limit: 150,
      });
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
    const init = async () => {
      try {
        const res = await api.getAuditEvents({
          incident_id: initialIncidentId || '',
          limit: 150,
        });
        if (active) {
          setData(res);
          setError(null);
        }
      } catch (err) {
        if (active) setError(err);
      } finally {
        if (active) setLoading(false);
      }
    };
    init();
    return () => {
      active = false;
    };
  }, [initialIncidentId]);

  const storageInfo = data?.storage_info || {};
  const opLog = storageInfo.operational_log || {};
  const permLog = storageInfo.permanent_archive || {};
  const events = data?.events || [];

  return (
    <div className="stack-v">
      {error && (
        <div className="banner-alert error">
          <span>Failed to query audit logs: {error.message}</span>
          <button className="btn btn-sm" onClick={() => runSearch()}>Retry</button>
        </div>
      )}

      {/* Dual Storage Mechanism Distinction */}
      <div className="grid-2">
        <div className="panel">
          <div className="panel-header">
            <h4 className="panel-title">Operational Log (Size-Rotated)</h4>
            <span className="source-tag">{opLog.filename || 'incident_audit.jsonl'}</span>
          </div>
          <div className="panel-body">
            <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
              {opLog.retention_policy || 'Size-rotated operational log (5 MB x 5 backups)'}
            </div>
            <div className="mono" style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 6 }}>
              Size: {opLog.size_bytes ?? 0} bytes • Rotated backups present: {opLog.rotated_backups_present ?? 0}
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h4 className="panel-title">Permanent Incident Audit Archive</h4>
            <span className="source-tag">{permLog.filename || 'incident_audit_permanent.jsonl'}</span>
          </div>
          <div className="panel-body">
            <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
              {permLog.retention_policy || 'Append-only unrotated permanent incident audit archive'}
            </div>
            <div className="mono" style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 6 }}>
              Size: {permLog.size_bytes ?? 0} bytes • Retention: Never rotated or purged • Secrets Redacted
              {data?.malformed_lines_skipped ? ` • Malformed skipped: ${data.malformed_lines_skipped}` : ''}
            </div>
          </div>
        </div>
      </div>

      {data?.controller_ledger && (
        <div className="panel">
          <div className="panel-body" style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10, alignItems: 'center' }}>
            <div style={{ fontSize: 12.5 }}>
              <strong>Controller Tamper-Evident Ledger Compatibility:</strong>{' '}
              <span className="mono">{data.controller_ledger.mode}</span> —{' '}
              Legacy Schema v1 (unchained, preserved read-only): <b>{data.controller_ledger.legacy_v1_count ?? 0}</b> •{' '}
              Schema v2 SHA-256 chained: <b>{data.controller_ledger.v2_hash_chained_count ?? 0}</b>
            </div>
            <StatusBadge
              status={data.controller_ledger.integrity_ok ? 'VERIFIED' : 'INTEGRITY_ERROR'}
              label={data.controller_ledger.integrity_ok ? 'LEDGER COMPATIBLE' : 'INTEGRITY FAILURE'}
            />
          </div>
        </div>
      )}

      {/* Investigation Filter Bar */}
      <div className="panel">
        <div className="panel-header">
          <h3 className="panel-title">
            <IconScrollText size={15} />
            <span>Structured Audit Event Explorer ({data?.total ?? 0} matching)</span>
          </h3>
          <span className="source-tag">GET /api/audit/events</span>
        </div>
        <div className="panel-body" style={{ borderBottom: '1px solid var(--border-subtle)' }}>
          <form
            className="filter-toolbar"
            onSubmit={(e) => {
              e.preventDefault();
              runSearch();
            }}
          >
            <input
              type="text"
              className="input-control"
              placeholder="Incident ID..."
              value={incidentId}
              onChange={(e) => setIncidentId(e.target.value)}
            />
            <input
              type="text"
              className="input-control"
              placeholder="Action ID..."
              value={actionId}
              onChange={(e) => setActionId(e.target.value)}
            />
            <input
              type="text"
              className="input-control"
              placeholder="Correlation ID..."
              value={correlationId}
              onChange={(e) => setCorrelationId(e.target.value)}
            />
            <select className="select-control" value={service} onChange={(e) => setService(e.target.value)}>
              <option value="ALL">All Services</option>
              <option value="web-service">web-service</option>
              <option value="api-gateway">api-gateway</option>
              <option value="ai-service">ai-service</option>
              <option value="postgres">postgres</option>
              <option value="autoheal-demo-target">autoheal-demo-target</option>
              <option value="system">system</option>
            </select>
            <select className="select-control" value={component} onChange={(e) => setComponent(e.target.value)}>
              <option value="ALL">All Components</option>
              <option value="monitor">monitor</option>
              <option value="diagnosis">diagnosis</option>
              <option value="policy">policy</option>
              <option value="executor">executor</option>
              <option value="verifier">verifier</option>
              <option value="report_service">report_service</option>
            </select>
            <select className="select-control" value={level} onChange={(e) => setLevel(e.target.value)}>
              <option value="ALL">All Levels</option>
              <option value="INFO">INFO</option>
              <option value="WARNING">WARNING</option>
              <option value="ERROR">ERROR</option>
              <option value="CRITICAL">CRITICAL</option>
            </select>
            <select className="select-control" value={source} onChange={(e) => setSource(e.target.value)}>
              <option value="all">All Stores</option>
              <option value="permanent">Permanent Archive Only</option>
              <option value="operational">Operational Log Only</option>
            </select>
            <button type="submit" className="btn btn-primary btn-sm">Apply Filters</button>
          </form>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Timestamp (UTC)</th>
                <th>Level</th>
                <th>Component</th>
                <th>Event</th>
                <th>Service</th>
                <th>Incident / Action</th>
                <th>Lifecycle / Policy</th>
                <th>Message</th>
                <th>Store</th>
              </tr>
            </thead>
            <tbody>
              {loading && !data ? (
                <tr><td colSpan={9} style={{ textAlign: 'center', padding: 24 }}>Querying audit stores...</td></tr>
              ) : events.length === 0 ? (
                <tr>
                  <td colSpan={9}>
                    <div className="empty-state">
                      <h4>No Audit Events Found</h4>
                      <p>No audit records matched your query across operational or permanent logs.</p>
                    </div>
                  </td>
                </tr>
              ) : (
                events.map((ev, idx) => {
                  const rowKey = `${ev.timestamp_utc}-${ev.event_type}-${idx}`;
                  const isExp = expandedKey === rowKey;
                  return (
                    <React.Fragment key={rowKey}>
                      <tr
                        className="clickable"
                        onClick={() => setExpandedKey(isExp ? null : rowKey)}
                      >
                        <td className="mono" style={{ fontSize: 11, whiteSpace: 'nowrap' }}>
                          {String(ev.timestamp_utc || '').substring(0, 19).replace('T', ' ')}
                        </td>
                        <td>
                          <StatusBadge
                            status={ev.level === 'ERROR' || ev.level === 'CRITICAL' ? 'DOWN' : ev.level === 'WARNING' ? 'DEGRADED' : 'UP'}
                            label={ev.level}
                          />
                        </td>
                        <td><code className="source-tag">{ev.component}</code></td>
                        <td className="mono"><strong>{ev.event_type}</strong></td>
                        <td>{ev.service_name}</td>
                        <td className="mono" style={{ fontSize: 11 }}>
                          {ev.incident_id ? (
                            <a
                              href={`/incidents/${ev.incident_id}`}
                              onClick={(e) => {
                                e.stopPropagation();
                                e.preventDefault();
                                onNavigate(`/incidents/${encodeURIComponent(ev.incident_id)}`);
                              }}
                            >
                              {ev.incident_id}
                            </a>
                          ) : '—'}
                          {ev.action_id && <div style={{ color: 'var(--text-muted)' }}>{ev.action_id}</div>}
                        </td>
                        <td style={{ fontSize: 11 }}>
                          {ev.lifecycle_state && <div>{ev.lifecycle_state}</div>}
                          {ev.policy_decision && <StatusBadge status={ev.policy_decision} />}
                        </td>
                        <td style={{ maxWidth: 300 }}>{ev.message}</td>
                        <td><span className="source-tag">{ev._storage_source || 'ARCHIVE'}</span></td>
                      </tr>
                      {isExp && (
                        <tr>
                          <td colSpan={9} style={{ background: 'var(--bg-elevated)', padding: 14 }}>
                            <div className="kv-label" style={{ marginBottom: 6 }}>
                              Sanitized Audit Record Metadata (Secrets &amp; Tokens Redacted)
                            </div>
                            <pre className="json-box">{JSON.stringify(ev, null, 2)}</pre>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

