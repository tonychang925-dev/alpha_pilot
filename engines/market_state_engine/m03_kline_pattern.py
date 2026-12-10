"""Pure M03 K-line Technical Pattern Analysis engine (Contract v0.1.6, RC-03).

Zero SQL, zero direct database connections, zero ATA/Gateway dependencies,
zero fallback/mock/stub logic, zero M01/M02 modifications, and zero M12 internal schemas.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import decimal
from decimal import Decimal
import hashlib
import json
import re
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Diagnostic, ReadResult, Scope
from core.contracts.m03 import (
    ALLOWED_INPUT_SNAPSHOT_CAPABILITY_IDS,
    APPROVED_SSE_INDEX_IDENTITIES,
    CAPABILITY_RC03_1,
    CAPABILITY_RC03_2,
    DIGEST_SCHEMA_VERSION,
    INPUT_CAP_CALENDAR,
    INPUT_CAP_EQUITY_ADJ_FACTOR,
    INPUT_CAP_EQUITY_BASIC,
    INPUT_CAP_EQUITY_DAILY,
    INPUT_CAP_INDEX_DAILY,
    M01_CONTRACT_VERSION,
    PHASE1A_STANDARD_DEFERRED_GAPS,
    REQUIRED_CORE_CAPABILITY_IDS,
    REQUIRED_DEFERRED_CAPABILITY_IDS,
    CapabilityStatusEntry,
    CompletenessEvidence,
    CompositeStatus,
    DeferredGapRecord,
    FieldStatus,
    GateCategory,
    HandoverReceipt,
    InputQuality,
    M03AnalysisRequest,
    M03BatchRunOutput,
    M03FrameworkAuditRecord,
    M03InputSourceProvenance,
    M03M01ReadPort,
    M03M12HandoverPort,
    M03ObjectInputBundle,
    M03ObjectResult,
    M03ObjectRunOutput,
    M03ParameterSet,
    M03ProvenanceRecord,
    M03TargetSpec,
    MetricValue,
    ObjectType,
    ObjectWindowCheck,
    PublishEligibility,
    RC031FactualMetrics,
    RC031MaTrendSubResult,
    RC032FactualMetrics,
    RC032VolumePriceSubResult,
    ResultUsage,
    SaveStatus,
    SemanticAssessment,
    SubResultStatus,
    SynthesisDecision,
)
from engines.market_state_engine.m01_facts import qfq_price
from source_adapters.market.m01_postgres import (
    AdjustmentFactorRow,
    CalendarRow,
    EquityBasicRow,
    EquityDailyRow,
    IndexDailyRow,
)

_SSE_EQUITY_ID_RE = re.compile(r"^[0-9]{6}\.SH$")
_INDEX_ID_RE = re.compile(r"^([^:]+):([^:]+)$")

# Contract §2.3.1: explicit Decimal context independent of runtime default
_M03_DECIMAL_CONTEXT = decimal.Context(prec=28, rounding=decimal.ROUND_HALF_EVEN)
_QUANT_8 = Decimal("0.00000001")

_SUB_SEVERITY_ORDER: dict[SubResultStatus, int] = {
    SubResultStatus.COMPLETE: 1,
    SubResultStatus.PARTIAL: 2,
    SubResultStatus.NOT_EVALUABLE: 3,
    SubResultStatus.UNKNOWN: 4,
    SubResultStatus.BLOCKED: 5,
    SubResultStatus.FAILED: 6,
}

_FIELD_SEVERITY_ORDER: dict[FieldStatus, int] = {
    FieldStatus.VALID: 1,
    FieldStatus.NOT_EVALUABLE: 3,
    FieldStatus.UNKNOWN: 4,
    FieldStatus.BLOCKED: 5,
    FieldStatus.FAILED: 6,
}

_INPUT_QUALITY_TO_SUB: dict[InputQuality, SubResultStatus] = {
    InputQuality.OK: SubResultStatus.COMPLETE,
    InputQuality.PARTIAL: SubResultStatus.PARTIAL,
    InputQuality.NOT_EVALUABLE: SubResultStatus.NOT_EVALUABLE,
    InputQuality.UNKNOWN: SubResultStatus.UNKNOWN,
    InputQuality.BLOCKED: SubResultStatus.BLOCKED,
    InputQuality.FAILED: SubResultStatus.FAILED,
}

_UNAVAILABLE_SUB_STATUSES = frozenset(
    {
        SubResultStatus.FAILED,
        SubResultStatus.BLOCKED,
        SubResultStatus.UNKNOWN,
        SubResultStatus.NOT_EVALUABLE,
    }
)

_UNAVAILABLE_FIELD_STATUSES = frozenset(
    {
        FieldStatus.FAILED,
        FieldStatus.BLOCKED,
        FieldStatus.UNKNOWN,
        FieldStatus.NOT_EVALUABLE,
    }
)

_CALENDAR_CONFLICT_CODES = frozenset(
    {
        "CONFLICT_PREVIOUS_OPEN",
        "INVALID_CALENDAR_STATE",
        "CONFLICT_DUPLICATE_KEY",
    }
)

_UPSTREAM_PROVENANCE_NOTE = "UPSTREAM_NO_SOURCE_VERSION_OR_KNOWN_AT"


# ---------------------------------------------------------------------------
# Deterministic Decimal & Timestamp Utilities (Contract §2.3.1 & §4.2)
# ---------------------------------------------------------------------------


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


def _is_pure_date(value: object) -> bool:
    return isinstance(value, date) and not isinstance(value, datetime)


def _finite_decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    try:
        dec = Decimal(str(value))
    except (decimal.InvalidOperation, ValueError):
        return None
    return dec if dec.is_finite() else None


def quantize_derived(value: Decimal) -> Decimal:
    """Quantize derived metric to 8 decimal places under explicit prec=28 ROUND_HALF_EVEN."""

    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"expected finite Decimal, got {value!r}")
    with decimal.localcontext(_M03_DECIMAL_CONTEXT):
        return value.quantize(_QUANT_8, rounding=decimal.ROUND_HALF_EVEN)


def normalize_decimal(d: Decimal) -> str:
    """Context-independent canonical Decimal fixed-point expansion (Contract §4.2(1)).

    Never calls Decimal.normalize(); expands via Decimal.as_tuple() to eliminate
    scientific notation, strip leading integer zeros and trailing fractional zeros,
    and normalize -0 to '0'.
    """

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


def compute_sma(series: Sequence[Decimal], period: int) -> Decimal:
    """Compute SMA over the last `period` values using prec=28 intermediate precision."""

    if period <= 0:
        raise ValueError("SMA period must be positive")
    if len(series) < period:
        raise ValueError("insufficient series length for SMA")
    window = series[-period:]
    with decimal.localcontext(_M03_DECIMAL_CONTEXT):
        total = Decimal("0")
        for item in window:
            if not isinstance(item, Decimal) or not item.is_finite():
                raise ValueError(f"non-finite value in SMA series: {item!r}")
            total += item
        mean = total / Decimal(period)
        return mean.quantize(_QUANT_8, rounding=decimal.ROUND_HALF_EVEN)


def compute_qfq_series(
    raw_closes_by_date: Mapping[date, Decimal | None],
    factors_by_date: Mapping[date, Decimal | None],
    *,
    open_trading_dates: Sequence[date],
    anchor_date: date,
) -> tuple[dict[date, Decimal] | None, str | None]:
    """Compute unquantized prec=28 QFQ@T close series using M01 DF-06a qfq_price().

    Never substitutes unadjusted raw prices when any factor is missing or non-positive.
    If an equity only has trailing history (e.g. newly listed stock, Design M03-S06)
    where both raw close and factor are absent on earlier pre-listing dates, only the
    contiguous trailing dates ending on anchor_date are computed; any day that has a
    raw close without a valid positive factor, or any non-positive factor anywhere,
    fails closed with M01's adjustment failure code.
    """

    if anchor_date not in factors_by_date or factors_by_date[anchor_date] is None:
        return None, "ADJUSTMENT_INPUT_MISSING_OR_INVALID"
    anchor_factor = _finite_decimal(factors_by_date[anchor_date])
    if anchor_factor is None:
        return None, "ADJUSTMENT_INPUT_MISSING_OR_INVALID"
    if anchor_factor <= 0:
        return None, "ADJUSTMENT_FACTOR_NOT_POSITIVE"

    # Reject any non-positive factor anywhere in the window or any traded day missing factor
    for trade_date in open_trading_dates:
        f_val = factors_by_date.get(trade_date)
        if f_val is not None:
            dec_f = _finite_decimal(f_val)
            if dec_f is None:
                return None, "ADJUSTMENT_INPUT_MISSING_OR_INVALID"
            if dec_f <= 0:
                return None, "ADJUSTMENT_FACTOR_NOT_POSITIVE"
        elif raw_closes_by_date.get(trade_date) is not None:
            return None, "ADJUSTMENT_INPUT_MISSING_OR_INVALID"

    # Compute contiguous trailing dates ending at anchor_date
    trailing_dates: list[date] = []
    for trade_date in reversed(open_trading_dates):
        if (
            raw_closes_by_date.get(trade_date) is None
            or factors_by_date.get(trade_date) is None
        ):
            break
        trailing_dates.append(trade_date)
    trailing_dates.reverse()

    if not trailing_dates or trailing_dates[-1] != anchor_date:
        return None, "ADJUSTMENT_INPUT_MISSING_OR_INVALID"

    qfq_by_date: dict[date, Decimal] = {}
    with decimal.localcontext(_M03_DECIMAL_CONTEXT):
        for trade_date in trailing_dates:
            raw_close = raw_closes_by_date.get(trade_date)
            factor_on_day = factors_by_date.get(trade_date)
            fact = qfq_price(raw_close, factor_on_day, anchor_factor)
            if fact.value is None or fact.quality != "CURRENT_READ":
                return None, fact.reason or "ADJUSTMENT_INPUT_MISSING_OR_INVALID"
            qfq_by_date[trade_date] = fact.value
    return qfq_by_date, None


def compute_index_adjacent_return(
    prev_close: Decimal | None,
    curr_close: Decimal | None,
) -> MetricValue[Decimal]:
    """Compute market index k=1 adjacent trading day return (Contract §2.3(2) R-20)."""

    prev = _finite_decimal(prev_close)
    curr = _finite_decimal(curr_close)
    if prev is None or curr is None or prev <= 0:
        return MetricValue(
            value=None,
            status=FieldStatus.UNKNOWN,
            reason="ZERO_OR_MISSING_DENOMINATOR",
            unit="ratio",
        )
    with decimal.localcontext(_M03_DECIMAL_CONTEXT):
        ret = (curr - prev) / prev
        quantized = ret.quantize(_QUANT_8, rounding=decimal.ROUND_HALF_EVEN)
    return MetricValue(
        value=quantized,
        status=FieldStatus.VALID,
        reason=None,
        unit="ratio",
    )


def evaluate_e01_ma20_candidate(
    close_value: MetricValue[Decimal],
    ma20_value: MetricValue[Decimal],
    *,
    parameter_set: M03ParameterSet,
) -> MetricValue[str]:
    """Candidate E01 MA20 position semantics (Contract §1.2 & §1.4(2); TBD-05).

    Not a current M02 consumption contract. Remains NOT_EVALUABLE while
    ma20_position_tolerance (TBD-05) is pending Owner approval.
    """

    del close_value, ma20_value, parameter_set
    return MetricValue(
        value=None,
        status=FieldStatus.NOT_EVALUABLE,
        reason="PARAMETER_TBD",
        unit=None,
    )


# ---------------------------------------------------------------------------
# Canonical Digest Projection M03-DIGEST-v1 (Contract §4.2 & §4.2.1)
# ---------------------------------------------------------------------------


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


def _serialize_metric_value(metric: MetricValue[Any]) -> dict[str, Any]:
    val = metric.value
    if isinstance(val, Decimal):
        serialized_val: Any = normalize_decimal(val)
    elif isinstance(val, bool) or val is None:
        serialized_val = val
    elif isinstance(val, (int, str)):
        serialized_val = val
    else:
        raise ValueError(f"unsupported MetricValue.value type: {type(val).__name__}")
    return {
        "reason": metric.reason,
        "status": metric.status.value,
        "unit": metric.unit,
        "value": serialized_val,
    }


def _serialize_completeness_evidences(
    evidences: Sequence[CompletenessEvidence],
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for ev in sorted(evidences, key=lambda item: item.capability_id):
        wchecks = sorted(
            ev.window_checks,
            key=lambda wc: (wc.object_id, wc.required_window, wc.metric_name),
        )
        out.append(
            {
                "capability_id": ev.capability_id,
                "duplicate_keys": sorted(ev.duplicate_keys),
                "expected_key_count": ev.expected_key_count,
                "expected_keys": sorted(ev.expected_keys),
                "expected_members": sorted(ev.expected_members),
                "extra_keys": sorted(ev.extra_keys),
                "missing_keys": sorted(ev.missing_keys),
                "source_quality": ev.source_quality.value,
                "unique_returned_keys": sorted(ev.unique_returned_keys),
                "window_checks": [
                    {
                        "metric_name": wc.metric_name,
                        "object_id": wc.object_id,
                        "observed_trading_days": wc.observed_trading_days,
                        "required_window": wc.required_window,
                        "satisfied": wc.satisfied,
                    }
                    for wc in wchecks
                ],
            }
        )
    return out


def _serialize_semantic_assessment(sem: SemanticAssessment) -> dict[str, Any]:
    return {
        "diagnostics": _serialize_diagnostics(sem.diagnostics),
        "limitations": sorted(set(sem.limitations)),
        "status": sem.status.value,
        "summary_tags": sorted(set(sem.summary_tags)),
    }


def _serialize_input_source(src: M03InputSourceProvenance) -> dict[str, Any]:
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
        "pit_semantics": src.pit_semantics,
        "provenance_limitation": src.provenance_limitation,
        "row_count": src.row_count,
        "source": src.source,
        "source_versions": sorted(set(src.source_versions)),
    }


def canonical_digest_preimage(result: M03ObjectResult) -> bytes:
    """Build exact UTF-8 canonical JSON preimage for M03-DIGEST-v1 (Contract §4.2.1)."""

    rc1_fm = result.rc03_1.factual_metrics
    ma_sorted = sorted(rc1_fm.ma_values, key=lambda pair: int(pair[0]))
    ma_serialized = []
    for period, mv in ma_sorted:
        entry = _serialize_metric_value(mv)
        entry["period"] = int(period)
        ma_serialized.append(entry)

    rc03_1_dict = {
        "completeness_evidences": _serialize_completeness_evidences(
            result.rc03_1.completeness_evidences
        ),
        "diagnostics": _serialize_diagnostics(result.rc03_1.diagnostics),
        "factual_metrics": {
            "close_value": _serialize_metric_value(rc1_fm.close_value),
            "index_period_return": _serialize_metric_value(rc1_fm.index_period_return),
            "ma_values": ma_serialized,
            "rc5_below_ma10": _serialize_metric_value(rc1_fm.rc5_below_ma10),
            "rs_metric": _serialize_metric_value(rc1_fm.rs_metric),
            "slope_metric": _serialize_metric_value(rc1_fm.slope_metric),
        },
        "input_quality": result.rc03_1.input_quality.value,
        "price_basis": result.rc03_1.price_basis,
        "semantic_assessment": _serialize_semantic_assessment(
            result.rc03_1.semantic_assessment
        ),
        "status": result.rc03_1.status.value,
    }

    rc2_fm = result.rc03_2.factual_metrics
    rc03_2_dict = {
        "completeness_evidences": _serialize_completeness_evidences(
            result.rc03_2.completeness_evidences
        ),
        "diagnostics": _serialize_diagnostics(result.rc03_2.diagnostics),
        "factual_metrics": {
            "amount_yuan": _serialize_metric_value(rc2_fm.amount_yuan),
            "high_volume_bar": _serialize_metric_value(rc2_fm.high_volume_bar),
            "turnover_rate_f_pct": _serialize_metric_value(rc2_fm.turnover_rate_f_pct),
            "turnover_rate_pct": _serialize_metric_value(rc2_fm.turnover_rate_pct),
            "volume_ratio": _serialize_metric_value(rc2_fm.volume_ratio),
            "volume_relative_ma": _serialize_metric_value(rc2_fm.volume_relative_ma),
            "volume_value": _serialize_metric_value(rc2_fm.volume_value),
        },
        "input_quality": result.rc03_2.input_quality.value,
        "semantic_assessment": _serialize_semantic_assessment(
            result.rc03_2.semantic_assessment
        ),
        "status": result.rc03_2.status.value,
        "turnover_applicability": result.rc03_2.turnover_applicability,
        "volume_unit": result.rc03_2.volume_unit,
    }

    deferred_list = [
        {
            "capability_id": gap.capability_id,
            "disclosure_note": gap.disclosure_note,
            "gate_category": gap.gate_category.value,
            "reason_code": gap.reason_code,
            "sub_result_status": gap.sub_result_status.value,
        }
        for gap in sorted(result.deferred_gaps, key=lambda g: g.capability_id)
    ]

    prov = result.provenance
    prov_dict = {
        "input_sources": [
            _serialize_input_source(src)
            for src in sorted(prov.input_sources, key=lambda s: s.capability_id)
        ],
        "m01_contract_version": prov.m01_contract_version,
        "read_semantics": prov.read_semantics,
        "strict_pit": prov.strict_pit,
    }

    preimage = {
        "analysis_date": result.analysis_date.isoformat(),
        "composite_status": result.composite_status.value,
        "contract_version": result.contract_version,
        "cutoff_at": _to_utc_iso(result.cutoff_at),
        "deferred_gaps": deferred_list,
        "diagnostics": _serialize_diagnostics(result.diagnostics),
        "digest_publish_eligibility": result.digest_publish_eligibility.value,
        "digest_schema_version": DIGEST_SCHEMA_VERSION,
        "exchange": result.exchange,
        "object_id": result.object_id,
        "object_type": result.object_type.value,
        "parameter_version": result.parameter_version,
        "price_basis": result.price_basis,
        "provenance": prov_dict,
        "rc03_1": rc03_1_dict,
        "rc03_2": rc03_2_dict,
        "result_usage": result.result_usage.value,
    }
    return json.dumps(
        preimage,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def compute_content_digest(result: M03ObjectResult) -> str:
    """Compute 64-char lowercase SHA-256 over canonical M03-DIGEST-v1 preimage."""

    return hashlib.sha256(canonical_digest_preimage(result)).hexdigest()


# ---------------------------------------------------------------------------
# L2 -> L3 & L3 -> L4 -> L5 Status Synthesis (Contract §3.2.2, §3.3, §3.4)
# ---------------------------------------------------------------------------


def _worst_input_quality(qualities: Sequence[InputQuality]) -> InputQuality:
    applicable = [q for q in qualities if q is not InputQuality.NOT_APPLICABLE]
    if not applicable:
        return InputQuality.NOT_APPLICABLE
    worst_sub = max(
        (_INPUT_QUALITY_TO_SUB[q] for q in applicable),
        key=lambda s: _SUB_SEVERITY_ORDER[s],
    )
    return InputQuality(
        "OK" if worst_sub is SubResultStatus.COMPLETE else worst_sub.value
    )


def evaluate_sub_result_status(
    *,
    f_req: Sequence[FieldStatus],
    f_opt: Sequence[FieldStatus],
    f_not_applicable: Sequence[FieldStatus] = (),
    required_source_qualities: Sequence[InputQuality] = (),
    window_checks: Sequence[ObjectWindowCheck] = (),
    permission_blocked: bool = False,
    precondition_not_evaluable: bool = False,
    technical_exception: bool = False,
) -> SubResultStatus:
    """Exhaustive L2 -> L3 status determination (Contract §3.2.2 Rules 1-8 + DEV-M03-01).

    DEV-M03-01 guarantees:
    1. A required non-calendar source with source_quality in {BLOCKED, UNKNOWN,
       NOT_EVALUABLE} is never downgraded to PARTIAL by Rule 5/Rule 6 when F_opt
       contains TBD/UNKNOWN fields.
    2. Field-level F_opt == UNKNOWN (e.g. volume_ratio=None with source_quality
       in {OK, PARTIAL}) still hits Rule 6 -> PARTIAL and never bypasses Rule 6
       to escalate to L3=UNKNOWN.
    """

    non_na_sources = [
        q for q in required_source_qualities if q is not InputQuality.NOT_APPLICABLE
    ]

    # Rule 1 (FAILED - highest precedence, never downgraded)
    if (
        technical_exception
        or any(q is InputQuality.FAILED for q in non_na_sources)
        or any(s is FieldStatus.FAILED for s in f_req)
        or any(s is FieldStatus.FAILED for s in f_opt)
        or any(s is FieldStatus.NOT_APPLICABLE for s in f_req)
        or any(s is FieldStatus.NOT_APPLICABLE for s in f_opt)
        or any(s is not FieldStatus.NOT_APPLICABLE for s in f_not_applicable)
    ):
        return SubResultStatus.FAILED

    # Rule 2 (BLOCKED - permission/contract rule or all F_req BLOCKED or required source BLOCKED)
    if (
        permission_blocked
        or (len(f_req) > 0 and all(s is FieldStatus.BLOCKED for s in f_req))
        or any(q is InputQuality.BLOCKED for q in non_na_sources)
    ):
        return SubResultStatus.BLOCKED

    has_source_unknown = any(q is InputQuality.UNKNOWN for q in non_na_sources)
    has_source_not_evaluable = any(
        q is InputQuality.NOT_EVALUABLE for q in non_na_sources
    )

    # Rule 3 (NOT_EVALUABLE precondition)
    if precondition_not_evaluable:
        return SubResultStatus.NOT_EVALUABLE
    if (
        len(f_req) > 0
        and all(s is FieldStatus.NOT_EVALUABLE for s in f_req)
        and not has_source_unknown
    ):
        return SubResultStatus.NOT_EVALUABLE

    # Rule 4 (all F_req unavailable in U, covering homogeneous UNKNOWN and mixed U states)
    if len(f_req) > 0 and all(s in _UNAVAILABLE_FIELD_STATUSES for s in f_req):
        candidates = [SubResultStatus(s.value) for s in f_req]
        if has_source_unknown:
            candidates.append(SubResultStatus.UNKNOWN)
        if has_source_not_evaluable:
            candidates.append(SubResultStatus.NOT_EVALUABLE)
        return max(candidates, key=lambda s: _SUB_SEVERITY_ORDER[s])

    # DEV-M03-01: required source UNKNOWN / NOT_EVALUABLE cannot be masked to PARTIAL by Rule 5/6
    if has_source_unknown:
        return SubResultStatus.UNKNOWN
    if has_source_not_evaluable:
        return SubResultStatus.NOT_EVALUABLE

    # Rule 5 (F_req partially valid -> PARTIAL)
    if any(s is FieldStatus.VALID for s in f_req) and any(
        s is not FieldStatus.VALID for s in f_req
    ):
        return SubResultStatus.PARTIAL

    # Rule 6 (all F_req VALID, at least one applicable F_opt non-VALID -> PARTIAL)
    if any(s is not FieldStatus.VALID for s in f_opt):
        return SubResultStatus.PARTIAL

    # Rule 7 (all F_req & F_opt VALID, required non-calendar source PARTIAL -> PARTIAL)
    if any(q is InputQuality.PARTIAL for q in non_na_sources):
        return SubResultStatus.PARTIAL

    # Rule 8 (all VALID, all required sources OK, all window_checks satisfied -> COMPLETE)
    if any(not wc.satisfied for wc in window_checks):
        return SubResultStatus.PARTIAL
    return SubResultStatus.COMPLETE


def _reject_synthesis(code: str, message: str) -> SynthesisDecision:
    return SynthesisDecision(
        composite_status=CompositeStatus.FAILED,
        publish_eligibility=PublishEligibility.WITHHELD,
        result_usage=ResultUsage.AUDIT_RECORD_ONLY,
        core_aggregate=SubResultStatus.FAILED,
        non_core_aggregate=SubResultStatus.COMPLETE,
        all_core_unavailable=True,
        diagnostics=(Diagnostic(code=code, message=message),),
    )


def synthesize_status(
    entries: Sequence[CapabilityStatusEntry],
    *,
    deferred_gaps: Sequence[DeferredGapRecord] = (),
    enforce_phase1a_deferred: bool = True,
) -> SynthesisDecision:
    """Exhaustive L3 -> L4 6x6 matrix with set validation (Contract §3.3 & §3.4)."""

    # Step 1: GateCategory validation (reject unknown, OUT_OF_PHASE1A, misplaced DEFERRED)
    for entry in entries:
        if not isinstance(entry.gate_category, GateCategory):
            return _reject_synthesis(
                "M03_INVALID_GATE_CATEGORY",
                f"unknown gate_category on entry {entry.capability_id!r}",
            )
        if entry.gate_category in (GateCategory.OUT_OF_PHASE1A, GateCategory.DEFERRED):
            return _reject_synthesis(
                "M03_INVALID_GATE_CATEGORY",
                f"disallowed gate_category={entry.gate_category.value} in entries for {entry.capability_id!r}",
            )
    for gap in deferred_gaps:
        if not isinstance(gap.gate_category, GateCategory):
            return _reject_synthesis(
                "M03_INVALID_GATE_CATEGORY",
                f"unknown gate_category on deferred gap {gap.capability_id!r}",
            )
        if gap.gate_category is not GateCategory.DEFERRED:
            return _reject_synthesis(
                "M03_INVALID_GATE_CATEGORY",
                f"deferred_gaps requires DEFERRED gate_category, got {gap.gate_category.value} for {gap.capability_id!r}",
            )

    # Step 2: Global capability_id uniqueness across entries and deferred_gaps
    seen_ids: set[str] = set()
    for entry in entries:
        if entry.capability_id in seen_ids:
            return _reject_synthesis(
                "M03_DUPLICATE_CAPABILITY_ENTRY",
                f"duplicate capability_id {entry.capability_id!r} in entries",
            )
        seen_ids.add(entry.capability_id)
    for gap in deferred_gaps:
        if gap.capability_id in seen_ids:
            return _reject_synthesis(
                "M03_DUPLICATE_CAPABILITY_ENTRY",
                f"duplicate capability_id {gap.capability_id!r} across entries/deferred_gaps",
            )
        seen_ids.add(gap.capability_id)

    # Step 3: Core capability set completeness (including empty core set)
    core_entries = [
        e for e in entries if e.gate_category is GateCategory.CORE_REQUIRED
    ]
    core_ids = {e.capability_id for e in core_entries}
    if not core_entries or core_ids != REQUIRED_CORE_CAPABILITY_IDS:
        return _reject_synthesis(
            "M03_INVALID_CORE_CAPABILITY_SET",
            f"CORE_REQUIRED must match {sorted(REQUIRED_CORE_CAPABILITY_IDS)}, got {sorted(core_ids)}",
        )

    # Step 4: Phase 1A required deferred gaps validation
    if enforce_phase1a_deferred:
        deferred_ids = {g.capability_id for g in deferred_gaps}
        if not REQUIRED_DEFERRED_CAPABILITY_IDS.issubset(deferred_ids):
            missing = sorted(REQUIRED_DEFERRED_CAPABILITY_IDS - deferred_ids)
            return _reject_synthesis(
                "M03_MISSING_REQUIRED_DEFERRED_GAP",
                f"missing required Phase 1A deferred gaps: {missing}",
            )

    # Step 5: Non-core empty-set identity element = COMPLETE
    non_core_entries = [e for e in entries if e.gate_category is GateCategory.NON_CORE]

    core_agg = max(
        (e.status for e in core_entries), key=lambda s: _SUB_SEVERITY_ORDER[s]
    )
    non_core_agg = (
        max((e.status for e in non_core_entries), key=lambda s: _SUB_SEVERITY_ORDER[s])
        if non_core_entries
        else SubResultStatus.COMPLETE
    )

    all_core_unavailable = all(
        e.status in _UNAVAILABLE_SUB_STATUSES for e in core_entries
    )
    diagnostics: list[Diagnostic] = []
    if all_core_unavailable:
        key_tuple = tuple(
            (e.capability_id, e.status.value, e.reason_code or e.status.value)
            for e in sorted(core_entries, key=lambda item: item.capability_id)
        )
        diagnostics.append(
            Diagnostic(
                code="M03_ALL_CORE_UNAVAILABLE",
                message="all CORE_REQUIRED capabilities are unavailable",
                field="core_required",
                key=key_tuple,
            )
        )

    # 6x6 matrix & L4 + deferred_gaps -> L5 mapping
    if core_agg in _UNAVAILABLE_SUB_STATUSES:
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


# ---------------------------------------------------------------------------
# Handover Receipt Verification (Contract §3.4 & §4.4)
# ---------------------------------------------------------------------------


def apply_handover_receipt(
    result: M03ObjectResult,
    receipt: HandoverReceipt | None,
    *,
    exception: Exception | None = None,
) -> M03ObjectRunOutput:
    """Pure M12 handover verification preserving digest_publish_eligibility and content_digest."""

    if exception is not None:
        failed_result = replace(
            result, publish_eligibility=PublishEligibility.NOT_PUBLISHED
        )
        return M03ObjectRunOutput(
            object_id=result.object_id,
            result=failed_result,
            audit_record=None,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    "M03_HANDOVER_FAILED",
                    f"M12 save_object_result raised {type(exception).__name__}",
                ),
            ),
        )

    if receipt is None:
        return M03ObjectRunOutput(
            object_id=result.object_id,
            result=result,
            audit_record=None,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            handover_diagnostics=(),
        )

    failure_diags: list[Diagnostic] = []
    if receipt.save_status is not SaveStatus.SAVED:
        failure_diags.append(
            Diagnostic(
                "M03_HANDOVER_FAILED",
                receipt.error_code
                or f"M12 returned non-SAVED status={receipt.save_status.value}",
            )
        )
    else:
        if receipt.echoed_content_digest != result.content_digest:
            failure_diags.append(
                Diagnostic(
                    "M03_HANDOVER_DIGEST_MISMATCH",
                    "M12 echoed_content_digest does not match result.content_digest",
                )
            )
        if (
            receipt.pinned_version_ref is None
            or receipt.pinned_version_ref.strip() == ""
        ):
            failure_diags.append(
                Diagnostic(
                    "M03_HANDOVER_BLANK_VERSION_REF",
                    "M12 returned blank or missing pinned_version_ref",
                )
            )

    if failure_diags:
        failed_result = replace(
            result, publish_eligibility=PublishEligibility.NOT_PUBLISHED
        )
        return M03ObjectRunOutput(
            object_id=result.object_id,
            result=failed_result,
            audit_record=None,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            handover_diagnostics=tuple(failure_diags),
        )

    return M03ObjectRunOutput(
        object_id=result.object_id,
        result=result,
        audit_record=None,
        save_status=SaveStatus.SAVED,
        pinned_version_ref=receipt.pinned_version_ref,
        handover_diagnostics=(),
    )


# ---------------------------------------------------------------------------
# C1 Request Validation & Fail-Closed Audit Helpers (incl. DEV-M03-02)
# ---------------------------------------------------------------------------


def _make_audit_record(
    request: M03AnalysisRequest,
    *,
    failure_code: str,
    message: str,
    object_id: str | None = None,
    object_type: ObjectType | None = None,
    exchange: str | None = None,
    composite_status: CompositeStatus = CompositeStatus.FAILED,
    extra_diagnostics: Sequence[Diagnostic] = (),
) -> M03FrameworkAuditRecord:
    raw_date = request.analysis_date if _is_pure_date(request.analysis_date) else None
    raw_cutoff = (
        request.cutoff_at.isoformat()
        if isinstance(request.cutoff_at, datetime)
        else str(request.cutoff_at)
    )
    return M03FrameworkAuditRecord(
        analysis_date=raw_date,
        cutoff_at_raw=raw_cutoff,
        object_id=object_id,
        object_type=object_type,
        exchange=exchange,
        run_id=request.run_id if isinstance(request.run_id, str) else "",
        contract_version=(
            request.contract_version
            if isinstance(request.contract_version, str)
            else ""
        ),
        composite_status=composite_status,
        publish_eligibility=PublishEligibility.WITHHELD,
        result_usage=ResultUsage.AUDIT_RECORD_ONLY,
        failure_code=failure_code,
        diagnostics=tuple(extra_diagnostics) + (Diagnostic(failure_code, message),),
    )


def validate_request(request: M03AnalysisRequest) -> M03FrameworkAuditRecord | None:
    """Validate C1 request invariants (including DEV-M03-02 window_start fail-closed)."""

    if not _is_valid_aware_datetime(request.cutoff_at):
        return _make_audit_record(
            request,
            failure_code="M03_INVALID_CUTOFF",
            message="cutoff_at must be a timezone-aware datetime with valid utcoffset",
        )
    if not _is_pure_date(request.analysis_date):
        return _make_audit_record(
            request,
            failure_code="M03_INVALID_REQUEST",
            message="analysis_date must be a pure datetime.date",
        )
    # DEV-M03-02: never invent a default lookback when window_start is omitted
    if request.window_start is None:
        return _make_audit_record(
            request,
            failure_code="M03_WINDOW_START_REQUIRED",
            message=(
                "DEV-M03-02: window_start is required and has no default lookback "
                "in Contract v0.1.6; fail-closed without inventing a default"
            ),
        )
    if not _is_pure_date(request.window_start):
        return _make_audit_record(
            request,
            failure_code="M03_INVALID_DATE_WINDOW",
            message="window_start must be a pure datetime.date",
        )
    if request.window_start > request.analysis_date:
        return _make_audit_record(
            request,
            failure_code="M03_INVALID_DATE_WINDOW",
            message="window_start cannot be after analysis_date",
        )
    if not request.targets:
        return _make_audit_record(
            request,
            failure_code="M03_INVALID_REQUEST",
            message="targets must be non-empty",
        )
    if not isinstance(request.purpose, str) or not request.purpose.strip():
        return _make_audit_record(
            request,
            failure_code="M03_INVALID_REQUEST",
            message="purpose must be non-empty",
        )
    if not isinstance(request.run_id, str) or not request.run_id.strip():
        return _make_audit_record(
            request,
            failure_code="M03_INVALID_REQUEST",
            message="run_id must be non-empty",
        )
    if (
        not isinstance(request.contract_version, str)
        or not request.contract_version.strip()
    ):
        return _make_audit_record(
            request,
            failure_code="M03_INVALID_REQUEST",
            message="contract_version must be non-empty",
        )
    pset = request.parameter_set
    if (
        not isinstance(pset, M03ParameterSet)
        or not isinstance(pset.parameter_version, str)
        or not pset.parameter_version.strip()
    ):
        return _make_audit_record(
            request,
            failure_code="M03_INVALID_REQUEST",
            message="parameter_set with non-empty parameter_version is required",
        )
    if (
        not pset.ma_periods
        or len(pset.ma_periods) != len(set(pset.ma_periods))
        or any(not isinstance(p, int) or isinstance(p, bool) or p <= 0 for p in pset.ma_periods)
        or 10 not in pset.ma_periods
        or 20 not in pset.ma_periods
    ):
        return _make_audit_record(
            request,
            failure_code="M03_INVALID_REQUEST",
            message="parameter_set.ma_periods must be unique positive integers containing 10 and 20",
        )
    if pset.moving_average_method != "SMA":
        return _make_audit_record(
            request,
            failure_code="M03_UNSUPPORTED_MA_METHOD",
            message=f"moving_average_method={pset.moving_average_method!r} is not supported in Phase 1A",
        )
    seen_snap_caps: set[str] = set()
    for cap_id, snap_ref in request.input_snapshot_refs:
        if (
            cap_id not in ALLOWED_INPUT_SNAPSHOT_CAPABILITY_IDS
            or cap_id in seen_snap_caps
            or not isinstance(snap_ref, str)
            or not snap_ref.strip()
        ):
            return _make_audit_record(
                request,
                failure_code="M03_INVALID_REQUEST",
                message="invalid input_snapshot_refs entry",
            )
        seen_snap_caps.add(cap_id)
    return None


# ---------------------------------------------------------------------------
# Completeness Evidence & Calendar Admission Gate (Contract §2.2 & §2.2.1)
# ---------------------------------------------------------------------------


def _map_input_quality(raw_quality: str) -> InputQuality:
    try:
        return InputQuality(raw_quality)
    except ValueError:
        return InputQuality.UNKNOWN


def _all_calendar_dates(start_date: date, end_date: date) -> tuple[date, ...]:
    days = (end_date - start_date).days + 1
    return tuple(start_date + timedelta(days=offset) for offset in range(days))


def _extract_diag_key_str(diag: Diagnostic) -> str | None:
    if diag.key is None:
        return None
    if len(diag.key) == 1 and isinstance(diag.key[0], str):
        return diag.key[0]
    if len(diag.key) >= 2:
        first, second = diag.key[0], diag.key[1]
        if _is_pure_date(first) and isinstance(second, str):
            return f"{second}@{first.isoformat()}"
        if isinstance(first, str) and _is_pure_date(second):
            return f"{first}@{second.isoformat()}"
        if (
            len(diag.key) >= 3
            and _is_pure_date(first)
            and isinstance(second, str)
            and isinstance(diag.key[2], str)
        ):
            return f"{second}:{diag.key[2]}@{first.isoformat()}"
    return None


def _build_key_evidence(
    *,
    capability_id: str,
    expected_members: Sequence[str],
    expected_keys: Sequence[str],
    row_keys: Sequence[str],
    upstream_diagnostics: Sequence[Diagnostic],
    upstream_quality: InputQuality,
    anchor_key: str | None,
    window_checks: Sequence[ObjectWindowCheck] = (),
    local_partial: bool = False,
    local_unknown: bool = False,
    ignore_upstream_partial_reason: bool = False,
) -> tuple[CompletenessEvidence, tuple[Diagnostic, ...]]:
    exp_members_sorted = tuple(sorted(set(expected_members)))
    exp_keys_sorted = tuple(sorted(set(expected_keys)))
    exp_key_set = set(exp_keys_sorted)

    counts: dict[str, int] = {}
    for key in row_keys:
        counts[key] = counts.get(key, 0) + 1

    dup_set: set[str] = {k for k, c in counts.items() if c > 1}
    extra_diags: list[Diagnostic] = []
    for diag in upstream_diagnostics:
        if diag.code == "CONFLICT_DUPLICATE_KEY":
            kstr = _extract_diag_key_str(diag)
            if kstr is not None:
                dup_set.add(kstr)

    unique_returned = tuple(sorted(k for k, c in counts.items() if c == 1 and k not in dup_set))
    unique_set = set(unique_returned)

    missing_keys = tuple(sorted(exp_key_set - unique_set))
    duplicate_keys = tuple(sorted(dup_set))
    extra_keys = tuple(sorted(unique_set - exp_key_set))

    for dk in duplicate_keys:
        if not any(
            d.code == "CONFLICT_DUPLICATE_KEY" and _extract_diag_key_str(d) == dk
            for d in upstream_diagnostics
        ):
            extra_diags.append(
                Diagnostic(
                    code="CONFLICT_DUPLICATE_KEY",
                    message=f"duplicate business key returned: {dk}",
                    key=(dk,),
                )
            )
    for ek in extra_keys:
        extra_diags.append(
            Diagnostic(
                code="EXTRA_RETURNED_KEY",
                message=f"returned key outside expected scope: {ek}",
                key=(ek,),
            )
        )

    has_conflict_diag = any(d.code.startswith("CONFLICT_") for d in upstream_diagnostics)

    # Determine source_quality strictly per Contract §2.2
    if upstream_quality is InputQuality.FAILED:
        source_quality = InputQuality.FAILED
    elif upstream_quality is InputQuality.BLOCKED:
        source_quality = InputQuality.BLOCKED
    elif upstream_quality is InputQuality.NOT_EVALUABLE:
        source_quality = InputQuality.NOT_EVALUABLE
    elif (
        upstream_quality is InputQuality.UNKNOWN
        or bool(duplicate_keys)
        or bool(extra_keys)
        or has_conflict_diag
        or local_unknown
        or len(exp_keys_sorted) == 0
    ):
        source_quality = InputQuality.UNKNOWN
    elif missing_keys:
        if anchor_key is not None and anchor_key in missing_keys:
            source_quality = InputQuality.UNKNOWN
        else:
            source_quality = InputQuality.PARTIAL
    elif local_partial:
        source_quality = InputQuality.PARTIAL
    elif upstream_quality is InputQuality.PARTIAL and not ignore_upstream_partial_reason:
        source_quality = InputQuality.PARTIAL
    else:
        source_quality = InputQuality.OK

    evidence = CompletenessEvidence(
        capability_id=capability_id,
        expected_members=exp_members_sorted,
        expected_keys=exp_keys_sorted,
        expected_key_count=len(exp_keys_sorted),
        unique_returned_keys=unique_returned,
        missing_keys=missing_keys,
        duplicate_keys=duplicate_keys,
        extra_keys=extra_keys,
        source_quality=source_quality,
        window_checks=tuple(window_checks),
    )
    return evidence, tuple(extra_diags)


def evaluate_calendar_gate(
    *,
    cal_result: ReadResult[CalendarRow],
    window_start: date,
    analysis_date: date,
    exchange: str = "SSE",
) -> tuple[
    CompositeStatus | None,
    str | None,
    CompletenessEvidence,
    tuple[date, ...],
    tuple[Diagnostic, ...],
]:
    """Calendar fail-closed admission gate (Contract §2.2.1).

    Returns (reject_status, reject_reason, calendar_evidence, open_trading_dates, diagnostics).
    reject_status is None ONLY when quality=='OK', full calendar coverage [window_start, analysis_date]
    has zero missing/duplicate/extra keys, no conflict diagnostics, and analysis_date has is_open is True.
    """

    all_dates = _all_calendar_dates(window_start, analysis_date)
    expected_keys = tuple(f"{exchange}@{d.isoformat()}" for d in all_dates)
    row_keys: list[str] = []
    rows_by_date: dict[date, list[CalendarRow]] = {}
    extra_diags: list[Diagnostic] = list(cal_result.diagnostics)
    invalid_row = False

    for row in cal_result.rows:
        if (
            row.exchange != exchange
            or not _is_pure_date(row.trade_date)
            or not isinstance(row.is_open, bool)
        ):
            invalid_row = True
            extra_diags.append(
                Diagnostic(
                    code="INVALID_CALENDAR_STATE",
                    message=(
                        f"invalid calendar row: exchange={row.exchange!r}, "
                        f"trade_date={row.trade_date!r}, is_open={row.is_open!r}"
                    ),
                    key=(row.exchange, row.trade_date),
                )
            )
            continue
        k = f"{row.exchange}@{row.trade_date.isoformat()}"
        row_keys.append(k)
        rows_by_date.setdefault(row.trade_date, []).append(row)

    upstream_q = _map_input_quality(cal_result.quality)
    anchor_key = f"{exchange}@{analysis_date.isoformat()}"
    cal_ev, key_diags = _build_key_evidence(
        capability_id=INPUT_CAP_CALENDAR,
        expected_members=(exchange,),
        expected_keys=expected_keys,
        row_keys=row_keys,
        upstream_diagnostics=extra_diags,
        upstream_quality=upstream_q,
        anchor_key=anchor_key,
        window_checks=(),
        local_unknown=invalid_row,
    )
    all_diags = tuple(extra_diags) + key_diags

    # §2.2.1(1) FAILED
    if upstream_q is InputQuality.FAILED:
        return CompositeStatus.FAILED, "M03_CALENDAR_FAILED", cal_ev, (), all_diags

    # §2.2.1(2) BLOCKED
    if upstream_q is InputQuality.BLOCKED:
        return CompositeStatus.BLOCKED, "BLOCKED_SOURCE_PERMISSION", cal_ev, (), all_diags

    # §2.2.1(3) UNKNOWN / PARTIAL / empty / key gaps / duplicates / extras / conflicts -> UNKNOWN
    has_cal_conflict = any(
        d.code in _CALENDAR_CONFLICT_CODES or d.code.startswith("CONFLICT_")
        for d in all_diags
    )
    if (
        upstream_q is not InputQuality.OK
        or len(cal_result.rows) == 0
        or bool(cal_ev.missing_keys)
        or bool(cal_ev.duplicate_keys)
        or bool(cal_ev.extra_keys)
        or has_cal_conflict
        or invalid_row
        or analysis_date not in rows_by_date
        or len(rows_by_date[analysis_date]) != 1
    ):
        fail_ev = replace(cal_ev, source_quality=InputQuality.UNKNOWN)
        return (
            CompositeStatus.UNKNOWN,
            "UNKNOWN_TRADING_CALENDAR",
            fail_ev,
            (),
            all_diags,
        )

    # §2.2.1(4) Anchor date open vs closed
    anchor_row = rows_by_date[analysis_date][0]
    if anchor_row.is_open is False:
        return (
            CompositeStatus.NOT_EVALUABLE,
            "M03_MARKET_CLOSED",
            cal_ev,
            (),
            all_diags
            + (
                Diagnostic(
                    code="M03_MARKET_CLOSED",
                    message=f"{exchange} is closed on {analysis_date.isoformat()}",
                    key=(exchange, analysis_date),
                ),
            ),
        )

    open_dates = tuple(
        sorted(
            d
            for d, d_rows in rows_by_date.items()
            if len(d_rows) == 1 and d_rows[0].is_open is True
        )
    )
    return None, None, cal_ev, open_dates, all_diags


# ---------------------------------------------------------------------------
# Sub-Result Builders & Early-Termination Object Result Constructor
# ---------------------------------------------------------------------------


def _default_price_basis(target: M03TargetSpec, analysis_date: date) -> str:
    if target.object_type is ObjectType.EQUITY:
        if (
            target.price_basis_requested
            and target.price_basis_requested.upper() == "HFQ"
        ):
            return "HFQ"
        return f"QFQ@{analysis_date.isoformat()}"
    if target.object_type is ObjectType.MARKET_INDEX:
        return "RAW"
    return "UNAVAILABLE"


def _volume_and_turnover_meta(object_type: ObjectType) -> tuple[str, str]:
    if object_type is ObjectType.EQUITY:
        return "shou", "APPLICABLE_DUAL_BASIS"
    if object_type is ObjectType.MARKET_INDEX:
        return "UNKNOWN", "NOT_APPLICABLE"
    return "UNKNOWN", "NOT_APPLICABLE"


def _build_unavailable_object_result(
    *,
    request: M03AnalysisRequest,
    target: M03TargetSpec,
    status: CompositeStatus,
    reason_code: str,
    diagnostics: Sequence[Diagnostic],
    provenance_sources: Sequence[M03InputSourceProvenance],
    read_semantics: str,
    calendar_evidence: CompletenessEvidence | None = None,
    rc1_evidences: Sequence[CompletenessEvidence] = (),
    rc2_evidences: Sequence[CompletenessEvidence] = (),
) -> M03ObjectResult:
    """Build a canonical, content-digested M03ObjectResult for fail-closed object termination."""

    cutoff_utc = request.cutoff_at.astimezone(timezone.utc)
    price_basis = _default_price_basis(target, request.analysis_date)
    vol_unit, turnover_app = _volume_and_turnover_meta(target.object_type)

    field_status = FieldStatus(status.value)
    sub_status = SubResultStatus(status.value)
    iq = InputQuality(status.value)

    price_unit = (
        "CNY/share" if target.object_type is ObjectType.EQUITY else "index-point"
    )
    ma_vals = tuple(
        (
            period,
            MetricValue(
                value=None,
                status=field_status,
                reason=reason_code,
                unit=price_unit,
            ),
        )
        for period in sorted(request.parameter_set.ma_periods)
    )

    if target.object_type is ObjectType.EQUITY:
        rc5_metric: MetricValue[bool] = MetricValue(
            None, field_status, reason_code, "bool"
        )
        idx_ret_metric: MetricValue[Decimal] = MetricValue(
            None, FieldStatus.NOT_APPLICABLE, "EQUITY_OBJECT_NOT_APPLICABLE", "ratio"
        )
        amt_metric: MetricValue[Decimal] = MetricValue(
            None, field_status, reason_code, "CNY"
        )
        tr_metric: MetricValue[Decimal] = MetricValue(
            None, field_status, reason_code, "percent"
        )
        trf_metric: MetricValue[Decimal] = MetricValue(
            None, field_status, reason_code, "percent"
        )
        vr_metric: MetricValue[Decimal] = MetricValue(
            None, field_status, reason_code, "dimensionless"
        )
    elif target.object_type is ObjectType.MARKET_INDEX:
        rc5_metric = MetricValue(
            None, FieldStatus.NOT_APPLICABLE, "INDEX_OBJECT_NOT_APPLICABLE", "bool"
        )
        idx_ret_metric = MetricValue(None, field_status, reason_code, "ratio")
        amt_metric = MetricValue(
            None, FieldStatus.BLOCKED, "BLOCKED_INDEX_B_FIELD_EVIDENCE", "CNY"
        )
        tr_metric = MetricValue(
            None, FieldStatus.NOT_APPLICABLE, "INDEX_OBJECT_NOT_APPLICABLE", "percent"
        )
        trf_metric = MetricValue(
            None, FieldStatus.NOT_APPLICABLE, "INDEX_OBJECT_NOT_APPLICABLE", "percent"
        )
        vr_metric = MetricValue(
            None,
            FieldStatus.NOT_APPLICABLE,
            "INDEX_OBJECT_NOT_APPLICABLE",
            "dimensionless",
        )
    else:
        rc5_metric = MetricValue(None, field_status, reason_code, "bool")
        idx_ret_metric = MetricValue(None, field_status, reason_code, "ratio")
        amt_metric = MetricValue(None, field_status, reason_code, "CNY")
        tr_metric = MetricValue(
            None, FieldStatus.NOT_APPLICABLE, "THEME_OBJECT_NOT_APPLICABLE", "percent"
        )
        trf_metric = MetricValue(
            None, FieldStatus.NOT_APPLICABLE, "THEME_OBJECT_NOT_APPLICABLE", "percent"
        )
        vr_metric = MetricValue(
            None,
            FieldStatus.NOT_APPLICABLE,
            "THEME_OBJECT_NOT_APPLICABLE",
            "dimensionless",
        )

    ev1 = tuple(rc1_evidences) or (
        (calendar_evidence,) if calendar_evidence is not None else ()
    )
    ev2 = tuple(rc2_evidences) or (
        (calendar_evidence,) if calendar_evidence is not None else ()
    )

    rc03_1 = RC031MaTrendSubResult(
        status=sub_status,
        input_quality=iq,
        price_basis=price_basis,
        completeness_evidences=ev1,
        factual_metrics=RC031FactualMetrics(
            close_value=MetricValue(None, field_status, reason_code, price_unit),
            ma_values=ma_vals,
            rc5_below_ma10=rc5_metric,
            index_period_return=idx_ret_metric,
            slope_metric=MetricValue(None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", None),
            rs_metric=MetricValue(None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", None),
        ),
        semantic_assessment=SemanticAssessment(
            status=FieldStatus.NOT_EVALUABLE,
            summary_tags=(),
            limitations=(reason_code,),
            diagnostics=(),
        ),
        diagnostics=(),
    )
    rc03_2 = RC032VolumePriceSubResult(
        status=sub_status,
        input_quality=iq,
        volume_unit=vol_unit,
        turnover_applicability=turnover_app,
        completeness_evidences=ev2,
        factual_metrics=RC032FactualMetrics(
            volume_value=MetricValue(None, field_status, reason_code, vol_unit),
            amount_yuan=amt_metric,
            turnover_rate_pct=tr_metric,
            turnover_rate_f_pct=trf_metric,
            volume_ratio=vr_metric,
            volume_relative_ma=MetricValue(
                None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", "ratio"
            ),
            high_volume_bar=MetricValue(
                None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", "bool"
            ),
        ),
        semantic_assessment=SemanticAssessment(
            status=FieldStatus.NOT_EVALUABLE,
            summary_tags=(),
            limitations=(reason_code,),
            diagnostics=(),
        ),
        diagnostics=(),
    )

    decision = synthesize_status(
        entries=(
            CapabilityStatusEntry(
                CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, sub_status, reason_code
            ),
            CapabilityStatusEntry(
                CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, sub_status, reason_code
            ),
        ),
        deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        enforce_phase1a_deferred=True,
    )

    provenance = M03ProvenanceRecord(
        m01_contract_version=M01_CONTRACT_VERSION,
        read_semantics=read_semantics,
        strict_pit=request.strict_pit,
        input_sources=tuple(provenance_sources),
    )

    draft = M03ObjectResult(
        analysis_date=request.analysis_date,
        cutoff_at=cutoff_utc,
        object_id=target.object_id,
        object_type=target.object_type,
        exchange=target.exchange,
        price_basis=price_basis,
        contract_version=request.contract_version,
        parameter_version=request.parameter_set.parameter_version,
        content_digest="",
        composite_status=decision.composite_status,
        digest_publish_eligibility=decision.publish_eligibility,
        publish_eligibility=decision.publish_eligibility,
        result_usage=decision.result_usage,
        rc03_1=rc03_1,
        rc03_2=rc03_2,
        deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        provenance=provenance,
        diagnostics=tuple(diagnostics) + decision.diagnostics,
    )
    return replace(draft, content_digest=compute_content_digest(draft))


def _check_target_preconditions(
    request: M03AnalysisRequest,
    target: M03TargetSpec,
    index_daily_result: ReadResult[IndexDailyRow] | None = None,
) -> M03ObjectResult | None:
    """Enforce §1.3 OPEN #9 Scheme A, §1.3(3) R-06 index identity, §1.4(1) theme, §2.3 HFQ."""

    read_sem = "PIT_REJECTED" if request.strict_pit else "CURRENT_READ"

    # 1. Price basis HFQ / unadjusted equity check
    if target.price_basis_requested is not None:
        req_basis = target.price_basis_requested.strip().upper()
        if req_basis == "HFQ":
            return _build_unavailable_object_result(
                request=request,
                target=target,
                status=CompositeStatus.BLOCKED,
                reason_code="M03_HFQ_ANCHOR_UNFROZEN",
                diagnostics=(
                    Diagnostic(
                        code="M03_HFQ_ANCHOR_UNFROZEN",
                        message="HFQ anchor is unfrozen and blocked in Phase 1A",
                        field="price_basis_requested",
                        key=(target.object_id,),
                    ),
                ),
                provenance_sources=(),
                read_semantics=read_sem,
            )
        if target.object_type is ObjectType.EQUITY and req_basis == "RAW":
            return _build_unavailable_object_result(
                request=request,
                target=target,
                status=CompositeStatus.BLOCKED,
                reason_code="M03_EQUITY_UNADJUSTED_FORBIDDEN",
                diagnostics=(
                    Diagnostic(
                        code="M03_EQUITY_UNADJUSTED_FORBIDDEN",
                        message="unadjusted RAW price basis is forbidden for EQUITY analysis",
                        field="price_basis_requested",
                        key=(target.object_id,),
                    ),
                ),
                provenance_sources=(),
                read_semantics=read_sem,
            )

    # 2. OPEN #9 Scheme A: EQUITY must be exchange=='SSE' AND ^[0-9]{6}\.SH$
    if target.object_type is ObjectType.EQUITY:
        if target.exchange != "SSE" or not _SSE_EQUITY_ID_RE.fullmatch(target.object_id):
            return _build_unavailable_object_result(
                request=request,
                target=target,
                status=CompositeStatus.BLOCKED,
                reason_code="BLOCKED_SOURCE_PERMISSION",
                diagnostics=(
                    Diagnostic(
                        code="BLOCKED_SOURCE_PERMISSION",
                        message=(
                            f"Phase 1A serves SSE equities only; rejected "
                            f"exchange={target.exchange!r}, object_id={target.object_id!r}"
                        ),
                        field="exchange",
                        key=(target.object_id,),
                    ),
                ),
                provenance_sources=(),
                read_semantics=read_sem,
            )
        return None

    # 3. MARKET_INDEX SSE three-way identity cross-validation (Contract §1.3(3) R-06 & OPEN-M03-IDX-ID)
    if target.object_type is ObjectType.MARKET_INDEX:
        m = _INDEX_ID_RE.fullmatch(target.object_id)
        id_ok = (
            m is not None
            and target.exchange == "SSE"
            and (target.object_id, m.group(1), m.group(2))
            in APPROVED_SSE_INDEX_IDENTITIES
        )
        rows_ok = True
        if id_ok and index_daily_result is not None:
            for row in index_daily_result.rows:
                if (
                    row.index_id != target.object_id
                    or (row.index_id, row.market, row.index_code)
                    not in APPROVED_SSE_INDEX_IDENTITIES
                ):
                    rows_ok = False
                    break
        if not id_ok or not rows_ok:
            return _build_unavailable_object_result(
                request=request,
                target=target,
                status=CompositeStatus.BLOCKED,
                reason_code="BLOCKED_SOURCE_PERMISSION",
                diagnostics=(
                    Diagnostic(
                        code="BLOCKED_SOURCE_PERMISSION",
                        message=(
                            f"INDEX_MARKET_IDENTITY_NOT_SSE_OR_UNVERIFIED: "
                            f"exchange={target.exchange!r}, object_id={target.object_id!r}"
                        ),
                        field="object_id",
                        key=(target.object_id,),
                    ),
                    Diagnostic(
                        code="INDEX_MARKET_IDENTITY_NOT_SSE_OR_UNVERIFIED",
                        message="market index identity is not in approved SSE identity baseline",
                        field="object_id",
                        key=(target.object_id,),
                    ),
                ),
                provenance_sources=(),
                read_semantics=read_sem,
            )
        return None

    # 4. THEME_INDEX (Contract §1.4(1) M-01)
    if target.object_type is ObjectType.THEME_INDEX:
        if target.exchange != "SSE":
            return _build_unavailable_object_result(
                request=request,
                target=target,
                status=CompositeStatus.BLOCKED,
                reason_code="BLOCKED_SOURCE_PERMISSION",
                diagnostics=(
                    Diagnostic(
                        code="BLOCKED_SOURCE_PERMISSION",
                        message=f"non-SSE theme index blocked: exchange={target.exchange!r}",
                        field="exchange",
                        key=(target.object_id,),
                    ),
                ),
                provenance_sources=(),
                read_semantics=read_sem,
            )
        return _build_unavailable_object_result(
            request=request,
            target=target,
            status=CompositeStatus.NOT_EVALUABLE,
            reason_code="M03_THEME_SERIES_UNAVAILABLE",
            diagnostics=(
                Diagnostic(
                    code="M03_THEME_SERIES_UNAVAILABLE",
                    message="no approved upstream theme index price series producer in Phase 1A",
                    field="object_type",
                    key=(target.object_id,),
                ),
            ),
            provenance_sources=(),
            read_semantics=read_sem,
        )

    return _build_unavailable_object_result(
        request=request,
        target=target,
        status=CompositeStatus.FAILED,
        reason_code="M03_INVALID_OBJECT_TYPE",
        diagnostics=(
            Diagnostic(
                code="M03_INVALID_OBJECT_TYPE",
                message=f"unsupported object_type={target.object_type!r}",
            ),
        ),
        provenance_sources=(),
        read_semantics=read_sem,
    )


def _has_non_ignored_equity_daily_partial(
    diags: Sequence[Diagnostic], open_date_strs: set[str]
) -> bool:
    for d in diags:
        if d.code == "UNKNOWN_NAME":
            continue
        if d.code == "MISSING_REQUESTED_KEY":
            kstr = _extract_diag_key_str(d)
            if kstr is not None and "@" in kstr:
                _, dstr = kstr.rsplit("@", 1)
                if dstr not in open_date_strs:
                    continue
            else:
                continue
        return True
    return False


def _has_non_ignored_adj_partial(
    diags: Sequence[Diagnostic], open_date_strs: set[str]
) -> bool:
    for d in diags:
        if d.code == "MISSING_REQUESTED_KEY":
            kstr = _extract_diag_key_str(d)
            if kstr is not None and "@" in kstr:
                _, dstr = kstr.rsplit("@", 1)
                if dstr not in open_date_strs:
                    continue
            else:
                continue
        return True
    return False


def _evaluate_equity_object(
    *,
    request: M03AnalysisRequest,
    target: M03TargetSpec,
    cal_result: ReadResult[CalendarRow],
    cal_ev: CompletenessEvidence,
    open_trading_dates: tuple[date, ...],
    eq_result: ReadResult[EquityDailyRow],
    adj_result: ReadResult[AdjustmentFactorRow],
    basic_result: ReadResult[EquityBasicRow],
) -> M03ObjectResult:
    cutoff_utc = request.cutoff_at.astimezone(timezone.utc)
    analysis_date = request.analysis_date
    snap_map = dict(request.input_snapshot_refs)
    pset = request.parameter_set
    periods = tuple(sorted(pset.ma_periods))
    price_basis = f"QFQ@{analysis_date.isoformat()}"
    expected_keys = tuple(
        f"{target.object_id}@{d.isoformat()}" for d in open_trading_dates
    )
    open_date_strs = {d.isoformat() for d in open_trading_dates}
    anchor_key = f"{target.object_id}@{analysis_date.isoformat()}"
    observed_days = len(open_trading_dates)

    # Strict PIT check (Contract §2.3(3), U-M03-05)
    if request.strict_pit:
        pit_diags: list[Diagnostic] = []
        for src_res in (eq_result, adj_result, basic_result):
            pit_diags.extend(src_res.diagnostics)
        if not any(d.code == "UNKNOWN_KNOWN_AT" for d in pit_diags):
            pit_diags.append(
                Diagnostic(
                    code="UNKNOWN_KNOWN_AT",
                    message="strict_pit=True rejected: upstream rows lack known_at provenance",
                    field="strict_pit",
                    key=(target.object_id, analysis_date),
                )
            )
        prov_sources = (
            M03InputSourceProvenance(
                capability_id=INPUT_CAP_CALENDAR,
                source=cal_result.source,
                source_versions=(),
                pit_semantics=cal_result.read_semantics,
                input_quality=cal_ev.source_quality,
                row_count=len(cal_result.rows),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=snap_map.get(INPUT_CAP_CALENDAR),
                provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
            ),
            M03InputSourceProvenance(
                capability_id=INPUT_CAP_EQUITY_ADJ_FACTOR,
                source=adj_result.source,
                source_versions=(),
                pit_semantics="PIT_REJECTED",
                input_quality=InputQuality.UNKNOWN,
                row_count=len(adj_result.rows),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=snap_map.get(INPUT_CAP_EQUITY_ADJ_FACTOR),
                provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
            ),
            M03InputSourceProvenance(
                capability_id=INPUT_CAP_EQUITY_BASIC,
                source=basic_result.source,
                source_versions=(),
                pit_semantics="PIT_REJECTED",
                input_quality=InputQuality.UNKNOWN,
                row_count=len(basic_result.rows),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=snap_map.get(INPUT_CAP_EQUITY_BASIC),
                provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
            ),
            M03InputSourceProvenance(
                capability_id=INPUT_CAP_EQUITY_DAILY,
                source=eq_result.source,
                source_versions=(),
                pit_semantics="PIT_REJECTED",
                input_quality=InputQuality.UNKNOWN,
                row_count=len(eq_result.rows),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=snap_map.get(INPUT_CAP_EQUITY_DAILY),
                provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
            ),
        )
        return _build_unavailable_object_result(
            request=request,
            target=target,
            status=CompositeStatus.UNKNOWN,
            reason_code="UNKNOWN_KNOWN_AT",
            diagnostics=pit_diags,
            provenance_sources=prov_sources,
            read_semantics="PIT_REJECTED",
            calendar_evidence=cal_ev,
        )

    # Index rows by key & check duplicates
    eq_rows_by_date: dict[date, list[EquityDailyRow]] = {}
    eq_row_keys: list[str] = []
    for r in eq_result.rows:
        eq_row_keys.append(f"{r.stock_id}@{r.trade_date.isoformat()}")
        if r.stock_id == target.object_id:
            eq_rows_by_date.setdefault(r.trade_date, []).append(r)

    adj_rows_by_date: dict[date, list[AdjustmentFactorRow]] = {}
    adj_row_keys: list[str] = []
    adj_non_positive = False
    for r in adj_result.rows:
        adj_row_keys.append(f"{r.stock_id}@{r.trade_date.isoformat()}")
        if r.stock_id == target.object_id:
            adj_rows_by_date.setdefault(r.trade_date, []).append(r)
            fac = _finite_decimal(r.factor)
            if fac is None or fac <= 0:
                adj_non_positive = True

    basic_rows_by_date: dict[date, list[EquityBasicRow]] = {}
    basic_row_keys: list[str] = []
    for r in basic_result.rows:
        basic_row_keys.append(f"{r.stock_id}@{r.trade_date.isoformat()}")
        if r.stock_id == target.object_id:
            basic_rows_by_date.setdefault(r.trade_date, []).append(r)

    # Object-level contiguous trailing observed trading days ending at analysis_date (P2-02)
    trailing_valid_days = 0
    for d in reversed(open_trading_dates):
        eq_d = eq_rows_by_date.get(d, ())
        adj_d = adj_rows_by_date.get(d, ())
        if (
            len(eq_d) == 1
            and _finite_decimal(eq_d[0].close) is not None
            and len(adj_d) == 1
            and (_finite_decimal(adj_d[0].factor) or Decimal("0")) > 0
        ):
            trailing_valid_days += 1
        else:
            break

    # Window checks for RC-03.1 and RC-03.2
    rc1_window_checks = tuple(
        ObjectWindowCheck(
            object_id=target.object_id,
            metric_name=f"ma{p}",
            required_window=p,
            observed_trading_days=trailing_valid_days,
            satisfied=trailing_valid_days >= p,
        )
        for p in periods
    )
    rc2_window_checks = (
        ObjectWindowCheck(
            object_id=target.object_id,
            metric_name="daily_volume_price_on_t",
            required_window=1,
            observed_trading_days=observed_days
            if len(eq_rows_by_date.get(analysis_date, ())) == 1
            and len(eq_rows_by_date) == observed_days
            else trailing_valid_days,
            satisfied=trailing_valid_days >= 1,
        ),
    )

    # Check local nulls on consumed fields
    eq_anchor_rows = eq_rows_by_date.get(analysis_date, [])
    eq_anchor = eq_anchor_rows[0] if len(eq_anchor_rows) == 1 else None
    eq_local_partial = False
    if eq_anchor is not None:
        if (
            _finite_decimal(eq_anchor.close) is None
            or _finite_decimal(eq_anchor.volume_shou) is None
            or _finite_decimal(eq_anchor.amount_yuan) is None
        ):
            eq_local_partial = True

    basic_anchor_rows = basic_rows_by_date.get(analysis_date, [])
    basic_anchor = basic_anchor_rows[0] if len(basic_anchor_rows) == 1 else None
    volume_ratio_null_on_t = (
        basic_anchor is not None and _finite_decimal(basic_anchor.volume_ratio) is None
    )
    basic_local_partial = volume_ratio_null_on_t or (
        basic_anchor is not None
        and (
            _finite_decimal(basic_anchor.turnover_rate_pct) is None
            or _finite_decimal(basic_anchor.turnover_rate_f_pct) is None
        )
    )

    # Check adj factor missing on anchor T or on any traded day, or non-positive anywhere (M03-S03)
    adj_upstream_q = _map_input_quality(adj_result.quality)
    adj_missing_on_t = len(adj_rows_by_date.get(analysis_date, ())) != 1
    adj_missing_on_traded_day = any(
        len(eq_rows_by_date.get(d, ())) == 1 and len(adj_rows_by_date.get(d, ())) != 1
        for d in open_trading_dates
    )
    adj_local_unknown = (
        adj_non_positive
        or any(d.code == "INVALID_ADJUSTMENT_FACTOR" for d in adj_result.diagnostics)
        or (
            adj_upstream_q not in (InputQuality.FAILED, InputQuality.BLOCKED)
            and (adj_missing_on_t or adj_missing_on_traded_day)
        )
    )

    eq_ev_rc1, eq_key_diags = _build_key_evidence(
        capability_id=INPUT_CAP_EQUITY_DAILY,
        expected_members=(target.object_id,),
        expected_keys=expected_keys,
        row_keys=eq_row_keys,
        upstream_diagnostics=eq_result.diagnostics,
        upstream_quality=_map_input_quality(eq_result.quality),
        anchor_key=anchor_key,
        window_checks=rc1_window_checks,
        local_partial=eq_local_partial,
        ignore_upstream_partial_reason=not _has_non_ignored_equity_daily_partial(
            eq_result.diagnostics, open_date_strs
        ),
    )
    eq_ev_rc2 = replace(eq_ev_rc1, window_checks=rc2_window_checks)

    adj_ev, adj_key_diags = _build_key_evidence(
        capability_id=INPUT_CAP_EQUITY_ADJ_FACTOR,
        expected_members=(target.object_id,),
        expected_keys=expected_keys,
        row_keys=adj_row_keys,
        upstream_diagnostics=adj_result.diagnostics,
        upstream_quality=adj_upstream_q,
        anchor_key=anchor_key,
        window_checks=rc1_window_checks,
        local_unknown=adj_local_unknown,
        ignore_upstream_partial_reason=not _has_non_ignored_adj_partial(
            adj_result.diagnostics, open_date_strs
        ),
    )

    basic_ev, basic_key_diags = _build_key_evidence(
        capability_id=INPUT_CAP_EQUITY_BASIC,
        expected_members=(target.object_id,),
        expected_keys=expected_keys,
        row_keys=basic_row_keys,
        upstream_diagnostics=basic_result.diagnostics,
        upstream_quality=_map_input_quality(basic_result.quality),
        anchor_key=anchor_key,
        window_checks=rc2_window_checks,
        local_partial=basic_local_partial,
    )

    # Collect actionable diagnostics
    top_diags: list[Diagnostic] = []
    rc1_diags: list[Diagnostic] = []
    rc2_diags: list[Diagnostic] = []

    def _keep_actionable(diags: Sequence[Diagnostic], *, is_eq_daily: bool = False) -> list[Diagnostic]:
        kept: list[Diagnostic] = []
        for d in diags:
            if is_eq_daily and d.code == "UNKNOWN_NAME":
                continue
            if d.code == "MISSING_REQUESTED_KEY":
                kstr = _extract_diag_key_str(d)
                if kstr is not None and "@" in kstr:
                    _, dstr = kstr.rsplit("@", 1)
                    if dstr not in open_date_strs:
                        continue
            kept.append(d)
        return kept

    eq_actionable = _keep_actionable(eq_result.diagnostics, is_eq_daily=True) + list(eq_key_diags)
    adj_actionable = _keep_actionable(adj_result.diagnostics) + list(adj_key_diags)
    basic_actionable = _keep_actionable(basic_result.diagnostics) + list(basic_key_diags)
    rc1_diags.extend(eq_actionable)
    rc1_diags.extend(adj_actionable)
    rc2_diags.extend(eq_actionable)
    rc2_diags.extend(basic_actionable)
    for d in (*eq_key_diags, *adj_key_diags, *basic_key_diags):
        if d.code in ("CONFLICT_DUPLICATE_KEY", "EXTRA_RETURNED_KEY"):
            top_diags.append(d)

    # ---------------- RC-03.1 Calculation ----------------
    rc1_sources_q = (cal_ev.source_quality, eq_ev_rc1.source_quality, adj_ev.source_quality)
    rc1_input_quality = _worst_input_quality(rc1_sources_q)

    raw_closes_by_date: dict[date, Decimal | None] = {}
    for d in open_trading_dates:
        rows_d = eq_rows_by_date.get(d, ())
        raw_closes_by_date[d] = (
            _finite_decimal(rows_d[0].close) if len(rows_d) == 1 else None
        )

    factors_by_date: dict[date, Decimal | None] = {}
    for d in open_trading_dates:
        rows_d = adj_rows_by_date.get(d, ())
        factors_by_date[d] = (
            _finite_decimal(rows_d[0].factor) if len(rows_d) == 1 else None
        )

    rc1_failed = eq_ev_rc1.source_quality is InputQuality.FAILED or adj_ev.source_quality is InputQuality.FAILED
    rc1_blocked = eq_ev_rc1.source_quality is InputQuality.BLOCKED or adj_ev.source_quality is InputQuality.BLOCKED

    qfq_by_date: dict[date, Decimal] | None = None
    qfq_fail_reason: str | None = None

    if rc1_failed:
        close_metric: MetricValue[Decimal] = MetricValue(
            None, FieldStatus.FAILED, "FAILED_SOURCE", "CNY/share"
        )
        ma_metrics = tuple(
            (p, MetricValue(None, FieldStatus.FAILED, "FAILED_SOURCE", "CNY/share"))
            for p in periods
        )
        rc5_metric: MetricValue[bool] = MetricValue(
            None, FieldStatus.FAILED, "FAILED_SOURCE", "bool"
        )
    elif rc1_blocked:
        close_metric = MetricValue(
            None, FieldStatus.BLOCKED, "BLOCKED_SOURCE_PERMISSION", "CNY/share"
        )
        ma_metrics = tuple(
            (
                p,
                MetricValue(
                    None, FieldStatus.BLOCKED, "BLOCKED_SOURCE_PERMISSION", "CNY/share"
                ),
            )
            for p in periods
        )
        rc5_metric = MetricValue(
            None, FieldStatus.BLOCKED, "BLOCKED_SOURCE_PERMISSION", "bool"
        )
    else:
        # Check for equity daily duplicate/extra conflict or adj factor failure
        if (
            eq_ev_rc1.duplicate_keys
            or eq_ev_rc1.extra_keys
            or adj_ev.duplicate_keys
            or adj_ev.extra_keys
        ):
            conflict_code = (
                "CONFLICT_DUPLICATE_KEY"
                if (eq_ev_rc1.duplicate_keys or adj_ev.duplicate_keys)
                else "EXTRA_RETURNED_KEY"
            )
            close_metric = MetricValue(None, FieldStatus.UNKNOWN, conflict_code, "CNY/share")
            ma_metrics = tuple(
                (p, MetricValue(None, FieldStatus.UNKNOWN, conflict_code, "CNY/share"))
                for p in periods
            )
            rc5_metric = MetricValue(None, FieldStatus.UNKNOWN, conflict_code, "bool")
        else:
            # First validate adjustment factors explicitly before computing QFQ
            qfq_by_date, qfq_fail_reason = compute_qfq_series(
                raw_closes_by_date,
                factors_by_date,
                open_trading_dates=open_trading_dates,
                anchor_date=analysis_date,
            )
            if qfq_by_date is None:
                reason = qfq_fail_reason or "ADJUSTMENT_INPUT_MISSING_OR_INVALID"
                top_diags.append(
                    Diagnostic(
                        code=reason,
                        message=f"QFQ price computation failed closed: {reason}",
                        field="adj_factor",
                        key=(target.object_id, analysis_date),
                    )
                )
                close_metric = MetricValue(None, FieldStatus.UNKNOWN, reason, "CNY/share")
                ma_metrics = tuple(
                    (p, MetricValue(None, FieldStatus.UNKNOWN, reason, "CNY/share"))
                    for p in periods
                )
                rc5_metric = MetricValue(None, FieldStatus.UNKNOWN, reason, "bool")
            else:
                ordered_qfq = [qfq_by_date[d] for d in sorted(qfq_by_date)]
                valid_len = len(ordered_qfq)
                close_qfq = quantize_derived(qfq_by_date[analysis_date])
                close_metric = MetricValue(
                    close_qfq, FieldStatus.VALID, None, "CNY/share"
                )
                ma_list: list[tuple[int, MetricValue[Decimal]]] = []
                ma10_metric: MetricValue[Decimal] | None = None
                for p in periods:
                    if valid_len >= p:
                        val = compute_sma(ordered_qfq, p)
                        mv = MetricValue(val, FieldStatus.VALID, None, "CNY/share")
                    else:
                        mv = MetricValue(
                            None,
                            FieldStatus.NOT_EVALUABLE,
                            "WINDOW_INSUFFICIENT",
                            "CNY/share",
                        )
                    ma_list.append((p, mv))
                    if p == 10:
                        ma10_metric = mv
                ma_metrics = tuple(ma_list)
                if (
                    ma10_metric is not None
                    and ma10_metric.status is FieldStatus.VALID
                    and ma10_metric.value is not None
                ):
                    rc5_metric = MetricValue(
                        close_qfq < ma10_metric.value,
                        FieldStatus.VALID,
                        None,
                        "bool",
                    )
                else:
                    rc5_metric = MetricValue(
                        None,
                        FieldStatus.NOT_EVALUABLE,
                        "WINDOW_INSUFFICIENT",
                        "bool",
                    )

    idx_ret_metric = MetricValue(
        None, FieldStatus.NOT_APPLICABLE, "EQUITY_OBJECT_NOT_APPLICABLE", "ratio"
    )
    slope_metric: MetricValue[Decimal] = MetricValue(
        None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", None
    )
    rs_metric: MetricValue[Decimal] = MetricValue(
        None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", None
    )

    rc1_f_req = (
        close_metric.status,
        *(mv.status for _, mv in ma_metrics),
        rc5_metric.status,
    )
    rc1_f_opt = (slope_metric.status, rs_metric.status)
    rc1_f_na = (idx_ret_metric.status,)

    rc1_status = evaluate_sub_result_status(
        f_req=rc1_f_req,
        f_opt=rc1_f_opt,
        f_not_applicable=rc1_f_na,
        required_source_qualities=(eq_ev_rc1.source_quality, adj_ev.source_quality),
        window_checks=rc1_window_checks,
    )

    rc1_limitations: list[str] = ["SLOPE_AND_RS_PARAMS_TBD"]
    unsatisfied_periods = [
        wc.required_window for wc in rc1_window_checks if not wc.satisfied
    ]
    if unsatisfied_periods:
        rc1_limitations.append(f"WINDOW_LT_{min(unsatisfied_periods)}")

    rc03_1 = RC031MaTrendSubResult(
        status=rc1_status,
        input_quality=rc1_input_quality,
        price_basis=price_basis,
        completeness_evidences=(cal_ev, adj_ev, eq_ev_rc1),
        factual_metrics=RC031FactualMetrics(
            close_value=close_metric,
            ma_values=ma_metrics,
            rc5_below_ma10=rc5_metric,
            index_period_return=idx_ret_metric,
            slope_metric=slope_metric,
            rs_metric=rs_metric,
        ),
        semantic_assessment=SemanticAssessment(
            status=FieldStatus.NOT_EVALUABLE,
            summary_tags=(),
            limitations=tuple(sorted(set(rc1_limitations))),
            diagnostics=(),
        ),
        diagnostics=tuple(rc1_diags),
    )

    # ---------------- RC-03.2 Calculation ----------------
    rc2_sources_q = (cal_ev.source_quality, basic_ev.source_quality, eq_ev_rc2.source_quality)
    rc2_input_quality = _worst_input_quality(rc2_sources_q)

    def _raw_field(
        row: Any,
        attr: str,
        unit: str,
        src_q: InputQuality,
    ) -> MetricValue[Decimal]:
        if src_q is InputQuality.FAILED:
            return MetricValue(None, FieldStatus.FAILED, "FAILED_SOURCE", unit)
        if src_q is InputQuality.BLOCKED:
            return MetricValue(None, FieldStatus.BLOCKED, "BLOCKED_SOURCE_PERMISSION", unit)
        if row is None:
            return MetricValue(
                None,
                FieldStatus.UNKNOWN,
                "CONFLICT_DUPLICATE_KEY"
                if (
                    (attr in ("volume_shou", "amount_yuan") and eq_ev_rc2.duplicate_keys)
                    or (
                        attr in ("turnover_rate_pct", "turnover_rate_f_pct", "volume_ratio")
                        and basic_ev.duplicate_keys
                    )
                )
                else "MISSING_ON_ANCHOR_DATE",
                unit,
            )
        val = _finite_decimal(getattr(row, attr))
        if val is None:
            return MetricValue(None, FieldStatus.UNKNOWN, "SOURCE_VALUE_NULL", unit)
        return MetricValue(val, FieldStatus.VALID, None, unit)

    vol_metric = _raw_field(
        eq_anchor if not eq_ev_rc2.duplicate_keys else None,
        "volume_shou",
        "shou",
        eq_ev_rc2.source_quality,
    )
    amt_metric = _raw_field(
        eq_anchor if not eq_ev_rc2.duplicate_keys else None,
        "amount_yuan",
        "CNY",
        eq_ev_rc2.source_quality,
    )
    tr_metric = _raw_field(
        basic_anchor if not basic_ev.duplicate_keys else None,
        "turnover_rate_pct",
        "percent",
        basic_ev.source_quality,
    )
    trf_metric = _raw_field(
        basic_anchor if not basic_ev.duplicate_keys else None,
        "turnover_rate_f_pct",
        "percent",
        basic_ev.source_quality,
    )
    vr_metric = _raw_field(
        basic_anchor if not basic_ev.duplicate_keys else None,
        "volume_ratio",
        "dimensionless",
        basic_ev.source_quality,
    )
    vol_rel_ma_metric: MetricValue[Decimal] = MetricValue(
        None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", "ratio"
    )
    hv_bar_metric: MetricValue[bool] = MetricValue(
        None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", "bool"
    )

    rc2_f_req = (
        vol_metric.status,
        amt_metric.status,
        tr_metric.status,
        trf_metric.status,
    )
    rc2_f_opt = (vr_metric.status, vol_rel_ma_metric.status, hv_bar_metric.status)

    rc2_status = evaluate_sub_result_status(
        f_req=rc2_f_req,
        f_opt=rc2_f_opt,
        f_not_applicable=(),
        required_source_qualities=(eq_ev_rc2.source_quality, basic_ev.source_quality),
        window_checks=rc2_window_checks,
    )

    rc2_limitations: list[str] = ["VOL_MA_AND_HV_PARAMS_TBD"]
    if volume_ratio_null_on_t or vr_metric.status is FieldStatus.UNKNOWN:
        rc2_limitations.append("VOLUME_RATIO_NULL")

    rc03_2 = RC032VolumePriceSubResult(
        status=rc2_status,
        input_quality=rc2_input_quality,
        volume_unit="shou",
        turnover_applicability="APPLICABLE_DUAL_BASIS",
        completeness_evidences=(cal_ev, basic_ev, eq_ev_rc2),
        factual_metrics=RC032FactualMetrics(
            volume_value=vol_metric,
            amount_yuan=amt_metric,
            turnover_rate_pct=tr_metric,
            turnover_rate_f_pct=trf_metric,
            volume_ratio=vr_metric,
            volume_relative_ma=vol_rel_ma_metric,
            high_volume_bar=hv_bar_metric,
        ),
        semantic_assessment=SemanticAssessment(
            status=FieldStatus.NOT_EVALUABLE,
            summary_tags=(),
            limitations=tuple(sorted(set(rc2_limitations))),
            diagnostics=(),
        ),
        diagnostics=tuple(rc2_diags),
    )

    # ---------------- L3 -> L4 -> L5 Synthesis & Provenance ----------------
    decision = synthesize_status(
        entries=(
            CapabilityStatusEntry(
                CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, rc1_status
            ),
            CapabilityStatusEntry(
                CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, rc2_status
            ),
        ),
        deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        enforce_phase1a_deferred=True,
    )

    basic_prov_lim = (
        f"VOLUME_RATIO_NULL_ON_T;{_UPSTREAM_PROVENANCE_NOTE}"
        if volume_ratio_null_on_t
        else _UPSTREAM_PROVENANCE_NOTE
    )

    provenance = M03ProvenanceRecord(
        m01_contract_version=M01_CONTRACT_VERSION,
        read_semantics="CURRENT_READ",
        strict_pit=False,
        input_sources=(
            M03InputSourceProvenance(
                capability_id=INPUT_CAP_CALENDAR,
                source=cal_result.source,
                source_versions=(),
                pit_semantics=cal_result.read_semantics,
                input_quality=cal_ev.source_quality,
                row_count=len(cal_result.rows),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=snap_map.get(INPUT_CAP_CALENDAR),
                provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
            ),
            M03InputSourceProvenance(
                capability_id=INPUT_CAP_EQUITY_ADJ_FACTOR,
                source=adj_result.source,
                source_versions=(),
                pit_semantics=adj_result.read_semantics,
                input_quality=adj_ev.source_quality,
                row_count=len(adj_result.rows),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=snap_map.get(INPUT_CAP_EQUITY_ADJ_FACTOR),
                provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
            ),
            M03InputSourceProvenance(
                capability_id=INPUT_CAP_EQUITY_BASIC,
                source=basic_result.source,
                source_versions=(),
                pit_semantics=basic_result.read_semantics,
                input_quality=basic_ev.source_quality,
                row_count=len(basic_result.rows),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=snap_map.get(INPUT_CAP_EQUITY_BASIC),
                provenance_limitation=basic_prov_lim,
            ),
            M03InputSourceProvenance(
                capability_id=INPUT_CAP_EQUITY_DAILY,
                source=eq_result.source,
                source_versions=(),
                pit_semantics=eq_result.read_semantics,
                input_quality=eq_ev_rc1.source_quality,
                row_count=len(eq_result.rows),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=snap_map.get(INPUT_CAP_EQUITY_DAILY),
                provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
            ),
        ),
    )

    all_top_diags = tuple(top_diags) + decision.diagnostics
    draft = M03ObjectResult(
        analysis_date=analysis_date,
        cutoff_at=cutoff_utc,
        object_id=target.object_id,
        object_type=target.object_type,
        exchange=target.exchange,
        price_basis=price_basis,
        contract_version=request.contract_version,
        parameter_version=pset.parameter_version,
        content_digest="",
        composite_status=decision.composite_status,
        digest_publish_eligibility=decision.publish_eligibility,
        publish_eligibility=decision.publish_eligibility,
        result_usage=decision.result_usage,
        rc03_1=rc03_1,
        rc03_2=rc03_2,
        deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        provenance=provenance,
        diagnostics=all_top_diags,
    )
    return replace(draft, content_digest=compute_content_digest(draft))


def _evaluate_market_index_object(
    *,
    request: M03AnalysisRequest,
    target: M03TargetSpec,
    cal_result: ReadResult[CalendarRow],
    cal_ev: CompletenessEvidence,
    open_trading_dates: tuple[date, ...],
    idx_result: ReadResult[IndexDailyRow],
) -> M03ObjectResult:
    cutoff_utc = request.cutoff_at.astimezone(timezone.utc)
    analysis_date = request.analysis_date
    snap_map = dict(request.input_snapshot_refs)
    pset = request.parameter_set
    periods = tuple(sorted(pset.ma_periods))
    expected_keys = tuple(
        f"{target.object_id}@{d.isoformat()}" for d in open_trading_dates
    )
    anchor_key = f"{target.object_id}@{analysis_date.isoformat()}"
    observed_days = len(open_trading_dates)

    # Re-verify SSE three-way identity on returned IndexDailyRows (R-06)
    identity_rejected = _check_target_preconditions(
        request, target, index_daily_result=idx_result
    )
    if identity_rejected is not None:
        return identity_rejected

    # Strict PIT fail-closed on market index (index_daily_kline has no known_at)
    if request.strict_pit and idx_result.read_semantics != "PIT":
        return _build_unavailable_object_result(
            request=request,
            target=target,
            status=CompositeStatus.UNKNOWN,
            reason_code="UNKNOWN_KNOWN_AT",
            diagnostics=(
                Diagnostic(
                    code="UNKNOWN_KNOWN_AT",
                    message="strict_pit=True rejected: index_daily_kline lacks known_at provenance",
                    field="strict_pit",
                    key=(target.object_id, analysis_date),
                ),
            ),
            provenance_sources=(
                M03InputSourceProvenance(
                    capability_id=INPUT_CAP_CALENDAR,
                    source=cal_result.source,
                    source_versions=(),
                    pit_semantics=cal_result.read_semantics,
                    input_quality=cal_ev.source_quality,
                    row_count=len(cal_result.rows),
                    available_at_min=None,
                    available_at_max=None,
                    input_snapshot_ref=snap_map.get(INPUT_CAP_CALENDAR),
                    provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
                ),
                M03InputSourceProvenance(
                    capability_id=INPUT_CAP_INDEX_DAILY,
                    source=idx_result.source,
                    source_versions=(),
                    pit_semantics="PIT_REJECTED",
                    input_quality=InputQuality.UNKNOWN,
                    row_count=len(idx_result.rows),
                    available_at_min=None,
                    available_at_max=None,
                    input_snapshot_ref=snap_map.get(INPUT_CAP_INDEX_DAILY),
                    provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
                ),
            ),
            read_semantics="PIT_REJECTED",
            calendar_evidence=cal_ev,
        )

    idx_rows_by_date: dict[date, list[IndexDailyRow]] = {}
    idx_row_keys: list[str] = []
    for r in idx_result.rows:
        idx_row_keys.append(f"{r.index_id}@{r.trade_date.isoformat()}")
        if r.index_id == target.object_id:
            idx_rows_by_date.setdefault(r.trade_date, []).append(r)

    rc1_window_checks = tuple(
        ObjectWindowCheck(
            object_id=target.object_id,
            metric_name=f"ma{p}",
            required_window=p,
            observed_trading_days=observed_days,
            satisfied=observed_days >= p,
        )
        for p in periods
    )
    rc2_window_checks = (
        ObjectWindowCheck(
            object_id=target.object_id,
            metric_name="daily_volume_price_on_t",
            required_window=1,
            observed_trading_days=observed_days,
            satisfied=observed_days >= 1,
        ),
    )

    # Index daily always has blocked B-fields (pre_close/pct_chg/amount) -> local_partial=True
    idx_ev_rc1, idx_key_diags = _build_key_evidence(
        capability_id=INPUT_CAP_INDEX_DAILY,
        expected_members=(target.object_id,),
        expected_keys=expected_keys,
        row_keys=idx_row_keys,
        upstream_diagnostics=idx_result.diagnostics,
        upstream_quality=_map_input_quality(idx_result.quality),
        anchor_key=anchor_key,
        window_checks=rc1_window_checks,
        local_partial=True,
        ignore_upstream_partial_reason=True,
    )
    idx_ev_rc2 = replace(idx_ev_rc1, window_checks=rc2_window_checks)

    idx_failed = idx_ev_rc1.source_quality is InputQuality.FAILED
    idx_blocked = idx_ev_rc1.source_quality is InputQuality.BLOCKED
    idx_conflict = bool(idx_ev_rc1.duplicate_keys) or bool(idx_ev_rc1.extra_keys)

    if idx_failed:
        close_metric: MetricValue[Decimal] = MetricValue(
            None, FieldStatus.FAILED, "FAILED_SOURCE", "index-point"
        )
        ma_metrics = tuple(
            (p, MetricValue(None, FieldStatus.FAILED, "FAILED_SOURCE", "index-point"))
            for p in periods
        )
        idx_ret_metric: MetricValue[Decimal] = MetricValue(
            None, FieldStatus.FAILED, "FAILED_SOURCE", "ratio"
        )
        vol_metric: MetricValue[Decimal] = MetricValue(
            None, FieldStatus.FAILED, "FAILED_SOURCE", "UNKNOWN"
        )
    elif idx_blocked:
        close_metric = MetricValue(
            None, FieldStatus.BLOCKED, "BLOCKED_SOURCE_PERMISSION", "index-point"
        )
        ma_metrics = tuple(
            (
                p,
                MetricValue(
                    None,
                    FieldStatus.BLOCKED,
                    "BLOCKED_SOURCE_PERMISSION",
                    "index-point",
                ),
            )
            for p in periods
        )
        idx_ret_metric = MetricValue(
            None, FieldStatus.BLOCKED, "BLOCKED_SOURCE_PERMISSION", "ratio"
        )
        vol_metric = MetricValue(
            None, FieldStatus.BLOCKED, "BLOCKED_SOURCE_PERMISSION", "UNKNOWN"
        )
    elif idx_conflict:
        code = (
            "CONFLICT_DUPLICATE_KEY"
            if idx_ev_rc1.duplicate_keys
            else "EXTRA_RETURNED_KEY"
        )
        close_metric = MetricValue(None, FieldStatus.UNKNOWN, code, "index-point")
        ma_metrics = tuple(
            (p, MetricValue(None, FieldStatus.UNKNOWN, code, "index-point"))
            for p in periods
        )
        idx_ret_metric = MetricValue(None, FieldStatus.UNKNOWN, code, "ratio")
        vol_metric = MetricValue(None, FieldStatus.UNKNOWN, code, "UNKNOWN")
    else:
        closes_by_date: dict[date, Decimal | None] = {}
        for d in open_trading_dates:
            rows_d = idx_rows_by_date.get(d, ())
            closes_by_date[d] = (
                _finite_decimal(rows_d[0].close) if len(rows_d) == 1 else None
            )

        curr_close = closes_by_date.get(analysis_date)
        if curr_close is None:
            close_metric = MetricValue(
                None, FieldStatus.UNKNOWN, "MISSING_ON_ANCHOR_DATE", "index-point"
            )
        else:
            close_metric = MetricValue(
                quantize_derived(curr_close), FieldStatus.VALID, None, "index-point"
            )

        ma_list: list[tuple[int, MetricValue[Decimal]]] = []
        for p in periods:
            if observed_days < p:
                ma_list.append(
                    (
                        p,
                        MetricValue(
                            None,
                            FieldStatus.NOT_EVALUABLE,
                            "WINDOW_INSUFFICIENT",
                            "index-point",
                        ),
                    )
                )
            else:
                window_dates = open_trading_dates[-p:]
                window_vals = [closes_by_date.get(d) for d in window_dates]
                if any(v is None for v in window_vals):
                    ma_list.append(
                        (
                            p,
                            MetricValue(
                                None,
                                FieldStatus.UNKNOWN,
                                "MISSING_WINDOW_VALUE",
                                "index-point",
                            ),
                        )
                    )
                else:
                    val = compute_sma([v for v in window_vals if v is not None], p)
                    ma_list.append(
                        (p, MetricValue(val, FieldStatus.VALID, None, "index-point"))
                    )
        ma_metrics = tuple(ma_list)

        # k=1 adjacent trading day return (R-20)
        if observed_days >= 2:
            prev_date = open_trading_dates[-2]
            prev_close = closes_by_date.get(prev_date)
        else:
            prev_close = None
        idx_ret_metric = compute_index_adjacent_return(prev_close, curr_close)

        anchor_rows = idx_rows_by_date.get(analysis_date, ())
        anchor_row = anchor_rows[0] if len(anchor_rows) == 1 else None
        raw_vol = _finite_decimal(anchor_row.volume_raw) if anchor_row is not None else None
        if raw_vol is None:
            vol_metric = MetricValue(
                None, FieldStatus.UNKNOWN, "MISSING_ON_ANCHOR_DATE", "UNKNOWN"
            )
        else:
            vol_metric = MetricValue(
                raw_vol, FieldStatus.VALID, "VOLUME_UNIT_UNKNOWN", "UNKNOWN"
            )

    rc5_metric: MetricValue[bool] = MetricValue(
        None, FieldStatus.NOT_APPLICABLE, "INDEX_OBJECT_NOT_APPLICABLE", "bool"
    )
    slope_metric: MetricValue[Decimal] = MetricValue(
        None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", None
    )
    rs_metric: MetricValue[Decimal] = MetricValue(
        None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", None
    )

    rc1_status = evaluate_sub_result_status(
        f_req=(
            close_metric.status,
            *(mv.status for _, mv in ma_metrics),
            idx_ret_metric.status,
        ),
        f_opt=(slope_metric.status, rs_metric.status),
        f_not_applicable=(rc5_metric.status,),
        required_source_qualities=(idx_ev_rc1.source_quality,),
        window_checks=rc1_window_checks,
    )

    amt_metric: MetricValue[Decimal] = MetricValue(
        None, FieldStatus.BLOCKED, "BLOCKED_INDEX_B_FIELD_EVIDENCE", "CNY"
    )
    tr_metric: MetricValue[Decimal] = MetricValue(
        None, FieldStatus.NOT_APPLICABLE, "INDEX_OBJECT_NOT_APPLICABLE", "percent"
    )
    trf_metric: MetricValue[Decimal] = MetricValue(
        None, FieldStatus.NOT_APPLICABLE, "INDEX_OBJECT_NOT_APPLICABLE", "percent"
    )
    vr_metric: MetricValue[Decimal] = MetricValue(
        None, FieldStatus.NOT_APPLICABLE, "INDEX_OBJECT_NOT_APPLICABLE", "dimensionless"
    )
    vol_rel_ma_metric: MetricValue[Decimal] = MetricValue(
        None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", "ratio"
    )
    hv_bar_metric: MetricValue[bool] = MetricValue(
        None, FieldStatus.NOT_EVALUABLE, "PARAMETER_TBD", "bool"
    )

    rc2_status = evaluate_sub_result_status(
        f_req=(vol_metric.status,),
        f_opt=(vol_rel_ma_metric.status, hv_bar_metric.status, amt_metric.status),
        f_not_applicable=(tr_metric.status, trf_metric.status, vr_metric.status),
        required_source_qualities=(idx_ev_rc2.source_quality,),
        window_checks=rc2_window_checks,
    )

    rc1_limitations: list[str] = ["SLOPE_AND_RS_PARAMS_TBD"]
    unsatisfied_periods = [
        wc.required_window for wc in rc1_window_checks if not wc.satisfied
    ]
    if unsatisfied_periods:
        rc1_limitations.append(f"WINDOW_LT_{min(unsatisfied_periods)}")

    rc03_1 = RC031MaTrendSubResult(
        status=rc1_status,
        input_quality=_worst_input_quality((cal_ev.source_quality, idx_ev_rc1.source_quality)),
        price_basis="RAW",
        completeness_evidences=(cal_ev, idx_ev_rc1),
        factual_metrics=RC031FactualMetrics(
            close_value=close_metric,
            ma_values=ma_metrics,
            rc5_below_ma10=rc5_metric,
            index_period_return=idx_ret_metric,
            slope_metric=slope_metric,
            rs_metric=rs_metric,
        ),
        semantic_assessment=SemanticAssessment(
            status=FieldStatus.NOT_EVALUABLE,
            summary_tags=(),
            limitations=tuple(sorted(set(rc1_limitations))),
            diagnostics=(),
        ),
        diagnostics=tuple(idx_key_diags),
    )

    rc03_2 = RC032VolumePriceSubResult(
        status=rc2_status,
        input_quality=_worst_input_quality((cal_ev.source_quality, idx_ev_rc2.source_quality)),
        volume_unit="UNKNOWN",
        turnover_applicability="NOT_APPLICABLE",
        completeness_evidences=(cal_ev, idx_ev_rc2),
        factual_metrics=RC032FactualMetrics(
            volume_value=vol_metric,
            amount_yuan=amt_metric,
            turnover_rate_pct=tr_metric,
            turnover_rate_f_pct=trf_metric,
            volume_ratio=vr_metric,
            volume_relative_ma=vol_rel_ma_metric,
            high_volume_bar=hv_bar_metric,
        ),
        semantic_assessment=SemanticAssessment(
            status=FieldStatus.NOT_EVALUABLE,
            summary_tags=(),
            limitations=(
                "INDEX_AMOUNT_BLOCKED",
                "INDEX_TURNOVER_NOT_APPLICABLE",
                "VOL_MA_AND_HV_PARAMS_TBD",
            ),
            diagnostics=(),
        ),
        diagnostics=tuple(idx_key_diags),
    )

    decision = synthesize_status(
        entries=(
            CapabilityStatusEntry(
                CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, rc1_status
            ),
            CapabilityStatusEntry(
                CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, rc2_status
            ),
        ),
        deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        enforce_phase1a_deferred=True,
    )

    provenance = M03ProvenanceRecord(
        m01_contract_version=M01_CONTRACT_VERSION,
        read_semantics="CURRENT_READ",
        strict_pit=False,
        input_sources=(
            M03InputSourceProvenance(
                capability_id=INPUT_CAP_CALENDAR,
                source=cal_result.source,
                source_versions=(),
                pit_semantics=cal_result.read_semantics,
                input_quality=cal_ev.source_quality,
                row_count=len(cal_result.rows),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=snap_map.get(INPUT_CAP_CALENDAR),
                provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
            ),
            M03InputSourceProvenance(
                capability_id=INPUT_CAP_INDEX_DAILY,
                source=idx_result.source,
                source_versions=(),
                pit_semantics=idx_result.read_semantics,
                input_quality=idx_ev_rc1.source_quality,
                row_count=len(idx_result.rows),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref=snap_map.get(INPUT_CAP_INDEX_DAILY),
                provenance_limitation=f"INDEX_B_FIELDS_BLOCKED;{_UPSTREAM_PROVENANCE_NOTE}",
            ),
        ),
    )

    draft = M03ObjectResult(
        analysis_date=analysis_date,
        cutoff_at=cutoff_utc,
        object_id=target.object_id,
        object_type=target.object_type,
        exchange=target.exchange,
        price_basis="RAW",
        contract_version=request.contract_version,
        parameter_version=pset.parameter_version,
        content_digest="",
        composite_status=decision.composite_status,
        digest_publish_eligibility=decision.publish_eligibility,
        publish_eligibility=decision.publish_eligibility,
        result_usage=decision.result_usage,
        rc03_1=rc03_1,
        rc03_2=rc03_2,
        deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        provenance=provenance,
        diagnostics=decision.diagnostics,
    )
    return replace(draft, content_digest=compute_content_digest(draft))


# ---------------------------------------------------------------------------
# Pure Object / Batch Evaluators & Production Orchestrator
# ---------------------------------------------------------------------------


def evaluate_object_from_inputs(
    request: M03AnalysisRequest,
    bundle: M03ObjectInputBundle,
) -> M03ObjectRunOutput:
    """Pure single-object evaluation from typed ReadResults (zero I/O, zero mocks)."""

    req_audit = validate_request(request)
    if req_audit is not None:
        return M03ObjectRunOutput(
            object_id=bundle.target.object_id,
            result=None,
            audit_record=replace(
                req_audit,
                object_id=bundle.target.object_id,
                object_type=bundle.target.object_type,
                exchange=bundle.target.exchange,
            ),
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
        )

    assert request.window_start is not None
    target = bundle.target

    precheck = _check_target_preconditions(
        request, target, index_daily_result=bundle.index_daily_result
    )
    if precheck is not None:
        return apply_handover_receipt(precheck, None)

    if bundle.calendar_result is None:
        return M03ObjectRunOutput(
            object_id=target.object_id,
            result=None,
            audit_record=_make_audit_record(
                request,
                failure_code="M03_MISSING_CALENDAR_INPUT",
                message="calendar_result is required for SSE target evaluation",
                object_id=target.object_id,
                object_type=target.object_type,
                exchange=target.exchange,
            ),
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
        )

    cal_reject_status, cal_reason, cal_ev, open_dates, cal_diags = evaluate_calendar_gate(
        cal_result=bundle.calendar_result,
        window_start=request.window_start,
        analysis_date=request.analysis_date,
        exchange="SSE",
    )
    snap_map = dict(request.input_snapshot_refs)
    if cal_reject_status is not None:
        cal_prov = M03InputSourceProvenance(
            capability_id=INPUT_CAP_CALENDAR,
            source=bundle.calendar_result.source,
            source_versions=(),
            pit_semantics=bundle.calendar_result.read_semantics,
            input_quality=cal_ev.source_quality,
            row_count=len(bundle.calendar_result.rows),
            available_at_min=None,
            available_at_max=None,
            input_snapshot_ref=snap_map.get(INPUT_CAP_CALENDAR),
            provenance_limitation=_UPSTREAM_PROVENANCE_NOTE,
        )
        res = _build_unavailable_object_result(
            request=request,
            target=target,
            status=cal_reject_status,
            reason_code=cal_reason or "UNKNOWN_TRADING_CALENDAR",
            diagnostics=cal_diags,
            provenance_sources=(cal_prov,),
            read_semantics="PIT_REJECTED" if request.strict_pit else "CURRENT_READ",
            calendar_evidence=cal_ev,
        )
        return apply_handover_receipt(res, None)

    if target.object_type is ObjectType.EQUITY:
        if (
            bundle.equity_daily_result is None
            or bundle.adj_factor_result is None
            or bundle.equity_basic_result is None
        ):
            return M03ObjectRunOutput(
                object_id=target.object_id,
                result=None,
                audit_record=_make_audit_record(
                    request,
                    failure_code="M03_MISSING_EQUITY_INPUTS",
                    message="equity_daily, adj_factor, and equity_basic results are required",
                    object_id=target.object_id,
                    object_type=target.object_type,
                    exchange=target.exchange,
                ),
                save_status=SaveStatus.NOT_ATTEMPTED,
                pinned_version_ref=None,
            )
        obj_res = _evaluate_equity_object(
            request=request,
            target=target,
            cal_result=bundle.calendar_result,
            cal_ev=cal_ev,
            open_trading_dates=open_dates,
            eq_result=bundle.equity_daily_result,
            adj_result=bundle.adj_factor_result,
            basic_result=bundle.equity_basic_result,
        )
        return apply_handover_receipt(obj_res, None)

    if target.object_type is ObjectType.MARKET_INDEX:
        if bundle.index_daily_result is None:
            return M03ObjectRunOutput(
                object_id=target.object_id,
                result=None,
                audit_record=_make_audit_record(
                    request,
                    failure_code="M03_MISSING_INDEX_INPUT",
                    message="index_daily_result is required for MARKET_INDEX",
                    object_id=target.object_id,
                    object_type=target.object_type,
                    exchange=target.exchange,
                ),
                save_status=SaveStatus.NOT_ATTEMPTED,
                pinned_version_ref=None,
            )
        obj_res = _evaluate_market_index_object(
            request=request,
            target=target,
            cal_result=bundle.calendar_result,
            cal_ev=cal_ev,
            open_trading_dates=open_dates,
            idx_result=bundle.index_daily_result,
        )
        return apply_handover_receipt(obj_res, None)

    return M03ObjectRunOutput(
        object_id=target.object_id,
        result=None,
        audit_record=_make_audit_record(
            request,
            failure_code="M03_INVALID_OBJECT_TYPE",
            message=f"unsupported object_type={target.object_type!r}",
            object_id=target.object_id,
            object_type=target.object_type,
            exchange=target.exchange,
        ),
        save_status=SaveStatus.NOT_ATTEMPTED,
        pinned_version_ref=None,
    )


def evaluate_batch_from_inputs(
    request: M03AnalysisRequest,
    bundles: Sequence[M03ObjectInputBundle],
) -> M03BatchRunOutput:
    """Pure batch evaluation with strict object-level failure isolation (U-M03-14)."""

    outputs: list[M03ObjectRunOutput] = []
    for bundle in bundles:
        try:
            out = evaluate_object_from_inputs(request, bundle)
        except Exception as exc:
            out = M03ObjectRunOutput(
                object_id=bundle.target.object_id,
                result=None,
                audit_record=_make_audit_record(
                    request,
                    failure_code="M03_FRAMEWORK_EXCEPTION",
                    message=f"isolated object error: {type(exc).__name__}",
                    object_id=bundle.target.object_id,
                    object_type=bundle.target.object_type,
                    exchange=bundle.target.exchange,
                ),
                save_status=SaveStatus.NOT_ATTEMPTED,
                pinned_version_ref=None,
            )
        outputs.append(out)
    return M03BatchRunOutput(run_id=request.run_id, results=tuple(outputs))


def run_kline_analysis(
    request: M03AnalysisRequest,
    *,
    m01: M03M01ReadPort,
    m12: M03M12HandoverPort | None = None,
) -> M03BatchRunOutput:
    """Main M03 entry point (Contract v0.1.6).

    Reads exclusively via M03M01ReadPort (e.g. PostgresM01Adapter) and optionally
    hands over publishable immutable M03ObjectResult records to M03M12HandoverPort.
    """

    req_audit = validate_request(request)
    if req_audit is not None:
        if request.targets:
            return M03BatchRunOutput(
                run_id=request.run_id if isinstance(request.run_id, str) else "",
                results=tuple(
                    M03ObjectRunOutput(
                        object_id=t.object_id,
                        result=None,
                        audit_record=replace(
                            req_audit,
                            object_id=t.object_id,
                            object_type=t.object_type,
                            exchange=t.exchange,
                        ),
                        save_status=SaveStatus.NOT_ATTEMPTED,
                        pinned_version_ref=None,
                    )
                    for t in request.targets
                ),
            )
        return M03BatchRunOutput(
            run_id=request.run_id if isinstance(request.run_id, str) else "",
            results=(
                M03ObjectRunOutput(
                    object_id="",
                    result=None,
                    audit_record=req_audit,
                    save_status=SaveStatus.NOT_ATTEMPTED,
                    pinned_version_ref=None,
                ),
            ),
        )

    assert request.window_start is not None
    window_start = request.window_start
    analysis_date = request.analysis_date

    # Lazy-read SSE calendar once only if at least one target passes prechecks
    cal_result: ReadResult[CalendarRow] | None = None
    outputs: list[M03ObjectRunOutput] = []

    for target in request.targets:
        try:
            precheck = _check_target_preconditions(request, target)
            if precheck is not None:
                outputs.append(apply_handover_receipt(precheck, None))
                continue

            if cal_result is None:
                try:
                    cal_result = m01.read_calendar(
                        exchange="SSE",
                        start_date=window_start,
                        end_date=analysis_date,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    cal_result = ReadResult(
                        rows=(),
                        quality="FAILED",
                        source="trade_calendar",
                        scope=Scope.ids("SSE"),
                        diagnostics=(
                            Diagnostic(
                                "FAILED_SOURCE",
                                f"read_calendar raised {type(exc).__name__}",
                            ),
                        ),
                    )

            # Check calendar gate BEFORE issuing any price/factor/basic reads (§2.2.1)
            cal_reject, _, _, _, _ = evaluate_calendar_gate(
                cal_result=cal_result,
                window_start=window_start,
                analysis_date=analysis_date,
                exchange="SSE",
            )
            if cal_reject is not None:
                bundle = M03ObjectInputBundle(
                    target=target, calendar_result=cal_result
                )
                outputs.append(evaluate_object_from_inputs(request, bundle))
                continue

            scope = Scope.ids(target.object_id)
            if target.object_type is ObjectType.EQUITY:
                try:
                    eq_res = m01.read_equity_daily(
                        start_date=window_start,
                        end_date=analysis_date,
                        scope=scope,
                        purpose=request.purpose,
                        strict_pit=request.strict_pit,
                    )
                except Exception as exc:
                    eq_res = ReadResult(
                        (),
                        "FAILED",
                        "stock_daily_snapshot:tushare",
                        scope,
                        diagnostics=(
                            Diagnostic("FAILED_SOURCE", type(exc).__name__),
                        ),
                    )
                try:
                    adj_res = m01.read_adjustment_factor(
                        start_date=window_start,
                        end_date=analysis_date,
                        scope=scope,
                        purpose=request.purpose,
                        strict_pit=request.strict_pit,
                    )
                except Exception as exc:
                    adj_res = ReadResult(
                        (),
                        "FAILED",
                        "stock_adj_factor_daily:tushare",
                        scope,
                        diagnostics=(
                            Diagnostic("FAILED_SOURCE", type(exc).__name__),
                        ),
                    )
                try:
                    basic_res = m01.read_equity_basic(
                        start_date=window_start,
                        end_date=analysis_date,
                        scope=scope,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    basic_res = ReadResult(
                        (),
                        "FAILED",
                        "stock_daily_basic_snapshot:tushare.daily_basic",
                        scope,
                        diagnostics=(
                            Diagnostic("FAILED_SOURCE", type(exc).__name__),
                        ),
                    )
                bundle = M03ObjectInputBundle(
                    target=target,
                    calendar_result=cal_result,
                    equity_daily_result=eq_res,
                    adj_factor_result=adj_res,
                    equity_basic_result=basic_res,
                )
            elif target.object_type is ObjectType.MARKET_INDEX:
                try:
                    idx_res = m01.read_index_daily(
                        start_date=window_start,
                        end_date=analysis_date,
                        scope=scope,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    idx_res = ReadResult(
                        (),
                        "FAILED",
                        "index_daily_kline:akshare",
                        scope,
                        diagnostics=(
                            Diagnostic("FAILED_SOURCE", type(exc).__name__),
                        ),
                    )
                bundle = M03ObjectInputBundle(
                    target=target,
                    calendar_result=cal_result,
                    index_daily_result=idx_res,
                )
            else:
                bundle = M03ObjectInputBundle(
                    target=target, calendar_result=cal_result
                )

            obj_out = evaluate_object_from_inputs(request, bundle)
            if (
                m12 is not None
                and obj_out.result is not None
                and obj_out.result.digest_publish_eligibility
                is not PublishEligibility.WITHHELD
            ):
                try:
                    receipt = m12.save_object_result(
                        obj_out.result,
                        run_id=request.run_id,
                        cutoff_at=obj_out.result.cutoff_at,
                    )
                except Exception as exc:
                    obj_out = apply_handover_receipt(
                        obj_out.result, None, exception=exc
                    )
                else:
                    obj_out = apply_handover_receipt(obj_out.result, receipt)
            outputs.append(obj_out)
        except Exception as exc:
            outputs.append(
                M03ObjectRunOutput(
                    object_id=target.object_id,
                    result=None,
                    audit_record=_make_audit_record(
                        request,
                        failure_code="M03_FRAMEWORK_EXCEPTION",
                        message=f"isolated object error: {type(exc).__name__}",
                        object_id=target.object_id,
                        object_type=target.object_type,
                        exchange=target.exchange,
                    ),
                    save_status=SaveStatus.NOT_ATTEMPTED,
                    pinned_version_ref=None,
                )
            )

    return M03BatchRunOutput(run_id=request.run_id, results=tuple(outputs))
