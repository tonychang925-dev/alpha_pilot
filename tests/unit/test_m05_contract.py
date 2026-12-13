"""Pure-function unit acceptance tests for M05 Contract v0.1.2 (U-M05-01 .. U-M05-10).

Strictly zero mocks, zero stubs, zero fake port doubles:
all tests pass pure immutable typed dataclasses into deterministic M05 pure functions.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone, tzinfo
import unittest

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    DIGEST_SCHEMA_VERSION,
    M05_OPEN_ITEMS,
    READ_SEMANTICS_PHASE1A,
    RULE_VERSION_DEFAULT,
    AggregationEvidence,
    AggregationProposal,
    AnalystMergeDirective,
    AppliedInclusionRecord,
    ArtifactStatus,
    CandidateCluster,
    CandidateDiscoveryRequest,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    HandoverReceipt,
    HistoryIdentityRecord,
    HotspotBatchReadResult,
    IdentityClassification,
    InclusionRule,
    LivePresenceStatus,
    M04RootMapEntry,
    M05PureInputBundle,
    PublishEligibility,
    RawHotspotRecord,
    RawHotspotRef,
    SaveStatus,
    UnmappedHotspotRecord,
)
from engines.theme_engine.m05_hotspot_discovery import (
    apply_analyst_merge,
    apply_handover_receipt,
    canonical_digest_preimage,
    classify_identity_24_cell,
    compute_content_digest,
    derive_content_candidate_set_version,
    evaluate_candidate_discovery_from_inputs,
    evaluate_cluster_identity,
    verify_m05_digest,
)


from tests.unit.snapshot_fixtures import snapshot_view, taxonomy_snapshot

TZ_SHANGHAI = timezone(timedelta(hours=8))
DAY = date(2026, 12, 3)
CUTOFF_SH = datetime(2026, 12, 3, 16, 0, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_UTC = datetime(2026, 12, 3, 8, 0, 0, tzinfo=timezone.utc)
DIR_VIEW = snapshot_view()
SNAP_V1 = "m12-snap-20261203-v1"
SNAP_V2 = "m12-snap-20261203-v2"
BATCH_ID = "hot-20261203-01"
SOURCE_OK = "official_hotspot_rank"
PURPOSE = "M05_HOTSPOT_DISCOVERY"

# v1 archive only: bytes=1919 sha256=826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9
GOLDEN_VERSION = "m05-20261203-v1-70c297a6ab943dd8"
GOLDEN_BYTES = 2923
GOLDEN_SHA256 = "232c46e824282cafd502c51252d4f7fcfe9ca9b9df5d64efd165f47475a6fa3b"
M12_GV01_TAMPERED_SHA256 = (
    "6389b63a8543f2e069e262a10063f179726b705fe5150e4311a1c8de2188159f"
)


class _NullOffsetTz(tzinfo):
    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "NULL_OFFSET"


def _make_req(
    *,
    cutoff_at: datetime = CUTOFF_SH,
    run_id: str = "m05-unit-01",
    m12_snapshot_version: str | None = SNAP_V1,
    inclusion_rules: tuple[InclusionRule, ...] = (),
    analyst_merge: AnalystMergeDirective | None = None,
) -> CandidateDiscoveryRequest:
    return CandidateDiscoveryRequest(
        trade_date=DAY,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose=PURPOSE,
        hotspot_batch_id=BATCH_ID,
        directory_view=DIR_VIEW,
        m12_snapshot_version=m12_snapshot_version,
        inclusion_rules=inclusion_rules,
        analyst_merge=analyst_merge,
        rule_version=RULE_VERSION_DEFAULT,
    )


def _raw_rec(
    key: str | None,
    *,
    source: str = SOURCE_OK,
    batch_id: str = BATCH_ID,
    trade_date: date = DAY,
) -> RawHotspotRecord:
    return RawHotspotRecord(
        raw_subject_key=key,
        source=source,
        batch_id=batch_id,
        trade_date=trade_date,
    )


def _m04_ok(key: str, root: str | None = None) -> M04RootMapEntry:
    r = root if root is not None else key
    path = (r,) if key == r else (r, key)
    return M04RootMapEntry(
        raw_subject_key=key,
        status=ArtifactStatus.COMPLETE,
        verified_l1_root_id=r,
        root_mapping_path=path,
        mapping_paths=(path,),
    )


def _hist_first_time(
    root: str, *, snap: str | None = SNAP_V1
) -> HistoryIdentityRecord:
    return HistoryIdentityRecord(
        root_id=root,
        registry_status=ArtifactStatus.COMPLETE,
        active_permanent_mainline_ids=(),
        live_status=LivePresenceStatus.NOT_LIVE,
        live_mainline_id=None,
        echoed_m12_snapshot_version=snap,
    )


class M05ContractPureFunctionTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # U-M05-01: Precondition block & forbidden source rejection
    # ------------------------------------------------------------------
    def test_u_m05_01_precondition_block_and_forbidden_sources(self) -> None:
        # (a) naive cutoff_at and utcoffset() == None
        for bad_cutoff in (
            datetime(2026, 12, 3, 16, 0, 0),
            datetime(2026, 12, 3, 16, 0, 0, tzinfo=_NullOffsetTz()),
        ):
            out = evaluate_candidate_discovery_from_inputs(
                _make_req(cutoff_at=bad_cutoff),
                M05PureInputBundle(),
            )
            self.assertIsNone(out.candidate_set)
            self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
            self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
            self.assertIn(
                "M05_INVALID_CUTOFF", {d.code for d in out.handover_diagnostics}
            )

        # (b) forbidden sources AP-R38 / AP-R39a / AP-R39b (batch-level and record-level)
        for forbidden_src in (
            "AP-R38",
            "AP-R39a",
            "AP-R39b",
            "JYHF_EVENT_EVIDENCE",
            "JIUYAN_EVENT_EVIDENCE",
            "JIUYAN_INDUSTRY_LOGIC_EVIDENCE",
        ):
            batch = HotspotBatchReadResult(
                status=ArtifactStatus.COMPLETE,
                batch_id=BATCH_ID,
                source=forbidden_src,
                records=(_raw_rec("1", source=forbidden_src),),
            )
            out = evaluate_candidate_discovery_from_inputs(
                _make_req(),
                M05PureInputBundle(hotspot_batch_result=batch),
            )
            self.assertIsNotNone(out.candidate_set)
            assert out.candidate_set is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.candidate_set.artifact_status)
            self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
            self.assertEqual(
                PublishEligibility.WITHHELD, out.candidate_set.publish_eligibility
            )
            self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
            self.assertIn(
                "M05_HOTSPOT_SOURCE_FORBIDDEN",
                {d.code for d in out.candidate_set.diagnostics},
            )

        # Record-level forbidden source smuggled inside an official batch
        smuggled_batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(_raw_rec("1", source="AP-R39a"),),
        )
        out_smuggled = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(hotspot_batch_result=smuggled_batch),
        )
        assert out_smuggled.candidate_set is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_smuggled.job_status)
        self.assertIn(
            "M05_HOTSPOT_SOURCE_FORBIDDEN",
            {d.code for d in out_smuggled.candidate_set.diagnostics},
        )

        # (c) M01 hotspot port unauthorized / missing credentials
        blocked_batch = HotspotBatchReadResult(
            status=ArtifactStatus.BLOCKED,
            batch_id=None,
            source="M01_OFFICIAL_HOTSPOTS",
            records=(),
        )
        out_blocked = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(hotspot_batch_result=blocked_batch),
        )
        assert out_blocked.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.BLOCKED, out_blocked.candidate_set.artifact_status
        )
        self.assertEqual(ArtifactStatus.BLOCKED, out_blocked.job_status)
        self.assertEqual(
            PublishEligibility.WITHHELD, out_blocked.candidate_set.publish_eligibility
        )
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_blocked.save_status)
        self.assertIn(
            "M05_HOTSPOT_PORT_BLOCKED",
            {d.code for d in out_blocked.candidate_set.diagnostics},
        )

    # ------------------------------------------------------------------
    # U-M05-02: True empty vs all-row-UNKNOWN vs M01 FAILED
    # ------------------------------------------------------------------
    def test_u_m05_02_empty_vs_all_unknown_and_m01_failed(self) -> None:
        # (a) True empty input: M01 COMPLETE + records == () -> NOT_EVALUABLE
        empty_batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(),
        )
        out_empty = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(hotspot_batch_result=empty_batch),
        )
        assert out_empty.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.NOT_EVALUABLE, out_empty.candidate_set.artifact_status
        )
        self.assertEqual(
            PublishEligibility.WITHHELD, out_empty.candidate_set.publish_eligibility
        )
        self.assertEqual((), out_empty.candidate_set.candidates)
        self.assertEqual((), out_empty.candidate_set.unmapped_hotspots)

        # (b) All missing-key / basis-conflict rows -> UNKNOWN (never NOT_EVALUABLE!)
        invalid_rows_batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(
                _raw_rec(None),
                _raw_rec("   "),
                _raw_rec("10", trade_date=date(2026, 12, 2)),
                _raw_rec("11", batch_id="wrong-batch"),
            ),
        )
        out_invalid = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(hotspot_batch_result=invalid_rows_batch),
        )
        assert out_invalid.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.UNKNOWN, out_invalid.candidate_set.artifact_status
        )
        self.assertEqual(
            PublishEligibility.WITHHELD, out_invalid.candidate_set.publish_eligibility
        )
        self.assertEqual(4, len(out_invalid.candidate_set.unmapped_hotspots))
        self.assertTrue(
            all(
                u.reason_code == "M05_HOTSPOT_ROW_INVALID"
                and u.status is ArtifactStatus.UNKNOWN
                and u.verified_l1_root_id is None
                and u.root_mapping_path == ()
                for u in out_invalid.candidate_set.unmapped_hotspots
            )
        )

        # (c) All rows returned UNKNOWN by M04 -> UNKNOWN
        batch_all_unmapped = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(_raw_rec("13"), _raw_rec("133")),
        )
        m04_unknown = (
            M04RootMapEntry("13", ArtifactStatus.UNKNOWN, None, ()),
            M04RootMapEntry("133", ArtifactStatus.UNKNOWN, None, ()),
        )
        out_unmapped = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch_all_unmapped,
                m04_entries=m04_unknown,
            ),
        )
        assert out_unmapped.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.UNKNOWN, out_unmapped.candidate_set.artifact_status
        )
        self.assertEqual(
            PublishEligibility.WITHHELD, out_unmapped.candidate_set.publish_eligibility
        )
        self.assertEqual(2, len(out_unmapped.candidate_set.unmapped_hotspots))
        self.assertTrue(
            all(
                u.reason_code == "M05_UNMAPPED_HOTSPOT"
                and u.verified_l1_root_id is None
                and u.root_mapping_path == ()
                for u in out_unmapped.candidate_set.unmapped_hotspots
            )
        )

        # (d) M01 status == FAILED with records == () -> candidate_set is None, FAILED, NOT_ATTEMPTED (never NOT_EVALUABLE!)
        failed_empty_batch = HotspotBatchReadResult(
            status=ArtifactStatus.FAILED,
            batch_id=None,
            source=SOURCE_OK,
            records=(),
        )
        out_m01_fail = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(hotspot_batch_result=failed_empty_batch),
        )
        self.assertIsNone(out_m01_fail.candidate_set)
        self.assertEqual(ArtifactStatus.FAILED, out_m01_fail.job_status)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_m01_fail.save_status)

        # Also M01 exception
        out_m01_exc = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(hotspot_read_exception="ConnectionError: db down"),
        )
        self.assertIsNone(out_m01_exc.candidate_set)
        self.assertEqual(ArtifactStatus.FAILED, out_m01_exc.job_status)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_m01_exc.save_status)

    # ------------------------------------------------------------------
    # U-M05-03: Mixed valid + UNKNOWN and M04 FAILED propagation
    # ------------------------------------------------------------------
    def test_u_m05_03_mixed_valid_unknown_and_m04_failed_propagation(self) -> None:
        batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(_raw_rec("1"), _raw_rec("999999")),
        )

        # (a) Valid L1 + M04 UNKNOWN -> PARTIAL
        out_partial = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_entries=(
                    _m04_ok("1"),
                    M04RootMapEntry("999999", ArtifactStatus.UNKNOWN, None, ()),
                ),
                history_by_root=(("1", _hist_first_time("1")),),
            ),
        )
        assert out_partial.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.PARTIAL, out_partial.candidate_set.artifact_status
        )
        self.assertEqual(
            PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            out_partial.candidate_set.digest_publish_eligibility,
        )
        self.assertEqual(1, len(out_partial.candidate_set.candidates))
        self.assertEqual(1, len(out_partial.candidate_set.unmapped_hotspots))

        # (b) Valid L1 + M04 FAILED -> valid candidate preserved, artifact & job FAILED, both eligibilities WITHHELD
        out_failed = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_entries=(
                    _m04_ok("1"),
                    M04RootMapEntry("999999", ArtifactStatus.FAILED, None, ()),
                ),
                history_by_root=(("1", _hist_first_time("1")),),
            ),
        )
        assert out_failed.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.FAILED, out_failed.candidate_set.artifact_status
        )
        self.assertEqual(ArtifactStatus.FAILED, out_failed.job_status)
        self.assertEqual(
            PublishEligibility.WITHHELD,
            out_failed.candidate_set.digest_publish_eligibility,
        )
        self.assertEqual(
            PublishEligibility.WITHHELD, out_failed.candidate_set.publish_eligibility
        )
        # Valid candidate "1" preserved
        self.assertEqual(1, len(out_failed.candidate_set.candidates))
        self.assertEqual(
            "1", out_failed.candidate_set.candidates[0].representative_root_id
        )
        self.assertEqual(
            IdentityClassification.FIRST_TIME,
            out_failed.candidate_set.candidates[0].identity_classification,
        )
        # Failed hotspot isolated as FAILED
        self.assertEqual(1, len(out_failed.candidate_set.unmapped_hotspots))
        self.assertEqual(
            ArtifactStatus.FAILED,
            out_failed.candidate_set.unmapped_hotspots[0].status,
        )
        self.assertEqual(
            "M05_M04_CALL_FAILED",
            out_failed.candidate_set.unmapped_hotspots[0].reason_code,
        )

        # (c) M04 port raises exception -> FAILED / WITHHELD, zero fabricated candidates
        out_m04_exc = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_read_exception="RuntimeError: M04 RC-01(M) crash",
            ),
        )
        assert out_m04_exc.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.FAILED, out_m04_exc.candidate_set.artifact_status
        )
        self.assertEqual(ArtifactStatus.FAILED, out_m04_exc.job_status)
        self.assertEqual(
            PublishEligibility.WITHHELD,
            out_m04_exc.candidate_set.digest_publish_eligibility,
        )
        self.assertEqual(
            PublishEligibility.WITHHELD, out_m04_exc.candidate_set.publish_eligibility
        )
        self.assertEqual((), out_m04_exc.candidate_set.candidates)
        self.assertEqual(2, len(out_m04_exc.candidate_set.unmapped_hotspots))
        self.assertTrue(
            all(
                u.status is ArtifactStatus.FAILED
                and u.reason_code == "M05_M04_CALL_FAILED"
                for u in out_m04_exc.candidate_set.unmapped_hotspots
            )
        )

    # ------------------------------------------------------------------
    # U-M05-04: Directional aggregation & anti-prohibition rejection
    # ------------------------------------------------------------------
    def test_u_m05_04_directional_aggregation_and_anti_prohibition(self) -> None:
        batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(_raw_rec("101"), _raw_rec("202")),
        )
        m04_entries = (
            _m04_ok("101", root="L"),
            _m04_ok("202", root="S"),
        )
        rule_s_in_l = InclusionRule(
            rule_id="INC-S-L",
            small_root_id="S",
            large_root_id="L",
            authority_version="auth-v1",
        )

        # (a) Legal small-into-large S subset L
        out_merged = evaluate_candidate_discovery_from_inputs(
            _make_req(inclusion_rules=(rule_s_in_l,)),
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_entries=m04_entries,
                history_by_root=(
                    ("L", _hist_first_time("L")),
                    ("S", _hist_first_time("S")),
                ),
            ),
        )
        assert out_merged.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.COMPLETE, out_merged.candidate_set.artifact_status
        )
        self.assertEqual(1, len(out_merged.candidate_set.candidates))
        cand = out_merged.candidate_set.candidates[0]
        self.assertEqual("L", cand.representative_root_id)
        self.assertEqual(("L", "S"), cand.member_root_ids)
        self.assertEqual(2, len(cand.aggregation_evidence.raw_hotspot_refs))
        self.assertEqual(
            (AppliedInclusionRecord("INC-S-L", "S", "L"),),
            cand.aggregation_evidence.inclusion_rules_applied,
        )

        # (b) Forbidden attempts: big-into-small, name similarity, keyword, stock overlap, virtual root
        forbidden_proposals = (
            AggregationProposal("P1", "L", "S", "BIG_INTO_SMALL"),
            AggregationProposal("P2", "L", "S", "NAME_SIMILARITY"),
            AggregationProposal("P3", "L", "S", "KEYWORD_OVERLAP"),
            AggregationProposal("P4", "L", "S", "STOCK_OVERLAP"),
            AggregationProposal("P5", "L", "VIRTUAL_ROOT_999", "VIRTUAL_ROOT"),
        )
        virtual_rule = InclusionRule(
            rule_id="INC-VIRT",
            small_root_id="S",
            large_root_id="VIRTUAL_ROOT_999",
            authority_version="auth-v1",
        )
        out_rejected = evaluate_candidate_discovery_from_inputs(
            _make_req(inclusion_rules=(virtual_rule,)),
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_entries=m04_entries,
                aggregation_proposals=forbidden_proposals,
                history_by_root=(
                    ("L", _hist_first_time("L")),
                    ("S", _hist_first_time("S")),
                ),
            ),
        )
        assert out_rejected.candidate_set is not None
        # Original valid L1 candidates preserved independently, NOT BLOCKED!
        self.assertEqual(
            ArtifactStatus.COMPLETE, out_rejected.candidate_set.artifact_status
        )
        self.assertEqual(2, len(out_rejected.candidate_set.candidates))
        self.assertEqual(
            ["L", "S"],
            [c.representative_root_id for c in out_rejected.candidate_set.candidates],
        )
        self.assertTrue(
            all(
                c.identity_classification is IdentityClassification.FIRST_TIME
                for c in out_rejected.candidate_set.candidates
            )
        )
        diag_codes = [d.code for d in out_rejected.candidate_set.diagnostics]
        self.assertGreaterEqual(diag_codes.count("M05_AGGREGATION_RULE_REJECTED"), 6)

    # ------------------------------------------------------------------
    # U-M05-05: Candidate-level BLOCKED isolation & full-isolation stratification
    # ------------------------------------------------------------------
    def test_u_m05_05_candidate_level_blocked_and_full_isolation(self) -> None:
        # A4 / frozen U02: multi-cover and cycles keep independent with
        # diagnostics, never candidate-level BLOCKED; no rules = no merge.
        def run(keys, rules):
            return evaluate_candidate_discovery_from_inputs(
                _make_req(inclusion_rules=rules),
                M05PureInputBundle(
                    hotspot_batch_result=HotspotBatchReadResult(ArtifactStatus.COMPLETE, BATCH_ID, SOURCE_OK, tuple(_raw_rec(k) for k in keys)),
                    m04_entries=tuple(_m04_ok(k) for k in keys),
                    history_by_root=tuple((k, _hist_first_time(k)) for k in keys),
                ))
        multi = run(("A", "B", "C", "Y"), (InclusionRule("INC-CA", "C", "A", "v1"), InclusionRule("INC-CB", "C", "B", "v1")))
        cs = multi.candidate_set; assert cs is not None
        self.assertEqual(["A", "B", "C", "Y"], [c.representative_root_id for c in cs.candidates])
        self.assertTrue(all(c.identity_classification is IdentityClassification.FIRST_TIME for c in cs.candidates))
        self.assertIn("M05_AGGREGATION_KEPT_INDEPENDENT", {d.code for d in cs.diagnostics})
        cyc = run(("A", "B"), (InclusionRule("INC-AB", "A", "B", "v1"), InclusionRule("INC-BA", "B", "A", "v1")))
        self.assertEqual(["A", "B"], [c.representative_root_id for c in cyc.candidate_set.candidates])
        self.assertIn("M05_AGGREGATION_KEPT_INDEPENDENT", {d.code for d in cyc.candidate_set.diagnostics})
        none = run(("A", "B"), ())
        self.assertEqual(["A", "B"], [c.representative_root_id for c in none.candidate_set.candidates])
        self.assertTrue(all(c.member_root_ids == (c.representative_root_id,) for c in none.candidate_set.candidates))

    # ------------------------------------------------------------------
    # U-M05-06: 24-cell exhaustive matrix, registry_status split & snapshot binding
    # ------------------------------------------------------------------
    def test_u_m05_06_24_cell_matrix_registry_status_and_snapshot_binding(self) -> None:
        # Exhaustive 2 x 3 x 4 = 24 cells
        checked_cells = 0
        for dim_a in (False, True):
            for reg_count in (0, 1, 2):
                for live_status in (
                    LivePresenceStatus.NOT_LIVE,
                    LivePresenceStatus.LIVE_MATCH,
                    LivePresenceStatus.LIVE_CONFLICT,
                    LivePresenceStatus.LIVE_UNAVAILABLE,
                ):
                    checked_cells += 1
                    uid = "ML-001" if reg_count == 1 else None
                    lid = (
                        "ML-001"
                        if live_status is LivePresenceStatus.LIVE_MATCH
                        else ("ML-OTHER" if live_status is LivePresenceStatus.LIVE_CONFLICT else None)
                    )
                    cls_out, resolved_id, dispatch, codes = classify_identity_24_cell(
                        precondition_and_registry_ok=dim_a,
                        reg_count=reg_count,
                        live_status=live_status,
                        unique_mainline_id=uid,
                        live_mainline_id=lid,
                    )
                    if not dim_a:
                        self.assertEqual(IdentityClassification.BLOCKED, cls_out)
                        self.assertIsNone(resolved_id)
                        self.assertEqual(
                            DownstreamDispatchEligibility.STOPPED_BLOCKED, dispatch
                        )
                    elif reg_count == 0 and live_status is LivePresenceStatus.NOT_LIVE:
                        self.assertEqual(IdentityClassification.FIRST_TIME, cls_out)
                        self.assertIsNone(resolved_id)
                        self.assertEqual(
                            DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
                            dispatch,
                        )
                        self.assertEqual((), codes)
                    elif reg_count == 1 and live_status is LivePresenceStatus.NOT_LIVE:
                        self.assertEqual(
                            IdentityClassification.HISTORICAL_RESTART, cls_out
                        )
                        self.assertEqual("ML-001", resolved_id)
                        self.assertEqual(
                            DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
                            dispatch,
                        )
                        self.assertEqual((), codes)
                    elif reg_count == 1 and live_status is LivePresenceStatus.LIVE_MATCH:
                        self.assertEqual(IdentityClassification.LIVE_EXISTING, cls_out)
                        self.assertEqual("ML-001", resolved_id)
                        self.assertEqual(
                            DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
                            dispatch,
                        )
                        self.assertEqual((), codes)
                    else:
                        self.assertEqual(IdentityClassification.BLOCKED, cls_out)
                        self.assertIsNone(resolved_id)
                        self.assertEqual(
                            DownstreamDispatchEligibility.STOPPED_BLOCKED, dispatch
                        )
                        self.assertTrue(len(codes) >= 1)
        self.assertEqual(24, checked_cells)

        # (a) C3 M12 read failure mixed batch (registry_status == FAILED and exception) -> FAILED / WITHHELD (never PARTIAL)
        batch_two = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(_raw_rec("1"), _raw_rec("2")),
        )
        out_c3_fail_status = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch_two,
                m04_entries=(_m04_ok("1"), _m04_ok("2")),
                history_by_root=(
                    ("1", _hist_first_time("1")),
                    (
                        "2",
                        HistoryIdentityRecord(
                            root_id="2",
                            registry_status=ArtifactStatus.FAILED,
                            active_permanent_mainline_ids=(),
                            live_status=LivePresenceStatus.LIVE_UNAVAILABLE,
                            echoed_m12_snapshot_version=SNAP_V1,
                        ),
                    ),
                ),
            ),
        )
        assert out_c3_fail_status.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.FAILED, out_c3_fail_status.candidate_set.artifact_status
        )
        self.assertEqual(ArtifactStatus.FAILED, out_c3_fail_status.job_status)
        self.assertEqual(
            PublishEligibility.WITHHELD,
            out_c3_fail_status.candidate_set.digest_publish_eligibility,
        )
        self.assertEqual(
            PublishEligibility.WITHHELD,
            out_c3_fail_status.candidate_set.publish_eligibility,
        )
        by_rep_fs = {
            c.representative_root_id: c
            for c in out_c3_fail_status.candidate_set.candidates
        }
        self.assertEqual(
            IdentityClassification.FIRST_TIME, by_rep_fs["1"].identity_classification
        )
        self.assertEqual(
            IdentityClassification.BLOCKED, by_rep_fs["2"].identity_classification
        )

        # Exception variant
        out_c3_exc = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch_two,
                m04_entries=(_m04_ok("1"), _m04_ok("2")),
                history_by_root=(("1", _hist_first_time("1")),),
                history_exception_by_root=(("2", "TimeoutError: M12 read timed out"),),
            ),
        )
        assert out_c3_exc.candidate_set is not None
        self.assertEqual(ArtifactStatus.FAILED, out_c3_exc.candidate_set.artifact_status)
        self.assertEqual(ArtifactStatus.FAILED, out_c3_exc.job_status)
        self.assertEqual(
            PublishEligibility.WITHHELD, out_c3_exc.candidate_set.publish_eligibility
        )

        # (b) registry_status == BLOCKED -> candidate & batch BLOCKED (never escalated to FAILED!)
        batch_one = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(_raw_rec("1"),),
        )
        out_reg_blocked = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch_one,
                m04_entries=(_m04_ok("1"),),
                history_by_root=(
                    (
                        "1",
                        HistoryIdentityRecord(
                            root_id="1",
                            registry_status=ArtifactStatus.BLOCKED,
                            active_permanent_mainline_ids=(),
                            live_status=LivePresenceStatus.LIVE_UNAVAILABLE,
                            echoed_m12_snapshot_version=SNAP_V1,
                        ),
                    ),
                ),
            ),
        )
        assert out_reg_blocked.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.BLOCKED, out_reg_blocked.candidate_set.artifact_status
        )
        self.assertEqual(ArtifactStatus.BLOCKED, out_reg_blocked.job_status)
        self.assertEqual(
            IdentityClassification.BLOCKED,
            out_reg_blocked.candidate_set.candidates[0].identity_classification,
        )

        # (c) M12 snapshot version binding & conflict
        # Different snapshot versions for same (trade_date, root_id) are distinguishable
        out_snap_v1 = evaluate_candidate_discovery_from_inputs(
            _make_req(m12_snapshot_version=SNAP_V1),
            M05PureInputBundle(
                hotspot_batch_result=batch_one,
                m04_entries=(_m04_ok("1"),),
                history_by_root=(("1", _hist_first_time("1", snap=SNAP_V1)),),
            ),
        )
        out_snap_v2 = evaluate_candidate_discovery_from_inputs(
            _make_req(m12_snapshot_version=SNAP_V2),
            M05PureInputBundle(
                hotspot_batch_result=batch_one,
                m04_entries=(_m04_ok("1"),),
                history_by_root=(
                    (
                        "1",
                        HistoryIdentityRecord(
                            root_id="1",
                            registry_status=ArtifactStatus.COMPLETE,
                            active_permanent_mainline_ids=("ML-2026-009",),
                            live_status=LivePresenceStatus.LIVE_MATCH,
                            live_mainline_id="ML-2026-009",
                            echoed_m12_snapshot_version=SNAP_V2,
                        ),
                    ),
                ),
            ),
        )
        assert out_snap_v1.candidate_set is not None and out_snap_v2.candidate_set is not None
        self.assertEqual(
            IdentityClassification.FIRST_TIME,
            out_snap_v1.candidate_set.candidates[0].identity_classification,
        )
        self.assertEqual(
            IdentityClassification.LIVE_EXISTING,
            out_snap_v2.candidate_set.candidates[0].identity_classification,
        )

        # Echoed snapshot mismatch -> BLOCKED (M05_IDENTITY_SOURCE_UNAVAILABLE), NOT FAILED
        out_snap_mismatch = evaluate_candidate_discovery_from_inputs(
            _make_req(m12_snapshot_version=SNAP_V1),
            M05PureInputBundle(
                hotspot_batch_result=batch_one,
                m04_entries=(_m04_ok("1"),),
                history_by_root=(("1", _hist_first_time("1", snap=SNAP_V2)),),
            ),
        )
        assert out_snap_mismatch.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.BLOCKED, out_snap_mismatch.candidate_set.artifact_status
        )
        self.assertEqual(ArtifactStatus.BLOCKED, out_snap_mismatch.job_status)
        self.assertIn(
            "M05_IDENTITY_SOURCE_UNAVAILABLE",
            {d.code for d in out_snap_mismatch.candidate_set.diagnostics},
        )

        # Missing snapshot version -> BLOCKED, NOT FAILED
        out_snap_missing = evaluate_candidate_discovery_from_inputs(
            _make_req(m12_snapshot_version=None),
            M05PureInputBundle(
                hotspot_batch_result=batch_one,
                m04_entries=(_m04_ok("1"),),
                history_by_root=(("1", _hist_first_time("1", snap=SNAP_V1)),),
            ),
        )
        assert out_snap_missing.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.BLOCKED, out_snap_missing.candidate_set.artifact_status
        )
        self.assertEqual(ArtifactStatus.BLOCKED, out_snap_missing.job_status)

    # ------------------------------------------------------------------
    # U-M05-06b: Identity-stage BLOCKED + legal candidate mixed aggregation
    # ------------------------------------------------------------------
    def test_u_m05_06b_identity_stage_blocked_mixed_and_all_blocked(self) -> None:
        batch_two = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(_raw_rec("1"), _raw_rec("2")),
        )
        multi_id_rec = HistoryIdentityRecord(
            root_id="2",
            registry_status=ArtifactStatus.COMPLETE,
            active_permanent_mainline_ids=("ML-A", "ML-B"),
            live_status=LivePresenceStatus.NOT_LIVE,
            echoed_m12_snapshot_version=SNAP_V1,
        )
        # (a) 1 FIRST_TIME + 1 multi-permanent BLOCKED -> PARTIAL / PUBLISHABLE_WITH_LIMITS
        out_mix = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch_two,
                m04_entries=(_m04_ok("1"), _m04_ok("2")),
                history_by_root=(
                    ("1", _hist_first_time("1")),
                    ("2", multi_id_rec),
                ),
            ),
        )
        assert out_mix.candidate_set is not None
        self.assertEqual(ArtifactStatus.PARTIAL, out_mix.candidate_set.artifact_status)
        self.assertEqual(
            PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            out_mix.candidate_set.digest_publish_eligibility,
        )

        # (b) All candidates BLOCKED in C3 -> BLOCKED / WITHHELD
        multi_id_rec_1 = HistoryIdentityRecord(
            root_id="1",
            registry_status=ArtifactStatus.COMPLETE,
            active_permanent_mainline_ids=("ML-C", "ML-D"),
            live_status=LivePresenceStatus.NOT_LIVE,
            echoed_m12_snapshot_version=SNAP_V1,
        )
        out_all_blocked = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch_two,
                m04_entries=(_m04_ok("1"), _m04_ok("2")),
                history_by_root=(
                    ("1", multi_id_rec_1),
                    ("2", multi_id_rec),
                ),
            ),
        )
        assert out_all_blocked.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.BLOCKED, out_all_blocked.candidate_set.artifact_status
        )
        self.assertEqual(
            PublishEligibility.WITHHELD,
            out_all_blocked.candidate_set.digest_publish_eligibility,
        )

    # ------------------------------------------------------------------
    # U-M05-07: Member Root L1 qualification precondition vs member diagnostic isolation
    # ------------------------------------------------------------------
    def test_u_m05_07_member_l1_qualification_vs_diagnostic_isolation(self) -> None:
        # (a) Member Root loses official L1 qualification (P1(a)) -> candidate BLOCKED
        ev = AggregationEvidence(
            raw_hotspot_refs=(
                RawHotspotRef("1", SOURCE_OK, BATCH_ID, "1", ("1",), (("1",),)),
                RawHotspotRef("2", SOURCE_OK, BATCH_ID, "2", ("2",), (("2",),)),
            ),
            inclusion_rules_applied=(AppliedInclusionRecord("INC-1", "2", "1"),),
        )
        cluster_p1a, diags_p1a, tech_fail_p1a = evaluate_cluster_identity(
            representative_root_id="1",
            member_root_ids=("1", "2"),
            aggregation_evidence=ev,
            trade_date=DAY,
            m12_snapshot_version=SNAP_V1,
            purpose=PURPOSE,
            verified_l1_catalog_roots=frozenset({"1"}),  # "2" lacks L1 qualification!
            history_by_root={"1": _hist_first_time("1")},
        )
        self.assertFalse(tech_fail_p1a)
        self.assertEqual(
            IdentityClassification.BLOCKED, cluster_p1a.identity_classification
        )
        self.assertIsNone(cluster_p1a.resolved_mainline_id)
        self.assertIn(
            "M05_ROOT_L1_QUALIFICATION_INVALID", {d.code for d in diags_p1a}
        )

        # (b1) Member has historical mainline_id while rep is FIRST_TIME -> rep stays FIRST_TIME
        batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(_raw_rec("1"), _raw_rec("2")),
        )
        rule = InclusionRule("INC-001", "2", "1", "v1")
        out_member_hist = evaluate_candidate_discovery_from_inputs(
            _make_req(inclusion_rules=(rule,)),
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_entries=(_m04_ok("1"), _m04_ok("2")),
                history_by_root=(
                    ("1", _hist_first_time("1")),
                    (
                        "2",
                        HistoryIdentityRecord(
                            root_id="2",
                            registry_status=ArtifactStatus.COMPLETE,
                            active_permanent_mainline_ids=("ML-OLD-2",),
                            live_status=LivePresenceStatus.LIVE_MATCH,
                            live_mainline_id="ML-OLD-2",
                            echoed_m12_snapshot_version=SNAP_V1,
                        ),
                    ),
                ),
            ),
        )
        assert out_member_hist.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.COMPLETE, out_member_hist.candidate_set.artifact_status
        )
        cand_h = out_member_hist.candidate_set.candidates[0]
        self.assertEqual(
            IdentityClassification.FIRST_TIME, cand_h.identity_classification
        )
        self.assertIsNone(cand_h.resolved_mainline_id)
        self.assertEqual(1, len(cand_h.member_identity_diagnostics))
        self.assertEqual("2", cand_h.member_identity_diagnostics[0].member_root_id)
        self.assertEqual(
            ("ML-OLD-2",),
            cand_h.member_identity_diagnostics[0].active_permanent_mainline_ids,
        )

        # (b2) Member diagnostic read raises exception -> rep stays FIRST_TIME, batch stays COMPLETE (never FAILED!)
        out_member_exc = evaluate_candidate_discovery_from_inputs(
            _make_req(inclusion_rules=(rule,)),
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_entries=(_m04_ok("1"), _m04_ok("2")),
                history_by_root=(("1", _hist_first_time("1")),),
                history_exception_by_root=(("2", "RuntimeError: member query failed"),),
            ),
        )
        assert out_member_exc.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.COMPLETE, out_member_exc.candidate_set.artifact_status
        )
        self.assertEqual(ArtifactStatus.COMPLETE, out_member_exc.job_status)
        cand_e = out_member_exc.candidate_set.candidates[0]
        self.assertEqual(
            IdentityClassification.FIRST_TIME, cand_e.identity_classification
        )
        self.assertEqual(1, len(cand_e.member_identity_diagnostics))
        self.assertEqual(
            ArtifactStatus.FAILED, cand_e.member_identity_diagnostics[0].query_status
        )
        self.assertIn(
            "M05_MEMBER_DIAGNOSTIC_READ_FAILED",
            {d.code for d in cand_e.member_identity_diagnostics[0].diagnostics},
        )

    # ------------------------------------------------------------------
    # U-M05-08: Analyst merge versioning immutability
    # ------------------------------------------------------------------
    def test_u_m05_08_analyst_merge_versioning_immutability(self) -> None:
        batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(_raw_rec("1"), _raw_rec("2"), _raw_rec("3")),
        )
        out_v1 = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_entries=(_m04_ok("1"), _m04_ok("2"), _m04_ok("3")),
                history_by_root=(
                    ("1", _hist_first_time("1")),
                    ("2", _hist_first_time("2")),
                    ("3", _hist_first_time("3")),
                ),
            ),
        )
        assert out_v1.candidate_set is not None
        v1 = out_v1.candidate_set
        v1_digest_before = v1.content_digest
        # M-01: parent is the B-2 content-derived version, not a fixture name
        self.assertRegex(v1.candidate_set_version, r"^m05-20261203-v1-[0-9a-f]{16}$")
        self.assertEqual(derive_content_candidate_set_version(v1), v1.candidate_set_version)

        # (a) Valid analyst merge derives immutable v2, parent unchanged
        directive_ok = AnalystMergeDirective(
            parent_candidate_set_version=v1.candidate_set_version,
            representative_root_id="1",
            member_root_ids=("1", "2"),
            operator_id="analyst_tony",
            reason="Confirm concept consolidation",
            directive_id="MERGE-20261203-01",
        )
        out_v2 = apply_analyst_merge(
            request=_make_req(run_id="m05-merge-01", analyst_merge=directive_ok),
            parent_candidate_set=v1,
            history_by_root={
                "1": _hist_first_time("1"),
                "2": _hist_first_time("2"),
            },
        )
        assert out_v2.candidate_set is not None
        v2 = out_v2.candidate_set
        self.assertRegex(v2.candidate_set_version, r"^m05-20261203-v2-[0-9a-f]{16}$")
        self.assertEqual(v1.candidate_set_version, v2.parent_candidate_set_version)
        self.assertEqual(ArtifactStatus.COMPLETE, v2.artifact_status)
        self.assertEqual(2, len(v2.candidates))
        merged_cand = {c.representative_root_id: c for c in v2.candidates}["1"]
        self.assertEqual(("1", "2"), merged_cand.member_root_ids)
        self.assertEqual(
            "MERGE-20261203-01", merged_cand.aggregation_evidence.analyst_merge_ref
        )
        # v1 untouched & digest identical
        self.assertEqual(3, len(v1.candidates))
        self.assertEqual(v1_digest_before, compute_content_digest(v1))

        # (b1) Attempting in-place overwrite of v1 -> M05_ANALYST_MERGE_OVERWRITE_DENIED + BLOCKED
        out_overwrite = apply_analyst_merge(
            request=_make_req(run_id="m05-merge-bad-1", analyst_merge=directive_ok),
            parent_candidate_set=v1,
            new_candidate_set_version=v1.candidate_set_version,
            history_by_root={"1": _hist_first_time("1"), "2": _hist_first_time("2")},
        )
        assert out_overwrite.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.BLOCKED, out_overwrite.candidate_set.artifact_status
        )
        self.assertEqual(ArtifactStatus.BLOCKED, out_overwrite.job_status)
        self.assertIn(
            "M05_ANALYST_MERGE_OVERWRITE_DENIED",
            {d.code for d in out_overwrite.candidate_set.diagnostics},
        )

        # (b2) Referencing unverified Root "999" -> M05_ANALYST_MERGE_OVERWRITE_DENIED + BLOCKED
        directive_unverified = AnalystMergeDirective(
            parent_candidate_set_version=v1.candidate_set_version,
            representative_root_id="1",
            member_root_ids=("1", "999"),
            operator_id="analyst_tony",
            reason="Invalid root",
            directive_id="MERGE-20261203-02",
        )
        out_unverified = apply_analyst_merge(
            request=_make_req(
                run_id="m05-merge-bad-2", analyst_merge=directive_unverified
            ),
            parent_candidate_set=v1,
            history_by_root={"1": _hist_first_time("1")},
        )
        assert out_unverified.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.BLOCKED, out_unverified.candidate_set.artifact_status
        )
        self.assertIn(
            "M05_ANALYST_MERGE_OVERWRITE_DENIED",
            {d.code for d in out_unverified.candidate_set.diagnostics},
        )

        # (c) M-01: arbitrary explicit merge version is BLOCKED, no asset;
        # the exact derived v2 is the only explicit value accepted.
        out_arb = apply_analyst_merge(
            request=_make_req(run_id="m05-merge-arb", analyst_merge=directive_ok),
            parent_candidate_set=v1, new_candidate_set_version="arbitrary-r1",
            history_by_root={"1": _hist_first_time("1"), "2": _hist_first_time("2")})
        self.assertEqual(ArtifactStatus.BLOCKED, out_arb.job_status)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_arb.save_status)
        self.assertEqual((), out_arb.candidate_set.candidates)
        self.assertIn("M05_VERSION_OVERRIDE_MISMATCH",
                      {d.code for d in out_arb.candidate_set.diagnostics})
        out_exact = apply_analyst_merge(
            request=_make_req(run_id="m05-merge-01", analyst_merge=directive_ok),
            parent_candidate_set=v1, new_candidate_set_version=v2.candidate_set_version,
            history_by_root={"1": _hist_first_time("1"), "2": _hist_first_time("2")})
        self.assertEqual(v2.candidate_set_version, out_exact.candidate_set.candidate_set_version)
        self.assertEqual(ArtifactStatus.COMPLETE, out_exact.job_status)

    def test_m01_arbitrary_version_override_blocked(self) -> None:
        bundle = dict(
            hotspot_batch_result=HotspotBatchReadResult(
                status=ArtifactStatus.COMPLETE, batch_id=BATCH_ID, source=SOURCE_OK,
                records=(_raw_rec("1"),)),
            m04_entries=(_m04_ok("1"),),
            history_by_root=(("1", _hist_first_time("1")),))
        good = evaluate_candidate_discovery_from_inputs(_make_req(), M05PureInputBundle(**bundle))
        bad = evaluate_candidate_discovery_from_inputs(
            _make_req(), M05PureInputBundle(
                **bundle, candidate_set_version_override="arbitrary-r1",
                attempt_handover=True,
                handover_receipt=HandoverReceipt(SaveStatus.SAVED, "pin", "0" * 64)))
        self.assertEqual(ArtifactStatus.BLOCKED, bad.job_status)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, bad.save_status)
        self.assertIsNone(bad.pinned_version_ref)
        self.assertEqual((), bad.candidate_set.candidates)
        self.assertIn("M05_VERSION_OVERRIDE_MISMATCH",
                      {d.code for d in bad.candidate_set.diagnostics})
        exact = evaluate_candidate_discovery_from_inputs(
            _make_req(), M05PureInputBundle(
                **bundle,
                candidate_set_version_override=good.candidate_set.candidate_set_version))
        self.assertEqual(good.candidate_set, exact.candidate_set)

    # ------------------------------------------------------------------
    # U-M05-09: M12 handover save failure all 4 branches + valid save
    # ------------------------------------------------------------------
    def test_u_m05_09_m12_handover_all_four_failure_branches_and_success(self) -> None:
        batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id=BATCH_ID,
            source=SOURCE_OK,
            records=(_raw_rec("1"),),
        )
        base_out = evaluate_candidate_discovery_from_inputs(
            _make_req(),
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_entries=(_m04_ok("1"),),
                history_by_root=(("1", _hist_first_time("1")),),
            ),
        )
        assert base_out.candidate_set is not None
        cs = base_out.candidate_set

        failure_cases = (
            (
                "exception",
                apply_handover_receipt(
                    cs, None, exception_message="IOError: disk full"
                ),
                "M05_M12_SAVE_FAILED",
            ),
            (
                "save_failed",
                apply_handover_receipt(
                    cs,
                    HandoverReceipt(
                        save_status=SaveStatus.SAVE_FAILED,
                        pinned_version_ref=None,
                        echoed_content_digest=None,
                        error_code="M12_STORE_IO_OR_TX_FAILED",
                    ),
                ),
                "M05_M12_SAVE_FAILED",
            ),
            (
                "blank_ref",
                apply_handover_receipt(
                    cs,
                    HandoverReceipt(
                        save_status=SaveStatus.SAVED,
                        pinned_version_ref="   ",
                        echoed_content_digest=cs.content_digest,
                    ),
                ),
                "M05_M12_SAVE_FAILED",
            ),
            (
                "digest_mismatch",
                apply_handover_receipt(
                    cs,
                    HandoverReceipt(
                        save_status=SaveStatus.SAVED,
                        pinned_version_ref="pin-001",
                        echoed_content_digest="0" * 64,
                    ),
                ),
                "M05_PINNED_VERSION_MISMATCH",
            ),
            (
                "unexpected_not_attempted",
                apply_handover_receipt(
                    cs,
                    HandoverReceipt(
                        save_status=SaveStatus.NOT_ATTEMPTED,
                        pinned_version_ref=None,
                        echoed_content_digest=None,
                    ),
                ),
                "M05_M12_SAVE_FAILED",
            ),
        )

        for label, failed_out, expected_code in failure_cases:
            with self.subTest(branch=label):
                assert failed_out.candidate_set is not None
                # Original artifact_status, digest_publish_eligibility, content_digest untouched
                self.assertEqual(
                    cs.artifact_status, failed_out.candidate_set.artifact_status
                )
                self.assertEqual(
                    cs.digest_publish_eligibility,
                    failed_out.candidate_set.digest_publish_eligibility,
                )
                self.assertEqual(
                    cs.content_digest, failed_out.candidate_set.content_digest
                )
                self.assertEqual(
                    PublishEligibility.NOT_PUBLISHED,
                    failed_out.candidate_set.publish_eligibility,
                )
                self.assertEqual(SaveStatus.SAVE_FAILED, failed_out.save_status)
                self.assertEqual(ArtifactStatus.FAILED, failed_out.job_status)
                self.assertIsNone(failed_out.pinned_version_ref)
                self.assertIn(
                    expected_code, {d.code for d in failed_out.handover_diagnostics}
                )
                # Digest recomputation strictly matches
                self.assertEqual(
                    cs.content_digest,
                    compute_content_digest(failed_out.candidate_set),
                )

        # Valid 3-condition SAVED receipt
        ok_out = apply_handover_receipt(
            cs,
            HandoverReceipt(
                save_status=SaveStatus.SAVED,
                pinned_version_ref="m12-m05-20261203-v1",
                echoed_content_digest=cs.content_digest,
            ),
        )
        assert ok_out.candidate_set is not None
        self.assertEqual(SaveStatus.SAVED, ok_out.save_status)
        self.assertEqual("m12-m05-20261203-v1", ok_out.pinned_version_ref)
        self.assertEqual(ArtifactStatus.COMPLETE, ok_out.job_status)
        self.assertEqual(
            PublishEligibility.PUBLISHABLE,
            ok_out.candidate_set.publish_eligibility,
        )

    # ------------------------------------------------------------------
    # U-M05-10: M05-DIGEST-v2 Golden Vector & deterministic rerun
    # ------------------------------------------------------------------
    def test_u_m05_10_golden_vector_and_deterministic_rerun(self) -> None:
        cand_1 = CandidateCluster(
            representative_root_id="1",
            member_root_ids=("1", "2"),
            aggregation_evidence=AggregationEvidence(
                raw_hotspot_refs=(
                    RawHotspotRef("1", SOURCE_OK, BATCH_ID, "1", ("1",), (("1",),)),
                    RawHotspotRef("2", SOURCE_OK, BATCH_ID, "2", ("2",), (("2",),)),
                ),
                inclusion_rules_applied=(AppliedInclusionRecord("INC-001", "2", "1"),),
                analyst_merge_ref=None,
            ),
            identity_classification=IdentityClassification.FIRST_TIME,
            resolved_mainline_id=None,
            downstream_dispatch_eligibility=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
            member_identity_diagnostics=(),
        )
        cand_129 = CandidateCluster(
            representative_root_id="129",
            member_root_ids=("129",),
            aggregation_evidence=AggregationEvidence(
                raw_hotspot_refs=(
                    RawHotspotRef("129", SOURCE_OK, BATCH_ID, "129", ("129",), (("129",),)),
                ),
                inclusion_rules_applied=(),
                analyst_merge_ref=None,
            ),
            identity_classification=IdentityClassification.LIVE_EXISTING,
            resolved_mainline_id="ML-2026-001",
            downstream_dispatch_eligibility=DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
            member_identity_diagnostics=(),
        )
        unmapped_999999 = UnmappedHotspotRecord(
            raw_subject_key="999999",
            source=SOURCE_OK,
            batch_id=BATCH_ID,
            status=ArtifactStatus.UNKNOWN,
            reason_code="M05_UNMAPPED_HOTSPOT",
            verified_l1_root_id=None,
            root_mapping_path=(),
        )
        golden_set = FixedCandidateSet(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="run-1",
            rule_version=RULE_VERSION_DEFAULT,
            candidate_set_version=GOLDEN_VERSION,
            parent_candidate_set_version=None,
            hotspot_batch_id=BATCH_ID,
            directory_view=DIR_VIEW,
            read_semantics=READ_SEMANTICS_PHASE1A,
            artifact_status=ArtifactStatus.PARTIAL,
            digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            candidates=(cand_1, cand_129),
            unmapped_hotspots=(unmapped_999999,),
            content_digest=GOLDEN_SHA256,
            diagnostics=(
                Diagnostic(
                    code="M05_UNMAPPED_HOTSPOT",
                    field="raw_subject_key",
                    key=("999999",),
                    message="m04 returned UNKNOWN",
                ),
            ),
            digest_schema_version=DIGEST_SCHEMA_VERSION,
        )

        preimage = canonical_digest_preimage(golden_set)
        self.assertEqual(GOLDEN_BYTES, len(preimage))
        digest = compute_content_digest(golden_set)
        self.assertEqual(GOLDEN_SHA256, digest)
        self.assertTrue(verify_m05_digest(golden_set))

        # Switching +08:00 <-> UTC, changing run_id, and overwriting publish_eligibility=NOT_PUBLISHED keep exact digest
        variant_utc = replace(
            golden_set,
            cutoff_at=CUTOFF_UTC,
            run_id="run-2-different",
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        )
        self.assertEqual(GOLDEN_SHA256, compute_content_digest(variant_utc))

        # M12 Contract v0.1 §5.2 M12-GV-01 tamper verification cross-check
        tampered_129 = replace(cand_129, resolved_mainline_id="ML-2026-999")
        tampered_set = replace(golden_set, candidates=(cand_1, tampered_129))
        self.assertEqual(GOLDEN_BYTES, len(canonical_digest_preimage(tampered_set)))
        self.assertEqual(M12_GV01_TAMPERED_SHA256, compute_content_digest(tampered_set))
        self.assertFalse(verify_m05_digest(tampered_set, GOLDEN_SHA256))
        # §5.3: only the second path changes -> digest and B-2 version both
        # change; identical content reruns to the identical version.
        def _with_paths(paths, view=DIR_VIEW):
            ref = RawHotspotRef("10", SOURCE_OK, BATCH_ID, "1", paths[0], paths)
            cand = replace(cand_1, aggregation_evidence=AggregationEvidence((ref,), (), None))
            draft = replace(golden_set, candidates=(cand,), directory_view=view, candidate_set_version="")
            v = derive_content_candidate_set_version(draft)
            return v, compute_content_digest(replace(draft, candidate_set_version=v))
        v1, d1 = _with_paths((("1", "4", "10"), ("1", "5", "10")))
        v2, d2 = _with_paths((("1", "4", "10"), ("1", "6", "10")))
        self.assertNotEqual((v1, d1), (v2, d2)); self.assertNotEqual(v1, v2); self.assertNotEqual(d1, d2)
        self.assertEqual((v1, d1), _with_paths((("1", "4", "10"), ("1", "5", "10"))))
        self.assertRegex(v1, r"^m05-20261203-v1-[0-9a-f]{16}$")
        _, d3 = _with_paths((("1", "4", "10"), ("1", "5", "10")), snapshot_view(taxonomy=taxonomy_snapshot((("1001", "10"), ("1002", "21")))))
        self.assertNotEqual(d1, d3)

    # ------------------------------------------------------------------
    # DTO Invariants & OPEN #1-#5 Preservation Check
    # ------------------------------------------------------------------
    def test_dto_invariants_and_open_items_preserved(self) -> None:
        self.assertEqual(5, len(M05_OPEN_ITEMS))
        self.assertEqual(
            ["OPEN-M05-01", "OPEN-M05-02", "OPEN-M05-03", "OPEN-M05-04", "OPEN-M05-05"],
            [item[0] for item in M05_OPEN_ITEMS],
        )

        ev = AggregationEvidence(
            raw_hotspot_refs=(RawHotspotRef("1", SOURCE_OK, BATCH_ID, "1", ("1",), (("1",),)),)
        )
        # FIRST_TIME cannot carry mainline_id
        with self.assertRaises(ValueError):
            CandidateCluster(
                representative_root_id="1",
                member_root_ids=("1",),
                aggregation_evidence=ev,
                identity_classification=IdentityClassification.FIRST_TIME,
                resolved_mainline_id="ML-FORBIDDEN",
                downstream_dispatch_eligibility=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
            )
        # LIVE_EXISTING requires non-empty mainline_id
        with self.assertRaises(ValueError):
            CandidateCluster(
                representative_root_id="1",
                member_root_ids=("1",),
                aggregation_evidence=ev,
                identity_classification=IdentityClassification.LIVE_EXISTING,
                resolved_mainline_id=None,
                downstream_dispatch_eligibility=DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
            )
        # UnmappedHotspotRecord forbids non-None verified_l1_root_id
        with self.assertRaises(ValueError):
            UnmappedHotspotRecord(
                raw_subject_key="1",
                source=SOURCE_OK,
                batch_id=BATCH_ID,
                status=ArtifactStatus.UNKNOWN,
                reason_code="M05_UNMAPPED_HOTSPOT",
                verified_l1_root_id="1",
                root_mapping_path=("1",),
            )
        # FixedCandidateSet forbids STRICT_PIT
        with self.assertRaises(ValueError):
            FixedCandidateSet(
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                run_id="r",
                rule_version=RULE_VERSION_DEFAULT,
                candidate_set_version="v1",
                parent_candidate_set_version=None,
                hotspot_batch_id=BATCH_ID,
                directory_view=DIR_VIEW,
                read_semantics="STRICT_PIT",
                artifact_status=ArtifactStatus.COMPLETE,
                digest_publish_eligibility=PublishEligibility.PUBLISHABLE,
                publish_eligibility=PublishEligibility.PUBLISHABLE,
                candidates=(),
                unmapped_hotspots=(),
                content_digest="0" * 64,
            )


if __name__ == "__main__":
    unittest.main()
