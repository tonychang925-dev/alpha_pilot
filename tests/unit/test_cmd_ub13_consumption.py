"""Unit tests for UB-13 baseline consumption propagation and minimal IF carriers
(IF-02 / IF-03 / IF-04 / IF-06 / IF-09).

Authority:
* Frozen CMD Detailed Design v0.1.8 (SHA-256 fb0f4404...):
  SS2.1 item 2 UB-13 three-domain propagation equation (a)-(c),
  SS2.3.2 / SS2.3.3 IF-09 envelope, SS9.5.3-SS9.5.4 (M10),
  SS9.6.3-SS9.6.7 (M11 pool/role/fade), SS9.12.1 single-snapshot mapping,
  SS9.12.2 IF-02/03/04/06/09, Appendix B.1.1 UB-13.
* Frozen CMD Contract v0.1 (SHA-256 9292d75c...):
  SS4.5 item 3, SS5 UB-13 row.

Zero test doubles: exercises the real contract dataclasses, real propagation
functions, and real production validators in engines/.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import unittest

from core.contracts import m10 as C10
from core.contracts import m11 as C11
from core.contracts import m12 as C12
from core.contracts.cmd import (
    CMD_TIME_REQUIRED_KINDS,
    UB13_BASELINE_REASON_CODE,
    CoverageItem,
    ObjectKey,
    UnifiedFormalRecordHeader,
    apply_ub13_propagation,
    is_ub13_baseline_record,
    recompute_ub13_read_status,
)
from core.contracts.m01 import Diagnostic
from core.contracts.m05 import ArtifactStatus
from core.contracts.m12 import (
    ExecutionContext,
    FormalHistorySnapshotEnvelope,
    READ_SEMANTICS_PHASE1A,
    Rs05SnapshotExpectation,
    SnapshotDomain,
    SnapshotEmptyKind,
)
from engines.cmd_engine import write_set
from engines.support_engine import m12_collaboration
from engines.theme_engine import m10_role_research, m11_strong_stock
from source_adapters.market import cmd_ac06_readback_postgres as ac06

TZ8 = timezone(timedelta(hours=8))
TRADE_DATE = date(2026, 12, 3)
PREV_DATE = date(2026, 12, 2)
T_T1_P1 = datetime(2026, 12, 2, 10, 0, tzinfo=TZ8)
T_T1_EOD = datetime(2026, 12, 2, 15, 30, tzinfo=TZ8)
T_DAY_10 = datetime(2026, 12, 3, 10, 0, tzinfo=TZ8)
T_DAY_CUT = datetime(2026, 12, 3, 16, 0, tzinfo=TZ8)
SHA_SRC = hashlib.sha256(b"ub13:unit:source").hexdigest()
SHA_BASE = hashlib.sha256(b"ub13:unit:baseline").hexdigest()


def _cmd_hdr(record_source: str, *, cmd_id: str = "cmd-ub13-1",
             applied_at: datetime = T_T1_P1) -> dict:
    return UnifiedFormalRecordHeader.for_cmd(
        origin_command_id=cmd_id,
        origin_approval_ref="oa-ub13-1",
        origin_cmd_applied_at=applied_at,
        last_change_command_id=cmd_id,
        last_change_approval_ref="oa-ub13-1",
        last_change_cmd_applied_at=applied_at,
        record_source=record_source,
    ).to_json_dict()


def _base_hdr(record_source: str) -> dict:
    return UnifiedFormalRecordHeader.for_baseline(
        baseline_source_ref="baseline:ub13:init-001",
        baseline_source_digest=SHA_BASE,
        initialization_manifest_ref="im-ub13-001",
        record_source=record_source,
    ).to_json_dict()


def _cov_present(domain: str, parts: tuple[str, ...],
                 ref: str = "v-ub13-1") -> CoverageItem:
    return CoverageItem(
        object_key=ObjectKey(domain, parts),
        coverage_state="VERIFIED_PRESENT",
        source_snapshot_ref=ref,
        source_digest=SHA_SRC,
        evidence_refs=(ref,),
        reason_code=None,
        observed_at=T_T1_EOD,
    )


def _cov_absent(domain: str, parts: tuple[str, ...],
                ref: str = "v-ub13-1") -> CoverageItem:
    return CoverageItem(
        object_key=ObjectKey(domain, parts),
        coverage_state="VERIFIED_ABSENT",
        source_snapshot_ref=ref,
        source_digest=SHA_SRC,
        evidence_refs=(ref,),
        reason_code=None,
        observed_at=T_T1_EOD,
    )


def _role_rec(role_id: str, mid: str, cyc: str, role_type: str,
              stock_id: str, hdr: dict) -> dict:
    return {
        "record_kind": "ROLE_TENURE",
        "role_record_id": role_id,
        "mainline_id": mid,
        "identity_cycle_id": cyc,
        "role_type": role_type,
        "stock_id": stock_id,
        "valid_from": "2026-12-01",
        "valid_to": None,
        "effective_from": "2026-12-01",
        "revoked_or_replaced_trade_date": None,
        "revoked_cmd_applied_at": None,
        "ended_trade_date": None,
        "ended_cmd_applied_at": None,
        **hdr,
    }


def _pool_rec(seg_id: str, stock_id: str, mid: str, path_id: str,
              hdr: dict, *, is_effective: bool | None = True) -> dict:
    return {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": seg_id,
        "previous_qualification_segment_id": None,
        "qualification_key": {
            "stock_id": stock_id,
            "domain_type": "MAINLINE",
            "domain_id": mid,
            "path_id": path_id,
        },
        "entry_trade_date": "2026-12-01",
        "admitted_trade_date": "2026-12-01",
        "origin_attribution": "m11:e1:ub13",
        "related_observation_ref": None,
        "scope_version_ref": "scope-ub13-v1",
        "identity_cycle_id": "cyc-1",
        "registry_identity_ref": "v-reg-ub13",
        "is_effective": is_effective,
        **hdr,
    }


def _fade_conf_rec(fade_id: str, mid: str, cyc: str, hdr: dict) -> dict:
    return {
        "record_kind": "FADE_CONFIRMATION_EVENT",
        "fade_event_id": fade_id,
        "mainline_id": mid,
        "identity_cycle_id": cyc,
        "business_effective_date": "2026-12-02",
        "candidate_asset_ref": "m09:r1:ub13",
        "candidate_version_ref": "v-m09-r1",
        "candidate_digest": SHA_SRC,
        "candidate_live_snapshot_version": "v-reg-ub13",
        "candidate_scope_version": "scope-ub13-v1",
        "evidence_refs": ["ev:fade:ub13"],
        **hdr,
    }


def _live_exit_rec(exit_id: str, mid: str, cyc: str, hdr: dict,
                   *, fade_ref: str | None = "fade-1") -> dict:
    return {
        "record_kind": "LIVE_EXIT_EVENT",
        "live_exit_event_id": exit_id,
        "mainline_id": mid,
        "identity_cycle_id": cyc,
        "business_effective_date": "2026-12-02",
        "exit_basis_kind": (
            "CONFIRMED_FORMAL_FADE" if fade_ref is not None
            else "OWNER_APPROVED_NON_FADE"
        ),
        "related_fade_event_ref": fade_ref,
        "evidence_refs": ["ev:exit:ub13"],
        **hdr,
    }


def _gate_from_propagation(
    domain: str,
    version: str,
    *,
    basis: str,
    cutoff: datetime,
    records: tuple,
    coverage_items: tuple[CoverageItem, ...],
    contains_same_day: bool = False,
    same_day_refs: tuple[str, ...] = (),
    enumeration_status: str = "VERIFIED",
) -> ac06.FormalReadGateResult:
    prop = apply_ub13_propagation(
        domain,
        records=records,
        historical_records=(),
        coverage_items=coverage_items,
        enumeration_status=enumeration_status,
        diagnostics=(),
    )
    raw_row = {
        "snapshot_domain": domain,
        "snapshot_version": version,
        "trade_date": TRADE_DATE,
        "cutoff_at": cutoff,
        "ledger_as_of": T_T1_EOD,
        "snapshot_as_of_basis": basis,
        "contains_same_day_t_cmd_changes": contains_same_day,
        "same_day_role_cmd_change_refs": list(same_day_refs),
        "records": list(records),
        "historical_records": [],
        "coverage_items": [ci.to_json_dict() for ci in coverage_items],
        "read_status": prop.read_status.value,
        "is_verified_legal_empty": prop.is_verified_legal_empty,
    }
    envelope = None
    if domain in {d.value for d in SnapshotDomain}:
        envelope = FormalHistorySnapshotEnvelope(
            read_status=prop.read_status,
            snapshot_domain=SnapshotDomain(domain),
            echoed_snapshot_version=version,
            trade_date=TRADE_DATE,
            cutoff_at=cutoff,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis=basis,
            contains_same_day_t_cmd_changes=contains_same_day,
            is_verified_legal_empty=prop.is_verified_legal_empty,
            seed_provenance=None,
            records=prop.records,
            isolated_unconfirmed_candidates=(),
            candidate_channel_status=None,
            diagnostics=prop.diagnostics,
            projection_id="proj-ub13-1",
            issued_by_read_port_id="port-ub13-1",
            empty_kind=prop.empty_kind,
            coverage_items=prop.coverage_items,
        )
    return ac06.FormalReadGateResult(
        read_status=prop.read_status.value,
        truth_code="ST_PARTIAL" if prop.read_status is ArtifactStatus.PARTIAL else "ST1",
        snapshot_domain=domain,
        snapshot_version=version,
        trade_date=TRADE_DATE,
        presented_binding_digest=SHA_SRC,
        row_binding_digest=SHA_SRC,
        envelope=envelope,
        raw_row=raw_row,
        projection_id="proj-ub13-1",
        issued_by_read_port_id="port-ub13-1",
        audit_id="aud-ub13-1",
        active_intermediate_state_refs=(),
        diagnostics=prop.diagnostics,
        coverage_items=prop.coverage_items,
        ub13_keys=prop.ub13_keys,
        projected_records=prop.records,
        projected_historical_records=prop.historical_records,
    )


class Ub13TriggerClosedSetTest(unittest.TestCase):
    """Scope item 1: CmdTimeRequiredKinds closed set & trigger predicate."""

    def test_trigger_closed_set_exact(self):
        self.assertEqual(
            CMD_TIME_REQUIRED_KINDS,
            frozenset({
                "ROLE_TENURE",
                "POOL_QUALIFICATION_RECORD",
                "FADE_CONFIRMATION_EVENT",
                "LIVE_EXIT_EVENT",
            }),
        )

    def test_trigger_predicate_four_kinds_and_non_time_controls(self):
        # Baseline records in the 4 required kinds trigger UB-13
        self.assertTrue(is_ub13_baseline_record(
            _role_rec("r1", "ml-1", "cyc-1", "FORMAL_LEADER", "600519.SH",
                      _base_hdr("CMD_ROLE"))))
        self.assertTrue(is_ub13_baseline_record(
            _pool_rec("p1", "600519.SH", "ml-1", "PATH_GENE",
                      _base_hdr("CMD_POOL"), is_effective=None)))
        self.assertTrue(is_ub13_baseline_record(
            _fade_conf_rec("f1", "ml-1", "cyc-1",
                           _base_hdr("CMD_FADE_CONFIRMATION"))))
        self.assertTrue(is_ub13_baseline_record(
            _live_exit_rec("e1", "ml-1", "cyc-1",
                           _base_hdr("CMD_LIVE_EXIT"))))

        # CMD records with timestamps do NOT trigger UB-13
        self.assertFalse(is_ub13_baseline_record(
            _role_rec("r2", "ml-1", "cyc-1", "FORMAL_LEADER", "600519.SH",
                      _cmd_hdr("CMD_ROLE"))))
        self.assertFalse(is_ub13_baseline_record(
            _pool_rec("p2", "600519.SH", "ml-1", "PATH_GENE",
                      _cmd_hdr("CMD_POOL"))))
        self.assertFalse(is_ub13_baseline_record(
            _fade_conf_rec("f2", "ml-1", "cyc-1",
                           _cmd_hdr("CMD_FADE_CONFIRMATION"))))
        self.assertFalse(is_ub13_baseline_record(
            _live_exit_rec("e2", "ml-1", "cyc-1",
                           _cmd_hdr("CMD_LIVE_EXIT"))))

        # Malformed CMD record with None time must NOT be masked as UB-13
        bad_cmd = _role_rec("r3", "ml-1", "cyc-1", "FORMAL_LEADER",
                            "600519.SH", _cmd_hdr("CMD_ROLE"))
        bad_cmd["origin_cmd_applied_at"] = None
        self.assertFalse(is_ub13_baseline_record(bad_cmd))

        # Non-time kinds (REGISTRY_RECORD / SCOPE_RECORD) NEVER trigger UB-13
        reg_base = {
            "record_kind": "REGISTRY_RECORD",
            "mainline_id": "ml-1",
            "canonical_subject_key": "subj:ml-1",
            "identity_cycle_id": "cyc-1",
            "identity_status": "confirmed",
            "is_live": True,
            "valid_from": "2026-12-01",
            "valid_to": None,
            "current_scope_version": "scope-v1",
            **_base_hdr("CMD_IDENTITY"),
        }
        scope_base = {
            "record_kind": "SCOPE_RECORD",
            "mainline_id": "ml-1",
            "identity_cycle_id": "cyc-1",
            "scope_version": "scope-v1",
            "member_root_ids": ["root-1"],
            "member_stock_ids": ["600519.SH"],
            "scope_members_verified": True,
            "member_overrides": [],
            "source_asset_ref": "asset:1",
            "source_version_ref": "v-1",
            "source_digest": SHA_SRC,
            "source_as_of": T_T1_EOD.isoformat(),
            "source_cutoff_at": T_T1_EOD.isoformat(),
            "root_member_mapping_ref": "map:1",
            "valid_from": "2026-12-01",
            "valid_to": None,
            **_base_hdr("CMD_SCOPE"),
        }
        self.assertFalse(is_ub13_baseline_record(reg_base))
        self.assertFalse(is_ub13_baseline_record(scope_base))


class If09EnvelopeAndM12ValidationTest(unittest.TestCase):
    """Minimal IF-09 carrier on FormalHistorySnapshotEnvelope & M12 validators."""

    def test_if09_partial_envelope_and_check_snapshot_envelope(self):
        ci_ok = _cov_present(
            "ACTIVE_POOL_T_MINUS_1",
            ("600519.SH", "MAINLINE", "ml-1", "PATH_GENE"),
        )
        ci_ub13 = CoverageItem(
            object_key=ObjectKey(
                "ACTIVE_POOL_T_MINUS_1",
                ("000001.SZ", "MAINLINE", "ml-1", "PATH_STRONG_TREND"),
            ),
            coverage_state="UNKNOWN",
            reason_code=UB13_BASELINE_REASON_CODE,
        )
        env = FormalHistorySnapshotEnvelope(
            read_status=ArtifactStatus.PARTIAL,
            snapshot_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            echoed_snapshot_version="v-pool-partial",
            trade_date=TRADE_DATE,
            cutoff_at=T_T1_EOD,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis="T_MINUS_1_POOL_BASELINE",
            contains_same_day_t_cmd_changes=False,
            is_verified_legal_empty=None,
            records=({"mainline_id": "ml-1"},),
            diagnostics=(Diagnostic(
                code=UB13_BASELINE_REASON_CODE,
                message="ub13",
                field="coverage_items",
                key=("ACTIVE_POOL_T_MINUS_1", "000001.SZ"),
            ),),
            projection_id="proj-1",
            issued_by_read_port_id="port-1",
            empty_kind=None,
            coverage_items=(ci_ok, ci_ub13),
        )
        self.assertIs(env.read_status, ArtifactStatus.PARTIAL)
        self.assertIsNone(env.is_verified_legal_empty)
        self.assertIsNone(env.empty_kind)
        self.assertEqual(len(env.coverage_items), 2)

        # PARTIAL with non-None is_verified_legal_empty is rejected
        with self.assertRaises(ValueError):
            FormalHistorySnapshotEnvelope(
                read_status=ArtifactStatus.PARTIAL,
                snapshot_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
                echoed_snapshot_version="v-pool-partial",
                trade_date=TRADE_DATE,
                cutoff_at=T_T1_EOD,
                read_semantics=READ_SEMANTICS_PHASE1A,
                snapshot_as_of_basis="T_MINUS_1_POOL_BASELINE",
                contains_same_day_t_cmd_changes=False,
                is_verified_legal_empty=False,
            )

        # M12 check_snapshot_envelope accepts valid PARTIAL and still
        # rejects UNKNOWN carrying non-empty records
        ctx = ExecutionContext(
            run_id="run-1",
            correlation_id="corr-1",
            verified_caller_principal=None,
            caller_id="M11",
            caller_kind=C12.CallerKind.CORE_PRODUCER,
            execution_mode=C12.ExecutionMode.PRODUCTION_LOCAL,
            trade_date=TRADE_DATE,
            cutoff_at=T_DAY_CUT,
            read_semantics=READ_SEMANTICS_PHASE1A,
            purpose="ub13_unit",
        )
        exp = Rs05SnapshotExpectation(
            snapshot_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            requested_snapshot_version="v-pool-partial",
            expected_trade_date=TRADE_DATE,
            expected_as_of_basis="T_MINUS_1_POOL_BASELINE",
        )
        self.assertEqual(
            m12_collaboration.check_snapshot_envelope(env, exp, ctx), "BE1"
        )
        bad_unk = FormalHistorySnapshotEnvelope(
            read_status=ArtifactStatus.UNKNOWN,
            snapshot_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            echoed_snapshot_version="v-pool-partial",
            trade_date=TRADE_DATE,
            cutoff_at=T_T1_EOD,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis="T_MINUS_1_POOL_BASELINE",
            contains_same_day_t_cmd_changes=False,
            is_verified_legal_empty=None,
            records=({"leaked": True},),
        )
        self.assertEqual(
            m12_collaboration.check_snapshot_envelope(bad_unk, exp, ctx), "BE2"
        )


class M10PriorRoleUb13PropagationTest(unittest.TestCase):
    """DTO #1 (FormalRoleRecordView) & #2 (FormalAnchorIdentityRecord) + IF-02."""

    def test_m10_mixed_leader_cmd_zhongjun_baseline_yields_partial(self):
        cmd_leader = _role_rec(
            "rr-cmd-l1", "ml-1", "cyc-1", "FORMAL_LEADER", "600519.SH",
            _cmd_hdr("CMD_ROLE"),
        )
        base_zj = _role_rec(
            "rr-base-z1", "ml-1", "cyc-1", "FORMAL_ZHONGJUN", "000001.SZ",
            _base_hdr("CMD_ROLE"),
        )
        gate = _gate_from_propagation(
            "PRIOR_ROLE_T_MINUS_1",
            "v-role-mixed",
            basis="T_MINUS_1_PRIOR_ANCHOR",
            cutoff=T_T1_EOD,
            records=(cmd_leader, base_zj),
            coverage_items=(
                _cov_present("PRIOR_ROLE_T_MINUS_1",
                             ("ml-1", "cyc-1", "FORMAL_LEADER")),
                _cov_present("PRIOR_ROLE_T_MINUS_1",
                             ("ml-1", "cyc-1", "FORMAL_ZHONGJUN")),
            ),
        )
        self.assertEqual(gate.read_status, "PARTIAL")
        self.assertIs(gate.envelope.read_status, ArtifactStatus.PARTIAL)
        self.assertIsNone(gate.envelope.is_verified_legal_empty)
        self.assertTrue(any(
            d.code == UB13_BASELINE_REASON_CODE for d in gate.envelope.diagnostics
        ))

        snap, eff_l, eff_z, _diags, err = ac06.project_m10_prior_role_snapshot(
            gate, mainline_id="ml-1", trade_date=TRADE_DATE,
            scope_member_set={"600519.SH", "000001.SZ"},
        )
        self.assertIsNone(err)
        assert snap is not None
        self.assertIs(snap.read_status, ArtifactStatus.PARTIAL)
        self.assertIs(snap.leader_anchor_state,
                      C10.PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT)
        self.assertIs(snap.zhongjun_anchor_state,
                      C10.PriorRoleAnchorState.IDENTITY_UNKNOWN)
        self.assertEqual(len(snap.prior_formal_leaders), 1)
        self.assertEqual(snap.prior_formal_leaders[0].role_record_id, "rr-cmd-l1")
        self.assertEqual(snap.prior_formal_leaders[0].cmd_applied_at, T_T1_P1)
        self.assertEqual(snap.prior_formal_zhongjuns, ())
        self.assertEqual(len(eff_l), 1)
        self.assertEqual(eff_l[0].cmd_applied_at, T_T1_P1)
        self.assertEqual(eff_z, ())
        self.assertTrue(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap.diagnostics
        ))
        self.assertEqual(len(snap.coverage_items), 2)
        zj_cov = next(
            ci for ci in snap.coverage_items
            if ci.object_key.parts[2] == "FORMAL_ZHONGJUN"
        )
        self.assertEqual(zj_cov.coverage_state, "UNKNOWN")
        self.assertEqual(zj_cov.reason_code, UB13_BASELINE_REASON_CODE)

        # Passes real M10 validators
        req = C10.PreCycleRoleFactsRequest(
            trade_date=TRADE_DATE, cutoff_at=T_DAY_CUT, run_id="run-ub13",
            purpose="ub13_unit", target_mainline_id="ml-1",
            live_snapshot_version="v-live", role_snapshot_version="v-role-mixed",
        )
        vdiags: list[Diagnostic] = []
        self.assertIsNone(
            m10_role_research._validate_prior_role_snapshot_boundary(
                snap, request=req, req_utc=T_DAY_CUT.astimezone(timezone.utc),
                diags=vdiags,
            )
        )
        self.assertIsNone(
            m10_role_research._verify_anchor_state_cardinality(
                leader_state=snap.leader_anchor_state,
                eff_leaders=eff_l,
                zhongjun_state=snap.zhongjun_anchor_state,
                eff_zhongjuns=eff_z,
                mainline_id="ml-1",
                diags=vdiags,
            )
        )

    def test_m10_all_baseline_yields_unknown_never_absent(self):
        base_leader = _role_rec(
            "rr-base-l1", "ml-1", "cyc-1", "FORMAL_LEADER", "600519.SH",
            _base_hdr("CMD_ROLE"),
        )
        base_zj = _role_rec(
            "rr-base-z1", "ml-1", "cyc-1", "FORMAL_ZHONGJUN", "000001.SZ",
            _base_hdr("CMD_ROLE"),
        )
        gate = _gate_from_propagation(
            "PRIOR_ROLE_T_MINUS_1",
            "v-role-all-base",
            basis="T_MINUS_1_PRIOR_ANCHOR",
            cutoff=T_T1_EOD,
            records=(base_leader, base_zj),
            coverage_items=(
                _cov_present("PRIOR_ROLE_T_MINUS_1",
                             ("ml-1", "cyc-1", "FORMAL_LEADER")),
                _cov_present("PRIOR_ROLE_T_MINUS_1",
                             ("ml-1", "cyc-1", "FORMAL_ZHONGJUN")),
            ),
        )
        self.assertEqual(gate.read_status, "UNKNOWN")
        self.assertEqual(gate.envelope.records, ())
        snap, eff_l, eff_z, _diags, err = ac06.project_m10_prior_role_snapshot(
            gate, mainline_id="ml-1", trade_date=TRADE_DATE,
        )
        self.assertIsNone(err)
        assert snap is not None
        self.assertIs(snap.read_status, ArtifactStatus.UNKNOWN)
        self.assertIs(snap.leader_anchor_state,
                      C10.PriorRoleAnchorState.IDENTITY_UNKNOWN)
        self.assertIs(snap.zhongjun_anchor_state,
                      C10.PriorRoleAnchorState.IDENTITY_UNKNOWN)
        self.assertEqual(snap.prior_formal_leaders, ())
        self.assertEqual(snap.prior_formal_zhongjuns, ())
        self.assertEqual(eff_l, ())
        self.assertEqual(eff_z, ())
        self.assertTrue(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap.diagnostics
        ))
        self.assertTrue(all(
            ci.coverage_state == "UNKNOWN"
            and ci.reason_code == UB13_BASELINE_REASON_CODE
            for ci in snap.coverage_items
        ))

    def test_m10_pure_cmd_control_yields_complete(self):
        cmd_leader = _role_rec(
            "rr-cmd-l1", "ml-1", "cyc-1", "FORMAL_LEADER", "600519.SH",
            _cmd_hdr("CMD_ROLE"),
        )
        gate = _gate_from_propagation(
            "PRIOR_ROLE_T_MINUS_1",
            "v-role-cmd",
            basis="T_MINUS_1_PRIOR_ANCHOR",
            cutoff=T_T1_EOD,
            records=(cmd_leader,),
            coverage_items=(
                _cov_present("PRIOR_ROLE_T_MINUS_1",
                             ("ml-1", "cyc-1", "FORMAL_LEADER")),
                _cov_absent("PRIOR_ROLE_T_MINUS_1",
                            ("ml-1", "cyc-1", "FORMAL_ZHONGJUN")),
            ),
        )
        snap, eff_l, eff_z, _diags, err = ac06.project_m10_prior_role_snapshot(
            gate, mainline_id="ml-1", trade_date=TRADE_DATE,
        )
        self.assertIsNone(err)
        assert snap is not None
        self.assertIs(snap.read_status, ArtifactStatus.COMPLETE)
        self.assertIs(snap.leader_anchor_state,
                      C10.PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT)
        self.assertIs(snap.zhongjun_anchor_state,
                      C10.PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR)
        self.assertEqual(len(eff_l), 1)
        self.assertEqual(eff_z, ())
        self.assertFalse(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap.diagnostics
        ))


class M11RolePoolFadeUb13PropagationTest(unittest.TestCase):
    """DTO #3 (M11 Role), #4 (M11 Pool), #5 (M11 Fade) + IF-03/04/06."""

    def _m11_req(self, *, pool_v="v-pool", role_v="v-role", fade_v="v-fade"):
        return C11.MainlinePoolAdmissionRequest(
            trade_date=TRADE_DATE, cutoff_at=T_DAY_CUT, run_id="run-ub13",
            purpose="ub13_unit", target_mainline_id="ml-1",
            live_snapshot_version="v-live",
            pool_snapshot_version=pool_v,
            role_snapshot_version=role_v,
            m09_e1_pinned_version_ref="m09-e1-ref",
            target_path_ids=("PATH_GENE",),
        )

    def test_m11_role_mixed_two_slot_if04_and_all_baseline_unknown(self):
        cmd_leader = _role_rec(
            "rr-cmd-l1", "ml-1", "cyc-1", "FORMAL_LEADER", "600519.SH",
            _cmd_hdr("CMD_ROLE"),
        )
        base_zj = _role_rec(
            "rr-base-z1", "ml-1", "cyc-1", "FORMAL_ZHONGJUN", "000001.SZ",
            _base_hdr("CMD_ROLE"),
        )
        gate_mixed = _gate_from_propagation(
            "PRIOR_ROLE_T_MINUS_1", "v-role-m11-mix",
            basis="T_MINUS_1_PRIOR_ANCHOR", cutoff=T_T1_EOD,
            records=(cmd_leader, base_zj),
            coverage_items=(
                _cov_present("PRIOR_ROLE_T_MINUS_1",
                             ("ml-1", "cyc-1", "FORMAL_LEADER")),
                _cov_present("PRIOR_ROLE_T_MINUS_1",
                             ("ml-1", "cyc-1", "FORMAL_ZHONGJUN")),
            ),
        )
        snap, err = ac06.project_m11_role_snapshot(
            gate_mixed, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert snap is not None
        self.assertIs(snap.read_status, ArtifactStatus.PARTIAL)
        self.assertEqual(len(snap.entries), 1)
        entry = snap.entries[0]
        self.assertIs(entry.leader_presence_state,
                      C11.FormalRolePresenceState.PRESENT)
        self.assertIs(entry.zhongjun_presence_state,
                      C11.FormalRolePresenceState.IDENTITY_UNKNOWN)
        self.assertEqual(len(entry.active_formal_roles), 1)
        self.assertEqual(entry.active_formal_roles[0].role_record_id, "rr-cmd-l1")
        self.assertTrue(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap.diagnostics
        ))
        self.assertIsNone(m11_strong_stock._validate_role_snapshot(
            snap, expected_version="v-role-m11-mix",
            request=self._m11_req(role_v="v-role-m11-mix"), e1=True,
        ))

        # All-baseline -> UNKNOWN, entries=()
        base_leader = _role_rec(
            "rr-base-l1", "ml-1", "cyc-1", "FORMAL_LEADER", "600519.SH",
            _base_hdr("CMD_ROLE"),
        )
        gate_all = _gate_from_propagation(
            "SAME_DAY_ROLE_AS_OF_T", "v-role-m11-all",
            basis="LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T", cutoff=T_DAY_10,
            records=(base_leader, base_zj),
            coverage_items=(
                _cov_present("SAME_DAY_ROLE_AS_OF_T",
                             ("ml-1", "cyc-1", "FORMAL_LEADER")),
                _cov_present("SAME_DAY_ROLE_AS_OF_T",
                             ("ml-1", "cyc-1", "FORMAL_ZHONGJUN")),
            ),
        )
        snap_all, err = ac06.project_m11_role_snapshot(
            gate_all, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert snap_all is not None
        self.assertIs(snap_all.read_status, ArtifactStatus.UNKNOWN)
        self.assertEqual(snap_all.entries, ())
        self.assertTrue(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap_all.diagnostics
        ))
        self.assertIsNone(m11_strong_stock._validate_role_snapshot(
            snap_all, expected_version="v-role-m11-all",
            request=self._m11_req(role_v="v-role-m11-all"), e1=False,
        ))

        # Non-COMPLETE/PARTIAL guard stays unrelaxed: UNKNOWN with non-empty entries BLOCKED
        bad_unk = C11.PinnedRoleSnapshotReadResult(
            read_status=ArtifactStatus.UNKNOWN,
            role_snapshot_version="v-role-m11-all",
            trade_date=TRADE_DATE,
            cutoff_at=T_DAY_10,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis="LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T",
            contains_same_day_t_cmd_changes=False,
            entries=(entry,),
        )
        diag_bad = m11_strong_stock._validate_role_snapshot(
            bad_unk, expected_version="v-role-m11-all",
            request=self._m11_req(role_v="v-role-m11-all"), e1=False,
        )
        self.assertIsNotNone(diag_bad)
        self.assertEqual(diag_bad.code, "M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED")

        # IF-04 constructor guard: half per-slot state rejected
        with self.assertRaises(ValueError):
            C11.MainlineRoleSnapshotEntry(
                mainline_id="ml-1",
                leader_presence_state=C11.FormalRolePresenceState.PRESENT,
            )

    def test_m11_pool_mixed_partial_all_baseline_unknown_and_cmd_complete(self):
        cmd_pool = _pool_rec(
            "seg-cmd-1", "600519.SH", "ml-1", "PATH_GENE",
            _cmd_hdr("CMD_POOL"), is_effective=True,
        )
        base_pool = _pool_rec(
            "seg-base-1", "000001.SZ", "ml-1", "PATH_STRONG_TREND",
            _base_hdr("CMD_POOL"), is_effective=None,
        )
        k_cmd = ("600519.SH", "MAINLINE", "ml-1", "PATH_GENE")
        k_base = ("000001.SZ", "MAINLINE", "ml-1", "PATH_STRONG_TREND")

        # Mixed -> PARTIAL, baseline excluded from active_records, key UNKNOWN (never VERIFIED_ABSENT)
        gate_mix = _gate_from_propagation(
            "ACTIVE_POOL_T_MINUS_1", "v-pool-mix",
            basis="T_MINUS_1_POOL_BASELINE", cutoff=T_T1_EOD,
            records=(cmd_pool, base_pool),
            coverage_items=(
                _cov_present("ACTIVE_POOL_T_MINUS_1", k_cmd),
                _cov_present("ACTIVE_POOL_T_MINUS_1", k_base),
            ),
        )
        snap_mix, err = ac06.project_m11_pool_snapshot(
            gate_mix, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert snap_mix is not None
        self.assertIs(snap_mix.read_status, ArtifactStatus.PARTIAL)
        self.assertEqual(len(snap_mix.active_records), 1)
        self.assertEqual(snap_mix.active_records[0].qualification_key.stock_id,
                         "600519.SH")
        self.assertTrue(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap_mix.diagnostics
        ))
        base_cov = next(
            ci for ci in snap_mix.coverage_items
            if ci.object_key.parts == k_base
        )
        self.assertEqual(base_cov.coverage_state, "UNKNOWN")
        self.assertEqual(base_cov.reason_code, UB13_BASELINE_REASON_CODE)
        self.assertIsNone(m11_strong_stock._validate_pool_snapshot(
            snap_mix, expected_version="v-pool-mix",
            request=self._m11_req(pool_v="v-pool-mix"), domain_filter=None,
        ))

        # All-baseline -> UNKNOWN, active_records=()
        gate_all = _gate_from_propagation(
            "ACTIVE_POOL_T_MINUS_1", "v-pool-all",
            basis="T_MINUS_1_POOL_BASELINE", cutoff=T_T1_EOD,
            records=(base_pool,),
            coverage_items=(_cov_present("ACTIVE_POOL_T_MINUS_1", k_base),),
        )
        snap_all, err = ac06.project_m11_pool_snapshot(
            gate_all, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert snap_all is not None
        self.assertIs(snap_all.read_status, ArtifactStatus.UNKNOWN)
        self.assertEqual(snap_all.active_records, ())
        self.assertTrue(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap_all.diagnostics
        ))
        diag_unk = m11_strong_stock._validate_pool_snapshot(
            snap_all, expected_version="v-pool-all",
            request=self._m11_req(pool_v="v-pool-all"), domain_filter=None,
        )
        self.assertIsNotNone(diag_unk)
        self.assertEqual(diag_unk.code, "M11_POOL_SNAPSHOT_UNKNOWN")

        # Guard unrelaxed: UNKNOWN with non-empty active_records -> BOUNDARY_VIOLATION
        bad_pool = C11.PinnedPoolSnapshotReadResult(
            read_status=ArtifactStatus.UNKNOWN,
            pool_snapshot_version="v-pool-all",
            trade_date=TRADE_DATE,
            cutoff_at=T_T1_EOD,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis="T_MINUS_1_POOL_BASELINE",
            contains_same_day_t_cmd_changes=False,
            active_records=snap_mix.active_records,
        )
        diag_bad = m11_strong_stock._validate_pool_snapshot(
            bad_pool, expected_version="v-pool-all",
            request=self._m11_req(pool_v="v-pool-all"), domain_filter=None,
        )
        self.assertIsNotNone(diag_bad)
        self.assertEqual(diag_bad.code, "M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION")

        # Pure CMD control -> COMPLETE
        gate_cmd = _gate_from_propagation(
            "ACTIVE_POOL_T_MINUS_1", "v-pool-cmd",
            basis="T_MINUS_1_POOL_BASELINE", cutoff=T_T1_EOD,
            records=(cmd_pool,),
            coverage_items=(_cov_present("ACTIVE_POOL_T_MINUS_1", k_cmd),),
        )
        snap_cmd, err = ac06.project_m11_pool_snapshot(
            gate_cmd, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert snap_cmd is not None
        self.assertIs(snap_cmd.read_status, ArtifactStatus.COMPLETE)
        self.assertEqual(len(snap_cmd.active_records), 1)
        self.assertFalse(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap_cmd.diagnostics
        ))

    def test_m11_fade_mixed_partial_if06_all_baseline_unknown_and_cmd_complete(self):
        cmd_conf = _fade_conf_rec(
            "fade-cmd-1", "ml-a", "cyc-1", _cmd_hdr("CMD_FADE_CONFIRMATION")
        )
        cmd_exit = _live_exit_rec(
            "exit-cmd-1", "ml-a", "cyc-1", _cmd_hdr("CMD_LIVE_EXIT"),
            fade_ref="fade-cmd-1",
        )
        base_fade = _fade_conf_rec(
            "fade-base-1", "ml-b", "cyc-1", _base_hdr("CMD_FADE_CONFIRMATION")
        )
        base_exit = _live_exit_rec(
            "exit-base-1", "ml-c", "cyc-1", _base_hdr("CMD_LIVE_EXIT"),
            fade_ref=None,
        )

        # Mixed (ml-a CMD EXITED_FORMAL_FADE + ml-b baseline fade + ml-c baseline exit)
        gate_mix = _gate_from_propagation(
            "FORMAL_FADE_CMD", "v-fade-mix",
            basis="FORMAL_FADE_LEDGER_AS_OF", cutoff=T_DAY_10,
            records=(cmd_conf, cmd_exit, base_fade, base_exit),
            coverage_items=(
                _cov_present("FORMAL_FADE_CMD", ("ml-a", "cyc-1")),
                _cov_present("FORMAL_FADE_CMD", ("ml-b", "cyc-1")),
                _cov_present("FORMAL_FADE_CMD", ("ml-c", "cyc-1")),
            ),
        )
        snap_mix, err = ac06.project_m11_fade_snapshot(
            gate_mix, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert snap_mix is not None
        self.assertIs(snap_mix.read_status, ArtifactStatus.PARTIAL)
        by_mid = {e.mainline_id: e for e in snap_mix.entries}
        self.assertIs(by_mid["ml-a"].fade_state,
                      C11.FormalFadeRecordState.EXITED_FORMAL_FADE)
        for mid_u in ("ml-b", "ml-c"):
            self.assertIs(by_mid[mid_u].fade_state,
                          C11.FormalFadeRecordState.FADE_STATUS_UNKNOWN)
            self.assertEqual(by_mid[mid_u].record_source, "")
            self.assertIsNone(by_mid[mid_u].ap_r11b_confirmed)
            self.assertIsNone(by_mid[mid_u].live_exit_cmd_applied)
            self.assertIsNone(by_mid[mid_u].cmd_applied_at)
        self.assertTrue(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap_mix.diagnostics
        ))
        self.assertIsNone(m11_strong_stock._validate_fade_snapshot(
            snap_mix, expected_version="v-fade-mix",
            request=self._m11_req(fade_v="v-fade-mix"),
        ))

        # All-baseline -> UNKNOWN, entries=()
        gate_all = _gate_from_propagation(
            "FORMAL_FADE_CMD", "v-fade-all",
            basis="FORMAL_FADE_LEDGER_AS_OF", cutoff=T_DAY_10,
            records=(base_fade,),
            coverage_items=(_cov_present("FORMAL_FADE_CMD", ("ml-b", "cyc-1")),),
        )
        snap_all, err = ac06.project_m11_fade_snapshot(
            gate_all, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert snap_all is not None
        self.assertIs(snap_all.read_status, ArtifactStatus.UNKNOWN)
        self.assertEqual(snap_all.entries, ())
        self.assertTrue(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap_all.diagnostics
        ))
        self.assertIsNone(m11_strong_stock._validate_fade_snapshot(
            snap_all, expected_version="v-fade-all",
            request=self._m11_req(fade_v="v-fade-all"),
        ))

        # Guard unrelaxed: UNKNOWN with non-empty entries -> BLOCKED
        bad_fade = C11.PinnedFormalFadeSnapshotReadResult(
            read_status=ArtifactStatus.UNKNOWN,
            formal_fade_snapshot_version="v-fade-all",
            trade_date=TRADE_DATE,
            cutoff_at=T_DAY_10,
            read_semantics=READ_SEMANTICS_PHASE1A,
            entries=snap_mix.entries,
        )
        diag_bad = m11_strong_stock._validate_fade_snapshot(
            bad_fade, expected_version="v-fade-all",
            request=self._m11_req(fade_v="v-fade-all"),
        )
        self.assertIsNotNone(diag_bad)
        self.assertEqual(
            diag_bad.code, "M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED"
        )

        # Pure CMD control -> COMPLETE
        gate_cmd = _gate_from_propagation(
            "FORMAL_FADE_CMD", "v-fade-cmd",
            basis="FORMAL_FADE_LEDGER_AS_OF", cutoff=T_DAY_10,
            records=(cmd_conf, cmd_exit),
            coverage_items=(
                _cov_present("FORMAL_FADE_CMD", ("ml-a", "cyc-1")),
                _cov_absent("FORMAL_FADE_CMD", ("ml-live", "cyc-1")),
            ),
        )
        snap_cmd, err = ac06.project_m11_fade_snapshot(
            gate_cmd, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert snap_cmd is not None
        self.assertIs(snap_cmd.read_status, ArtifactStatus.COMPLETE)
        by_cmd = {e.mainline_id: e for e in snap_cmd.entries}
        self.assertIs(by_cmd["ml-a"].fade_state,
                      C11.FormalFadeRecordState.EXITED_FORMAL_FADE)
        self.assertIs(by_cmd["ml-live"].fade_state,
                      C11.FormalFadeRecordState.LIVE_EXISTING)
        self.assertEqual(by_cmd["ml-live"].record_source, "CMD_IDENTITY")
        self.assertFalse(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap_cmd.diagnostics
        ))


class LiveScopeNonTimeControlAndWriteSetConsistencyTest(unittest.TestCase):
    """Non-time LiveScopeEntryView control & write_set UB-13 consistency."""

    def test_baseline_live_scope_projects_complete_without_ub13(self):
        reg_rec = {
            "record_kind": "REGISTRY_RECORD",
            "mainline_id": "ml-base-live",
            "canonical_subject_key": "subj:ml-base-live",
            "identity_cycle_id": "cyc-1",
            "identity_status": "confirmed",
            "is_live": True,
            "valid_from": "2026-12-01",
            "valid_to": None,
            "current_scope_version": "scope-base-v1",
            **_base_hdr("CMD_IDENTITY"),
        }
        scope_rec = {
            "record_kind": "SCOPE_RECORD",
            "mainline_id": "ml-base-live",
            "identity_cycle_id": "cyc-1",
            "scope_version": "scope-base-v1",
            "member_root_ids": ["root-1"],
            "member_stock_ids": ["600519.SH"],
            "scope_members_verified": True,
            "member_overrides": [],
            "source_asset_ref": "asset:1",
            "source_version_ref": "v-1",
            "source_digest": SHA_SRC,
            "source_as_of": T_T1_EOD.isoformat(),
            "source_cutoff_at": T_T1_EOD.isoformat(),
            "root_member_mapping_ref": "map:1",
            "valid_from": "2026-12-01",
            "valid_to": None,
            **_base_hdr("CMD_SCOPE"),
        }
        reg_gate = _gate_from_propagation(
            "REGISTRY_LIVE_IDENTITY", "v-reg-base",
            basis="REGISTRY_LEDGER_AS_OF", cutoff=T_DAY_10,
            records=(reg_rec,),
            coverage_items=(
                _cov_present("REGISTRY_LIVE_IDENTITY", ("ml-base-live",)),
            ),
        )
        scope_gate = _gate_from_propagation(
            "LIVE_SCOPE", "v-scope-base",
            basis="LIVE_SCOPE_LEDGER_AS_OF", cutoff=T_DAY_10,
            records=(scope_rec,),
            coverage_items=(
                _cov_present("LIVE_SCOPE", ("ml-base-live",)),
            ),
        )
        self.assertEqual(reg_gate.read_status, "COMPLETE")
        self.assertEqual(scope_gate.read_status, "COMPLETE")
        self.assertEqual(reg_gate.ub13_keys, frozenset())
        self.assertEqual(scope_gate.ub13_keys, frozenset())

        m10_live, diags10 = ac06.project_m10_live_snapshot(
            reg_gate, scope_gate, trade_date=TRADE_DATE
        )
        self.assertEqual(diags10, [])
        assert m10_live is not None
        self.assertIs(m10_live.read_status, ArtifactStatus.COMPLETE)
        self.assertEqual(len(m10_live.live_entries), 1)
        self.assertEqual(m10_live.live_entries[0].mainline_id, "ml-base-live")
        self.assertFalse(any(
            d.code == UB13_BASELINE_REASON_CODE for d in m10_live.diagnostics
        ))

        m11_live, diags11 = ac06.project_m11_live_snapshot(
            reg_gate, scope_gate, trade_date=TRADE_DATE
        )
        self.assertEqual(diags11, [])
        assert m11_live is not None
        self.assertIs(m11_live.read_status, ArtifactStatus.COMPLETE)
        self.assertEqual(len(m11_live.live_entries), 1)
        self.assertTrue(m11_live.live_entries[0].scope_members_verified)
        req11 = C11.MainlinePoolAdmissionRequest(
            trade_date=TRADE_DATE, cutoff_at=T_DAY_CUT, run_id="run-ub13",
            purpose="ub13_unit", target_mainline_id="ml-base-live",
            live_snapshot_version="v-reg-base",
            pool_snapshot_version="v-pool",
            role_snapshot_version="v-role",
            m09_e1_pinned_version_ref="m09-e1-ref",
            target_path_ids=("PATH_GENE",),
        )
        self.assertIsNone(
            m11_strong_stock._validate_live_snapshot(m11_live, req11)
        )

    def test_write_set_same_day_and_prior_role_ub13_consistent(self):
        reg_body = {
            "record_kind": "REGISTRY_RECORD",
            "mainline_id": "ml-ws-1",
            "canonical_subject_key": "subj:ml-ws-1",
            "identity_cycle_id": "cyc-1",
            "identity_status": "confirmed",
            "is_live": True,
            "valid_from": "2026-12-01",
            "valid_to": None,
            "current_scope_version": "scope-ws-v1",
            **_base_hdr("CMD_IDENTITY"),
        }
        base_leader = _role_rec(
            "rr-ws-base", "ml-ws-1", "cyc-1", "FORMAL_LEADER", "600519.SH",
            _base_hdr("CMD_ROLE"),
        )
        cmd_zj = _role_rec(
            "rr-ws-cmd", "ml-ws-1", "cyc-1", "FORMAL_ZHONGJUN", "000001.SZ",
            _cmd_hdr("CMD_ROLE", applied_at=T_T1_P1),
        )
        state = {
            "registry": {"ml-ws-1": reg_body},
            "registry_versions": [reg_body],
            "tenures": {
                "rr-ws-base": base_leader,
                "rr-ws-cmd": cmd_zj,
            },
            "tenure_versions": [base_leader, cmd_zj],
            "change_events": [],
        }
        for dom in ("PRIOR_ROLE_T_MINUS_1", "SAME_DAY_ROLE_AS_OF_T"):
            sec = write_set._section_for_domain(
                state, dom, "2026-12-03", prev_trade_date="2026-12-02",
                as_of_date="2026-12-03",
            )
            self.assertEqual(
                sec["unknown_reasons"],
                {("ml-ws-1", "cyc-1", "FORMAL_LEADER"): UB13_BASELINE_REASON_CODE},
            )
            self.assertEqual(
                [r["role_record_id"] for r in sec["records"]],
                ["rr-ws-cmd"],
            )

    def test_recompute_ub13_read_status_c1_through_c7_and_reverse_mixed_m10(self):
        # C1: empty verified -> COMPLETE legal empty
        self.assertEqual(
            recompute_ub13_read_status((), enumeration_status="VERIFIED"),
            (ArtifactStatus.COMPLETE, "VERIFIED", True,
             SnapshotEmptyKind.VERIFIED_LEGAL_EMPTY),
        )
        # C2: all VERIFIED_ABSENT -> COMPLETE legal empty
        ci_abs = _cov_absent("FORMAL_FADE_CMD", ("ml-1", "cyc-1"))
        self.assertEqual(
            recompute_ub13_read_status((ci_abs,), enumeration_status="VERIFIED"),
            (ArtifactStatus.COMPLETE, "VERIFIED", True,
             SnapshotEmptyKind.VERIFIED_LEGAL_EMPTY),
        )
        # C6: enumeration UNKNOWN with >=1 verified -> PARTIAL (is_verified_legal_empty=None)
        self.assertEqual(
            recompute_ub13_read_status((ci_abs,), enumeration_status="UNKNOWN"),
            (ArtifactStatus.PARTIAL, "UNKNOWN", None, None),
        )
        # C7: enumeration UNKNOWN with 0 verified -> UNKNOWN
        ci_unk = CoverageItem(
            object_key=ObjectKey("FORMAL_FADE_CMD", ("ml-2", "cyc-1")),
            coverage_state="UNKNOWN",
            reason_code=UB13_BASELINE_REASON_CODE,
        )
        self.assertEqual(
            recompute_ub13_read_status((ci_unk,), enumeration_status="UNKNOWN"),
            (ArtifactStatus.UNKNOWN, "UNKNOWN", None, None),
        )

        # Reverse mixed M10: baseline leader (UB-13) + verified absent zhongjun -> PARTIAL
        base_leader = _role_rec(
            "rr-base-l2", "ml-rev", "cyc-1", "FORMAL_LEADER", "600519.SH",
            _base_hdr("CMD_ROLE"),
        )
        gate_rev = _gate_from_propagation(
            "PRIOR_ROLE_T_MINUS_1", "v-role-rev",
            basis="T_MINUS_1_PRIOR_ANCHOR", cutoff=T_T1_EOD,
            records=(base_leader,),
            coverage_items=(
                _cov_present("PRIOR_ROLE_T_MINUS_1",
                             ("ml-rev", "cyc-1", "FORMAL_LEADER")),
                _cov_absent("PRIOR_ROLE_T_MINUS_1",
                            ("ml-rev", "cyc-1", "FORMAL_ZHONGJUN")),
            ),
        )
        snap_rev, eff_l, eff_z, _d, err = ac06.project_m10_prior_role_snapshot(
            gate_rev, mainline_id="ml-rev", trade_date=TRADE_DATE,
        )
        self.assertIsNone(err)
        assert snap_rev is not None
        self.assertIs(snap_rev.read_status, ArtifactStatus.PARTIAL)
        self.assertIs(snap_rev.leader_anchor_state,
                      C10.PriorRoleAnchorState.IDENTITY_UNKNOWN)
        self.assertIs(snap_rev.zhongjun_anchor_state,
                      C10.PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR)
        self.assertEqual(snap_rev.prior_formal_leaders, ())
        self.assertEqual(eff_l, ())
        self.assertEqual(eff_z, ())
        self.assertTrue(any(
            d.code == UB13_BASELINE_REASON_CODE for d in snap_rev.diagnostics
        ))

    def test_m11_e3_consumes_partial_pool_if04_role_and_if06_fade_unknown(self):
        # End-to-end M11 E3 lifecycle study consuming PARTIAL pool +
        # IF-04 mixed role (leader=PRESENT, zhongjun=IDENTITY_UNKNOWN) +
        # IF-06 PARTIAL fade (FADE_STATUS_UNKNOWN with record_source="").
        cmd_pool = _pool_rec(
            "seg-e3-cmd", "600519.SH", "ml-e3", "PATH_GENE",
            _cmd_hdr("CMD_POOL"), is_effective=True,
        )
        base_pool = _pool_rec(
            "seg-e3-base", "000001.SZ", "ml-e3", "PATH_STRONG_TREND",
            _base_hdr("CMD_POOL"), is_effective=None,
        )
        pool_gate = _gate_from_propagation(
            "ACTIVE_POOL_T_MINUS_1", "v-pool-e3",
            basis="T_MINUS_1_POOL_BASELINE", cutoff=T_T1_EOD,
            records=(cmd_pool, base_pool),
            coverage_items=(
                _cov_present("ACTIVE_POOL_T_MINUS_1",
                             ("600519.SH", "MAINLINE", "ml-e3", "PATH_GENE")),
                _cov_present("ACTIVE_POOL_T_MINUS_1",
                             ("000001.SZ", "MAINLINE", "ml-e3", "PATH_STRONG_TREND")),
            ),
        )
        pool_snap, err = ac06.project_m11_pool_snapshot(
            pool_gate, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert pool_snap is not None

        cmd_leader = _role_rec(
            "rr-e3-l1", "ml-e3", "cyc-1", "FORMAL_LEADER", "600519.SH",
            _cmd_hdr("CMD_ROLE"),
        )
        base_zj = _role_rec(
            "rr-e3-z1", "ml-e3", "cyc-1", "FORMAL_ZHONGJUN", "000001.SZ",
            _base_hdr("CMD_ROLE"),
        )
        role_gate = _gate_from_propagation(
            "PRIOR_ROLE_T_MINUS_1", "v-role-e3",
            basis="T_MINUS_1_PRIOR_ANCHOR", cutoff=T_T1_EOD,
            records=(cmd_leader, base_zj),
            coverage_items=(
                _cov_present("PRIOR_ROLE_T_MINUS_1",
                             ("ml-e3", "cyc-1", "FORMAL_LEADER")),
                _cov_present("PRIOR_ROLE_T_MINUS_1",
                             ("ml-e3", "cyc-1", "FORMAL_ZHONGJUN")),
            ),
        )
        role_snap, err = ac06.project_m11_role_snapshot(
            role_gate, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert role_snap is not None

        base_fade = _fade_conf_rec(
            "fade-e3-base", "ml-e3", "cyc-1", _base_hdr("CMD_FADE_CONFIRMATION")
        )
        fade_gate = _gate_from_propagation(
            "FORMAL_FADE_CMD", "v-fade-e3",
            basis="FORMAL_FADE_LEDGER_AS_OF", cutoff=T_DAY_10,
            records=(base_fade,),
            coverage_items=(
                _cov_present("FORMAL_FADE_CMD", ("ml-e3", "cyc-1")),
                _cov_absent("FORMAL_FADE_CMD", ("ml-other", "cyc-1")),
            ),
        )
        fade_snap, err = ac06.project_m11_fade_snapshot(
            fade_gate, trade_date=TRADE_DATE
        )
        self.assertIsNone(err)
        assert fade_snap is not None

        req = C11.PoolLifecycleStudyRequest(
            trade_date=TRADE_DATE,
            cutoff_at=T_DAY_CUT,
            run_id="run-e3-ub13",
            purpose="ub13_unit",
            pool_snapshot_version="v-pool-e3",
            role_snapshot_version="v-role-e3",
            formal_fade_snapshot_version="v-fade-e3",
            m03_stock_bindings=(
                C11.M03StockBinding(
                    stock_id="600519.SH",
                    binding_channel=C11.M03BindingChannel.PINNED_SAVED_RESULT,
                    m03_pinned_version_ref="m03-600519-v1",
                ),
            ),
            persist_to_m12=False,
        )
        cal = C11.CalendarDayView(
            read_status=ArtifactStatus.COMPLETE,
            exchange="SSE",
            trade_date=TRADE_DATE,
            is_open=True,
            prev_trade_date=PREV_DATE,
            read_semantics=READ_SEMANTICS_PHASE1A,
        )
        m03_view = C11.M03StockTechnicalView(
            pinned_version_ref="m03-600519-v1",
            save_status=C11.SaveStatus.SAVED,
            publish_eligibility=C11.PublishEligibility.PUBLISHABLE,
            composite_status=ArtifactStatus.COMPLETE,
            stock_id="600519.SH",
            exchange="SSE",
            trade_date=TRADE_DATE,
            cutoff_at=T_DAY_10,
            read_semantics=READ_SEMANTICS_PHASE1A,
            rc03_1_status=ArtifactStatus.COMPLETE,
            rc03_2_status=ArtifactStatus.COMPLETE,
            rc5_below_ma10_status=C11.M03MetricFieldStatus.VALID,
            rc5_below_ma10_value=False,
        )
        out = m11_strong_stock.evaluate_pool_lifecycle_study(
            req,
            calendar=cal,
            pool_snapshot=pool_snap,
            role_snapshot=role_snap,
            fade_snapshot=fade_snap,
            m03_reads={
                "600519.SH": C11.PinnedM03ReadResult(
                    read_status=ArtifactStatus.COMPLETE,
                    result=m03_view,
                ),
            },
        )
        self.assertIsNotNone(out.artifact)
        # Only verified CMD pool stock 600519.SH entered E3 (baseline 000001.SZ excluded)
        self.assertEqual(len(out.artifact.lifecycle_items), 1)
        item = out.artifact.lifecycle_items[0]
        self.assertEqual(item.qualification_key.stock_id, "600519.SH")
        # Baseline fade -> FADE_STATUS_UNKNOWN -> R_fade == UNKNOWN (never NOT_TRIGGERED_LIVE!)
        self.assertIs(
            item.rule_evaluations.formal_fade_rule_eval.status,
            C11.FormalFadeRuleEvalStatus.UNKNOWN,
        )
        self.assertIs(
            item.rule_evaluations.formal_fade_rule_eval.formal_fade_value,
            C11.FormalFadeDisclosureValue.UNKNOWN,
        )
        self.assertIs(
            item.lifecycle_recommendation,
            C11.LifecycleRecommendation.UNKNOWN_HOLD_OBSERVE,
        )

        # Negative IF-06 guard: FADE_STATUS_UNKNOWN with non-None ap_r11b_confirmed rejected
        bad_fade_entry = C11.MainlineFormalFadeRecordView(
            mainline_id="ml-e3",
            fade_state=C11.FormalFadeRecordState.FADE_STATUS_UNKNOWN,
            ap_r11b_confirmed=False,
            record_source="",
        )
        bad_fade_snap = C11.PinnedFormalFadeSnapshotReadResult(
            read_status=ArtifactStatus.PARTIAL,
            formal_fade_snapshot_version="v-fade-e3",
            trade_date=TRADE_DATE,
            cutoff_at=T_DAY_10,
            read_semantics=READ_SEMANTICS_PHASE1A,
            entries=(bad_fade_entry,),
        )
        diag_bad = m11_strong_stock._validate_fade_snapshot(
            bad_fade_snap, expected_version="v-fade-e3", request=req
        )
        self.assertIsNotNone(diag_bad)
        self.assertEqual(
            diag_bad.code, "M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED"
        )


if __name__ == "__main__":
    unittest.main()
