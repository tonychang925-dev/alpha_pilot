"""M14 真库拒识集成（独立 PG 127.0.0.1:5434 alphapilot_m12）——非层 2。

层2（tests/integration/test_m14_real_cw_and_handoff.py，真实 CW 正向+
A12+M13 独立消费）按 Contract §6.1 为 NOT_RUN：OPEN-M14-01~05 未闭合、
M14-DIGEST-v1 未注册、真实样本未按 R-a4 绑定。本件只验真实 M12Service
+ 真实 PostgreSQL 的拒识/隔离：CW 写 UNFROZEN、读不存在、RS-05 不存在、
M14 服务真口装配零资产行。零替身；每测试独立 schema，tearDown DROP；
凭证只经 PGPASSFILE 不读值；5432 不动。
运行：M14_REAL_DB=1 python3 -m unittest tests.integration.test_m14_real_db
"""

from __future__ import annotations

import itertools
import os
import unittest

from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    M12_ASSET_NOT_FOUND, M12_DIGEST_VERIFIER_UNFROZEN, M12_RS05_SNAPSHOT_NOT_FOUND,
    ArtifactSaveRequest, AssetCategory, AuthorityClass, CallerKind, ExecutionContext,
    ExecutionMode, FormalHistorySnapshotRequest, OperationChannel,
    PinnedAssetReadRequest, SnapshotDomain, WritePortKind,
)
from core.contracts.m14 import (
    CONTRACT_VERSION_M14, DIGEST_SCHEMA_VERSION_M14, M14_CW_ARTIFACT_KIND_AP_R26,
    M14DiagnosticCode as DC,
)
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.m14_assembly import M14WorkshopAssemblyService
from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE, PostgresM12Repository
from tests.unit.test_m14_contract import CUTOFF, DAY, principal, recipe, request

RUN_REAL = os.environ.get("M14_REAL_DB") == "1"
_COUNTER = itertools.count(1)


def _connect():
    import psycopg2
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(host="127.0.0.1", port=5434,
                            dbname="alphapilot_m12", user="alphapilot")


def context():
    m = principal().m12_principal
    return ExecutionContext("m14-real-1", "m14-real-corr-1", m, "M14",
                            CallerKind.APP_WORKSHOP_RUNNER,
                            ExecutionMode.PRODUCTION_LOCAL, DAY, CUTOFF,
                            "CURRENT_READ", "M14_REAL_DB_TEST",
                            "DEFAULT_POST_MARKET", "1.0.0")


@unittest.skipUnless(RUN_REAL, "set M14_REAL_DB=1 for real PG (5434)")
class M14RealDbRejection(unittest.TestCase):
    def setUp(self):
        self.schema = f"m14_test_{os.getpid()}_{next(_COUNTER)}"
        self.repo = PostgresM12Repository(schema=self.schema)
        self.repo.ensure_schema()
        self.m12 = M12Service(self.repo)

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

    def test_bootstrap_and_reads_zero_asset_rows(self):
        self.repo.ensure_schema()
        r = self.m12.read_pinned_asset(PinnedAssetReadRequest(
            context(), OperationChannel.READ_PINNED, "m12:不存在:v1",
            AssetCategory.APPLICATION_WORKSHOP,
            AuthorityClass.WORKSHOP_APPLICATION_STUDY, "M14",
            M14_CW_ARTIFACT_KIND_AP_R26, "DEFAULT_POST_MARKET", "1.0.0"))
        self.assertEqual(ArtifactStatus.BLOCKED, r.read_status)
        self.assertIn(M12_ASSET_NOT_FOUND, {d.code for d in r.diagnostics})
        env = self.m12.read_formal_history_snapshot(FormalHistorySnapshotRequest(
            context(), OperationChannel.READ_RS05_SNAPSHOT,
            SnapshotDomain.REGISTRY_LIVE_IDENTITY, "live-不存在", DAY))
        self.assertEqual(ArtifactStatus.BLOCKED, env.read_status)
        self.assertIn(M12_RS05_SNAPSHOT_NOT_FOUND, {d.code for d in env.diagnostics})
        self.assertEqual(0, self._count("m12_assets"))

    def _assembled(self):
        svc = M14WorkshopAssemblyService(pinned_read_port=self.m12,
                                         formal_history_port=self.m12,
                                         write_port=self.m12)
        rec = recipe()
        return svc.assemble_post_market_review(
            request=request(rec, persist_to_cw=True), approved_recipe=rec)

    def test_service_real_ports_wa1_zero_asset_rows(self):
        r = self._assembled()   # 真 RS-05 读口（不存在=BLOCKED 锚）+ OPEN-05 WA1
        self.assertEqual((SaveStatus.SAVE_FAILED, PublishEligibility.NOT_PUBLISHED,
                          ArtifactStatus.FAILED),
                         (r.cw_save_status, r.publish_eligibility, r.job_status))
        self.assertIn(DC.M12_DIGEST_VERIFIER_UNFROZEN, r.error_codes)
        self.assertFalse(r.delivery_ref.m13_handoff_ready)
        self.assertEqual(0, self._count("m12_assets"))

    def test_real_cw_write_unfrozen_zero_asset_rows(self):
        rs = self._assembled().result_set
        receipt = self.m12.save_artifact(ArtifactSaveRequest(
            context=context(), operation_channel=OperationChannel.CW_SAVE,
            target_write_port=WritePortKind.CW,
            asset_category=AssetCategory.APPLICATION_WORKSHOP,
            authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
            producer_module="M14", artifact_kind=M14_CW_ARTIFACT_KIND_AP_R26,
            natural_version_key="DEFAULT_POST_MARKET:1.0.0:2026-12-03:r26-v1",
            subject_ref="MARKET_WIDE", target_scope_key="MARKET_WIDE", trade_date=DAY, cutoff_at=CUTOFF,
            read_semantics="CURRENT_READ", contract_version=CONTRACT_VERSION_M14,
            rule_version=CONTRACT_VERSION_M14,
            digest_schema_version=DIGEST_SCHEMA_VERSION_M14,
            content_digest=rs.content_digest, artifact_status=rs.assembly_status,
            digest_publish_eligibility=rs.digest_publish_eligibility,
            payload_envelope=rs, evidence_refs=(),
            plan_id="DEFAULT_POST_MARKET", plan_version="1.0.0",
            scope_tag="DEFAULT_POST_MARKET_RECIPE"))
        self.assertEqual(SaveStatus.SAVE_FAILED, receipt.save_status)
        self.assertEqual(M12_DIGEST_VERIFIER_UNFROZEN, receipt.error_code)
        self.assertIsNone(receipt.pinned_version_ref)
        self.assertEqual(0, self._count("m12_assets"))


if __name__ == "__main__":
    unittest.main()
