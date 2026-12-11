"""M12 Contract v0.1 层 2 真库集成验收（独立 PG 127.0.0.1:5434 alphapilot_m12）。

零 mock / 替身 / fallback：真实 ``M12Service`` + 真实 ``PostgresM12Repository``
+ 真实 PostgreSQL；M05 载荷 = M12-GV-01 金向量原件（复用层 1 构造，摘要经源
模块真实 ``compute_content_digest`` 核验），M09 E1 载荷 = 真实 M09 引擎
``evaluate_single_mainline_cycle_from_inputs`` 对 M09 GV-1 输入夹具的原始输出
（12-03 一版即 GV-1 本体，摘要 d0b7a254…；12-02 / v2 为同一 GV 输入夹具移日 /
换 study_version 后引擎重算的原始产物，状态如实为 NOT_EVALUABLE/WITHHELD，
未做任何状态改写）。

隔离：每个测试自建独立 schema（``m12_test_<pid>_<n>``），tearDown 整 schema
DROP CASCADE；public 正式空库语义零扰动。凭证只经 ``PGPASSFILE``，本文件
不读、不打印任何密码值。

RS-05 快照行说明：正式历史截面由正式状态侧写入、M12 只读（adapter 故意无
快照写方法）；本测试在自有测试 schema 内以直接 SQL 灌入的快照行是**测试数据**，
仅用于核验读口 ST1..ST5 分类，不是正式状态、也不进 public。

未真触发项（如实登记，不造假）：预算门 STOP/ALERT——阈值是 adapter 模块常量
（磁盘 <15GiB / 库 >10GiB STOP，库 >5GiB ALERT），构造参数不可注入，且不许
造假盘 / 替身凑触发；本层只验真实实测 OK 与数字自洽，STOP/ALERT 分支未真触发。
"""

from __future__ import annotations

import itertools
import json
import os
import threading
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta

from core.contracts.m12 import (
    ArtifactStatus,
    AssetCategory,
    AuthorityClass,
    CallerKind,
    DependencyHandoverVerdict,
    HandoverBindingExpectation,
    HandoverEdgeKind,
    HistoricalE1SeriesReadRequest,
    HistoryDayRecordClass,
    OperationChannel,
    PinnedHandoverVerifyRequest,
    PublishEligibility,
    Rs05HandoverKind,
    Rs05HandoverVerifyRequest,
    Rs05SnapshotExpectation,
    SaveStatus,
    SnapshotDomain,
    WholeNodeAggregationRequest,
    WritePortKind,
)
from engines.support_engine.m12_collaboration import M12Service, classify_receipt
from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE, PostgresM12Repository
from tests.unit.test_m12_contract import (
    CUTOFF,
    DAY,
    D_MOD,
    D_ORIG,
    REF,
    TZ,
    context,
    golden_m05,
    principal,
    read_request,
    save_request,
    snapshot_request,
)

RUN_REAL = os.environ.get("M12_REAL_DB") == "1"
_SCHEMA_COUNTER = itertools.count(1)
_S, _V = ArtifactStatus, DependencyHandoverVerdict


def _connect():
    """测试侧直连（灌快照测试数据 / 查账 / 验触发器）；凭证只经 PGPASSFILE。"""
    import psycopg2

    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(host="127.0.0.1", port=5434,
                            dbname="alphapilot_m12", user="alphapilot")


def _tampered_m05(*, self_consistent: bool):
    payload = golden_m05()
    cand = replace(payload.candidates[1], resolved_mainline_id="ML-2026-999")
    tampered = replace(payload, candidates=(payload.candidates[0], cand))
    return replace(tampered, content_digest=D_MOD) if self_consistent else tampered


@unittest.skipUnless(RUN_REAL, "set M12_REAL_DB=1 for real PG (5434) integration")
class M12RealDbAcceptance(unittest.TestCase):
    def setUp(self):
        self.schema = f"m12_test_{os.getpid()}_{next(_SCHEMA_COUNTER)}"
        self.repo = PostgresM12Repository(schema=self.schema)
        self.repo.ensure_schema()
        self.service = M12Service(self.repo)

    def tearDown(self):
        conn = _connect()
        try:
            with conn.cursor() as cur:
                cur.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
            conn.commit()
        finally:
            conn.close()

    # -- 直连查账 ---------------------------------------------------------
    def _query(self, sql, params=()):
        conn = _connect()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall() if cur.description else []
            conn.commit()
            return rows
        finally:
            conn.close()

    def _count(self, table):
        return self._query(f'SELECT count(*) FROM "{self.schema}"."{table}"')[0][0]

    def _insert_snapshot(self, version, **over):
        """正式状态侧写入的模拟行（测试数据，见文件头）；默认 ST1 合法截面。"""
        row = dict(
            snapshot_domain="PRIOR_ROLE_T_MINUS_1", snapshot_version=version,
            trade_date=DAY, cutoff_at=CUTOFF,
            snapshot_as_of_basis="T_MINUS_1_PRIOR_ANCHOR",
            contains_same_day_t_cmd_changes=False, coverage_status="VERIFIED",
            is_verified_legal_empty=False, seed_provenance=None,
            records=[{"record_source": "CMD_ROLE", "is_cmd_effective": True,
                      "mainline_id": "ML-1", "stock_id": "600001.SH",
                      "role_kind": "FORMAL_LEADER"}],
            isolated_unconfirmed_candidates=[], candidate_channel_status=None)
        row.update(over)
        cols = list(row)
        self._query(
            f'INSERT INTO "{self.schema}"."m12_formal_history_snapshots" '
            f'({", ".join(cols)}) VALUES ({", ".join(["%s"] * len(cols))})',
            [json.dumps(row[c], ensure_ascii=False)
             if c in ("records", "isolated_unconfirmed_candidates") else row[c]
             for c in cols])

    # -- ensure_schema / 预算门 -------------------------------------------
    def test_ensure_schema_idempotent_and_empty(self):
        self.repo.ensure_schema()  # 第二次：幂等、只增不改
        tables = {r[0] for r in self._query(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = %s", (self.schema,))}
        self.assertEqual({"m12_assets", "m12_audit_records",
                          "m12_formal_history_snapshots"}, tables)
        for table in tables:
            self.assertEqual(0, self._count(table), table)
        triggers = {r[0] for r in self._query(
            "SELECT trigger_name FROM information_schema.triggers "
            "WHERE trigger_schema = %s", (self.schema,))}
        self.assertEqual({"m12_assets_immutable", "m12_audit_records_immutable",
                          "m12_formal_history_snapshots_immutable"}, triggers)

    def test_budget_gate_real_ok(self):
        check = self.repo.check_budget()
        print(f"\n[budget] {check.message}")
        self.assertEqual("OK", check.status)  # 实测；STOP/ALERT 未真触发（见文件头）
        self.assertGreaterEqual(check.disk_avail_bytes, 15 * 1024 ** 3)
        self.assertLessEqual(check.db_bytes, 5 * 1024 ** 3)
        self.assertGreater(check.db_bytes, 0)
        real = self._query("SELECT pg_database_size(current_database())")[0][0]
        self.assertGreaterEqual(real, check.db_bytes)  # 同库实测，非估算

    # -- 保存 / 回执 / 固定读回 -------------------------------------------
    def test_m05_gv_save_receipt_and_pinned_readback(self):
        receipt = self.service.save_artifact(save_request())
        # 回执三条件：SAVED + 非空 pinned ref + 回显摘要逐字节等于核验摘要
        self.assertEqual(SaveStatus.SAVED, receipt.save_status)
        self.assertEqual(REF, receipt.pinned_version_ref)
        self.assertEqual(D_ORIG, receipt.echoed_content_digest)
        self.assertFalse(receipt.idempotent_reused)
        self.assertEqual("RC1", classify_receipt(receipt, D_ORIG))
        self.assertEqual(1, self._count("m12_assets"))

        result = self.service.read_pinned_asset(read_request())
        self.assertEqual(_S.COMPLETE, result.read_status)
        self.assertEqual(SaveStatus.SAVED, result.save_status)
        self.assertEqual(REF, result.pinned_version_ref)
        self.assertEqual(_S.PARTIAL, result.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                         result.publish_eligibility)
        self.assertEqual(golden_m05(), result.payload_view)  # payload 全等往返
        d = result.descriptor
        self.assertEqual(("M05", "FIXED_CANDIDATE_SET", "m05-20261203-v1", D_ORIG, DAY),
                         (d.producer_module, d.artifact_kind, d.natural_version_key,
                          d.content_digest, d.trade_date))
        self.assertEqual(CUTOFF, d.cutoff_at)
        self.assertEqual(save_request().evidence_refs, d.evidence_refs)
        self.assertIsNotNone(result.projection_id)

        missing = self.service.read_pinned_asset(
            read_request(pinned_version_ref="m12:no-such-ref"))
        self.assertEqual(_S.BLOCKED, missing.read_status)
        self.assertIsNone(missing.payload_view)
        self.assertIn("M12_ASSET_NOT_FOUND", [x.code for x in missing.diagnostics])

    def test_idempotent_reuse_conflict_and_tampered_old_digest(self):
        first = self.service.save_artifact(save_request())
        self.assertEqual(SaveStatus.SAVED, first.save_status)

        again = self.service.save_artifact(save_request())
        self.assertEqual((SaveStatus.SAVED, REF, D_ORIG, True),
                         (again.save_status, again.pinned_version_ref,
                          again.echoed_content_digest, again.idempotent_reused))
        self.assertEqual(1, self._count("m12_assets"))

        # 篡改载荷沿用旧摘要：PAYLOAD_INTEGRITY 拒识，绝不误判幂等
        stale = self.service.save_artifact(save_request(_tampered_m05(self_consistent=False)))
        self.assertEqual((SaveStatus.SAVE_FAILED, None, None, "M12_DIGEST_PAYLOAD_MISMATCH"),
                         (stale.save_status, stale.pinned_version_ref,
                          stale.echoed_content_digest, stale.error_code))

        # 载荷-摘要自洽的同键异摘要：KV3 版本冲突，旧版零改动
        conflict = self.service.save_artifact(save_request(_tampered_m05(self_consistent=True)))
        self.assertEqual((SaveStatus.SAVE_FAILED, None, None, "M12_VERSION_CONFLICT"),
                         (conflict.save_status, conflict.pinned_version_ref,
                          conflict.echoed_content_digest, conflict.error_code))
        self.assertEqual(1, self._count("m12_assets"))
        readback = self.service.read_pinned_asset(read_request())
        self.assertEqual(golden_m05(), readback.payload_view)
        self.assertEqual(D_ORIG, readback.descriptor.content_digest)

    def test_unauthorized_denied_and_audit_persisted(self):
        m14 = principal(principal_id="M14", caller_kind=CallerKind.APP_WORKSHOP_RUNNER,
                        allowed_write_ports=frozenset({WritePortKind.CW}),
                        allowed_producer_modules=frozenset({"M14"}),
                        allowed_artifact_kinds_by_module={"M14": frozenset({"PLAN"})})
        denied = self.service.save_artifact(save_request(ctx=context(m14)))  # M14 写 RW
        self.assertEqual((SaveStatus.SAVE_FAILED, "M12_PERMISSION_DENIED"),
                         (denied.save_status, denied.error_code))
        self.assertEqual(0, self._count("m12_assets"))
        rows = self._query(
            f'SELECT verified_caller_principal_id, declared_caller_id, '
            f'declared_producer_module, operation_channel, auth_decision, '
            f'deny_reason_code FROM "{self.schema}"."m12_audit_records"')
        self.assertEqual(1, len(rows))
        self.assertEqual(("M14", "M14", "M05", "RW_SAVE", "DENIED",
                          "M12_PERMISSION_DENIED"), rows[0])
        self.assertEqual(1, len(self.service.audit_records))

    def test_immutable_triggers_reject_update_delete(self):
        import psycopg2

        self.service.save_artifact(save_request())
        self.service.save_artifact(save_request(artifact_kind="OTHER"))  # 越权审计一行
        self._insert_snapshot("snap-immut-v1")
        for sql in (
            f'UPDATE "{self.schema}"."m12_assets" SET content_digest = %s',
            f'DELETE FROM "{self.schema}"."m12_assets"',
            f'UPDATE "{self.schema}"."m12_audit_records" SET deny_reason_code = %s',
            f'DELETE FROM "{self.schema}"."m12_audit_records"',
            f'UPDATE "{self.schema}"."m12_formal_history_snapshots" '
            f'SET coverage_status = %s',
            f'DELETE FROM "{self.schema}"."m12_formal_history_snapshots"',
        ):
            with self.subTest(sql=sql.split('"')[3] + " " + sql.split()[0]):
                conn = _connect()
                try:
                    with conn.cursor() as cur:
                        with self.assertRaises(psycopg2.errors.RaiseException):
                            cur.execute(sql, ("x",) if "%s" in sql else ())
                    conn.rollback()
                finally:
                    conn.close()
        self.assertEqual((1, 1, 1), (self._count("m12_assets"),
                                     self._count("m12_audit_records"),
                                     self._count("m12_formal_history_snapshots")))

    # -- 并发同键 -----------------------------------------------------------
    def _concurrent_saves(self, requests):
        barrier = threading.Barrier(len(requests))
        results, errors = [None] * len(requests), []

        def run(i, req):
            service = M12Service(PostgresM12Repository(schema=self.schema))
            try:
                barrier.wait(timeout=30)
                results[i] = service.save_artifact(req)
            except Exception as exc:  # 线程异常不吞，带回主线程判失败
                errors.append(exc)

        threads = [threading.Thread(target=run, args=(i, r))
                   for i, r in enumerate(requests)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        self.assertEqual([], errors)
        self.assertTrue(all(r is not None for r in results))
        return results

    def test_concurrent_same_content_one_insert_one_reuse(self):
        results = self._concurrent_saves([save_request(), save_request()])
        self.assertEqual([SaveStatus.SAVED] * 2, [r.save_status for r in results])
        self.assertEqual([False, True], sorted(r.idempotent_reused for r in results))
        self.assertEqual({REF}, {r.pinned_version_ref for r in results})
        self.assertEqual({D_ORIG}, {r.echoed_content_digest for r in results})
        self.assertEqual(1, self._count("m12_assets"))

    def test_concurrent_different_content_one_success_one_conflict(self):
        results = self._concurrent_saves(
            [save_request(), save_request(_tampered_m05(self_consistent=True))])
        saved = [r for r in results if r.save_status is SaveStatus.SAVED]
        failed = [r for r in results if r.save_status is SaveStatus.SAVE_FAILED]
        self.assertEqual((1, 1), (len(saved), len(failed)))
        self.assertEqual("M12_VERSION_CONFLICT", failed[0].error_code)
        self.assertIsNone(failed[0].pinned_version_ref)
        self.assertIn(saved[0].echoed_content_digest, (D_ORIG, D_MOD))
        self.assertEqual(1, self._count("m12_assets"))
        stored = self._query(
            f'SELECT content_digest FROM "{self.schema}"."m12_assets"')[0][0]
        self.assertEqual(saved[0].echoed_content_digest, stored)

    # -- RS-05 截面 ---------------------------------------------------------
    def test_rs05_snapshot_st1_to_st5(self):
        self._insert_snapshot("snap-st1-v1")
        self._insert_snapshot("snap-st2-v1", records=[], is_verified_legal_empty=True)
        self._insert_snapshot("snap-st3-v1", coverage_status="UNKNOWN")
        self._insert_snapshot("snap-st4-v1", seed_provenance="R_A3_20261204_FROZEN_SEED")
        self._insert_snapshot("snap-st5-polluted-v1", records=[
            {"record_source": "LEGACY_CSV", "is_cmd_effective": True,
             "mainline_id": "ML-1", "stock_id": "600001.SH",
             "role_kind": "FORMAL_LEADER"}])
        self._insert_snapshot("snap-st5-tcmd-v1", contains_same_day_t_cmd_changes=True)

        def read(version, **over):
            return self.service.read_formal_history_snapshot(
                snapshot_request(snapshot_version=version, **over))

        st1 = read("snap-st1-v1")
        self.assertEqual((_S.COMPLETE, False, "snap-st1-v1"),
                         (st1.read_status, st1.is_verified_legal_empty,
                          st1.echoed_snapshot_version))
        self.assertEqual(1, len(st1.records))
        self.assertEqual("ML-1", st1.records[0]["mainline_id"])
        st2 = read("snap-st2-v1")
        self.assertEqual((_S.COMPLETE, True, ()), (st2.read_status,
                                                   st2.is_verified_legal_empty, st2.records))
        st3 = read("snap-st3-v1")
        self.assertEqual((_S.UNKNOWN, None, ()),
                         (st3.read_status, st3.is_verified_legal_empty, st3.records))
        self.assertIn("M12_RS05_COVERAGE_UNKNOWN", [d.code for d in st3.diagnostics])
        st4 = read("snap-st4-v1")  # OPEN-M12-02：种子未授权（服务默认 False）
        self.assertEqual((_S.BLOCKED, ()),
                         (st4.read_status, st4.records))
        self.assertIn("M12_SEED_UNVERIFIED_OR_UNAPPROVED",
                      [d.code for d in st4.diagnostics])
        for version, code in (("snap-absent-v1", "M12_RS05_SNAPSHOT_NOT_FOUND"),
                              ("snap-st5-polluted-v1", "M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT"),
                              ("snap-st5-tcmd-v1", "M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT")):
            with self.subTest(version=version):
                got = read(version)
                self.assertEqual((_S.BLOCKED, None, ()),
                                 (got.read_status, got.is_verified_legal_empty, got.records))
                self.assertIn(code, [d.code for d in got.diagnostics])

    # -- E1 序列（真实 M09 引擎产物） ---------------------------------------
    def _save_e1(self, day, study_version):
        from core.contracts.m09 import CONTRACT_VERSION_M09, M09E1PureInputs
        from engines.theme_engine.m09_mainline_cycle import (
            evaluate_single_mainline_cycle_from_inputs)
        from tests.unit.test_m09_contract import (
            _cal_open, _live_snap, _m01_e1_gv1, _m02_gv1, _m10a_gv1, _req_e1)

        cutoff = datetime(day.year, day.month, day.day, 16, 30, tzinfo=TZ)
        out = evaluate_single_mainline_cycle_from_inputs(
            replace(_req_e1(study_version=study_version, cutoff=cutoff), trade_date=day),
            M09E1PureInputs(
                calendar=_cal_open(day=day),
                live_snapshot=_live_snap(day=day, cutoff=cutoff),
                m01_facts=replace(_m01_e1_gv1(), trade_date=day),
                m02_env=replace(_m02_gv1(cutoff=cutoff), trade_date=day),
                m10_pre=replace(_m10a_gv1(), trade_date=day, cutoff_at=cutoff)))
        payload = out.artifact
        m09 = principal(principal_id="M09", allowed_producer_modules=frozenset({"M09"}),
                        allowed_artifact_kinds_by_module={"M09": frozenset({"E1_SINGLE_CYCLE"})})
        ctx = context(m09, cutoff_at=CUTOFF + timedelta(hours=1))
        receipt = self.service.save_artifact(save_request(
            payload, ctx=ctx, producer_module="M09", artifact_kind="E1_SINGLE_CYCLE",
            natural_version_key=payload.study_version,
            subject_ref=f"mainline:{payload.mainline_id}", trade_date=payload.trade_date,
            cutoff_at=payload.cutoff_at, contract_version=CONTRACT_VERSION_M09,
            rule_version=payload.rule_version,
            digest_schema_version=payload.digest_schema_version,
            artifact_status=payload.artifact_status,
            digest_publish_eligibility=payload.digest_publish_eligibility,
            scope_version=payload.scope_version, evidence_refs=()))
        self.assertEqual(SaveStatus.SAVED, receipt.save_status, receipt.diagnostics)
        return payload, receipt

    def test_e1_series_sm1_sm2_and_multi_version_unknown(self):
        day2 = date(2026, 12, 2)
        _, r2 = self._save_e1(day2, "m09-e1-20261202-ML-2026-001-v1")
        gv1, r3 = self._save_e1(DAY, "m09-e1-20261203-ML-2026-001-v1")
        # 12-03 一版即 M09 GV-1 本体；原始状态如实 NOT_EVALUABLE/WITHHELD
        self.assertEqual("d0b7a2542a6b50b83d7802c789e91437b934dd381052eb00ed2bde5269fd49a5",
                         gv1.content_digest)
        self.assertEqual((_S.NOT_EVALUABLE, PublishEligibility.WITHHELD),
                         (gv1.artifact_status, gv1.digest_publish_eligibility))
        ctx = context(cutoff_at=CUTOFF + timedelta(hours=1))

        def series(refs):
            return self.service.read_historical_e1_series(HistoricalE1SeriesReadRequest(
                context=ctx, operation_channel=OperationChannel.READ_RS05_SERIES,
                mainline_id="ML-2026-001", window_start_date=date(2026, 12, 1),
                window_end_date=DAY, pinned_e1_refs_by_date=refs))

        sm1 = series(((day2, r2.pinned_version_ref), (DAY, r3.pinned_version_ref)))
        self.assertEqual(_S.COMPLETE, sm1.read_status, sm1.diagnostics)
        self.assertEqual(
            [HistoryDayRecordClass.GAP_NO_RECORD,
             HistoryDayRecordClass.GAP_SAVED_NON_EFFECTIVE_AUDIT,
             HistoryDayRecordClass.GAP_SAVED_NON_EFFECTIVE_AUDIT],
            [s.record_class for s in sm1.slices])
        self.assertEqual([None, r2.pinned_version_ref, r3.pinned_version_ref],
                         [s.pinned_version_ref for s in sm1.slices])
        self.assertTrue(all(s.daily_strength_label is None for s in sm1.slices))

        sm2 = series(None)
        self.assertEqual((_S.COMPLETE, False, ()),
                         (sm2.read_status, sm2.effective_version_conflict,
                          sm2.effective_version_conflict_dates))
        self.assertEqual(3, len(sm2.slices))

        self._save_e1(DAY, "m09-e1-20261203-ML-2026-001-v2")  # 同日第二版
        conflicted = series(None)
        self.assertEqual((_S.UNKNOWN, True, (DAY,)),
                         (conflicted.read_status, conflicted.effective_version_conflict,
                          conflicted.effective_version_conflict_dates))
        self.assertEqual([date(2026, 12, 1), day2],
                         [s.trade_date for s in conflicted.slices])
        # SM1 显式清单不受同日多版影响，仍精确读回绑定版
        self.assertEqual(_S.COMPLETE, series(
            ((day2, r2.pinned_version_ref), (DAY, r3.pinned_version_ref))).read_status)

    # -- 交接 / 聚合 ---------------------------------------------------------
    def test_handover_trusted_forged_and_aggregation(self):
        self.service.save_artifact(save_request())
        self._insert_snapshot("snap-handover-v1")
        ctx = context()
        binding = HandoverBindingExpectation(
            AssetCategory.CORE_AUTHORITATIVE, AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            "M05", "FIXED_CANDIDATE_SET", expected_trade_date=DAY)
        projection = self.service.read_pinned_asset(read_request(ctx))
        self.assertEqual(_S.COMPLETE, projection.read_status)

        def verify_pinned(result):
            return self.service.verify_pinned_handover_edge(PinnedHandoverVerifyRequest(
                ctx, OperationChannel.VERIFY_HANDOVER, "NODE-M08",
                HandoverEdgeKind.REQUIRED, None, REF, result, binding))

        edge = verify_pinned(projection)
        self.assertEqual(_V.HANDOVER_ALLOW_DEFINITIVE, edge.verdict, edge.diagnostics)
        self.assertEqual((REF, D_ORIG), (edge.echoed_ref, edge.upstream_content_digest))

        # 自构造投影（字段照抄、投影标识伪造）与篡改可信投影均拒识 + 审计落库
        for forged in (replace(projection, projection_id="forged-proj-1"),
                       replace(projection, artifact_status=_S.COMPLETE),
                       replace(projection, projection_id=None,
                               issued_by_read_port_id=None)):
            got = verify_pinned(forged)
            self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, got.verdict)
            self.assertIn("M12_PERMISSION_DENIED", got.reason_codes)
        self.assertEqual(3, self._count("m12_audit_records"))

        envelope = self.service.read_formal_history_snapshot(
            snapshot_request(ctx, snapshot_version="snap-handover-v1"))
        self.assertEqual(_S.COMPLETE, envelope.read_status)
        rs05_edge = self.service.verify_rs05_handover_edge(Rs05HandoverVerifyRequest(
            ctx, OperationChannel.VERIFY_HANDOVER, "NODE-M08",
            HandoverEdgeKind.REQUIRED, None, Rs05HandoverKind.FORMAL_HISTORY_SNAPSHOT,
            snapshot_expectation=Rs05SnapshotExpectation(
                SnapshotDomain.PRIOR_ROLE_T_MINUS_1, "snap-handover-v1", DAY,
                "T_MINUS_1_PRIOR_ANCHOR"),
            snapshot_envelope=envelope))
        self.assertEqual(_V.HANDOVER_ALLOW_DEFINITIVE, rs05_edge.verdict,
                         rs05_edge.diagnostics)

        aggregated = self.service.aggregate_whole_node_edges(WholeNodeAggregationRequest(
            ctx, OperationChannel.AGGREGATE_WHOLE_NODE, "NODE-M08", (edge, rs05_edge)))
        self.assertEqual(_V.HANDOVER_ALLOW_DEFINITIVE,
                         aggregated.whole_node_required_verdict, aggregated.diagnostics)
        self.assertEqual((None, None), (aggregated.recommended_node_status_cap,
                                        aggregated.recommended_publish_cap))
        self.assertEqual((edge, rs05_edge), aggregated.prerequisite_edge_records)

        # 篡改真边再聚合：协调器登记不命中，整节点拒识
        tampered = self.service.aggregate_whole_node_edges(WholeNodeAggregationRequest(
            ctx, OperationChannel.AGGREGATE_WHOLE_NODE, "NODE-M08",
            (replace(edge, verdict=_V.HANDOVER_REJECT_BLOCKED),)))
        self.assertEqual((_V.HANDOVER_REJECT_BLOCKED, _S.BLOCKED),
                         (tampered.whole_node_required_verdict,
                          tampered.recommended_node_status_cap))


if __name__ == "__main__":
    unittest.main()
