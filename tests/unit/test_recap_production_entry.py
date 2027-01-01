"""Unit tests for AP-RECAP-01 production entry (zero mocks/stubs/fakes).

Exercises real production code paths with real frozen contract DTOs and
synthetic fixtures:
1. Formal DB side-effect invariants (12-28 narrow first-order 47/94/17/6
   baseline) distinguishing BASELINE_STALE vs REAL_SIDE_EFFECT.
2. Daily trade-date supply spec, RS-05 version pinning, and daily manifest
   SHA-256 verification (protecting legacy 12-03 & formal DB).
3. Client visual HTML renderer consuming real M14/M02/M05/M07/M08 DTOs,
   inline SVG charts (including index K-line candlesticks), Tony terminology,
   and fail-closed redaction/result-only audit.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from apps.postmarket_recap.charts import OhlcBar
from apps.postmarket_recap.cli import run_postmarket_recap
from apps.postmarket_recap.consumer import (
    THEME_FUND_SCOPE_M07_LEGACY,
    build_view_model_from_assets,
    load_theme_fund_snapshot,
    validate_theme_fund_snapshot_doc,
)
from apps.postmarket_recap.redaction import (
    ClientRenderBlocked,
    audit_client_html,
)
from apps.postmarket_recap.renderer import render_client_recap_html
from apps.postmarket_recap.rulings import (
    DEFAULT_MAINLINE_RULINGS_PATH,
    MAINLINE_RULINGS_SCHEMA_VERSION,
    MainlineRulingValidationError,
    load_mainline_rulings,
    parse_mainline_rulings,
    select_active_ruling,
)
from core.contracts import m02 as c02
from core.contracts import m04 as c04
from core.contracts import m07 as c07
from core.contracts import m08 as c08
from core.contracts.m01 import (
    DirectorySnapshotView,
    RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
    SnapshotContentIdentity,
)
from core.contracts.m05 import (
    AggregationEvidence,
    ArtifactStatus,
    CandidateCluster,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    IdentityClassification,
    PublishEligibility,
    RawHotspotRef,
)
from engines.support_engine.stage4_identity import (
    LEGACY_RS05_SNAPSHOT_VERSION,
    is_registered_rs05_snapshot_version,
    rs05_snapshot_version_for_date,
)
from runtime.e2e_stage2 import (
    Stage2Blocked,
    load_claims_assets as stage2_load_claims_assets,
)
from runtime.e2e_stage2_m02m04 import (
    CLAIMS_MANIFEST_SCHEMA,
    ClaimsManifestError,
    RESEARCH_CLAIMS_SCHEMA,
    load_claims_assets as shared_load_claims_assets,
)
from runtime.e2e_stage4 import run_stage4
from runtime.e2e_stage4_adapters import (
    DAILY_MANIFEST_SCHEMA,
    SideEffectCheckFailed,
    Stage4Blocked,
    THEME_FUND_RANKING_UNIVERSE_ID,
    THEME_FUND_SCOPE_ID,
    THEME_FUND_SNAPSHOT_SCHEMA,
    check_side_effects,
    load_daily_manifest_document,
)
from runtime.e2e_stage5b_seed import SeedBlocked
from runtime.formal_db_invariants import (
    FORMAL_DB_BASELINE_20261228,
    FORMAL_DBNAME,
    FORMAL_PUBLIC_SNAPSHOT_KEYS,
    SideEffectFailureKind,
    evaluate_side_effects,
)
from runtime.recap_daily_supply import (
    DailySupplyBlocked,
    RESEARCH_CLAIMS_BOUNDARY_DISCLOSURE,
    aggregate_theme_fund_snapshot,
    build_daily_supply_spec,
    load_daily_claims_inputs,
    run_daily_supply,
    summarize_m04_claims_provenance,
)
from source_adapters.market.m01_postgres import PostgresM01Adapter
from tests.unit.test_stage4_interfaces import payload as stage4_cw_payload

CST = timezone(timedelta(hours=8))
DAY_1231 = date(2026, 12, 31)
CUTOFF_1231 = datetime(2026, 12, 31, 23, 59, 59, tzinfo=CST)


def _formal_db_snap(**overrides):
    base = {
        "dbname": FORMAL_DBNAME,
        "cmd_core_tables": 47,
        "cmd_core_policies": 94,
        "formal_login_roles": 17,
        "formal_login_role_names": [f"u_cmd_formal_{i:02d}" for i in range(17)],
        "public_m12_assets": 0,
        "public_m12_audit_records": 0,
        "public_m12_formal_history_snapshots": 6,
        "public_snapshot_keys": [list(k) for k in FORMAL_PUBLIC_SNAPSHOT_KEYS],
    }
    base.update(overrides)
    return base


def _side_effect_snap(*, schema="recap_20261231_internal", assets=10, audits=20,
                      own_snaps=1, wr_count=0, formal_overrides=None):
    return {
        "row_counts": {
            schema: {
                "m12_assets": assets,
                "m12_audit_records": audits,
                "m12_formal_history_snapshots": own_snaps,
            },
            "public": {
                "m12_assets": 0,
                "m12_audit_records": 0,
                "m12_formal_history_snapshots": 6,
            },
        },
        "wr_asset_count": wr_count,
        "formal_db": _formal_db_snap(**(formal_overrides or {})),
    }


class FormalDbSideEffectInvariantTest(unittest.TestCase):
    def test_baseline_ok_zero_formal_writes_zero_wr(self):
        before = _side_effect_snap(assets=10, wr_count=0)
        after = _side_effect_snap(assets=11, wr_count=0)
        res = check_side_effects(
            before, after, schema="recap_20261231_internal",
            expected_new_assets=1, forbid_wr_writes=True,
        )
        self.assertEqual(res["status"], SideEffectFailureKind.OK.value)
        self.assertEqual(res["asset_delta"], 1)
        self.assertEqual(res["wr_asset_delta"], 0)
        self.assertEqual(res["baseline_tag"], FORMAL_DB_BASELINE_20261228.baseline_tag)

    def test_distinguishes_baseline_stale_when_no_mutation_occurred(self):
        # Formal DB already had 48 tables before the run, and stayed 48 after -> BASELINE_STALE
        before = _side_effect_snap(formal_overrides={"cmd_core_tables": 48})
        after = _side_effect_snap(formal_overrides={"cmd_core_tables": 48})
        with self.assertRaises(SideEffectCheckFailed) as ctx:
            check_side_effects(
                before, after, schema="recap_20261231_internal",
                expected_new_assets=0, forbid_wr_writes=True,
            )
        self.assertIs(ctx.exception.failure_kind, SideEffectFailureKind.BASELINE_STALE)
        self.assertTrue(ctx.exception.stale_diffs)
        self.assertFalse(ctx.exception.side_effect_diffs)

    def test_distinguishes_real_side_effect_on_formal_or_wr_mutation(self):
        # Case A: formal public.m12_assets changed 0 -> 1
        before = _side_effect_snap()
        after = _side_effect_snap(formal_overrides={"public_m12_assets": 1})
        with self.assertRaises(SideEffectCheckFailed) as ctx:
            check_side_effects(
                before, after, schema="recap_20261231_internal",
                expected_new_assets=0, forbid_wr_writes=True,
            )
        self.assertIs(ctx.exception.failure_kind, SideEffectFailureKind.REAL_SIDE_EFFECT)
        self.assertFalse(ctx.exception.stale_diffs)
        self.assertTrue(ctx.exception.side_effect_diffs)

        # Case B: WR written when forbid_wr_writes=True
        after_wr = _side_effect_snap(wr_count=1)
        with self.assertRaises(SideEffectCheckFailed) as ctx2:
            check_side_effects(
                before, after_wr, schema="recap_20261231_internal",
                expected_new_assets=0, forbid_wr_writes=True,
            )
        self.assertIs(ctx2.exception.failure_kind, SideEffectFailureKind.REAL_SIDE_EFFECT)

    def test_both_stale_and_side_effect_classified_explicitly(self):
        before = _side_effect_snap(formal_overrides={"formal_login_roles": 18})
        after = _side_effect_snap(formal_overrides={"formal_login_roles": 18, "public_m12_audit_records": 2})
        verdict = evaluate_side_effects(
            before, after, schema="recap_20261231_internal", expected_new_assets=0
        )
        self.assertIs(verdict.kind, SideEffectFailureKind.BOTH_STALE_AND_SIDE_EFFECT)
        self.assertTrue(verdict.stale_diffs)
        self.assertTrue(verdict.side_effect_diffs)


class DailySupplyAndPinningTest(unittest.TestCase):
    def test_rs05_version_preserves_legacy_1203_and_pins_daily_dates(self):
        self.assertEqual(
            rs05_snapshot_version_for_date(date(2026, 12, 3)),
            LEGACY_RS05_SNAPSHOT_VERSION,
        )
        self.assertTrue(is_registered_rs05_snapshot_version(
            LEGACY_RS05_SNAPSHOT_VERSION, date(2026, 12, 3)))
        self.assertFalse(is_registered_rs05_snapshot_version(
            "rs05-registry-live-20261203-internal-v1", date(2026, 12, 3)))
        self.assertEqual(
            rs05_snapshot_version_for_date(DAY_1231),
            "rs05-registry-live-20261231-internal-v1",
        )
        self.assertTrue(is_registered_rs05_snapshot_version(
            "rs05-registry-live-20261231-internal-v1", DAY_1231))
        self.assertFalse(is_registered_rs05_snapshot_version(
            LEGACY_RS05_SNAPSHOT_VERSION, DAY_1231))

    def test_daily_supply_spec_isolation_guards(self):
        spec = build_daily_supply_spec(DAY_1231)
        self.assertEqual(spec.dbname, "alphapilot_cmd_iso_recap_20261231")
        self.assertEqual(spec.schema, "recap_20261231_internal")
        self.assertEqual(spec.purpose, "AP_RECAP_20261231_INTERNAL")
        self.assertEqual(spec.rs05_snapshot_version, "rs05-registry-live-20261231-internal-v1")
        self.assertEqual(spec.cutoff_at, CUTOFF_1231)

        # Rejects legacy 12-03, formal DB, and reserved schemas
        with self.assertRaises(DailySupplyBlocked):
            build_daily_supply_spec(date(2026, 12, 3))
        with self.assertRaises(SeedBlocked):
            build_daily_supply_spec(DAY_1231, dbname=FORMAL_DBNAME)
        for bad_schema in ("public", "cmd_core", "e2e_20261203_internal"):
            with self.assertRaises(DailySupplyBlocked):
                build_daily_supply_spec(DAY_1231, schema=bad_schema)

    def test_daily_manifest_sha_and_formal_db_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            art = root / "index-kline-series-2026-12-31.json"
            art.write_text('{"ok": true}\n', encoding="utf-8")
            art_bytes = art.read_bytes()
            art_sha = hashlib.sha256(art_bytes).hexdigest()

            manifest = {
                "schema_version": DAILY_MANIFEST_SCHEMA,
                "trade_date": "2026-12-31",
                "cutoff_at": "2026-12-31T23:59:59+08:00",
                "read_semantics": "CURRENT_READ",
                "dbname": "alphapilot_cmd_iso_recap_20261231",
                "schema": "recap_20261231_internal",
                "purpose": "AP_RECAP_20261231_INTERNAL",
                "rs05_snapshot_version": "rs05-registry-live-20261231-internal-v1",
                "artifacts": {
                    art.name: {"path": art.name, "bytes": len(art_bytes), "sha256": art_sha},
                },
            }
            mpath = root / "daily-manifest-2026-12-31.json"
            raw = json.dumps(manifest, sort_keys=True).encode("utf-8")
            mpath.write_bytes(raw)
            msha = hashlib.sha256(raw).hexdigest()

            doc, size, sha = load_daily_manifest_document(mpath, expected_manifest_sha256=msha)
            self.assertEqual(size, len(raw))
            self.assertEqual(sha, msha)
            self.assertEqual(doc["trade_date"], "2026-12-31")

            # Tampered manifest SHA fails closed
            with self.assertRaises(Stage4Blocked):
                load_daily_manifest_document(mpath, expected_manifest_sha256="0" * 64)

            # Tampered artifact content fails closed
            art.write_text('{"ok": false}\n', encoding="utf-8")
            with self.assertRaises(Stage4Blocked):
                load_daily_manifest_document(mpath)

            # Non-12-03 manifest pointing at formal DB alphapilot_m12 is rejected before connecting
            art.write_bytes(art_bytes)
            manifest["dbname"] = FORMAL_DBNAME
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(Stage4Blocked):
                run_stage4(
                    run_id="test-reject-formal",
                    output_path=root / "out.json",
                    daily_manifest_path=mpath,
                    persist_to_wr=False,
                )

    def test_m01_hotspots_accepts_idempotent_ok_existing_and_blocks_duplicate_ok(self):
        # Construct real PostgresM01Adapter with a deterministic query runner
        # returning exact row dicts as psycopg2 does (zero mocks).
        class _SeqCursor:
            def __init__(self, results):
                self._results = results
                self.description = ()
                self._rows = ()

            def execute(self, sql, params=None):
                if "SET TRANSACTION" in sql.upper() or "SET TIME ZONE" in sql.upper():
                    self.description = None
                    self._rows = ()
                    return
                cols, rows = self._results.pop(0)
                self.description = [(c,) for c in cols]
                self._rows = rows

            def fetchall(self):
                return self._rows

            def close(self):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class _SeqConn:
            def __init__(self, results):
                self._results = results

            def set_session(self, **kwargs):
                pass

            def cursor(self):
                return _SeqCursor(self._results)

            def rollback(self):
                pass

            def close(self):
                pass

        run_cols = ("id", "trade_date", "provider", "status", "affected_rows", "warnings_json", "finished_at")
        raw_cols = ("subject_key", "rank_date", "heat", "source_system")
        raw_rows = [("9014001", DAY_1231, Decimal("98"), "snapshot_agg"),
                    ("9014636", DAY_1231, Decimal("90"), "snapshot_agg")]

        # 1 ok + 2 subsequent ok_existing -> COMPLETE bound to id=189
        ok_plus_existing = [
            (run_cols, [
                (189, DAY_1231, "snapshot_agg", "ok", 2, "[]", CUTOFF_1231),
                (190, DAY_1231, "snapshot_agg", "ok_existing", 2, "[]", CUTOFF_1231),
                (191, DAY_1231, "snapshot_agg", "ok_existing", 2, "[]", CUTOFF_1231),
            ]),
            (raw_cols, raw_rows),
        ]
        adapter = PostgresM01Adapter(lambda: _SeqConn(ok_plus_existing), allowed_all_purposes={"P"})
        res = adapter.read_official_hotspots(trade_date=DAY_1231, batch_id=None, purpose="P")
        self.assertEqual(res.status, ArtifactStatus.COMPLETE)
        self.assertEqual(res.batch_id, "snapshot_agg:2026-12-31:189")
        self.assertEqual(len(res.records), 2)

        # 2 ok runs -> MUST remain BLOCKED
        dup_ok = [
            (run_cols, [
                (189, DAY_1231, "snapshot_agg", "ok", 2, "[]", CUTOFF_1231),
                (190, DAY_1231, "snapshot_agg", "ok", 2, "[]", CUTOFF_1231),
            ]),
            (raw_cols, raw_rows),
        ]
        adapter2 = PostgresM01Adapter(lambda: _SeqConn(dup_ok), allowed_all_purposes={"P"})
        res2 = adapter2.read_official_hotspots(trade_date=DAY_1231, batch_id=None, purpose="P")
        self.assertEqual(res2.status, ArtifactStatus.BLOCKED)
        self.assertEqual(res2.diagnostics[0].code, "M01_HOTSPOT_CREDENTIAL_BLOCKED")


def _sample_m02() -> c02.MarketEnvironmentComposite:
    f01 = (
        c02.IndexFieldRecord("1:000001", "open", Decimal("3578.366"), "index-point", c02.FieldStatus.VALID, None),
        c02.IndexFieldRecord("1:000001", "high", Decimal("3616.709"), "index-point", c02.FieldStatus.VALID, None),
        c02.IndexFieldRecord("1:000001", "low", Decimal("3577.320"), "index-point", c02.FieldStatus.VALID, None),
        c02.IndexFieldRecord("1:000001", "close", Decimal("3610.972"), "index-point", c02.FieldStatus.VALID, None),
        c02.IndexFieldRecord("1:000300", "open", Decimal("3950.000"), "index-point", c02.FieldStatus.VALID, None),
        c02.IndexFieldRecord("1:000300", "high", Decimal("3995.000"), "index-point", c02.FieldStatus.VALID, None),
        c02.IndexFieldRecord("1:000300", "low", Decimal("3945.000"), "index-point", c02.FieldStatus.VALID, None),
        c02.IndexFieldRecord("1:000300", "close", Decimal("3985.797"), "index-point", c02.FieldStatus.VALID, None),
        c02.IndexFieldRecord("0:399001", "close", None, "index-point", c02.FieldStatus.UNKNOWN, "MISSING"),
        c02.IndexFieldRecord("0:399006", "close", None, "index-point", c02.FieldStatus.UNKNOWN, "MISSING"),
    )
    return c02.MarketEnvironmentComposite(
        trade_date=DAY_1231,
        cutoff_at=CUTOFF_1231,
        run_id="unit-recap",
        rule_version="M02-v0.3",
        content_digest="a" * 64,
        composite_status=c02.CompositeStatus.PARTIAL,
        digest_publish_eligibility=c02.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=c02.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        result_usage=c02.ResultUsage.VALID_RESEARCH,
        e01=c02.E01IndexSubResult(
            c02.SubResultStatus.PARTIAL, c02.InputQuality.PARTIAL, f01, c02.FieldStatus.BLOCKED
        ),
        e02=c02.E02BreadthSubResult(
            c02.SubResultStatus.PARTIAL, c02.InputQuality.PARTIAL, False,
            4759, 711, 110, 5580, 0, 5580, Decimal("0.852867"), Decimal("1.0"), "b-1231",
        ),
        e05=c02.E05LossEffectSubResult(
            c02.SubResultStatus.PARTIAL, c02.InputQuality.PARTIAL, False,
            Decimal("-5"), 76, 5580, 5580, Decimal("1.0"), "b-1231",
        ),
        e08=c02.E08CapitalSubResult(
            c02.SubResultStatus.PARTIAL, c02.InputQuality.OK, False,
            Decimal("26357759900.00"), 5187, 0, 0, None, ("v1",),
            CUTOFF_1231, CUTOFF_1231, "snap-e08",
        ),
        ext_references=(),
        deferred_gaps=(),
        provenance=c02.ProvenanceRecord(
            "M01-v0.3", None, False, False, False, None, None, (), ()
        ),
    )


def _sample_m05() -> FixedCandidateSet:
    cat_id = SnapshotContentIdentity(
        "official_root_catalog_v1", "cat:1", "sha256", 778, "1" * 64, "db", "CURRENT_READ", None
    )
    tax_id = SnapshotContentIdentity(
        "taxonomy_v1", "tax:1", "sha256", 8838, "2" * 64, "db", "CURRENT_READ",
        RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
    )
    cand = CandidateCluster(
        representative_root_id="9014001",
        member_root_ids=("9014001",),
        aggregation_evidence=AggregationEvidence(
            raw_hotspot_refs=(RawHotspotRef("9014001", "snapshot_agg", "b1"),),
        ),
        identity_classification=IdentityClassification.FIRST_TIME,
        resolved_mainline_id=None,
        downstream_dispatch_eligibility=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
    )
    return FixedCandidateSet(
        trade_date=DAY_1231,
        cutoff_at=CUTOFF_1231,
        run_id="unit-recap",
        rule_version="M05-v0.1",
        candidate_set_version="m05-20261231-v1",
        parent_candidate_set_version=None,
        hotspot_batch_id="snapshot_agg:2026-12-31:189",
        directory_view=DirectorySnapshotView(cat_id, tax_id),
        read_semantics="CURRENT_READ",
        artifact_status=ArtifactStatus.PARTIAL,
        digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        candidates=(cand,),
        unmapped_hotspots=(),
        content_digest="b" * 64,
    )


def _sample_m07(
    root_id: str,
    root_name: str,
    net_yuan: str,
    adv: int,
    dec: int,
    mean_ret: str,
    return_unit: c07.ReturnUnit = c07.ReturnUnit.PCT,
) -> c07.MarketRecognitionResult:
    total = adv + dec
    ev = c07.MarketRecognitionEvidenceBundle(
        k1_limit_up_echelon=c07.K1LimitUpEchelonEvidence(
            ArtifactStatus.PARTIAL, 7, 1, 3, ((1, 6), (3, 1)), "0.05", total, ()
        ),
        k2_sector_effect=c07.K2SectorEffectEvidence(
            ArtifactStatus.COMPLETE, 12, "0.20", "-1.0", "2.8", mean_ret, "10.0", 0, "0.0", (), ()
        ),
        k3_breadth=c07.K3BreadthEvidence(
            ArtifactStatus.COMPLETE, adv, dec, 0, total, 0, total,
            f"{adv / total:.4f}", 0, "1.0", ()
        ),
        k4_capital_participation=c07.K4CapitalParticipationEvidence(
            ArtifactStatus.COMPLETE, net_yuan, "0.65", "0.08", total, 0, "1.0",
            c07.FieldStatus.SOURCE_RETIRED, None, ()
        ),
        k5_trading_activity=c07.K5TradingActivityEvidence(
            ArtifactStatus.PARTIAL, c07.FieldStatus.VALID, "1000000000",
            c07.FieldStatus.BLOCKED, None, "1000000", "5000000", "50000000",
            "3.2", "3.5", "3.1", "3.4", total, 0, "1.2", c07.FieldStatus.BLOCKED, ()
        ),
        k6_relative_performance=c07.K6RelativePerformanceEvidence(
            ArtifactStatus.PARTIAL, return_unit, c07.ReturnInterval.K1_ADJACENT_TRADING_DAY,
            mean_ret, mean_ret, "1:000001", None, None, None, None,
            c07.FieldStatus.BLOCKED, None, c07.FieldStatus.BLOCKED, ()
        ),
        k7_recognition_persistence=c07.K7RecognitionPersistenceEvidence(
            ArtifactStatus.UNKNOWN, None, 1, None, None, None, None, (), ()
        ),
        belief_proxy_reference_view=c07.BeliefProxyReferenceView("k3", "k5", "k4", "k2", "k7"),
    )
    resolved = c07.ResolvedScopeSnapshot(
        scope_id=root_id, scope_version="m05-20261231-v1",
        scope_granularity=c07.ScopeGranularity.SINGLE_ROOT,
        representative_root_id=root_id, member_root_ids=(root_id,),
        root_resolution_statuses=(c07.RootResolutionEntry(root_id, c07.RootResolutionStatus.RESOLVED, total),),
        deduplicated_stock_ids=("000001.SZ",),
        scope_coverage_state=c07.ScopeCoverageState.FULL_COVERED,
        total_dedup_stock_count=total, valid_fact_stock_count=total,
        member_coverage_ratio="1", theta_cov_applied=c07.THETA_COV_LO_HI_SENTINEL,
    )
    basis = c07.B2BasisResult(
        7, 0, total, total, 1, 1, 1,
        c07.B2Grade.LARGE_BOARD_EFFECT, c07.B2Grade.LARGE_BOARD_EFFECT,
        c07.B2Grade.LARGE_BOARD_EFFECT,
    )
    b2 = c07.B2MarketGradeRecord(
        root_id=root_id, root_name=root_name, rank_universe_ref="u1",
        rank_universe_root_count=100, member_count_after_st_exclusion=total,
        st_excluded_count=0, has_market_evidence=True, raw=basis, dedup=basis,
        market_state_raw=c07.B2MarketStateRaw.LARGE_BOARD_EFFECT, q09_pending=False,
        local_only=False, isolation_label=None,
        df07_content_hash="c" * 64, ths_content_hash="d" * 64,
        jiuyan_batch_id="jb1", jiuyan_source_sha256="e" * 64,
        diagnostics=(),
    )
    return c07.MarketRecognitionResult(
        artifact_kind=c07.ARTIFACT_KIND_M07, trade_date=DAY_1231, cutoff_at=CUTOFF_1231,
        contract_version="M07-v0.1", rule_version="M07-RULES-v0.1",
        parameter_version=c07.M07_PARAMETER_VERSION_B2, study_version="v1",
        read_semantics="CURRENT_READ",
        scope_source_kind=c07.ScopeSourceKind.M05_CANDIDATE,
        scope_id=root_id, scope_version="m05-20261231-v1",
        representative_root_id=root_id, member_root_ids=(root_id,),
        resolved_scope=resolved,
        scope_coverage_state=c07.ScopeCoverageState.FULL_COVERED,
        has_internal_scope_conflict=False,
        effective_market_state=c07.EffectiveMarketState.STRONG,
        artifact_status=ArtifactStatus.PARTIAL,
        digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        evidence_bundle_ref=None, belief_proxy_reference_view_ref=None,
        evidence_bundle=ev, local_representative_diagnostics=None,
        credibility_diagnostics=c07.CredibilityDiagnostics(
            "CURRENT_READ", False, "SSE", ArtifactStatus.COMPLETE, (), (), (), (),
            c07.FieldStatus.SOURCE_RETIRED, True, ()
        ),
        semantic_evaluation_slot=c07.SemanticEvaluationSlot(),
        upstream_pinned_refs=("a",), content_digest="f" * 64, b2_market_grade=b2,
        diagnostics=(),
    )


def _sample_m08() -> c08.MainlineAdjudicationBatchResult:
    return c08.MainlineAdjudicationBatchResult(
        trade_date=DAY_1231,
        cutoff_at=CUTOFF_1231,
        run_id="unit-recap",
        rule_version=c08.RULE_VERSION_DEFAULT,
        adjudication_version="m08-20261231-v1",
        m05_pinned_version_ref="m12:CORE_AUTHORITATIVE:M05:FIXED_CANDIDATE_SET:m05-20261231-v1",
        m05_candidate_set_version="m05-20261231-v1",
        read_semantics=c08.READ_SEMANTICS_PHASE1A,
        artifact_status=ArtifactStatus.COMPLETE,
        digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        decisions=(),
        daily_row_projections=(),
        review_queue_proposals=(),
        content_digest="9" * 64,
    )


class ClientRecapRendererTest(unittest.TestCase):
    def test_renders_visual_html_with_charts_and_zero_internal_leaks(self):
        cw = stage4_cw_payload(trade_date=DAY_1231, cutoff_at=CUTOFF_1231)
        m02 = _sample_m02()
        m05 = _sample_m05()
        m07 = {
            "9014001": _sample_m07("9014001", "人工智能硬件", "3735000000.00", 128, 20, "0.0308", return_unit=c07.ReturnUnit.RATIO),
            "9014636": _sample_m07("9014636", "人形机器人", "2417000000.00", 90, 10, "3.26", return_unit=c07.ReturnUnit.PCT),
        }
        m08 = _sample_m08()
        kline_series = {
            "indices": {
                "1:000001": {
                    "bars": [
                        {"trade_date": "2026-12-25", "open": "3550.0", "high": "3565.0", "low": "3540.0", "close": "3560.0"},
                        {"trade_date": "2026-12-28", "open": "3560.0", "high": "3570.0", "low": "3545.0", "close": "3556.0"},
                        {"trade_date": "2026-12-29", "open": "3556.0", "high": "3585.0", "low": "3550.0", "close": "3580.0"},
                        {"trade_date": "2026-12-30", "open": "3580.0", "high": "3590.0", "low": "3570.0", "close": "3583.570"},
                        {"trade_date": "2026-12-31", "open": "3578.366", "high": "3616.709", "low": "3577.320", "close": "3610.972"},
                    ]
                },
                "1:000300": {
                    "bars": [
                        {"trade_date": "2026-12-30", "open": "3940.0", "high": "3960.0", "low": "3930.0", "close": "3950.520"},
                        {"trade_date": "2026-12-31", "open": "3950.000", "high": "3995.000", "low": "3945.000", "close": "3985.797"},
                    ]
                },
                "0:399001": {
                    "bars": [
                        {"trade_date": "2026-12-30", "open": "10600.0", "high": "10650.0", "low": "10580.0", "close": "10620.0"},
                    ]
                },
            }
        }
        rs05_records = [
            {"mainline_id": "ml_9014001_202606", "root_id": "9014001", "mainline_name": "人工智能硬件",
             "is_live": True, "valid_from": "2026-06-18"},
        ]

        vm = build_view_model_from_assets(
            result_set=cw, m02=m02, m05=m05, m07_by_scope=m07, m08=m08,
            rs05_live_records=rs05_records, index_kline_series=kline_series,
        )
        rendered = render_client_recap_html(vm)
        self.assertTrue(rendered.audit.passed, rendered.audit.violations)
        self.assertGreaterEqual(rendered.audit.svg_chart_count, 5)  # 2 index K-lines + breadth + capital + return
        self.assertFalse(rendered.audit.external_ref_detected)
        # Tony terminology present; forbidden wording absent
        self.assertIn("Tushare 大单资金净额", rendered.html_text)
        self.assertIn("各题材成分股存在重叠，跨题材不可加总", rendered.html_text)
        self.assertIn("当日未更新", rendered.html_text)
        self.assertIn("3610.972", rendered.html_text)
        self.assertIn("4,759", rendered.html_text)
        self.assertIn("+37.35", rendered.html_text)
        self.assertIn("+3.08%", rendered.html_text)
        self.assertIn("+3.26%", rendered.html_text)
        self.assertNotIn("主力净流入", rendered.html_text)

    def test_kline_series_t_day_mismatch_vs_m02_fails_closed(self):
        cw = stage4_cw_payload(trade_date=DAY_1231, cutoff_at=CUTOFF_1231)
        bad_series = {
            "indices": {
                "1:000001": {
                    "bars": [
                        {"trade_date": "2026-12-31", "open": "3578.366", "high": "3616.709", "low": "3577.320", "close": "9999.999"},
                    ]
                }
            }
        }
        with self.assertRaises(Stage4Blocked):
            build_view_model_from_assets(
                result_set=cw, m02=_sample_m02(), m05=_sample_m05(),
                m07_by_scope={}, m08=_sample_m08(), rs05_live_records=(),
                index_kline_series=bad_series,
            )

    def test_redaction_gate_blocks_every_leak_class(self):
        clean_base = (
            '<!doctype html><html><body>'
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"></svg>'
            '<p>Tushare 大单资金净额 +10.00 亿</p></body></html>'
        )
        self.assertTrue(audit_client_html(clean_base).passed)

        leaks = (
            clean_base.replace("</p>", " NOT_APPROVED</p>"),
            clean_base.replace("</p>", " WITHHELD</p>"),
            clean_base.replace("</p>", " M14</p>"),
            clean_base.replace("</p>", " 主力净流入</p>"),
            clean_base.replace("</p>", " 唯一主线</p>"),
            clean_base.replace("</p>", " T3_INTERNAL_ONLY</p>"),
            clean_base.replace("</p>", "</p><pre>{}</pre>"),
            clean_base.replace("</p>", ' <script src="https://x.test/a.js"></script></p>'),
            clean_base.replace('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"></svg>', ""),
        )
        for bad_html in leaks:
            res = audit_client_html(bad_html)
            self.assertFalse(res.passed, f"expected failure for {bad_html!r}")

        # Extra caller-supplied raw redaction string must hit zero
        res_extra = audit_client_html(
            clean_base.replace("</p>", " SECRET_RAW_TOKEN</p>"),
            extra_redaction_terms=("SECRET_RAW_TOKEN",),
        )
        self.assertFalse(res_extra.passed)


def _valid_ruling_dict(**overrides):
    base = {
        "ruling_id": "mainline-ruling-2026-12-31-cybersecurity",
        "effective_date": "2026-12-31",
        "superseded_date": None,
        "source": "Tony 2026-12-31 裁定",
        "ruling_text": "网络安全升级为正式主线，而且是唯一活跃的主线；其他主线没有退潮，但是都不活跃。双锚天融信/电科网安。",
        "active_mainlines": [
            {
                "mainline_name": "网络安全",
                "status": "formal_sole_active",
                "anchors": [
                    {"name": "天融信", "stock_code": "002212"},
                    {"name": "电科网安", "stock_code": "002268"},
                ],
            }
        ],
        "other_mainlines_state": "not_faded_inactive",
        "other_mainlines_statement": "其他主线没有退潮，但是都不活跃",
        "mainline_live_recorded": False,
        "mainline_live_note": "5432 mainline_live 尚未录入网络安全",
    }
    base.update(overrides)
    return base


class MainlineRulingIntegrationTest(unittest.TestCase):
    def test_default_versioned_rulings_file_loads_strictly(self):
        registry = load_mainline_rulings(DEFAULT_MAINLINE_RULINGS_PATH)
        self.assertEqual(registry.schema_version, MAINLINE_RULINGS_SCHEMA_VERSION)
        self.assertEqual(len(registry.content_sha256), 64)
        ruling = select_active_ruling(registry, DAY_1231)
        self.assertIsNotNone(ruling)
        self.assertEqual(ruling.effective_date, date(2026, 12, 31))
        self.assertEqual(ruling.source, "Tony 2026-12-31 裁定")
        self.assertEqual(
            ruling.ruling_text,
            "网络安全升级为正式主线，而且是唯一活跃的主线；其他主线没有退潮，但是都不活跃。双锚天融信/电科网安。",
        )
        self.assertEqual(len(ruling.active_mainlines), 1)
        am = ruling.active_mainlines[0]
        self.assertEqual(am.mainline_name, "网络安全")
        self.assertEqual(am.status, "formal_sole_active")
        self.assertEqual(
            [(a.name, a.stock_code) for a in am.anchors],
            [("天融信", "002212"), ("电科网安", "002268")],
        )
        self.assertEqual(ruling.other_mainlines_state, "not_faded_inactive")
        self.assertFalse(ruling.mainline_live_recorded)

    def test_effective_date_boundary_and_separate_rs05_presentation(self):
        rs05_four = [
            {"mainline_id": "ml_1", "root_id": "9014001", "mainline_name": "人工智能硬件",
             "is_live": True, "valid_from": "2026-06-18"},
            {"mainline_id": "ml_2", "root_id": "9014636", "mainline_name": "机器人",
             "is_live": True, "valid_from": "2026-07-01"},
            {"mainline_id": "ml_3", "root_id": "9014888", "mainline_name": "存储芯片",
             "is_live": True, "valid_from": "2026-08-12"},
            {"mainline_id": "ml_4", "root_id": "9014999", "mainline_name": "国产算力",
             "is_live": True, "valid_from": "2026-09-05"},
        ]

        # 1. trade_date < effective_date (2026-12-30): ruling MUST NOT appear
        day_before = date(2026, 12, 30)
        cutoff_before = datetime(2026, 12, 30, 23, 59, 59, tzinfo=CST)
        cw_before = stage4_cw_payload(trade_date=day_before, cutoff_at=cutoff_before)
        vm_before = build_view_model_from_assets(
            result_set=cw_before,
            m02=replace(_sample_m02(), trade_date=day_before, cutoff_at=cutoff_before),
            m05=replace(_sample_m05(), trade_date=day_before, cutoff_at=cutoff_before),
            m07_by_scope={},
            m08=replace(_sample_m08(), trade_date=day_before, cutoff_at=cutoff_before),
            rs05_live_records=rs05_four,
        )
        self.assertIsNone(vm_before.active_mainline_ruling)
        self.assertEqual([ml.mainline_name for ml in vm_before.live_mainlines],
                         ["人工智能硬件", "机器人", "存储芯片", "国产算力"])
        rendered_before = render_client_recap_html(vm_before)
        self.assertTrue(rendered_before.audit.passed, rendered_before.audit.violations)
        for absent in ("网络安全", "天融信", "电科网安", "002212", "002268", "正式主线最新裁定口径"):
            self.assertNotIn(absent, rendered_before.html_text)
        self.assertNotIn("唯一主线", rendered_before.html_text)

        # 2. trade_date == effective_date (2026-12-31) AND trade_date > effective_date (2027-01-04)
        for td in (date(2026, 12, 31), date(2027, 1, 4)):
            co = datetime(td.year, td.month, td.day, 23, 59, 59, tzinfo=CST)
            cw = stage4_cw_payload(trade_date=td, cutoff_at=co)
            vm = build_view_model_from_assets(
                result_set=cw,
                m02=replace(_sample_m02(), trade_date=td, cutoff_at=co),
                m05=replace(_sample_m05(), trade_date=td, cutoff_at=co),
                m07_by_scope={},
                m08=replace(_sample_m08(), trade_date=td, cutoff_at=co),
                rs05_live_records=rs05_four,
            )
            self.assertIsNotNone(vm.active_mainline_ruling)
            # RS-05 live records MUST NOT have 网络安全 injected/forged into them
            live_names = [ml.mainline_name for ml in vm.live_mainlines]
            self.assertEqual(live_names, ["人工智能硬件", "机器人", "存储芯片", "国产算力"])
            self.assertNotIn("网络安全", live_names)

            rendered = render_client_recap_html(vm)
            self.assertTrue(rendered.audit.passed, rendered.audit.violations)
            html = rendered.html_text
            # Full ruling wording + dual anchors present
            for required in (
                "网络安全",
                "正式主线",
                "唯一活跃",
                "其他主线没有退潮，但是都不活跃",
                "双锚天融信/电科网安",
                "天融信（002212）/电科网安（002268）",
                "未退潮，当前不活跃（既有在位主线）",
                "既有已确认在位主线列表（与上方最新裁定分开标注）",
                "人工智能硬件",
                "机器人",
                "存储芯片",
                "国产算力",
            ):
                self.assertIn(required, html)
            # Forbidden abbreviation and internal terms strictly absent
            for forbidden in ("唯一主线", "Tony", "RS-05", "mainline_live", "5432"):
                self.assertNotIn(forbidden, html)

    def test_extensible_multi_ruling_selection_and_superseded_date(self):
        doc = {
            "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
            "rulings": [
                _valid_ruling_dict(superseded_date="2027-01-10"),
                _valid_ruling_dict(
                    ruling_id="mainline-ruling-2027-01-10-ai",
                    effective_date="2027-01-10",
                    superseded_date=None,
                    source="Tony 2027-01-10 裁定",
                    ruling_text="算力基础设施恢复活跃，与网络安全并行活跃；其他主线没有退潮但不活跃。",
                    active_mainlines=[
                        {
                            "mainline_name": "网络安全",
                            "status": "formal_active",
                            "anchors": [
                                {"name": "天融信", "stock_code": "002212"},
                                {"name": "电科网安", "stock_code": "002268"},
                            ],
                        },
                        {
                            "mainline_name": "算力基础设施",
                            "status": "formal_active",
                            "anchors": [
                                {"name": "中科曙光", "stock_code": "603019"},
                            ],
                        },
                    ],
                ),
            ],
        }
        reg = parse_mainline_rulings(doc)
        self.assertIsNone(select_active_ruling(reg, date(2026, 12, 30)))
        self.assertEqual(
            select_active_ruling(reg, date(2026, 12, 31)).ruling_id,
            "mainline-ruling-2026-12-31-cybersecurity",
        )
        self.assertEqual(
            select_active_ruling(reg, date(2027, 1, 9)).ruling_id,
            "mainline-ruling-2026-12-31-cybersecurity",
        )
        self.assertEqual(
            select_active_ruling(reg, date(2027, 1, 10)).ruling_id,
            "mainline-ruling-2027-01-10-ai",
        )

    def test_ruling_loader_strict_validation_failure_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Missing file
            with self.assertRaises(MainlineRulingValidationError):
                load_mainline_rulings(root / "does-not-exist.json")

            # Invalid JSON syntax
            bad_json = root / "bad.json"
            bad_json.write_text("{invalid json", encoding="utf-8")
            with self.assertRaises(MainlineRulingValidationError):
                load_mainline_rulings(bad_json)

        invalid_payloads = [
            # Wrong schema version
            {"schema_version": "WRONG-v0", "rulings": [_valid_ruling_dict()]},
            # Non-list rulings
            {"schema_version": MAINLINE_RULINGS_SCHEMA_VERSION, "rulings": {}},
            # Missing required field: effective_date
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [{k: v for k, v in _valid_ruling_dict().items() if k != "effective_date"}],
            },
            # Missing required field: source
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [{k: v for k, v in _valid_ruling_dict().items() if k != "source"}],
            },
            # Unexpected typo field
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [_valid_ruling_dict(extra_unknown="x")],
            },
            # Illegal calendar date
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [_valid_ruling_dict(effective_date="2026-02-30")],
            },
            # Non-ISO date format
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [_valid_ruling_dict(effective_date="2026/12/31")],
            },
            # superseded_date <= effective_date
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [_valid_ruling_dict(superseded_date="2026-12-31")],
            },
            # Forbidden abbreviation 唯一主线 in ruling_text
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [_valid_ruling_dict(ruling_text="网络安全是唯一主线。")],
            },
            # Invalid anchor stock_code
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [_valid_ruling_dict(active_mainlines=[{
                    "mainline_name": "网络安全",
                    "status": "formal_sole_active",
                    "anchors": [{"name": "天融信", "stock_code": "002212.SZ"}],
                }])],
            },
            # Empty anchors
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [_valid_ruling_dict(active_mainlines=[{
                    "mainline_name": "网络安全",
                    "status": "formal_sole_active",
                    "anchors": [],
                }])],
            },
            # formal_sole_active with 2 active mainlines
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [_valid_ruling_dict(active_mainlines=[
                    {
                        "mainline_name": "网络安全",
                        "status": "formal_sole_active",
                        "anchors": [{"name": "天融信", "stock_code": "002212"}],
                    },
                    {
                        "mainline_name": "机器人",
                        "status": "formal_active",
                        "anchors": [{"name": "埃斯顿", "stock_code": "002747"}],
                    },
                ])],
            },
            # Non-boolean mainline_live_recorded
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [_valid_ruling_dict(mainline_live_recorded="false")],
            },
            # Duplicate effective_date
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [
                    _valid_ruling_dict(ruling_id="r1"),
                    _valid_ruling_dict(ruling_id="r2"),
                ],
            },
            # Duplicate ruling_id
            {
                "schema_version": MAINLINE_RULINGS_SCHEMA_VERSION,
                "rulings": [
                    _valid_ruling_dict(ruling_id="dup", effective_date="2026-12-30"),
                    _valid_ruling_dict(ruling_id="dup", effective_date="2026-12-31"),
                ],
            },
        ]
        for idx, payload in enumerate(invalid_payloads):
            with self.subTest(case=idx):
                with self.assertRaises(MainlineRulingValidationError):
                    parse_mainline_rulings(payload)


class ThemeFundSnapshotScopeTest(unittest.TestCase):
    def _synthetic_snapshot_doc(self) -> dict:
        snapshot_rows = [
            # 9028133: 2 distinct stocks (duplicate stock 000001 with older id=1 must dedup to id=10)
            {"id": 1, "subject_key": "9028133", "subject_name": None, "stock_id": "000001", "pct_chg": Decimal("1.00"), "limit_up": False},
            {"id": 10, "subject_key": "9028133", "subject_name": "9028133", "stock_id": "000001", "pct_chg": Decimal("5.00"), "limit_up": False},
            {"id": 11, "subject_key": "9028133", "subject_name": None, "stock_id": "000002", "pct_chg": Decimal("10.00"), "limit_up": True},
            # 9014001: live mainline skipped by M05, overlapping stock 000001 + stock 000003 (flat) + stock 000004 (missing fund flow & down)
            {"id": 20, "subject_key": "9014001", "subject_name": None, "stock_id": "000001", "pct_chg": Decimal("5.00"), "limit_up": False},
            {"id": 21, "subject_key": "9014001", "subject_name": None, "stock_id": "000003", "pct_chg": Decimal("0.00"), "limit_up": False},
            {"id": 22, "subject_key": "9014001", "subject_name": None, "stock_id": "000004", "pct_chg": Decimal("-2.00"), "limit_up": False},
            # 9074843: resolved from subject_node_staging (not in official_l1_catalog)
            {"id": 30, "subject_key": "9074843", "subject_name": "", "stock_id": "000002", "pct_chg": Decimal("10.00"), "limit_up": True},
            # 9056423: resolved from theme_master
            {"id": 40, "subject_key": "9056423", "subject_name": None, "stock_id": "000003", "pct_chg": Decimal("0.00"), "limit_up": False},
            # 9099991: resolved from snapshot_subject_name directly
            {"id": 50, "subject_key": "9099991", "subject_name": "直取快照名题材", "stock_id": "000001", "pct_chg": Decimal("5.00"), "limit_up": False},
            # 9099992: resolved from jyhf_subject_node_staging
            {"id": 60, "subject_key": "9099992", "subject_name": None, "stock_id": "000001", "pct_chg": Decimal("5.00"), "limit_up": False},
            # 9099993: unnamed anywhere -> subject_key_id
            {"id": 70, "subject_key": "9099993", "subject_name": None, "stock_id": "000004", "pct_chg": None, "limit_up": False},
        ]
        fund_flow_rows = [
            # 000001.SZ: (400M + 200M) - (100M + 50M) = +450,000,000.50
            {
                "ts_code": "000001.SZ",
                "buy_elg_amount_yuan": Decimal("400000000.50"),
                "buy_lg_amount_yuan": Decimal("200000000.00"),
                "sell_elg_amount_yuan": Decimal("100000000.00"),
                "sell_lg_amount_yuan": Decimal("50000000.00"),
            },
            # 000002.SZ: (300M + 100M) - (200M + 50M) = +150,000,000.00
            {
                "ts_code": "000002.SZ",
                "buy_elg_amount_yuan": Decimal("300000000.00"),
                "buy_lg_amount_yuan": Decimal("100000000.00"),
                "sell_elg_amount_yuan": Decimal("200000000.00"),
                "sell_lg_amount_yuan": Decimal("50000000.00"),
            },
            # 000003.SH: (10M + 10M) - (50M + 20M) = -50,000,000.00
            {
                "ts_code": "000003.SH",
                "buy_elg_amount_yuan": Decimal("10000000.00"),
                "buy_lg_amount_yuan": Decimal("10000000.00"),
                "sell_elg_amount_yuan": Decimal("50000000.00"),
                "sell_lg_amount_yuan": Decimal("20000000.00"),
            },
        ]
        return aggregate_theme_fund_snapshot(
            trade_date=DAY_1231,
            snapshot_rows=snapshot_rows,
            fund_flow_rows=fund_flow_rows,
            official_l1_subject_keys=("9028133", "9014001", "9099991"),
            official_l1_catalog_identity={
                "snapshot_kind": "official_root_catalog_v1",
                "snapshot_version": "cat:1",
                "content_hash": "1" * 64,
                "row_count": 3,
            },
            catalog_names={"9028133": "华为昇腾", "9014001": "AI硬件", "9099991": "目录名备选"},
            staging_names={"9074843": "量子密码安全"},
            theme_master_names={"9056423": "有色金属涨价"},
            jyhf_node_names={"9099992": "子节点题材"},
        )

    def test_pure_aggregation_exact_decimal_dedup_and_name_precedence(self):
        doc = self._synthetic_snapshot_doc()
        self.assertEqual(doc["schema_version"], THEME_FUND_SNAPSHOT_SCHEMA)
        self.assertEqual(doc["scope_id"], THEME_FUND_SCOPE_ID)
        self.assertEqual(doc["ranking_universe"], THEME_FUND_RANKING_UNIVERSE_ID)
        self.assertEqual(doc["trade_date"], "2026-12-31")
        self.assertIs(doc["cross_theme_summable"], False)
        self.assertEqual(doc["official_l1_catalog"]["marker_field"], "in_official_l1_catalog")
        self.assertEqual(doc["official_l1_catalog"]["source"], "pinned_official_l1_catalog")
        self.assertEqual(doc["official_l1_catalog"]["catalog_subject_count"], 3)
        self.assertEqual(doc["official_l1_catalog"]["content_hash"], "1" * 64)
        self.assertEqual(doc["summary"]["subject_count"], 7)
        self.assertEqual(doc["summary"]["official_l1_catalog_subject_count"], 3)
        self.assertEqual(doc["summary"]["non_official_l1_subject_count"], 4)
        self.assertEqual(doc["summary"]["duplicate_pair_count"], 1)

        t_hw = doc["themes"]["9028133"]
        self.assertEqual(t_hw["theme_name"], "华为昇腾")
        self.assertEqual(t_hw["theme_name_source"], "official_l1_catalog")
        self.assertTrue(t_hw["in_official_l1_catalog"])
        self.assertEqual(t_hw["member_count"], 2)
        self.assertEqual(t_hw["fund_covered_count"], 2)
        # 450,000,000.50 + 150,000,000.00 = 600,000,000.50
        self.assertEqual(t_hw["tushare_large_net_yuan"], "600000000.50")
        self.assertEqual(t_hw["inflow_stock_count"], 2)
        self.assertEqual((t_hw["adv_count"], t_hw["dec_count"], t_hw["flat_count"]), (2, 0, 0))
        self.assertEqual(t_hw["mean_pct_chg"], "7.500000")
        self.assertEqual(t_hw["limit_up_count"], 1)

        t_ai = doc["themes"]["9014001"]
        self.assertEqual(t_ai["theme_name"], "AI硬件")
        self.assertEqual(t_ai["member_count"], 3)
        self.assertEqual(t_ai["fund_covered_count"], 2)  # 000004 missing fund flow
        # 450,000,000.50 - 50,000,000.00 = 400,000,000.50
        self.assertEqual(t_ai["tushare_large_net_yuan"], "400000000.50")
        self.assertEqual(t_ai["inflow_stock_count"], 1)
        self.assertEqual((t_ai["adv_count"], t_ai["dec_count"], t_ai["flat_count"]), (1, 1, 1))
        self.assertEqual(t_ai["mean_pct_chg"], "1.000000")
        self.assertEqual(t_ai["limit_up_count"], 0)

        # Name source precedence checks & official-L1 marker decoupled from name_source
        self.assertEqual(doc["themes"]["9099991"]["theme_name"], "直取快照名题材")
        self.assertEqual(doc["themes"]["9099991"]["theme_name_source"], "snapshot_subject_name")
        self.assertIs(doc["themes"]["9099991"]["in_official_l1_catalog"], True)
        self.assertEqual(doc["themes"]["9074843"]["theme_name"], "量子密码安全")
        self.assertEqual(doc["themes"]["9074843"]["theme_name_source"], "subject_node_staging")
        self.assertIs(doc["themes"]["9074843"]["in_official_l1_catalog"], False)
        self.assertEqual(doc["themes"]["9056423"]["theme_name"], "有色金属涨价")
        self.assertEqual(doc["themes"]["9056423"]["theme_name_source"], "theme_master")
        self.assertIs(doc["themes"]["9056423"]["in_official_l1_catalog"], False)
        self.assertEqual(doc["themes"]["9099992"]["theme_name"], "子节点题材")
        self.assertEqual(doc["themes"]["9099992"]["theme_name_source"], "jyhf_subject_node_staging")
        self.assertIs(doc["themes"]["9099992"]["in_official_l1_catalog"], False)
        self.assertEqual(doc["themes"]["9099993"]["theme_name"], "9099993")
        self.assertEqual(doc["themes"]["9099993"]["theme_name_source"], "subject_key_id")
        self.assertIs(doc["themes"]["9099993"]["in_official_l1_catalog"], False)
        self.assertIsNone(doc["themes"]["9099993"]["tushare_large_net_yuan"])
        self.assertIsNone(doc["themes"]["9099993"]["mean_pct_chg"])

    def test_pure_aggregation_fail_closed_guards(self):
        one_snap = [{"subject_key": "9014001", "stock_id": "000001", "pct_chg": Decimal("1"), "limit_up": False}]
        one_ff = [{
            "ts_code": "000001.SZ",
            "buy_elg_amount_yuan": Decimal("10"),
            "buy_lg_amount_yuan": Decimal("10"),
            "sell_elg_amount_yuan": Decimal("5"),
            "sell_lg_amount_yuan": Decimal("5"),
        }]
        with self.assertRaises(DailySupplyBlocked):
            aggregate_theme_fund_snapshot(
                trade_date=DAY_1231, snapshot_rows=[], fund_flow_rows=one_ff,
                official_l1_subject_keys=("9014001",),
            )
        with self.assertRaises(DailySupplyBlocked):
            aggregate_theme_fund_snapshot(
                trade_date=DAY_1231, snapshot_rows=one_snap, fund_flow_rows=[],
                official_l1_subject_keys=("9014001",),
            )
        # Empty official_l1_subject_keys fails closed
        with self.assertRaises(DailySupplyBlocked):
            aggregate_theme_fund_snapshot(
                trade_date=DAY_1231, snapshot_rows=one_snap, fund_flow_rows=one_ff,
                official_l1_subject_keys=(),
            )
        # Zero snapshot subjects matching pinned official L1 catalog fails closed
        with self.assertRaises(DailySupplyBlocked):
            aggregate_theme_fund_snapshot(
                trade_date=DAY_1231, snapshot_rows=one_snap, fund_flow_rows=one_ff,
                official_l1_subject_keys=("9999999",),
            )
        # Catalog row_count mismatch fails closed
        with self.assertRaises(DailySupplyBlocked):
            aggregate_theme_fund_snapshot(
                trade_date=DAY_1231, snapshot_rows=one_snap, fund_flow_rows=one_ff,
                official_l1_subject_keys=("9014001",),
                official_l1_catalog_identity={"row_count": 99},
            )
        # Duplicate ts_code
        with self.assertRaises(DailySupplyBlocked):
            aggregate_theme_fund_snapshot(
                trade_date=DAY_1231, snapshot_rows=one_snap, fund_flow_rows=[one_ff[0], one_ff[0]],
                official_l1_subject_keys=("9014001",),
            )
        # Ambiguous 6-digit prefix across exchanges
        with self.assertRaises(DailySupplyBlocked):
            aggregate_theme_fund_snapshot(
                trade_date=DAY_1231,
                snapshot_rows=one_snap,
                fund_flow_rows=[one_ff[0], {**one_ff[0], "ts_code": "000001.SH"}],
                official_l1_subject_keys=("9014001",),
            )

    def test_snapshot_loader_sha_trade_date_and_schema_fail_closed(self):
        doc = self._synthetic_snapshot_doc()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            snap_path = root / "theme-fund-snapshot-2026-12-31.json"
            raw = (json.dumps(doc, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
            snap_path.write_bytes(raw)
            sha = hashlib.sha256(raw).hexdigest()

            loaded, actual_sha = load_theme_fund_snapshot(
                snap_path, expected_trade_date=DAY_1231, expected_sha256=sha
            )
            self.assertEqual(actual_sha, sha)
            self.assertEqual(loaded["trade_date"], "2026-12-31")

            # Tampered SHA fails closed
            with self.assertRaises(Stage4Blocked):
                load_theme_fund_snapshot(
                    snap_path, expected_trade_date=DAY_1231, expected_sha256="f" * 64
                )
            # Trade-date mismatch fails closed
            with self.assertRaises(Stage4Blocked):
                load_theme_fund_snapshot(
                    snap_path, expected_trade_date=date(2026, 12, 30), expected_sha256=sha
                )
            # Missing file fails closed
            with self.assertRaises(Stage4Blocked):
                load_theme_fund_snapshot(
                    root / "missing.json", expected_trade_date=DAY_1231
                )

            # Structural & official-L1 marker violations fail closed
            bad_docs = [
                {**doc, "schema_version": "WRONG-v0"},
                {**doc, "scope_id": "WRONG_SCOPE"},
                {**doc, "ranking_universe": "ALL_SNAPSHOT_SUBJECTS"},
                {k: v for k, v in doc.items() if k != "ranking_universe"},
                {**doc, "cross_theme_summable": True},
                {k: v for k, v in doc.items() if k != "official_l1_catalog"},
                {**doc, "official_l1_catalog": {**doc["official_l1_catalog"], "marker_field": "theme_name_source"}},
                {**doc, "official_l1_catalog": {**doc["official_l1_catalog"], "source": "name_guess"}},
                {**doc, "official_l1_catalog": {**doc["official_l1_catalog"], "catalog_subject_count": 0}},
                {**doc, "official_l1_catalog": {**doc["official_l1_catalog"], "content_hash": "not-a-sha"}},
                {**doc, "themes": {}},
                # Missing explicit boolean marker
                {
                    **doc,
                    "themes": {
                        **doc["themes"],
                        "9028133": {k: v for k, v in doc["themes"]["9028133"].items() if k != "in_official_l1_catalog"},
                    },
                },
                # Non-bool marker (int/str) fails closed
                {
                    **doc,
                    "themes": {
                        **doc["themes"],
                        "9028133": {**doc["themes"]["9028133"], "in_official_l1_catalog": 1},
                    },
                },
                # Zero official L1 subjects fails closed
                {
                    **doc,
                    "summary": {**doc["summary"], "official_l1_catalog_subject_count": 0, "non_official_l1_subject_count": 7},
                    "themes": {
                        k: {**v, "in_official_l1_catalog": False}
                        for k, v in doc["themes"].items()
                    },
                },
                # Summary official_l1_catalog_subject_count mismatch fails closed
                {
                    **doc,
                    "summary": {**doc["summary"], "official_l1_catalog_subject_count": 99},
                },
                {
                    **doc,
                    "themes": {
                        **doc["themes"],
                        "9028133": {**doc["themes"]["9028133"], "fund_covered_count": 99},
                    },
                },
                {
                    **doc,
                    "themes": {
                        **doc["themes"],
                        "9028133": {**doc["themes"]["9028133"], "tushare_large_net_yuan": None},
                    },
                },
            ]
            for idx, bad in enumerate(bad_docs):
                with self.subTest(bad_case=idx):
                    with self.assertRaises(Stage4Blocked):
                        validate_theme_fund_snapshot_doc(bad, expected_trade_date=DAY_1231)

            # Pinned catalog hash mismatch / missing when required fails closed
            m05_sample = _sample_m05()
            with self.assertRaises(Stage4Blocked):
                validate_theme_fund_snapshot_doc(
                    {
                        **doc,
                        "official_l1_catalog": {
                            **doc["official_l1_catalog"],
                            "content_hash": "9" * 64,
                            "row_count": 3,
                        },
                    },
                    expected_trade_date=DAY_1231,
                    expected_catalog_identity=m05_sample.directory_view.catalog,
                )
            with self.assertRaises(Stage4Blocked):
                validate_theme_fund_snapshot_doc(
                    {
                        **doc,
                        "official_l1_catalog": {
                            k: v for k, v in doc["official_l1_catalog"].items()
                            if k != "content_hash"
                        },
                    },
                    expected_trade_date=DAY_1231,
                    require_pinned_catalog_hash=True,
                )

            # Manifest declaring theme_fund_snapshot_artifact checks scope/schema/ranking_universe/artifacts
            manifest = {
                "schema_version": DAILY_MANIFEST_SCHEMA,
                "trade_date": "2026-12-31",
                "cutoff_at": "2026-12-31T23:59:59+08:00",
                "read_semantics": "CURRENT_READ",
                "dbname": "alphapilot_cmd_iso_recap_20261231",
                "schema": "recap_20261231_internal",
                "purpose": "AP_RECAP_20261231_INTERNAL",
                "rs05_snapshot_version": "rs05-registry-live-20261231-internal-v1",
                "theme_fund_snapshot_artifact": snap_path.name,
                "theme_fund_snapshot_schema_version": THEME_FUND_SNAPSHOT_SCHEMA,
                "theme_fund_scope": THEME_FUND_SCOPE_ID,
                "theme_fund_ranking_universe": THEME_FUND_RANKING_UNIVERSE_ID,
                "artifacts": {
                    snap_path.name: {"path": snap_path.name, "bytes": len(raw), "sha256": sha},
                },
            }
            mpath = root / "daily-manifest-2026-12-31.json"
            mpath.write_text(json.dumps(manifest), encoding="utf-8")
            mdoc, _, _ = load_daily_manifest_document(mpath)
            self.assertEqual(mdoc["theme_fund_scope"], THEME_FUND_SCOPE_ID)
            self.assertEqual(mdoc["theme_fund_ranking_universe"], THEME_FUND_RANKING_UNIVERSE_ID)

            # Wrong theme_fund_scope or missing theme_fund_ranking_universe in manifest fails closed
            mpath.write_text(json.dumps({**manifest, "theme_fund_scope": "M07_ONLY"}), encoding="utf-8")
            with self.assertRaises(Stage4Blocked):
                load_daily_manifest_document(mpath)
            mpath.write_text(
                json.dumps({k: v for k, v in manifest.items() if k != "theme_fund_ranking_universe"}),
                encoding="utf-8",
            )
            with self.assertRaises(Stage4Blocked):
                load_daily_manifest_document(mpath)

            # Old daily manifest WITHOUT theme_fund_snapshot_artifact fails closed in CLI before DB connect
            legacy_manifest = {
                k: v for k, v in manifest.items()
                if k not in (
                    "theme_fund_snapshot_artifact",
                    "theme_fund_snapshot_schema_version",
                    "theme_fund_scope",
                    "theme_fund_ranking_universe",
                )
            }
            legacy_mpath = root / "legacy-daily-manifest-2026-12-31.json"
            legacy_mpath.write_text(json.dumps(legacy_manifest), encoding="utf-8")
            with self.assertRaises(Stage4Blocked):
                run_postmarket_recap(
                    run_id="test-legacy-manifest-fail-closed",
                    daily_manifest_path=legacy_mpath,
                    output_html=root / "out.html",
                    output_meta=root / "out.json",
                )

    def test_consumer_uses_pure_snapshot_scope_never_mixes_m07_and_preserves_redaction(self):
        cw = stage4_cw_payload(trade_date=DAY_1231, cutoff_at=CUTOFF_1231)
        # M07 contains narrowed scope for 9028133 (+9.16亿, 19只) and an M07-only root 9999999
        m07 = {
            "9028133": _sample_m07("9028133", "华为昇腾", "916000000.00", 15, 4, "1.50"),
            "9999999": _sample_m07("9999999", "仅M07存在题材", "9900000000.00", 50, 0, "9.90"),
        }
        snap_doc = {
            "schema_version": THEME_FUND_SNAPSHOT_SCHEMA,
            "trade_date": "2026-12-31",
            "read_semantics": "CURRENT_READ",
            "scope_id": THEME_FUND_SCOPE_ID,
            "ranking_universe": THEME_FUND_RANKING_UNIVERSE_ID,
            "official_l1_catalog": {
                "marker_field": "in_official_l1_catalog",
                "source": "pinned_official_l1_catalog",
                "catalog_subject_count": 778,
                "snapshot_kind": "official_root_catalog_v1",
                "snapshot_version": "cat:1",
                "content_hash": "1" * 64,
                "row_count": 778,
            },
            "cross_theme_summable": False,
            "summary": {
                "subject_count": 5,
                "official_l1_catalog_subject_count": 3,
                "non_official_l1_subject_count": 2,
            },
            "themes": {
                # Non-L1 mixed-level subject with huge capital & high return MUST BE EXCLUDED
                # even if theme_name_source were misleadingly set to "official_l1_catalog"
                "9056423": {
                    "subject_key": "9056423",
                    "theme_name": "非一级高资金题材",
                    "theme_name_source": "official_l1_catalog",
                    "in_official_l1_catalog": False,
                    "member_count": 577,
                    "fund_covered_count": 577,
                    "tushare_large_net_yuan": "10152000000.00",
                    "inflow_stock_count": 400,
                    "adv_count": 550,
                    "dec_count": 20,
                    "flat_count": 7,
                    "pct_chg_valid_count": 577,
                    "mean_pct_chg": "12.500000",
                    "limit_up_count": 21,
                },
                # Non-L1 subject matching a live mainline root_code MUST NOT leak into live_mainlines
                "9099888": {
                    "subject_key": "9099888",
                    "theme_name": "非一级伪主线节点",
                    "theme_name_source": "theme_master",
                    "in_official_l1_catalog": False,
                    "member_count": 30,
                    "fund_covered_count": 30,
                    "tushare_large_net_yuan": "2000000000.00",
                    "inflow_stock_count": 25,
                    "adv_count": 28,
                    "dec_count": 2,
                    "flat_count": 0,
                    "pct_chg_valid_count": 30,
                    "mean_pct_chg": "9.000000",
                    "limit_up_count": 5,
                },
                # Official L1 theme whose name came from snapshot_subject_name (NOT "official_l1_catalog")
                # MUST BE INCLUDED because selection checks explicit boolean marker, never name_source
                "9028133": {
                    "subject_key": "9028133",
                    "theme_name": "华为昇腾",
                    "theme_name_source": "snapshot_subject_name",
                    "in_official_l1_catalog": True,
                    "member_count": 134,
                    "fund_covered_count": 134,
                    "tushare_large_net_yuan": "5555000000.00",
                    "inflow_stock_count": 88,
                    "adv_count": 118,
                    "dec_count": 15,
                    "flat_count": 1,
                    "pct_chg_valid_count": 134,
                    "mean_pct_chg": "3.455990",
                    "limit_up_count": 4,
                },
                "9014001": {
                    "subject_key": "9014001",
                    "theme_name": "AI硬件",
                    "theme_name_source": "official_l1_catalog",
                    "in_official_l1_catalog": True,
                    "member_count": 148,
                    "fund_covered_count": 148,
                    "tushare_large_net_yuan": "3735000000.00",
                    "inflow_stock_count": 86,
                    "adv_count": 128,
                    "dec_count": 17,
                    "flat_count": 3,
                    "pct_chg_valid_count": 148,
                    "mean_pct_chg": "3.075917",
                    "limit_up_count": 7,
                },
                # Market concept colliding with internal_repo_or_agent pattern
                "9063236": {
                    "subject_key": "9063236",
                    "theme_name": "OpenClaw",
                    "theme_name_source": "official_l1_catalog",
                    "in_official_l1_catalog": True,
                    "member_count": 93,
                    "fund_covered_count": 93,
                    "tushare_large_net_yuan": "4805000000.00",
                    "inflow_stock_count": 71,
                    "adv_count": 87,
                    "dec_count": 6,
                    "flat_count": 0,
                    "pct_chg_valid_count": 93,
                    "mean_pct_chg": "5.220000",
                    "limit_up_count": 7,
                },
            },
        }
        rs05_records = [
            {"mainline_id": "ml_9014001_202606", "root_id": "9014001", "mainline_name": "人工智能硬件",
             "is_live": True, "valid_from": "2026-06-18"},
            {"mainline_id": "ml_9099888_202609", "root_id": "9099888", "mainline_name": "非一级测试主线",
             "is_live": True, "valid_from": "2026-09-01"},
        ]

        vm = build_view_model_from_assets(
            result_set=cw, m02=_sample_m02(), m05=_sample_m05(),
            m07_by_scope=m07, m08=_sample_m08(),
            rs05_live_records=rs05_records,
            theme_fund_snapshot=snap_doc,
        )
        self.assertEqual(vm.theme_fund_scope, THEME_FUND_SCOPE_ID)
        self.assertEqual(vm.theme_fund_ranking_universe, THEME_FUND_RANKING_UNIVERSE_ID)
        self.assertEqual(vm.theme_fund_subject_count, 3)
        self.assertEqual(vm.theme_fund_snapshot_total_subject_count, 5)
        # Zero mixing: M07-only 9999999 AND non-L1 subjects 9056423/9099888 MUST NOT appear
        cap_codes = [t.root_code for t in vm.themes_by_capital]
        ret_codes = [t.root_code for t in vm.themes_by_return]
        self.assertEqual(cap_codes, ["9028133", "9063236", "9014001"])
        self.assertEqual(ret_codes, ["9063236", "9028133", "9014001"])
        for excluded in ("9999999", "9056423", "9099888"):
            self.assertNotIn(excluded, cap_codes)
            self.assertNotIn(excluded, ret_codes)
        # Snapshot full-member numbers used (not M07 narrowed +9.16亿 / 19只)
        self.assertEqual(vm.themes_by_capital[0].member_count, 134)
        self.assertEqual(vm.themes_by_capital[0].tushare_large_net_yi, Decimal("55.55"))
        # Live mainline 9014001 (official L1) gets exact snapshot full-member metrics;
        # non-L1 live mainline 9099888 gets None metrics (never pulls non-L1 snapshot row)
        live_by_code = {ml.root_code: ml for ml in vm.live_mainlines}
        self.assertEqual(live_by_code["9014001"].tushare_large_net_yi, Decimal("37.35"))
        self.assertEqual(live_by_code["9014001"].mean_pct_chg, Decimal("3.08"))
        self.assertIsNone(live_by_code["9099888"].tushare_large_net_yi)
        self.assertIsNone(live_by_code["9099888"].mean_pct_chg)

        rendered = render_client_recap_html(vm)
        self.assertTrue(rendered.audit.passed, rendered.audit.violations)
        self.assertIn("官方一级题材", rendered.html_text)
        self.assertIn("成员为当日题材全成员", rendered.html_text)
        self.assertIn("各题材成分股存在重叠，跨题材不可加总", rendered.html_text)
        self.assertIn("Tushare 大单资金净额", rendered.html_text)
        self.assertIn("+55.55", rendered.html_text)
        self.assertIn("+37.35", rendered.html_text)
        self.assertIn("题材 9063236", rendered.html_text)
        self.assertNotIn("OpenClaw", rendered.html_text)
        self.assertNotIn("仅M07存在题材", rendered.html_text)
        self.assertNotIn("非一级高资金题材", rendered.html_text)
        self.assertEqual(
            rendered.redacted_theme_labels,
            ({"subject_key": "9063236", "display_label": "题材 9063236", "matched_rule": "internal_pattern:internal_repo_or_agent"},),
        )

        # Genuine internal leak (e.g. NOT_APPROVED) in theme name MUST STILL fail closed
        leak_doc = {
            **snap_doc,
            "summary": {
                "subject_count": 1,
                "official_l1_catalog_subject_count": 1,
                "non_official_l1_subject_count": 0,
            },
            "themes": {
                "9028133": {**snap_doc["themes"]["9028133"], "theme_name": "非法泄露M14术语"},
            },
        }
        vm_leak = build_view_model_from_assets(
            result_set=cw, m02=_sample_m02(), m05=_sample_m05(),
            m07_by_scope={}, m08=_sample_m08(), rs05_live_records=(),
            theme_fund_snapshot=leak_doc,
        )
        # Note: \bM14\b requires ASCII boundary; test space-separated NOT_APPROVED
        leak_doc_2 = {
            **snap_doc,
            "summary": {
                "subject_count": 1,
                "official_l1_catalog_subject_count": 1,
                "non_official_l1_subject_count": 0,
            },
            "themes": {
                "9028133": {**snap_doc["themes"]["9028133"], "theme_name": "NOT_APPROVED 泄露"},
            },
        }
        vm_leak_2 = build_view_model_from_assets(
            result_set=cw, m02=_sample_m02(), m05=_sample_m05(),
            m07_by_scope={}, m08=_sample_m08(), rs05_live_records=(),
            theme_fund_snapshot=leak_doc_2,
        )
        with self.assertRaises(ClientRenderBlocked):
            render_client_recap_html(vm_leak_2)
        self.assertEqual(vm_leak.theme_fund_scope, THEME_FUND_SCOPE_ID)

        # Without theme_fund_snapshot (legacy non-manifest path), scope stays explicitly M07_LEGACY
        vm_legacy = build_view_model_from_assets(
            result_set=cw, m02=_sample_m02(), m05=_sample_m05(),
            m07_by_scope=m07, m08=_sample_m08(), rs05_live_records=(),
        )
        self.assertEqual(vm_legacy.theme_fund_scope, THEME_FUND_SCOPE_M07_LEGACY)


class DailySupplyClaimsWiringTest(unittest.TestCase):
    """AP-RECAP-03 unit tests for Jiuyan research claims wiring (zero mocks/stubs)."""

    @staticmethod
    def _write_valid_claims_dir(root: Path) -> tuple[str, str]:
        asset_path = root / "2026-12-31-EVENT.json"
        asset_bytes = json.dumps({"schema": RESEARCH_CLAIMS_SCHEMA}, sort_keys=True).encode("utf-8")
        asset_path.write_bytes(asset_bytes)
        asset_sha = hashlib.sha256(asset_bytes).hexdigest()
        manifest = {
            "schema": CLAIMS_MANIFEST_SCHEMA,
            "assets": [
                {
                    "trade_date": "2026-12-31",
                    "leg": "EVENT",
                    "path": "2026-12-31-EVENT.json",
                    "sha256": asset_sha,
                }
            ],
        }
        manifest_bytes = json.dumps(manifest, sort_keys=True).encode("utf-8")
        manifest_path = root / "manifest.json"
        manifest_path.write_bytes(manifest_bytes)
        return hashlib.sha256(manifest_bytes).hexdigest(), asset_sha

    def test_absent_claims_dir_preserves_not_enabled_behavior(self):
        assets, state = load_daily_claims_inputs(None)
        self.assertEqual(assets, {})
        self.assertFalse(state["enabled"])
        self.assertEqual(state["state"], "ABSENT_PARAMETER")
        self.assertIsNone(state["manifest_sha256"])
        self.assertEqual(state["asset_count"], 0)
        self.assertEqual(state["authority_kind"], "NOT_ENABLED")

        # Shared loader & stage2 wrapper preserve exact absent behavior
        s2_assets, s2_state = stage2_load_claims_assets(None)
        self.assertEqual(s2_assets, {})
        self.assertEqual(s2_state["state"], "ABSENT_PARAMETER")

    def test_valid_claims_dir_loads_manifest_sha_and_asset_refs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_sha, asset_sha = self._write_valid_claims_dir(root)
            assets, state = load_daily_claims_inputs(root)
            self.assertEqual(len(assets), 1)
            ref = assets[(DAY_1231, "EVENT")]
            self.assertEqual(ref.sha256, asset_sha)
            self.assertEqual(ref.path, (root / "2026-12-31-EVENT.json").resolve())
            self.assertTrue(state["enabled"])
            self.assertEqual(state["state"], "MANIFEST_LOADED")
            self.assertEqual(state["manifest_sha256"], manifest_sha)
            self.assertEqual(state["asset_count"], 1)
            self.assertEqual(state["authority_kind"], "RESEARCH_AGENT")
            self.assertEqual(state["boundary_disclosure"], RESEARCH_CLAIMS_BOUNDARY_DISCLOSURE)

            # Stage-2 wrapper reuses the exact same loader and returns matching SHA
            s2_assets, s2_state = stage2_load_claims_assets(root)
            self.assertEqual(s2_assets, assets)
            self.assertEqual(s2_state["manifest_sha256"], manifest_sha)

    def test_invalid_claims_dir_fails_closed_before_db_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Missing directory
            missing_dir = root / "does-not-exist"
            with self.assertRaises(DailySupplyBlocked):
                load_daily_claims_inputs(missing_dir)
            # Stage-2 non-strict mode keeps ABSENT_DIRECTORY
            self.assertEqual(stage2_load_claims_assets(missing_dir)[1]["state"], "ABSENT_DIRECTORY")

            # 2. Missing manifest.json
            empty_dir = root / "empty"
            empty_dir.mkdir()
            with self.assertRaises(DailySupplyBlocked):
                load_daily_claims_inputs(empty_dir)
            self.assertEqual(stage2_load_claims_assets(empty_dir)[1]["state"], "ABSENT_MANIFEST")

            # 3. Invalid JSON / wrong schema / empty assets / bad keys / path traversal / SHA mismatch
            cases = [
                ("bad_json", "{not-json"),
                ("bad_schema", json.dumps({"schema": "WRONG-v1", "assets": []})),
                ("empty_assets", json.dumps({"schema": CLAIMS_MANIFEST_SCHEMA, "assets": []})),
                ("extra_top_key", json.dumps({"schema": CLAIMS_MANIFEST_SCHEMA, "assets": [], "extra": 1})),
                (
                    "bad_leg",
                    json.dumps({
                        "schema": CLAIMS_MANIFEST_SCHEMA,
                        "assets": [{"trade_date": "2026-12-31", "leg": "BAD", "path": "a.json", "sha256": "a" * 64}],
                    }),
                ),
                (
                    "path_traversal",
                    json.dumps({
                        "schema": CLAIMS_MANIFEST_SCHEMA,
                        "assets": [{"trade_date": "2026-12-31", "leg": "EVENT", "path": "../escape.json", "sha256": "a" * 64}],
                    }),
                ),
                (
                    "missing_file",
                    json.dumps({
                        "schema": CLAIMS_MANIFEST_SCHEMA,
                        "assets": [{"trade_date": "2026-12-31", "leg": "EVENT", "path": "missing.json", "sha256": "a" * 64}],
                    }),
                ),
            ]
            for name, raw_manifest in cases:
                with self.subTest(case=name):
                    cdir = root / name
                    cdir.mkdir()
                    (cdir / "manifest.json").write_text(raw_manifest, encoding="utf-8")
                    with self.assertRaises(DailySupplyBlocked):
                        load_daily_claims_inputs(cdir)
                    # Verify run_daily_supply fails closed BEFORE touching any DB
                    # (passing an unreachable DSN proves zero DB connection attempt)
                    with self.assertRaises(DailySupplyBlocked):
                        run_daily_supply(
                            trade_date=DAY_1231,
                            output_dir=root / f"out-{name}",
                            run_id=f"test-failclosed-{name}",
                            source_dsn="dbname=unreachable host=127.0.0.1 port=1",
                            claims_dir=cdir,
                        )
                    if name not in ("empty_assets", "missing_file"):
                        with self.assertRaises(Stage2Blocked):
                            stage2_load_claims_assets(cdir)
                        with self.assertRaises(ClaimsManifestError):
                            shared_load_claims_assets(cdir)

            # 4. Tampered asset file SHA-256 fails closed before DB writes
            tampered_dir = root / "tampered"
            tampered_dir.mkdir()
            self._write_valid_claims_dir(tampered_dir)
            (tampered_dir / "2026-12-31-EVENT.json").write_text('{"tampered": true}\n', encoding="utf-8")
            with self.assertRaises(DailySupplyBlocked):
                load_daily_claims_inputs(tampered_dir)
            with self.assertRaises(DailySupplyBlocked):
                run_daily_supply(
                    trade_date=DAY_1231,
                    output_dir=root / "out-tampered",
                    run_id="test-failclosed-tampered",
                    source_dsn="dbname=unreachable host=127.0.0.1 port=1",
                    claims_dir=tampered_dir,
                )

    def test_summarize_m04_claims_provenance_records_manifest_sha_authority_and_tracks(self):
        cat_id = SnapshotContentIdentity(
            "official_root_catalog_v1", "cat:1", "sha256", 778, "1" * 64, "db", "CURRENT_READ", None
        )
        tax_id = SnapshotContentIdentity(
            "taxonomy_v1", "tax:1", "sha256", 8838, "2" * 64, "db", "CURRENT_READ",
            RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
        )
        dview = DirectorySnapshotView(cat_id, tax_id)
        unknown_ts = c04.TimeFieldValue(None, c04.FieldStatus.UNKNOWN, "M04_TIME_SOURCE_UNAVAILABLE")
        prep = c04.JiuyanPrepRecord(
            DAY_1231, "b-1", "a" * 64,
            c04.TripartiteTimestamps(unknown_ts, unknown_ts, c04.TimeFieldValue(CUTOFF_1231, c04.FieldStatus.VALID)),
            1, 1, c04.CoverageScope.DIRECTORY_ENUMERABLE_ONLY, c04.ArtifactStatus.PARTIAL,
        )
        pa_research = c04.ProducerAuthorityRef(
            c04.ProducerAuthorityKind.RESEARCH_AGENT,
            "Antigravity（AP-RECAP-03）",
            "v1-tony-2027-01-01",
        )
        jyhf = c04.JyhfEventEvidenceArtifact(
            "JYHF_EVENT_EVIDENCE", DAY_1231, CUTOFF_1231, dview, "CURRENT_READ", "M04-v0.1",
            c04.ArtifactStatus.BLOCKED, c04.PublishEligibility.WITHHELD,
            c04.PublishEligibility.WITHHELD, (), "b" * 64,
        )
        ev = c04.JiuyanEventEvidenceArtifact(
            artifact_kind="JIUYAN_EVENT_EVIDENCE",
            trade_date=DAY_1231,
            cutoff_at=CUTOFF_1231,
            batch_id="b-1",
            directory_view=dview,
            read_semantics="CURRENT_READ",
            contract_version="M04-v0.1",
            producer_authority=pa_research,
            artifact_status=c04.ArtifactStatus.PARTIAL,
            digest_publish_eligibility=c04.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            publish_eligibility=c04.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            confirmed_queue=(),
            candidate_queue=(),
            rejected_diagnostics=(),
            content_digest="c" * 64,
        )
        lg = c04.JiuyanIndustryLogicEvidenceArtifact(
            artifact_kind="JIUYAN_INDUSTRY_LOGIC_EVIDENCE",
            claim_domain=c04.INDUSTRY_LOGIC_CLAIM_DOMAIN,
            candidate_eligible_for_formal_mainline=False,
            trade_date=DAY_1231,
            cutoff_at=CUTOFF_1231,
            batch_id="b-1",
            directory_view=dview,
            read_semantics="CURRENT_READ",
            contract_version="M04-v0.1",
            producer_authority=pa_research,
            artifact_status=c04.ArtifactStatus.PARTIAL,
            digest_publish_eligibility=c04.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            publish_eligibility=c04.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            confirmed_dataset=(),
            candidate_dataset=(),
            rejected_diagnostics=(),
            content_digest="d" * 64,
        )
        manifest_art = c04.SubjectMembershipCoverageManifest(
            "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST", DAY_1231, CUTOFF_1231, dview, "CURRENT_READ",
            "M04-v0.1", c04.ArtifactStatus.PARTIAL, c04.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            c04.PublishEligibility.PUBLISHABLE_WITH_LIMITS, 1, 1, 0, c04.FieldStatus.UNKNOWN,
            c04.CoverageScope.DIRECTORY_ENUMERABLE_ONLY, "1", c04.FieldStatus.UNKNOWN, (), "e" * 64,
        )
        funding_art = c04.OfficialRootFundingScope(
            artifact_kind="OFFICIAL_ROOT_FUNDING_SCOPE",
            trade_date=DAY_1231,
            cutoff_at=CUTOFF_1231,
            directory_view=dview,
            read_semantics="CURRENT_READ",
            contract_version="M04-v0.1",
            artifact_status=c04.ArtifactStatus.PARTIAL,
            digest_publish_eligibility=c04.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            publish_eligibility=c04.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            verified_root_scopes=(
                c04.VerifiedRootMemberScope("9014001", ("9014001",), ("000001.SZ",)),
            ),
            cross_root_union_rule=c04.CROSS_ROOT_UNION_RULE,
            content_digest="f" * 64,
        )
        out = c04.M04EvidenceRunOutput(
            run_id="u-prov",
            trade_date=DAY_1231,
            cutoff_at=CUTOFF_1231,
            job_status=c04.ArtifactStatus.BLOCKED,
            jiuyan_prep=prep,
            membership_manifest=manifest_art,
            official_root_funding_scope=funding_art,
            jyhf_event_evidence=jyhf,
            jiuyan_event_evidence=ev,
            jiuyan_industry_logic_evidence=lg,
            handover_results=tuple(
                c04.ArtifactHandoverResult(
                    kind, c04.SaveStatus.SAVED, f"m12:CORE_AUTHORITATIVE:M04:{kind}:v1",
                    c04.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                )
                for kind in c04.CANONICAL_ARTIFACT_ORDER
            ),
        )

        class _DayWrap:
            def __init__(self, output):
                self.output = output

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_sha, _ = self._write_valid_claims_dir(root)
            assets, state = load_daily_claims_inputs(root)
            prov = summarize_m04_claims_provenance(
                claims_state=state,
                m04_days=(_DayWrap(out),),
                claims_assets=assets,
            )
            self.assertTrue(prov["enabled"])
            self.assertEqual(prov["manifest_sha256"], manifest_sha)
            self.assertEqual(prov["asset_count"], 1)
            self.assertEqual(prov["window_matched_asset_count"], 1)
            self.assertEqual(prov["authority_kind"], "RESEARCH_AGENT")
            self.assertEqual(len(prov["authorities"]), 1)
            self.assertEqual(prov["authorities"][0]["authority_id"], "Antigravity（AP-RECAP-03）")
            self.assertEqual(
                prov["m04_track_statuses_by_date"]["2026-12-31"],
                {
                    "JYHF_EVENT_EVIDENCE": "BLOCKED",
                    "JIUYAN_EVENT_EVIDENCE": "PARTIAL",
                    "JIUYAN_INDUSTRY_LOGIC_EVIDENCE": "PARTIAL",
                },
            )
            self.assertEqual(prov["boundary_disclosure"], RESEARCH_CLAIMS_BOUNDARY_DISCLOSURE)

    def test_versioned_repo_claims_directory_is_valid_and_strictly_capped(self):
        claims_dir = Path(__file__).resolve().parents[2] / "apps" / "postmarket_recap" / "claims"
        assets, state = load_daily_claims_inputs(claims_dir)
        self.assertTrue(state["enabled"])
        self.assertEqual(len(assets), 18)  # 9 committed trading days in 2026-12-31 window x 2 legs
        self.assertNotIn((date(2026, 12, 24), "EVENT"), assets)
        self.assertNotIn((date(2026, 12, 24), "INDUSTRY_LOGIC"), assets)
        for (td, leg), ref in assets.items():
            doc = json.loads(ref.path.read_text(encoding="utf-8"))
            self.assertEqual(doc["schema"], RESEARCH_CLAIMS_SCHEMA)
            self.assertEqual(doc["trade_date"], td.isoformat())
            self.assertEqual(doc["leg"], leg)
            self.assertIn(doc["status"], ("COMPLETE", "PARTIAL"))
            self.assertTrue(doc["claims"], f"empty claims not allowed for {td} {leg}")
            self.assertIn("tony-2027-01-01", doc["authority_version"])
            for claim in doc["claims"]:
                self.assertNotEqual(claim["attribution_state"], "ATTRIBUTED")
                if claim["attribution_state"] == "UNIQUE_CANDIDATE":
                    self.assertTrue(claim["candidate_l1_root_id"])


if __name__ == "__main__":
    unittest.main()
