"""阶段4 包C-codec：typed-JSON 精确白名单与 bytes tagged 严核。

零 mock/stub/fake/替身：闭包由真实 contracts 的 init 字段注解传递重算，
往返用真实 DTO 与真 SHA-256。codec 本身不写 bytes 限长（生产限长只在
WR verifier 与登记表，待实测确认）；Any 面严核属 identity/verifier，
本包不重复。本文件不引用任何待确认枚举字面。
"""

from __future__ import annotations

import base64
import dataclasses
import enum
import hashlib
import json
import typing
import unittest
from datetime import date, datetime, timedelta, timezone

from core.contracts.m05 import SaveStatus
from core.contracts.m12 import AssetCategory, AuthorityClass, SnapshotDomain
from core.contracts.m13 import (
    ApprovalState, AssetDeliveryMode, AudienceView, DisclosureItem,
    DisclosureTier, EpistemicLayer, GenerationMode, PinnedRefDigestAnchor,
    PublishState, ReportDocumentModel, ReportDraftSavePayload,
    ReportGateStatus, ReportSectionBlock, ReportType, SectionDomain,
    StatementCategory, WrRecordNamespace,
)
from core.contracts.m14 import (
    AssemblyEdgeClass, AssemblySafetyGuardrails, CapabilityVersionSpec,
    NodeScopeCardinality, PostMarketReviewResultSet,
    SemanticHandoverEdgeProjection,
)
from engines.support_engine.m12_collaboration import M12CorruptedRecord
from source_adapters.market.m12_postgres import (
    FROZEN_TYPED_JSON_CLASSES, decode_typed_json, encode_typed_json,
)

CW_OLD = {
    ("core.contracts.m01", "Diagnostic"),
    ("core.contracts.m05", "ArtifactStatus"),
    ("core.contracts.m05", "PublishEligibility"),
}
CW_NEW = {
    ("core.contracts.m05", "SaveStatus"),
    ("core.contracts.m12", "AssetCategory"),
    ("core.contracts.m12", "AuthorityClass"),
    ("core.contracts.m12", "SnapshotDomain"),
} | {("core.contracts.m14", n) for n in (
    "AssemblyEdgeClass", "AssemblyNodeExecutionRecord",
    "AssemblySafetyGuardrails", "AuditOnlyPinnedRefEntry",
    "CapabilityVersionSpec", "DeclaredNodeRole",
    "ExplicitGapDisclosureEntry", "FormalHistoryAnchorBundle",
    "FullMarketLiveAnchorProjection", "ImplicatedAnchorVerdict",
    "ImplicatedRs05AnchorProjection", "LiveAnchorVerdict",
    "M14DiagnosticCode", "M14ScopeTag", "NodeAssemblyDisposition",
    "ParameterComparisonBindingRecord", "PinnedModuleRefEntry",
    "PostMarketReviewResultSet", "RecipeKind",
    "SemanticHandoverEdgeProjection",
)}
WR_NEW = {("core.contracts.m13", n) for n in (
    "ApprovalState", "AssetDeliveryMode", "AudienceView", "DisclosureItem",
    "DisclosureTier", "EmbeddedChartEntry", "EpistemicLayer",
    "GenerationMode", "PinnedRefDigestAnchor", "PublishState",
    "ReportDocumentModel", "ReportDraftSavePayload",
    "ReportEditAuditPayload", "ReportGateStatus", "ReportSectionBlock",
    "ReportType", "SectionDomain", "StatementCategory",
    "T3SuppressionEntry", "WrRecordNamespace",
)}


def _closure(root: type) -> set[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    stack = [root]
    while stack:
        cls = stack.pop()
        key = (cls.__module__, cls.__qualname__)
        if key in seen:
            continue
        seen.add(key)
        if not dataclasses.is_dataclass(cls):
            continue
        hints = typing.get_type_hints(cls)  # 未解析注解在此直接抛，不吞
        for f in dataclasses.fields(cls):
            if f.init:
                _walk(hints[f.name], stack)
    return seen


def _walk(t: object, stack: list) -> None:
    if isinstance(t, type):
        if t.__module__.startswith("core.contracts") and (
                dataclasses.is_dataclass(t) or issubclass(t, enum.Enum)):
            stack.append(t)
        return
    for arg in typing.get_args(t):
        _walk(arg, stack)


class WhitelistClosureTest(unittest.TestCase):
    def test_cw_closure_27_new_24(self):
        self.assertEqual(24, len(CW_NEW))
        self.assertEqual(CW_OLD | CW_NEW, _closure(PostMarketReviewResultSet))
        self.assertLessEqual(CW_OLD | CW_NEW, FROZEN_TYPED_JSON_CLASSES)

    def test_wr_closure_20_all_new(self):
        self.assertEqual(20, len(WR_NEW))
        self.assertEqual(WR_NEW, _closure(ReportDraftSavePayload))
        self.assertLessEqual(WR_NEW, FROZEN_TYPED_JSON_CLASSES)

    def test_total_288_and_no_prefix_admission(self):
        self.assertEqual(313, len(FROZEN_TYPED_JSON_CLASSES))  # 288+8+17（288 = 244 + 24 + 20；阶段5a M03 8 + M11 17）
        self.assertFalse(CW_NEW & WR_NEW)
        # 同模块但不在闭包内的真实类不因前缀放行
        self.assertNotIn(("core.contracts.m14", "NodeScopeCardinality"),
                         FROZEN_TYPED_JSON_CLASSES)
        with self.assertRaises(TypeError):
            encode_typed_json(NodeScopeCardinality.MARKET_WIDE)

    def test_dataclass_subclass_rejected(self):
        @dataclasses.dataclass(frozen=True)
        class Sub(CapabilityVersionSpec):
            pass
        with self.assertRaises(TypeError):
            encode_typed_json(Sub("M05", "c", "r"))

    def test_cw_real_dtos_and_enums_roundtrip(self):
        values = (
            SaveStatus.SAVED, AssetCategory.APPLICATION_WORKSHOP,
            AuthorityClass.WORKSHOP_APPLICATION_STUDY,
            SnapshotDomain.REGISTRY_LIVE_IDENTITY,
            CapabilityVersionSpec("M05", "M05-v0.1.2", "M05-v0.1"),
            AssemblySafetyGuardrails(),
            SemanticHandoverEdgeProjection(
                "M05_FIXED_CANDIDATES", AssemblyEdgeClass.DOMAIN_LOCAL,
                "m12:ref", "HANDOVER_ALLOW_DEFINITIVE", False, ()),
        )
        for v in values:
            got = decode_typed_json(json.loads(json.dumps(
                encode_typed_json(v), ensure_ascii=False)))
            self.assertEqual(v, got)
            self.assertIs(type(v), type(got))


def _wr_payload(html: bytes) -> ReportDraftSavePayload:
    day = date(2026, 12, 3)
    cutoff = datetime(2026, 12, 3, 23, 59, 59,
                      tzinfo=timezone(timedelta(hours=8)))
    anchor = PinnedRefDigestAnchor(
        "M05_FIXED_CANDIDATES", "MARKET_WIDE", "m12:ref",
        hashlib.sha256(b"anchor").hexdigest())
    section = ReportSectionBlock(
        SectionDomain.MARKET_OVERVIEW, "M02_MARKET_ENVIRONMENT",
        EpistemicLayer.EVIDENCE_LAYER, StatementCategory.VERIFIED_FACT,
        DisclosureTier.T1_BODY_CRITICAL, ("m12:ref",), None,
        {"count": 768, "open": "12.1800", "flag": True, "none": None,
         "rows": [{"id": "x"}]})
    model = ReportDocumentModel(
        ReportType.POST_MARKET_REVIEW, AudienceView.INTERNAL_PREVIEW, day,
        cutoff, "CURRENT_READ", (section,), (), (),
        GenerationMode.DETERMINISTIC_TEMPLATE, None, None,
        (DisclosureItem("CODE", DisclosureTier.T2_APPENDIX_GENERAL, "s",
                        "loc", "披露", ("m12:ref",)),))
    return ReportDraftSavePayload(
        wr_record_namespace=WrRecordNamespace.REPORT_DRAFT,
        report_type=ReportType.POST_MARKET_REVIEW,
        audience_view=AudienceView.INTERNAL_PREVIEW, trade_date=day,
        cutoff_at=cutoff, read_semantics="CURRENT_READ",
        report_version="pmr-test", parent_report_version_ref=None,
        report_gate_status=ReportGateStatus.PARTIAL_WITH_DISCLOSURE,
        approval_state=ApprovalState.NOT_APPROVED,
        publish_state=PublishState.NOT_PUBLISHED,
        viewing_surface_preview_banner_required=True,
        report_content_digest=hashlib.sha256(b"content").hexdigest(),
        projected_document_model_digest=hashlib.sha256(b"p").hexdigest(),
        full_document_model_digest=hashlib.sha256(b"f").hexdigest(),
        projected_document_model=model, final_html_bytes=html,
        asset_delivery_mode=AssetDeliveryMode.INLINE_ONLY,
        all_visible_content_inline_verified=True, embedded_chart_manifest=(),
        html_integrity_hash=hashlib.sha256(html).hexdigest(),
        template_id="template-x", template_version="v0.1",
        schema_version="schema-x", ap_r26_execution_ref="m12:cw",
        referenced_pinned_versions=("m12:ref",),
        referenced_pinned_version_digests=(anchor,),
        t1_disclosure_codes=(), t2_disclosure_codes=("CODE",),
        t3_suppression_manifest=(),
        generation_mode=GenerationMode.DETERMINISTIC_TEMPLATE)


class BytesCodecTest(unittest.TestCase):
    def test_exact_tagged_shape(self):
        raw = "内部预览".encode() + bytes(range(256))
        self.assertEqual(
            {"__m12_type__": "bytes",
             "base64": base64.b64encode(raw).decode("ascii"),
             "sha256": hashlib.sha256(raw).hexdigest(),
             "length": len(raw)},
            encode_typed_json(raw))

    def test_roundtrip_empty_binary_nested_and_no_codec_limit(self):
        for raw in (b"", b"A", bytes(range(256)) * 17,
                    b"x" * (8 * 1024 * 1024 + 1)):  # codec 不冻限长
            self.assertEqual(raw, decode_typed_json(encode_typed_json(raw)))
        nested = (b"a", {"k": b"b"}, [b"c"])
        self.assertEqual(nested, decode_typed_json(json.loads(json.dumps(
            encode_typed_json(nested)))))

    def test_encode_rejects_non_exact_bytes(self):
        class Sub(bytes):
            pass
        for v in (bytearray(b"a"), memoryview(b"a"), Sub(b"a")):
            with self.assertRaises(TypeError, msg=type(v).__name__):
                encode_typed_json(v)

    def test_decode_strict_rejections(self):
        good = encode_typed_json(b"A")  # base64 QQ==
        cases = {
            "extra_key": {**good, "x": 1},
            "missing_key": {k: v for k, v in good.items() if k != "length"},
            "bool_length": {**good, "length": True},
            "float_length": {**good, "length": 1.0},
            "str_length": {**good, "length": "1"},
            "length_mismatch": {**good, "length": 2},
            "negative_length": {**good, "length": -1},
            "uppercase_sha": {**good, "sha256": good["sha256"].upper()},
            "short_sha": {**good, "sha256": good["sha256"][:63]},
            "tampered_sha": {**good, "sha256": hashlib.sha256(b"B").hexdigest()},
            "sha_not_str": {**good, "sha256": 1},
            "base64_not_str": {**good, "base64": 1},
            "noncanonical_base64": {**good, "base64": "QR=="},
            "missing_padding": {**good, "base64": "QQ"},
            "whitespace": {**good, "base64": "QQ==\n"},
            "invalid_chars": {**good, "base64": "Q!== "},
            "tampered_body": {**good, "base64": base64.b64encode(b"B").decode()},
        }
        for name, data in cases.items():
            with self.assertRaises(M12CorruptedRecord, msg=name):
                decode_typed_json(data)

    def test_real_wr_payload_json_roundtrip(self):
        payload = _wr_payload("<html>内部预览</html>".encode())
        got = decode_typed_json(json.loads(json.dumps(
            encode_typed_json(payload), ensure_ascii=False)))
        self.assertEqual(payload, got)
        self.assertIs(bytes, type(got.final_html_bytes))
        self.assertEqual(hashlib.sha256(got.final_html_bytes).hexdigest(),
                         got.html_integrity_hash)


if __name__ == "__main__":
    unittest.main()
