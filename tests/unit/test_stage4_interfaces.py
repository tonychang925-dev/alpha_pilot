"""阶段4包 A：共享合同、登记与 identity 单元探针。

真实 DTO 构造行 + 真哈希 + 独立 json/hashlib 重算；零替身、零
mock/fallback。样本计数不作判据（本文件只核其未被写进生产模块）。
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    AssetCategory, AuthorityClass, CallerKind, SnapshotDomain,
    SubjectUniverseAttestation, VerifiedSubjectUniverse, WritePortKind,
)
from core.contracts.m13 import (
    ApprovalState, AssetDeliveryMode, AudienceView, DisclosureTier,
    GenerationMode, PinnedRefDigestAnchor, PublishState, ReportDocumentModel,
    ReportDraftSavePayload, ReportGateStatus, ReportType, SlotCriticality,
    SlotVerificationVerdict, WrRecordNamespace,
)
from core.contracts.m14 import (
    AssemblyNodeExecutionRecord, AuditOnlyPinnedRefEntry, DeclaredNodeRole,
    ExplicitRestrictedDisclosureRefBinding, FormalHistoryAnchorBundle,
    FullMarketLiveAnchorProjection, LiveAnchorVerdict, M14DiagnosticCode,
    NodeAssemblyDisposition, PostMarketAssemblyRequest,
    PostMarketReviewResultSet,
)
from engines.support_engine import stage4_identity as identity
from runtime import e2e_stage4_registry as registry

DAY = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 23, 59, 59,
                  tzinfo=timezone(timedelta(hours=8)))
D1, D2, D3 = ("1" * 64, "2" * 64, "3" * 64)
ROOT = Path(__file__).resolve().parents[2]


def independent_digest(plain) -> str:
    return hashlib.sha256(json.dumps(
        plain, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False).encode("utf-8")).hexdigest()


def record(**over):
    base = dict(
        node_id="M02_MARKET_ENVIRONMENT", slot_id="M02_MARKET_ENVIRONMENT",
        track_id="TRACK_1_MARKET", producer_module="M02",
        entry_kind="MARKET_ENVIRONMENT_COMPOSITE",
        target_scope_key="MARKET_WIDE",
        declared_role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
        node_status=ArtifactStatus.PARTIAL,
        node_assembly_disposition=NodeAssemblyDisposition.NODE_REUSED_PINNED_VALID,
        forward_consumable=True, rw_save_status=SaveStatus.SAVED,
        pinned_version_ref="m12:core:M02:v1",
        upstream_artifact_status=ArtifactStatus.PARTIAL,
        upstream_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        upstream_has_coexisting_not_evaluable=False,
        upstream_content_digest=D1, capability_contract_version="M02-v0.3",
        capability_rule_version="M02-v0.3")
    base.update(over)
    return AssemblyNodeExecutionRecord(**base)


def audit_entry(**over):
    base = dict(
        slot_id=registry.HARD_ANCHOR_SLOT_ID,
        node_id=registry.HARD_ANCHOR_NODE_ID, target_scope_key="000001.SZ",
        producer_module="M02", artifact_kind="EQUITY_DAILY_ANCHOR_SNAPSHOT",
        declared_role=DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY,
        node_assembly_disposition=(
            NodeAssemblyDisposition.RESTRICTED_PINNED_DISCLOSURE_AUDIT),
        pinned_version_ref="m12:core:M02:anchor", content_digest=D2)
    base.update(over)
    return AuditOnlyPinnedRefEntry(**base)


def payload(**over):
    base = dict(
        trade_date=DAY, cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
        asset_category=AssetCategory.APPLICATION_WORKSHOP,
        authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
        plan_id=registry.PLAN_ID, plan_version=registry.PLAN_VERSION,
        recipe_kind=registry.RECIPE_KIND, scope_tag=registry.SCOPE_TAG,
        result_set_version="r26-20261203-0000000000000000000000000000000000000000000000000000000000000000", parent_result_set_version_ref=None,
        capability_versions=registry.CAPABILITY_VERSIONS,
        recipe_parameters=MappingProxyType(
            {"recipe_digest": registry.RECIPE_DIGEST}),
        filter_rationale_refs=registry.FILTER_RATIONALE_REFS,
        formal_history_anchors=FormalHistoryAnchorBundle(
            full_market_live_anchor=FullMarketLiveAnchorProjection(
                snapshot_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                filter_scope="FULL_MARKET_UNFILTERED",
                requested_snapshot_version=registry.RS05_SNAPSHOT_VERSION,
                echoed_snapshot_version=registry.RS05_SNAPSHOT_VERSION,
                expected_trade_date=DAY, echoed_trade_date=DAY,
                expected_as_of_basis=None, echoed_as_of_basis="BASIS",
                cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
                read_status=ArtifactStatus.COMPLETE,
                is_verified_legal_empty=False,
                verified_live_mainline_ids=("ML-1",),
                version_and_date_binding_verified=True,
                live_anchor_verdict=LiveAnchorVerdict.VERIFIED_HAS_LIVE)),
        result_set_manifest=(record(), record(
            node_id="M06_INDUSTRY_LOGIC", slot_id="M06_INDUSTRY_LOGIC",
            target_scope_key="ROOT-SKIPPED",
            node_status=ArtifactStatus.NOT_EVALUABLE,
            node_assembly_disposition=(
                NodeAssemblyDisposition.SKIPPED_LIVE_EXISTING_AUTHORITATIVE),
            forward_consumable=False, rw_save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None, upstream_artifact_status=None,
            upstream_publish_eligibility=None,
            upstream_has_coexisting_not_evaluable=None,
            upstream_content_digest=None)),
        pinned_module_refs=(), audit_only_pinned_refs=(audit_entry(),),
        explicit_gaps_and_disclosures=(), handover_edges=(),
        assembly_status=ArtifactStatus.BLOCKED,
        has_coexisting_not_evaluable=True,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        digest_schema_version="M14-DIGEST-v1", content_digest=D3)
    base.update(over)
    return PostMarketReviewResultSet(**base)


def cw_kwargs(**over):
    base = dict(
        plan_id=registry.PLAN_ID, plan_version=registry.PLAN_VERSION,
        recipe_kind=registry.RECIPE_KIND, scope_tag=registry.SCOPE_TAG,
        trade_date=DAY, cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
        recipe_digest=registry.RECIPE_DIGEST,
        rs05_snapshot_versions=((SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                 registry.RS05_SNAPSHOT_VERSION),),
        reused_refs=(("M02_MARKET_ENVIRONMENT", "MARKET_WIDE",
                      "m12:core:M02:v1", D1),),
        restricted_disclosure_refs=((registry.HARD_ANCHOR_NODE_ID,
                                      "000001.SZ", "m12:core:M02:anchor",
                                      D2),),
        explicit_input_batches=(),
        filter_rationale_refs=registry.FILTER_RATIONALE_REFS,
        parent_result_set_version_ref=None)
    base.update(over)
    return base


class ContractShapeTest(unittest.TestCase):
    def test_minimal_enum_additions(self):
        self.assertEqual(len(DeclaredNodeRole), 4)
        self.assertEqual(len(NodeAssemblyDisposition), 21)
        self.assertEqual(len(M14DiagnosticCode), 50)
        self.assertEqual(len(SlotVerificationVerdict), 13)
        for verdict in (SlotVerificationVerdict.RESTRICTED_INTERNAL_DISCLOSURE,
                        SlotVerificationVerdict.AUTHORITATIVE_SKIPPED_LIVE_EXISTING,
                        SlotVerificationVerdict.RESTRICTED_HARD_ANCHOR_DISCLOSURE):
            self.assertIsNot(verdict, SlotVerificationVerdict.VERIFIED_OK)

    def test_restricted_never_in_recipe_or_manifest(self):
        node = registry.CORE_NODES[0]
        with self.assertRaises(ValueError):
            replace(node, declared_role=DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY)
        with self.assertRaises(ValueError):
            record(declared_role=DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY)
        with self.assertRaises(ValueError):
            record(node_assembly_disposition=(
                NodeAssemblyDisposition.RESTRICTED_PINNED_DISCLOSURE_AUDIT))
        self.assertEqual(audit_entry().declared_role,
                         DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY)
        with self.assertRaises(ValueError):  # 角色单出
            audit_entry(node_assembly_disposition=(
                NodeAssemblyDisposition.NODE_REUSED_PINNED_BLOCKED_AUDIT))
        with self.assertRaises(ValueError):  # 处置单出
            audit_entry(declared_role=DeclaredNodeRole.REQUIRED_IN_RECIPE)

    def test_request_and_attestation_dtos(self):
        binding = ExplicitRestrictedDisclosureRefBinding(
            registry.HARD_ANCHOR_NODE_ID, "000001.SZ", "m12:core:M02:anchor")
        field = PostMarketAssemblyRequest.__dataclass_fields__[
            "restricted_disclosure_refs"]
        self.assertEqual(field.default, ())
        self.assertEqual(binding.target_scope_key, "000001.SZ")
        attestation = SubjectUniverseAttestation(
            "att-1", "M14", "corr-1", "m12:core:M05:v1", D1,
            registry.PREDICATE_ID, registry.PREDICATE_VERSION,
            registry.PREDICATE_DIGEST, registry.M05_UNIVERSE_FIELD_PATH,
            D2, D3)
        verified = VerifiedSubjectUniverse(
            attestation, ("A", "B"), ("A",), ("B",))
        self.assertEqual(verified.skipped_live_existing_ids, ("B",))
        # 结果集形状不动：27 字段，请求 DTO 不进闭包面
        self.assertEqual(
            len(PostMarketReviewResultSet.__dataclass_fields__), 27)
        self.assertNotIn("restricted_disclosure_refs",
                         PostMarketReviewResultSet.__dataclass_fields__)


class RegistryTest(unittest.TestCase):
    def test_plan_and_principals(self):
        plans = {registry.M14_M12_PRINCIPAL.allowed_plan_ids,
                 registry.M14_PRINCIPAL.allowed_plan_ids,
                 registry.M13_M12_PRINCIPAL.allowed_plan_ids}
        self.assertEqual(plans, {frozenset({"DEFAULT_POST_MARKET"})})
        m14, m13 = registry.M14_M12_PRINCIPAL, registry.M13_M12_PRINCIPAL
        self.assertIs(m14.caller_kind, CallerKind.APP_WORKSHOP_RUNNER)
        self.assertEqual(m14.allowed_write_ports, frozenset({WritePortKind.CW}))
        self.assertEqual(dict(m14.allowed_artifact_kinds_by_module),
                         {"M14": frozenset({"AP_R26_POST_MARKET_RESULT_SET"})})
        self.assertIs(m13.caller_kind, CallerKind.REPORT_GENERATOR)
        self.assertEqual(dict(m13.allowed_artifact_kinds_by_module),
                         {"M13": frozenset({"M13_REPORT_DRAFT"})})
        for principal in (m14, m13):
            self.assertIs(principal.allowed_coexisting_ne_withheld_observe, False)
            self.assertIs(principal.allowed_historical_e1_series, False)
            self.assertIs(principal.on_demand_ap_r50_authorized, False)
            self.assertIs(principal.execution_mode_bound, registry.EXECUTION_MODE)
            self.assertEqual(principal.allowed_formal_history_domains,
                             frozenset({SnapshotDomain.REGISTRY_LIVE_IDENTITY}))
        outer, caller = registry.M14_PRINCIPAL, registry.M13_PRINCIPAL
        self.assertEqual((outer.delegation_policy_frozen,
                          outer.delegation_policy_version,
                          outer.delegation_authorized_modules,
                          outer.open_m14_01_alignment_frozen),
                         (False, None, frozenset(), False))
        self.assertTrue(caller.open_m13_04_policy_frozen)
        self.assertEqual(caller.open_m13_04_policy_version,
                         registry.POLICY_VERSION)
        self.assertTrue(caller.internal_preview_access_granted)
        self.assertFalse(any((caller.can_generate_client_facing,
                              caller.can_read_client_facing,
                              caller.approval_authorized,
                              caller.publish_authorized, caller.edit_scopes)))

    def test_nodes_slots_same_source_and_exclusions(self):
        self.assertEqual([e.slot_id for e in registry.SLOT_POLICY.entries],
                         list(registry.CORE_SLOT_IDS))
        for node, entry in zip(registry.CORE_NODES,
                               registry.SLOT_POLICY.entries):
            self.assertEqual((entry.producer_module, entry.artifact_kind,
                              entry.scope_cardinality),
                             (node.producer_module, node.artifact_kind,
                              node.scope_cardinality.value))
            self.assertIs(entry.criticality_when_has_live,
                          SlotCriticality.REQUIRED_CORE)
            self.assertIs(entry.criticality_when_verified_zero_live,
                          SlotCriticality.REQUIRED_CORE)
            self.assertIs(node.declared_role,
                          DeclaredNodeRole.REQUIRED_IN_RECIPE)
            self.assertFalse(node.requires_verified_live_mainlines)
            self.assertEqual(node.implicated_rs05_domains, ())
        excluded = {registry.ROOT_SLOT_ID, registry.HARD_ANCHOR_NODE_ID,
                    registry.HARD_ANCHOR_SLOT_ID,
                    registry.DRAGON_TIGER_DISCLOSURE_NODE_ID,
                    *(n for _, n, _ in registry.OPTIONAL_MODULE_DISCLOSURES)}
        self.assertFalse(excluded & set(registry.CORE_NODE_IDS))
        self.assertFalse(excluded & {e.slot_id
                                     for e in registry.SLOT_POLICY.entries})
        self.assertNotIn("M04", {n.producer_module
                                 for n in registry.CORE_NODES})
        sources = [n.subject_universe_source for n in registry.CORE_NODES
                   if n.subject_universe_source is not None]
        self.assertEqual(len(sources), 2)
        self.assertIs(sources[0], sources[1])
        self.assertIs(sources[0], registry.M05_CANDIDATE_UNIVERSE_SOURCE)
        self.assertFalse(registry.RECIPE.live_re_eval_m06_m07_enabled)
        self.assertFalse(registry.RECIPE.a12_whitelist_policy.is_frozen)

    def test_human_tier_fixed_and_template(self):
        self.assertEqual(set(registry.DIAGNOSTIC_REASON_TEXT),
                         set(M14DiagnosticCode))
        self.assertEqual(set(registry.DIAGNOSTIC_DISCLOSURE_TIER),
                         set(M14DiagnosticCode))
        self.assertTrue(all(text.strip() and text != code.value
                            for code, text
                            in registry.DIAGNOSTIC_REASON_TEXT.items()))
        for code in (M14DiagnosticCode.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE,
                     M14DiagnosticCode.M14_REUSED_PINNED_BLOCKED_AUDIT,
                     M14DiagnosticCode.M14_REUSED_PINNED_UNKNOWN_OR_NE,
                     M14DiagnosticCode.M14_RESTRICTED_PINNED_DISCLOSURE):
            self.assertIs(registry.DIAGNOSTIC_DISCLOSURE_TIER[code],
                          DisclosureTier.T1_BODY_CRITICAL)
        self.assertEqual(registry.TEMPLATE.required_disclosure_anchors,
                         registry.FIXED_DISCLOSURE_CODES)
        self.assertEqual(len(set(registry.FIXED_DISCLOSURE_CODES)),
                         len(registry.FIXED_DISCLOSURE_CODES))
        self.assertIs(registry.TEMPLATE.supported_audience_view,
                      AudienceView.INTERNAL_PREVIEW)
        self.assertIsNone(registry.HARD_ANCHOR_EXPECTATIONS["scope_version"])
        self.assertEqual(registry.HARD_ANCHOR_EXPECTATIONS["stock_id"],
                         "000001.SZ")

    def test_digests_independently_recomputed(self):
        self.assertEqual(
            hashlib.sha256(
                registry.PREDICATE_CANONICAL_TEXT.encode("utf-8")).hexdigest(),
            registry.PREDICATE_DIGEST)
        proof = registry.M05_CANDIDATE_UNIVERSE_SOURCE.field_completeness_proof
        self.assertEqual((proof.predicate_id, proof.predicate_version,
                          proof.predicate_digest),
                         (registry.PREDICATE_ID, registry.PREDICATE_VERSION,
                          registry.PREDICATE_DIGEST))
        for preimage, digest, recomputed in (
                (registry.RECIPE_PREIMAGE, registry.RECIPE_DIGEST,
                 identity.recipe_preimage(registry.RECIPE)),
                (registry.SLOT_POLICY_PREIMAGE, registry.SLOT_POLICY_DIGEST,
                 identity.slot_policy_preimage(registry.SLOT_POLICY)),
                (registry.TEMPLATE_PREIMAGE, registry.TEMPLATE_DIGEST,
                 identity.template_preimage(registry.TEMPLATE))):
            self.assertEqual(recomputed, dict(preimage))
            self.assertEqual(independent_digest(dict(preimage)), digest)
            self.assertRegex(digest, r"\A[0-9a-f]{64}\Z")
        self.assertEqual(identity.compute_recipe_digest(registry.RECIPE),
                         registry.RECIPE_DIGEST)
        self.assertEqual(identity.compute_slot_policy_digest(
            registry.SLOT_POLICY), registry.POLICY_DIGEST)
        self.assertEqual(identity.compute_template_digest(registry.TEMPLATE),
                         registry.TEMPLATE_DIGEST)

    def test_module_boundaries_and_no_sample_counts(self):
        reg = (ROOT / "runtime/e2e_stage4_registry.py").read_text("utf-8")
        ident = (ROOT / "engines/support_engine/stage4_identity.py").read_text(
            "utf-8")
        def imported(source):
            names = []
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, ast.Import):
                    names += [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names.append(node.module)
            return names
        self.assertFalse([n for n in imported(reg)
                          if n.split(".")[0] == "engines"])
        self.assertFalse([n for n in ast.parse(reg).body
                          if isinstance(n, (ast.FunctionDef, ast.ClassDef))])
        self.assertEqual(16_777_216, registry.WR_MAX_FINAL_HTML_BYTES)
        self.assertEqual(1, reg.count("16_777_216"))  # 登记表单一真源
        self.assertNotRegex(reg, r"8388608|8 \* 1024")
        self.assertFalse([n for n in imported(ident) if n.split(".")[0]
                          in ("runtime", "source_adapters")])
        for source in (reg, ident):  # 样本三数不写成判据、772 与 778 不混
            self.assertNotRegex(source, r"\b(772|778|768|2334|1537)\b")


class IdentityTest(unittest.TestCase):
    def test_canonical_form_and_rejections(self):
        same = CUTOFF.astimezone(timezone.utc)
        self.assertEqual(identity.canonical_stage4_json({"b": CUTOFF, "a": DAY}),
                         identity.canonical_stage4_json({"a": DAY, "b": same}))
        self.assertIn("2026-12-03T15:59:59.000000Z",
                      identity.canonical_stage4_json(CUTOFF))
        self.assertEqual(identity.canonical_stage4_json(
            DeclaredNodeRole.REQUIRED_IN_RECIPE), '"REQUIRED_IN_RECIPE"')
        cycle: list = []
        cycle.append(cycle)
        for bad in (1.5, b"x", Decimal("12.1800"), {1, 2}, {1: "x"},
                    record(), cycle, datetime(2026, 12, 3), bytearray(b"x")):
            with self.assertRaises((TypeError, ValueError), msg=repr(type(bad))):
                identity.canonical_stage4_json(bad)

    def test_validate_plain_any(self):
        self.assertEqual(identity.validate_plain_any(
            {"a": [1, True, None, "12.1800"], "b": (2,)},
            field_name="structured_payload"), ())
        for bad in ({"a": record()}, {"a": b"x"}, {"a": 1.5},
                    {"a": Decimal("1")}, {1: "x"},
                    {"a": DeclaredNodeRole.REQUIRED_IN_RECIPE},
                    {"a": DAY}):
            self.assertTrue(identity.validate_plain_any(
                bad, field_name="recipe_parameters"), msg=repr(bad))

    def test_cw_natural_key(self):
        version = identity.derive_result_set_version(**cw_kwargs())
        self.assertRegex(version, r"\Ar26-20261203-[0-9a-f]{64}\Z")
        self.assertEqual(version, identity.derive_result_set_version(
            **cw_kwargs()))  # 双跑全等
        self.assertEqual(version, identity.derive_result_set_version(
            **cw_kwargs(cutoff_at=CUTOFF.astimezone(timezone.utc))))
        self.assertNotIn("run_id", inspect.signature(
            identity.derive_result_set_version).parameters)
        changed = (
            cw_kwargs(reused_refs=(("M02_MARKET_ENVIRONMENT", "MARKET_WIDE",
                                    "m12:core:M02:v2", D1),)),
            cw_kwargs(restricted_disclosure_refs=(
                (registry.HARD_ANCHOR_NODE_ID, "000001.SZ",
                 "m12:core:M02:anchor", D3),)),
            cw_kwargs(parent_result_set_version_ref="r26-parent"),
            cw_kwargs(recipe_digest=D1))
        for kwargs in changed:  # 绑定变即新版（硬锚绑定含在内）
            self.assertNotEqual(
                version, identity.derive_result_set_version(**kwargs))
        preimage = identity.result_set_version_preimage(**cw_kwargs())
        self.assertEqual(preimage["explicit_input_batches"], [])
        self.assertIsNone(preimage["parent_result_set_version_ref"])
        self.assertIn('"explicit_input_batches":[]',
                      identity.canonical_stage4_json(preimage))
        self.assertIn('"parent_result_set_version_ref":null',
                      identity.canonical_stage4_json(preimage))
        two = (("B", "MARKET_WIDE", "ref-b", D2),
               ("A", "MARKET_WIDE", "ref-a", D1))
        self.assertEqual(
            identity.derive_result_set_version(**cw_kwargs(reused_refs=two)),
            identity.derive_result_set_version(
                **cw_kwargs(reused_refs=two[::-1])))
        with self.assertRaises(ValueError):  # reused/restricted 重叠
            identity.derive_result_set_version(**cw_kwargs(
                restricted_disclosure_refs=cw_kwargs()["reused_refs"]))
        with self.assertRaises(ValueError):  # 截断 digest
            identity.derive_result_set_version(
                **cw_kwargs(recipe_digest=D1[:16]))

    def test_cw_payload_recompute(self):
        self.assertEqual(identity.result_set_version_from_payload(payload()),
                         identity.derive_result_set_version(**cw_kwargs()))
        with self.assertRaises(ValueError):  # recipe_parameters 只许一键
            identity.result_set_version_from_payload(payload(
                recipe_parameters=MappingProxyType(
                    {"recipe_digest": registry.RECIPE_DIGEST, "x": 1})))
        with self.assertRaises(ValueError):  # Any 塞 DTO
            identity.result_set_version_from_payload(payload(
                recipe_parameters=MappingProxyType({"recipe_digest": record()})))
        with self.assertRaises(ValueError):  # 有 ref 无 digest 不占位
            identity.result_set_version_from_payload(payload(
                result_set_manifest=(record(upstream_content_digest=None),)))

    def test_wr_natural_key_and_payload(self):
        anchors = (
            PinnedRefDigestAnchor(registry.ROOT_SLOT_ID, "MARKET_WIDE",
                                  "m12:cw:root", D3),
            PinnedRefDigestAnchor(registry.HARD_ANCHOR_SLOT_ID, "000001.SZ",
                                  "m12:core:M02:anchor", D2))
        kwargs = dict(
            ap_r26_ref="m12:cw:root", ap_r26_digest=D3,
            template_id=registry.TEMPLATE_ID,
            template_version=registry.TEMPLATE_VERSION,
            schema_version=registry.TEMPLATE_SCHEMA_VERSION,
            template_digest=registry.TEMPLATE_DIGEST,
            policy_version=registry.POLICY_VERSION,
            audience_view=AudienceView.INTERNAL_PREVIEW,
            trade_date=DAY, cutoff_at=CUTOFF, anchors=anchors)
        version = identity.derive_report_version(**kwargs)
        self.assertRegex(version, r"\Apmr-20261203-internal-[0-9a-f]{64}\Z")
        self.assertEqual(version, identity.derive_report_version(
            **{**kwargs, "anchors": anchors[::-1],
               "cutoff_at": CUTOFF.astimezone(timezone.utc)}))
        self.assertNotEqual(version, identity.derive_report_version(
            **{**kwargs, "anchors": anchors[:1]}))
        model = ReportDocumentModel(
            ReportType.POST_MARKET_REVIEW, AudienceView.INTERNAL_PREVIEW,
            DAY, CUTOFF, "CURRENT_READ", (), (), (),
            GenerationMode.DETERMINISTIC_TEMPLATE)
        draft = ReportDraftSavePayload(
            wr_record_namespace=WrRecordNamespace.REPORT_DRAFT,
            report_type=ReportType.POST_MARKET_REVIEW,
            audience_view=AudienceView.INTERNAL_PREVIEW, trade_date=DAY,
            cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
            report_version=version, parent_report_version_ref=None,
            report_gate_status=ReportGateStatus.PARTIAL_WITH_DISCLOSURE,
            approval_state=ApprovalState.NOT_APPROVED,
            publish_state=PublishState.NOT_PUBLISHED,
            viewing_surface_preview_banner_required=True,
            report_content_digest=D1, projected_document_model_digest=D2,
            full_document_model_digest=D3, projected_document_model=model,
            final_html_bytes="<html></html>".encode("utf-8"),
            asset_delivery_mode=AssetDeliveryMode.INLINE_ONLY,
            all_visible_content_inline_verified=True,
            embedded_chart_manifest=(),
            html_integrity_hash=hashlib.sha256(
                "<html></html>".encode("utf-8")).hexdigest(),
            template_id=registry.TEMPLATE_ID,
            template_version=registry.TEMPLATE_VERSION,
            schema_version=registry.TEMPLATE_SCHEMA_VERSION,
            ap_r26_execution_ref="m12:cw:root",
            referenced_pinned_versions=tuple(
                a.pinned_version_ref for a in anchors),
            referenced_pinned_version_digests=anchors,
            t1_disclosure_codes=(), t2_disclosure_codes=(),
            t3_suppression_manifest=(),
            generation_mode=GenerationMode.DETERMINISTIC_TEMPLATE)
        self.assertEqual(identity.report_version_from_payload(
            draft, template_digest=registry.TEMPLATE_DIGEST,
            policy_version=registry.POLICY_VERSION, ap_r26_digest=D3),
            version)


if __name__ == "__main__":
    unittest.main()
