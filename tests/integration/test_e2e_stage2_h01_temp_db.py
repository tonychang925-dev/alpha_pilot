"""H-01 临时 schema 真 PG 探针：DF-07/THS 哈希变即新版本（集成合同 §11）。

5434 只写自有独立临时 schema ``e2e_stage2_h01_test_{pid}_{epoch}``，不碰
正式隔离 schema/public；按不删军规本探针不 DROP 自有 schema，名字打印在
探针输出里登记，清理待 Tony/PM 裁定。M07 用真实 DTO+真实引擎函数的确定性
夹具（事实行不变、只改内容哈希），经真 M12Service+真 verifier+真 PG 保存，
明文不冒充真候选链。零替身。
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
from source_adapters.market.m12_postgres import PostgresM12Repository, STAGE1_SHAPE
from tests.unit import test_e2e_stage2_m07 as m07_fixtures

RUN = os.environ.get("STAGE2_TEMP_DB") == "1"


def _value(v):
    return getattr(v, "value", v)


@unittest.skipUnless(RUN, "set STAGE2_TEMP_DB=1 for own-temp-schema 5434 probes")
class H01TempDbProbes(unittest.TestCase):
    def test_hash_change_saves_as_new_ref_idempotent_and_kv3(self):
        schema = f"e2e_stage2_h01_test_{os.getpid()}_{int(time.time())}"
        repo = PostgresM12Repository(schema=schema, shape=STAGE1_SHAPE)
        repo.ensure_schema()
        service = M12Service(repo)

        def run(df07_hash=None, ths_hash=None):
            req, bundle = m07_fixtures._engine_case()
            if df07_hash is not None:
                bundle = replace(bundle, df07_snapshot=replace(
                    bundle.df07_snapshot, content_hash=df07_hash))
            if ths_hash is not None:
                bundle = replace(bundle, ths_snapshot=replace(
                    bundle.ths_snapshot, content_hash=ths_hash))
            result = evaluate_market_recognition_from_inputs(req, bundle).result
            self.assertIsNotNone(result.b2_market_grade)
            ctx = make_m07_context(run_id=req.run_id, correlation_id="h01-probe",
                                   trade_date=ANCHOR_TRADE_DATE, purpose=PURPOSE)
            return req, ctx, result, build_m12_artifact_save_request(
                result=result, m12_context=ctx, request=req)

        req, ctx, base, base_save = run()
        _, _, df07, df07_save = run(df07_hash="d" * 64)
        _, _, ths, ths_save = run(ths_hash="e" * 64)
        self.assertEqual(3, len({base.study_version, df07.study_version,
                                 ths.study_version}))
        receipts = {}
        for name, save in (("base", base_save), ("df07", df07_save),
                           ("ths", ths_save)):
            receipt = service.save_artifact(save)
            self.assertEqual("SAVED", _value(receipt.save_status),
                             (name, receipt.diagnostics))
            self.assertFalse(receipt.idempotent_reused, name)
            receipts[name] = receipt
        self.assertEqual(3, len({r.pinned_version_ref for r in receipts.values()}))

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
                *base_save.limitations_and_open_disclosures, "H01_KV3_PROBE")))
        self.assertNotEqual("SAVED", _value(kv3.save_status))
        self.assertEqual("M12_VERSION_CONFLICT", kv3.error_code, kv3.diagnostics)

        # 剥离 DF-07 绑定（摘要一致重算）：真 M12 verifier 拒识
        stripped = replace(base, upstream_pinned_refs=tuple(
            r for r in base.upstream_pinned_refs if not r.startswith("m01:df07:")))
        stripped = replace(stripped, content_digest=compute_content_digest(stripped))
        rejected = service.save_artifact(build_m12_artifact_save_request(
            result=stripped, m12_context=ctx, request=req))
        self.assertNotEqual("SAVED", _value(rejected.save_status))

        print("H01_TEMP_PROBE=" + json.dumps({
            "schema": schema, "schema_dropped": False,
            "base": {"study_version": base.study_version,
                     "digest": base.content_digest,
                     "ref": receipts["base"].pinned_version_ref,
                     "upstream": list(base.upstream_pinned_refs)},
            "df07_only": {"study_version": df07.study_version,
                          "digest": df07.content_digest,
                          "ref": receipts["df07"].pinned_version_ref},
            "ths_only": {"study_version": ths.study_version,
                         "digest": ths.content_digest,
                         "ref": receipts["ths"].pinned_version_ref},
            "idempotent_reused": again.idempotent_reused,
            "kv3_error": kv3.error_code,
            "stripped_error": rejected.error_code,
            "fixture_chain": "M07 real DTO engine fixture; rows unchanged, hash only",
        }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
