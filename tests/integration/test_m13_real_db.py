"""M13 真库拒识集成（独立 PG 127.0.0.1:5434 alphapilot_m12）——非层 2。

定位写清：本件只验「M12 真口拒识 + M13 前置拒识零写资产行查账」，
绝不冒充层 2 PASS。层 2（M14 AP-R26 真实结果集 → 生成 → WR 落库 →
批准/发布全链正向）NOT_RUN：M14 无、OPEN-M13-01/02/04/05 未裁、
阶段4对齐期：minimal/余七法与白名单/bytes 已落，WR 生产路由仍未注册
（B4-01 硬门 + B4-14 限长未冻），正式正向 NOT_RUN。
故真实 M12Service 写口对 GV-01 合成 Draft 载荷的 UNFROZEN 拒识是
如实终态，不自造获准模板、不灌 SQL 假资产、不造假端口凑正向。

零替身：真实 M12Service（同实例读+写+协调）+ 真实
PostgresM12Repository + 真实 PostgreSQL + 真实 M13ReportService
（过时/生效点守卫口如实 None）。隔离：每测试独立 schema
m13_test_<pid>_<n>，tearDown DROP SCHEMA CASCADE；public 零扰动
（每次 M12 读/拒识都写审计行，故绝不碰 public）。凭证只经
PGPASSFILE，本文件不读、不打印任何密码值。5432 不动。

运行：M13_REAL_DB=1 python -m unittest tests.integration.test_m13_real_db
（本机无 5434 时整件 skip；Mac 上由主聊亲跑。）
"""

from __future__ import annotations

import itertools
import os
import unittest
from dataclasses import replace

from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    M12_ASSET_NOT_FOUND,
    M12_DIGEST_VERIFIER_UNFROZEN,
    M12_IMPLICIT_LATEST_FORBIDDEN,
    M12_INVALID_EXECUTION_CONTEXT,
    M12_INVALID_READ_SEMANTICS,
    M12_METADATA_PAYLOAD_MISMATCH,
    M12_PERMISSION_DENIED,
    M12_RS05_SNAPSHOT_NOT_FOUND,
    ArtifactSaveRequest,
    AssetCategory,
    AuthorityClass,
    CallerKind,
    ExecutionContext,
    ExecutionMode,
    FormalHistorySnapshotRequest,
    OperationChannel,
    PinnedAssetReadRequest,
    SnapshotDomain,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from core.contracts.m13 import (
    CONTRACT_VERSION_M13,
    DIGEST_SCHEMA_VERSION_M13,
    M13_WR_ARTIFACT_KIND_APPROVAL,
    M13_WR_ARTIFACT_KIND_DRAFT,
    M13_WR_ARTIFACT_KIND_PUBLISH,
    M13DiagnosticCode as DC,
    M13OperationKind,
    ReadViewOutcome,
    ReportGateStatus,
    ReportViewReadRequest,
    WrRecordNamespace,
)
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.m13_report import M13ReportService, compute_content_digest
from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE, PostgresM12Repository
from runtime import e2e_stage4_registry as REG
from tests.unit.test_m13_contract import CUTOFF, DAY, ROOT, ctx, gen_request, gv_draft

RUN_REAL = os.environ.get("M13_REAL_DB") == "1"
_SCHEMA_COUNTER = itertools.count(1)
KINDS = frozenset({M13_WR_ARTIFACT_KIND_DRAFT, M13_WR_ARTIFACT_KIND_APPROVAL,
                   M13_WR_ARTIFACT_KIND_PUBLISH})


def _connect():
    """测试侧直连查账；凭证只经 PGPASSFILE，不读值。"""
    import psycopg2

    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(host="127.0.0.1", port=5434,
                            dbname="alphapilot_m12", user="alphapilot")


def m12_principal():
    # §2.2 REPORT_GENERATOR 绑定 + M12 CW 读口要求的 allowed_plan_ids
    # （合同 §2.2 未列、由受控装配显式配给，M13 文件内不自授）
    return VerifiedCallerPrincipal(
        principal_id="M13", caller_kind=CallerKind.REPORT_GENERATOR,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.WR}),
        allowed_producer_modules=frozenset({"M13"}),
        allowed_artifact_kinds_by_module={"M13": KINDS},
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE,
                                                 AssetCategory.APPLICATION_WORKSHOP,
                                                 AssetCategory.REPORT}),
        allowed_plan_ids=frozenset({"DEFAULT_POST_MARKET"}),
        allowed_formal_history_domains=frozenset({SnapshotDomain.REGISTRY_LIVE_IDENTITY}))


def m12_context(**over):
    p = m12_principal()
    base = dict(run_id="m13-real-1", correlation_id="m13-real-corr-1",
                verified_caller_principal=p, caller_id="M13",
                caller_kind=CallerKind.REPORT_GENERATOR,
                execution_mode=ExecutionMode.PRODUCTION_LOCAL, trade_date=DAY,
                cutoff_at=CUTOFF, read_semantics="CURRENT_READ", purpose="M13_REAL_DB_TEST")
    return ExecutionContext(**{**base, **over})


@unittest.skipUnless(RUN_REAL, "set M13_REAL_DB=1 for real PG (5434) rejection integration")
class M13RealDbRejection(unittest.TestCase):
    def setUp(self):
        self.schema = f"m13_test_{os.getpid()}_{next(_SCHEMA_COUNTER)}"
        self.repo = PostgresM12Repository(schema=self.schema)
        self.repo.ensure_schema()
        self.m12 = M12Service(self.repo)  # 同实例读+写+协调，可信投影不换实例
        self.m13 = M13ReportService(
            pinned_read_port=self.m12, formal_history_port=self.m12,
            handover_port=self.m12, write_port=self.m12,
            stale_port=None,  # 阶段4恒 STALE_CHECK_UNKNOWN
            commit_guard_port=self.m12,  # 五端口同一真实 M12Service
            m12_principal=REG.M13_M12_PRINCIPAL,
            approved_templates=(REG.TEMPLATE,), slot_policy=REG.SLOT_POLICY,
            ap_r26_artifact_kind=REG.CW_ARTIFACT_KIND)

    def tearDown(self):
        conn = _connect()
        try:
            with conn.cursor() as cur:
                cur.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
            conn.commit()
        finally:
            conn.close()

    def _count(self, table):
        conn = _connect()
        try:
            with conn.cursor() as cur:
                cur.execute(f'SELECT count(*) FROM "{self.schema}"."{table}"')
                return cur.fetchone()[0]
        finally:
            conn.close()

    def _read(self, ref="m12:REPORT:M13:M13_REPORT_DRAFT:不存在:v1", c=None, **over):
        base = dict(context=c or m12_context(), operation_channel=OperationChannel.READ_PINNED,
                    pinned_version_ref=ref, expected_asset_category=AssetCategory.REPORT,
                    expected_authority_class=AuthorityClass.REPORT_DOCUMENT,
                    expected_producer_module="M13",
                    expected_artifact_kind=M13_WR_ARTIFACT_KIND_DRAFT)
        return self.m12.read_pinned_asset(PinnedAssetReadRequest(**{**base, **over}))

    def test_bootstrap_idempotent_and_empty(self):
        self.repo.ensure_schema()  # 幂等只增 DDL，重复调用不炸不丢
        self.assertEqual(0, self._count("m12_assets"))
        self.assertEqual(0, self._count("m12_audit_records"))

    def test_read_nonexistent_and_guards_zero_asset_rows(self):
        r = self._read()
        self.assertEqual(ArtifactStatus.BLOCKED, r.read_status)
        self.assertIn(M12_ASSET_NOT_FOUND, {d.code for d in r.diagnostics})
        self.assertEqual((None, None, None, None),
                         (r.descriptor, r.payload_view, r.pinned_version_ref, r.save_status))
        self.assertIsNotNone(r.projection_id)  # 审计成功仍登记可信投影
        cases = ((self._read("latest"), M12_IMPLICIT_LATEST_FORBIDDEN),
                 (self._read(c=m12_context(read_semantics="STRICT_PIT")),
                  M12_INVALID_READ_SEMANTICS),
                 # CW 缺期望方案 / 跨方案越权（AP-R26 读口守卫真形状）
                 (self._read(ROOT, expected_asset_category=AssetCategory.APPLICATION_WORKSHOP,
                             expected_authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
                             expected_producer_module="M14", expected_artifact_kind="X"),
                  M12_INVALID_EXECUTION_CONTEXT),
                 (self._read(ROOT, expected_asset_category=AssetCategory.APPLICATION_WORKSHOP,
                             expected_authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
                             expected_producer_module="M14", expected_artifact_kind="X",
                             expected_plan_id="别人的方案", expected_plan_version="1.0.0"),
                  M12_PERMISSION_DENIED))
        for result, code in cases:
            self.assertEqual(ArtifactStatus.BLOCKED, result.read_status)
            self.assertIn(code, {d.code for d in result.diagnostics})
            self.assertIsNone(result.payload_view)
        self.assertEqual(0, self._count("m12_assets"))       # 资产行不变
        self.assertEqual(5, self._count("m12_audit_records"))  # 拒识也审计，别断言零审计

    def test_snapshot_nonexistent_full_market_unfiltered(self):
        env = self.m12.read_formal_history_snapshot(FormalHistorySnapshotRequest(
            m12_context(), OperationChannel.READ_RS05_SNAPSHOT,
            SnapshotDomain.REGISTRY_LIVE_IDENTITY, "live-20261203-不存在", DAY))
        self.assertEqual(ArtifactStatus.BLOCKED, env.read_status)
        self.assertIn(M12_RS05_SNAPSHOT_NOT_FOUND, {d.code for d in env.diagnostics})
        self.assertEqual(((), None), (env.records, env.is_verified_legal_empty))
        self.assertEqual(0, self._count("m12_assets"))
        self.assertEqual(1, self._count("m12_audit_records"))

    def _save(self, **over):
        draft = gv_draft()  # GV-01 合成载荷，仅验拒识路径，不冒充 Draft 正向
        draft = replace(draft, report_content_digest=compute_content_digest(draft))
        base = dict(
            context=m12_context(), operation_channel=OperationChannel.WR_SAVE,
            target_write_port=WritePortKind.WR, asset_category=AssetCategory.REPORT,
            authority_class=AuthorityClass.REPORT_DOCUMENT, producer_module="M13",
            artifact_kind=M13_WR_ARTIFACT_KIND_DRAFT,
            natural_version_key="REPORT_DRAFT:POST_MARKET_REVIEW:CLIENT_FACING:"
                                "2026-12-03:pmr-20261203-client-v1",
            subject_ref="MARKET_WIDE", target_scope_key="MARKET_WIDE", trade_date=DAY, cutoff_at=CUTOFF,
            read_semantics="CURRENT_READ", contract_version=CONTRACT_VERSION_M13,
            rule_version=CONTRACT_VERSION_M13, digest_schema_version=DIGEST_SCHEMA_VERSION_M13,
            content_digest=draft.report_content_digest, artifact_status=ArtifactStatus.PARTIAL,
            digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            payload_envelope=draft, evidence_refs=(),
            upstream_pinned_refs=draft.referenced_pinned_versions,
            report_type="POST_MARKET_REVIEW", template_version="1.0.0",
            referenced_pinned_versions=draft.referenced_pinned_versions,
            approval_state="NOT_APPROVED")
        return self.m12.save_artifact(ArtifactSaveRequest(**{**base, **over}))

    def test_wr_unfrozen_and_guard_rejections_zero_asset_rows(self):
        cases = ((self._save(), M12_DIGEST_VERIFIER_UNFROZEN),  # OPEN-10④ 如实终态
                 # 保存前 NOT_PUBLISHED 在核验器入口先拒，码不是 UNFROZEN
                 (self._save(digest_publish_eligibility=PublishEligibility.NOT_PUBLISHED),
                  M12_METADATA_PAYLOAD_MISMATCH),
                 (self._save(report_type=None), M12_INVALID_EXECUTION_CONTEXT),
                 (self._save(referenced_pinned_versions=()), M12_INVALID_EXECUTION_CONTEXT),
                 (self._save(referenced_pinned_versions=("TMP:未固化",)), M12_PERMISSION_DENIED))
        for receipt, code in cases:
            self.assertEqual(SaveStatus.SAVE_FAILED, receipt.save_status)
            self.assertEqual(code, receipt.error_code)
            self.assertIsNone(receipt.pinned_version_ref)
        self.assertEqual(0, self._count("m12_assets"))        # 零落资产行
        self.assertEqual(5, self._count("m12_audit_records"))  # 写审计行如实

    def test_m13_front_rejection_touches_no_m12_rows(self):
        # GA2（OPEN-05 空获准清单）在读口之前：资产与审计均零变动
        r = self.m13.generate_report(gen_request())
        self.assertEqual(ReportGateStatus.BLOCKED_OR_INCOMPLETE, r.report_gate_status)
        self.assertEqual((SaveStatus.NOT_ATTEMPTED, (DC.TEMPLATE_UNAPPROVED_OR_MISMATCH,)),
                         (r.wr_save_status, r.error_codes))
        # minimal 真口已接（包 C）：不存在回 None→R2，落一条审计，零正文
        v = self.m13.read_report_view(ReportViewReadRequest(
            ctx(), M13OperationKind.READ_REPORT_VIEW, WrRecordNamespace.REPORT_DRAFT,
            "m12:REPORT:M13:M13_REPORT_DRAFT:不存在:v1"))
        self.assertEqual(ReadViewOutcome.REPORT_FAILED, v.display_outcome)
        self.assertIsNone(v.rendered_html_bytes)
        self.assertEqual(0, self._count("m12_assets"))
        self.assertEqual(1, self._count("m12_audit_records"))  # minimal 审计

    def test_same_instance_contract(self):
        # 五端口任一换实例/缺失、stale 非 None 构造即拒（规格 §3.3）
        other = M12Service(self.repo)
        with self.assertRaises(ValueError):
            M13ReportService(pinned_read_port=self.m12,
                             formal_history_port=self.m12,
                             handover_port=self.m12, write_port=self.m12,
                             commit_guard_port=other)
        with self.assertRaises(ValueError):
            M13ReportService(pinned_read_port=self.m12)
        with self.assertRaises(ValueError):
            M13ReportService(stale_port=self.m12)


if __name__ == "__main__":
    unittest.main()
