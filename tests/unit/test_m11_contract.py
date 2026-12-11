"""M11 Contract v0.1.2 §6.1 offline deterministic tests (U-M11-01..34).

Zero mock/stub/fake/fallback: every case constructs frozen contract DTOs and
calls the real ``evaluate_*`` engine functions (or the real Service on an A0
request that must make zero upstream calls, with ``None`` ports).  Contract
items that the frozen DTOs cannot express, or whose stated shape is
unreachable under the contract's own gates, are explicit ``skip`` tests
naming the gap -- never simulated.

Thresholds are never re-invented here: inputs use contract-stated values
(5 yuan price gate, streak >= 2, route criteria as upstream VALID facts).
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from itertools import product
from pathlib import Path
import hashlib
import json
import re
import unittest

from core.contracts.m01 import Diagnostic
from core.contracts.m11 import *  # noqa: F403 - frozen contract vocabulary
from engines.theme_engine.m11_strong_stock import (
    M11StrongStockServiceImpl,
    aggregate_batch_status,
    canonical_digest_preimage,
    compute_content_digest,
    evaluate_independent_two_board_observation,
    evaluate_mainline_pool_admission,
    evaluate_pool_lifecycle_study,
    evaluate_two_board_item,
    finalize_handover,
    validate_research_boundary,
)

A = ArtifactStatus  # noqa: F405
E = PublishEligibility  # noqa: F405
H = HardGateOutcome  # noqa: F405
MS = M03MetricFieldStatus  # noqa: F405
T = date(2026, 12, 3)
TZ8 = timezone(timedelta(hours=8))
CUT = datetime(2026, 12, 3, 16, 35, tzinfo=TZ8)  # == 08:35Z
EARLY = datetime(2026, 12, 2, 16, 0, tzinfo=TZ8)
ML = "ML-1"
GENE, TREND, ZJ = PATH_ID_GENE, PATH_ID_STRONG_TREND, PATH_ID_ZHONGJUN  # noqa: F405
ALL_PATHS = (GENE, TREND, ZJ)
FROZEN = StrongV17GateStatus.FROZEN_VERIFIED  # noqa: F405
PENDING = StrongV17GateStatus.CONTRACT_AUDIT_PENDING  # noqa: F405


def fact(sid="600001.SH", **kw):
    d = dict(
        stock_id=sid, m01_fact_status=A.COMPLETE, security_attr_status=A.COMPLETE,
        board=SecurityBoard.MAIN, is_st=False, halt_status=None,  # noqa: F405
        price_daily_status=A.COMPLETE, unadjusted_close_price="18.5",
        df07_limit_status=A.COMPLETE, is_limit_up_t=True, is_limit_up_t_minus_1=True,
        streak_days=2, daily_amount_yuan="100000000", pre_close_price="17",
        lu_count_6d=2, lu_window_6d_has_unknown=False, lu_count_7d=2,
        broken_board_status=TriStateEval.FALSE,  # noqa: F405
    )
    d.update(kw)
    return M01StockAdmissionFactView(**d)  # noqa: F405


def not_lu(sid="600001.SH", **kw):
    kw.setdefault("lu_count_6d", 1)
    kw.setdefault("lu_count_7d", 1)
    return fact(sid, is_limit_up_t=False, is_limit_up_t_minus_1=False, streak_days=0, **kw)


def comps(**kw):
    """All-VALID passing M03 components; callers break exactly one thing."""
    d = {}
    for name, value in (
        ("ma5_3d_above", True), ("ma5_10_20_bull", True), ("ma150_20d_down", False),
        ("hard2_support_break", False), ("high_volume_unbroken", True),
        ("new_high_60d_in_20d", True), ("ma30w_rising", True),
    ):
        d[f"{name}_status"], d[f"{name}_value"] = MS.VALID, value
    d.update(
        channel_state_status=MS.VALID, channel_state_value=ChannelStateKind.CONFIRMED_OUT,  # noqa: F405
        volume_pattern_status=MS.VALID, volume_pattern_label="放量上涨",
        pullback_status_status=MS.VALID, pullback_status_label="缩量回踩",
        breakout_status_status=MS.VALID, breakout_status_label="放量突破",
        position_label_status=MS.VALID, position_label_value="突破前高",
        trend_score_status=MS.VALID, trend_score_value="85",
    )
    d.update(kw)
    return M03E1TechnicalComponentsView(**d)  # noqa: F405


def binding(sid, channel=None):
    if channel is None:
        channel = (M03BindingChannel.PINNED_SAVED_RESULT if sid.endswith(".SH")  # noqa: F405
                   else M03BindingChannel.SOURCE_PERMISSION_BLOCK_AUDIT)  # noqa: F405
    if channel is M03BindingChannel.PINNED_SAVED_RESULT:  # noqa: F405
        return M03StockBinding(sid, channel, m03_pinned_version_ref=f"m12:m03:20261203:{sid}:v1")  # noqa: F405
    return M03StockBinding(sid, channel,  # noqa: F405
                           m03_permission_block_audit_ref=f"m03:audit:perm-block:20261203:{sid}:v1")


def m03_view(sid, **kw):
    d = dict(
        pinned_version_ref=f"m12:m03:20261203:{sid}:v1", save_status=SaveStatus.SAVED,  # noqa: F405
        publish_eligibility=E.PUBLISHABLE, composite_status=A.COMPLETE, stock_id=sid,
        exchange="SSE", trade_date=T, cutoff_at=CUT, read_semantics="CURRENT_READ",
        rc03_1_status=A.COMPLETE, rc03_2_status=A.COMPLETE,
        rc5_below_ma10_status=MS.VALID, rc5_below_ma10_value=False,
        e1_technical_components=comps(),
    )
    d.update(kw)
    return M03StockTechnicalView(**d)  # noqa: F405


def m03_read(sid, read_status=A.COMPLETE, **kw):
    return PinnedM03ReadResult(read_status, m03_view(sid, **kw))  # noqa: F405


def audit_read(sid, read_status=A.COMPLETE, **kw):
    d = dict(
        audit_ref=f"m03:audit:perm-block:20261203:{sid}:v1", stock_id=sid,
        exchange="SZSE" if sid.endswith(".SZ") else "BSE", trade_date=T, cutoff_at=CUT,
        read_semantics="CURRENT_READ", m03_composite_status=A.BLOCKED,
        m03_publish_eligibility=E.WITHHELD, m03_result_usage="AUDIT_RECORD_ONLY",
        m03_save_status=SaveStatus.NOT_ATTEMPTED, m03_pinned_version_ref=None,  # noqa: F405
        m03_block_reason_code="BLOCKED_SOURCE_PERMISSION", m03_contract_version="M03-v0.1.6",
    )
    d.update(kw)
    return PinnedM03PermissionBlockAuditReadResult(read_status, M03PermissionBlockAuditView(**d))  # noqa: F405


def calendar(**kw):
    d = dict(read_status=A.COMPLETE, exchange="SSE", trade_date=T, is_open=True,
             prev_trade_date=date(2026, 12, 2))
    d.update(kw)
    return CalendarDayView(**d)  # noqa: F405


def rec(sid="600001.SH", domain=ML, path=GENE, **kw):
    d = dict(
        qualification_key=QualificationKey(sid, QualificationDomainType.MAINLINE, domain, path),  # noqa: F405
        admitted_trade_date=date(2026, 11, 28), cmd_applied_at=EARLY, is_effective=True,
        origin_attribution=f"{domain}:{path}", record_source="M12_FORMAL_CMD",
    )
    d.update(kw)
    return ActivePoolQualificationRecordView(**d)  # noqa: F405


def ind_rec(sid="600001.SH", **kw):
    kw.setdefault("origin_attribution", "INDEPENDENT_TWO_BOARD:2026-12-02")
    return rec(sid, qualification_key=QualificationKey(  # noqa: F405
        sid, QualificationDomainType.INDEPENDENT_TWO_BOARD,  # noqa: F405
        INDEPENDENT_TWO_BOARD_DOMAIN_ID, INDEPENDENT_TWO_BOARD_PATH_ID), **kw)  # noqa: F405


def pool_snapshot(records=(), version="m12:pool-t1:20261203:v1", **kw):
    d = dict(read_status=A.COMPLETE, pool_snapshot_version=version, trade_date=T, cutoff_at=CUT,
             read_semantics="CURRENT_READ", snapshot_as_of_basis=POOL_SNAPSHOT_BASIS_T_MINUS_1,  # noqa: F405
             contains_same_day_t_cmd_changes=False, active_records=tuple(records))
    d.update(kw)
    return PinnedPoolSnapshotReadResult(**d)  # noqa: F405


def role_record(sid="600001.SH", role="FORMAL_LEADER", mainline=ML, **kw):
    d = dict(role_record_id=f"role:{mainline}:{sid}:{role}", mainline_id=mainline, stock_id=sid,
             role_type=role, effective_from=date(2026, 11, 25), cmd_applied_at=EARLY,
             is_cmd_effective=True, record_source="M12_FORMAL_CMD")
    d.update(kw)
    return FormalRoleRecordView(**d)  # noqa: F405


def role_snapshot(entries=(), **kw):
    d = dict(read_status=A.COMPLETE, role_snapshot_version="m12:role-t1:20261203:v1", trade_date=T,
             cutoff_at=CUT, read_semantics="CURRENT_READ",
             snapshot_as_of_basis=ROLE_SNAPSHOT_BASIS_T_MINUS_1,  # noqa: F405
             contains_same_day_t_cmd_changes=False, entries=tuple(entries))
    d.update(kw)
    return PinnedRoleSnapshotReadResult(**d)  # noqa: F405


def role_entry(mainline=ML, active=(), revoked=(), state=None):
    if state is None:
        state = FormalRolePresenceState.PRESENT if active else FormalRolePresenceState.LEGALLY_NO_ROLE  # noqa: F405
    return MainlineRoleSnapshotEntry(mainline, state, tuple(active), tuple(revoked))  # noqa: F405


def fade_record(mainline=ML, state=None, **kw):
    state = state or FormalFadeRecordState.LIVE_EXISTING  # noqa: F405
    d = dict(mainline_id=mainline, fade_state=state, record_source="M12_FORMAL_CMD")
    if state is FormalFadeRecordState.EXITED_FORMAL_FADE:  # noqa: F405
        d.update(formal_fade_record_ref=f"m12:fade-cmd:{mainline}:20261203",
                 ap_r11b_confirmed=True, live_exit_cmd_applied=True,
                 cmd_applied_at=datetime(2026, 12, 3, 15, 30, tzinfo=TZ8))
    d.update(kw)
    return MainlineFormalFadeRecordView(**d)  # noqa: F405


def batch_of(facts, **kw):
    d = dict(read_status=A.COMPLETE, trade_date=T, read_semantics="CURRENT_READ",
             market_df07_available=True, stock_facts=tuple(facts))
    d.update(kw)
    return M01StockBatchReadResult(**d)  # noqa: F405


# ---------------------------------------------------------------- E2 helper
def e2_request(ids, **kw):
    d = dict(trade_date=T, cutoff_at=CUT, run_id="run-e2", purpose="unit",
             observation_pool_snapshot_version="m12:obs-2b-t1:20261203:v1",
             universe_scope_ref="universe:a-share:20261203:unit",
             universe_stock_ids=tuple(ids), persist_to_m12=False)
    d.update(kw)
    return IndependentTwoBoardObservationRequest(**d)  # noqa: F405


def run_e2(facts=(), *, ids=None, pool=(), pool_snap=None, batch=None, request=None, cal=None):
    facts = tuple(facts)
    ids = tuple(ids) if ids is not None else tuple(sorted(f.stock_id for f in facts))
    return evaluate_independent_two_board_observation(
        request or e2_request(ids), calendar=cal or calendar(),
        pool_snapshot=pool_snap or pool_snapshot(pool, "m12:obs-2b-t1:20261203:v1"),
        stock_batch=batch if batch is not None else batch_of(facts))


# ---------------------------------------------------------------- E1 helper
def run_e1(facts=(), *, members=None, paths=(GENE,), gate=FROZEN, components=None,
           reads=None, bindings=None, support=1, support_unknown=False, roles=(),
           revoked=(), role_state=None, pool=(), live=None, pool_snap=None,
           role_snap=None, m09=None, batch=None, cal=None, req=None, mainline=ML):
    """Real E1. ``support`` limit-up members make board effect provably TRUE
    (contract: >=2 limit-ups); ``support_unknown`` keeps them non-definitive."""
    facts = list(facts)
    supports = []
    for i in range(support):
        sid = f"60099{7 + i}.SH"
        kw = dict(is_limit_up_t_minus_1=False, streak_days=1, lu_count_6d=1, lu_count_7d=1,
                  daily_amount_yuan=str(1000 + i))
        if support_unknown:
            kw.update(price_daily_status=A.UNKNOWN, unadjusted_close_price="18.5")
        supports.append(fact(sid, **kw))
    all_facts = facts + supports
    members = tuple(members) if members is not None else tuple(sorted(f.stock_id for f in all_facts))
    if bindings is None:
        bindings = tuple(binding(s) for s in members)
    req_d = dict(
        trade_date=T, cutoff_at=CUT, run_id="run-e1", purpose="unit", target_mainline_id=mainline,
        live_snapshot_version="m12:live:20261203:v1", pool_snapshot_version="m12:pool-t1:20261203:v1",
        role_snapshot_version="m12:role-t1:20261203:v1",
        m09_e1_pinned_version_ref=f"m12:m09-e1:20261203:{mainline}:v1",
        target_path_ids=tuple(paths), m03_stock_bindings=tuple(bindings),
        strong_v17_gate_status=gate, persist_to_m12=False)
    req_d.update(req or {})
    request = MainlinePoolAdmissionRequest(**req_d)  # noqa: F405
    if live is None:
        live = PinnedLiveSnapshotReadResult(  # noqa: F405
            A.COMPLETE, "m12:live:20261203:v1", T, CUT, "CURRENT_READ",
            (LiveScopeEntryView(mainline, True, "scope:v1", members, True),))  # noqa: F405
    if m09 is None:
        m09 = m09_read(mainline=mainline)
    comp_map = {}
    if isinstance(components, dict):
        comp_map = components
    elif components is not None and facts:
        comp_map = {facts[0].stock_id: components}
    read_map = {}
    for b in bindings:
        if reads is not None and b.stock_id in reads:
            read_map[b.stock_id] = reads[b.stock_id]
        elif b.binding_channel is M03BindingChannel.PINNED_SAVED_RESULT:  # noqa: F405
            read_map[b.stock_id] = m03_read(
                b.stock_id, e1_technical_components=comp_map.get(b.stock_id, comps()))
        else:
            read_map[b.stock_id] = audit_read(b.stock_id)
    return evaluate_mainline_pool_admission(
        request, calendar=cal or calendar(), live_snapshot=live,
        pool_snapshot=pool_snap or pool_snapshot(pool),
        role_snapshot=role_snap or role_snapshot([role_entry(mainline, roles, revoked, role_state)]),
        m09_read=m09, stock_batch=batch if batch is not None else batch_of(all_facts),
        m03_reads=read_map)


def m09_read(mainline=ML, read_status=A.COMPLETE, **kw):
    d = dict(pinned_version_ref=f"m12:m09-e1:20261203:{mainline}:v1", save_status=SaveStatus.SAVED,  # noqa: F405
             publish_eligibility=E.PUBLISHABLE, artifact_status=A.COMPLETE,
             entry_kind="E1_SINGLE_CYCLE", mainline_id=mainline, scope_version="scope:v1",
             trade_date=T, cutoff_at=CUT, read_semantics="CURRENT_READ",
             has_coexisting_not_evaluable=False)
    d.update(kw)
    return PinnedM09E1ReadResult(read_status, M09SingleCycleView(**d))  # noqa: F405


def e1_item(out, sid="600001.SH", path=GENE):
    return next(x for x in out.artifact.admission_items
                if x.qualification_key.stock_id == sid and x.qualification_key.path_id == path)


# ---------------------------------------------------------------- E3 helper
def e3_request(bindings, **kw):
    d = dict(trade_date=T, cutoff_at=CUT, run_id="run-e3", purpose="unit",
             pool_snapshot_version="m12:pool-t1:20261203:v1",
             role_snapshot_version="m12:role-t1:20261203:v1",
             formal_fade_snapshot_version="m12:formal-fade:20261203:v1",
             m03_stock_bindings=tuple(bindings), persist_to_m12=False)
    d.update(kw)
    return PoolLifecycleStudyRequest(**d)  # noqa: F405


def run_e3(records, *, reads=None, m03_kw=None, bindings=None, role_entries=None,
           fade_entries=None, pool_snap=None, role_snap=None, fade_snap=None, req=None, cal=None):
    records = tuple(records)
    sids = sorted({r.qualification_key.stock_id for r in records})
    if bindings is None:
        bindings = tuple(binding(s) for s in sids)
    mainlines = sorted({r.qualification_key.domain_id for r in records
                        if r.qualification_key.domain_type is QualificationDomainType.MAINLINE})  # noqa: F405
    if role_entries is None:
        role_entries = [role_entry(m) for m in mainlines]
    if fade_entries is None:
        fade_entries = [fade_record(m) for m in mainlines]
    read_map = {}
    for b in bindings:
        if reads is not None and b.stock_id in reads:
            read_map[b.stock_id] = reads[b.stock_id]
        elif b.binding_channel is M03BindingChannel.PINNED_SAVED_RESULT:  # noqa: F405
            read_map[b.stock_id] = m03_read(b.stock_id, **(m03_kw or {}).get(b.stock_id, {}))
        else:
            read_map[b.stock_id] = audit_read(b.stock_id)
    if fade_snap is None:
        fade_snap = PinnedFormalFadeSnapshotReadResult(  # noqa: F405
            A.COMPLETE, "m12:formal-fade:20261203:v1", T, CUT, "CURRENT_READ", tuple(fade_entries))
    return evaluate_pool_lifecycle_study(
        e3_request(bindings, **(req or {})), calendar=cal or calendar(),
        pool_snapshot=pool_snap or pool_snapshot(records),
        role_snapshot=role_snap or role_snapshot(role_entries),
        fade_snapshot=fade_snap, m03_reads=read_map)


def e3_item(out, sid="600001.SH", domain=None):
    return next(x for x in out.artifact.lifecycle_items
                if x.qualification_key.stock_id == sid
                and (domain is None or x.qualification_key.domain_id == domain))


MA10_TRUE = dict(rc5_below_ma10_status=MS.VALID, rc5_below_ma10_value=True)
WIN_LT10 = dict(rc5_below_ma10_status=MS.NOT_EVALUABLE, rc5_below_ma10_value=None,
                rc5_below_ma10_reason="WINDOW_INSUFFICIENT")


# Contract §4.2 synthetic fixture preimages, embedded verbatim (no Mac path,
# no network).  U-M11-22 asserts their bytes/SHA and canonical re-serialisation;
# these are fixture assertions, not engine outputs (see the GV tests).
GV1_FIXTURE = '{"admission_items":[{"admission_disposition":"BLOCKED","eligible_for_ap_r6_submission":false,"extended_hard_gates_audit":null,"hard_gate_audit":{"board":"MAIN","category_gate_outcome":"PASS","close_price":"15.2","is_st":false,"m01_evidence_refs":["m01:daily:20261203:000001.SZ","m01:sec_attr:20261203:000001.SZ"],"overall_outcome":"PASS","price_gate_outcome":"PASS","reason_codes":[]},"has_coexisting_not_evaluable":false,"item_status":"BLOCKED","primary_mainline_id":"ML-2026-001","primary_mainline_rank_key":null,"qualification_key":{"domain_id":"ML-2026-001","domain_type":"MAINLINE","path_id":"PATH_GENE","stock_id":"000001.SZ"},"reason_codes":["M11_M03_NON_SSE_BLOCKED"],"requires_ap_r6_authorization":true,"review_flags":[],"route_evaluation_audit":{"c_volume_price_health_status":"BLOCKED","f10_source_status":"SOURCE_RETIRED","gene_pass_count_known_true":null,"gene_position_floor_status":null,"gene_rule_a_status":null,"gene_rule_b_status":null,"gene_rule_c_status":"BLOCKED","gene_rule_d_status":"BLOCKED","m03_permission_block_audit_ref":"m03:audit:perm-block:20261203:000001.SZ:v1","m03_pinned_version_ref":null,"m09_e1_pinned_version_ref":"m12:m09-e1:20261203:ML-2026-001:v1","open_gate_codes":["OPEN-M11-01:PENDING_TARGETED_VERIFICATION"],"path_kind":"SPECULATIVE_GENE_ROUTE","review_flags":[],"route_outcome":"BLOCKED","strong_trend_amount_rank_top3_status":null,"strong_trend_ma30w_rising_status":null,"strong_trend_ma5_3d_status":null,"strong_trend_seven_156_status":null,"tushare_large_net_yuan":"42000000","zhongjun_alive_status":null,"zhongjun_board_effect_status":null,"zhongjun_identity_status":null,"zhongjun_not_faded_status":null}},{"admission_disposition":"ALREADY_IN_POOL_SKIPPED","eligible_for_ap_r6_submission":false,"extended_hard_gates_audit":null,"hard_gate_audit":null,"has_coexisting_not_evaluable":false,"item_status":"COMPLETE","primary_mainline_id":"ML-2026-001","primary_mainline_rank_key":null,"qualification_key":{"domain_id":"ML-2026-001","domain_type":"MAINLINE","path_id":"PATH_GENE","stock_id":"600001.SH"},"reason_codes":["M11_ALREADY_IN_POOL_SKIPPED"],"requires_ap_r6_authorization":true,"review_flags":[],"route_evaluation_audit":null},{"admission_disposition":"EXCLUDED_BY_HARD_GATE","eligible_for_ap_r6_submission":false,"extended_hard_gates_audit":null,"hard_gate_audit":{"board":"MAIN","category_gate_outcome":"PASS","close_price":"4.2","is_st":false,"m01_evidence_refs":["m01:daily:20261203:600002.SH","m01:sec_attr:20261203:600002.SH"],"overall_outcome":"REJECT","price_gate_outcome":"REJECT","reason_codes":["PRICE_GATE_LT5"]},"has_coexisting_not_evaluable":false,"item_status":"COMPLETE","primary_mainline_id":"ML-2026-001","primary_mainline_rank_key":null,"qualification_key":{"domain_id":"ML-2026-001","domain_type":"MAINLINE","path_id":"PATH_GENE","stock_id":"600002.SH"},"reason_codes":["PRICE_GATE_LT5"],"requires_ap_r6_authorization":true,"review_flags":[],"route_evaluation_audit":null},{"admission_disposition":"NOT_EVALUABLE_RULE_PENDING","eligible_for_ap_r6_submission":false,"extended_hard_gates_audit":null,"hard_gate_audit":{"board":"MAIN","category_gate_outcome":"PASS","close_price":"18.5","is_st":false,"m01_evidence_refs":["m01:daily:20261203:600003.SH","m01:sec_attr:20261203:600003.SH"],"overall_outcome":"PASS","price_gate_outcome":"PASS","reason_codes":[]},"has_coexisting_not_evaluable":true,"item_status":"NOT_EVALUABLE","primary_mainline_id":"ML-2026-001","primary_mainline_rank_key":null,"qualification_key":{"domain_id":"ML-2026-001","domain_type":"MAINLINE","path_id":"PATH_STRONG_TREND","stock_id":"600003.SH"},"reason_codes":["STRONG_V17_CONTRACT_GATE_PENDING"],"requires_ap_r6_authorization":true,"review_flags":[],"route_evaluation_audit":{"c_volume_price_health_status":null,"f10_source_status":"SOURCE_RETIRED","gene_pass_count_known_true":null,"gene_position_floor_status":null,"gene_rule_a_status":null,"gene_rule_b_status":null,"gene_rule_c_status":null,"gene_rule_d_status":null,"m03_permission_block_audit_ref":null,"m03_pinned_version_ref":"m12:m03:20261203:600003.SH:v1","m09_e1_pinned_version_ref":"m12:m09-e1:20261203:ML-2026-001:v1","open_gate_codes":["OPEN-M11-01:PENDING_TARGETED_VERIFICATION"],"path_kind":"STRONG_TREND_ROUTE","review_flags":[],"route_outcome":"NOT_EVALUABLE","strong_trend_amount_rank_top3_status":"NOT_EVALUABLE","strong_trend_ma30w_rising_status":"NOT_EVALUABLE","strong_trend_ma5_3d_status":"NOT_EVALUABLE","strong_trend_seven_156_status":"NOT_EVALUABLE","tushare_large_net_yuan":"86000000","zhongjun_alive_status":null,"zhongjun_board_effect_status":null,"zhongjun_identity_status":null,"zhongjun_not_faded_status":null}}],"artifact_status":"PARTIAL","ch3_base_ref":"project-control/pan-hou-fu-pan/scripts/ch3_base/ch3_base.py@a703f306fbc5546ad6a0470c4876248da2a4d7ab","component_statuses":[{"component":"ADMISSION_AND_BINDING","reason_code":null,"status":"COMPLETE"},{"component":"INVARIANT_AND_HANDOVER","reason_code":null,"status":"COMPLETE"},{"component":"MAINLINE_ADMISSION_ENGINE","reason_code":"M11_STRONG_V17_CONTRACT_GATE_PENDING","status":"PARTIAL"},{"component":"REQUEST_GUARD","reason_code":null,"status":"COMPLETE"}],"cutoff_at":"2026-12-03T08:30:00.000000Z","diagnostics":[{"code":"M11_F10_SOURCE_RETIRED","field":"f10_source_status","key":["ML-2026-001","600003.SH"],"message":"M01 FLOW.F10.NET is SOURCE_RETIRED; preserved as disclosure without failing."},{"code":"M11_M03_NON_SSE_BLOCKED","field":"route_evaluation_audit","key":["ML-2026-001","000001.SZ","PATH_GENE"],"message":"SZSE stock M03 BLOCKED_SOURCE_PERMISSION verified via SOURCE_PERMISSION_BLOCK_AUDIT; localized BLOCKED without M01 direct bypass."},{"code":"M11_STRONG_V17_CONTRACT_GATE_PENDING","field":"route_evaluation_audit","key":["ML-2026-001","600003.SH","PATH_STRONG_TREND"],"message":"OPEN-M11-01 strong v1.7 gate pending targeted verification; positive route admission remains fail-closed NOT_EVALUABLE."}],"digest_publish_eligibility":"PUBLISHABLE_WITH_LIMITS","digest_schema_version":"M11-DIGEST-v1","entry_kind":"E1_MAINLINE_POOL_ADMISSION","formal_cmd_triggered":false,"formal_pool_mutated":false,"has_coexisting_not_evaluable":true,"live_snapshot_version":"m12:live:20261203:v1","m03_permission_block_audit_refs":["m03:audit:perm-block:20261203:000001.SZ:v1"],"m03_pinned_version_refs":["m12:m03:20261203:600003.SH:v1"],"m09_e1_pinned_version_ref":"m12:m09-e1:20261203:ML-2026-001:v1","mainline_id":"ML-2026-001","open_rule_disclosures":["OPEN-M11-01:PENDING_TARGETED_VERIFICATION","OPEN-M11-01:TRIAL_P_PARAMS_NOT_FINALIZED"],"platform_support_ref":"project-control/pan-hou-fu-pan/scripts/ch3_base/platform_support.py@a3c440621dcc8e75f8e89af07394b59c0c8b782c","pool_size_diagnostic":{"is_hard_cap":false,"reference_mean_10d":100,"rolling_10d_observed_count":null,"truncation_applied":false},"pool_snapshot_version":"m12:pool-t1:20261203:v1","read_semantics":"CURRENT_READ","revokes_formal_role":false,"role_snapshot_version":"m12:role-t1:20261203:v1","rule_version":"M11-v0.1.2","s_leg_invoked":false,"scope_version":"scope-ml001-20261203-v1","signal_only_records":[],"strong_v17_gate_ref":"ch3-strong-v1.7-cgate-20261203@b4f8e7ebf6c6e830f36a67b6f74b15eeba3ed32c1f00ce3b9287969477a8f35a","strong_v17_gate_status":"CONTRACT_AUDIT_PENDING","study_version":"m11-e1-20261203-ML-2026-001-v1","summary_counts":{"already_in_pool_count":1,"blocked_count":1,"excluded_by_hard_gate_count":1,"failed_count":0,"not_eligible_count":0,"not_evaluable_count":1,"proposed_eligible_count":0,"qualification_item_count":4,"scope_member_count":4,"unknown_count":0},"trade_date":"2026-12-03","trading_advice_generated":false,"truncation_applied":false}'
GV3_FIXTURE = '{"admission_gate_reinvoked":false,"artifact_status":"PARTIAL","component_statuses":[{"component":"ADMISSION_AND_BINDING","reason_code":null,"status":"COMPLETE"},{"component":"INVARIANT_AND_HANDOVER","reason_code":null,"status":"COMPLETE"},{"component":"LIFECYCLE_STUDY_ENGINE","reason_code":"M11_LIFECYCLE_RULE_TBD","status":"PARTIAL"},{"component":"REQUEST_GUARD","reason_code":null,"status":"COMPLETE"}],"cutoff_at":"2026-12-03T08:40:00.000000Z","diagnostics":[{"code":"M11_LIFECYCLE_RULE_TBD","field":"rule_evaluations","key":["600020.SH","INDEPENDENT_TWO_BOARD","INDEPENDENT_TWO_BOARD","PATH_INDEPENDENT_TWO_BOARD"],"message":"OPEN-M11-05 non-MA10 lifecycle and 10-day observation rules are unfrozen."},{"code":"M11_M03_NON_SSE_BLOCKED","field":"ma10_rule_eval","key":["000001.SZ","MAINLINE","ML-2026-001","PATH_GENE"],"message":"Non-SSE stock M03 BLOCKED_SOURCE_PERMISSION verified via SOURCE_PERMISSION_BLOCK_AUDIT (NOT_ATTEMPTED/WITHHELD); proven formal fade exit preserved with PARTIAL cap."},{"code":"M11_MA10_WINDOW_INSUFFICIENT","field":"ma10_rule_eval","key":["600020.SH","INDEPENDENT_TWO_BOARD","INDEPENDENT_TWO_BOARD","PATH_INDEPENDENT_TWO_BOARD"],"message":"M03 rc5_below_ma10 is NOT_EVALUABLE (WINDOW_INSUFFICIENT); ma10_break kept None."}],"digest_publish_eligibility":"PUBLISHABLE_WITH_LIMITS","digest_schema_version":"M11-DIGEST-v1","entry_kind":"E3_POOL_LIFECYCLE_STUDY","formal_cmd_triggered":false,"formal_fade_snapshot_version":"m12:formal-fade:20261203:v1","formal_pool_mutated":false,"has_coexisting_not_evaluable":true,"independent_two_board_summary_counts":{"active_in_pool_input_count":1,"blocked_count":0,"exit_recommended_both_count":0,"exit_recommended_formal_fade_count":0,"exit_recommended_ma10_count":0,"exit_review_10d_or_other_count":0,"failed_count":0,"keep_count":0,"not_evaluable_count":1,"triggered_with_coexisting_blocked_count":0,"triggered_with_coexisting_not_evaluable_count":0,"triggered_with_coexisting_unknown_count":0,"unknown_count":0,"weaken_or_restrengthen_count":0},"lifecycle_items":[{"admitted_trade_date":"2026-11-28","clears_other_domain_or_path_qualifications":false,"exit_write_authority_note":"AP_R6_FORMAL_POOL_CMD_REQUIRED","has_coexisting_not_evaluable":false,"item_status":"PARTIAL","lifecycle_recommendation":"EXIT_RECOMMENDED_FORMAL_FADE","origin_attribution":"ML-2026-001:PATH_GENE","qualification_key":{"domain_id":"ML-2026-001","domain_type":"MAINLINE","path_id":"PATH_GENE","stock_id":"000001.SZ"},"reason_codes":["M11_FORMAL_FADE_EXIT_TRIGGERED","M11_M03_NON_SSE_BLOCKED"],"requires_ap_r6_authorization":true,"revokes_formal_role":false,"rule_evaluations":{"formal_fade_rule_eval":{"cmd_applied_at":"2026-12-03T07:30:00.000000Z","fade_scope_isolated_to_domain_id":true,"formal_fade_record_ref":"m12:fade-cmd:ML-2026-001:20261203","formal_fade_value":"TRUE","reason_code":"M11_FORMAL_FADE_EXIT_TRIGGERED","status":"TRIGGERED_FORMAL_FADE"},"general_lifecycle_rule_eval":{"reason_code":"SUPERSEDED_BY_SUFFICIENT_EXIT","status":"NOT_APPLICABLE_SUPERSEDED_BY_SUFFICIENT_EXIT"},"ma10_rule_eval":{"m03_non_sse_blocked":true,"m03_permission_block_audit_ref":"m03:audit:perm-block:20261203:000001.SZ:v1","m03_pinned_version_ref":null,"ma10_break":null,"reason_code":"BLOCKED_SOURCE_PERMISSION","status":"BLOCKED"},"observation_10d_rule_eval":{"formal_role_exempt":false,"reason_code":"SUPERSEDED_BY_SUFFICIENT_EXIT","status":"NOT_APPLICABLE_SUPERSEDED_BY_SUFFICIENT_EXIT","timer_start_trade_date":null}}},{"admitted_trade_date":"2026-12-02","clears_other_domain_or_path_qualifications":false,"exit_write_authority_note":"OPEN_M11_05_INDEP_2B_EXIT_AUTHORITY_PENDING","has_coexisting_not_evaluable":true,"item_status":"NOT_EVALUABLE","lifecycle_recommendation":"NOT_EVALUABLE_LIFECYCLE_RULE_TBD","origin_attribution":"INDEPENDENT_TWO_BOARD:2026-12-02","qualification_key":{"domain_id":"INDEPENDENT_TWO_BOARD","domain_type":"INDEPENDENT_TWO_BOARD","path_id":"PATH_INDEPENDENT_TWO_BOARD","stock_id":"600020.SH"},"reason_codes":["M11_LIFECYCLE_RULE_TBD","M11_MA10_WINDOW_INSUFFICIENT"],"requires_ap_r6_authorization":false,"revokes_formal_role":false,"rule_evaluations":{"formal_fade_rule_eval":{"cmd_applied_at":null,"fade_scope_isolated_to_domain_id":true,"formal_fade_record_ref":null,"formal_fade_value":"NOT_APPLICABLE","reason_code":"INDEPENDENT_TWO_BOARD_NOT_APPLICABLE","status":"NOT_APPLICABLE_INDEP_2B"},"general_lifecycle_rule_eval":{"reason_code":"M11_LIFECYCLE_RULE_TBD","status":"NOT_EVALUABLE_TBD"},"ma10_rule_eval":{"m03_non_sse_blocked":false,"m03_permission_block_audit_ref":null,"m03_pinned_version_ref":"m12:m03:20261203:600020.SH:v1","ma10_break":null,"reason_code":"WINDOW_INSUFFICIENT","status":"NOT_EVALUABLE_WIN_LT10"},"observation_10d_rule_eval":{"formal_role_exempt":false,"reason_code":"M11_LIFECYCLE_RULE_TBD","status":"NOT_EVALUABLE_TBD","timer_start_trade_date":null}}}],"m03_permission_block_audit_refs":["m03:audit:perm-block:20261203:000001.SZ:v1"],"m03_pinned_version_refs":["m12:m03:20261203:600020.SH:v1"],"mainline_summary_counts":{"active_in_pool_input_count":1,"blocked_count":0,"exit_recommended_both_count":0,"exit_recommended_formal_fade_count":1,"exit_recommended_ma10_count":0,"exit_review_10d_or_other_count":0,"failed_count":0,"keep_count":0,"not_evaluable_count":0,"triggered_with_coexisting_blocked_count":1,"triggered_with_coexisting_not_evaluable_count":0,"triggered_with_coexisting_unknown_count":0,"unknown_count":0,"weaken_or_restrengthen_count":0},"open_rule_disclosures":["OPEN-M11-05:NON_MA10_LIFECYCLE_AND_10D_TRIAL_TBD"],"pool_snapshot_version":"m12:pool-t1:20261203:v1","read_semantics":"CURRENT_READ","revokes_formal_role":false,"role_snapshot_version":"m12:role-t1:20261203:v1","rule_version":"M11-v0.1.2","s_leg_invoked":false,"study_version":"m11-e3-20261203-pool-v1","trade_date":"2026-12-03","trading_advice_generated":false,"truncation_applied":false}'


class M11ContractTests(unittest.TestCase):
    def assertEarly(self, out, status, code=None):
        self.assertIsNone(out.artifact)
        self.assertIs(status, out.job_status)
        self.assertIs(SaveStatus.NOT_ATTEMPTED, out.save_status)  # noqa: F405
        if code:
            self.assertIn(code, [d.code for d in out.handover_diagnostics])

    # ---------------------------------------------------------- U-01..04
    def test_u_m11_01_e2_fully_decoupled(self):
        out = run_e2([fact("600010.SH", unadjusted_close_price="12.5")])
        art = out.artifact
        self.assertIs(A.COMPLETE, art.artifact_status)
        self.assertEqual(("NONE",) * 3, (art.live_mainline_dependency,
                                          art.m09_cycle_dependency, art.m10_role_dependency))
        self.assertFalse(art.formal_mainline_pool_written)
        self.assertFalse(art.grants_mainline_or_leader_identity)

    def test_u_m11_02_e2_three_layers_five_groups(self):
        facts = [
            fact("600010.SH", unadjusted_close_price="12.5",
                 original_theme_attribution_ref="theme:recorded:600010.SH"),
            fact("600011.SH", unadjusted_close_price="4.2"),
            fact("688489.SH", board=SecurityBoard.STAR_688, unadjusted_close_price="42.1"),  # noqa: F405
            fact("600012.SH", is_st=True),
            fact("830001.BJ", board=SecurityBoard.BSE),  # noqa: F405
            fact("600013.SH", security_attr_status=A.UNKNOWN, board=None, is_st=None,
                 unadjusted_close_price="12.5"),
            fact("600014.SH"),
        ]
        out = run_e2(facts, pool=[ind_rec("600014.SH")])
        by = {x.qualification_key.stock_id: x for x in out.artifact.observation_items}
        disp = lambda s: by[s].observation_qualification_layer.observation_disposition  # noqa: E731
        codes = lambda s: by[s].observation_qualification_layer.reason_codes  # noqa: E731
        self.assertIs(ObservationDisposition.OBSERVATION_QUALIFIED, disp("600010.SH"))  # noqa: F405
        self.assertEqual("theme:recorded:600010.SH",
                         by["600010.SH"].observation_qualification_layer.original_theme_attribution_ref)
        self.assertIs(ObservationDisposition.EXCLUDED_BY_GATE, disp("600011.SH"))  # noqa: F405
        self.assertIn("PRICE_GATE_LT5", codes("600011.SH"))
        for sid, code in (("688489.SH", "CATEGORY_GATE_688"), ("600012.SH", "CATEGORY_GATE_ST"),
                          ("830001.BJ", "CATEGORY_GATE_BSE")):
            self.assertIs(ObservationDisposition.EXCLUDED_BY_GATE, disp(sid), sid)  # noqa: F405
            self.assertIn(code, codes(sid))
        self.assertIs(ObservationDisposition.GATE_EVIDENCE_UNKNOWN, disp("600013.SH"))  # noqa: F405
        self.assertIs(A.UNKNOWN, by["600013.SH"].item_status)
        self.assertIs(ObservationDisposition.ALREADY_IN_OBSERVATION_POOL, disp("600014.SH"))  # noqa: F405
        self.assertIsNone(by["600014.SH"].observation_qualification_layer.hard_gate_audit)
        for x in by.values():
            self.assertFalse(x.observation_qualification_layer.c_gate_applied)
            self.assertFalse(x.formal_pool_boundary.formal_mainline_pool_written)

    def test_u_m11_03_broken_streak_history_and_zero_trigger_day(self):
        a = evaluate_two_board_item(fact(is_limit_up_t_minus_1=False, streak_days=1),
                                    historical_in_pool=False)
        self.assertIs(TwoBoardFactStatus.FACT_NOT_MET, a.two_board_fact_layer.fact_status)  # noqa: F405
        self.assertIs(ObservationDisposition.NOT_APPLICABLE_FACT_NOT_MET,  # noqa: F405
                      a.observation_qualification_layer.observation_disposition)
        zero = run_e2([not_lu("600001.SH"), not_lu("600002.SH")])
        self.assertIs(A.COMPLETE, zero.artifact.artifact_status)
        self.assertIs(E.PUBLISHABLE, zero.artifact.digest_publish_eligibility)
        self.assertEqual(0, zero.artifact.summary_counts.triggered_two_board_count)
        out = run_e2([not_lu("600001.SH"),
                      fact("600002.SH", df07_limit_status=A.UNKNOWN)],
                     pool=[ind_rec("600001.SH"), ind_rec("600002.SH")])
        by = {x.qualification_key.stock_id: x for x in out.artifact.observation_items}
        for sid, status in (("600001.SH", A.COMPLETE), ("600002.SH", A.UNKNOWN)):
            self.assertIs(HistoricalObservationStatus.IN_OBSERVATION_POOL,  # noqa: F405
                          by[sid].historical_observation_status)
            self.assertIs(status, by[sid].item_status)
        self.assertIs(ObservationDisposition.FACT_UNKNOWN,  # noqa: F405
                      by["600002.SH"].observation_qualification_layer.observation_disposition)
        c = out.artifact.summary_counts
        self.assertEqual((0, 0, 2), (c.triggered_two_board_count,
                                     c.already_in_observation_pool_count,
                                     c.historical_in_observation_pool_count))

    def test_u_m11_04_category_price_true_16_cells_old_values_cleared(self):
        # Category x price, each PASS/REJECT/UNKNOWN/BLOCKED; UNKNOWN/BLOCKED
        # carry hostile old values (ST/STAR, 3.61) that must never be consumed.
        cat = {
            H.PASS: dict(security_attr_status=A.COMPLETE, board=SecurityBoard.MAIN, is_st=False),  # noqa: F405
            H.REJECT: dict(security_attr_status=A.COMPLETE, board=SecurityBoard.MAIN, is_st=True),  # noqa: F405
            H.UNKNOWN: dict(security_attr_status=A.UNKNOWN, board=SecurityBoard.STAR_688, is_st=True),  # noqa: F405
            H.BLOCKED: dict(security_attr_status=A.BLOCKED, board=SecurityBoard.STAR_688, is_st=True),  # noqa: F405
        }
        prc = {
            H.PASS: dict(price_daily_status=A.COMPLETE, unadjusted_close_price="12.5"),
            H.REJECT: dict(price_daily_status=A.COMPLETE, unadjusted_close_price="3.61"),
            H.UNKNOWN: dict(price_daily_status=A.UNKNOWN, unadjusted_close_price="3.61"),
            H.BLOCKED: dict(price_daily_status=A.BLOCKED, unadjusted_close_price="3.61"),
        }
        disp = {H.PASS: ObservationDisposition.OBSERVATION_QUALIFIED,  # noqa: F405
                H.REJECT: ObservationDisposition.EXCLUDED_BY_GATE,  # noqa: F405
                H.UNKNOWN: ObservationDisposition.GATE_EVIDENCE_UNKNOWN,  # noqa: F405
                H.BLOCKED: ObservationDisposition.GATE_BLOCKED}  # noqa: F405
        seen = 0
        for c_out, p_out in product(cat, prc):
            seen += 1
            with self.subTest(category=c_out, price=p_out):
                item = evaluate_two_board_item(fact(**cat[c_out], **prc[p_out]),
                                               historical_in_pool=False)
                g = item.observation_qualification_layer.hard_gate_audit
                self.assertIs(c_out, g.category_gate_outcome)
                self.assertIs(p_out, g.price_gate_outcome)
                expected = next(o for o in (H.BLOCKED, H.REJECT, H.UNKNOWN, H.PASS)
                                if o in (c_out, p_out))  # §B2 Kleene: BLOCKED>REJECT>UNKNOWN
                self.assertIs(expected, g.overall_outcome)
                self.assertIs(disp[expected],
                              item.observation_qualification_layer.observation_disposition)
                if c_out in (H.UNKNOWN, H.BLOCKED):
                    self.assertIsNone(g.board)
                    self.assertIsNone(g.is_st)
                if p_out in (H.UNKNOWN, H.BLOCKED):
                    self.assertIsNone(g.close_price)
        self.assertEqual(16, seen)

    # ---------------------------------------------------------- U-05..08
    def test_u_m11_05_ap_r7_zero_live_and_m09_b1a(self):
        def live(entries, status=A.COMPLETE, **kw):
            d = dict(read_status=status, live_snapshot_version="m12:live:20261203:v1",
                     trade_date=T, cutoff_at=CUT, read_semantics="CURRENT_READ",
                     live_entries=tuple(entries))
            d.update(kw)
            return PinnedLiveSnapshotReadResult(**d)  # noqa: F405
        entry = LiveScopeEntryView(ML, True, "scope:v1", ("600001.SH",), True)  # noqa: F405
        cases = [
            (live([replace(entry, is_live_existing=False)]), A.BLOCKED, "M11_AP_R7_NOT_LIVE_OR_BLOCKED"),
            (live([entry], live_snapshot_version="m12:live:other"), A.BLOCKED, "M11_AP_R7_NOT_LIVE_OR_BLOCKED"),
            (live([]), A.NOT_EVALUABLE, "M11_ZERO_LIVE_DAY"),
            (live([], A.UNKNOWN), A.UNKNOWN, "M11_LIVE_OR_SCOPE_UNKNOWN"),
            (live([replace(entry, scope_members_verified=None)]), A.UNKNOWN, "M11_LIVE_OR_SCOPE_UNKNOWN"),
            (live([replace(entry, member_stock_ids=())]), A.NOT_EVALUABLE, "M11_EMPTY_VERIFIED_SCOPE"),
        ]
        for snap, status, code in cases:
            with self.subTest(code=code, status=status):
                out = run_e1([fact()], support=0, live=snap)
                self.assertEarly(out, status, code)
                self.assertIs(E.WITHHELD, out.publish_eligibility)
        bad_m09 = [
            dict(save_status=SaveStatus.NOT_ATTEMPTED),  # noqa: F405
            dict(pinned_version_ref="m12:m09-e1:other"),
            dict(publish_eligibility=E.NOT_PUBLISHED),
            dict(publish_eligibility=E.WITHHELD),
            dict(entry_kind="E2_ALL_CYCLES"),
            dict(scope_version="scope:v2"),
            dict(trade_date=date(2026, 12, 2)),
            # UM3 illegal-combo complement
            dict(artifact_status=A.UNKNOWN, has_coexisting_not_evaluable=True,
                 publish_eligibility=E.PUBLISHABLE_WITH_LIMITS),
            dict(artifact_status=A.NOT_EVALUABLE, publish_eligibility=E.PUBLISHABLE),
            dict(artifact_status=A.COMPLETE, has_coexisting_not_evaluable=True),
            dict(has_coexisting_not_evaluable="false"),
            dict(artifact_status=A.BLOCKED, publish_eligibility=E.WITHHELD),
        ]
        for kw in bad_m09:
            with self.subTest(m09=kw):
                self.assertEarly(run_e1([fact()], support=0, m09=m09_read(**kw)),
                                 A.BLOCKED, "M11_M09_E1_UNPINNED_OR_MISMATCH")
        self.assertEarly(run_e1([fact()], support=0, m09=PinnedM09E1ReadResult(A.FAILED, None)),  # noqa: F405
                         A.FAILED, "M11_M09_E1_READ_FAILED")
        for ne, elig in ((False, E.PUBLISHABLE_WITH_LIMITS), (True, E.WITHHELD)):
            out = run_e1([fact()], support=0, m09=m09_read(
                artifact_status=A.UNKNOWN, has_coexisting_not_evaluable=ne, publish_eligibility=elig))
            self.assertEarly(out, A.UNKNOWN, "M11_M09_E1_UNKNOWN_R_C7_REJECTED")
            self.assertIs(elig, out.publish_eligibility)
        self.assertEarly(run_e1([fact()], support=0, m09=m09_read(
            artifact_status=A.NOT_EVALUABLE, publish_eligibility=E.WITHHELD)),
            A.NOT_EVALUABLE, "M11_M09_E1_NOT_EVALUABLE")

    def test_u_m11_06_in_pool_short_circuit_and_e3_never_reinvokes(self):
        out = run_e1([fact(unadjusted_close_price="3.5", is_st=True)], pool=[rec()])
        x = e1_item(out)
        self.assertIs(AdmissionDisposition.ALREADY_IN_POOL_SKIPPED, x.admission_disposition)  # noqa: F405
        self.assertIsNone(x.hard_gate_audit)
        self.assertIsNone(x.extended_hard_gates_audit)
        self.assertFalse(run_e3([rec()]).artifact.admission_gate_reinvoked)

    def test_u_m11_06b_e3_admission_callback_payload(self):
        self.skipTest("contract gap: frozen PoolLifecycleStudyRequest has no admission-"
                      "callback/forbidden-payload field, so M11_FORBIDDEN_INPUT_DETECTED "
                      "cannot be honestly constructed (no fake payload)")

    def test_u_m11_07_pending_gate_fail_closed(self):
        out = run_e1([fact("600001.SH", unadjusted_close_price="4.2"),
                      fact("600002.SH", is_st=True),
                      fact("600003.SH", unadjusted_close_price="18.5")],
                     support=0, gate=PENDING)
        for sid in ("600001.SH", "600002.SH"):
            x = e1_item(out, sid)
            self.assertIs(AdmissionDisposition.EXCLUDED_BY_HARD_GATE, x.admission_disposition)  # noqa: F405
            self.assertIs(A.COMPLETE, x.item_status)
        x = e1_item(out, "600003.SH")
        self.assertIs(AdmissionDisposition.NOT_EVALUABLE_RULE_PENDING, x.admission_disposition)  # noqa: F405
        self.assertIn("M11_STRONG_V17_CONTRACT_GATE_PENDING", x.reason_codes)
        self.assertEqual(0, out.artifact.summary_counts.proposed_eligible_count)
        self.assertIs(A.PARTIAL, out.artifact.artifact_status)
        self.assertIs(E.PUBLISHABLE_WITH_LIMITS, out.artifact.digest_publish_eligibility)

    def test_u_m11_08a_forbidden_v16_score_and_cap_payloads(self):
        self.skipTest("contract gap: frozen request DTO has no v1.6-override/old-62-score/"
                      "R-914/max_pool_size field and FROZEN_VERIFIED is a legal enum value "
                      "with no in-DTO gate-proof to contradict; M11_STRONG_V17_GATE_VIOLATION "
                      "and M11_FORBIDDEN_INPUT_DETECTED are unconstructible")

    def test_u_m11_08b_125_qualified_never_truncated(self):
        facts = [fact(f"600{i:03d}.SH", daily_amount_yuan=str(10**8 - i)) for i in range(125)]
        out = run_e1(facts, support=0)
        c = out.artifact.summary_counts
        self.assertEqual((125, 125), (c.qualification_item_count, c.proposed_eligible_count))
        self.assertFalse(out.artifact.truncation_applied)
        self.assertFalse(out.artifact.pool_size_diagnostic.is_hard_cap)
        self.assertFalse(out.artifact.pool_size_diagnostic.truncation_applied)

    # ---------------------------------------------------------- U-09..14
    def test_u_m11_09_ma10_no_leader_or_zhongjun_exemption(self):
        sids = ("600001.SH", "600002.SH", "600003.SH")
        out = run_e3(
            [rec(s) for s in sids],
            role_entries=[role_entry(ML, [role_record("600002.SH", "FORMAL_LEADER"),
                                          role_record("600003.SH", "FORMAL_ZHONGJUN")])],
            m03_kw={sids[0]: MA10_TRUE, sids[2]: MA10_TRUE,
                    sids[1]: dict(MA10_TRUE, composite_status=A.PARTIAL,
                                  publish_eligibility=E.PUBLISHABLE_WITH_LIMITS)})
        for sid in sids:
            x = e3_item(out, sid)
            self.assertIs(LifecycleRecommendation.EXIT_RECOMMENDED_MA10_BREAK,  # noqa: F405
                          x.lifecycle_recommendation, sid)
            self.assertTrue(x.requires_ap_r6_authorization)
            self.assertFalse(x.revokes_formal_role)
        self.assertFalse(out.artifact.formal_pool_mutated)

    def test_u_m11_10_non_sse_channel2_and_outer_read_guard(self):
        records = [rec("600001.SH"), rec("000001.SZ")]
        out = run_e3(records, m03_kw={"600001.SH": MA10_TRUE})
        self.assertIs(LifecycleRecommendation.EXIT_RECOMMENDED_MA10_BREAK,  # noqa: F405
                      e3_item(out).lifecycle_recommendation)
        b = e3_item(out, "000001.SZ")
        self.assertIs(A.BLOCKED, b.item_status)
        ma10 = b.rule_evaluations.ma10_rule_eval
        self.assertIsNone(ma10.ma10_break)
        self.assertIsNone(ma10.m03_pinned_version_ref)
        self.assertTrue(ma10.m03_permission_block_audit_ref)
        self.assertIs(A.PARTIAL, out.artifact.artifact_status)
        self.assertEqual(1, out.artifact.mainline_summary_counts.blocked_count)
        bad_reads = [audit_read("000001.SZ", s) for s in
                     (A.BLOCKED, A.UNKNOWN, A.PARTIAL, A.NOT_EVALUABLE)]
        bad_reads.append(PinnedM03PermissionBlockAuditReadResult(A.COMPLETE, None))  # noqa: F405
        for read in bad_reads:
            with self.subTest(read=read.read_status, view=read.audit_view is not None):
                x = e3_item(run_e3([rec("000001.SZ")], reads={"000001.SZ": read}), "000001.SZ")
                self.assertIs(A.BLOCKED, x.item_status)
                self.assertIsNone(x.rule_evaluations)
                self.assertIn("M11_M03_UNPINNED_OR_MISMATCH", x.reason_codes)
        for read in (None, audit_read("000001.SZ", A.FAILED)):
            x = e3_item(run_e3([rec("000001.SZ")], reads={"000001.SZ": read}), "000001.SZ")
            self.assertIs(A.FAILED, x.item_status)
            self.assertIsNone(x.rule_evaluations)
            self.assertIn("M11_M03_READ_FAILED", x.reason_codes)

    def test_u_m11_11_formal_fade_only(self):
        faded = fade_record(state=FormalFadeRecordState.EXITED_FORMAL_FADE)  # noqa: F405
        x = e3_item(run_e3([rec()], fade_entries=[faded]))
        self.assertIs(LifecycleRecommendation.EXIT_RECOMMENDED_FORMAL_FADE, x.lifecycle_recommendation)  # noqa: F405
        for source in ("M09_R1", "M09_R2", "CW_OPINION", "AI_OPINION"):
            with self.subTest(source=source):
                self.assertEarly(run_e3([rec()], fade_entries=[replace(faded, record_source=source)]),
                                 A.BLOCKED, "M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED")
        x = e3_item(run_e3([rec()], fade_entries=[
            fade_record(state=FormalFadeRecordState.FADE_STATUS_UNKNOWN)]))  # noqa: F405
        self.assertIs(LifecycleRecommendation.UNKNOWN_HOLD_OBSERVE, x.lifecycle_recommendation)  # noqa: F405
        self.assertIs(A.UNKNOWN, x.item_status)

    def test_u_m11_12_fade_scope_isolated_per_qualification(self):
        out = run_e3(
            [rec(domain="ML-1"), rec(domain="ML-2"), ind_rec()],
            fade_entries=[fade_record("ML-1", FormalFadeRecordState.EXITED_FORMAL_FADE),  # noqa: F405
                          fade_record("ML-2")])
        k1, k2, k3 = (e3_item(out, domain=d) for d in ("ML-1", "ML-2", "INDEPENDENT_TWO_BOARD"))
        self.assertIs(LifecycleRecommendation.EXIT_RECOMMENDED_FORMAL_FADE, k1.lifecycle_recommendation)  # noqa: F405
        self.assertFalse(k1.clears_other_domain_or_path_qualifications)
        self.assertIs(FormalFadeDisclosureValue.FALSE,  # noqa: F405
                      k2.rule_evaluations.formal_fade_rule_eval.formal_fade_value)
        fade3 = k3.rule_evaluations.formal_fade_rule_eval
        self.assertIs(FormalFadeRuleEvalStatus.NOT_APPLICABLE_INDEP_2B, fade3.status)  # noqa: F405
        self.assertIs(FormalFadeDisclosureValue.NOT_APPLICABLE, fade3.formal_fade_value)  # noqa: F405

    def test_u_m11_13_sufficient_exit_channels_and_failed_priority(self):
        faded = [fade_record(state=FormalFadeRecordState.EXITED_FORMAL_FADE)]  # noqa: F405
        x = e3_item(run_e3([rec()], fade_entries=faded, m03_kw={"600001.SH": MA10_TRUE}))
        self.assertIs(LifecycleRecommendation.EXIT_RECOMMENDED_MA10_AND_FORMAL_FADE,  # noqa: F405
                      x.lifecycle_recommendation)
        out = run_e3([rec()], fade_entries=faded, m03_kw={"600001.SH": WIN_LT10})
        x = e3_item(out)
        self.assertIs(LifecycleRecommendation.EXIT_RECOMMENDED_FORMAL_FADE, x.lifecycle_recommendation)  # noqa: F405
        self.assertIs(A.PARTIAL, x.item_status)
        self.assertIsNone(x.rule_evaluations.ma10_rule_eval.ma10_break)
        self.assertTrue(x.has_coexisting_not_evaluable)
        x = e3_item(run_e3([rec()], m03_kw={"600001.SH": WIN_LT10}))
        self.assertIs(A.NOT_EVALUABLE, x.item_status)
        self.assertIsNone(x.rule_evaluations.ma10_rule_eval.ma10_break)
        # (d) verified channel-2 permission block does not veto proven fade
        out = run_e3([rec("000001.SZ")], fade_entries=faded)
        x = e3_item(out, "000001.SZ")
        self.assertIs(LifecycleRecommendation.EXIT_RECOMMENDED_FORMAL_FADE, x.lifecycle_recommendation)  # noqa: F405
        self.assertIs(A.PARTIAL, x.item_status)
        self.assertEqual(1, out.artifact.mainline_summary_counts.triggered_with_coexisting_blocked_count)
        self.assertEqual(1, out.artifact.mainline_summary_counts.exit_recommended_formal_fade_count)
        # (e) proven MA10 + fade UNKNOWN
        out = run_e3([rec()], m03_kw={"600001.SH": MA10_TRUE}, fade_entries=[
            fade_record(state=FormalFadeRecordState.FADE_STATUS_UNKNOWN)])  # noqa: F405
        self.assertIs(A.PARTIAL, e3_item(out).item_status)
        self.assertEqual(1, out.artifact.mainline_summary_counts.triggered_with_coexisting_unknown_count)
        # (f) E3-P2a rejection: rule_evaluations is None, fade never rescues it
        inner_failed = m03_view("600001.SH", composite_status=A.FAILED)
        rc5_failed = m03_view("600001.SH", rc5_below_ma10_status=MS.FAILED, rc5_below_ma10_value=None)
        f_cases = [
            ("000001.SZ", None, audit_read("000001.SZ", A.BLOCKED)),
            ("000001.SZ", None, PinnedM03PermissionBlockAuditReadResult(A.COMPLETE, None)),  # noqa: F405
            ("600001.SH", None, m03_read("600001.SH", A.BLOCKED)),
            ("600001.SH", None, PinnedM03ReadResult(A.COMPLETE, None)),  # noqa: F405
            # outer non-COMPLETE carrying inner FAILED: inner fields never read
            ("600001.SH", None, PinnedM03ReadResult(A.BLOCKED, inner_failed)),  # noqa: F405
            ("600001.SH", None, PinnedM03ReadResult(A.UNKNOWN, rc5_failed)),  # noqa: F405
            ("600001.SH", None, m03_read("600001.SH", save_status=SaveStatus.NOT_ATTEMPTED)),  # noqa: F405
            ("600001.SH", None, m03_read("600001.SH", pinned_version_ref="m12:m03:other")),
            # channel-1 exchange/suffix guards
            ("000001.SZ", binding("000001.SZ", M03BindingChannel.PINNED_SAVED_RESULT),  # noqa: F405
             m03_read("000001.SZ", exchange="SSE")),
            ("000001.SZ", binding("000001.SZ", M03BindingChannel.PINNED_SAVED_RESULT),  # noqa: F405
             m03_read("000001.SZ", exchange="SZSE")),
            ("600001.SH", None, m03_read("600001.SH", exchange="SZSE")),
            # forged .SH on channel 2
            ("600001.SH", binding("600001.SH", M03BindingChannel.SOURCE_PERMISSION_BLOCK_AUDIT),  # noqa: F405
             audit_read("600001.SH", exchange="SZSE")),
        ]
        for sid, bind, read in f_cases:
            with self.subTest(sid=sid, read=type(read).__name__, status=read.read_status):
                out = run_e3([rec(sid)], fade_entries=faded, reads={sid: read},
                             bindings=(bind,) if bind else None)
                x = e3_item(out, sid)
                self.assertIs(A.BLOCKED, x.item_status)
                self.assertIsNone(x.rule_evaluations)
                self.assertIn("M11_M03_UNPINNED_OR_MISMATCH", x.reason_codes)
                self.assertIsNot(A.FAILED, out.artifact.artifact_status)
        x = e3_item(run_e3([rec()], fade_entries=faded, bindings=()))
        self.assertIsNone(x.rule_evaluations)  # missing binding
        x = e3_item(run_e3([rec()], fade_entries=[
            fade_record(state=FormalFadeRecordState.INVALID_UNCONFIRMED)]))  # noqa: F405
        self.assertIsNone(x.rule_evaluations)
        self.assertIn("M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED", x.reason_codes)
        # (g) read failure / COMPLETE + inner FAILED propagates to the batch
        for read in (None, m03_read("600001.SH", A.FAILED),
                     PinnedM03ReadResult(A.COMPLETE, inner_failed),  # noqa: F405
                     PinnedM03ReadResult(A.COMPLETE, rc5_failed)):  # noqa: F405
            out = run_e3([rec()], reads={"600001.SH": read})
            x = e3_item(out)
            self.assertIs(A.FAILED, x.item_status)
            self.assertIsNone(x.rule_evaluations)
            self.assertIs(A.FAILED, out.artifact.artifact_status)
            self.assertIs(E.WITHHELD, out.artifact.digest_publish_eligibility)

    def test_u_m11_14_obs10_exemption_revocation_and_role_basis(self):
        leader = role_record()
        x = e3_item(run_e3([rec(admitted_trade_date=date(2026, 11, 12))],
                           role_entries=[role_entry(ML, [leader])]))
        self.assertIs(Obs10dRuleEvalStatus.EXEMPT_FORMAL_ROLE,  # noqa: F405
                      x.rule_evaluations.observation_10d_rule_eval.status)
        revoked_1130 = role_record(revoked_or_replaced_trade_date=date(2026, 11, 30),
                                   revoked_cmd_applied_at=EARLY)
        x = e3_item(run_e3([rec()], role_entries=[role_entry(ML, revoked=[revoked_1130])]))
        obs = x.rule_evaluations.observation_10d_rule_eval
        self.assertEqual(date(2026, 11, 30), obs.timer_start_trade_date)
        self.assertIs(Obs10dRuleEvalStatus.NOT_EVALUABLE_TBD, obs.status)  # noqa: F405
        # T-day CMD revocation, lifecycle-as-of-T basis with exact refs
        revoked_t = role_record(revoked_or_replaced_trade_date=T,
                                revoked_cmd_applied_at=datetime(2026, 12, 3, 15, 0, tzinfo=TZ8))
        snap_t = role_snapshot([role_entry(ML, revoked=[revoked_t])],
                               snapshot_as_of_basis=ROLE_SNAPSHOT_BASIS_LIFECYCLE_AS_OF_T,  # noqa: F405
                               contains_same_day_t_cmd_changes=True,
                               same_day_role_cmd_change_refs=(revoked_t.role_record_id,))
        x = e3_item(run_e3([rec()], role_snap=snap_t))
        obs = x.rule_evaluations.observation_10d_rule_eval
        self.assertEqual(T, obs.timer_start_trade_date)
        self.assertFalse(obs.formal_role_exempt)
        self.assertIs(LifecycleRecommendation.NOT_EVALUABLE_LIFECYCLE_RULE_TBD,  # noqa: F405
                      x.lifecycle_recommendation)
        # same stock under the T-1 anchor keeps the exemption
        x = e3_item(run_e3([rec()], role_entries=[role_entry(ML, [leader])]))
        self.assertTrue(x.rule_evaluations.observation_10d_rule_eval.formal_role_exempt)
        # as-of-T basis into E1 is A2 BLOCKED
        self.assertEarly(run_e1([fact()], support=0, role_snap=snap_t),
                         A.BLOCKED, "M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED")
        x = e3_item(run_e3([rec()], role_entries=[
            role_entry(ML, state=FormalRolePresenceState.IDENTITY_UNKNOWN)]))  # noqa: F405
        self.assertIs(Obs10dRuleEvalStatus.UNKNOWN,  # noqa: F405
                      x.rule_evaluations.observation_10d_rule_eval.status)
        x = e3_item(run_e3([rec()]))
        self.assertIs(LifecycleRecommendation.NOT_EVALUABLE_LIFECYCLE_RULE_TBD,  # noqa: F405
                      x.lifecycle_recommendation)

    # ---------------------------------------------------------- U-15..21
    def test_u_m11_15_revoked_old_score_marker(self):
        self.skipTest("contract gap: no frozen DTO carries a revoked old-score-gate "
                      "historical marker, so AP-R19b/AP-R53b non-triggering cannot be "
                      "constructed; boundary flags (formal_pool_mutated=False etc.) "
                      "are asserted in U-09/U-31 instead")

    def test_u_m11_16_t_minus_1_snapshot_same_day_pollution(self):
        first, again = run_e1([fact()]), run_e1([fact()])
        self.assertEqual(first.artifact.content_digest, again.artifact.content_digest)
        for flag in (True, None):
            snap = pool_snapshot([], contains_same_day_t_cmd_changes=flag)
            self.assertEarly(run_e1([fact()], support=0, pool_snap=snap),
                             A.BLOCKED, "M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION")
            self.assertEarly(run_e3([rec()], pool_snap=pool_snapshot(
                [rec()], contains_same_day_t_cmd_changes=flag)),
                A.BLOCKED, "M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION")

    def test_u_m11_17_m01_echo_guard_and_cutoff_partial_order(self):
        f = fact("600001.SH")
        bad = [batch_of([f], trade_date=date(2026, 12, 2)),
               batch_of([f], read_semantics="STRICT_PIT"),
               batch_of([f, fact("600002.SH")]),          # outside request
               batch_of([f, f])]                          # duplicate
        for b in bad:
            self.assertEarly(run_e2(ids=("600001.SH",), batch=b),
                             A.BLOCKED, "M11_M01_ECHO_MISMATCH_BLOCKED")
        out = run_e2(ids=("600001.SH", "600002.SH"), batch=batch_of([f]))
        missing = next(x for x in out.artifact.observation_items
                       if x.qualification_key.stock_id == "600002.SH")
        self.assertIs(A.UNKNOWN, missing.item_status)
        self.assertIn("M11_M01_ROWS_MISSING_UNKNOWN", [d.code for d in out.artifact.diagnostics])
        late = CUT + timedelta(hours=1)  # +08:00 input, compared in UTC
        self.assertEarly(run_e1([fact()], support=0, pool_snap=pool_snapshot([], cutoff_at=late)),
                         A.BLOCKED, "M11_CUTOFF_ORDER_VIOLATION")
        self.assertEarly(run_e1([fact()], support=0, m09=m09_read(cutoff_at=late)),
                         A.BLOCKED, "M11_CUTOFF_ORDER_VIOLATION")
        x = e1_item(run_e1([fact()], reads={"600001.SH": m03_read("600001.SH", cutoff_at=late)}))
        self.assertIs(A.BLOCKED, x.item_status)
        self.assertIn("M11_CUTOFF_ORDER_VIOLATION", x.reason_codes)
        x = e3_item(run_e3([rec()], reads={"600001.SH": m03_read(
            "600001.SH", cutoff_at=datetime(2026, 12, 3, 16, 35))}))  # naive
        self.assertIsNone(x.rule_evaluations)
        self.assertIn("M11_INVALID_CUTOFF", x.reason_codes)

    def test_u_m11_18_phase1a_first_day_fail_closed(self):
        # DF-07 not open: whole-market E2 preflight BLOCKED, zero pct_chg proxy
        self.assertEarly(run_e2([fact(df07_limit_status=A.BLOCKED)],
                                batch=batch_of([fact(df07_limit_status=A.BLOCKED)],
                                               market_df07_available=False)),
                         A.BLOCKED, "M11_M01_DF07_BLOCKED")
        # M09 TBD (legal NOT_EVALUABLE) stops E1; pending strong v1.7 + non-SSE
        # M03 + F10 retired: disclosure only, never FAILED, zero proposals
        out = run_e1([fact("000001.SZ"), fact("600001.SH")], support=0, gate=PENDING)
        self.assertIsNot(A.FAILED, out.artifact.artifact_status)
        self.assertEqual(0, out.artifact.summary_counts.proposed_eligible_count)
        self.assertIn("M11_F10_SOURCE_RETIRED", [d.code for d in out.artifact.diagnostics])
        self.assertIs(A.BLOCKED, e1_item(out, "000001.SZ").item_status)
        self.assertIs(A.NOT_EVALUABLE, e1_item(out).item_status)

    def test_u_m11_19_handover_not_attempted_vs_unavailable_port(self):
        out = run_e2([fact()])
        done = finalize_handover(out, e2_request(("600001.SH",), persist_to_m12=False), None)
        self.assertIs(SaveStatus.NOT_ATTEMPTED, done.save_status)  # noqa: F405
        self.assertIs(E.NOT_PUBLISHED, done.publish_eligibility)  # positive -> NOT_PUBLISHED
        withheld = run_e2([fact(df07_limit_status=A.BLOCKED)])
        self.assertIs(E.WITHHELD, withheld.artifact.digest_publish_eligibility)
        done = finalize_handover(withheld, e2_request(("600001.SH",), persist_to_m12=False), None)
        self.assertIs(E.WITHHELD, done.publish_eligibility)
        # persist requested but no M12 port exists: SAVE_FAILED, content untouched
        done = finalize_handover(out, e2_request(("600001.SH",), persist_to_m12=True), None)
        self.assertIs(SaveStatus.SAVE_FAILED, done.save_status)  # noqa: F405
        self.assertIsNone(done.pinned_version_ref)
        self.assertIs(E.NOT_PUBLISHED, done.publish_eligibility)
        self.assertIs(A.FAILED, done.job_status)
        self.assertEqual(out.artifact.content_digest, done.artifact.content_digest)

    def test_u_m11_19b_m12_receipt_variants(self):
        self.skipTest("needs a real M12 handover port (exception/None/SAVE_FAILED/conflict/"
                      "blank-ref/digest-mismatch receipts and idempotent SAVED); a fake "
                      "port class is prohibited, so only NOT_ATTEMPTED and port-absent "
                      "SAVE_FAILED are tested above")

    def test_u_m11_20_current_read_only(self):
        for art in (run_e2([fact()]).artifact, run_e1([fact()]).artifact,
                    run_e3([rec()]).artifact):
            self.assertEqual("CURRENT_READ", art.read_semantics)
        for kw in (dict(read_semantics="STRICT_PIT"),
                   dict(cutoff_at=datetime(2026, 12, 3, 16, 35))):
            out = run_e2([fact()], request=e2_request(("600001.SH",), **kw))
            self.assertEarly(out, A.BLOCKED)
            self.assertIs(E.WITHHELD, out.publish_eligibility)

    def test_u_m11_21_b4_systematic_16_cells_and_invariants(self):
        # Appendix A.5: D(efinitive) x N(E) x U(nknown) x B(locked), all 16.
        for d, n, u, b in product((False, True), repeat=4):
            statuses = tuple(s for s, on in ((A.COMPLETE, d), (A.NOT_EVALUABLE, n),
                                             (A.UNKNOWN, u), (A.BLOCKED, b)) if on)
            with self.subTest(D=d, N=n, U=u, B=b):
                got = aggregate_batch_status(statuses)
                if d and not (n or u or b):
                    expected = (A.COMPLETE, E.PUBLISHABLE, False)          # cell 9
                elif d:
                    expected = (A.PARTIAL, E.PUBLISHABLE_WITH_LIMITS, n)   # cells 10-16
                elif u:
                    expected = (A.UNKNOWN, E.WITHHELD if n else E.PUBLISHABLE_WITH_LIMITS, n)
                elif b:
                    expected = (A.BLOCKED, E.WITHHELD, n)                  # cells 2-3
                elif n:
                    expected = (A.NOT_EVALUABLE, E.WITHHELD, True)         # cell 4
                else:  # cell 1: unreachable for a non-empty batch (stage A3); empty input
                    expected = (A.NOT_EVALUABLE, E.WITHHELD, False)
                self.assertEqual(expected, got)
        # single item UNKNOWN + coexisting NE lands in cell 7, never cell 5
        self.assertEqual((A.UNKNOWN, E.WITHHELD, True),
                         aggregate_batch_status((A.UNKNOWN,), coexisting_not_evaluable=(True,)))
        self.assertEqual((A.PARTIAL, E.PUBLISHABLE_WITH_LIMITS, False),
                         aggregate_batch_status((A.PARTIAL,)))
        self.assertEqual((A.PARTIAL, E.PUBLISHABLE_WITH_LIMITS, False),
                         aggregate_batch_status((A.COMPLETE,), all_definitive_complete=False))
        self.assertEqual(A.FAILED, aggregate_batch_status((A.COMPLETE, A.FAILED))[0])  # rule 0
        out = run_e2([fact()])
        bad = replace(out.artifact, formal_pool_mutated=True)
        self.assertIn("M11_INVARIANT_VIOLATION",
                      [d.code for d in validate_research_boundary(bad)])
        done = finalize_handover(replace(out, artifact=bad),
                                 e2_request(("600001.SH",), persist_to_m12=False), None)
        self.assertIs(A.FAILED, done.job_status)
        self.assertIs(E.WITHHELD, done.publish_eligibility)

    # ---------------------------------------------------------- U-22 golden vectors
    def _gv2(self):
        def gv_fact(sid, close, theme, regime, df07, **kw):
            return fact(sid, unadjusted_close_price=close,
                        attr_evidence_ref=f"m01:sec_attr:20261203:{sid}",
                        daily_evidence_ref=f"m01:daily:20261203:{sid}",
                        original_theme_attribution_ref=theme,
                        board_and_st_regime_ref=regime, df07_evidence_refs=df07, **kw)
        main = "m01:regime:main:non_st:20261203"
        facts = [
            gv_fact("600010.SH", "12.5", "theme:unattributed-or-recorded:20261203:600010.SH", main,
                    ("m01:df07:20261202:600010.SH", "m01:df07:20261203:600010.SH")),
            gv_fact("600011.SH", "12.5", "theme:recorded:20261202:600011.SH", main,
                    ("m01:df07:20261202:600011.SH", "m01:df07:20261203:600011.SH"), streak_days=3),
            gv_fact("600012.SH", "12.5", "theme:recorded:20261201:600012.SH", main,
                    ("m01:df07:20261203:600012.SH",),
                    is_limit_up_t=False, is_limit_up_t_minus_1=True, streak_days=0),
            gv_fact("688489.SH", "42.1", None, "m01:regime:star688:non_st:20261203",
                    ("m01:df07:20261202:688489.SH", "m01:df07:20261203:688489.SH"),
                    board=SecurityBoard.STAR_688),  # noqa: F405
        ]
        return run_e2(facts, pool=[ind_rec("600011.SH"), ind_rec("600012.SH")],
                      request=e2_request(tuple(sorted(f.stock_id for f in facts)),
                                         universe_scope_ref="universe:a-share:20261203:fixture4",
                                         study_version="m11-e2-20261203-univ-v1"))

    def _gv3(self):
        return run_e3(
            [rec("000001.SZ", domain="ML-2026-001"),
             ind_rec("600020.SH", admitted_trade_date=date(2026, 12, 2))],
            fade_entries=[fade_record("ML-2026-001", FormalFadeRecordState.EXITED_FORMAL_FADE)],  # noqa: F405
            m03_kw={"600020.SH": WIN_LT10},
            req=dict(cutoff_at=datetime(2026, 12, 3, 16, 40, tzinfo=TZ8),
                     study_version="m11-e3-20261203-pool-v1"))

    def test_u_m11_22_gv2_engine_byte_exact_and_digest_rules(self):
        art = self._gv2().artifact
        self.assertEqual(5456, len(canonical_digest_preimage(art)))
        self.assertEqual("b0187385e69be6ee1036f2d28a47774533950dfde4c94ee3757eb9baecd6c950",
                         art.content_digest)
        # run_id / publish_eligibility excluded; +08:00 == UTC instant
        changed = replace(art, run_id="other", publish_eligibility=E.PUBLISHABLE,
                          cutoff_at=CUT.astimezone(timezone.utc))
        self.assertEqual(art.content_digest, compute_content_digest(changed))
        self.assertEqual(art.content_digest, self._gv2().artifact.content_digest)

    def test_u_m11_22_gv3_engine_shape_and_determinism(self):
        art, again = self._gv3().artifact, self._gv3().artifact
        self.assertEqual(art.content_digest, again.content_digest)
        self.assertEqual(canonical_digest_preimage(art), canonical_digest_preimage(again))
        self.assertIs(A.PARTIAL, art.artifact_status)
        sz = e3_item(self._gv3(), "000001.SZ")
        self.assertIs(LifecycleRecommendation.EXIT_RECOMMENDED_FORMAL_FADE, sz.lifecycle_recommendation)  # noqa: F405
        self.assertIsNone(sz.rule_evaluations.ma10_rule_eval.m03_pinned_version_ref)
        ind = e3_item(self._gv3(), "600020.SH")
        self.assertIsNone(ind.rule_evaluations.ma10_rule_eval.ma10_break)
        self.assertIs(FormalFadeDisclosureValue.NOT_APPLICABLE,  # noqa: F405
                      ind.rule_evaluations.formal_fade_rule_eval.formal_fade_value)
        self.assertEqual(1, art.mainline_summary_counts.triggered_with_coexisting_blocked_count)

    def test_u_m11_22_gv1_byte_exact(self):
        # Fixture assertion (Contract §4.2: synthetic vectors for offline
        # digest recomputation), not an engine output: GV-1 stays unreachable
        # as an engine result (request-global target_path_ids vs mixed paths),
        # and the engine is not bent to fit it.
        raw = GV1_FIXTURE.encode("utf-8")
        self.assertEqual(7647, len(raw))
        self.assertEqual("d241fdef7daaf3f097e97bc3a16fa03680fc38085cdc7a98e3b94d37cf9b08fb",
                         hashlib.sha256(raw).hexdigest())
        self.assertEqual(raw, json.dumps(json.loads(GV1_FIXTURE), ensure_ascii=False,
                                         sort_keys=True, separators=(",", ":"),
                                         allow_nan=False).encode("utf-8"))

    def test_u_m11_22_gv3_byte_exact(self):
        # Fixture assertion only.  The GV-3 fixture disagrees with §3.3 (no
        # M11_FORMAL_FADE_EXIT_TRIGGERED diagnostic; hand-written messages /
        # field='ma10_rule_eval') -- a frozen-fixture defect.  The engine
        # keeps its §3.3 diagnostics and is not bent to fit; engine shape and
        # determinism are asserted above.
        raw = GV3_FIXTURE.encode("utf-8")
        self.assertEqual(5874, len(raw))
        self.assertEqual("54e6733e5f4813706b83f77c0d53cb0188502f37b23d410b37cae593c224534e",
                         hashlib.sha256(raw).hexdigest())
        self.assertEqual(raw, json.dumps(json.loads(GV3_FIXTURE), ensure_ascii=False,
                                         sort_keys=True, separators=(",", ":"),
                                         allow_nan=False).encode("utf-8"))

    # ---------------------------------------------------------- U-23..24
    def test_u_m11_23_rs05_snapshot_routing_and_refs_identity(self):
        blocked_old = pool_snapshot([rec()], read_status=A.BLOCKED)
        self.assertEarly(run_e3([rec()], pool_snap=blocked_old), A.BLOCKED,
                         "M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION")
        self.assertEarly(run_e2([fact()], pool_snap=pool_snapshot(
            [ind_rec()], "m12:obs-2b-t1:20261203:v1", read_status=A.BLOCKED)),
            A.BLOCKED, "M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION")
        self.assertEarly(run_e1([fact()], support=0, role_snap=role_snapshot([], read_status=A.UNKNOWN)),
                         A.UNKNOWN, "M11_ROLE_SNAPSHOT_UNKNOWN")
        for bad in (rec(is_effective=None), rec(admitted_trade_date=T), ind_rec(),
                    rec(record_source="LEGACY_CSV")):
            with self.subTest(bad=bad.qualification_key.domain_type, src=bad.record_source):
                self.assertEarly(run_e1([fact()], support=0, pool=[bad]), A.BLOCKED,
                                 "M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION")
        self.assertEarly(run_e1([fact()], support=0, pool=[rec(cmd_applied_at=None)]),
                         A.BLOCKED, "M11_INVALID_CUTOFF")
        self.assertIsNotNone(run_e1([fact()], support=0, pool=[]).artifact)
        self.assertIsNotNone(run_e2([fact()], pool=[]).artifact)
        self.assertEarly(run_e3([], pool_snap=pool_snapshot([])), A.NOT_EVALUABLE,
                         "M11_EMPTY_ACTIVE_POOL")
        for entry in (role_entry(ML, state=FormalRolePresenceState.PRESENT),  # noqa: F405
                      role_entry(ML, [role_record(is_cmd_effective=None)]),
                      role_entry(ML, [role_record("600001.SH"), role_record("600002.SH")])):  # two leaders
            self.assertEarly(run_e1([fact()], support=0, role_snap=role_snapshot([entry])),
                             A.BLOCKED, "M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED")
        # (e) rule-source fade BLOCKED never vetoes proven MA10
        fade_blocked = PinnedFormalFadeSnapshotReadResult(  # noqa: F405
            A.BLOCKED, "m12:formal-fade:20261203:v1", T, CUT, "CURRENT_READ", ())
        x = e3_item(run_e3([rec()], fade_snap=fade_blocked, m03_kw={"600001.SH": MA10_TRUE}))
        self.assertIs(LifecycleRecommendation.EXIT_RECOMMENDED_MA10_BREAK, x.lifecycle_recommendation)  # noqa: F405
        self.assertIs(A.PARTIAL, x.item_status)
        # (f) UNKNOWN empty table with illegal basis/flags/refs -> A2 first
        for kw in (dict(snapshot_as_of_basis="SAME_DAY"), dict(contains_same_day_t_cmd_changes=True),
                   dict(contains_same_day_t_cmd_changes=None)):
            self.assertEarly(run_e1([fact()], support=0,
                                    pool_snap=pool_snapshot([], read_status=A.UNKNOWN, **kw)),
                             A.BLOCKED, "M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION")
        self.assertEarly(run_e1([fact()], support=0, pool_snap=pool_snapshot([], read_status=A.UNKNOWN)),
                         A.UNKNOWN, "M11_POOL_SNAPSHOT_UNKNOWN")
        self.assertEarly(run_e1([fact()], support=0, role_snap=role_snapshot(
            [], read_status=A.UNKNOWN, snapshot_as_of_basis=ROLE_SNAPSHOT_BASIS_LIFECYCLE_AS_OF_T)),  # noqa: F405
            A.BLOCKED, "M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED")
        for status in (A.UNKNOWN, A.BLOCKED):
            self.assertEarly(run_e3([rec()], role_snap=role_snapshot(
                [], read_status=status, same_day_role_cmd_change_refs=("role:x",))),
                A.BLOCKED, "M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED")
        # (g) exact identity equality of same-day refs
        revoked_t = role_record(revoked_or_replaced_trade_date=T,
                                revoked_cmd_applied_at=datetime(2026, 12, 3, 15, 0, tzinfo=TZ8))
        as_of_t = dict(snapshot_as_of_basis=ROLE_SNAPSHOT_BASIS_LIFECYCLE_AS_OF_T)  # noqa: F405
        g_cases = [
            role_snapshot([role_entry(ML)], contains_same_day_t_cmd_changes=True,
                          same_day_role_cmd_change_refs=("role:unrelated",), **as_of_t),
            role_snapshot([role_entry(ML, revoked=[revoked_t])], contains_same_day_t_cmd_changes=True,
                          same_day_role_cmd_change_refs=tuple(sorted(
                              (revoked_t.role_record_id, "role:unrelated"))), **as_of_t),
            role_snapshot([role_entry(ML, revoked=[revoked_t])], **as_of_t),  # omitted ref
        ]
        for snap in g_cases:
            self.assertEarly(run_e3([rec()], role_snap=snap), A.BLOCKED,
                             "M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED")

    def test_u_m11_24_m01_atomic_fact_guards(self):
        item = evaluate_two_board_item(fact(
            security_attr_status=A.UNKNOWN, board=SecurityBoard.MAIN, is_st=False,  # noqa: F405
            price_daily_status=A.UNKNOWN, unadjusted_close_price="12.5"), historical_in_pool=False)
        self.assertIs(ObservationDisposition.GATE_EVIDENCE_UNKNOWN,  # noqa: F405
                      item.observation_qualification_layer.observation_disposition)
        g = item.observation_qualification_layer.hard_gate_audit
        self.assertEqual((None, None, None), (g.board, g.is_st, g.close_price))
        item = evaluate_two_board_item(fact(df07_limit_status=A.UNKNOWN), historical_in_pool=False)
        self.assertIs(TwoBoardFactStatus.FACT_UNKNOWN, item.two_board_fact_layer.fact_status)  # noqa: F405
        self.assertIsNone(item.two_board_fact_layer.streak_days)
        for field in ("security_attr_status", "price_daily_status", "df07_limit_status"):
            with self.subTest(failed=field):
                item = evaluate_two_board_item(
                    fact(m01_fact_status=A.PARTIAL, **{field: A.FAILED}), historical_in_pool=False)
                self.assertIs(A.FAILED, item.item_status)
                self.assertIn("M11_M01_FACT_READ_FAILED",
                              item.observation_qualification_layer.reason_codes)
        contradictions = [
            fact(streak_days=1),  # both limit-up but streak 1
            fact(is_limit_up_t=False, streak_days=2),
            fact(streak_days=None),
            fact(unadjusted_close_price="0"),
            fact(unadjusted_close_price=None),
        ]
        for f in contradictions:
            with self.subTest(fact=(f.streak_days, f.unadjusted_close_price)):
                item = evaluate_two_board_item(f, historical_in_pool=False)
                self.assertIs(A.BLOCKED, item.item_status)
                self.assertIn("M11_M01_FACT_CONTRADICTION_BLOCKED",
                              item.observation_qualification_layer.reason_codes)

    # ---------------------------------------------------------- U-25..31
    def test_u_m11_25_strong_trend_route_and_retired_path(self):
        for paths in (("STRONG_V17_OTHER_ROUTE",), ("PATH_UNREGISTERED",), (), (GENE, GENE)):
            self.assertEarly(run_e1([fact()], support=0, paths=paths), A.BLOCKED,
                             "M11_INVALID_REQUEST_CONTEXT")
        x = e1_item(run_e1([fact()], paths=(TREND,)), path=TREND)
        self.assertIs(AdmissionDisposition.ADMISSION_PROPOSED, x.admission_disposition)  # noqa: F405
        self.assertTrue(x.eligible_for_ap_r6_submission)
        self.assertIs(TriStateEval.TRUE, x.route_evaluation_audit.strong_trend_ma30w_rising_status)  # noqa: F405
        x = e1_item(run_e1([fact()], paths=(TREND,), components=comps(
            ma30w_rising_status=MS.UNKNOWN, ma30w_rising_value=None)), path=TREND)  # <34 weeks
        self.assertIs(AdmissionDisposition.ROUTE_EVIDENCE_UNKNOWN, x.admission_disposition)  # noqa: F405
        x = e1_item(run_e1([fact()], paths=(TREND,), components=comps(
            strong_seven_r2_evidence=TriStateEval.FALSE,  # noqa: F405
            strong_seven_r7_evidence=TriStateEval.UNKNOWN)), path=TREND)  # noqa: F405
        self.assertIs(AdmissionDisposition.ADMISSION_PROPOSED, x.admission_disposition)  # noqa: F405

    def _signal_out(self, target=None, components=None, paths=ALL_PATHS, **kw):
        target = target or fact(is_limit_up_t_minus_1=False, streak_days=1,
                                lu_count_6d=1, lu_count_7d=2)
        components = components or comps(  # gene C false, trend ma5 false, zhongjun unknown
            volume_pattern_label="平量", pullback_status_label="正常", ma5_3d_above_value=False)
        return run_e1([target], paths=paths, components=components, **kw)

    def test_u_m11_26_gene_zhongjun_and_signal3(self):
        x = e1_item(run_e1([fact()]))
        self.assertIs(AdmissionDisposition.ADMISSION_PROPOSED, x.admission_disposition)  # noqa: F405
        self.assertIsNotNone(x.primary_mainline_rank_key)
        self.assertEqual(ML, x.primary_mainline_id)
        broken = not_lu(broken_board_status=TriStateEval.TRUE)  # noqa: F405
        x = e1_item(run_e1([broken], support=2))
        self.assertIs(TriStateEval.FALSE, x.route_evaluation_audit.gene_rule_c_status)  # noqa: F405
        self.assertIs(AdmissionDisposition.NOT_ELIGIBLE, x.admission_disposition)  # noqa: F405
        x = e1_item(run_e1([not_lu(lu_count_6d=0, lu_window_6d_has_unknown=True, lu_count_7d=0)],
                           support=2))
        self.assertIs(TriStateEval.UNKNOWN, x.route_evaluation_audit.gene_rule_a_status)  # noqa: F405
        self.assertIs(AdmissionDisposition.ROUTE_EVIDENCE_UNKNOWN, x.admission_disposition)  # noqa: F405
        zj = [role_record(role="FORMAL_ZHONGJUN")]
        x = e1_item(run_e1([fact()], paths=(ZJ,), roles=zj), path=ZJ)
        self.assertIs(AdmissionDisposition.ADMISSION_PROPOSED, x.admission_disposition)  # noqa: F405
        x = e1_item(run_e1([not_lu()], paths=(ZJ,), support=0, roles=zj), path=ZJ)
        self.assertIs(AdmissionDisposition.EXCLUDED_BY_HARD_GATE, x.admission_disposition)  # noqa: F405
        x = e1_item(run_e1([fact()], paths=(ZJ,)), path=ZJ)
        self.assertIs(AdmissionDisposition.ROUTE_EVIDENCE_UNKNOWN, x.admission_disposition)  # noqa: F405
        self.assertIs(TriStateEval.UNKNOWN, x.route_evaluation_audit.zhongjun_identity_status)  # noqa: F405
        out = self._signal_out()
        self.assertEqual(1, len([s for s in out.artifact.signal_only_records
                                 if s.stock_id == "600001.SH"]))
        sig = next(s for s in out.artifact.signal_only_records if s.stock_id == "600001.SH")
        self.assertTrue(sig.signal_only)
        self.assertFalse(sig.eligible_for_ap_r6_submission)
        self.assertEqual(2, sig.limit_ups_in_7d)

    def test_u_m11_26f_member_overrides_payload(self):
        self.skipTest("contract gap: frozen MainlinePoolAdmissionRequest has no private "
                      "member_overrides field; M11_FORBIDDEN_INPUT_DETECTED unconstructible")

    def test_u_m11_27_four_hard_gates_ma150_exemptions_no_short_circuit(self):
        x = e1_item(run_e1([not_lu()], paths=(TREND,), support=0), path=TREND)
        self.assertIs(AdmissionDisposition.EXCLUDED_BY_HARD_GATE, x.admission_disposition)  # noqa: F405
        self.assertIn("HARD_GATE_NO_BOARD_EFFECT", x.reason_codes)
        x = e1_item(run_e1([fact()], components=comps(hard2_support_break_value=True)))
        self.assertIn("HARD_GATE_HARD2_SUPPORT_BREAK", x.reason_codes)
        down = comps(ma150_20d_down_value=True)  # M03 VALID fact: 20d change < -0.5%
        ordinary = fact(is_limit_up_t_minus_1=False, streak_days=1, lu_count_6d=1, lu_count_7d=1)
        x = e1_item(run_e1([ordinary], components=down))
        self.assertIs(AdmissionDisposition.EXCLUDED_BY_HARD_GATE, x.admission_disposition)  # noqa: F405
        self.assertIn("HARD_GATE_MA150_DOWNTREND", x.reason_codes)
        x = e1_item(run_e1([ordinary], components=down, roles=[role_record()]))
        self.assertIs(H.PASS, x.extended_hard_gates_audit.ma150_trend_outcome)
        self.assertIn("M11_REVIEW_MA150_EXEMPTED_BY_IDENTITY", x.review_flags)
        x = e1_item(run_e1([fact()], components=down))  # 2 boards
        self.assertIn("M11_REVIEW_MA150_EXEMPTED_BY_BOARDS", x.review_flags)
        x = e1_item(run_e1([fact()], roles=[role_record()],
                           components=comps(channel_state_value=ChannelStateKind.IN_CHANNEL)))  # noqa: F405
        self.assertIs(AdmissionDisposition.EXCLUDED_BY_HARD_GATE, x.admission_disposition)  # noqa: F405
        self.assertIn("HARD_GATE_DESCENDING_CHANNEL", x.reason_codes)
        x = e1_item(run_e1([fact()], components=comps(
            channel_state_value=ChannelStateKind.LINE_BROKEN_PENDING)))  # noqa: F405
        self.assertIs(AdmissionDisposition.ADMISSION_PROPOSED, x.admission_disposition)  # noqa: F405
        self.assertIn("M11_REVIEW_CHANNEL_LINE_BROKEN_PENDING", x.review_flags)
        # six gates never short-circuit: every reject is audited in one item
        x = e1_item(run_e1([replace(ordinary, unadjusted_close_price="4.2", is_st=True)],
                           components=comps(ma150_20d_down_value=True, hard2_support_break_value=True,
                                            channel_state_value=ChannelStateKind.IN_CHANNEL)))  # noqa: F405
        g = x.extended_hard_gates_audit
        self.assertEqual((H.REJECT,) * 3, (g.hard2_support_break_outcome,
                                           g.ma150_trend_outcome, g.descending_channel_outcome))
        self.assertIs(H.REJECT, x.hard_gate_audit.category_gate_outcome)
        self.assertIs(H.REJECT, x.hard_gate_audit.price_gate_outcome)
        # E2 never applies the E1 four gates (fact carries no technical fields at all)
        item = evaluate_two_board_item(fact(), historical_in_pool=False)
        self.assertIs(ObservationDisposition.OBSERVATION_QUALIFIED,  # noqa: F405
                      item.observation_qualification_layer.observation_disposition)

    def test_u_m11_28_m03_not_evaluable_and_anchors(self):
        x = e1_item(run_e1([fact()], components=comps(
            channel_state_status=MS.NOT_EVALUABLE, channel_state_value=None)))
        self.assertIs(A.NOT_EVALUABLE, x.item_status)
        self.assertTrue(x.has_coexisting_not_evaluable)
        self.assertIn("M11_M03_TECH_COMPONENT_NOT_EVALUABLE", x.reason_codes)
        x = e1_item(run_e1([fact()], paths=(TREND,), components=comps(
            ma30w_rising_status=MS.NOT_EVALUABLE, ma30w_rising_value=None)), path=TREND)
        self.assertIs(A.NOT_EVALUABLE, x.item_status)
        art = run_e1([fact()]).artifact
        self.assertEqual(CH3_BASE_REF, art.ch3_base_ref)  # noqa: F405
        self.assertEqual(PLATFORM_SUPPORT_REF, art.platform_support_ref)  # noqa: F405
        self.assertIn("a703f306fbc5546ad6a0470c4876248da2a4d7ab", art.ch3_base_ref)

    def test_u_m11_28b_follower_review(self):
        self.skipTest("unreachable under the contract's own routes: a non-gene proposal "
                      "needs amount rank <=3 (strong trend) or formal zhongjun identity, "
                      "so 'no identity, streak<2, rank>20, ADMISSION_PROPOSED' cannot "
                      "occur; M11_REVIEW_FOLLOWER_AUDIT has no reachable trigger")

    def test_u_m11_29_szse_permission_block_isolated(self):
        out = run_e1([fact("000001.SZ"), fact("600001.SH")], support=0)
        self.assertIs(A.BLOCKED, e1_item(out, "000001.SZ").item_status)
        self.assertIn("M11_M03_NON_SSE_BLOCKED", e1_item(out, "000001.SZ").reason_codes)
        self.assertIs(AdmissionDisposition.ADMISSION_PROPOSED, e1_item(out).admission_disposition)  # noqa: F405
        self.assertIs(A.PARTIAL, out.artifact.artifact_status)
        self.assertIs(E.PUBLISHABLE_WITH_LIMITS, out.artifact.digest_publish_eligibility)
        # .SZ forced through channel 1 SAVED is rejected by the channel guard
        binds = (binding("000001.SZ", M03BindingChannel.PINNED_SAVED_RESULT),)  # noqa: F405
        x = e1_item(run_e1([fact("000001.SZ")], support=2, bindings=binds,
                           reads={"000001.SZ": m03_read("000001.SZ", exchange="SZSE")}), "000001.SZ")
        self.assertIs(A.BLOCKED, x.item_status)
        self.assertIn("M11_M03_UNPINNED_OR_MISMATCH", x.reason_codes)

    def test_u_m11_29b_m01_direct_technical_supply(self):
        self.skipTest("contract gap: no frozen field can request M01 direct technical "
                      "self-calculation; channel-1 guard rejection is tested above")

    def test_u_m11_30_any_gate_unknown_rejects_admission(self):
        ordinary = fact(is_limit_up_t_minus_1=False, streak_days=1, lu_count_6d=1, lu_count_7d=1)
        cases = [
            run_e1([fact(security_attr_status=A.UNKNOWN, board=None, is_st=None)]),
            run_e1([fact(price_daily_status=A.UNKNOWN, unadjusted_close_price=None)]),
            run_e1([fact()], members=("600001.SH", "600002.SH"), support=0),  # board effect unknown
            run_e1([fact()], components=comps(hard2_support_break_status=MS.UNKNOWN,
                                              hard2_support_break_value=None)),
            run_e1([ordinary], components=comps(ma150_20d_down_status=MS.UNKNOWN,
                                                ma150_20d_down_value=None)),
            run_e1([fact()], components=comps(channel_state_status=MS.UNKNOWN,
                                              channel_state_value=None)),
        ]
        for i, out in enumerate(cases):
            with self.subTest(gate=i):
                x = e1_item(out)
                self.assertIs(AdmissionDisposition.GATE_EVIDENCE_UNKNOWN, x.admission_disposition)  # noqa: F405
                self.assertIs(A.UNKNOWN, x.item_status)
        out = run_e1([fact()], support_unknown=True, components=comps(
            hard2_support_break_status=MS.UNKNOWN, hard2_support_break_value=None,
            channel_state_status=MS.NOT_EVALUABLE, channel_state_value=None))
        x = e1_item(out)
        self.assertIs(A.UNKNOWN, x.item_status)
        self.assertTrue(x.has_coexisting_not_evaluable)
        self.assertIs(A.UNKNOWN, out.artifact.artifact_status)
        self.assertIs(E.WITHHELD, out.artifact.digest_publish_eligibility)  # B4 cell 7/8

    def test_u_m11_31_trial_params_and_ap_r6_boundary(self):
        x = e1_item(run_e1([fact()], gate=PENDING))
        self.assertIs(AdmissionDisposition.NOT_EVALUABLE_RULE_PENDING, x.admission_disposition)  # noqa: F405
        out = run_e1([fact()])
        x = e1_item(out)
        self.assertIs(AdmissionDisposition.ADMISSION_PROPOSED, x.admission_disposition)  # noqa: F405
        self.assertTrue(x.requires_ap_r6_authorization)
        self.assertFalse(out.artifact.formal_pool_mutated)
        self.assertFalse(out.artifact.formal_cmd_triggered)
        self.assertFalse(out.artifact.trading_advice_generated)
        self.assertIn("OPEN-M11-01:TRIAL_P_PARAMS_NOT_FINALIZED", out.artifact.open_rule_disclosures)

    # ---------------------------------------------------------- U-32..34
    def test_u_m11_32_component_guard_four_classes(self):
        ordinary = fact(is_limit_up_t_minus_1=False, streak_days=1, lu_count_6d=1, lu_count_7d=1)
        # (a) UNKNOWN / NOT_EVALUABLE carrying hostile old values
        x = e1_item(run_e1([ordinary], components=comps(ma150_20d_down_status=MS.UNKNOWN,
                                                        ma150_20d_down_value=False)))
        self.assertIs(H.UNKNOWN, x.extended_hard_gates_audit.ma150_trend_outcome)
        x = e1_item(run_e1([fact()], components=comps(
            channel_state_status=MS.NOT_EVALUABLE,
            channel_state_value=ChannelStateKind.CONFIRMED_OUT)))  # noqa: F405
        self.assertIs(H.NOT_EVALUABLE, x.extended_hard_gates_audit.descending_channel_outcome)
        self.assertIs(ChannelStateKind.NOT_EVALUABLE, x.extended_hard_gates_audit.channel_state)  # noqa: F405
        x = e1_item(run_e1([fact()], components=comps(
            ma5_10_20_bull_value=False, high_volume_unbroken_value=False,
            breakout_status_label="未突破", trend_score_status=MS.UNKNOWN, trend_score_value="85")))
        self.assertIs(TriStateEval.UNKNOWN, x.route_evaluation_audit.gene_rule_d_status)  # noqa: F405
        # (b) VALID contradictions, gate and route components alike
        bad = [
            (comps(hard2_support_break_value=None), GENE),
            (comps(channel_state_value=ChannelStateKind.UNKNOWN), GENE),  # noqa: F405
            (comps(position_label_value=None), GENE),
            (comps(volume_pattern_label="非法标签"), GENE),
            (comps(pullback_status_label="非法回踩标签"), GENE),
            (comps(breakout_status_label="非法突破标签"), GENE),
            (comps(trend_score_value="NaN"), GENE),
            (comps(ma5_3d_above_status=MS.NOT_APPLICABLE, ma5_3d_above_value=None), TREND),
        ]
        for c, path in bad:
            with self.subTest(path=path, comps=c):
                x = e1_item(run_e1([fact()], paths=(path,), components=c), path=path)
                self.assertIs(A.BLOCKED, x.item_status)
                self.assertIn("M11_M03_TECH_COMPONENT_CONTRADICTION_BLOCKED", x.reason_codes)
        # (c) atomic FAILED under COMPLETE outer read; outer BLOCKED never reads inner
        for c, path in ((comps(hard2_support_break_status=MS.FAILED, hard2_support_break_value=None), GENE),
                        (comps(ma5_3d_above_status=MS.FAILED, ma5_3d_above_value=None), TREND)):
            out = run_e1([fact()], paths=(path,), components=c)
            self.assertIs(A.FAILED, out.artifact.artifact_status)
            self.assertIs(E.WITHHELD, out.artifact.digest_publish_eligibility)
            self.assertIn("M11_M03_READ_FAILED", e1_item(out, path=path).reason_codes)
        failed_view = m03_view("600001.SH", e1_technical_components=comps(
            hard2_support_break_status=MS.FAILED, hard2_support_break_value=None))
        x = e1_item(run_e1([fact()], reads={"600001.SH": PinnedM03ReadResult(A.BLOCKED, failed_view)}))  # noqa: F405
        self.assertIs(A.BLOCKED, x.item_status)
        # (d1) adjustment-chain break + VALID is a contradiction; chain + UNKNOWN
        # gate components can never propose (see skip below for Rule C shape)
        chain = (Diagnostic("ADJUSTMENT_INPUT_MISSING_OR_INVALID", "qfq chain broken"),)
        x = e1_item(run_e1([fact()], reads={"600001.SH": m03_read("600001.SH", diagnostics=chain)}))
        self.assertIs(A.BLOCKED, x.item_status)
        self.assertIn("M11_M03_TECH_COMPONENT_CONTRADICTION_BLOCKED", x.reason_codes)
        unknown_qfq = comps(hard2_support_break_status=MS.UNKNOWN, hard2_support_break_value=None,
                            ma150_20d_down_status=MS.UNKNOWN, ma150_20d_down_value=None,
                            channel_state_status=MS.UNKNOWN, channel_state_value=None,
                            pullback_status_status=MS.UNKNOWN, pullback_status_label=None)
        x = e1_item(run_e1([fact()], reads={"600001.SH": m03_read(
            "600001.SH", diagnostics=chain, e1_technical_components=unknown_qfq)}))
        self.assertIs(AdmissionDisposition.GATE_EVIDENCE_UNKNOWN, x.admission_disposition)  # noqa: F405
        # (d2) Rule A missing / contradiction / interval semantics
        x = e1_item(run_e1([fact(lu_count_6d=None, lu_window_6d_has_unknown=False)]))
        self.assertIs(TriStateEval.UNKNOWN, x.route_evaluation_audit.gene_rule_a_status)  # noqa: F405
        x = e1_item(run_e1([not_lu(lu_count_6d=0, lu_window_6d_has_unknown=None, lu_count_7d=0)],
                           support=2))
        self.assertIs(TriStateEval.UNKNOWN, x.route_evaluation_audit.gene_rule_a_status)  # noqa: F405
        for f, support in ((fact(lu_count_6d=0), 1),
                           (not_lu(lu_count_6d=0, lu_window_6d_has_unknown=False, lu_count_7d=2), 2)):
            x = e1_item(run_e1([f], support=support))
            self.assertIs(A.BLOCKED, x.item_status)
            self.assertIn("M11_M01_FACT_CONTRADICTION_BLOCKED", x.reason_codes)
        x = e1_item(run_e1([not_lu(lu_count_6d=0, lu_window_6d_has_unknown=True, lu_count_7d=2)],
                           support=2))
        self.assertIsNot(A.BLOCKED, x.item_status)
        self.assertIs(TriStateEval.UNKNOWN, x.route_evaluation_audit.gene_rule_a_status)  # noqa: F405

    def test_u_m11_32d_rule_c_chain_break_unknown_shape(self):
        self.skipTest("unreachable as stated: a QFQ chain break makes the hard2/MA150/channel "
                      "gate components UNKNOWN (or VALID = contradiction), so GH_PASS can "
                      "never precede route evaluation and Rule C=UNKNOWN is unobservable; "
                      "both reachable halves are asserted above")

    def test_u_m11_33_ma150_coexisting_ne_and_contradiction_before_exemption(self):
        df07_unknown = fact(df07_limit_status=A.UNKNOWN)
        ma150_ne = comps(ma150_20d_down_status=MS.NOT_EVALUABLE, ma150_20d_down_value=None)
        out = run_e1([df07_unknown], support=2, support_unknown=True, components=ma150_ne)
        x = e1_item(out)
        self.assertIs(H.UNKNOWN, x.extended_hard_gates_audit.ma150_trend_outcome)
        self.assertIs(AdmissionDisposition.GATE_EVIDENCE_UNKNOWN, x.admission_disposition)  # noqa: F405
        self.assertTrue(x.has_coexisting_not_evaluable)
        self.assertIs(A.UNKNOWN, out.artifact.artifact_status)
        self.assertIs(E.WITHHELD, out.artifact.digest_publish_eligibility)  # cell 7/8, not 5
        x = e1_item(run_e1([replace(df07_unknown, unadjusted_close_price="4.2")],
                           support=2, components=ma150_ne))
        self.assertIs(AdmissionDisposition.EXCLUDED_BY_HARD_GATE, x.admission_disposition)  # noqa: F405
        self.assertIs(A.COMPLETE, x.item_status)
        self.assertTrue(x.has_coexisting_not_evaluable)
        x = e1_item(run_e1([fact()], components=ma150_ne, roles=[role_record()]))
        self.assertIs(H.PASS, x.extended_hard_gates_audit.ma150_trend_outcome)
        self.assertFalse(x.has_coexisting_not_evaluable)
        self.assertIs(AdmissionDisposition.ADMISSION_PROPOSED, x.admission_disposition)  # noqa: F405
        # (d) leader exemption never lifts a state/value contradiction
        contradictions = [
            comps(ma150_20d_down_value=None),
            comps(ma150_20d_down_value="false"),
            comps(ma150_20d_down_status=MS.NOT_APPLICABLE, ma150_20d_down_value=None),
            comps(ma150_20d_down_status="VALID"),  # non-enum status
        ]
        for c in contradictions:
            with self.subTest(comps=c.ma150_20d_down_status):
                x = e1_item(run_e1([fact()], components=c, roles=[role_record()]))
                self.assertIs(H.BLOCKED, x.extended_hard_gates_audit.ma150_trend_outcome)
                self.assertIs(A.BLOCKED, x.item_status)
                self.assertFalse(x.has_coexisting_not_evaluable)
        chain = (Diagnostic("ADJUSTMENT_INPUT_MISSING_OR_INVALID", "qfq chain broken"),)
        x = e1_item(run_e1([fact()], roles=[role_record()],
                           reads={"600001.SH": m03_read("600001.SH", diagnostics=chain)}))
        self.assertIs(A.BLOCKED, x.item_status)
        x = e1_item(run_e1([fact("000001.SZ")], roles=[role_record("000001.SZ")]), "000001.SZ")
        self.assertIs(A.BLOCKED, x.item_status)  # legal source block, hard2/channel unexempt
        self.assertIn("M11_M03_NON_SSE_BLOCKED", x.reason_codes)

    def test_u_m11_34_signal3_full_route_proof(self):
        mine = lambda out: [s for s in out.artifact.signal_only_records  # noqa: E731
                            if s.stock_id == "600001.SH"]
        out = self._signal_out()  # gene/trend NOT_ELIGIBLE + zhongjun UNKNOWN (e)
        self.assertEqual(1, len(mine(out)))
        self.assertIn("M11_SIGNAL3_OBSERVED", [d.code for d in out.artifact.diagnostics])
        self.assertEqual(0, len([x for x in out.artifact.admission_items
                                 if x.qualification_key.stock_id == "600001.SH"
                                 and x.admission_disposition is AdmissionDisposition.ADMISSION_PROPOSED]))  # noqa: F405
        for paths in ((GENE,), (GENE, TREND)):  # (b) subset: no dark evaluation
            out = self._signal_out(paths=paths)
            self.assertEqual((), out.artifact.signal_only_records)
            self.assertEqual(set(paths), {x.qualification_key.path_id
                                          for x in out.artifact.admission_items
                                          if x.qualification_key.stock_id == "600001.SH"})
        unknown_df07 = fact(df07_limit_status=A.UNKNOWN, lu_count_7d=2,
                            is_limit_up_t_minus_1=False)  # (c) old values never FALSE
        self.assertEqual([], mine(self._signal_out(unknown_df07, support=2)))
        self.assertEqual([], mine(self._signal_out(pool=[rec()])))            # (d) in pool
        self.assertEqual([], mine(self._signal_out(gate=PENDING)))            # (d) pending
        self.assertEqual([], mine(run_e1([fact(is_limit_up_t_minus_1=False, streak_days=1,
                                               lu_count_6d=1, lu_count_7d=2)],
                                         paths=ALL_PATHS)))                   # (d) proposed
        for c6, c7 in ((0, 2), (1, 3)):  # (f1) cross-window impossibility
            out = self._signal_out(not_lu(lu_count_6d=c6, lu_window_6d_has_unknown=False,
                                          lu_count_7d=c7), support=2)
            self.assertEqual([], mine(out))
            x = e1_item(out)
            self.assertIs(A.BLOCKED, x.item_status)
            self.assertIn("M11_M01_FACT_CONTRADICTION_BLOCKED", x.reason_codes)
        out = self._signal_out(  # (f2) six-day-unknown interval stays legal
            not_lu(lu_count_6d=0, lu_window_6d_has_unknown=True, lu_count_7d=2),
            components=comps(ma5_3d_above_value=False), support=2)
        self.assertEqual(1, len(mine(out)))
        self.assertIs(AdmissionDisposition.ROUTE_EVIDENCE_UNKNOWN, e1_item(out).admission_disposition)  # noqa: F405

    def test_u_m11_34a_all_not_eligible_shape(self):
        self.skipTest("unreachable as stated: zhongjun alive/board-effect/not-faded are TRUE "
                      "once GH_PASS holds and identity is TRUE or UNKNOWN (never FALSE in "
                      "the frozen DTOs), so three-route all-NOT_ELIGIBLE cannot occur; the "
                      "UNKNOWN-route positive (e) is asserted above")

    # ---------------------------------------------------------- §3.3 + Service A0
    def test_diagnostic_codes_58_exact_and_engine_subset(self):
        contract_3_3 = {
            "M11_INVALID_REQUEST_CONTEXT", "M11_INVALID_CUTOFF", "M11_CUTOFF_ORDER_VIOLATION",
            "M11_FORBIDDEN_INPUT_DETECTED", "M11_STRONG_V17_GATE_VIOLATION",
            "M11_CALENDAR_READ_FAILED", "M11_CALENDAR_EXCHANGE_BLOCKED", "M11_CALENDAR_UNKNOWN",
            "M11_MARKET_CLOSED", "M11_RS05_SNAPSHOT_READ_FAILED", "M11_AP_R7_NOT_LIVE_OR_BLOCKED",
            "M11_ZERO_LIVE_DAY", "M11_EMPTY_VERIFIED_SCOPE", "M11_LIVE_OR_SCOPE_UNKNOWN",
            "M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION", "M11_POOL_SNAPSHOT_UNKNOWN",
            "M11_EMPTY_ACTIVE_POOL", "M11_EMPTY_UNIVERSE", "M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED",
            "M11_ROLE_SNAPSHOT_UNKNOWN", "M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED",
            "M11_M09_E1_READ_FAILED", "M11_M09_E1_UNPINNED_OR_MISMATCH",
            "M11_M09_E1_UNKNOWN_R_C7_REJECTED", "M11_M09_E1_NOT_EVALUABLE",
            "M11_M01_FACT_READ_FAILED", "M11_M01_ECHO_MISMATCH_BLOCKED",
            "M11_M01_FACT_CONTRADICTION_BLOCKED", "M11_M01_ROWS_MISSING_UNKNOWN",
            "M11_M01_DF07_BLOCKED", "M11_F10_SOURCE_RETIRED", "M11_ALREADY_IN_POOL_SKIPPED",
            "M11_ALREADY_IN_OBSERVATION_POOL", "M11_STRONG_V17_CONTRACT_GATE_PENDING",
            "M11_M03_TECH_COMPONENT_NOT_EVALUABLE", "M11_M03_TECH_COMPONENT_CONTRADICTION_BLOCKED",
            "M11_REVIEW_MA150_GATE_UNKNOWN", "M11_REVIEW_CHANNEL_GATE_UNKNOWN",
            "M11_REVIEW_CHANNEL_LINE_BROKEN_PENDING", "M11_REVIEW_MA150_EXEMPTED_BY_IDENTITY",
            "M11_REVIEW_MA150_EXEMPTED_BY_BOARDS", "M11_REVIEW_HARD2_EXCLUSION_UNKNOWN",
            "M11_REVIEW_BOARD_EFFECT_UNKNOWN", "M11_REVIEW_FOLLOWER_AUDIT", "M11_SIGNAL3_OBSERVED",
            "M11_M03_READ_FAILED", "M11_M03_UNPINNED_OR_MISMATCH", "M11_M03_NON_SSE_BLOCKED",
            "M11_MA10_EXIT_TRIGGERED", "M11_MA10_WINDOW_INSUFFICIENT",
            "M11_FORMAL_FADE_EXIT_TRIGGERED", "M11_ROLE_IDENTITY_UNKNOWN_HOLD",
            "M11_LIFECYCLE_RULE_TBD", "M11_INVARIANT_VIOLATION", "M11_INTERNAL_ENGINE_FAILED",
            "M11_M12_SAVE_FAILED", "M11_PINNED_VERSION_MISMATCH", "M11_STUDY_VERSION_CONFLICT",
        }
        self.assertEqual(58, len(contract_3_3))
        self.assertEqual(contract_3_3, set(M11_CONTRACT_DIAGNOSTIC_CODES))  # noqa: F405
        engine = Path(__file__).resolve().parents[2] / "engines/theme_engine/m11_strong_stock.py"
        emitted = set(re.findall(r'"(M11_[A-Z0-9_]+)"', engine.read_text()))
        self.assertLessEqual(emitted, contract_3_3)  # no invented code
        # exactly three §3.3 codes have no reachable trigger in the frozen DTOs
        self.assertEqual({"M11_FORBIDDEN_INPUT_DETECTED", "M11_STRONG_V17_GATE_VIOLATION",
                          "M11_REVIEW_FOLLOWER_AUDIT"}, contract_3_3 - emitted)

    def test_service_a0_zero_upstream_calls(self):
        # None ports: any upstream call would raise, so BLOCKED proves A0 ran first.
        svc = M11StrongStockServiceImpl(m01_port=None, history_port=None, upstream_port=None)
        e1 = MainlinePoolAdmissionRequest(  # noqa: F405
            trade_date=T, cutoff_at=CUT, run_id="r", purpose="unit", target_mainline_id=ML,
            live_snapshot_version="latest", pool_snapshot_version="m12:pool:v1",
            role_snapshot_version="m12:role:v1", m09_e1_pinned_version_ref="m12:m09:v1",
            target_path_ids=(GENE,), read_semantics="STRICT_PIT")
        for out in (svc.run_mainline_pool_admission(e1),
                    svc.run_independent_two_board_observation(
                        e2_request(("600001.SH",), read_semantics="STRICT_PIT")),
                    svc.run_pool_lifecycle_study(e3_request((), cutoff_at=datetime(2026, 12, 3, 16, 35))),
                    svc.run_independent_two_board_observation("not a request")):
            self.assertEarly(out, A.BLOCKED)
            self.assertIs(E.WITHHELD, out.publish_eligibility)

    def test_service_staged_short_circuit_none_sentinels(self):
        # §3.1 staged reads: each early ruling is returned before any later
        # port is touched.  Later ports are None (or lack the later method),
        # so any later call would raise and change the outcome.  The staged
        # DTOs are real frozen-contract DTOs; no mock library, no fake data.
        class CalendarPort:
            def __init__(self, cal):
                self._cal = cal
            def read_calendar(self, **kw):
                return self._cal

        class LivePort:
            def __init__(self, live):
                self._live = live
            def read_pinned_live_snapshot(self, **kw):
                return self._live

        class PoolPort:
            def __init__(self, pool):
                self._pool = pool
            def read_pinned_pool_snapshot(self, **kw):
                return self._pool

        e1 = MainlinePoolAdmissionRequest(  # noqa: F405
            trade_date=T, cutoff_at=CUT, run_id="r", purpose="unit", target_mainline_id=ML,
            live_snapshot_version="m12:live:20261203:v1",
            pool_snapshot_version="m12:pool-t1:20261203:v1",
            role_snapshot_version="m12:role-t1:20261203:v1",
            m09_e1_pinned_version_ref=f"m12:m09-e1:20261203:{ML}:v1",
            target_path_ids=(GENE,), m03_stock_bindings=(),
            strong_v17_gate_status=FROZEN, persist_to_m12=False)
        closed = M11StrongStockServiceImpl(
            m01_port=CalendarPort(calendar(is_open=False)), history_port=None, upstream_port=None)
        self.assertEarly(closed.run_mainline_pool_admission(e1),
                         A.NOT_EVALUABLE, "M11_MARKET_CLOSED")
        zero_live = M11StrongStockServiceImpl(
            m01_port=CalendarPort(calendar()),
            history_port=LivePort(PinnedLiveSnapshotReadResult(  # noqa: F405
                A.COMPLETE, "m12:live:20261203:v1", T, CUT, "CURRENT_READ", ())),
            upstream_port=None)
        self.assertEarly(zero_live.run_mainline_pool_admission(e1),
                         A.NOT_EVALUABLE, "M11_ZERO_LIVE_DAY")
        empty_universe = M11StrongStockServiceImpl(
            m01_port=CalendarPort(calendar()), history_port=None, upstream_port=None)
        self.assertEarly(empty_universe.run_independent_two_board_observation(e2_request(())),
                         A.NOT_EVALUABLE, "M11_EMPTY_UNIVERSE")
        empty_pool = M11StrongStockServiceImpl(
            m01_port=CalendarPort(calendar()), history_port=PoolPort(pool_snapshot(())),
            upstream_port=None)
        self.assertEarly(empty_pool.run_pool_lifecycle_study(e3_request(())),
                         A.NOT_EVALUABLE, "M11_EMPTY_ACTIVE_POOL")

    def test_h2_partial_df07_blocked_batch_no_echo_mismatch(self):
        # Bridge synthesis: echo-clean PARTIAL batch, per-stock DF-07 BLOCKED.
        # E1 must consume the price facts without an echo-mismatch ruling.
        blocked = fact(df07_limit_status=A.BLOCKED, is_limit_up_t=None,
                       is_limit_up_t_minus_1=None, streak_days=None,
                       lu_count_6d=None, lu_count_7d=None,
                       lu_window_6d_has_unknown=None, broken_board_status=None)
        out = run_e1([blocked], support=0,
                     batch=batch_of([blocked], read_status=A.PARTIAL,
                                    market_df07_available=False))
        codes = [d.code for d in out.handover_diagnostics]
        self.assertNotIn("M11_M01_ECHO_MISMATCH_BLOCKED", codes)
        self.assertIsNotNone(out.artifact)


if __name__ == "__main__":
    unittest.main()
