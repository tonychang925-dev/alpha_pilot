"""阶段4包 E 纯面：硬门前置阻断、逐字段回读、双跑/副作用判据。

零替身：真实 DTO（包 C 构造行）、真摘要、真实 run_stage4 入口。
翻门后本文件只核常量与纯判据、零 DB；不 monkeypatch 常量。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import tempfile
from types import MappingProxyType
import unittest

from runtime import e2e_stage4_registry as REG
from runtime.e2e_stage4 import hard_gate_state, run_stage4
from runtime.e2e_stage4_adapters import (
    Stage4Bindings, Stage4Blocked, assert_payload_roundtrip, check_double_run,
    _section, check_side_effects, cw_anchors, reused_bindings,
)
from source_adapters.market.m12_postgres import decode_typed_json, encode_typed_json
from tests.unit import test_m12_contract as _m12_fixtures


class Stage4RuntimeGateTest(unittest.TestCase):
    def test_approved_gates_true_and_held_gates_false(self):
        state = hard_gate_state()
        self.assertTrue(state["all_formal_true"])
        self.assertEqual({True}, set(state["formal"].values()))
        self.assertEqual({False}, set(state["held_false"].values()))
        # 翻门后 run_stage4 是真实 DB 入口，单元测试不调用、不替身。

    def test_public_and_shape_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            for kw in ({"schema": "public"}, {"schema": " "},
                       {"persist_to_wr": 1}):
                with self.assertRaises(Stage4Blocked):
                    run_stage4(run_id="x", output_path=Path(tmp) / "x.json", **kw)


class Stage4RoundtripTest(unittest.TestCase):
    def test_exact_faces(self):
        tz = timezone(timedelta(hours=8))
        assert_payload_roundtrip(
            (Decimal("12.1800"), b"\x00\xff", None, True,
             datetime(2026, 12, 3, 23, 59, 59, 123456, tzinfo=tz)),
            (Decimal("12.1800"), b"\x00\xff", None, True,
             datetime(2026, 12, 3, 15, 59, 59, 123456,
                      tzinfo=timezone.utc)))
        for a, b in ((Decimal("12.1800"), Decimal("12.18")),   # 标度
                     (1, True), ((1,), [1]), (b"x", bytearray(b"x")),
                     (None, 0), ({"a": 1}, {"a": 2})):
            with self.assertRaises(AssertionError):
                assert_payload_roundtrip(a, b)

    def test_mapping_proxy_drift_only_registered_faces(self):
        cw = _m12_fixtures.TestStage4PackageC()._cw().payload_envelope
        frozen = replace(cw, recipe_parameters=MappingProxyType(
            dict(cw.recipe_parameters)))
        assert_payload_roundtrip(frozen, cw)  # recipe_parameters 唯一漂移
        with self.assertRaises(AssertionError):
            assert_payload_roundtrip(MappingProxyType({"a": 1}), {"a": 1})

    def test_cw_wr_codec_and_anchors(self):
        fixture = _m12_fixtures.TestStage4PackageC()
        cw_req, wr = fixture._cw(), fixture._wr().payload_envelope
        cw = cw_req.payload_envelope
        for payload in (cw, wr):
            decoded = decode_typed_json(json.loads(json.dumps(
                encode_typed_json(payload), ensure_ascii=False)))
            assert_payload_roundtrip(payload, decoded)
        from core.contracts.m12 import AssetDescriptor
        descriptor = AssetDescriptor(
            cw_req.asset_category, cw_req.authority_class,
            cw_req.target_write_port, "M14", REG.CW_ARTIFACT_KIND,
            cw.result_set_version, "m12:cw:root", REG.CW_SUBJECT_REF,
            cw.trade_date, cw.cutoff_at, "CURRENT_READ",
            REG.CW_CONTRACT_VERSION, REG.CW_RULE_VERSION,
            REG.CW_DIGEST_SCHEMA_VERSION, cw.content_digest,
            cw.assembly_status, cw.digest_publish_eligibility, cw.cutoff_at,
            target_scope_key="MARKET_WIDE")
        anchors = cw_anchors("m12:cw:root", descriptor, cw)
        saved = [r for r in cw.result_set_manifest if r.pinned_version_ref]
        self.assertEqual(len(saved) + 2, len(anchors))  # 根+核心+硬锚
        self.assertFalse([a for a in anchors if a.target_scope_key == "129"])
        self.assertEqual({REG.ROOT_SLOT_ID, REG.HARD_ANCHOR_SLOT_ID},
                         {a.slot_id for a in anchors} - set(REG.CORE_SLOT_IDS))
    def test_wr_readback_digests_and_section_real_dto(self):
        # 7688658331：真实 ReportDraftSavePayload 经 codec 解码成回读形，
        # 三 digest 现场重算全等，_section 恰一区块；冻结 DTO 无
        # document_model 字段，适配层只认 projected_document_model。
        from core.contracts.m13 import ReportDraftSavePayload
        from engines.support_engine.m13_report import (
            compute_content_digest, compute_full_model_digest,
            compute_pm_digest)

        wr = _m12_fixtures.TestStage4PackageC()._wr().payload_envelope
        p = decode_typed_json(json.loads(json.dumps(
            encode_typed_json(wr), ensure_ascii=False)))
        self.assertIsInstance(p, ReportDraftSavePayload)
        self.assertFalse(hasattr(p, "document_model"))
        self.assertEqual(compute_content_digest(p), p.report_content_digest)
        self.assertEqual(compute_pm_digest(p.projected_document_model),
                         p.projected_document_model_digest)
        self.assertEqual(compute_full_model_digest(p.projected_document_model),
                         p.full_document_model_digest)
        self.assertEqual(hashlib.sha256(p.final_html_bytes).hexdigest(),
                         p.html_integrity_hash)
        block = _section(p, REG.QUALITY_SLOT_ID)
        self.assertEqual("STALE_CHECK_UNKNOWN", block["stale_status"])
        with self.assertRaises(Stage4Blocked):  # 缺区块
            _section(p, "NO_SUCH_SLOT")
        model = p.projected_document_model
        duplicated = replace(p, projected_document_model=replace(
            model, sections=model.sections * 2))
        with self.assertRaises(Stage4Blocked):  # 同槽两区块
            _section(duplicated, REG.QUALITY_SLOT_ID)


class Stage4CriteriaTest(unittest.TestCase):
    def test_bindings_double_run_side_effects(self):
        b = Stage4Bindings("m02", "hard", "m08", "m05",
                           (("1", "m06-1"),), (("1", "m07-1"),),
                           REG.RS05_SNAPSHOT_VERSION)
        self.assertEqual(5, len(reused_bindings(b)))
        self.assertNotIn("hard", {r for _n, _t, r in reused_bindings(b)})
        run = {"cw_ref": "c", "cw_version": "v", "cw_digest": "d",
               "wr_ref": "w", "wr_version": "wv", "wr_digest": "wd",
               "asset_delta": 2}
        second = {**run, "asset_delta": 0, "cw_idempotent_reused": True,
                  "wr_idempotent_reused": True}
        self.assertTrue(check_double_run(run, second)["idempotent"])
        with self.assertRaises(Stage4Blocked):
            check_double_run(run, {**second, "asset_delta": 1})
        snap = lambda assets, public=0: {"row_counts": {  # noqa: E731
            "s": {"m12_assets": assets, "m12_audit_records": 3,
                  "m12_formal_history_snapshots": 1},
            "public": {"m12_assets": public, "m12_audit_records": 0,
                       "m12_formal_history_snapshots": 0}}}
        self.assertEqual(2, check_side_effects(
            snap(10), snap(12), schema="s", expected_new_assets=2)["asset_delta"])
        with self.assertRaises(Stage4Blocked):
            check_side_effects(snap(10), snap(12, public=1), schema="s",
                               expected_new_assets=2)


if __name__ == "__main__":
    unittest.main()
