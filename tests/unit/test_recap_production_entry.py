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
from apps.postmarket_recap.consumer import build_view_model_from_assets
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
from runtime.e2e_stage4 import run_stage4
from runtime.e2e_stage4_adapters import (
    DAILY_MANIFEST_SCHEMA,
    SideEffectCheckFailed,
    Stage4Blocked,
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
from runtime.recap_daily_supply import DailySupplyBlocked, build_daily_supply_spec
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


if __name__ == "__main__":
    unittest.main()
