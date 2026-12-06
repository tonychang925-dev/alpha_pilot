"""Pure M02 Full Market Environment Analysis engine (Frozen Contract v0.3, PR #16 60a14ed).

Zero SQL, zero direct database connections, zero ATA/Gateway dependencies,
zero fallback/mock logic, and zero M03 DTO / M12 internal protocol assumptions.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
import json
import re
from typing import Any, Sequence

from core.contracts.m01 import (
    AvailabilityStatus,
    Diagnostic,
    ReadResult,
    Scope,
    indicator_availability,
)
from core.contracts.m02 import (
    ALLOWED_INPUT_SNAPSHOT_CAPABILITY_IDS,
    CORE_GATE_CAPABILITY_IDS,
    DIGEST_SCHEMA_VERSION,
    F01_FIELD_ORDER,
    M01_CONTRACT_VERSION,
    PHASE1A_STANDARD_DEFERRED_GAPS,
    CapabilityStatusEntry,
    CompositeStatus,
    DeferredGapRecord,
    E01IndexSubResult,
    E02BreadthSubResult,
    E05LossEffectSubResult,
    E08CapitalSubResult,
    ExtReferenceSubResult,
    FieldStatus,
    FrameworkAuditRecord,
    GateCategory,
    HandoverReceipt,
    IndexFieldRecord,
    InputQuality,
    InputSourceProvenance,
    M01ReadPort,
    M03DeferredRef,
    M12HandoverPort,
    MarketEnvironmentComposite,
    MarketEnvironmentRequest,
    MarketEnvironmentRunOutput,
    MarketScopeEvidence,
    ProvenanceRecord,
    PublishEligibility,
    ResultUsage,
    SaveStatus,
    SubResultStatus,
    SynthesisDecision,
)
from engines.market_state_engine.m01_facts import compute_breadth, tushare_large_net
from source_adapters.market.m01_postgres import (
    CalendarRow,
    EquityDailyRow,
    IndexDailyRow,
    MoneyflowRow,
)

_EQUITY_ID_RE = re.compile(r"^[0-9]{6}\.(?:SZ|SH|BJ)$")
_INDEX_ID_RE = re.compile(r"^[^:]+:[^:]+$")
_FORBIDDEN_SCOPE_SOURCES = frozenset({"RETURNED_ROWS", "OBSERVED_ROWS"})
_F01_FIELD_INDEX = {name: idx for idx, name in enumerate(F01_FIELD_ORDER)}

_SEVERITY_ORDER: dict[SubResultStatus, int] = {
    SubResultStatus.COMPLETE: 1,
    SubResultStatus.PARTIAL: 2,
    SubResultStatus.NOT_EVALUABLE: 3,
    SubResultStatus.UNKNOWN: 4,
    SubResultStatus.BLOCKED: 5,
    SubResultStatus.FAILED: 6,
}

_UNAVAILABLE_STATUSES = frozenset(
    {
        SubResultStatus.FAILED,
        SubResultStatus.BLOCKED,
        SubResultStatus.UNKNOWN,
        SubResultStatus.NOT_EVALUABLE,
    }
)


def _is_valid_aware_datetime(value: object) -> bool:
    if not isinstance(value, datetime):
        return False
    if value.tzinfo is None:
        return False
    return value.tzinfo.utcoffset(value) is not None


def _to_utc_iso(dt: datetime) -> str:
    if not _is_valid_aware_datetime(dt):
        raise ValueError("datetime must be timezone-aware with valid utcoffset")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def normalize_decimal(d: Decimal) -> str:
    """Context-independent canonical Decimal string expansion (Contract §4.5 MN-02)."""

    if not isinstance(d, Decimal) or not d.is_finite():
        raise ValueError(f"expected finite Decimal, got {d!r}")
    sign, digits, exponent = d.as_tuple()
    digit_str = "".join(str(x) for x in digits).lstrip("0")
    if digit_str == "":
        return "0"
    if isinstance(exponent, int) and exponent >= 0:
        mag = digit_str + ("0" * exponent)
    else:
        assert isinstance(exponent, int)
        scale = -exponent
        if len(digit_str) > scale:
            int_part = digit_str[:-scale]
            frac_part = digit_str[-scale:].rstrip("0")
        else:
            int_part = "0"
            frac_part = ("0" * (scale - len(digit_str)) + digit_str).rstrip("0")
        mag = f"{int_part}.{frac_part}" if frac_part else int_part
    return f"-{mag}" if sign == 1 else mag


def _normalize_key_value(value: object) -> Any:
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, Decimal):
        return normalize_decimal(value)
    if isinstance(value, datetime):
        return _to_utc_iso(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (tuple, list)):
        return [_normalize_key_value(item) for item in value]
    if hasattr(value, "value") and isinstance(value.value, str):
        return value.value
    return str(value)


def _serialize_diagnostics(diagnostics: Sequence[Diagnostic]) -> list[dict[str, Any]]:
    items: list[tuple[tuple[str, str, str, str], dict[str, Any]]] = []
    for diag in diagnostics:
        norm_key = _normalize_key_value(diag.key) if diag.key is not None else None
        key_sort = json.dumps(norm_key, ensure_ascii=False, separators=(",", ":"))
        sort_key = (diag.code, diag.field or "", key_sort, diag.message)
        items.append(
            (
                sort_key,
                {
                    "code": diag.code,
                    "field": diag.field,
                    "key": norm_key,
                    "message": diag.message,
                },
            )
        )
    items.sort(key=lambda pair: pair[0])
    return [pair[1] for pair in items]


def _serialize_input_source(src: InputSourceProvenance) -> dict[str, Any]:
    return {
        "available_at_max": _to_utc_iso(src.available_at_max)
        if src.available_at_max is not None
        else None,
        "available_at_min": _to_utc_iso(src.available_at_min)
        if src.available_at_min is not None
        else None,
        "capability_id": src.capability_id,
        "input_quality": src.input_quality.value,
        "input_snapshot_ref": src.input_snapshot_ref,
        "provenance_limitation": src.provenance_limitation,
        "read_semantics": src.read_semantics,
        "row_count": src.row_count,
        "source": src.source,
        "source_versions": sorted(set(src.source_versions)),
    }


def canonical_digest_preimage(composite: MarketEnvironmentComposite) -> bytes:
    """Build exact UTF-8 canonical JSON preimage for M02-DIGEST-v2 (Contract §4.5)."""

    f01_sorted = sorted(
        composite.e01.f01_fields,
        key=lambda f: (f.index_id, _F01_FIELD_INDEX[f.field_name]),
    )
    e01_dict = {
        "diagnostics": _serialize_diagnostics(composite.e01.diagnostics),
        "f01_fields": [
            {
                "field_name": f.field_name,
                "index_id": f.index_id,
                "reason": f.reason,
                "status": f.status.value,
                "unit": f.unit,
                "value": normalize_decimal(f.value) if f.value is not None else None,
            }
            for f in f01_sorted
        ],
        "input_quality": composite.e01.input_quality.value,
        "ma20_status": composite.e01.ma20_status.value,
        "status": composite.e01.status.value,
    }
    e02_dict = {
        "advance_count": composite.e02.advance_count,
        "advance_ratio": normalize_decimal(composite.e02.advance_ratio)
        if composite.e02.advance_ratio is not None
        else None,
        "coverage": normalize_decimal(composite.e02.coverage)
        if composite.e02.coverage is not None
        else None,
        "decline_count": composite.e02.decline_count,
        "diagnostics": _serialize_diagnostics(composite.e02.diagnostics),
        "flat_count": composite.e02.flat_count,
        "input_quality": composite.e02.input_quality.value,
        "known_count": composite.e02.known_count,
        "scope_complete": composite.e02.scope_complete,
        "status": composite.e02.status.value,
        "total_count": composite.e02.total_count,
        "unknown_count": composite.e02.unknown_count,
    }
    e05_dict = {
        "big_loss_count": composite.e05.big_loss_count,
        "big_loss_threshold_pct": normalize_decimal(composite.e05.big_loss_threshold_pct),
        "coverage": normalize_decimal(composite.e05.coverage)
        if composite.e05.coverage is not None
        else None,
        "diagnostics": _serialize_diagnostics(composite.e05.diagnostics),
        "input_quality": composite.e05.input_quality.value,
        "known_count": composite.e05.known_count,
        "loss_effect_ratio": normalize_decimal(composite.e05.loss_effect_ratio)
        if composite.e05.loss_effect_ratio is not None
        else None,
        "loss_effect_ratio_status": composite.e05.loss_effect_ratio_status.value,
        "scope_complete": composite.e05.scope_complete,
        "status": composite.e05.status.value,
        "total_count": composite.e05.total_count,
    }
    e08_dict = {
        "capital_confluence_status": composite.e08.capital_confluence_status.value,
        "diagnostics": _serialize_diagnostics(composite.e08.diagnostics),
        "f10_status": composite.e08.f10_status.value,
        "index_turnover_status": composite.e08.index_turnover_status.value,
        "input_quality": composite.e08.input_quality.value,
        "scope_complete": composite.e08.scope_complete,
        "status": composite.e08.status.value,
        "stock_agg_turnover_status": composite.e08.stock_agg_turnover_status.value,
        "tushare_available_at_max": _to_utc_iso(composite.e08.tushare_available_at_max)
        if composite.e08.tushare_available_at_max is not None
        else None,
        "tushare_available_at_min": _to_utc_iso(composite.e08.tushare_available_at_min)
        if composite.e08.tushare_available_at_min is not None
        else None,
        "tushare_excluded_post_cutoff_count": composite.e08.tushare_excluded_post_cutoff_count,
        "tushare_input_snapshot_ref": composite.e08.tushare_input_snapshot_ref,
        "tushare_large_net_total_yuan": normalize_decimal(
            composite.e08.tushare_large_net_total_yuan
        )
        if composite.e08.tushare_large_net_total_yuan is not None
        else None,
        "tushare_missing_stock_count": composite.e08.tushare_missing_stock_count,
        "tushare_scope_missing_stock_count": composite.e08.tushare_scope_missing_stock_count,
        "tushare_source_versions": sorted(set(composite.e08.tushare_source_versions)),
        "tushare_valid_stock_count": composite.e08.tushare_valid_stock_count,
    }

    ext_list = []
    for ext in sorted(composite.ext_references, key=lambda x: x.capability_id):
        kpis = sorted(
            (
                (name, normalize_decimal(val) if val is not None else None)
                for name, val in ext.client_disclosable_kpis
            ),
            key=lambda pair: (pair[0], pair[1] or ""),
        )
        ext_list.append(
            {
                "capability_id": ext.capability_id,
                "client_disclosable_kpis": [[name, val] for name, val in kpis],
                "diagnostics": _serialize_diagnostics(ext.diagnostics),
                "internal_table_hidden_from_client": ext.internal_table_hidden_from_client,
                "status": ext.status.value,
            }
        )

    deferred_list = [
        {
            "business_importance": gap.business_importance,
            "capability_id": gap.capability_id,
            "disclosure_note": gap.disclosure_note,
            "phase1a_scope": gap.phase1a_scope,
            "reason_code": gap.reason_code,
            "sub_result_status": gap.sub_result_status.value,
        }
        for gap in sorted(composite.deferred_gaps, key=lambda g: g.capability_id)
    ]

    prov = composite.provenance
    prov_dict = {
        "input_qualities": [
            [k, q.value]
            for k, q in sorted(prov.input_qualities, key=lambda p: (p[0], p[1].value))
        ],
        "input_sources": [
            _serialize_input_source(s)
            for s in sorted(prov.input_sources, key=lambda s: s.capability_id)
        ],
        "live_context_present": prov.live_context_present,
        "m01_contract_version": prov.m01_contract_version,
        "m03_version": prov.m03_version,
        "scope_complete": prov.scope_complete,
        "scope_evidence_authority": prov.scope_evidence_authority,
        "scope_evidence_version": prov.scope_evidence_version,
        "strict_pit": prov.strict_pit,
    }

    preimage = {
        "composite_status": composite.composite_status.value,
        "cutoff_at": _to_utc_iso(composite.cutoff_at),
        "deferred_gaps": deferred_list,
        "diagnostics": _serialize_diagnostics(composite.diagnostics),
        "digest_publish_eligibility": composite.digest_publish_eligibility.value,
        "digest_schema_version": DIGEST_SCHEMA_VERSION,
        "e01": e01_dict,
        "e02": e02_dict,
        "e05": e05_dict,
        "e08": e08_dict,
        "ext_references": ext_list,
        "provenance": prov_dict,
        "result_usage": composite.result_usage.value,
        "rule_version": composite.rule_version,
        "trade_date": composite.trade_date.isoformat(),
    }
    return json.dumps(
        preimage,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def compute_content_digest(composite: MarketEnvironmentComposite) -> str:
    """Compute 64-char lowercase SHA-256 over canonical M02-DIGEST-v2 preimage."""

    return hashlib.sha256(canonical_digest_preimage(composite)).hexdigest()


def synthesize_status(
    entries: Sequence[CapabilityStatusEntry],
    *,
    deferred_gaps: Sequence[DeferredGapRecord] = (),
) -> SynthesisDecision:
    """Deterministic 6x6 propagation matrix with total-order precedence (Contract §3.3)."""

    seen_ids: set[str] = set()
    for entry in entries:
        if entry.capability_id in seen_ids:
            raise ValueError(f"duplicate capability_id: {entry.capability_id}")
        seen_ids.add(entry.capability_id)

    core_entries = [e for e in entries if e.gate_category is GateCategory.CORE_GATE]
    core_ids = {e.capability_id for e in core_entries}
    if core_ids != CORE_GATE_CAPABILITY_IDS:
        raise ValueError(
            f"CORE_GATE capabilities must match {sorted(CORE_GATE_CAPABILITY_IDS)}, got {sorted(core_ids)}"
        )

    non_core_entries = [
        e for e in entries if e.gate_category is GateCategory.NON_CORE_GATE
    ]

    core_agg = max(
        (e.status for e in core_entries), key=lambda s: _SEVERITY_ORDER[s]
    )
    non_core_agg = (
        max((e.status for e in non_core_entries), key=lambda s: _SEVERITY_ORDER[s])
        if non_core_entries
        else SubResultStatus.COMPLETE
    )

    all_core_unavailable = all(e.status in _UNAVAILABLE_STATUSES for e in core_entries)
    diagnostics: list[Diagnostic] = []
    if all_core_unavailable:
        key_tuple = tuple(
            (e.capability_id, e.status.value, e.reason_code or e.status.value)
            for e in sorted(core_entries, key=lambda item: item.capability_id)
        )
        diagnostics.append(
            Diagnostic(
                code="M02_ALL_CORE_UNAVAILABLE",
                message="all 4 CORE_GATE capabilities are unavailable",
                field="core_gate",
                key=key_tuple,
            )
        )

    if core_agg in _UNAVAILABLE_STATUSES:
        comp_status = CompositeStatus(core_agg.value)
        pub = PublishEligibility.WITHHELD
        usage = ResultUsage.AUDIT_RECORD_ONLY
    elif core_agg is SubResultStatus.PARTIAL:
        comp_status = CompositeStatus.PARTIAL
        pub = PublishEligibility.PUBLISHABLE_WITH_LIMITS
        usage = ResultUsage.VALID_RESEARCH
    elif non_core_agg is SubResultStatus.COMPLETE:
        comp_status = CompositeStatus.COMPLETE
        pub = (
            PublishEligibility.PUBLISHABLE_WITH_LIMITS
            if deferred_gaps
            else PublishEligibility.PUBLISHABLE
        )
        usage = ResultUsage.VALID_RESEARCH
    else:
        comp_status = CompositeStatus.PARTIAL
        pub = PublishEligibility.PUBLISHABLE_WITH_LIMITS
        usage = ResultUsage.VALID_RESEARCH

    return SynthesisDecision(
        composite_status=comp_status,
        publish_eligibility=pub,
        result_usage=usage,
        core_aggregate=core_agg,
        non_core_aggregate=non_core_agg,
        all_core_unavailable=all_core_unavailable,
        diagnostics=tuple(diagnostics),
    )


def _reject_output(
    request: MarketEnvironmentRequest,
    *,
    failure_code: str,
    message: str,
    composite_status: CompositeStatus = CompositeStatus.FAILED,
    extra_diagnostics: Sequence[Diagnostic] = (),
) -> MarketEnvironmentRunOutput:
    raw_td = (
        request.trade_date
        if isinstance(request.trade_date, date)
        and not isinstance(request.trade_date, datetime)
        else None
    )
    raw_cutoff = (
        request.cutoff_at.isoformat()
        if isinstance(request.cutoff_at, datetime)
        else str(request.cutoff_at)
    )
    audit = FrameworkAuditRecord(
        trade_date=raw_td,
        cutoff_at_raw=raw_cutoff,
        run_id=request.run_id if isinstance(request.run_id, str) else "",
        rule_version=request.rule_version
        if isinstance(request.rule_version, str)
        else "",
        composite_status=composite_status,
        publish_eligibility=PublishEligibility.WITHHELD,
        result_usage=ResultUsage.AUDIT_RECORD_ONLY,
        failure_code=failure_code,
        diagnostics=tuple(extra_diagnostics) + (Diagnostic(failure_code, message),),
    )
    return MarketEnvironmentRunOutput(
        composite=None,
        audit_record=audit,
        save_status=SaveStatus.NOT_ATTEMPTED,
        pinned_version_ref=None,
        handover_diagnostics=(),
    )


def evaluate_calendar_gate(
    request: MarketEnvironmentRequest,
    cal_result: ReadResult[CalendarRow],
) -> MarketEnvironmentRunOutput | None:
    """Pure trading-calendar admission gate.

    Returns None ONLY when read_calendar reports quality=='OK' with exactly one
    valid SSE record matching request.trade_date and is_open is True.
    All non-OK qualities, missing/conflicting/invalid records, and confirmed
    non-trading days fail-closed and preserve cal_result.diagnostics.
    """

    orig_diags = tuple(cal_result.diagnostics)
    if cal_result.quality == "FAILED":
        return _reject_output(
            request,
            failure_code="M02_CORE_SOURCE_FAILED",
            message="read_calendar returned FAILED",
            composite_status=CompositeStatus.FAILED,
            extra_diagnostics=orig_diags,
        )
    if cal_result.quality == "BLOCKED":
        return _reject_output(
            request,
            failure_code="M02_CORE_SOURCE_BLOCKED",
            message="read_calendar returned BLOCKED",
            composite_status=CompositeStatus.BLOCKED,
            extra_diagnostics=orig_diags,
        )
    if cal_result.quality != "OK":
        return _reject_output(
            request,
            failure_code="M02_CALENDAR_UNAVAILABLE",
            message=f"read_calendar returned non-OK quality={cal_result.quality!r}",
            composite_status=CompositeStatus.UNKNOWN,
            extra_diagnostics=orig_diags,
        )
    if len(cal_result.rows) == 0:
        return _reject_output(
            request,
            failure_code="M02_CALENDAR_MISSING",
            message=f"read_calendar returned 0 rows for SSE {request.trade_date.isoformat()}",
            composite_status=CompositeStatus.UNKNOWN,
            extra_diagnostics=orig_diags,
        )
    if len(cal_result.rows) > 1:
        return _reject_output(
            request,
            failure_code="M02_CALENDAR_CONFLICT",
            message=f"read_calendar returned {len(cal_result.rows)} rows for SSE {request.trade_date.isoformat()}",
            composite_status=CompositeStatus.UNKNOWN,
            extra_diagnostics=orig_diags,
        )
    row = cal_result.rows[0]
    if (
        row.exchange != "SSE"
        or isinstance(row.trade_date, datetime)
        or row.trade_date != request.trade_date
        or not isinstance(row.is_open, bool)
    ):
        return _reject_output(
            request,
            failure_code="M02_CALENDAR_INVALID_RECORD",
            message=(
                f"calendar record mismatch: exchange={row.exchange!r}, "
                f"trade_date={row.trade_date!r}, is_open={row.is_open!r}"
            ),
            composite_status=CompositeStatus.UNKNOWN,
            extra_diagnostics=orig_diags,
        )
    if row.is_open is False:
        return _reject_output(
            request,
            failure_code="M02_NON_TRADING_DAY",
            message=f"{request.trade_date.isoformat()} is not an SSE trading day",
            composite_status=CompositeStatus.NOT_EVALUABLE,
            extra_diagnostics=orig_diags,
        )
    return None


def validate_request(
    request: MarketEnvironmentRequest, *, allow_current_read: bool = False
) -> MarketEnvironmentRunOutput | None:
    """Validate C1 request invariants; return typed rejection output or None if valid."""

    if not _is_valid_aware_datetime(request.cutoff_at):
        return _reject_output(
            request,
            failure_code="M02_INVALID_CUTOFF",
            message="cutoff_at must be a timezone-aware datetime with valid utcoffset",
        )
    if request.strict_pit is False and not allow_current_read:
        return _reject_output(
            request,
            failure_code="M02_CURRENT_READ_NOT_AUTHORIZED",
            message="strict_pit=False requires explicit Phase 1A CURRENT_READ authorization",
        )
    if not isinstance(request.trade_date, date) or isinstance(
        request.trade_date, datetime
    ):
        return _reject_output(
            request,
            failure_code="M02_INVALID_REQUEST",
            message="trade_date must be a pure datetime.date",
        )
    if (
        not request.index_ids
        or len(request.index_ids) != len(set(request.index_ids))
        or any(
            not isinstance(idx, str) or not _INDEX_ID_RE.fullmatch(idx)
            for idx in request.index_ids
        )
    ):
        return _reject_output(
            request,
            failure_code="M02_INVALID_REQUEST",
            message="index_ids must be non-empty unique market:index_code identifiers",
        )
    if not isinstance(request.purpose, str) or not request.purpose.strip():
        return _reject_output(
            request,
            failure_code="M02_INVALID_REQUEST",
            message="purpose must be non-empty",
        )
    if not isinstance(request.run_id, str) or not request.run_id.strip():
        return _reject_output(
            request,
            failure_code="M02_INVALID_REQUEST",
            message="run_id must be non-empty",
        )
    if not isinstance(request.rule_version, str) or not request.rule_version.strip():
        return _reject_output(
            request,
            failure_code="M02_INVALID_REQUEST",
            message="rule_version must be non-empty",
        )
    if request.live_context is not None and not request.live_context.ref_id.strip():
        return _reject_output(
            request,
            failure_code="M02_INVALID_REQUEST",
            message="live_context.ref_id must be non-empty when provided",
        )
    if request.market_scope is not None:
        ms = request.market_scope
        auth = ms.authority_source.strip()
        if not auth or auth.upper() in _FORBIDDEN_SCOPE_SOURCES:
            return _reject_output(
                request,
                failure_code="M02_INVALID_REQUEST",
                message="market_scope.authority_source is empty or self-referential",
            )
        if len(ms.legal_scope_members) != len(set(ms.legal_scope_members)):
            return _reject_output(
                request,
                failure_code="M02_INVALID_REQUEST",
                message="market_scope.legal_scope_members must be unique",
            )
        if any(not _EQUITY_ID_RE.fullmatch(sid) for sid in ms.legal_scope_members):
            return _reject_output(
                request,
                failure_code="M02_INVALID_REQUEST",
                message="market_scope contains invalid equity identifier",
            )
        if ms.scope_complete and len(ms.legal_scope_members) == 0:
            return _reject_output(
                request,
                failure_code="M02_INVALID_REQUEST",
                message="scope_complete=True requires non-empty legal_scope_members",
            )
        if ms.evidence_version is not None and not ms.evidence_version.strip():
            return _reject_output(
                request,
                failure_code="M02_INVALID_REQUEST",
                message="market_scope.evidence_version cannot be blank",
            )
    seen_snap_caps: set[str] = set()
    for cap_id, snap_ref in request.input_snapshot_refs:
        if (
            cap_id not in ALLOWED_INPUT_SNAPSHOT_CAPABILITY_IDS
            or cap_id in seen_snap_caps
            or not isinstance(snap_ref, str)
            or not snap_ref.strip()
        ):
            return _reject_output(
                request,
                failure_code="M02_INVALID_REQUEST",
                message="invalid input_snapshot_refs entry",
            )
        seen_snap_caps.add(cap_id)
    return None


def _map_input_quality(raw_quality: str) -> InputQuality:
    try:
        return InputQuality(raw_quality)
    except ValueError:
        return InputQuality.UNKNOWN


def build_e01_sub_result(
    index_result: ReadResult[IndexDailyRow],
    *,
    index_ids: Sequence[str],
    trade_date: date,
    strict_pit: bool,
    ma20_status: FieldStatus = FieldStatus.BLOCKED,
    ma20_reason: str = "M02_M03_UNAVAILABLE",
) -> E01IndexSubResult:
    """Pure builder for E01 Index Environment with full 9-field F-01 table."""

    diagnostics: list[Diagnostic] = list(index_result.diagnostics)
    in_quality = _map_input_quality(index_result.quality)

    if in_quality is InputQuality.FAILED:
        diagnostics.append(
            Diagnostic(
                "M02_CORE_SOURCE_FAILED",
                "M01 read_index_daily failed",
                field="read_index_daily",
                key=("M02.E01.BASE", trade_date),
            )
        )
        return E01IndexSubResult(
            status=SubResultStatus.FAILED,
            input_quality=InputQuality.FAILED,
            f01_fields=(),
            ma20_status=ma20_status,
            diagnostics=tuple(diagnostics),
        )

    if in_quality is InputQuality.BLOCKED:
        return E01IndexSubResult(
            status=SubResultStatus.BLOCKED,
            input_quality=InputQuality.BLOCKED,
            f01_fields=(),
            ma20_status=ma20_status,
            diagnostics=tuple(diagnostics),
        )

    pit_unproven = strict_pit and index_result.read_semantics != "PIT"
    if pit_unproven:
        diagnostics.append(
            Diagnostic(
                "UNKNOWN_KNOWN_AT",
                "index daily rows do not prove strict PIT",
                field="read_semantics",
                key=("M02.E01.BASE", trade_date),
            )
        )
        diagnostics.append(
            Diagnostic(
                "M02_PIT_UNPROVEN",
                f"read_semantics={index_result.read_semantics!r} is not PIT",
                field="read_semantics",
                key=("M02.E01.BASE", trade_date),
            )
        )

    rows_by_id: dict[str, IndexDailyRow] = {row.index_id: row for row in index_result.rows}
    f01_fields: list[IndexFieldRecord] = []
    any_valid_ohlc = False
    all_ohlc_valid = True

    for idx_id in sorted(index_ids):
        row = rows_by_id.get(idx_id)
        for ohlc_name in ("open", "high", "low", "close"):
            raw_val = getattr(row, ohlc_name) if row is not None else None
            if (
                not pit_unproven
                and isinstance(raw_val, Decimal)
                and raw_val.is_finite()
            ):
                f01_fields.append(
                    IndexFieldRecord(
                        idx_id, ohlc_name, raw_val, "index-point", FieldStatus.VALID, None
                    )
                )
                any_valid_ohlc = True
            else:
                all_ohlc_valid = False
                f01_fields.append(
                    IndexFieldRecord(
                        idx_id,
                        ohlc_name,
                        None,
                        "index-point",
                        FieldStatus.UNKNOWN,
                        "UNKNOWN_KNOWN_AT" if pit_unproven else "MISSING_VALUE",
                    )
                )

        # B-class fields blocked in M01 81c3d3e
        f01_fields.append(
            IndexFieldRecord(
                idx_id,
                "pre_close",
                None,
                "index-point",
                FieldStatus.BLOCKED,
                "BLOCKED_UPSTREAM_DEFAULT_ZERO",
            )
        )
        f01_fields.append(
            IndexFieldRecord(
                idx_id,
                "pct_chg",
                None,
                "percent",
                FieldStatus.BLOCKED,
                "BLOCKED_UPSTREAM_DEFAULT_ZERO",
            )
        )

        vol_val = row.volume_raw if row is not None else None
        if not pit_unproven and isinstance(vol_val, Decimal) and vol_val.is_finite():
            f01_fields.append(
                IndexFieldRecord(
                    idx_id,
                    "volume_raw",
                    vol_val,
                    "UNKNOWN",
                    FieldStatus.VALID,
                    "VOLUME_UNIT_UNKNOWN",
                )
            )
        else:
            f01_fields.append(
                IndexFieldRecord(
                    idx_id,
                    "volume_raw",
                    None,
                    "UNKNOWN",
                    FieldStatus.UNKNOWN,
                    "UNKNOWN_KNOWN_AT" if pit_unproven else "MISSING_VALUE",
                )
            )

        f01_fields.append(
            IndexFieldRecord(
                idx_id,
                "amount_yuan",
                None,
                "CNY",
                FieldStatus.BLOCKED,
                "BLOCKED_NUMERIC_PROFILE",
            )
        )
        f01_fields.append(
            IndexFieldRecord(
                idx_id,
                "ma20_position",
                None,
                "UNKNOWN",
                ma20_status,
                ma20_reason,
            )
        )
        if ma20_status is FieldStatus.BLOCKED:
            diagnostics.append(
                Diagnostic(
                    "M02_M03_UNAVAILABLE",
                    "m03 unfrozen",
                    field="ma20_position",
                    key=(idx_id,),
                )
            )
        elif ma20_status is FieldStatus.FAILED:
            diagnostics.append(
                Diagnostic(
                    "M02_M03_FAILED",
                    "m03 technical enhancement failed",
                    field="ma20_position",
                    key=(idx_id,),
                )
            )

    if pit_unproven or in_quality is InputQuality.UNKNOWN or not any_valid_ohlc:
        return E01IndexSubResult(
            status=SubResultStatus.UNKNOWN,
            input_quality=InputQuality.UNKNOWN,
            f01_fields=tuple(f01_fields),
            ma20_status=ma20_status,
            diagnostics=tuple(diagnostics),
        )

    # Even when all OHLC are valid, B-class fields & MA20 are blocked/failed -> PARTIAL
    return E01IndexSubResult(
        status=SubResultStatus.PARTIAL,
        input_quality=InputQuality.PARTIAL if not all_ohlc_valid or in_quality is InputQuality.PARTIAL else InputQuality.PARTIAL,
        f01_fields=tuple(f01_fields),
        ma20_status=ma20_status,
        diagnostics=tuple(diagnostics),
    )


def build_e02_e05_sub_results(
    equity_result: ReadResult[EquityDailyRow],
    *,
    trade_date: date,
    strict_pit: bool,
    market_scope: MarketScopeEvidence | None,
    snapshot_id: str,
) -> tuple[E02BreadthSubResult, E05LossEffectSubResult]:
    """Pure shared builder calling m01_facts.compute_breadth ONCE for E02 and E05."""

    diagnostics: list[Diagnostic] = list(equity_result.diagnostics)
    in_quality = _map_input_quality(equity_result.quality)

    def _empty_pair(
        status: SubResultStatus,
        quality: InputQuality,
        scope_complete: bool,
        diags: Sequence[Diagnostic],
    ) -> tuple[E02BreadthSubResult, E05LossEffectSubResult]:
        diag_tuple = tuple(diags)
        e02 = E02BreadthSubResult(
            status=status,
            input_quality=quality,
            scope_complete=scope_complete,
            advance_count=0,
            decline_count=0,
            flat_count=0,
            known_count=0,
            unknown_count=0,
            total_count=0,
            advance_ratio=None,
            coverage=None,
            shared_breadth_snapshot_id=snapshot_id,
            diagnostics=diag_tuple,
        )
        e05 = E05LossEffectSubResult(
            status=status,
            input_quality=quality,
            scope_complete=scope_complete,
            big_loss_threshold_pct=Decimal("-5"),
            big_loss_count=0,
            known_count=0,
            total_count=0,
            coverage=None,
            shared_breadth_snapshot_id=snapshot_id,
            loss_effect_ratio=None,
            loss_effect_ratio_status=FieldStatus.BLOCKED,
            diagnostics=diag_tuple,
        )
        return e02, e05

    if in_quality is InputQuality.FAILED:
        diagnostics.append(
            Diagnostic(
                "M02_CORE_SOURCE_FAILED",
                "M01 read_equity_daily failed",
                field="read_equity_daily",
                key=("M02.E02.BREADTH", trade_date),
            )
        )
        return _empty_pair(SubResultStatus.FAILED, InputQuality.FAILED, False, diagnostics)

    if in_quality is InputQuality.BLOCKED:
        return _empty_pair(SubResultStatus.BLOCKED, InputQuality.BLOCKED, False, diagnostics)

    pit_unproven = strict_pit and (
        equity_result.read_semantics != "PIT"
        or in_quality is InputQuality.UNKNOWN
        or any(d.code == "UNKNOWN_KNOWN_AT" for d in equity_result.diagnostics)
    )
    if pit_unproven:
        diagnostics.append(
            Diagnostic(
                "M02_PIT_UNPROVEN",
                f"equity daily read_semantics={equity_result.read_semantics!r} does not prove strict PIT",
                field="read_semantics",
                key=("M02.E02.BREADTH", trade_date),
            )
        )
        return _empty_pair(SubResultStatus.UNKNOWN, InputQuality.UNKNOWN, False, diagnostics)

    if in_quality is InputQuality.UNKNOWN or not equity_result.rows:
        return _empty_pair(SubResultStatus.UNKNOWN, InputQuality.UNKNOWN, False, diagnostics)

    # Scope completeness determination (Contract §2.7)
    if market_scope is not None and market_scope.scope_complete:
        legal_members = market_scope.legal_scope_members
        scope_complete = True
    else:
        legal_members = (
            market_scope.legal_scope_members
            if market_scope is not None and market_scope.legal_scope_members
            else tuple(dict.fromkeys(row.stock_id for row in equity_result.rows))
        )
        scope_complete = False
        diagnostics.append(
            Diagnostic(
                "M02_SCOPE_COMPLETENESS_UNPROVEN",
                "authoritative complete market_scope not provided",
                field="market_scope",
                key=("M02.E02.BREADTH", trade_date),
            )
        )

    # SINGLE call to m01_facts.compute_breadth shared by E02 and E05
    breadth = compute_breadth(
        tuple((row.stock_id, row.pct_chg) for row in equity_result.rows),
        legal_scope_members=legal_members,
        scope_complete=scope_complete,
    )
    for b_diag in breadth.diagnostics:
        diagnostics.append(
            Diagnostic(b_diag.split(":", 1)[0], b_diag, field="compute_breadth")
        )

    if breadth.quality == "UNKNOWN":
        sub_status = SubResultStatus.UNKNOWN
        out_quality = InputQuality.UNKNOWN
    elif breadth.quality == "OK" and scope_complete and in_quality is InputQuality.OK:
        sub_status = SubResultStatus.COMPLETE
        out_quality = InputQuality.OK
    else:
        sub_status = SubResultStatus.PARTIAL
        out_quality = InputQuality.PARTIAL

    diag_tuple = tuple(diagnostics)
    e02 = E02BreadthSubResult(
        status=sub_status,
        input_quality=out_quality,
        scope_complete=scope_complete,
        advance_count=breadth.advance_count,
        decline_count=breadth.decline_count,
        flat_count=breadth.flat_count,
        known_count=breadth.known_count,
        unknown_count=breadth.unknown_count,
        total_count=breadth.total_count,
        advance_ratio=breadth.advance_ratio,
        coverage=breadth.coverage,
        shared_breadth_snapshot_id=snapshot_id,
        diagnostics=diag_tuple,
    )
    e05 = E05LossEffectSubResult(
        status=sub_status,
        input_quality=out_quality,
        scope_complete=scope_complete,
        big_loss_threshold_pct=Decimal("-5"),
        big_loss_count=breadth.big_loss_count,
        known_count=breadth.known_count,
        total_count=breadth.total_count,
        coverage=breadth.coverage,
        shared_breadth_snapshot_id=snapshot_id,
        loss_effect_ratio=None,
        loss_effect_ratio_status=FieldStatus.BLOCKED,
        diagnostics=diag_tuple,
    )
    return e02, e05


def build_e08_sub_result(
    moneyflow_result: ReadResult[MoneyflowRow],
    *,
    trade_date: date,
    cutoff_at_utc: datetime,
    strict_pit: bool,
    market_scope: MarketScopeEvidence | None,
    input_snapshot_ref: str | None = None,
) -> E08CapitalSubResult:
    """Pure builder for E08 Tushare independent large net flow & F10 SOURCE_RETIRED."""

    diagnostics: list[Diagnostic] = list(moneyflow_result.diagnostics)
    f10_avail = indicator_availability("FLOW.F10.NET")
    f10_status = (
        FieldStatus.SOURCE_RETIRED
        if f10_avail.status is AvailabilityStatus.SOURCE_RETIRED
        else FieldStatus.UNKNOWN
    )
    diagnostics.append(
        Diagnostic(
            "M02_F10_SOURCE_RETIRED",
            "f10 source retired",
            field="f10_status",
        )
    )

    in_quality = _map_input_quality(moneyflow_result.quality)

    def _terminal(
        status: SubResultStatus,
        quality: InputQuality,
        scope_complete: bool,
        scope_missing: int | None,
        valid_cnt: int = 0,
        missing_cnt: int = 0,
        post_cnt: int = 0,
        versions: tuple[str, ...] = (),
        avail_min: datetime | None = None,
        avail_max: datetime | None = None,
    ) -> E08CapitalSubResult:
        return E08CapitalSubResult(
            status=status,
            input_quality=quality,
            scope_complete=scope_complete,
            tushare_large_net_total_yuan=None,
            tushare_valid_stock_count=valid_cnt,
            tushare_missing_stock_count=missing_cnt,
            tushare_excluded_post_cutoff_count=post_cnt,
            tushare_scope_missing_stock_count=scope_missing,
            tushare_source_versions=versions,
            tushare_available_at_min=avail_min,
            tushare_available_at_max=avail_max,
            tushare_input_snapshot_ref=input_snapshot_ref,
            f10_status=f10_status,
            index_turnover_status=FieldStatus.BLOCKED,
            stock_agg_turnover_status=FieldStatus.BLOCKED,
            capital_confluence_status=FieldStatus.NOT_EVALUABLE,
            diagnostics=tuple(diagnostics),
        )

    if in_quality is InputQuality.FAILED:
        diagnostics.append(
            Diagnostic(
                "M02_CORE_SOURCE_FAILED",
                "M01 read_moneyflow failed",
                field="read_moneyflow",
                key=("M02.E08.TUSHARE_FLOW", trade_date),
            )
        )
        return _terminal(SubResultStatus.FAILED, InputQuality.FAILED, False, None)

    if in_quality is InputQuality.BLOCKED:
        return _terminal(SubResultStatus.BLOCKED, InputQuality.BLOCKED, False, None)

    if in_quality is InputQuality.UNKNOWN:
        return _terminal(SubResultStatus.UNKNOWN, InputQuality.UNKNOWN, False, None)

    # Duplicate stock_id key check
    stock_counts: dict[str, int] = {}
    for row in moneyflow_result.rows:
        stock_counts[row.stock_id] = stock_counts.get(row.stock_id, 0) + 1
    dup_ids = [sid for sid, cnt in sorted(stock_counts.items()) if cnt > 1]
    if dup_ids:
        for sid in dup_ids:
            diagnostics.append(
                Diagnostic(
                    "CONFLICT_DUPLICATE_KEY",
                    "duplicate stock_id in moneyflow rows",
                    field="stock_id",
                    key=(sid, trade_date),
                )
            )
        return _terminal(SubResultStatus.UNKNOWN, InputQuality.UNKNOWN, False, None)

    pit_read_unproven = strict_pit and moneyflow_result.read_semantics != "PIT"
    if pit_read_unproven:
        diagnostics.append(
            Diagnostic(
                "M02_PIT_UNPROVEN",
                f"moneyflow read_semantics={moneyflow_result.read_semantics!r} is not PIT",
                field="read_semantics",
                key=("M02.E08.TUSHARE_FLOW", trade_date),
            )
        )

    # Scope alignment (Contract §2.7)
    returned_ids = set(stock_counts.keys())
    if market_scope is not None and market_scope.scope_complete:
        legal_set = set(market_scope.legal_scope_members)
        extra_ids = sorted(returned_ids - legal_set)
        if extra_ids:
            for sid in extra_ids:
                diagnostics.append(
                    Diagnostic(
                        "EXTRA_SCOPE_MEMBER",
                        "moneyflow stock_id outside legal_scope_members",
                        field="market_scope",
                        key=(sid, trade_date),
                    )
                )
            return _terminal(SubResultStatus.UNKNOWN, InputQuality.UNKNOWN, True, 0)
        scope_complete = True
        scope_missing: int | None = len(legal_set - returned_ids)
        if scope_missing > 0:
            diagnostics.append(
                Diagnostic(
                    "M02_SCOPE_COVERAGE_INCOMPLETE",
                    f"{scope_missing} legal scope members missing from moneyflow",
                    field="market_scope",
                    key=("M02.E08.TUSHARE_FLOW", trade_date),
                )
            )
    else:
        scope_complete = False
        scope_missing = None
        diagnostics.append(
            Diagnostic(
                "M02_SCOPE_COMPLETENESS_UNPROVEN",
                "authoritative complete market_scope not provided",
                field="market_scope",
                key=("M02.E08.TUSHARE_FLOW", trade_date),
            )
        )

    # Three-stage mutually exclusive row evaluation (Contract §4.3)
    valid_values: list[Decimal] = []
    valid_cnt = 0
    missing_cnt = 0
    post_cutoff_cnt = 0
    any_missing_available_at = False
    versions_set: set[str] = set()
    avail_times: list[datetime] = []

    for row in moneyflow_result.rows:
        # Stage A: available_at & cutoff
        if not _is_valid_aware_datetime(row.available_at):
            any_missing_available_at = True
            missing_cnt += 1
            diagnostics.append(
                Diagnostic(
                    "UNKNOWN_KNOWN_AT",
                    "moneyflow row missing valid aware available_at",
                    field="available_at",
                    key=(row.stock_id, row.trade_date),
                )
            )
            continue
        assert row.available_at is not None
        avail_utc = row.available_at.astimezone(timezone.utc)
        if avail_utc > cutoff_at_utc:
            post_cutoff_cnt += 1
            diagnostics.append(
                Diagnostic(
                    "M02_POST_CUTOFF_EXCLUDED",
                    "moneyflow row available_at is after cutoff_at",
                    field="available_at",
                    key=(row.stock_id, row.trade_date),
                )
            )
            continue

        # Stage B: source_quality == "OK"
        if row.source_quality != "OK":
            missing_cnt += 1
            diagnostics.append(
                Diagnostic(
                    "MONEYFLOW_SOURCE_QUALITY_NOT_OK",
                    f"source_quality={row.source_quality!r} is not OK",
                    field="source_quality",
                    key=(row.stock_id, row.trade_date),
                )
            )
            continue

        # Stage C: NumericFact via m01_facts.tushare_large_net
        fact = tushare_large_net(
            row.buy_elg_yuan,
            row.buy_lg_yuan,
            row.sell_elg_yuan,
            row.sell_lg_yuan,
        )
        if fact.quality == "OK" and fact.value is not None and fact.value.is_finite():
            valid_values.append(fact.value)
            valid_cnt += 1
            if row.source_version and row.source_version.strip():
                versions_set.add(row.source_version.strip())
            avail_times.append(avail_utc)
        else:
            missing_cnt += 1
            diagnostics.append(
                Diagnostic(
                    fact.reason or "MONEYFLOW_COMPONENT_MISSING_OR_INVALID",
                    "tushare_large_net returned non-OK fact",
                    field="tushare_large_net",
                    key=(row.stock_id, row.trade_date),
                )
            )

    versions_tuple = tuple(sorted(versions_set))
    avail_min = min(avail_times) if avail_times else None
    avail_max = max(avail_times) if avail_times else None

    # Strict PIT failure or empty valid set
    if pit_read_unproven or (strict_pit and any_missing_available_at) or valid_cnt == 0:
        return _terminal(
            SubResultStatus.UNKNOWN,
            InputQuality.UNKNOWN,
            scope_complete,
            scope_missing,
            valid_cnt=valid_cnt,
            missing_cnt=missing_cnt,
            post_cnt=post_cutoff_cnt,
            versions=versions_tuple,
            avail_min=avail_min,
            avail_max=avail_max,
        )

    total_yuan = sum(valid_values, Decimal("0"))
    if total_yuan == 0:
        total_yuan = Decimal("0")

    is_complete = (
        in_quality is InputQuality.OK
        and scope_complete
        and scope_missing == 0
        and missing_cnt == 0
    )
    out_quality = InputQuality.OK if is_complete else InputQuality.PARTIAL
    sub_status = SubResultStatus.COMPLETE if is_complete else SubResultStatus.PARTIAL

    return E08CapitalSubResult(
        status=sub_status,
        input_quality=out_quality,
        scope_complete=scope_complete,
        tushare_large_net_total_yuan=total_yuan,
        tushare_valid_stock_count=valid_cnt,
        tushare_missing_stock_count=missing_cnt,
        tushare_excluded_post_cutoff_count=post_cutoff_cnt,
        tushare_scope_missing_stock_count=scope_missing,
        tushare_source_versions=versions_tuple,
        tushare_available_at_min=avail_min,
        tushare_available_at_max=avail_max,
        tushare_input_snapshot_ref=input_snapshot_ref,
        f10_status=f10_status,
        index_turnover_status=FieldStatus.BLOCKED,
        stock_agg_turnover_status=FieldStatus.BLOCKED,
        capital_confluence_status=FieldStatus.NOT_EVALUABLE,
        diagnostics=tuple(diagnostics),
    )


def default_ext_references() -> tuple[ExtReferenceSubResult, ...]:
    return (
        ExtReferenceSubResult(
            capability_id="M02.E06.EXT_MOMENTUM",
            status=SubResultStatus.NOT_EVALUABLE,
            client_disclosable_kpis=(),
            internal_table_hidden_from_client=True,
            diagnostics=(),
        ),
        ExtReferenceSubResult(
            capability_id="M02.E07.EXT_SENTIMENT",
            status=SubResultStatus.NOT_EVALUABLE,
            client_disclosable_kpis=(),
            internal_table_hidden_from_client=True,
            diagnostics=(),
        ),
    )


def assemble_composite(
    *,
    trade_date: date,
    cutoff_at_utc: datetime,
    run_id: str,
    rule_version: str,
    e01: E01IndexSubResult,
    e02: E02BreadthSubResult,
    e05: E05LossEffectSubResult,
    e08: E08CapitalSubResult,
    ext_references: Sequence[ExtReferenceSubResult],
    deferred_gaps: Sequence[DeferredGapRecord],
    provenance: ProvenanceRecord,
    ma20_sub_status: SubResultStatus | None = None,
    extra_diagnostics: Sequence[Diagnostic] = (),
) -> MarketEnvironmentComposite:
    """Pure C8 composite assembler computing deterministic M02-DIGEST-v2 digest."""

    effective_ma20_status = (
        ma20_sub_status
        if ma20_sub_status is not None
        else (
            SubResultStatus.FAILED
            if e01.ma20_status is FieldStatus.FAILED
            else SubResultStatus.BLOCKED
        )
    )
    entries: list[CapabilityStatusEntry] = [
        CapabilityStatusEntry(
            "M02.E01.BASE",
            GateCategory.CORE_GATE,
            e01.status,
            e01.diagnostics[0].code if e01.diagnostics else e01.status.value,
        ),
        CapabilityStatusEntry(
            "M02.E02.BREADTH",
            GateCategory.CORE_GATE,
            e02.status,
            e02.diagnostics[0].code if e02.diagnostics else e02.status.value,
        ),
        CapabilityStatusEntry(
            "M02.E05.BIG_LOSS",
            GateCategory.CORE_GATE,
            e05.status,
            e05.diagnostics[0].code if e05.diagnostics else e05.status.value,
        ),
        CapabilityStatusEntry(
            "M02.E08.TUSHARE_FLOW",
            GateCategory.CORE_GATE,
            e08.status,
            e08.diagnostics[0].code if e08.diagnostics else e08.status.value,
        ),
        CapabilityStatusEntry(
            "M02.E01.MA20",
            GateCategory.NON_CORE_GATE,
            effective_ma20_status,
            "M02_M03_FAILED"
            if effective_ma20_status is SubResultStatus.FAILED
            else "M02_M03_UNAVAILABLE",
        ),
    ]
    for ext in ext_references:
        entries.append(
            CapabilityStatusEntry(
                ext.capability_id,
                GateCategory.NON_CORE_GATE,
                ext.status,
                ext.diagnostics[0].code if ext.diagnostics else ext.status.value,
            )
        )

    decision = synthesize_status(entries, deferred_gaps=deferred_gaps)
    all_diags = tuple(decision.diagnostics) + tuple(extra_diagnostics)

    draft = MarketEnvironmentComposite(
        trade_date=trade_date,
        cutoff_at=cutoff_at_utc,
        run_id=run_id,
        rule_version=rule_version,
        content_digest="",
        composite_status=decision.composite_status,
        digest_publish_eligibility=decision.publish_eligibility,
        publish_eligibility=decision.publish_eligibility,
        result_usage=decision.result_usage,
        e01=e01,
        e02=e02,
        e05=e05,
        e08=e08,
        ext_references=tuple(ext_references),
        deferred_gaps=tuple(deferred_gaps),
        provenance=provenance,
        diagnostics=all_diags,
    )
    digest = compute_content_digest(draft)
    return replace(draft, content_digest=digest)


def apply_handover_receipt(
    composite: MarketEnvironmentComposite,
    receipt: HandoverReceipt | None,
    *,
    exception: Exception | None = None,
) -> MarketEnvironmentRunOutput:
    """Pure C9 handover verification preserving L4, digest_publish_eligibility, and content_digest."""

    if exception is not None:
        failed_comp = replace(
            composite, publish_eligibility=PublishEligibility.NOT_PUBLISHED
        )
        return MarketEnvironmentRunOutput(
            composite=failed_comp,
            audit_record=None,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    "M02_M12_SAVE_FAILED",
                    f"M12 save_core_research raised {type(exception).__name__}",
                ),
            ),
        )

    if receipt is None:
        return MarketEnvironmentRunOutput(
            composite=composite,
            audit_record=None,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            handover_diagnostics=(),
        )

    if (
        receipt.save_status is not SaveStatus.SAVED
        or receipt.pinned_version_ref is None
        or not receipt.pinned_version_ref.strip()
    ):
        failed_comp = replace(
            composite, publish_eligibility=PublishEligibility.NOT_PUBLISHED
        )
        return MarketEnvironmentRunOutput(
            composite=failed_comp,
            audit_record=None,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    "M02_M12_SAVE_FAILED",
                    receipt.error_code or "M12 save_core_research did not succeed",
                ),
            ),
        )

    if receipt.echoed_content_digest != composite.content_digest:
        failed_comp = replace(
            composite, publish_eligibility=PublishEligibility.NOT_PUBLISHED
        )
        return MarketEnvironmentRunOutput(
            composite=failed_comp,
            audit_record=None,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    "M02_PINNED_VERSION_MISMATCH",
                    "M12 echoed_content_digest does not match composite.content_digest",
                ),
            ),
        )

    return MarketEnvironmentRunOutput(
        composite=composite,
        audit_record=None,
        save_status=SaveStatus.SAVED,
        pinned_version_ref=receipt.pinned_version_ref,
        handover_diagnostics=(),
    )


def _provenance_limitation(
    *,
    has_source_versions: bool,
    has_available_at: bool,
    has_snapshot_ref: bool,
) -> str | None:
    if not has_source_versions or not has_available_at:
        return "UPSTREAM_NO_SOURCE_VERSION_OR_ROW_AVAILABLE_AT"
    if not has_snapshot_ref:
        return "UPSTREAM_NO_STABLE_INPUT_SNAPSHOT_REF"
    return None


def run_market_environment(
    request: MarketEnvironmentRequest,
    *,
    m01: M01ReadPort,
    m12: M12HandoverPort | None = None,
    m03: M03DeferredRef | None = None,
    allow_current_read: bool = False,
) -> MarketEnvironmentRunOutput:
    """Main M02 entry point (Contract v0.3 §2.1).

    Phase 1A Owner authorization (PR #16 7455908713 / 7455991956):
    pass strict_pit=False and allow_current_read=True for the restricted
    CURRENT_READ path; default strict_pit=True enforces Contract §2.6.
    """

    del m03  # M03 unfrozen in Phase 1A: never invoke methods or assume fields.

    rejected = validate_request(request, allow_current_read=allow_current_read)
    if rejected is not None:
        return rejected

    try:
        cutoff_at_utc = request.cutoff_at.astimezone(timezone.utc)
        snap_map = dict(request.input_snapshot_refs)

        # Calendar gate
        try:
            cal_result = m01.read_calendar(
                exchange="SSE",
                start_date=request.trade_date,
                end_date=request.trade_date,
                purpose=request.purpose,
            )
        except Exception as exc:
            return _reject_output(
                request,
                failure_code="M02_CORE_SOURCE_FAILED",
                message=f"read_calendar raised {type(exc).__name__}",
            )

        cal_rejected = evaluate_calendar_gate(request, cal_result)
        if cal_rejected is not None:
            return cal_rejected

        # C2: Upstream reads via M01ReadPort
        try:
            index_result = m01.read_index_daily(
                start_date=request.trade_date,
                end_date=request.trade_date,
                scope=Scope.ids(*request.index_ids),
                purpose=request.purpose,
            )
        except Exception as exc:
            index_result = ReadResult(
                (),
                "FAILED",
                "index_daily_kline:akshare",
                Scope.ids(*request.index_ids),
                diagnostics=(Diagnostic("FAILED_SOURCE", type(exc).__name__),),
            )

        try:
            equity_result = m01.read_equity_daily(
                start_date=request.trade_date,
                end_date=request.trade_date,
                scope=Scope.all(),
                purpose=request.purpose,
                strict_pit=request.strict_pit,
            )
        except Exception as exc:
            equity_result = ReadResult(
                (),
                "FAILED",
                "stock_daily_snapshot:tushare",
                Scope.all(),
                diagnostics=(Diagnostic("FAILED_SOURCE", type(exc).__name__),),
            )

        try:
            moneyflow_result = m01.read_moneyflow(
                start_date=request.trade_date,
                end_date=request.trade_date,
                scope=Scope.all(),
                purpose=request.purpose,
            )
        except Exception as exc:
            moneyflow_result = ReadResult(
                (),
                "FAILED",
                "stock_fund_flow_daily:tushare/moneyflow/order_size_flow",
                Scope.all(),
                diagnostics=(Diagnostic("FAILED_SOURCE", type(exc).__name__),),
            )

        # C3-C7: Sub-results
        e01 = build_e01_sub_result(
            index_result,
            index_ids=request.index_ids,
            trade_date=request.trade_date,
            strict_pit=request.strict_pit,
        )
        shared_snap_id = f"breadth:{request.run_id}:{request.trade_date.isoformat()}"
        e02, e05 = build_e02_e05_sub_results(
            equity_result,
            trade_date=request.trade_date,
            strict_pit=request.strict_pit,
            market_scope=request.market_scope,
            snapshot_id=shared_snap_id,
        )
        e08 = build_e08_sub_result(
            moneyflow_result,
            trade_date=request.trade_date,
            cutoff_at_utc=cutoff_at_utc,
            strict_pit=request.strict_pit,
            market_scope=request.market_scope,
            input_snapshot_ref=snap_map.get("M02.E08.TUSHARE_FLOW"),
        )
        ext_refs = default_ext_references()

        # AP-R49 input provenance (real upstream metadata only; never fabricate)
        cal_snap = snap_map.get("M02.CALENDAR")
        idx_snap = snap_map.get("M02.E01.BASE")
        eq_snap = snap_map.get("M02.E02.BREADTH")
        e05_snap = snap_map.get("M02.E05.BIG_LOSS") or eq_snap
        mf_snap = snap_map.get("M02.E08.TUSHARE_FLOW")

        input_sources = (
            InputSourceProvenance(
                capability_id="M02.CALENDAR",
                source=cal_result.source,
                read_semantics=cal_result.read_semantics,
                input_quality=_map_input_quality(cal_result.quality),
                row_count=len(cal_result.rows),
                source_versions=(),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=cal_snap,
                provenance_limitation=_provenance_limitation(
                    has_source_versions=False,
                    has_available_at=False,
                    has_snapshot_ref=cal_snap is not None,
                ),
            ),
            InputSourceProvenance(
                capability_id="M02.E01.BASE",
                source=index_result.source,
                read_semantics=index_result.read_semantics,
                input_quality=e01.input_quality,
                row_count=len(index_result.rows),
                source_versions=(),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=idx_snap,
                provenance_limitation=_provenance_limitation(
                    has_source_versions=False,
                    has_available_at=False,
                    has_snapshot_ref=idx_snap is not None,
                ),
            ),
            InputSourceProvenance(
                capability_id="M02.E02.BREADTH",
                source=equity_result.source,
                read_semantics=equity_result.read_semantics,
                input_quality=e02.input_quality,
                row_count=len(equity_result.rows),
                source_versions=(),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=eq_snap,
                provenance_limitation=_provenance_limitation(
                    has_source_versions=False,
                    has_available_at=False,
                    has_snapshot_ref=eq_snap is not None,
                ),
            ),
            InputSourceProvenance(
                capability_id="M02.E05.BIG_LOSS",
                source=equity_result.source,
                read_semantics=equity_result.read_semantics,
                input_quality=e05.input_quality,
                row_count=len(equity_result.rows),
                source_versions=(),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=e05_snap,
                provenance_limitation=_provenance_limitation(
                    has_source_versions=False,
                    has_available_at=False,
                    has_snapshot_ref=e05_snap is not None,
                ),
            ),
            InputSourceProvenance(
                capability_id="M02.E08.TUSHARE_FLOW",
                source=moneyflow_result.source,
                read_semantics=moneyflow_result.read_semantics,
                input_quality=e08.input_quality,
                row_count=len(moneyflow_result.rows),
                source_versions=e08.tushare_source_versions,
                available_at_min=e08.tushare_available_at_min,
                available_at_max=e08.tushare_available_at_max,
                input_snapshot_ref=mf_snap,
                provenance_limitation=_provenance_limitation(
                    has_source_versions=bool(e08.tushare_source_versions),
                    has_available_at=(
                        e08.tushare_available_at_min is not None
                        and e08.tushare_available_at_max is not None
                    ),
                    has_snapshot_ref=mf_snap is not None,
                ),
            ),
        )

        provenance = ProvenanceRecord(
            m01_contract_version=M01_CONTRACT_VERSION,
            m03_version=None,
            strict_pit=request.strict_pit,
            live_context_present=request.live_context is not None,
            scope_complete=e02.scope_complete and e05.scope_complete and e08.scope_complete,
            scope_evidence_authority=(
                request.market_scope.authority_source
                if request.market_scope is not None
                else None
            ),
            scope_evidence_version=(
                request.market_scope.evidence_version
                if request.market_scope is not None
                else None
            ),
            input_qualities=(
                ("M02.E01.BASE", e01.input_quality),
                ("M02.E02.BREADTH", e02.input_quality),
                ("M02.E05.BIG_LOSS", e05.input_quality),
                ("M02.E08.TUSHARE_FLOW", e08.input_quality),
            ),
            input_sources=input_sources,
        )

        composite = assemble_composite(
            trade_date=request.trade_date,
            cutoff_at_utc=cutoff_at_utc,
            run_id=request.run_id,
            rule_version=request.rule_version,
            e01=e01,
            e02=e02,
            e05=e05,
            e08=e08,
            ext_references=ext_refs,
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
            provenance=provenance,
        )
    except Exception as exc:
        return _reject_output(
            request,
            failure_code="M02_FRAMEWORK_EXCEPTION",
            message=f"framework error: {type(exc).__name__}",
        )

    if m12 is None:
        return apply_handover_receipt(composite, None)

    try:
        receipt = m12.save_core_research(
            composite, run_id=request.run_id, cutoff_at=composite.cutoff_at
        )
    except Exception as exc:
        return apply_handover_receipt(composite, None, exception=exc)

    return apply_handover_receipt(composite, receipt)
