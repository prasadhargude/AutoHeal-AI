import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import { IconBarChart } from '../components/Icons';

export function ModelsEvaluationPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.getModelsEvaluation();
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
    api.getModelsEvaluation()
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
        <span>Failed to load model evaluation data: {error.message}</span>
        <button className="btn btn-sm" onClick={load}>Retry</button>
      </div>
    );
  }

  if (loading && !data) {
    return <div className="panel"><div className="panel-body">Loading research benchmarks and model metadata...</div></div>;
  }

  const res = data?.research_evaluation || {};
  const ovh = data?.system_overhead || {};
  const reg = data?.model_registry || {};
  const meta = res.metadata || {};
  const c1 = res.comparison_1_anomaly_detection || {};
  const c2 = res.comparison_2_fault_classification || {};
  const c3 = res.comparison_3_root_cause_ranking || {};
  const c4 = res.comparison_4_modality_ablation || {};
  const c5 = res.comparison_5_safety_gate_ablation || {};

  return (
    <div className="stack-v">
      <div className="banner-alert info" style={{ marginBottom: 0 }}>
        <span>
          <strong>Source Attribution:</strong> Metrics below are loaded directly from held-out benchmark artifacts (
          <code>{data?.research_source_file}</code> and <code>{data?.overhead_source_file}</code>), strictly separated from live runtime operational telemetry.
        </span>
        <span className="source-tag">Dataset {meta.dataset_version}</span>
      </div>

      {/* Dataset Partition Summary */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <span className="kpi-label">Total Episodes / Windows</span>
          <div className="kpi-value">{meta.total_episodes_count} / {meta.total_windows_count}</div>
          <span className="kpi-foot">Seed: {meta.random_seed}</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Train Partition</span>
          <div className="kpi-value">{meta.train_episodes_count} ep</div>
          <span className="kpi-foot">{meta.train_windows_count} windows</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Validation Partition</span>
          <div className="kpi-value">{meta.val_episodes_count} ep</div>
          <span className="kpi-foot">{meta.val_windows_count} windows</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Strict Held-Out Test</span>
          <div className="kpi-value">{meta.test_episodes_count} ep</div>
          <span className="kpi-foot">{meta.test_windows_count} windows</span>
        </div>
        <div className="kpi-card">
          <span className="kpi-label">Telemetry Completeness</span>
          <div className="kpi-value">{ovh.telemetry_data_quality?.overall_completeness_percentage?.toFixed(1)}%</div>
          <span className="kpi-foot">Loss rate: {(ovh.telemetry_data_quality?.overall_telemetry_loss_rate * 100)?.toFixed(1)}%</span>
        </div>
      </div>

      {/* Comparison 1 & 2 */}
      <div className="grid-2">
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">
              <IconBarChart size={15} />
              <span>Task A: Anomaly Detection (Held-Out n={c1.sample_size})</span>
            </h3>
          </div>
          <div className="panel-body stack-v" style={{ gap: 10 }}>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Method</th>
                    <th>Accuracy</th>
                    <th>Precision</th>
                    <th>Recall</th>
                    <th>F1 (95% CI)</th>
                    <th>FPR</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><strong>Isolation Forest</strong></td>
                    <td className="mono">{(c1.isolation_forest?.accuracy * 100).toFixed(2)}%</td>
                    <td className="mono">{(c1.isolation_forest?.precision * 100).toFixed(2)}%</td>
                    <td className="mono">{(c1.isolation_forest?.recall * 100).toFixed(2)}%</td>
                    <td className="mono">
                      {c1.isolation_forest?.f1_score?.toFixed(4)} [{c1.isolation_forest?.f1_ci_95?.join(', ')}]
                    </td>
                    <td className="mono">{(c1.isolation_forest?.false_positive_rate * 100).toFixed(2)}%</td>
                  </tr>
                  <tr>
                    <td>Fixed Threshold Rules</td>
                    <td className="mono">{(c1.fixed_threshold_rules?.accuracy * 100).toFixed(2)}%</td>
                    <td className="mono">{(c1.fixed_threshold_rules?.precision * 100).toFixed(2)}%</td>
                    <td className="mono">{(c1.fixed_threshold_rules?.recall * 100).toFixed(2)}%</td>
                    <td className="mono">
                      {c1.fixed_threshold_rules?.f1_score?.toFixed(4)} [{c1.fixed_threshold_rules?.f1_ci_95?.join(', ')}]
                    </td>
                    <td className="mono">{(c1.fixed_threshold_rules?.false_positive_rate * 100).toFixed(2)}%</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
              McNemar test: stat={c1.statistical_tests?.mcnemar?.statistic}, p={c1.statistical_tests?.mcnemar?.p_value}{' '}
              ({c1.statistical_tests?.mcnemar?.significant ? 'Statistically Significant' : 'Not Significant'}). Confusion Matrix (IF): TN={c1.isolation_forest?.confusion_matrix?.tn}, FP={c1.isolation_forest?.confusion_matrix?.fp}, FN={c1.isolation_forest?.confusion_matrix?.fn}, TP={c1.isolation_forest?.confusion_matrix?.tp}.
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">Task B: Fault Classification (Held-Out n={c2.sample_size})</h3>
          </div>
          <div className="panel-body stack-v" style={{ gap: 10 }}>
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Model</th>
                    <th>Accuracy</th>
                    <th>Macro F1 (95% CI)</th>
                    <th>Weighted F1</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><strong>Random Forest</strong></td>
                    <td className="mono">{(c2.random_forest?.overall_accuracy * 100).toFixed(2)}%</td>
                    <td className="mono">{c2.random_forest?.macro_f1?.toFixed(4)} [{c2.random_forest?.macro_f1_ci_95?.join(', ')}]</td>
                    <td className="mono">{c2.random_forest?.weighted_f1?.toFixed(4)}</td>
                  </tr>
                  <tr>
                    <td>Decision Tree Baseline</td>
                    <td className="mono">{(c2.decision_tree_baseline?.overall_accuracy * 100).toFixed(2)}%</td>
                    <td className="mono">{c2.decision_tree_baseline?.macro_f1?.toFixed(4)} [{c2.decision_tree_baseline?.macro_f1_ci_95?.join(', ')}]</td>
                    <td className="mono">{c2.decision_tree_baseline?.weighted_f1?.toFixed(4)}</td>
                  </tr>
                  <tr>
                    <td>Rule-Based Heuristics</td>
                    <td className="mono">{(c2.rule_based_heuristics?.overall_accuracy * 100).toFixed(2)}%</td>
                    <td className="mono">{c2.rule_based_heuristics?.macro_f1?.toFixed(4)} [{c2.rule_based_heuristics?.macro_f1_ci_95?.join(', ')}]</td>
                    <td className="mono">{c2.rule_based_heuristics?.weighted_f1?.toFixed(4)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
              RF vs Rules McNemar: stat={c2.statistical_tests?.rf_vs_rules_mcnemar?.statistic}, p={c2.statistical_tests?.rf_vs_rules_mcnemar?.p_value} (Significant). RF vs DT: p={c2.statistical_tests?.rf_vs_dt_mcnemar?.p_value} (Non-significant difference on n=132).
            </div>
          </div>
        </div>
      </div>

      {/* Comparison 3, 4 & 5 */}
      <div className="grid-3">
        <div className="panel">
          <div className="panel-header">
            <h4 className="panel-title">Task C: Root-Cause Ranking</h4>
            <span className="status-badge status-sim">NON-GNN</span>
          </div>
          <div className="panel-body stack-v" style={{ gap: 8 }}>
            <div className="kv-item">
              <div className="kv-label">Dependency-Aware RF (n={c3.sample_size})</div>
              <div className="kv-val mono">
                Top-1: {(c3.dependency_aware_ranker?.top1_accuracy * 100).toFixed(2)}% • Top-2: {(c3.dependency_aware_ranker?.top2_accuracy * 100).toFixed(2)}% • MRR: {c3.dependency_aware_ranker?.mean_reciprocal_rank}
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Feature-Only Baseline</div>
              <div className="kv-val mono">
                Top-1: {(c3.feature_only_baseline?.top1_accuracy * 100).toFixed(2)}% • Top-2: {(c3.feature_only_baseline?.top2_accuracy * 100).toFixed(2)}% • MRR: {c3.feature_only_baseline?.mean_reciprocal_rank}
              </div>
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h4 className="panel-title">Modality Ablation</h4>
          </div>
          <div className="panel-body stack-v" style={{ gap: 8 }}>
            <div className="kv-item">
              <div className="kv-label">Metrics Only</div>
              <div className="kv-val mono">F1: {c4.metrics_only?.f1_score} (P: {c4.metrics_only?.precision}, R: {c4.metrics_only?.recall})</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Metrics + Logs / Combined</div>
              <div className="kv-val mono">F1: {c4.combined_multimodal?.f1_score} (P: {c4.combined_multimodal?.precision}, R: {c4.combined_multimodal?.recall})</div>
            </div>
            <div style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
              {(c4.documented_limitations || []).slice(0, 2).join(' ')}
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h4 className="panel-title">Safety Gate Ablation</h4>
          </div>
          <div className="panel-body stack-v" style={{ gap: 8 }}>
            <div className="kv-item">
              <div className="kv-label">With Safety Gate (n={c5.with_safety_gate?.total_windows_evaluated})</div>
              <div className="kv-val">
                Approved: {c5.with_safety_gate?.actions_approved_dry_run} • Unallowlisted: {c5.with_safety_gate?.unallowlisted_actions_dispatched} • Cooldowns enforced: {c5.with_safety_gate?.cooldown_enforcements}
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Without Safety Gate (Sim)</div>
              <div className="kv-val" style={{ color: 'var(--status-down)' }}>
                Naive actions: {c5.without_safety_gate_simulation?.naive_actions_dispatched} • Unallowlisted: {c5.without_safety_gate_simulation?.unallowlisted_targets_dispatched} • Cooldown violations: {c5.without_safety_gate_simulation?.cooldown_violations}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* System Overhead Benchmarks */}
      <div className="panel">
        <div className="panel-header">
          <h3 className="panel-title">System Overhead &amp; Inference Latency Benchmarks ({ovh.metadata?.benchmark_iterations} iterations)</h3>
          <span className="source-tag">{ovh.metadata?.environment}</span>
        </div>
        <div className="panel-body">
          <div className="kv-grid">
            <div className="kv-item">
              <div className="kv-label">Memory Delta (Models Loaded)</div>
              <div className="kv-val mono">+{ovh.system_memory_overhead?.model_artifacts_memory_delta_mb} MB (Load: {ovh.system_memory_overhead?.model_load_latency_ms} ms)</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">End-to-End Orchestrator Latency</div>
              <div className="kv-val mono">
                p50: {ovh.model_inference_latency_ms?.end_to_end_orchestrator?.p50_median_ms} ms • p95: {ovh.model_inference_latency_ms?.end_to_end_orchestrator?.p95_ms} ms • p99: {ovh.model_inference_latency_ms?.end_to_end_orchestrator?.p99_ms} ms
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Task A / Task B Inference p50</div>
              <div className="kv-val mono">
                IF: {ovh.model_inference_latency_ms?.isolation_forest_anomaly_detection?.p50_median_ms} ms • RF: {ovh.model_inference_latency_ms?.random_forest_fault_classification?.p50_median_ms} ms
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Operator API Endpoint Latency (n={ovh.api_endpoint_latency_ms?.requests_measured})</div>
              <div className="kv-val mono">
                p50: {ovh.api_endpoint_latency_ms?.p50_median_ms} ms • p90: {ovh.api_endpoint_latency_ms?.p90_ms} ms • p95: {ovh.api_endpoint_latency_ms?.p95_ms} ms
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Model Validation Confusion Matrix & Lineage */}
      <div className="panel">
        <div className="panel-header">
          <h3 className="panel-title">Model Artifact Metadata &amp; Integrity Status</h3>
          <StatusBadge status={reg.manifest_status} />
        </div>
        <div className="panel-body stack-v">
          {(reg.models || []).map((m) => (
            <div key={m.model_id} className="kv-item">
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginBottom: 8 }}>
                <div>
                  <strong className="mono">{m.model_id}</strong> — {m.task} ({m.architecture_note})
                </div>
                <StatusBadge status={m.integrity_verified ? 'VERIFIED' : 'INTEGRITY_ERROR'} />
              </div>
              <div className="mono" style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6 }}>
                SHA-256: {m.actual_sha256} • Saved: {m.saved_at_utc} • Dataset: {m.dataset_version} ({m.task_scope})
              </div>
              {m.validation_metrics && (
                <pre className="json-box" style={{ maxHeight: 160 }}>
                  {JSON.stringify(m.validation_metrics, null, 2)}
                </pre>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
