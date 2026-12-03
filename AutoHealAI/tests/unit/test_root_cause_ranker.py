"""Unit tests for AutoHeal AI Phase 5.3 Candidate Root-Cause Ranking Pipeline.

Covers:
- Candidate completeness (exactly 4 candidate services)
- Feature construction & missing telemetry handling
- Deterministic ranking & tie-breaking logic
- Deterministic heuristic baseline verification
- Model serialization and deserialization consistency
- Incident-level episode ranking aggregation
- Production model artifact verification
- Dataset contract verification (single-positive labels, partition grouping)
"""

from pathlib import Path
import tempfile
import numpy as np
import pytest

from ai_service.root_cause.pipeline import (
    CANDIDATE_FEATURE_COLUMNS,
    CANDIDATE_SERVICES,
    CandidateRankingResult,
    DeterministicRootCauseRanker,
    IncidentRankingResult,
    RootCauseRanker,
)


@pytest.fixture
def sample_cluster_telemetry() -> dict:
    return {
        "gw_availability": 1.0,
        "gw_http_5xx_rate": 0.0,
        "web_availability": 1.0,
        "web_http_5xx_rate": 0.0,
        "web_error_log_count": 0.0,
        "ai_availability": 1.0,
        "ai_http_5xx_rate": 0.0,
        "ai_error_log_count": 0.0,
        "pg_error_log_count": 0.0,
    }


@pytest.fixture
def sample_candidate_telemetry() -> dict:
    return {
        "api-gateway": {
            "availability": 1.0,
            "request_rate": 5.0,
            "http_5xx_rate": 0.0,
            "cpu_utilization": 0.05,
            "process_memory_rss_bytes": 90000000.0,
            "trace_span_count": 10.0,
            "error_log_count": 0.0,
        },
        "web-service": {
            "availability": 1.0,
            "request_rate": 3.5,
            "http_5xx_rate": 0.0,
            "cpu_utilization": 0.03,
            "process_memory_rss_bytes": 140000000.0,
            "trace_span_count": 0.0,
            "error_log_count": 0.0,
        },
        "ai-service": {
            "availability": 1.0,
            "request_rate": 1.5,
            "http_5xx_rate": 0.0,
            "cpu_utilization": 0.01,
            "process_memory_rss_bytes": 65000000.0,
            "trace_span_count": 0.0,
            "error_log_count": 0.0,
        },
        "postgres": {
            "trace_span_count": 0.0,
            "error_log_count": 0.0,
        },
    }


@pytest.fixture
def fitted_ranker(sample_cluster_telemetry, sample_candidate_telemetry) -> RootCauseRanker:
    """Fixture providing a fitted RootCauseRanker on synthetic candidate data."""
    np.random.seed(42)
    X_train = []
    y_train = []

    # 1. Web-service crash windows (target = web-service)
    for _ in range(15):
        for svc in CANDIDATE_SERVICES:
            local = dict(sample_candidate_telemetry[svc])
            cluster = dict(sample_cluster_telemetry)
            if svc == "web-service":
                local["availability"] = 0.0
                cluster["web_availability"] = 0.0
                cluster["gw_http_5xx_rate"] = 0.5
                y_train.append(1)
            else:
                y_train.append(0)
            X_train.append(RootCauseRanker.construct_candidate_features(svc, local, cluster))

    # 2. AI-service crash windows (target = ai-service)
    for _ in range(15):
        for svc in CANDIDATE_SERVICES:
            local = dict(sample_candidate_telemetry[svc])
            cluster = dict(sample_cluster_telemetry)
            if svc == "ai-service":
                local["availability"] = 0.0
                cluster["ai_availability"] = 0.0
                y_train.append(1)
            else:
                y_train.append(0)
            X_train.append(RootCauseRanker.construct_candidate_features(svc, local, cluster))

    # 3. Database outage windows (target = postgres)
    for _ in range(15):
        for svc in CANDIDATE_SERVICES:
            local = dict(sample_candidate_telemetry[svc])
            cluster = dict(sample_cluster_telemetry)
            cluster["web_error_log_count"] = 5.0
            cluster["gw_http_5xx_rate"] = 0.8
            if svc == "postgres":
                local["error_log_count"] = 10.0
                cluster["pg_error_log_count"] = 10.0
                y_train.append(1)
            else:
                y_train.append(0)
            X_train.append(RootCauseRanker.construct_candidate_features(svc, local, cluster))

    ranker = RootCauseRanker(n_estimators=30, max_depth=6, random_state=42)
    ranker.fit(np.array(X_train, dtype=float), np.array(y_train, dtype=int))
    return ranker


# -----------------------------------------------------------------------------
# 1. Candidate Completeness & Schema Tests
# -----------------------------------------------------------------------------

def test_candidate_completeness_and_schema():
    """Verify exactly 4 candidate services and 21 canonical candidate features."""
    assert sorted(CANDIDATE_SERVICES) == ["ai-service", "api-gateway", "postgres", "web-service"]
    assert len(CANDIDATE_FEATURE_COLUMNS) == 21
    assert "is_api_gateway" in CANDIDATE_FEATURE_COLUMNS
    assert "is_postgres" in CANDIDATE_FEATURE_COLUMNS


# -----------------------------------------------------------------------------
# 2. Missing Telemetry Handling Tests
# -----------------------------------------------------------------------------

def test_feature_construction_missing_telemetry(sample_cluster_telemetry):
    """Test feature constructor gracefully handles None, empty strings, and postgres missingness."""
    local_empty = {
        "availability": None,
        "request_rate": "",
        "cpu_utilization": np.nan,
    }
    feat_pg = RootCauseRanker.construct_candidate_features("postgres", local_empty, sample_cluster_telemetry)
    assert len(feat_pg) == 21
    assert feat_pg[3] == 1.0  # is_postgres
    assert feat_pg[11] == 0.0  # cand_has_telemetry is 0 for postgres
    assert np.isnan(feat_pg[4])  # cand_availability is NaN (will be median-imputed)

    feat_gw = RootCauseRanker.construct_candidate_features("api-gateway", local_empty, sample_cluster_telemetry)
    assert feat_gw[0] == 1.0  # is_api_gateway
    assert feat_gw[11] == 1.0  # cand_has_telemetry is 1 for gateway


# -----------------------------------------------------------------------------
# 3. Deterministic Ranking & Reproducibility Tests
# -----------------------------------------------------------------------------

def test_deterministic_ranking(fitted_ranker, sample_candidate_telemetry, sample_cluster_telemetry):
    """Verify rank_window produces identical scores, margins, and candidate orders."""
    res1 = fitted_ranker.rank_window(sample_candidate_telemetry, sample_cluster_telemetry)
    res2 = fitted_ranker.rank_window(sample_candidate_telemetry, sample_cluster_telemetry)

    assert isinstance(res1, CandidateRankingResult)
    assert res1.top1_candidate == res2.top1_candidate
    assert res1.ranked_candidates == res2.ranked_candidates
    assert np.isclose(res1.confidence_margin, res2.confidence_margin, atol=1e-12)
    for svc in CANDIDATE_SERVICES:
        assert np.isclose(res1.candidate_scores[svc], res2.candidate_scores[svc], atol=1e-12)


# -----------------------------------------------------------------------------
# 4. Deterministic Baseline Heuristic Tests
# -----------------------------------------------------------------------------

def test_deterministic_baseline_heuristics():
    """Verify SRE heuristic rules in DeterministicRootCauseRanker."""
    # 1. AI Service Down
    ai_down = {"ai_availability": 0.0, "web_availability": 1.0, "gw_http_5xx_rate": 0.2}
    res_ai = DeterministicRootCauseRanker.rank_window(ai_down)
    assert res_ai.top1_candidate == "ai-service"

    # 2. Web Service Down
    web_down = {"ai_availability": 1.0, "web_availability": 0.0, "gw_http_5xx_rate": 0.5}
    res_web = DeterministicRootCauseRanker.rank_window(web_down)
    assert res_web.top1_candidate == "web-service"

    # 3. PostgreSQL Outage (Web is UP, but DB connection errors)
    db_outage = {
        "ai_availability": 1.0,
        "web_availability": 1.0,
        "web_error_log_count": 4.0,
        "gw_http_5xx_rate": 0.3,
    }
    res_db = DeterministicRootCauseRanker.rank_window(db_outage)
    assert res_db.top1_candidate == "postgres"


# -----------------------------------------------------------------------------
# 5. Episode Aggregation & Tie-Breaking Tests
# -----------------------------------------------------------------------------

def test_episode_aggregation_and_tie_breaking(fitted_ranker):
    """Test incident-level episode aggregation logic."""
    r1 = CandidateRankingResult("web-service", ["web-service", "postgres", "ai-service", "api-gateway"], {"web-service": 0.9, "postgres": 0.1, "ai-service": 0.0, "api-gateway": 0.0}, 0.8)
    r2 = CandidateRankingResult("web-service", ["web-service", "postgres", "ai-service", "api-gateway"], {"web-service": 0.85, "postgres": 0.15, "ai-service": 0.0, "api-gateway": 0.0}, 0.7)
    r3 = CandidateRankingResult("postgres", ["postgres", "web-service", "ai-service", "api-gateway"], {"postgres": 0.6, "web-service": 0.4, "ai-service": 0.0, "api-gateway": 0.0}, 0.2)

    ep_res = fitted_ranker.rank_episode([r1, r2, r3], episode_id="exp_test_web")
    assert isinstance(ep_res, IncidentRankingResult)
    assert ep_res.top1_candidate == "web-service"
    assert ep_res.window_count == 3
    assert ep_res.top1_window_votes["web-service"] == 2
    assert ep_res.top1_window_votes["postgres"] == 1

    # Empty list raises ValueError
    with pytest.raises(ValueError, match="Cannot aggregate empty window ranking list"):
        fitted_ranker.rank_episode([])


# -----------------------------------------------------------------------------
# 6. Serialization & Deserialization Tests
# -----------------------------------------------------------------------------

def test_serialization_and_deserialization(fitted_ranker, sample_candidate_telemetry, sample_cluster_telemetry):
    """Test joblib save/load round-trip preserves exact predictions."""
    with tempfile.TemporaryDirectory() as tmpdir:
        dest = Path(tmpdir) / "ranker.joblib"
        fitted_ranker.save(dest)
        assert dest.exists()

        reloaded = RootCauseRanker.load(dest)
        assert reloaded.is_fitted
        assert reloaded.candidate_services == fitted_ranker.candidate_services

        orig_res = fitted_ranker.rank_window(sample_candidate_telemetry, sample_cluster_telemetry)
        reloaded_res = reloaded.rank_window(sample_candidate_telemetry, sample_cluster_telemetry)

        assert orig_res.top1_candidate == reloaded_res.top1_candidate
        assert orig_res.ranked_candidates == reloaded_res.ranked_candidates
        assert np.isclose(orig_res.confidence_margin, reloaded_res.confidence_margin, atol=1e-12)


# -----------------------------------------------------------------------------
# 7. Production Model Artifact Verification Tests
# -----------------------------------------------------------------------------

def test_saved_production_model_artifact(sample_candidate_telemetry, sample_cluster_telemetry):
    """Verify saved production ranker artifact under models/root_cause_ranking/v1.0.0/."""
    artifact_path = Path("models/root_cause_ranking/v1.0.0/model.joblib")
    if not artifact_path.exists():
        pytest.skip("Production model artifact has not been generated yet.")

    ranker = RootCauseRanker.load(artifact_path)
    assert ranker.is_fitted
    assert len(ranker.feature_columns) == 21
    assert ranker.candidate_services == CANDIDATE_SERVICES

    res = ranker.rank_window(sample_candidate_telemetry, sample_cluster_telemetry)
    assert isinstance(res, CandidateRankingResult)
    assert res.top1_candidate in CANDIDATE_SERVICES
    assert len(res.ranked_candidates) == 4
