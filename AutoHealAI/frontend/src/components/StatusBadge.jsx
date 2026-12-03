import React from 'react';
import { IconAlertTriangle, IconCheckCircle, IconHelpCircle, IconXCircle } from './Icons';

const STATUS_MAP = {
  UP: { cls: 'status-up', Icon: IconCheckCircle },
  HEALTHY: { cls: 'status-up', Icon: IconCheckCircle },
  RESOLVED: { cls: 'status-up', Icon: IconCheckCircle },
  RESOLVED_AFTER_RECOVERY: { cls: 'status-up', Icon: IconCheckCircle },
  SUCCESS: { cls: 'status-up', Icon: IconCheckCircle },
  COMPLETED: { cls: 'status-up', Icon: IconCheckCircle },
  APPROVED: { cls: 'status-up', Icon: IconCheckCircle },
  VERIFIED: { cls: 'status-up', Icon: IconCheckCircle },
  GENERATED: { cls: 'status-up', Icon: IconCheckCircle },
  ISOLATED_LIVE_LAB: { cls: 'status-up', Icon: IconCheckCircle },
  HISTORICAL_AUTHORIZED_LAB_RUN: { cls: 'status-up', Icon: IconCheckCircle },
  UNVERIFIED_LIVE_CLAIM: { cls: 'status-down', Icon: IconXCircle },
  UNVERIFIED: { cls: 'status-down', Icon: IconXCircle },
  SUPPORTED: { cls: 'status-up', Icon: IconCheckCircle },

  DEGRADED: { cls: 'status-degraded', Icon: IconAlertTriangle },
  ESCALATED: { cls: 'status-degraded', Icon: IconAlertTriangle },
  DETECTED: { cls: 'status-degraded', Icon: IconAlertTriangle },
  INVESTIGATING: { cls: 'status-degraded', Icon: IconAlertTriangle },
  VERIFYING: { cls: 'status-degraded', Icon: IconAlertTriangle },
  PENDING: { cls: 'status-degraded', Icon: IconAlertTriangle },
  ABSTAINED: { cls: 'status-degraded', Icon: IconAlertTriangle },
  EXPERIMENTAL: { cls: 'status-degraded', Icon: IconAlertTriangle },
  RECOVERED_EXTERNALLY: { cls: 'status-degraded', Icon: IconAlertTriangle },
  RESTART_EXECUTED_UNVERIFIED: { cls: 'status-degraded', Icon: IconAlertTriangle },
  RESTART_SUCCEEDED_RECOVERY_UNVERIFIED: { cls: 'status-degraded', Icon: IconAlertTriangle },
  UNVERIFIED_EMPTY_SAMPLE_HISTORY: { cls: 'status-degraded', Icon: IconAlertTriangle },

  DOWN: { cls: 'status-down', Icon: IconXCircle },
  FAILED: { cls: 'status-down', Icon: IconXCircle },
  BLOCKED: { cls: 'status-down', Icon: IconXCircle },
  DENIED: { cls: 'status-down', Icon: IconXCircle },
  EMERGENCY_STOPPED: { cls: 'status-down', Icon: IconXCircle },
  INTEGRITY_ERROR: { cls: 'status-down', Icon: IconXCircle },
  CRITICAL: { cls: 'status-down', Icon: IconXCircle },
  HIGH: { cls: 'status-degraded', Icon: IconAlertTriangle },

  SIMULATED_RECOVERY: { cls: 'status-sim', Icon: IconHelpCircle },
  DRY_RUN_SIMULATION: { cls: 'status-sim', Icon: IconHelpCircle },
  SIMULATED_DRY_RUN: { cls: 'status-sim', Icon: IconHelpCircle },
  POLICY_GATED: { cls: 'status-sim', Icon: IconAlertTriangle },
  OBSERVE_ONLY: { cls: 'status-neutral', Icon: IconHelpCircle },
};

export function StatusBadge({ status, label = null }) {
  const normalized = String(status || 'UNKNOWN').toUpperCase();
  const entry = STATUS_MAP[normalized] || { cls: 'status-neutral', Icon: IconHelpCircle };
  const IconComp = entry.Icon;
  return (
    <span className={`status-badge ${entry.cls}`}>
      <IconComp size={12} />
      <span>{label || normalized}</span>
    </span>
  );
}

