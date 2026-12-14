"""阶段4独立临时 schema 真 PostgreSQL 探针（包 E，翻门后可达面）。

真实 PostgreSQL（5434 自有唯一临时 schema，跑完保留不删、名字打印
留档）+ 真实 repository/M12Service/M13/M14 引擎/verifier/codec；
零 mock/替身/monkeypatch 硬门，不改常量，不直调私有 C2-C6，不以
直插资产行冒充 CW/WR 保存（损坏行克隆仅核 minimal FAILED 格，沿
阶段3临时库先例；codec 往返走自有 probe 表 jsonb，不碰资产表）。
正式隔离 schema 与 public 零服务读（服务读会落审计）；凭证只经
PGPASSFILE 引用不读值。

本临时探针不冒充正式链：正式 CW、正式 M13、生产 WR/双跑/三处
一致、minimal COMPLETE 与真实 final_html_bytes 由正式入口及验收
原件承担。本件只证临时面：attestation 真签发/同实例/
换实例/伪造/过期/淘汰、逐槽真边与登记顺序（容量只许调小，默认
1024 先断言）、CW verifier 可达但构造行保存前 M05 复核拒、WR 草稿路由已注册且批准/发布仍拒、minimal 可达格、
余七法 fail-closed、codec 真库往返、负向清单临时可达者。
构造行沿原件测试形态（真实 DTO + 真摘要），不是 2026-12-03 真实
正向，正式 S 腿仍 NOT_ENABLED。

运行：STAGE4_TEMP_DB=1 python3 -m unittest \
    tests.integration.test_e2e_stage4_temp_db -v
"""

from __future__ import annotations

from dataclasses import replace
import json
import os
import time
import unittest

from core.contracts.m05 import ArtifactStatus as S, SaveStatus
from core.contracts.m12 import (
    AssetCategory, AuthorityClass, DependencyHandoverVerdict as V,
    HandoverBindingExpectation, HandoverEdgeKind, OperationChannel,
    PinnedAssetReadRequest, PinnedHandoverVerifyRequest, SnapshotDomain,
    WholeNodeAggregationRequest,
)
from core.contracts.m13 import (
    AudienceView, M13OperationKind, M13RequestContext,
    ReportGenerationRequest, ReportGateStatus, ReportType, WrRecordNamespace,
)
from core.contracts.m14 import (
    ExplicitRestrictedDisclosureRefBinding, ExplicitReusedPinnedRefBinding,
    PostMarketAssemblyRequest,
)
from engines.support_engine.m12_collaboration import (
    REGISTRY_MAX_ENTRIES, REGISTRY_TTL_SECONDS, M12Service,
    _M13DraftVerifier, _m13_draft_problems, _m14_result_set_problems,
    default_digest_verifiers,
)
from engines.support_engine.m13_report import M13ReportService
from engines.support_engine.m14_assembly import M14WorkshopAssemblyService
from engines.theme_engine.m05_hotspot_discovery import (
    compute_content_digest as m05_digest,
    derive_content_candidate_set_version,
)
from runtime import e2e_stage4_registry as REG
from runtime.e2e_stage4 import CUTOFF_AT, TRADE_DATE, hard_gate_state
from runtime.e2e_stage4_adapters import (
    assert_payload_roundtrip, make_context,
)
from source_adapters.market.m12_postgres import (
    DEFAULT_PGPASSFILE, PostgresM12Repository, STAGE1_SHAPE,
    decode_typed_json, encode_typed_json,
)
from tests.unit import test_m12_contract as _m12_fixtures
from tests.unit.test_m12_contract import REF, golden_m05, save_request

RUN = os.environ.get("STAGE4_TEMP_DB") == "1"
PARAMS = {"host": "127.0.0.1", "port": 5434, "dbname": "alphapilot_m12",
          "user": "alphapilot"}
NOT_RUN = ("formal_cw", "formal_m13_generate_c2_c6", "formal_wr",
           "wr_double_run", "three_place_measured", "minimal_complete",
           "final_html_bytes_measurement")


def _connect():
    import psycopg2
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(**PARAMS)


@unittest.skipUnless(RUN, "set STAGE4_TEMP_DB=1 for own-temp-schema 5434 probes")
class Stage4TempDbProbes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = f"e2e_stage4_test_{os.getpid()}_{int(time.time())}"
        cls.repo = PostgresM12Repository(schema=cls.schema, shape=STAGE1_SHAPE)
        cls.repo.ensure_schema()
        cls.service = M12Service(cls.repo)
        cls.summary = {"schema": cls.schema, "not_run": list(NOT_RUN),
                       "hard_gates": hard_gate_state()}
        print(f"STAGE4_TEMP_SCHEMA={cls.schema}（保留不删）")

    @classmethod
    def tearDownClass(cls):
        print("STAGE4_TEMP_SUMMARY=" + json.dumps(
            cls.summary, ensure_ascii=False, sort_keys=True, default=str))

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
        return {t: int(self._query(
            f'SELECT count(*) FROM "{self.schema}"."{t}"',
            readonly=True)[0][0]) for t in (
                "m12_assets", "m12_audit_records",
                "m12_formal_history_snapshots")}

    def _ctx14(self, purpose="E2E_STAGE4_TEMP_PROBE", corr="corr-stage4-temp"):
        return make_context(REG.M14_M12_PRINCIPAL, run_id="stage4-temp",
                            correlation_id=corr, trade_date=TRADE_DATE,
                            cutoff_at=CUTOFF_AT, purpose=purpose)

    def _ctx13(self):
        return make_context(REG.M13_M12_PRINCIPAL, run_id="stage4-temp",
                            correlation_id="corr-stage4-temp",
                            trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT,
                            purpose="E2E_STAGE4_TEMP_PROBE")

    def _save_m05(self, tag, service=None):
        """真实 M05 DTO + 真摘要经真 M12 写口；tag 只分自然键。"""
        payload = replace(golden_m05(), hotspot_batch_id=f"hot-stage4-{tag}",
                          run_id=f"stage4-temp-{tag}", content_digest="0" * 64)
        version = derive_content_candidate_set_version(payload)
        payload = replace(payload, candidate_set_version=version)
        payload = replace(payload, content_digest=m05_digest(payload))
        receipt = (service or self.service).save_artifact(save_request(
            payload, natural_version_key=version))
        self.assertEqual(SaveStatus.SAVED, receipt.save_status, receipt)
        return receipt.pinned_version_ref, payload

    def _read(self, service, ctx, ref):
        return service.read_pinned_asset(PinnedAssetReadRequest(
            ctx, OperationChannel.READ_PINNED, ref,
            AssetCategory.CORE_AUTHORITATIVE,
            AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, "M05",
            "FIXED_CANDIDATE_SET"))

    def _edge(self, service, ctx, consumer, ref, result):
        return service.verify_pinned_handover_edge(PinnedHandoverVerifyRequest(
            ctx, OperationChannel.VERIFY_HANDOVER, consumer,
            HandoverEdgeKind.REQUIRED, None, ref, result,
            HandoverBindingExpectation(
                AssetCategory.CORE_AUTHORITATIVE,
                AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, "M05",
                "FIXED_CANDIDATE_SET", expected_trade_date=TRADE_DATE)))

    # -- attestation 真签发/同实例/换实例/伪造/过期/淘汰 ----------------
    def test_01_attestation_real_instance_forged_expiry_eviction(self):
        ref, payload = self._save_m05("att")
        source = REG.M05_CANDIDATE_UNIVERSE_SOURCE
        issue_ctx = self._ctx14(REG.ATTESTATION_ISSUE_PURPOSE)
        verify_ctx = self._ctx14(REG.ATTESTATION_VERIFY_PURPOSE)
        att = self.service.issue_subject_universe_attestation(
            context=issue_ctx, pinned_version_ref=ref,
            expected_content_digest=payload.content_digest, source=source)
        self.assertIsNotNone(att)
        verified = self.service.verify_subject_universe_attestation(
            context=verify_ctx, attestation=att, source=source)
        self.assertIsNotNone(verified)
        self.assertEqual((("1", "129"), ("1",), ("129",)),
                         (verified.universe_ids, verified.eligible_ids,
                          verified.skipped_live_existing_ids))
        # 伪造 DTO / 换 correlation / 换实例 / digest 篡改签发恒 None
        self.assertIsNone(self.service.verify_subject_universe_attestation(
            context=verify_ctx,
            attestation=replace(att, attestation_id="forged-stage4"),
            source=source))
        self.assertIsNone(self.service.verify_subject_universe_attestation(
            context=self._ctx14(REG.ATTESTATION_VERIFY_PURPOSE, corr="other"),
            attestation=att, source=source))
        other = M12Service(self.repo)
        self.assertIsNone(other.verify_subject_universe_attestation(
            context=verify_ctx, attestation=att, source=source))
        self.assertIsNone(self.service.issue_subject_universe_attestation(
            context=issue_ctx, pinned_version_ref=ref,
            expected_content_digest="0" * 64, source=source))
        self.assertIsNone(self.service.issue_subject_universe_attestation(
            context=self._ctx14("WRONG_PURPOSE"), pinned_version_ref=ref,
            expected_content_digest=payload.content_digest, source=source))
        # 过期：TTL 只许调小（默认 3600 先断言），真实等待越过 TTL
        self.assertEqual((1024, 3600.0),
                         (REGISTRY_MAX_ENTRIES, REGISTRY_TTL_SECONDS))
        short = M12Service(self.repo, registry_ttl_seconds=0.05)
        exp = short.issue_subject_universe_attestation(
            context=issue_ctx, pinned_version_ref=ref,
            expected_content_digest=payload.content_digest, source=source)
        self.assertIsNotNone(exp)
        time.sleep(0.12)
        self.assertIsNone(short.verify_subject_universe_attestation(
            context=verify_ctx, attestation=exp, source=source))
        # 淘汰：容量 1，第二签发淘汰第一
        ref2, payload2 = self._save_m05("att2")
        tiny = M12Service(self.repo, registry_max_entries=1)
        first = tiny.issue_subject_universe_attestation(
            context=issue_ctx, pinned_version_ref=ref,
            expected_content_digest=payload.content_digest, source=source)
        second = tiny.issue_subject_universe_attestation(
            context=issue_ctx, pinned_version_ref=ref2,
            expected_content_digest=payload2.content_digest, source=source)
        self.assertIsNone(tiny.verify_subject_universe_attestation(
            context=verify_ctx, attestation=first, source=source))
        self.assertIsNotNone(tiny.verify_subject_universe_attestation(
            context=verify_ctx, attestation=second, source=source))
        self.summary["attestation"] = {
            "universe": list(verified.universe_ids),
            "eligible": list(verified.eligible_ids),
            "skipped": list(verified.skipped_live_existing_ids),
            "forged_other_instance_expiry_eviction": "None"}

    # -- 逐槽真边 + 登记顺序（默认 1024，探针容量调小同机制） -----------
    def test_02_per_slot_edges_and_registry_order(self):
        refs = [self._save_m05(f"edge{i}")[0] for i in range(6)]
        ctx = self._ctx14()
        # 正序：逐槽读后即核边，节点完成立即聚合（M06 先于 M07 同法）
        service = M12Service(self.repo, registry_max_entries=4)
        for consumer, group in (("M06_INDUSTRY_LOGIC", refs[:3]),
                                ("M07_MARKET_RECOGNITION", refs[3:])):
            edges = []
            for ref in group:
                result = self._read(service, ctx, ref)
                self.assertEqual(S.COMPLETE, result.read_status)
                edge = self._edge(service, ctx, consumer, ref, result)
                self.assertEqual(V.HANDOVER_ALLOW_DEFINITIVE, edge.verdict,
                                 edge.diagnostics)
                self.assertEqual(ref, edge.echoed_ref)
                edges.append(edge)
            agg = service.aggregate_whole_node_edges(
                WholeNodeAggregationRequest(
                    ctx, OperationChannel.AGGREGATE_WHOLE_NODE, consumer,
                    tuple(edges)))
            self.assertEqual(tuple(edges), agg.prerequisite_edge_records)
            # 边 verdict 篡改再聚合：登记不命中，整节点拒
            bad = service.aggregate_whole_node_edges(
                WholeNodeAggregationRequest(
                    ctx, OperationChannel.AGGREGATE_WHOLE_NODE, consumer,
                    (replace(edges[0], verdict=V.HANDOVER_REJECT_BLOCKED),)))
            self.assertEqual(V.HANDOVER_REJECT_BLOCKED,
                             bad.whole_node_required_verdict)
        # 逆序反例：先全读后核边，最旧 projection 被淘汰 → 来源拒边
        service2 = M12Service(self.repo, registry_max_entries=4)
        results = [self._read(service2, ctx, r) for r in refs]
        stale_edge = self._edge(service2, ctx, "M06_INDUSTRY_LOGIC",
                                refs[0], results[0])
        self.assertEqual(V.HANDOVER_REJECT_BLOCKED, stale_edge.verdict)
        self.assertIn("M12_PERMISSION_DENIED", stale_edge.reason_codes)
        # 伪造 projection / 绑定集外 ref 读
        forged = self._edge(service2, ctx, "M06_INDUSTRY_LOGIC", refs[5],
                            replace(results[5], projection_id="forged"))
        self.assertEqual(V.HANDOVER_REJECT_BLOCKED, forged.verdict)
        missing = self._read(self.service, ctx,
                             "m12:CORE_AUTHORITATIVE:M05:"
                             "FIXED_CANDIDATE_SET:stage4-absent")
        self.assertEqual(S.BLOCKED, missing.read_status)
        self.summary["edges"] = {
            "default_capacity": REGISTRY_MAX_ENTRIES, "probe_capacity": 4,
            "per_slot_then_aggregate": "6/6 ALLOW + 2 节点聚合",
            "read_all_first": "最旧 projection 淘汰，来源拒"}

    # -- CW/WR verifier + 草稿路由 + 批准/发布未注册 ------------------
    def test_03_cw_wr_verifier_gates_and_unregistered(self):
        fixture = _m12_fixtures.TestStage4PackageC()
        cw, wr = fixture._cw(), fixture._wr()
        before = self._counts()
        receipt = self.service.save_artifact(cw)
        self.assertEqual((SaveStatus.SAVE_FAILED,
                          "M12_METADATA_PAYLOAD_MISMATCH"),
                         (receipt.save_status, receipt.error_code))
        self.assertEqual([], _m14_result_set_problems(cw, cw.payload_envelope))
        for bad in (replace(cw, plan_id="OTHER"),
                    replace(cw, handover_edges=()),       # 恒空边冒充已核
                    replace(cw, natural_version_key="v1"),
                    replace(cw, upstream_pinned_refs=())):
            self.assertTrue(_m14_result_set_problems(bad, bad.payload_envelope))
        p = cw.payload_envelope
        self.assertTrue(_m14_result_set_problems(cw, replace(
            p, safety_guardrails=replace(p.safety_guardrails,
                                         formal_cmd_triggered=True))))
        self.assertTrue(_m14_result_set_problems(cw, replace(
            p, audit_only_pinned_refs=p.audit_only_pinned_refs[:-1])))
        size = len(wr.payload_envelope.final_html_bytes)
        result = _M13DraftVerifier(max_html_bytes=size) \
            .verify_payload_and_metadata(request=wr)
        self.assertTrue(result.is_valid)
        self.assertEqual([], _m13_draft_problems(
            wr, wr.payload_envelope, max_html_bytes=size))
        self.assertTrue(_m13_draft_problems(
            wr, wr.payload_envelope, max_html_bytes=size - 1))
        self.assertTrue(_m13_draft_problems(
            wr, replace(wr.payload_envelope,
                        final_html_bytes=bytearray(
                            wr.payload_envelope.final_html_bytes)),
            max_html_bytes=size))
        registry = default_digest_verifiers()
        self.assertEqual([("M13", "M13-DIGEST-v1", "M13_REPORT_DRAFT")],
                         [r for r in registry.registered_routes()
                          if r[0] == "M13"])
        self.assertEqual(16_777_216, REG.WR_MAX_FINAL_HTML_BYTES)
        self.assertTrue(registry.verify(wr).is_valid)
        for kind in ("M13_APPROVAL_SNAPSHOT", "M13_PUBLISH_AUTHORIZATION"):
            got = self.service.save_artifact(replace(wr, artifact_kind=kind))
            self.assertEqual(SaveStatus.SAVE_FAILED, got.save_status, kind)
        self.assertEqual(before["m12_assets"], self._counts()["m12_assets"])
        self.summary["verifiers"] = {
            "cw": "verifier problems=[]；构造行保存前 M05 复核拒",
            "wr": "草稿路由在册、problems=[]、批准/发布仍拒",
            "probe_html_bytes": size,
            "max_final_html_bytes": REG.WR_MAX_FINAL_HTML_BYTES}

    # -- minimal 可达格 + 余七法 -------------------------------------------
    def test_04_minimal_reachable_and_seven_methods(self):
        ctx = self._ctx13()
        ref, _ = self._save_m05("minimal")
        self.assertIsNone(self.service.read_minimal_target_auth_metadata(
            m12_context=ctx, target_namespace=WrRecordNamespace.REPORT_DRAFT,
            target_pinned_ref="m12:REPORT:M13:M13_REPORT_DRAFT:absent"))
        for namespace, target in (
                (WrRecordNamespace.REPORT_DRAFT, ref),          # 类别错
                (WrRecordNamespace.APPROVAL_SNAPSHOT, ref)):    # namespace 错
            meta = self.service.read_minimal_target_auth_metadata(
                m12_context=ctx, target_namespace=namespace,
                target_pinned_ref=target)
            self.assertEqual(S.BLOCKED, meta.read_status)
            self.assertEqual((None,) * 6, (
                meta.pinned_version_ref, meta.asset_category,
                meta.producer_module, meta.save_status, meta.report_type,
                meta.audience_view))  # 不残携正文/身份值
        # FAILED 格：自有 schema 克隆合法行并损坏 payload（保存口不可能
        # 产生此行，沿阶段3先例；不更新/删除原行）
        cols = [r[0] for r in self._query(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema=%s AND table_name='m12_assets' "
            "ORDER BY ordinal_position", (self.schema,), readonly=True)]
        row = dict(zip(cols, self._query(
            f'SELECT {", ".join(cols)} FROM "{self.schema}"."m12_assets" '
            "WHERE pinned_version_ref=%s", (ref,), readonly=True)[0]))
        broken_ref = "m12:REPORT:M13:M13_REPORT_DRAFT:stage4-corrupted"
        row.update(pinned_version_ref=broken_ref,
                   natural_version_key="stage4-corrupted",
                   payload_json={"__m12_type__": "dataclass",
                                 "module": "core.contracts.m13",
                                 "qualname": "ReportDraftSavePayload",
                                 "fields": {"bogus": 1}})
        self._query(
            f'INSERT INTO "{self.schema}"."m12_assets" ({", ".join(cols)}) '
            f'VALUES ({", ".join(["%s"] * len(cols))})',
            [json.dumps(row[c], ensure_ascii=False)
             if isinstance(row[c], (dict, list)) else row[c] for c in cols])
        meta = self.service.read_minimal_target_auth_metadata(
            m12_context=ctx, target_namespace=WrRecordNamespace.REPORT_DRAFT,
            target_pinned_ref=broken_ref)
        self.assertIn(meta.read_status, (S.FAILED, S.BLOCKED))
        self.summary["minimal_corrupted_status"] = meta.read_status.value
        # 余七法：零写资产、恒 fail-closed、不伪造合法空/成功
        before = self._counts()
        self.assertIs(False, self.service.verify_approval_commit_guard_capable())
        self.assertIs(False, self.service.verify_publish_commit_guard_capable())
        for history in (
                self.service.query_draft_approval_history(
                    m12_context=ctx, source_draft_pinned_ref=ref),
                self.service.query_snapshot_publish_history(
                    m12_context=ctx, approved_snapshot_pinned_ref=ref)):
            self.assertEqual((S.BLOCKED, False, None, ()),
                             (history.read_status,
                              history.complete_history_verified,
                              history.is_verified_empty_history, history.records))
        for receipt in (
                self.service.save_approval_snapshot_atomic(
                    m12_context=ctx, source_draft_pinned_ref=ref,
                    payload=None, content_digest="0" * 64),
                self.service.save_publish_authorization_atomic(
                    m12_context=ctx, approved_snapshot_pinned_ref=ref,
                    dimension_key=(ReportType.POST_MARKET_REVIEW,
                                   AudienceView.INTERNAL_PREVIEW, TRADE_DATE),
                    payload=None, content_digest="0" * 64)):
            self.assertEqual((SaveStatus.SAVE_FAILED, None, False),
                             (receipt.save_receipt.save_status,
                              receipt.save_receipt.pinned_version_ref,
                              receipt.commit_guard_verified))
        order = self.service.list_dimension_approved_snapshots_order(
            m12_context=ctx, report_type=ReportType.POST_MARKET_REVIEW,
            audience_view=AudienceView.INTERNAL_PREVIEW, trade_date=TRADE_DATE)
        self.assertEqual((False, False, None, ()),
                         (order.order_verifiable,
                          order.complete_dimension_set_verified,
                          order.latest_snapshot_pinned_ref, order.entries))
        self.assertEqual(before, self._counts())  # 余七法零写库含审计
        self.summary["minimal"] = "None/BLOCKED/损坏格可达；COMPLETE NOT_RUN"

    # -- codec 真库往返 + 引擎硬门 + 版本冲突 ------------------------------
    def test_05_codec_db_roundtrip_engine_gates_conflict(self):
        fixture = _m12_fixtures.TestStage4PackageC()
        cw, wr = fixture._cw().payload_envelope, fixture._wr().payload_envelope
        self._query(f'CREATE TABLE IF NOT EXISTS "{self.schema}".'
                    '"stage4_codec_probe" (id text PRIMARY KEY, '
                    "payload jsonb NOT NULL)")
        for name, payload in (("cw", cw), ("wr", wr)):
            self._query(
                f'INSERT INTO "{self.schema}"."stage4_codec_probe" '
                "VALUES (%s, %s::jsonb) ON CONFLICT (id) DO NOTHING",
                (name, json.dumps(encode_typed_json(payload),
                                  ensure_ascii=False)))
            stored = self._query(
                f'SELECT payload FROM "{self.schema}"."stage4_codec_probe" '
                "WHERE id=%s", (name,), readonly=True)[0][0]
            assert_payload_roundtrip(payload, decode_typed_json(stored),
                                     path=f"$.{name}")
        # bytes 篡改：真库读回的 tagged 形改一字即拒
        stored = self._query(
            f'SELECT payload FROM "{self.schema}"."stage4_codec_probe" '
            "WHERE id='wr'", readonly=True)[0][0]
        text = json.dumps(stored)
        tampered = json.loads(text.replace(
            '"length": %d' % len(wr.final_html_bytes),
            '"length": %d' % (len(wr.final_html_bytes) + 1), 1))
        with self.assertRaises(Exception):
            decode_typed_json(tampered)
        # M14 登记形缺失上游请求：审计不变、零 CW
        before = self._counts()
        m14 = M14WorkshopAssemblyService(
            pinned_read_port=self.service, formal_history_port=self.service,
            handover_port=self.service, write_port=self.service)
        request = PostMarketAssemblyRequest(
            run_id="stage4-temp", correlation_id="corr-stage4-temp",
            verified_caller_principal=REG.M14_PRINCIPAL,
            declared_caller_id="M14", execution_mode=REG.EXECUTION_MODE,
            trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT,
            read_semantics=REG.READ_SEMANTICS, purpose="E2E_STAGE4_TEMP_PROBE",
            plan_id=REG.PLAN_ID, plan_version=REG.PLAN_VERSION,
            result_set_version="r26-20261203-" + "0" * 64,
            rs05_snapshot_versions=((SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                     REG.RS05_SNAPSHOT_VERSION),),
            reused_pinned_refs=(ExplicitReusedPinnedRefBinding(
                "M05_FIXED_CANDIDATES", "MARKET_WIDE", REF),),
            recipe_parameters={"recipe_digest": REG.RECIPE_DIGEST},
            filter_rationale_refs=REG.FILTER_RATIONALE_REFS, persist_to_cw=False,
            restricted_disclosure_refs=(ExplicitRestrictedDisclosureRefBinding(
                REG.HARD_ANCHOR_DISCLOSURE_ID, REG.HARD_ANCHOR_STOCK_ID,
                "m12:CORE_AUTHORITATIVE:M02:EQUITY_DAILY_ANCHOR_SNAPSHOT:x"),))
        out = m14.assemble_post_market_review(request=request,
                                              approved_recipe=REG.RECIPE)
        self.assertEqual((S.BLOCKED, SaveStatus.NOT_ATTEMPTED, None),
                         (out.assembly_status, out.cw_save_status, out.result_set))
        self.assertFalse(out.delivery_ref.m13_handoff_ready)
        self.assertEqual(before, self._counts())
        # M13 五端口同实例；根不存在前置 BLOCKED，零 WR（C2-C6 不直调）
        m13 = M13ReportService(
            pinned_read_port=self.service, formal_history_port=self.service,
            handover_port=self.service, write_port=self.service, stale_port=None,
            commit_guard_port=self.service, m12_principal=REG.M13_M12_PRINCIPAL,
            approved_templates=(REG.TEMPLATE,), slot_policy=REG.SLOT_POLICY,
            ap_r26_artifact_kind=REG.CW_ARTIFACT_KIND)
        generated = m13.generate_report(ReportGenerationRequest(
            context=M13RequestContext(
                "stage4-temp", "corr-stage4-temp", REG.M13_PRINCIPAL, "M13",
                TRADE_DATE, CUTOFF_AT, REG.READ_SEMANTICS, REG.EXECUTION_MODE),
            operation_kind=M13OperationKind.GENERATE_REPORT,
            report_type=ReportType.POST_MARKET_REVIEW.value,
            audience_view=AudienceView.INTERNAL_PREVIEW,
            template_id=REG.TEMPLATE_ID, template_version=REG.TEMPLATE_VERSION,
            schema_version=REG.TEMPLATE_SCHEMA_VERSION,
            pinned_result_set_ref="m12:APPLICATION_WORKSHOP:M14:"
                                  "AP_R26_POST_MARKET_RESULT_SET:absent",
            expected_plan_id=REG.PLAN_ID, expected_plan_version=REG.PLAN_VERSION,
            requested_report_version="pmr-20261203-internal-" + "0" * 64,
            explicit_pinned_refs=None, persist_to_wr=False))
        self.assertEqual(ReportGateStatus.BLOCKED_OR_INCOMPLETE,
                         generated.report_gate_status)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, generated.wr_save_status)
        # 同自然键异 digest 版本冲突 + 同键同形幂等复用
        ref, payload = self._save_m05("conflict")
        again = self.service.save_artifact(save_request(
            payload, natural_version_key=payload.candidate_set_version))
        self.assertTrue(again.idempotent_reused)
        # 同键同 digest 异 idempotency meta（limitations）= 真 KV3
        conflict = self.service.save_artifact(save_request(
            payload, natural_version_key=payload.candidate_set_version,
            limitations_and_open_disclosures=("stage4 conflict probe",)))
        self.assertEqual(SaveStatus.SAVE_FAILED, conflict.save_status)
        self.summary.update(codec="CW/WR DTO jsonb 真库逐字段往返，篡改拒",
                            engine_gates="M14 缺失上游零 CW；M13 根缺失 BLOCKED",
                            conflict=conflict.error_code,
                            counts=self._counts())


if __name__ == "__main__":
    unittest.main()
