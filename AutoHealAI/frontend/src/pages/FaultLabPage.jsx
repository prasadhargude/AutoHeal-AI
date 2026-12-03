import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { StatusBadge } from '../components/StatusBadge';
import { IconFlask, IconLock } from '../components/Icons';

export function FaultLabPage({ onNavigate }) {
  const [scenariosData, setScenariosData] = useState(null);
  const [historyData, setHistoryData] = useState(null);
  const [selectedScenarioId, setSelectedScenarioId] = useState('SCN_SVC_CRASH_WEB');
  const [selectedMode, setSelectedMode] = useState('dry_run'); // 'observe_only' | 'dry_run'
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [running, setRunning] = useState(false);
  const [lastResult, setLastResult] = useState(null);
  const [error, setError] = useState(null);

  const loadLab = async () => {
    try {
      const [scRes, histRes] = await Promise.all([
        api.getFaultLabScenarios(),
        api.getFaultLabHistory(),
      ]);
      setScenariosData(scRes);
      setHistoryData(histRes);
      setError(null);
    } catch (err) {
      setError(err);
    }
  };

  useEffect(() => {
    let active = true;
    Promise.all([
      api.getFaultLabScenarios(),
      api.getFaultLabHistory(),
    ])
      .then(([scRes, histRes]) => {
        if (!active) return;
        setScenariosData(scRes);
        setHistoryData(histRes);
        setError(null);
      })
      .catch((err) => {
        if (active) setError(err);
      });
    return () => {
      active = false;
    };
  }, []);

  const scenarios = scenariosData?.scenarios || [];
  const activeScenario = scenarios.find((s) => s.scenario_id === selectedScenarioId) || scenarios[0];

  const handleRunSimulation = async () => {
    if (!activeScenario) return;
    setRunning(true);
    setError(null);
    try {
      const res = await api.simulateDryRun({
        scenario_id: activeScenario.scenario_id,
        target_service: activeScenario.allowed_targets[0] || 'web-service',
        mode: selectedMode,
      });
      setLastResult(res);
      setConfirmOpen(false);
      await loadLab();
    } catch (err) {
      setError(err);
      setConfirmOpen(false);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="stack-v">
      {error && (
        <div className="banner-alert error">
          <span>{error.message}</span>
          <button className="btn btn-sm" onClick={() => setError(null)}>Dismiss</button>
        </div>
      )}

      {lastResult && (
        <div className="banner-alert info">
          <div>
            <strong>Dry-Run Simulation Recorded:</strong> Incident <code>{lastResult.incident_id}</code> executed in{' '}
            <code>{lastResult.mode}</code> mode (<code>infrastructure_mutated=false</code>).
          </div>
          <button
            className="btn btn-primary btn-sm"
            onClick={() => onNavigate(`/incidents/${encodeURIComponent(lastResult.incident_id)}`)}
          >
            Inspect Full Incident Trace →
          </button>
        </div>
      )}

      {/* Operating Modes Matrix */}
      <div className="grid-3">
        {(scenariosData?.operating_modes || []).map((om) => {
          const isBrowserSelectable = om.browser_enabled;
          const isSelected = selectedMode === om.mode;
          return (
            <div
              key={om.mode}
              className="panel"
              style={{
                borderColor: isSelected ? 'var(--accent-primary)' : undefined,
                cursor: isBrowserSelectable ? 'pointer' : 'default',
              }}
              onClick={() => {
                if (isBrowserSelectable) setSelectedMode(om.mode);
              }}
            >
              <div className="panel-header">
                <h4 className="panel-title">{om.label}</h4>
                <StatusBadge
                  status={om.infrastructure_mutated ? 'ISOLATED_LIVE_LAB' : isBrowserSelectable ? 'DRY_RUN_SIMULATION' : 'OBSERVE_ONLY'}
                  label={om.browser_enabled ? (isSelected ? 'SELECTED' : 'AVAILABLE') : 'CLI ONLY'}
                />
              </div>
              <div className="panel-body">
                <p style={{ margin: '0 0 8px', fontSize: 12.5, color: 'var(--text-secondary)' }}>
                  {om.description}
                </p>
                <div className="mono" style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                  infrastructure_mutated: <b>{String(om.infrastructure_mutated)}</b>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Controlled Scenario Runner + Catalog */}
      <div className="panel">
        <div className="panel-header">
          <div>
            <h3 className="panel-title">
              <IconFlask size={15} />
              <span>Registered Fault Scenarios &amp; Controlled Simulation</span>
            </h3>
            <span className="panel-subtitle">
              Browser simulations strictly run in <code>observe_only</code> or <code>dry_run</code> mode. Live mutations to PostgreSQL, core services, or observability are prohibited.
            </span>
          </div>
          <span className="source-tag">GET /api/fault-lab/scenarios</span>
        </div>

        <div className="panel-body stack-v">
          {activeScenario && (
            <div
              style={{
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border-strong)',
                borderRadius: 8,
                padding: 16,
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: 16,
                flexWrap: 'wrap',
              }}
            >
              <div style={{ maxWidth: 680 }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 6 }}>
                  <code className="mono" style={{ fontWeight: 700 }}>{activeScenario.scenario_id}</code>
                  <StatusBadge status={activeScenario.status} />
                  <StatusBadge status={selectedMode === 'dry_run' ? 'DRY_RUN_SIMULATION' : 'OBSERVE_ONLY'} />
                </div>
                <div style={{ fontWeight: 600, fontSize: 14 }}>{activeScenario.title}</div>
                <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', marginTop: 4 }}>
                  {activeScenario.description}
                </div>
                <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 6 }}>
                  Target: <code>{activeScenario.allowed_targets.join(', ')}</code> • Expected Class:{' '}
                  <code>{activeScenario.expected_diagnosis_class}</code> • Permitted Action:{' '}
                  <code>{activeScenario.permitted_recovery_option}</code>
                </div>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: 6, alignItems: 'flex-end' }}>
                <button
                  className="btn btn-primary"
                  disabled={!activeScenario.dry_run_simulation_supported || running}
                  onClick={() => setConfirmOpen(true)}
                >
                  {selectedMode === 'dry_run'
                    ? 'Execute Dry-Run Simulation'
                    : 'Execute Observe-Only Simulation'}
                </button>
                {!activeScenario.dry_run_simulation_supported && (
                  <span style={{ fontSize: 11, color: 'var(--status-degraded)' }}>
                    Scenario unsupported by trained fault classes (blocked/experimental).
                  </span>
                )}
              </div>
            </div>
          )}

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Scenario ID</th>
                  <th>Fault Name</th>
                  <th>Target</th>
                  <th>Expected Telemetry Signature</th>
                  <th>Expected Diagnosis</th>
                  <th>Permitted Recovery</th>
                  <th>Restrictions / Status</th>
                </tr>
              </thead>
              <tbody>
                {scenarios.map((sc) => (
                  <tr
                    key={sc.scenario_id}
                    className="clickable"
                    style={{
                      background: sc.scenario_id === selectedScenarioId ? 'var(--accent-muted)' : undefined,
                    }}
                    onClick={() => setSelectedScenarioId(sc.scenario_id)}
                  >
                    <td className="mono"><strong>{sc.scenario_id}</strong></td>
                    <td>{sc.title}</td>
                    <td className="mono">{sc.allowed_targets.join(', ')}</td>
                    <td style={{ fontSize: 12, maxWidth: 260 }}>{sc.expected_telemetry_signature}</td>
                    <td className="mono" style={{ fontSize: 11.5 }}>{sc.expected_diagnosis_class}</td>
                    <td className="mono" style={{ fontSize: 11.5 }}>{sc.permitted_recovery_option}</td>
                    <td>
                      <StatusBadge status={sc.status} />
                      {sc.status_reason && (
                        <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 3 }}>
                          {sc.status_reason}
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Isolated Live Lab Boundary Notice */}
      <div className="panel">
        <div className="panel-header">
          <h3 className="panel-title">
            <IconLock size={15} />
            <span>Isolated Live Lab Boundary (Operator CLI Only)</span>
          </h3>
          <StatusBadge status="OBSERVE_ONLY" label="NO BROWSER MUTATION" />
        </div>
        <div className="panel-body">
          <p style={{ margin: '0 0 8px', fontSize: 12.5, color: 'var(--text-secondary)' }}>
            Live container restarts are never exposed as one-click browser triggers for production/core services (PostgreSQL, web-service, ai-service, api-gateway, Prometheus, Grafana, Tempo). Only the isolated disposable target <code>autoheal-demo-target</code> supports opt-in live lab verification via CLI with explicit operator confirmation (<code>RESTART AUTOHEAL DEMO TARGET</code>).
          </p>
        </div>
      </div>

      {/* Fault Run History */}
      <div className="panel">
        <div className="panel-header">
          <h3 className="panel-title">Fault &amp; Simulation Run History ({historyData?.total ?? 0})</h3>
          <span className="source-tag">GET /api/fault-lab/history</span>
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Incident / Run ID</th>
                <th>Target</th>
                <th>Opened (UTC)</th>
                <th>Mode (Live vs Simulated)</th>
                <th>AI Diagnosis</th>
                <th>Outcome</th>
                <th>Report</th>
              </tr>
            </thead>
            <tbody>
              {(historyData?.runs || []).length === 0 ? (
                <tr><td colSpan={7} style={{ textAlign: 'center', padding: 20 }}>No runs recorded yet.</td></tr>
              ) : (
                historyData.runs.map((run) => (
                  <tr
                    key={run.incident_id}
                    className="clickable"
                    onClick={() => onNavigate(`/incidents/${encodeURIComponent(run.incident_id)}`)}
                  >
                    <td className="mono">{run.incident_id}</td>
                    <td>{run.service_name}</td>
                    <td className="mono" style={{ fontSize: 11.5 }}>{String(run.created_at_utc || '').substring(0, 19).replace('T', ' ')}</td>
                    <td><StatusBadge status={run.execution_mode} /></td>
                    <td>{run.predicted_fault}</td>
                    <td><StatusBadge status={run.terminal_outcome} /></td>
                    <td><StatusBadge status={run.report_status} /></td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Execute Controlled Non-Mutating Simulation?"
        description={
          activeScenario
            ? `Runs '${activeScenario.scenario_id}' targeting '${activeScenario.allowed_targets[0]}' in '${selectedMode}' mode through the real ServiceMonitor, AI Orchestrator, Safety Policy, Knowledge Base, and PDF Report Service. Zero real Docker containers or databases will be modified (infrastructure_mutated=false).`
            : ''
        }
        confirmLabel="Run Simulation"
        busy={running}
        onConfirm={handleRunSimulation}
        onCancel={() => setConfirmOpen(false)}
      />
    </div>
  );
}
