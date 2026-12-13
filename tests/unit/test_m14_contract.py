"""M14 层1 离线合同验收（Contract §6.1/§6.2+附表 A）。

逐格 166 真实可达终态（99+39+15+13）+92 don't-care 单列、19 态
NodeAssemblyDisposition、全量 43 M14DiagnosticCode 1:1、GV-01..03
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

DAY = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 16, 0, tzinfo=timezone(timedelta(hours=8)))
D1 = "826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9"

GV_RAW = (
    '{"a12_comparison_binding":null,"assembly_status":"PARTIAL","asset_category":"APPLICATION_WORKSHOP","audit_only_pinned_refs":[],"authority_class":"WORKSHOP_APPLICATION_STUDY","capability_versions":{"M03":{"contract_version":"M03-v0.1.6","rule_version":"M03-v0.1.6"},"M05":{"contract_version":"M05-v0.1.2","rule_version":"M05-v0.1"},"M09":{"contract_version":"M09-v0.1.1","rule_version":"M09-v0.1"}},"cutoff_at":"2026-12-03T08:00:00.000000Z","digest_publish_eligibility":"PUBLISHABLE_WITH_LIMITS","digest_schema_version":"M14-DIGEST-v1","explicit_gaps_and_disclosures":[{"affected_downstream_nodes":["M09_E1","M10_E1","M10_E2","M11_E1"],"gap_code":"M14_VERIFIED_ZERO_LIVE_SKIP","node_id":"M09_E1","reason_text":"全市场无过滤RS-05确证0 Live合法空日，在位主线节点按S1合法跳过","target_scope_key":"LIVE_MAINLINES_ALL"}],"filter_rationale_refs":["AP-R25a:DEFAULT_POST_MARKET_RECIPE:v1"],"formal_history_anchors":{"full_market_live_anchor":{"cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":null,"echoed_snapshot_version":"rs05-live-20261203-v1","echoed_trade_date":"2026-12-03","expected_as_of_basis":null,"expected_trade_date":"2026-12-03","filter_scope":"FULL_MARKET_UNFILTERED","is_verified_legal_empty":true,"live_anchor_verdict":"VERIFIED_ZERO_LIVE","read_semantics":"CURRENT_READ","read_status":"COMPLETE","requested_snapshot_version":"rs05-live-20261203-v1","snapshot_domain":"REGISTRY_LIVE_IDENTITY","verified_live_mainline_ids":[],"version_and_date_binding_verified":true},"implicated_rs05_anchors":[{"anchor_verdict":"ANCHOR_COMPLETE","cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":"T_MINUS_1_POOL_BASELINE","echoed_snapshot_version":"rs05-obspool-20261203-v1","echoed_trade_date":"2026-12-03","expected_as_of_basis":"T_MINUS_1_POOL_BASELINE","expected_trade_date":"2026-12-03","is_verified_legal_empty":true,"read_semantics":"CURRENT_READ","read_status":"COMPLETE","requested_snapshot_version":"rs05-obspool-20261203-v1","snapshot_domain":"OBSERVATION_POOL_T_MINUS_1","version_and_date_binding_verified":true}]},"handover_edges":[{"coexisting_ne_present":false,"consumer_node_id":"M05_CANDIDATE","edge_class":"WHOLE_NODE_PREREQUISITE","semantic_reason_codes":[],"upstream_ref_or_rs05_key":"rs05:REGISTRY_LIVE_IDENTITY:rs05-live-20261203-v1","verdict":"HANDOVER_ALLOW_DEFINITIVE"}],"has_coexisting_not_evaluable":false,"parent_result_set_version_ref":null,"pinned_module_refs":[{"artifact_kind":"M03_OBJECT_RESULT","capability_contract_version":"M03-v0.1.6","capability_rule_version":"M03-v0.1.6","content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","node_id":"M03_CAND_EQUITY","pinned_version_ref":"rw:M03:M03_OBJECT_RESULT:600519.SH:2026-12-03:v1","producer_module":"M03","scope_version":null,"slot_id":"M03_TECH","target_scope_key":"600519.SH","upstream_artifact_status":"COMPLETE","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"artifact_kind":"FIXED_CANDIDATE_SET","capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","node_id":"M05_CANDIDATE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","scope_version":"cand-v1","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","upstream_artifact_status":"PARTIAL","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE_WITH_LIMITS"}],"plan_id":"DEFAULT_POST_MARKET","plan_version":"1.0.0","read_semantics":"CURRENT_READ","recipe_kind":"DEFAULT_POST_MARKET_RECIPE","recipe_parameters":{"synthetic_app_filter_param_placeholder":"SYNTHETIC_PARAM_BASELINE"},"result_set_manifest":[{"capability_contract_version":"M03-v0.1.6","capability_rule_version":"M03-v0.1.6","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"CANDIDATE_EQUITY_TECH","forward_consumable":true,"node_assembly_disposition":"NODE_EXECUTED_VALID_SAVED","node_id":"M03_CAND_EQUITY","node_status":"COMPLETE","pinned_version_ref":"rw:M03:M03_OBJECT_RESULT:600519.SH:2026-12-03:v1","producer_module":"M03","rw_save_status":"SAVED","slot_id":"M03_TECH","target_scope_key":"600519.SH","track_id":"TRACK_3_THEME","upstream_artifact_status":"COMPLETE","upstream_content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"HOTSPOT_CANDIDATE_DISCOVERY","forward_consumable":true,"node_assembly_disposition":"NODE_EXECUTED_VALID_SAVED","node_id":"M05_CANDIDATE","node_status":"PARTIAL","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","rw_save_status":"SAVED","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","track_id":"TRACK_3_THEME","upstream_artifact_status":"PARTIAL","upstream_content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE_WITH_LIMITS"},{"capability_contract_version":"M09-v0.1.1","capability_rule_version":"M09-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":["M14_VERIFIED_ZERO_LIVE_SKIP"],"entry_kind":"M09_E1_SINGLE_MAINLINE_CYCLE","forward_consumable":false,"node_assembly_disposition":"SKIPPED_VERIFIED_ZERO_LIVE","node_id":"M09_E1","node_status":"NOT_EVALUABLE","pinned_version_ref":null,"producer_module":"M09","rw_save_status":"NOT_ATTEMPTED","slot_id":"M09_CYCLE","target_scope_key":"LIVE_MAINLINES_ALL","track_id":"TRACK_4_LIVE","upstream_artifact_status":null,"upstream_content_digest":null,"upstream_has_coexisting_not_evaluable":null,"upstream_publish_eligibility":null}],"result_set_version":"r26-20261203-v1","safety_guardrails":{"business_calculation_performed":false,"formal_cmd_triggered":false,"formal_state_mutated":false,"m13_auto_triggered":false,"rw_write_attempted":false},"scope_tag":"DEFAULT_POST_MARKET_RECIPE","trade_date":"2026-12-03"}',
    '{"a12_comparison_binding":null,"assembly_status":"PARTIAL","asset_category":"APPLICATION_WORKSHOP","audit_only_pinned_refs":[{"artifact_kind":"M06_LIVE_REEVAL_SYN","content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","declared_role":"OPTIONAL_IN_RECIPE","node_assembly_disposition":"NODE_EXECUTED_CAP_VIOLATION_BLOCKED","node_id":"M06_LIVE_OPT","pinned_version_ref":"rw:M06:M06_LIVE_REEVAL_SYN:ML-2026-001:2026-12-03:v1","producer_module":"M06","slot_id":"M06_LIVE","target_scope_key":"ML-2026-001"}],"authority_class":"WORKSHOP_APPLICATION_STUDY","capability_versions":{"M05":{"contract_version":"M05-v0.1.2","rule_version":"M05-v0.1"},"M06":{"contract_version":"M06-v0.1.1-DESIGN","rule_version":"M06-v0.1"}},"cutoff_at":"2026-12-03T08:00:00.000000Z","digest_publish_eligibility":"PUBLISHABLE_WITH_LIMITS","digest_schema_version":"M14-DIGEST-v1","explicit_gaps_and_disclosures":[{"affected_downstream_nodes":["M09_E1"],"gap_code":"M14_NODE_CAP_VIOLATION_BLOCKED","node_id":"M06_LIVE_OPT","reason_text":"可选节点在D2封顶下越顶输出COMPLETE，拦截为BLOCKED并移出pinned_module_refs仅留审计引用","target_scope_key":"ML-2026-001"}],"filter_rationale_refs":["AP-R25a:DEFAULT_POST_MARKET_RECIPE:v1"],"formal_history_anchors":{"full_market_live_anchor":{"cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":null,"echoed_snapshot_version":"rs05-live-20261203-v2","echoed_trade_date":"2026-12-03","expected_as_of_basis":null,"expected_trade_date":"2026-12-03","filter_scope":"FULL_MARKET_UNFILTERED","is_verified_legal_empty":false,"live_anchor_verdict":"VERIFIED_HAS_LIVE","read_semantics":"CURRENT_READ","read_status":"COMPLETE","requested_snapshot_version":"rs05-live-20261203-v2","snapshot_domain":"REGISTRY_LIVE_IDENTITY","verified_live_mainline_ids":["ML-2026-001"],"version_and_date_binding_verified":true},"implicated_rs05_anchors":[]},"handover_edges":[{"coexisting_ne_present":true,"consumer_node_id":"M06_LIVE_OPT","edge_class":"WHOLE_NODE_PREREQUISITE","semantic_reason_codes":["M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP"],"upstream_ref_or_rs05_key":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","verdict":"HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP"}],"has_coexisting_not_evaluable":false,"parent_result_set_version_ref":null,"pinned_module_refs":[{"artifact_kind":"FIXED_CANDIDATE_SET","capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","node_id":"M05_CANDIDATE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","scope_version":"cand-v1","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","upstream_artifact_status":"COMPLETE","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"}],"plan_id":"DEFAULT_POST_MARKET","plan_version":"1.0.0","read_semantics":"CURRENT_READ","recipe_kind":"DEFAULT_POST_MARKET_RECIPE","recipe_parameters":{},"result_set_manifest":[{"capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"HOTSPOT_CANDIDATE_DISCOVERY","forward_consumable":true,"node_assembly_disposition":"NODE_EXECUTED_VALID_SAVED","node_id":"M05_CANDIDATE","node_status":"COMPLETE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","rw_save_status":"SAVED","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","track_id":"TRACK_3_THEME","upstream_artifact_status":"COMPLETE","upstream_content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"capability_contract_version":"M06-v0.1.1-DESIGN","capability_rule_version":"M06-v0.1","declared_role":"OPTIONAL_IN_RECIPE","diagnostic_codes":["M14_NODE_CAP_VIOLATION_BLOCKED"],"entry_kind":"LIVE_MAINLINE_INDUSTRY_REEVAL","forward_consumable":false,"node_assembly_disposition":"NODE_EXECUTED_CAP_VIOLATION_BLOCKED","node_id":"M06_LIVE_OPT","node_status":"BLOCKED","pinned_version_ref":"rw:M06:M06_LIVE_REEVAL_SYN:ML-2026-001:2026-12-03:v1","producer_module":"M06","rw_save_status":"SAVED","slot_id":"M06_LIVE","target_scope_key":"ML-2026-001","track_id":"TRACK_4_LIVE","upstream_artifact_status":"COMPLETE","upstream_content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"}],"result_set_version":"r26-20261203-capv-v1","safety_guardrails":{"business_calculation_performed":false,"formal_cmd_triggered":false,"formal_state_mutated":false,"m13_auto_triggered":false,"rw_write_attempted":false},"scope_tag":"DEFAULT_POST_MARKET_RECIPE","trade_date":"2026-12-03"}',
    '{"a12_comparison_binding":null,"assembly_status":"UNKNOWN","asset_category":"APPLICATION_WORKSHOP","audit_only_pinned_refs":[],"authority_class":"WORKSHOP_APPLICATION_STUDY","capability_versions":{"M05":{"contract_version":"M05-v0.1.2","rule_version":"M05-v0.1"},"M09":{"contract_version":"M09-v0.1.1","rule_version":"M09-v0.1"}},"cutoff_at":"2026-12-03T08:00:00.000000Z","digest_publish_eligibility":"PUBLISHABLE_WITH_LIMITS","digest_schema_version":"M14-DIGEST-v1","explicit_gaps_and_disclosures":[{"affected_downstream_nodes":["M09_E1","M10_E1","M10_E2","M11_E1"],"gap_code":"M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED","node_id":"M09_E1","reason_text":"全市场RS-05 Live锚规范UNKNOWN，在位入口节点零调用零RW落UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED","target_scope_key":"LIVE_MAINLINES_ALL"}],"filter_rationale_refs":["AP-R25a:DEFAULT_POST_MARKET_RECIPE:v1"],"formal_history_anchors":{"full_market_live_anchor":{"cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":null,"echoed_snapshot_version":"rs05-live-20261203-unk","echoed_trade_date":"2026-12-03","expected_as_of_basis":null,"expected_trade_date":"2026-12-03","filter_scope":"FULL_MARKET_UNFILTERED","is_verified_legal_empty":null,"live_anchor_verdict":"LIVE_SNAPSHOT_UNKNOWN","read_semantics":"CURRENT_READ","read_status":"UNKNOWN","requested_snapshot_version":"rs05-live-20261203-unk","snapshot_domain":"REGISTRY_LIVE_IDENTITY","verified_live_mainline_ids":[],"version_and_date_binding_verified":true},"implicated_rs05_anchors":[]},"handover_edges":[],"has_coexisting_not_evaluable":false,"parent_result_set_version_ref":null,"pinned_module_refs":[{"artifact_kind":"FIXED_CANDIDATE_SET","capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","node_id":"M05_CANDIDATE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","scope_version":"cand-v1","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","upstream_artifact_status":"COMPLETE","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"}],"plan_id":"DEFAULT_POST_MARKET","plan_version":"1.0.0","read_semantics":"CURRENT_READ","recipe_kind":"DEFAULT_POST_MARKET_RECIPE","recipe_parameters":{},"result_set_manifest":[{"capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"HOTSPOT_CANDIDATE_DISCOVERY","forward_consumable":true,"node_assembly_disposition":"NODE_EXECUTED_VALID_SAVED","node_id":"M05_CANDIDATE","node_status":"COMPLETE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","rw_save_status":"SAVED","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","track_id":"TRACK_3_THEME","upstream_artifact_status":"COMPLETE","upstream_content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"capability_contract_version":"M09-v0.1.1","capability_rule_version":"M09-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":["M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED"],"entry_kind":"M09_E1_SINGLE_MAINLINE_CYCLE","forward_consumable":false,"node_assembly_disposition":"UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED","node_id":"M09_E1","node_status":"UNKNOWN","pinned_version_ref":null,"producer_module":"M09","rw_save_status":"NOT_ATTEMPTED","slot_id":"M09_CYCLE","target_scope_key":"LIVE_MAINLINES_ALL","track_id":"TRACK_4_LIVE","upstream_artifact_status":null,"upstream_content_digest":null,"upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":null}],"result_set_version":"r26-20261203-unklive-v1","safety_guardrails":{"business_calculation_performed":false,"formal_cmd_triggered":false,"formal_state_mutated":false,"m13_auto_triggered":false,"rw_write_attempted":false},"scope_tag":"DEFAULT_POST_MARKET_RECIPE","trade_date":"2026-12-03"}',
    '{"a12_comparison_binding":{"baseline_param_value":"SYNTHETIC_PARAM_BASELINE","baseline_pinned_result_set_ref":"cw:M14:AP_R26_POST_MARKET_RESULT_SET:DEFAULT_POST_MARKET:1.0.0:2026-12-03:r26-20261203-v1","baseline_plan_id":"DEFAULT_POST_MARKET","baseline_plan_version":"1.0.0","baseline_verified_saved_digest":"9bec94fc3f880939b24f410b2b0eeb28b26ae33571a28d9f4d4be6e4258450e7","core_and_baseline_unmutated_verified":true,"experiment_param_value":"SYNTHETIC_PARAM_VARIANT","experiment_plan_id":"A12_COMPARE_EXP_SYNTHETIC","experiment_plan_version":"1.0.0","shared_capability_versions_verified":true,"shared_pinned_refs_exact_match_verified":true,"single_varied_param_name":"synthetic_app_filter_param_placeholder","zero_new_rw_execution_verified":true},"assembly_status":"PARTIAL","asset_category":"APPLICATION_WORKSHOP","audit_only_pinned_refs":[],"authority_class":"WORKSHOP_APPLICATION_STUDY","capability_versions":{"M03":{"contract_version":"M03-v0.1.6","rule_version":"M03-v0.1.6"},"M05":{"contract_version":"M05-v0.1.2","rule_version":"M05-v0.1"},"M09":{"contract_version":"M09-v0.1.1","rule_version":"M09-v0.1"}},"cutoff_at":"2026-12-03T08:00:00.000000Z","digest_publish_eligibility":"PUBLISHABLE_WITH_LIMITS","digest_schema_version":"M14-DIGEST-v1","explicit_gaps_and_disclosures":[{"affected_downstream_nodes":["M09_E1","M10_E1","M10_E2","M11_E1"],"gap_code":"M14_VERIFIED_ZERO_LIVE_SKIP","node_id":"M09_E1","reason_text":"全市场无过滤RS-05确证0 Live合法空日，在位主线节点按S1合法跳过","target_scope_key":"LIVE_MAINLINES_ALL"}],"filter_rationale_refs":["A12:SYNTHETIC_SINGLE_PARAM_COMPARE:v1"],"formal_history_anchors":{"full_market_live_anchor":{"cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":null,"echoed_snapshot_version":"rs05-live-20261203-v1","echoed_trade_date":"2026-12-03","expected_as_of_basis":null,"expected_trade_date":"2026-12-03","filter_scope":"FULL_MARKET_UNFILTERED","is_verified_legal_empty":true,"live_anchor_verdict":"VERIFIED_ZERO_LIVE","read_semantics":"CURRENT_READ","read_status":"COMPLETE","requested_snapshot_version":"rs05-live-20261203-v1","snapshot_domain":"REGISTRY_LIVE_IDENTITY","verified_live_mainline_ids":[],"version_and_date_binding_verified":true},"implicated_rs05_anchors":[{"anchor_verdict":"ANCHOR_COMPLETE","cutoff_at":"2026-12-03T08:00:00.000000Z","echoed_as_of_basis":"T_MINUS_1_POOL_BASELINE","echoed_snapshot_version":"rs05-obspool-20261203-v1","echoed_trade_date":"2026-12-03","expected_as_of_basis":"T_MINUS_1_POOL_BASELINE","expected_trade_date":"2026-12-03","is_verified_legal_empty":true,"read_semantics":"CURRENT_READ","read_status":"COMPLETE","requested_snapshot_version":"rs05-obspool-20261203-v1","snapshot_domain":"OBSERVATION_POOL_T_MINUS_1","version_and_date_binding_verified":true}]},"handover_edges":[{"coexisting_ne_present":false,"consumer_node_id":"M05_CANDIDATE","edge_class":"WHOLE_NODE_PREREQUISITE","semantic_reason_codes":[],"upstream_ref_or_rs05_key":"rs05:REGISTRY_LIVE_IDENTITY:rs05-live-20261203-v1","verdict":"HANDOVER_ALLOW_DEFINITIVE"}],"has_coexisting_not_evaluable":false,"parent_result_set_version_ref":null,"pinned_module_refs":[{"artifact_kind":"M03_OBJECT_RESULT","capability_contract_version":"M03-v0.1.6","capability_rule_version":"M03-v0.1.6","content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","node_id":"M03_CAND_EQUITY","pinned_version_ref":"rw:M03:M03_OBJECT_RESULT:600519.SH:2026-12-03:v1","producer_module":"M03","scope_version":null,"slot_id":"M03_TECH","target_scope_key":"600519.SH","upstream_artifact_status":"COMPLETE","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"artifact_kind":"FIXED_CANDIDATE_SET","capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","node_id":"M05_CANDIDATE","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","scope_version":"cand-v1","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","upstream_artifact_status":"PARTIAL","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE_WITH_LIMITS"}],"plan_id":"A12_COMPARE_EXP_SYNTHETIC","plan_version":"1.0.0","read_semantics":"CURRENT_READ","recipe_kind":"A12_PARAM_COMPARE","recipe_parameters":{"synthetic_app_filter_param_placeholder":"SYNTHETIC_PARAM_VARIANT"},"result_set_manifest":[{"capability_contract_version":"M03-v0.1.6","capability_rule_version":"M03-v0.1.6","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"CANDIDATE_EQUITY_TECH","forward_consumable":true,"node_assembly_disposition":"NODE_REUSED_PINNED_VALID","node_id":"M03_CAND_EQUITY","node_status":"COMPLETE","pinned_version_ref":"rw:M03:M03_OBJECT_RESULT:600519.SH:2026-12-03:v1","producer_module":"M03","rw_save_status":"SAVED","slot_id":"M03_TECH","target_scope_key":"600519.SH","track_id":"TRACK_3_THEME","upstream_artifact_status":"COMPLETE","upstream_content_digest":"4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE"},{"capability_contract_version":"M05-v0.1.2","capability_rule_version":"M05-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":[],"entry_kind":"HOTSPOT_CANDIDATE_DISCOVERY","forward_consumable":true,"node_assembly_disposition":"NODE_REUSED_PINNED_VALID","node_id":"M05_CANDIDATE","node_status":"PARTIAL","pinned_version_ref":"rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1","producer_module":"M05","rw_save_status":"SAVED","slot_id":"M05_CANDIDATE","target_scope_key":"MARKET_WIDE","track_id":"TRACK_3_THEME","upstream_artifact_status":"PARTIAL","upstream_content_digest":"826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9","upstream_has_coexisting_not_evaluable":false,"upstream_publish_eligibility":"PUBLISHABLE_WITH_LIMITS"},{"capability_contract_version":"M09-v0.1.1","capability_rule_version":"M09-v0.1","declared_role":"REQUIRED_IN_RECIPE","diagnostic_codes":["M14_VERIFIED_ZERO_LIVE_SKIP"],"entry_kind":"M09_E1_SINGLE_MAINLINE_CYCLE","forward_consumable":false,"node_assembly_disposition":"SKIPPED_VERIFIED_ZERO_LIVE","node_id":"M09_E1","node_status":"NOT_EVALUABLE","pinned_version_ref":null,"producer_module":"M09","rw_save_status":"NOT_ATTEMPTED","slot_id":"M09_CYCLE","target_scope_key":"LIVE_MAINLINES_ALL","track_id":"TRACK_4_LIVE","upstream_artifact_status":null,"upstream_content_digest":null,"upstream_has_coexisting_not_evaluable":null,"upstream_publish_eligibility":null}],"result_set_version":"a12-20261203-exp-v1","safety_guardrails":{"business_calculation_performed":false,"formal_cmd_triggered":false,"formal_state_mutated":false,"m13_auto_triggered":false,"rw_write_attempted":false},"scope_tag":"A12_PARAM_COMPARE_EXPERIMENT","trade_date":"2026-12-03"}',
)
DIAGNOSTIC_TABLE = ('M14_INVALID_REQUEST_OR_CONTEXT', 'M14_INVALID_CUTOFF', 'M14_INVALID_READ_SEMANTICS', 'M14_IMPLICIT_LATEST_OR_TMP_FORBIDDEN', 'M14_FORBIDDEN_SCHEDULE_OR_BACKFILL_GATE', 'M14_DEFERRED_STRATEGY_OR_PHASE1B_FORBIDDEN', 'M14_CORE_RULE_OVERRIDE_FORBIDDEN', 'M14_PERMISSION_DENIED', 'M14_READONLY_MODE_WRITE_DENIED', 'M14_FORMAL_CMD_BOUNDARY_VIOLATION', 'M14_DELEGATION_UNAUTHORIZED', 'M14_CROSS_PRINCIPAL_EDGE_REPLAY_DENIED', 'M14_RECIPE_UNAPPROVED_OR_UNKNOWN', 'M14_SCOPE_TAG_RECIPE_MISMATCH', 'M14_CW_ISOLATION_OR_BOUNDARY_VIOLATION', 'M14_INVALID_A12_PARAM_SPEC', 'M14_A12_BASELINE_READ_FAILED', 'M14_A12_BASELINE_UNSAVED_OR_INVALID', 'M14_A12_SHARED_REUSE_OR_VERSION_MISMATCH', 'M14_RS05_ANCHOR_READ_FAILED', 'M14_RS05_ANCHOR_BLOCKED_OR_INVALID_SHAPE', 'M14_RS05_LIVE_FILTER_SCOPE_VIOLATION', 'M14_VERIFIED_ZERO_LIVE_SKIP', 'M14_OPTIONAL_NODE_NOT_ENABLED', 'M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED', 'M14_UPSTREAM_DEPENDENCY_FAILED', 'M14_UPSTREAM_DEPENDENCY_BLOCKED', 'M14_NODE_CAP_VIOLATION_BLOCKED', 'M14_NODE_UNSAVED_NOT_PUBLISHED', 'M14_NODE_EXECUTION_FAILED_UNSAVED', 'M14_NODE_RW_SAVE_FAILED', 'M14_REUSED_PINNED_READ_FAILED', 'M14_REUSED_PINNED_REJECTED', 'M14_SLOT_SCOPE_UNIQUENESS_VIOLATION', 'M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION', 'M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID', 'M14_SLOT_CRITICALITY_LIST_UNAPPROVED', 'M14_DIGEST_CANONICALIZATION_FAILED', 'M12_DIGEST_VERIFIER_UNFROZEN', 'M12_VERSION_CONFLICT', 'M12_DIGEST_PAYLOAD_MISMATCH', 'M14_CW_SAVE_FAILED', 'M14_M13_HANDOFF_GATED_OPEN_M14_01')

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
        self.assertEqual(set(ND), disps)          # 19 态 1:1 闭合
        self.assertEqual(19, len(ND))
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
        self.assertFalse(any(c.m13_handoff_ready for c in cells))  # OPEN-01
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
        self.assertEqual(43, len(DC))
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
        self.assertFalse(CLOSED_PREDICATE_REGISTRY_GOVERNANCE_FROZEN)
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
        self.assertIn(DC.M14_READONLY_MODE_WRITE_DENIED,
                      r.result_set.result_set_manifest[0].diagnostic_codes)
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
        self.assertEqual(ND.UPSTREAM_DEPENDENCY_BLOCKED,
                         r.result_set.result_set_manifest[0].node_assembly_disposition)
        self.assertIn(DC.M14_DELEGATION_UNAUTHORIZED, r.error_codes)
        self.assertIn(DC.M14_SLOT_CRITICALITY_LIST_UNAPPROVED, r.error_codes)
        self.assertEqual((SaveStatus.SAVE_FAILED, PE.NOT_PUBLISHED, AS.FAILED),
                         (r.cw_save_status, r.publish_eligibility, r.job_status))
        self.assertIn(DC.M12_DIGEST_VERIFIER_UNFROZEN, r.error_codes)
        self.assertEqual((False, False, False),
                         (r.delivery_ref.cw_saved_readable,
                          r.delivery_ref.m13_handoff_ready,
                          r.delivery_ref.m13_auto_triggered))
        self.assertFalse(any(vars(r.result_set.safety_guardrails).values()))
        self.assertEqual(r.result_set.content_digest,
                         compute_result_set_digest(r.result_set))
        r2 = run(rec, verified_caller_principal=p)  # WA0
        self.assertEqual((SaveStatus.NOT_ATTEMPTED, PE.WITHHELD),
                         (r2.cw_save_status, r2.publish_eligibility))

    def test_anchor_failure_isolation_and_reused(self):  # T03/T04/T08 服务层
        # 历史口如实 None：主锚 FAILED(FA4)，M02 零 RS-05 仍独立留痕 N2b
        nodes = (node(), node("M09_E1", "M09", "M09",
                              card=NodeScopeCardinality.PER_LIVE_MAINLINE, live=True),
                 node("M11_E2", "M11", "M11",
                      implicated_rs05_domains=(SnapshotDomain.OBSERVATION_POOL_T_MINUS_1,)))
        r = run(recipe(nodes))
        by = {x.node_id: x for x in r.result_set.result_set_manifest}
        self.assertEqual(AS.FAILED, r.assembly_status)
        self.assertEqual(ND.UPSTREAM_DEPENDENCY_BLOCKED,
                         by["M02_MARKET"].node_assembly_disposition)
        self.assertEqual((ND.UPSTREAM_DEPENDENCY_FAILED, "LIVE_MAINLINES_ALL"),
                         (by["M09_E1"].node_assembly_disposition,
                          by["M09_E1"].target_scope_key))
        self.assertEqual(ND.UPSTREAM_DEPENDENCY_FAILED,
                         by["M11_E2"].node_assembly_disposition)
        r = run(reused_pinned_refs=(ExplicitReusedPinnedRefBinding(
            "M02_MARKET", "MARKET_WIDE", "rw:M02:v1"),))
        self.assertEqual(ND.NODE_REUSED_PINNED_READ_FAILED,
                         r.result_set.result_set_manifest[0].node_assembly_disposition)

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
        r = run(recipe_parameters=original)
        original["a"]["b"].append(99); original["s"].add(99); original["new"] = 1
        self.assertEqual((1, 2), r.result_set.recipe_parameters["a"]["b"])
        self.assertNotIn("new", r.result_set.recipe_parameters)
        self.assertEqual(r.result_set.content_digest,
                         compute_result_set_digest(r.result_set))
        with self.assertRaises(TypeError):
            r.result_set.recipe_parameters["x"] = 1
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
        # 纯谓词：含 target_scope_key 且其余全对亦恒 False（不造假端口；
        # 真实上游 RR1 服务级正向/绑定路径不可达，如实未覆盖）
        n = node()
        self.assertFalse(M12_DESCRIPTOR_TARGET_SCOPE_KEY_FROZEN)
        self.assertFalse(reused_binding_ok(
            producer_module=n.producer_module, artifact_kind=n.artifact_kind,
            target_scope_key="MARKET_WIDE", trade_date=DAY,
            artifact_status=AS.COMPLETE, digest_publish_eligibility=PE.PUBLISHABLE,
            node=n, scope="MARKET_WIDE", expected_trade_date=DAY))
        cell = classify_reused("RR1", r_bind="RB2")
        self.assertEqual(("R3", ND.NODE_REUSED_PINNED_REJECTED, AS.BLOCKED, False),
                         (cell.cell, cell.disposition, cell.node_status,
                          cell.forward_consumable))
        # 服务层真实 DTO+端口如实缺失：完整终态不崩溃
        r = run(reused_pinned_refs=(ExplicitReusedPinnedRefBinding(
            "M02_MARKET", "MARKET_WIDE", "rw:M02:v1"),))
        self.assertEqual(ND.NODE_REUSED_PINNED_READ_FAILED,
                         r.result_set.result_set_manifest[0].node_assembly_disposition)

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


if __name__ == "__main__":
    unittest.main()
