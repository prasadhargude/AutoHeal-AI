import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { StatusBadge } from '../components/StatusBadge';
import { IconDownload, IconFileText, IconWorkflow } from '../components/Icons';

const PANEL_TABS = [
  { id: 'summary', label: 'A. Summary & G. Resolution' },
  { id: 'what_happened', label: 'B. What Happened?' },
  { id: 'diagnosis', label: 'C. AI Diagnosis' },
  { id: 'policy', label: 'D. Recovery Decision' },
  { id: 'execution', label: 'E. Execution' },
  { id: 'verification', label: 'F. Verification' },
  { id: 'timeline', label: 'H. Event Timeline' },
  { id: 'reports', label: 'I. Reports' },
];

export function IncidentDetailPage({ incidentId, onNavigate }) {
  const [data, setData] = useState(null);
  const [activeTab, setActiveTab] = useState('summary');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [confirmRegen, setConfirmRegen] = useState(false);
  const [busyRegen, setBusyRegen] = useState(false);
  const [actionBanner, setActionBanner] = useState(null);

  const loadDetail = async () => {
    setLoading(true);
    try {
      const res = await api.getIncidentDetail(incidentId);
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
    const run = async () => {
      setLoading(true);
      try {
        const res = await api.getIncidentDetail(incidentId);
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
    run();
    return () => {
      active = false;
    };
  }, [incidentId]);

  const handleRegenerate = async () => {
    setBusyRegen(true);
    try {
      await api.regenerateReport(incidentId);
      setConfirmRegen(false);
      setActionBanner('PDF report regenerated successfully.');
      await loadDetail();
    } catch (err) {
      setError(err);
    } finally {
      setBusyRegen(false);
    }
  };

  if (loading && !data) {
    return <div className="panel"><div className="panel-body">Loading incident investigation...</div></div>;
  }

  if (error) {
    return (
      <div className="banner-alert error">
        <span>Failed to load incident '{incidentId}': {error.message}</span>
        <button className="btn btn-sm" onClick={loadDetail}>Retry</button>
      </div>
    );
  }

  if (!data) return null;

  const s = data.summary || {};
  const wh = data.what_happened || {};
  const diag = data.diagnosis || {};
  const pol = data.policy_decision || {};
  const exe = data.execution || {};
  const ver = data.verification || {};
  const fixed = data.what_was_fixed || {};
  const events = data.audit_events || [];
  const rpt = data.report_status || {};

  return (
    <div className="stack-v">
      {actionBanner && (
        <div className="banner-alert info">
          <span>{actionBanner}</span>
          <button className="btn btn-sm" onClick={() => setActionBanner(null)}>Dismiss</button>
        </div>
      )}

      {s.execution_mode === 'UNVERIFIED_LIVE_CLAIM' && (
        <div className="banner-alert error">
          <span>
            <strong>Unverified Live Execution Claim:</strong> This record indicates an execution attempt without verified pre/post container transition or correlated audit proof. Execution outcomes are marked unverified.
          </span>
        </div>
      )}

      {s.is_historical_run && s.infrastructure_mutated && (
        <div className="banner-alert info">
          <span>
            <strong>Historical Authorized Isolated-Lab Record ({String(s.created_at_utc || '').substring(0, 10)}):</strong>{' '}
            Container <code className="mono">{exe.container_id || 'autoheal-demo-target'}</code> restarted under opt-in lab authorization (
            <code className="mono">{exe.pre_started_at}</code> → <code className="mono">{exe.post_started_at}</code>; provenance:{' '}
            <code className="mono">{exe.audit_provenance || s.audit_provenance || 'ACTIVE_AUDIT_STORE'}</code>). Read-only archived evidence; no live container restart was executed in this session.
          </span>
        </div>
      )}

      {(diag.diagnostic_integrity?.ground_truth_mismatch || diag.diagnostic_integrity?.is_contradictory || (diag.diagnostic_integrity?.diagnostic_warnings || []).length > 0) && (
        <div className="banner-alert warning">
          <span>
            <strong>Diagnostic Hypothesis Uncertainty ({diag.hypothesis_status || diag.diagnostic_integrity?.diagnosis_epistemic_status || 'HYPOTHESIS'}):</strong>{' '}
            {diag.diagnostic_integrity?.mismatch_warning ||
              diag.diagnostic_integrity?.contradiction_reasons?.[0] ||
              diag.diagnostic_integrity?.diagnostic_warnings?.[0]}{' '}
            Model outputs are preserved verbatim as unconfirmed hypotheses; protected targets remain blocked.
          </span>
        </div>
      )}

      {/* Investigation Header Card */}
      <div className="panel">
        <div className="panel-body" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 14 }}>
          <div>
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
              <code style={{ fontSize: 15, fontWeight: 700 }}>{s.incident_id}</code>
              <StatusBadge status={s.status} />
              <StatusBadge status={s.execution_mode} />
              <StatusBadge status={s.severity} />
            </div>
            <div style={{ marginTop: 6, fontSize: 12.5, color: 'var(--text-secondary)' }}>
              Service:{' '}
              <a
                href={`/services/${s.service_name}`}
                onClick={(e) => {
                  e.preventDefault();
                  onNavigate(`/services/${encodeURIComponent(s.service_name)}`);
                }}
              >
                <strong>{s.service_name}</strong>
              </a>{' '}
              • Environment: <b>{data.environment}</b> • Correlation ID: <code className="mono">{s.correlation_id || 'NOT RECORDED'}</code>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            <button
              className="btn btn-sm"
              onClick={() => onNavigate(`/orchestration?incident=${encodeURIComponent(incidentId)}`)}
            >
              <IconWorkflow size={13} />
              <span>AI Pipeline Trace</span>
            </button>
            <button
              className="btn btn-sm"
              onClick={() => onNavigate(`/audit?incident=${encodeURIComponent(incidentId)}`)}
            >
              Audit Logs ({events.length})
            </button>
            <button
              className="btn btn-primary btn-sm"
              onClick={() => onNavigate(`/reports/${encodeURIComponent(incidentId)}`)}
            >
              <IconFileText size={13} />
              <span>Open in Reports Center</span>
            </button>
          </div>
        </div>
      </div>

      {/* Sub-Tabs */}
      <div className="sub-tabs" role="tablist">
        {PANEL_TABS.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={activeTab === t.id}
            className={`sub-tab ${activeTab === t.id ? 'active' : ''}`}
            onClick={() => setActiveTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* A. Incident Summary + G. What Was Fixed? */}
      {activeTab === 'summary' && (
        <div className="stack-v">
          <div className="panel">
            <div className="panel-header">
              <h3 className="panel-title">A. Incident Summary</h3>
              <span className="source-tag">GET /api/incidents/{incidentId}</span>
            </div>
            <div className="panel-body">
              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">Incident ID</div>
                  <div className="kv-val mono">{s.incident_id}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Environment</div>
                  <div className="kv-val">{data.environment}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Affected Service</div>
                  <div className="kv-val">{s.service_name}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Detected At (UTC)</div>
                  <div className="kv-val mono" style={{ fontSize: 12 }}>{s.created_at_utc || 'NOT AVAILABLE'}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Closed At (UTC)</div>
                  <div className="kv-val mono" style={{ fontSize: 12 }}>{s.closed_at_utc || 'OPEN / NOT CLOSED'}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Total Duration</div>
                  <div className="kv-val mono">{s.duration_seconds !== null && s.duration_seconds !== undefined ? `${s.duration_seconds} s` : 'NOT AVAILABLE'}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Final Outcome</div>
                  <div><StatusBadge status={s.terminal_outcome} /></div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Infrastructure Mutated</div>
                  <div>
                    <StatusBadge
                      status={s.infrastructure_mutated ? 'ISOLATED_LIVE_LAB' : 'DRY_RUN_SIMULATION'}
                      label={s.infrastructure_mutated ? 'REAL MUTATION (LIVE LAB)' : 'SIMULATED / NO MUTATION'}
                    />
                  </div>
                </div>
              </div>
            </div>
          </div>

          <div className="panel">
            <div className="panel-header">
              <h3 className="panel-title">G. What Was Fixed? (Honest Resolution Assessment)</h3>
              <StatusBadge
                status={
                  s.terminal_outcome === 'RECOVERED_EXTERNALLY'
                    ? 'RECOVERED_EXTERNALLY'
                    : fixed.genuine_live_fix
                      ? 'UP'
                      : fixed.restart_command_succeeded
                        ? 'RESTART_SUCCEEDED_RECOVERY_UNVERIFIED'
                        : fixed.recovery_verified
                          ? 'SIMULATED_RECOVERY'
                          : 'ESCALATED'
                }
                label={
                  s.terminal_outcome === 'RECOVERED_EXTERNALLY'
                    ? 'RECOVERED EXTERNALLY (NO AUTOHEAL MUTATION)'
                    : fixed.genuine_live_fix
                      ? 'GENUINE LIVE FIX VERIFIED'
                      : fixed.restart_command_succeeded
                        ? 'RESTART EXECUTED — SUSTAINED RECOVERY UNVERIFIED'
                        : fixed.recovery_verified
                          ? 'SIMULATED RECOVERY VERIFIED (ZERO MUTATION)'
                          : 'UNRESOLVED / UNVERIFIED'
                }
              />
            </div>
            <div className="panel-body stack-v">
              <div className="grid-3">
                <div className="kv-item">
                  <div className="kv-label">1. Recovery Action Requested</div>
                  <div className="kv-val">
                    <b>{fixed.action_requested ? 'YES' : 'NO'}</b> ({fixed.operation_applied})
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">2. Container Restart Executed</div>
                  <div className="kv-val">
                    <b>{fixed.restart_command_succeeded ? 'YES (Live Restart Command Succeeded)' : s.infrastructure_mutated ? 'UNKNOWN' : 'NO (Dry-Run / Non-Live)'}</b>
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">3. Sustained Recovery Verified</div>
                  <div className="kv-val">
                    <b>{fixed.sustained_recovery_verified ? (s.infrastructure_mutated ? 'YES (Independently Verified)' : 'SIMULATED ONLY') : 'NO (Unverified)'}</b>
                  </div>
                </div>
              </div>
              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">Original Problem</div>
                  <div className="kv-val" style={{ fontWeight: 500 }}>{fixed.original_problem}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Affected Component</div>
                  <div className="kv-val">{fixed.affected_component}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Diagnostic Hypothesis (Unconfirmed Root Cause)</div>
                  <div className="kv-val">{fixed.confirmed_or_suspected_cause}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Recovery Operation Applied</div>
                  <div className="kv-val mono">{fixed.operation_applied}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">What Changed in Target</div>
                  <div className="kv-val" style={{ fontWeight: 500 }}>{fixed.what_changed}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Availability Returned &amp; Verified</div>
                  <div className="kv-val">
                    Availability Returned: <b>{fixed.availability_returned ? 'YES' : 'UNVERIFIED'}</b> • Verified:{' '}
                    <b>{fixed.recovery_verified ? 'YES' : 'NO'}</b>
                  </div>
                </div>
              </div>

              {(fixed.unresolved_items || []).length > 0 && (
                <div className="banner-alert warning" style={{ marginBottom: 0 }}>
                  <div>
                    <strong>Unresolved / Caveats:</strong>
                    <ul style={{ margin: '6px 0 0 18px', padding: 0 }}>
                      {fixed.unresolved_items.map((item, idx) => (
                        <li key={idx}>{item}</li>
                      ))}
                    </ul>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* B. What Happened? */}
      {activeTab === 'what_happened' && (
        <div className="stack-v">
          <div className="panel">
            <div className="panel-header">
              <h3 className="panel-title">B. Failure Detection &amp; Observed Evidence</h3>
            </div>
            <div className="panel-body stack-v">
              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">First Abnormal Signal (UTC)</div>
                  <div className="kv-val mono" style={{ fontSize: 12 }}>{wh.first_abnormal_signal_utc || 'NOT AVAILABLE'}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Threshold Reached (UTC)</div>
                  <div className="kv-val mono" style={{ fontSize: 12 }}>{wh.threshold_reached_utc || 'NOT AVAILABLE'}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Detection Rule &amp; Threshold</div>
                  <div className="kv-val">
                    {wh.trigger_type} ({wh.consecutive_failures ?? '?'} / {wh.failure_threshold ?? 3} failures)
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Initial Error Signature</div>
                  <div className="kv-val">{wh.error_message}</div>
                </div>
              </div>

              <div>
                <div className="kv-label" style={{ marginBottom: 6 }}>Failing Health Probes Captured</div>
                {(wh.failure_probes || []).length === 0 ? (
                  <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>No granular probe rows stored; see audit logs.</div>
                ) : (
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th>Timestamp (UTC)</th>
                          <th>State</th>
                          <th>Latency</th>
                          <th>Error</th>
                        </tr>
                      </thead>
                      <tbody>
                        {wh.failure_probes.map((fp, idx) => (
                          <tr key={idx}>
                            <td className="mono">{fp.timestamp_utc}</td>
                            <td><StatusBadge status={fp.state || 'DEGRADED'} /></td>
                            <td className="mono">{fp.latency_ms !== undefined && fp.latency_ms !== null ? `${Number(fp.latency_ms).toFixed(2)} ms` : 'N/A'}</td>
                            <td>{fp.error || 'Probe failed'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>

              <div className="grid-2">
                <div>
                  <div className="kv-label" style={{ marginBottom: 6 }}>Captured Telemetry Window Features</div>
                  <pre className="json-box">{JSON.stringify(wh.telemetry_window || {}, null, 2)}</pre>
                </div>
                <div className="stack-v">
                  <div>
                    <div className="kv-label" style={{ marginBottom: 6 }}>Error Log References</div>
                    <pre className="json-box">{JSON.stringify(wh.error_log_references || {}, null, 2)}</pre>
                  </div>
                  <div>
                    <div className="kv-label" style={{ marginBottom: 6 }}>Dependency Failures</div>
                    {(wh.dependency_failures || []).length === 0 ? (
                      <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>None observed in telemetry window.</div>
                    ) : (
                      <ul style={{ margin: '4px 0 0 18px', padding: 0 }}>
                        {wh.dependency_failures.map((d, i) => <li key={i}>{d}</li>)}
                      </ul>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* C. AI Diagnosis */}
      {activeTab === 'diagnosis' && (
        <div className="stack-v">
          {!diag.available ? (
            <div className="panel"><div className="panel-body">AI Diagnosis record: NOT AVAILABLE for this incident.</div></div>
          ) : (
            <div className="grid-3">
              <div className="panel">
                <div className="panel-header">
                  <h4 className="panel-title">Task A: Anomaly Detection</h4>
                  <StatusBadge status={diag.anomaly_detection?.is_anomaly ? 'DOWN' : 'UP'} label={diag.anomaly_detection?.is_anomaly ? 'ANOMALY' : 'NOMINAL'} />
                </div>
                <div className="panel-body stack-v" style={{ gap: 8 }}>
                  <div className="kv-item">
                    <div className="kv-label">Model</div>
                    <div className="kv-val mono" style={{ fontSize: 12 }}>{diag.anomaly_detection?.model_id}</div>
                  </div>
                  <div className="kv-item">
                    <div className="kv-label">Score vs Threshold</div>
                    <div className="kv-val mono">
                      {diag.anomaly_detection?.score !== null && diag.anomaly_detection?.score !== undefined
                        ? `${Number(diag.anomaly_detection.score).toFixed(4)} / ${Number(diag.anomaly_detection.threshold).toFixed(4)}`
                        : 'NOT AVAILABLE'}
                    </div>
                  </div>
                </div>
              </div>

              <div className="panel">
                <div className="panel-header">
                  <h4 className="panel-title">Task B: Fault Classification (Hypothesis)</h4>
                  <StatusBadge status="DETECTED" label={`${diag.fault_classification?.predicted_fault || 'N/A'} (HYPOTHESIS)`} />
                </div>
                <div className="panel-body stack-v" style={{ gap: 8 }}>
                  <div className="kv-item">
                    <div className="kv-label">Model &amp; Version</div>
                    <div className="kv-val mono" style={{ fontSize: 12 }}>{diag.fault_classification?.model_id}</div>
                  </div>
                  <div className="kv-item">
                    <div className="kv-label">Confidence (Floor: 0.65)</div>
                    <div className="kv-val mono">
                      {diag.fault_classification?.confidence !== null && diag.fault_classification?.confidence !== undefined
                        ? `${(Number(diag.fault_classification.confidence) * 100).toFixed(2)}%`
                        : 'NOT AVAILABLE'}
                    </div>
                  </div>
                  <div>
                    <div className="kv-label" style={{ marginBottom: 4 }}>Class Distribution</div>
                    <pre className="json-box">{JSON.stringify(diag.fault_classification?.probabilities || {}, null, 2)}</pre>
                  </div>
                </div>
              </div>

              <div className="panel">
                <div className="panel-header">
                  <h4 className="panel-title">Task C: Root-Cause Ranker</h4>
                  <span className="source-tag">NON-GNN</span>
                </div>
                <div className="panel-body stack-v" style={{ gap: 8 }}>
                  <div className="kv-item">
                    <div className="kv-label">Algorithm</div>
                    <div className="kv-val" style={{ fontSize: 12 }}>{diag.root_cause_ranking?.algorithm}</div>
                  </div>
                  <div className="kv-item">
                    <div className="kv-label">Top-1 Candidate &amp; Margin</div>
                    <div className="kv-val mono">
                      {diag.root_cause_ranking?.top1_candidate} (margin: {diag.root_cause_ranking?.confidence_margin ?? 'N/A'})
                    </div>
                  </div>
                  <div>
                    <div className="kv-label" style={{ marginBottom: 4 }}>Candidate Ranker Scores (Uncalibrated)</div>
                    <pre className="json-box">{JSON.stringify(diag.root_cause_ranking?.candidate_scores || {}, null, 2)}</pre>
                  </div>
                </div>
              </div>
            </div>
          )}

          {diag.available && (
            <div className="panel">
              <div className="panel-header">
                <h4 className="panel-title">Diagnostic Integrity &amp; Telemetry Limitations</h4>
                <StatusBadge
                  status={
                    diag.diagnostic_integrity?.is_contradictory
                      ? 'ESCALATED'
                      : (diag.diagnostic_integrity?.ground_truth_mismatch || (diag.diagnostic_integrity?.diagnostic_warnings || []).length > 0)
                        ? 'DEGRADED'
                        : 'VERIFIED'
                  }
                  label={
                    diag.diagnostic_integrity?.is_contradictory
                      ? 'CONTRADICTION FLAGGED'
                      : (diag.diagnostic_integrity?.ground_truth_mismatch || (diag.diagnostic_integrity?.diagnostic_warnings || []).length > 0)
                        ? 'WARNINGS / HYPOTHESIS ONLY'
                        : 'HYPOTHESIS — CONSISTENCY PASS'
                  }
                />
              </div>
              <div className="panel-body stack-v">
                {((diag.diagnostic_integrity?.contradiction_reasons || []).length > 0 ||
                  (diag.diagnostic_integrity?.diagnostic_warnings || []).length > 0 ||
                  diag.diagnostic_integrity?.scenario_ground_truth) && (
                  <div className="banner-alert warning" style={{ marginBottom: 0 }}>
                    <div>
                      <strong>Diagnostic Warnings &amp; Scenario Comparison (Actual Model Output Preserved):</strong>
                      {diag.diagnostic_integrity?.scenario_ground_truth && (
                        <div style={{ marginTop: 4, fontSize: 12 }}>
                          Reference Scenario Expects: <code className="mono">{diag.diagnostic_integrity.scenario_ground_truth.expected_fault}</code> on{' '}
                          <code className="mono">{diag.diagnostic_integrity.scenario_ground_truth.expected_root_cause}</code> •
                          Mismatch Flag: <b>{String(Boolean(diag.diagnostic_integrity.ground_truth_mismatch))}</b> • Epistemic Status:{' '}
                          <code className="mono">{diag.diagnostic_integrity.diagnosis_epistemic_status || 'HYPOTHESIS'}</code>
                        </div>
                      )}
                      <ul style={{ margin: '6px 0 0 18px', padding: 0 }}>
                        {[
                          ...(diag.diagnostic_integrity?.contradiction_reasons || []),
                          ...(diag.diagnostic_integrity?.diagnostic_warnings || []),
                        ].map((w, idx) => (
                          <li key={idx}>{w}</li>
                        ))}
                      </ul>
                    </div>
                  </div>
                )}
                <div className="grid-2">
                  <div>
                    <div className="kv-label" style={{ marginBottom: 6 }}>Evidence Signals Used ({(diag.diagnostic_integrity?.evidence_signals || []).length})</div>
                    <pre className="json-box">{JSON.stringify(diag.diagnostic_integrity?.evidence_signals || [], null, 2)}</pre>
                  </div>
                  <div>
                    <div className="kv-label" style={{ marginBottom: 6 }}>Telemetry Gaps Imputed ({(diag.diagnostic_integrity?.telemetry_gaps || []).length})</div>
                    <pre className="json-box">{JSON.stringify(diag.diagnostic_integrity?.telemetry_gaps || [], null, 2)}</pre>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* D. Recovery Decision */}
      {activeTab === 'policy' && (
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">D. Deterministic Policy Evaluation &amp; Safety Gates</h3>
            <StatusBadge status={pol.outcome} />
          </div>
          <div className="panel-body stack-v">
            <div className="kv-grid">
              <div className="kv-item">
                <div className="kv-label">Proposed Action &amp; Target</div>
                <div className="kv-val mono">{pol.proposed_action || 'NONE'} → {pol.target_service}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Allow / Deny Reason</div>
                <div className="kv-val" style={{ fontWeight: 500 }}>{pol.risk_reason}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Confidence Gate (&gt;= {pol.confidence_gate?.threshold})</div>
                <div className="kv-val">
                  {pol.confidence_gate?.confidence ?? 'N/A'} — {pol.confidence_gate?.passed === true ? 'PASS' : pol.confidence_gate?.passed === false ? 'BLOCKED' : 'UNKNOWN'}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Target Allowlist Check</div>
                <div className="kv-val">
                  Permitted: {String(pol.target_allowlist?.in_allowlist)} • Protected: {String(pol.target_allowlist?.is_protected)}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Cooldown &amp; Retry Limits</div>
                <div className="kv-val mono" style={{ fontSize: 12 }}>
                  Target: {pol.cooldown_and_retry?.per_target_cooldown_seconds}s | Global: {pol.cooldown_and_retry?.global_cooldown_seconds}s | Max Retries: {pol.cooldown_and_retry?.max_retries_per_incident}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Emergency Interlock State</div>
                <div className="kv-val">{pol.emergency_interlock?.message}</div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* E. Execution */}
      {activeTab === 'execution' && (
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">E. Remediation Execution Trace</h3>
            <StatusBadge status={exe.status} />
          </div>
          <div className="panel-body stack-v">
            <div className="kv-grid">
              <div className="kv-item">
                <div className="kv-label">Adapter &amp; Mode</div>
                <div className="kv-val mono">{exe.adapter} ({exe.execution_origin || exe.execution_mode})</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Action ID &amp; Type</div>
                <div className="kv-val mono">{exe.action_id || 'N/A'} • {exe.action_type || 'NONE'}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Infrastructure Mutated</div>
                <div className="kv-val">
                  {exe.infrastructure_mutated
                    ? (exe.is_historical_run
                        ? `TRUE (Historical Authorized Isolated Lab — Container ${exe.container_id || 'verified'})`
                        : 'TRUE (Isolated Lab Target Mutated)')
                    : 'FALSE (Zero Real Mutation)'}
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Duration &amp; Exit Code</div>
                <div className="kv-val mono">
                  {exe.duration_ms !== null && exe.duration_ms !== undefined ? `${Number(exe.duration_ms).toFixed(2)} ms` : 'N/A'} (Exit: {exe.command_exit_code ?? 'N/A'})
                </div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Started At (UTC)</div>
                <div className="kv-val mono" style={{ fontSize: 12 }}>{exe.started_at_utc || 'NOT AVAILABLE'}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Finished At (UTC)</div>
                <div className="kv-val mono" style={{ fontSize: 12 }}>{exe.finished_at_utc || 'NOT AVAILABLE'}</div>
              </div>
            </div>

            <div>
              <div className="kv-label" style={{ marginBottom: 4 }}>Sanitized Execution Output</div>
              <pre className="json-box">{exe.output_message || exe.error_message || 'No execution output recorded.'}</pre>
            </div>

            <div className="grid-2">
              <div>
                <div className="kv-label" style={{ marginBottom: 4 }}>Pre-Action State</div>
                <pre className="json-box">{JSON.stringify(exe.pre_action_state || {}, null, 2)}</pre>
              </div>
              <div>
                <div className="kv-label" style={{ marginBottom: 4 }}>Post-Action State</div>
                <pre className="json-box">{JSON.stringify(exe.post_action_state || {}, null, 2)}</pre>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* F. Verification */}
      {activeTab === 'verification' && (
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">F. Sustained Health Verification Evidence</h3>
            <StatusBadge status={ver.is_verified ? 'VERIFIED' : 'FAILED'} label={ver.status} />
          </div>
          <div className="panel-body stack-v">
            <div className="kv-grid">
              <div className="kv-item">
                <div className="kv-label">Healthy Samples Observed</div>
                <div className="kv-val mono">{ver.consecutive_healthy_samples ?? 0} / {ver.required_consecutive_samples ?? 3}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Verified At (UTC)</div>
                <div className="kv-val mono" style={{ fontSize: 12 }}>{ver.verified_at_utc || 'NOT VERIFIED'}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Recovery Duration</div>
                <div className="kv-val mono">{ver.recovery_duration_seconds !== null && ver.recovery_duration_seconds !== undefined ? `${ver.recovery_duration_seconds} s` : 'N/A'}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Measured Evidence</div>
                <div className="kv-val mono" style={{ fontSize: 12 }}>{JSON.stringify(ver.measured_evidence || {})}</div>
              </div>
            </div>

            <div>
              <div className="kv-label" style={{ marginBottom: 6 }}>Post-Action Verification Sample History</div>
              {ver.verification_limitation && (
                <div className="banner-alert warning" style={{ marginBottom: 10 }}>
                  <span><strong>Verification Limitation:</strong> {ver.verification_limitation}</span>
                </div>
              )}
              {(ver.sample_history || []).length === 0 ? (
                <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                  Individual verification sample rows were not captured (sample_history is empty []); recorded aggregate count: {ver.consecutive_healthy_samples ?? 0}. Sustained recovery is NOT labeled as verified.
                </div>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Sample #</th>
                        <th>Timestamp (UTC)</th>
                        <th>Status</th>
                        <th>HTTP Code</th>
                        <th>Latency</th>
                      </tr>
                    </thead>
                    <tbody>
                      {ver.sample_history.map((sm, idx) => (
                        <tr key={idx}>
                          <td className="mono">#{idx + 1}</td>
                          <td className="mono">{sm.timestamp_utc}</td>
                          <td><StatusBadge status={sm.is_healthy ? 'UP' : 'DOWN'} /></td>
                          <td className="mono">{sm.status_code ?? 'N/A'}</td>
                          <td className="mono">{sm.latency_ms !== undefined ? `${sm.latency_ms} ms` : 'N/A'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* H. Incident Event Timeline */}
      {activeTab === 'timeline' && (
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">H. Chronological Audit Event Timeline ({events.length})</h3>
            <button className="btn btn-sm" onClick={() => onNavigate(`/audit?incident=${encodeURIComponent(incidentId)}`)}>
              Open in Audit &amp; Logs
            </button>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Timestamp (UTC)</th>
                  <th>Component</th>
                  <th>Event Type</th>
                  <th>Lifecycle</th>
                  <th>Message</th>
                </tr>
              </thead>
              <tbody>
                {events.length === 0 ? (
                  <tr><td colSpan={5} style={{ textAlign: 'center', padding: 20 }}>No audit events stored for this incident.</td></tr>
                ) : (
                  events.map((ev, idx) => (
                    <tr key={idx}>
                      <td className="mono" style={{ fontSize: 11.5 }}>{ev.timestamp_utc}</td>
                      <td><code className="source-tag">{ev.component}</code></td>
                      <td className="mono"><strong>{ev.event_type}</strong></td>
                      <td>{ev.lifecycle_state ? <StatusBadge status={ev.lifecycle_state} /> : '—'}</td>
                      <td>{ev.message}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* I. Reports Link Card (strictly no giant inline PDF embedding) */}
      {activeTab === 'reports' && (
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">I. Official Incident PDF Report</h3>
            <StatusBadge status={rpt.status || 'NOT_GENERATED'} />
          </div>
          <div className="panel-body stack-v">
            <div className="kv-grid">
              <div className="kv-item">
                <div className="kv-label">Report ID</div>
                <div className="kv-val mono">{rpt.report_id || `rep-${incidentId.slice(0, 8)}`}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">Generation Status</div>
                <div><StatusBadge status={rpt.status || 'NOT_GENERATED'} /></div>
              </div>
              <div className="kv-item">
                <div className="kv-label">File Size</div>
                <div className="kv-val mono">{rpt.file_size_bytes ? `${rpt.file_size_bytes} bytes` : 'N/A'}</div>
              </div>
              <div className="kv-item">
                <div className="kv-label">SHA-256 Checksum</div>
                <div className="kv-val mono" style={{ fontSize: 11 }}>{rpt.sha256_hash || 'NOT GENERATED'}</div>
              </div>
            </div>
            <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
              <button
                className="btn btn-primary"
                onClick={() => onNavigate(`/reports/${encodeURIComponent(incidentId)}`)}
              >
                <IconFileText size={14} />
                <span>Preview in Reports Center</span>
              </button>
              <a
                className="btn"
                href={api.getReportUrl(incidentId, false)}
                download={`incident_${incidentId}.pdf`}
              >
                <IconDownload size={14} />
                <span>Download PDF</span>
              </a>
              <button className="btn" onClick={() => setConfirmRegen(true)}>
                Regenerate PDF Report
              </button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmRegen}
        title="Regenerate Official PDF Incident Report?"
        description={`This will recompile the PDF artifact for '${incidentId}' from persisted Knowledge Base and Audit records without deleting history.`}
        confirmLabel="Regenerate PDF"
        busy={busyRegen}
        onConfirm={handleRegenerate}
        onCancel={() => setConfirmRegen(false)}
      />
    </div>
  );
}

