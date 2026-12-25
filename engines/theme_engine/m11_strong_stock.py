"""Deterministic M11 strong-stock research and lifecycle engine.

This module implements the frozen M11 Contract v0.1.2 research layer only.
It never mutates a formal pool, triggers a CMD, grants a formal identity, or
produces trading advice.  All upstream data is supplied as immutable contract
views; missing or contradictory evidence fails closed.
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Context, Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
from enum import Enum
import hashlib
import json
import re
from typing import Any, Iterable, Mapping, Sequence

from core.contracts.m01 import Diagnostic
from core.contracts.m11 import *  # noqa: F403 - contract module is the public vocabulary


STATUS_SEVERITY: Mapping[ArtifactStatus, int] = {  # noqa: F405
    ArtifactStatus.COMPLETE: 1,
    ArtifactStatus.PARTIAL: 2,
    ArtifactStatus.NOT_EVALUABLE: 3,
    ArtifactStatus.UNKNOWN: 4,
    ArtifactStatus.BLOCKED: 5,
    ArtifactStatus.FAILED: 6,
}

_STOCK_ID_RE = re.compile(r"^[0-9]{6}\.(?:SH|SZ|BJ)$")
_FORBIDDEN_VERSION_TOKENS = frozenset({"latest", "current", "newest", "head", "default", "*"})
_ALLOWED_E1_PATH_IDS = frozenset({PATH_ID_GENE, PATH_ID_STRONG_TREND, PATH_ID_ZHONGJUN})  # noqa: F405
_SORTED_FIELDS = frozenset({
    "m03_pinned_version_refs", "m03_permission_block_audit_refs",
    "open_rule_disclosures", "m01_evidence_refs", "reason_codes",
    "review_flags", "open_gate_codes", "df07_evidence_refs",
})
_DECIMAL_FIELDS = frozenset({
    "close_price", "tushare_large_net_yuan", "trend_score_value",
})
_DECIMAL_CONTEXT = Context(prec=28, rounding=ROUND_HALF_EVEN)
# Contract \u00a73.2.3b(4): primary_mainline_rank_key uses this exact sentinel
# when amount_rank is None; named here instead of a bare literal at call sites.
_RANK_KEY_MISSING_AMOUNT_RANK = 1_000_000
_ADJ_CHAIN_BROKEN_CODES = frozenset({
    "ADJUSTMENT_INPUT_MISSING_OR_INVALID", "ADJUSTMENT_FACTOR_NOT_POSITIVE",
    "ADJ_CHAIN_BROKEN",
})
_VOLUME_PATTERN_LABELS = frozenset({"\u653e\u91cf\u4e0a\u6da8", "\u653e\u91cf\u4e0b\u8dcc", "\u6e29\u548c\u653e\u91cf", "\u6781\u5ea6\u7f29\u91cf", "\u7f29\u91cf", "\u5e73\u91cf"})
_PULLBACK_LABELS = frozenset({"\u7f29\u91cf\u56de\u8e29", "\u7f29\u91cf\u4e0b\u8dcc", "\u653e\u91cf\u4e0b\u8dcc", "\u7f29\u91cf\u4e0a\u6da8", "\u6b63\u5e38"})
_BREAKOUT_LABELS = frozenset({"\u653e\u91cf\u7a81\u7834", "\u7f29\u91cf\u7a81\u7834", "\u63a5\u8fd1\u7a81\u7834", "\u672a\u7a81\u7834"})
_POSITION_LABELS = frozenset({"\u7a81\u7834\u524d\u9ad8", "\u63a5\u8fd1\u524d\u9ad8"})


# Stage-5b D1/D3 proof-aware narrow exception (Mira #15 7723940078).
# Default seed_consumption=None leaves every formal guard unchanged.
_SEED_PACKAGE = "AP_STAGE5B_R_A3_SEED_20261204_FOR_20261207_V1"
_SEED_SCHEMA = "e2e_20261207_stage5b_seed_internal_r2"
_SEED_TARGET = date(2026, 12, 7)
_SEED_CUTOFF = datetime(2026, 12, 7, 23, 59, 59, tzinfo=timezone(timedelta(hours=8)))
_SEED_TEMPORARY_LINES = frozenset({"ml_9013933_202605", "ml_9014636_202605"})
_SEED_MISSING = {"ml_9013933_202605": frozenset({"9055669", "9057052", "9055379", "9055668"})}
_SEED_DOMAINS = ("REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE", "PRIOR_ROLE_T_MINUS_1",
                 "ACTIVE_POOL_T_MINUS_1", "OBSERVATION_POOL_T_MINUS_1", "FORMAL_FADE_CMD")

def _seed_proof_ok(seed, request) -> bool:
    if seed is None:
        return False
    proof = getattr(seed, "proof", None)
    if proof is None or proof.package_id != _SEED_PACKAGE or proof.schema != _SEED_SCHEMA \
            or proof.principal_id != "M11" or proof.target_trade_date != _SEED_TARGET \
            or proof.request_cutoff_at != _SEED_CUTOFF \
            or getattr(request, "trade_date", None) != _SEED_TARGET \
            or getattr(request, "cutoff_at", None) != _SEED_CUTOFF \
            or tuple(x[0] for x in proof.snapshot_identities) != _SEED_DOMAINS \
            or tuple(proof.authorized_domains) != _SEED_DOMAINS:
        return False
    versions = {x[0]: x[1] for x in proof.snapshot_identities}
    for attr, domain in (("live_snapshot_version", "LIVE_SCOPE"),
                         ("pool_snapshot_version", "ACTIVE_POOL_T_MINUS_1"),
                         ("role_snapshot_version", "PRIOR_ROLE_T_MINUS_1"),
                         ("formal_fade_snapshot_version", "FORMAL_FADE_CMD")):
        if hasattr(request, attr) and getattr(request, attr) != versions[domain]:
            return False
    try:
        return seed.verify_proof(proof, principal_id="M11",
                                 correlation_id=seed.expected_correlation_id,
                                 target_trade_date=_SEED_TARGET) is True
    except Exception:
        return False

def _seed_temporary_present(seed, request) -> bool:
    mid = getattr(request, "target_mainline_id", None)
    return bool(_seed_proof_ok(seed, request) and mid in _SEED_TEMPORARY_LINES and any(
        e.mainline_id == mid and e.presence_state == "TEMPORARY_PRESENT"
        and e.temporary_leader_stock_id for e in seed.role_sidecar))


def _diag(code: str, message: str, field: str | None = None, *key: object) -> Diagnostic:
    return Diagnostic(code=code, message=message, field=field, key=key or None)


def _is_aware(value: object) -> bool:
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


def _utc(value: datetime) -> datetime:
    if not _is_aware(value):
        raise ValueError("datetime must be timezone-aware")
    return value.astimezone(timezone.utc)


def _utc_iso(value: datetime) -> str:
    return _utc(value).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _blank(value: object) -> bool:
    return not isinstance(value, str) or value.strip() == ""


def _implicit(value: object) -> bool:
    """Blank, a bare implicit token, or ``latest``/``*`` as any ref segment.

    Contract \u00a73.1 A0 forbids implicit ``latest`` (case-insensitive); a pinned
    ref such as ``m12:latest:v1`` must not slip past an exact-match check.
    """
    if _blank(value):
        return True
    text = str(value).strip().lower()
    if text in _FORBIDDEN_VERSION_TOKENS:
        return True
    segments = [seg for seg in re.split(r"[^a-z0-9*]+", text) if seg]
    return any(seg in {"latest", "*"} for seg in segments)


def _cutoff_diag(value: object, limit: datetime, field: str) -> Diagnostic | None:
    """\u00a73.1/\u00a73.3: naive -> M11_INVALID_CUTOFF; UTC逆序 -> M11_CUTOFF_ORDER_VIOLATION."""
    if not _is_aware(value):
        return _diag("M11_INVALID_CUTOFF", f"{field} must be a timezone-aware datetime", field)
    if _utc(value) > _utc(limit):  # type: ignore[arg-type]
        return _diag("M11_CUTOFF_ORDER_VIOLATION", f"{field} is later than its causal cutoff", field)
    return None


def _stock_id_ok(value: object) -> bool:
    return isinstance(value, str) and _STOCK_ID_RE.fullmatch(value) is not None


def _dedup_sorted(values: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(set(values)))


def _decimal_text(value: str) -> str:
    try:
        with localcontext(_DECIMAL_CONTEXT):
            number = Decimal(value)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"invalid decimal string: {value!r}") from exc
    if not number.is_finite():
        raise ValueError(f"non-finite decimal string: {value!r}")
    if number == 0:
        return "0"
    sign, digits, exponent = number.as_tuple()
    raw = "".join(str(digit) for digit in digits) or "0"
    if exponent >= 0:
        rendered = raw + ("0" * exponent)
    else:
        point = len(raw) + exponent
        rendered = (raw[:point] + "." + raw[point:]) if point > 0 else ("0." + "0" * (-point) + raw)
    return ("-" if sign else "") + rendered


def _diagnostic_sort_key(item: Diagnostic) -> tuple[str, str, str, str]:
    return (
        item.code,
        item.field or "",
        json.dumps(list(item.key or ()), ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        item.message,
    )


def _canonical_value(value: Any, field_name: str | None = None) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return _utc_iso(value)
    if isinstance(value, date):
        return value.isoformat()
    if is_dataclass(value):
        result: dict[str, Any] = {}
        for f in fields(value):
            if f.name in {"content_digest", "publish_eligibility", "run_id"}:
                continue
            result[f.name] = _canonical_value(getattr(value, f.name), f.name)
        return result
    if isinstance(value, tuple):
        items = list(value)
        if items and isinstance(items[0], Diagnostic):
            items = sorted(items, key=_diagnostic_sort_key)
        elif field_name in _SORTED_FIELDS:
            items = sorted(set(items))
        converted = [_canonical_value(item) for item in items]
        if field_name == "component_statuses":
            converted.sort(key=lambda item: item["component"])
        elif field_name == "admission_items":
            converted.sort(key=lambda item: (
                item["qualification_key"]["stock_id"], item["qualification_key"]["path_id"]
            ))
        elif field_name == "signal_only_records":
            converted.sort(key=lambda item: (item["stock_id"], item["mainline_id"]))
        elif field_name == "observation_items":
            converted.sort(key=lambda item: item["qualification_key"]["stock_id"])
        elif field_name == "lifecycle_items":
            converted.sort(key=lambda item: (
                item["qualification_key"]["stock_id"],
                item["qualification_key"]["domain_type"],
                item["qualification_key"]["domain_id"],
                item["qualification_key"]["path_id"],
            ))
        return converted
    if isinstance(value, list):
        return [_canonical_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _canonical_value(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if field_name in _DECIMAL_FIELDS and isinstance(value, str):
        return _decimal_text(value)
    if isinstance(value, float):
        raise ValueError("binary floating point is forbidden in M11 digest")
    return value


def canonical_digest_preimage(artifact: object) -> bytes:
    """Return the exact M11-DIGEST-v1 canonical UTF-8 preimage."""

    if not is_dataclass(artifact):
        raise TypeError("artifact must be a dataclass instance")
    preimage = _canonical_value(artifact)
    return json.dumps(
        preimage,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def compute_content_digest(artifact: object) -> str:
    return hashlib.sha256(canonical_digest_preimage(artifact)).hexdigest()


def verify_m11_digest(artifact: object) -> bool:
    return getattr(artifact, "content_digest", None) == compute_content_digest(artifact)


def max_artifact_status(*statuses: ArtifactStatus) -> ArtifactStatus:  # noqa: F405
    return max(statuses, key=lambda s: STATUS_SEVERITY[s], default=ArtifactStatus.COMPLETE)


def aggregate_batch_status(
    statuses: Sequence[ArtifactStatus],  # noqa: F405
    *,
    coexisting_not_evaluable: Sequence[bool] = (),
    all_definitive_complete: bool = True,
) -> tuple[ArtifactStatus, PublishEligibility, bool]:  # noqa: F405
    """Contract B4 2^4 aggregation cube."""

    if not statuses:
        return ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD, False
    has_failed = ArtifactStatus.FAILED in statuses
    has_definitive = any(s in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL} for s in statuses)
    has_ne = ArtifactStatus.NOT_EVALUABLE in statuses or any(coexisting_not_evaluable)
    has_unknown = ArtifactStatus.UNKNOWN in statuses
    has_blocked = ArtifactStatus.BLOCKED in statuses
    if has_failed:
        return ArtifactStatus.FAILED, PublishEligibility.WITHHELD, has_ne
    if has_definitive:
        if not has_ne and not has_unknown and not has_blocked and all_definitive_complete and all(s is ArtifactStatus.COMPLETE for s in statuses):
            return ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE, False
        return ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS, has_ne
    if has_unknown:
        eligibility = PublishEligibility.WITHHELD if has_ne else PublishEligibility.PUBLISHABLE_WITH_LIMITS
        return ArtifactStatus.UNKNOWN, eligibility, has_ne
    if has_blocked:
        return ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, has_ne
    return ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD, True


def _decimal_positive(value: str | None) -> Decimal | None:
    if value is None:
        return None
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() and number > 0 else None


def _gate_from_fact(fact: M01StockAdmissionFactView) -> tuple[HardGateAudit, ArtifactStatus]:  # noqa: F405
    """Evaluate category/price gates with FAILED and BLOCKED before Kleene merge."""

    if fact.security_attr_status is ArtifactStatus.FAILED or fact.price_daily_status is ArtifactStatus.FAILED:
        raise RuntimeError("M11_M01_FACT_READ_FAILED")

    board: SecurityBoard | None = None  # noqa: F405
    is_st: bool | None = None
    close_text: str | None = None
    reasons: list[str] = []

    if fact.security_attr_status is ArtifactStatus.COMPLETE:
        if not isinstance(fact.board, SecurityBoard) or type(fact.is_st) is not bool:  # noqa: F405
            category = HardGateOutcome.BLOCKED  # noqa: F405
            reasons.append("M11_M01_FACT_CONTRADICTION_BLOCKED")
        else:
            board, is_st = fact.board, fact.is_st
            if is_st:
                category = HardGateOutcome.REJECT  # noqa: F405
                reasons.append(HardGateReasonCode.CATEGORY_GATE_ST.value)  # noqa: F405
            elif board is SecurityBoard.STAR_688:  # noqa: F405
                category = HardGateOutcome.REJECT
                reasons.append(HardGateReasonCode.CATEGORY_GATE_688.value)  # noqa: F405
            elif board is SecurityBoard.BSE:  # noqa: F405
                category = HardGateOutcome.REJECT
                reasons.append(HardGateReasonCode.CATEGORY_GATE_BSE.value)  # noqa: F405
            else:
                category = HardGateOutcome.PASS
    elif fact.security_attr_status is ArtifactStatus.BLOCKED:
        category = HardGateOutcome.BLOCKED
        reasons.append(HardGateReasonCode.CATEGORY_SOURCE_BLOCKED.value)  # noqa: F405
    elif fact.security_attr_status is ArtifactStatus.UNKNOWN:
        category = HardGateOutcome.UNKNOWN
        reasons.append(HardGateReasonCode.CATEGORY_ATTR_UNKNOWN.value)  # noqa: F405
    else:
        category = HardGateOutcome.BLOCKED
        reasons.append("M11_M01_FACT_CONTRADICTION_BLOCKED")

    if fact.price_daily_status is ArtifactStatus.COMPLETE:
        close = _decimal_positive(fact.unadjusted_close_price)
        if close is None:
            price = HardGateOutcome.BLOCKED
            reasons.append("M11_M01_FACT_CONTRADICTION_BLOCKED")
        else:
            close_text = _decimal_text(fact.unadjusted_close_price or "")
            price = HardGateOutcome.REJECT if close < Decimal("5") else HardGateOutcome.PASS
            if price is HardGateOutcome.REJECT:
                reasons.append(HardGateReasonCode.PRICE_GATE_LT5.value)  # noqa: F405
    elif fact.price_daily_status is ArtifactStatus.BLOCKED:
        price = HardGateOutcome.BLOCKED
        reasons.append(HardGateReasonCode.PRICE_SOURCE_BLOCKED.value)  # noqa: F405
    elif fact.price_daily_status is ArtifactStatus.UNKNOWN:
        price = HardGateOutcome.UNKNOWN
        reasons.append(HardGateReasonCode.PRICE_CLOSE_UNKNOWN.value)  # noqa: F405
    else:
        price = HardGateOutcome.BLOCKED
        reasons.append("M11_M01_FACT_CONTRADICTION_BLOCKED")

    if HardGateOutcome.BLOCKED in {category, price}:  # noqa: F405
        overall, status = HardGateOutcome.BLOCKED, ArtifactStatus.BLOCKED
    elif HardGateOutcome.REJECT in {category, price}:
        overall, status = HardGateOutcome.REJECT, ArtifactStatus.COMPLETE
    elif HardGateOutcome.UNKNOWN in {category, price}:
        overall, status = HardGateOutcome.UNKNOWN, ArtifactStatus.UNKNOWN
    else:
        overall, status = HardGateOutcome.PASS, ArtifactStatus.COMPLETE
    refs = tuple(ref for ref in (fact.attr_evidence_ref, fact.daily_evidence_ref) if ref)
    return HardGateAudit(
        category_gate_outcome=category,
        price_gate_outcome=price,
        overall_outcome=overall,
        board=board,
        is_st=is_st,
        close_price=close_text,
        m01_evidence_refs=_dedup_sorted(refs),
        reason_codes=_dedup_sorted(reasons),
    ), status


def _two_board_fact(fact: M01StockAdmissionFactView) -> tuple[TwoBoardFactLayer, ArtifactStatus, tuple[str, ...]]:  # noqa: F405
    status = fact.df07_limit_status
    if status is ArtifactStatus.FAILED:
        return TwoBoardFactLayer(TwoBoardFactStatus.FACT_FAILED, None, fact.board_and_st_regime_ref, _dedup_sorted(fact.df07_evidence_refs)), ArtifactStatus.FAILED, ("M11_M01_FACT_READ_FAILED",)
    if status is ArtifactStatus.BLOCKED:
        return TwoBoardFactLayer(TwoBoardFactStatus.FACT_BLOCKED, None, fact.board_and_st_regime_ref, _dedup_sorted(fact.df07_evidence_refs)), ArtifactStatus.BLOCKED, ("M11_M01_DF07_BLOCKED",)
    if status is ArtifactStatus.UNKNOWN:
        return TwoBoardFactLayer(TwoBoardFactStatus.FACT_UNKNOWN, None, fact.board_and_st_regime_ref, _dedup_sorted(fact.df07_evidence_refs)), ArtifactStatus.UNKNOWN, ("M11_M01_ROWS_MISSING_UNKNOWN",)
    if status is not ArtifactStatus.COMPLETE:
        return TwoBoardFactLayer(TwoBoardFactStatus.FACT_BLOCKED, None, fact.board_and_st_regime_ref, _dedup_sorted(fact.df07_evidence_refs)), ArtifactStatus.BLOCKED, ("M11_M01_FACT_CONTRADICTION_BLOCKED",)
    valid = (
        type(fact.is_limit_up_t) is bool
        and type(fact.is_limit_up_t_minus_1) is bool
        and type(fact.streak_days) is int
        and fact.streak_days >= 0
        and (fact.is_limit_up_t or fact.streak_days == 0)
        and not (fact.is_limit_up_t and not fact.is_limit_up_t_minus_1 and fact.streak_days != 1)
        and not (fact.is_limit_up_t and fact.is_limit_up_t_minus_1 and fact.streak_days < 2)
    )
    if not valid:
        return TwoBoardFactLayer(TwoBoardFactStatus.FACT_BLOCKED, None, fact.board_and_st_regime_ref, _dedup_sorted(fact.df07_evidence_refs)), ArtifactStatus.BLOCKED, ("M11_M01_FACT_CONTRADICTION_BLOCKED",)
    met = bool(fact.is_limit_up_t and fact.is_limit_up_t_minus_1 and fact.streak_days >= 2)
    return TwoBoardFactLayer(
        TwoBoardFactStatus.TWO_BOARD_FACT_MET if met else TwoBoardFactStatus.FACT_NOT_MET,
        fact.streak_days,
        fact.board_and_st_regime_ref,
        _dedup_sorted(fact.df07_evidence_refs),
    ), ArtifactStatus.COMPLETE, ()


def evaluate_two_board_item(
    fact: M01StockAdmissionFactView,  # noqa: F405
    *,
    historical_in_pool: bool,
) -> IndependentTwoBoardObservationItem:  # noqa: F405
    """Evaluate one E2 item without any Live/M09/M10/M03 dependency."""

    key = QualificationKey(  # noqa: F405
        fact.stock_id,
        QualificationDomainType.INDEPENDENT_TWO_BOARD,  # noqa: F405
        INDEPENDENT_TWO_BOARD_DOMAIN_ID,  # noqa: F405
        INDEPENDENT_TWO_BOARD_PATH_ID,  # noqa: F405
    )
    history = HistoricalObservationStatus.IN_OBSERVATION_POOL if historical_in_pool else HistoricalObservationStatus.NOT_IN_OBSERVATION_POOL  # noqa: F405
    fact_layer, item_status, fact_reasons = _two_board_fact(fact)
    gate: HardGateAudit | None = None  # noqa: F405
    if fact_layer.fact_status is TwoBoardFactStatus.FACT_FAILED:  # noqa: F405
        disposition = ObservationDisposition.FAILED  # noqa: F405
    elif fact_layer.fact_status is TwoBoardFactStatus.FACT_BLOCKED:
        disposition = ObservationDisposition.FACT_BLOCKED
    elif fact_layer.fact_status is TwoBoardFactStatus.FACT_UNKNOWN:
        disposition = ObservationDisposition.FACT_UNKNOWN
    elif fact_layer.fact_status is TwoBoardFactStatus.FACT_NOT_MET:
        disposition = ObservationDisposition.NOT_APPLICABLE_FACT_NOT_MET
        item_status = ArtifactStatus.COMPLETE
    elif historical_in_pool:
        disposition = ObservationDisposition.ALREADY_IN_OBSERVATION_POOL
        item_status = ArtifactStatus.COMPLETE
        fact_reasons = ("M11_ALREADY_IN_OBSERVATION_POOL",)
    else:
        try:
            gate, gate_status = _gate_from_fact(fact)
        except RuntimeError:
            disposition, item_status = ObservationDisposition.GATE_FAILED, ArtifactStatus.FAILED
            fact_reasons = ("M11_M01_FACT_READ_FAILED",)
        else:
            item_status = gate_status
            fact_reasons = gate.reason_codes
            disposition = {
                HardGateOutcome.PASS: ObservationDisposition.OBSERVATION_QUALIFIED,
                HardGateOutcome.REJECT: ObservationDisposition.EXCLUDED_BY_GATE,
                HardGateOutcome.UNKNOWN: ObservationDisposition.GATE_EVIDENCE_UNKNOWN,
                HardGateOutcome.BLOCKED: ObservationDisposition.GATE_BLOCKED,
            }[gate.overall_outcome]
    attribution = fact.original_theme_attribution_ref or UNATTRIBUTED_THEME_REF  # noqa: F405
    return IndependentTwoBoardObservationItem(
        qualification_key=key,
        two_board_fact_layer=fact_layer,
        historical_observation_status=history,
        observation_qualification_layer=ObservationQualificationLayer(
            observation_disposition=disposition,
            hard_gate_audit=gate,
            original_theme_attribution_ref=attribution,
            c_gate_applied=False,
            reason_codes=_dedup_sorted(fact_reasons),
        ),
        formal_pool_boundary=FormalPoolBoundaryDeclaration(),
        item_status=item_status,
        has_coexisting_not_evaluable=False,
    )


def _request_fingerprint(request: object) -> str:
    payload: dict[str, Any] = {}
    for f in fields(request):
        if f.name in {"run_id", "purpose", "persist_to_m12", "study_version"}:
            continue
        payload[f.name] = _canonical_value(getattr(request, f.name), f.name)
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def derive_study_version(request: object, entry_short: str, scope_key: str) -> str:
    explicit = getattr(request, "study_version", None)
    if explicit is not None:
        if _blank(explicit):
            raise ValueError("study_version is blank")
        return explicit
    return f"m11-{entry_short}-{getattr(request, 'trade_date'):%Y%m%d}-{scope_key}-{_request_fingerprint(request)}"


def _preflight_request(request: object, required_refs: Sequence[str]) -> tuple[Diagnostic, ...]:
    diagnostics: list[Diagnostic] = []
    for name in ("run_id", "purpose"):
        if _blank(getattr(request, name, None)):
            diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", f"{name} is required", name))
    for name in required_refs:
        if _implicit(getattr(request, name, None)):
            diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", f"{name} must be an explicit pinned reference", name))
    if getattr(request, "read_semantics", None) != READ_SEMANTICS_PHASE1A:  # noqa: F405
        diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "Phase 1A requires CURRENT_READ", "read_semantics"))
    if getattr(request, "exchange", None) != SSE_AUTHORIZED_EXCHANGE:  # noqa: F405
        diagnostics.append(_diag("M11_CALENDAR_EXCHANGE_BLOCKED", "only the SSE calendar is authorized", "exchange"))
    if not _is_aware(getattr(request, "cutoff_at", None)):
        diagnostics.append(_diag("M11_INVALID_CUTOFF", "cutoff_at must be timezone-aware", "cutoff_at"))
    study = getattr(request, "study_version", None)
    if study is not None and _blank(study):
        diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "explicit study_version must not be blank", "study_version"))
    if _implicit(getattr(request, "rule_version", None)):
        diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "rule_version must be an explicit pinned version", "rule_version"))
    trade_date = getattr(request, "trade_date", None)
    if not isinstance(trade_date, date) or isinstance(trade_date, datetime):
        diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "trade_date must be a date", "trade_date"))
    if type(getattr(request, "persist_to_m12", None)) is not bool:
        diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "persist_to_m12 must be bool", "persist_to_m12"))
    return tuple(diagnostics)


def _binding_diagnostics(bindings: object) -> tuple[Diagnostic, ...]:
    """A0 M03 bindings: tuple shape, unique stock_id, channel/ref mutual exclusion."""
    if not isinstance(bindings, tuple) or any(not isinstance(b, M03StockBinding) for b in bindings):  # noqa: F405
        return (_diag("M11_INVALID_REQUEST_CONTEXT", "m03_stock_bindings must be a tuple of M03StockBinding", "m03_stock_bindings"),)
    diagnostics: list[Diagnostic] = []
    ids = tuple(b.stock_id for b in bindings)
    if len(ids) != len(set(ids)):
        diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "duplicate M03 stock binding", "m03_stock_bindings"))
    for b in bindings:
        channel1 = b.binding_channel is M03BindingChannel.PINNED_SAVED_RESULT and not _implicit(b.m03_pinned_version_ref) and b.m03_permission_block_audit_ref is None  # noqa: F405
        channel2 = b.binding_channel is M03BindingChannel.SOURCE_PERMISSION_BLOCK_AUDIT and not _implicit(b.m03_permission_block_audit_ref) and b.m03_pinned_version_ref is None  # noqa: F405
        if not _stock_id_ok(b.stock_id) or not (channel1 or channel2):
            diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "invalid M03 binding channel/ref", "m03_stock_bindings", b.stock_id))
    return tuple(diagnostics)


def _entry_preflight(request: object, kind: M11EntryKind) -> tuple[Diagnostic, ...]:  # noqa: F405
    """Full A0 diagnostics for one entry (zero upstream calls; \u00a73.1 step A0).

    Forbidden-payload / gate-violation codes are NOT synthesised: the frozen
    request DTOs carry no such payload fields, so they cannot honestly trigger.
    """
    expected = {
        M11EntryKind.E1_MAINLINE_POOL_ADMISSION: MainlinePoolAdmissionRequest,  # noqa: F405
        M11EntryKind.E2_INDEPENDENT_TWO_BOARD_OBSERVATION: IndependentTwoBoardObservationRequest,  # noqa: F405
        M11EntryKind.E3_POOL_LIFECYCLE_STUDY: PoolLifecycleStudyRequest,  # noqa: F405
    }[kind]
    if not isinstance(request, expected):
        return (_diag("M11_INVALID_REQUEST_CONTEXT", f"request must be {expected.__name__}", "request"),)
    refs = {
        M11EntryKind.E1_MAINLINE_POOL_ADMISSION: ("live_snapshot_version", "pool_snapshot_version", "role_snapshot_version", "m09_e1_pinned_version_ref"),
        M11EntryKind.E2_INDEPENDENT_TWO_BOARD_OBSERVATION: ("observation_pool_snapshot_version", "universe_scope_ref"),
        M11EntryKind.E3_POOL_LIFECYCLE_STUDY: ("pool_snapshot_version", "role_snapshot_version", "formal_fade_snapshot_version"),
    }[kind]
    diagnostics = list(_preflight_request(request, refs))
    if request.entry_kind is not kind:
        diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "entry_kind does not match entry", "entry_kind"))
    if kind is M11EntryKind.E1_MAINLINE_POOL_ADMISSION:
        if _blank(request.target_mainline_id):
            diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "target_mainline_id is required", "target_mainline_id"))
        paths = request.target_path_ids
        if (not isinstance(paths, tuple) or not paths or len(paths) != len(set(paths))
                or any(_blank(x) or x not in _ALLOWED_E1_PATH_IDS for x in paths)):
            diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "target_path_ids must be a non-empty unique subset of registered paths", "target_path_ids"))
        if not isinstance(request.strong_v17_gate_status, StrongV17GateStatus):  # noqa: F405
            diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "invalid strong_v17_gate_status", "strong_v17_gate_status"))
        diagnostics.extend(_binding_diagnostics(request.m03_stock_bindings))
    elif kind is M11EntryKind.E2_INDEPENDENT_TWO_BOARD_OBSERVATION:
        ids = request.universe_stock_ids
        if not isinstance(ids, tuple) or any(not _stock_id_ok(x) for x in ids) or tuple(sorted(set(ids))) != ids:
            diagnostics.append(_diag("M11_INVALID_REQUEST_CONTEXT", "universe_stock_ids must be sorted unique stock ids", "universe_stock_ids"))
    else:
        diagnostics.extend(_binding_diagnostics(request.m03_stock_bindings))
    return tuple(diagnostics)


def _early_run_output(kind: M11EntryKind, status: ArtifactStatus, diagnostic: Diagnostic | tuple[Diagnostic, ...], eligibility: PublishEligibility | None = None):  # noqa: F405
    kwargs = dict(
        artifact=None,
        job_status=status,
        save_status=SaveStatus.NOT_ATTEMPTED,  # noqa: F405
        publish_eligibility=eligibility if eligibility is not None else PublishEligibility.WITHHELD,  # noqa: F405
        pinned_version_ref=None,
        handover_diagnostics=diagnostic if isinstance(diagnostic, tuple) else (diagnostic,),
    )
    if kind is M11EntryKind.E1_MAINLINE_POOL_ADMISSION:
        return M11MainlineAdmissionRunOutput(**kwargs)  # noqa: F405
    if kind is M11EntryKind.E2_INDEPENDENT_TWO_BOARD_OBSERVATION:
        return M11TwoBoardObservationRunOutput(**kwargs)  # noqa: F405
    return M11PoolLifecycleRunOutput(**kwargs)  # noqa: F405


def _validate_calendar(calendar: CalendarDayView, request: object) -> Diagnostic | None:  # noqa: F405
    if calendar is None or calendar.read_status is ArtifactStatus.FAILED:
        return _diag("M11_CALENDAR_READ_FAILED", "calendar read failed")
    if (
        calendar.read_status is ArtifactStatus.BLOCKED
        or calendar.exchange != SSE_AUTHORIZED_EXCHANGE  # noqa: F405
        or calendar.trade_date != getattr(request, "trade_date")
        or calendar.read_semantics != READ_SEMANTICS_PHASE1A  # noqa: F405
    ):
        return _diag("M11_CALENDAR_EXCHANGE_BLOCKED", "calendar binding mismatch")
    if calendar.read_status is ArtifactStatus.UNKNOWN or calendar.is_open is None:
        return _diag("M11_CALENDAR_UNKNOWN", "calendar open state is unknown")
    if calendar.read_status is not ArtifactStatus.COMPLETE:
        return _diag("M11_CALENDAR_EXCHANGE_BLOCKED", "invalid calendar status")
    if calendar.is_open is False:
        return _diag("M11_MARKET_CLOSED", "market is closed")
    return None


def _early_status_for_code(code: str) -> ArtifactStatus:  # noqa: F405
    if code.endswith("READ_FAILED") or code == "M11_CALENDAR_READ_FAILED":
        return ArtifactStatus.FAILED
    if code in {"M11_CALENDAR_UNKNOWN", "M11_POOL_SNAPSHOT_UNKNOWN", "M11_LIVE_OR_SCOPE_UNKNOWN", "M11_ROLE_SNAPSHOT_UNKNOWN"}:
        return ArtifactStatus.UNKNOWN
    if code in {"M11_MARKET_CLOSED", "M11_EMPTY_UNIVERSE", "M11_EMPTY_ACTIVE_POOL", "M11_ZERO_LIVE_DAY", "M11_EMPTY_VERIFIED_SCOPE"}:
        return ArtifactStatus.NOT_EVALUABLE
    return ArtifactStatus.BLOCKED


def _validate_pool_snapshot(
    snapshot: PinnedPoolSnapshotReadResult,  # noqa: F405
    *,
    expected_version: str,
    request: object,
    domain_filter: QualificationDomainType | None,  # noqa: F405
    seed_consumption=None,
) -> Diagnostic | None:
    if snapshot is None or snapshot.read_status is ArtifactStatus.FAILED:
        return _diag("M11_RS05_SNAPSHOT_READ_FAILED", "pool snapshot read failed")
    if (
        snapshot.pool_snapshot_version != expected_version
        or snapshot.trade_date != getattr(request, "trade_date")
        or snapshot.read_semantics != READ_SEMANTICS_PHASE1A  # noqa: F405
        or snapshot.snapshot_as_of_basis != POOL_SNAPSHOT_BASIS_T_MINUS_1  # noqa: F405
        or snapshot.contains_same_day_t_cmd_changes is not False
        or (
            snapshot.read_status not in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL}
            and snapshot.active_records
        )
    ):
        return _diag("M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION", "pool snapshot envelope is invalid")
    cutoff_error = _cutoff_diag(snapshot.cutoff_at, getattr(request, "cutoff_at"), "pool_snapshot.cutoff_at")
    if cutoff_error:
        return cutoff_error
    if snapshot.read_status is ArtifactStatus.BLOCKED:
        return _diag("M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION", "pool snapshot is blocked")
    if snapshot.read_status is ArtifactStatus.UNKNOWN:
        return _diag("M11_POOL_SNAPSHOT_UNKNOWN", "pool snapshot is unknown")
    if snapshot.read_status not in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL}:
        return _diag("M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION", "invalid pool snapshot status")
    seed_ok = _seed_proof_ok(seed_consumption, request)
    if seed_ok and domain_filter is None:
        got = tuple(sorted((r.qualification_key.stock_id,
                            r.qualification_key.domain_type.value,
                            r.qualification_key.domain_id,
                            r.qualification_key.path_id)
                           for r in snapshot.active_records))
        if len(got) != 149 or got != tuple(sorted(seed_consumption.active_pool_keys)):
            return _diag("M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION", "seed pool is not the exact proved 149 set")
    if seed_ok and domain_filter is QualificationDomainType.MAINLINE and snapshot.active_records:  # noqa: F405
        return _diag("M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION", "seed has zero mainline qualifications")
    seen: set[QualificationKey] = set()  # noqa: F405
    for record in snapshot.active_records:
        key = record.qualification_key
        invalid_domain = (
            domain_filter is not None and key.domain_type is not domain_filter
        ) or (
            key.domain_type is QualificationDomainType.MAINLINE  # noqa: F405
            and key.domain_id == INDEPENDENT_TWO_BOARD_DOMAIN_ID  # noqa: F405
        ) or (
            key.domain_type is QualificationDomainType.INDEPENDENT_TWO_BOARD  # noqa: F405
            and (key.domain_id != INDEPENDENT_TWO_BOARD_DOMAIN_ID or key.path_id != INDEPENDENT_TWO_BOARD_PATH_ID)  # noqa: F405
        )
        if (
            key in seen or invalid_domain or not _stock_id_ok(key.stock_id)
            or _blank(key.domain_id) or _blank(key.path_id)
            or (record.is_effective is not False if seed_ok else record.is_effective is not True)
            or record.admitted_trade_date >= getattr(request, "trade_date")
            or _blank(record.origin_attribution) or _blank(record.record_source)
            or record.record_source in {"LEGACY_CSV", "OLD_REPORT", "UNCONFIRMED_DRAFT", "M10_UNCONFIRMED_CANDIDATE", "CW_OPINION", "AI_OPINION"}
        ):
            return _diag("M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION", "pool snapshot contains an invalid row")
        if seed_ok:
            # D1: only CMD true/time are waived, and only in the honest
            # seed shape (False + None); a fabricated time still blocks.
            if record.cmd_applied_at is not None:
                return _diag("M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION", "seed pool cmd_applied_at must be None")
        else:
            cutoff_error = _cutoff_diag(record.cmd_applied_at, snapshot.cutoff_at, "cmd_applied_at")
            if cutoff_error:
                return cutoff_error
        seen.add(key)
    return None


def _validate_m01_batch(
    batch: M01StockBatchReadResult,  # noqa: F405
    *,
    request: object,
    requested: tuple[str, ...],
) -> Diagnostic | None:
    """\u00a73.2(2): FAILED first; BLOCKED/echo -> BLOCKED; UNKNOWN rows are never
    consumed (callers drop them); PARTIAL is legal and caps B4 (cell 9)."""
    if batch is None or batch.read_status is ArtifactStatus.FAILED or any(f.m01_fact_status is ArtifactStatus.FAILED for f in batch.stock_facts):
        return _diag("M11_M01_FACT_READ_FAILED", "M01 fact batch failed")
    if batch.read_status is ArtifactStatus.BLOCKED:
        return _diag("M11_M01_ECHO_MISMATCH_BLOCKED", "M01 fact batch is BLOCKED; carried rows not consumed")
    if batch.read_status not in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL, ArtifactStatus.UNKNOWN}:
        return _diag("M11_M01_ECHO_MISMATCH_BLOCKED", "invalid M01 batch read_status")
    if batch.trade_date != getattr(request, "trade_date") or batch.read_semantics != READ_SEMANTICS_PHASE1A:  # noqa: F405
        return _diag("M11_M01_ECHO_MISMATCH_BLOCKED", "M01 batch echo mismatch")
    if batch.read_status is ArtifactStatus.UNKNOWN:
        return None  # old rows, if any, are discarded by _m01_facts
    returned = tuple(f.stock_id for f in batch.stock_facts)
    if len(returned) != len(set(returned)) or any(x not in set(requested) for x in returned):
        return _diag("M11_M01_ECHO_MISMATCH_BLOCKED", "M01 batch echo mismatch")
    return None


def _m01_facts(batch: M01StockBatchReadResult) -> dict[str, M01StockAdmissionFactView]:  # noqa: F405
    if batch.read_status in {ArtifactStatus.UNKNOWN, ArtifactStatus.BLOCKED, ArtifactStatus.FAILED}:
        return {}
    return {f.stock_id: f for f in batch.stock_facts}


def _df07_core_ok(fact: M01StockAdmissionFactView) -> bool:  # noqa: F405
    return (
        type(fact.is_limit_up_t) is bool and type(fact.is_limit_up_t_minus_1) is bool
        and type(fact.streak_days) is int and fact.streak_days >= 0
        and (fact.is_limit_up_t or fact.streak_days == 0)
        and not (fact.is_limit_up_t and not fact.is_limit_up_t_minus_1 and fact.streak_days != 1)
        and not (fact.is_limit_up_t and fact.is_limit_up_t_minus_1 and fact.streak_days < 2)
    )


def _df07_e1_contradiction(fact: M01StockAdmissionFactView) -> bool:  # noqa: F405
    """COMPLETE DF-07 self-consistency: core, 6d/7d cross-window (\u00a73.2.3b Rule A /
    signal-3 shared guard) and broken_board shape.  Only call when COMPLETE."""
    if not _df07_core_ok(fact):
        return True
    c6, u6, c7 = fact.lu_count_6d, fact.lu_window_6d_has_unknown, fact.lu_count_7d
    if c6 is not None and (type(c6) is not int or not 0 <= c6 <= GENE_LU_WINDOW_OPEN_DAYS):  # noqa: F405
        return True
    if u6 is not None and type(u6) is not bool:
        return True
    if c7 is not None and (type(c7) is not int or not 0 <= c7 <= SIGNAL3_LU_WINDOW_OPEN_DAYS):  # noqa: F405
        return True
    if fact.is_limit_up_t and (c6 == 0 or c7 == 0):
        return True
    if c6 == GENE_LU_WINDOW_OPEN_DAYS and u6 is True:  # noqa: F405
        return True
    if type(c6) is int and type(c7) is int:
        if c7 < c6:
            return True
        if u6 is False and c7 not in {c6, c6 + 1}:
            return True
    broken = fact.broken_board_status
    if broken is not None and not isinstance(broken, TriStateEval):  # noqa: F405
        return True
    if broken is TriStateEval.TRUE and fact.is_limit_up_t:  # noqa: F405
        return True  # broken board = touched limit but closed below it
    return False



_PATH_KIND = {
    PATH_ID_GENE: MainlineRoutePathKind.SPECULATIVE_GENE_ROUTE,  # noqa: F405
    PATH_ID_STRONG_TREND: MainlineRoutePathKind.STRONG_TREND_ROUTE,  # noqa: F405
    PATH_ID_ZHONGJUN: MainlineRoutePathKind.INSTITUTIONAL_ZHONGJUN_ROUTE,  # noqa: F405
}


def _tri_and(*values: TriStateEval) -> TriStateEval:  # noqa: F405
    if TriStateEval.BLOCKED in values:
        return TriStateEval.BLOCKED
    if TriStateEval.FALSE in values:
        return TriStateEval.FALSE
    if TriStateEval.UNKNOWN in values:
        return TriStateEval.UNKNOWN
    if TriStateEval.NOT_EVALUABLE in values:
        return TriStateEval.NOT_EVALUABLE
    return TriStateEval.TRUE


def _tri_or(*values: TriStateEval) -> TriStateEval:  # noqa: F405
    if TriStateEval.BLOCKED in values:
        return TriStateEval.BLOCKED
    if TriStateEval.TRUE in values:
        return TriStateEval.TRUE
    if TriStateEval.UNKNOWN in values:
        return TriStateEval.UNKNOWN
    if TriStateEval.NOT_EVALUABLE in values:
        return TriStateEval.NOT_EVALUABLE
    return TriStateEval.FALSE


# (tri, codes, contradiction); FAILED is tri=BLOCKED + M11_M03_READ_FAILED code
# and callers must check the code before any Kleene merge (§3.2.3a guard 1).
def _component(status: object, value: object, *, valid, predicate, chain_broken: bool = False, adj_dependent: bool = True):
    if status is M03MetricFieldStatus.FAILED:  # noqa: F405
        return TriStateEval.BLOCKED, ("M11_M03_READ_FAILED",), False  # noqa: F405
    if status is M03MetricFieldStatus.BLOCKED:  # noqa: F405
        return TriStateEval.BLOCKED, (), False  # legal source block, old value ignored
    if status is M03MetricFieldStatus.UNKNOWN:  # noqa: F405
        return TriStateEval.UNKNOWN, (), False  # old value ignored, never contradiction
    if status is M03MetricFieldStatus.NOT_EVALUABLE:  # noqa: F405
        return TriStateEval.NOT_EVALUABLE, ("M11_M03_TECH_COMPONENT_NOT_EVALUABLE",), False
    if status is not M03MetricFieldStatus.VALID or (chain_broken and adj_dependent) or not valid(value):  # noqa: F405
        return TriStateEval.BLOCKED, ("M11_M03_TECH_COMPONENT_CONTRADICTION_BLOCKED",), True
    return (TriStateEval.TRUE if predicate(value) else TriStateEval.FALSE), (), False  # noqa: F405


def _bool_component(status: object, value: object, **kw):
    return _component(status, value, valid=lambda v: type(v) is bool, predicate=bool, **kw)


def _label_component(status: object, value: object, labels: frozenset, accepted: frozenset, **kw):
    return _component(status, value, valid=lambda v: isinstance(v, str) and v in labels,
                      predicate=lambda v: v in accepted, **kw)


def _six_gate_outcome(outcomes: Sequence[HardGateOutcome]) -> HardGateOutcome:  # noqa: F405
    for outcome in (
        HardGateOutcome.BLOCKED, HardGateOutcome.REJECT, HardGateOutcome.UNKNOWN,
        HardGateOutcome.NOT_EVALUABLE, HardGateOutcome.PASS,
    ):
        if outcome in outcomes:
            return outcome
    return HardGateOutcome.BLOCKED


def _board_effect(facts: Sequence[M01StockAdmissionFactView | None]) -> tuple[TriStateEval, tuple[str, ...]]:  # noqa: F405
    """§3.2.3a(3) interval semantics; missing members count as unknown_n."""
    limit_ups = strong = unknown = 0
    blocked = False
    for fact in facts:
        if fact is None:
            unknown += 1
            continue
        if ArtifactStatus.FAILED in {fact.df07_limit_status, fact.price_daily_status}:
            return TriStateEval.BLOCKED, ("M11_M01_FACT_READ_FAILED",)
        if ArtifactStatus.BLOCKED in {fact.df07_limit_status, fact.price_daily_status}:
            blocked = True
            continue
        if fact.df07_limit_status is not ArtifactStatus.COMPLETE or not _df07_core_ok(fact):
            if fact.df07_limit_status is ArtifactStatus.COMPLETE:
                blocked = True  # contradiction, not unknown
            else:
                unknown += 1
            continue
        if fact.is_limit_up_t:
            limit_ups += 1
            strong += 1
            continue
        if fact.price_daily_status is not ArtifactStatus.COMPLETE:
            unknown += 1
            continue
        close = _decimal_positive(fact.unadjusted_close_price)
        pre_close = _decimal_positive(fact.pre_close_price)
        if close is None or pre_close is None:
            unknown += 1
        elif (close - pre_close) / pre_close >= Decimal(BOARD_EFFECT_STRONG_PCT_THRESHOLD):  # noqa: F405
            strong += 1
    if blocked:
        return TriStateEval.BLOCKED, (HardGateReasonCode.HARD_GATE_BOARD_EFFECT_BLOCKED.value,)  # noqa: F405
    if limit_ups >= BOARD_EFFECT_MIN_LU_COUNT or strong >= BOARD_EFFECT_MIN_STRONG_COUNT:  # noqa: F405
        return TriStateEval.TRUE, ()
    if limit_ups + unknown >= BOARD_EFFECT_MIN_LU_COUNT or strong + unknown >= BOARD_EFFECT_MIN_STRONG_COUNT:  # noqa: F405
        return TriStateEval.UNKNOWN, ("M11_REVIEW_BOARD_EFFECT_UNKNOWN",)
    return TriStateEval.FALSE, ()


def _exchange_matches(stock_id: str, exchange: str) -> bool:
    return (
        (stock_id.endswith(".SH") and exchange == "SSE")
        or (stock_id.endswith(".SZ") and exchange == "SZSE")
        or (stock_id.endswith(".BJ") and exchange == "BSE")
    )


def _verify_m03_channel(binding, read, request):
    """Shared E1/E3 M03 two-channel guard (§2.2(4), §3.2(5)).

    Returns (state, view, codes): state in FAILED/BLOCKED/CHANNEL1/CHANNEL2.
    Outer read guard first: non-COMPLETE (except FAILED) never reads inner
    fields; read None (incl. port exception mapped by service) is FAILED;
    missing binding is BLOCKED mismatch.  Cutoff codes stay distinct.
    """
    if binding is None:
        return "BLOCKED", None, ("M11_M03_UNPINNED_OR_MISMATCH",)
    if read is None or read.read_status is ArtifactStatus.FAILED:
        return "FAILED", None, ("M11_M03_READ_FAILED",)
    if read.read_status is not ArtifactStatus.COMPLETE:
        return "BLOCKED", None, ("M11_M03_UNPINNED_OR_MISMATCH",)
    if binding.binding_channel is M03BindingChannel.PINNED_SAVED_RESULT:  # noqa: F405
        if not isinstance(read, PinnedM03ReadResult) or read.result is None:  # noqa: F405
            return "BLOCKED", None, ("M11_M03_UNPINNED_OR_MISMATCH",)
        r = read.result
        if r.composite_status is ArtifactStatus.FAILED or r.rc5_below_ma10_status is M03MetricFieldStatus.FAILED:  # noqa: F405
            return "FAILED", None, ("M11_M03_READ_FAILED",)
        cutoff = _cutoff_diag(r.cutoff_at, getattr(request, "cutoff_at"), "m03.cutoff_at")
        if cutoff:
            return "BLOCKED", None, (cutoff.code,)
        trusted = (
            r.pinned_version_ref == binding.m03_pinned_version_ref
            and r.save_status is SaveStatus.SAVED  # noqa: F405
            and r.publish_eligibility in {PublishEligibility.PUBLISHABLE, PublishEligibility.PUBLISHABLE_WITH_LIMITS}  # noqa: F405
            and r.composite_status in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL}
            and r.result_usage == "VALID_RESEARCH"
            and r.stock_id == binding.stock_id
            and r.exchange == "SSE" and binding.stock_id.endswith(".SH")
            and r.trade_date == getattr(request, "trade_date")
            and r.read_semantics == READ_SEMANTICS_PHASE1A  # noqa: F405
        )
        return ("CHANNEL1", r, ()) if trusted else ("BLOCKED", None, ("M11_M03_UNPINNED_OR_MISMATCH",))
    if not isinstance(read, PinnedM03PermissionBlockAuditReadResult) or read.audit_view is None:  # noqa: F405
        return "BLOCKED", None, ("M11_M03_UNPINNED_OR_MISMATCH",)
    a = read.audit_view
    cutoff = _cutoff_diag(a.cutoff_at, getattr(request, "cutoff_at"), "m03_audit.cutoff_at")
    if cutoff:
        return "BLOCKED", None, (cutoff.code,)
    trusted = (
        a.audit_ref == binding.m03_permission_block_audit_ref
        and a.stock_id == binding.stock_id and not a.stock_id.endswith(".SH")
        and a.exchange != "SSE" and _exchange_matches(a.stock_id, a.exchange)
        and a.trade_date == getattr(request, "trade_date")
        and a.read_semantics == READ_SEMANTICS_PHASE1A  # noqa: F405
        and a.m03_composite_status is ArtifactStatus.BLOCKED
        and a.m03_publish_eligibility is PublishEligibility.WITHHELD  # noqa: F405
        and a.m03_result_usage == "AUDIT_RECORD_ONLY"
        and a.m03_save_status is SaveStatus.NOT_ATTEMPTED  # noqa: F405
        and a.m03_pinned_version_ref is None
        and a.m03_block_reason_code == "BLOCKED_SOURCE_PERMISSION"
    )
    return ("CHANNEL2", a, ("M11_M03_NON_SSE_BLOCKED",)) if trusted else ("BLOCKED", None, ("M11_M03_UNPINNED_OR_MISMATCH",))


def _validate_live_snapshot(snapshot: PinnedLiveSnapshotReadResult, request: MainlinePoolAdmissionRequest, seed_consumption=None) -> Diagnostic | None:  # noqa: F405
    if snapshot is None or snapshot.read_status is ArtifactStatus.FAILED:
        return _diag("M11_RS05_SNAPSHOT_READ_FAILED", "live snapshot read failed")
    if (
        snapshot.live_snapshot_version != request.live_snapshot_version
        or snapshot.trade_date != request.trade_date
        or snapshot.read_semantics != READ_SEMANTICS_PHASE1A  # noqa: F405
        or (
            snapshot.read_status not in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL}
            and snapshot.live_entries
        )
        or snapshot.read_status not in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL, ArtifactStatus.UNKNOWN, ArtifactStatus.BLOCKED}
    ):
        return _diag("M11_AP_R7_NOT_LIVE_OR_BLOCKED", "live snapshot envelope is invalid")
    cutoff = _cutoff_diag(snapshot.cutoff_at, request.cutoff_at, "live_snapshot.cutoff_at")
    if cutoff:
        return cutoff
    if snapshot.read_status is ArtifactStatus.BLOCKED:
        return _diag("M11_AP_R7_NOT_LIVE_OR_BLOCKED", "live snapshot is blocked")
    if snapshot.read_status is ArtifactStatus.UNKNOWN:
        return _diag("M11_LIVE_OR_SCOPE_UNKNOWN", "live snapshot is unknown")
    ids = tuple(e.mainline_id for e in snapshot.live_entries)
    if len(ids) != len(set(ids)) or any(_blank(x) for x in ids):
        return _diag("M11_AP_R7_NOT_LIVE_OR_BLOCKED", "duplicate/blank live mainline")
    if snapshot.read_status is ArtifactStatus.COMPLETE and not snapshot.live_entries:  # §3.1: ZERO_LIVE before target-absent
        return _diag("M11_ZERO_LIVE_DAY", "credible COMPLETE live snapshot is empty")
    entries = [e for e in snapshot.live_entries if e.mainline_id == request.target_mainline_id]
    if len(entries) != 1 or entries[0].is_live_existing is not True:
        if snapshot.read_status is ArtifactStatus.PARTIAL and len(entries) == 0:
            target_cov_unknown = (
                not snapshot.live_entries
                or any(
                    (
                        getattr(ci, "coverage_state", None) == "UNKNOWN"
                        and getattr(getattr(ci, "object_key", None), "parts", ())
                        == (request.target_mainline_id,)
                    )
                    or (
                        isinstance(ci, dict)
                        and ci.get("coverage_state") == "UNKNOWN"
                        and tuple((ci.get("object_key") or {}).get("components") or ())
                        == (request.target_mainline_id,)
                    )
                    for ci in snapshot.coverage_items
                )
            )
            if target_cov_unknown:
                return _diag("M11_LIVE_OR_SCOPE_UNKNOWN", "target mainline unknown in PARTIAL live snapshot")
        return _diag("M11_AP_R7_NOT_LIVE_OR_BLOCKED", "target mainline absent or not LIVE_EXISTING")
    entry = entries[0]
    if _implicit(entry.scope_version):
        return _diag("M11_AP_R7_NOT_LIVE_OR_BLOCKED", "live target lacks scope_version")
    if entry.scope_members_verified is not True:
        missing = dict(getattr(seed_consumption, "scope_missing_keys", ()) or ())
        if not (_seed_temporary_present(seed_consumption, request)
                and entry.scope_members_verified is False
                and frozenset(missing.get(entry.mainline_id, ())) == _SEED_MISSING.get(entry.mainline_id)):
            return _diag("M11_LIVE_OR_SCOPE_UNKNOWN", "scope membership is not authoritative")
    if tuple(sorted(set(entry.member_stock_ids))) != entry.member_stock_ids or any(not _stock_id_ok(x) for x in entry.member_stock_ids):
        return _diag("M11_AP_R7_NOT_LIVE_OR_BLOCKED", "scope members are malformed")
    if not entry.member_stock_ids:
        return _diag("M11_EMPTY_VERIFIED_SCOPE", "verified scope is empty")
    return None


def _validate_m09(read, request, scope_version: str, seed_consumption=None):
    """Appendix B1a UM1-UM6.  Returns None (UM6) or (diag, status, eligibility)."""
    withheld = PublishEligibility.WITHHELD  # noqa: F405
    if read is None or read.read_status is ArtifactStatus.FAILED:
        return _diag("M11_M09_E1_READ_FAILED", "M09 pinned read failed"), ArtifactStatus.FAILED, withheld
    view = read.result if read.read_status is ArtifactStatus.COMPLETE else None
    if view is not None and view.artifact_status is ArtifactStatus.FAILED:
        return _diag("M11_M09_E1_READ_FAILED", "M09 artifact FAILED"), ArtifactStatus.FAILED, withheld
    if view is None:
        return _diag("M11_M09_E1_UNPINNED_OR_MISMATCH", "M09 outer read guard failed"), ArtifactStatus.BLOCKED, withheld
    cutoff = _cutoff_diag(view.cutoff_at, request.cutoff_at, "m09.cutoff_at")
    if cutoff:
        return cutoff, ArtifactStatus.BLOCKED, withheld
    if (
        _blank(view.pinned_version_ref) or view.pinned_version_ref != request.m09_e1_pinned_version_ref
        or view.save_status is not SaveStatus.SAVED  # noqa: F405
        or view.publish_eligibility is PublishEligibility.NOT_PUBLISHED  # noqa: F405
        or view.mainline_id != request.target_mainline_id or view.scope_version != scope_version
        or view.trade_date != request.trade_date or view.read_semantics != READ_SEMANTICS_PHASE1A  # noqa: F405
    ):
        return _diag("M11_M09_E1_UNPINNED_OR_MISMATCH", "M09 trust/identity guard failed (UM2)"), ArtifactStatus.BLOCKED, withheld
    combo = (view.artifact_status, view.has_coexisting_not_evaluable, view.publish_eligibility)
    if view.entry_kind != "E1_SINGLE_CYCLE" or type(view.has_coexisting_not_evaluable) is not bool:
        return _diag("M11_M09_E1_UNPINNED_OR_MISMATCH", "M09 entry/NE-flag guard failed (UM3)"), ArtifactStatus.BLOCKED, withheld
    if _seed_temporary_present(seed_consumption, request) and combo == (
            ArtifactStatus.UNKNOWN, True, PublishEligibility.PUBLISHABLE_WITH_LIMITS):  # noqa: F405
        # D1 exact UNKNOWN only; pinned ref/scope/date/cutoff already
        # checked above.  Formal path (seed=None) is unchanged.
        return None
    if combo in {(ArtifactStatus.UNKNOWN, False, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
                 (ArtifactStatus.UNKNOWN, True, withheld)}:
        return (_diag("M11_M09_E1_UNKNOWN_R_C7_REJECTED", "legal M09 UNKNOWN; R-c7 rejects formal admission"),
                ArtifactStatus.UNKNOWN, view.publish_eligibility)
    if view.artifact_status is ArtifactStatus.NOT_EVALUABLE and view.publish_eligibility is withheld:
        return (_diag("M11_M09_E1_NOT_EVALUABLE", "legal M09 NOT_EVALUABLE"),
                ArtifactStatus.NOT_EVALUABLE, withheld)
    if combo in {(ArtifactStatus.COMPLETE, False, PublishEligibility.PUBLISHABLE),
                 (ArtifactStatus.COMPLETE, False, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
                 (ArtifactStatus.PARTIAL, False, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
                 (ArtifactStatus.PARTIAL, True, PublishEligibility.PUBLISHABLE_WITH_LIMITS)}:
        return None
    return _diag("M11_M09_E1_UNPINNED_OR_MISMATCH", "illegal M09 status/eligibility combo (UM3)"), ArtifactStatus.BLOCKED, withheld


def _e1_summary(items: Sequence[MainlinePoolAdmissionItem], scope_count: int) -> E1SummaryCounts:  # noqa: F405
    ds = [item.admission_disposition for item in items]
    return E1SummaryCounts(
        scope_member_count=scope_count,
        qualification_item_count=len(items),
        already_in_pool_count=ds.count(AdmissionDisposition.ALREADY_IN_POOL_SKIPPED),
        proposed_eligible_count=ds.count(AdmissionDisposition.ADMISSION_PROPOSED),
        excluded_by_hard_gate_count=ds.count(AdmissionDisposition.EXCLUDED_BY_HARD_GATE),
        not_eligible_count=ds.count(AdmissionDisposition.NOT_ELIGIBLE),
        unknown_count=sum(d in {AdmissionDisposition.REJECTED_UPSTREAM_UNKNOWN, AdmissionDisposition.GATE_EVIDENCE_UNKNOWN, AdmissionDisposition.ROUTE_EVIDENCE_UNKNOWN} for d in ds),
        not_evaluable_count=ds.count(AdmissionDisposition.NOT_EVALUABLE_RULE_PENDING),
        blocked_count=ds.count(AdmissionDisposition.BLOCKED),
        failed_count=ds.count(AdmissionDisposition.FAILED),
    )


def _df07_state(fact) -> tuple[str, tuple[str, ...]]:
    st = fact.df07_limit_status
    if st is ArtifactStatus.FAILED:
        return "FAILED", ("M11_M01_FACT_READ_FAILED",)
    if st is ArtifactStatus.BLOCKED:
        return "BLOCKED", ("M11_M01_DF07_BLOCKED",)
    if st is ArtifactStatus.UNKNOWN:
        return "UNKNOWN", ()
    if st is not ArtifactStatus.COMPLETE or _df07_e1_contradiction(fact):
        return "CONTRADICTION", ("M11_M01_FACT_CONTRADICTION_BLOCKED",)
    return "OK", ()


def _tech_gate(tri, codes, contradiction, *, reject_code, unknown_code, review_code):
    """hard2/channel style gate; returns (outcome, codes, review_flags)."""
    if tri is TriStateEval.BLOCKED:  # noqa: F405
        extra = () if contradiction else (HardGateReasonCode.HARD_GATE_TECH_SOURCE_BLOCKED.value,)  # noqa: F405
        return HardGateOutcome.BLOCKED, (*codes, *extra), ()  # noqa: F405
    if tri is TriStateEval.UNKNOWN:
        return HardGateOutcome.UNKNOWN, (*codes, unknown_code), (review_code,)
    if tri is TriStateEval.NOT_EVALUABLE:
        return HardGateOutcome.NOT_EVALUABLE, (*codes, HardGateReasonCode.HARD_GATE_TECH_NOT_EVALUABLE.value), ()
    if tri is TriStateEval.TRUE:
        return HardGateOutcome.REJECT, (*codes, reject_code), ()
    return HardGateOutcome.PASS, codes, ()


def _ma150_gate(comp, exempt: str, identity: bool, df07_codes):
    """§3.2.3a(5) 20-cell table. comp tri TRUE=down; BLOCKED=legal source block
    only (contradiction pre-short-circuited by caller).
    Returns (outcome, codes, review, gate_has_coexisting_ne)."""
    tri, codes, _ = comp
    H, R = HardGateOutcome, HardGateReasonCode  # noqa: F405
    if exempt == "EXEMPT_TRUE":
        review = ()
        if tri is TriStateEval.TRUE:  # noqa: F405
            review = ("M11_REVIEW_MA150_EXEMPTED_BY_IDENTITY" if identity else "M11_REVIEW_MA150_EXEMPTED_BY_BOARDS",)
        elif tri is TriStateEval.UNKNOWN:
            review = ("M11_REVIEW_MA150_GATE_UNKNOWN",)
        return H.PASS, codes, review, False
    if tri is TriStateEval.FALSE:
        return H.PASS, codes, (), False
    if tri is TriStateEval.TRUE:
        if exempt == "EXEMPT_FALSE":
            return H.REJECT, (*codes, R.HARD_GATE_MA150_DOWNTREND.value), (), False
        if exempt == "EXEMPT_UNKNOWN":
            return H.UNKNOWN, (*codes, R.HARD_GATE_MA150_UNKNOWN.value), ("M11_REVIEW_MA150_GATE_UNKNOWN",), False
        return H.BLOCKED, (*codes, *df07_codes), (), False
    if tri is TriStateEval.UNKNOWN:
        if exempt == "EXEMPT_BLOCKED":
            return H.BLOCKED, (*codes, *df07_codes), ("M11_REVIEW_MA150_GATE_UNKNOWN",), False
        return H.UNKNOWN, (*codes, R.HARD_GATE_MA150_UNKNOWN.value), ("M11_REVIEW_MA150_GATE_UNKNOWN",), False
    if tri is TriStateEval.NOT_EVALUABLE:
        if exempt == "EXEMPT_FALSE":
            return H.NOT_EVALUABLE, (*codes, R.HARD_GATE_TECH_NOT_EVALUABLE.value), (), True
        if exempt == "EXEMPT_UNKNOWN":
            return H.UNKNOWN, (*codes, R.HARD_GATE_MA150_UNKNOWN.value), ("M11_REVIEW_MA150_GATE_UNKNOWN",), True
        return H.BLOCKED, (*codes, *df07_codes), (), True
    return H.BLOCKED, (*codes, R.HARD_GATE_TECH_SOURCE_BLOCKED.value), (), False  # BLOCKED_SOURCE


def _e1_stock_gates(fact, board_effect, board_codes, m03, identity_exempt: bool):
    """All six gates, no short-circuit (FROZEN_VERIFIED).

    m03 = (state, view, codes).  Returns dict or {'failed': codes}.
    """
    state, view, m03_codes = m03
    if state == "FAILED" or "M11_M01_FACT_READ_FAILED" in board_codes:
        return {"failed": _dedup_sorted((*m03_codes, *board_codes))}
    df07, df07_codes = _df07_state(fact)
    if df07 == "FAILED":
        return {"failed": df07_codes}
    H, R, T = HardGateOutcome, HardGateReasonCode, TriStateEval  # noqa: F405
    if board_effect is T.TRUE:
        board_out, board_gate_codes, board_review = H.PASS, (), ()
    elif board_effect is T.FALSE:
        board_out, board_gate_codes, board_review = H.REJECT, (R.HARD_GATE_NO_BOARD_EFFECT.value,), ()
    elif board_effect is T.UNKNOWN:
        board_out, board_gate_codes, board_review = H.UNKNOWN, (R.HARD_GATE_BOARD_EFFECT_UNKNOWN.value,), ("M11_REVIEW_BOARD_EFFECT_UNKNOWN",)
    else:
        board_out, board_gate_codes, board_review = H.BLOCKED, board_codes, ()

    chain = False
    components = None
    if state == "CHANNEL1":
        chain = any(d.code in _ADJ_CHAIN_BROKEN_CODES for d in view.diagnostics)
        components = view.e1_technical_components
        if components is None:  # §3.2.3a: all 13 NOT_EVALUABLE (DTO defaults)
            components = M03E1TechnicalComponentsView()  # noqa: F405
        if any(x is not None and not isinstance(x, T) for x in
               (components.strong_seven_r2_evidence, components.strong_seven_r7_evidence)):
            state, m03_codes = "BLOCKED", ("M11_M03_TECH_COMPONENT_CONTRADICTION_BLOCKED",)
            components = None
    if components is not None:
        hard2_c = _bool_component(components.hard2_support_break_status, components.hard2_support_break_value, chain_broken=chain)
        ma150_c = _bool_component(components.ma150_20d_down_status, components.ma150_20d_down_value, chain_broken=chain)
        channel_c = _component(
            components.channel_state_status, components.channel_state_value,
            valid=lambda v: isinstance(v, ChannelStateKind) and v in {  # noqa: F405
                ChannelStateKind.IN_CHANNEL, ChannelStateKind.LINE_BROKEN_PENDING,
                ChannelStateKind.BROKEN_BASING, ChannelStateKind.CONFIRMED_OUT},
            predicate=lambda v: v is ChannelStateKind.IN_CHANNEL, chain_broken=chain)
        if any("M11_M03_READ_FAILED" in c[1] for c in (hard2_c, ma150_c, channel_c)):
            return {"failed": ("M11_M03_READ_FAILED",)}
        channel_state = (components.channel_state_value if channel_c[0] in {T.TRUE, T.FALSE}
                         else {T.UNKNOWN: ChannelStateKind.UNKNOWN, T.NOT_EVALUABLE: ChannelStateKind.NOT_EVALUABLE}.get(channel_c[0], ChannelStateKind.BLOCKED))
    else:  # CHANNEL2 legal source block, or binding/contradiction BLOCKED
        blocked = (T.BLOCKED, m03_codes, state != "CHANNEL2")
        hard2_c = ma150_c = channel_c = blocked
        channel_state = ChannelStateKind.BLOCKED  # noqa: F405

    hard2_out, hard2_codes, hard2_review = _tech_gate(
        *hard2_c, reject_code=R.HARD_GATE_HARD2_SUPPORT_BREAK.value,
        unknown_code=R.HARD_GATE_HARD2_UNKNOWN.value, review_code="M11_REVIEW_HARD2_EXCLUSION_UNKNOWN")
    channel_out, channel_codes, channel_review = _tech_gate(
        *channel_c, reject_code=R.HARD_GATE_DESCENDING_CHANNEL.value,
        unknown_code=R.HARD_GATE_CHANNEL_UNKNOWN.value, review_code="M11_REVIEW_CHANNEL_GATE_UNKNOWN")
    if channel_state is ChannelStateKind.LINE_BROKEN_PENDING:  # noqa: F405
        channel_review += ("M11_REVIEW_CHANNEL_LINE_BROKEN_PENDING",)

    board_exempt = df07 == "OK" and fact.streak_days >= 2
    if ma150_c[2] or df07 == "CONTRADICTION":  # pre-short 2: exemption never lifts
        ma150_out = H.BLOCKED
        ma150_codes = _dedup_sorted((*ma150_c[1], *(df07_codes if df07 == "CONTRADICTION" else ())))
        ma150_review, ma150_ne = (), False
    else:
        exempt = ("EXEMPT_TRUE" if identity_exempt or board_exempt else
                  "EXEMPT_UNKNOWN" if df07 == "UNKNOWN" else
                  "EXEMPT_BLOCKED" if df07 == "BLOCKED" else "EXEMPT_FALSE")
        ma150_out, ma150_codes, ma150_review, ma150_ne = _ma150_gate(ma150_c, exempt, identity_exempt, df07_codes)
    return {
        "board": board_out, "hard2": hard2_out, "ma150": ma150_out, "channel": channel_out,
        "channel_state": channel_state, "components": components, "chain": chain,
        "codes": _dedup_sorted((*board_gate_codes, *hard2_codes, *ma150_codes, *channel_codes)),
        "review": _dedup_sorted((*board_review, *hard2_review, *ma150_review, *channel_review)),
        "gate_ne": ma150_ne, "identity_exempt": identity_exempt,
        "board_exempt": board_exempt and not identity_exempt,
    }


def _gene_route(fact, c, chain, board_effect, rank, identity):
    T = TriStateEval  # noqa: F405
    codes: list[str] = []
    df07, df07_codes = _df07_state(fact)
    if df07 == "UNKNOWN":
        a = T.UNKNOWN
    elif df07 != "OK":
        a = T.BLOCKED; codes.extend(df07_codes)
    elif fact.lu_count_6d is None or fact.lu_window_6d_has_unknown is None:
        a = T.UNKNOWN
    elif fact.lu_count_6d >= 1:
        a = T.TRUE
    else:
        a = T.UNKNOWN if fact.lu_window_6d_has_unknown else T.FALSE
    b = _tri_and(T.TRUE, board_effect)
    # Rule C
    if df07 == "UNKNOWN":
        c1 = not_broken = T.UNKNOWN
    elif df07 != "OK":
        c1 = not_broken = T.BLOCKED
    else:
        c1 = T.TRUE if fact.streak_days >= 2 else T.FALSE
        broken = fact.broken_board_status
        not_broken = (T.UNKNOWN if broken in {None, T.UNKNOWN} else T.TRUE if broken is T.FALSE
                      else T.FALSE if broken is T.TRUE else broken)
    c2 = _label_component(c.volume_pattern_status, c.volume_pattern_label, _VOLUME_PATTERN_LABELS,
                          frozenset({"放量上涨"}), chain_broken=chain, adj_dependent=False)
    c3 = _label_component(c.pullback_status_status, c.pullback_status_label, _PULLBACK_LABELS,
                          frozenset({"缩量回踩"}), chain_broken=chain)
    codes.extend(c2[1]); codes.extend(c3[1])
    c_parts = (c1, c2[0], c3[0], not_broken)
    if "M11_M03_READ_FAILED" in codes or T.BLOCKED in c_parts:
        rule_c = T.BLOCKED
    elif chain:  # §3.2.3b: adj-chain break forces C UNKNOWN after FAILED/BLOCKED guards
        rule_c = T.UNKNOWN
    else:
        rule_c = _tri_and(_tri_or(c1, c2[0], c3[0]), not_broken)
    # Rule D five-choose-two
    def trend_ok(v):
        try:
            return isinstance(v, str) and bool(v.strip()) and Decimal(v).is_finite()
        except (InvalidOperation, ValueError):
            return False
    d_comps = [
        _bool_component(c.ma5_10_20_bull_status, c.ma5_10_20_bull_value, chain_broken=chain),
        _bool_component(c.high_volume_unbroken_status, c.high_volume_unbroken_value, chain_broken=chain),
        _label_component(c.breakout_status_status, c.breakout_status_label, _BREAKOUT_LABELS, frozenset({"放量突破"}), chain_broken=chain),
        _label_component(c.position_label_status, c.position_label_value, _POSITION_LABELS, _POSITION_LABELS, chain_broken=chain),
        _component(c.trend_score_status, c.trend_score_value, valid=trend_ok,
                   predicate=lambda v: Decimal(v) >= Decimal(RULE_D_TREND_SCORE_MIN), chain_broken=chain),  # noqa: F405
    ]
    for x in d_comps:
        codes.extend(x[1])
    d_vals = [x[0] for x in d_comps]
    if T.BLOCKED in d_vals:
        d = T.BLOCKED
    elif d_vals.count(T.TRUE) >= RULE_D_MIN_TRUE_COUNT:  # noqa: F405
        d = T.TRUE
    elif d_vals.count(T.FALSE) >= 4:
        d = T.FALSE
    elif T.UNKNOWN in d_vals:
        d = T.UNKNOWN
    else:
        d = T.NOT_EVALUABLE
    if identity or (df07 == "OK" and fact.streak_days >= 2) or (rank is not None and rank <= TRIAL_POSITION_RANK_FLOOR):  # noqa: F405
        floor = T.TRUE
    elif rank is None or df07 == "UNKNOWN":
        floor = T.UNKNOWN
    elif df07 != "OK":
        floor = T.BLOCKED
    else:
        floor = T.FALSE
    rules = (a, b, rule_c, d)
    known = sum(x is T.TRUE for x in rules)
    maybe = sum(x is not T.FALSE for x in rules)
    if T.BLOCKED in rules:
        base = T.BLOCKED
    elif a is T.FALSE or maybe < GENE_MIN_PASS_COUNT:  # noqa: F405
        base = T.FALSE
    elif a is T.TRUE and known >= GENE_MIN_PASS_COUNT:  # noqa: F405
        base = T.TRUE
    elif T.UNKNOWN in rules:
        base = T.UNKNOWN
    else:
        base = T.NOT_EVALUABLE
    gene = _tri_and(base, floor, rule_c)
    kwargs = dict(gene_rule_a_status=a, gene_rule_b_status=b, gene_rule_c_status=rule_c,
                  gene_rule_d_status=d, gene_position_floor_status=floor,
                  gene_pass_count_known_true=known)
    ne = T.NOT_EVALUABLE in (*rules, floor, *d_vals, c2[0], c3[0])
    return gene, kwargs, _dedup_sorted(codes), ne, rule_c


def evaluate_mainline_pool_admission(
    request: MainlinePoolAdmissionRequest,  # noqa: F405
    *,
    calendar: CalendarDayView,  # noqa: F405
    live_snapshot: PinnedLiveSnapshotReadResult,  # noqa: F405
    pool_snapshot: PinnedPoolSnapshotReadResult,  # noqa: F405
    role_snapshot: PinnedRoleSnapshotReadResult,  # noqa: F405
    m09_read: PinnedM09E1ReadResult,  # noqa: F405
    stock_batch: M01StockBatchReadResult,  # noqa: F405
    m03_reads: Mapping[str, PinnedM03ReadResult | PinnedM03PermissionBlockAuditReadResult] | None = None,  # noqa: F405
    seed_consumption=None,
) -> M11MainlineAdmissionRunOutput:  # noqa: F405
    kind = M11EntryKind.E1_MAINLINE_POOL_ADMISSION  # noqa: F405
    preflight = _entry_preflight(request, kind)
    if preflight:
        return _early_run_output(kind, ArtifactStatus.BLOCKED, preflight)
    for error in (
        _validate_calendar(calendar, request),
        _validate_live_snapshot(live_snapshot, request, seed_consumption),
        _validate_pool_snapshot(pool_snapshot, expected_version=request.pool_snapshot_version, request=request, domain_filter=QualificationDomainType.MAINLINE, seed_consumption=seed_consumption),  # noqa: F405
        _validate_role_snapshot(role_snapshot, expected_version=request.role_snapshot_version, request=request, e1=True),
    ):
        if error:
            return _early_run_output(kind, _early_status_for_code(error.code), error)
    role_entry = next((e for e in role_snapshot.entries if e.mainline_id == request.target_mainline_id), None)
    if role_entry is None or (_entry_has_unknown_role(role_entry)
                              and not _seed_temporary_present(seed_consumption, request)):
        return _early_run_output(kind, ArtifactStatus.UNKNOWN,
                                 _diag("M11_ROLE_SNAPSHOT_UNKNOWN", "target role entry absent or IDENTITY_UNKNOWN (whole batch)"))
    live = next(e for e in live_snapshot.live_entries if e.mainline_id == request.target_mainline_id)
    m09 = _validate_m09(m09_read, request, live.scope_version or "", seed_consumption)
    if m09:
        return _early_run_output(kind, m09[1], m09[0], m09[2])
    batch_error = _validate_m01_batch(stock_batch, request=request, requested=live.member_stock_ids)
    if batch_error:
        return _early_run_output(kind, _early_status_for_code(batch_error.code), batch_error)
    facts = _m01_facts(stock_batch)
    m03_reads = m03_reads or {}
    bindings = {b.stock_id: b for b in request.m03_stock_bindings}
    active_roles = {(r.stock_id, r.role_type) for r in role_entry.active_formal_roles}
    board_effect, board_codes = _board_effect([facts.get(x) for x in live.member_stock_ids])
    ranked = sorted(((-_decimal_positive(f.daily_amount_yuan), f.stock_id) for f in facts.values()
                     if _decimal_positive(f.daily_amount_yuan) is not None), key=lambda v: (v[0], v[1]))
    amount_rank = {sid: i + 1 for i, (_, sid) in enumerate(ranked)}
    active = {r.qualification_key for r in pool_snapshot.active_records}
    upstream_partial = (stock_batch.read_status is ArtifactStatus.PARTIAL
                        or m09_read.result.artifact_status is ArtifactStatus.PARTIAL)
    if seed_consumption is not None and request.strong_v17_gate_status is StrongV17GateStatus.FROZEN_VERIFIED:  # noqa: F405
        return _early_run_output(kind, ArtifactStatus.BLOCKED, _diag("M11_M09_E1_UNPINNED_OR_MISMATCH", "seed branch is OPEN-M11-01 pending only"))
    frozen = request.strong_v17_gate_status is StrongV17GateStatus.FROZEN_VERIFIED  # noqa: F405
    pinned_refs: set[str] = set(); audit_refs: set[str] = set()
    diagnostics: list[Diagnostic] = []
    items: list[MainlinePoolAdmissionItem] = []  # noqa: F405

    for stock_id in live.member_stock_ids:
        fact = facts.get(stock_id)
        identity = False if seed_consumption is not None else ((stock_id, "FORMAL_LEADER") in active_roles or (stock_id, "FORMAL_ZHONGJUN") in active_roles)
        # per-stock M03 verification (once), only if some path is not in pool
        m03 = None
        if fact is not None and any(QualificationKey(stock_id, QualificationDomainType.MAINLINE, request.target_mainline_id, p) not in active for p in request.target_path_ids):  # noqa: F405
            diagnostics.append(_diag("M11_F10_SOURCE_RETIRED", "M01 FLOW.F10.NET is SOURCE_RETIRED; disclosure only, Tushare not substituted", "f10_source_status", request.target_mainline_id, stock_id))
            m03 = _verify_m03_channel(bindings.get(stock_id), m03_reads.get(stock_id), request)
            if m03[0] == "CHANNEL1":
                pinned_refs.add(m03[1].pinned_version_ref)
                upstream_partial = upstream_partial or m03[1].composite_status is ArtifactStatus.PARTIAL
            elif m03[0] == "CHANNEL2":
                audit_refs.add(m03[1].audit_ref)
        gate = gates = None; gate_failed = False
        if fact is not None and m03 is not None:
            try:
                gate, _ = _gate_from_fact(fact)
            except RuntimeError:
                gate_failed = True
            if frozen and not gate_failed:
                gates = _e1_stock_gates(fact, board_effect, board_codes, m03, identity)

        for path_id in sorted(request.target_path_ids):
            key = QualificationKey(stock_id, QualificationDomainType.MAINLINE, request.target_mainline_id, path_id)  # noqa: F405
            def make(disposition, status, reasons=(), hard=None, route=None, extended=None, ne=False, review=()):
                return MainlinePoolAdmissionItem(  # noqa: F405
                    qualification_key=key, admission_disposition=disposition, item_status=status,
                    has_coexisting_not_evaluable=ne, hard_gate_audit=hard, route_evaluation_audit=route,
                    extended_hard_gates_audit=extended, primary_mainline_id=request.target_mainline_id,
                    primary_mainline_rank_key=(True, board_effect is not TriStateEval.TRUE,  # noqa: F405
                                               amount_rank.get(stock_id, _RANK_KEY_MISSING_AMOUNT_RANK),
                                               request.target_mainline_id) if hard is not None else None,
                    review_flags=_dedup_sorted(review),
                    eligible_for_ap_r6_submission=disposition is AdmissionDisposition.ADMISSION_PROPOSED,  # noqa: F405
                    reason_codes=_dedup_sorted(reasons))
            if key in active:
                items.append(make(AdmissionDisposition.ALREADY_IN_POOL_SKIPPED, ArtifactStatus.COMPLETE, ("M11_ALREADY_IN_POOL_SKIPPED",)))
                continue
            if fact is None:
                items.append(make(AdmissionDisposition.REJECTED_UPSTREAM_UNKNOWN, ArtifactStatus.UNKNOWN, ("M11_M01_ROWS_MISSING_UNKNOWN",)))
                continue
            if gate_failed or (gates and "failed" in gates):
                codes = ("M11_M01_FACT_READ_FAILED",) if gate_failed else gates["failed"]
                items.append(make(AdmissionDisposition.FAILED, ArtifactStatus.FAILED, codes, hard=gate))
                continue
            if not frozen:
                # 16-cell cat/price, then M03 binding guard, then fail-closed NE (§3.2(3))
                if gate.overall_outcome is HardGateOutcome.REJECT:  # noqa: F405
                    items.append(make(AdmissionDisposition.EXCLUDED_BY_HARD_GATE, ArtifactStatus.COMPLETE, gate.reason_codes, hard=gate)); continue
                if gate.overall_outcome is HardGateOutcome.UNKNOWN:
                    items.append(make(AdmissionDisposition.GATE_EVIDENCE_UNKNOWN, ArtifactStatus.UNKNOWN, gate.reason_codes, hard=gate)); continue
                if gate.overall_outcome is HardGateOutcome.BLOCKED:
                    items.append(make(AdmissionDisposition.BLOCKED, ArtifactStatus.BLOCKED, gate.reason_codes, hard=gate)); continue
                state, view, codes = m03
                if state == "FAILED":
                    items.append(make(AdmissionDisposition.FAILED, ArtifactStatus.FAILED, codes, hard=gate)); continue
                if state in {"BLOCKED", "CHANNEL2"}:
                    route = RouteEvaluationAudit(  # noqa: F405
                        _PATH_KIND[path_id], ArtifactStatus.BLOCKED,
                        ArtifactStatus.BLOCKED if path_id == PATH_ID_GENE else None,  # noqa: F405
                        request.m09_e1_pinned_version_ref, None, fact.tushare_large_net_yuan,
                        m03_permission_block_audit_ref=view.audit_ref if state == "CHANNEL2" else None,
                        open_gate_codes=("OPEN-M11-01:PENDING_TARGETED_VERIFICATION",))
                    if state == "CHANNEL2":
                        diagnostics.append(_diag("M11_M03_NON_SSE_BLOCKED", "non-SSE M03 permission block verified", "route_evaluation_audit", request.target_mainline_id, stock_id, path_id))
                    items.append(make(AdmissionDisposition.BLOCKED, ArtifactStatus.BLOCKED, codes, hard=gate, route=route)); continue
                route = RouteEvaluationAudit(
                    _PATH_KIND[path_id], ArtifactStatus.NOT_EVALUABLE,
                    ArtifactStatus.NOT_EVALUABLE if path_id == PATH_ID_GENE else None,
                    request.m09_e1_pinned_version_ref, view.pinned_version_ref, fact.tushare_large_net_yuan,
                    open_gate_codes=("OPEN-M11-01:PENDING_TARGETED_VERIFICATION",))
                diagnostics.append(_diag("M11_STRONG_V17_CONTRACT_GATE_PENDING", "OPEN-M11-01 pending; positive route fail-closed", "route_evaluation_audit", request.target_mainline_id, stock_id, path_id))
                items.append(make(AdmissionDisposition.NOT_EVALUABLE_RULE_PENDING, ArtifactStatus.NOT_EVALUABLE,
                                  ("M11_STRONG_V17_CONTRACT_GATE_PENDING",), hard=gate, route=route, ne=True))
                continue

            combined = _six_gate_outcome((gate.category_gate_outcome, gate.price_gate_outcome,
                                          gates["board"], gates["hard2"], gates["ma150"], gates["channel"]))
            extended = E1ExtendedHardGatesAudit(  # noqa: F405
                no_board_effect_outcome=gates["board"], hard2_support_break_outcome=gates["hard2"],
                ma150_trend_outcome=gates["ma150"], ma150_exempted_by_identity=gates["identity_exempt"],
                ma150_exempted_by_boards=gates["board_exempt"], descending_channel_outcome=gates["channel"],
                channel_state=gates["channel_state"], combined_six_gate_outcome=combined,
                reason_codes=gates["codes"])
            ne = gates["gate_ne"] or HardGateOutcome.NOT_EVALUABLE in {gates["hard2"], gates["ma150"], gates["channel"]}
            reasons = (*gate.reason_codes, *gates["codes"])
            if combined is not HardGateOutcome.PASS:
                disp, status = {
                    HardGateOutcome.REJECT: (AdmissionDisposition.EXCLUDED_BY_HARD_GATE, ArtifactStatus.COMPLETE),
                    HardGateOutcome.UNKNOWN: (AdmissionDisposition.GATE_EVIDENCE_UNKNOWN, ArtifactStatus.UNKNOWN),
                    HardGateOutcome.NOT_EVALUABLE: (AdmissionDisposition.NOT_EVALUABLE_RULE_PENDING, ArtifactStatus.NOT_EVALUABLE),
                    HardGateOutcome.BLOCKED: (AdmissionDisposition.BLOCKED, ArtifactStatus.BLOCKED),
                }[combined]
                items.append(make(disp, status, reasons, hard=gate, extended=extended, ne=ne, review=gates["review"]))
                continue
            # GH_PASS => CHANNEL1 with components
            c, chain, rank = gates["components"], gates["chain"], amount_rank.get(stock_id)
            c_status = None
            if path_id == PATH_ID_GENE:  # noqa: F405
                tri, kwargs, route_codes, route_ne, rule_c = _gene_route(fact, c, chain, board_effect, rank, identity)
                c_status = {TriStateEval.TRUE: ArtifactStatus.COMPLETE, TriStateEval.FALSE: ArtifactStatus.COMPLETE,  # noqa: F405
                            TriStateEval.UNKNOWN: ArtifactStatus.UNKNOWN, TriStateEval.NOT_EVALUABLE: ArtifactStatus.NOT_EVALUABLE,
                            TriStateEval.BLOCKED: ArtifactStatus.BLOCKED}[rule_c]
            elif path_id == PATH_ID_STRONG_TREND:  # noqa: F405
                comps = [_bool_component(c.ma5_3d_above_status, c.ma5_3d_above_value, chain_broken=chain),
                         _bool_component(c.ma5_10_20_bull_status, c.ma5_10_20_bull_value, chain_broken=chain),
                         _bool_component(c.new_high_60d_in_20d_status, c.new_high_60d_in_20d_value, chain_broken=chain),
                         _bool_component(c.ma30w_rising_status, c.ma30w_rising_value, chain_broken=chain)]
                route_codes = _dedup_sorted(x for comp in comps for x in comp[1])
                rank_ok = (TriStateEval.UNKNOWN if rank is None else
                           TriStateEval.TRUE if rank <= TRIAL_STRONG_TREND_AMOUNT_RANK_TOP else TriStateEval.FALSE)  # noqa: F405
                seven = _tri_and(comps[1][0], TriStateEval.TRUE, comps[2][0])
                tri = _tri_and(comps[0][0], rank_ok, seven, comps[3][0])
                kwargs = dict(strong_trend_ma5_3d_status=comps[0][0], strong_trend_amount_rank_top3_status=rank_ok,
                              strong_trend_seven_156_status=seven, strong_trend_ma30w_rising_status=comps[3][0])
                route_ne = TriStateEval.NOT_EVALUABLE in [x[0] for x in comps]
            else:
                # absent zhongjun identity is UNKNOWN, never invented/FALSE (§3.2.3b(3))
                zj = TriStateEval.TRUE if (stock_id, "FORMAL_ZHONGJUN") in active_roles else TriStateEval.UNKNOWN
                tri = _tri_and(TriStateEval.TRUE, board_effect, TriStateEval.TRUE, zj)
                kwargs = dict(zhongjun_alive_status=TriStateEval.TRUE, zhongjun_board_effect_status=board_effect,
                              zhongjun_not_faded_status=TriStateEval.TRUE, zhongjun_identity_status=zj)
                route_codes, route_ne = (), False
            if "M11_M03_READ_FAILED" in route_codes:
                disp, status = AdmissionDisposition.FAILED, ArtifactStatus.FAILED
            elif tri is TriStateEval.BLOCKED:
                disp, status = AdmissionDisposition.BLOCKED, ArtifactStatus.BLOCKED
            elif tri is TriStateEval.TRUE:
                disp, status = AdmissionDisposition.ADMISSION_PROPOSED, (ArtifactStatus.PARTIAL if upstream_partial else ArtifactStatus.COMPLETE)
            elif tri is TriStateEval.FALSE:
                disp, status = AdmissionDisposition.NOT_ELIGIBLE, (ArtifactStatus.PARTIAL if upstream_partial else ArtifactStatus.COMPLETE)
            elif tri is TriStateEval.UNKNOWN:
                disp, status = AdmissionDisposition.ROUTE_EVIDENCE_UNKNOWN, ArtifactStatus.UNKNOWN
            else:
                disp, status = AdmissionDisposition.NOT_EVALUABLE_RULE_PENDING, ArtifactStatus.NOT_EVALUABLE
            route = RouteEvaluationAudit(_PATH_KIND[path_id], status, c_status, request.m09_e1_pinned_version_ref,
                                         m03[1].pinned_version_ref, fact.tushare_large_net_yuan,
                                         review_flags=gates["review"], **kwargs)
            items.append(make(disp, status, (*reasons, *route_codes), hard=gate, route=route,
                              extended=extended, ne=ne or route_ne, review=gates["review"]))

    # rank_key first element = whole gene route not TRUE (proposed <=> GH_PASS+gene TRUE)
    gene_true = {x.qualification_key.stock_id for x in items
                 if x.qualification_key.path_id == PATH_ID_GENE and x.admission_disposition is AdmissionDisposition.ADMISSION_PROPOSED}  # noqa: F405
    items = [replace(x, primary_mainline_rank_key=(x.qualification_key.stock_id not in gene_true, *x.primary_mainline_rank_key[1:]))
             if x.primary_mainline_rank_key else x for x in items]
    items.sort(key=lambda x: (x.qualification_key.stock_id, x.qualification_key.path_id))
    signal_records: list[SignalOnlyRecord] = []  # noqa: F405
    if frozen and set(request.target_path_ids) == _ALLOWED_E1_PATH_IDS:
        done = {AdmissionDisposition.NOT_ELIGIBLE, AdmissionDisposition.ROUTE_EVIDENCE_UNKNOWN,
                AdmissionDisposition.NOT_EVALUABLE_RULE_PENDING}
        for stock_id in live.member_stock_ids:
            stock_items = [x for x in items if x.qualification_key.stock_id == stock_id]
            fact = facts.get(stock_id)
            if (len(stock_items) == 3 and all(x.admission_disposition in done for x in stock_items)
                    and all(x.extended_hard_gates_audit is not None
                            and x.extended_hard_gates_audit.combined_six_gate_outcome is HardGateOutcome.PASS
                            for x in stock_items)  # GH_PASS + route actually evaluated
                    and fact is not None and _df07_state(fact)[0] == "OK"
                    and type(fact.lu_count_7d) is int and fact.lu_count_7d >= 2
                    and not (fact.is_limit_up_t and fact.is_limit_up_t_minus_1 and fact.streak_days >= 2)):
                signal_records.append(SignalOnlyRecord(stock_id, request.target_mainline_id, SignalOnlyKind.MULTI_LIMIT_UP_IN_7D, fact.lu_count_7d))  # noqa: F405
                diagnostics.append(_diag("M11_SIGNAL3_OBSERVED", "signal 3 observed without admission", "signal_only_records", stock_id, request.target_mainline_id))
    aggregate, eligibility, has_ne = aggregate_batch_status(
        [x.item_status for x in items], coexisting_not_evaluable=[x.has_coexisting_not_evaluable for x in items],
        all_definitive_complete=not upstream_partial)
    artifact = MainlinePoolAdmissionResult(  # noqa: F405
        entry_kind=kind, study_version=derive_study_version(request, "e1", request.target_mainline_id),
        trade_date=request.trade_date, cutoff_at=request.cutoff_at, run_id=request.run_id,
        rule_version=request.rule_version, read_semantics=request.read_semantics, mainline_id=request.target_mainline_id,
        live_snapshot_version=request.live_snapshot_version, scope_version=live.scope_version,
        pool_snapshot_version=request.pool_snapshot_version, role_snapshot_version=request.role_snapshot_version,
        m09_e1_pinned_version_ref=request.m09_e1_pinned_version_ref,
        m03_pinned_version_refs=_dedup_sorted(pinned_refs), m03_permission_block_audit_refs=_dedup_sorted(audit_refs),
        strong_v17_gate_status=request.strong_v17_gate_status, strong_v17_gate_ref=STRONG_V17_GATE_REF,  # noqa: F405
        ch3_base_ref=CH3_BASE_REF, platform_support_ref=PLATFORM_SUPPORT_REF,  # noqa: F405
        admission_items=tuple(items), signal_only_records=tuple(sorted(signal_records, key=lambda x: (x.stock_id, x.mainline_id))),
        summary_counts=_e1_summary(items, len(live.member_stock_ids)),
        pool_size_diagnostic=PoolSizeDiagnostic(rolling_10d_observed_count=pool_snapshot.rolling_10d_observed_pool_size),  # noqa: F405
        formal_pool_mutated=False, formal_cmd_triggered=False, revokes_formal_role=False, trading_advice_generated=False,
        truncation_applied=False, s_leg_invoked=False, artifact_status=aggregate, has_coexisting_not_evaluable=has_ne,
        digest_publish_eligibility=eligibility, publish_eligibility=PublishEligibility.NOT_PUBLISHED,  # noqa: F405
        component_statuses=(
            ComponentStatusRecord(M11StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),  # noqa: F405
            ComponentStatusRecord(M11StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
            ComponentStatusRecord(M11StageId.MAINLINE_ADMISSION_ENGINE, aggregate),
            ComponentStatusRecord(M11StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
        ),
        open_rule_disclosures=_dedup_sorted((
            *(() if frozen else ("OPEN-M11-01:PENDING_TARGETED_VERIFICATION",)),
            "OPEN-M11-01:TRIAL_P_PARAMS_NOT_FINALIZED")),
        diagnostics=tuple(sorted(diagnostics, key=_diagnostic_sort_key)), content_digest="",
    )
    artifact = _freeze(artifact)
    return M11MainlineAdmissionRunOutput(artifact, artifact.artifact_status, SaveStatus.NOT_ATTEMPTED,  # noqa: F405
                                         PublishEligibility.WITHHELD if artifact.digest_publish_eligibility is PublishEligibility.WITHHELD else PublishEligibility.NOT_PUBLISHED, None)


def _e2_summary(items: Sequence[IndependentTwoBoardObservationItem], historical_baseline: int | None = None) -> E2SummaryCounts:  # noqa: F405
    dispositions = [item.observation_qualification_layer.observation_disposition for item in items]
    fact_statuses = [item.two_board_fact_layer.fact_status for item in items]
    return E2SummaryCounts(
        universe_stock_count=len(items),
        triggered_two_board_count=sum(s is TwoBoardFactStatus.TWO_BOARD_FACT_MET for s in fact_statuses),  # noqa: F405
        newly_qualified_count=sum(d is ObservationDisposition.OBSERVATION_QUALIFIED for d in dispositions),  # noqa: F405
        already_in_observation_pool_count=sum(d is ObservationDisposition.ALREADY_IN_OBSERVATION_POOL for d in dispositions),  # noqa: F405
        excluded_by_gate_count=sum(d is ObservationDisposition.EXCLUDED_BY_GATE for d in dispositions),  # noqa: F405
        gate_evidence_unknown_count=sum(d is ObservationDisposition.GATE_EVIDENCE_UNKNOWN for d in dispositions),  # noqa: F405
        gate_blocked_count=sum(d is ObservationDisposition.GATE_BLOCKED for d in dispositions),  # noqa: F405
        gate_failed_count=sum(d is ObservationDisposition.GATE_FAILED for d in dispositions),  # noqa: F405
        fact_not_met_count=sum(s is TwoBoardFactStatus.FACT_NOT_MET for s in fact_statuses),  # noqa: F405
        fact_unknown_count=sum(s is TwoBoardFactStatus.FACT_UNKNOWN for s in fact_statuses),  # noqa: F405
        historical_in_observation_pool_count=(historical_baseline if historical_baseline is not None else sum(item.historical_observation_status is HistoricalObservationStatus.IN_OBSERVATION_POOL for item in items)),  # noqa: F405  # T-1 baseline, incl. outside universe
        blocked_count=sum(item.item_status is ArtifactStatus.BLOCKED for item in items),
        failed_count=sum(item.item_status is ArtifactStatus.FAILED for item in items),
    )


def evaluate_independent_two_board_observation(
    request: IndependentTwoBoardObservationRequest,  # noqa: F405
    *,
    calendar: CalendarDayView,  # noqa: F405
    pool_snapshot: PinnedPoolSnapshotReadResult,  # noqa: F405
    stock_batch: M01StockBatchReadResult,  # noqa: F405
) -> M11TwoBoardObservationRunOutput:  # noqa: F405
    """Pure E2 evaluation from immutable, already-read authoritative views."""

    kind = M11EntryKind.E2_INDEPENDENT_TWO_BOARD_OBSERVATION  # noqa: F405
    preflight = _entry_preflight(request, kind)
    if preflight:
        return _early_run_output(kind, ArtifactStatus.BLOCKED, preflight)
    calendar_error = _validate_calendar(calendar, request)
    if calendar_error:
        return _early_run_output(request.entry_kind, _early_status_for_code(calendar_error.code), calendar_error)
    if not request.universe_stock_ids:
        return _early_run_output(request.entry_kind, ArtifactStatus.NOT_EVALUABLE, _diag("M11_EMPTY_UNIVERSE", "universe is explicitly empty"))
    pool_error = _validate_pool_snapshot(
        pool_snapshot,
        expected_version=request.observation_pool_snapshot_version,
        request=request,
        domain_filter=QualificationDomainType.INDEPENDENT_TWO_BOARD,
    )
    if pool_error:
        return _early_run_output(request.entry_kind, _early_status_for_code(pool_error.code), pool_error)
    if stock_batch is not None and stock_batch.read_status is not ArtifactStatus.FAILED and (
            stock_batch.read_status is ArtifactStatus.BLOCKED or stock_batch.market_df07_available is not True):
        return _early_run_output(kind, ArtifactStatus.BLOCKED, _diag("M11_M01_DF07_BLOCKED", "market DF-07 is unavailable; carried rows not consumed"))
    batch_error = _validate_m01_batch(stock_batch, request=request, requested=request.universe_stock_ids)
    if batch_error:
        return _early_run_output(kind, _early_status_for_code(batch_error.code), batch_error)
    facts = _m01_facts(stock_batch)
    active = {record.qualification_key.stock_id for record in pool_snapshot.active_records}
    missing = [stock_id for stock_id in request.universe_stock_ids if stock_id not in facts]
    items: list[IndependentTwoBoardObservationItem] = []
    for stock_id in request.universe_stock_ids:
        fact = facts.get(stock_id)
        if fact is None:
            fact = M01StockAdmissionFactView(
                stock_id=stock_id,
                m01_fact_status=ArtifactStatus.UNKNOWN,
                security_attr_status=ArtifactStatus.UNKNOWN,
                board=None,
                is_st=None,
                halt_status=None,
                price_daily_status=ArtifactStatus.UNKNOWN,
                unadjusted_close_price=None,
                df07_limit_status=ArtifactStatus.UNKNOWN,
            )
        items.append(evaluate_two_board_item(fact, historical_in_pool=stock_id in active))
    items.sort(key=lambda item: item.qualification_key.stock_id)
    aggregate, eligibility, has_ne = aggregate_batch_status([item.item_status for item in items], all_definitive_complete=stock_batch.read_status is not ArtifactStatus.PARTIAL)
    diagnostics = tuple(_diag("M11_M01_ROWS_MISSING_UNKNOWN", "M01 row missing", "stock_id", stock_id) for stock_id in missing)
    study_version = derive_study_version(request, "e2", request.universe_scope_ref)
    artifact = IndependentTwoBoardObservationResult(
        entry_kind=request.entry_kind,
        study_version=study_version,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        run_id=request.run_id,
        rule_version=request.rule_version,
        read_semantics=request.read_semantics,
        observation_pool_snapshot_version=request.observation_pool_snapshot_version,
        universe_scope_ref=request.universe_scope_ref,
        live_mainline_dependency=DEPENDENCY_NONE,
        m09_cycle_dependency=DEPENDENCY_NONE,
        m10_role_dependency=DEPENDENCY_NONE,
        formal_mainline_pool_written=False,
        grants_mainline_or_leader_identity=False,
        observation_items=tuple(items),
        summary_counts=_e2_summary(items, len(pool_snapshot.active_records)),
        formal_pool_mutated=False,
        formal_cmd_triggered=False,
        revokes_formal_role=False,
        trading_advice_generated=False,
        truncation_applied=False,
        s_leg_invoked=False,
        artifact_status=aggregate,
        has_coexisting_not_evaluable=has_ne,
        digest_publish_eligibility=eligibility,
        publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        component_statuses=(
            ComponentStatusRecord(M11StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
            ComponentStatusRecord(M11StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
            ComponentStatusRecord(M11StageId.TWO_BOARD_OBSERVATION_ENGINE, aggregate),
            ComponentStatusRecord(M11StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
        ),
        open_rule_disclosures=("OPEN-M11-03:C_GATE_ON_TWO_BOARD_OPEN",),
        diagnostics=diagnostics,
        content_digest="",
    )
    artifact = _freeze(artifact)
    return M11TwoBoardObservationRunOutput(
        artifact=artifact,
        job_status=artifact.artifact_status,
        save_status=SaveStatus.NOT_ATTEMPTED,
        publish_eligibility=PublishEligibility.NOT_PUBLISHED if artifact.digest_publish_eligibility is not PublishEligibility.WITHHELD else PublishEligibility.WITHHELD,
        pinned_version_ref=None,
    )


def _entry_has_unknown_role(entry: MainlineRoleSnapshotEntry) -> bool:  # noqa: F405
    """IF-04 per-slot UNKNOWN check (compatible with legacy single-state entries)."""
    if entry.leader_presence_state is not None and entry.zhongjun_presence_state is not None:
        return (
            entry.leader_presence_state is FormalRolePresenceState.IDENTITY_UNKNOWN  # noqa: F405
            or entry.zhongjun_presence_state is FormalRolePresenceState.IDENTITY_UNKNOWN  # noqa: F405
        )
    return entry.role_presence_state is FormalRolePresenceState.IDENTITY_UNKNOWN  # noqa: F405


def _validate_role_snapshot(
    snapshot: PinnedRoleSnapshotReadResult,  # noqa: F405
    *,
    expected_version: str,
    request: object,
    e1: bool,
) -> Diagnostic | None:
    if snapshot is None or snapshot.read_status is ArtifactStatus.FAILED:
        return _diag("M11_RS05_SNAPSHOT_READ_FAILED", "role snapshot read failed")
    allowed_basis = {ROLE_SNAPSHOT_BASIS_T_MINUS_1} if e1 else {ROLE_SNAPSHOT_BASIS_T_MINUS_1, ROLE_SNAPSHOT_BASIS_LIFECYCLE_AS_OF_T}  # noqa: F405
    refs = snapshot.same_day_role_cmd_change_refs
    data_bearing = snapshot.read_status in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL}
    envelope_bad = (
        snapshot.role_snapshot_version != expected_version
        or snapshot.trade_date != getattr(request, "trade_date")
        or snapshot.read_semantics != READ_SEMANTICS_PHASE1A  # noqa: F405
        or snapshot.snapshot_as_of_basis not in allowed_basis
        or type(snapshot.contains_same_day_t_cmd_changes) is not bool
        or tuple(sorted(set(refs))) != refs
        or any(_implicit(ref) for ref in refs)
        or (not data_bearing and bool(snapshot.entries))
    )
    if snapshot.snapshot_as_of_basis == ROLE_SNAPSHOT_BASIS_T_MINUS_1:
        envelope_bad = envelope_bad or snapshot.contains_same_day_t_cmd_changes is not False or bool(refs)
    elif snapshot.snapshot_as_of_basis == ROLE_SNAPSHOT_BASIS_LIFECYCLE_AS_OF_T:
        envelope_bad = envelope_bad or snapshot.contains_same_day_t_cmd_changes != bool(refs)
    if not data_bearing:
        envelope_bad = envelope_bad or snapshot.contains_same_day_t_cmd_changes is not False or bool(refs)
    if envelope_bad:
        return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "role snapshot envelope is invalid")
    cutoff = _cutoff_diag(snapshot.cutoff_at, getattr(request, "cutoff_at"), "role_snapshot.cutoff_at")
    if cutoff:
        return cutoff
    if e1 and snapshot.read_status is ArtifactStatus.BLOCKED:
        return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "E1 role snapshot blocked")
    if e1 and snapshot.read_status is ArtifactStatus.UNKNOWN:
        return _diag("M11_ROLE_SNAPSHOT_UNKNOWN", "E1 role snapshot unknown")
    if snapshot.read_status not in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL, ArtifactStatus.UNKNOWN, ArtifactStatus.BLOCKED}:
        return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "invalid role status")
    if not data_bearing:
        return None
    seen_mainlines: set[str] = set()
    seen_records: set[str] = set()
    revoked_today: set[str] = set()
    for entry in snapshot.entries:
        if _blank(entry.mainline_id) or entry.mainline_id in seen_mainlines:
            return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "duplicate/blank role mainline")
        seen_mainlines.add(entry.mainline_id)
        if entry.leader_presence_state is not None and entry.zhongjun_presence_state is not None:
            # IF-04 per-slot cardinality guard (SS9.6.4 / SS9.6.6): allows mixed
            # leader/zhongjun slot states (e.g. PRESENT + IDENTITY_UNKNOWN).
            active_leaders = [r for r in entry.active_formal_roles if r.role_type == "FORMAL_LEADER"]
            active_zhongjuns = [r for r in entry.active_formal_roles if r.role_type == "FORMAL_ZHONGJUN"]
            if entry.leader_presence_state is FormalRolePresenceState.PRESENT and len(active_leaders) != 1:  # noqa: F405
                return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "leader PRESENT requires exactly 1 active formal leader")
            if entry.leader_presence_state in {FormalRolePresenceState.LEGALLY_NO_ROLE, FormalRolePresenceState.IDENTITY_UNKNOWN} and active_leaders:  # noqa: F405
                return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "leader non-PRESENT contradicts active leader records")
            if entry.zhongjun_presence_state is FormalRolePresenceState.PRESENT and not active_zhongjuns:  # noqa: F405
                return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "zhongjun PRESENT requires >= 1 active formal zhongjun")
            if entry.zhongjun_presence_state in {FormalRolePresenceState.LEGALLY_NO_ROLE, FormalRolePresenceState.IDENTITY_UNKNOWN} and active_zhongjuns:  # noqa: F405
                return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "zhongjun non-PRESENT contradicts active zhongjun records")
        else:
            if entry.role_presence_state is FormalRolePresenceState.PRESENT and not entry.active_formal_roles:  # noqa: F405
                return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "PRESENT requires active role records")
            if entry.role_presence_state in {FormalRolePresenceState.LEGALLY_NO_ROLE, FormalRolePresenceState.IDENTITY_UNKNOWN} and entry.active_formal_roles:  # noqa: F405
                return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "role presence contradicts active records")
        leaders = 0
        for record in (*entry.active_formal_roles, *entry.revoked_formal_roles):
            if (
                _blank(record.role_record_id) or record.role_record_id in seen_records
                or record.mainline_id != entry.mainline_id or not _stock_id_ok(record.stock_id)
                or record.role_type not in {"FORMAL_LEADER", "FORMAL_ZHONGJUN"}
                or record.is_cmd_effective is not True
                or _blank(record.record_source)
                or record.record_source in {"LEGACY_CSV", "OLD_REPORT", "UNCONFIRMED_DRAFT", "M10_UNCONFIRMED_CANDIDATE", "CW_OPINION", "AI_OPINION"}
            ):
                return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "invalid formal role row")
            cutoff = _cutoff_diag(record.cmd_applied_at, snapshot.cutoff_at, "cmd_applied_at")
            if cutoff:
                return cutoff
            seen_records.add(record.role_record_id)
        active_keys = [(r.stock_id, r.role_type) for r in entry.active_formal_roles]
        if len(active_keys) != len(set(active_keys)):
            return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "duplicate active (stock_id, role_type)")
        for record in entry.active_formal_roles:
            trade_date = getattr(request, "trade_date")
            # §3.1: T-1 anchor effective_from < T; lifecycle-as-of-T <= T
            effective_bad = (record.effective_from > trade_date
                             if snapshot.snapshot_as_of_basis == ROLE_SNAPSHOT_BASIS_LIFECYCLE_AS_OF_T
                             else record.effective_from >= trade_date)
            if effective_bad or record.revoked_or_replaced_trade_date is not None or record.revoked_cmd_applied_at is not None:
                return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "invalid active formal role")
            leaders += record.role_type == "FORMAL_LEADER"
        if leaders > 1:
            return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "multiple formal leaders")
        for record in entry.revoked_formal_roles:
            cutoff = _cutoff_diag(record.revoked_cmd_applied_at, snapshot.cutoff_at, "revoked_cmd_applied_at")
            if cutoff:
                return cutoff
            trade_date = getattr(request, "trade_date")
            revoked = record.revoked_or_replaced_trade_date
            if (
                revoked is None or record.effective_from > revoked
                or revoked > trade_date
                or (snapshot.snapshot_as_of_basis == ROLE_SNAPSHOT_BASIS_T_MINUS_1 and revoked >= trade_date)
                or _utc(record.cmd_applied_at) > _utc(record.revoked_cmd_applied_at)
            ):
                return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "invalid revoked formal role")
            if record.revoked_or_replaced_trade_date == getattr(request, "trade_date"):
                revoked_today.add(record.role_record_id)
    if refs != tuple(sorted(revoked_today)):
        return _diag("M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "same-day role refs identity mismatch")
    return None


def _validate_fade_snapshot(
    snapshot: PinnedFormalFadeSnapshotReadResult,  # noqa: F405
    *, expected_version: str, request: object,
) -> Diagnostic | None:
    if snapshot is None or snapshot.read_status is ArtifactStatus.FAILED:
        return _diag("M11_RS05_SNAPSHOT_READ_FAILED", "formal fade snapshot failed")
    data_bearing = snapshot.read_status in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL}
    if (
        snapshot.formal_fade_snapshot_version != expected_version
        or snapshot.trade_date != getattr(request, "trade_date")
        or snapshot.read_semantics != READ_SEMANTICS_PHASE1A  # noqa: F405
        or (not data_bearing and bool(snapshot.entries))
    ):
        return _diag("M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED", "formal fade envelope invalid")
    cutoff = _cutoff_diag(snapshot.cutoff_at, getattr(request, "cutoff_at"), "formal_fade_snapshot.cutoff_at")
    if cutoff:
        return cutoff
    if snapshot.read_status not in {ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL, ArtifactStatus.UNKNOWN, ArtifactStatus.BLOCKED}:
        return _diag("M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED", "invalid fade status")
    seen: set[str] = set()
    forbidden_sources = {"M09_FADE_CANDIDATE", "M09_R1", "M09_R2", "CW_OPINION", "AI_OPINION", "LEGACY_CSV", "OLD_REPORT", "UNCONFIRMED_DRAFT"}
    for entry in snapshot.entries:
        # IF-06 / SS9.6.7: FADE_STATUS_UNKNOWN allows empty record_source=""
        # (never fabricate CMD source) while forbidding all forbidden sources
        # and requiring null confirmation/exit flags and timestamps.
        if entry.fade_state is FormalFadeRecordState.FADE_STATUS_UNKNOWN:  # noqa: F405
            if (
                _blank(entry.mainline_id) or entry.mainline_id in seen
                or entry.record_source in forbidden_sources
                or entry.formal_fade_record_ref is not None
                or entry.ap_r11b_confirmed is not None
                or entry.live_exit_cmd_applied is not None
                or entry.cmd_applied_at is not None
            ):
                return _diag("M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED", "invalid FADE_STATUS_UNKNOWN row")
            seen.add(entry.mainline_id)
            continue
        if (
            _blank(entry.mainline_id) or entry.mainline_id in seen
            or _blank(entry.record_source)
            or entry.record_source in forbidden_sources
        ):
            return _diag("M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED", "invalid fade row")
        seen.add(entry.mainline_id)
        if entry.fade_state is FormalFadeRecordState.EXITED_FORMAL_FADE:  # noqa: F405
            cutoff = _cutoff_diag(entry.cmd_applied_at, snapshot.cutoff_at, "cmd_applied_at")
            if cutoff:
                return cutoff
            if entry.ap_r11b_confirmed is not True or entry.live_exit_cmd_applied is not True or _blank(entry.formal_fade_record_ref):
                return _diag("M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED", "unverified formal fade")
        if entry.fade_state is FormalFadeRecordState.LIVE_EXISTING and (entry.ap_r11b_confirmed is True or entry.live_exit_cmd_applied is True):  # noqa: F405
            return _diag("M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED", "LIVE row carries fade confirmation")
    return None


def _m03_ma10(binding, read, *, request):
    """E3 R_ma10 via the shared two-channel guard; rc5 old values ignored."""
    state, view, codes = _verify_m03_channel(binding, read, request)
    if state == "FAILED":
        return None, ArtifactStatus.FAILED, codes
    if state == "BLOCKED":
        return None, ArtifactStatus.BLOCKED, codes
    if state == "CHANNEL2":
        return Ma10RuleEvaluation(Ma10RuleEvalStatus.BLOCKED, None, None,  # noqa: F405
                                  m03_permission_block_audit_ref=view.audit_ref,
                                  m03_non_sse_blocked=True, reason_code="BLOCKED_SOURCE_PERMISSION"), ArtifactStatus.BLOCKED, codes
    field_status, value = view.rc5_below_ma10_status, view.rc5_below_ma10_value
    if field_status is M03MetricFieldStatus.VALID and type(value) is bool:  # noqa: F405
        triggered = value is True
        return Ma10RuleEvaluation(
            Ma10RuleEvalStatus.TRIGGERED_TRUE if triggered else Ma10RuleEvalStatus.NOT_TRIGGERED_FALSE,  # noqa: F405
            value, binding.m03_pinned_version_ref,
            reason_code="M11_MA10_EXIT_TRIGGERED" if triggered else None,
        ), view.composite_status, (("M11_MA10_EXIT_TRIGGERED",) if triggered else ())
    if field_status is M03MetricFieldStatus.NOT_EVALUABLE and view.rc5_below_ma10_reason == "WINDOW_INSUFFICIENT":  # noqa: F405
        return Ma10RuleEvaluation(Ma10RuleEvalStatus.NOT_EVALUABLE_WIN_LT10, None, binding.m03_pinned_version_ref, reason_code="WINDOW_INSUFFICIENT"), ArtifactStatus.NOT_EVALUABLE, ("M11_MA10_WINDOW_INSUFFICIENT",)
    if field_status is M03MetricFieldStatus.UNKNOWN:  # noqa: F405
        return Ma10RuleEvaluation(Ma10RuleEvalStatus.UNKNOWN, None, binding.m03_pinned_version_ref), ArtifactStatus.UNKNOWN, ()
    if field_status is M03MetricFieldStatus.BLOCKED:  # noqa: F405
        return Ma10RuleEvaluation(Ma10RuleEvalStatus.BLOCKED, None, binding.m03_pinned_version_ref), ArtifactStatus.BLOCKED, ()
    return None, ArtifactStatus.BLOCKED, ("M11_M03_UNPINNED_OR_MISMATCH",)

def evaluate_lifecycle_item(
    record: ActivePoolQualificationRecordView,  # noqa: F405
    *,
    binding: M03StockBinding | None,  # noqa: F405
    m03_read: PinnedM03ReadResult | PinnedM03PermissionBlockAuditReadResult | None,  # noqa: F405
    role_entry: MainlineRoleSnapshotEntry | None,  # noqa: F405
    role_source_status: ArtifactStatus,
    fade_entry: MainlineFormalFadeRecordView | None,  # noqa: F405
    fade_source_status: ArtifactStatus,
    request: PoolLifecycleStudyRequest,  # noqa: F405
) -> PoolLifecycleItem:  # noqa: F405
    key = record.qualification_key
    authority = key.domain_type is QualificationDomainType.MAINLINE  # noqa: F405
    note = "AP_R6_FORMAL_POOL_CMD_REQUIRED" if authority else "OPEN_M11_05_INDEP_2B_EXIT_AUTHORITY_PENDING"
    if binding is None:
        return PoolLifecycleItem(
            key, record.admitted_trade_date, record.origin_attribution, None,
            LifecycleRecommendation.BLOCKED, ArtifactStatus.BLOCKED, False,
            authority, note, reason_codes=("M11_M03_UNPINNED_OR_MISMATCH",),
        )
    ma10, ma10_source_status, ma10_reasons = _m03_ma10(binding, m03_read, request=request)
    if ma10 is None:
        failed = ma10_source_status is ArtifactStatus.FAILED
        return PoolLifecycleItem(
            key, record.admitted_trade_date, record.origin_attribution, None,
            LifecycleRecommendation.FAILED if failed else LifecycleRecommendation.BLOCKED,
            ArtifactStatus.FAILED if failed else ArtifactStatus.BLOCKED,
            False, authority, note, reason_codes=ma10_reasons,
        )

    if key.domain_type is QualificationDomainType.INDEPENDENT_TWO_BOARD:  # noqa: F405
        fade = FormalFadeRuleEvaluation(
            FormalFadeRuleEvalStatus.NOT_APPLICABLE_INDEP_2B,  # noqa: F405
            FormalFadeDisclosureValue.NOT_APPLICABLE,  # noqa: F405
            reason_code="INDEPENDENT_TWO_BOARD_NOT_APPLICABLE",
        )
        fade_eval_status = ArtifactStatus.COMPLETE
        fade_reasons: tuple[str, ...] = ()
    elif fade_entry is not None and fade_entry.fade_state is FormalFadeRecordState.INVALID_UNCONFIRMED:  # noqa: F405
        return PoolLifecycleItem(
            key, record.admitted_trade_date, record.origin_attribution, None,
            LifecycleRecommendation.BLOCKED, ArtifactStatus.BLOCKED, False,
            authority, note, reason_codes=("M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED",),
        )
    elif fade_source_status is ArtifactStatus.BLOCKED or (fade_entry is not None and fade_entry.fade_state is FormalFadeRecordState.FADE_SOURCE_BLOCKED):  # noqa: F405
        fade = FormalFadeRuleEvaluation(FormalFadeRuleEvalStatus.BLOCKED, FormalFadeDisclosureValue.BLOCKED, reason_code="M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED")  # noqa: F405
        fade_eval_status, fade_reasons = ArtifactStatus.BLOCKED, ()
    elif fade_source_status is ArtifactStatus.UNKNOWN or fade_entry is None or fade_entry.fade_state is FormalFadeRecordState.FADE_STATUS_UNKNOWN:  # noqa: F405
        fade = FormalFadeRuleEvaluation(FormalFadeRuleEvalStatus.UNKNOWN, FormalFadeDisclosureValue.UNKNOWN)  # noqa: F405
        fade_eval_status, fade_reasons = ArtifactStatus.UNKNOWN, ()
    elif fade_entry.fade_state is FormalFadeRecordState.EXITED_FORMAL_FADE:  # noqa: F405
        fade = FormalFadeRuleEvaluation(
            FormalFadeRuleEvalStatus.TRIGGERED_FORMAL_FADE, FormalFadeDisclosureValue.TRUE,  # noqa: F405
            formal_fade_record_ref=fade_entry.formal_fade_record_ref,
            cmd_applied_at=fade_entry.cmd_applied_at,
            reason_code="M11_FORMAL_FADE_EXIT_TRIGGERED",
        )
        fade_eval_status, fade_reasons = ArtifactStatus.COMPLETE, ("M11_FORMAL_FADE_EXIT_TRIGGERED",)
    else:
        fade = FormalFadeRuleEvaluation(FormalFadeRuleEvalStatus.NOT_TRIGGERED_LIVE, FormalFadeDisclosureValue.FALSE)  # noqa: F405
        fade_eval_status, fade_reasons = ArtifactStatus.COMPLETE, ()

    ma10_trigger = ma10.status is Ma10RuleEvalStatus.TRIGGERED_TRUE  # noqa: F405
    fade_trigger = fade.status is FormalFadeRuleEvalStatus.TRIGGERED_FORMAL_FADE  # noqa: F405
    has_ne = ma10.status is Ma10RuleEvalStatus.NOT_EVALUABLE_WIN_LT10  # noqa: F405
    reasons = list(ma10_reasons + fade_reasons)

    if ma10_trigger or fade_trigger:
        obs = Obs10dRuleEvaluation(Obs10dRuleEvalStatus.NOT_APPLICABLE_SUPERSEDED_BY_SUFFICIENT_EXIT, reason_code="SUPERSEDED_BY_SUFFICIENT_EXIT")  # noqa: F405
        other = GeneralLifecycleRuleEvaluation(GeneralLifecycleRuleEvalStatus.NOT_APPLICABLE_SUPERSEDED_BY_SUFFICIENT_EXIT, "SUPERSEDED_BY_SUFFICIENT_EXIT")  # noqa: F405
        recommendation = (
            LifecycleRecommendation.EXIT_RECOMMENDED_MA10_AND_FORMAL_FADE if ma10_trigger and fade_trigger
            else LifecycleRecommendation.EXIT_RECOMMENDED_MA10_BREAK if ma10_trigger
            else LifecycleRecommendation.EXIT_RECOMMENDED_FORMAL_FADE
        )
        restricted = (
            ma10_source_status is not ArtifactStatus.COMPLETE
            or fade_eval_status is not ArtifactStatus.COMPLETE
            or ma10.status in {Ma10RuleEvalStatus.NOT_EVALUABLE_WIN_LT10, Ma10RuleEvalStatus.UNKNOWN, Ma10RuleEvalStatus.BLOCKED}  # noqa: F405
            or fade.status in {FormalFadeRuleEvalStatus.UNKNOWN, FormalFadeRuleEvalStatus.BLOCKED}  # noqa: F405
        )
        item_status = ArtifactStatus.PARTIAL if restricted else ArtifactStatus.COMPLETE
    elif ma10.status is Ma10RuleEvalStatus.BLOCKED or fade.status is FormalFadeRuleEvalStatus.BLOCKED:  # noqa: F405
        obs = Obs10dRuleEvaluation(Obs10dRuleEvalStatus.BLOCKED, reason_code="SUFFICIENT_EXIT_SOURCE_BLOCKED")  # noqa: F405
        other = GeneralLifecycleRuleEvaluation(GeneralLifecycleRuleEvalStatus.BLOCKED, "SUFFICIENT_EXIT_SOURCE_BLOCKED")  # noqa: F405
        recommendation, item_status = LifecycleRecommendation.BLOCKED, ArtifactStatus.BLOCKED
    elif ma10.status is Ma10RuleEvalStatus.UNKNOWN or fade.status is FormalFadeRuleEvalStatus.UNKNOWN:  # noqa: F405
        obs = Obs10dRuleEvaluation(Obs10dRuleEvalStatus.UNKNOWN, reason_code="SUFFICIENT_EXIT_SOURCE_UNKNOWN")  # noqa: F405
        other = GeneralLifecycleRuleEvaluation(GeneralLifecycleRuleEvalStatus.UNKNOWN, "SUFFICIENT_EXIT_SOURCE_UNKNOWN")  # noqa: F405
        recommendation, item_status = LifecycleRecommendation.UNKNOWN_HOLD_OBSERVE, ArtifactStatus.UNKNOWN
    else:
        # OPEN-M11-05: only the exemption/timer origin is disclosed; the 10d
        # threshold and general lifecycle outcome remain fail-closed.
        active_role = False
        timer_start: date | None = None
        if authority and role_source_status is ArtifactStatus.BLOCKED:
            obs = Obs10dRuleEvaluation(Obs10dRuleEvalStatus.BLOCKED, reason_code="M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED")  # noqa: F405
            other = GeneralLifecycleRuleEvaluation(GeneralLifecycleRuleEvalStatus.NOT_EVALUABLE_TBD, "M11_LIFECYCLE_RULE_TBD")  # noqa: F405
            recommendation, item_status = LifecycleRecommendation.BLOCKED, ArtifactStatus.BLOCKED
            has_ne = True
        elif authority and (
            role_source_status is ArtifactStatus.UNKNOWN
            or role_entry is None
            or (
                _entry_has_unknown_role(role_entry)
                and not any(r.stock_id == key.stock_id for r in role_entry.active_formal_roles)
            )
        ):
            obs = Obs10dRuleEvaluation(Obs10dRuleEvalStatus.UNKNOWN, reason_code="M11_ROLE_IDENTITY_UNKNOWN_HOLD")  # noqa: F405
            other = GeneralLifecycleRuleEvaluation(GeneralLifecycleRuleEvalStatus.NOT_EVALUABLE_TBD, "M11_LIFECYCLE_RULE_TBD")  # noqa: F405
            recommendation, item_status = LifecycleRecommendation.UNKNOWN_HOLD_OBSERVE, ArtifactStatus.UNKNOWN
            has_ne = True
            reasons.append("M11_ROLE_IDENTITY_UNKNOWN_HOLD")
        else:
            if authority and role_entry is not None:
                active_role = any(r.stock_id == key.stock_id for r in role_entry.active_formal_roles)
                revoked = [r for r in role_entry.revoked_formal_roles if r.stock_id == key.stock_id]
                if revoked:
                    timer_start = max(r.revoked_or_replaced_trade_date for r in revoked if r.revoked_or_replaced_trade_date is not None)
            obs = (
                Obs10dRuleEvaluation(Obs10dRuleEvalStatus.EXEMPT_FORMAL_ROLE, formal_role_exempt=True)
                if active_role else
                Obs10dRuleEvaluation(Obs10dRuleEvalStatus.NOT_EVALUABLE_TBD, timer_start_trade_date=timer_start, reason_code="M11_LIFECYCLE_RULE_TBD")
            )
            other = GeneralLifecycleRuleEvaluation(GeneralLifecycleRuleEvalStatus.NOT_EVALUABLE_TBD, "M11_LIFECYCLE_RULE_TBD")  # noqa: F405
            recommendation, item_status = LifecycleRecommendation.NOT_EVALUABLE_LIFECYCLE_RULE_TBD, ArtifactStatus.NOT_EVALUABLE
            has_ne = True
            reasons.append("M11_LIFECYCLE_RULE_TBD")

    return PoolLifecycleItem(
        qualification_key=key,
        admitted_trade_date=record.admitted_trade_date,
        origin_attribution=record.origin_attribution,
        rule_evaluations=LifecycleRuleEvaluations(ma10, fade, obs, other),
        lifecycle_recommendation=recommendation,
        item_status=item_status,
        has_coexisting_not_evaluable=has_ne,
        requires_ap_r6_authorization=authority,
        exit_write_authority_note=note,
        revokes_formal_role=False,
        clears_other_domain_or_path_qualifications=False,
        reason_codes=_dedup_sorted(reasons),
    )


def _e3_summary(items: Sequence[PoolLifecycleItem]) -> E3DomainSummaryCounts:  # noqa: F405
    def count(*recommendations: LifecycleRecommendation) -> int:  # noqa: F405
        return sum(item.lifecycle_recommendation in recommendations for item in items)
    triggered = {
        LifecycleRecommendation.EXIT_RECOMMENDED_MA10_BREAK,
        LifecycleRecommendation.EXIT_RECOMMENDED_FORMAL_FADE,
        LifecycleRecommendation.EXIT_RECOMMENDED_MA10_AND_FORMAL_FADE,
    }
    def coexist(status: object) -> int:
        total = 0
        for item in items:
            if item.lifecycle_recommendation not in triggered or item.rule_evaluations is None:
                continue
            ma10_status = item.rule_evaluations.ma10_rule_eval.status
            fade_status = item.rule_evaluations.formal_fade_rule_eval.status
            if status == "unknown" and (ma10_status is Ma10RuleEvalStatus.UNKNOWN or fade_status is FormalFadeRuleEvalStatus.UNKNOWN):  # noqa: F405
                total += 1
            elif status == "blocked" and (ma10_status is Ma10RuleEvalStatus.BLOCKED or fade_status is FormalFadeRuleEvalStatus.BLOCKED):  # noqa: F405
                total += 1
            elif status == "ne" and item.has_coexisting_not_evaluable:
                total += 1
        return total
    return E3DomainSummaryCounts(
        active_in_pool_input_count=len(items),
        keep_count=count(LifecycleRecommendation.KEEP),
        weaken_or_restrengthen_count=count(LifecycleRecommendation.WEAKEN_OBSERVE, LifecycleRecommendation.RESTRENGTHEN_OBSERVE),
        exit_recommended_ma10_count=count(LifecycleRecommendation.EXIT_RECOMMENDED_MA10_BREAK),
        exit_recommended_formal_fade_count=count(LifecycleRecommendation.EXIT_RECOMMENDED_FORMAL_FADE),
        exit_recommended_both_count=count(LifecycleRecommendation.EXIT_RECOMMENDED_MA10_AND_FORMAL_FADE),
        exit_review_10d_or_other_count=count(LifecycleRecommendation.EXIT_REVIEW_10D_EXPIRED, LifecycleRecommendation.EXIT_REVIEW_OTHER),
        unknown_count=sum(item.item_status is ArtifactStatus.UNKNOWN for item in items),
        not_evaluable_count=sum(item.item_status is ArtifactStatus.NOT_EVALUABLE for item in items),
        blocked_count=sum(item.item_status is ArtifactStatus.BLOCKED for item in items),
        failed_count=sum(item.item_status is ArtifactStatus.FAILED for item in items),
        triggered_with_coexisting_unknown_count=coexist("unknown"),
        triggered_with_coexisting_blocked_count=coexist("blocked"),
        triggered_with_coexisting_not_evaluable_count=coexist("ne"),
    )


def evaluate_pool_lifecycle_study(
    request: PoolLifecycleStudyRequest,  # noqa: F405
    *,
    calendar: CalendarDayView,  # noqa: F405
    pool_snapshot: PinnedPoolSnapshotReadResult,  # noqa: F405
    role_snapshot: PinnedRoleSnapshotReadResult,  # noqa: F405
    fade_snapshot: PinnedFormalFadeSnapshotReadResult,  # noqa: F405
    m03_reads: Mapping[str, PinnedM03ReadResult | PinnedM03PermissionBlockAuditReadResult],  # noqa: F405
    seed_consumption=None,
) -> M11PoolLifecycleRunOutput:  # noqa: F405
    kind = M11EntryKind.E3_POOL_LIFECYCLE_STUDY  # noqa: F405
    preflight = _entry_preflight(request, kind)
    if preflight:
        return _early_run_output(kind, ArtifactStatus.BLOCKED, preflight)
    calendar_error = _validate_calendar(calendar, request)
    if calendar_error:
        return _early_run_output(request.entry_kind, _early_status_for_code(calendar_error.code), calendar_error)
    pool_error = _validate_pool_snapshot(pool_snapshot, expected_version=request.pool_snapshot_version, request=request, domain_filter=None, seed_consumption=seed_consumption)
    if pool_error:
        return _early_run_output(request.entry_kind, _early_status_for_code(pool_error.code), pool_error)
    if not pool_snapshot.active_records:
        return _early_run_output(request.entry_kind, ArtifactStatus.NOT_EVALUABLE, _diag("M11_EMPTY_ACTIVE_POOL", "active T-1 pool is empty"))
    role_error = _validate_role_snapshot(role_snapshot, expected_version=request.role_snapshot_version, request=request, e1=False)
    if role_error:
        return _early_run_output(request.entry_kind, _early_status_for_code(role_error.code), role_error)
    fade_error = _validate_fade_snapshot(fade_snapshot, expected_version=request.formal_fade_snapshot_version, request=request)
    if fade_error:
        return _early_run_output(request.entry_kind, _early_status_for_code(fade_error.code), fade_error)

    bindings = {binding.stock_id: binding for binding in request.m03_stock_bindings}
    roles = {entry.mainline_id: entry for entry in role_snapshot.entries}
    fades = {entry.mainline_id: entry for entry in fade_snapshot.entries}
    items = [
        evaluate_lifecycle_item(
            record,
            binding=bindings.get(record.qualification_key.stock_id),
            m03_read=m03_reads.get(record.qualification_key.stock_id),
            role_entry=roles.get(record.qualification_key.domain_id),
            role_source_status=role_snapshot.read_status,
            fade_entry=fades.get(record.qualification_key.domain_id),
            fade_source_status=fade_snapshot.read_status,
            request=request,
        )
        for record in pool_snapshot.active_records
    ]
    items.sort(key=lambda item: (
        item.qualification_key.stock_id,
        item.qualification_key.domain_type.value,
        item.qualification_key.domain_id,
        item.qualification_key.path_id,
    ))
    aggregate, eligibility, has_ne = aggregate_batch_status(
        [item.item_status for item in items],
        coexisting_not_evaluable=[item.has_coexisting_not_evaluable for item in items],
    )
    mainline_items = [item for item in items if item.qualification_key.domain_type is QualificationDomainType.MAINLINE]
    independent_items = [item for item in items if item.qualification_key.domain_type is QualificationDomainType.INDEPENDENT_TWO_BOARD]
    # refs only from verified, actually-consumed ma10 audits (never raw bindings)
    ma10s = [x.rule_evaluations.ma10_rule_eval for x in items if x.rule_evaluations is not None]
    pinned_refs = _dedup_sorted(x.m03_pinned_version_ref for x in ma10s if x.m03_pinned_version_ref)
    audit_refs = _dedup_sorted(x.m03_permission_block_audit_ref for x in ma10s if x.m03_permission_block_audit_ref)
    diagnostics = []
    for x in items:
        k = x.qualification_key
        for code in x.reason_codes:
            if code in M11_CONTRACT_DIAGNOSTIC_CODES:  # noqa: F405
                diagnostics.append(_diag(code, f"E3 item {code}", "rule_evaluations" if x.rule_evaluations else "lifecycle_items",
                                         k.stock_id, k.domain_type.value, k.domain_id, k.path_id))
    diagnostics = tuple(sorted(set(diagnostics), key=_diagnostic_sort_key))
    artifact = PoolLifecycleStudyResult(
        entry_kind=request.entry_kind,
        study_version=derive_study_version(request, "e3", "pool"),
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        run_id=request.run_id,
        rule_version=request.rule_version,
        read_semantics=request.read_semantics,
        pool_snapshot_version=request.pool_snapshot_version,
        role_snapshot_version=request.role_snapshot_version,
        formal_fade_snapshot_version=request.formal_fade_snapshot_version,
        m03_pinned_version_refs=pinned_refs,
        m03_permission_block_audit_refs=audit_refs,
        admission_gate_reinvoked=False,
        lifecycle_items=tuple(items),
        mainline_summary_counts=_e3_summary(mainline_items),
        independent_two_board_summary_counts=_e3_summary(independent_items),
        formal_pool_mutated=False,
        formal_cmd_triggered=False,
        revokes_formal_role=False,
        trading_advice_generated=False,
        truncation_applied=False,
        s_leg_invoked=False,
        artifact_status=aggregate,
        has_coexisting_not_evaluable=has_ne,
        digest_publish_eligibility=eligibility,
        publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        component_statuses=(
            ComponentStatusRecord(M11StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
            ComponentStatusRecord(M11StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
            ComponentStatusRecord(M11StageId.LIFECYCLE_STUDY_ENGINE, aggregate, "M11_LIFECYCLE_RULE_TBD" if has_ne else None),
            ComponentStatusRecord(M11StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
        ),
        open_rule_disclosures=("OPEN-M11-05:NON_MA10_LIFECYCLE_AND_10D_TRIAL_TBD",),
        diagnostics=diagnostics,
        content_digest="",
    )
    artifact = _freeze(artifact)
    return M11PoolLifecycleRunOutput(
        artifact=artifact,
        job_status=artifact.artifact_status,
        save_status=SaveStatus.NOT_ATTEMPTED,
        publish_eligibility=PublishEligibility.NOT_PUBLISHED if artifact.digest_publish_eligibility is not PublishEligibility.WITHHELD else PublishEligibility.WITHHELD,
        pinned_version_ref=None,
    )


def validate_research_boundary(artifact: object) -> tuple[Diagnostic, ...]:
    """§2.4 eight hard invariants, as far as the artifact itself can prove them."""
    out: list[Diagnostic] = []
    def bad(msg, field=None, *key):
        out.append(_diag("M11_INVARIANT_VIOLATION", msg, field, *key))
    for f in ("formal_pool_mutated", "formal_cmd_triggered", "revokes_formal_role",
              "trading_advice_generated", "truncation_applied", "s_leg_invoked"):
        if getattr(artifact, f, False) is not False:
            bad(f"{f} must remain false", f)
    if getattr(artifact, "read_semantics", None) != READ_SEMANTICS_PHASE1A or not _is_aware(getattr(artifact, "cutoff_at", None)):  # noqa: F405
        bad("CURRENT_READ + aware cutoff required (inv.8)", "read_semantics")
    if (getattr(artifact, "artifact_status", None) is ArtifactStatus.UNKNOWN
            and getattr(artifact, "has_coexisting_not_evaluable", False)
            and getattr(artifact, "digest_publish_eligibility", None) is not PublishEligibility.WITHHELD):  # noqa: F405
        bad("UNKNOWN+NE must be WITHHELD (inv.8)", "digest_publish_eligibility")
    items = (getattr(artifact, "admission_items", ()) or getattr(artifact, "observation_items", ())
             or getattr(artifact, "lifecycle_items", ()))
    keys = [x.qualification_key for x in items]
    if len(keys) != len(set(keys)):
        bad("duplicate QualificationKey (inv.5)", "qualification_key")

    for x in getattr(artifact, "admission_items", ()):
        if x.requires_ap_r6_authorization is not True or x.eligible_for_ap_r6_submission != (x.admission_disposition is AdmissionDisposition.ADMISSION_PROPOSED):  # noqa: F405
            bad("E1 AP-R6 boundary (inv.1)", "admission_items", x.qualification_key.stock_id)
        if x.admission_disposition is AdmissionDisposition.ALREADY_IN_POOL_SKIPPED and (x.hard_gate_audit is not None or x.extended_hard_gates_audit is not None):
            bad("in-pool short-circuit reran gates (inv.3)", "admission_items", x.qualification_key.stock_id)
        r = x.route_evaluation_audit
        if r is not None and r.m03_pinned_version_ref and r.m03_permission_block_audit_ref:
            bad("M03 channels both non-empty (inv.5)", "route_evaluation_audit", x.qualification_key.stock_id)
    if hasattr(artifact, "admission_items"):
        if (artifact.strong_v17_gate_ref != STRONG_V17_GATE_REF or artifact.ch3_base_ref != CH3_BASE_REF  # noqa: F405
                or artifact.platform_support_ref != PLATFORM_SUPPORT_REF):  # noqa: F405
            bad("strong/ch3_base anchor mismatch (inv.7)", "strong_v17_gate_ref")
        if artifact.pool_size_diagnostic.is_hard_cap or artifact.pool_size_diagnostic.truncation_applied:
            bad("pool size hard cap (inv.6)", "pool_size_diagnostic")
        pending = artifact.strong_v17_gate_status is StrongV17GateStatus.CONTRACT_AUDIT_PENDING  # noqa: F405
        if pending and any(x.admission_disposition in {AdmissionDisposition.ADMISSION_PROPOSED, AdmissionDisposition.NOT_ELIGIBLE} for x in artifact.admission_items):
            bad("pending gate produced route verdict (inv.7)", "admission_items")
        if pending and artifact.signal_only_records:
            bad("signal-3 under pending gate (inv.1)", "signal_only_records")
        for sig in artifact.signal_only_records:
            stock = [x for x in artifact.admission_items if x.qualification_key.stock_id == sig.stock_id]
            if (sig.signal_only is not True or sig.eligible_for_ap_r6_submission is not False or sig.limit_ups_in_7d < 2
                    or {x.qualification_key.path_id for x in stock} != _ALLOWED_E1_PATH_IDS
                    or any(x.admission_disposition not in {AdmissionDisposition.NOT_ELIGIBLE, AdmissionDisposition.ROUTE_EVIDENCE_UNKNOWN,
                                                           AdmissionDisposition.NOT_EVALUABLE_RULE_PENDING} for x in stock)
                    or any(x.extended_hard_gates_audit is None or x.extended_hard_gates_audit.combined_six_gate_outcome is not HardGateOutcome.PASS for x in stock)):  # noqa: F405
                bad("signal-3 without GH_PASS three-route proof (inv.1)", "signal_only_records", sig.stock_id)
        c = artifact.summary_counts
        if (c.already_in_pool_count + c.proposed_eligible_count + c.excluded_by_hard_gate_count + c.not_eligible_count
                + c.unknown_count + c.not_evaluable_count + c.blocked_count + c.failed_count) != c.qualification_item_count:
            bad("E1 summary equation (inv.6)", "summary_counts")

    if hasattr(artifact, "observation_items"):
        if (artifact.live_mainline_dependency != "NONE" or artifact.m09_cycle_dependency != "NONE"
                or artifact.m10_role_dependency != "NONE" or artifact.formal_mainline_pool_written
                or artifact.grants_mainline_or_leader_identity):
            bad("E2 decoupling (inv.4)", "live_mainline_dependency")
        for x in artifact.observation_items:
            if x.formal_pool_boundary.formal_mainline_pool_written or not x.formal_pool_boundary.requires_e1_and_ap_r6_for_formal_pool:
                bad("E2 formal-pool boundary (inv.4)", "observation_items", x.qualification_key.stock_id)
            if x.observation_qualification_layer.c_gate_applied is not False:
                bad("C gate applied in E2 (inv.4)", "observation_items", x.qualification_key.stock_id)
            if (x.two_board_fact_layer.fact_status is TwoBoardFactStatus.TWO_BOARD_FACT_MET  # noqa: F405
                    and x.historical_observation_status is HistoricalObservationStatus.IN_OBSERVATION_POOL  # noqa: F405
                    and x.observation_qualification_layer.observation_disposition is not ObservationDisposition.ALREADY_IN_OBSERVATION_POOL):  # noqa: F405
                bad("E2 in-pool MET not short-circuited (inv.3)", "observation_items", x.qualification_key.stock_id)
        c = artifact.summary_counts
        if (c.newly_qualified_count + c.already_in_observation_pool_count + c.excluded_by_gate_count
                + c.gate_evidence_unknown_count + c.fact_not_met_count + c.fact_unknown_count
                + c.blocked_count + c.failed_count) != c.universe_stock_count:
            bad("E2 summary equation (inv.6)", "summary_counts")
        if c.triggered_two_board_count != (c.newly_qualified_count + c.already_in_observation_pool_count
                                           + c.excluded_by_gate_count + c.gate_evidence_unknown_count
                                           + c.gate_blocked_count + c.gate_failed_count):
            bad("E2 triggered equation (inv.6)", "summary_counts")

    if hasattr(artifact, "lifecycle_items"):
        if artifact.admission_gate_reinvoked is not False:
            bad("E3 reinvoked admission gate (inv.3)", "admission_gate_reinvoked")
        for x in artifact.lifecycle_items:
            if x.clears_other_domain_or_path_qualifications or x.revokes_formal_role:
                bad("E3 scope isolation (inv.2/5)", "lifecycle_items", x.qualification_key.stock_id)
            if x.lifecycle_recommendation in {LifecycleRecommendation.KEEP, LifecycleRecommendation.WEAKEN_OBSERVE,  # noqa: F405
                                              LifecycleRecommendation.RESTRENGTHEN_OBSERVE,
                                              LifecycleRecommendation.EXIT_REVIEW_10D_EXPIRED,
                                              LifecycleRecommendation.EXIT_REVIEW_OTHER}:
                bad("unfrozen OPEN-M11-05 verdict (inv.7)", "lifecycle_items", x.qualification_key.stock_id)
            if x.rule_evaluations is None:
                if x.item_status not in {ArtifactStatus.FAILED, ArtifactStatus.BLOCKED} or x.has_coexisting_not_evaluable or not x.reason_codes:
                    bad("pre-terminated E3 shape (inv.5)", "lifecycle_items", x.qualification_key.stock_id)
                continue
            ma10, fade = x.rule_evaluations.ma10_rule_eval, x.rule_evaluations.formal_fade_rule_eval
            if fade.fade_scope_isolated_to_domain_id is not True:
                bad("fade scope not isolated (inv.5)", "lifecycle_items", x.qualification_key.stock_id)
            if x.qualification_key.domain_type is QualificationDomainType.INDEPENDENT_TWO_BOARD and (  # noqa: F405
                    fade.status is not FormalFadeRuleEvalStatus.NOT_APPLICABLE_INDEP_2B  # noqa: F405
                    or fade.formal_fade_value is not FormalFadeDisclosureValue.NOT_APPLICABLE):  # noqa: F405
                bad("independent fade not NOT_APPLICABLE (inv.5)", "lifecycle_items", x.qualification_key.stock_id)
            if ma10.status is Ma10RuleEvalStatus.NOT_EVALUABLE_WIN_LT10 and (ma10.ma10_break is not None or ma10.reason_code != "WINDOW_INSUFFICIENT"):  # noqa: F405
                bad("WIN_LT10 shape (inv.5)", "lifecycle_items", x.qualification_key.stock_id)
            if ma10.m03_pinned_version_ref and ma10.m03_permission_block_audit_ref:
                bad("M03 channels both non-empty (inv.5)", "lifecycle_items", x.qualification_key.stock_id)
            if ma10.m03_non_sse_blocked and (ma10.m03_pinned_version_ref is not None or not ma10.m03_permission_block_audit_ref):
                bad("non-SSE audit shape (inv.5)", "lifecycle_items", x.qualification_key.stock_id)
    if getattr(artifact, "content_digest", "") and not verify_m11_digest(artifact):
        bad("digest not reproducible", "content_digest")
    return tuple(out)


def _freeze(artifact):
    """Digest, then §2.4 guard before the artifact leaves the engine.

    Violation -> artifact_status FAILED / WITHHELD with diagnostics kept and
    digest recomputed over the failed artifact (zero silent correction).
    """
    artifact = replace(artifact, content_digest=compute_content_digest(artifact))
    errors = validate_research_boundary(artifact)
    if not errors:
        return artifact
    artifact = replace(artifact, artifact_status=ArtifactStatus.FAILED,
                       digest_publish_eligibility=PublishEligibility.WITHHELD,  # noqa: F405
                       diagnostics=tuple(sorted((*artifact.diagnostics, *errors), key=_diagnostic_sort_key)),
                       content_digest="")
    return replace(artifact, content_digest=compute_content_digest(artifact))


def finalize_handover(output: object, request: object, handover: object | None):
    """Apply the §3.2(6) exhaustive M12 handover state machine.

    The artifact is never mutated.  Only the outer run receipt is replaced.
    """
    artifact = output.artifact
    if artifact is None:
        return output
    invariant_errors = validate_research_boundary(artifact)
    if invariant_errors:
        return replace(
            output,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=invariant_errors,
        )
    if not getattr(request, "persist_to_m12", True):
        return replace(
            output,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=(
                PublishEligibility.WITHHELD
                if artifact.digest_publish_eligibility is PublishEligibility.WITHHELD
                else PublishEligibility.NOT_PUBLISHED
            ),
            pinned_version_ref=None,
        )
    try:
        if handover is None:
            raise RuntimeError("M12 handover port unavailable")
        method = {
            M11EntryKind.E1_MAINLINE_POOL_ADMISSION: handover.save_mainline_pool_admission,
            M11EntryKind.E2_INDEPENDENT_TWO_BOARD_OBSERVATION: handover.save_two_board_observation,
            M11EntryKind.E3_POOL_LIFECYCLE_STUDY: handover.save_pool_lifecycle_study,
        }[artifact.entry_kind]
        receipt = method(artifact, run_id=request.run_id, cutoff_at=request.cutoff_at)
    except Exception:
        receipt = None
    success = (
        receipt is not None
        and receipt.save_status is SaveStatus.SAVED
        and not _blank(receipt.pinned_version_ref)
        and receipt.echoed_content_digest == artifact.content_digest
    )
    if success:
        return replace(
            output,
            job_status=artifact.artifact_status,
            save_status=SaveStatus.SAVED,
            publish_eligibility=artifact.digest_publish_eligibility,
            pinned_version_ref=receipt.pinned_version_ref,
            handover_diagnostics=(),
        )
    code = "M11_M12_SAVE_FAILED"
    if receipt is not None and receipt.echoed_content_digest != artifact.content_digest:
        code = "M11_PINNED_VERSION_MISMATCH"
    if receipt is not None and receipt.error_code == "M11_STUDY_VERSION_CONFLICT":
        code = receipt.error_code
    return replace(
        output,
        job_status=ArtifactStatus.FAILED,
        save_status=SaveStatus.SAVE_FAILED,
        publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        pinned_version_ref=None,
        handover_diagnostics=(_diag(code, "M12 handover did not satisfy all success conditions"),),
    )


class M11StrongStockServiceImpl:
    """M11StrongStockService over the frozen read/handover ports.

    A0 runs before any upstream call.  Classified port failures keep their
    contract codes; only genuinely unexpected exceptions become
    M11_INTERNAL_ENGINE_FAILED.  A per-stock M03 port exception is that
    stock's FAILED read (None), never a whole-batch swallow.
    """

    def __init__(self, *, m01_port, history_port, upstream_port, handover_port=None, seed_consumption=None):
        self._m01, self._history, self._upstream, self._handover = m01_port, history_port, upstream_port, handover_port
        self._seed = seed_consumption

    def _m03_reads(self, bindings, purpose):
        reads = {}
        for b in bindings:
            try:
                reads[b.stock_id] = (
                    self._upstream.read_pinned_m03_stock_result(
                        pinned_version_ref=b.m03_pinned_version_ref, stock_id=b.stock_id, purpose=purpose)
                    if b.binding_channel is M03BindingChannel.PINNED_SAVED_RESULT else  # noqa: F405
                    self._upstream.read_pinned_m03_permission_block_audit(
                        audit_ref=b.m03_permission_block_audit_ref, stock_id=b.stock_id, purpose=purpose))
            except Exception:
                reads[b.stock_id] = None  # §3.3: M03 read exception -> item FAILED
        return reads

    def _guard(self, kind, request, body):
        preflight = _entry_preflight(request, kind)
        if preflight:
            return _early_run_output(kind, ArtifactStatus.BLOCKED, preflight)
        try:
            return body()
        except _ClassifiedReadFailure as exc:
            return _early_run_output(kind, ArtifactStatus.FAILED, exc.diagnostic)
        except Exception as exc:  # unexpected only; classified results are returns
            return _early_run_output(kind, ArtifactStatus.FAILED,
                                     _diag("M11_INTERNAL_ENGINE_FAILED", f"unexpected engine failure: {type(exc).__name__}"))

    def _read(self, code, what, fn):
        try:
            value = fn()
        except Exception as exc:
            raise _ClassifiedReadFailure(_diag(code, f"{what} read raised {type(exc).__name__}")) from exc
        if value is None:
            raise _ClassifiedReadFailure(_diag(code, f"{what} read returned None"))
        return value

    def run_mainline_pool_admission(self, request):
        kind = M11EntryKind.E1_MAINLINE_POOL_ADMISSION  # noqa: F405
        def body():
            p, t = request.purpose, request.trade_date
            # §3.1 staged short-circuit: read + validate each stage and return
            # early, so a later port failure can never overwrite an earlier
            # ruling.  Validators/early outputs are the pure engine's own.
            calendar = self._read("M11_CALENDAR_READ_FAILED", "calendar",
                                  lambda: self._m01.read_calendar(exchange=request.exchange, trade_date=t, purpose=p))
            error = _validate_calendar(calendar, request)
            if error:
                return _early_run_output(kind, _early_status_for_code(error.code), error)
            live = self._read("M11_RS05_SNAPSHOT_READ_FAILED", "live", lambda: self._history.read_pinned_live_snapshot(
                live_snapshot_version=request.live_snapshot_version, trade_date=t, purpose=p))
            error = _validate_live_snapshot(live, request, self._seed)
            if error:
                return _early_run_output(kind, _early_status_for_code(error.code), error)
            pool = self._read("M11_RS05_SNAPSHOT_READ_FAILED", "pool", lambda: self._history.read_pinned_pool_snapshot(
                pool_snapshot_version=request.pool_snapshot_version, domain_filter=QualificationDomainType.MAINLINE, trade_date=t, purpose=p))  # noqa: F405
            error = _validate_pool_snapshot(pool, expected_version=request.pool_snapshot_version, request=request, domain_filter=QualificationDomainType.MAINLINE, seed_consumption=self._seed)  # noqa: F405
            if error:
                return _early_run_output(kind, _early_status_for_code(error.code), error)
            role = self._read("M11_RS05_SNAPSHOT_READ_FAILED", "role", lambda: self._history.read_pinned_role_snapshot(
                role_snapshot_version=request.role_snapshot_version, trade_date=t, purpose=p))
            error = _validate_role_snapshot(role, expected_version=request.role_snapshot_version, request=request, e1=True)
            if error:
                return _early_run_output(kind, _early_status_for_code(error.code), error)
            role_entry = next((e for e in role.entries if e.mainline_id == request.target_mainline_id), None)
            if role_entry is None or (_entry_has_unknown_role(role_entry) and not _seed_temporary_present(self._seed, request)):
                return _early_run_output(kind, ArtifactStatus.UNKNOWN,
                                         _diag("M11_ROLE_SNAPSHOT_UNKNOWN", "target role entry absent or IDENTITY_UNKNOWN (whole batch)"))
            entry = next(e for e in live.live_entries if e.mainline_id == request.target_mainline_id)
            m09 = self._read("M11_M09_E1_READ_FAILED", "m09", lambda: self._upstream.read_pinned_m09_e1_result(
                pinned_version_ref=request.m09_e1_pinned_version_ref, purpose=p))
            m09_error = _validate_m09(m09, request, entry.scope_version or "", self._seed)
            if m09_error:
                return _early_run_output(kind, m09_error[1], m09_error[0], m09_error[2])
            members = entry.member_stock_ids
            batch = self._read("M11_M01_FACT_READ_FAILED", "m01", lambda: self._m01.read_stock_admission_facts(
                trade_date=t, stock_ids=tuple(sorted(set(members))), purpose=p))
            output = evaluate_mainline_pool_admission(
                request, calendar=calendar, live_snapshot=live, pool_snapshot=pool, role_snapshot=role,
                m09_read=m09, stock_batch=batch, m03_reads=self._m03_reads(request.m03_stock_bindings, p), seed_consumption=self._seed)
            return finalize_handover(output, request, self._handover)
        return self._guard(kind, request, body)

    def run_independent_two_board_observation(self, request):
        kind = M11EntryKind.E2_INDEPENDENT_TWO_BOARD_OBSERVATION  # noqa: F405
        def body():
            p, t = request.purpose, request.trade_date
            calendar = self._read("M11_CALENDAR_READ_FAILED", "calendar",
                                  lambda: self._m01.read_calendar(exchange=request.exchange, trade_date=t, purpose=p))
            error = _validate_calendar(calendar, request)
            if error:
                return _early_run_output(kind, _early_status_for_code(error.code), error)
            if not request.universe_stock_ids:
                return _early_run_output(kind, ArtifactStatus.NOT_EVALUABLE, _diag("M11_EMPTY_UNIVERSE", "universe is explicitly empty"))
            pool = self._read("M11_RS05_SNAPSHOT_READ_FAILED", "pool", lambda: self._history.read_pinned_pool_snapshot(
                pool_snapshot_version=request.observation_pool_snapshot_version,
                domain_filter=QualificationDomainType.INDEPENDENT_TWO_BOARD, trade_date=t, purpose=p))  # noqa: F405
            error = _validate_pool_snapshot(pool, expected_version=request.observation_pool_snapshot_version, request=request, domain_filter=QualificationDomainType.INDEPENDENT_TWO_BOARD)  # noqa: F405
            if error:
                return _early_run_output(kind, _early_status_for_code(error.code), error)
            batch = self._read("M11_M01_FACT_READ_FAILED", "m01", lambda: self._m01.read_stock_admission_facts(
                trade_date=t, stock_ids=request.universe_stock_ids, purpose=p))
            return finalize_handover(evaluate_independent_two_board_observation(
                request, calendar=calendar, pool_snapshot=pool, stock_batch=batch), request, self._handover)
        return self._guard(kind, request, body)

    def run_pool_lifecycle_study(self, request):
        kind = M11EntryKind.E3_POOL_LIFECYCLE_STUDY  # noqa: F405
        def body():
            p, t = request.purpose, request.trade_date
            calendar = self._read("M11_CALENDAR_READ_FAILED", "calendar",
                                  lambda: self._m01.read_calendar(exchange=request.exchange, trade_date=t, purpose=p))
            error = _validate_calendar(calendar, request)
            if error:
                return _early_run_output(kind, _early_status_for_code(error.code), error)
            pool = self._read("M11_RS05_SNAPSHOT_READ_FAILED", "pool", lambda: self._history.read_pinned_pool_snapshot(
                pool_snapshot_version=request.pool_snapshot_version, domain_filter=None, trade_date=t, purpose=p))
            error = _validate_pool_snapshot(pool, expected_version=request.pool_snapshot_version, request=request, domain_filter=None, seed_consumption=self._seed)
            if error:
                return _early_run_output(kind, _early_status_for_code(error.code), error)
            if not pool.active_records:
                return _early_run_output(kind, ArtifactStatus.NOT_EVALUABLE, _diag("M11_EMPTY_ACTIVE_POOL", "active T-1 pool is empty"))
            role = self._read("M11_RS05_SNAPSHOT_READ_FAILED", "role", lambda: self._history.read_pinned_role_snapshot(
                role_snapshot_version=request.role_snapshot_version, trade_date=t, purpose=p))
            error = _validate_role_snapshot(role, expected_version=request.role_snapshot_version, request=request, e1=False)
            if error:
                return _early_run_output(kind, _early_status_for_code(error.code), error)
            fade = self._read("M11_RS05_SNAPSHOT_READ_FAILED", "fade", lambda: self._history.read_pinned_formal_fade_snapshot(
                formal_fade_snapshot_version=request.formal_fade_snapshot_version, trade_date=t, purpose=p))
            error = _validate_fade_snapshot(fade, expected_version=request.formal_fade_snapshot_version, request=request)
            if error:
                return _early_run_output(kind, _early_status_for_code(error.code), error)
            return finalize_handover(evaluate_pool_lifecycle_study(
                request, calendar=calendar, pool_snapshot=pool, role_snapshot=role, fade_snapshot=fade,
                m03_reads=self._m03_reads(request.m03_stock_bindings, p), seed_consumption=self._seed), request, self._handover)
        return self._guard(kind, request, body)


class _ClassifiedReadFailure(Exception):
    def __init__(self, diagnostic):
        super().__init__(diagnostic.code)
        self.diagnostic = diagnostic
