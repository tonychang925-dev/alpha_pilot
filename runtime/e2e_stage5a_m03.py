"""Stage-5a M03 assembly: one bulk M01 read, SSE objects, save adapter.

5432 is read through the SELECT-only M01 adapter.  Bulk slicing keeps the
same rows and duplicate diagnostics a single-object read would return:
rows are grouped by complete stock_id and duplicate keys are taken from
the adapter diagnostics, never dropped silently.  Non-SSE names enter
only the RS cross-section.  No handover edges are issued (edges=());
downstream assembly therefore has an explicit gap, not a silent pass.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Scope
from core.contracts.m03 import (
    CONTRACT_VERSION_V2, DIGEST_SCHEMA_VERSION_V2, M03_ARTIFACT_KIND,
    PARAMETER_VERSION_V2, M03ObjectResultV2, M03ParameterSetV2, ObjectType,
    PublishEligibility as M03PublishEligibility, ResultUsage,
)
from core.contracts.m05 import ArtifactStatus, PublishEligibility
from core.contracts.m12 import (
    ArtifactSaveRequest, AssetCategory, AuthorityClass, CallerKind,
    EvidenceRef, ExecutionContext, ExecutionMode, OperationChannel,
    VerifiedCallerPrincipal, WritePortKind,
)
from engines.market_state_engine.m03_stage5a import (
    RS_LIMITATION, CrossSection, compute_cross_section, evaluate_equity_v2,
    evaluate_index_v2,
)
from engines.support_engine.rs05_internal_anchor import (
    ANCHOR_CUTOFF_AT, ANCHOR_TRADE_DATE,
)
from runtime.e2e_stage1 import M12_CONNECT_PARAMS, SOURCE_DSN
from runtime.e2e_stage2_common import save_and_readback
from source_adapters.market.m01_postgres import (
    STAGE5A_M03_BACKFILL_LIMITATION, STAGE5A_M03_DAILY_SOURCE_IDENTITY,
    STAGE5A_M03_DAILY_SOURCES, PostgresM01Adapter,
    psycopg2_connection_factory,
)

PURPOSE = "E2E_STAGE5A_M03_20261203_INTERNAL"
ADAPTER_VERSION = "e2e-stage5a-m03-adapters-v1"
_SSE = re.compile(r"^[0-9]{6}\.SH$")
LIMITATIONS = (
    "CURRENT_READ_NOT_PIT", "EDGES_EMPTY_DOWNSTREAM_ASSEMBLY_GAP_M07_M11_NOT_CONNECTED",
    "INTERNAL_ACCEPTANCE_NOT_PUBLISHED", "MISSING_BARS_COMPRESSED_NOT_PROVEN_HALTS",
    "RS_OBSERVED_SNAPSHOT_NOT_AUTHORITATIVE_MEMBER_TABLE",
    "SLOPE_DEFERRED_COMPLETE_REACHABLE", "BASIC_ACTUAL_CONSUMED_T_KEY_ONLY",
    STAGE5A_M03_BACKFILL_LIMITATION,
)

# Stage 5b (Mira #15 7723304990 item 5): the M03 v2 sample set is closed
# to exactly {2026-12-03, 2026-12-07}, each with its own cutoff, purpose,
# adapter version and limitations.  This is not an arbitrary-date opening:
# any other date, or a sample date with another day's cutoff, is refused
# before any read.  The 2026-12-07 window_start is deliberately not in the
# spec (D4 pending Mira naming); callers must still pass it explicitly.
STAGE5B_M03_TRADE_DATE = date(2026, 12, 7)
STAGE5B_M03_CUTOFF_AT = datetime(2026, 12, 7, 23, 59, 59,
                                 tzinfo=timezone(timedelta(hours=8)))
STAGE5B_M03_PURPOSE = "E2E_STAGE5B_M03_20261207_SEED_INTERNAL"
STAGE5B_M03_ADAPTER_VERSION = "e2e-stage5b-m03-adapters-v1"
STAGE5B_M03_LIMITATIONS = (
    "CURRENT_READ_NOT_PIT",
    "CURRENT_READ_SOURCE_ROWS_MAY_BE_CREATED_OR_UPDATED_AFTER_CUTOFF_NOT_THEN_VISIBLE",
    "STAGE5B_R_A3_SEED_ISOLATED_INTERNAL_ACCEPTANCE_NOT_PUBLISHED_NOT_FORMAL_HISTORY",
    "NON_SSE_NO_M03_OBJECT_RS_CROSS_SECTION_ONLY_NO_SELF_COMPUTED_MA",
    "MISSING_BARS_COMPRESSED_NOT_PROVEN_HALTS",
    "RS_OBSERVED_SNAPSHOT_NOT_AUTHORITATIVE_MEMBER_TABLE",
    "SLOPE_DEFERRED_COMPLETE_REACHABLE", "BASIC_ACTUAL_CONSUMED_T_KEY_ONLY",
    "EDGES_EMPTY_BINDING_BY_PINNED_REFS_IN_STAGE5B_ASSEMBLY",
    STAGE5A_M03_BACKFILL_LIMITATION,
)


@dataclass(frozen=True)
class M03SampleSpec:
    """One closed M03 sample day; every per-day literal lives here."""

    trade_date: date
    cutoff_at: datetime
    purpose: str
    adapter_version: str
    limitations: tuple[str, ...]
    downstream_gap: str
    semantic_changes_for_owner: tuple[str, ...]


_SEMANTIC_CHANGES_COMMON = (
    "basic actual consumed T key only (U-M03-20/21 erratum)",
    "slope excluded from F_opt; COMPLETE reachable as measured",
    "RS universe is T-day K-line observed snapshot, not authoritative members",
    "RS cross-section replaces benchmark ratio; WITHHELD audit-only internal save",
)
STAGE5A_M03_SPEC = M03SampleSpec(
    trade_date=ANCHOR_TRADE_DATE, cutoff_at=ANCHOR_CUTOFF_AT, purpose=PURPOSE,
    adapter_version=ADAPTER_VERSION, limitations=LIMITATIONS,
    downstream_gap="M07/M11 not connected; no assembly claim",
    semantic_changes_for_owner=_SEMANTIC_CHANGES_COMMON + (
        "MA20 expanded to equities; edges=() downstream gap",))
STAGE5B_M03_SPEC = M03SampleSpec(
    trade_date=STAGE5B_M03_TRADE_DATE, cutoff_at=STAGE5B_M03_CUTOFF_AT,
    purpose=STAGE5B_M03_PURPOSE, adapter_version=STAGE5B_M03_ADAPTER_VERSION,
    limitations=STAGE5B_M03_LIMITATIONS,
    downstream_gap=("no handover edges issued by M03 supply; stage5b "
                    "downstream binding is by pinned refs, not edges"),
    semantic_changes_for_owner=_SEMANTIC_CHANGES_COMMON + (
        "MA20 expanded to equities; edges=() with pinned-ref binding",))
M03_SAMPLES: Mapping[date, M03SampleSpec] = {
    spec.trade_date: spec for spec in (STAGE5A_M03_SPEC, STAGE5B_M03_SPEC)}


def m03_sample_spec(trade_date: date) -> M03SampleSpec:
    """Closed sample lookup; an unlisted date is refused, never derived."""
    spec = M03_SAMPLES.get(trade_date)
    if spec is None:
        raise ValueError(
            f"M03 sample date {trade_date!r} is outside the closed set "
            f"{sorted(d.isoformat() for d in M03_SAMPLES)}")
    return spec


def _closed_spec(spec: M03SampleSpec) -> M03SampleSpec:
    if M03_SAMPLES.get(spec.trade_date) != spec:
        raise ValueError("M03 spec is not one of the closed sample specs")
    return spec


@dataclass(frozen=True)
class Stage5aM03Computation:
    cross: CrossSection
    results: tuple[M03ObjectResultV2, ...]
    daily_by_id: Mapping[str, tuple]
    factors_by_id: Mapping[str, tuple]
    summary: Mapping[str, Any]


def _duplicates(diagnostics, *, index: bool = False) -> dict[str, set[date]]:
    out: dict[str, set[date]] = defaultdict(set)
    for d in diagnostics:
        if d.code != "CONFLICT_DUPLICATE_KEY" or not d.key:
            continue
        if index:
            day, market, code = d.key[:3]
            out[f"{market}:{code}"].add(day)
        else:
            day, stock_id = d.key[:2]
            out[stock_id].add(day)
    return dict(out)


def _chunked(read, start: date, end: date, *, purpose: str, **extra):
    """14-day M01 chunks under its 5s statement timeout; same rows and
    duplicate diagnostics as one read, in date order."""
    from types import SimpleNamespace
    rows, diagnostics, qualities = [], [], []
    day = start
    while day <= end:
        stop = min(end, day + timedelta(days=13))
        res = read(start_date=day, end_date=stop, scope=Scope.all(), purpose=purpose, **extra)
        if res.quality in ("FAILED", "BLOCKED"):
            return res
        rows.extend(res.rows)
        diagnostics.extend(d for d in res.diagnostics
                           if d.code == "CONFLICT_DUPLICATE_KEY")
        qualities.append(res.quality)
        day = stop + timedelta(days=1)
    return SimpleNamespace(
        rows=tuple(rows), diagnostics=tuple(diagnostics),
        quality="PARTIAL" if "PARTIAL" in qualities else
        "UNKNOWN" if "UNKNOWN" in qualities else "OK")


def compute_stage5a_m03(m01, *, window_start: date,
                        trade_date: date = ANCHOR_TRADE_DATE,
                        cutoff_at=ANCHOR_CUTOFF_AT,
                        params: M03ParameterSetV2 = M03ParameterSetV2()
                        ) -> Stage5aM03Computation:
    if window_start is None:
        raise ValueError("window_start is required; no default lookback")
    spec = m03_sample_spec(trade_date)
    if cutoff_at != spec.cutoff_at:
        raise ValueError(
            f"M03 cutoff {cutoff_at!r} != closed sample cutoff "
            f"{spec.cutoff_at!r} for {trade_date}")
    cal = m01.read_calendar(exchange="SSE", start_date=window_start,
                            end_date=trade_date, purpose=spec.purpose)
    # Only stage-5a M03 enters the closed dual source, explicitly
    # (Mira 7695241765); every default M01 caller stays exact tushare.
    daily = _chunked(m01.read_equity_daily, window_start, trade_date,
                     purpose=spec.purpose,
                     daily_sources=STAGE5A_M03_DAILY_SOURCES)
    factors = _chunked(m01.read_adjustment_factor, window_start, trade_date,
                       purpose=spec.purpose)
    basic = m01.read_equity_basic(start_date=trade_date, end_date=trade_date,
                                  scope=Scope.all(), purpose=spec.purpose)
    index = m01.read_index_daily(start_date=window_start, end_date=trade_date,
                                 scope=Scope.ids("1:000001"), purpose=spec.purpose)
    for name, res in (("calendar", cal), ("daily", daily), ("factor", factors),
                      ("index", index)):
        if res.quality in ("FAILED", "BLOCKED") or not res.rows:
            raise RuntimeError(f"M01 {name} read {res.quality}: {res.diagnostics[:3]}")
    dup_daily, dup_factor = _duplicates(daily.diagnostics), _duplicates(factors.diagnostics)
    dup_basic, dup_index = _duplicates(basic.diagnostics), _duplicates(index.diagnostics, index=True)
    daily_by: dict[str, list] = defaultdict(list)
    for r in daily.rows:
        daily_by[r.stock_id].append(r)
    factors_by: dict[str, list] = defaultdict(list)
    for r in factors.rows:
        factors_by[r.stock_id].append(r)
    universe = sorted({r.stock_id for r in daily.rows if r.trade_date == trade_date}
                      | {s for s, ds in dup_daily.items() if trade_date in ds})
    cross = compute_cross_section(
        trade_date=trade_date, window_start=window_start, universe=universe,
        daily_by_id=daily_by, factors_by_id=factors_by,
        duplicate_daily=dup_daily, duplicate_factor=dup_factor, params=params)
    basic_by = {r.stock_id: r for r in basic.rows}
    sse = [s for s in universe if _SSE.fullmatch(s)]
    results = [evaluate_equity_v2(
        stock_id=s, trade_date=trade_date, window_start=window_start,
        cutoff_at=cutoff_at, calendar_rows=cal.rows,
        daily_rows=daily_by.get(s, ()), factor_rows=factors_by.get(s, ()),
        basic_row=basic_by.get(s), cross=cross,
        duplicate_daily=dup_daily.get(s, set()),
        duplicate_factor=dup_factor.get(s, set()),
        duplicate_basic=trade_date in dup_basic.get(s, set()), params=params)
        for s in sse]
    results.append(evaluate_index_v2(
        trade_date=trade_date, window_start=window_start, cutoff_at=cutoff_at,
        calendar_rows=cal.rows, index_rows=index.rows, cross=cross,
        duplicate_index=dup_index.get("1:000001", set()), params=params))
    bare = [s[:6] for s in universe]
    basic_sse = {r.stock_id for r in basic.rows if _SSE.fullmatch(r.stock_id)}
    summary = {
        "trade_date": trade_date.isoformat(), "window_start": window_start.isoformat(),
        "cutoff_at": cutoff_at.isoformat(), "read_semantics": "CURRENT_READ",
        "cross_section_digest": cross.digest, "universe_count": len(universe),
        "bare_code_bijective": len(set(bare)) == len(bare),
        "rated_count": sum(1 for e in cross.evidence_by_id.values()
                           if e.rs_rating.status.value == "VALID"),
        "rps_eligible_counts": dict(next(iter(cross.evidence_by_id.values())).rps_eligible_counts)
        if cross.evidence_by_id else {},
        "daily_source_identity": STAGE5A_M03_DAILY_SOURCE_IDENTITY,
        "daily_rows_by_source": dict(Counter(r.source for r in daily.rows)),
        "backfill_rows_by_date": {d.isoformat(): n for d, n in sorted(
            Counter(r.trade_date for r in daily.rows
                    if r.source == "tushare_local_backfill").items())},
        "duplicate_daily_keys": sum(len(v) for v in dup_daily.values()),
        "duplicate_factor_keys": sum(len(v) for v in dup_factor.values()),
        "duplicate_basic_keys": sum(len(v) for v in dup_basic.values()),
        "t_day_empty_close": sum(1 for r in daily.rows
                                 if r.trade_date == trade_date and r.close is None),
        "sse_equity_objects": len(sse), "index_objects": 1,
        "no_bar_excluded_observed_basic_denominator":
            len(basic_sse - set(sse)) if basic.rows else "UNKNOWN",
        "basic_sse_observed_count": len(basic_sse) if basic.rows else "UNKNOWN",
        "source_qualities": {"calendar": cal.quality, "daily": daily.quality,
                             "factor": factors.quality, "basic": basic.quality,
                             "index": index.quality},
        "row_counts": {"calendar": len(cal.rows), "daily": len(daily.rows),
                       "factor": len(factors.rows), "basic": len(basic.rows),
                       "index": len(index.rows)},
        "composite_status": dict(Counter(r.composite_status.value for r in results)),
        "publish_eligibility": dict(Counter(
            r.digest_publish_eligibility.value for r in results)),
        "rc03_1_status": dict(Counter(r.rc03_1.status.value for r in results)),
        "rc03_2_status": dict(Counter(r.rc03_2.status.value for r in results)),
        "edges": [], "downstream_gap": spec.downstream_gap,
        "semantic_changes_for_owner": list(spec.semantic_changes_for_owner),
    }
    return Stage5aM03Computation(
        cross, tuple(results), {k: tuple(v) for k, v in daily_by.items()},
        {k: tuple(v) for k, v in factors_by.items()}, summary)


def m03_principal() -> VerifiedCallerPrincipal:
    return VerifiedCallerPrincipal(
        principal_id="M03", caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.RW}),
        allowed_producer_modules=frozenset({"M03"}),
        allowed_artifact_kinds_by_module={"M03": frozenset({M03_ARTIFACT_KIND})},
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}),
        allowed_plan_ids=frozenset(), allowed_formal_history_domains=frozenset(),
        on_demand_ap_r50_authorized=False)


def m03_context(*, run_id: str, correlation_id: str,
                spec: M03SampleSpec = STAGE5A_M03_SPEC) -> ExecutionContext:
    spec = _closed_spec(spec)
    p = m03_principal()
    return ExecutionContext(
        run_id=run_id, correlation_id=correlation_id, verified_caller_principal=p,
        caller_id="M03", caller_kind=p.caller_kind,
        execution_mode=p.execution_mode_bound, trade_date=spec.trade_date,
        cutoff_at=spec.cutoff_at, read_semantics="CURRENT_READ",
        purpose=spec.purpose)


def m03_evidence_refs(p: M03ObjectResultV2) -> tuple[EvidenceRef, ...]:
    spec = m03_sample_spec(p.analysis_date)
    refs = [EvidenceRef(
        evidence_id=f"m03-ev:{s.capability_id}:{p.object_id}:{p.analysis_date}",
        source_system=s.source, source_original_id=p.object_id,
        cutoff_at=p.cutoff_at, source_quality=s.input_quality.value,
        adapter_or_rule_version=spec.adapter_version,
        license_and_retention_class="INTERNAL_READONLY_M01_FACT",
        verification_limit_note=s.provenance_limitation)
        for s in p.provenance.input_sources]
    if p.object_type is ObjectType.EQUITY:
        digest = p.rc03_1.factual_metrics.relative_strength.cross_section_digest
        refs.append(EvidenceRef(
            evidence_id=f"m03-ev:RS_CROSS_SECTION:{digest}",
            source_system=STAGE5A_M03_DAILY_SOURCE_IDENTITY,
            source_original_id=digest, cutoff_at=p.cutoff_at,
            source_quality="PARTIAL", adapter_or_rule_version=spec.adapter_version,
            license_and_retention_class="INTERNAL_READONLY_M01_FACT",
            snapshot_or_stable_ref=digest, content_hash=digest,
            verification_limit_note=RS_LIMITATION))
    return tuple(refs)


def m03_limitations(p: M03ObjectResultV2) -> tuple[str, ...]:
    extra = ("WITHHELD_AUDIT_RECORD_ONLY_NOT_SUPPLIED_NOT_PUBLISHABLE",) \
        if p.digest_publish_eligibility is M03PublishEligibility.WITHHELD else ()
    return tuple(sorted(set(m03_sample_spec(p.analysis_date).limitations + extra)))


def m03_save_binding(p: M03ObjectResultV2) -> dict[str, Any]:
    """Closed save binding literals for shared close-out (no I/O).

    m03_save_request is built from exactly these values; the exact v2
    verifier (m03_attribution_problems) re-checks every one of them.
    """
    equity = p.object_type is ObjectType.EQUITY
    return {
        "producer_module": "M03", "artifact_kind": M03_ARTIFACT_KIND,
        "subject_ref": f"{'equity' if equity else 'index'}:{p.object_id}",
        "target_scope_key": p.object_id,
        "scope_version": (p.rc03_1.factual_metrics.relative_strength
                          .cross_section_digest if equity else None),
        "natural_version_key":
            f"m03-{p.analysis_date:%Y%m%d}-{p.object_id}-{p.content_digest}",
        "contract_version": CONTRACT_VERSION_V2,
        "rule_version": CONTRACT_VERSION_V2,
        "parameter_version": PARAMETER_VERSION_V2,
        "digest_schema_version": DIGEST_SCHEMA_VERSION_V2,
        "content_digest": p.content_digest,
        "trade_date": p.analysis_date, "cutoff_at": p.cutoff_at,
        "read_semantics": "CURRENT_READ",
        "write_port": "RW", "asset_category": "CORE_AUTHORITATIVE",
        "authority_class": "CORE_AUTHORITATIVE_RESEARCH",
        "artifact_status": p.composite_status.value,
        "digest_publish_eligibility": p.digest_publish_eligibility.value,
        "handover_edges": (), "upstream_pinned_refs": (),
        "parent_version_ref": None,
        "evidence_refs": m03_evidence_refs(p),
        "limitations_and_open_disclosures": m03_limitations(p),
        "principal": m03_principal(),
    }


def m03_save_request(p: M03ObjectResultV2, context: ExecutionContext) -> ArtifactSaveRequest:
    equity = p.object_type is ObjectType.EQUITY
    return ArtifactSaveRequest(
        context=context, operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW,
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module="M03", artifact_kind=M03_ARTIFACT_KIND,
        natural_version_key=f"m03-{p.analysis_date:%Y%m%d}-{p.object_id}-{p.content_digest}",
        subject_ref=f"{'equity' if equity else 'index'}:{p.object_id}",
        target_scope_key=p.object_id, trade_date=p.analysis_date,
        cutoff_at=p.cutoff_at, read_semantics="CURRENT_READ",
        contract_version=CONTRACT_VERSION_V2, rule_version=CONTRACT_VERSION_V2,
        digest_schema_version=DIGEST_SCHEMA_VERSION_V2,
        content_digest=p.content_digest,
        artifact_status=ArtifactStatus(p.composite_status.value),
        digest_publish_eligibility=PublishEligibility(p.digest_publish_eligibility.value),
        payload_envelope=p, evidence_refs=m03_evidence_refs(p),
        upstream_pinned_refs=(), handover_edges=(),
        scope_version=(p.rc03_1.factual_metrics.relative_strength.cross_section_digest
                       if equity else None),
        parameter_version=PARAMETER_VERSION_V2,
        limitations_and_open_disclosures=m03_limitations(p))


def m03_attribution_problems(req: ArtifactSaveRequest, p: Any,
                             verified: str) -> list[tuple[str, str]]:
    """Closed M03 attribution for the exact v2 verifier route."""
    out: list[tuple[str, str]] = []
    def check(field, got, want):
        if got != want:
            out.append((field, f"{field}={got!r} != {want!r}"))
    equity = p.object_type is ObjectType.EQUITY
    spec = M03_SAMPLES.get(p.analysis_date)
    if spec is None:
        out.append(("trade_date",
                    f"{p.analysis_date!r} outside closed M03 sample set "
                    f"{sorted(d.isoformat() for d in M03_SAMPLES)}"))
    else:
        check("sample_cutoff_at", p.cutoff_at, spec.cutoff_at)
        check("context.trade_date", req.context.trade_date, spec.trade_date)
        check("context.cutoff_at", req.context.cutoff_at, spec.cutoff_at)
        check("context.purpose", req.context.purpose, spec.purpose)
    check("artifact_kind", req.artifact_kind, M03_ARTIFACT_KIND)
    check("subject_ref", req.subject_ref,
          f"{'equity' if equity else 'index'}:{p.object_id}")
    check("target_scope_key", req.target_scope_key, p.object_id)
    check("contract_version", req.contract_version, CONTRACT_VERSION_V2)
    check("rule_version", req.rule_version, CONTRACT_VERSION_V2)
    check("payload.contract_version", p.contract_version, CONTRACT_VERSION_V2)
    check("payload.parameter_version", p.parameter_version, PARAMETER_VERSION_V2)
    check("parameter_version", req.parameter_version, PARAMETER_VERSION_V2)
    check("digest_schema_version", req.digest_schema_version, DIGEST_SCHEMA_VERSION_V2)
    check("payload.digest_schema_version", p.digest_schema_version, DIGEST_SCHEMA_VERSION_V2)
    check("trade_date", req.trade_date, p.analysis_date)
    check("cutoff_at", req.cutoff_at, p.cutoff_at)
    check("read_semantics", req.read_semantics, "CURRENT_READ")
    check("payload.read_semantics", p.provenance.read_semantics, "CURRENT_READ")
    if p.provenance.strict_pit is not False:
        out.append(("provenance.strict_pit", "strict_pit must be False"))
    check("artifact_status", req.artifact_status.value, p.composite_status.value)
    check("digest_publish_eligibility", req.digest_publish_eligibility.value,
          p.digest_publish_eligibility.value)
    check("payload.publish_eligibility", p.publish_eligibility.value,
          p.digest_publish_eligibility.value)
    check("natural_version_key", req.natural_version_key,
          f"m03-{p.analysis_date:%Y%m%d}-{p.object_id}-{verified}")
    check("upstream_pinned_refs", tuple(req.upstream_pinned_refs), ())
    check("handover_edges", tuple(req.handover_edges), ())
    check("parent_version_ref", req.parent_version_ref, None)
    check("scope_version", req.scope_version,
          p.rc03_1.factual_metrics.relative_strength.cross_section_digest
          if equity else None)
    check("exchange", p.exchange, "SSE")
    if equity and not _SSE.fullmatch(p.object_id):
        out.append(("object_id", "equity must be SSE ^[0-9]{6}.SH$"))
    if not equity and (p.object_type is not ObjectType.MARKET_INDEX
                       or p.object_id != "1:000001"):
        out.append(("object_id", "index must be MARKET_INDEX 1:000001"))
    if p.digest_publish_eligibility is M03PublishEligibility.WITHHELD \
            and p.result_usage is not ResultUsage.AUDIT_RECORD_ONLY:
        out.append(("result_usage", "WITHHELD must be AUDIT_RECORD_ONLY"))
    if spec is not None:
        check("evidence_refs", tuple(req.evidence_refs), m03_evidence_refs(p))
        check("limitations_and_open_disclosures",
              tuple(req.limitations_and_open_disclosures), m03_limitations(p))
    return out


def save_stage5a_m03(service, computation: Stage5aM03Computation, *,
                     run_id: str, correlation_id: str,
                     spec: M03SampleSpec = STAGE5A_M03_SPEC) -> list[dict[str, Any]]:
    spec = _closed_spec(spec)
    if any(r.analysis_date != spec.trade_date for r in computation.results):
        raise ValueError("M03 computation results do not match the sample spec date")
    context = m03_context(run_id=run_id, correlation_id=correlation_id, spec=spec)
    out = []
    for p in computation.results:
        receipt, readback, diags = save_and_readback(
            service, m03_save_request(p, context))
        out.append({
            "object_id": p.object_id, "content_digest": p.content_digest,
            "composite_status": p.composite_status.value,
            "digest_publish_eligibility": p.digest_publish_eligibility.value,
            "save_status": receipt.save_status.value,
            "pinned_version_ref": receipt.pinned_version_ref,
            "readback": readback is not None and not diags,
            "diagnostics": [f"{d.code}:{d.message}" for d in diags]})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window-start", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--run-id", default="stage5a-m03-compute")
    ap.add_argument("--schema", default=None,
                    help="explicit isolated schema to save into; omitted = compute only")
    args = ap.parse_args()
    m01 = PostgresM01Adapter(psycopg2_connection_factory(SOURCE_DSN),
                             allowed_all_purposes={PURPOSE})
    comp = compute_stage5a_m03(m01, window_start=date.fromisoformat(args.window_start))
    report: dict[str, Any] = {"summary": dict(comp.summary), "saved": None,
                              "sample_digests": {r.object_id: r.content_digest
                                                 for r in comp.results[:3]},
                              "index_digest": comp.results[-1].content_digest}
    if args.schema:
        # Formal entry is fixed: 2026-12-03 anchor date/cutoff and
        # CURRENT_READ come from compute_stage5a_m03 defaults, the
        # window start is required with no default, the dual source is
        # explicit inside the computation, and saving is allowed only
        # into the isolated internal schema or an own test probe schema.
        if args.schema != "e2e_20261203_internal" and not \
                args.schema.startswith("e2e_stage5a_test"):
            raise ValueError("schema must be e2e_20261203_internal or "
                             "e2e_stage5a_test*; public is forbidden")
        from engines.support_engine.m12_collaboration import M12Service
        from source_adapters.market.m12_postgres import (
            DEFAULT_PGPASSFILE, STAGE1_SHAPE, bootstrap_m12)
        repo = bootstrap_m12(schema=args.schema, shape=STAGE1_SHAPE,
                             pgpassfile=DEFAULT_PGPASSFILE, **M12_CONNECT_PARAMS)
        report["saved"] = save_stage5a_m03(
            M12Service(repo), comp, run_id=args.run_id, correlation_id=args.run_id)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                            default=str), encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
