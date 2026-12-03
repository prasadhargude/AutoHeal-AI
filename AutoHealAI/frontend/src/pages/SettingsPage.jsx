import React, { useEffect, useState } from 'react';
import { api } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import { IconLock, IconSettings } from '../components/Icons';

export function SettingsPage() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await api.getSettings();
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
    api.getSettings()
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
        <span>Failed to load system configuration: {error.message}</span>
        <button className="btn btn-sm" onClick={load}>Retry</button>
      </div>
    );
  }

  if (loading && !data) {
    return <div className="panel"><div className="panel-body">Loading system settings...</div></div>;
  }

  const app = data?.application || {};
  const mon = data?.monitoring || {};
  const saf = data?.safety_and_recovery || {};
  const mi = data?.model_integrity || {};
  const stor = data?.storage_and_retention || {};

  return (
    <div className="stack-v">
      <div className="banner-alert info" style={{ marginBottom: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <IconLock size={15} />
          <span>
            <strong>Protected Governance Control:</strong> Safety thresholds, dry-run enforcement, and the emergency interlock cannot be disabled via browser toggles. Changes require backend environment/sentinel governance.
          </span>
        </div>
        <span className="source-tag">GET /api/settings</span>
      </div>

      <div className="grid-2">
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">
              <IconSettings size={15} />
              <span>Application &amp; Environment</span>
            </h3>
          </div>
          <div className="panel-body kv-grid">
            <div className="kv-item">
              <div className="kv-label">Platform Name</div>
              <div className="kv-val">{app.name} v{app.version}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Environment Profile</div>
              <div className="kv-val mono">{app.environment_profile}</div>
            </div>
            <div className="kv-item" style={{ gridColumn: '1 / -1' }}>
              <div className="kv-label">Approved Academic Title</div>
              <div className="kv-val">{app.academic_title}</div>
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">Safety &amp; Emergency Interlock</h3>
            <StatusBadge
              status={saf.emergency_interlock_enabled ? 'UP' : 'EMERGENCY_STOPPED'}
              label={saf.emergency_interlock_enabled ? 'INTERLOCK PERMITTED' : 'EMERGENCY STOPPED'}
            />
          </div>
          <div className="panel-body kv-grid">
            <div className="kv-item">
              <div className="kv-label">Recovery Default Mode</div>
              <div className="kv-val">{saf.dry_run_default ? 'DRY-RUN (Simulated)' : 'OPT-IN LAB'}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Interlock Env &amp; Sentinel</div>
              <div className="kv-val mono" style={{ fontSize: 11.5 }}>
                {saf.interlock_env_var} • Sentinel Active: {String(saf.sentinel_active)}
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Confidence &amp; Retry Bounds</div>
              <div className="kv-val mono" style={{ fontSize: 12 }}>
                Min Conf: {saf.min_classifier_confidence} • Max Retries: {saf.max_retries_per_incident}
              </div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Cooldowns &amp; Hourly Budget</div>
              <div className="kv-val mono" style={{ fontSize: 12 }}>
                {saf.per_target_cooldown_seconds}s / {saf.global_cooldown_seconds}s • {saf.hourly_mutation_budget}/hr
              </div>
            </div>
          </div>
        </div>
      </div>

      <div className="grid-2">
        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">Monitoring &amp; Verification Policy</h3>
            <StatusBadge status={mon.is_running ? 'UP' : 'DEGRADED'} label={mon.is_running ? 'ACTIVE' : 'STANDBY'} />
          </div>
          <div className="panel-body kv-grid">
            <div className="kv-item">
              <div className="kv-label">Registered Services</div>
              <div className="kv-val">{mon.registered_service_count}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Default Polling Interval</div>
              <div className="kv-val mono">{mon.default_polling_interval_seconds}s</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Incident Failure Threshold</div>
              <div className="kv-val">{mon.consecutive_failure_threshold} consecutive failures</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Recovery Verification Required</div>
              <div className="kv-val">{mon.consecutive_recovery_threshold} consecutive healthy samples</div>
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-header">
            <h3 className="panel-title">Model Integrity &amp; Storage Retention</h3>
            <StatusBadge status={mi.manifest_status} />
          </div>
          <div className="panel-body kv-grid">
            <div className="kv-item">
              <div className="kv-label">Verified Model Artifacts</div>
              <div className="kv-val">{mi.verified_models} / {mi.total_models} verified</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Knowledge Base Storage</div>
              <div className="kv-val mono" style={{ fontSize: 11.5 }}>{stor.knowledge_base_store}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">PDF Reports Store</div>
              <div className="kv-val mono" style={{ fontSize: 11.5 }}>{stor.reports_store}</div>
            </div>
            <div className="kv-item">
              <div className="kv-label">Audit Secret Redaction</div>
              <div className="kv-val">{stor.secrets_redaction_active ? 'ENABLED (Active)' : 'DISABLED'}</div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
