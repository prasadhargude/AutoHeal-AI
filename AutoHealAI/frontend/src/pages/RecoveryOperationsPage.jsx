import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import { IconChevronRight, IconShieldCheck } from '../components/Icons';

export function RecoveryOperationsPage({ onNavigate }) {
  const [data, setData] = useState(null);
  const [selectedOp, setSelectedOp] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.getRecoveryOperations();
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
    api.getRecoveryOperations()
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

  if (error) {
    return (
      <div className="banner-alert error">
        <span>Failed to load recovery operations: {error.message}</span>
        <button className="btn btn-sm" onClick={load}>Retry</button>
      </div>
    );
  }

  if (loading && !data) {
    return <div className="panel"><div className="panel-body">Loading recovery operations...</div></div>;
  }

  const c = data?.counts || {};
  const sp = data?.safety_policy || {};
  const sm = data?.state_machine || {};
  const ops = data?.operations || [];

  const mainLifecycleOrder = [
    'DETECTED',
    'DIAGNOSED',
    'ROOT_CAUSE_RANKED',
    'POLICY_EVALUATION',
    'ACTION_PROPOSED',
    'AWAITING_APPROVAL',
    'DRY_RUN',
    'VERIFICATION',
    'RESOLVED',
  ];

  return (
    <div className="stack-v">
      {/* Action Outcome Counters */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <span className="kpi-label">Proposed Actions</span>
          <div className="kpi-value">{c.proposed ?? 0}</div>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Policy Approved</span>
          <div className="kpi-value" style={{ color: 'var(--status-up)' }}>{c.approved ?? 0}</div>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Denied / Blocked</span>
          <div className="kpi-value" style={{ color: 'var(--status-degraded)' }}>{c.denied_or_blocked ?? 0}</div>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Verified Recoveries</span>
          <div className="kpi-value" style={{ color: 'var(--status-up)' }}>{c.successful_recoveries ?? 0}</div>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Failed</span>
          <div className="kpi-value" style={{ color: 'var(--status-down)' }}>{c.failed ?? 0}</div>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Escalated</span>
          <div className="kpi-value" style={{ color: 'var(--status-degraded)' }}>{c.escalated ?? 0}</div>
        </div>
      </div>

      {/* Recovery State Machine */}
      <div className="panel">
        <div className="panel-header">
          <h3 className="panel-title">Authoritative Recovery Lifecycle State Machine</h3>
          <span className="source-tag">recovery_controller.contracts.IncidentStateMachine</span>
        </div>
        <div className="panel-body">
          <div className="pipeline-flow">
            {mainLifecycleOrder.map((st, idx) => (
              <React.Fragment key={st}>
                <div className="pipeline-node" style={{ minWidth: 135, cursor: 'default' }}>
                  <span className="mono" style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>STATE {idx + 1}</span>
                  <strong style={{ fontSize: 11.5 }}>{st}</strong>
                  <span style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                    Next: {(sm.transitions?.[st] || []).join(', ') || 'TERMINAL'}
                  </span>
                </div>
                {idx < mainLifecycleOrder.length - 1 && (
                  <div className="pipeline-arrow"><IconChevronRight size={15} /></div>
                )}
              </React.Fragment>
            ))}
          </div>
        </div>
      </div>

      {/* Authoritative Safety Policy Panel */}
      <div className="panel">
        <div className="panel-header">
          <div>
            <h3 className="panel-title">
              <IconShieldCheck size={15} />
              <span>Deterministic Safety Policy &amp; Guardrails (Read-Only)</span>
            </h3>
            <span className="panel-subtitle">Policy rules cannot be overridden from the browser.</span>
          </div>
          <StatusBadge
            status={sp.recovery_enabled ? 'UP' : 'EMERGENCY_STOPPED'}
            label={sp.emergency_interlock_state}
          />
        </div>
        <div className="panel-body stack-v">
          <div className="kv-grid">
            <div className="kv-item">
              <div className="kv-label">Dry-Run Default</div>
              <div className="kv-val">{sp.dry_run_default ? 'ENABLED (Dry-Run Default)' : 'OPT-IN LAB'}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Confidence Threshold Floor</div>
              <div className="kv-val mono">&gt;= {sp.confidence_threshold}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Cooldowns (Tier 1 &amp; Tier 2)</div>
              <div className="kv-val mono">{sp.per_target_cooldown_seconds}s target / {sp.global_cooldown_seconds}s cluster</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Retry &amp; Hourly Budget (Tier 3/4)</div>
              <div className="kv-val mono">{sp.max_retries_per_incident} retries / {sp.hourly_mutation_budget_limit} mutations per hr</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Supported Fault Taxonomy</div>
              <div className="kv-val mono" style={{ fontSize: 11.5 }}>{(sp.supported_fault_taxonomy || []).join(', ')}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Permitted Targets Allowlist</div>
              <div className="kv-val mono" style={{ fontSize: 11.5 }}>{(sp.permitted_targets || []).join(', ')}</div>
            </div>
          </div>

          <div>
            <div className="kv-label" style={{ marginBottom: 6 }}>Protected Infrastructure (Strictly Prohibited from Auto-Mutation)</div>
            <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
              {(sp.protected_infrastructure || []).map((p) => (
                <code key={p} className="source-tag" style={{ color: 'var(--status-down)', borderColor: 'var(--status-down-border)' }}>
                  {p}
                </code>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Operations Execution Log */}
      <div className="panel">
        <div className="panel-header">
          <h3 className="panel-title">Recovery Operations &amp; Execution Log ({ops.length})</h3>
          <span className="source-tag">GET /api/recovery/operations</span>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Incident ID</th>
                <th>Target</th>
                <th>Policy Decision</th>
                <th>Proposed Action</th>
                <th>Execution Mode</th>
                <th>Mutated?</th>
                <th>Verification</th>
                <th>Detail</th>
              </tr>
            </thead>
            <tbody>
              {ops.length === 0 ? (
                <tr><td colSpan={8} style={{ textAlign: 'center', padding: 20 }}>No recovery operations recorded.</td></tr>
              ) : (
                ops.map((op) => (
                  <tr key={op.incident_id}>
                    <td className="mono">
                      <a
                        href={`/incidents/${op.incident_id}`}
                        onClick={(e) => {
                          e.preventDefault();
                          onNavigate(`/incidents/${encodeURIComponent(op.incident_id)}`);
                        }}
                      >
                        {op.incident_id}
                      </a>
                    </td>
                    <td>{op.service_name}</td>
                    <td><StatusBadge status={op.policy_decision} /></td>
                    <td className="mono">{op.proposed_action || 'NONE'}</td>
                    <td><StatusBadge status={op.execution_mode} /></td>
                    <td>
                      <StatusBadge
                        status={op.infrastructure_mutated ? 'ISOLATED_LIVE_LAB' : 'DRY_RUN_SIMULATION'}
                        label={op.infrastructure_mutated ? 'TRUE' : 'FALSE'}
                      />
                    </td>
                    <td><StatusBadge status={op.verification_status} /></td>
                    <td>
                      <button className="btn btn-sm" onClick={() => setSelectedOp(op)}>
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {selectedOp && (
        <div className="panel">
          <div className="panel-header">
            <h4 className="panel-title">Action Summary: {selectedOp.incident_id}</h4>
            <button className="btn btn-sm" onClick={() => setSelectedOp(null)}>Close</button>
          </div>
          <div className="panel-body">
            <pre className="json-box">{JSON.stringify(selectedOp, null, 2)}</pre>
          </div>
        </div>
      )}
    </div>
  );
}
