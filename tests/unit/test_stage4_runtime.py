"""阶段4包 E 纯面：硬门前置阻断、逐字段回读、双跑/副作用判据。

零替身：真实 DTO（包 C 构造行）、真摘要、真实 run_stage4 入口。
硬门 False 时入口连库之前阻断，故本文件零 DB；不 monkeypatch 常量。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import tempfile
from types import MappingProxyType
import unittest

from runtime import e2e_stage4_registry as REG
from runtime.e2e_stage4 import hard_gate_state, run_stage4
from runtime.e2e_stage4_adapters import (
    Stage4Bindings, Stage4Blocked, assert_payload_roundtrip, check_double_run,
    check_side_effects, cw_anchors, reused_bindings,
)
from source_adapters.market.m12_postgres import decode_typed_json, encode_typed_json
from tests.unit import test_m12_contract as _m12_fixtures


class Stage4RuntimeGateTest(unittest.TestCase):
    def test_gates_false_block_before_db_and_no_persist_bypass(self):
        state = hard_gate_state()
        self.assertFalse(state["all_formal_true"])
        self.assertEqual({False}, set(state["held_false"].values()))
        with tempfile.TemporaryDirectory() as tmp:
            for persist in (True, False):
                out = run_stage4(run_id="unit-gate",
                                 output_path=Path(tmp) / f"{persist}.json",
                                 persist_to_wr=persist)
                self.assertEqual(("BLOCKED", "NOT_ATTEMPTED", "NOT_ATTEMPTED"),
                                 (out["status"], out["cw_save_status"],
                                  out["wr_save_status"]))
                self.assertEqual({"formal_cw", "formal_m13_generate",
                                  "formal_wr", "bytes_measurement"},
                                 {x["item"] for x in out["not_run"]})
                self.assertNotIn("bindings", out)  # 零取版/零上游读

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
