"""M-01 独立临时 database 真 PG 探针：B2 空/K1 实际消费 DF-07 的内容身份。

5434 只写自有独立临时 database ``e2e_stage2_m01_test_{pid}_{epoch}``
（派单明文 database 而非 schema；经 postgres 维护库 CREATE DATABASE，
现有库数据不写），按不删军规保留不 DROP，名字打印在探针输出里登记。
M07 用真实 DTO+真实引擎函数的确定性夹具（THS 未供应；反例只改一条
DF-07 事实行并同步改 content_hash），经真 M12Service+真 verifier+真 PG
保存，明文不冒充真候选链。零替身。凭据只经 PGPASSFILE，永不打印。
"""
from __future__ import annotations

from dataclasses import replace
import json
import os
import time
import unittest

from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.rs05_internal_anchor import ANCHOR_TRADE_DATE
from engines.theme_engine.m07_market_recognition import (
    build_m12_artifact_save_request, compute_content_digest,
    evaluate_market_recognition_from_inputs,
)
from runtime.e2e_stage2_common import PURPOSE
from runtime.e2e_stage2_m07 import make_m07_context
from source_adapters.market.m12_postgres import (
    DEFAULT_PGPASSFILE, PostgresM12Repository, STAGE1_SHAPE,
)
from tests.unit import test_e2e_stage2_m07 as m07_fixtures

RUN = os.environ.get("STAGE2_TEMP_DB") == "1"


def _value(v):
    return getattr(v, "value", v)


@unittest.skipUnless(RUN, "set STAGE2_TEMP_DB=1 for own-temp-database 5434 probes")
class M01TempDbProbes(unittest.TestCase):
    def test_k1_only_df07_change_saves_as_new_ref_idempotent_and_kv3(self):
        import psycopg2

        database = f"e2e_stage2_m01_test_{os.getpid()}_{int(time.time())}"
        os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
        admin = psycopg2.connect(host="127.0.0.1", port=5434, dbname="postgres",
                                 user="alphapilot")
        try:
            admin.autocommit = True
            with admin.cursor() as cur:
                cur.execute(f'CREATE DATABASE "{database}"')
        finally:
            admin.close()
        repo = PostgresM12Repository(dbname=database,
                                     schema="e2e_stage2_m01_probe",
                                     shape=STAGE1_SHAPE)
        repo.ensure_schema()
        service = M12Service(repo)

        def run(changed=False):
            req, bundle = m07_fixtures._engine_case()
            bundle = replace(bundle, ths_snapshot=None)  # THS 未供应
            if changed:
                rows = tuple(m07_fixtures.fact("300002.SZ")
                             if x.stock_id == "300002.SZ" else x
                             for x in bundle.df07_snapshot.rows)
                bundle = replace(bundle, df07_snapshot=replace(
                    bundle.df07_snapshot, rows=rows, content_hash="d" * 64))
            result = evaluate_market_recognition_from_inputs(req, bundle).result
            self.assertIsNone(result.b2_market_grade)
            k1 = result.evidence_bundle.k1_limit_up_echelon
            self.assertEqual("PARTIAL", _value(k1.status))
            self.assertEqual(1, len([x for x in result.upstream_pinned_refs
                                     if x.startswith("m01:df07:")]))
            self.assertFalse([x for x in result.upstream_pinned_refs
                              if x.startswith("m01:ths:")])
            ctx = make_m07_context(run_id=req.run_id, correlation_id="m01-probe",
                                   trade_date=ANCHOR_TRADE_DATE, purpose=PURPOSE)
            return req, ctx, result, build_m12_artifact_save_request(
                result=result, m12_context=ctx, request=req)

        req, ctx, base, base_save = run()
        _, _, changed, changed_save = run(changed=True)
        self.assertEqual((2, 3), (base.evidence_bundle.k1_limit_up_echelon.limit_up_count,
                                  base.evidence_bundle.k1_limit_up_echelon.known_limit_denom))
        self.assertEqual((1, 3), (changed.evidence_bundle.k1_limit_up_echelon.limit_up_count,
                                  changed.evidence_bundle.k1_limit_up_echelon.known_limit_denom))
        self.assertNotEqual(base.study_version, changed.study_version)
        receipts = {}
        for name, save in (("base", base_save), ("changed", changed_save)):
            receipt = service.save_artifact(save)
            self.assertEqual("SAVED", _value(receipt.save_status),
                             (name, receipt.diagnostics))
            self.assertFalse(receipt.idempotent_reused, name)
            receipts[name] = receipt
        self.assertNotEqual(receipts["base"].pinned_version_ref,
                            receipts["changed"].pinned_version_ref)

        # 同输入重跑：版本/摘要不变，M12 幂等复用同一 ref
        _, _, base2, base2_save = run()
        self.assertEqual(base.study_version, base2.study_version)
        self.assertEqual(base.content_digest, base2.content_digest)
        again = service.save_artifact(base2_save)
        self.assertEqual("SAVED", _value(again.save_status), again.diagnostics)
        self.assertTrue(again.idempotent_reused)
        self.assertEqual(receipts["base"].pinned_version_ref, again.pinned_version_ref)

        # KV3 fail-closed 不放宽：同键异元数据仍版本冲突，不覆盖
        kv3 = service.save_artifact(replace(
            base_save,
            limitations_and_open_disclosures=(
                *base_save.limitations_and_open_disclosures, "M01_KV3_PROBE")))
        self.assertNotEqual("SAVED", _value(kv3.save_status))
        self.assertEqual("M12_VERSION_CONFLICT", kv3.error_code, kv3.diagnostics)

        # 剥离 K1-only DF-07 绑定（摘要一致重算）：真 M12 verifier 拒识
        stripped = replace(base, upstream_pinned_refs=tuple(
            r for r in base.upstream_pinned_refs if not r.startswith("m01:df07:")))
        stripped = replace(stripped, content_digest=compute_content_digest(stripped))
        rejected = service.save_artifact(build_m12_artifact_save_request(
            result=stripped, m12_context=ctx, request=req))
        self.assertNotEqual("SAVED", _value(rejected.save_status))

        print("M01_TEMP_PROBE=" + json.dumps({
            "database": database, "database_dropped": False,
            "schema": "e2e_stage2_m01_probe",
            "base": {"study_version": base.study_version,
                     "digest": base.content_digest,
                     "k1": [base.evidence_bundle.k1_limit_up_echelon.limit_up_count,
                            base.evidence_bundle.k1_limit_up_echelon.known_limit_denom],
                     "ref": receipts["base"].pinned_version_ref,
                     "upstream": list(base.upstream_pinned_refs)},
            "changed_df07_row_and_hash": {
                "study_version": changed.study_version,
                "digest": changed.content_digest,
                "k1": [changed.evidence_bundle.k1_limit_up_echelon.limit_up_count,
                       changed.evidence_bundle.k1_limit_up_echelon.known_limit_denom],
                "ref": receipts["changed"].pinned_version_ref,
                "upstream": list(changed.upstream_pinned_refs)},
            "idempotent_reused": again.idempotent_reused,
            "kv3_error": kv3.error_code,
            "stripped_error": rejected.error_code,
            "fixture_chain": "M07 real DTO engine fixture; THS not supplied, "
                             "one DF-07 row + content_hash changed",
        }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
