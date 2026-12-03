import React, { useEffect, useMemo, useState } from 'react';
import { api } from '../api/client';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { StatusBadge } from '../components/StatusBadge';
import { IconDownload, IconFileText, IconShieldCheck } from '../components/Icons';

export function ReportsCenterPage({ selectedIncidentId = null, onNavigate }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [verifyResult, setVerifyResult] = useState(null);
  const [zoom, setZoom] = useState(100);
  const [confirmRegenId, setConfirmRegenId] = useState(null);
  const [busyRegen, setBusyRegen] = useState(false);

  // Filters
  const [serviceFilter, setServiceFilter] = useState('ALL');
  const [severityFilter, setSeverityFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [modeFilter, setModeFilter] = useState('ALL');
  const [search, setSearch] = useState('');

  const loadReports = async () => {
    setLoading(true);
    try {
      const res = await api.getReports();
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
    api.getReports()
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

  const reports = useMemo(() => {
    const raw = data?.reports || [];
    return raw.filter((r) => {
      if (serviceFilter !== 'ALL' && r.service_name !== serviceFilter) return false;
      if (severityFilter !== 'ALL' && r.severity !== severityFilter) return false;
      if (statusFilter !== 'ALL' && r.status !== statusFilter) return false;
      if (modeFilter !== 'ALL' && r.execution_mode !== modeFilter) return false;
      if (search) {
        const q = search.toLowerCase();
        if (
          !String(r.report_id).toLowerCase().includes(q) &&
          !String(r.incident_id).toLowerCase().includes(q) &&
          !String(r.service_name).toLowerCase().includes(q)
        ) {
          return false;
        }
      }
      return true;
    });
  }, [data, serviceFilter, severityFilter, statusFilter, modeFilter, search]);

  const activeReport = selectedIncidentId
    ? (data?.reports || []).find((r) => r.incident_id === selectedIncidentId)
    : null;

  const activeVerifyResult =
    verifyResult && verifyResult.incidentId === selectedIncidentId ? verifyResult.data : null;

  const handleVerifyHash = async (incId) => {
    try {
      const res = await api.verifyReportChecksum(incId);
      setVerifyResult({ incidentId: incId, data: res });
    } catch (err) {
      setError(err);
    }
  };

  const handleRegenerate = async () => {
    if (!confirmRegenId) return;
    setBusyRegen(true);
    try {
      await api.regenerateReport(confirmRegenId);
      setConfirmRegenId(null);
      await loadReports();
      if (selectedIncidentId) {
        await handleVerifyHash(selectedIncidentId);
      }
    } catch (err) {
      setError(err);
    } finally {
      setBusyRegen(false);
    }
  };

  const uniqueServices = [...new Set((data?.reports || []).map((r) => r.service_name))];

  // Dedicated PDF Preview Sub-Route: /reports/:incidentId
  if (selectedIncidentId) {
    return (
      <div className="stack-v">
        <div className="panel">
          <div className="panel-body" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
            <div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <button className="btn btn-sm" onClick={() => onNavigate('/reports')}>
                  ← All Reports
                </button>
                <strong style={{ fontSize: 15 }}>
                  {activeReport?.title || `Incident Report: ${selectedIncidentId}`}
                </strong>
                {activeReport && <StatusBadge status={activeReport.status} />}
                {activeReport && <StatusBadge status={activeReport.execution_mode} />}
              </div>
              <div className="mono" style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 6 }}>
                Report ID: {activeReport?.report_id || 'N/A'} • Incident: {selectedIncidentId} • Size:{' '}
                {activeReport?.file_size_bytes ? `${activeReport.file_size_bytes} bytes` : 'N/A'}
              </div>
            </div>

            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <button className="btn btn-sm" onClick={() => setZoom((z) => Math.max(70, z - 15))}>-</button>
              <span className="mono" style={{ fontSize: 12 }}>{zoom}%</span>
              <button className="btn btn-sm" onClick={() => setZoom((z) => Math.min(150, z + 15))}>+</button>
              <button className="btn btn-sm" onClick={() => handleVerifyHash(selectedIncidentId)}>
                <IconShieldCheck size={13} />
                <span>Verify SHA-256</span>
              </button>
              <button className="btn btn-sm" onClick={() => setConfirmRegenId(selectedIncidentId)}>
                Regenerate
              </button>
              <button
                className="btn btn-sm"
                onClick={() => onNavigate(`/incidents/${encodeURIComponent(selectedIncidentId)}`)}
              >
                Open Linked Incident
              </button>
              <a
                className="btn btn-primary btn-sm"
                href={api.getReportUrl(selectedIncidentId, false)}
                download={`incident_${selectedIncidentId}.pdf`}
              >
                <IconDownload size={13} />
                <span>Download PDF</span>
              </a>
            </div>
          </div>
        </div>

        {error && (
          <div className="banner-alert error">
            <span>Report Operation Error: {error.message}</span>
            <button className="btn btn-sm" onClick={() => setError(null)}>Dismiss</button>
          </div>
        )}

        {activeVerifyResult && (
          <div className={`banner-alert ${activeVerifyResult.verified ? 'info' : 'error'}`}>
            <div>
              <strong>Cryptographic Hash Verification ({activeVerifyResult.verified ? 'MATCH' : 'MISMATCH'}):</strong>{' '}
              <code className="mono">{activeVerifyResult.sha256_hash}</code> ({activeVerifyResult.file_size_bytes} bytes, checked at {activeVerifyResult.checked_at_utc})
            </div>
            <button className="btn btn-sm" onClick={() => setVerifyResult(null)}>Dismiss</button>
          </div>
        )}

        <div className="grid-sidebar-split">
          <div className="panel" style={{ alignSelf: 'start' }}>
            <div className="panel-header">
              <h4 className="panel-title">Stored Report Metadata</h4>
            </div>
            <div className="panel-body stack-v" style={{ gap: 10 }}>
              <div className="kv-item">
                <div className="kv-label">Source Document</div>
                <div className="kv-val mono" style={{ fontSize: 11.5 }}>{activeReport?.file_path || `${selectedIncidentId}.pdf`}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Affected Service</div>
                <div className="kv-val">{activeReport?.service_name || 'N/A'}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Final Outcome</div>
                <div><StatusBadge status={activeReport?.final_outcome || 'UNKNOWN'} /></div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Generated Date (UTC)</div>
                <div className="kv-val mono" style={{ fontSize: 11.5 }}>{activeReport?.generated_at_utc || 'NOT GENERATED'}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">SHA-256 Digest</div>
                <div className="kv-val mono" style={{ fontSize: 10.5 }}>{activeReport?.sha256_hash || 'N/A'}</div>
              </div>
            </div>
          </div>

          <div className="panel" style={{ overflow: 'hidden' }}>
            <div className="panel-header">
              <h4 className="panel-title">
                <IconFileText size={15} />
                <span>Official PDF Artifact Viewer</span>
              </h4>
              <span className="source-tag">GET /api/incidents/{selectedIncidentId}/report?inline=true</span>
            </div>
            <div style={{ background: '#1e293b', height: 740, overflow: 'auto', padding: 12 }}>
              <iframe
                title={`PDF Preview ${selectedIncidentId}`}
                src={`${api.getReportUrl(selectedIncidentId, true)}#zoom=${zoom}`}
                style={{
                  width: `${zoom}%`,
                  minWidth: '100%',
                  height: '710px',
                  border: '1px solid var(--border-strong)',
                  borderRadius: 6,
                  background: '#ffffff',
                }}
              />
            </div>
          </div>
        </div>

        <ConfirmDialog
          open={Boolean(confirmRegenId)}
          title="Regenerate PDF Report?"
          description={`Force re-generation of the official PDF report for '${confirmRegenId}' via the authorized API endpoint.`}
          confirmLabel="Regenerate"
          busy={busyRegen}
          onConfirm={handleRegenerate}
          onCancel={() => setConfirmRegenId(null)}
        />
      </div>
    );
  }

  // Main Reports Library Inventory (/reports)
  return (
    <div className="stack-v">
      {error && (
        <div className="banner-alert error">
          <span>Error loading Reports Center: {error.message}</span>
          <button className="btn btn-sm" onClick={loadReports}>Retry</button>
        </div>
      )}

      <div className="panel">
        <div className="panel-header">
          <div className="filter-toolbar">
            <input
              type="text"
              className="input-control"
              placeholder="Search Report ID, Incident ID, Service..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ minWidth: 230 }}
            />
            <select className="select-control" value={serviceFilter} onChange={(e) => setServiceFilter(e.target.value)}>
              <option value="ALL">All Services</option>
              {uniqueServices.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
            <select className="select-control" value={severityFilter} onChange={(e) => setSeverityFilter(e.target.value)}>
              <option value="ALL">All Severities</option>
              <option value="CRITICAL">CRITICAL</option>
              <option value="HIGH">HIGH</option>
              <option value="MEDIUM">MEDIUM</option>
              <option value="LOW">LOW</option>
            </select>
            <select className="select-control" value={modeFilter} onChange={(e) => setModeFilter(e.target.value)}>
              <option value="ALL">All Modes</option>
              <option value="ISOLATED_LIVE_LAB">Isolated Live Lab</option>
              <option value="DRY_RUN_SIMULATION">Dry-Run Simulation</option>
              <option value="POLICY_GATED">Policy Gated</option>
            </select>
            <select className="select-control" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="ALL">All Statuses</option>
              <option value="GENERATED">GENERATED</option>
              <option value="PENDING">PENDING</option>
              <option value="FAILED">FAILED</option>
              <option value="NOT_GENERATED">NOT_GENERATED</option>
            </select>
          </div>
          <span className="source-tag">GET /api/reports ({reports.length})</span>
        </div>

        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Report ID</th>
                <th>Incident ID</th>
                <th>Report Title</th>
                <th>Service</th>
                <th>Severity</th>
                <th>Generated (UTC)</th>
                <th>Outcome</th>
                <th>Mode</th>
                <th>Status</th>
                <th>Size</th>
                <th>SHA-256</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading && !data ? (
                <tr><td colSpan={12} style={{ textAlign: 'center', padding: 24 }}>Loading report inventory...</td></tr>
              ) : reports.length === 0 ? (
                <tr>
                  <td colSpan={12}>
                    <div className="empty-state">
                      <h4>No Reports Found</h4>
                      <p>Official PDF reports are automatically generated when incidents reach terminal resolution or escalation.</p>
                    </div>
                  </td>
                </tr>
              ) : (
                reports.map((r) => (
                  <tr key={r.incident_id}>
                    <td className="mono">{r.report_id}</td>
                    <td className="mono">
                      <a
                        href={`/incidents/${r.incident_id}`}
                        onClick={(e) => {
                          e.preventDefault();
                          onNavigate(`/incidents/${encodeURIComponent(r.incident_id)}`);
                        }}
                      >
                        {r.incident_id}
                      </a>
                    </td>
                    <td style={{ maxWidth: 220 }}>{r.title}</td>
                    <td>{r.service_name}</td>
                    <td><StatusBadge status={r.severity} /></td>
                    <td className="mono" style={{ fontSize: 11 }}>
                      {r.generated_at_utc ? r.generated_at_utc.substring(0, 19).replace('T', ' ') : 'NOT GENERATED'}
                    </td>
                    <td><StatusBadge status={r.final_outcome} /></td>
                    <td><StatusBadge status={r.execution_mode} /></td>
                    <td><StatusBadge status={r.status} /></td>
                    <td className="mono">{r.file_size_bytes ? `${(r.file_size_bytes / 1024).toFixed(1)} KB` : '—'}</td>
                    <td className="mono" style={{ fontSize: 10.5 }}>
                      {r.sha256_hash ? `${r.sha256_hash.slice(0, 12)}...` : '—'}
                    </td>
                    <td>
                      <div style={{ display: 'flex', gap: 4 }}>
                        <button
                          className="btn btn-primary btn-sm"
                          onClick={() => onNavigate(`/reports/${encodeURIComponent(r.incident_id)}`)}
                        >
                          Preview
                        </button>
                        <a
                          className="btn btn-sm"
                          href={api.getReportUrl(r.incident_id, false)}
                          download={`incident_${r.incident_id}.pdf`}
                        >
                          PDF
                        </a>
                        <button
                          className="btn btn-sm"
                          onClick={() => setConfirmRegenId(r.incident_id)}
                        >
                          Regen
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(confirmRegenId)}
        title="Regenerate PDF Report?"
        description={`Regenerate official PDF report for incident '${confirmRegenId}' using persisted Knowledge Base & Audit records.`}
        confirmLabel="Regenerate"
        busy={busyRegen}
        onConfirm={handleRegenerate}
        onCancel={() => setConfirmRegenId(null)}
      />
    </div>
  );
}
