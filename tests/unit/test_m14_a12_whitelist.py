"""OPEN-M14-03 冻结白名单单元测试（Tony 2026-12-28 明文冻结）。

零替身：真实 M14WorkshopAssemblyService + 真实 None 端口。PP 静态
守卫在基准读取前判定；获准白名单放行后 None 端口须在基准读取
fail-closed（AC4a），以此证明静态门已开且未自造基准。
"""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import date, datetime, timezone

from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    AssetCategory, CallerKind, ExecutionMode, SnapshotDomain,
    VerifiedCallerPrincipal, WritePortKind,
)
from core.contracts.m14 import (
    A12DomainKind, A12ExecutableValueDomainSpec, A12ParamValueType,
    ApprovedA12ParamRule, ApprovedA12ParamWhitelistPolicy,
    ApprovedRecipeDescriptor, ApprovedRecipeNodeSpec, CapabilityVersionSpec,
    DeclaredNodeRole, M14_CW_ARTIFACT_KIND_AP_R26, M14DiagnosticCode as DC,
    M14ScopeTag, M14VerifiedCallerPrincipal, NodeScopeCardinality,
    PostMarketAssemblyRequest, RecipeApprovalStatus, RecipeKind,
)
from engines.support_engine import m14_assembly
from engines.support_engine.m14_assembly import (
    A12_APPROVED_PARAM_NAME, A12_APPROVED_WHITELIST_POLICY,
    M14WorkshopAssemblyService,
)

DAY = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 16, 0, tzinfo=timezone.utc)
BASELINE_REF = ("cw:M14:AP_R26_POST_MARKET_RESULT_SET:DEFAULT_POST_MARKET:"
                "v0.1:2026-12-03:r26-20261203-v1")


def _principal() -> M14VerifiedCallerPrincipal:
    m12 = VerifiedCallerPrincipal(
        principal_id="M14", caller_kind=CallerKind.APP_WORKSHOP_RUNNER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.CW}),
        allowed_producer_modules=frozenset({"M14"}),
        allowed_artifact_kinds_by_module={
            "M14": frozenset({M14_CW_ARTIFACT_KIND_AP_R26})},
        allowed_read_asset_categories=frozenset({
            AssetCategory.CORE_AUTHORITATIVE,
            AssetCategory.APPLICATION_WORKSHOP}),
        allowed_plan_ids=frozenset(
            {"A12_PARAM_COMPARE_EXP", "DEFAULT_POST_MARKET"}),
        allowed_formal_history_domains=frozenset(SnapshotDomain))
    return M14VerifiedCallerPrincipal(
        m12_principal=m12, allowed_recipe_kinds=frozenset(RecipeKind),
        allowed_plan_ids=m12.allowed_plan_ids)


def _recipe(policy=A12_APPROVED_WHITELIST_POLICY) -> ApprovedRecipeDescriptor:
    node = ApprovedRecipeNodeSpec(
        node_id="M07_MARKET_RECOGNITION", slot_id="M07_MARKET_RECOGNITION",
        track_id="TRACK_3_THEME", producer_module="M07",
        entry_kind="MARKET_RECOGNITION_RESULT",
        artifact_kind="MARKET_RECOGNITION_RESULT",
        declared_role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
        scope_cardinality=NodeScopeCardinality.MARKET_WIDE,
        requires_verified_live_mainlines=False)
    return ApprovedRecipeDescriptor(
        plan_id="A12_PARAM_COMPARE_EXP", plan_version="v0.1",
        recipe_kind=RecipeKind.A12_PARAM_COMPARE,
        scope_tag=M14ScopeTag.A12_PARAM_COMPARE_EXPERIMENT,
        approval_status=RecipeApprovalStatus.APPROVED,
        slot_criticality_list_approved=True,
        declared_capability_versions=(
            CapabilityVersionSpec("M07", "M07-v0.1", "M07-RULES-v0.1"),),
        declared_nodes=(node,), a12_whitelist_policy=policy,
        a12_baseline_plan_id="DEFAULT_POST_MARKET",
        a12_baseline_plan_version="v0.1")


def _request(declared=A12_APPROVED_PARAM_NAME, params=None):
    return PostMarketAssemblyRequest(
        run_id="run-a12-unit", correlation_id="corr-a12-unit",
        verified_caller_principal=_principal(), declared_caller_id="M14",
        execution_mode=ExecutionMode.PRODUCTION_LOCAL, trade_date=DAY,
        cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
        purpose="A12_OPEN_M14_03_UNIT", plan_id="A12_PARAM_COMPARE_EXP",
        plan_version="v0.1", result_set_version="a12-exp-unit-v1",
        rs05_snapshot_versions=(
            (SnapshotDomain.REGISTRY_LIVE_IDENTITY, "rs05-v1"),),
        persist_to_cw=False, baseline_pinned_result_set_ref=BASELINE_REF,
        a12_declared_varied_param_name=declared,
        recipe_parameters=params if params is not None
        else {A12_APPROVED_PARAM_NAME: "PCT"})


def _run(recipe=None, request=None):
    return M14WorkshopAssemblyService().assemble_post_market_review(
        request=request or _request(),
        approved_recipe=recipe or _recipe())


class OpenM1403Whitelist(unittest.TestCase):
    def test_frozen_constant_and_whitelist_shape(self):
        self.assertIs(m14_assembly.OPEN_M14_03_A12_WHITELIST_FROZEN, True)
        self.assertIs(
            m14_assembly.A12_SCHEMA_VALIDATOR_REGISTRY_FROZEN, False)
        pol = A12_APPROVED_WHITELIST_POLICY
        self.assertTrue(pol.is_frozen)
        self.assertEqual(1, len(pol.allowed_params))
        rule = pol.allowed_params[0]
        self.assertEqual("requested_return_unit", rule.param_name)
        self.assertFalse(rule.mutates_layer_b_core_rule)
        self.assertIs(rule.value_domain.domain_kind, A12DomainKind.ENUM_SET)
        self.assertIs(rule.value_domain.value_type, A12ParamValueType.STR)
        self.assertEqual(("RATIO", "PCT"),
                         rule.value_domain.allowed_enum_values)
        self.assertTrue(m14_assembly.a12_domain_ok(rule.value_domain))

    def test_approved_whitelist_passes_pp_then_baseline_read_fails(self):
        for value in ("RATIO", "PCT"):
            resp = _run(request=_request(
                params={A12_APPROVED_PARAM_NAME: value}))
            self.assertIs(resp.assembly_status, ArtifactStatus.FAILED)
            self.assertIn(DC.M14_A12_BASELINE_READ_FAILED, resp.error_codes)
            self.assertNotIn(DC.M14_INVALID_A12_PARAM_SPEC, resp.error_codes)
            self.assertIs(resp.cw_save_status, SaveStatus.NOT_ATTEMPTED)
            self.assertIsNone(resp.result_set)
            self.assertFalse(resp.delivery_ref.m13_handoff_ready)

    def test_unfrozen_and_self_claimed_policies_blocked(self):
        cases = [
            ApprovedA12ParamWhitelistPolicy(),
            replace(A12_APPROVED_WHITELIST_POLICY, is_frozen=False),
            replace(A12_APPROVED_WHITELIST_POLICY,
                    policy_version="adversarial-v9"),
            # 扩充第二参数
            replace(A12_APPROVED_WHITELIST_POLICY, allowed_params=(
                *A12_APPROVED_WHITELIST_POLICY.allowed_params,
                ApprovedA12ParamRule(
                    "other_param",
                    A12ExecutableValueDomainSpec(
                        A12DomainKind.ENUM_SET, A12ParamValueType.STR,
                        None, ("X",))))),
            # 改值域扩枚举
            replace(A12_APPROVED_WHITELIST_POLICY, allowed_params=(
                ApprovedA12ParamRule(
                    A12_APPROVED_PARAM_NAME,
                    A12ExecutableValueDomainSpec(
                        A12DomainKind.ENUM_SET, A12ParamValueType.STR,
                        None, ("RATIO", "PCT", "BPS"))),)),
            # 核心覆写标记
            replace(A12_APPROVED_WHITELIST_POLICY, allowed_params=(
                replace(A12_APPROVED_WHITELIST_POLICY.allowed_params[0],
                        mutates_layer_b_core_rule=True),)),
        ]
        for pol in cases:
            resp = _run(recipe=_recipe(pol))
            self.assertIs(resp.assembly_status, ArtifactStatus.BLOCKED)
            self.assertIn(DC.M14_INVALID_A12_PARAM_SPEC, resp.error_codes)
            self.assertIs(resp.publish_eligibility,
                          PublishEligibility.WITHHELD)
            self.assertIsNone(resp.result_set)

    def test_declared_and_value_negatives_blocked(self):
        cases = [
            _request(declared="other_param",
                     params={"other_param": "PCT"}),
            _request(declared=A12_APPROVED_PARAM_NAME, params={}),
            _request(params={A12_APPROVED_PARAM_NAME: "BPS"}),
            _request(params={A12_APPROVED_PARAM_NAME: "pct"}),
            _request(params={A12_APPROVED_PARAM_NAME: 1}),
            _request(params={A12_APPROVED_PARAM_NAME: True}),
            _request(params={A12_APPROVED_PARAM_NAME: None}),
            _request(params={A12_APPROVED_PARAM_NAME: "PCT",
                             "bad key!": 1}),
        ]
        for req in cases:
            resp = _run(request=req)
            self.assertIs(resp.assembly_status, ArtifactStatus.BLOCKED)
            self.assertIn(DC.M14_INVALID_A12_PARAM_SPEC, resp.error_codes)

    def test_diff_pure_function_single_param(self):
        freeze = m14_assembly.freeze_parameters
        self.assertTrue(m14_assembly.a12_diff_ok(
            freeze({"requested_return_unit": "PCT", "recipe_digest": "d"}),
            {"requested_return_unit": "RATIO", "recipe_digest": "d"},
            "requested_return_unit"))
        self.assertFalse(m14_assembly.a12_diff_ok(
            freeze({"requested_return_unit": "RATIO"}),
            {"requested_return_unit": "RATIO"},
            "requested_return_unit"))
        self.assertFalse(m14_assembly.a12_diff_ok(
            freeze({"requested_return_unit": "PCT", "x": 2}),
            {"requested_return_unit": "RATIO", "x": 1},
            "requested_return_unit"))


if __name__ == "__main__":
    unittest.main()
