"""阶段3独立临时 schema 真 PostgreSQL 探针（派单 7672618508、批复 7673494118）。

分层如实，不互相冒充：

* C4 正向与队列正向沿原件测试形态，用真实 DTO 纯函数构造行进真实
  M08 引擎，再经真实 ``M12Service`` + 真 verifier 落 5434 自有临时
  schema 并 pinned 回读。构造行不是 2026-12-03 真实正向，正式 S 腿
  仍 NOT_ENABLED；构造证据哈希沿 verifier 原件测试形态取
  ``sha256(pinned_ref)``，明文登记、不用作真实上游资产摘要。
* 适配层链在同一临时 schema 内真保存 M05 候选集与真实 M07 引擎产物
  （M06 显式未供应，不伪造正式逻辑结论），经真实
  ``M12M08ReadAdapter`` / M08 引擎 / ``M12M08SaveAdapter`` 证明
  BLOCKED/WITHHELD 原状态落库、幂等、版本冲突、重评与负向拒识。

零 mock/替身/stub/fake/fallback，连接层亦真实。5434 只写自有唯一
临时 schema，绝不碰正式隔离 schema 与 public；跑完保留不删，名字
打印留档。凭据只经既有 PGPASSFILE 引用，永不打印。显式
``adjudication_version`` 只许本临时冲突探针。
"""

from __future__ import annotations

from dataclasses import asdict, replace
from datetime import date
import hashlib
import json
import os
import time
import unittest

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m06 import JiuyanSourceShaVerification
from core.contracts.m08 import (
    CONTRACT_VERSION_M08, DIGEST_SCHEMA_VERSION as M08_DIGEST_SCHEMA,
    M08_ARTIFACT_KIND, M08_PRODUCER_MODULE, M08_STAGE3_REQUIRED_LIMITATIONS,
    M08_SUBJECT_REF, READ_SEMANTICS_PHASE1A, RULE_VERSION_DEFAULT,
    CandidateEvalBinding, EffectiveMarketState, LineClassification, LogicLevel,
    LogicState, M08PureInputBundle, MainlineAdjudicationRequest,
    MainlineDecision, MatrixRowId, OneDayTourDecision, PinnedM06ReadResult,
    PinnedM07ReadResult, ScopeCoverageState,
)
from core.contracts.m12 import (
    ArtifactSaveRequest, AssetCategory, AuthorityClass, EvidenceRef,
    OperationChannel, PinnedAssetReadRequest, WritePortKind,
)
from engines.decision_engine.m08_mainline_adjudication import (
    evaluate_mainline_adjudication_from_inputs, run_m08_mainline_adjudication,
)
from engines.support_engine.m12_collaboration import M12Service
from engines.theme_engine import m05_hotspot_discovery as m05_engine
from engines.theme_engine.m06_research import assemble_research_evaluation
from engines.theme_engine.m07_market_recognition import (
    build_m12_artifact_save_request, evaluate_market_recognition_from_inputs,
)
from runtime.e2e_stage2_m06 import M12M06SaveAdapter, make_m06_contexts
from runtime.e2e_stage2_m07 import make_m07_context
from runtime.e2e_stage3_m08 import (
    CUTOFF_AT, TRADE_DATE, BoundPinnedAsset, CandidateInputBinding,
    M12M08ReadAdapter, M12M08SaveAdapter, Stage3InputBindings,
    make_m08_context,
)
from source_adapters.market.m12_postgres import (
    DEFAULT_PGPASSFILE, PostgresM12Repository, STAGE1_SHAPE,
)
from tests.unit import test_e2e_stage2_m06 as m06_fixtures
from tests.unit import test_e2e_stage2_m07 as m07_fixtures
from tests.unit.test_m08_contract import (
    _make_cluster, _make_m05_read, _make_m05_set, _make_m06_view,
    _make_m07_view, _make_req,
)
from tests.unit.test_m12_contract import context as m05_context
from tests.unit.test_m12_contract import golden_m05, save_request as m05_save_request

RUN = os.environ.get("STAGE3_TEMP_DB") == "1"
PURPOSE = "E2E_STAGE3_TEMP_PROBE"
PARAMS = {"host": "127.0.0.1", "port": 5434, "dbname": "alphapilot_m12",
          "user": "alphapilot"}


def _connect():
    import psycopg2
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(**PARAMS)


def _v(value):
    return getattr(value, "value", value)


def _codes(diagnostics):
    return sorted({d.code for d in diagnostics or ()})


def _decision(batch, rep):
    rows = [d for d in batch.decisions
            if d.scope_snapshot is not None
            and d.scope_snapshot.representative_root_id == rep]
    assert len(rows) == 1, (rep, batch.decisions)
    return rows[0]


def _decision_state(decision):
    return {
        "row": _v(decision.matched_matrix_row),
        "disposition": _v(decision.adjudication_disposition),
        "mainline": _v(decision.mainline_decision),
        "one_day": _v(decision.one_day_tour_decision),
        "candidate_status": _v(decision.candidate_status),
        "reason_codes": list(decision.decision_reason_codes),
        "diagnostic_codes": _codes(decision.diagnostics),
        "m06_ref": decision.m06_pinned_version_ref,
        "m07_ref": decision.m07_pinned_version_ref,
    }


def _batch_state(batch, ref):
    return {
        "pinned_ref": ref,
        "adjudication_version": batch.adjudication_version,
        "content_digest": batch.content_digest,
        "artifact_status": _v(batch.artifact_status),
        "digest_publish": _v(batch.digest_publish_eligibility),
        "publish": _v(batch.publish_eligibility),
        "queue_count": len(batch.review_queue_proposals),
        "daily_rows": len(batch.daily_row_projections),
        "decisions": {
            d.scope_snapshot.representative_root_id: _decision_state(d)
            for d in batch.decisions if d.scope_snapshot is not None},
    }


@unittest.skipUnless(RUN, "set STAGE3_TEMP_DB=1 for own-temp-schema 5434 probes")
class Stage3TempDbProbes(unittest.TestCase):
    def setUp(self):
        self.schema = f"e2e_stage3_test_{os.getpid()}_{int(time.time())}"
        self.repo = PostgresM12Repository(schema=self.schema, shape=STAGE1_SHAPE)
        self.repo.ensure_schema()
        self.service = M12Service(self.repo)

    # -- 自有 schema 查账 / 保存口不可能产生的损坏行 --------------------
    def _query(self, sql, params=(), *, readonly=False):
        conn = _connect()
        try:
            with conn.cursor() as cur:
                if readonly:
                    cur.execute("SET TRANSACTION READ ONLY")
                cur.execute(sql, params)
                rows = cur.fetchall() if cur.description else []
            conn.commit()
            return rows
        finally:
            conn.close()

    def _counts(self):
        return {table: int(self._query(
            f'SELECT count(*) FROM "{self.schema}"."{table}"',
            readonly=True)[0][0])
            for table in ("m12_assets", "m12_audit_records",
                          "m12_formal_history_snapshots")}

    def _asset_count(self):
        return self._counts()["m12_assets"]

    def _clone_m07_conflict(self, source_ref, ref, key, mode):
        """自有临时 schema 克隆已合法保存的 M07 行，只改冲突字段形状。

        沿 M12 真库 T07 原件形态：保存口不可能产生缺失/None 持久化行，
        故以真库测试行核读口；不改状态冒充生产者产物，不更新/删除原行。
        """
        cols = [r[0] for r in self._query(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema=%s AND table_name='m12_assets' "
            "ORDER BY ordinal_position", (self.schema,), readonly=True)]
        row = dict(zip(cols, self._query(
            f'SELECT {", ".join(cols)} FROM "{self.schema}"."m12_assets" '
            "WHERE pinned_version_ref=%s", (source_ref,), readonly=True)[0]))
        payload = json.loads(json.dumps(row["payload_json"], ensure_ascii=False))
        fields = payload["fields"]
        self.assertIn("has_internal_scope_conflict", fields)
        if mode == "none":
            fields["has_internal_scope_conflict"] = None
        elif mode == "nonbool":
            fields["has_internal_scope_conflict"] = 0  # int 非 exact bool
        elif mode == "ri3":
            # 行能解码的 Stage A 形：冲突 None 由 M12 RI3 截下
            fields["has_internal_scope_conflict"] = None
            fields["scope_coverage_state"] = None
            fields["resolved_scope"] = None
        elif mode == "other":
            del fields["scope_version"]  # 其他字段损坏反例
        else:
            del fields["has_internal_scope_conflict"]
        row.update(pinned_version_ref=ref, natural_version_key=key,
                   payload_json=payload)
        self._query(
            f'INSERT INTO "{self.schema}"."m12_assets" ({", ".join(cols)}) '
            f'VALUES ({", ".join(["%s"] * len(cols))})',
            [json.dumps(row[c], ensure_ascii=False)
             if isinstance(row[c], (dict, list)) else row[c] for c in cols])

    # -- 纯函数构造批次：真引擎 + 真 M12 保存/回读 -----------------------
    def _pure_batch(self, tag, specs, run_id):
        m05_ref = f"m12:stage3-temp:{tag}:m05"
        clusters, bindings, m06_reads, m07_reads, inputs = [], [], [], [], [
            ("m05", m05_ref, ArtifactStatus.COMPLETE.value)]
        for rep, m06, m07 in specs:
            clusters.append(_make_cluster(rep))
            bindings.append(CandidateEvalBinding(
                rep, m06.pinned_version_ref, m07.pinned_version_ref))
            m06_reads.append((m06.pinned_version_ref,
                              PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06)))
            m07_reads.append((m07.pinned_version_ref,
                              PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07)))
            inputs.append(("m06", m06.pinned_version_ref,
                           m06.artifact_status.value))
            inputs.append(("m07", m07.pinned_version_ref,
                           m07.artifact_status.value))
        out = evaluate_mainline_adjudication_from_inputs(
            _make_req(bindings=tuple(bindings), run_id=run_id, purpose=PURPOSE,
                      m05_ref=m05_ref, adjudication_version=None,
                      persist_to_m12=False),
            M08PureInputBundle(
                m05_read_result=_make_m05_read(
                    _make_m05_set(tuple(clusters)), pinned_version_ref=m05_ref),
                m06_reads_by_ref=tuple(m06_reads),
                m07_reads_by_ref=tuple(m07_reads)))
        self.assertIsNotNone(out.batch_result, out.handover_diagnostics)
        batch = replace(out.batch_result,
                        publish_eligibility=out.batch_result.digest_publish_eligibility)
        return batch, tuple(inputs)

    def _save_pure(self, batch, inputs):
        context = make_m08_context(
            run_id=batch.run_id, trade_date=batch.trade_date,
            cutoff_at=batch.cutoff_at, purpose=PURPOSE)
        evidence = tuple(sorted((EvidenceRef(
            evidence_id=f"m08-ev:{module}:{ref}",
            source_system=f"M12_PINNED_{module.upper()}",
            source_original_id=ref, cutoff_at=batch.cutoff_at,
            source_quality=status, adapter_or_rule_version=RULE_VERSION_DEFAULT,
            license_and_retention_class="INTERNAL_CORE_RESEARCH",
            snapshot_or_stable_ref=ref,
            content_hash=hashlib.sha256(ref.encode("utf-8")).hexdigest())
            for module, ref, status in inputs), key=lambda e: e.evidence_id))
        request = ArtifactSaveRequest(
            context=context, operation_channel=OperationChannel.RW_SAVE,
            target_write_port=WritePortKind.RW,
            asset_category=AssetCategory.CORE_AUTHORITATIVE,
            authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            producer_module=M08_PRODUCER_MODULE, artifact_kind=M08_ARTIFACT_KIND,
            natural_version_key=batch.adjudication_version,
            subject_ref=M08_SUBJECT_REF, target_scope_key="MARKET_WIDE",
            trade_date=batch.trade_date, cutoff_at=batch.cutoff_at,
            read_semantics=READ_SEMANTICS_PHASE1A,
            contract_version=CONTRACT_VERSION_M08,
            rule_version=RULE_VERSION_DEFAULT,
            digest_schema_version=M08_DIGEST_SCHEMA,
            content_digest=batch.content_digest,
            artifact_status=batch.artifact_status,
            digest_publish_eligibility=batch.digest_publish_eligibility,
            payload_envelope=batch, evidence_refs=evidence,
            upstream_pinned_refs=tuple(sorted({ref for _, ref, _ in inputs})),
            handover_edges=(), scope_version=batch.m05_candidate_set_version,
            parent_version_ref=None, parameter_version=None,
            limitations_and_open_disclosures=M08_STAGE3_REQUIRED_LIMITATIONS,
            contains_formal_state_mutation_intent=False)
        receipt = self.service.save_artifact(request)
        self.assertEqual(SaveStatus.SAVED, receipt.save_status, receipt.diagnostics)
        readback = self._read_m08(receipt.pinned_version_ref, context=context)
        self.assertEqual(ArtifactStatus.COMPLETE, readback.read_status,
                         readback.diagnostics)
        self.assertEqual(batch, readback.payload_view)  # 整 DTO 逐字段
        self.assertEqual(receipt.persisted_at, readback.descriptor.persisted_at)
        return receipt, readback

    def _read_m08(self, ref, *, context=None):
        context = context or make_m08_context(
            run_id="stage3-temp-readback", purpose=PURPOSE)
        return self.service.read_pinned_asset(PinnedAssetReadRequest(
            context=context, operation_channel=OperationChannel.READ_PINNED,
            pinned_version_ref=ref,
            expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
            expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            expected_producer_module=M08_PRODUCER_MODULE,
            expected_artifact_kind=M08_ARTIFACT_KIND))

    # -- 适配层链上游：真保存 M05 / 真实 M07 引擎产物 --------------------
    def _save_m05(self, *, with_rep3):
        golden = golden_m05()
        candidates = golden.candidates + ((_make_cluster("3"),) if with_rep3 else ())
        candidate_set = replace(
            golden, cutoff_at=CUTOFF_AT, candidates=candidates,
            candidate_set_version="m05-temp-placeholder", content_digest="0" * 64)
        candidate_set = replace(
            candidate_set,
            candidate_set_version=m05_engine.derive_content_candidate_set_version(
                candidate_set))
        candidate_set = replace(
            candidate_set,
            content_digest=m05_engine.compute_content_digest(candidate_set))
        base = m05_save_request(candidate_set)
        request = m05_save_request(
            candidate_set, ctx=m05_context(cutoff_at=CUTOFF_AT),
            natural_version_key=candidate_set.candidate_set_version,
            cutoff_at=CUTOFF_AT,
            evidence_refs=tuple(replace(e, cutoff_at=CUTOFF_AT)
                                for e in base.evidence_refs))
        receipt = self.service.save_artifact(request)
        self.assertEqual(SaveStatus.SAVED, receipt.save_status, receipt.diagnostics)
        return candidate_set, BoundPinnedAsset(
            receipt.pinned_version_ref, candidate_set.content_digest)

    def _save_m07(self, candidate_set, m05_bound, *, df07_hash=None):
        req, bundle = m07_fixtures._engine_case(("1", "2"))
        req = replace(req, target_scope_ref=replace(
            req.target_scope_ref,
            scope_version=candidate_set.candidate_set_version,
            m05_pinned_version_ref=m05_bound.pinned_version_ref))
        bundle = replace(bundle, m05_candidate_set_view=replace(
            bundle.m05_candidate_set_view,
            pinned_version_ref=m05_bound.pinned_version_ref,
            candidate_set=candidate_set))
        if df07_hash is not None:
            bundle = replace(bundle, df07_snapshot=replace(
                bundle.df07_snapshot, content_hash=df07_hash))
        result = evaluate_market_recognition_from_inputs(req, bundle).result
        context = make_m07_context(
            run_id=req.run_id, correlation_id="stage3-temp-m07",
            trade_date=TRADE_DATE, purpose=PURPOSE)
        receipt = self.service.save_artifact(build_m12_artifact_save_request(
            result=result, m12_context=context, request=req))
        self.assertEqual(SaveStatus.SAVED, receipt.save_status, receipt.diagnostics)
        return result, BoundPinnedAsset(receipt.pinned_version_ref,
                                        result.content_digest)

    def _save_m07_rep3(self, candidate_set, m05_bound):
        """真实 M07 引擎产物（rep 3），作冲突三形的绑定健康候选。"""
        req, bundle = m07_fixtures._engine_case(("1",))
        req = replace(req, run_id="run-3", target_scope_ref=replace(
            req.target_scope_ref, scope_id="m05-candidate:3:3",
            representative_root_id="3", member_root_ids=("3",),
            scope_version=candidate_set.candidate_set_version,
            m05_pinned_version_ref=m05_bound.pinned_version_ref))
        m04 = bundle.m04_official_scope_view
        bundle = replace(
            bundle,
            m05_candidate_set_view=replace(
                bundle.m05_candidate_set_view,
                pinned_version_ref=m05_bound.pinned_version_ref,
                candidate_set=candidate_set),
            m04_official_scope_view=replace(
                m04,
                verified_root_stock_map=m04.verified_root_stock_map
                + (("3", ("300004.SZ",)),),
                root_name_map=m04.root_name_map + (("3", "根3"),)))
        result = evaluate_market_recognition_from_inputs(req, bundle).result
        context = make_m07_context(
            run_id=req.run_id, correlation_id="stage3-temp-m07-3",
            trade_date=TRADE_DATE, purpose=PURPOSE)
        receipt = self.service.save_artifact(build_m12_artifact_save_request(
            result=result, m12_context=context, request=req))
        self.assertEqual(SaveStatus.SAVED, receipt.save_status, receipt.diagnostics)
        return result, BoundPinnedAsset(receipt.pinned_version_ref,
                                        result.content_digest)

    def _save_research(self):
        case = m06_fixtures.ResearchTests()
        case.setUp()
        pack = case._pack()
        product = assemble_research_evaluation(
            trade_date=m06_fixtures.T, cutoff_at=m06_fixtures.CUTOFF,
            evaluation_window=m06_fixtures.WINDOW, scope_ref=pack.request.scope_ref,
            m04_pinned_refs=pack.m04_pinned_refs,
            formal_evaluation_version="m06-test",
            formal_artifact_status=ArtifactStatus.NOT_EVALUABLE,
            formal_pinned_version_ref=None,
            research_evidence_catalog=case.citable,
            research_audit_catalog=case.audit,
            evidence_ref_set_digest=pack.evidence_ref_set_digest,
            draft=m06_fixtures._draft(case.citable),
            draft_file_sha256="b" * 64, judge_id="julia",
            judge_rule_version="D08-research-v1",
            source_sha_verifications=(JiuyanSourceShaVerification(
                m06_fixtures.T, "jy-batch", "a" * 64, "a" * 64,
                1, 1, 2, 2, True),))
        shadow, real = make_m06_contexts(
            run_id="stage3-temp-research", correlation_id="stage3-temp-research",
            trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT, purpose=PURPOSE)
        receipt, diagnostics = M12M06SaveAdapter(
            self.service, real_context=real, shadow_context=shadow
        ).save_research_evaluation(product)
        self.assertIsNotNone(receipt, diagnostics)
        self.assertEqual(SaveStatus.SAVED, receipt.save_status, diagnostics)
        return product, BoundPinnedAsset(receipt.pinned_version_ref,
                                         product.content_digest)

    def _adapter(self, run_id, bindings, *, trade_date=TRADE_DATE):
        context = make_m08_context(run_id=run_id, trade_date=trade_date,
                                   purpose=PURPOSE)
        reader = M12M08ReadAdapter(self.service, context=context,
                                   bindings=bindings)
        saver = M12M08SaveAdapter(self.service, context=context,
                                  bindings=bindings, read_adapter=reader)
        return context, reader, saver

    def _adapter_run(self, run_id, bindings, *, targets=None, version=None):
        _, reader, saver = self._adapter(run_id, bindings)
        output = run_m08_mainline_adjudication(
            MainlineAdjudicationRequest(
                trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT, run_id=run_id,
                purpose=PURPOSE,
                m05_pinned_version_ref=bindings.m05.pinned_version_ref,
                candidate_eval_bindings=bindings.candidate_eval_bindings(),
                target_representative_root_ids=targets,
                adjudication_version=version, persist_to_m12=True),
            m12_read_port=reader, m12_handover_port=saver)
        return output, reader, saver

    def test_stage3_temp_schema_probes(self):
        probe = {
            "schema": self.schema, "schema_dropped": False,
            "分层": ("C4/队列=纯函数构造行+真引擎+真M12临时库；"
                     "适配链=真保存M05/M07+M06显式未供应；"
                     "构造正向不是2026-12-03真实正向"),
            "formal_s_leg": "NOT_ENABLED",
            "构造证据哈希": "sha256(pinned_ref)（verifier原件形态，非真实上游摘要）",
        }

        # 1. C4：可信 WITHHELD UNKNOWN(S3) 真落库 ROW_10；
        #    S4 与内部冲突同批 ROW_12。
        def withheld(rep, coverage, *, conflict=False):
            return _make_m07_view(
                rep, pinned_ref=f"m12:stage3-temp:c4:m07:{rep}",
                effective_market_state=EffectiveMarketState.UNKNOWN,
                scope_coverage_state=coverage,
                has_internal_scope_conflict=conflict,
                artifact_status=ArtifactStatus.UNKNOWN,
                publish_eligibility=PublishEligibility.WITHHELD,
                diagnostics=(Diagnostic(
                    code="M07_COVERAGE_UNKNOWN", field="scope_coverage_state",
                    key=(rep,), message="upstream credible unknown"),))

        c4_specs = [
            ("1", _make_m06_view("1", pinned_ref="m12:stage3-temp:c4:m06:1"),
             withheld("1", ScopeCoverageState.INSUFFICIENT_COVERAGE)),
            ("2", _make_m06_view("2", pinned_ref="m12:stage3-temp:c4:m06:2"),
             withheld("2", ScopeCoverageState.UNRESOLVED_OR_CONFLICT)),
            ("3", _make_m06_view("3", pinned_ref="m12:stage3-temp:c4:m06:3"),
             withheld("3", ScopeCoverageState.LOCAL_REP_ONLY, conflict=True)),
        ]
        c4, c4_inputs = self._pure_batch("c4", c4_specs, "stage3-temp-c4")
        self.assertEqual(MatrixRowId.ROW_10, _decision(c4, "1").matched_matrix_row)
        self.assertNotIn("M08_M07_PUBLISH_DISALLOWED",
                         _decision(c4, "1").decision_reason_codes)
        self.assertIn("M07_COVERAGE_UNKNOWN", _codes(_decision(c4, "1").diagnostics))
        for rep in ("2", "3"):
            self.assertEqual(MatrixRowId.ROW_12,
                             _decision(c4, rep).matched_matrix_row, rep)
            self.assertIn("M08_M07_SCOPE_CONFLICT",
                          _decision(c4, rep).decision_reason_codes, rep)
        c4_receipt, c4_back = self._save_pure(c4, c4_inputs)
        probe["1_C4"] = {"state": "PASS", "S形": "S3 INSUFFICIENT_COVERAGE",
                         **_batch_state(c4_back.payload_view,
                                        c4_receipt.pinned_version_ref)}

        # 2. 队列：ESTABLISHED 入队，PENDING 与一日游同批不入队；
        #    pinned 回读整 DTO 逐字段一致（_save_pure 已断言）。
        queue_specs = [
            ("1", _make_m06_view("1", pinned_ref="m12:stage3-temp:queue:m06:1"),
             _make_m07_view("1", pinned_ref="m12:stage3-temp:queue:m07:1")),
            ("2", _make_m06_view(
                "2", pinned_ref="m12:stage3-temp:queue:m06:2",
                logic_level=LogicLevel.STRONG,
                line_classification=LineClassification.UNKNOWN),
             _make_m07_view("2", pinned_ref="m12:stage3-temp:queue:m07:2")),
            ("3", _make_m06_view(
                "3", pinned_ref="m12:stage3-temp:queue:m06:3",
                logic_state=LogicState.FALSE, logic_level=LogicLevel.UNKNOWN,
                line_classification=LineClassification.UNKNOWN),
             _make_m07_view("3", pinned_ref="m12:stage3-temp:queue:m07:3")),
        ]
        queue, queue_inputs = self._pure_batch("queue", queue_specs,
                                               "stage3-temp-queue")
        self.assertEqual(MainlineDecision.ESTABLISHED,
                         _decision(queue, "1").mainline_decision)
        self.assertEqual(MainlineDecision.PENDING,
                         _decision(queue, "2").mainline_decision)
        self.assertEqual(OneDayTourDecision.YES,
                         _decision(queue, "3").one_day_tour_decision)
        self.assertEqual(["1"], [p.representative_root_id
                                 for p in queue.review_queue_proposals])
        proposal = queue.review_queue_proposals[0]
        self.assertIs(proposal.requires_human_confirmation, True)
        self.assertIs(proposal.formal_effect_applied, False)
        self.assertIs(proposal.one_day_tour_decision, OneDayTourDecision.NO)
        queue_receipt, queue_back = self._save_pure(queue, queue_inputs)
        self.assertEqual(queue.review_queue_proposals,
                         queue_back.payload_view.review_queue_proposals)
        probe["2_队列"] = {
            "state": "PASS",
            **_batch_state(queue_back.payload_view, queue_receipt.pinned_version_ref),
            "proposals": [{k: _v(v) for k, v in asdict(p).items()}
                          for p in queue_back.payload_view.review_queue_proposals],
        }

        # 适配层链上游真保存。
        candidate_set, m05 = self._save_m05(with_rep3=True)
        m07_result, m07_v1 = self._save_m07(candidate_set, m05)
        _, m07_v2 = self._save_m07(candidate_set, m05, df07_hash="d" * 64)
        self.assertNotEqual(m07_v1.pinned_version_ref, m07_v2.pinned_version_ref)
        full_v1 = Stage3InputBindings(m05, (
            CandidateInputBinding("1", m07=m07_v1), CandidateInputBinding("3")))
        full_v2 = Stage3InputBindings(m05, (
            CandidateInputBinding("1", m07=m07_v2), CandidateInputBinding("3")))
        probe["适配上游"] = {
            "m05_ref": m05.pinned_version_ref, "m05_digest": m05.expected_content_digest,
            "m05_version": candidate_set.candidate_set_version,
            "m06": "显式未供应（None），不伪造正式逻辑",
            "m07_v1": m07_v1.pinned_version_ref, "m07_v2": m07_v2.pinned_version_ref,
            "m07_state": [_v(m07_result.artifact_status),
                          _v(m07_result.publish_eligibility),
                          _v(m07_result.effective_market_state),
                          _v(m07_result.scope_coverage_state),
                          m07_result.has_internal_scope_conflict],
        }

        # 7+3. BLOCKED/WITHHELD 空队列原状态落库；异 run_id 双跑幂等。
        out_a, _, saver_a = self._adapter_run("stage3-temp-adapter-a", full_v1)
        self.assertEqual(SaveStatus.SAVED, out_a.save_status,
                         out_a.handover_diagnostics)
        batch_a = out_a.batch_result
        self.assertEqual(ArtifactStatus.BLOCKED, batch_a.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD,
                         batch_a.digest_publish_eligibility)
        self.assertEqual((), batch_a.review_queue_proposals)
        self.assertEqual(batch_a, saver_a.last_readback.payload_view)
        count_before = self._asset_count()
        out_b, _, saver_b = self._adapter_run("stage3-temp-adapter-b", full_v1)
        self.assertEqual(SaveStatus.SAVED, out_b.save_status,
                         out_b.handover_diagnostics)
        batch_b = out_b.batch_result
        self.assertEqual(batch_a.adjudication_version, batch_b.adjudication_version)
        self.assertEqual(batch_a.content_digest, batch_b.content_digest)
        self.assertTrue(saver_b.last_receipt.idempotent_reused)
        self.assertTrue(saver_b.last_m08_receipt.idempotent_reused)
        self.assertEqual(count_before, self._asset_count())  # 零新增资产
        payload_b = saver_b.last_readback.payload_view
        self.assertEqual("stage3-temp-adapter-a", payload_b.run_id)
        self.assertEqual(batch_b, replace(payload_b, run_id=batch_b.run_id))
        probe["7_BLOCKED_WITHHELD空队列"] = {
            "state": "PASS",
            **_batch_state(saver_a.last_readback.payload_view,
                           saver_a.last_receipt.pinned_version_ref)}
        probe["3_幂等"] = {
            "state": "PASS", "run_ids": [batch_a.run_id, batch_b.run_id],
            "adjudication_version": batch_b.adjudication_version,
            "content_digest": batch_b.content_digest,
            "pinned_ref": saver_b.last_receipt.pinned_version_ref,
            "idempotent_reused": saver_b.last_receipt.idempotent_reused,
            "assets_before_after": [count_before, self._asset_count()],
            "payload只许run_id不同": True,
            "persisted_at": saver_b.last_receipt.persisted_at.isoformat(),
        }

        # 4. 版本冲突：显式版本只许本临时探针；同键异摘要拒识不覆盖。
        explicit = "m08-stage3-temp-conflict-probe-v1"
        out_c, _, saver_c = self._adapter_run(
            "stage3-temp-conflict-a", full_v1, version=explicit)
        self.assertEqual(SaveStatus.SAVED, out_c.save_status,
                         out_c.handover_diagnostics)
        conflict_ref = saver_c.last_receipt.pinned_version_ref
        count_before = self._asset_count()
        out_d, _, saver_d = self._adapter_run(
            "stage3-temp-conflict-b", full_v2, version=explicit)
        self.assertNotEqual(out_c.batch_result.content_digest,
                            out_d.batch_result.content_digest)
        self.assertEqual(SaveStatus.SAVE_FAILED, out_d.save_status)
        self.assertEqual("M08_ADJUDICATION_VERSION_CONFLICT",
                         saver_d.last_m08_receipt.error_code)
        self.assertIn("M12_VERSION_CONFLICT",
                      _codes(saver_d.last_m08_receipt.diagnostics))
        self.assertEqual(count_before, self._asset_count())
        old_back = self._read_m08(conflict_ref)
        self.assertEqual(out_c.batch_result.content_digest,
                         old_back.payload_view.content_digest)
        self.assertEqual(out_c.batch_result, old_back.payload_view)
        probe["4_版本冲突"] = {
            "state": "PASS", "explicit_version_仅临时探针": explicit,
            "old_digest": out_c.batch_result.content_digest,
            "rejected_digest": out_d.batch_result.content_digest,
            "error_code": saver_d.last_m08_receipt.error_code,
            "m12原诊断码": _codes(saver_d.last_m08_receipt.diagnostics),
            "old_ref": conflict_ref, "旧资产不覆盖": True,
            "assets_before_after": [count_before, self._asset_count()],
        }

        # 6. 重评最小版：新 refs 与子集各产新版本，旧版保留；
        #    跨 M05 版本混绑旧 M07 fail-closed。
        out_new, _, saver_new = self._adapter_run("stage3-temp-reeval-new", full_v2)
        self.assertEqual(SaveStatus.SAVED, out_new.save_status,
                         out_new.handover_diagnostics)
        subset = Stage3InputBindings(m05, (CandidateInputBinding("1", m07=m07_v2),))
        out_sub, _, saver_sub = self._adapter_run(
            "stage3-temp-reeval-subset", subset, targets=("1",))
        self.assertEqual(SaveStatus.SAVED, out_sub.save_status,
                         out_sub.handover_diagnostics)
        versions = {batch_a.adjudication_version,
                    out_new.batch_result.adjudication_version,
                    out_sub.batch_result.adjudication_version}
        self.assertEqual(3, len(versions))
        self.assertEqual(batch_a, self._read_m08(
            saver_a.last_receipt.pinned_version_ref).payload_view)
        _, m05_v2 = self._save_m05(with_rep3=False)
        mixed = Stage3InputBindings(m05_v2, (CandidateInputBinding("1", m07=m07_v1),))
        out_mixed, _, saver_mixed = self._adapter_run(
            "stage3-temp-cross-version", mixed, targets=("1",))
        self.assertEqual(SaveStatus.SAVED, out_mixed.save_status,
                         out_mixed.handover_diagnostics)
        mixed_decision = _decision(out_mixed.batch_result, "1")
        self.assertEqual(MatrixRowId.ROW_12, mixed_decision.matched_matrix_row)
        self.assertIn("M08_SCOPE_BINDING_MISMATCH",
                      mixed_decision.decision_reason_codes)
        self.assertEqual((), out_mixed.batch_result.review_queue_proposals)
        probe["6_重评"] = {
            "state": "PASS",
            "old_version": batch_a.adjudication_version,
            "new_refs_version": out_new.batch_result.adjudication_version,
            "new_refs_pinned": saver_new.last_receipt.pinned_version_ref,
            "subset_version": out_sub.batch_result.adjudication_version,
            "subset_pinned": saver_sub.last_receipt.pinned_version_ref,
            "subset_decisions": list(_batch_state(
                out_sub.batch_result, None)["decisions"]),
            "旧版保留回读不变": True,
            "跨版本混绑": _decision_state(mixed_decision),
            "跨版本批次": _batch_state(out_mixed.batch_result,
                                       saver_mixed.last_receipt.pinned_version_ref),
        }

        # 5. 负向探针：逐项真读/真保存拒识。
        negatives = {}

        def read_m07(bindings, ref, run_id):
            _, reader, _ = self._adapter(run_id, bindings)
            return reader.read_pinned_m07_market_result(
                pinned_version_ref=ref, purpose=PURPOSE)

        def record(name, result):
            self.assertIsNot(result.read_status, ArtifactStatus.COMPLETE, name)
            self.assertIsNone(result.result if hasattr(result, "result")
                              else result.candidate_set, name)
            negatives[name] = {
                "state": "PASS", "read_status": _v(result.read_status),
                "diagnostic_codes": _codes(result.diagnostics),
                "diagnostics": [d.message for d in result.diagnostics],
            }

        tampered_ref = BoundPinnedAsset(
            m07_v1.pinned_version_ref + "-tampered", m07_v1.expected_content_digest)
        record("篡改ref", read_m07(
            Stage3InputBindings(m05, (CandidateInputBinding("1", m07=tampered_ref),)),
            tampered_ref.pinned_version_ref, "stage3-temp-neg-ref"))
        tampered_digest = BoundPinnedAsset(m07_v1.pinned_version_ref, "0" * 64)
        record("篡改digest", read_m07(
            Stage3InputBindings(m05, (CandidateInputBinding("1", m07=tampered_digest),)),
            m07_v1.pinned_version_ref, "stage3-temp-neg-digest"))

        _, mixed_day_reader, _ = self._adapter(
            "stage3-temp-neg-day", full_v1, trade_date=date(2026, 12, 2))
        record("混合日", mixed_day_reader.read_pinned_m05_candidate_set(
            pinned_version_ref=m05.pinned_version_ref, purpose=PURPOSE))

        research, research_bound = self._save_research()
        _, research_reader, _ = self._adapter(
            "stage3-temp-neg-research",
            Stage3InputBindings(m05, (CandidateInputBinding(
                "1001", m06=research_bound),)))
        record("研究kind冒充正式", research_reader.read_pinned_m06_logic_result(
            pinned_version_ref=research_bound.pinned_version_ref, purpose=PURPOSE))
        negatives["研究kind冒充正式"]["research_kind"] = research.artifact_kind
        negatives["研究kind冒充正式"]["research_ref"] = (
            research_bound.pinned_version_ref)

        record("旧版绑定集外ref", read_m07(
            full_v2, m07_v1.pinned_version_ref, "stage3-temp-neg-old"))

        # 8. Mira 预审定点项 7684013169：冲突字段三形贯通适配层到引擎
        #    到保存。候选隔离 ROW_12/BLOCKED、原诊断保留，健康候选
        #    （3 真绑定健康 M07、129 Live）与基线同态，整批 BLOCKED 不误升
        #    FAILED 且真保存回读；其他字段损坏仍 FAILED。
        conflict_probes = {}
        m07_3_result, m07_3 = self._save_m07_rep3(candidate_set, m05)
        healthy = Stage3InputBindings(m05, (
            CandidateInputBinding("1", m07=m07_v1),
            CandidateInputBinding("3", m07=m07_3)))
        healthy_read = read_m07(healthy, m07_3.pinned_version_ref,
                                "stage3-temp-conflict-healthy-read")
        self.assertEqual(ArtifactStatus.COMPLETE, healthy_read.read_status,
                         healthy_read.diagnostics)
        out_base, _, saver_base = self._adapter_run(
            "stage3-temp-conflict-baseline", healthy)
        self.assertEqual(SaveStatus.SAVED, out_base.save_status,
                         out_base.handover_diagnostics)
        baseline = {rep: _decision_state(_decision(out_base.batch_result, rep))
                    for rep in ("3", "129")}
        conflict_probes["健康基线"] = {
            "m07_3_ref": m07_3.pinned_version_ref,
            "m07_3_read_status": _v(healthy_read.read_status),
            "m07_3_state": [_v(m07_3_result.artifact_status),
                            _v(m07_3_result.effective_market_state),
                            m07_3_result.has_internal_scope_conflict],
            "批次": _batch_state(saver_base.last_readback.payload_view,
                                 saver_base.last_receipt.pinned_version_ref),
        }
        for mode, name in (("none", "conflict_None"),
                           ("missing", "conflict_缺失"),
                           ("nonbool", "conflict_非exact_bool"),
                           ("ri3", "conflict_RI3_None")):
            ref = f"m12:stage3-temp:conflict-{mode}:m07:1"
            self._clone_m07_conflict(
                m07_v1.pinned_version_ref, ref, f"stage3-temp-conflict-{mode}", mode)
            bound = BoundPinnedAsset(ref, m07_v1.expected_content_digest)
            bindings = Stage3InputBindings(m05, (
                CandidateInputBinding("1", m07=bound),
                CandidateInputBinding("3", m07=m07_3)))
            read = read_m07(bindings, ref, f"stage3-temp-neg-{mode}")
            record(name, read)
            self.assertEqual(ArtifactStatus.BLOCKED, read.read_status, name)
            self.assertEqual(1, len(read.diagnostics), name)
            self.assertIn("has_internal_scope_conflict",
                          read.diagnostics[0].message, name)
            out, _, saver = self._adapter_run(
                f"stage3-temp-conflict-{mode}-run", bindings)
            self.assertEqual(SaveStatus.SAVED, out.save_status,
                             out.handover_diagnostics)
            batch = out.batch_result
            self.assertEqual(ArtifactStatus.BLOCKED, batch.artifact_status, name)
            bad = _decision(batch, "1")
            self.assertEqual(MatrixRowId.ROW_12, bad.matched_matrix_row, name)
            self.assertEqual(ArtifactStatus.BLOCKED, bad.candidate_status, name)
            self.assertIn(read.diagnostics[0], bad.diagnostics, name)
            for rep in ("3", "129"):
                self.assertEqual(baseline[rep],
                                 _decision_state(_decision(batch, rep)),
                                 (name, rep))
            self.assertEqual(batch, saver.last_readback.payload_view, name)
            evidence = {e.source_original_id: e.source_quality
                        for e in saver.last_save_request.evidence_refs}
            self.assertEqual("BLOCKED", evidence[ref], name)
            self.assertIn(ref, saver.last_save_request.upstream_pinned_refs)
            conflict_probes[name] = {
                "state": "PASS", "read_status": _v(read.read_status),
                "原诊断": [{"code": d.code, "message": d.message}
                           for d in read.diagnostics],
                "候选": _decision_state(bad),
                "健康候选与基线同态": ["3", "129"],
                "批次": _batch_state(saver.last_readback.payload_view,
                                     saver.last_receipt.pinned_version_ref),
                "evidence_source_quality": evidence[ref],
                "保存回读整DTO一致": True,
            }
        other_ref = "m12:stage3-temp:conflict-other:m07:1"
        self._clone_m07_conflict(m07_v1.pinned_version_ref, other_ref,
                                 "stage3-temp-conflict-other", "other")
        other_bound = BoundPinnedAsset(other_ref, m07_v1.expected_content_digest)
        other_bindings = Stage3InputBindings(m05, (
            CandidateInputBinding("1", m07=other_bound),
            CandidateInputBinding("3", m07=m07_3)))
        other_read = read_m07(other_bindings, other_ref, "stage3-temp-neg-other")
        record("其他字段损坏", other_read)
        self.assertEqual(ArtifactStatus.FAILED, other_read.read_status)
        out_other, _, saver_other = self._adapter_run(
            "stage3-temp-conflict-other-run", other_bindings)
        self.assertEqual(ArtifactStatus.FAILED,
                         out_other.batch_result.artifact_status)
        self.assertEqual("FAILED_TECHNICAL",
                         _v(_decision(out_other.batch_result, "1")
                            .adjudication_disposition))
        self.assertEqual(SaveStatus.SAVE_FAILED, out_other.save_status)
        self.assertIsNone(saver_other.last_save_request)
        conflict_probes["其他字段损坏仍FAILED"] = {
            "state": "PASS", "read_status": _v(other_read.read_status),
            "diagnostics": [d.message for d in other_read.diagnostics],
            "候选": _decision_state(_decision(out_other.batch_result, "1")),
            "batch_status": _v(out_other.batch_result.artifact_status),
            "save_status": _v(out_other.save_status),
            "save_request组装": False,
        }
        probe["8_conflict三形定点"] = conflict_probes

        # 绑定件完全不可核：保存 SAVE_FAILED，且根本不组装保存请求，
        # 不编造 evidence.source_quality 字面。
        count_before = self._asset_count()
        out_bad, _, saver_bad = self._adapter_run(
            "stage3-temp-unverifiable",
            Stage3InputBindings(m05, (CandidateInputBinding(
                "1", m07=tampered_digest),)),
            targets=("1",))
        self.assertEqual(SaveStatus.SAVE_FAILED, out_bad.save_status)
        self.assertEqual("STAGE3_M08_SAVE_BINDING_MISMATCH",
                         saver_bad.last_m08_receipt.error_code)
        self.assertIsNone(saver_bad.last_save_request)
        self.assertIsNone(saver_bad.last_receipt)
        self.assertEqual(count_before, self._asset_count())
        self.assertIn("拒绝编造 evidence 状态", " ".join(
            d.message for d in saver_bad.last_m08_receipt.diagnostics))
        negatives["绑定件不可核保存"] = {
            "state": "PASS", "save_status": _v(out_bad.save_status),
            "error_code": saver_bad.last_m08_receipt.error_code,
            "diagnostic_codes": _codes(saver_bad.last_m08_receipt.diagnostics),
            "diagnostics": [d.message
                            for d in saver_bad.last_m08_receipt.diagnostics],
            "save_request组装": False, "source_quality编造": False,
            "assets_before_after": [count_before, self._asset_count()],
        }
        probe["5_负向"] = negatives
        probe["own_row_counts"] = self._counts()
        probe["逐项"] = {name: "PASS" for name in (
            "1_C4", "2_队列", "3_幂等", "4_版本冲突", "5_负向", "6_重评",
            "7_BLOCKED_WITHHELD空队列", "8_conflict三形定点")}
        probe["NOT_RUN"] = []
        print("STAGE3_TEMP_PROBE=" + json.dumps(
            probe, ensure_ascii=False, sort_keys=True, default=str))


if __name__ == "__main__":
    unittest.main()
