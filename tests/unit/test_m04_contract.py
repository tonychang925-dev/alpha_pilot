"""Pure-function unit acceptance tests for M04 Contract v0.1 (U-M04-01 .. U-M04-16).

Strictly zero mocks, zero stubs, zero fake port doubles:
all tests pass pure immutable typed dataclasses into deterministic M04 pure functions.
"""

from __future__ import annotations

from dataclasses import fields, replace
from datetime import date, datetime, timedelta, timezone, tzinfo
import inspect
import itertools
import unittest

from core.contracts.m01 import Diagnostic, ReadResult, Scope
from core.contracts.m04 import (
    CANONICAL_ARTIFACT_ORDER,
    CONTRACT_VERSION_DRAFT,
    CROSS_ROOT_UNION_RULE,
    DIGEST_SCHEMA_VERSION,
    INDUSTRY_LOGIC_CLAIM_DOMAIN,
    M04_ARTIFACT_SUBJECT_REFS,
    M04_PRODUCER_MODULE,
    M04_RULE_VERSION,
    ArtifactStatus,
    AssetCategory,
    AttributionState,
    AuthorityClass,
    CallerKind,
    CoverageScope,
    DeterministicRootMapRequest,
    EvidenceQueueType,
    ExecutionContext,
    ExecutionMode,
    FieldStatus,
    HandoverReceipt,
    JiuyanBatchRow,
    JiuyanRawGroupRow,
    JiuyanRawMemberRow,
    JyhfMatchedEventRow,
    M04EvidenceRunRequest,
    M04M01ReadPort,
    M04PureInputBundle,
    OperationChannel,
    ProducerAuthorityKind,
    ProducerAuthorityRef,
    PublishEligibility,
    RootMapEntry,
    SaveStatus,
    SemanticClaimCandidate,
    SemanticLegOutput,
    SpanReference,
    SubjectMembershipCoverageManifest,
    SubjectStockMembershipRecord,
    ThemeDirectoryRow,
    ThemeMemberRow,
    TimeFieldValue,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from engines.theme_engine.m04_root_evidence import (
    M04DigestVerifierRegistry,
    aggregate_field_statuses,
    apply_handover_receipt,
    build_m04_evidence_refs,
    build_m12_artifact_save_request,
    canonical_digest_preimage,
    compute_content_digest,
    compute_cross_root_deduplicated_stock_union,
    derive_digest_publish_eligibility,
    derive_m04_natural_version_key,
    evaluate_deterministic_root_map_from_directory,
    evaluate_funding_scope_status,
    evaluate_jiuyan_product_status,
    evaluate_jyhf_event_status,
    evaluate_m04_evidence_from_inputs,
    evaluate_manifest_status,
    project_entries_for_m05,
    validate_claim_span,
    validate_m12_context_for_m04,
)

TZ_SHANGHAI = timezone(timedelta(hours=8))
DAY = date(2026, 12, 3)
CUTOFF_SH = datetime(2026, 12, 3, 16, 0, 0, tzinfo=TZ_SHANGHAI)
IMPORTED_AT = datetime(2026, 12, 3, 16, 36, 46, tzinfo=TZ_SHANGHAI)
VIEW_SINGLE = ("jyhf", "", "20260331164916")
VIEW_ALT = ("jyhf_children", "", "")
BATCH_ID = "6f63c016-f755-4e2a-a1bc-fdd51ac43c28"
PURPOSE = "M04_EVIDENCE_ORG"

GOLDEN_MANIFEST_BYTES = 1182
GOLDEN_MANIFEST_SHA256 = (
    "e7d3db44191b5404a673f3f02acbe9fe8e7f748380462668ed72f9f62813b709"
)
GOLDEN_MANIFEST_NVK = "m04-manifest-20261203-4420ef7f8b791108"


class _NullOffsetTz(tzinfo):
    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "NULL_OFFSET"


def _make_trusted_m04_principal(
    *,
    principal_id: str = "M04",
    caller_kind: CallerKind = CallerKind.CORE_PRODUCER,
    execution_mode: ExecutionMode = ExecutionMode.PRODUCTION_LOCAL,
    allowed_write_ports: frozenset[WritePortKind] = frozenset({WritePortKind.RW}),
) -> VerifiedCallerPrincipal:
    return VerifiedCallerPrincipal(
        principal_id=principal_id,
        caller_kind=caller_kind,
        execution_mode_bound=execution_mode,
        allowed_write_ports=allowed_write_ports,
        allowed_producer_modules=frozenset({"M04"}),
        allowed_artifact_kinds_by_module={"M04": frozenset(CANONICAL_ARTIFACT_ORDER)},
        allowed_read_asset_categories=frozenset(),
    )


def _make_trusted_m12_context(
    request: M04EvidenceRunRequest,
    *,
    correlation_id: str = "corr-m04-001",
    principal: VerifiedCallerPrincipal | None = None,
    caller_id: str = "M04",
    caller_kind: CallerKind = CallerKind.CORE_PRODUCER,
    execution_mode: ExecutionMode = ExecutionMode.PRODUCTION_LOCAL,
    trade_date: date | None = None,
    cutoff_at: datetime | None = None,
    read_semantics: str = "CURRENT_READ",
    purpose: str | None = None,
    omit_principal: bool = False,
) -> ExecutionContext:
    p = None if omit_principal else (principal or _make_trusted_m04_principal(execution_mode=execution_mode))
    return ExecutionContext(
        run_id=request.run_id,
        correlation_id=correlation_id,
        verified_caller_principal=p,
        caller_id=caller_id,
        caller_kind=caller_kind,
        execution_mode=execution_mode,
        trade_date=trade_date or request.trade_date,
        cutoff_at=cutoff_at or request.cutoff_at,
        read_semantics=read_semantics,
        purpose=purpose if purpose is not None else request.purpose,
    )


def _make_l1_complete_directory(
    view: tuple[str, str, str] = VIEW_SINGLE,
) -> ReadResult[ThemeDirectoryRow]:
    src, ver, batch = view
    rows = (
        ThemeDirectoryRow("R1", "医药生物", 1, None, None, src, ver, batch),
        ThemeDirectoryRow("R2", "算力基础设施", 1, None, None, src, ver, batch),
        ThemeDirectoryRow("10", "百白破", 2, "R1", "0,R1", src, ver, batch),
        ThemeDirectoryRow("20", "液冷服务器", 2, "R2", "0,R2", src, ver, batch),
        ThemeDirectoryRow("99", "断链题材", 2, None, "0,MISSING_L1", src, ver, batch),
    )
    return ReadResult(rows=rows, quality="OK", source="jyhf_subject_node_staging", scope=Scope.all())


def _make_jiuyan_batch(
    *,
    expound: str = "公司中标算力中心液冷服务器大单，订单超预期",
    group_count: int = 1,
    member_count: int = 1,
) -> ReadResult[JiuyanBatchRow]:
    groups = tuple(
        JiuyanRawGroupRow(i, f"af-{i}", f"题材组{i}", 1, "催化")
        for i in range(1, group_count + 1)
    )
    members = tuple(
        JiuyanRawMemberRow(
            group_index=1 if group_count >= 1 else 0,
            member_index=i,
            source_stock_code=f"sz00000{i + 1}",
            stock_code=f"00000{i + 1}",
            exchange_prefix="sz",
            stock_name=f"样本股{i + 1}",
            expound=expound,
        )
        for i in range(member_count)
    )
    batch = JiuyanBatchRow(
        batch_id=BATCH_ID,
        trade_date=DAY,
        source_sha256="a" * 64,
        imported_at=IMPORTED_AT,
        group_count=group_count,
        member_count=member_count,
        groups=groups,
        members=members,
    )
    return ReadResult(
        rows=(batch,),
        quality="OK",
        source="jiuyan_attribution_raw",
        scope=Scope.ids(BATCH_ID),
    )


def _make_blocked_jyhf_result() -> ReadResult[JyhfMatchedEventRow]:
    return ReadResult(
        rows=(),
        quality="BLOCKED",
        source="M01_JYHF_MATCHED_EVENTS",
        scope=Scope.empty(),
        diagnostics=(
            Diagnostic(
                "M04_JYHF_EVENT_PORT_UNAVAILABLE",
                "M01 does not expose an authorized JYHF matched-event port",
            ),
        ),
    )


class M04ContractUnitTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # U-M04-01: Pre-request validation, interface closure & strict_pit
    # ------------------------------------------------------------------
    def test_u_m04_01_request_validation_closure_and_strict_pit(self) -> None:
        # (a) naive cutoff_at & null-offset tzinfo
        for bad_cutoff in (
            datetime(2026, 12, 3, 16, 0, 0),
            datetime(2026, 12, 3, 16, 0, 0, tzinfo=_NullOffsetTz()),
        ):
            req = M04EvidenceRunRequest(
                trade_date=DAY,
                cutoff_at=bad_cutoff,
                run_id="r1",
                purpose=PURPOSE,
            )
            out = evaluate_m04_evidence_from_inputs(req, M04PureInputBundle())
            self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
            self.assertIsNone(out.jiuyan_prep)
            self.assertIsNone(out.membership_manifest)
            self.assertIsNone(out.official_root_funding_scope)
            self.assertIsNone(out.jyhf_event_evidence)
            self.assertIsNone(out.jiuyan_event_evidence)
            self.assertIsNone(out.jiuyan_industry_logic_evidence)
            self.assertEqual((), out.handover_results)
            self.assertIn("M04_INVALID_CUTOFF", {d.code for d in out.job_diagnostics})

        # (b) empty / whitespace purpose
        for bad_purpose in ("", "   \t\n"):
            req = M04EvidenceRunRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                run_id="r2",
                purpose=bad_purpose,
            )
            out = evaluate_m04_evidence_from_inputs(req, M04PureInputBundle())
            self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
            self.assertIsNone(out.membership_manifest)
            self.assertEqual((), out.handover_results)
            self.assertIn(
                "M04_UNAUTHORIZED_PURPOSE", {d.code for d in out.job_diagnostics}
            )

        # (c) Interface closure against M05 candidate scope / cross-day backfill
        forbidden_names = {
            "candidate_root_scope",
            "candidate_roots",
            "m05_verification",
            "backfill_dates",
            "start_date",
            "end_date",
        }
        run_req_fields = {f.name for f in fields(M04EvidenceRunRequest)}
        root_req_fields = {f.name for f in fields(DeterministicRootMapRequest)}
        self.assertTrue(run_req_fields.isdisjoint(forbidden_names))
        self.assertTrue(root_req_fields.isdisjoint(forbidden_names))
        for method_name in (
            "read_theme_directory",
            "read_theme_members",
            "read_jiuyan_batch",
            "read_jyhf_matched_events",
        ):
            sig = inspect.signature(getattr(M04M01ReadPort, method_name))
            self.assertTrue(set(sig.parameters.keys()).isdisjoint(forbidden_names))

        with self.assertRaises(TypeError):
            M04EvidenceRunRequest(  # type: ignore[call-arg]
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                run_id="r3",
                purpose=PURPOSE,
                candidate_root_scope=("R1",),
            )
        with self.assertRaises(TypeError):
            DeterministicRootMapRequest(  # type: ignore[call-arg]
                subject_keys=("10",),
                purpose=PURPOSE,
                cutoff_at=CUTOFF_SH,
                backfill_dates=(DAY,),
            )

        # (d) strict_pit=True -> S2 deterministic fail-closed
        pit_req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="r-pit",
            purpose=PURPOSE,
            jiuyan_batch_id=BATCH_ID,
            strict_pit=True,
        )
        pit_out = evaluate_m04_evidence_from_inputs(
            pit_req,
            M04PureInputBundle(),
            attempt_handover=True,  # Must NOT call handover in S2
        )
        self.assertEqual(ArtifactStatus.COMPLETE, pit_out.job_status)
        self.assertIsNotNone(pit_out.jiuyan_prep)
        assert pit_out.jiuyan_prep is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, pit_out.jiuyan_prep.status)
        self.assertIsNone(pit_out.jiuyan_prep.group_count)
        self.assertIsNone(pit_out.jiuyan_prep.member_count)
        self.assertEqual(
            FieldStatus.UNKNOWN, pit_out.jiuyan_prep.timestamps.imported_at.status
        )
        five = (
            pit_out.membership_manifest,
            pit_out.official_root_funding_scope,
            pit_out.jyhf_event_evidence,
            pit_out.jiuyan_event_evidence,
            pit_out.jiuyan_industry_logic_evidence,
        )
        for art in five:
            self.assertIsNotNone(art)
            assert art is not None
            self.assertEqual("PIT_REJECTED", art.read_semantics)
            self.assertEqual(ArtifactStatus.UNKNOWN, art.artifact_status)
            self.assertEqual(PublishEligibility.WITHHELD, art.digest_publish_eligibility)
            self.assertEqual(PublishEligibility.WITHHELD, art.publish_eligibility)
            self.assertIn("M04_STRICT_PIT_REJECTED", {d.code for d in art.diagnostics})
            self.assertEqual(art.content_digest, compute_content_digest(art))
        assert pit_out.membership_manifest is not None
        self.assertEqual(0, pit_out.membership_manifest.requested_subject_count)
        self.assertIsNone(pit_out.membership_manifest.directory_request_coverage_ratio)
        self.assertEqual(5, len(pit_out.handover_results))
        for hr in pit_out.handover_results:
            self.assertEqual(SaveStatus.NOT_ATTEMPTED, hr.save_status)
            self.assertEqual(PublishEligibility.WITHHELD, hr.publish_eligibility)

    # ------------------------------------------------------------------
    # U-M04-02: RC-01(M) L1=0 fail-closed (M04-S01)
    # ------------------------------------------------------------------
    def test_u_m04_02_rc01_zero_l1_fail_closed(self) -> None:
        src, ver, batch = VIEW_SINGLE
        dir_rows = (
            ThemeDirectoryRow("13", "医疗服务", 2, None, "0,1", src, ver, batch),
            ThemeDirectoryRow("4", "生物疫苗", 2, None, "0,1", src, ver, batch),
            ThemeDirectoryRow("10", "百白破", 3, "4", "0,1,4", src, ver, batch),
            ThemeDirectoryRow("130", "航空运输", 2, None, "0,129", src, ver, batch),
            ThemeDirectoryRow("133", "航空公司", 3, None, "0,129,130", src, ver, batch),
        )
        dir_res = ReadResult(
            rows=dir_rows,
            quality="PARTIAL",
            source="jyhf_subject_node_staging",
            scope=Scope.all(),
            diagnostics=(
                Diagnostic(
                    "UNKNOWN_L1_COMPLETENESS",
                    "observed directory is not an evidenced complete official L1 hierarchy",
                ),
            ),
        )
        req = DeterministicRootMapRequest(
            subject_keys=("13", "10", "133"),
            purpose=PURPOSE,
            cutoff_at=CUTOFF_SH,
            directory_view=VIEW_SINGLE,
        )
        resp = evaluate_deterministic_root_map_from_directory(req, dir_res)
        self.assertEqual(ArtifactStatus.UNKNOWN, resp.status)
        self.assertEqual(3, len(resp.entries))
        for entry in resp.entries:
            self.assertEqual(ArtifactStatus.UNKNOWN, entry.status)
            self.assertIsNone(entry.verified_l1_root_id)
            self.assertEqual((), entry.root_mapping_path)
            codes = {d.code for d in entry.diagnostics}
            self.assertIn("M04_L1_ENTITY_MISSING_OR_INVALID", codes)
            self.assertIn("UNKNOWN_L1_COMPLETENESS", codes)
            self.assertIn("M04_ANCESTORS_RAW_CLUE", codes)

    # ------------------------------------------------------------------
    # U-M04-03: RC-01(M) 5-rule deterministic decision table (positive & negative)
    # ------------------------------------------------------------------
    def test_u_m04_03_rc01_five_rule_decision_table(self) -> None:
        src, ver, batch = VIEW_SINGLE
        # (a) Dual-source directory with directory_view=None -> M04_DIRECTORY_VIEW_AMBIGUOUS
        dual_dir = ReadResult(
            rows=(
                ThemeDirectoryRow("1", "医药", 1, None, None, src, ver, batch),
                ThemeDirectoryRow("2", "其他", 1, None, None, "jyhf_children", "", ""),
            ),
            quality="OK",
            source="jyhf_subject_node_staging",
            scope=Scope.all(),
        )
        resp_a = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("1",), PURPOSE, CUTOFF_SH, directory_view=None),
            dual_dir,
        )
        self.assertEqual(ArtifactStatus.UNKNOWN, resp_a.status)
        self.assertIn("M04_DIRECTORY_VIEW_AMBIGUOUS", {d.code for d in resp_a.entries[0].diagnostics})

        # (a2) Explicit empty directory_view -> M04_DIRECTORY_VIEW_EMPTY
        resp_empty_view = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("1",), PURPOSE, CUTOFF_SH, directory_view=("nonexistent", "", "")),
            dual_dir,
        )
        self.assertEqual(ArtifactStatus.UNKNOWN, resp_empty_view.status)
        self.assertIn("M04_DIRECTORY_VIEW_EMPTY", {d.code for d in resp_empty_view.entries[0].diagnostics})

        # (a3) R5 invalid L1 entity (blank name / non-root parent) -> M04_L1_ENTITY_MISSING_OR_INVALID
        bad_l1_dir = ReadResult(
            rows=(
                ThemeDirectoryRow("1", "   ", 1, None, None, src, ver, batch),
                ThemeDirectoryRow("2", "有效名", 1, "99", None, src, ver, batch),
            ),
            quality="OK",
            source="jyhf_subject_node_staging",
            scope=Scope.all(),
        )
        resp_bad_l1 = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("1", "2"), PURPOSE, CUTOFF_SH, directory_view=VIEW_SINGLE),
            bad_l1_dir,
        )
        self.assertEqual(ArtifactStatus.UNKNOWN, resp_bad_l1.status)
        for e in resp_bad_l1.entries:
            self.assertIn("M04_L1_ENTITY_MISSING_OR_INVALID", {d.code for d in e.diagnostics})

        # (b) Duplicate conflicting key in active view -> M04_DUPLICATE_CONFLICT_KEY
        dup_dir = ReadResult(
            rows=(
                ThemeDirectoryRow("1", "医药", 1, None, None, src, ver, batch),
                ThemeDirectoryRow("10", "百白破A", 2, "1", "0,1", src, ver, batch),
                ThemeDirectoryRow("10", "百白破B", 2, "1", "0,1", src, ver, batch),
            ),
            quality="OK",
            source="jyhf_subject_node_staging",
            scope=Scope.all(),
        )
        resp_b = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10",), PURPOSE, CUTOFF_SH, directory_view=VIEW_SINGLE),
            dup_dir,
        )
        self.assertEqual(ArtifactStatus.UNKNOWN, resp_b.status)
        self.assertIn("M04_DUPLICATE_CONFLICT_KEY", {d.code for d in resp_b.entries[0].diagnostics})

        # (c) R4 conflict: parent_source_id="4" vs ancestors_raw="0,9,4" (top L1 conflict)
        r4_dir = ReadResult(
            rows=(
                ThemeDirectoryRow("1", "医药", 1, None, None, src, ver, batch),
                ThemeDirectoryRow("9", "其他L1", 1, None, None, src, ver, batch),
                ThemeDirectoryRow("4", "生物疫苗", 2, "1", "0,1", src, ver, batch),
                ThemeDirectoryRow("10", "百白破", 3, "4", "0,9,4", src, ver, batch),
            ),
            quality="OK",
            source="jyhf_subject_node_staging",
            scope=Scope.all(),
        )
        resp_c = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10",), PURPOSE, CUTOFF_SH, directory_view=VIEW_SINGLE),
            r4_dir,
        )
        self.assertEqual(ArtifactStatus.UNKNOWN, resp_c.status)
        self.assertIn(
            "M04_PARENT_ANCESTOR_PATH_CONFLICT",
            {d.code for d in resp_c.entries[0].diagnostics},
        )

        # (d) Cycle A->B->A and level inversion
        cycle_dir = ReadResult(
            rows=(
                ThemeDirectoryRow("A", "节点A", 3, "B", None, src, ver, batch),
                ThemeDirectoryRow("B", "节点B", 2, "A", None, src, ver, batch),
                ThemeDirectoryRow("C", "倒挂父", 3, None, None, src, ver, batch),
                ThemeDirectoryRow("D", "倒挂子", 2, "C", None, src, ver, batch),
            ),
            quality="OK",
            source="jyhf_subject_node_staging",
            scope=Scope.all(),
        )
        resp_d = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("A", "D"), PURPOSE, CUTOFF_SH, directory_view=VIEW_SINGLE),
            cycle_dir,
        )
        self.assertEqual(ArtifactStatus.UNKNOWN, resp_d.status)
        # B -> A fails level inversion on B(2)->A(3), so test pure cycle via ancestors_raw too
        self.assertIn("M04_LEVEL_INVERSION", {d.code for d in resp_d.entries[1].diagnostics})
        pure_cycle_dir = ReadResult(
            rows=(
                ThemeDirectoryRow("X", "环X", 2, None, "0,Y,X", src, ver, batch),
                ThemeDirectoryRow("Y", "环Y", 1, None, None, src, ver, batch),
            ),
            quality="OK",
            source="jyhf_subject_node_staging",
            scope=Scope.all(),
        )
        resp_cycle = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("X",), PURPOSE, CUTOFF_SH, directory_view=VIEW_SINGLE),
            pure_cycle_dir,
        )
        self.assertIn("M04_ANCESTOR_CYCLE", {d.code for d in resp_cycle.entries[0].diagnostics})

        # (e) Positive: L1=1 -> L2=4 -> L3=10 (both parent_source_id and NULL parent via R3 ancestors_raw)
        pos_dir = ReadResult(
            rows=(
                ThemeDirectoryRow("1", "医药", 1, None, None, src, ver, batch),
                ThemeDirectoryRow("4", "生物疫苗", 2, None, "0,1", src, ver, batch),
                ThemeDirectoryRow("10", "百白破", 3, None, "0,1,4", src, ver, batch),
                ThemeDirectoryRow("11", "水痘", 3, "4", "0,1,4", src, ver, batch),
            ),
            quality="OK",
            source="jyhf_subject_node_staging",
            scope=Scope.all(),
        )
        resp_e = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10", "11"), PURPOSE, CUTOFF_SH, directory_view=VIEW_SINGLE),
            pos_dir,
        )
        self.assertEqual(ArtifactStatus.COMPLETE, resp_e.status)
        for entry, expected_path in zip(resp_e.entries, (("1", "4", "10"), ("1", "4", "11"))):
            self.assertEqual(ArtifactStatus.COMPLETE, entry.status)
            self.assertEqual("1", entry.verified_l1_root_id)
            self.assertEqual(expected_path, entry.root_mapping_path)

    # ------------------------------------------------------------------
    # U-M04-04: Two-layer scope separation & cross-root deduplicated union (M04-S02)
    # ------------------------------------------------------------------
    def test_u_m04_04_two_layer_scope_separation_and_cross_root_union(self) -> None:
        src, ver, batch = VIEW_SINGLE
        # (a) 4 directory keys, 3 hit, L1=0
        dir_l0 = ReadResult(
            rows=(
                ThemeDirectoryRow("10", "A", 2, None, "0,1", src, ver, batch),
                ThemeDirectoryRow("13", "B", 2, None, "0,1", src, ver, batch),
                ThemeDirectoryRow("130", "C", 2, None, "0,129", src, ver, batch),
                ThemeDirectoryRow("133", "D", 3, None, "0,129,130", src, ver, batch),
            ),
            quality="PARTIAL",
            source="jyhf_subject_node_staging",
            scope=Scope.all(),
            diagnostics=(Diagnostic("UNKNOWN_L1_COMPLETENESS", "no L1"),),
        )
        mem_3 = ReadResult(
            rows=(
                ThemeMemberRow("10", "000001.SZ", DAY, "b1"),
                ThemeMemberRow("13", "600519.SH", DAY, "b1"),
                ThemeMemberRow("130", "601111.SH", DAY, "b1"),
            ),
            quality="PARTIAL",
            source="subject_stock_daily_snapshot",
            scope=Scope.ids("10", "13", "130", "133"),
        )
        req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="r-s02-a",
            purpose=PURPOSE,
            jiuyan_batch_id=BATCH_ID,
            directory_view=VIEW_SINGLE,
        )
        out_a = evaluate_m04_evidence_from_inputs(
            req,
            M04PureInputBundle(
                directory_result=dir_l0,
                members_result=mem_3,
                jyhf_events_result=_make_blocked_jyhf_result(),
                jiuyan_batch_result=_make_jiuyan_batch(),
            ),
        )
        man = out_a.membership_manifest
        fs = out_a.official_root_funding_scope
        assert man is not None and fs is not None
        self.assertEqual(ArtifactStatus.PARTIAL, man.artifact_status)
        self.assertEqual(4, man.requested_subject_count)
        self.assertEqual(3, man.returned_subject_count)
        self.assertEqual(1, man.absent_within_requested_count)
        self.assertEqual(FieldStatus.UNKNOWN, man.enumeration_completeness)
        self.assertEqual(CoverageScope.DIRECTORY_ENUMERABLE_ONLY, man.coverage_scope)
        self.assertEqual("0.75", man.directory_request_coverage_ratio)
        self.assertEqual(FieldStatus.UNKNOWN, man.full_table_coverage_status)
        self.assertEqual(ArtifactStatus.UNKNOWN, fs.artifact_status)
        self.assertEqual((), fs.verified_root_scopes)

        # (b) Verified L1 roots R1 (S1, S2) & R2 (S2, S3) -> union len 3, NOT sum 4
        dir_ok = _make_l1_complete_directory()
        mem_overlap = ReadResult(
            rows=(
                ThemeMemberRow("10", "S1", DAY, "b1"),
                ThemeMemberRow("10", "S2", DAY, "b1"),
                ThemeMemberRow("20", "S2", DAY, "b1"),
                ThemeMemberRow("20", "S3", DAY, "b1"),
            ),
            quality="OK",
            source="subject_stock_daily_snapshot",
            scope=Scope.ids("R1", "R2", "10", "20", "99"),
        )
        out_b = evaluate_m04_evidence_from_inputs(
            req,
            M04PureInputBundle(
                directory_result=dir_ok,
                members_result=mem_overlap,
                jyhf_events_result=_make_blocked_jyhf_result(),
                jiuyan_batch_result=_make_jiuyan_batch(),
            ),
        )
        fs_b = out_b.official_root_funding_scope
        assert fs_b is not None
        self.assertEqual(CROSS_ROOT_UNION_RULE, fs_b.cross_root_union_rule)
        self.assertEqual(2, len(fs_b.verified_root_scopes))
        self.assertEqual(("S1", "S2"), fs_b.verified_root_scopes[0].deduplicated_stock_ids)
        self.assertEqual(("S2", "S3"), fs_b.verified_root_scopes[1].deduplicated_stock_ids)
        union_stocks = compute_cross_root_deduplicated_stock_union(fs_b.verified_root_scopes)
        self.assertEqual(("S1", "S2", "S3"), union_stocks)
        self.assertEqual(3, len(union_stocks))

    # ------------------------------------------------------------------
    # U-M04-05: Three-way independent baseline & S-leg NOT_ENABLED (M04-S03)
    # ------------------------------------------------------------------
    def test_u_m04_05_three_way_baseline_and_s_leg_not_enabled(self) -> None:
        req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="r-s03",
            purpose=PURPOSE,
            jiuyan_batch_id=BATCH_ID,
            directory_view=VIEW_SINGLE,
        )
        out = evaluate_m04_evidence_from_inputs(
            req,
            M04PureInputBundle(
                directory_result=_make_l1_complete_directory(),
                members_result=ReadResult(
                    rows=(ThemeMemberRow("10", "000001.SZ", DAY, "b1"),),
                    quality="PARTIAL",
                    source="subject_stock_daily_snapshot",
                    scope=Scope.ids("10"),
                ),
                jyhf_events_result=_make_blocked_jyhf_result(),
                jiuyan_batch_result=_make_jiuyan_batch(group_count=15, member_count=107),
            ),
        )
        assert out.jiuyan_prep is not None
        assert out.jyhf_event_evidence is not None
        assert out.jiuyan_event_evidence is not None
        assert out.jiuyan_industry_logic_evidence is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out.jyhf_event_evidence.artifact_status)
        self.assertEqual(ArtifactStatus.PARTIAL, out.jiuyan_prep.status)
        self.assertEqual(FieldStatus.UNKNOWN, out.jiuyan_prep.timestamps.source_visible_at.status)
        self.assertIsNone(out.jiuyan_prep.timestamps.source_visible_at.value)
        self.assertEqual(FieldStatus.UNKNOWN, out.jiuyan_prep.timestamps.captured_at.status)
        self.assertIsNone(out.jiuyan_prep.timestamps.captured_at.value)
        self.assertEqual(FieldStatus.VALID, out.jiuyan_prep.timestamps.imported_at.status)
        self.assertEqual(IMPORTED_AT, out.jiuyan_prep.timestamps.imported_at.value)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out.jiuyan_event_evidence.artifact_status)
        self.assertEqual(
            ArtifactStatus.NOT_EVALUABLE, out.jiuyan_industry_logic_evidence.artifact_status
        )
        self.assertEqual(ArtifactStatus.COMPLETE, out.job_status)
        # No global business summary status field on M04EvidenceRunOutput
        output_field_names = {f.name for f in fields(type(out))}
        self.assertNotIn("composite_status", output_field_names)
        self.assertNotIn("overall_business_status", output_field_names)

    # ------------------------------------------------------------------
    # U-M04-06: C6-Prep shared read failure propagation (M04-S03b)
    # ------------------------------------------------------------------
    def test_u_m04_06_c6_prep_shared_read_failure_propagation(self) -> None:
        req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="r-s03b",
            purpose=PURPOSE,
            jiuyan_batch_id=BATCH_ID,
            directory_view=VIEW_SINGLE,
        )
        out = evaluate_m04_evidence_from_inputs(
            req,
            M04PureInputBundle(
                directory_result=_make_l1_complete_directory(),
                members_result=ReadResult(
                    rows=(ThemeMemberRow("10", "000001.SZ", DAY, "b1"),),
                    quality="PARTIAL",
                    source="subject_stock_daily_snapshot",
                    scope=Scope.ids("10"),
                ),
                jyhf_events_result=_make_blocked_jyhf_result(),
                jiuyan_batch_exception="OperationalError: connection reset",
            ),
        )
        assert out.jiuyan_prep is not None
        assert out.jyhf_event_evidence is not None
        assert out.jiuyan_event_evidence is not None
        assert out.jiuyan_industry_logic_evidence is not None
        self.assertEqual(ArtifactStatus.FAILED, out.jiuyan_prep.status)
        self.assertEqual(ArtifactStatus.FAILED, out.jiuyan_event_evidence.artifact_status)
        self.assertEqual(
            ArtifactStatus.FAILED, out.jiuyan_industry_logic_evidence.artifact_status
        )
        self.assertEqual(ArtifactStatus.BLOCKED, out.jyhf_event_evidence.artifact_status)
        self.assertEqual(ArtifactStatus.FAILED, out.job_status)

    # ------------------------------------------------------------------
    # U-M04-07: C6-A / C6-B bidirectional independent failure isolation (M04-S03c)
    # ------------------------------------------------------------------
    def test_u_m04_07_c6a_c6b_bidirectional_failure_isolation(self) -> None:
        expound = "公司中标算力中心液冷服务器大单"
        req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="r-s03c",
            purpose=PURPOSE,
            jiuyan_batch_id=BATCH_ID,
            directory_view=VIEW_SINGLE,
        )
        base_kwargs = dict(
            directory_result=_make_l1_complete_directory(),
            members_result=ReadResult(
                rows=(ThemeMemberRow("20", "000001.SZ", DAY, "b1"),),
                quality="PARTIAL",
                source="subject_stock_daily_snapshot",
                scope=Scope.ids("20"),
            ),
            jyhf_events_result=_make_blocked_jyhf_result(),
            jiuyan_batch_result=_make_jiuyan_batch(expound=expound),
        )

        # (i) C6-B throws FAILED while C6-A is NOT_ENABLED -> P3=FAILED, P2=NOT_EVALUABLE
        out_i = evaluate_m04_evidence_from_inputs(
            req,
            M04PureInputBundle(
                **base_kwargs,
                event_leg_enabled=False,
                industry_logic_leg_enabled=True,
                industry_logic_leg_exception="RuntimeError: logic extractor crashed",
            ),
        )
        assert out_i.jiuyan_event_evidence is not None
        assert out_i.jiuyan_industry_logic_evidence is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_i.jiuyan_event_evidence.artifact_status)
        self.assertEqual(ArtifactStatus.FAILED, out_i.jiuyan_industry_logic_evidence.artifact_status)
        self.assertEqual(ArtifactStatus.FAILED, out_i.job_status)

        # (ii) C6-A throws FAILED while C6-B succeeds -> P2=FAILED, P3=PARTIAL with confirmed claim
        valid_logic_out = SemanticLegOutput(
            status=ArtifactStatus.COMPLETE,
            producer_authority=ProducerAuthorityRef(
                ProducerAuthorityKind.DETERMINISTIC_RULE, "rule-v1", "1.0"
            ),
            claims=(
                SemanticClaimCandidate(
                    claim_id="CL-B1",
                    group_index=1,
                    member_index=0,
                    stock_id="000001.SZ",
                    claim_text="液冷服务器产业逻辑",
                    span_ref=SpanReference("CL-B1", 4, 13, "算力中心液冷服务器"),
                    attribution_state=AttributionState.ATTRIBUTED,
                    candidate_l1_root_id="R2",
                ),
            ),
        )
        out_ii = evaluate_m04_evidence_from_inputs(
            req,
            M04PureInputBundle(
                **base_kwargs,
                event_leg_enabled=True,
                event_leg_exception="RuntimeError: event extractor crashed",
                industry_logic_leg_enabled=True,
                industry_logic_leg_output=valid_logic_out,
            ),
        )
        assert out_ii.jiuyan_event_evidence is not None
        assert out_ii.jiuyan_industry_logic_evidence is not None
        self.assertEqual(ArtifactStatus.FAILED, out_ii.jiuyan_event_evidence.artifact_status)
        self.assertEqual(ArtifactStatus.PARTIAL, out_ii.jiuyan_industry_logic_evidence.artifact_status)
        self.assertEqual(1, len(out_ii.jiuyan_industry_logic_evidence.confirmed_dataset))
        self.assertEqual(ArtifactStatus.FAILED, out_ii.job_status)

    # ------------------------------------------------------------------
    # U-M04-08: Missing explicit jiuyan_batch_id -> BLOCKED (M04-S04)
    # ------------------------------------------------------------------
    def test_u_m04_08_missing_jiuyan_batch_id_blocked(self) -> None:
        req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="r-s04",
            purpose=PURPOSE,
            jiuyan_batch_id=None,
            directory_view=VIEW_SINGLE,
        )
        out = evaluate_m04_evidence_from_inputs(
            req,
            M04PureInputBundle(
                directory_result=_make_l1_complete_directory(),
                members_result=ReadResult(
                    rows=(ThemeMemberRow("10", "000001.SZ", DAY, "b1"),),
                    quality="PARTIAL",
                    source="subject_stock_daily_snapshot",
                    scope=Scope.ids("10"),
                ),
                jyhf_events_result=_make_blocked_jyhf_result(),
            ),
        )
        assert out.jiuyan_prep is not None
        assert out.membership_manifest is not None
        assert out.jyhf_event_evidence is not None
        assert out.jiuyan_event_evidence is not None
        assert out.jiuyan_industry_logic_evidence is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out.jiuyan_prep.status)
        self.assertEqual(ArtifactStatus.BLOCKED, out.jiuyan_event_evidence.artifact_status)
        self.assertEqual(
            ArtifactStatus.BLOCKED, out.jiuyan_industry_logic_evidence.artifact_status
        )
        self.assertIn("EXPLICIT_VERSION_REQUIRED", {d.code for d in out.jiuyan_prep.diagnostics})
        self.assertEqual(ArtifactStatus.PARTIAL, out.membership_manifest.artifact_status)
        self.assertEqual(ArtifactStatus.COMPLETE, out.job_status)

    # ------------------------------------------------------------------
    # U-M04-09: Deterministic Span validator algorithm (M04-S05)
    # ------------------------------------------------------------------
    def test_u_m04_09_deterministic_span_validator(self) -> None:
        expound = "公司中标算力中心液冷服务器大单"
        # (a) Exact substring
        ok = validate_claim_span(
            source_expound=expound,
            span_ref=SpanReference("c1", 4, 13, "算力中心液冷服务器"),
        )
        self.assertEqual(ArtifactStatus.COMPLETE, ok.status)
        self.assertEqual(4, ok.validated_start)
        self.assertEqual(13, ok.validated_end)
        self.assertEqual("算力中心液冷服务器", ok.matched_text)
        self.assertIsNone(ok.reason_code)

        # (b) Mismatched text, (c) out-of-bounds, (d) empty string
        for ref in (
            SpanReference("c2", 4, 13, "光模块"),
            SpanReference("c3", 0, 99, "公司中标"),
            SpanReference("c4", 2, 2, ""),
        ):
            bad = validate_claim_span(source_expound=expound, span_ref=ref)
            self.assertEqual(ArtifactStatus.UNKNOWN, bad.status)
            self.assertIsNone(bad.validated_start)
            self.assertIsNone(bad.validated_end)
            self.assertIsNone(bad.matched_text)
            self.assertEqual("INVALID_SPAN", bad.reason_code)

    # ------------------------------------------------------------------
    # U-M04-10: AP-R38 Product 1 multi-Root preservation & H_ev 4-way
    # ------------------------------------------------------------------
    def test_u_m04_10_jyhf_event_multi_root_and_hev(self) -> None:
        req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="r-p1",
            purpose=PURPOSE,
            jiuyan_batch_id=BATCH_ID,
            directory_view=VIEW_SINGLE,
        )
        dir_ok = _make_l1_complete_directory()
        mem_ok = ReadResult(
            rows=(ThemeMemberRow("10", "000001.SZ", DAY, "b1"),),
            quality="OK",
            source="subject_stock_daily_snapshot",
            scope=Scope.ids("10"),
        )
        # (a) E1 -> R1 & R2 preserved, E2 -> 99 (UNKNOWN): N_ev=3, M_ok=2 -> PARTIAL
        ev_a = ReadResult(
            rows=(
                JyhfMatchedEventRow("E1", DAY, "10", "jyhf", CUTOFF_SH, CUTOFF_SH, CUTOFF_SH),
                JyhfMatchedEventRow("E1", DAY, "20", "jyhf", CUTOFF_SH, CUTOFF_SH, CUTOFF_SH),
                JyhfMatchedEventRow("E2", DAY, "99", "jyhf", CUTOFF_SH, CUTOFF_SH, CUTOFF_SH),
            ),
            quality="OK",
            source="M01_JYHF_MATCHED_EVENTS",
            scope=Scope.all(),
        )
        out_a = evaluate_m04_evidence_from_inputs(
            req,
            M04PureInputBundle(
                directory_result=dir_ok,
                members_result=mem_ok,
                jyhf_events_result=ev_a,
                jiuyan_batch_result=_make_jiuyan_batch(),
            ),
        )
        p1_a = out_a.jyhf_event_evidence
        assert p1_a is not None
        self.assertEqual(ArtifactStatus.PARTIAL, p1_a.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, p1_a.digest_publish_eligibility)
        e1_roots = [r.verified_l1_root_id for r in p1_a.records if r.event_id == "E1"]
        self.assertEqual(["R1", "R2"], e1_roots)
        e2_recs = [r for r in p1_a.records if r.event_id == "E2"]
        self.assertEqual(1, len(e2_recs))
        self.assertEqual(ArtifactStatus.UNKNOWN, e2_recs[0].status)

        # (b) s_jyhf=PARTIAL, N_ev=2, M_ok=0 -> UNKNOWN (never PARTIAL)
        ev_b = ReadResult(
            rows=(
                JyhfMatchedEventRow("E3", DAY, "99", "jyhf"),
                JyhfMatchedEventRow("E4", DAY, "UNKNOWN_KEY", "jyhf"),
            ),
            quality="PARTIAL",
            source="M01_JYHF_MATCHED_EVENTS",
            scope=Scope.all(),
        )
        out_b = evaluate_m04_evidence_from_inputs(
            req,
            M04PureInputBundle(
                directory_result=dir_ok,
                members_result=mem_ok,
                jyhf_events_result=ev_b,
                jiuyan_batch_result=_make_jiuyan_batch(),
            ),
        )
        p1_b = out_b.jyhf_event_evidence
        assert p1_b is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, p1_b.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, p1_b.digest_publish_eligibility)
        self.assertEqual(ArtifactStatus.UNKNOWN, evaluate_jyhf_event_status(ArtifactStatus.PARTIAL, ArtifactStatus.PARTIAL, 2, 0))

        # (c) s_jyhf=PARTIAL, N_ev=0 -> NOT_EVALUABLE
        ev_c = ReadResult(
            rows=(),
            quality="PARTIAL",
            source="M01_JYHF_MATCHED_EVENTS",
            scope=Scope.all(),
        )
        out_c = evaluate_m04_evidence_from_inputs(
            req,
            M04PureInputBundle(
                directory_result=dir_ok,
                members_result=mem_ok,
                jyhf_events_result=ev_c,
                jiuyan_batch_result=_make_jiuyan_batch(),
            ),
        )
        p1_c = out_c.jyhf_event_evidence
        assert p1_c is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, p1_c.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, p1_c.digest_publish_eligibility)

    # ------------------------------------------------------------------
    # U-M04-11: Six-state isolation, tripartite binding, FullMemberEnumVerified & D_leg (M04-S06)
    # ------------------------------------------------------------------
    def test_u_m04_11_six_state_tripartite_binding_and_d_leg(self) -> None:
        expound = "公司中标算力中心液冷服务器大单"
        valid_span = SpanReference("C", 4, 13, "算力中心液冷服务器")
        pa = ProducerAuthorityRef(ProducerAuthorityKind.DETERMINISTIC_RULE, "rule-v1", "1.0")
        req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="r-s06",
            purpose=PURPOSE,
            jiuyan_batch_id=BATCH_ID,
            directory_view=VIEW_SINGLE,
        )
        dir_ok = _make_l1_complete_directory()
        mem_full = ReadResult(
            rows=(
                ThemeMemberRow("10", "S1", DAY, "b1"),
                ThemeMemberRow("10", "S_MULTI", DAY, "b1"),
                ThemeMemberRow("20", "S_MULTI", DAY, "b1"),
                ThemeMemberRow("99", "S_UNK", DAY, "b1"),
            ),
            quality="OK",
            source="subject_stock_daily_snapshot",
            scope=Scope.ids("R1", "R2", "10", "20", "99"),
        )
        valid_sv = TimeFieldValue(CUTOFF_SH, FieldStatus.VALID, None)

        def run_case(
            claims: tuple[SemanticClaimCandidate, ...],
            *,
            full_enum: bool,
            leg_status: ArtifactStatus = ArtifactStatus.COMPLETE,
            leg_pa: ProducerAuthorityRef = pa,
            binding_override: ArtifactStatus | None = None,
            mem_quality: str = "OK",
        ):
            mem_res = ReadResult(
                rows=mem_full.rows,
                quality=mem_quality,
                source=mem_full.source,
                scope=mem_full.scope,
            )
            leg_out = SemanticLegOutput(
                status=leg_status,
                producer_authority=leg_pa,
                claims=claims,
            )
            return evaluate_m04_evidence_from_inputs(
                req,
                M04PureInputBundle(
                    directory_result=dir_ok,
                    members_result=mem_res,
                    jyhf_events_result=_make_blocked_jyhf_result(),
                    jiuyan_batch_result=replace(
                        _make_jiuyan_batch(expound=expound),
                        rows=(
                            replace(
                                _make_jiuyan_batch(expound=expound).rows[0],
                                members=(
                                    replace(
                                        _make_jiuyan_batch(expound=expound).rows[0].members[0],
                                        stock_code=claims[0].stock_id if claims else "000001",
                                        exchange_prefix=None,
                                    ),
                                ),
                            ),
                        ),
                    ),
                    full_enumeration_verified=full_enum,
                    jiuyan_source_visible_at=valid_sv if full_enum else None,
                    jiuyan_captured_at=valid_sv if full_enum else None,
                    event_leg_enabled=True,
                    event_leg_output=leg_out,
                    industry_logic_leg_enabled=True,
                    industry_logic_leg_output=leg_out,
                    binding_source_override_status=binding_override,
                ),
            )

        # (a) FULL_ENUMERATION_VERIFIED mixed 6 states + 1 INVALID_SPAN
        mixed_claims = (
            SemanticClaimCandidate("C1", 1, 0, "S1", "t1", SpanReference("C1", 4, 13, "算力中心液冷服务器"), AttributionState.ATTRIBUTED, "R1"),
            SemanticClaimCandidate("C2", 1, 0, "S1", "t2", SpanReference("C2", 4, 13, "算力中心液冷服务器"), AttributionState.UNIQUE_CANDIDATE, "R1"),
            SemanticClaimCandidate("C3", 1, 0, "S1", "t3", SpanReference("C3", 4, 13, "算力中心液冷服务器"), AttributionState.AMBIGUOUS_ROOT, None),
            SemanticClaimCandidate("C4", 1, 0, "S1", "t4", SpanReference("C4", 4, 13, "算力中心液冷服务器"), AttributionState.CONFLICTED, None),
            SemanticClaimCandidate("C5", 1, 0, "S1", "t5", SpanReference("C5", 4, 13, "算力中心液冷服务器"), AttributionState.UNMAPPED, None),
            SemanticClaimCandidate("C6", 1, 0, "S_NONE", "t6", SpanReference("C6", 4, 13, "算力中心液冷服务器"), AttributionState.NO_OFFICIAL_MEMBER_ROOT, None),
            SemanticClaimCandidate("C7", 1, 0, "S1", "t7", SpanReference("C7", 4, 13, "错误子串"), AttributionState.ATTRIBUTED, "R1"),
        )
        out_a = run_case(mixed_claims, full_enum=True)
        assert out_a.jiuyan_event_evidence is not None and out_a.jiuyan_industry_logic_evidence is not None
        self.assertEqual(ArtifactStatus.PARTIAL, out_a.jiuyan_event_evidence.artifact_status)
        self.assertEqual(("C1",), tuple(r.claim_id for r in out_a.jiuyan_event_evidence.confirmed_queue))
        self.assertEqual(("10",), out_a.jiuyan_event_evidence.confirmed_queue[0].official_member_subject_keys)
        self.assertEqual(("C2",), tuple(r.claim_id for r in out_a.jiuyan_event_evidence.candidate_queue))
        self.assertEqual(5, len(out_a.jiuyan_event_evidence.rejected_diagnostics))
        self.assertFalse(out_a.jiuyan_industry_logic_evidence.candidate_eligible_for_formal_mainline)
        self.assertEqual(INDUSTRY_LOGIC_CLAIM_DOMAIN, out_a.jiuyan_industry_logic_evidence.claim_domain)

        # (b1) FULL_ENUMERATION_VERIFIED mismatch -> M04_STOCK_NOT_MEMBER_OF_CANDIDATE_ROOT
        mismatch_claim = (
            SemanticClaimCandidate("CM", 1, 0, "S1", "t", SpanReference("CM", 4, 13, "算力中心液冷服务器"), AttributionState.ATTRIBUTED, "R2"),
        )
        out_b1 = run_case(mismatch_claim, full_enum=True)
        assert out_b1.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_b1.jiuyan_event_evidence.artifact_status)
        self.assertEqual((), out_b1.jiuyan_event_evidence.confirmed_queue)
        rej_b1 = out_b1.jiuyan_event_evidence.rejected_diagnostics[0]
        self.assertEqual("M04_STOCK_NOT_MEMBER_OF_CANDIDATE_ROOT", rej_b1.reason_code)
        self.assertEqual("R2", rej_b1.candidate_l1_root_id)
        self.assertEqual(("R1",), rej_b1.observed_member_l1_root_ids)

        # (b2) DIRECTORY_ENUMERABLE_ONLY mismatch -> M04_MEMBER_COVERAGE_INCOMPLETE_UNKNOWN (never STOCK_NOT_MEMBER)
        out_b2 = run_case(mismatch_claim, full_enum=False, mem_quality="PARTIAL")
        assert out_b2.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_b2.jiuyan_event_evidence.artifact_status)
        rej_b2 = out_b2.jiuyan_event_evidence.rejected_diagnostics[0]
        self.assertEqual("M04_MEMBER_COVERAGE_INCOMPLETE_UNKNOWN", rej_b2.reason_code)
        self.assertEqual(("R1",), rej_b2.observed_member_l1_root_ids)
        self.assertIn("M04_DIRECTORY_ENUMERABLE_ONLY", {d.code for d in out_b2.jiuyan_event_evidence.diagnostics})

        # (c1) FULL_ENUMERATION_VERIFIED S_NONE -> NO_OFFICIAL_MEMBER_ROOT / M04_NO_OFFICIAL_MEMBER_ROOT
        for attr_st in (AttributionState.ATTRIBUTED, AttributionState.NO_OFFICIAL_MEMBER_ROOT):
            c_none = (
                SemanticClaimCandidate("CN", 1, 0, "S_NONE", "t", SpanReference("CN", 4, 13, "算力中心液冷服务器"), attr_st, "R1"),
            )
            out_c1 = run_case(c_none, full_enum=True)
            assert out_c1.jiuyan_event_evidence is not None
            self.assertEqual(ArtifactStatus.UNKNOWN, out_c1.jiuyan_event_evidence.artifact_status)
            rej_c1 = out_c1.jiuyan_event_evidence.rejected_diagnostics[0]
            self.assertEqual(AttributionState.NO_OFFICIAL_MEMBER_ROOT, rej_c1.attribution_state)
            self.assertEqual("M04_NO_OFFICIAL_MEMBER_ROOT", rej_c1.reason_code)
            self.assertEqual((), rej_c1.observed_member_l1_root_ids)

        # (c2) DIRECTORY_ENUMERABLE_ONLY S_NONE -> M04_MEMBER_COVERAGE_INCOMPLETE_UNKNOWN (never NO_OFFICIAL_MEMBER_ROOT)
        for attr_st in (AttributionState.ATTRIBUTED, AttributionState.NO_OFFICIAL_MEMBER_ROOT):
            c_none = (
                SemanticClaimCandidate("CN", 1, 0, "S_NONE", "t", SpanReference("CN", 4, 13, "算力中心液冷服务器"), attr_st, "R1"),
            )
            out_c2 = run_case(c_none, full_enum=False, mem_quality="PARTIAL")
            assert out_c2.jiuyan_event_evidence is not None
            self.assertEqual(ArtifactStatus.UNKNOWN, out_c2.jiuyan_event_evidence.artifact_status)
            rej_c2 = out_c2.jiuyan_event_evidence.rejected_diagnostics[0]
            self.assertEqual("M04_MEMBER_COVERAGE_INCOMPLETE_UNKNOWN", rej_c2.reason_code)
            self.assertNotEqual(AttributionState.NO_OFFICIAL_MEMBER_ROOT, rej_c2.attribution_state)
            self.assertIn("M04_DIRECTORY_ENUMERABLE_ONLY", {d.code for d in out_c2.jiuyan_event_evidence.diagnostics})

        # (c3) Step 3b falsification: S-leg claims NO_OFFICIAL_MEMBER_ROOT while M01 has member S1 -> CONFLICTED
        falsified_none = (
            SemanticClaimCandidate("CF", 1, 0, "S1", "t", SpanReference("CF", 4, 13, "算力中心液冷服务器"), AttributionState.NO_OFFICIAL_MEMBER_ROOT, None),
        )
        out_c3 = run_case(falsified_none, full_enum=True)
        assert out_c3.jiuyan_event_evidence is not None
        rej_c3 = out_c3.jiuyan_event_evidence.rejected_diagnostics[0]
        self.assertEqual(AttributionState.CONFLICTED, rej_c3.attribution_state)
        self.assertEqual("CONFLICTED", rej_c3.reason_code)
        self.assertEqual(("R1",), rej_c3.observed_member_l1_root_ids)

        # (c4) Step 2 missing/blank stock_id -> M04_MISSING_STOCK_ID
        missing_sid = (
            SemanticClaimCandidate("CSID", 1, 0, "  ", "t", SpanReference("CSID", 4, 13, "算力中心液冷服务器"), AttributionState.NO_OFFICIAL_MEMBER_ROOT, None),
        )
        out_c4 = run_case(missing_sid, full_enum=True)
        assert out_c4.jiuyan_event_evidence is not None
        rej_c4 = out_c4.jiuyan_event_evidence.rejected_diagnostics[0]
        self.assertEqual("M04_MISSING_STOCK_ID", rej_c4.reason_code)
        self.assertEqual(AttributionState.UNMAPPED, rej_c4.attribution_state)

        # (d1) Multi-Root full preservation under FULL_ENUMERATION_VERIFIED
        multi_claims = (
            SemanticClaimCandidate("C_MULTI", 1, 0, "S_MULTI", "t", SpanReference("C_MULTI", 4, 13, "算力中心液冷服务器"), AttributionState.ATTRIBUTED, "R2"),
            SemanticClaimCandidate("C_MULTI", 1, 0, "S_MULTI", "t", SpanReference("C_MULTI", 4, 13, "算力中心液冷服务器"), AttributionState.ATTRIBUTED, "R1"),
        )
        out_d1 = run_case(multi_claims, full_enum=True)
        assert out_d1.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_d1.jiuyan_event_evidence.artifact_status)
        self.assertEqual(2, len(out_d1.jiuyan_event_evidence.confirmed_queue))
        self.assertEqual(("R1", "R2"), tuple(r.verified_l1_root_id for r in out_d1.jiuyan_event_evidence.confirmed_queue))
        self.assertEqual(("10",), out_d1.jiuyan_event_evidence.confirmed_queue[0].official_member_subject_keys)
        self.assertEqual(("20",), out_d1.jiuyan_event_evidence.confirmed_queue[1].official_member_subject_keys)

        # (d2) DIRECTORY_ENUMERABLE_ONLY positive proof preserved -> confirmed + PARTIAL product
        pos_one = (
            SemanticClaimCandidate("CP", 1, 0, "S1", "t", SpanReference("CP", 4, 13, "算力中心液冷服务器"), AttributionState.ATTRIBUTED, "R1"),
        )
        out_d2 = run_case(pos_one, full_enum=False, mem_quality="PARTIAL")
        assert out_d2.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.PARTIAL, out_d2.jiuyan_event_evidence.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_d2.jiuyan_event_evidence.digest_publish_eligibility)
        self.assertEqual(1, len(out_d2.jiuyan_event_evidence.confirmed_queue))
        self.assertEqual("R1", out_d2.jiuyan_event_evidence.confirmed_queue[0].verified_l1_root_id)

        # (e) Binding source UNKNOWN / BLOCKED / FAILED
        unk_claim = (
            SemanticClaimCandidate("CU", 1, 0, "S_UNK", "t", SpanReference("CU", 4, 13, "算力中心液冷服务器"), AttributionState.ATTRIBUTED, "R1"),
        )
        out_e_unk = run_case(unk_claim, full_enum=True)
        assert out_e_unk.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_e_unk.jiuyan_event_evidence.artifact_status)
        self.assertEqual("M04_MEMBER_ROOT_RESOLUTION_UNKNOWN", out_e_unk.jiuyan_event_evidence.rejected_diagnostics[0].reason_code)

        out_e_blk = run_case(pos_one, full_enum=True, binding_override=ArtifactStatus.BLOCKED)
        assert out_e_blk.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_e_blk.jiuyan_event_evidence.artifact_status)
        self.assertEqual((), out_e_blk.jiuyan_event_evidence.confirmed_queue)
        self.assertIn("M04_BINDING_SOURCE_BLOCKED", {d.code for d in out_e_blk.jiuyan_event_evidence.diagnostics})

        out_e_fail = run_case(pos_one, full_enum=True, binding_override=ArtifactStatus.FAILED)
        assert out_e_fail.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.FAILED, out_e_fail.jiuyan_event_evidence.artifact_status)
        self.assertEqual(ArtifactStatus.FAILED, out_e_fail.job_status)
        self.assertIn("M04_BINDING_SOURCE_FAILED", {d.code for d in out_e_fail.jiuyan_event_evidence.diagnostics})

        # (f) All claims rejected -> UNKNOWN + M04_S_LEG_ALL_CLAIMS_REJECTED
        all_rej = (
            SemanticClaimCandidate("CR1", 1, 0, "S1", "t", SpanReference("CR1", 4, 13, "算力中心液冷服务器"), AttributionState.UNMAPPED, None),
            SemanticClaimCandidate("CR2", 1, 0, "S1", "t", SpanReference("CR2", 4, 13, "算力中心液冷服务器"), AttributionState.CONFLICTED, None),
        )
        out_f = run_case(all_rej, full_enum=True)
        assert out_f.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_f.jiuyan_event_evidence.artifact_status)
        self.assertIn("M04_S_LEG_ALL_CLAIMS_REJECTED", {d.code for d in out_f.jiuyan_event_evidence.diagnostics})

        # (g) Enabled empty claims -> NOT_EVALUABLE + M04_S_LEG_EMPTY_CLAIMS
        out_g = run_case((), full_enum=True)
        assert out_g.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_g.jiuyan_event_evidence.artifact_status)
        self.assertIn("M04_S_LEG_EMPTY_CLAIMS", {d.code for d in out_g.jiuyan_event_evidence.diagnostics})

        # (h) Contract violations: NOT_ENABLED with claims, blank authority_id, conflicting dup key
        out_h1 = run_case(
            pos_one,
            full_enum=True,
            leg_pa=ProducerAuthorityRef(ProducerAuthorityKind.NOT_ENABLED),
        )
        assert out_h1.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.FAILED, out_h1.jiuyan_event_evidence.artifact_status)
        self.assertEqual((), out_h1.jiuyan_event_evidence.confirmed_queue)
        self.assertIn("M04_S_LEG_CONTRACT_VIOLATION", {d.code for d in out_h1.jiuyan_event_evidence.diagnostics})

        out_h2 = run_case(
            pos_one,
            full_enum=True,
            leg_pa=ProducerAuthorityRef(ProducerAuthorityKind.DETERMINISTIC_RULE, "   ", "1.0"),
        )
        assert out_h2.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.FAILED, out_h2.jiuyan_event_evidence.artifact_status)

        dup_conflict_claims = (
            SemanticClaimCandidate("CDUP", 1, 0, "S1", "text-A", valid_span, AttributionState.ATTRIBUTED, "R1"),
            SemanticClaimCandidate("CDUP", 1, 0, "S1", "text-B", valid_span, AttributionState.ATTRIBUTED, "R1"),
        )
        out_h3 = run_case(dup_conflict_claims, full_enum=True)
        assert out_h3.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.FAILED, out_h3.jiuyan_event_evidence.artifact_status)
        self.assertEqual(ArtifactStatus.FAILED, out_h3.job_status)

        # (i) FULL_ENUMERATION_VERIFIED all confirmed -> COMPLETE
        out_i = run_case(pos_one, full_enum=True)
        assert out_i.jiuyan_event_evidence is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_i.jiuyan_event_evidence.artifact_status)

    # ------------------------------------------------------------------
    # U-M04-12: M12 handover write-failure all 4 branches (M04-S07)
    # ------------------------------------------------------------------
    def test_u_m04_12_m12_handover_write_failure_four_branches(self) -> None:
        req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="r-s07",
            purpose=PURPOSE,
            jiuyan_batch_id=BATCH_ID,
            directory_view=VIEW_SINGLE,
        )
        ctx = _make_trusted_m12_context(req)
        bundle = M04PureInputBundle(
            directory_result=_make_l1_complete_directory(),
            members_result=ReadResult(
                rows=(ThemeMemberRow("10", "000001.SZ", DAY, "b1"),),
                quality="PARTIAL",
                source="subject_stock_daily_snapshot",
                scope=Scope.ids("10"),
            ),
            jyhf_events_result=_make_blocked_jyhf_result(),
            jiuyan_batch_result=_make_jiuyan_batch(),
        )
        base = evaluate_m04_evidence_from_inputs(req, bundle)
        assert base.membership_manifest is not None
        orig_digest = base.membership_manifest.content_digest
        orig_status = base.membership_manifest.artifact_status
        orig_dpe = base.membership_manifest.digest_publish_eligibility

        good_receipts = {
            kind: HandoverReceipt(
                SaveStatus.SAVED,
                f"m12-pin-{kind}",
                getattr(
                    base,
                    {
                        "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": "membership_manifest",
                        "OFFICIAL_ROOT_FUNDING_SCOPE": "official_root_funding_scope",
                        "JYHF_EVENT_EVIDENCE": "jyhf_event_evidence",
                        "JIUYAN_EVENT_EVIDENCE": "jiuyan_event_evidence",
                        "JIUYAN_INDUSTRY_LOGIC_EVIDENCE": "jiuyan_industry_logic_evidence",
                    }[kind],
                ).content_digest,
            )
            for kind in CANONICAL_ARTIFACT_ORDER
        }

        cases = (
            ("exception", dict(handover_receipts=good_receipts, handover_exceptions={"SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": "IOError: disk full"})),
            ("save_failed", dict(handover_receipts={**good_receipts, "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": HandoverReceipt(SaveStatus.SAVE_FAILED, None, None)})),
            ("blank_ref", dict(handover_receipts={**good_receipts, "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": HandoverReceipt(SaveStatus.SAVED, "   ", orig_digest)})),
            ("digest_mismatch", dict(handover_receipts={**good_receipts, "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": HandoverReceipt(SaveStatus.SAVED, "m12-v1", "0" * 64)})),
        )
        for name, kwargs in cases:
            with self.subTest(branch=name):
                out = evaluate_m04_evidence_from_inputs(
                    req,
                    bundle,
                    m12_context=ctx,
                    attempt_handover=True,
                    **kwargs,
                )
                self.assertEqual(ArtifactStatus.FAILED, out.job_status)
                man = out.membership_manifest
                assert man is not None
                hr = out.handover_results[0]
                self.assertEqual(SaveStatus.SAVE_FAILED, hr.save_status)
                self.assertIsNone(hr.pinned_version_ref)
                self.assertEqual(PublishEligibility.NOT_PUBLISHED, hr.publish_eligibility)
                self.assertEqual(PublishEligibility.NOT_PUBLISHED, man.publish_eligibility)
                # Original internal status, digest_publish_eligibility, and content_digest unchanged
                self.assertEqual(orig_status, man.artifact_status)
                self.assertEqual(orig_dpe, man.digest_publish_eligibility)
                self.assertEqual(orig_digest, man.content_digest)
                self.assertEqual(orig_digest, compute_content_digest(man))

    # ------------------------------------------------------------------
    # U-M04-13: M04-DIGEST-v1 Golden Vector & deterministic rerun
    # ------------------------------------------------------------------
    def test_u_m04_13_golden_vector_and_deterministic_rerun(self) -> None:
        manifest_base = SubjectMembershipCoverageManifest(
            artifact_kind="SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST",
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            directory_view=VIEW_SINGLE,
            read_semantics="CURRENT_READ",
            contract_version=CONTRACT_VERSION_DRAFT,
            artifact_status=ArtifactStatus.PARTIAL,
            digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            requested_subject_count=4,
            returned_subject_count=3,
            absent_within_requested_count=1,
            enumeration_completeness=FieldStatus.UNKNOWN,
            coverage_scope=CoverageScope.DIRECTORY_ENUMERABLE_ONLY,
            directory_request_coverage_ratio="0.75",
            full_table_coverage_status=FieldStatus.UNKNOWN,
            memberships=(
                SubjectStockMembershipRecord("10", "000001.SZ", DAY, "tushare_join_subject_stock_daily_20261203"),
                SubjectStockMembershipRecord("13", "600519.SH", DAY, "tushare_join_subject_stock_daily_20261203"),
                SubjectStockMembershipRecord("130", "601111.SH", DAY, "tushare_join_subject_stock_daily_20261203"),
            ),
            content_digest="",
            diagnostics=(
                Diagnostic(
                    code="UNKNOWN_L1_COMPLETENESS",
                    message="observed directory is not an evidenced complete official L1 hierarchy",
                    field="directory",
                    key=(),
                ),
            ),
        )
        preimage = canonical_digest_preimage(manifest_base)
        digest = compute_content_digest(manifest_base)
        nvk = derive_m04_natural_version_key(manifest_base)
        self.assertEqual(GOLDEN_MANIFEST_BYTES, len(preimage))
        self.assertEqual(GOLDEN_MANIFEST_SHA256, digest)
        self.assertEqual(GOLDEN_MANIFEST_NVK, nvk)

        # Equivalent UTC timezone & outer NOT_PUBLISHED overwrite keep identical digest & NVK
        manifest_utc = replace(manifest_base, cutoff_at=CUTOFF_SH.astimezone(timezone.utc))
        manifest_not_pub = replace(
            manifest_base,
            content_digest=digest,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        )
        self.assertEqual(GOLDEN_MANIFEST_SHA256, compute_content_digest(manifest_utc))
        self.assertEqual(GOLDEN_MANIFEST_NVK, derive_m04_natural_version_key(manifest_utc))
        self.assertEqual(GOLDEN_MANIFEST_SHA256, compute_content_digest(manifest_not_pub))
        self.assertEqual(GOLDEN_MANIFEST_NVK, derive_m04_natural_version_key(manifest_not_pub))

    # ------------------------------------------------------------------
    # U-M04-14: Exhaustive state-space proof traversal (Proofs A–E)
    # ------------------------------------------------------------------
    def test_u_m04_14_exhaustive_state_space_proofs(self) -> None:
        all_statuses = tuple(ArtifactStatus)

        # Proof A: 6 x 6 = 36 cells
        for e, a in itertools.product(all_statuses, all_statuses):
            res = aggregate_field_statuses(e, a)
            self.assertIsInstance(res, ArtifactStatus)
            if e is ArtifactStatus.FAILED or a is ArtifactStatus.FAILED:
                self.assertEqual(ArtifactStatus.FAILED, res)
            elif e is ArtifactStatus.BLOCKED or a is ArtifactStatus.BLOCKED:
                self.assertEqual(ArtifactStatus.BLOCKED, res)
            elif e in (ArtifactStatus.UNKNOWN, ArtifactStatus.NOT_EVALUABLE):
                self.assertEqual(e, res)
            elif e is ArtifactStatus.COMPLETE and a is ArtifactStatus.COMPLETE:
                self.assertEqual(ArtifactStatus.COMPLETE, res)
            else:
                self.assertEqual(ArtifactStatus.PARTIAL, res)

        # Proof C.1: 36 cells x boundary predicates
        for qd, qm in itertools.product(all_statuses, all_statuses):
            for req_c, ret_c, enum_st in (
                (0, 0, FieldStatus.UNKNOWN),
                (4, 0, FieldStatus.UNKNOWN),
                (4, 3, FieldStatus.UNKNOWN),
                (4, 4, FieldStatus.UNKNOWN),
                (4, 4, FieldStatus.VALID),
            ):
                res = evaluate_manifest_status(qd, qm, req_c, ret_c, enum_st)
                self.assertIsInstance(res, ArtifactStatus)

        # Proof C.2: 6 x 6 x 2 = 72 cells; n_root == 0 must never yield COMPLETE or PARTIAL
        for sc3, sman in itertools.product(all_statuses, all_statuses):
            for n_root in (0, 2):
                res = evaluate_funding_scope_status(sc3, sman, n_root)
                self.assertIsInstance(res, ArtifactStatus)
                if n_root == 0:
                    self.assertNotIn(res, (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL))

        # Proof D.1: 36 cells x H_ev 4-way
        for sj, sc3 in itertools.product(all_statuses, all_statuses):
            for n_ev, m_ok in ((0, 0), (2, 0), (2, 1), (2, 2)):
                res = evaluate_jyhf_event_status(sj, sc3, n_ev, m_ok)
                self.assertIsInstance(res, ArtifactStatus)
                if (
                    sj in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
                    and sc3 in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
                ):
                    if n_ev == 0:
                        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, res)
                    elif m_ok == 0:
                        self.assertEqual(ArtifactStatus.UNKNOWN, res)

        # Proof D.2: 36 cells x 2 orthogonal products
        for sprep, sleg in itertools.product(all_statuses, all_statuses):
            res = evaluate_jiuyan_product_status(sprep, sleg)
            self.assertIsInstance(res, ArtifactStatus)

        # Proof E(1): 6 states -> digest_publish_eligibility (never NOT_PUBLISHED)
        for st in all_statuses:
            dpe = derive_digest_publish_eligibility(st)
            self.assertNotEqual(PublishEligibility.NOT_PUBLISHED, dpe)

        # Proof B: all 10 mutually exclusive branches B1..B9
        b1 = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10",), "", CUTOFF_SH),
            None,
        )
        self.assertEqual((ArtifactStatus.BLOCKED, 0), (b1.status, len(b1.entries)))
        b2 = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10",), PURPOSE, CUTOFF_SH, strict_pit=True),
            None,
        )
        self.assertEqual((ArtifactStatus.UNKNOWN, "PIT_REJECTED", 1), (b2.status, b2.read_semantics, len(b2.entries)))
        b3 = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10",), PURPOSE, CUTOFF_SH),
            None,
            directory_exception="RuntimeError: boom",
        )
        self.assertEqual((ArtifactStatus.FAILED, ArtifactStatus.FAILED), (b3.status, b3.entries[0].status))
        b4 = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10",), PURPOSE, CUTOFF_SH),
            ReadResult((), "BLOCKED", "dir", Scope.all()),
        )
        self.assertEqual((ArtifactStatus.BLOCKED, ArtifactStatus.BLOCKED), (b4.status, b4.entries[0].status))
        b4_m05 = project_entries_for_m05(b4.entries)
        self.assertEqual(ArtifactStatus.UNKNOWN, b4_m05[0].status)
        b5 = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest((), PURPOSE, CUTOFF_SH),
            _make_l1_complete_directory(),
        )
        self.assertEqual((ArtifactStatus.NOT_EVALUABLE, 0), (b5.status, len(b5.entries)))
        b6a = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10",), PURPOSE, CUTOFF_SH),
            ReadResult((), "UNKNOWN", "dir", Scope.all()),
        )
        self.assertEqual((ArtifactStatus.UNKNOWN, ArtifactStatus.UNKNOWN), (b6a.status, b6a.entries[0].status))
        b6b = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10",), PURPOSE, CUTOFF_SH),
            ReadResult((), "NOT_EVALUABLE", "dir", Scope.all()),
        )
        self.assertEqual((ArtifactStatus.NOT_EVALUABLE, ArtifactStatus.NOT_EVALUABLE), (b6b.status, b6b.entries[0].status))
        b7 = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("99",), PURPOSE, CUTOFF_SH, directory_view=VIEW_SINGLE),
            _make_l1_complete_directory(),
        )
        self.assertEqual((ArtifactStatus.UNKNOWN, ArtifactStatus.UNKNOWN), (b7.status, b7.entries[0].status))
        b8 = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10", "99"), PURPOSE, CUTOFF_SH, directory_view=VIEW_SINGLE),
            _make_l1_complete_directory(),
        )
        self.assertEqual((ArtifactStatus.PARTIAL, ArtifactStatus.COMPLETE, ArtifactStatus.UNKNOWN), (b8.status, b8.entries[0].status, b8.entries[1].status))
        b9 = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10",), PURPOSE, CUTOFF_SH, directory_view=VIEW_SINGLE),
            _make_l1_complete_directory(),
        )
        self.assertEqual((ArtifactStatus.COMPLETE, ArtifactStatus.COMPLETE), (b9.status, b9.entries[0].status))

        # Proof E(2): 3 x 3 handover matrix on apply_handover_receipt
        base_manifest = SubjectMembershipCoverageManifest(
            artifact_kind="SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST",
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            directory_view=VIEW_SINGLE,
            read_semantics="CURRENT_READ",
            contract_version=CONTRACT_VERSION_DRAFT,
            artifact_status=ArtifactStatus.COMPLETE,
            digest_publish_eligibility=PublishEligibility.PUBLISHABLE,
            publish_eligibility=PublishEligibility.PUBLISHABLE,
            requested_subject_count=1,
            returned_subject_count=1,
            absent_within_requested_count=0,
            enumeration_completeness=FieldStatus.VALID,
            coverage_scope=CoverageScope.FULL_ENUMERATION_VERIFIED,
            directory_request_coverage_ratio="1",
            full_table_coverage_status=FieldStatus.VALID,
            memberships=(SubjectStockMembershipRecord("10", "S1", DAY),),
            content_digest="",
        )
        for dpe in (PublishEligibility.PUBLISHABLE, PublishEligibility.PUBLISHABLE_WITH_LIMITS, PublishEligibility.WITHHELD):
            art = replace(base_manifest, digest_publish_eligibility=dpe, publish_eligibility=dpe)
            art = replace(art, content_digest=compute_content_digest(art))
            saved_art, saved_hr = apply_handover_receipt(
                art, HandoverReceipt(SaveStatus.SAVED, "m12-pin-1", art.content_digest)
            )
            self.assertEqual(SaveStatus.SAVED, saved_hr.save_status)
            self.assertEqual(dpe, saved_art.publish_eligibility)
            fail_art, fail_hr = apply_handover_receipt(
                art, HandoverReceipt(SaveStatus.SAVE_FAILED, None, None)
            )
            self.assertEqual(SaveStatus.SAVE_FAILED, fail_hr.save_status)
            self.assertEqual(PublishEligibility.NOT_PUBLISHED, fail_art.publish_eligibility)
            self.assertEqual(art.content_digest, compute_content_digest(fail_art))

    # ------------------------------------------------------------------
    # U-M04-15: M04 -> M12 ArtifactSaveRequest mapping, controlled context & verifier routing
    # ------------------------------------------------------------------
    def test_u_m04_15_m12_mapping_controlled_context_and_verifier_routing(self) -> None:
        req1 = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="run-m12-a",
            purpose=PURPOSE,
            jiuyan_batch_id=BATCH_ID,
            directory_view=VIEW_SINGLE,
        )
        req2 = replace(req1, run_id="run-m12-b")
        bundle = M04PureInputBundle(
            directory_result=_make_l1_complete_directory(),
            members_result=ReadResult(
                rows=(ThemeMemberRow("10", "000001.SZ", DAY, "b1"),),
                quality="PARTIAL",
                source="subject_stock_daily_snapshot",
                scope=Scope.ids("10"),
            ),
            jyhf_events_result=_make_blocked_jyhf_result(),
            jiuyan_batch_result=_make_jiuyan_batch(),
        )
        out1 = evaluate_m04_evidence_from_inputs(req1, bundle)
        out2 = evaluate_m04_evidence_from_inputs(req2, bundle)
        ctx1 = _make_trusted_m12_context(req1, correlation_id="corr-1")
        ctx2 = _make_trusted_m12_context(req2, correlation_id="corr-2")

        assert out1.membership_manifest is not None and out1.jiuyan_prep is not None
        assert out2.membership_manifest is not None and out2.jiuyan_prep is not None

        arts1 = (
            out1.membership_manifest,
            out1.official_root_funding_scope,
            out1.jyhf_event_evidence,
            out1.jiuyan_event_evidence,
            out1.jiuyan_industry_logic_evidence,
        )
        arts2 = (
            out2.membership_manifest,
            out2.official_root_funding_scope,
            out2.jyhf_event_evidence,
            out2.jiuyan_event_evidence,
            out2.jiuyan_industry_logic_evidence,
        )

        # (a) Positive mapping across all 5 artifacts & rerun idempotency
        unfrozen_reg = M04DigestVerifierRegistry(register_frozen_m04=False)
        frozen_reg = M04DigestVerifierRegistry(register_frozen_m04=True)
        self.assertEqual(5, len(frozen_reg.registered_routes()))

        for a1, a2 in zip(arts1, arts2):
            assert a1 is not None and a2 is not None
            ev1 = build_m04_evidence_refs(
                artifact=a1,
                dir_quality="OK",
                mem_quality="PARTIAL",
                jyhf_quality="BLOCKED",
                jiuyan_quality="OK",
                manifest=out1.membership_manifest,
                jiuyan_prep=out1.jiuyan_prep,
            )
            ev2 = build_m04_evidence_refs(
                artifact=a2,
                dir_quality="OK",
                mem_quality="PARTIAL",
                jyhf_quality="BLOCKED",
                jiuyan_quality="OK",
                manifest=out2.membership_manifest,
                jiuyan_prep=out2.jiuyan_prep,
            )
            save_req1 = build_m12_artifact_save_request(
                artifact=a1, m12_context=ctx1, evidence_refs=ev1
            )
            save_req2 = build_m12_artifact_save_request(
                artifact=a2, m12_context=ctx2, evidence_refs=ev2
            )
            self.assertEqual(OperationChannel.RW_SAVE, save_req1.operation_channel)
            self.assertEqual(WritePortKind.RW, save_req1.target_write_port)
            self.assertEqual(AssetCategory.CORE_AUTHORITATIVE, save_req1.asset_category)
            self.assertEqual(AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, save_req1.authority_class)
            self.assertEqual(M04_PRODUCER_MODULE, save_req1.producer_module)
            self.assertEqual(M04_ARTIFACT_SUBJECT_REFS[a1.artifact_kind], save_req1.subject_ref)
            self.assertEqual(M04_RULE_VERSION, save_req1.rule_version)
            self.assertEqual(DIGEST_SCHEMA_VERSION, save_req1.digest_schema_version)
            self.assertIsNone(save_req1.plan_id)
            self.assertEqual((), save_req1.upstream_pinned_refs)
            self.assertEqual((), save_req1.handover_edges)
            self.assertFalse(save_req1.contains_formal_state_mutation_intent)
            self.assertGreaterEqual(len(save_req1.evidence_refs), 1)
            # Rerun with different run_id / correlation_id yields identical NVK & evidence_refs
            self.assertEqual(save_req1.natural_version_key, save_req2.natural_version_key)
            self.assertEqual(save_req1.evidence_refs, save_req2.evidence_refs)

            # (c) Verifier unfrozen gate & frozen positive verification
            chk_unfrozen = unfrozen_reg.verify(save_req1)
            self.assertFalse(chk_unfrozen.is_valid)
            self.assertEqual("M12_DIGEST_VERIFIER_UNFROZEN", chk_unfrozen.error_code)

            chk_ok = frozen_reg.verify(save_req1)
            self.assertTrue(chk_ok.is_valid)
            self.assertEqual(a1.content_digest, chk_ok.verified_digest)

        # Verify golden vector manifest natural_version_key via build_m12_artifact_save_request
        golden_manifest = SubjectMembershipCoverageManifest(
            artifact_kind="SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST",
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            directory_view=VIEW_SINGLE,
            read_semantics="CURRENT_READ",
            contract_version=CONTRACT_VERSION_DRAFT,
            artifact_status=ArtifactStatus.PARTIAL,
            digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            requested_subject_count=4,
            returned_subject_count=3,
            absent_within_requested_count=1,
            enumeration_completeness=FieldStatus.UNKNOWN,
            coverage_scope=CoverageScope.DIRECTORY_ENUMERABLE_ONLY,
            directory_request_coverage_ratio="0.75",
            full_table_coverage_status=FieldStatus.UNKNOWN,
            memberships=(
                SubjectStockMembershipRecord("10", "000001.SZ", DAY, "tushare_join_subject_stock_daily_20261203"),
                SubjectStockMembershipRecord("13", "600519.SH", DAY, "tushare_join_subject_stock_daily_20261203"),
                SubjectStockMembershipRecord("130", "601111.SH", DAY, "tushare_join_subject_stock_daily_20261203"),
            ),
            content_digest=GOLDEN_MANIFEST_SHA256,
            diagnostics=(
                Diagnostic(
                    code="UNKNOWN_L1_COMPLETENESS",
                    message="observed directory is not an evidenced complete official L1 hierarchy",
                    field="directory",
                    key=(),
                ),
            ),
        )
        golden_evs = build_m04_evidence_refs(
            artifact=golden_manifest,
            dir_quality="PARTIAL",
            mem_quality="PARTIAL",
            jyhf_quality="BLOCKED",
            jiuyan_quality="OK",
            manifest=golden_manifest,
            jiuyan_prep=out1.jiuyan_prep,
        )
        golden_save_req = build_m12_artifact_save_request(
            artifact=golden_manifest, m12_context=ctx1, evidence_refs=golden_evs
        )
        self.assertEqual(GOLDEN_MANIFEST_NVK, golden_save_req.natural_version_key)
        self.assertTrue(frozen_reg.verify(golden_save_req).is_valid)

        # (b) Controlled ExecutionContext invalid/spoofed counterexamples
        bad_contexts = (
            None,
            _make_trusted_m12_context(req1, omit_principal=True),
            _make_trusted_m12_context(req1, caller_id="M05"),
            _make_trusted_m12_context(
                req1,
                execution_mode=ExecutionMode.READONLY_REPLAY,
                principal=_make_trusted_m04_principal(
                    execution_mode=ExecutionMode.READONLY_REPLAY,
                    allowed_write_ports=frozenset(),
                ),
            ),
            _make_trusted_m12_context(req1, trade_date=date(2026, 12, 2)),
        )
        for bad_ctx in bad_contexts:
            ok, diags = validate_m12_context_for_m04(bad_ctx, req1)
            self.assertFalse(ok)
            self.assertIn("M04_M12_CONTEXT_INVALID", {d.code for d in diags})
            bad_out = evaluate_m04_evidence_from_inputs(
                req1, bundle, m12_context=bad_ctx, attempt_handover=True
            )
            self.assertEqual(ArtifactStatus.FAILED, bad_out.job_status)
            for hr in bad_out.handover_results:
                self.assertEqual(SaveStatus.SAVE_FAILED, hr.save_status)
                self.assertEqual(PublishEligibility.NOT_PUBLISHED, hr.publish_eligibility)

        # (c) Verifier negative tamper counterexamples
        ev_man = build_m04_evidence_refs(
            artifact=out1.membership_manifest,
            dir_quality="OK",
            mem_quality="PARTIAL",
            jyhf_quality="BLOCKED",
            jiuyan_quality="OK",
            manifest=out1.membership_manifest,
            jiuyan_prep=out1.jiuyan_prep,
        )
        valid_save_req = build_m12_artifact_save_request(
            artifact=out1.membership_manifest,
            m12_context=ctx1,
            evidence_refs=ev_man,
        )
        # Tampered payload keeping old digest -> M12_DIGEST_PAYLOAD_MISMATCH
        tampered_payload = replace(out1.membership_manifest, requested_subject_count=99, absent_within_requested_count=98)
        chk_tamper = frozen_reg.verify(replace(valid_save_req, payload_envelope=tampered_payload))
        self.assertFalse(chk_tamper.is_valid)
        self.assertEqual("M12_DIGEST_PAYLOAD_MISMATCH", chk_tamper.error_code)

        # Tampered external metadata / NOT_PUBLISHED / empty evidence_refs -> M12_METADATA_PAYLOAD_MISMATCH
        for mutated in (
            replace(valid_save_req, subject_ref="market:tampered"),
            replace(valid_save_req, rule_version="TAMPERED"),
            replace(valid_save_req, asset_category=AssetCategory.APPLICATION_WORKSHOP),
            replace(valid_save_req, digest_publish_eligibility=PublishEligibility.NOT_PUBLISHED),
            replace(valid_save_req, evidence_refs=()),
        ):
            chk_meta = frozen_reg.verify(mutated)
            self.assertFalse(chk_meta.is_valid)
            self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH", chk_meta.error_code)

    # ------------------------------------------------------------------
    # U-M04-16: RC-01(M) Branch B6b (q_dir == NOT_EVALUABLE) & Entry Invariant 3
    # ------------------------------------------------------------------
    def test_u_m04_16_rc01_branch_b6b_and_entry_invariant_3(self) -> None:
        # (a) B6b positive: q_dir == NOT_EVALUABLE with non-empty subject_keys
        ne_dir = ReadResult(
            rows=(),
            quality="NOT_EVALUABLE",
            source="jyhf_subject_node_staging",
            scope=Scope.all(),
        )
        resp_b6b = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10", "13"), PURPOSE, CUTOFF_SH),
            ne_dir,
        )
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, resp_b6b.status)
        self.assertEqual(2, len(resp_b6b.entries))
        self.assertEqual(("10", "13"), tuple(e.raw_subject_key for e in resp_b6b.entries))
        for e in resp_b6b.entries:
            self.assertEqual(ArtifactStatus.NOT_EVALUABLE, e.status)
            self.assertIsNone(e.verified_l1_root_id)
            self.assertEqual((), e.root_mapping_path)
            self.assertIn("M04_DIRECTORY_NOT_EVALUABLE", {d.code for d in e.diagnostics})

        # M05 compatible thin projection converges NOT_EVALUABLE -> UNKNOWN keeping diagnostic
        proj = project_entries_for_m05(resp_b6b.entries)
        self.assertEqual(2, len(proj))
        for e in proj:
            self.assertEqual(ArtifactStatus.UNKNOWN, e.status)
            self.assertIsNone(e.verified_l1_root_id)
            self.assertEqual((), e.root_mapping_path)
            self.assertIn("M04_DIRECTORY_NOT_EVALUABLE", {d.code for d in e.diagnostics})

        # (b) Control B5 (empty keys) vs B6a (q_dir == UNKNOWN)
        resp_b5 = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest((), PURPOSE, CUTOFF_SH),
            _make_l1_complete_directory(),
        )
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, resp_b5.status)
        self.assertEqual((), resp_b5.entries)
        self.assertIn("M04_EMPTY_SUBJECT_KEYS", {d.code for d in resp_b5.diagnostics})

        resp_b6a = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(("10", "13"), PURPOSE, CUTOFF_SH),
            ReadResult(rows=(), quality="UNKNOWN", source="jyhf_subject_node_staging", scope=Scope.all()),
        )
        self.assertEqual(ArtifactStatus.UNKNOWN, resp_b6a.status)
        self.assertEqual(2, len(resp_b6a.entries))
        self.assertTrue(all(e.status is ArtifactStatus.UNKNOWN for e in resp_b6a.entries))

        # (c) Invariant 3 counterexamples rejected by RootMapEntry.__post_init__
        with self.assertRaises(ValueError):
            RootMapEntry("10", ArtifactStatus.NOT_EVALUABLE, "1", ("1",))
        with self.assertRaises(ValueError):
            RootMapEntry("10", ArtifactStatus.PARTIAL, None, ())
        with self.assertRaises(ValueError):
            RootMapEntry("10", ArtifactStatus.COMPLETE, None, ())


class M04CodexPr3RegressionTests(unittest.TestCase):
    def _req(self):
        return M04EvidenceRunRequest(trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="r-codex", purpose=PURPOSE, jiuyan_batch_id=BATCH_ID, directory_view=VIEW_SINGLE)
    def _bundle(self, **kw):
        base=dict(directory_result=_make_l1_complete_directory(), members_result=ReadResult(rows=(ThemeMemberRow("20","000002.SZ",DAY,"b1"),),quality="PARTIAL",source="subject_stock_daily_snapshot",scope=Scope.ids("20")), jyhf_events_result=_make_blocked_jyhf_result(), jiuyan_batch_result=_make_jiuyan_batch())
        base.update(kw); return M04PureInputBundle(**base)
    def test_p1_claim_stock_must_match_raw_member(self):
        claim=SemanticClaimCandidate("CL-X",1,0,"000002.SZ","x",SpanReference("CL-X",4,13,"算力中心液冷服务器"),AttributionState.ATTRIBUTED,"R2")
        out=evaluate_m04_evidence_from_inputs(self._req(), self._bundle(industry_logic_leg_enabled=True, industry_logic_leg_output=SemanticLegOutput(ArtifactStatus.COMPLETE,ProducerAuthorityRef(ProducerAuthorityKind.DETERMINISTIC_RULE,"rule-v1","1.0"),(claim,))))
        art=out.jiuyan_industry_logic_evidence
        self.assertEqual(0,len(art.confirmed_dataset)); self.assertEqual(0,len(art.candidate_dataset))
        self.assertIn("M04_STOCK_ID_MEMBER_MISMATCH",{r.reason_code for r in art.rejected_diagnostics})
    def test_p2_duplicate_membership_digest_order_invariant(self):
        digests=[]
        for batches in (("b1","b2"),("b2","b1")):
            rows=tuple(ThemeMemberRow("20","000001.SZ",DAY,b) for b in batches)
            out=evaluate_m04_evidence_from_inputs(self._req(), self._bundle(members_result=ReadResult(rows=rows,quality="PARTIAL",source="subject_stock_daily_snapshot",scope=Scope.ids("20"))))
            digests.append(out.membership_manifest.content_digest)
            self.assertEqual("b1",out.membership_manifest.memberships[0].source_batch)
        self.assertEqual(digests[0],digests[1])
    def test_p2_jiuyan_batch_id_mismatch_rejected(self):
        batch=_make_jiuyan_batch(); bad=replace(batch, rows=(replace(batch.rows[0],batch_id="other-batch"),))
        out=evaluate_m04_evidence_from_inputs(self._req(), self._bundle(jiuyan_batch_result=bad))
        self.assertEqual(ArtifactStatus.UNKNOWN,out.jiuyan_prep.status)
        self.assertIn("M04_JIUYAN_BATCH_INCONSISTENT",{d.code for d in out.jiuyan_prep.diagnostics})


if __name__ == "__main__":
    unittest.main()
