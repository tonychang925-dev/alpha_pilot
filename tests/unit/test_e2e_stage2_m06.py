"""阶段2 M06 单元测试：真实 DTO 构造行 + 真实函数 + 真哈希，零替身。

不含 patch/MagicMock/内存自报 SAVED/替身连接或服务。真 M12 pinned
读/保存/回读的正向证明属临时 schema 真 PG 与验收跑（本文件不冒充）；
此处只证纯判据、投影、校验、摘要、draft 文件四绑定与 fail-closed 面。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from core.contracts.m01 import Diagnostic
from core.contracts import m04 as m04c
from core.contracts.m05 import (
    AggregationEvidence, ArtifactStatus, CandidateCluster,
    DownstreamDispatchEligibility, FixedCandidateSet, IdentityClassification,
    PublishEligibility, RawHotspotRef, SaveStatus,
)
from core.contracts.m06 import (
    CONTRACT_VERSION_DRAFT, CONTRACT_VERSION_FROZEN, DailyM04PinnedRefs,
    EvaluationWindow, EvidencePolarity, EvidencePolarityAssessment,
    IndustryLogicEvalRequest, JiuyanSourceShaVerification, LineClassification,
    LogicLevel, LogicState, M04EvidenceTrack, SlegSemanticDraft,
    WorkshopL1ProofReadResult,
)
from engines.theme_engine import m04_root_evidence as m04_engine
from engines.theme_engine import m05_hotspot_discovery as m05_engine
from engines.theme_engine.m06_industry_logic import evaluate_industry_logic
from engines.theme_engine.m06_research import (
    assemble_research_evaluation, compute_evidence_ref_set_digest,
    compute_research_content_digest, derive_research_natural_version_key,
    project_research_catalogs, validate_research_draft,
)
from runtime.e2e_stage2_m06 import (
    M06CandidateRunRecord, M12M06SaveAdapter, M12M06UpstreamAdapter,
    ResearchPack, Stage2M06Blocked, build_m05_scope_ref,
    derive_l1_verification_refs, load_research_draft, make_m06_contexts,
    prepare_research_pack, research_pack_json, run_research_for_candidate,
    split_candidates, verify_context_pair, window_from_calendar_rows,
)
from runtime.e2e_stage2 import Stage2Blocked, load_draft_registration
from source_adapters.market.m01_postgres import CalendarRow
from tests.unit.snapshot_fixtures import snapshot_view

T = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 23, 59, 59, tzinfo=timezone(timedelta(hours=8)))
DAYS = tuple(date(2026, 11, 20) + timedelta(days=i) for i in (0, 3, 4, 5, 6, 7, 10, 11, 12, 13))
WINDOW = EvaluationWindow(DAYS[0], T, DAYS)
M05_REF = "m12:CORE_AUTHORITATIVE:M05:FIXED_CANDIDATE_SET:m05-20261203-v1-test"
VIEW = snapshot_view()


def _cluster(root="1001", identity=IdentityClassification.FIRST_TIME,
             mainline=None, verified="1001"):
    refs = (RawHotspotRef(
        raw_subject_key="raw-1", source="jyhf", batch_id="batch-1",
        verified_l1_root_id=verified,
        root_mapping_path=(verified, "raw-1") if verified else (),
        mapping_paths=((verified, "raw-1"),) if verified else ()),)
    eligibility = {
        IdentityClassification.FIRST_TIME: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        IdentityClassification.HISTORICAL_RESTART: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        IdentityClassification.LIVE_EXISTING: DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
    }[identity]
    return CandidateCluster(
        representative_root_id=root, member_root_ids=(root,),
        aggregation_evidence=AggregationEvidence(raw_hotspot_refs=refs),
        identity_classification=identity, resolved_mainline_id=mainline,
        downstream_dispatch_eligibility=eligibility)


def _candidate_set(clusters=None):
    cs = FixedCandidateSet(
        trade_date=T, cutoff_at=CUTOFF, run_id="run-test", rule_version="M05-v0.1",
        candidate_set_version="m05-20261203-v1-test", parent_candidate_set_version=None,
        hotspot_batch_id="batch-1", directory_view=VIEW, read_semantics="CURRENT_READ",
        artifact_status=ArtifactStatus.PARTIAL,
        digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        candidates=tuple(clusters or (_cluster(),)), unmapped_hotspots=(),
        content_digest="")
    return replace(cs, content_digest=m05_engine.compute_content_digest(cs))


def _timestamps():
    unknown = m04c.TimeFieldValue(None, m04c.FieldStatus.UNKNOWN, "not evidenced")
    return m04c.TripartiteTimestamps(unknown, unknown, unknown)


def _claim(claim_id="c1", root="1001", day=T, queue=m04c.EvidenceQueueType.CANDIDATE):
    state = (m04c.AttributionState.UNIQUE_CANDIDATE
             if queue is m04c.EvidenceQueueType.CANDIDATE
             else m04c.AttributionState.ATTRIBUTED)
    return m04c.JiuyanClaimEvidenceRecord(
        claim_id=claim_id, batch_id="jy-batch", trade_date=day, group_index=0,
        member_index=0, stock_id="000001.SZ", verified_l1_root_id=root,
        official_member_subject_keys=(root,), attribution_state=state,
        queue_type=queue, claim_text="产业催化原文片段",
        span_validation=m04c.SpanValidationResult(
            claim_id, m04c.ArtifactStatus.COMPLETE, 0, 4, "产业催化"),
        timestamps=_timestamps(),
        producer_authority=m04c.ProducerAuthorityRef(
            m04c.ProducerAuthorityKind.DETERMINISTIC_RULE, "agent", "v1"))


def _jiuyan(day=T, candidates=(), confirmed=(), rejected=(),
            status=m04c.ArtifactStatus.PARTIAL):
    art = m04c.JiuyanEventEvidenceArtifact(
        artifact_kind="JIUYAN_EVENT_EVIDENCE", trade_date=day, cutoff_at=CUTOFF,
        batch_id="jy-batch", directory_view=VIEW, read_semantics="CURRENT_READ",
        contract_version="M04-v0.1",
        producer_authority=m04c.ProducerAuthorityRef(
            m04c.ProducerAuthorityKind.DETERMINISTIC_RULE, "agent", "v1"),
        artifact_status=status,
        digest_publish_eligibility=(m04c.PublishEligibility.PUBLISHABLE_WITH_LIMITS
                                    if status is m04c.ArtifactStatus.PARTIAL
                                    else m04c.PublishEligibility.WITHHELD),
        publish_eligibility=(m04c.PublishEligibility.PUBLISHABLE_WITH_LIMITS
                             if status is m04c.ArtifactStatus.PARTIAL
                             else m04c.PublishEligibility.WITHHELD),
        confirmed_queue=tuple(confirmed), candidate_queue=tuple(candidates),
        rejected_diagnostics=tuple(rejected), content_digest="")
    return replace(art, content_digest=m04_engine.compute_content_digest(art))


def _scope():
    return build_m05_scope_ref(candidate_set=_candidate_set(), cluster=_cluster(),
                               m05_pinned_version_ref=M05_REF)


def _tracks(artifact=None):
    return ((M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, T, "m12:m04:jiuyan-ev-t",
             artifact or _jiuyan(candidates=(_claim(),))),)


def _draft(citable, **over):
    base = dict(
        status=ArtifactStatus.COMPLETE, logic_state=LogicState.TRUE,
        logic_level=LogicLevel.MODERATE, line_classification=LineClassification.UNKNOWN,
        logic_type="UNKNOWN",
        evidence_polarity_assessments=tuple(
            EvidencePolarityAssessment(r.evidence_ref_id, EvidencePolarity.SUPPORTING)
            for r in citable),
        supporting_evidence_refs=tuple(r.evidence_ref_id for r in citable),
        reasoning_summary="研究证据支持产业逻辑")
    base.update(over)
    return SlegSemanticDraft(**base)


class WindowAndScopeTests(unittest.TestCase):
    def test_window_10_days_and_fail_closed(self):
        rows = tuple(CalendarRow("SSE", d, True, None, None, None) for d in DAYS)
        window, diags = window_from_calendar_rows(rows, (), trade_date=T)
        self.assertEqual(window.trading_dates, DAYS)
        self.assertEqual(diags, ())
        with self.assertRaises(Stage2M06Blocked):  # 9 日不缩窗
            window_from_calendar_rows(rows[1:], (), trade_date=T)
        with self.assertRaises(Stage2M06Blocked):  # T 非开市
            window_from_calendar_rows(rows[:-1], (), trade_date=T)
        bad = (Diagnostic("CONFLICT_PREVIOUS_OPEN", "x", key=("SSE", DAYS[5])),)
        with self.assertRaises(Stage2M06Blocked):  # 窗口内诊断
            window_from_calendar_rows(rows, bad, trade_date=T)

    def test_split_and_l1_refs(self):
        cs = _candidate_set((
            _cluster(), _cluster("1002", IdentityClassification.LIVE_EXISTING,
                                 mainline="m1", verified="1002")))
        eligible, live, other = split_candidates(cs)
        self.assertEqual([c.representative_root_id for c in eligible], ["1001"])
        self.assertEqual([c.representative_root_id for c in live], ["1002"])
        self.assertEqual(other, ())
        refs = derive_l1_verification_refs(
            candidate_set=cs, cluster=eligible[0], m05_pinned_version_ref=M05_REF)
        self.assertEqual(len(refs), 1)
        self.assertIn(VIEW.catalog.content_hash, refs[0])
        with self.assertRaises(Stage2M06Blocked):
            derive_l1_verification_refs(
                candidate_set=cs, cluster=_cluster(verified=None),
                m05_pinned_version_ref=M05_REF)

    def test_context_pair_and_old_triple_gone(self):
        shadow_ctx, real_ctx = make_m06_contexts(
            run_id="r", correlation_id="c", trade_date=T, cutoff_at=CUTOFF, purpose="P")
        self.assertEqual(verify_context_pair(shadow_ctx, real_ctx), ())
        kinds = real_ctx.verified_caller_principal.allowed_artifact_kinds_by_module["M06"]
        self.assertEqual(kinds, frozenset(
            {"INDUSTRY_LOGIC_EVALUATION", "INDUSTRY_LOGIC_RESEARCH_EVALUATION"}))
        self.assertIn("DirectorySnapshotView",
                      WorkshopL1ProofReadResult.__annotations__["directory_view"])
        root = Path(__file__).resolve().parents[2]
        for rel in ("core/contracts/m06.py",
                    "engines/theme_engine/m06_industry_logic.py",
                    "source_adapters/jyhf/m06_upstream_bridge.py",
                    "runtime/e2e_stage2_m06.py"):
            text = (root / rel).read_text()
            self.assertNotIn("len(dv) == 3", text, rel)
            self.assertNotIn("directory_view: tuple[str, str, str]", text, rel)
            self.assertNotIn("rc01_directory_view: tuple[str, str, str]", text, rel)
        self.assertNotIn("m06_upstream_bridge import",
                         (root / "runtime/e2e_stage2_m06.py").read_text())


class FormalFailClosedTests(unittest.TestCase):
    def _request(self, contract=CONTRACT_VERSION_FROZEN):
        return IndustryLogicEvalRequest(
            trade_date=T, cutoff_at=CUTOFF, evaluation_window=WINDOW,
            scope_ref=_scope(),
            m04_pinned_refs_by_date=tuple(
                DailyM04PinnedRefs(d, f"m12:jyhf:{d}", f"m12:ev:{d}", f"m12:logic:{d}")
                for d in DAYS),
            run_id="r", purpose="P", contract_version=contract,
            evaluation_version=None, persist_to_m12=False)

    def _adapter(self):
        _s, real_ctx = make_m06_contexts(
            run_id="r", correlation_id="c", trade_date=T, cutoff_at=CUTOFF, purpose="P")
        return M12M06UpstreamAdapter(None, real_context=real_ctx, purpose="P",
                                     cutoff_at=CUTOFF)

    def test_unpreloaded_and_live_workshop_blocked(self):
        adapter = self._adapter()
        read = adapter.read_pinned_m05_candidate_set(
            pinned_version_ref=M05_REF, purpose="P")
        self.assertEqual(read.read_status.value, "BLOCKED")
        self.assertIsNone(read.candidate_set)
        self.assertEqual(adapter.read_live_mainline_scope(
            mainline_id="m", snapshot_version="v", trade_date=T, purpose="P"
        ).read_status, ArtifactStatus.BLOCKED)
        self.assertEqual(adapter.verify_workshop_l1_roots(
            member_root_ids=("1001",), l1_verification_refs=("x",),
            cutoff_at=CUTOFF, purpose="P").read_status, ArtifactStatus.BLOCKED)
        out = evaluate_industry_logic(self._request(), upstream_port=adapter)
        self.assertEqual(out.result.artifact_status, ArtifactStatus.BLOCKED)
        self.assertEqual(out.save_status, SaveStatus.NOT_ATTEMPTED)
        self.assertEqual(out.result.contract_version, "M06-v0.1")

    def test_draft_contract_rejected_at_save(self):
        adapter = self._adapter()
        out = evaluate_industry_logic(
            self._request(CONTRACT_VERSION_DRAFT), upstream_port=adapter)
        shadow_ctx, real_ctx = make_m06_contexts(
            run_id="r", correlation_id="c", trade_date=T, cutoff_at=CUTOFF, purpose="P")
        saver = M12M06SaveAdapter(None, real_context=real_ctx, shadow_context=shadow_ctx)
        receipt = saver.save_industry_logic_result(
            out.result, m12_context=shadow_ctx, evidence_refs=(),
            upstream_pinned_refs=())
        self.assertEqual(receipt.save_status, SaveStatus.SAVE_FAILED)
        self.assertEqual(receipt.error_code, "M06_CONTRACT_VERSION_DRAFT_REJECTED_STAGE2")


class ResearchTests(unittest.TestCase):
    def setUp(self):
        rejected = m04c.JiuyanRejectedAttributionRecord(
            claim_id="r1", batch_id="jy-batch", group_index=0, member_index=1,
            stock_id="000002.SZ", attribution_state=m04c.AttributionState.AMBIGUOUS_ROOT,
            queue_type=m04c.EvidenceQueueType.REJECTED_DIAGNOSTIC,
            reason_code="AMBIGUOUS",
            span_validation=m04c.SpanValidationResult(
                "r1", m04c.ArtifactStatus.COMPLETE, 0, 2, "产业"),
            timestamps=_timestamps(),
            producer_authority=m04c.ProducerAuthorityRef(
                m04c.ProducerAuthorityKind.DETERMINISTIC_RULE, "agent", "v1"),
            candidate_l1_root_id="1001")
        self.artifact = _jiuyan(candidates=(_claim(), _claim("c2", root="9999")),
                                rejected=(rejected,))
        self.citable, self.audit = project_research_catalogs(
            scope_ref=_scope(), verified_tracks=_tracks(self.artifact))

    def test_projection_namespaces(self):
        self.assertEqual(len(self.citable), 1)  # 9999 不命中
        self.assertTrue(self.citable[0].evidence_ref_id.startswith("research:"))
        self.assertEqual(self.citable[0].claim_text_sha256,
                         hashlib.sha256("产业催化原文片段".encode()).hexdigest())
        self.assertEqual(len(self.audit), 1)
        self.assertTrue(self.audit[0].audit_ref_id.startswith("research-audit:"))
        blocked = _jiuyan(candidates=(_claim(),), status=m04c.ArtifactStatus.BLOCKED)
        self.assertEqual(project_research_catalogs(
            scope_ref=_scope(), verified_tracks=_tracks(blocked)), ((), ()))
        confirmed = _jiuyan(confirmed=(_claim(queue=m04c.EvidenceQueueType.CONFIRMED),))
        with self.assertRaises(ValueError):  # 正式确认池不混入研究
            project_research_catalogs(scope_ref=_scope(),
                                      verified_tracks=_tracks(confirmed))

    def test_draft_validation(self):
        ok, codes, _ = validate_research_draft(
            draft=_draft(self.citable), research_evidence_catalog=self.citable,
            research_audit_catalog=self.audit)
        self.assertTrue(ok, codes)
        cases = [
            _draft(self.citable, supporting_evidence_refs=(self.audit[0].audit_ref_id,)),
            _draft(self.citable, evidence_polarity_assessments=()),
            _draft(self.citable, logic_type="CATALYST"),
            _draft(self.citable, logic_level=LogicLevel.WEAK),  # 非法格
            _draft(self.citable, reasoning_summary="pct_chg 大涨"),
            _draft(self.citable, supporting_evidence_refs=()),
        ]
        for draft in cases:
            ok, codes, _ = validate_research_draft(
                draft=draft, research_evidence_catalog=self.citable,
                research_audit_catalog=self.audit)
            self.assertFalse(ok, codes)

    def _pack(self):
        request = FormalFailClosedTests()._request()
        digest = compute_evidence_ref_set_digest(
            evaluation_window=WINDOW, scope_ref=request.scope_ref,
            m04_pinned_refs=("m12:m04:jiuyan-ev-t",),
            research_evidence_catalog=self.citable,
            research_audit_catalog=self.audit)
        return ResearchPack(
            request=request, formal_evaluation_version="m06-test",
            formal_artifact_status=ArtifactStatus.NOT_EVALUABLE,
            formal_pinned_version_ref="m12:m06:formal",
            m04_pinned_refs=("m12:m04:jiuyan-ev-t",),
            research_evidence_catalog=self.citable,
            research_audit_catalog=self.audit, evidence_ref_set_digest=digest,
            claim_texts={self.citable[0].evidence_ref_id: "产业催化原文片段"})

    def _envelope(self, pack):
        draft = _draft(self.citable)
        return {
            "schema": "M06-RESEARCH-DRAFT-ENVELOPE-v1", "judge_id": "julia",
            "judge_rule_version": "D08-research-v1",
            "evidence_ref_set_digest": pack.evidence_ref_set_digest,
            "evaluation_window": {"start_date": DAYS[0].isoformat(),
                                  "end_date": T.isoformat(),
                                  "trading_dates": [d.isoformat() for d in DAYS]},
            "scope": {"representative_root_id": "1001", "member_root_ids": ["1001"],
                      "scope_version": pack.request.scope_ref.scope_version,
                      "m05_pinned_version_ref": M05_REF},
            "source_sha_verifications": [{
                "trade_date": T.isoformat(), "batch_id": "jy-batch",
                "prep_source_sha256": "a" * 64, "reread_batch_source_sha256": "a" * 64,
                "declared_group_count": 1, "actual_group_count": 1,
                "declared_member_count": 2, "actual_member_count": 2,
                "committed": True}],
            "draft": {
                "status": "COMPLETE", "logic_state": "TRUE", "logic_level": "MODERATE",
                "line_classification": "UNKNOWN", "logic_type": "UNKNOWN",
                "evidence_polarity_assessments": [
                    {"evidence_ref_id": r.evidence_ref_id, "polarity": "SUPPORTING"}
                    for r in self.citable],
                "supporting_evidence_refs": list(draft.supporting_evidence_refs),
                "counter_evidence_refs": [], "counter_evidence_sufficiency": None,
                "counter_evidence_sufficiency_rationale": None,
                "has_pro_con_conflict": False, "conflict_summary": None,
                "drivers_and_cohesion": None, "causality_summary": None,
                "reasoning_summary": "研究证据支持", "line_classification_rationale": None,
                "calls_consumed": 0, "diagnostics": []},
        }

    def test_draft_file_four_bindings_and_absent(self):
        pack = self._pack()
        self.assertEqual(research_pack_json(pack)["research_evidence_catalog"][0]
                         ["claim_text"], "产业催化原文片段")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m06-research-draft-1001.json"
            absent = run_research_for_candidate(pack=pack, draft_path=path, saver=None)
            self.assertEqual(absent.state, "DRAFT_ABSENT")
            self.assertIsNone(absent.product)  # 不造 UNKNOWN
            path.write_text(json.dumps(self._envelope(pack), ensure_ascii=False))
            loaded = load_research_draft(path, pack=pack)
            self.assertEqual(loaded.draft_file_sha256,
                             hashlib.sha256(path.read_bytes()).hexdigest())
            with self.assertRaises(Stage2M06Blocked):  # 文件 SHA 绑定
                load_research_draft(path, pack=pack, expected_file_sha256="0" * 64)
            bad = self._envelope(pack); bad["evidence_ref_set_digest"] = "0" * 64
            path.write_text(json.dumps(bad, ensure_ascii=False))
            with self.assertRaises(Stage2M06Blocked):
                load_research_draft(path, pack=pack)
            bad = self._envelope(pack); bad["extra"] = 1
            path.write_text(json.dumps(bad, ensure_ascii=False))
            with self.assertRaises(Stage2M06Blocked):  # 未知字段
                load_research_draft(path, pack=pack)
            bad = self._envelope(pack); bad["source_sha_verifications"] = []
            path.write_text(json.dumps(bad, ensure_ascii=False))
            with self.assertRaises(Stage2M06Blocked):  # 原文 SHA 缺批
                load_research_draft(path, pack=pack)

    def test_assemble_digest_natural_key(self):
        pack = self._pack()
        verification = JiuyanSourceShaVerification(
            T, "jy-batch", "a" * 64, "a" * 64, 1, 1, 2, 2, True)
        product = assemble_research_evaluation(
            trade_date=T, cutoff_at=CUTOFF, evaluation_window=WINDOW,
            scope_ref=pack.request.scope_ref, m04_pinned_refs=pack.m04_pinned_refs,
            formal_evaluation_version="m06-test",
            formal_artifact_status=ArtifactStatus.NOT_EVALUABLE,
            formal_pinned_version_ref=None,  # F5 形：不造正式 ref
            research_evidence_catalog=self.citable,
            research_audit_catalog=self.audit,
            evidence_ref_set_digest=pack.evidence_ref_set_digest,
            draft=_draft(self.citable), draft_file_sha256="b" * 64,
            judge_id="julia", judge_rule_version="D08-research-v1",
            source_sha_verifications=(verification,))
        self.assertEqual(product.artifact_status, ArtifactStatus.PARTIAL)
        self.assertEqual(product.publish_eligibility, PublishEligibility.WITHHELD)
        self.assertEqual(compute_research_content_digest(product), product.content_digest)
        natural = derive_research_natural_version_key(
            product, verified_digest=product.content_digest)
        self.assertEqual(natural, f"m06-research-20261203-1001-{product.content_digest}")
        self.assertEqual(len(product.content_digest), 64)
        with self.assertRaises(ValueError):  # 原文 SHA 不等
            JiuyanSourceShaVerification(T, "b", "a" * 64, "c" * 64, 1, 1, 1, 1, True)

    def test_draft_registration_expected_sha_closure(self):
        self.assertEqual(load_draft_registration(None)[0], {})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(Stage2Blocked):  # 显式目录无登记件
                load_draft_registration(root)
            draft = root / "m06-research-draft-1001.json"
            draft.write_text("{}", encoding="utf-8")
            sha = hashlib.sha256(draft.read_bytes()).hexdigest()
            (root / "binding-registration.json").write_text(json.dumps({
                "schema": "M06-RESEARCH-DRAFT-BINDING-REGISTRATION-v1",
                "drafts": [{"representative_root_id": "1001",
                            "draft_file": draft.name,
                            "draft_file_sha256": sha}]}), encoding="utf-8")
            expected, state = load_draft_registration(root)
            self.assertEqual(expected, {"1001": sha})
            self.assertEqual(state["state"], "REGISTRATION_LOADED")
            (root / "m06-research-draft-9999.json").write_text("{}", encoding="utf-8")
            with self.assertRaises(Stage2Blocked):  # 未登记 draft 不得进装配
                load_draft_registration(root)


if __name__ == "__main__":
    unittest.main()
