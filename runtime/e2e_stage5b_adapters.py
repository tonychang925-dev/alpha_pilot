"""Stage-5b consumer adapters: proved seed + real supply -> M09/M10/M11.

Mira #15 7723304990, D1-D10 7723940078, six digests 7724143401.
Temporary roles stay in the sidecar/evidence, formal DTOs stay
IDENTITY_UNKNOWN, CMD flags/times are never invented, DF-06b is never
spliced from per-stock M03, and no mock/fallback/default backfill exists.
"""
from __future__ import annotations

from dataclasses import dataclass, field, is_dataclass, replace
from datetime import date
from decimal import Decimal
import hashlib
import json
import re
from typing import Any, Mapping, Sequence

from core.contracts import m09 as C9
from core.contracts import m10 as C10
from core.contracts import m11 as C11
from core.contracts.m01 import Diagnostic
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    ArtifactSaveRequest, AssetCategory, AuthorityClass, CallerKind, EvidenceRef,
    ExecutionContext, ExecutionMode, FormalHistorySnapshotRequest,
    OperationChannel, SnapshotDomain, VerifiedCallerPrincipal, WritePortKind)
from core.contracts.rs05_seed import Stage5bSeedConsumption
from engines.market_state_engine.m01_facts import compute_breadth
from engines.support_engine.rs05_stage5b_seed import (
    APPROVED_DIGESTS, AUTHORIZED_DOMAINS_BY_PRINCIPAL, ISOLATED_SCHEMA,
    LIVE_MAINLINE_IDS, PACKAGE_ID, REQUEST_CUTOFF_AT, SEED_DOMAIN_ORDER,
    SEED_SPECS, SNAPSHOT_CUTOFF_AT, TARGET_DATE, role_sidecar_from_records)
from runtime.e2e_stage2_common import save_and_readback
from runtime.e2e_stage5a_m11 import (
    APPROVED_CODE_TABLE_ROWS, code_table_ref)
from runtime.e2e_stage5b_supply import CURRENT_READ_DISCLOSURES, PURPOSE
from source_adapters.market.m01_postgres import BoardCodeTableBinding, BoardCodeTableEntry
from source_adapters.market.m09_m01_bridge import project_m02_composite_to_m09_view

TRADE_DATE = TARGET_DATE
CUTOFF_AT = REQUEST_CUTOFF_AT
ADAPTER_VERSION = "e2e-stage5b-adapters-v1"
SCOPE_VERSION = SEED_SPECS["LIVE_SCOPE"].version
ROLE_VERSION = SEED_SPECS["PRIOR_ROLE_T_MINUS_1"].version
POOL_VERSION = SEED_SPECS["ACTIVE_POOL_T_MINUS_1"].version
FADE_VERSION = SEED_SPECS["FORMAL_FADE_CMD"].version
KINDS = {
    "M09": frozenset({"E1_SINGLE_CYCLE", "E3_FADE_R1", "E4_FADE_R2"}),
    "M10": frozenset({"E1_PRE_CYCLE_ROLE_FACTS"}),
    "M11": frozenset({"E1_MAINLINE_POOL_ADMISSION", "E3_POOL_LIFECYCLE_STUDY"}),
}
LIMITATIONS = tuple(sorted({
    *CURRENT_READ_DISCLOSURES,
    "STAGE5B_NARROW_SEED_20261204_FOR_20261207_INTERNAL_ONLY",
    "TEMPORARY_ROLE_SIDECAR_EVIDENCE_ONLY_NOT_FORMAL_NOT_CMD",
    "FORMAL_IDENTITY_UNKNOWN_IDENTITY_EXEMPTION_FALSE",
    "DOMESTIC_COMPUTE_SCOPE_PARTIAL_FOUR_MISSING_KEYS_MEMBERS_NOT_VERIFIED",
    "DF06B_NO_SUPPLY_TREND_AND_R1_NOT_EVALUABLE",
    "OPEN_M11_01_PENDING_NO_ADMISSION_JUDGEMENT",
    "HANDOVER_EDGES_NOT_ISSUED_PINNED_REFS_AND_PROOF_BIND",
    "M09_E2_E5_M10_E2_M11_E2_NOT_RUN",
    "SSE_BOARD_CODE_TABLE_V1_STAGE5B_20261207_ONLY_SZSE_UNPROVEN",
}))
_SHA = re.compile(r"^[0-9a-f]{64}$")


class Stage5bBlocked(RuntimeError):
    pass


def approved_board_code_table() -> BoardCodeTableBinding:
    """D2: v1 for 5b 2026-12-07 only; ref binds version + content SHA."""
    return BoardCodeTableBinding(code_table_ref(), tuple(
        BoardCodeTableEntry(r.exchange, r.suffix, r.prefix3, r.board.value,
                            r.effective_from, r.effective_to)
        for r in APPROVED_CODE_TABLE_ROWS))


def producer_principal(module: str) -> VerifiedCallerPrincipal:
    return VerifiedCallerPrincipal(
        principal_id=module, caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.RW}),
        allowed_producer_modules=frozenset({module}),
        allowed_artifact_kinds_by_module={module: KINDS[module]},
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}),
        allowed_plan_ids=frozenset(),
        allowed_formal_history_domains=frozenset(
            SnapshotDomain(d) for d in AUTHORIZED_DOMAINS_BY_PRINCIPAL[module]),
        on_demand_ap_r50_authorized=False)


def producer_context(module: str, *, run_id: str, correlation_id: str) -> ExecutionContext:
    p = producer_principal(module)
    return ExecutionContext(
        run_id=run_id, correlation_id=correlation_id,
        verified_caller_principal=p, caller_id=module, caller_kind=p.caller_kind,
        execution_mode=p.execution_mode_bound, trade_date=TRADE_DATE,
        cutoff_at=CUTOFF_AT, read_semantics="CURRENT_READ", purpose=PURPOSE)


def seed_evidence_refs() -> tuple[str, ...]:
    return tuple(f"stage5b-seed:{PACKAGE_ID}:{d}:{SEED_SPECS[d].version}:{APPROVED_DIGESTS[d]}"
                 for d in SEED_DOMAIN_ORDER)


def evidence_refs(refs: Sequence[str]) -> tuple[EvidenceRef, ...]:
    out = []
    for ref in tuple(sorted(set(refs))):
        tail = ref.rsplit(":", 1)[-1]
        out.append(EvidenceRef(
            evidence_id=f"stage5b-ev:{ref}", source_system="STAGE5B_REAL_SUPPLY",
            source_original_id=ref, cutoff_at=CUTOFF_AT, source_quality="CURRENT_READ",
            adapter_or_rule_version=ADAPTER_VERSION,
            license_and_retention_class="INTERNAL_READONLY",
            event_time=SNAPSHOT_CUTOFF_AT if ref.startswith("stage5b-seed") else None,
            snapshot_or_stable_ref=ref,
            content_hash=tail if _SHA.fullmatch(tail) else None))
    return tuple(out)


@dataclass
class Stage5bState:
    service: Any
    supply: Any = None
    calendar: Any = None
    records: dict[str, tuple[dict[str, Any], ...]] = field(default_factory=dict)
    proofs: dict[str, Any] = field(default_factory=dict)
    contexts: dict[str, ExecutionContext] = field(default_factory=dict)
    readbacks: dict[str, Any] = field(default_factory=dict)  # pinned ref -> readback
    m03: dict[str, str] = field(default_factory=dict)        # stock -> pinned ref
    m02_ref: str | None = None
    m10_refs: dict[str, str] = field(default_factory=dict)
    m09_e1_refs: dict[str, str] = field(default_factory=dict)
    saves: list[dict[str, Any]] = field(default_factory=list)

    @property
    def scope(self) -> dict[str, dict[str, Any]]:
        return {r["mainline_id"]: r for r in self.records["LIVE_SCOPE"]}

    @property
    def roles(self) -> dict[str, dict[str, Any]]:
        return {r["mainline_id"]: r for r in self.records["PRIOR_ROLE_T_MINUS_1"]}

    def members(self, mid: str) -> tuple[str, ...]:
        return tuple(sorted(self.scope[mid]["member_stock_ids"]))

    def sidecar(self):
        return role_sidecar_from_records(
            self.records["PRIOR_ROLE_T_MINUS_1"],
            content_digest=APPROVED_DIGESTS["PRIOR_ROLE_T_MINUS_1"])

    def consumption(self, correlation_id: str) -> Stage5bSeedConsumption:
        missing = tuple((mid, tuple(sorted(
            k["subject_key"] for k in r["member_resolution"]["keys"]
            if k["status"] != "PRESENT"))) for mid, r in sorted(self.scope.items()))
        keys = tuple(sorted((r["stock_id"], r["domain_type"], r["domain_id"], r["path_id"])
                            for r in self.records["ACTIVE_POOL_T_MINUS_1"]))
        return Stage5bSeedConsumption(
            proof=self.proofs["M11"], role_sidecar=self.sidecar(),
            verify_proof=self.service.verify_stage5b_seed_proof,
            expected_correlation_id=correlation_id,
            scope_missing_keys=missing, active_pool_keys=keys)

    def common_evidence(self, *extra: str) -> tuple[str, ...]:
        refs = [*seed_evidence_refs(), code_table_ref(), *extra]
        if self.supply is not None:
            refs += [f"source-hash:{k}:{v}" for k, v in sorted(self.supply.source_hashes.items())]
            refs += list(self.supply.df07.evidence_refs)
        return tuple(sorted(set(refs)))


def obtain_seed(state: Stage5bState, *, run_id: str, correlation_id: str) -> dict[str, Any]:
    """Six exact reads (M11) plus per-principal authorized reads and proofs."""
    summary: dict[str, Any] = {}
    for module in ("M09", "M10", "M11"):
        ctx = producer_context(module, run_id=run_id, correlation_id=correlation_id)
        state.contexts[module] = ctx
        projections = []
        for domain in AUTHORIZED_DOMAINS_BY_PRINCIPAL[module]:
            env = state.service.read_formal_history_snapshot(FormalHistorySnapshotRequest(
                context=ctx, operation_channel=OperationChannel.READ_RS05_SNAPSHOT,
                snapshot_domain=SnapshotDomain(domain),
                snapshot_version=SEED_SPECS[domain].version, trade_date=TRADE_DATE))
            projections.append(env)
            want = ArtifactStatus.UNKNOWN if domain == "FORMAL_FADE_CMD" else ArtifactStatus.COMPLETE
            if env.read_status is not want:
                raise Stage5bBlocked(f"seed read {module}/{domain} {env.read_status} "
                                     f"{[(d.code, d.message) for d in env.diagnostics]}")
            if module == "M11":
                state.records[domain] = tuple(dict(r) for r in env.records)
                summary[domain] = {
                    "truth": "ST3" if domain == "FORMAL_FADE_CMD" else "ST1",
                    "status": env.read_status.value, "records": len(env.records),
                    "version": SEED_SPECS[domain].version,
                    "digest": APPROVED_DIGESTS[domain],
                    "codes": [d.code for d in env.diagnostics]}
        proof = state.service.issue_stage5b_seed_proof(ctx, tuple(projections))
        if proof is None:
            raise Stage5bBlocked(f"seed proof not issued for {module}")
        state.proofs[module] = proof
    if tuple(sorted(state.scope)) != tuple(sorted(LIVE_MAINLINE_IDS)):
        raise Stage5bBlocked("proved Live set mismatch")
    return summary


def _dec(value: Any) -> str | None:
    return format(value, "f") if isinstance(value, Decimal) and value.is_finite() else None


def _diag(code: str, message: str, *key: Any) -> Diagnostic:
    return Diagnostic(code=code, message=message, key=key or None)


def _calendar_parts(state: Stage5bState):
    rows = [r for r in state.calendar.rows if r.trade_date == TRADE_DATE]
    if len(rows) != 1 or rows[0].is_open is not True:
        raise Stage5bBlocked(f"SSE calendar T row not one open row: {rows!r} quality={state.calendar.quality}")
    open_days = state.supply.df07.calendar_open_days
    return rows[0], (open_days[1] if len(open_days) > 1 else rows[0].prev_trade_date)


def m03_channel(state: Stage5bState, stock_id: str) -> tuple[str, str | None]:
    """CHANNEL1 / CHANNEL2 / UNBOUND with reason; never fake SAVED."""
    ref = state.m03.get(stock_id)
    if not stock_id.endswith(".SH"):
        return "CHANNEL2", permission_audit_ref(stock_id)
    if ref is None:
        return "UNBOUND", "SSE_NO_M03_ASSET"
    p = state.readbacks[ref].payload_view
    if (p.composite_status.value in ("COMPLETE", "PARTIAL")
            and p.digest_publish_eligibility.value in ("PUBLISHABLE", "PUBLISHABLE_WITH_LIMITS")
            and p.result_usage.value == "VALID_RESEARCH" and p.exchange == "SSE"):
        return "CHANNEL1", ref
    return "UNBOUND", f"SSE_M03_NOT_CHANNEL1:{p.composite_status.value}:{p.digest_publish_eligibility.value}:{p.result_usage.value}"


def permission_audit_ref(stock_id: str) -> str:
    exchange = "SZSE" if stock_id.endswith(".SZ") else "BSE"
    preimage = {"stock_id": stock_id, "exchange": exchange,
                "trade_date": TRADE_DATE.isoformat(), "cutoff_at": CUTOFF_AT.isoformat(),
                "contract_version": "M03-v0.1.7", "reason_code": "BLOCKED_SOURCE_PERMISSION"}
    digest = hashlib.sha256(json.dumps(preimage, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return f"m03-permission-audit:{TRADE_DATE.isoformat()}:{stock_id}:{digest}"


def m11_bindings(state: Stage5bState, stock_ids: Sequence[str]):
    bindings, evidence = [], []
    for sid in sorted(stock_ids):
        channel, value = m03_channel(state, sid)
        if channel == "CHANNEL1":
            bindings.append(C11.M03StockBinding(sid, C11.M03BindingChannel.PINNED_SAVED_RESULT,
                                                m03_pinned_version_ref=value))
            evidence.append(f"m03-binding:{sid}:CHANNEL1:{value}")
        elif channel == "CHANNEL2":
            bindings.append(C11.M03StockBinding(sid, C11.M03BindingChannel.SOURCE_PERMISSION_BLOCK_AUDIT,
                                                m03_permission_block_audit_ref=value))
            evidence.append(f"m03-binding:{sid}:CHANNEL2:{value}")
        else:
            evidence.append(f"m03-unbound:{sid}:{value}")
    return tuple(bindings), tuple(evidence)


def save_asset(state: Stage5bState, module: str, kind: str, payload: Any, *,
               subject: str, target: str, scope_version: str | None,
               upstream: Sequence[str], evidence: Sequence[str]) -> tuple[Any, Any, tuple[Diagnostic, ...]]:
    contract, rule, schema = {
        "M09": (C9.CONTRACT_VERSION_M09, C9.RULE_VERSION_DEFAULT, C9.DIGEST_SCHEMA_VERSION),
        "M10": (C10.CONTRACT_VERSION_M10, C10.RULE_VERSION_DEFAULT, C10.DIGEST_SCHEMA_VERSION),
        "M11": (C11.RULE_VERSION_DEFAULT, C11.RULE_VERSION_DEFAULT, C11.DIGEST_SCHEMA_VERSION),
    }[module]
    req = ArtifactSaveRequest(
        context=state.contexts[module], operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW, asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module=module, artifact_kind=kind,
        natural_version_key=payload.study_version, subject_ref=subject,
        target_scope_key=target, trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT,
        read_semantics="CURRENT_READ", contract_version=contract, rule_version=rule,
        digest_schema_version=schema, content_digest=payload.content_digest,
        artifact_status=payload.artifact_status,
        digest_publish_eligibility=payload.digest_publish_eligibility,
        payload_envelope=payload, evidence_refs=evidence_refs(evidence),
        upstream_pinned_refs=tuple(sorted(set(upstream))), handover_edges=(),
        scope_version=scope_version, parameter_version=None,
        limitations_and_open_disclosures=LIMITATIONS)
    receipt, readback, diags = save_and_readback(
        state.service, req,
        payload_equal=lambda got, want: replace(got, run_id=want.run_id) == want)
    ok = receipt.save_status is SaveStatus.SAVED and readback is not None and not [
        d for d in diags if d.code.endswith("READBACK_MISMATCH")]
    state.saves.append({"module": module, "kind": kind, "subject": subject,
                        "study_version": payload.study_version,
                        "digest": payload.content_digest,
                        "status": payload.artifact_status.value,
                        "eligibility": payload.digest_publish_eligibility.value,
                        "save_status": receipt.save_status.value,
                        "reused": bool(getattr(receipt, "idempotent_reused", False)),
                        "pinned": receipt.pinned_version_ref, "readback": bool(ok),
                        "diagnostics": [f"{d.code}:{d.message}" for d in diags]})
    if ok:
        state.readbacks[receipt.pinned_version_ref] = readback
    return receipt, readback if ok else None, diags


class _Base:
    def __init__(self, state: Stage5bState, *, evidence: Sequence[str] = (),
                 upstream: Sequence[str] = ()):
        self.s, self.evidence, self.upstream = state, tuple(evidence), tuple(upstream)

    def _fact(self, sid: str):
        return self.s.supply.facts.get(sid)


class M10Ports(_Base):
    def read_calendar(self, *, exchange, trade_date, purpose):
        row, prev = _calendar_parts(self.s)
        return C10.CalendarDayView(ArtifactStatus.COMPLETE, exchange, trade_date,
                                   row.is_open, prev, "CURRENT_READ",
                                   tuple(self.s.calendar.diagnostics))

    def read_scope_stock_facts(self, *, trade_date, stock_ids, purpose):
        views = []
        for sid in sorted(stock_ids):
            f = self._fact(sid); d = f.daily if f else None; b = f.basic if f else None
            x = f.df07 if f else None
            close, pct, amt = (_dec(d.close), _dec(d.pct_chg), _dec(d.amount_yuan)) if d else (None,)*3
            tr, trf, vr = ((_dec(b.turnover_rate_pct), _dec(b.turnover_rate_f_pct),
                            _dec(b.volume_ratio)) if b else (None,)*3)
            net = _dec(f.tushare_large_net_yuan) if f else None
            status = (ArtifactStatus.UNKNOWN if None in (close, pct, amt)
                      else ArtifactStatus.PARTIAL if None in (tr, trf, vr, net)
                      else ArtifactStatus.COMPLETE)
            views.append(C10.M01StockFactView(
                sid, status, close, pct, amt, tr, trf, vr, net, "SOURCE_RETIRED",
                ArtifactStatus(x.df07_status) if x else ArtifactStatus.UNKNOWN,
                x.is_limit_up_t if x else None, x.is_limit_down_t if x else None,
                x.streak_days if x else None, None, None,
                tuple(f.diagnostics) if f else (_diag("SUPPLY_STOCK_MISSING", sid, sid),)))
        overall = (ArtifactStatus.COMPLETE if all(v.m01_fact_status is ArtifactStatus.COMPLETE for v in views)
                   else ArtifactStatus.PARTIAL)
        return C10.M01ScopeRoleFactsReadResult(overall, trade_date, "CURRENT_READ", tuple(views), ())

    def read_pinned_live_snapshot(self, *, live_snapshot_version, trade_date, purpose):
        return C10.PinnedLiveSnapshotReadResult(
            ArtifactStatus.COMPLETE, SCOPE_VERSION, TRADE_DATE, SNAPSHOT_CUTOFF_AT, "CURRENT_READ",
            tuple(C10.LiveScopeEntryView(mid, True, SCOPE_VERSION, self.s.members(mid))
                  for mid in sorted(self.s.scope)),
            (_diag("STAGE5B_SEED", "proved 2026-12-04 seed; domestic-compute PARTIAL"),))

    def read_pinned_prior_role_snapshot(self, *, role_snapshot_version, mainline_id, trade_date, purpose):
        return C10.PinnedPriorRoleSnapshotReadResult(
            ArtifactStatus.COMPLETE, ROLE_VERSION, mainline_id, TRADE_DATE, SNAPSHOT_CUTOFF_AT,
            "CURRENT_READ", "T_MINUS_1_PRIOR_ANCHOR", False,
            C10.PriorRoleAnchorState.IDENTITY_UNKNOWN, (),
            C10.PriorRoleAnchorState.IDENTITY_UNKNOWN, (),
            C10.CandidateChannelStatus.UNKNOWN, (),
            (_diag("STAGE5B_TEMPORARY_SIDECAR", "temporary sidecar evidence only", mainline_id),))

    def read_pinned_m03_stock_result(self, *, pinned_version_ref, stock_id, purpose):
        rb = self.s.readbacks.get(pinned_version_ref)
        if rb is None or rb.payload_view.object_id != stock_id:
            return C10.PinnedM03ReadResult(ArtifactStatus.BLOCKED, None,
                                           (_diag("M03_PINNED_MISSING", str(pinned_version_ref), stock_id),))
        p, rc5 = rb.payload_view, rb.payload_view.rc03_1.factual_metrics.rc5_below_ma10
        return C10.PinnedM03ReadResult(ArtifactStatus.COMPLETE, C10.M03StockTechnicalView(
            pinned_version_ref, SaveStatus.SAVED,
            PublishEligibility(p.digest_publish_eligibility.value),
            ArtifactStatus(p.composite_status.value), stock_id, p.exchange,
            p.analysis_date, p.cutoff_at, "CURRENT_READ",
            ArtifactStatus(p.rc03_1.status.value), ArtifactStatus(p.rc03_2.status.value),
            rc5.value if rc5.status.value == "VALID" and type(rc5.value) is bool else None,
            ArtifactStatus.NOT_EVALUABLE, False, tuple(p.diagnostics)), ())

    def read_pinned_rc08a_result(self, **kw):
        return C10.PinnedRC08aReadResult(ArtifactStatus.BLOCKED, SaveStatus.NOT_ATTEMPTED,
                                         PublishEligibility.WITHHELD, None, None,
                                         (_diag("NOT_RUN", "M10 E2 NOT_RUN"),))

    def read_pinned_m09_e1_result(self, **kw):
        return C10.PinnedM09E1ReadResult(ArtifactStatus.BLOCKED, None, (_diag("NOT_RUN", "M10 E2 NOT_RUN"),))

    def save_pre_cycle_role_facts(self, result, *, run_id, cutoff_at):
        receipt, rb, diags = save_asset(
            self.s, "M10", "E1_PRE_CYCLE_ROLE_FACTS", result, subject=result.mainline_id,
            target=result.mainline_id, scope_version=SCOPE_VERSION,
            upstream=self.upstream, evidence=self.evidence)
        if rb is not None:
            self.s.m10_refs[result.mainline_id] = receipt.pinned_version_ref
        return C10.M10HandoverReceipt(receipt.save_status if rb else SaveStatus.SAVE_FAILED,
                                      receipt.pinned_version_ref if rb else None,
                                      result.content_digest if rb else None,
                                      None if rb else (diags[0].code if diags else "SAVE_FAILED"))

    def save_post_cycle_role_study(self, result, *, run_id, cutoff_at):
        return C10.M10HandoverReceipt(SaveStatus.SAVE_FAILED, None, None, "NOT_RUN_M10_E2")


class M09Ports(_Base):
    def read_calendar(self, *, exchange, trade_date, window_start_date=None, purpose):
        row, _ = _calendar_parts(self.s)
        days = tuple(sorted(d for d in self.s.supply.df07.calendar_open_days
                            if window_start_date is None or d >= window_start_date))
        return C9.CalendarDayView(ArtifactStatus.COMPLETE, exchange, trade_date, row.is_open,
                                  days, "CURRENT_READ", tuple(self.s.calendar.diagnostics))

    def read_mainline_facts(self, *, trade_date, mainline_id, scope_version,
                            dedup_member_stock_ids, purpose):
        members = tuple(sorted(set(dedup_member_stock_ids)))
        rows = []
        for sid in members:
            f = self._fact(sid)
            if f and f.daily is not None:
                rows.append((sid, f.daily.pct_chg))
        breadth = compute_breadth(rows, legal_scope_members=members,
                                  scope_complete=bool(self.s.scope[mainline_id]["scope_members_verified"]))
        bstatus = {"OK": ArtifactStatus.COMPLETE, "PARTIAL": ArtifactStatus.PARTIAL,
                   "UNKNOWN": ArtifactStatus.UNKNOWN, "BLOCKED": ArtifactStatus.BLOCKED}.get(
                       breadth.quality, ArtifactStatus.UNKNOWN)
        known = up = down = 0; nets = []
        for sid in members:
            f = self._fact(sid); x = f.df07 if f else None
            if x and x.t_status in ("LIMIT_UP", "LIMIT_DOWN", "NORMAL"):
                known += 1; up += x.t_status == "LIMIT_UP"; down += x.t_status == "LIMIT_DOWN"
            if f and f.tushare_large_net_yuan is not None:
                nets.append(f.tushare_large_net_yuan)
        df_status = (ArtifactStatus.COMPLETE if known == len(members)
                     else ArtifactStatus.PARTIAL if known else ArtifactStatus.UNKNOWN)
        return C9.M01MainlineFactsView(
            read_status=ArtifactStatus.PARTIAL if (known < len(members) or len(nets) < len(members)
                                                   or bstatus is not ArtifactStatus.COMPLETE)
            else ArtifactStatus.COMPLETE,
            trade_date=trade_date, read_semantics="CURRENT_READ", breadth_status=bstatus,
            member_count=len(members),
            adv_count=breadth.advance_count if breadth.known_count else None,
            dec_count=breadth.decline_count if breadth.known_count else None,
            flat_count=breadth.flat_count if breadth.known_count else None,
            big_loss_count=None,
            tushare_large_net_yuan=_dec(sum(nets, Decimal(0))) if len(nets) == len(members) else None,
            f10_source_status="SOURCE_RETIRED", df07_limit_status=df_status,
            known_limit_denom=known, unknown_or_na_limit_count=len(members)-known,
            limit_up_count=up, limit_down_count=down,
            diagnostics=(_diag("STAGE5B_COVERAGE",
                               f"breadth_known={breadth.known_count}/{len(members)} df07_known={known} "
                               f"moneyflow_known={len(nets)}; big-loss basis unsupplied; "
                               "comparison/institutional/speculative refs unsupplied", mainline_id),))

    def read_pinned_live_snapshot(self, *, live_snapshot_version, trade_date, purpose):
        return C9.PinnedLiveSnapshotReadResult(
            ArtifactStatus.COMPLETE, SCOPE_VERSION, TRADE_DATE, SNAPSHOT_CUTOFF_AT, "CURRENT_READ",
            tuple(C9.LiveScopeEntryView(mid, True, SCOPE_VERSION, self.s.members(mid),
                                        tuple(self.s.scope[mid]["subject_keys"]))
                  for mid in sorted(self.s.scope)),
            (_diag("STAGE5B_SEED", "proved seed; domestic-compute PARTIAL"),))

    def read_pinned_m02_market_env(self, *, pinned_version_ref, purpose):
        rb = self.s.readbacks[pinned_version_ref]; p = rb.payload_view
        view = project_m02_composite_to_m09_view(
            p, pinned_version_ref=pinned_version_ref, save_status=SaveStatus.SAVED,
            publish_eligibility=PublishEligibility(p.digest_publish_eligibility.value))
        # Recon/contract: no belief producer; do not carry the bridge's
        # pinned-ref belief alias into 5b.
        return replace(view, market_belief_context_ref=None)

    def read_pinned_m03_technical(self, *, pinned_version_ref, purpose):
        return C9.M03TechnicalEvidenceView(ArtifactStatus.BLOCKED, None, SaveStatus.NOT_ATTEMPTED,
                                           PublishEligibility.WITHHELD, ArtifactStatus.NOT_EVALUABLE,
                                           None, None, TRADE_DATE, CUTOFF_AT, "CURRENT_READ",
                                           False, diagnostics=(_diag("DF06B_NO_SUPPLY", "no producer"),))

    def read_pinned_m10_pre_role(self, *, pinned_version_ref, purpose):
        rb = self.s.readbacks[pinned_version_ref]; p = rb.payload_view
        return C9.M10PreRoleFactsView(
            ArtifactStatus.COMPLETE, pinned_version_ref, SaveStatus.SAVED,
            p.digest_publish_eligibility, p.artifact_status, "RC-08a_PRE_CYCLE",
            p.mainline_id, p.scope_version, p.trade_date, p.cutoff_at, "CURRENT_READ",
            C9.LeaderAnchorStatus.ANCHOR_UNKNOWN, None, None,
            C9.ZhongjunAnchorSetStatus.ANCHOR_SET_UNKNOWN, (), None, (), (),
            (_diag("STAGE5B_TEMPORARY_SIDECAR", "sidecar not in formal view", p.mainline_id),))

    def read_optional_pinned_belief_asset(self, *, source_module, pinned_version_ref, purpose):
        return C9.OptionalBeliefAssetView(ArtifactStatus.BLOCKED, source_module, None,
                                          SaveStatus.NOT_ATTEMPTED, PublishEligibility.WITHHELD,
                                          ArtifactStatus.NOT_EVALUABLE, None, (), TRADE_DATE,
                                          CUTOFF_AT, "CURRENT_READ", (), None,
                                          (_diag("NOT_SUPPLIED", source_module),))

    def read_pinned_e1_result(self, **kw):
        return C9.PinnedE1ReadResult(ArtifactStatus.BLOCKED, SaveStatus.NOT_ATTEMPTED, None, None,
                                     (_diag("NOT_RUN", "M09 E2/E5 NOT_RUN"),))

    def read_historical_e1_series(self, **kw):
        return C9.HistoricalE1SeriesReadResult(ArtifactStatus.BLOCKED, kw.get("mainline_id"),
                                               diagnostics=(_diag("NOT_RUN", "M09 E5 NOT_RUN"),))

    def save_m09_artifact(self, artifact, *, run_id, cutoff_at):
        kind = artifact.entry_kind.value
        if kind not in KINDS["M09"]:
            return C9.M09HandoverReceipt(SaveStatus.SAVE_FAILED, None, None, f"NOT_RUN_{kind}")
        receipt, rb, diags = save_asset(
            self.s, "M09", kind, artifact, subject=artifact.mainline_id,
            target=artifact.mainline_id, scope_version=SCOPE_VERSION,
            upstream=self.upstream, evidence=self.evidence)
        if rb is not None and kind == "E1_SINGLE_CYCLE":
            self.s.m09_e1_refs[artifact.mainline_id] = receipt.pinned_version_ref
        return C9.M09HandoverReceipt(receipt.save_status if rb else SaveStatus.SAVE_FAILED,
                                     receipt.pinned_version_ref if rb else None,
                                     artifact.content_digest if rb else None,
                                     None if rb else (diags[0].code if diags else "SAVE_FAILED"))


_BOARD = {"MAIN": C11.SecurityBoard.MAIN, "CHINEXT": C11.SecurityBoard.CHINEXT_300,
          "STAR": C11.SecurityBoard.STAR_688, "BSE": C11.SecurityBoard.BSE,
          "CHINEXT_300": C11.SecurityBoard.CHINEXT_300, "STAR_688": C11.SecurityBoard.STAR_688}


class M11Ports(_Base):
    def read_calendar(self, *, exchange, trade_date, purpose):
        row, prev = _calendar_parts(self.s)
        return C11.CalendarDayView(ArtifactStatus.COMPLETE, exchange, trade_date, row.is_open,
                                   prev, "CURRENT_READ", tuple(self.s.calendar.diagnostics))

    def read_stock_admission_facts(self, *, trade_date, stock_ids, purpose):
        views = []
        for sid in sorted(stock_ids):
            f = self._fact(sid); x = f.df07 if f else None; d = f.daily if f else None
            board = _BOARD.get(x.board) if x else None
            attr = board is not None and type(x.is_st) is bool
            close = x.close if x else None
            price_ok = isinstance(close, Decimal) and close.is_finite() and close > 0
            df = ArtifactStatus(x.df07_status) if x else ArtifactStatus.UNKNOWN
            views.append(C11.M01StockAdmissionFactView(
                stock_id=sid,
                m01_fact_status=ArtifactStatus.COMPLETE if df is ArtifactStatus.COMPLETE and attr and price_ok else ArtifactStatus.PARTIAL,
                security_attr_status=ArtifactStatus.COMPLETE if attr else ArtifactStatus.UNKNOWN,
                board=board if attr else None, is_st=x.is_st if attr else None, halt_status=None,
                price_daily_status=ArtifactStatus.COMPLETE if price_ok else ArtifactStatus.UNKNOWN,
                unadjusted_close_price=_dec(close) if price_ok else None, df07_limit_status=df,
                is_limit_up_t=x.is_limit_up_t if x else None,
                is_limit_up_t_minus_1=x.is_limit_up_t_minus_1 if x else None,
                streak_days=x.streak_days if x else None,
                daily_amount_yuan=_dec(d.amount_yuan) if d else None,
                pre_close_price=_dec(x.pre_close) if x else None,
                lu_count_6d=x.lu_count_6d if x else None,
                lu_window_6d_has_unknown=x.lu_window_6d_has_unknown if x else None,
                lu_count_7d=x.lu_count_7d if x else None,
                broken_board_status=C11.TriStateEval(x.broken_board_status) if x else C11.TriStateEval.UNKNOWN,
                board_and_st_regime_ref=code_table_ref() if sid.endswith(".SH") else None,
                tushare_large_net_yuan=_dec(f.tushare_large_net_yuan) if f else None,
                daily_evidence_ref=f"source-hash:equity_daily:{self.s.supply.source_hashes.get('equity_daily')}",
                attr_evidence_ref=code_table_ref() if sid.endswith(".SH") else None,
                df07_evidence_refs=tuple(x.evidence_refs) if x else (),
                original_theme_attribution_ref=None,
                diagnostics=tuple(f.diagnostics) if f else (_diag("SUPPLY_STOCK_MISSING", sid, sid),)))
        return C11.M01StockBatchReadResult(
            ArtifactStatus.COMPLETE if all(v.m01_fact_status is ArtifactStatus.COMPLETE for v in views)
            else ArtifactStatus.PARTIAL, trade_date, "CURRENT_READ",
            self.s.supply.df07.status == "COMPLETE", tuple(views), ())

    def read_pinned_live_snapshot(self, *, live_snapshot_version, trade_date, purpose):
        return C11.PinnedLiveSnapshotReadResult(
            ArtifactStatus.COMPLETE, SCOPE_VERSION, TRADE_DATE, SNAPSHOT_CUTOFF_AT, "CURRENT_READ",
            tuple(C11.LiveScopeEntryView(mid, True, SCOPE_VERSION, self.s.members(mid),
                                         bool(self.s.scope[mid]["scope_members_verified"]))
                  for mid in sorted(self.s.scope)),
            (_diag("STAGE5B_SEED", "domestic-compute scope_members_verified=False, four missing keys"),))

    def read_pinned_pool_snapshot(self, *, pool_snapshot_version, domain_filter, trade_date, purpose):
        records = []
        if domain_filter is None:
            for r in self.s.records["ACTIVE_POOL_T_MINUS_1"]:
                records.append(C11.ActivePoolQualificationRecordView(
                    C11.QualificationKey(r["stock_id"], C11.QualificationDomainType(r["domain_type"]),
                                         r["domain_id"], r["path_id"]),
                    date.fromisoformat(r["admitted_trade_date"]), None, False,
                    r["origin_attribution"], r["record_source"]))
        return C11.PinnedPoolSnapshotReadResult(
            ArtifactStatus.COMPLETE, POOL_VERSION, TRADE_DATE, SNAPSHOT_CUTOFF_AT, "CURRENT_READ",
            "T_MINUS_1_POOL_BASELINE", False, tuple(records), None,
            (_diag("STAGE5B_SEED_POOL", "149 independent, 0 mainline; CMD False/None"),))

    def read_pinned_role_snapshot(self, *, role_snapshot_version, trade_date, purpose):
        return C11.PinnedRoleSnapshotReadResult(
            ArtifactStatus.COMPLETE, ROLE_VERSION, TRADE_DATE, SNAPSHOT_CUTOFF_AT, "CURRENT_READ",
            "T_MINUS_1_PRIOR_ANCHOR", False, (),
            tuple(C11.MainlineRoleSnapshotEntry(mid, C11.FormalRolePresenceState.IDENTITY_UNKNOWN, (), ())
                  for mid in sorted(self.s.roles)),
            (_diag("STAGE5B_TEMPORARY_SIDECAR", "formal DTO unchanged"),))

    def read_pinned_formal_fade_snapshot(self, *, formal_fade_snapshot_version, trade_date, purpose):
        return C11.PinnedFormalFadeSnapshotReadResult(
            ArtifactStatus.UNKNOWN, FADE_VERSION, TRADE_DATE, SNAPSHOT_CUTOFF_AT, "CURRENT_READ", (),
            (_diag("FORMAL_FADE_COVERAGE_UNKNOWN", "ST3, not legal-empty"),))

    def read_pinned_m09_e1_result(self, *, pinned_version_ref, purpose):
        rb = self.s.readbacks.get(pinned_version_ref)
        if rb is None:
            return C11.PinnedM09E1ReadResult(ArtifactStatus.BLOCKED, None, (_diag("M09_PINNED_MISSING", str(pinned_version_ref)),))
        p = rb.payload_view
        return C11.PinnedM09E1ReadResult(ArtifactStatus.COMPLETE, C11.M09SingleCycleView(
            pinned_version_ref, SaveStatus.SAVED, p.digest_publish_eligibility, p.artifact_status,
            "E1_SINGLE_CYCLE", p.mainline_id, p.scope_version, p.trade_date, p.cutoff_at,
            "CURRENT_READ", has_coexisting_not_evaluable(p), None,
            (_diag("STAGE5B_M09_NE", "NE derived from all axis/component statuses", p.mainline_id),)), ())

    def read_pinned_m03_stock_result(self, *, pinned_version_ref, stock_id, purpose):
        rb = self.s.readbacks.get(pinned_version_ref)
        if rb is None or rb.payload_view.object_id != stock_id:
            return C11.PinnedM03ReadResult(ArtifactStatus.BLOCKED, None, (_diag("M03_PINNED_MISSING", str(pinned_version_ref), stock_id),))
        p, rc5 = rb.payload_view, rb.payload_view.rc03_1.factual_metrics.rc5_below_ma10
        return C11.PinnedM03ReadResult(ArtifactStatus.COMPLETE, C11.M03StockTechnicalView(
            pinned_version_ref, SaveStatus.SAVED, PublishEligibility(p.digest_publish_eligibility.value),
            ArtifactStatus(p.composite_status.value), stock_id, p.exchange, p.analysis_date,
            p.cutoff_at, "CURRENT_READ", ArtifactStatus(p.rc03_1.status.value),
            ArtifactStatus(p.rc03_2.status.value), C11.M03MetricFieldStatus(rc5.status.value),
            rc5.value if rc5.status.value == "VALID" and type(rc5.value) is bool else None,
            rc5.reason, p.result_usage.value, ArtifactStatus.NOT_EVALUABLE, None, ()), ())

    def read_pinned_m03_permission_block_audit(self, *, audit_ref, stock_id, purpose):
        if stock_id.endswith(".SH") or audit_ref != permission_audit_ref(stock_id):
            return C11.PinnedM03PermissionBlockAuditReadResult(
                ArtifactStatus.BLOCKED, None, (_diag("M03_AUDIT_MISMATCH", str(audit_ref), stock_id),))
        return C11.PinnedM03PermissionBlockAuditReadResult(ArtifactStatus.COMPLETE,
            C11.M03PermissionBlockAuditView(
                audit_ref, stock_id, "SZSE" if stock_id.endswith(".SZ") else "BSE",
                TRADE_DATE, CUTOFF_AT, "CURRENT_READ", ArtifactStatus.BLOCKED,
                PublishEligibility.WITHHELD, "AUDIT_RECORD_ONLY", SaveStatus.NOT_ATTEMPTED,
                None, "BLOCKED_SOURCE_PERMISSION", "M03-v0.1.7", None,
                (_diag("M03_PERMISSION_AUDIT", "deterministic adapter projection, not saved", stock_id),)), ())

    def _save(self, kind, result, subject, target, scope):
        receipt, rb, diags = save_asset(self.s, "M11", kind, result, subject=subject,
                                        target=target, scope_version=scope,
                                        upstream=self.upstream, evidence=self.evidence)
        return C11.M11HandoverReceipt(receipt.save_status if rb else SaveStatus.SAVE_FAILED,
                                      receipt.pinned_version_ref if rb else None,
                                      result.content_digest if rb else None,
                                      None if rb else (diags[0].code if diags else "SAVE_FAILED"))

    def save_mainline_pool_admission(self, result, *, run_id, cutoff_at):
        return self._save("E1_MAINLINE_POOL_ADMISSION", result, result.mainline_id,
                          result.mainline_id, SCOPE_VERSION)

    def save_two_board_observation(self, result, *, run_id, cutoff_at):
        return C11.M11HandoverReceipt(SaveStatus.SAVE_FAILED, None, None, "NOT_RUN_M11_E2")

    def save_pool_lifecycle_study(self, result, *, run_id, cutoff_at):
        return self._save("E3_POOL_LIFECYCLE_STUDY", result, "pool:active_t_minus_1", "POOL", None)


def has_coexisting_not_evaluable(payload: Any) -> bool:
    """D1 honest derivation: any axis/component status NOT_EVALUABLE."""
    seen = []
    def walk(v):
        if isinstance(v, ArtifactStatus):
            seen.append(v)
        elif is_dataclass(v):
            for x in vars(v).values(): walk(x)
        elif isinstance(v, (tuple, list)):
            for x in v: walk(x)
        elif isinstance(v, dict):
            for x in v.values(): walk(x)
    # Exclude the top artifact status itself: axes/components live below it.
    for name, value in vars(payload).items():
        if name != "artifact_status":
            walk(value)
    return ArtifactStatus.NOT_EVALUABLE in seen


def stage5b_attribution_problems(req: ArtifactSaveRequest, p: Any, verified: str,
                                 *, module: str, kind: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    def check(f, got, want):
        if got != want: out.append((f, f"{f}={got!r} != {want!r}"))
    check("producer_module", req.producer_module, module)
    check("artifact_kind", req.artifact_kind, kind)
    check("trade_date", req.trade_date, TRADE_DATE)
    check("payload.trade_date", p.trade_date, TRADE_DATE)
    check("cutoff_at", req.cutoff_at, CUTOFF_AT)
    check("payload.cutoff_at", p.cutoff_at, CUTOFF_AT)
    check("read_semantics", req.read_semantics, "CURRENT_READ")
    check("payload.read_semantics", p.read_semantics, "CURRENT_READ")
    check("natural_version_key", req.natural_version_key, p.study_version)
    check("artifact_status", req.artifact_status, p.artifact_status)
    check("digest_publish_eligibility", req.digest_publish_eligibility, p.digest_publish_eligibility)
    check("handover_edges", tuple(req.handover_edges), ())
    check("parent_version_ref", req.parent_version_ref, None)
    check("parameter_version", req.parameter_version, None)
    check("limitations", tuple(req.limitations_and_open_disclosures), LIMITATIONS)
    check("context.trade_date", req.context.trade_date, TRADE_DATE)
    check("context.cutoff_at", req.context.cutoff_at, CUTOFF_AT)
    check("context.purpose", req.context.purpose, PURPOSE)
    if tuple(req.upstream_pinned_refs) != tuple(sorted(set(req.upstream_pinned_refs))):
        out.append(("upstream_pinned_refs", "must be sorted unique"))
    refs = [e.source_original_id for e in req.evidence_refs]
    if not set(seed_evidence_refs()) <= set(refs) or code_table_ref() not in refs:
        out.append(("evidence_refs", "six seed digests + code table required"))
    if refs != sorted(set(refs)) or tuple(req.evidence_refs) != evidence_refs(refs):
        out.append(("evidence_refs", "evidence must be exact deterministic sorted set"))
    for f in ("formal_fade_confirmed", "live_exit_applied", "formal_pool_mutated",
              "formal_cmd_triggered", "revokes_formal_role", "trading_advice_generated",
              "truncation_applied", "s_leg_invoked", "role_adjudication_performed",
              "is_formal_role_ruling", "admission_gate_reinvoked", "direct_candidate_eligible"):
        if hasattr(p, f) and getattr(p, f) is not False:
            out.append((f, f"{f} must be exact False"))
    if kind == "E3_POOL_LIFECYCLE_STUDY":
        check("subject_ref", req.subject_ref, "pool:active_t_minus_1")
        check("target_scope_key", req.target_scope_key, "POOL")
        check("scope_version", req.scope_version, None)
        check("pool_snapshot_version", p.pool_snapshot_version, POOL_VERSION)
        check("role_snapshot_version", p.role_snapshot_version, ROLE_VERSION)
        check("formal_fade_snapshot_version", p.formal_fade_snapshot_version, FADE_VERSION)
        if len(p.lifecycle_items) != 149:
            out.append(("lifecycle_items", "exact 149 seed pool required"))
        for item in p.lifecycle_items:
            ev = item.rule_evaluations
            if ev is not None and ev.formal_fade_rule_eval.status.value != "NOT_APPLICABLE_INDEP_2B":
                out.append(("formal_fade", "independent domain must be NOT_APPLICABLE_INDEP_2B")); break
    else:
        mid = p.mainline_id
        check("subject_ref", req.subject_ref, mid)
        check("target_scope_key", req.target_scope_key, mid)
        check("scope_version", req.scope_version, SCOPE_VERSION)
        if mid not in LIVE_MAINLINE_IDS:
            out.append(("mainline_id", "outside proved Live set"))
        if hasattr(p, "live_snapshot_version"):
            check("live_snapshot_version", p.live_snapshot_version, SCOPE_VERSION)
        if hasattr(p, "scope_version") and p.scope_version is not None:
            check("payload.scope_version", p.scope_version, SCOPE_VERSION)
    if kind == "E1_MAINLINE_POOL_ADMISSION":
        check("strong_v17_gate_status", p.strong_v17_gate_status.value, "CONTRACT_AUDIT_PENDING")
        bad = [i.admission_disposition.value for i in p.admission_items
               if i.admission_disposition.value in ("ADMISSION_PROPOSED", "NOT_ELIGIBLE")]
        if bad or p.signal_only_records:
            out.append(("pending", f"OPEN-M11-01 pending forbids positive dispositions/signals: {bad[:3]}"))
        if any(i.eligible_for_ap_r6_submission for i in p.admission_items):
            out.append(("eligible_for_ap_r6_submission", "must all be False"))
    # Binding evidence must cover payload M03 refs (study_version itself is
    # engine-derived and bound as natural key; bindings are not guessed).
    for attr in ("m03_pinned_version_refs", "m03_permission_block_audit_refs"):
        for ref in getattr(p, attr, ()) or ():
            if not any(ref in r for r in refs):
                out.append((attr, f"payload ref {ref} absent from binding evidence"))
    return out
