import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import { IconChevronRight, IconWorkflow } from '../components/Icons';

export function OrchestrationPage({ initialIncidentId = null, onNavigate }) {
  const [incidents, setIncidents] = useState([]);
  const [selectedIncId, setSelectedIncId] = useState(initialIncidentId || '');
  const [pipeline, setPipeline] = useState(null);
  const [selectedStageId, setSelectedStageId] = useState('task_a');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let active = true;
    const loadInitial = async () => {
      try {
        const incRes = await api.getIncidents({ limit: 50 });
        if (!active) return;
        const incList = incRes?.incidents || [];
        setIncidents(incList);
        const chosen = initialIncidentId || incList[0]?.incident_id || '';
        setSelectedIncId(chosen);
        const pipeRes = await api.getOrchestrationPipeline(chosen || null);
        if (active) {
          setPipeline(pipeRes);
          setError(null);
        }
      } catch (err) {
        if (active) setError(err);
      } finally {
        if (active) setLoading(false);
      }
    };
    loadInitial();
    return () => {
      active = false;
    };
  }, [initialIncidentId]);

  const handleSelectIncident = async (incId) => {
    setSelectedIncId(incId);
    setLoading(true);
    try {
      const pipeRes = await api.getOrchestrationPipeline(incId || null);
      setPipeline(pipeRes);
      setError(null);
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  };

  if (error) {
    return (
      <div className="banner-alert error">
        <span>Failed to load AI orchestration pipeline: {error.message}</span>
        <button className="btn btn-sm" onClick={() => handleSelectIncident(selectedIncId)}>Retry</button>
      </div>
    );
  }

  const stages = pipeline?.pipeline_stages || [];
  const trace = pipeline?.incident_trace || null;
  const stageTraceMap = trace?.stages || {};
  const activeStageSpec = stages.find((s) => s.stage_id === selectedStageId) || stages[0];
  const activeStageTrace = stageTraceMap[selectedStageId] || null;
  const modelReg = pipeline?.model_registry || {};

  return (
    <div className="stack-v">
      {/* Incident Trace Selector */}
      <div className="panel">
        <div className="panel-body" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
            <label htmlFor="orch-inc-select" style={{ fontWeight: 600, fontSize: 12.5 }}>
              Inspect Incident Pipeline Trace:
            </label>
            <select
              id="orch-inc-select"
              className="select-control"
              value={selectedIncId}
              onChange={(e) => handleSelectIncident(e.target.value)}
              style={{ minWidth: 320 }}
            >
              <option value="">Architecture Blueprint Only (No Incident Selected)</option>
              {incidents.map((inc) => (
                <option key={inc.incident_id} value={inc.incident_id}>
                  {inc.incident_id} — {inc.service_name} ({inc.predicted_fault}, {inc.status})
                </option>
              ))}
            </select>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {trace && <StatusBadge status={trace.execution_mode} />}
            {selectedIncId && (
              <button
                className="btn btn-sm"
                onClick={() => onNavigate(`/incidents/${encodeURIComponent(selectedIncId)}`)}
              >
                Open Full Incident Investigation
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Interactive 8-Stage Pipeline Flow */}
      <div className="panel">
        <div className="panel-header">
          <h3 className="panel-title">
            <IconWorkflow size={15} />
            <span>End-to-End Inference &amp; Recovery Pipeline</span>
          </h3>
          <span className="source-tag">GET /api/orchestration/pipeline</span>
        </div>
        <div className="panel-body">
          {loading && !pipeline ? (
            <div>Loading pipeline architecture...</div>
          ) : (
            <div className="pipeline-flow">
              {stages.map((st, idx) => {
                const tr = stageTraceMap[st.stage_id];
                const isSelected = selectedStageId === st.stage_id;
                return (
                  <React.Fragment key={st.stage_id}>
                    <button
                      className={`pipeline-node ${isSelected ? 'selected' : ''}`}
                      onClick={() => setSelectedStageId(st.stage_id)}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 4 }}>
                        <span className="mono" style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>
                          STAGE {st.order}
                        </span>
                        {tr && <StatusBadge status={tr.status} />}
                      </div>
                      <strong style={{ fontSize: 12.5, color: 'var(--text-primary)' }}>{st.name}</strong>
                      <span style={{ fontSize: 11, color: 'var(--text-secondary)', lineHeight: 1.35 }}>
                        {st.role}
                      </span>
                    </button>
                    {idx < stages.length - 1 && (
                      <div className="pipeline-arrow">
                        <IconChevronRight size={16} />
                      </div>
                    )}
                  </React.Fragment>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Selected Stage Deep-Dive */}
      {activeStageSpec && (
        <div className="panel">
          <div className="panel-header">
            <div>
              <h3 className="panel-title">Stage {activeStageSpec.order}: {activeStageSpec.name}</h3>
              <span className="panel-subtitle">{activeStageSpec.role}</span>
            </div>
            <div style={{ display: 'flex', gap: 8 }}>
              {activeStageSpec.stage_id === 'task_c' && (
                <span className="status-badge status-sim">NON-GNN ARCHITECTURE</span>
              )}
              {activeStageTrace && <StatusBadge status={activeStageTrace.status} />}
            </div>
          </div>
          <div className="panel-body stack-v">
            {activeStageSpec.model && (
              <div className="kv-grid">
                <div className="kv-item">
                  <div className="kv-label">Artifact Identifier</div>
                  <div className="kv-val mono" style={{ fontSize: 12 }}>{activeStageSpec.model.model_id}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Algorithm</div>
                  <div className="kv-val">{activeStageSpec.model.architecture_note}</div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">Features / Estimators</div>
                  <div className="kv-val mono" style={{ fontSize: 12 }}>
                    {activeStageSpec.model.input_feature_count} model features • {JSON.stringify(activeStageSpec.model.estimator_parameters)}
                  </div>
                </div>
                <div className="kv-item">
                  <div className="kv-label">SHA-256 Integrity</div>
                  <div>
                    <StatusBadge
                      status={activeStageSpec.model.integrity_verified ? 'VERIFIED' : 'INTEGRITY_ERROR'}
                      label={activeStageSpec.model.integrity_verified ? 'SHA-256 VERIFIED' : 'VERIFICATION FAILED'}
                    />
                  </div>
                </div>
              </div>
            )}

            {activeStageSpec.stage_id === 'task_c' && (
              <div className="banner-alert info" style={{ marginBottom: 0 }}>
                <span>
                  <strong>Architecture &amp; Calibration Note:</strong> Task C uses a{' '}
                  <b>RandomForestClassifier trained with dependency graph context (non-GNN)</b>. Candidate scores are uncalibrated ranker outputs, not calibrated probabilities.
                </span>
              </div>
            )}

            {!activeStageTrace ? (
              <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>
                Select a recorded incident above to inspect exact stage inputs and outputs (sensitive data redacted).
              </div>
            ) : (
              <div className="grid-2">
                <div>
                  <div className="kv-label" style={{ marginBottom: 6 }}>Stage Input (Redacted)</div>
                  <pre className="json-box">{JSON.stringify(activeStageTrace.input || {}, null, 2)}</pre>
                </div>
                <div>
                  <div className="kv-label" style={{ marginBottom: 6 }}>Stage Output</div>
                  <pre className="json-box">{JSON.stringify(activeStageTrace.output || {}, null, 2)}</pre>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Model Registry & Integrity Manifest Table */}
      <div className="panel">
        <div className="panel-header">
          <div>
            <h3 className="panel-title">Model Registry &amp; Artifact Integrity</h3>
            <span className="panel-subtitle">Source of truth: <code>models/model_integrity_manifest.json</code></span>
          </div>
          <StatusBadge status={modelReg.manifest_status || 'UNVERIFIED'} />
        </div>
        <div className="table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Model ID</th>
                <th>Task</th>
                <th>Algorithm</th>
                <th>Version</th>
                <th>Input Features</th>
                <th>Output Classes / Candidates</th>
                <th>Dataset</th>
                <th>SHA-256 Integrity</th>
                <th>Available</th>
              </tr>
            </thead>
            <tbody>
              {(modelReg.models || []).map((m) => (
                <tr key={m.model_id}>
                  <td className="mono"><strong>{m.model_id}</strong></td>
                  <td>{m.task}</td>
                  <td>{m.architecture_note}</td>
                  <td className="mono">{m.version}</td>
                  <td className="mono">{m.input_feature_count}</td>
                  <td style={{ fontSize: 11.5 }}>{(m.supported_classes || []).join(', ')}</td>
                  <td className="mono" style={{ fontSize: 11.5 }}>{m.dataset_version}</td>
                  <td>
                    <StatusBadge
                      status={m.integrity_verified ? 'VERIFIED' : 'INTEGRITY_ERROR'}
                      label={m.integrity_verified ? 'VERIFIED' : 'FAILED'}
                    />
                    <div className="mono" style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 3 }}>
                      {String(m.actual_sha256 || '').slice(0, 16)}...
                    </div>
                  </td>
                  <td><StatusBadge status={m.available ? 'UP' : 'DOWN'} label={m.available ? 'LOADED' : 'MISSING'} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

