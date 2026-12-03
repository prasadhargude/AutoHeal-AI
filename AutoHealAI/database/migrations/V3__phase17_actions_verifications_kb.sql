-- ==============================================================================
-- AutoHeal AI — Phase 17 Actions, Verifications, and Knowledge Base Schema
-- Migration: V3__phase17_actions_verifications_kb.sql
-- Description: Core tables for typed action requests, execution telemetry,
--              sustained multi-sample verifications, and knowledge base audit trails.
-- ==============================================================================

-- ------------------------------------------------------------------------------
-- 1. Actions: Executed or proposed recovery actions with idempotency
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS actions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    action_id VARCHAR(64) UNIQUE NOT NULL,
    incident_id VARCHAR(64) NOT NULL,
    action_type VARCHAR(64) NOT NULL,
    target VARCHAR(64) NOT NULL,
    policy_version VARCHAR(32) NOT NULL DEFAULT 'v1.0.0',
    status VARCHAR(32) NOT NULL DEFAULT 'PROPOSED',
    requested_by VARCHAR(64) NOT NULL DEFAULT 'SYSTEM',
    idempotency_key VARCHAR(128) NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMPTZ,
    duration_ms NUMERIC(10, 2) DEFAULT 0.0,
    command_exit_code INTEGER,
    pre_action_state JSONB DEFAULT '{}'::jsonb,
    post_action_state JSONB DEFAULT '{}'::jsonb,
    parameters JSONB DEFAULT '{}'::jsonb,
    output_message TEXT,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_actions_incident_id ON actions(incident_id);
CREATE INDEX IF NOT EXISTS idx_actions_idempotency_key ON actions(idempotency_key);
CREATE INDEX IF NOT EXISTS idx_actions_target ON actions(target);
CREATE INDEX IF NOT EXISTS idx_actions_status ON actions(status);

-- ------------------------------------------------------------------------------
-- 2. Verifications: Multi-sample sustained post-action verification outcomes
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS verifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    verification_id VARCHAR(64) UNIQUE NOT NULL,
    action_id VARCHAR(64) NOT NULL REFERENCES actions(action_id) ON DELETE CASCADE,
    incident_id VARCHAR(64) NOT NULL,
    status VARCHAR(32) NOT NULL,
    sampled_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    consecutive_healthy INTEGER NOT NULL DEFAULT 0,
    error_ratio NUMERIC(6, 4) DEFAULT 0.0,
    latency_p95 NUMERIC(10, 2) DEFAULT 0.0,
    dependency_health BOOLEAN NOT NULL DEFAULT TRUE,
    recovery_duration_seconds NUMERIC(10, 3) DEFAULT 0.0,
    measured_evidence JSONB DEFAULT '{}'::jsonb,
    failure_reasons JSONB DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_verifications_action_id ON verifications(action_id);
CREATE INDEX IF NOT EXISTS idx_verifications_incident_id ON verifications(incident_id);
CREATE INDEX IF NOT EXISTS idx_verifications_status ON verifications(status);

-- ------------------------------------------------------------------------------
-- 3. Knowledge Base Records: Traceable incident learning records
-- ------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS knowledge_base_records (
    id BIGSERIAL PRIMARY KEY,
    record_id VARCHAR(64) UNIQUE NOT NULL,
    incident_id VARCHAR(64) NOT NULL,
    record_type VARCHAR(32) NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_kb_records_incident_id ON knowledge_base_records(incident_id);
CREATE INDEX IF NOT EXISTS idx_kb_records_type ON knowledge_base_records(record_type);
CREATE INDEX IF NOT EXISTS idx_kb_records_created_at ON knowledge_base_records(created_at DESC);
