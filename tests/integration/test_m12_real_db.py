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

M5 审计修复 T01-T22 服务级覆盖登记（2026-12-11；「服务级」= 真实
M12Service 入口 + 真实 5434 独立 schema；纯 = 层 1 已逐格覆盖，不冒充
服务级。不能测项如实列因，零 skip 冒充、零替身、零自造冻结载荷状态）：
T01 服务正: M05 GV-01 首存三条件+重查全等; 反: 摘要/元数据错配零落盘、
  未冻结 M02; M03 GV-02 真实引擎产物服务首存测试已加但现行失败
  （生产 bug: L1 白名单缺 core.contracts.m03.MetricValue, 保存 STORE_IO）。
T02 服务全: 跨 run_id 幂等、异摘要冲突、改载荷沿用旧摘要。
T03 纯全（SA0/RC2 补集）+服务反: SAVE_FAILED 回执标准化、审计失败回执。
  不能: 服务抛异常/None/空白回执——真实存储不产生此形状, 造它须替身, 禁。
T04 服务: 三读口/交接 latest·空·LATEST 拒+审计; 不存在投影回显 None 交接拒。
  不能: 底层回显 ref_B（真库按 ref 精确查, 不可达）; 零查询存储无计数口可证。
T05 服务: PA8 放行、M09 NE/WITHHELD PASS_NOT_EVALUABLE、require_ne 缺标志
  PA4 拒、H8 自填拒、BLOCKED 投影拒。不能: NOT_PUBLISHED（保存前拒, 服务
  不可达）、COMPLETE/WITHHELD·UNKNOWN 两态·PA7 正例（无冻结生产者真实产物
  夹具, M07/M11 未冻结/未合并）——纯 48 格覆盖, 不克隆改状态冒充。
T06 服务全类: scope/member/trade_date/cutoff 偏序/因果字段缺失与错配拒。
  注: M10 E2+M09 P1 的 RC-08a V1/V2 原件链无真实夹具, 以 M09 真产物因果
  期望错配代测同一守卫。
T07 服务: save_status/publish_eligibility 置空行、M07 缺冲突字段、
  contains_same_day_t_cmd_changes 空、is_cmd_effective/record_source 缺。
  不能/疑点: is_confirmed、consumed_rc08a_pinned_version_ref 现行实现无
  普遍必备检查（后者仅载荷带同名属性且 None 时查, M09 真载荷无同名顶层
  字段）——回执列生产疑点, 不把现行放行写成期望。
T08 服务: 可选 EO2/EO4/EO5 隔离与 PROPAGATE、必选 FAILED 传播、RS05
  UNKNOWN+NE 合取封顶、聚合前置非法、伪造/跨节点/跨主体/跨关联边拒、
  并行无依赖（M09 失败请求后 M05 分支同 correlation 正常保存）。
  不能: M11 E3/M03 MA10 局部非否决原件（M11 未合并）、EO3 固定成果 UNKNOWN 边（RS05 UNKNOWN 可选边已测）、f1/f2/f3 全部混合类别原样（纯面已测归约）。
T09 服务: RW/CW/WR/OP 越权、TMP 引用、冒充、非法主体配给、跨类别读、
  CW 跨方案交接/无读类别权。不能: 已合法 CW 同名资产（CW 核验器未冻结,
  见 T19）, 以真实核心资产按 CW 读代测类别精确匹配。
T10 服务: formal intent/CMD_/FORMAL_STATE 直写拒+审计、未 CMD 生效截面拒。
  疑点: cmd_applied_at=None 而 is_cmd_effective=True 现行不查, 回执列疑点。
T11 服务: READONLY_REPLAY/A04 x RW/CW/WR/OP 全拒+审计。不能: (b) DA-05
  外部/自有凭据边界——本测试无外部 ATA 凭据且不读凭证, 归运维核查。
T12 服务全: LIVE_SCOPE ST1/ST2/ST3/不存在 ST5（+PRIOR 域 ST1-ST5 既有）。
T13 服务: 干净 A+通道 B 隔离候选、T 日污染、双龙头、合法空 vs UNKNOWN、
  LEGACY_CSV。注: LEGALLY_NO_FORMAL_ANCHOR/IDENTITY_UNKNOWN 无信封字段
  承载（records 为 Any）, 只断言 COMPLETE 合法空/UNKNOWN 分态。
T14 服务: 活跃池/观察池同股分域、池污染、M09_R1/R2·CW/AI 冒充退潮拒、
  EXITED_FORMAL_FADE 合法返回。疑点: 复合键去重现行未实现（原样返回
  记录）, 回执列疑点, 不断言去重。
T15 服务: SM1/SM2 既有+显式不存在/空清单/重复/越界、存储 I/O FAILED
  （真 rename 测试 schema 表）、序列交接 COMPLETE/SM2 UNKNOWN 部分切片、
  混填拒、期望窗口错配拒。不能: ELIGIBLE_VALID_E1 日（真实 M09 夹具产物
  为 NE/WITHHELD）、SI4 覆盖不可证（存储无标记, 服务不可达）、篡改切片
  结构违约（可信登记先拒, 纯面测 BE2）。疑点: 期望错配先落可信登记
  PERMISSION_DENIED 而非合同 BINDING 码, 回执列疑点。
T16 服务: 种子截面恒 ST4（无开关）、CSV 冒充拒、正式直写拒。不能: 种子
  导入入口本身不存在（无入口可调, 这正是守卫形状）。
T17 服务: 已存资产+证据引用仅凭本库可读、许可受限哈希+limit_note 保留。
  不能: 真断外部 ATA（M12 读口不连外部, 无可断之链）。
T18 服务: STRICT_PIT/PIT_VERIFIED/naive 读写交接拒、CURRENT_READ 全链保留。
T19 不能正测: CW 摘要核验器未冻结（OPEN-M12-05）, 双方案保存必 UNFROZEN;
  服务断言该拒识+核心资产零污染, 不冒充隔离已证。
T20 服务: AI/TEMP 三读口不可降级、原始 SQL、绕 M01、RS05 域/序列无权
  读+交接、自构造/篡改/跨主体/跨关联/跨过滤投影拒、AI 未授权交接拒 vs
  获准正例。不能: 真实 P2 CW 资产跨方案（同 T19）, 守卫在查库前拒已测。
T21 服务全: 真 PG 并发同内容/异内容（既有）。
T22 GV-01 服务四步+纯面字节/哈希; GV-02 服务首存回显 D_m03+纯回执补集。
预算门 STOP/ALERT 未真触发（见下）；M2 码分离在纯面。

未真触发项（如实登记，不造假）：预算门 STOP/ALERT——阈值是 adapter 模块常量
（磁盘 <15GiB / 库 >10GiB STOP，库 >5GiB ALERT），构造参数不可注入，且不许
造假盘 / 替身凑触发；本层只验真实实测 OK 与数字自洽，STOP/ALERT 分支未真触发。
"""

from __future__ import annotations

import itertools
import json
import os
import threading
import time
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta

from core.contracts.m12 import (
    ArtifactStatus,
    AssetCategory,
    AuthorityClass,
    CallerKind,
    CausalVersionExpectation,
    DependencyHandoverVerdict,
    ExecutionMode,
    HandoverBindingExpectation,
    HandoverEdgeKind,
    HistoricalE1SeriesReadRequest,
    HistoryDayRecordClass,
    HistorySeriesSelectMode,
    OperationChannel,
    OptionalEdgeFailPolicy,
    PinnedHandoverVerifyRequest,
    PublishEligibility,
    Rs05HandoverKind,
    Rs05HandoverVerifyRequest,
    Rs05SeriesExpectation,
    Rs05SnapshotExpectation,
    SaveStatus,
    SnapshotDomain,
    WholeNodeAggregationRequest,
    WritePortKind,
)
from engines.support_engine.m12_collaboration import (
    M12Service,
    M12StoreError,
    classify_receipt,
)
from source_adapters.market.m12_postgres import (
    DEFAULT_PGPASSFILE,
    PostgresM12Repository,
    bootstrap_m12,
)
from tests.unit.test_m12_contract import (
    CMD_AT,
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
            records=[{"record_source": "CMD_ROLE", "is_cmd_effective": True, "is_confirmed": True, "cmd_applied_at": CMD_AT,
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
        self.assertEqual(("M05", "FIXED_CANDIDATE_SET", golden_m05().candidate_set_version, D_ORIG, DAY),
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

        # M-01: 自洽篡改版本非 B-2 派生，保存边界先拒；KV3 由同键异上游引用覆盖
        rejected = self.service.save_artifact(save_request(_tampered_m05(self_consistent=True)))
        self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH", rejected.error_code)
        conflict = self.service.save_artifact(save_request(
            upstream_pinned_refs=("rs05:other-anchor",)))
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
        # H3 重算：保存成功 1 + 越权保存拒识 1 = 2 条审计（非旧口径仅拒识 1）
        self.assertEqual((1, 2, 1), (self._count("m12_assets"),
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
        # M-01 后 M05 同键异内容在核验层拒识；并发 KV3 用同键异上游引用
        results = self._concurrent_saves(
            [save_request(), save_request(upstream_pinned_refs=("rs05:other-anchor",))])
        saved = [r for r in results if r.save_status is SaveStatus.SAVED]
        failed = [r for r in results if r.save_status is SaveStatus.SAVE_FAILED]
        self.assertEqual((1, 1), (len(saved), len(failed)))
        self.assertEqual("M12_VERSION_CONFLICT", failed[0].error_code)
        self.assertIsNone(failed[0].pinned_version_ref)
        self.assertEqual(D_ORIG, saved[0].echoed_content_digest)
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
            {"record_source": "LEGACY_CSV", "is_cmd_effective": True, "is_confirmed": True, "cmd_applied_at": CMD_AT,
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
        # H3 重算：保存 1 + 固定读 1 + 可信交接 1 + 伪造交接 3 = 6
        self.assertEqual(6, self._count("m12_audit_records"))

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

    # -- M5 服务级 helpers --------------------------------------------------
    def _audit_rows(self):
        return self._query(
            f'SELECT operation_channel, auth_decision, deny_reason_code '
            f'FROM "{self.schema}"."m12_audit_records" ORDER BY audit_seq')

    def _binding(self, **over):
        base = dict(expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
                    expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
                    expected_producer_module="M05",
                    expected_artifact_kind="FIXED_CANDIDATE_SET",
                    expected_trade_date=DAY)
        return HandoverBindingExpectation(**{**base, **over})

    def _verify(self, result, ctx=None, ref=REF, binding=None, node="NODE-M08",
                kind=HandoverEdgeKind.REQUIRED, policy=None, service=None):
        return (service or self.service).verify_pinned_handover_edge(
            PinnedHandoverVerifyRequest(
                ctx or context(), OperationChannel.VERIFY_HANDOVER, node, kind,
                policy, ref, result, binding or self._binding()))

    def _series_req(self, refs=None, ctx=None, **over):
        base = dict(context=ctx or context(),
                    operation_channel=OperationChannel.READ_RS05_SERIES,
                    mainline_id="ML-2026-001", window_start_date=date(2026, 12, 1),
                    window_end_date=DAY, pinned_e1_refs_by_date=refs)
        return HistoricalE1SeriesReadRequest(**{**base, **over})

    def _verify_snapshot(self, envelope, version, ctx=None, node="NODE-M08",
                         kind=HandoverEdgeKind.REQUIRED, policy=None, **exp_over):
        exp = dict(snapshot_domain=SnapshotDomain.PRIOR_ROLE_T_MINUS_1,
                   requested_snapshot_version=version, expected_trade_date=DAY,
                   expected_as_of_basis="T_MINUS_1_PRIOR_ANCHOR")
        return self.service.verify_rs05_handover_edge(Rs05HandoverVerifyRequest(
            ctx or context(), OperationChannel.VERIFY_HANDOVER, node, kind, policy,
            Rs05HandoverKind.FORMAL_HISTORY_SNAPSHOT,
            snapshot_expectation=Rs05SnapshotExpectation(**{**exp, **exp_over}),
            snapshot_envelope=envelope))

    def _clone_asset(self, ref, key, **over):
        """真库持久化行测试数据：克隆已合法保存行再置缺字段/损坏（T07/L1）。

        不是替身存储——行真在测试 schema 里、经真实 repository 解码；
        仅用于保存口不可能产生的缺字段/损坏持久化形状，绝不改状态冒充
        冻结生产者产物（见文件头 T05）。
        """
        cols = [r[0] for r in self._query(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema=%s AND table_name='m12_assets' "
            "ORDER BY ordinal_position", (self.schema,))]
        row = dict(zip(cols, self._query(
            f'SELECT {", ".join(cols)} FROM "{self.schema}"."m12_assets" '
            f'WHERE pinned_version_ref=%s', (REF,))[0]))
        row.update(pinned_version_ref=ref, natural_version_key=key, **over)
        self._query(
            f'INSERT INTO "{self.schema}"."m12_assets" ({", ".join(cols)}) '
            f'VALUES ({", ".join(["%s"] * len(cols))})',
            [json.dumps(row[c], ensure_ascii=False)
             if isinstance(row[c], (dict, list)) else row[c] for c in cols])

    # -- T01/T02/T19/T17 ------------------------------------------------------
    def test_t01_mismatches_unfrozen_zero_disk_and_cross_run_idempotent(self):
        m02 = principal(principal_id="M02", allowed_producer_modules=frozenset({"M02"}),
                        allowed_artifact_kinds_by_module={"M02": frozenset({"FIXED_CANDIDATE_SET"})})
        cases = [
            (save_request(_tampered_m05(self_consistent=False)), "M12_DIGEST_PAYLOAD_MISMATCH"),
            (save_request(rule_version="X"), "M12_METADATA_PAYLOAD_MISMATCH"),
            (save_request(ctx=context(m02), producer_module="M02",
                          digest_schema_version="M02-DIGEST-v2"),
             "M12_DIGEST_VERIFIER_UNFROZEN"),
        ]
        for req, code in cases:
            with self.subTest(code=code):
                got = self.service.save_artifact(req)
                self.assertEqual((SaveStatus.SAVE_FAILED, None, None, code),
                                 (got.save_status, got.pinned_version_ref,
                                  got.echoed_content_digest, got.error_code))
        self.assertEqual(0, self._count("m12_assets"))  # 零落盘
        self.assertEqual(3, self._count("m12_audit_records"))  # H3 拒识亦审计
        self.assertEqual(SaveStatus.SAVED, self.service.save_artifact(save_request()).save_status)
        again = self.service.save_artifact(save_request(ctx=context(run_id="run-2")))
        self.assertEqual((SaveStatus.SAVED, REF, D_ORIG, True),
                         (again.save_status, again.pinned_version_ref,
                          again.echoed_content_digest, again.idempotent_reused))
        self.assertEqual(1, self._count("m12_assets"))

    def test_t19_cw_unfrozen_and_t17_evidence_limit_note(self):
        ref = replace(save_request().evidence_refs[0], snapshot_or_stable_ref=None,
                      content_hash="ab" * 32,
                      verification_limit_note="许可限制，哈希仅字节校验")
        self.assertEqual(SaveStatus.SAVED, self.service.save_artifact(
            save_request(evidence_refs=(ref,))).save_status)
        m14 = principal(principal_id="M14", caller_kind=CallerKind.APP_WORKSHOP_RUNNER,
                        allowed_write_ports=frozenset({WritePortKind.CW}),
                        allowed_producer_modules=frozenset({"M14"}),
                        allowed_artifact_kinds_by_module={"M14": frozenset({"PLAN"})})
        for plan in ("P1",):  # 双方案正测不可达：CW 核验器未冻结（文件头 T19）
            got = self.service.save_artifact(save_request(
                ctx=context(m14, plan_id=plan, plan_version="plan_v1"),
                operation_channel=OperationChannel.CW_SAVE,
                target_write_port=WritePortKind.CW,
                asset_category=AssetCategory.APPLICATION_WORKSHOP,
                authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
                producer_module="M14", artifact_kind="PLAN",
                natural_version_key="plan-20261203-v1",
                digest_schema_version="M14-DIGEST-v1",
                plan_id=plan, plan_version="plan_v1",
                upstream_pinned_refs=(REF,)))
            self.assertEqual((SaveStatus.SAVE_FAILED, "M12_DIGEST_VERIFIER_UNFROZEN"),
                             (got.save_status, got.error_code))
        readback = self.service.read_pinned_asset(read_request())
        self.assertEqual((_S.COMPLETE, golden_m05(), D_ORIG, (ref,)),
                         (readback.read_status, readback.payload_view,
                          readback.descriptor.content_digest,
                          readback.descriptor.evidence_refs))  # 核心零污染+证据保留

    # -- T04/T18 --------------------------------------------------------------
    def test_t04_t18_service_guards_and_current_read(self):
        self.service.save_artifact(save_request())
        calls = 1
        for ref in ("", "   ", "latest", "LATEST"):
            got = self.service.read_pinned_asset(read_request(pinned_version_ref=ref))
            calls += 1
            self.assertEqual(_S.BLOCKED, got.read_status)
            self.assertIn("M12_IMPLICIT_LATEST_FORBIDDEN", [d.code for d in got.diagnostics])
        for got in (self.service.read_formal_history_snapshot(
                        snapshot_request(snapshot_version="latest")),
                    self.service.read_historical_e1_series(
                        self._series_req(((DAY, "latest"),)))):
            calls += 1
            self.assertEqual(_S.BLOCKED, got.read_status)
            self.assertIn("M12_IMPLICIT_LATEST_FORBIDDEN", [d.code for d in got.diagnostics])
        projection = self.service.read_pinned_asset(read_request()); calls += 1
        self.assertEqual("CURRENT_READ", projection.descriptor.read_semantics)
        edge = self._verify(projection, ref="latest"); calls += 1
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, edge.verdict)
        self.assertIn("M12_IMPLICIT_LATEST_FORBIDDEN", edge.reason_codes)
        naive = datetime(2026, 12, 3, 16, 0)
        for ctx, code in ((context(read_semantics="STRICT_PIT"), "M12_INVALID_READ_SEMANTICS"),
                          (context(read_semantics="PIT_VERIFIED"), "M12_INVALID_READ_SEMANTICS"),
                          (context(cutoff_at=naive), "M12_INVALID_CUTOFF")):
            got = self.service.read_pinned_asset(read_request(ctx)); calls += 1
            self.assertEqual(_S.BLOCKED, got.read_status)
            self.assertIn(code, [d.code for d in got.diagnostics])
            edge = self._verify(projection, ctx=ctx); calls += 1
            self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, edge.verdict)
        for req, code in ((save_request(read_semantics="STRICT_PIT"), "M12_INVALID_READ_SEMANTICS"),
                          (save_request(cutoff_at=naive), "M12_INVALID_CUTOFF")):
            got = self.service.save_artifact(req); calls += 1
            self.assertEqual((SaveStatus.SAVE_FAILED, code), (got.save_status, got.error_code))
        self.assertEqual(1, self._count("m12_assets"))
        self.assertEqual(calls, self._count("m12_audit_records"))  # 每次恰一条

    # -- T05/T06/T07 ----------------------------------------------------------
    def test_t05_t06_handover_service(self):
        ctx = context(cutoff_at=CUTOFF + timedelta(hours=1))
        self.service.save_artifact(save_request())
        projection = self.service.read_pinned_asset(read_request(ctx))
        self.assertEqual(_V.HANDOVER_ALLOW_DEFINITIVE,
                         self._verify(projection, ctx=ctx).verdict)
        bad_bindings = [
            self._binding(expected_scope_version="s2"),
            self._binding(expected_member_root_ids=("1",)),
            self._binding(expected_trade_date=date(2026, 12, 2)),
            self._binding(causal_expectations=(CausalVersionExpectation(
                "consumed_rc08a_pinned_version_ref", "m12:V2"),)),
        ]
        for binding in bad_bindings:
            edge = self._verify(projection, ctx=ctx, binding=binding)
            self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, edge.verdict)
            self.assertIn("M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH", edge.reason_codes)
        early = context(cutoff_at=CUTOFF - timedelta(hours=1))
        # cutoff 偏序：投影绑定 correlation/主体不变，仅下游 cutoff 更早
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED,
                         self._verify(projection, ctx=early).verdict)
        edge = self._verify(projection, ctx=ctx, binding=self._binding(
            require_authoritative_coexisting_ne_flag=True))  # M05 无 NE 标志 -> PA4
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, edge.verdict)
        edge = self._verify(projection, ctx=ctx, binding=self._binding(
            consumer_allows_coexisting_ne_withheld_observe=True))  # H8 自填
        self.assertEqual((_V.HANDOVER_REJECT_BLOCKED, ("M12_PERMISSION_DENIED",)),
                         (edge.verdict, edge.reason_codes))
        missing = self.service.read_pinned_asset(
            read_request(ctx, pinned_version_ref="m12:absent"))
        edge = self._verify(missing, ctx=ctx, ref="m12:absent")
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, edge.verdict)
        self.assertIn("M12_HANDOVER_ECHO_OR_SAVE_INVALID", edge.reason_codes)
        # 真实 M09 NE/WITHHELD 产物：PA5 直通 + 因果期望错配拒
        _, r9 = self._save_e1(DAY, "m09-e1-20261203-ML-2026-001-v1")
        p9 = self.service.read_pinned_asset(read_request(
            ctx, pinned_version_ref=r9.pinned_version_ref,
            expected_producer_module="M09", expected_artifact_kind="E1_SINGLE_CYCLE"))
        self.assertEqual(_S.COMPLETE, p9.read_status, p9.diagnostics)
        b9 = self._binding(expected_producer_module="M09",
                           expected_artifact_kind="E1_SINGLE_CYCLE")
        edge = self._verify(p9, ctx=ctx, ref=r9.pinned_version_ref, binding=b9)
        self.assertEqual((_V.HANDOVER_PASS_NOT_EVALUABLE, True),
                         (edge.verdict, edge.coexisting_ne_present))
        edge = self._verify(p9, ctx=ctx, ref=r9.pinned_version_ref, binding=replace(
            b9, causal_expectations=(CausalVersionExpectation(
                "consumed_rc08a_pinned_version_ref", "m12:rc08a-V2"),)))
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, edge.verdict)

    def test_t07_missing_persisted_fields_and_l1_corrupt(self):
        self.service.save_artifact(save_request())
        self._clone_asset("m12:no-save", "k1", save_status=None)
        self._clone_asset("m12:no-pub", "k2", publish_eligibility=None)
        self._clone_asset("m12:m07", "k3", producer_module="M07")
        self._clone_asset("m12:corrupt", "k4", payload_json={
            "__m12_type__": "dataclass", "module": "core.contracts.m05",
            "qualname": "Evil", "fields": {}})
        for ref, field, over in (("m12:no-save", "save_status", {}),
                                 ("m12:no-pub", "publish_eligibility", {}),
                                 ("m12:m07", "has_internal_scope_conflict",
                                  {"expected_producer_module": "M07"})):
            got = self.service.read_pinned_asset(
                read_request(pinned_version_ref=ref, **over))
            self.assertEqual((_S.BLOCKED, None), (got.read_status, got.payload_view))
            self.assertIn("M12_MISSING_REQUIRED_AUTH_META", [d.code for d in got.diagnostics])
            self.assertIn(field, [d.field for d in got.diagnostics])
        corrupt = self.service.read_pinned_asset(read_request(pinned_version_ref="m12:corrupt"))
        self.assertEqual((_S.FAILED, None), (corrupt.read_status, corrupt.payload_view))
        leader = {"record_source": "CMD_ROLE", "is_cmd_effective": True, "is_confirmed": True, "cmd_applied_at": CMD_AT,
                  "mainline_id": "ML-1", "stock_id": "600001.SH",
                  "role_kind": "FORMAL_LEADER"}
        self._insert_snapshot("snap-no-contains", contains_same_day_t_cmd_changes=None)
        self._insert_snapshot("snap-no-effective",
                              records=[{k: v for k, v in leader.items()
                                        if k != "is_cmd_effective"}])
        self._insert_snapshot("snap-no-source",
                              records=[{k: v for k, v in leader.items()
                                        if k != "record_source"}])
        for version in ("snap-no-contains", "snap-no-effective", "snap-no-source"):
            got = self.service.read_formal_history_snapshot(
                snapshot_request(snapshot_version=version))
            self.assertEqual(_S.BLOCKED, got.read_status, version)
            self.assertIn("M12_MISSING_REQUIRED_AUTH_META", [d.code for d in got.diagnostics])

    # -- T08 ------------------------------------------------------------------
    def test_t08_aggregation_service(self):
        ctx = context(cutoff_at=CUTOFF + timedelta(hours=1))
        # 无依赖分支 X 失败不锁 Y（同 correlation）
        self.assertEqual(SaveStatus.SAVE_FAILED, self.service.save_artifact(
            save_request(ctx=ctx, rule_version="X")).save_status)
        self.assertEqual(SaveStatus.SAVED,
                         self.service.save_artifact(save_request(ctx=ctx)).save_status)
        self._clone_asset("m12:corrupt", "k4", payload_json={
            "__m12_type__": "dataclass", "module": "core.contracts.m05",
            "qualname": "Evil", "fields": {}})
        self._insert_snapshot("snap-unknown", coverage_status="UNKNOWN")
        iso = OptionalEdgeFailPolicy.ISOLATE_NON_CORE_FIELD
        prop = OptionalEdgeFailPolicy.PROPAGATE_READ_FAIL
        opt = HandoverEdgeKind.OPTIONAL
        projection = self.service.read_pinned_asset(read_request(ctx))
        definitive = self._verify(projection, ctx=ctx)
        missing = self.service.read_pinned_asset(read_request(ctx, pinned_version_ref="m12:absent"))
        eo2 = self._verify(missing, ctx=ctx, ref="m12:absent", kind=opt, policy=iso)
        eo4 = self._verify(projection, ctx=ctx, kind=opt, policy=iso,
                           binding=self._binding(expected_trade_date=date(2026, 12, 2)))
        corrupt = self.service.read_pinned_asset(read_request(ctx, pinned_version_ref="m12:corrupt"))
        failed_req = self._verify(corrupt, ctx=ctx, ref="m12:corrupt")
        self.assertEqual(_V.HANDOVER_PROPAGATE_FAILED, failed_req.verdict)
        eo5_iso = self._verify(corrupt, ctx=ctx, ref="m12:corrupt", kind=opt, policy=iso)
        eo5_prop = self._verify(corrupt, ctx=ctx, ref="m12:corrupt", kind=opt, policy=prop)
        unknown_env = self.service.read_formal_history_snapshot(
            snapshot_request(ctx, snapshot_version="snap-unknown"))
        unknown_edge = self._verify_snapshot(unknown_env, "snap-unknown", ctx=ctx)
        self.assertEqual(_V.HANDOVER_ALLOW_OBSERVE_UNKNOWN, unknown_edge.verdict)
        eo3 = self._verify_snapshot(unknown_env, "snap-unknown", ctx=ctx, kind=opt, policy=iso)

        def aggregate(required, optional=(), node="NODE-M08", actx=None,
                      channel=OperationChannel.AGGREGATE_WHOLE_NODE):
            return self.service.aggregate_whole_node_edges(WholeNodeAggregationRequest(
                actx or ctx, channel, node, required, optional))

        got = aggregate((definitive,), (eo2, eo3, eo4, eo5_iso))
        self.assertEqual((_V.HANDOVER_ALLOW_DEFINITIVE, None, None, 4),
                         (got.whole_node_required_verdict, got.recommended_node_status_cap,
                          got.recommended_publish_cap, len(got.optional_slot_outcomes)))
        self.assertEqual(["NOT_PROVIDED_OR_UNPUBLISHED", "OPT_UNKNOWN",
                          "REF_REJECTED_BINDING_MISMATCH", "OPT_ISOLATED_READ_FAILED"],
                         [o for _, o in got.optional_slot_outcomes])
        got = aggregate((definitive,), (eo2, eo3, eo4, eo5_iso, eo5_prop))
        self.assertEqual((_S.FAILED, PublishEligibility.WITHHELD, 5),
                         (got.recommended_node_status_cap, got.recommended_publish_cap,
                          len(got.optional_slot_outcomes)))
        self.assertEqual(_V.HANDOVER_PROPAGATE_FAILED,
                         aggregate((failed_req,)).whole_node_required_verdict)
        # UNKNOWN 必选 + 真实 M09 NE 必选 = 原子 NE 合取封顶
        _, r9 = self._save_e1(DAY, "m09-e1-20261203-ML-2026-001-v1")
        p9 = self.service.read_pinned_asset(read_request(
            ctx, pinned_version_ref=r9.pinned_version_ref,
            expected_producer_module="M09", expected_artifact_kind="E1_SINGLE_CYCLE"))
        ne_edge = self._verify(p9, ctx=ctx, ref=r9.pinned_version_ref,
                               binding=self._binding(expected_producer_module="M09",
                                                     expected_artifact_kind="E1_SINGLE_CYCLE"))
        got = aggregate((unknown_edge, ne_edge))
        self.assertEqual((_V.HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP, True,
                          _S.UNKNOWN, PublishEligibility.WITHHELD),
                         (got.whole_node_required_verdict,
                          got.aggregated_has_coexisting_not_evaluable,
                          got.recommended_node_status_cap, got.recommended_publish_cap))
        # 前置非法 / 伪造 / 跨上下文：确定性拒识形状 + 审计
        before = self._count("m12_audit_records")
        m06 = principal(principal_id="M06")
        bad_calls = [
            lambda: aggregate((definitive,), channel=OperationChannel.READ_PINNED),
            lambda: aggregate((definitive,), node="  "),
            lambda: aggregate((eo2,)),
            lambda: aggregate((definitive,), (replace(eo2, opt_fail_policy=None),)),
            lambda: aggregate((replace(definitive, edge_id="forged-edge"),)),
            lambda: aggregate((replace(definitive, verdict=_V.HANDOVER_REJECT_BLOCKED),)),
            lambda: aggregate((definitive,), node="OTHER-NODE"),
            lambda: aggregate((definitive,), actx=context(correlation_id="corr-2",
                                                           cutoff_at=CUTOFF + timedelta(hours=1))),
            lambda: aggregate((definitive,), actx=context(m06, cutoff_at=CUTOFF + timedelta(hours=1))),
            lambda: aggregate((definitive,), actx=context(verified_caller_principal=None)),
        ]
        for call in bad_calls:
            got = call()
            self.assertEqual((_V.HANDOVER_REJECT_BLOCKED, False, _S.BLOCKED,
                              PublishEligibility.WITHHELD, (), (), ()),
                             (got.whole_node_required_verdict,
                              got.aggregated_has_coexisting_not_evaluable,
                              got.recommended_node_status_cap, got.recommended_publish_cap,
                              got.prerequisite_edge_records, got.optional_edge_records,
                              got.optional_slot_outcomes))
            self.assertTrue(got.diagnostics)
        self.assertEqual(before + len(bad_calls), self._count("m12_audit_records"))

    # -- T09/T10/T11/T16 ------------------------------------------------------
    def test_t09_t10_t11_authorization_service(self):
        m14 = principal(principal_id="M14", caller_kind=CallerKind.APP_WORKSHOP_RUNNER,
                        allowed_write_ports=frozenset({WritePortKind.CW}),
                        allowed_producer_modules=frozenset({"M14"}),
                        allowed_artifact_kinds_by_module={"M14": frozenset({"PLAN"})})
        m13 = principal(principal_id="M13", caller_kind=CallerKind.REPORT_GENERATOR,
                        allowed_write_ports=frozenset({WritePortKind.WR}),
                        allowed_producer_modules=frozenset({"M13"}),
                        allowed_artifact_kinds_by_module={"M13": frozenset({"REPORT"})})
        ai = principal(principal_id="AI1", caller_kind=CallerKind.AI_OPINION_AGENT,
                       allowed_write_ports=frozenset({WritePortKind.OP}))
        attempts = [
            save_request(ctx=context(m14)),  # M14 写 RW
            save_request(ctx=context(m14), operation_channel=OperationChannel.CW_SAVE),
            save_request(ctx=context(m13), operation_channel=OperationChannel.WR_SAVE),
            save_request(ctx=context(ai)),  # AI 直连 RW
            save_request(ctx=context(m13), operation_channel=OperationChannel.WR_SAVE,
                         target_write_port=WritePortKind.WR,
                         asset_category=AssetCategory.REPORT,
                         authority_class=AuthorityClass.REPORT_DOCUMENT,
                         producer_module="M13", artifact_kind="REPORT",
                         report_type="DAILY", template_version="t1",
                         referenced_pinned_versions=("TMP:unfixed",)),
            save_request(ctx=context(m14, caller_id="M05",
                                     caller_kind=CallerKind.CORE_PRODUCER)),
            save_request(ctx=context(principal(caller_kind=CallerKind.TEMP_EXPLORER))),
            save_request(ctx=context(principal(caller_kind=CallerKind.AUTHORIZED_READER))),
            save_request(ctx=context(principal(
                caller_kind=CallerKind.APP_WORKSHOP_RUNNER))),  # 非法配给 {RW}
            save_request(ctx=context(principal(
                execution_mode_bound=ExecutionMode.READONLY_REPLAY))),
        ]
        for req in attempts:
            got = self.service.save_artifact(req)
            self.assertEqual((SaveStatus.SAVE_FAILED, "M12_PERMISSION_DENIED"),
                             (got.save_status, got.error_code))
        for over in ({"contains_formal_state_mutation_intent": True},
                     {"artifact_kind": "CMD_LIVE"}, {"artifact_kind": "FORMAL_STATE_X"}):
            got = self.service.save_artifact(save_request(**over))
            self.assertEqual((SaveStatus.SAVE_FAILED, "M12_FORMAL_CMD_BOUNDARY_VIOLATION"),
                             (got.save_status, got.error_code))
        for mode in (ExecutionMode.READONLY_REPLAY, ExecutionMode.A04_FILE_VERIFICATION):
            ro = principal(execution_mode_bound=mode, allowed_write_ports=frozenset())
            for channel in (OperationChannel.RW_SAVE, OperationChannel.CW_SAVE,
                            OperationChannel.WR_SAVE, OperationChannel.OP_SAVE):
                got = self.service.save_artifact(save_request(
                    ctx=context(ro), operation_channel=channel))
                self.assertEqual((SaveStatus.SAVE_FAILED, "M12_READONLY_MODE_WRITE_DENIED"),
                                 (got.save_status, got.error_code), (mode, channel))
        self.assertEqual(0, self._count("m12_assets"))
        self.assertEqual(len(attempts) + 3 + 8, self._count("m12_audit_records"))
        self.assertTrue(all(r[1] == "DENIED" for r in self._audit_rows()))
        # 跨类别读 / CW 跨方案交接 / 无读类别权（真实核心资产）
        self.service.save_artifact(save_request())
        got = self.service.read_pinned_asset(read_request(
            expected_asset_category=AssetCategory.APPLICATION_WORKSHOP,
            expected_authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
            expected_plan_id="P1", expected_plan_version="plan_v1"))
        self.assertEqual(_S.BLOCKED, got.read_status)
        self.assertIn("M12_ASSET_CLASS_OR_PLAN_MISMATCH", [d.code for d in got.diagnostics])
        projection = self.service.read_pinned_asset(read_request())
        edge = self._verify(projection, binding=self._binding(
            expected_asset_category=AssetCategory.APPLICATION_WORKSHOP,
            expected_authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
            expected_plan_id="P2", expected_plan_version="plan_v2"))
        self.assertEqual((_V.HANDOVER_REJECT_BLOCKED, ("M12_PERMISSION_DENIED",)),
                         (edge.verdict, edge.reason_codes))
        no_cat = principal(allowed_read_asset_categories=frozenset())
        edge = self._verify(projection, ctx=context(no_cat))
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, edge.verdict)

    # -- T12/T13/T14/T16 ------------------------------------------------------
    def test_t12_t13_t14_t16_snapshots_service(self):
        leader = {"record_source": "CMD_ROLE", "is_cmd_effective": True, "is_confirmed": True, "cmd_applied_at": CMD_AT,
                  "mainline_id": "ML-1", "stock_id": "600001.SH",
                  "role_kind": "FORMAL_LEADER"}
        self._insert_snapshot("live-1", snapshot_domain="LIVE_SCOPE",
                              snapshot_as_of_basis="LIVE_SCOPE_EFFECTIVE")
        self._insert_snapshot("live-empty", snapshot_domain="LIVE_SCOPE",
                              snapshot_as_of_basis="LIVE_SCOPE_EFFECTIVE", records=[],
                              is_verified_legal_empty=True)
        self._insert_snapshot("live-unknown", snapshot_domain="LIVE_SCOPE",
                              snapshot_as_of_basis="LIVE_SCOPE_EFFECTIVE",
                              coverage_status="UNKNOWN")
        def live(v):
            return self.service.read_formal_history_snapshot(snapshot_request(
                snapshot_domain=SnapshotDomain.LIVE_SCOPE, snapshot_version=v,
                expected_as_of_basis=None))
        self.assertEqual((_S.COMPLETE, False), (live("live-1").read_status,
                                                live("live-1").is_verified_legal_empty))
        self.assertEqual((_S.COMPLETE, True, ()),
                         (lambda g: (g.read_status, g.is_verified_legal_empty, g.records))(live("live-empty")))
        self.assertEqual(_S.UNKNOWN, live("live-unknown").read_status)
        absent = live("live-absent")
        self.assertEqual(_S.BLOCKED, absent.read_status)
        self.assertIn("M12_RS05_SNAPSHOT_NOT_FOUND", [d.code for d in absent.diagnostics])
        # T13 干净 A + 通道 B / 双龙头 / 未生效 / 种子恒阻断
        nominated = {"record_source": "UNCONFIRMED_NOMINATED", "is_confirmed": False,
                     "mainline_id": "ML-1",
                     "stock_id": "600002.SH", "role_kind": "NOMINATED"}
        self._insert_snapshot("prior-clean", isolated_unconfirmed_candidates=[nominated],
                              candidate_channel_status="COMPLETE")
        self._insert_snapshot("prior-two", records=[leader, {**leader, "stock_id": "600002.SH"}])
        self._insert_snapshot("prior-ineffective",
                              records=[{**leader, "is_cmd_effective": False}])
        self._insert_snapshot("prior-seed", seed_provenance="R_A3_20261204_FROZEN_SEED")
        clean = self.service.read_formal_history_snapshot(
            snapshot_request(snapshot_version="prior-clean"))
        self.assertEqual((_S.COMPLETE, False, ["600001.SH"], (nominated,)),
                         (clean.read_status, clean.contains_same_day_t_cmd_changes,
                          [r["stock_id"] for r in clean.records],
                          clean.isolated_unconfirmed_candidates))
        for version, code in (("prior-two", "M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT"),
                              ("prior-ineffective", "M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT"),
                              ("prior-seed", "M12_SEED_UNVERIFIED_OR_UNAPPROVED")):
            for _ in range(2 if version == "prior-seed" else 1):  # 种子重读恒阻断
                got = self.service.read_formal_history_snapshot(
                    snapshot_request(snapshot_version=version))
                self.assertEqual((_S.BLOCKED, ()), (got.read_status, got.records))
                self.assertIn(code, [d.code for d in got.diagnostics])
        # T14 同股分域 / 池污染 / 退潮冒充与合法
        pool = {"record_source": "CMD_POOL", "is_cmd_effective": True, "is_confirmed": True, "cmd_applied_at": CMD_AT,
                "mainline_id": "ML-1", "stock_id": "600001.SH",
                "domain_type": "MAINLINE", "domain_id": "ML-1", "path_id": "STRONG"}
        for domain, version, extra in (
                ("ACTIVE_POOL_T_MINUS_1", "pool-active", {"records": [{**pool, "domain": "MAINLINE"}]}),
                ("OBSERVATION_POOL_T_MINUS_1", "pool-obs",
                 {"records": [{**pool, "domain": "INDEPENDENT_TWO_BOARD"}]}),
                ("ACTIVE_POOL_T_MINUS_1", "pool-polluted",
                 {"contains_same_day_t_cmd_changes": True})):
            self._insert_snapshot(version, snapshot_domain=domain,
                                  snapshot_as_of_basis="T_MINUS_1_POOL_BASELINE", **extra)
        def read_pool(domain, version):
            return self.service.read_formal_history_snapshot(snapshot_request(
                snapshot_domain=domain, snapshot_version=version,
                expected_as_of_basis="T_MINUS_1_POOL_BASELINE"))
        active = read_pool(SnapshotDomain.ACTIVE_POOL_T_MINUS_1, "pool-active")
        obs = read_pool(SnapshotDomain.OBSERVATION_POOL_T_MINUS_1, "pool-obs")
        self.assertEqual((["MAINLINE"], ["INDEPENDENT_TWO_BOARD"]),
                         ([r["domain"] for r in active.records],
                          [r["domain"] for r in obs.records]))
        self.assertEqual(_S.BLOCKED,
                         read_pool(SnapshotDomain.ACTIVE_POOL_T_MINUS_1, "pool-polluted").read_status)
        for i, source in enumerate(("M09_R1", "M09_R2", "CW_OPINION", "AI_OPINION")):
            self._insert_snapshot(f"fade-fake-{i}", snapshot_domain="FORMAL_FADE_CMD",
                                  snapshot_as_of_basis="CMD_EFFECTIVE",
                                  records=[{"record_source": source, "is_cmd_effective": True, "is_confirmed": True, "cmd_applied_at": CMD_AT,
                                            "mainline_id": "ML-1",
                                            "fade_status": "EXITED_FORMAL_FADE"}])
        self._insert_snapshot("fade-real", snapshot_domain="FORMAL_FADE_CMD",
                              snapshot_as_of_basis="CMD_EFFECTIVE",
                              records=[{"record_source": "CMD_FADE", "is_cmd_effective": True, "is_confirmed": True, "cmd_applied_at": CMD_AT,
                                        "mainline_id": "ML-1",
                                        "fade_status": "EXITED_FORMAL_FADE"}])
        def fade(v):
            return self.service.read_formal_history_snapshot(snapshot_request(
                snapshot_domain=SnapshotDomain.FORMAL_FADE_CMD, snapshot_version=v,
                expected_as_of_basis=None))
        for i in range(4):
            self.assertEqual(_S.BLOCKED, fade(f"fade-fake-{i}").read_status)
        real = fade("fade-real")
        self.assertEqual((_S.COMPLETE, "EXITED_FORMAL_FADE"),
                         (real.read_status, real.records[0]["fade_status"]))

    # -- T15 ------------------------------------------------------------------
    def test_t15_series_guards_handover_and_io_failed(self):
        ctx = context(cutoff_at=CUTOFF + timedelta(hours=1))
        _, r3 = self._save_e1(DAY, "m09-e1-20261203-ML-2026-001-v1")
        for refs, code in ((((DAY, "m12:absent"),), "M12_E1_SERIES_EXPLICIT_REF_INVALID"),
                           ((), "M12_E1_SERIES_EXPLICIT_REF_INVALID"),
                           (((DAY, r3.pinned_version_ref), (DAY, "m12:x")),
                            "M12_E1_SERIES_EXPLICIT_REF_INVALID"),
                           (((date(2026, 11, 30), r3.pinned_version_ref),),
                            "M12_E1_SERIES_EXPLICIT_REF_INVALID")):
            got = self.service.read_historical_e1_series(self._series_req(refs, ctx=ctx))
            self.assertEqual((_S.BLOCKED, ()), (got.read_status, got.slices))
            self.assertIn(code, [d.code for d in got.diagnostics])
        sm1_refs = ((DAY, r3.pinned_version_ref),)
        sm1 = self.service.read_historical_e1_series(self._series_req(sm1_refs, ctx=ctx))
        self.assertEqual(_S.COMPLETE, sm1.read_status)

        def verify_series(env, mode, refs, start=date(2026, 12, 1), **over):
            return self.service.verify_rs05_handover_edge(Rs05HandoverVerifyRequest(
                ctx, OperationChannel.VERIFY_HANDOVER, "NODE-M08",
                HandoverEdgeKind.REQUIRED, None, Rs05HandoverKind.HISTORICAL_E1_SERIES,
                series_expectation=Rs05SeriesExpectation(
                    "ML-2026-001", start, DAY, mode, refs),
                series_envelope=env, **over))

        self.assertEqual(_V.HANDOVER_ALLOW_DEFINITIVE, verify_series(
            sm1, HistorySeriesSelectMode.EXPLICIT_PINNED_MAP, sm1_refs).verdict)
        # 期望窗口错配必拒（现行先落可信登记码，疑点见文件头，不锁码）
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, verify_series(
            sm1, HistorySeriesSelectMode.EXPLICIT_PINNED_MAP, sm1_refs,
            start=date(2026, 12, 2)).verdict)
        mixed = verify_series(sm1, HistorySeriesSelectMode.EXPLICIT_PINNED_MAP, sm1_refs,
                              snapshot_expectation=Rs05SnapshotExpectation(
                                  SnapshotDomain.PRIOR_ROLE_T_MINUS_1, "s1", DAY))
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, mixed.verdict)
        self.assertIn("M12_INVALID_EXECUTION_CONTEXT", mixed.reason_codes)
        self._save_e1(DAY, "m09-e1-20261203-ML-2026-001-v2")
        sm2 = self.service.read_historical_e1_series(self._series_req(None, ctx=ctx))
        self.assertEqual((_S.UNKNOWN, True, (DAY,)),
                         (sm2.read_status, sm2.effective_version_conflict,
                          sm2.effective_version_conflict_dates))
        self.assertTrue(sm2.slices)  # 合法部分切片
        self.assertEqual(_V.HANDOVER_ALLOW_OBSERVE_UNKNOWN, verify_series(
            sm2, HistorySeriesSelectMode.EFFECTIVE_VERSION_RULE, None).verdict)
        # 真 I/O 故障：rename 测试 schema 资产表（审计表完好）
        self._query(f'ALTER TABLE "{self.schema}"."m12_assets" RENAME TO "m12_assets_gone"')
        try:
            self.assertEqual(_S.FAILED, self.service.read_historical_e1_series(
                self._series_req(None, ctx=ctx)).read_status)
            self.assertEqual(_S.FAILED,
                             self.service.read_pinned_asset(read_request(ctx)).read_status)
        finally:
            self._query(f'ALTER TABLE "{self.schema}"."m12_assets_gone" RENAME TO "m12_assets"')

    # -- T20 ------------------------------------------------------------------
    def test_t20_ap_r50_trusted_projection_service(self):
        self.service.save_artifact(save_request())
        self._insert_snapshot("snap-t20")
        for kind, ports in ((CallerKind.AI_OPINION_AGENT, frozenset({WritePortKind.OP})),
                            (CallerKind.TEMP_EXPLORER, frozenset())):
            p = principal(principal_id="AI1", caller_kind=kind, allowed_write_ports=ports)
            ctx = context(p)  # 请求自填 False（DTO 默认）不降级
            for got in (self.service.read_pinned_asset(read_request(ctx)),
                        self.service.read_formal_history_snapshot(
                            snapshot_request(ctx, snapshot_version="snap-t20")),
                        self.service.read_historical_e1_series(self._series_req(None, ctx=ctx))):
                self.assertEqual(_S.BLOCKED, got.read_status)
                self.assertIn("M12_ON_DEMAND_PORT_CLOSED", [d.code for d in got.diagnostics])
        got = self.service.read_pinned_asset(
            read_request(pinned_version_ref="SELECT * FROM m12_assets"))
        self.assertIn("M12_RAW_SQL_FORBIDDEN", [d.code for d in got.diagnostics])
        got = self.service.read_pinned_asset(read_request(is_on_demand_external_or_ai_query=True))
        self.assertIn("M12_BYPASS_M01_FORBIDDEN", [d.code for d in got.diagnostics])
        # 单词标识不误杀（M1 服务面）：查无此资产而非 SQL 拒
        got = self.service.read_pinned_asset(read_request(pinned_version_ref="select"))
        self.assertIn("M12_ASSET_NOT_FOUND", [d.code for d in got.diagnostics])
        no_domain = principal(allowed_formal_history_domains=frozenset())
        no_series = principal(allowed_historical_e1_series=False)
        self.assertEqual(_S.BLOCKED, self.service.read_formal_history_snapshot(
            snapshot_request(context(no_domain), snapshot_version="snap-t20")).read_status)
        self.assertEqual(_S.BLOCKED, self.service.read_historical_e1_series(
            self._series_req(None, ctx=context(no_series))).read_status)
        envelope = self.service.read_formal_history_snapshot(
            snapshot_request(snapshot_version="snap-t20"))
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, self._verify_snapshot(
            envelope, "snap-t20", ctx=context(no_domain)).verdict)
        series = self.service.read_historical_e1_series(self._series_req(None))
        edge = self.service.verify_rs05_handover_edge(Rs05HandoverVerifyRequest(
            context(no_series), OperationChannel.VERIFY_HANDOVER, "NODE-M08",
            HandoverEdgeKind.REQUIRED, None, Rs05HandoverKind.HISTORICAL_E1_SERIES,
            series_expectation=Rs05SeriesExpectation(
                "ML-2026-001", date(2026, 12, 1), DAY,
                HistorySeriesSelectMode.EFFECTIVE_VERSION_RULE, None),
            series_envelope=series))
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, edge.verdict)
        # 跨主体 / 跨关联 / 跨过滤重放
        projection = self.service.read_pinned_asset(read_request())
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, self._verify(
            projection, ctx=context(correlation_id="corr-2")).verdict)
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, self._verify(
            projection, ctx=context(principal(principal_id="M06"))).verdict)
        filtered = self.service.read_formal_history_snapshot(snapshot_request(
            snapshot_version="snap-t20", mainline_id_filter="ML-1"))
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED,
                         self._verify_snapshot(filtered, "snap-t20").verdict)
        self.assertEqual(_V.HANDOVER_ALLOW_DEFINITIVE, self._verify_snapshot(
            filtered, "snap-t20", expected_mainline_id="ML-1").verdict)
        # AI 未授权交接拒 vs 获准正例（同主体、各自可信投影）
        ai_ok = principal(principal_id="AI1", caller_kind=CallerKind.AI_OPINION_AGENT,
                          allowed_write_ports=frozenset({WritePortKind.OP}),
                          on_demand_ap_r50_authorized=True)
        ai_projection = self.service.read_pinned_asset(read_request(context(ai_ok)))
        self.assertEqual(_S.COMPLETE, ai_projection.read_status)
        self.assertEqual(_V.HANDOVER_ALLOW_DEFINITIVE,
                         self._verify(ai_projection, ctx=context(ai_ok)).verdict)
        edge = self._verify(ai_projection, ctx=context(replace(
            ai_ok, on_demand_ap_r50_authorized=False)))
        self.assertEqual((_V.HANDOVER_REJECT_BLOCKED, ("M12_ON_DEMAND_PORT_CLOSED",)),
                         (edge.verdict, edge.reason_codes))

    # -- H3 审计全覆盖 / 审计失败 ---------------------------------------------
    def test_h3_seven_entries_success_and_denied_each_one_audit(self):
        self._insert_snapshot("snap-h3")
        self.service.save_artifact(save_request())
        projection = self.service.read_pinned_asset(read_request())
        envelope = self.service.read_formal_history_snapshot(
            snapshot_request(snapshot_version="snap-h3"))
        self.service.read_historical_e1_series(self._series_req(None))
        edge = self._verify(projection)
        rs05 = self._verify_snapshot(envelope, "snap-h3")
        self.service.aggregate_whole_node_edges(WholeNodeAggregationRequest(
            context(), OperationChannel.AGGREGATE_WHOLE_NODE, "NODE-M08", (edge, rs05)))
        rows = self._audit_rows()
        self.assertEqual(7, len(rows))
        self.assertTrue(all(r[1] == "ALLOWED" and r[2] is None for r in rows), rows)
        self.service.save_artifact(save_request(artifact_kind="OTHER"))
        self.service.read_pinned_asset(read_request(pinned_version_ref="latest"))
        self.service.read_formal_history_snapshot(snapshot_request(snapshot_version="latest"))
        self.service.read_historical_e1_series(self._series_req(()))
        self._verify(replace(projection, projection_id="forged"))
        self.service.verify_rs05_handover_edge(Rs05HandoverVerifyRequest(
            context(), OperationChannel.VERIFY_HANDOVER, "NODE-M08",
            HandoverEdgeKind.REQUIRED, None, Rs05HandoverKind.FORMAL_HISTORY_SNAPSHOT,
            snapshot_expectation=Rs05SnapshotExpectation(
                SnapshotDomain.PRIOR_ROLE_T_MINUS_1, "snap-h3", DAY,
                "T_MINUS_1_PRIOR_ANCHOR"),
            snapshot_envelope=envelope,
            series_expectation=Rs05SeriesExpectation(
                "ML-1", date(2026, 12, 1), DAY,
                HistorySeriesSelectMode.EFFECTIVE_VERSION_RULE, None)))
        self.service.aggregate_whole_node_edges(WholeNodeAggregationRequest(
            context(), OperationChannel.READ_PINNED, "NODE-M08", (edge,)))
        rows = self._audit_rows()
        self.assertEqual(14, len(rows))
        self.assertTrue(all(r[1] == "DENIED" and r[2] for r in rows[7:]), rows)
        self.assertEqual([r[0] for r in rows[:7]], [r[0] for r in rows[7:]])

    def test_h3_audit_failure_save_written_and_read_fail_closed(self):
        self._query(f'ALTER TABLE "{self.schema}"."m12_audit_records" '
                    f'RENAME TO "m12_audit_gone"')
        try:
            receipt = self.service.save_artifact(save_request())
            self.assertEqual((SaveStatus.SAVE_FAILED, None, None, "M12_STORE_IO_OR_TX_FAILED"),
                             (receipt.save_status, receipt.pinned_version_ref,
                              receipt.echoed_content_digest, receipt.error_code))
            self.assertEqual(1, self._count("m12_assets"))  # 已写，绝不假装没写
            self.assertTrue(any("已由存储确认存在" in d.message
                                for d in receipt.diagnostics))
            got = self.service.read_pinned_asset(read_request())
            self.assertEqual((_S.FAILED, None, None),
                             (got.read_status, got.payload_view, got.projection_id))
            denied = self.service.read_pinned_asset(read_request(pinned_version_ref="latest"))
            self.assertEqual(_S.BLOCKED, denied.read_status)
            self.assertEqual(3, len(self.service.failed_audit_records))
            self.assertEqual((), self.service.audit_records)
        finally:
            self._query(f'ALTER TABLE "{self.schema}"."m12_audit_gone" '
                        f'RENAME TO "m12_audit_records"')
        # 恢复后同键重试走幂等（证明资产真在）
        again = self.service.save_artifact(save_request())
        self.assertEqual((SaveStatus.SAVED, True), (again.save_status, again.idempotent_reused))

    def test_h3_audit_failure_handover_and_aggregate(self):
        self.service.save_artifact(save_request())
        projection = self.service.read_pinned_asset(read_request())
        edge = self._verify(projection)
        self._query(f'ALTER TABLE "{self.schema}"."m12_audit_records" '
                    f'RENAME TO "m12_audit_gone"')
        try:
            bad_edge = self._verify(projection)
            self.assertEqual(_V.HANDOVER_PROPAGATE_FAILED, bad_edge.verdict)
            self.assertIn("M12_STORE_IO_OR_TX_FAILED", bad_edge.reason_codes)
            got = self.service.aggregate_whole_node_edges(WholeNodeAggregationRequest(
                context(), OperationChannel.AGGREGATE_WHOLE_NODE, "NODE-M08", (edge,)))
            self.assertEqual((_V.HANDOVER_REJECT_BLOCKED, ()),
                             (got.whole_node_required_verdict, got.prerequisite_edge_records))
            self.assertEqual(2, len(self.service.failed_audit_records))
        finally:
            self._query(f'ALTER TABLE "{self.schema}"."m12_audit_gone" '
                        f'RENAME TO "m12_audit_records"')
        # 审计失败的边未登记：恢复后聚合它仍拒
        got = self.service.aggregate_whole_node_edges(WholeNodeAggregationRequest(
            context(), OperationChannel.AGGREGATE_WHOLE_NODE, "NODE-M08", (bad_edge,)))
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED, got.whole_node_required_verdict)

    # -- H1/H2 服务面 / M3 / M4 / UNIQUE / TRUNCATE ----------------------------
    def test_h1_h2_service_injection_rejected(self):
        for kwargs in ({"digest_verifiers": object()}, {"verifiers": object()},
                       {"seed_authorized": True}, {"registry": object()}):
            with self.subTest(kwargs=list(kwargs)):
                with self.assertRaises(TypeError):
                    M12Service(self.repo, **kwargs)

    def test_m3_bootstrap_idempotent(self):
        schema = self.schema + "_boot"
        try:
            repo = bootstrap_m12(schema=schema)
            service = M12Service(repo)
            self.assertEqual(SaveStatus.SAVED,
                             service.save_artifact(save_request()).save_status)
            repo2 = bootstrap_m12(schema=schema)  # 幂等：不丢行、不报错
            got = M12Service(repo2).read_pinned_asset(read_request())
            self.assertEqual((_S.COMPLETE, golden_m05()), (got.read_status, got.payload_view))
        finally:
            self._query(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')

    def test_m4_registry_capacity_ttl_and_bounds(self):
        self.service.save_artifact(save_request())
        for kwargs in ({"registry_max_entries": 1025}, {"registry_max_entries": 0},
                       {"registry_max_entries": True}, {"registry_ttl_seconds": 3601},
                       {"registry_ttl_seconds": 0}, {"registry_ttl_seconds": "60"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    M12Service(self.repo, **kwargs)
        small = M12Service(self.repo, registry_max_entries=2)
        reads = [small.read_pinned_asset(read_request()) for _ in range(3)]
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED,
                         self._verify(reads[0], service=small).verdict)  # FIFO 淘汰
        self.assertEqual(_V.HANDOVER_ALLOW_DEFINITIVE,
                         self._verify(reads[2], service=small).verdict)
        brief = M12Service(self.repo, registry_ttl_seconds=0.05)
        projection = brief.read_pinned_asset(read_request())
        time.sleep(0.09)  # 真实单调时钟过期
        self.assertEqual(_V.HANDOVER_REJECT_BLOCKED,
                         self._verify(projection, service=brief).verdict)

    def test_audit_unique_and_truncate_triggers(self):
        import psycopg2

        self.service.save_artifact(save_request())
        self._insert_snapshot("snap-trunc")
        with self.assertRaises(M12StoreError):  # 同 audit_id 二次落库
            self.repo.append_audit(self.service.audit_records[0])
        for table in ("m12_assets", "m12_audit_records", "m12_formal_history_snapshots"):
            with self.subTest(table=table):
                conn = _connect()
                try:
                    with conn.cursor() as cur:
                        with self.assertRaises(psycopg2.errors.RaiseException):
                            cur.execute(f'TRUNCATE "{self.schema}"."{table}"')
                    conn.rollback()
                finally:
                    conn.close()
        self.assertEqual((1, 1, 1), (self._count("m12_assets"),
                                     self._count("m12_audit_records"),
                                     self._count("m12_formal_history_snapshots")))


    def test_t01_t22_m03_gv02_service_save_and_readback(self):
        from core.contracts.m03 import DRAFT_CONTRACT_VERSION
        from engines.market_state_engine.m03_kline_pattern import (
            evaluate_object_from_inputs)
        from tests.unit.test_m03_contract import _make_u_m03_01_fixture

        req, bundle = _make_u_m03_01_fixture(contract_version=DRAFT_CONTRACT_VERSION)
        payload = evaluate_object_from_inputs(req, bundle).result
        self.assertIsNotNone(payload)
        d_m03 = "4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399"
        self.assertEqual(d_m03, payload.content_digest)
        m03 = principal(principal_id="M03", allowed_producer_modules=frozenset({"M03"}),
                        allowed_artifact_kinds_by_module={"M03": frozenset({"M03_OBJECT_RESULT"})})
        receipt = self.service.save_artifact(save_request(
            payload, ctx=context(m03), producer_module="M03",
            artifact_kind="M03_OBJECT_RESULT",
            natural_version_key="m03-600519.SH-20261203", subject_ref=payload.object_id,
            trade_date=payload.analysis_date, cutoff_at=payload.cutoff_at,
            contract_version=payload.contract_version,
            rule_version=payload.contract_version,
            digest_schema_version="M03-DIGEST-v1",
            artifact_status=_S(payload.composite_status.value),
            digest_publish_eligibility=PublishEligibility(
                payload.digest_publish_eligibility.value),
            evidence_refs=()))
        self.assertEqual((SaveStatus.SAVED, d_m03, False),
                         (receipt.save_status, receipt.echoed_content_digest,
                          receipt.idempotent_reused), receipt.diagnostics)
        got = self.service.read_pinned_asset(read_request(
            pinned_version_ref=receipt.pinned_version_ref,
            expected_producer_module="M03", expected_artifact_kind="M03_OBJECT_RESULT"))
        self.assertEqual((_S.COMPLETE, payload), (got.read_status, got.payload_view))

    def test_r2_snapshot_gates_and_m09_nested_ref(self):
        leader = {"record_source": "CMD_ROLE", "is_cmd_effective": True,
                  "is_confirmed": True, "cmd_applied_at": CMD_AT,
                  "mainline_id": "ML-1", "stock_id": "600001.SH",
                  "role_kind": "FORMAL_LEADER"}
        self._insert_snapshot("r2-no-confirmed", records=[
            {k: v for k, v in leader.items() if k != "is_confirmed"}])
        self._insert_snapshot("r2-cand-no-confirmed",
                              isolated_unconfirmed_candidates=[{"stock_id": "N"}])
        self._insert_snapshot("r2-cmd-none",
                              records=[{**leader, "cmd_applied_at": None}])
        self._insert_snapshot("r2-cmd-sameday", records=[
            {**leader, "cmd_applied_at": "2026-12-03T09:00:00+08:00"}])
        self._insert_snapshot("r2-empty-false", records=[],
                              is_verified_legal_empty=False)
        self._insert_snapshot("r2-empty-none", records=[],
                              is_verified_legal_empty=None)
        pool = {"record_source": "CMD_POOL", "is_cmd_effective": True,
                "is_confirmed": True, "cmd_applied_at": CMD_AT,
                "stock_id": "600001.SH", "domain_type": "MAINLINE",
                "domain_id": "ML-1", "path_id": "STRONG", "mainline_id": "ML-1"}
        for version, records in (
                ("r2-pool-dedup", [pool, dict(pool),
                                   {**pool, "path_id": "TWO_BOARD"}]),
                ("r2-pool-conflict", [pool, {**pool, "admitted_trade_date": "2026-12-01"}])):
            self._insert_snapshot(
                version, snapshot_domain="ACTIVE_POOL_T_MINUS_1",
                snapshot_as_of_basis="T_MINUS_1_POOL_BASELINE", records=records)
        def read(v, **over):
            return self.service.read_formal_history_snapshot(
                snapshot_request(snapshot_version=v, **over))
        for v in ("r2-no-confirmed", "r2-cand-no-confirmed",
                  "r2-cmd-none", "r2-cmd-sameday"):
            self.assertEqual((_S.BLOCKED, ()), (read(v).read_status, read(v).records), v)
        for v in ("r2-empty-false", "r2-empty-none"):
            got = read(v)
            self.assertEqual((_S.UNKNOWN, None, ()),
                             (got.read_status, got.is_verified_legal_empty, got.records), v)
        pool_over = dict(snapshot_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
                         expected_as_of_basis="T_MINUS_1_POOL_BASELINE")
        self.assertEqual(2, len(read("r2-pool-dedup", **pool_over).records))
        self.assertEqual(_S.BLOCKED, read("r2-pool-conflict", **pool_over).read_status)
        # H1 真实 M09 E1: 嵌套引用在则普通固定读放行, 持久化置空则阻断
        payload, receipt = self._save_e1(DAY, "m09-e1-20261203-ML-2026-001-v1")
        self.assertTrue(payload.evidence_layer.m10_pre_pinned_version_ref)
        ctx = context(cutoff_at=CUTOFF + timedelta(hours=1))
        def read_e1(ref):
            return self.service.read_pinned_asset(read_request(
                ctx, pinned_version_ref=ref, expected_producer_module="M09",
                expected_artifact_kind="E1_SINGLE_CYCLE"))
        self.assertEqual(_S.COMPLETE, read_e1(receipt.pinned_version_ref).read_status)
        cols = [x[0] for x in self._query(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema=%s AND table_name='m12_assets' "
            "ORDER BY ordinal_position", (self.schema,))]
        row = dict(zip(cols, self._query(
            f'SELECT {", ".join(cols)} FROM "{self.schema}"."m12_assets" '
            "WHERE pinned_version_ref=%s", (receipt.pinned_version_ref,))[0]))
        def blank_ref(node):
            if isinstance(node, dict):
                return {k: (None if k == "m10_pre_pinned_version_ref"
                            else blank_ref(v)) for k, v in node.items()}
            return [blank_ref(v) for v in node] if isinstance(node, list) else node
        row.update(pinned_version_ref="m12:e1-no-nested-ref",
                   natural_version_key="m09-e1-no-nested",
                   payload_json=blank_ref(row["payload_json"]))
        self._query(
            f'INSERT INTO "{self.schema}"."m12_assets" ({", ".join(cols)}) '
            f'VALUES ({", ".join(["%s"] * len(cols))})',
            [json.dumps(row[c], ensure_ascii=False)
             if isinstance(row[c], (dict, list)) else row[c] for c in cols])
        got = read_e1("m12:e1-no-nested-ref")
        self.assertEqual((_S.BLOCKED, None), (got.read_status, got.payload_view))
        self.assertIn("consumed_rc08a_pinned_version_ref",
                      [d.field for d in got.diagnostics])


    def test_r3_row_authority_tz_coverage_real_db(self):
        # H2/H3 真库截面: UTC+8 归一反例/等价正例, UNKNOWN 不遮蔽冲突
        leader = {"record_source": "CMD_ROLE", "is_cmd_effective": True,
                  "is_confirmed": True, "cmd_applied_at": CMD_AT,
                  "mainline_id": "ML-1", "stock_id": "600001.SH",
                  "role_kind": "FORMAL_LEADER"}
        self._insert_snapshot("r3-cmd-tz-bad", records=[
            {**leader, "cmd_applied_at": "2026-12-02T23:30:00-05:00"}])
        self._insert_snapshot("r3-cmd-tz-ok", records=[
            {**leader, "cmd_applied_at": "2026-12-02T08:00:00+00:00"}])
        self._insert_snapshot("r3-unknown-conflict", coverage_status="UNKNOWN",
                              is_verified_legal_empty=True)
        self._insert_snapshot("r3-unknown-missing", coverage_status="UNKNOWN",
                              is_verified_legal_empty=None)
        self._insert_snapshot("r3-unknown-legal-empty", records=[],
                              coverage_status="UNKNOWN",
                              is_verified_legal_empty=True)
        def read(v):
            return self.service.read_formal_history_snapshot(
                snapshot_request(snapshot_version=v))
        self.assertEqual((_S.BLOCKED, ()), (read("r3-cmd-tz-bad").read_status,
                                            read("r3-cmd-tz-bad").records))
        self.assertEqual((_S.COMPLETE, 1), (read("r3-cmd-tz-ok").read_status,
                                            len(read("r3-cmd-tz-ok").records)))
        for v in ("r3-unknown-conflict", "r3-unknown-missing"):
            self.assertEqual(_S.BLOCKED, read(v).read_status, v)
        self.assertEqual(_S.UNKNOWN, read("r3-unknown-legal-empty").read_status)
        # H1 真实 M09 E1 正例 + 持久化篡改 entry_kind 仍被行权威阻断
        payload, receipt = self._save_e1(DAY, "m09-e1-20261203-ML-2026-001-v1")
        ctx = context(cutoff_at=CUTOFF + timedelta(hours=1))
        def read_e1(ref):
            return self.service.read_pinned_asset(read_request(
                ctx, pinned_version_ref=ref, expected_producer_module="M09",
                expected_artifact_kind="E1_SINGLE_CYCLE"))
        self.assertEqual(_S.COMPLETE, read_e1(receipt.pinned_version_ref).read_status)
        cols = [x[0] for x in self._query(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema=%s AND table_name='m12_assets' "
            "ORDER BY ordinal_position", (self.schema,))]
        row = dict(zip(cols, self._query(
            f'SELECT {", ".join(cols)} FROM "{self.schema}"."m12_assets" '
            "WHERE pinned_version_ref=%s", (receipt.pinned_version_ref,))[0]))
        def tamper(node):
            if isinstance(node, dict):
                return {k: ("E2_CROSS_COMPARISON"
                            if k == "value" and v == "E1_SINGLE_CYCLE"
                            else tamper(v)) for k, v in node.items()}
            return [tamper(v) for v in node] if isinstance(node, list) else node
        tampered = tamper(row["payload_json"])
        self.assertNotEqual(row["payload_json"], tampered)
        row.update(pinned_version_ref="m12:e1-tampered-entry",
                   natural_version_key="m09-e1-tampered", payload_json=tampered)
        self._query(
            f'INSERT INTO "{self.schema}"."m12_assets" ({", ".join(cols)}) '
            f'VALUES ({", ".join(["%s"] * len(cols))})',
            [json.dumps(row[c], ensure_ascii=False)
             if isinstance(row[c], (dict, list)) else row[c] for c in cols])
        got = read_e1("m12:e1-tampered-entry")
        self.assertEqual((_S.BLOCKED, None), (got.read_status, got.payload_view))
        self.assertIn("M12_MISSING_REQUIRED_AUTH_META",
                      [d.code for d in got.diagnostics])
        self.assertIn("entry_kind", [d.field for d in got.diagnostics])


if __name__ == "__main__":
    unittest.main()
