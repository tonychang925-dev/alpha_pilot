"""Stage-2 A unit tests: pure functions and typed DTOs only, zero doubles.

Real-database save/readback belongs to the assembly acceptance (isolated
schema); this file never opens a connection -- the M01 port cases below
are all decided before any query.
"""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from core.contracts import m04 as shadow
from core.contracts.m01 import (
    RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
    Diagnostic,
    DirectorySnapshotView,
    OfficialL1CatalogRow,
    OfficialL1CatalogSnapshot,
    SnapshotContentIdentity,
)
from core.contracts.m02 import (
    CompositeStatus,
    E01IndexSubResult,
    E02BreadthSubResult,
    E05LossEffectSubResult,
    E08CapitalSubResult,
    FieldStatus as M02FieldStatus,
    InputQuality,
    InputSourceProvenance,
    MarketEnvironmentComposite,
    PHASE1A_STANDARD_DEFERRED_GAPS,
    ProvenanceRecord,
    PublishEligibility as M02Publish,
    ResultUsage,
    SubResultStatus,
)
from core.contracts.m04 import (
    ArtifactStatus,
    AttributionState,
    CoverageScope,
    FieldStatus,
    JiuyanPrepRecord,
    JyhfEventEvidenceArtifact,
    M04EvidenceRunRequest,
    ProducerAuthorityKind,
    ProducerAuthorityRef,
    PublishEligibility,
    SemanticClaimCandidate,
    SemanticLegOutput,
    SpanReference,
    SubjectMembershipCoverageManifest,
    TimeFieldValue,
    TripartiteTimestamps,
)
from engines.market_state_engine.m01_facts import (
    Board,
    LimitStatus,
    classify_board,
    df07_is_new_listing,
    df07_limit_ratio,
    df07_lu_status,
    df07_price_limits,
    df07_resolve_st,
)
from engines.support_engine.rs05_internal_anchor import ANCHOR_CUTOFF_AT
from engines.theme_engine.m04_root_evidence import (
    _evaluate_s_leg_and_sort,
    build_m12_artifact_save_request,
    compute_content_digest,
    derive_m04_limitations_and_disclosures,
    derive_scope_version,
)
from runtime.e2e_stage2_common import (
    PURPOSE,
    contexts_match,
    cross_boundary_diagnostic,
    real_save_request_from_shadow,
    root_names_from_catalog,
    shadow_context,
    stage2_context,
)
from runtime.e2e_stage2_m02m04 import (
    FixedResearchClaimsPort,
    build_m02_save_request,
    m02_payload_equal,
)
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter,
    psycopg2_connection_factory,
)

T = date(2026, 12, 3)
CUT = ANCHOR_CUTOFF_AT


def _view() -> DirectorySnapshotView:
    catalog = SnapshotContentIdentity(
        "official_root_catalog_v1", "phase_d_20261029", "official_root_catalog_v1",
        2, "a" * 64, "127.0.0.1:5432/stock_data_test")
    taxonomy = SnapshotContentIdentity(
        "taxonomy_v1", "taxonomy:run", "taxonomy_v1", 3, "b" * 64,
        "127.0.0.1:5432/stock_data_test",
        binding_annotation=RUN_BOUND_SNAPSHOT_NOT_PUBLICATION)
    return DirectorySnapshotView(catalog, taxonomy)


def _manifest() -> SubjectMembershipCoverageManifest:
    return SubjectMembershipCoverageManifest(
        "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST", T, CUT, _view(), "CURRENT_READ",
        "M04-v0.1", ArtifactStatus.PARTIAL,
        PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        PublishEligibility.PUBLISHABLE_WITH_LIMITS, 1, 1, 0,
        FieldStatus.UNKNOWN, CoverageScope.DIRECTORY_ENUMERABLE_ONLY, "1",
        FieldStatus.UNKNOWN, (), "c" * 64)


def _prep() -> JiuyanPrepRecord:
    unknown = TimeFieldValue(None, FieldStatus.UNKNOWN, "M04_TIME_SOURCE_UNAVAILABLE")
    return JiuyanPrepRecord(
        T, "batch-1", "d" * 64,
        TripartiteTimestamps(unknown, unknown,
                             TimeFieldValue(CUT, FieldStatus.VALID)),
        1, 1, CoverageScope.DIRECTORY_ENUMERABLE_ONLY, ArtifactStatus.PARTIAL)


class Df07PureTest(unittest.TestCase):
    def status(self, **kw):
        base = dict(trade_date=T, board=Board.CHINEXT, close=Decimal("12.00"),
                    pre_close=Decimal("10.00"), is_st=False, new_listing=False,
                    has_bar=True)
        return df07_lu_status(**{**base, **kw})

    def test_board_identity_never_else_main(self):
        self.assertIsNone(classify_board("600000.SH"))
        self.assertIs(classify_board("600000.SH", proven_main_ids={"600000.SH"}),
                      Board.MAIN)
        status, reasons = self.status(board=None, new_listing=True)
        self.assertIs(status, LimitStatus.UNKNOWN)
        self.assertIn("MAIN_BOARD_IDENTITY_UNPROVEN", reasons)

    def test_ratios_and_half_up(self):
        self.assertEqual(df07_limit_ratio(Board.STAR, None, T), Decimal("0.20"))
        self.assertEqual(df07_limit_ratio(Board.BSE, None, T), Decimal("0.30"))
        self.assertEqual(df07_limit_ratio(Board.MAIN, True, date(2026, 7, 5)),
                         Decimal("0.05"))
        self.assertEqual(df07_limit_ratio(Board.MAIN, True, date(2026, 7, 6)),
                         Decimal("0.10"))
        self.assertIsNone(df07_limit_ratio(Board.MAIN, None, date(2026, 7, 5)))
        # 10.025 * 1.2 = 12.030 -> 12.03; half-cent rounds up, not banker's.
        self.assertEqual(df07_price_limits(Decimal("10.05"), Decimal("0.10"))[0],
                         Decimal("11.06"))

    def test_status_order(self):
        self.assertIs(self.status()[0], LimitStatus.LIMIT_UP)
        self.assertIs(self.status(close=Decimal("8.00"))[0], LimitStatus.LIMIT_DOWN)
        self.assertIs(self.status(close=Decimal("10.01"))[0], LimitStatus.NORMAL)
        self.assertIs(self.status(new_listing=True)[0], LimitStatus.NOT_APPLICABLE)
        status, reasons = self.status(has_bar=False, close=None, pre_close=None)
        self.assertEqual((status, reasons), (LimitStatus.UNKNOWN, ("NO_BAR",)))
        self.assertIs(self.status(pre_close=Decimal("0"))[0], LimitStatus.UNKNOWN)
        status, reasons = self.status(new_listing=None,
                                      listing_problem="LIST_DATE_MISSING")
        self.assertEqual(reasons, ("LIST_DATE_MISSING",))
        # ST unknown does not block a code-pattern board, but rides along.
        status, reasons = self.status(is_st=None, st_problem="ST_NAME_MISSING")
        self.assertEqual((status, reasons),
                         (LimitStatus.LIMIT_UP, ("ST_NAME_MISSING",)))

    def test_new_listing(self):
        start = date(2025, 9, 1)
        self.assertEqual(df07_is_new_listing(
            board=Board.BSE, trade_date=T, list_date=T, listing_open_days=1,
            calendar_start=start), (True, None))
        self.assertEqual(df07_is_new_listing(
            board=Board.STAR, trade_date=T, list_date=date(2025, 8, 1),
            listing_open_days=3, calendar_start=start),
            (None, "LISTING_DAY_UNDECIDABLE"))
        self.assertEqual(df07_is_new_listing(
            board=Board.STAR, trade_date=T, list_date=None, listing_open_days=None,
            calendar_start=start), (None, "LIST_DATE_MISSING"))

    def test_resolve_st(self):
        cutoff = datetime.combine(date(2026, 12, 4), time(9, 0),
                                  tzinfo=ZoneInfo("Asia/Shanghai"))
        self.assertEqual(df07_resolve_st([("*ST甲", T)], {}, cutoff), (True, None))
        self.assertEqual(df07_resolve_st(
            [("ST甲", T), ("甲", T)], {}, cutoff), (None, "ST_CONFLICT_NAME_CHANGE"))
        late = {"ths": (["甲"], None, cutoff + timedelta(hours=1))}
        self.assertEqual(df07_resolve_st([], late, cutoff),
                         (None, "ST_NAME_INGESTED_AFTER_CUTOFF"))
        self.assertEqual(df07_resolve_st([], {}, cutoff), (None, "ST_NAME_MISSING"))


class M01PortGateTest(unittest.TestCase):
    def setUp(self):
        self.m01 = PostgresM01Adapter(
            psycopg2_connection_factory("dbname=stock_data_test host=127.0.0.1 port=5432"),
            allowed_all_purposes={PURPOSE})

    def test_purpose_gate_and_empty_ths(self):
        self.assertEqual(self.m01.discover_jiuyan_committed_batch(
            trade_date=T, purpose="OTHER").quality, "BLOCKED")
        empty = self.m01.read_ths_hot_reasons(trade_date=T, stock_codes=(),
                                              purpose=PURPOSE)
        self.assertEqual(empty.status, "COMPLETE")
        self.assertEqual(len(empty.content_hash), 64)
        bad = self.m01.read_ths_hot_reasons(trade_date=T, stock_codes=("000001.SZ",),
                                            purpose=PURPOSE)
        self.assertEqual(bad.status, "BLOCKED")
        self.assertEqual(self.m01.read_df07_limit_facts(
            trade_date=T, purpose="OTHER").status, "BLOCKED")


class CommonTest(unittest.TestCase):
    def test_dual_contexts_and_shadow_conversion(self):
        real = stage2_context("M04", run_id="r1", correlation_id="c1", trade_date=T)
        engine = shadow_context("M04", run_id="r1", correlation_id="c1", trade_date=T)
        self.assertTrue(contexts_match(engine, real))
        self.assertFalse(contexts_match(
            shadow_context("M04", run_id="r2", correlation_id="c1", trade_date=T), real))
        artifact = JyhfEventEvidenceArtifact(
            "JYHF_EVENT_EVIDENCE", T, CUT, _view(), "CURRENT_READ", "M04-v0.1",
            ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD,
            PublishEligibility.WITHHELD, (), "",
            (Diagnostic("M04_JYHF_EVENT_PORT_UNAVAILABLE", "no port"),))
        artifact = replace(artifact, content_digest=compute_content_digest(artifact))
        evidence = (shadow.EvidenceRef(
            "ev:1", "M01_JYHF_MATCHED_EVENTS", "jyhf_events:2026-12-03", CUT,
            "BLOCKED", "M01-v0.3/M04-RULES-v0.1", "UNAVAILABLE_SOURCE_AUDIT_NOTE",
            verification_limit_note="M04_JYHF_EVENT_PORT_UNAVAILABLE (OPEN-M04-01)"),)
        request = real_save_request_from_shadow(
            build_m12_artifact_save_request(artifact=artifact, m12_context=engine,
                                            evidence_refs=evidence),
            context=real, target_scope_key="MARKET_WIDE")
        self.assertEqual(request.target_scope_key, "MARKET_WIDE")
        self.assertEqual(request.artifact_status.value, "BLOCKED")
        self.assertEqual(request.scope_version, derive_scope_version(_view()))
        self.assertEqual(type(request.evidence_refs[0]).__module__, "core.contracts.m12")
        self.assertIn("OPEN-M04-01", derive_m04_limitations_and_disclosures(artifact))

    def test_root_names_and_unknown_code(self):
        view = _view()
        rows = tuple(OfficialL1CatalogRow(k, n, None, 1, "jyhf_full_theme_list",
                                          "phase_d_20261029")
                     for k, n in (("1", "甲"), ("2", "乙")))
        catalog = OfficialL1CatalogSnapshot("COMPLETE", rows, view.catalog, CUT)
        self.assertEqual(dict(root_names_from_catalog(catalog, view)),
                         {"1": "甲", "2": "乙"})
        with self.assertRaises(ValueError):
            root_names_from_catalog(replace(catalog, rows=rows[:1]), view)
        crossed = cross_boundary_diagnostic(Diagnostic("SOMETHING_NEW", "x"))
        self.assertEqual(crossed.code, "STAGE2_UNKNOWN_UPSTREAM_DIAGNOSTIC")
        self.assertIn("original_code=SOMETHING_NEW", crossed.message)


def _composite() -> MarketEnvironmentComposite:
    sources = tuple(InputSourceProvenance(
        cid, "src", "CURRENT_READ", InputQuality.PARTIAL, 7, (), None, None, None,
        "UPSTREAM_NO_STABLE_INPUT_SNAPSHOT_REF") for cid in (
            "M02.CALENDAR", "M02.E01.BASE", "M02.E02.BREADTH",
            "M02.E05.BIG_LOSS", "M02.E08.TUSHARE_FLOW"))
    return MarketEnvironmentComposite(
        T, CUT.astimezone(timezone.utc), "r1", "M02-v0.3", "e" * 64,
        CompositeStatus.PARTIAL, M02Publish.PUBLISHABLE_WITH_LIMITS,
        M02Publish.PUBLISHABLE_WITH_LIMITS, ResultUsage.VALID_RESEARCH,
        E01IndexSubResult(SubResultStatus.PARTIAL, InputQuality.PARTIAL, (),
                          M02FieldStatus.BLOCKED),
        E02BreadthSubResult(SubResultStatus.PARTIAL, InputQuality.PARTIAL, False,
                            3, 2, 1, 6, 0, 6, Decimal("0.5"), Decimal("1"),
                            "breadth:r1:2026-12-03"),
        E05LossEffectSubResult(SubResultStatus.PARTIAL, InputQuality.PARTIAL, False,
                               Decimal("-5"), 1, 6, 6, Decimal("1"),
                               "breadth:r1:2026-12-03"),
        E08CapitalSubResult(SubResultStatus.PARTIAL, InputQuality.PARTIAL, False,
                            Decimal("1"), 6, 0, 0, None, (), None, None, None),
        (), PHASE1A_STANDARD_DEFERRED_GAPS,
        ProvenanceRecord("M01-v0.3", None, False, False, False, None, None,
                         (), sources))


class M02RequestTest(unittest.TestCase):
    def test_literals_evidence_and_first_run_equality(self):
        payload = _composite()
        context = stage2_context("M02", run_id="r1", correlation_id="c1", trade_date=T)
        request = build_m02_save_request(payload, context=context)
        self.assertEqual(request.natural_version_key, f"m02-20261203-{'e' * 64}")
        self.assertEqual((request.subject_ref, request.target_scope_key,
                          request.contract_version, request.digest_schema_version),
                         ("market:m02_market_environment", "MARKET_WIDE",
                          "M02-v0.3", "M02-DIGEST-v2"))
        self.assertEqual(len(request.evidence_refs), 5)
        self.assertTrue(all(e.verification_limit_note for e in request.evidence_refs))
        self.assertEqual((request.upstream_pinned_refs, request.scope_version,
                          request.parameter_version), ((), None, None))
        rerun = replace(payload, run_id="r0",
                        e02=replace(payload.e02, shared_breadth_snapshot_id="b:r0"),
                        e05=replace(payload.e05, shared_breadth_snapshot_id="b:r0"))
        self.assertTrue(m02_payload_equal(rerun, payload))
        self.assertFalse(m02_payload_equal(
            replace(rerun, content_digest="f" * 64), payload))


class ResearchCapTest(unittest.TestCase):
    def _leg(self, output: SemanticLegOutput):
        request = M04EvidenceRunRequest(T, CUT, "r1", PURPOSE, "batch-1", _view(),
                                        False, "M04-v0.1")
        return _evaluate_s_leg_and_sort(
            request=request, prep=_prep(), batch=None, manifest=_manifest(),
            q_mem=ArtifactStatus.PARTIAL, catalog_snapshot=None,
            taxonomy_snapshot=None, snapshot_exception=None,
            effective_directory_view=_view(), leg_enabled=True,
            leg_output=output, leg_exception=None)

    def test_attributed_is_whole_leg_failed(self):
        claim = SemanticClaimCandidate(
            "k1", 0, 0, "000001.SZ", "甲", SpanReference("k1", 0, 1, "甲"),
            AttributionState.ATTRIBUTED, "1")
        authority = ProducerAuthorityRef(ProducerAuthorityKind.RESEARCH_AGENT,
                                         "julia", "ch4-v0.9-research")
        status, pa, confirmed, candidate, rejected, diags = self._leg(
            SemanticLegOutput(ArtifactStatus.PARTIAL, authority, (claim,)))
        self.assertIs(status, ArtifactStatus.FAILED)
        self.assertEqual((confirmed, candidate, rejected), ((), (), ()))
        self.assertTrue(any(d.code == "M04_S_LEG_CONTRACT_VIOLATION" for d in diags))

    def test_missing_asset_is_not_enabled(self):
        m01 = PostgresM01Adapter(
            psycopg2_connection_factory("dbname=stock_data_test host=127.0.0.1 port=5432"),
            allowed_all_purposes={PURPOSE})
        out = FixedResearchClaimsPort(m01=m01).extract_and_attribute_events(
            trade_date=T, prep=_prep(), directory_view=_view())
        self.assertIs(out.status, ArtifactStatus.NOT_EVALUABLE)
        self.assertIs(out.producer_authority.authority_kind,
                      ProducerAuthorityKind.NOT_ENABLED)
        self.assertEqual(out.claims, ())


if __name__ == "__main__":
    unittest.main()
