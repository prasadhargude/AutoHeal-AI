-- ==============================================================================
-- AutoHeal AI — Experiment Ground Truth & Lifecycle Event Mirror
-- Migration: V2__experiment_ground_truth.sql
-- Description: Secondary relational store for experiments, manifests, and lifecycle events.
-- Note: The host-side append-only journal is the authoritative ground truth.
--       This schema serves as a secondary mirror and is non-blocking.
-- ==============================================================================

CREATE TABLE IF NOT EXISTS experiments (
    experiment_id VARCHAR(64) PRIMARY KEY,
    schema_version VARCHAR(16) NOT NULL DEFAULT '1.0.0',
    scenario_id VARCHAR(64) NOT NULL,
    fault_type VARCHAR(64) NOT NULL,
    target_service VARCHAR(64) NOT NULL,
    expected_root_cause_service VARCHAR(64),
    expected_affected_services JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at_utc TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    baseline_started_at_utc TIMESTAMPTZ,
    injection_requested_at_utc TIMESTAMPTZ,
    fault_started_at_utc TIMESTAMPTZ,
    fault_ended_at_utc TIMESTAMPTZ,
    post_fault_started_at_utc TIMESTAMPTZ,
    completed_at_utc TIMESTAMPTZ,
    configured_duration_seconds NUMERIC(10, 3) NOT NULL,
    observed_duration_seconds NUMERIC(10, 3),
    config_hash VARCHAR(64) NOT NULL,
    code_revision VARCHAR(64),
    injection_succeeded BOOLEAN NOT NULL DEFAULT FALSE,
    impact_observed BOOLEAN NOT NULL DEFAULT FALSE,
    cleanup_succeeded BOOLEAN NOT NULL DEFAULT FALSE,
    telemetry_complete BOOLEAN NOT NULL DEFAULT FALSE,
    quality_status VARCHAR(32) NOT NULL DEFAULT 'PENDING',
    quality_reasons JSONB NOT NULL DEFAULT '[]'::jsonb,
    parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(32) NOT NULL DEFAULT 'CREATED'
);

CREATE INDEX IF NOT EXISTS idx_experiments_fault_type ON experiments(fault_type);
CREATE INDEX IF NOT EXISTS idx_experiments_target_service ON experiments(target_service);
CREATE INDEX IF NOT EXISTS idx_experiments_created_at ON experiments(created_at_utc DESC);
CREATE INDEX IF NOT EXISTS idx_experiments_quality_status ON experiments(quality_status);

CREATE TABLE IF NOT EXISTS experiment_events (
    id BIGSERIAL PRIMARY KEY,
    experiment_id VARCHAR(64) NOT NULL REFERENCES experiments(experiment_id) ON DELETE CASCADE,
    event_type VARCHAR(64) NOT NULL,
    timestamp_utc TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_experiment_events_exp_id ON experiment_events(experiment_id, timestamp_utc ASC);
CREATE INDEX IF NOT EXISTS idx_experiment_events_type ON experiment_events(event_type);
