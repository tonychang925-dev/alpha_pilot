"""M14 层1 离线合同验收（Contract §6.1/§6.2+附表 A）。

逐格 166 真实可达终态（99+39+15+13）+92 don't-care 单列、21 态
NodeAssemblyDisposition（原19+阶段4两态）、全量 50 M14DiagnosticCode 1:1、GV-01..03
独立重算（本文件独立 hashlib 前镜像，不调用被测函数自证）、
M14-T01..T15（不可达正向如实标注门禁，不造假端口）。零 mock/stub/
fake/fallback/测试替身：纯分类器用真实轴值，服务层用真实 DTO 且
端口如实 None（缺失=读故障终态），不注入假上游。层2 NOT_RUN。
"""

from __future__ import annotations

import decimal
import hashlib
import itertools
import json
import unittest
from collections import Counter, OrderedDict, defaultdict, deque
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from decimal import Decimal
from enum import Enum
from types import MappingProxyType
from typing import ClassVar, NamedTuple
from uuid import UUID

from core.contracts.m05 import ArtifactStatus as AS, PublishEligibility as PE, SaveStatus
from core.contracts.m12 import (
    AssetCategory, AuthorityClass, CallerKind, ExecutionMode, SaveHandoverReceipt,
    SnapshotDomain, VerifiedCallerPrincipal, WritePortKind,
)
from core.contracts.m14 import *
from core.contracts.m14 import M14DiagnosticCode as DC, NodeAssemblyDisposition as ND
from engines.support_engine.m14_assembly import *
from runtime import e2e_stage4_registry as REG

DAY = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 16, 0, tzinfo=timezone(timedelta(hours=8)))
D1 = "826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9"

GV_RAW = (
    '{"a12_comparison_binding":null,"assembly_status":"PARTIAL","asset_category":"APPLICATION_WORKSHOP","audit_only_pinned_refs":[],"authority_class":"WORKSHOP_APPLICATION_STUDY","capability_versions":{"M03":{"contract_version":"M03-v0.1.6","rule_version":"M03-v0.1.6"},"M05":{"contract_version":"M05-v0.1.2","rule_version":"M05-v0.1"},"M09":{"contract_version":"M09-v0.1.1","rule_version":"M09-v0.1"}},"cutoff_at":"2026-12-03T08:00:00.000000Z","digest_publish_eligibility":"PUBLISHABLE_WITH_LIMITS","digest_schema_version":"M14-DIGEST-v1","explicit_gaps_and_disclosures":[{"affected_downstream_nodes":["M09_E1","M10_E1","M10_E2","M11_E1"],"gap_code":"M14_VERIFIED_ZERO_LIVE_SKIP","node_id":"M09_E1","reason_text":"全市场无过滤RS-05确证0 Live合法空日，在位主线节点按S1合法跳过","target_scope_key":"LIVE_MAINLINES_ALL"}],"filter_rationale_refs":["AP-R25a:DEFAULT_POST_MARKET_RECIPE:v1"],"formal_history_anchors":{"full_market_live_anchor":{"cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":null,"echoed_snapshot_version":"rs05-live-20261203-v1","echoed_trade_date":"2026-12-03","expected_as_of_basis":null,"expected_trade_date":"2026-12-03","filter_scope":"FULL_MARKET_UNFILTERED","is_verified_legal_empty":true,"live_anchor_verdict":"VERIFIED_ZERO_LIVE","read_semantics":"CURRENT_READ","read_status":"COMPLETE","requested_snapshot_version":"rs05-live-20261203-v1","snapshot_domain":"REGISTRY_LIVE_IDENTITY","verified_live_mainline_ids":[],"version_and_date_binding_verified":true},"implicated_rs05_anchors":[{"anchor_verdict":"ANCHOR_COMPLETE","cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":"T_MINUS_1_POOL_BASELINE","echoed_snapshot_version":"rs05-obspool-20261203-v1","echoed_trade_date":"2026-12-03","expected_as_of_basis":"T_MINUS_1_POOL_BASELINE","expected_trade_date":"2026-12-03","is_verified_legal_empty":true,"read_semantics":"CURRENT_READ","read_status":"COMPLETE","requested_snapshot_version":"rs05-obspool-20261203-v1","snapshot_domain":"OBSERVATION_POOL_T_MINUS_1","version_and_date_binding_verified":true}]},"handover_edges":[{"coexisting_ne_present":false,"consumer_node_id":"M05_CANDIDATE","edge_class":"WHOLE_NODE_PREREQUISITE","semantic_reason_codes":[],"upstream_ref_or_rs05_key":"rs05:REGISTRY_LIVE_IDENTITY:rs05-live-20261203-v1","verdict":"HANDOVER_ALLOW_DEFINITIVE"}],"has_coexisting_not_evaluable":false,"parent_result_set_version_ref":null,"pinned_module_refs":[{"artifact_kind":"M03_OBJECT_RESULT","capability_contract_version":"M03-v0.1.6","capability_rule_version":"M03-v0.1.6","content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","node_id":"M03_CAND_EQUITY","pinned_version_ref":"rw:M03:M03_OBJECT_RESULT:600519.SH:2026-12-03:v1","producer_module":"M03","scope_version":null,"slot_id":"M03_TECH","target_scope_key":"600519.SH","upstream_artifact_status":"COMPLETE","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"artifact_kind":"FIXED_CANDIDATE_SET","capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","node_id":"M05_CANDIDATE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","scope_version":"cand-v1","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","upstream_artifact_status":"PARTIAL","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE_WITH_LIMITS"}],"plan_id":"DEFAULT_POST_MARKET","plan_version":"1.0.0","read_semantics":"CURRENT_READ","recipe_kind":"DEFAULT_POST_MARKET_RECIPE","recipe_parameters":{"synthetic_app_filter_param_placeholder":"SYNTHETIC_PARAM_BASELINE"},"result_set_manifest":[{"capability_contract_version":"M03-v0.1.6","capability_rule_version":"M03-v0.1.6","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"CANDIDATE_EQUITY_TECH","forward_consumable":true,"node_assembly_disposition":"NODE_EXECUTED_VALID_SAVED","node_id":"M03_CAND_EQUITY","node_status":"COMPLETE","pinned_version_ref":"rw:M03:M03_OBJECT_RESULT:600519.SH:2026-12-03:v1","producer_module":"M03","rw_save_status":"SAVED","slot_id":"M03_TECH","target_scope_key":"600519.SH","track_id":"TRACK_3_THEME","upstream_artifact_status":"COMPLETE","upstream_content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"HOTSPOT_CANDIDATE_DISCOVERY","forward_consumable":true,"node_assembly_disposition":"NODE_EXECUTED_VALID_SAVED","node_id":"M05_CANDIDATE","node_status":"PARTIAL","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","rw_save_status":"SAVED","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","track_id":"TRACK_3_THEME","upstream_artifact_status":"PARTIAL","upstream_content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE_WITH_LIMITS"},{"capability_contract_version":"M09-v0.1.1","capability_rule_version":"M09-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":["M14_VERIFIED_ZERO_LIVE_SKIP"],"entry_kind":"M09_E1_SINGLE_MAINLINE_CYCLE","forward_consumable":false,"node_assembly_disposition":"SKIPPED_VERIFIED_ZERO_LIVE","node_id":"M09_E1","node_status":"NOT_EVALUABLE","pinned_version_ref":null,"producer_module":"M09","rw_save_status":"NOT_ATTEMPTED","slot_id":"M09_CYCLE","target_scope_key":"LIVE_MAINLINES_ALL","track_id":"TRACK_4_LIVE","upstream_artifact_status":null,"upstream_content_digest":null,"upstream_has_coexisting_not_evaluable":null,"upstream_publish_eligibility":null}],"result_set_version":"r26-20261203-v1","safety_guardrails":{"business_calculation_performed":false,"formal_cmd_triggered":false,"formal_state_mutated":false,"m13_auto_triggered":false,"rw_write_attempted":false},"scope_tag":"DEFAULT_POST_MARKET_RECIPE","trade_date":"2026-12-03"}',
    '{"a12_comparison_binding":null,"assembly_status":"PARTIAL","asset_category":"APPLICATION_WORKSHOP","audit_only_pinned_refs":[{"artifact_kind":"M06_LIVE_REEVAL_SYN","content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","declared_role":"OPTIONAL_IN_RECIPE","node_assembly_disposition":"NODE_EXECUTED_CAP_VIOLATION_BLOCKED","node_id":"M06_LIVE_OPT","pinned_version_ref":"rw:M06:M06_LIVE_REEVAL_SYN:ML-2026-001:2026-12-03:v1","producer_module":"M06","slot_id":"M06_LIVE","target_scope_key":"ML-2026-001"}],"authority_class":"WORKSHOP_APPLICATION_STUDY","capability_versions":{"M05":{"contract_version":"M05-v0.1.2","rule_version":"M05-v0.1"},"M06":{"contract_version":"M06-v0.1.1-DESIGN","rule_version":"M06-v0.1"}},"cutoff_at":"2026-12-03T08:00:00.000000Z","digest_publish_eligibility":"PUBLISHABLE_WITH_LIMITS","digest_schema_version":"M14-DIGEST-v1","explicit_gaps_and_disclosures":[{"affected_downstream_nodes":["M09_E1"],"gap_code":"M14_NODE_CAP_VIOLATION_BLOCKED","node_id":"M06_LIVE_OPT","reason_text":"可选节点在D2封顶下越顶输出COMPLETE，拦截为BLOCKED并移出pinned_module_refs仅留审计引用","target_scope_key":"ML-2026-001"}],"filter_rationale_refs":["AP-R25a:DEFAULT_POST_MARKET_RECIPE:v1"],"formal_history_anchors":{"full_market_live_anchor":{"cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":null,"echoed_snapshot_version":"rs05-live-20261203-v2","echoed_trade_date":"2026-12-03","expected_as_of_basis":null,"expected_trade_date":"2026-12-03","filter_scope":"FULL_MARKET_UNFILTERED","is_verified_legal_empty":false,"live_anchor_verdict":"VERIFIED_HAS_LIVE","read_semantics":"CURRENT_READ","read_status":"COMPLETE","requested_snapshot_version":"rs05-live-20261203-v2","snapshot_domain":"REGISTRY_LIVE_IDENTITY","verified_live_mainline_ids":["ML-2026-001"],"version_and_date_binding_verified":true},"implicated_rs05_anchors":[]},"handover_edges":[{"coexisting_ne_present":true,"consumer_node_id":"M06_LIVE_OPT","edge_class":"WHOLE_NODE_PREREQUISITE","semantic_reason_codes":["M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP"],"upstream_ref_or_rs05_key":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","verdict":"HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP"}],"has_coexisting_not_evaluable":false,"parent_result_set_version_ref":null,"pinned_module_refs":[{"artifact_kind":"FIXED_CANDIDATE_SET","capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","node_id":"M05_CANDIDATE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","scope_version":"cand-v1","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","upstream_artifact_status":"COMPLETE","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"}],"plan_id":"DEFAULT_POST_MARKET","plan_version":"1.0.0","read_semantics":"CURRENT_READ","recipe_kind":"DEFAULT_POST_MARKET_RECIPE","recipe_parameters":{},"result_set_manifest":[{"capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"HOTSPOT_CANDIDATE_DISCOVERY","forward_consumable":true,"node_assembly_disposition":"NODE_EXECUTED_VALID_SAVED","node_id":"M05_CANDIDATE","node_status":"COMPLETE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","rw_save_status":"SAVED","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","track_id":"TRACK_3_THEME","upstream_artifact_status":"COMPLETE","upstream_content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"capability_contract_version":"M06-v0.1.1-DESIGN","capability_rule_version":"M06-v0.1","declared_role":"OPTIONAL_IN_RECIPE","diagnostic_codes":["M14_NODE_CAP_VIOLATION_BLOCKED"],"entry_kind":"LIVE_MAINLINE_INDUSTRY_REEVAL","forward_consumable":false,"node_assembly_disposition":"NODE_EXECUTED_CAP_VIOLATION_BLOCKED","node_id":"M06_LIVE_OPT","node_status":"BLOCKED","pinned_version_ref":"rw:M06:M06_LIVE_REEVAL_SYN:ML-2026-001:2026-12-03:v1","producer_module":"M06","rw_save_status":"SAVED","slot_id":"M06_LIVE","target_scope_key":"ML-2026-001","track_id":"TRACK_4_LIVE","upstream_artifact_status":"COMPLETE","upstream_content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"}],"result_set_version":"r26-20261203-capv-v1","safety_guardrails":{"business_calculation_performed":false,"formal_cmd_triggered":false,"formal_state_mutated":false,"m13_auto_triggered":false,"rw_write_attempted":false},"scope_tag":"DEFAULT_POST_MARKET_RECIPE","trade_date":"2026-12-03"}',
    '{"a12_comparison_binding":null,"assembly_status":"UNKNOWN","asset_category":"APPLICATION_WORKSHOP","audit_only_pinned_refs":[],"authority_class":"WORKSHOP_APPLICATION_STUDY","capability_versions":{"M05":{"contract_version":"M05-v0.1.2","rule_version":"M05-v0.1"},"M09":{"contract_version":"M09-v0.1.1","rule_version":"M09-v0.1"}},"cutoff_at":"2026-12-03T08:00:00.000000Z","digest_publish_eligibility":"PUBLISHABLE_WITH_LIMITS","digest_schema_version":"M14-DIGEST-v1","explicit_gaps_and_disclosures":[{"affected_downstream_nodes":["M09_E1","M10_E1","M10_E2","M11_E1"],"gap_code":"M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED","node_id":"M09_E1","reason_text":"全市场RS-05 Live锚规范UNKNOWN，在位入口节点零调用零RW落UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED","target_scope_key":"LIVE_MAINLINES_ALL"}],"filter_rationale_refs":["AP-R25a:DEFAULT_POST_MARKET_RECIPE:v1"],"formal_history_anchors":{"full_market_live_anchor":{"cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":null,"echoed_snapshot_version":"rs05-live-20261203-unk","echoed_trade_date":"2026-12-03","expected_as_of_basis":null,"expected_trade_date":"2026-12-03","filter_scope":"FULL_MARKET_UNFILTERED","is_verified_legal_empty":null,"live_anchor_verdict":"LIVE_SNAPSHOT_UNKNOWN","read_semantics":"CURRENT_READ","read_status":"UNKNOWN","requested_snapshot_version":"rs05-live-20261203-unk","snapshot_domain":"REGISTRY_LIVE_IDENTITY","verified_live_mainline_ids":[],"version_and_date_binding_verified":true},"implicated_rs05_anchors":[]},"handover_edges":[],"has_coexisting_not_evaluable":false,"parent_result_set_version_ref":null,"pinned_module_refs":[{"artifact_kind":"FIXED_CANDIDATE_SET","capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","node_id":"M05_CANDIDATE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","scope_version":"cand-v1","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","upstream_artifact_status":"COMPLETE","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"}],"plan_id":"DEFAULT_POST_MARKET","plan_version":"1.0.0","read_semantics":"CURRENT_READ","recipe_kind":"DEFAULT_POST_MARKET_RECIPE","recipe_parameters":{},"result_set_manifest":[{"capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"HOTSPOT_CANDIDATE_DISCOVERY","forward_consumable":true,"node_assembly_disposition":"NODE_EXECUTED_VALID_SAVED","node_id":"M05_CANDIDATE","node_status":"COMPLETE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","rw_save_status":"SAVED","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","track_id":"TRACK_3_THEME","upstream_artifact_status":"COMPLETE","upstream_content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"capability_contract_version":"M09-v0.1.1","capability_rule_version":"M09-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":["M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED"],"entry_kind":"M09_E1_SINGLE_MAINLINE_CYCLE","forward_consumable":false,"node_assembly_disposition":"UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED","node_id":"M09_E1","node_status":"UNKNOWN","pinned_version_ref":null,"producer_module":"M09","rw_save_status":"NOT_ATTEMPTED","slot_id":"M09_CYCLE","target_scope_key":"LIVE_MAINLINES_ALL","track_id":"TRACK_4_LIVE","upstream_artifact_status":null,"upstream_content_digest":null,"upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":null}],"result_set_version":"r26-20261203-unklive-v1","safety_guardrails":{"business_calculation_performed":false,"formal_cmd_triggered":false,"formal_state_mutated":false,"m13_auto_triggered":false,"rw_write_attempted":false},"scope_tag":"DEFAULT_POST_MARKET_RECIPE","trade_date":"2026-12-03"}',
    '{"a12_comparison_binding":{"baseline_param_value":"SYNTHETIC_PARAM_BASELINE","baseline_pinned_result_set_ref":"cw:M14:AP_R26_POST_MARKET_RESULT_SET:DEFAULT_POST_MARKET:1.0.0:2026-12-03:r26-20261203-v1","baseline_plan_id":"DEFAULT_POST_MARKET","baseline_plan_version":"1.0.0","baseline_verified_saved_digest":"9bec94fc3f880939b24f410b2b0eeb28b26ae33571a28d9f4d4be6e4258450e7","core_and_baseline_unmutated_verified":true,"experiment_param_value":"SYNTHETIC_PARAM_VARIANT","experiment_plan_id":"A12_COMPARE_EXP_SYNTHETIC","experiment_plan_version":"1.0.0","shared_capability_versions_verified":true,"shared_pinned_refs_exact_match_verified":true,"single_varied_param_name":"synthetic_app_filter_param_placeholder","zero_new_rw_execution_verified":true},"assembly_status":"PARTIAL","asset_category":"APPLICATION_WORKSHOP","audit_only_pinned_refs":[],"authority_class":"WORKSHOP_APPLICATION_STUDY","capability_versions":{"M03":{"contract_version":"M03-v0.1.6","rule_version":"M03-v0.1.6"},"M05":{"contract_version":"M05-v0.1.2","rule_version":"M05-v0.1"},"M09":{"contract_version":"M09-v0.1.1","rule_version":"M09-v0.1"}},"cutoff_at":"2026-12-03T08:00:00.000000Z","digest_publish_eligibility":"PUBLISHABLE_WITH_LIMITS","digest_schema_version":"M14-DIGEST-v1","explicit_gaps_and_disclosures":[{"affected_downstream_nodes":["M09_E1","M10_E1","M10_E2","M11_E1"],"gap_code":"M14_VERIFIED_ZERO_LIVE_SKIP","node_id":"M09_E1","reason_text":"全市场无过滤RS-05确证0 Live合法空日，在位主线节点按S1合法跳过","target_scope_key":"LIVE_MAINLINES_ALL"}],"filter_rationale_refs":["A12:SYNTHETIC_SINGLE_PARAM_COMPARE:v1"],"formal_history_anchors":{"full_market_live_anchor":{"cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":null,"echoed_snapshot_version":"rs05-live-20261203-v1","echoed_trade_date":"2026-12-03","expected_as_of_basis":null,"expected_trade_date":"2026-12-03","filter_scope":"FULL_MARKET_UNFILTERED","is_verified_legal_empty":true,"live_anchor_verdict":"VERIFIED_ZERO_LIVE","read_semantics":"CURRENT_READ","read_status":"COMPLETE","requested_snapshot_version":"rs05-live-20261203-v1","snapshot_domain":"REGISTRY_LIVE_IDENTITY","verified_live_mainline_ids":[],"version_and_date_binding_verified":true},"implicated_rs05_anchors":[{"anchor_verdict":"ANCHOR_COMPLETE","cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":"T_MINUS_1_POOL_BASELINE","echoed_snapshot_version":"rs05-obspool-20261203-v1","echoed_trade_date":"2026-12-03","expected_as_of_basis":"T_MINUS_1_POOL_BASELINE","expected_trade_date":"2026-12-03","is_verified_legal_empty":true,"read_semantics":"CURRENT_READ","read_status":"COMPLETE","requested_snapshot_version":"rs05-obspool-20261203-v1","snapshot_domain":"OBSERVATION_POOL_T_MINUS_1","version_and_date_binding_verified":true}]},"handover_edges":[{"coexisting_ne_present":false,"consumer_node_id":"M05_CANDIDATE","edge_class":"WHOLE_NODE_PREREQUISITE","semantic_reason_codes":[],"upstream_ref_or_rs05_key":"rs05:REGISTRY_LIVE_IDENTITY:rs05-live-20261203-v1","verdict":"HANDOVER_ALLOW_DEFINITIVE"}],"has_coexisting_not_evaluable":false,"parent_result_set_version_ref":null,"pinned_module_refs":[{"artifact_kind":"M03_OBJECT_RESULT","capability_contract_version":"M03-v0.1.6","capability_rule_version":"M03-v0.1.6","content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","node_id":"M03_CAND_EQUITY","pinned_version_ref":"rw:M03:M03_OBJECT_RESULT:600519.SH:2026-12-03:v1","producer_module":"M03","scope_version":null,"slot_id":"M03_TECH","target_scope_key":"600519.SH","upstream_artifact_status":"COMPLETE","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"artifact_kind":"FIXED_CANDIDATE_SET","capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","node_id":"M05_CANDIDATE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","scope_version":"cand-v1","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","upstream_artifact_status":"PARTIAL","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE_WITH_LIMITS"}],"plan_id":"A12_COMPARE_EXP_SYNTHETIC","plan_version":"1.0.0","read_semantics":"CURRENT_READ","recipe_kind":"A12_PARAM_COMPARE","recipe_parameters":{"synthetic_app_filter_param_placeholder":"SYNTHETIC_PARAM_VARIANT"},"result_set_manifest":[{"capability_contract_version":"M03-v0.1.6","capability_rule_version":"M03-v0.1.6","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"CANDIDATE_EQUITY_TECH","forward_consumable":true,"node_assembly_disposition":"NODE_REUSED_PINNED_VALID","node_id":"M03_CAND_EQUITY","node_status":"COMPLETE","pinned_version_ref":"rw:M03:M03_OBJECT_RESULT:600519.SH:2026-12-03:v1","producer_module":"M03","rw_save_status":"SAVED","slot_id":"M03_TECH","target_scope_key":"600519.SH","track_id":"TRACK_3_THEME","upstream_artifact_status":"COMPLETE","upstream_content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"HOTSPOT_CANDIDATE_DISCOVERY","forward_consumable":true,"node_assembly_disposition":"NODE_REUSED_PINNED_VALID","node_id":"M05_CANDIDATE","node_status":"PARTIAL","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","rw_save_status":"SAVED","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","track_id":"TRACK_3_THEME","upstream_artifact_status":"PARTIAL","upstream_content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE_WITH_LIMITS"},{"capability_contract_version":"M09-v0.1.1","capability_rule_version":"M09-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":["M14_VERIFIED_ZERO_LIVE_SKIP"],"entry_kind":"M09_E1_SINGLE_MAINLINE_CYCLE","forward_consumable":false,"node_assembly_disposition":"SKIPPED_VERIFIED_ZERO_LIVE","node_id":"M09_E1","node_status":"NOT_EVALUABLE","pinned_version_ref":null,"producer_module":"M09","rw_save_status":"NOT_ATTEMPTED","slot_id":"M09_CYCLE","target_scope_key":"LIVE_MAINLINES_ALL","track_id":"TRACK_4_LIVE","upstream_artifact_status":null,"upstream_content_digest":null,"upstream_has_coexisting_not_evaluable":null,"upstream_publish_eligibility":null}],"result_set_version":"a12-20261203-exp-v1","safety_guardrails":{"business_calculation_performed":false,"formal_cmd_triggered":false,"formal_state_mutated":false,"m13_auto_triggered":false,"rw_write_attempted":false},"scope_tag":"A12_PARAM_COMPARE_EXPERIMENT","trade_date":"2026-12-03"}',
)
DIAGNOSTIC_TABLE = ('M14_INVALID_REQUEST_OR_CONTEXT', 'M14_INVALID_CUTOFF', 'M14_INVALID_READ_SEMANTICS', 'M14_IMPLICIT_LATEST_OR_TMP_FORBIDDEN', 'M14_FORBIDDEN_SCHEDULE_OR_BACKFILL_GATE', 'M14_DEFERRED_STRATEGY_OR_PHASE1B_FORBIDDEN', 'M14_CORE_RULE_OVERRIDE_FORBIDDEN', 'M14_PERMISSION_DENIED', 'M14_READONLY_MODE_WRITE_DENIED', 'M14_FORMAL_CMD_BOUNDARY_VIOLATION', 'M14_DELEGATION_UNAUTHORIZED', 'M14_CROSS_PRINCIPAL_EDGE_REPLAY_DENIED', 'M14_RECIPE_UNAPPROVED_OR_UNKNOWN', 'M14_SCOPE_TAG_RECIPE_MISMATCH', 'M14_CW_ISOLATION_OR_BOUNDARY_VIOLATION', 'M14_INVALID_A12_PARAM_SPEC', 'M14_A12_BASELINE_READ_FAILED', 'M14_A12_BASELINE_UNSAVED_OR_INVALID', 'M14_A12_SHARED_REUSE_OR_VERSION_MISMATCH', 'M14_RS05_ANCHOR_READ_FAILED', 'M14_RS05_ANCHOR_BLOCKED_OR_INVALID_SHAPE', 'M14_RS05_LIVE_FILTER_SCOPE_VIOLATION', 'M14_VERIFIED_ZERO_LIVE_SKIP', 'M14_OPTIONAL_NODE_NOT_ENABLED', 'M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED', 'M14_UPSTREAM_DEPENDENCY_FAILED', 'M14_UPSTREAM_DEPENDENCY_BLOCKED', 'M14_NODE_CAP_VIOLATION_BLOCKED', 'M14_NODE_UNSAVED_NOT_PUBLISHED', 'M14_NODE_EXECUTION_FAILED_UNSAVED', 'M14_NODE_RW_SAVE_FAILED', 'M14_REUSED_PINNED_READ_FAILED', 'M14_REUSED_PINNED_REJECTED', 'M14_SLOT_SCOPE_UNIQUENESS_VIOLATION', 'M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION', 'M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID', 'M14_SLOT_CRITICALITY_LIST_UNAPPROVED', 'M14_DIGEST_CANONICALIZATION_FAILED', 'M12_DIGEST_VERIFIER_UNFROZEN', 'M12_VERSION_CONFLICT', 'M12_DIGEST_PAYLOAD_MISMATCH', 'M14_CW_SAVE_FAILED', 'M14_M13_HANDOFF_GATED_OPEN_M14_01', 'M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE', 'M14_REUSED_PINNED_BLOCKED_AUDIT', 'M14_REUSED_PINNED_UNKNOWN_OR_NE', 'M14_REUSED_PINNED_VALID', 'M14_RESTRICTED_PINNED_DISCLOSURE', 'M14_OPTIONAL_MODULE_NOT_SUPPLIED', 'M14_NO_SUPPLY_PORT_DISCLOSURE')

GV_DIGESTS = ("9bec94fc3f880939b24f410b2b0eeb28b26ae33571a28d9f4d4be6e4258450e7",
              "00ac22ac5377c97bd59b56e19aef7eecf91f23738f5a3a530ed48de2f773cb47",
              "b8860de1368869f7cacb950ffab981741a942dd229b08a99998372fafa168b2f",
              "9c7de709cfc593c789d4f87b3152543308ef959dcf5bdfd4eb1f3b5f940bd52d")


def _dt(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)


def _d(s):
    return date.fromisoformat(s) if s else None


def rs_from_preimage(p):
    """由合同 GV 前镜像 JSON 构造真实 DTO（合成向量，非生产数据）。"""
    a = p["formal_history_anchors"]["full_market_live_anchor"]
    live = FullMarketLiveAnchorProjection(
        SnapshotDomain(a["snapshot_domain"]), a["filter_scope"],
        a["requested_snapshot_version"], a["echoed_snapshot_version"],
        _d(a["expected_trade_date"]), _d(a["echoed_trade_date"]),
        a["expected_as_of_basis"], a["echoed_as_of_basis"], _dt(a["cutoff_at"]),
        a["read_semantics"], AS(a["read_status"]), a["is_verified_legal_empty"],
        tuple(a["verified_live_mainline_ids"]), a["version_and_date_binding_verified"],
        LiveAnchorVerdict(a["live_anchor_verdict"]))
    imp = tuple(ImplicatedRs05AnchorProjection(
        SnapshotDomain(e["snapshot_domain"]), e["requested_snapshot_version"],
        e["echoed_snapshot_version"], _d(e["expected_trade_date"]),
        _d(e["echoed_trade_date"]), e["expected_as_of_basis"], e["echoed_as_of_basis"],
        _dt(e["cutoff_at"]), e["read_semantics"], AS(e["read_status"]),
        e["is_verified_legal_empty"], e["version_and_date_binding_verified"],
        ImplicatedAnchorVerdict(e["anchor_verdict"]))
        for e in p["formal_history_anchors"]["implicated_rs05_anchors"])
    manifest = tuple(AssemblyNodeExecutionRecord(
        r["node_id"], r["slot_id"], r["track_id"], r["producer_module"], r["entry_kind"],
        r["target_scope_key"], DeclaredNodeRole(r["declared_role"]), AS(r["node_status"]),
        ND(r["node_assembly_disposition"]), r["forward_consumable"],
        SaveStatus(r["rw_save_status"]), r["pinned_version_ref"],
        AS(r["upstream_artifact_status"]) if r["upstream_artifact_status"] else None,
        PE(r["upstream_publish_eligibility"]) if r["upstream_publish_eligibility"] else None,
        r["upstream_has_coexisting_not_evaluable"], r["upstream_content_digest"],
        r["capability_contract_version"], r["capability_rule_version"],
        diagnostic_codes=tuple(DC(c) for c in r["diagnostic_codes"]))
        for r in p["result_set_manifest"])
    pinned = tuple(PinnedModuleRefEntry(
        e["slot_id"], e["node_id"], e["target_scope_key"], e["producer_module"],
        e["artifact_kind"], e["pinned_version_ref"], e["content_digest"],
        e["scope_version"], e["capability_contract_version"],
        e["capability_rule_version"], AS(e["upstream_artifact_status"]),
        PE(e["upstream_publish_eligibility"]),
        e["upstream_has_coexisting_not_evaluable"]) for e in p["pinned_module_refs"])
    audit = tuple(AuditOnlyPinnedRefEntry(
        e["slot_id"], e["node_id"], e["target_scope_key"], e["producer_module"],
        e["artifact_kind"], DeclaredNodeRole(e["declared_role"]),
        ND(e["node_assembly_disposition"]), e["pinned_version_ref"], e["content_digest"])
        for e in p["audit_only_pinned_refs"])
    b = p["a12_comparison_binding"]
    return PostMarketReviewResultSet(
        _d(p["trade_date"]), _dt(p["cutoff_at"]), p["read_semantics"],
        AssetCategory(p["asset_category"]), AuthorityClass(p["authority_class"]),
        p["plan_id"], p["plan_version"], RecipeKind(p["recipe_kind"]),
        M14ScopeTag(p["scope_tag"]), p["result_set_version"],
        p["parent_result_set_version_ref"],
        tuple(CapabilityVersionSpec(k, v["contract_version"], v["rule_version"])
              for k, v in p["capability_versions"].items()),
        freeze_parameters(p["recipe_parameters"]), tuple(p["filter_rationale_refs"]),
        FormalHistoryAnchorBundle(live, imp), manifest, pinned, audit,
        tuple(ExplicitGapDisclosureEntry(DC(e["gap_code"]), e["node_id"],
                                         e["target_scope_key"], e["reason_text"],
                                         tuple(e["affected_downstream_nodes"]))
              for e in p["explicit_gaps_and_disclosures"]),
        tuple(SemanticHandoverEdgeProjection(
            e["consumer_node_id"], AssemblyEdgeClass(e["edge_class"]),
            e["upstream_ref_or_rs05_key"], e["verdict"], e["coexisting_ne_present"],
            tuple(e["semantic_reason_codes"])) for e in p["handover_edges"]),
        AS(p["assembly_status"]), p["has_coexisting_not_evaluable"],
        PE(p["digest_publish_eligibility"]), p["digest_schema_version"], "",
        None if b is None else ParameterComparisonBindingRecord(
            b["baseline_plan_id"], b["baseline_plan_version"],
            b["baseline_pinned_result_set_ref"], b["baseline_verified_saved_digest"],
            b["experiment_plan_id"], b["experiment_plan_version"],
            b["single_varied_param_name"], b["baseline_param_value"],
            b["experiment_param_value"], b["shared_capability_versions_verified"],
            b["shared_pinned_refs_exact_match_verified"],
            b["zero_new_rw_execution_verified"],
            b["core_and_baseline_unmutated_verified"]),
        AssemblySafetyGuardrails(**p["safety_guardrails"]))


def node(node_id="M02_MARKET", slot="M02", module="M02", role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
         card=NodeScopeCardinality.MARKET_WIDE, live=False, **kw):
    return ApprovedRecipeNodeSpec(node_id, slot, "TRACK_1_MARKET", module, "E1",
                                  f"{module}_ART", role, card, live, **kw)


def recipe(nodes=None, kind=RecipeKind.DEFAULT_POST_MARKET_RECIPE, **kw):
    nodes = nodes or (node(),)
    mods = sorted({n.producer_module for n in nodes})
    base = dict(plan_id="DEFAULT_POST_MARKET", plan_version="1.0.0", recipe_kind=kind,
                scope_tag=RECIPE_KIND_TO_SCOPE_TAG[kind],
                approval_status=RecipeApprovalStatus.APPROVED,
                slot_criticality_list_approved=False,
                declared_capability_versions=tuple(
                    CapabilityVersionSpec(m, f"{m}-v0.1", f"{m}-v0.1") for m in mods),
                declared_nodes=tuple(nodes))
    return ApprovedRecipeDescriptor(**{**base, **kw})


def principal(mode=ExecutionMode.PRODUCTION_LOCAL, **kw):
    m = VerifiedCallerPrincipal(
        "M14", CallerKind.APP_WORKSHOP_RUNNER, mode,
        frozenset() if mode in READONLY_MODES else frozenset({WritePortKind.CW}),
        frozenset({"M14"}), {"M14": frozenset({M14_CW_ARTIFACT_KIND_AP_R26})},
        frozenset({AssetCategory.CORE_AUTHORITATIVE,
                   AssetCategory.APPLICATION_WORKSHOP}),
        frozenset({"DEFAULT_POST_MARKET", "A12_EXP"}),
        frozenset(SnapshotDomain))
    base = dict(m12_principal=m, allowed_recipe_kinds=frozenset(RecipeKind),
                allowed_plan_ids=m.allowed_plan_ids)
    return M14VerifiedCallerPrincipal(**{**base, **kw})


def request(rec=None, **kw):
    rec = rec or recipe()
    domains = {SnapshotDomain.REGISTRY_LIVE_IDENTITY} | \
        {d for n in rec.declared_nodes for d in n.implicated_rs05_domains}
    base = dict(run_id="r1", correlation_id="c1", verified_caller_principal=principal(),
                declared_caller_id="M14", execution_mode=ExecutionMode.PRODUCTION_LOCAL,
                trade_date=DAY, cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
                purpose="TEST", plan_id=rec.plan_id, plan_version=rec.plan_version,
                result_set_version="r26-v1",
                rs05_snapshot_versions=tuple((d, f"rs05-{d.value}-v1")
                                             for d in sorted(domains, key=lambda x: x.value)),
                persist_to_cw=False)
    return PostMarketAssemblyRequest(**{**base, **kw})


def run(rec=None, req=None, **kw):
    rec = rec or recipe()
    return M14WorkshopAssemblyService().assemble_post_market_review(
        request=req or request(rec, **kw), approved_recipe=rec)


def rec_record(status=AS.COMPLETE, role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
               node_id="N1", scope="MARKET_WIDE", slot="S1", disp=None, **kw):
    base = dict(node_id=node_id, slot_id=slot, track_id="T", producer_module="M02",
                entry_kind="E1", target_scope_key=scope, declared_role=role,
                node_status=status,
                node_assembly_disposition=disp or ND.NODE_EXECUTED_VALID_SAVED,
                forward_consumable=False, rw_save_status=SaveStatus.NOT_ATTEMPTED,
                pinned_version_ref=None, upstream_artifact_status=None,
                upstream_publish_eligibility=None,
                upstream_has_coexisting_not_evaluable=None,
                upstream_content_digest=None, capability_contract_version="v1",
                capability_rule_version="v1")
    return AssemblyNodeExecutionRecord(**{**base, **kw})


class A12InheritanceCounterexamples(unittest.TestCase):
    """PR #29: inherited anchors and eligibility remain fail-closed."""

    def test_a12_rs05_request_must_exactly_match_inherited_anchors(self):
        baseline = rs_from_preimage(json.loads(GV_RAW[0]))
        anchors = baseline.formal_history_anchors
        exact = tuple(
            (a.snapshot_domain, a.requested_snapshot_version)
            for a in (anchors.full_market_live_anchor,
                      *anchors.implicated_rs05_anchors))
        mismatch = tuple(
            (domain, version + "-mismatch" if index == 0 else version)
            for index, (domain, version) in enumerate(exact))
        self.assertTrue(a12_anchor_versions_match(exact, anchors))
        self.assertFalse(a12_anchor_versions_match(mismatch, anchors))

    def test_a12_unapproved_slot_list_cannot_inherit_complete_publishable(self):
        baseline = rs_from_preimage(json.loads(GV_RAW[0]))
        records = (rec_record(),)
        approved = recipe(slot_criticality_list_approved=True)
        unapproved = replace(approved, slot_criticality_list_approved=False)
        approved_cell = classify_a12_inherited_result(
            approved, baseline.formal_history_anchors, records)
        unapproved_cell = classify_a12_inherited_result(
            unapproved, baseline.formal_history_anchors, records)
        self.assertIs(approved_cell.assembly_status, AS.COMPLETE)
        self.assertIs(approved_cell.digest_publish_eligibility, PE.PUBLISHABLE)
        self.assertIs(unapproved_cell.assembly_status, AS.BLOCKED)
        self.assertIs(unapproved_cell.digest_publish_eligibility, PE.WITHHELD)


class StateSpace(unittest.TestCase):
    def test_a1_99_cells(self):
        self.assertEqual(["MA1", "MA2", "MA3", "MA4"],
                         [classify_precondition(*x) for x in
                          [(0, 0, 0), (1, 0, 0), (1, 1, 0), (1, 1, 1)]])
        # 独立期望表（附表 M1-M12 逐格组）
        w, pwl = PE.WITHHELD, PE.PUBLISHABLE_WITH_LIMITS
        def expected(fa, nc, no):
            if fa == "FA4": return "M1", AS.FAILED, False, w
            if nc == "NC1": return "M2", AS.FAILED, False, w
            if fa == "FA3": return "M3", AS.BLOCKED, False, w
            if nc == "NC2": return "M4", AS.BLOCKED, False, w
            if fa == "FA2" and nc in ("NC3", "NC5", "NC6"):
                return "M5", AS.UNKNOWN, True, w
            if fa == "FA2": return "M6", AS.UNKNOWN, False, pwl
            return {"NC3": ("M7", AS.UNKNOWN, True, w), "NC4": ("M8", AS.UNKNOWN, False, pwl),
                    "NC5": ("M9", AS.NOT_EVALUABLE, True, w),
                    "NC6": ("M10", AS.PARTIAL, False, pwl),
                    "NC7": ("M10", AS.PARTIAL, False, pwl),
                    "NC8": ("M11", AS.PARTIAL, False, pwl) if no != "NO1"
                    else ("M12", AS.COMPLETE, False, PE.PUBLISHABLE)}[nc]
        cells = list(itertools.product(FA_STATES, NC_STATES, NO_STATES))
        self.assertEqual(96, len(cells))
        counts = {}
        for fa, nc, no in cells:
            c = classify_assembly(fa, nc, no)
            self.assertEqual(expected(fa, nc, no),
                             (c.cell, c.assembly_status, c.has_coexisting_not_evaluable,
                              c.digest_publish_eligibility), (fa, nc, no))
            counts[c.cell] = counts.get(c.cell, 0) + 1
        self.assertEqual([24, 9, 21, 6, 9, 9, 3, 3, 3, 6, 2, 1],
                         [counts[f"M{i}"] for i in range(1, 13)])
        self.assertEqual(99, 3 + len(cells))

    def test_a2_39_terminals_92_dont_care_19_dispositions(self):
        terms, disps = [], set()
        for c in (classify_skip(zero_live_inapplicable=True, optional_not_enabled=True),
                  classify_skip(zero_live_inapplicable=False, optional_not_enabled=True)):
            terms.append(c.cell); disps.add(c.disposition)
        self.assertIsNone(classify_skip(zero_live_inapplicable=False,
                                        optional_not_enabled=False))
        pre = [classify_new_execution_pre("D4", g_unk_live=True, g_adm_ok=False),
               classify_new_execution_pre("D3", g_unk_live=True, g_adm_ok=False),
               classify_new_execution_pre("D2", g_unk_live=True, g_adm_ok=False),
               classify_new_execution_pre("D1", g_unk_live=False, g_adm_ok=False)]
        self.assertEqual(["N1", "N2a", "N_UNK", "N2b"], [c.cell for c in pre])
        self.assertIsNone(classify_new_execution_pre("D1", g_unk_live=False,
                                                     g_adm_ok=True))
        terms += [c.cell for c in pre]; disps |= {c.disposition for c in pre}
        st = {"X1": AS.COMPLETE, "X2": AS.UNKNOWN, "X3": AS.BLOCKED, "X4": AS.FAILED}
        a2 = []
        for d, x, rw in itertools.product(("D1", "D2"), st, ("RW0", "RW1", "RW2")):
            if d == "D2" and x in ("X1", "X2") and rw == "RW1":
                continue  # 2 通行门入 a3
            a2.append(classify_executed(d, x, rw, producer_status=st[x]))
        self.assertEqual(22, len(a2))
        a3 = [classify_executed("D2", x, "RW1", producer_status=st[x], cap=cap)
              for x in ("X2", "X1") for cap in ("CAP_OK", "CAP_VIOLATED")]
        self.assertEqual(["N8b", "N8c", "N9b", "N9c"], [c.cell for c in a3])
        reused = [classify_reused("RR3"), classify_reused("RR2"),
                  classify_reused("RR1", r_bind="RB2")] + \
            [classify_reused("RR1", r_bind="RB1", r_art=ra, artifact_status=s)
             for ra, s in (("RA4", AS.FAILED), ("RA3", AS.BLOCKED),
                           ("RA2", AS.UNKNOWN), ("RA1", AS.COMPLETE))]
        self.assertEqual(7, len(reused))
        for c in a2 + a3 + reused:
            terms.append(c.cell); disps.add(c.disposition)
        self.assertEqual(39, len(terms))
        self.assertEqual(set(ND) - {ND.SKIPPED_LIVE_EXISTING_AUTHORITATIVE,
                                    ND.RESTRICTED_PINNED_DISCLOSURE_AUDIT},
                         disps)          # 附表原 19 态；阶段4两态不在分类器
        self.assertEqual(21, len(ND))
        self.assertEqual(92, 12 + 12 + 24 + 24 + 8 + 8 + 4)  # don't-care 单列
        cap = a3[3]
        self.assertEqual((AS.BLOCKED, False), (cap.node_status, cap.forward_consumable))

    def test_a3_15_and_a4_13(self):
        kw = dict(assembly_status=AS.PARTIAL,
                  digest_eligibility=PE.PUBLISHABLE_WITH_LIMITS,
                  recipe_kind=RecipeKind.DEFAULT_POST_MARKET_RECIPE)
        cells = [classify_cw(s, **kw) for s in ("WA0", "WA1", "WA2")] + \
            [classify_cw("W-B", h_store=h, k_ver=k, r_check=r, **kw)
             for h, k, r in itertools.product(("HS1", "HS2"), ("KV1", "KV2", "KV3"),
                                              ("RC1", "RC2"))]
        self.assertEqual(15, len(cells))
        self.assertEqual(2, sum(c.cw_save_status is SaveStatus.SAVED for c in cells))
        self.assertEqual(2, sum(c.m13_handoff_ready for c in cells))
        self.assertFalse(classify_cw(
            "W-B", h_store="HS1", k_ver="KV1", r_check="RC1",
            **{**kw, "assembly_status": AS.BLOCKED,
               "digest_eligibility": PE.WITHHELD}).m13_handoff_ready)
        self.assertTrue(cells[5].idempotent_reused)
        self.assertEqual(PE.NOT_PUBLISHED, cells[0].publish_eligibility)
        self.assertEqual(PE.WITHHELD, classify_cw(
            "WA0", **{**kw, "digest_eligibility": PE.WITHHELD}).publish_eligibility)
        a = [classify_a12_static(*x) for x in itertools.product(
            ("PA1", "PA2"), ("PI1", "PI2"), ("PP1", "PP2"))]
        self.assertEqual(7, sum(x != "A4-GATE-B" for x in a))
        self.assertEqual(["AC4a", "AC4b", "A4-GATE-C"],
                         [classify_a12_baseline(x) for x in ("PB3", "PB2", "PB1")])
        c = [classify_a12_post(*x) for x in itertools.product(("PD1", "PD2"),
                                                              ("PV1", "PV2"))]
        self.assertEqual(["AC6", "AC5b", "AC5a", "AC5a"], c)
        self.assertEqual(166, 99 + 39 + 15 + 13)

    def test_diagnostic_codes_1_to_1(self):
        self.assertEqual(50, len(DC))
        self.assertEqual(list(DIAGNOSTIC_TABLE), [c.value for c in DC])

    def test_axes(self):
        self.assertEqual("FA4", anchor_axis(LiveAnchorVerdict.VERIFIED_HAS_LIVE,
                                            (ImplicatedAnchorVerdict.ANCHOR_FAILED,)))
        self.assertEqual("NC1", core_axis((rec_record(AS.FAILED),), guards_ok=False))
        self.assertEqual("NC2", core_axis((rec_record(),), guards_ok=False))
        self.assertEqual("NC8", core_axis((rec_record(),), guards_ok=True))
        self.assertEqual("NC3", core_axis(
            (rec_record(AS.UNKNOWN), rec_record(AS.NOT_EVALUABLE, node_id="N2")),
            guards_ok=True))
        self.assertEqual("NO1", opt_axis((rec_record(
            AS.NOT_EVALUABLE, DeclaredNodeRole.OPTIONAL_IN_RECIPE,
            disp=ND.SKIPPED_OPTIONAL_NOT_ENABLED),)))
        self.assertEqual("NO3", opt_axis(
            (rec_record(AS.FAILED, DeclaredNodeRole.OPTIONAL_IN_RECIPE),)))
        self.assertTrue(cap_violated(AS.COMPLETE, PE.PUBLISHABLE,
                                     cap_status=AS.UNKNOWN, cap_eligibility=PE.WITHHELD))
        self.assertEqual("RC2", classify_receipt(None, D1))
        self.assertEqual("RC1", classify_receipt(
            SaveHandoverReceipt(SaveStatus.SAVED, "ref", D1), D1))


class GoldenVectors(unittest.TestCase):
    def test_gv01_02_03_independent(self):  # T13
        for raw, digest, size in zip(GV_RAW, GV_DIGESTS, (6205, 4877, 4065, 6924)):
            self.assertEqual(size, len(raw.encode("utf-8")))
            self.assertEqual(digest, hashlib.sha256(raw.encode("utf-8")).hexdigest())
            p = json.loads(raw)
            self.assertEqual(26, len(p))
            self.assertTrue(all(len(r) == 19 for r in p["result_set_manifest"]))
            rs = rs_from_preimage(p)
            self.assertEqual(digest, compute_result_set_digest(rs))
            self.assertTrue(M14DigestVerifier().verify_result_set_digest(
                payload_envelope=rs, declared_digest=digest))
        mod = GV_RAW[0].replace("DEFAULT_POST_MARKET_RECIPE:v1",
                                "DEFAULT_POST_MARKET_RECIPE:v2")
        self.assertEqual("ce4693c03c90bfdad10bdd05913324cc70554125ecc03991d31bca3c7ff1171f",
                         hashlib.sha256(mod.encode()).hexdigest())
        p = json.loads(GV_RAW[0])
        p["result_set_manifest"][2]["slot_id"] = "M09_CYCLE_ALT"
        raw = json.dumps(p, sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False).encode()
        self.assertEqual((6209, "3dc3dcb5fd03a5c5adb0f728da1f112d436c8b0148e7f67c073fa86d6fefa8d4"),
                         (len(raw), hashlib.sha256(raw).hexdigest()))
        self.assertEqual("3dc3dcb5fd03a5c5adb0f728da1f112d436c8b0148e7f67c073fa86d6fefa8d4",
                         compute_result_set_digest(rs_from_preimage(p)))
        for prec in (6, 28, 60):
            with decimal.localcontext() as ctx:
                ctx.prec = prec
                self.assertEqual("123456789012345678901234567890.12345",
                                 normalize_payload(Decimal(
                                     "123456789012345678901234567890.12345000")))
        self.assertEqual(("0", "1000"), (normalize_payload(Decimal("-0.000")),
                                         normalize_payload(Decimal("1E+3"))))
        # GV02A 零正向泄漏 / GV02B 未知零调用 / GV03 A12 绑定
        a, b, c = (rs_from_preimage(json.loads(x)) for x in GV_RAW[1:])
        self.assertNotIn("M06_LIVE_OPT", {e.node_id for e in a.pinned_module_refs})
        self.assertEqual(ND.UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED,
                         b.result_set_manifest[1].node_assembly_disposition)
        self.assertEqual(GV_DIGESTS[0], c.a12_comparison_binding.baseline_verified_saved_digest)


def subject_spec(proof=None, path="$.candidates[].subject_id"):
    return SubjectUniverseSourceSpec(
        SubjectUniverseSourceKind.UPSTREAM_FIXED_ARTIFACT, "M05_CANDIDATE", "M05",
        "MARKET_WIDE", None, "M05_ART", path, proof)


def subject_facts(status=AS.COMPLETE, payload=None, **kw):
    base = dict(artifact_status=status,
                payload={"candidates": [{"subject_id": "600519.SH"},
                                        {"subject_id": "000001.SZ"}],
                         "complete": True} if payload is None else payload,
                node_id="M05_CANDIDATE", producer_module="M05", artifact_kind="M05_ART",
                target_scope_key="MARKET_WIDE", pinned_version_ref="rw:M05:v1",
                content_digest=D1, expected_pinned_version_ref="rw:M05:v1",
                expected_content_digest=D1, forward_consumable=True)
    return SubjectUniverseSourceFacts(**{**base, **kw})


class SubjectUniverse(unittest.TestCase):
    def test_dev_m14_01_counterexamples(self):
        src = node("M05_CANDIDATE", "M05", "M05")
        attest = SubjectUniverseFieldCompletenessSpec(
            SubjectUniverseCompletenessProofKind.FIELD_COMPLETENESS_ATTESTATION,
            "$.complete", True, "$.candidates[].subject_id")
        pred = SubjectUniverseFieldCompletenessSpec(
            SubjectUniverseCompletenessProofKind.CLOSED_COMPLETENESS_PREDICATE,
            predicate_id="p1", predicate_version="v1", predicate_digest=D1)
        # r3 反例：PARTIAL 子集+同载荷自报 complete=True 必须拒绝
        for proof in (None, attest, pred):
            out = admit_subject_universe(subject_spec(proof),
                                         subject_facts(AS.PARTIAL), src)
            self.assertEqual(("BLOCKED", (), True),
                             (out.branch, out.universe, out.nc2_violation))
        self.assertFalse(FIELD_COMPLETENESS_TRUSTED_AUTHORITY_FROZEN)
        self.assertTrue(CLOSED_PREDICATE_REGISTRY_GOVERNANCE_FROZEN)
        ok = admit_subject_universe(subject_spec(), subject_facts(), src)
        self.assertEqual(("NONEMPTY", ("000001.SZ", "600519.SH")), (ok.branch, ok.universe))
        for st, branch in ((AS.FAILED, "FAILED"), (AS.UNKNOWN, "UNKNOWN"),
                           (AS.NOT_EVALUABLE, "BLOCKED"), (AS.BLOCKED, "BLOCKED")):
            self.assertEqual(branch, admit_subject_universe(
                subject_spec(), subject_facts(st), src).branch)
        # 六项绑定逐项错配
        for kw in (dict(node_id="X"), dict(producer_module="M06"),
                   dict(artifact_kind="X"), dict(target_scope_key="ML-1"),
                   dict(pinned_version_ref="rw:other"), dict(content_digest="0" * 64),
                   dict(forward_consumable=False)):
            self.assertEqual("BLOCKED", admit_subject_universe(
                subject_spec(), subject_facts(**kw), src).branch, kw)

    def test_path_fail_closed(self):
        for bad in ("$..a[]", "$.*[]", "$.a[0]", "$.a", "$.a[1:2]", "$.a []",
                    "$.a[?x]", "a[]"):
            self.assertIsNone(parse_subject_path(bad), bad)
        path = "$.candidates[].subject_id"
        for payload in ({}, {"candidates": None}, {"candidates": [{"subject_id": 1}]},
                        {"candidates": [{"subject_id": " 600519.SH"}]},
                        {"candidates": [{"subject_id": "600519.SH"}] * 2},
                        {"candidates": [], "truncated": True},
                        {"candidates": [], "has_more": True},
                        {"candidates": [{"subject_id": "SUBJECTS_ALL"}]}):
            self.assertIsNone(extract_subject_ids(payload, path), payload)
        self.assertEqual((), extract_subject_ids({"candidates": []}, path))

    def test_manifest_counterexamples(self):  # T06 d/e
        live_node = node("M09_E1", "M09", "M09",
                         card=NodeScopeCardinality.PER_LIVE_MAINLINE, live=True)
        r = lambda scope, **kw: rec_record(node_id="M09_E1", slot="M09", scope=scope, **kw)
        v = LiveAnchorVerdict.VERIFIED_HAS_LIVE
        self.assertEqual((), validate_manifest((live_node,), (r("ML-1"), r("ML-2")),
                                               live_verdict=v, live_ids=("ML-1", "ML-2"),
                                               universes={}))
        for records in ((r("ML-1"),), (r("ML-1"), r("ML-2"), r("ML-9")),
                        (r("ML-1"), r("ML-1"), r("ML-2"))):
            self.assertTrue(validate_manifest((live_node,), records, live_verdict=v,
                                              live_ids=("ML-1", "ML-2"), universes={}))
        subj = node("M03_C", "M03", "M03", card=NodeScopeCardinality.PER_SUBJECT_OBJECT,
                    subject_universe_source=subject_spec())
        for branch, st in (("EMPTY", AS.NOT_EVALUABLE), ("FAILED", AS.FAILED),
                           ("BLOCKED", AS.BLOCKED), ("UNKNOWN", AS.UNKNOWN)):
            sentinel = rec_record(st, node_id="M03_C", slot="M03", scope="SUBJECTS_ALL")
            u = {"M03_C": SubjectUniverseOutcome(branch)}
            self.assertEqual((), validate_manifest((subj,), (sentinel,), live_verdict=v,
                                                   live_ids=(), universes=u))
            for bad in ((), (sentinel, sentinel),
                        (sentinel, rec_record(st, node_id="M03_C", slot="M03",
                                              scope="600519.SH")),
                        (replace(sentinel, node_status=AS.COMPLETE),),
                        (replace(sentinel, forward_consumable=True),)):
                self.assertTrue(validate_manifest((subj,), bad, live_verdict=v,
                                                  live_ids=(), universes=u), branch)
        a, b = node("A", "S", "M02"), node("B", "S", "M03")
        codes = validate_manifest((a, b), (rec_record(node_id="A", slot="S"),
                                           rec_record(node_id="B", slot="S")),
                                  live_verdict=v, live_ids=(), universes={})
        self.assertIn(DC.M14_SLOT_SCOPE_UNIQUENESS_VIOLATION, codes)
        # 越顶已保存仅入 audit，pinned 零泄漏
        saved = rec_record(AS.BLOCKED, disp=ND.NODE_EXECUTED_CAP_VIOLATION_BLOCKED,
                           rw_save_status=SaveStatus.SAVED, pinned_version_ref="rw:v1",
                           upstream_content_digest=D1)
        pinned, audit = split_refs((saved,), {"N1": node("N1", "S1", "M02")})
        self.assertEqual(((), 1), (pinned, len(audit)))


class ServiceGates(unittest.TestCase):
    """T01/T02/T04/T05 正向须 OPEN-02/04/05+真实上游，服务层不可达；
    以分类器格组+GV+门禁终态机械核验，未覆盖登记于交付报告。"""

    def test_ma1_guards(self):  # T08a/T11d/T13
        cases = [
            (dict(run_id=" "), DC.M14_INVALID_REQUEST_OR_CONTEXT),
            (dict(cutoff_at=datetime(2026, 12, 3, 16)), DC.M14_INVALID_CUTOFF),
            (dict(read_semantics="STRICT_PIT"), DC.M14_INVALID_READ_SEMANTICS),
            (dict(result_set_version="latest"), DC.M14_IMPLICIT_LATEST_OR_TMP_FORBIDDEN),
            (dict(requested_forbidden_gates_or_strategies=("SCHEDULE_GATE_1815",)),
             DC.M14_FORBIDDEN_SCHEDULE_OR_BACKFILL_GATE),
            (dict(requested_forbidden_gates_or_strategies=("AP_R44_WEAK_TO_STRONG",)),
             DC.M14_DEFERRED_STRATEGY_OR_PHASE1B_FORBIDDEN),
            (dict(recipe_parameters={"x": float("nan")}),
             DC.M14_DIGEST_CANONICALIZATION_FAILED),
            (dict(recipe_parameters={1: "x"}), DC.M14_DIGEST_CANONICALIZATION_FAILED),
            (dict(baseline_pinned_result_set_ref="cw:v1"),
             DC.M14_INVALID_REQUEST_OR_CONTEXT),
        ]
        cyc = {}
        cyc["self"] = cyc
        cases.append((dict(recipe_parameters=cyc), DC.M14_DIGEST_CANONICALIZATION_FAILED))
        for kw, code in cases:
            r = run(**kw)
            self.assertEqual((AS.BLOCKED, PE.WITHHELD, SaveStatus.NOT_ATTEMPTED, None),
                             (r.assembly_status, r.publish_eligibility,
                              r.cw_save_status, r.result_set), kw)
            self.assertIn(code, r.error_codes)

    def test_ma2_ma3_and_readonly(self):  # T11
        self.assertIn(DC.M14_PERMISSION_DENIED,
                      run(verified_caller_principal=None).error_codes)
        ro = principal(ExecutionMode.READONLY_REPLAY)
        r = run(verified_caller_principal=ro,
                execution_mode=ExecutionMode.READONLY_REPLAY, persist_to_cw=True)
        self.assertIn(DC.M14_READONLY_MODE_WRITE_DENIED, r.error_codes)
        r = run(verified_caller_principal=ro,
                execution_mode=ExecutionMode.READONLY_REPLAY)
        self.assertEqual((AS.BLOCKED, SaveStatus.NOT_ATTEMPTED, None),
                         (r.assembly_status, r.cw_save_status, r.result_set))
        self.assertIn(DC.M14_RECIPE_UNAPPROVED_OR_UNKNOWN,
                      run(recipe(approval_status=RecipeApprovalStatus.UNAPPROVED)).error_codes)
        self.assertIn(DC.M14_SCOPE_TAG_RECIPE_MISMATCH,
                      run(recipe(scope_tag=M14ScopeTag.A12_PARAM_COMPARE_EXPERIMENT)).error_codes)
        clash = recipe((node("A", "S", "M02"), node("B", "S", "M03")))
        self.assertIn(DC.M14_SLOT_SCOPE_UNIQUENESS_VIOLATION, run(clash).error_codes)
        bad_path = recipe((node("M05_CANDIDATE", "M05", "M05"),
                           node("M03_C", "M03", "M03",
                                card=NodeScopeCardinality.PER_SUBJECT_OBJECT,
                                subject_universe_source=subject_spec(path="$..a[]"))))
        self.assertIn(DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID,
                      run(bad_path).error_codes)

    def test_open_gates_unreachable(self):  # T01/T12/T15
        # DTO 全部自标解锁亦恒 fail-closed：委派 N2b、NC2、WA1、交接 False
        rec = recipe(slot_criticality_list_approved=True)
        p = principal(delegation_policy_frozen=True, delegation_policy_version="v1",
                      delegation_authorized_modules=frozenset({"M02"}),
                      open_m14_01_alignment_frozen=True)
        r = run(rec, verified_caller_principal=p, persist_to_cw=True)
        # B4-01 翻门后进入真实读面；无端口如实 BLOCKED、零 CW
        self.assertEqual((AS.BLOCKED, SaveStatus.NOT_ATTEMPTED, PE.WITHHELD,
                          AS.BLOCKED, None),
                         (r.assembly_status, r.cw_save_status,
                          r.publish_eligibility, r.job_status, r.result_set))
        self.assertEqual((DC.M14_REUSED_PINNED_READ_FAILED,), r.error_codes)
        self.assertEqual((False, False, False),
                         (r.delivery_ref.cw_saved_readable,
                          r.delivery_ref.m13_handoff_ready,
                          r.delivery_ref.m13_auto_triggered))
        r2 = run(rec, verified_caller_principal=p)  # persist=False 不绕门
        self.assertEqual((SaveStatus.NOT_ATTEMPTED, PE.WITHHELD, None),
                         (r2.cw_save_status, r2.publish_eligibility,
                          r2.result_set))

    def test_anchor_failure_isolation_and_reused(self):  # T03/T04/T08 服务层
        # 历史口如实 None：主锚 FAILED(FA4)，M02 零 RS-05 仍独立留痕 N2b
        nodes = (node(), node("M09_E1", "M09", "M09",
                              card=NodeScopeCardinality.PER_LIVE_MAINLINE, live=True),
                 node("M11_E2", "M11", "M11",
                      implicated_rs05_domains=(SnapshotDomain.OBSERVATION_POOL_T_MINUS_1,)))
        r = run(recipe(nodes))
        # 硬门在读锚前：服务层零读；锚失败形由纯投影测试承担
        self.assertEqual((AS.BLOCKED, SaveStatus.NOT_ATTEMPTED, None),
                         (r.assembly_status, r.cw_save_status, r.result_set))
        r = run(reused_pinned_refs=(ExplicitReusedPinnedRefBinding(
            "M02_MARKET", "MARKET_WIDE", "rw:M02:v1"),))
        self.assertIsNone(r.result_set)

    def test_anchor_projection_complement(self):  # T02/T03 纯投影
        from core.contracts.m12 import FormalHistorySnapshotEnvelope
        def env(status, records=(), legal=None, **kw):
            base = dict(read_status=status,
                        snapshot_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                        echoed_snapshot_version="v1", trade_date=DAY, cutoff_at=CUTOFF,
                        read_semantics="CURRENT_READ", snapshot_as_of_basis=None,
                        contains_same_day_t_cmd_changes=None,
                        is_verified_legal_empty=legal, records=records)
            return FormalHistorySnapshotEnvelope(**{**base, **kw})
        req = request()
        z = project_live_anchor(env(AS.COMPLETE, (), True), "v1", req)
        self.assertEqual(LiveAnchorVerdict.VERIFIED_ZERO_LIVE, z.live_anchor_verdict)
        h = project_live_anchor(env(AS.COMPLETE, ({"mainline_id": "ML-2", "is_live": True},
                                                  {"mainline_id": "ML-1", "is_live": True}), False),
                                "v1", req)
        self.assertEqual(("ML-1", "ML-2"), h.verified_live_mainline_ids)
        u = project_live_anchor(env(AS.UNKNOWN), "v1", req)
        self.assertEqual(LiveAnchorVerdict.LIVE_SNAPSHOT_UNKNOWN, u.live_anchor_verdict)
        for bad in (env(AS.BLOCKED, ({"mainline_id": "ML-1", "is_live": True},)),
                    env(AS.COMPLETE, (), False), env(AS.UNKNOWN, ({"mainline_id": "ML-1", "is_live": True},)),
                    env(AS.COMPLETE, (), True, echoed_snapshot_version="other")):
            self.assertEqual(LiveAnchorVerdict.ANCHOR_BLOCKED,
                             project_live_anchor(bad, "v1", req).live_anchor_verdict)
        self.assertEqual(LiveAnchorVerdict.ANCHOR_FAILED,
                         project_live_anchor(None, "v1", req).live_anchor_verdict)

    def test_a12_static_and_snapshot(self):  # T10
        rng = A12ExecutableValueDomainSpec(
            A12DomainKind.NUMERIC_RANGE, A12ParamValueType.INT, None, (),
            A12NumericRangeConstraint(1, 10, A12BoundInclusivity.INCLUSIVE,
                                      A12BoundInclusivity.EXCLUSIVE, 3))
        self.assertTrue(a12_value_ok(rng, 1))
        self.assertFalse(a12_value_ok(rng, 10))    # EXCLUSIVE 边界
        self.assertFalse(a12_value_ok(rng, 2))     # step
        for bad in (True, 1.0, "1", Decimal(1)):
            self.assertFalse(a12_value_ok(rng, bad))
        self.assertFalse(a12_domain_ok(A12ExecutableValueDomainSpec(
            A12DomainKind.ENUM_SET, A12ParamValueType.STR)))
        self.assertFalse(a12_domain_ok(A12ExecutableValueDomainSpec(
            A12DomainKind.VERSIONED_SCHEMA, A12ParamValueType.VERSIONED_SCHEMA_OBJECT,
            versioned_schema=A12VersionedSchemaConstraint("s", "v1", D1))))
        self.assertFalse(a12_diff_ok(freeze_parameters({"a": Decimal("1.50")}),
                                     {"a": Decimal("1.5")}, "a"))
        self.assertTrue(a12_diff_ok(freeze_parameters({"a": 2, "b": 1}),
                                    {"a": 1, "b": 1}, "a"))
        self.assertFalse(a12_diff_ok(freeze_parameters({"a": 2, "b": 2}),
                                     {"a": 1, "b": 1}, "a"))
        # F-04：校验后改原 dict/嵌套零影响，快照不可变
        original = {"a": {"b": [1, 2]}, "s": {3, 1}}
        frozen = freeze_parameters(original)  # 硬门下纯函数探针
        original["a"]["b"].append(99); original["s"].add(99); original["new"] = 1
        self.assertEqual((1, 2), frozen["a"]["b"])
        self.assertNotIn("new", frozen)
        with self.assertRaises(TypeError):
            frozen["x"] = 1
        # OPEN-03：白名单自标 frozen 亦 AC3，零基准读取（端口 None 亦不触读）
        rec = recipe(kind=RecipeKind.A12_PARAM_COMPARE, plan_id="A12_EXP",
                     a12_baseline_plan_id="DEFAULT_POST_MARKET",
                     a12_baseline_plan_version="1.0.0",
                     a12_whitelist_policy=ApprovedA12ParamWhitelistPolicy(
                         "v1", True, (ApprovedA12ParamRule("a", rng),)))
        r = run(rec, baseline_pinned_result_set_ref="cw:v1",
                a12_declared_varied_param_name="a", recipe_parameters={"a": 1})
        self.assertIn(DC.M14_INVALID_A12_PARAM_SPEC, r.error_codes)
        self.assertIsNone(r.result_set)

    def test_t05_t07_t09_t14_classifier_and_alignment(self):
        # T07 三终态 / T05 封顶 / T09 回执补集
        self.assertEqual("N3", classify_executed("D1", "X1", "RW2",
                                                 producer_status=AS.COMPLETE).cell)
        self.assertEqual("N5", classify_executed("D1", "X1", "RW0",
                                                 producer_status=AS.COMPLETE).cell)
        self.assertEqual("N4", classify_executed("D1", "X4", "RW0",
                                                 producer_status=AS.FAILED).cell)
        self.assertEqual("RC2", classify_receipt(
            SaveHandoverReceipt(SaveStatus.SAVED, "ref", "0" * 64), D1))
        # T14：GV01 根元数据/三项绑定/0 Live 投影，pinned∩audit=空
        rs = rs_from_preimage(json.loads(GV_RAW[0]))
        self.assertEqual((AssetCategory.APPLICATION_WORKSHOP,
                          AuthorityClass.WORKSHOP_APPLICATION_STUDY,
                          "FULL_MARKET_UNFILTERED"),
                         (rs.asset_category, rs.authority_class,
                          rs.formal_history_anchors.full_market_live_anchor.filter_scope))
        self.assertFalse({e.pinned_version_ref for e in rs.pinned_module_refs}
                         & {e.pinned_version_ref for e in rs.audit_only_pinned_refs})
        self.assertTrue(all(e.content_digest and e.target_scope_key
                            for e in rs.pinned_module_refs))
        # T06a/b/c 轴级：可选 FAILED 不升格、未启用中性、未定归 core
        self.assertEqual(AS.PARTIAL, classify_assembly("FA1", "NC8", "NO3").assembly_status)
        self.assertEqual(AS.COMPLETE, classify_assembly("FA1", "NC8", "NO1").assembly_status)
        self.assertEqual("NC1", core_axis((rec_record(
            AS.FAILED, DeclaredNodeRole.CRITICALITY_UNDECIDED_OPEN),), guards_ok=True))


@dataclass(frozen=True)
class _CandidateDto:
    subject_id: str


@dataclass(frozen=True)
class _PayloadDto:
    candidates: tuple
    truncated: object = False
    has_more: object = False
    is_subset: object = False
    next_page_token: object = None
    total_count: object = 1


class MiraPreReviewF1F2F3(unittest.TestCase):
    """Mira 预审 F1-F3 机械反例（#15 7638887723）：真实函数/DTO，零替身。"""

    def test_f1_truncation_and_legal_empty_fail_closed(self):
        src = node("M05_CANDIDATE", "M05", "M05")
        one = (_CandidateDto("600519.SH"),)
        bad = [
            # DTO 五类信号
            _PayloadDto(one, truncated=True), _PayloadDto(one, has_more=True),
            _PayloadDto(one, is_subset=True),
            _PayloadDto(one, next_page_token="p2"), _PayloadDto(one, total_count=2),
            _PayloadDto(one, total_count="1"), _PayloadDto(one, total_count=True),
            {"wrap": [_PayloadDto(one, truncated=True)],
             "candidates": [{"subject_id": "600519.SH"}]},
            # Mapping 非 bool 真值/畸形（只接受 exact False/None/exact int）
            {"candidates": [{"subject_id": "600519.SH"}], "is_subset": 1},
            {"candidates": [{"subject_id": "600519.SH"}], "has_more": "true"},
            {"candidates": [{"subject_id": "600519.SH"}], "truncated": 0},
            {"candidates": [{"subject_id": "600519.SH"}], "truncated": None},
            {"candidates": [{"subject_id": "600519.SH"}], "next_page_token": 0},
            {"candidates": [{"subject_id": "600519.SH"}], "total_count": "1"},
            {"candidates": [{"subject_id": "600519.SH"}], "total_count": True},
            {"candidates": [{"subject_id": "600519.SH"}], "total_count": 2},
            {"candidates": [{"subject_id": "600519.SH"}], "meta": {"total_count": 5}},
            {"candidates": [{"subject_id": "600519.SH"}], "other": [], "total_count": 1},
            # 合法空集双向矛盾/非 exact bool
            {"candidates": [], "is_verified_legal_empty": False},
            {"candidates": [{"subject_id": "600519.SH"}],
             "is_verified_legal_empty": True},
            {"candidates": [], "is_verified_legal_empty": 1},
            {"candidates": [{"subject_id": "600519.SH"}],
             "is_verified_legal_empty": 0},
        ]
        cyc = {"candidates": [{"subject_id": "600519.SH"}]}
        cyc["self"] = cyc
        bad.append(cyc)
        for payload in bad:
            out = admit_subject_universe(subject_spec(),
                                         subject_facts(payload=payload), src)
            self.assertEqual(("BLOCKED", (), True),
                             (out.branch, out.universe, out.nc2_violation), payload)
        # 正面：DTO 信号全合法、空/非空与标志一致
        self.assertEqual(("600519.SH",), admit_subject_universe(
            subject_spec(), subject_facts(payload=_PayloadDto(one)), src).universe)
        self.assertEqual((), extract_subject_ids(
            {"candidates": [], "is_verified_legal_empty": True},
            "$.candidates[].subject_id"))
        self.assertEqual(("600519.SH",), extract_subject_ids(
            {"candidates": [{"subject_id": "600519.SH"}],
             "is_verified_legal_empty": False, "truncated": False,
             "next_page_token": None, "total_count": 1},
            "$.candidates[].subject_id"))

    def test_h1_payload_whitelist_unknown_rejected(self):
        # Codex 第1轮 H1（#15 7639708416）：规范白名单、未知即拒，零替身
        src, c = node("M05_CANDIDATE", "M05", "M05"), [{"subject_id": "600519.SH"}]

        @dataclass
        class _NonFrozen:
            truncated: object = True

        @dataclass(frozen=True)
        class _ClassSignal:
            x: int = 1
            truncated: ClassVar[bool] = True

        @dataclass(frozen=True)
        class _ClassData:
            x: int = 1
            meta: ClassVar[object] = {"truncated": True}

        @dataclass(frozen=True)
        class _PropSignal:
            x: int = 1

            @property
            def has_more(self):
                return True

        class _Obj:
            has_more = True

        class _Dict(dict):
            pass

        class _List(list):
            pass

        class _Str(str):
            pass

        class _Int(int):
            pass

        class _Tuple(tuple):
            pass

        class _EnumSignal(Enum):
            A = "a"

            @property
            def truncated(self):
                return True

        class _Tz(tzinfo):
            truncated = True

            def utcoffset(self, dt):
                return timedelta(0)

            def tzname(self, dt):
                return "X"

            def dst(self, dt):
                return timedelta(0)

        subs = []
        for v, sig in ((_Dict(), "truncated"), (_List(), "has_more"),
                       (_Str("a"), "truncated"), (_Int(1), "has_more"),
                       (_Tuple(), "is_subset")):
            setattr(v, sig, True); subs.append(v)
        extra = _CandidateDto("600519.SH")
        object.__setattr__(extra, "truncated", True)
        od = OrderedDict(a=1); od.truncated = True
        enum_extra = Enum("_E", {"A": "a"}).A; enum_extra.truncated = True
        bad_metas = [
            {("truncated", True)}, {"a"}, frozenset({("has_more", True)}),
            frozenset({("truncated", False)}), frozenset({("total_count", 1)}),
            frozenset({("next_page_token", "x")}), [("is_subset", True)],
            [{"x": {("is_subset", True)}}], _NonFrozen(), _Obj(), _ClassSignal(),
            _ClassData(), _PropSignal(), extra, od, _EnumSignal.A, enum_extra,
            Counter(a=1), defaultdict(int), deque([1]), bytearray(b"a"),
            (x for x in ()), datetime(2026, 12, 3, tzinfo=_Tz()), *subs,
        ]
        bad = [{"candidates": c, "meta": m} for m in bad_metas] + [
            {"candidates": c, ("truncated", True): 1}, {"candidates": c, 1: "x"},
            {"candidates": c, b"meta": 1}, {"candidates": c, "meta": {1: "x"}},
            {"candidates": {("subject_id", "600519.SH")}},
        ]
        deep = cur = {}
        for _ in range(120):
            cur["n"] = cur = {}
        bad.append({"candidates": c, "meta": deep})
        for payload in bad:
            out = admit_subject_universe(subject_spec(),
                                         subject_facts(payload=payload), src)
            self.assertEqual(("BLOCKED", (), True),
                             (out.branch, out.universe, out.nc2_violation),
                             type(payload.get("meta")).__name__)

        class _Nt(NamedTuple):
            candidates: tuple
            meta: object = None

        meta = MappingProxyType({
            "n": None, "b": True, "i": 1, "f": 1.5, "s": "x", "raw": b"x",
            "dec": Decimal("1.20"), "d": DAY, "dt": CUTOFF, "t": time(15, 0),
            "u": UUID(int=1), "e": AS.COMPLETE,
            "fs": frozenset({"a", 2, Decimal("3"), b"z", DAY}),
            "pair": ("note", 1), "od": OrderedDict(k=(1, 2))})
        benign = [
            {"candidates": c, "meta": meta},
            OrderedDict(candidates=tuple(c), meta=meta),
            MappingProxyType({"candidates": c, "meta": meta}),
            _PayloadDto((_CandidateDto("600519.SH"),)),
            _Nt((_CandidateDto("600519.SH"),), meta),
            {"candidates": c, "truncated": False, "has_more": False,
             "is_subset": False, "next_page_token": None, "total_count": 1,
             "is_verified_legal_empty": False},
        ]
        for payload in benign:   # 良性白名单不得误杀
            out = admit_subject_universe(subject_spec(),
                                         subject_facts(payload=payload), src)
            self.assertEqual(("NONEMPTY", ("600519.SH",), False),
                             (out.branch, out.universe, out.nc2_violation),
                             type(payload).__name__)

    def test_f2_reused_binding_structurally_rb2(self):
        # 翻门后纯谓词认完整 target_scope_key 绑定；不造假端口
        n = node()
        self.assertTrue(M12_DESCRIPTOR_TARGET_SCOPE_KEY_FROZEN)
        self.assertTrue(reused_binding_ok(
            producer_module=n.producer_module, artifact_kind=n.artifact_kind,
            target_scope_key="MARKET_WIDE", trade_date=DAY,
            artifact_status=AS.COMPLETE, digest_publish_eligibility=PE.PUBLISHABLE,
            node=n, scope="MARKET_WIDE", expected_trade_date=DAY))
        cell = classify_reused("RR1", r_bind="RB2")
        self.assertEqual(("R3", ND.NODE_REUSED_PINNED_REJECTED, AS.BLOCKED, False),
                         (cell.cell, cell.disposition, cell.node_status,
                          cell.forward_consumable))
        # 服务层无真实端口：BLOCKED、零 CW、不崩溃
        r = run(reused_pinned_refs=(ExplicitReusedPinnedRefBinding(
            "M02_MARKET", "MARKET_WIDE", "rw:M02:v1"),))
        self.assertEqual((AS.BLOCKED, SaveStatus.NOT_ATTEMPTED, None),
                         (r.assembly_status, r.cw_save_status, r.result_set))

    def test_f3_malformed_collections_blocked_no_exception(self):
        rec, req = recipe(), None
        req = request(rec)
        bad_req, manifest = DC.M14_INVALID_REQUEST_OR_CONTEXT, \
            DC.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION
        cases = [(rec, replace(req, **kw), bad_req) for kw in (
            dict(rs05_snapshot_versions="x"), dict(rs05_snapshot_versions=None),
            dict(rs05_snapshot_versions=list(req.rs05_snapshot_versions)),
            dict(rs05_snapshot_versions=((SnapshotDomain.REGISTRY_LIVE_IDENTITY,),)),
            dict(rs05_snapshot_versions=(("REGISTRY_LIVE_IDENTITY", "v1"),)),
            dict(reused_pinned_refs=None), dict(reused_pinned_refs="x"),
            dict(reused_pinned_refs=("x",)),
            dict(requested_forbidden_gates_or_strategies=None),
            dict(requested_forbidden_gates_or_strategies=123),
            dict(requested_forbidden_gates_or_strategies="x"),
            dict(requested_forbidden_gates_or_strategies=(1,)),
            dict(explicit_input_batches=None), dict(filter_rationale_refs=None),
        )]
        n0 = rec.declared_nodes[0]
        cases += [(replace(rec, **kw), req, manifest) for kw in (
            dict(declared_nodes=None), dict(declared_nodes="x"),
            dict(declared_nodes=list(rec.declared_nodes)),
            dict(declared_nodes=("x",)),
            dict(declared_capability_versions=None),
            dict(declared_capability_versions="x"),
            dict(declared_nodes=(replace(n0, implicated_rs05_domains=None),)),
            dict(declared_nodes=(replace(n0, implicated_rs05_domains="x"),)),
            dict(declared_nodes=(replace(n0, implicated_rs05_domains=("x",)),)),
            dict(declared_nodes=(replace(n0, subject_universe_source="x"),)),
        )]
        cases.append((replace(rec, a12_whitelist_policy=replace(
            rec.a12_whitelist_policy, allowed_params=None)), req,
            DC.M14_INVALID_A12_PARAM_SPEC))
        for rcp, rq, code in cases:
            r = run(rcp, rq)   # 畸形一律 BLOCKED，零异常/零上游/零 CW
            self.assertEqual((AS.BLOCKED, PE.WITHHELD, SaveStatus.NOT_ATTEMPTED, None),
                             (r.assembly_status, r.publish_eligibility,
                              r.cw_save_status, r.result_set), (rcp, rq))
            self.assertIn(code, r.error_codes)


class Stage4PackageB(unittest.TestCase):
    """阶段4包 B 纯探针：真实 DTO/真哈希，零替身；正式正向 NOT_RUN。"""

    def _edge(self, consumer, ref, digest, status=AS.PARTIAL,
              eligibility=PE.PUBLISHABLE_WITH_LIMITS, verdict=None, codes=()):
        from core.contracts.m12 import (
            DependencyHandoverVerdict as V, HandoverEdgeKind,
            HandoverEdgeRecord)
        return HandoverEdgeRecord(
            edge_id=f"edge-{consumer}-{ref}", issued_by_coordinator_id="m12-1",
            bound_consumer_node_id=consumer, bound_principal_id="M14",
            bound_correlation_id="c-stage4",
            edge_kind=HandoverEdgeKind.REQUIRED, opt_fail_policy=None,
            source_channel="PINNED_ASSET",
            asset_category=AssetCategory.CORE_AUTHORITATIVE,
            authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            producer_module="M05", artifact_kind="X", requested_ref=ref,
            echoed_ref=ref, upstream_content_digest=digest,
            read_status=AS.COMPLETE, upstream_artifact_status=status,
            upstream_publish_eligibility=eligibility,
            upstream_has_coexisting_not_evaluable=None,
            coexisting_ne_present=status is AS.NOT_EVALUABLE,
            consumption_cap_reasons=codes,
            verdict=verdict or V.HANDOVER_ALLOW_DEFINITIVE,
            reason_codes=codes)

    def _descriptor(self, node, target, status, eligibility, scope=None):
        from core.contracts.m12 import AssetDescriptor
        ref = f"m12:CORE_AUTHORITATIVE:{node.producer_module}:{node.artifact_kind}:{target}-v1"
        cap = REG.CAPABILITY_VERSION_BY_MODULE[node.producer_module]
        return AssetDescriptor(
            AssetCategory.CORE_AUTHORITATIVE,
            AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, WritePortKind.RW,
            node.producer_module, node.artifact_kind, f"{target}-v1", ref,
            f"subject:{target}", DAY, CUTOFF, "CURRENT_READ",
            cap.contract_version, cap.rule_version, "X-DIGEST-v1",
            hashlib.sha256(ref.encode()).hexdigest(), status, eligibility,
            CUTOFF, scope_version=scope, target_scope_key=target)

    def test_same_universe_function_and_m05_binding(self):
        from core.contracts.m12 import PinnedAssetReadResult
        from engines.support_engine import m14_assembly, subject_universe
        from tests.unit.test_stage4_subject_universe import (
            CUTOFF as UC, make_descriptor, make_payload)
        self.assertIs(m14_assembly.evaluate_m05_candidate_universe,
                      subject_universe.evaluate_m05_candidate_universe)
        payload = make_payload()
        d = make_descriptor(payload)
        node = {n.node_id: n for n in REG.CORE_NODES}["M05_FIXED_CANDIDATES"]
        def problems(desc=d, body=payload, ref=d.pinned_version_ref):
            return reused_binding_problems(
                node=node, target_scope_key="MARKET_WIDE", requested_ref=ref,
                result=PinnedAssetReadResult(
                    AS.COMPLETE, SaveStatus.SAVED, ref,
                    desc.digest_publish_eligibility, desc.artifact_status,
                    desc, body),
                capability=REG.CAPABILITY_VERSION_BY_MODULE["M05"],
                trade_date=DAY, cutoff_at=UC, read_semantics="CURRENT_READ")
        self.assertEqual((), problems())
        for desc in (replace(d, target_scope_key="ML-1"),
                     replace(d, plan_id="DEFAULT_POST_MARKET"),
                     replace(d, scope_version="x"),
                     replace(d, content_digest="0" * 64),
                     replace(d, producer_module="M06")):
            self.assertTrue(problems(desc), desc)
        self.assertTrue(problems(body={"candidates": []}))

    def test_m02_current_read_requires_descriptor_and_all_five_sources(self):
        # Mira #15 7687935739：真实 ProvenanceRecord/InputSourceProvenance，
        # descriptor 与五源全核；任一不满足只落既有 read_semantics 拒识。
        from core.contracts.m12 import AssetDescriptor, PinnedAssetReadResult
        from engines.market_state_engine.m02_market_env import (
            compute_content_digest)
        from engines.support_engine.m14_assembly import _payload_facts
        from tests.unit.test_e2e_stage2_m02m04 import _composite
        body = replace(_composite(), cutoff_at=CUTOFF)
        body = replace(body, content_digest=compute_content_digest(body))
        node = {n.node_id: n for n in REG.CORE_NODES}[
            "M02_MARKET_ENVIRONMENT"]
        ref = ("m12:CORE_AUTHORITATIVE:M02:"
               "MARKET_ENVIRONMENT_COMPOSITE:m02-v1")
        descriptor = AssetDescriptor(
            AssetCategory.CORE_AUTHORITATIVE,
            AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, WritePortKind.RW,
            "M02", "MARKET_ENVIRONMENT_COMPOSITE", "m02-v1", ref,
            "market:m02_market_environment", DAY, CUTOFF, "CURRENT_READ",
            "M02-v0.3", "M02-v0.3", "M02-DIGEST-v2", body.content_digest,
            AS.PARTIAL, PE.PUBLISHABLE_WITH_LIMITS, CUTOFF,
            target_scope_key="MARKET_WIDE")

        def problems(payload=body, desc=descriptor):
            return reused_binding_problems(
                node=node, target_scope_key="MARKET_WIDE", requested_ref=ref,
                result=PinnedAssetReadResult(
                    AS.COMPLETE, SaveStatus.SAVED, ref,
                    desc.digest_publish_eligibility, desc.artifact_status,
                    desc, payload),
                capability=REG.CAPABILITY_VERSION_BY_MODULE["M02"],
                trade_date=DAY, cutoff_at=CUTOFF,
                read_semantics="CURRENT_READ")

        self.assertEqual("CURRENT_READ",
                         _payload_facts(body, "CURRENT_READ")["semantics"])
        self.assertEqual((), problems())
        sources = body.provenance.input_sources
        variants = (
            replace(body, provenance=replace(
                body.provenance, strict_pit=True)),
            replace(body, provenance=replace(
                body.provenance, input_sources=sources[:4])),
            replace(body, provenance=replace(
                body.provenance,
                input_sources=(replace(sources[0],
                                       read_semantics="STRICT_PIT"),)
                + sources[1:])),
        )
        for variant in variants:
            variant = replace(
                variant, content_digest=compute_content_digest(variant))
            self.assertIsNone(
                _payload_facts(variant, "CURRENT_READ")["semantics"])
            self.assertIn("read_semantics", problems(
                variant, replace(descriptor,
                                 content_digest=variant.content_digest)))
        self.assertIsNone(_payload_facts(body, "STRICT_PIT")["semantics"])
        self.assertIn("read_semantics", problems(
            desc=replace(descriptor, read_semantics="STRICT_PIT")))
        # Mira #15 7688098687：exact M02 CompositeStatus 才按值归一；
        # 状态不一致、裸字符串、同值 M05 与 M03 同名枚举均拒识。
        from core.contracts.m03 import CompositeStatus as M03CompositeStatus
        self.assertIs(AS.PARTIAL,
                      _payload_facts(body, "CURRENT_READ")["status"])
        self.assertIn("artifact_status", problems(
            desc=replace(descriptor, artifact_status=AS.COMPLETE)))
        for wrong in ("PARTIAL", AS.PARTIAL, M03CompositeStatus.PARTIAL):
            variant = replace(body, composite_status=wrong)
            self.assertIsNone(
                _payload_facts(variant, "CURRENT_READ")["status"])
            self.assertIn("artifact_status", problems(
                variant))

    def _hard_anchor_descriptor(self):
        from core.contracts.m01 import Diagnostic as Diag
        from core.contracts.m02 import EquityDailyAnchorSnapshot, PublishEligibility as M02PE
        from core.contracts.m12 import AssetDescriptor, PinnedAssetReadResult
        from engines.market_state_engine.m02_equity_anchor import (
            compute_equity_anchor_content_digest)
        body = EquityDailyAnchorSnapshot(
            "EQUITY_DAILY_ANCHOR_SNAPSHOT", DAY, CUTOFF, "000001.SZ", None,
            Decimal("12.1800"), Decimal("12.2000"), Decimal("12.0200"),
            Decimal("12.1000"), Decimal("12.1100"), Decimal("-0.0826"),
            Decimal("1"), Decimal("2"), "src", "read", "PARTIAL",
            "CURRENT_READ", None, None, "M02-v0.3",
            "M02-EQUITY-ANCHOR-v0.1", AS.PARTIAL, M02PE.WITHHELD, M02PE.WITHHELD,
            (Diag("UNKNOWN_NAME", "x"),), "0" * 64)
        body = replace(body, content_digest=compute_equity_anchor_content_digest(body))
        ref = "m12:CORE_AUTHORITATIVE:M02:EQUITY_DAILY_ANCHOR_SNAPSHOT:anchor-v1"
        d = AssetDescriptor(
            AssetCategory.CORE_AUTHORITATIVE,
            AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, WritePortKind.RW,
            "M02", "EQUITY_DAILY_ANCHOR_SNAPSHOT", "anchor-v1", ref,
            "equity:000001.SZ", DAY, CUTOFF, "CURRENT_READ", "M02-v0.3",
            "M02-EQUITY-ANCHOR-v0.1", "M02-EQUITY-ANCHOR-DIGEST-v1",
            body.content_digest, AS.PARTIAL, PE.WITHHELD, CUTOFF,
            limitations_and_open_disclosures=(
                "WITHHELD internal acceptance asset; never formal "
                "consumption or publication",),
            target_scope_key="000001.SZ")
        def problems(desc=d):
            return hard_anchor_binding_problems(
                requested_ref=ref, result=PinnedAssetReadResult(
                    AS.COMPLETE, SaveStatus.SAVED, ref, PE.WITHHELD,
                    AS.PARTIAL, desc, body),
                trade_date=DAY, cutoff_at=CUTOFF,
                read_semantics="CURRENT_READ")
        self.assertEqual((), problems())
        self.assertTrue(problems(replace(d, target_scope_key="000002.SZ")))
        self.assertTrue(problems(replace(d, limitations_and_open_disclosures=())))
        return d

    def test_hard_anchor_narrow_binding(self):
        self.assertEqual("000001.SZ", self._hard_anchor_descriptor().target_scope_key)

    def test_attestation_consumption_and_edges(self):
        from core.contracts.m12 import (
            M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH,
            M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY,
            DependencyHandoverVerdict as V, SubjectUniverseAttestation,
            VerifiedSubjectUniverse, WholeNodeAggregationResult)
        from tests.unit.test_stage4_subject_universe import (
            CUTOFF as UC, make_descriptor, make_payload)
        payload, source = make_payload(), REG.M05_CANDIDATE_UNIVERSE_SOURCE
        d = make_descriptor(payload)
        ev = evaluate_m05_candidate_universe(
            payload=payload, descriptor=d, source=source, trade_date=DAY,
            cutoff_at=UC, read_semantics="CURRENT_READ")
        a = SubjectUniverseAttestation(
            "att-1", "M14", "c-stage4", d.pinned_version_ref,
            d.content_digest, REG.PREDICATE_ID, REG.PREDICATE_VERSION,
            REG.PREDICATE_DIGEST, source.subject_id_field_path,
            ev.universe_digest, ev.partition_digest)
        v = VerifiedSubjectUniverse(a, ev.universe_ids, ev.eligible_ids,
                                    ev.skipped_live_existing_ids)
        kw = dict(attestation=a, m05_ref=d.pinned_version_ref,
                  m05_digest=d.content_digest, source=source,
                  principal_id="M14", correlation_id="c-stage4", evaluation=ev)
        self.assertEqual((), verified_universe_problems(v, **kw))
        self.assertTrue(verified_universe_problems(
            replace(v, eligible_ids=v.eligible_ids[:-1]), **kw))
        self.assertTrue(verified_universe_problems(v, **{**kw, "correlation_id": "x"}))
        # PA7 状态性拒可披露且聚合 REJECT 不是装配失败；绑定码恒拒
        code = M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY
        edge = self._edge("M07_MARKET_RECOGNITION", "ref-1", D1, AS.UNKNOWN,
                          PE.WITHHELD, V.HANDOVER_REJECT_BLOCKED, (code,))
        self.assertEqual((), handover_edge_problems(
            edge, consumer_node_id="M07_MARKET_RECOGNITION",
            upstream_ref="ref-1", content_digest=D1, principal_id="M14",
            correlation_id="c-stage4"))
        bad = replace(edge, reason_codes=(M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH,))
        self.assertTrue(handover_edge_problems(
            bad, consumer_node_id="M07_MARKET_RECOGNITION",
            upstream_ref="ref-1", content_digest=D1, principal_id="M14",
            correlation_id="c-stage4"))
        agg = WholeNodeAggregationResult(
            "M07_MARKET_RECOGNITION", V.HANDOVER_REJECT_BLOCKED, False,
            AS.BLOCKED, PE.WITHHELD, (edge,), (), ())
        self.assertEqual((), whole_node_aggregation_problems(
            agg, consumer_node_id="M07_MARKET_RECOGNITION", edges=(edge,)))
        self.assertTrue(whole_node_aggregation_problems(
            replace(agg, prerequisite_edge_records=()),
            consumer_node_id="M07_MARKET_RECOGNITION", edges=(edge,)))
        sem = semantic_edge_projection(
            edge, edge_class=AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE,
            upstream_ref_or_rs05_key="ref-1")
        self.assertNotIn(edge.edge_id, str(sem))

    def test_assembly_core_gaps_natural_key_and_cw_surface(self):
        from core.contracts.m12 import (
            DependencyHandoverVerdict as V, ExecutionContext,
            FormalHistorySnapshotEnvelope, SubjectUniverseAttestation,
            VerifiedSubjectUniverse)
        from engines.support_engine.stage4_identity import (
            derive_result_set_version)
        nodes = {n.node_id: n for n in REG.CORE_NODES}
        anchor_d = self._hard_anchor_descriptor()
        specs = [("M02_MARKET_ENVIRONMENT", "MARKET_WIDE", AS.PARTIAL,
                  PE.PUBLISHABLE_WITH_LIMITS, None),
                 ("M05_FIXED_CANDIDATES", "MARKET_WIDE", AS.PARTIAL,
                  PE.PUBLISHABLE_WITH_LIMITS, None),
                 ("M06_INDUSTRY_LOGIC", "1001", AS.NOT_EVALUABLE,
                  PE.WITHHELD, "m05-v1"),
                 ("M07_MARKET_RECOGNITION", "1001", AS.UNKNOWN,
                  PE.WITHHELD, "m05-v1"),
                 ("M08_MAINLINE_ADJUDICATION", "MARKET_WIDE", AS.BLOCKED,
                  PE.WITHHELD, "m05-v1")]
        records, descriptors, edges, scopes = [], [], [], {}
        for node_id, target, status, elig, scope in specs:
            node = nodes[node_id]
            d = self._descriptor(node, target, status, elig, scope)
            codes = (("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",)
                     if status in (AS.BLOCKED, AS.UNKNOWN) else
                     ("M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP",)
                     if status is AS.NOT_EVALUABLE else ())
            verdict = (V.HANDOVER_REJECT_BLOCKED if codes and status
                       is not AS.NOT_EVALUABLE else
                       V.HANDOVER_PASS_NOT_EVALUABLE
                       if status is AS.NOT_EVALUABLE else
                       V.HANDOVER_ALLOW_DEFINITIVE)
            edge = self._edge(node_id, d.pinned_version_ref,
                              d.content_digest, status, elig, verdict, codes)
            records.append(reused_record(
                node, target, d, edge,
                REG.CAPABILITY_VERSION_BY_MODULE[node.producer_module]))
            descriptors.append(d); edges.append(edge)
            scopes[(node_id, target)] = scope
        for node_id in ("M06_INDUSTRY_LOGIC", "M07_MARKET_RECOGNITION"):
            node = nodes[node_id]
            records.append(skipped_record(
                node, "3003",
                REG.CAPABILITY_VERSION_BY_MODULE[node.producer_module]))
        a = SubjectUniverseAttestation(
            "att-1", "M14", "c-stage4", descriptors[1].pinned_version_ref,
            descriptors[1].content_digest, REG.PREDICATE_ID,
            REG.PREDICATE_VERSION, REG.PREDICATE_DIGEST,
            REG.M05_UNIVERSE_FIELD_PATH, D1, D1)
        verified = VerifiedSubjectUniverse(a, ("1001", "3003"), ("1001",),
                                           ("3003",))
        env = FormalHistorySnapshotEnvelope(
            AS.COMPLETE, SnapshotDomain.REGISTRY_LIVE_IDENTITY, "rs05-v1",
            DAY, CUTOFF, "CURRENT_READ", "OWNER_ATTESTED", None, False,
            records=({"mainline_id": "ML-1", "is_live": True},
                     {"mainline_id": "ML-2", "is_live": False}))
        base = dict(
            run_id="r-stage4", correlation_id="c-stage4",
            verified_caller_principal=REG.M14_PRINCIPAL,
            declared_caller_id="M14",
            execution_mode=ExecutionMode.PRODUCTION_LOCAL, trade_date=DAY,
            cutoff_at=CUTOFF, read_semantics="CURRENT_READ", purpose="TEST",
            plan_id=REG.PLAN_ID, plan_version=REG.PLAN_VERSION,
            rs05_snapshot_versions=(
                (SnapshotDomain.REGISTRY_LIVE_IDENTITY, "rs05-v1"),),
            recipe_parameters={"recipe_digest": REG.RECIPE_DIGEST},
            filter_rationale_refs=REG.FILTER_RATIONALE_REFS)
        version = derive_result_set_version(
            plan_id=REG.PLAN_ID, plan_version=REG.PLAN_VERSION,
            recipe_kind=REG.RECIPE_KIND, scope_tag=REG.SCOPE_TAG,
            trade_date=DAY, cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
            recipe_digest=REG.RECIPE_DIGEST,
            rs05_snapshot_versions=base["rs05_snapshot_versions"],
            reused_refs=tuple((r.node_id, r.target_scope_key,
                               r.pinned_version_ref, r.upstream_content_digest)
                              for r in records if r.pinned_version_ref),
            restricted_disclosure_refs=((
                REG.HARD_ANCHOR_NODE_ID, "000001.SZ",
                anchor_d.pinned_version_ref, anchor_d.content_digest),),
            explicit_input_batches=(),
            filter_rationale_refs=REG.FILTER_RATIONALE_REFS,
            parent_result_set_version_ref=None)
        req = PostMarketAssemblyRequest(
            **base, result_set_version=version,
            restricted_disclosure_refs=(ExplicitRestrictedDisclosureRefBinding(
                REG.HARD_ANCHOR_DISCLOSURE_ID, "000001.SZ",
                anchor_d.pinned_version_ref),))
        live = project_live_anchor(env, "rs05-v1", req)
        self.assertEqual(("ML-1",), live.verified_live_mainline_ids)
        anchor_edge = self._edge(
            REG.HARD_ANCHOR_NODE_ID, anchor_d.pinned_version_ref,
            anchor_d.content_digest, AS.PARTIAL, PE.WITHHELD,
            V.HANDOVER_REJECT_BLOCKED,
            ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",))
        rs = build_stage4_result_set(
            request=req, recipe=REG.RECIPE, live=live,
            records=tuple(records), scope_versions=scopes,
            hard_anchor_audit=AuditOnlyPinnedRefEntry(
                REG.HARD_ANCHOR_SLOT_ID, REG.HARD_ANCHOR_NODE_ID,
                "000001.SZ", "M02", "EQUITY_DAILY_ANCHOR_SNAPSHOT",
                DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY,
                ND.RESTRICTED_PINNED_DISCLOSURE_AUDIT,
                anchor_d.pinned_version_ref, anchor_d.content_digest),
            semantic_edges=tuple(semantic_edge_projection(
                e, edge_class=AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE,
                upstream_ref_or_rs05_key=e.requested_ref) for e in edges),
            attested_universes={"M06_INDUSTRY_LOGIC": verified,
                                "M07_MARKET_RECOGNITION": verified})
        self.assertEqual((AS.BLOCKED, PE.WITHHELD),
                         (rs.assembly_status, rs.digest_publish_eligibility))
        self.assertEqual(rs.content_digest, compute_result_set_digest(rs))
        self.assertEqual(2, sum(r.node_assembly_disposition
                                is ND.SKIPPED_LIVE_EXISTING_AUTHORITATIVE
                                for r in rs.result_set_manifest))
        self.assertEqual({None}, {e.scope_version for e in rs.pinned_module_refs
                                  if e.node_id.startswith(("M02", "M05"))})
        gap_codes = [g.gap_code for g in rs.explicit_gaps_and_disclosures]
        self.assertNotIn(DC.M14_REUSED_PINNED_VALID, gap_codes)
        self.assertEqual(4, gap_codes.count(DC.M14_OPTIONAL_MODULE_NOT_SUPPLIED))
        self.assertEqual(1, gap_codes.count(DC.M14_NO_SUPPLY_PORT_DISCLOSURE))
        self.assertEqual(1, gap_codes.count(DC.M14_RESTRICTED_PINNED_DISCLOSURE))
        m = REG.M14_M12_PRINCIPAL
        ctx = ExecutionContext("r-stage4", "c-stage4", m, "M14", m.caller_kind,
                               m.execution_mode_bound, DAY, CUTOFF,
                               "CURRENT_READ", "TEST", REG.PLAN_ID,
                               REG.PLAN_VERSION)
        save = build_cw_save_request(
            context=ctx, request=req, recipe=REG.RECIPE, result_set=rs,
            descriptors=tuple([*descriptors, anchor_d]),
            hard_anchor_descriptor=anchor_d, live_envelope=env,
            rs05_version="rs05-v1", edges=tuple([*edges, anchor_edge]))
        self.assertEqual((REG.CW_SUBJECT_REF, version, None, None, False),
                         (save.subject_ref, save.natural_version_key,
                          save.scope_version, save.parent_version_ref,
                          save.contains_formal_state_mutation_intent))
        self.assertIn("rs05:REGISTRY_LIVE_IDENTITY:rs05-v1",
                      save.upstream_pinned_refs)
        self.assertEqual(len(descriptors) + 2, len(save.evidence_refs))
        self.assertTrue(any(e.content_hash is None
                            and e.verification_limit_note
                            for e in save.evidence_refs))
        self.assertIn(anchor_d.limitations_and_open_disclosures[0],
                      save.limitations_and_open_disclosures)
        # split 前断言：scope 键缺失明示失败，不回 None 回归
        with self.assertRaises(ValueError):
            split_refs(tuple(records), nodes, {})


if __name__ == "__main__":
    unittest.main()
