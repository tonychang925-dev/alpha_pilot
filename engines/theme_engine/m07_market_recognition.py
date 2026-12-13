"""Pure M07 Market Recognition Evaluation engine (Contract v0.1, Design v0.1.1, RC-06).

100% deterministic module:
- C1: Request validation, forbidden-input interception (AP-R5b(a)/(e), AP-R22(d)),
      three-source scope admission (M05_CANDIDATE / M12_LIVE_EXISTING / WORKSHOP_EXPLICIT),
      and exchange calendar admission
- C2: Cross-root deduplicated stock union, coverage verification (theta_cov=100%),
      AP-R5b(b) anti-local-impersonation isolation, and S4a vs S4b separation
- C3: Upstream read-only ingestion via M07M01ReadPort / M07M12ReadPort
- C4: Independent K1-K7 quantitative evidence computation & AP-R24 belief proxy reference view
- C5: P1->P6 deterministic decision table & 40-cell / 50-state exhaustive adjudication
- C6: Immutable assembly, S-leg physical isolation, M07-DIGEST-v2 SHA-256, M12 RW handover,
      and lossless 19-field M08 projection

Zero SQL, zero database connections, zero LLM calls, zero M06 logic consumption,
zero fallback/mock/stub logic, zero invented thresholds, and strict Phase 1A CURRENT_READ.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
import decimal
from decimal import Decimal
import hashlib
import hmac
import json
import re
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Diagnostic, ReadResult, Scope
from core.contracts.m07 import (
    ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND,
    ARTIFACT_KIND_M07,
    BELIEF_PROXY_USAGE_MODE,
    CONTRACT_VERSION_FROZEN,
    DIGEST_SCHEMA_VERSION,
    FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    FORBIDDEN_INPUT_TOKENS,
    FORBIDDEN_WORKSHOP_WRITE_PERMISSION_KEYWORDS,
    LOCAL_REP_ISOLATION_LABEL,
    M01_BC_BLOCKED_INDICATORS_CANONICAL,
    M01_CONTRACT_VERSION_BOUND,
    M07_PARAMETER_VERSION_B2,
    M07_PRODUCER_MODULE,
    M07_RULE_VERSION,
    READONLY_EXECUTION_MODES,
    READ_SEMANTICS_PHASE1A,
    THETA_COV_LO_HI_SENTINEL,
    VERIFIABLE_SCOPE_CONFLICT_EVIDENCE_CODES,
    WORKSHOP_CREDENTIAL_DIGEST_SCHEMA,
    WORKSHOP_REQUIRED_PERMISSION,
    ArtifactSaveRequest,
    B2MarketGradeRecord,
    B2MarketStateRaw,
    ArtifactStatus,
    AssetCategory,
    AuthorityClass,
    BeliefProxyReferenceView,
    CalendarRow,
    CallerKind,
    CoreEvidenceConsistency,
    CoreEvidenceReadiness,
    CredibilityDiagnostics,
    DownstreamDispatchEligibility,
    EffectiveMarketState,
    EquityBasicRow,
    EquityDailyRow,
    EvidenceRef,
    ExecutionContext,
    FieldStatus,
    HistoricalM07SliceView,
    IdentityClassification,
    K1LimitUpEchelonEvidence,
    K2SectorEffectEvidence,
    K3BreadthEvidence,
    K4CapitalParticipationEvidence,
    K5TradingActivityEvidence,
    K6RelativePerformanceEvidence,
    K7RecognitionPersistenceEvidence,
    LiveExistingScopeSnapshotView,
    LiveScopeReadStatus,
    LocalRepresentativeDiagnostics,
    M01BreadthFactView,
    M01LimitUpEchelonFactView,
    M01RangeFlowFactView,
    M07HandoverReceipt,
    M07M01ReadPort,
    M07M12HandoverPort,
    M07M12ReadPort,
    M07MarketResultView,
    M07PureInputBundle,
    M07WorkshopCredentialVerifierPort,
    M12DigestVerifierProtocol,
    MarketRecognitionEvidenceBundle,
    MarketRecognitionResult,
    MarketRecognitionRunOutput,
    MarketRecognitionRunRequest,
    MoneyFlowRow,
    OperationChannel,
    PayloadIntegrityCheckResult,
    PinnedM03ResultView,
    PinnedM04OfficialScopeView,
    PinnedM05CandidateSetView,
    ProducerAuthorityKind,
    ProducerAuthorityRef,
    PublishEligibility,
    ResolvedScopeSnapshot,
    ReturnInterval,
    ReturnUnit,
    RootResolutionEntry,
    RootResolutionStatus,
    SaveStatus,
    ScopeCoverageState,
    ScopeGranularity,
    ScopeSourceKind,
    SemanticEvaluationSlot,
    SourceQualityEntry,
    TargetScopeRef,
    TopPerformerFact,
    VerifiedCallerPrincipal,
    VerifiedWorkshopCredentialClaims,
    WorkshopCredentialVerificationResult,
    WorkshopCredentialVerifyStatus,
    WritePortKind,
)
from engines.market_state_engine.m01_facts import compute_breadth, tushare_large_net
from engines.theme_engine.m07_b2 import b2_effective_market_state, compute_b2_universe


# ---------------------------------------------------------------------------
# Strict 6-State Total Order, Decimal & Time Helpers (Contract §3.3 & §5.1)
# ---------------------------------------------------------------------------

_M07_DECIMAL_CONTEXT = decimal.Context(prec=28, rounding=decimal.ROUND_HALF_EVEN)
_QUANT_8 = Decimal("0.00000001")
_HUNDRED = Decimal("100")
_TWO = Decimal("2")
_STOCK_CODE_RE = re.compile(r"^[0-9]{6}\.(SH|SZ|BJ)$")

STATUS_SEVERITY: Mapping[ArtifactStatus, int] = {
    ArtifactStatus.COMPLETE: 1,
    ArtifactStatus.PARTIAL: 2,
    ArtifactStatus.NOT_EVALUABLE: 3,
    ArtifactStatus.UNKNOWN: 4,
    ArtifactStatus.BLOCKED: 5,
    ArtifactStatus.FAILED: 6,
}

SCOPE_COVERAGE_SEVERITY: Mapping[ScopeCoverageState, ArtifactStatus] = {
    ScopeCoverageState.FULL_COVERED: ArtifactStatus.COMPLETE,
    ScopeCoverageState.LOCAL_REP_ONLY: ArtifactStatus.UNKNOWN,
    ScopeCoverageState.INSUFFICIENT_COVERAGE: ArtifactStatus.UNKNOWN,
    ScopeCoverageState.UNRESOLVED_OR_CONFLICT: ArtifactStatus.UNKNOWN,
}

CORE_EVIDENCE_SEVERITY: Mapping[CoreEvidenceReadiness, ArtifactStatus] = {
    CoreEvidenceReadiness.CORE_VALID_FULL: ArtifactStatus.COMPLETE,
    CoreEvidenceReadiness.CORE_VALID_OPT_LIMITED: ArtifactStatus.PARTIAL,
    CoreEvidenceReadiness.CORE_BLOCKED: ArtifactStatus.BLOCKED,
    CoreEvidenceReadiness.CORE_UNKNOWN: ArtifactStatus.UNKNOWN,
    CoreEvidenceReadiness.CORE_NOT_EVALUABLE: ArtifactStatus.NOT_EVALUABLE,
}

CONSISTENCY_SEVERITY: Mapping[CoreEvidenceConsistency, ArtifactStatus] = {
    CoreEvidenceConsistency.CONSISTENT: ArtifactStatus.COMPLETE,
    CoreEvidenceConsistency.CONFLICT: ArtifactStatus.UNKNOWN,
}

M07_DIGEST_VERIFIER_ROUTE_KEY: tuple[str, str, str] = (
    M07_PRODUCER_MODULE,
    ARTIFACT_KIND_M07,
    DIGEST_SCHEMA_VERSION,
)


def max_artifact_status(*statuses: ArtifactStatus) -> ArtifactStatus:
    """Return unique supremum in strict 6-state total order: FAILED > BLOCKED > UNKNOWN > NOT_EVALUABLE > PARTIAL > COMPLETE."""

    if not statuses:
        return ArtifactStatus.COMPLETE
    return max(statuses, key=lambda s: STATUS_SEVERITY[s])


def is_valid_aware_datetime(value: object) -> bool:
    if not isinstance(value, datetime):
        return False
    if value.tzinfo is None:
        return False
    return value.tzinfo.utcoffset(value) is not None


def to_utc_micro_iso(dt: datetime) -> str:
    if not is_valid_aware_datetime(dt):
        raise ValueError("datetime must be timezone-aware with non-None utcoffset")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def is_non_empty_str(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def is_forbidden_implicit_version(token: object) -> bool:
    if not isinstance(token, str):
        return True
    stripped = token.strip()
    if stripped == "":
        return True
    return stripped.lower() in FORBIDDEN_IMPLICIT_VERSION_TOKENS


def is_valid_stock_code(code: object) -> bool:
    return isinstance(code, str) and bool(_STOCK_CODE_RE.match(code))


def normalize_decimal(d: Decimal) -> str:
    """Canonical fixed-point Decimal expansion via as_tuple() (no scientific notation, strip trailing zeros, -0 -> '0')."""

    if not isinstance(d, Decimal) or not d.is_finite():
        raise ValueError(f"expected finite Decimal, got {d!r}")
    sign, digits, exponent = d.as_tuple()
    digit_str = "".join(str(x) for x in digits).lstrip("0")
    if digit_str == "":
        return "0"
    assert isinstance(exponent, int)
    if exponent >= 0:
        mag = digit_str + ("0" * exponent)
    else:
        pos = len(digit_str) + exponent
        if pos > 0:
            int_part = digit_str[:pos]
            frac_part = digit_str[pos:].rstrip("0")
            mag = f"{int_part}.{frac_part}" if frac_part else int_part
        else:
            frac_part = ("0" * (-pos) + digit_str).rstrip("0")
            mag = f"0.{frac_part}" if frac_part else "0"
    if mag == "0":
        return "0"
    return f"-{mag}" if sign else mag


def quantize_and_format_decimal(d: Decimal) -> str:
    """Quantize derived Decimal to 8 dp under prec=28 ROUND_HALF_EVEN and format fixed-point."""

    if not isinstance(d, Decimal) or not d.is_finite():
        raise ValueError(f"expected finite Decimal, got {d!r}")
    with decimal.localcontext(_M07_DECIMAL_CONTEXT):
        q = d.quantize(_QUANT_8, rounding=decimal.ROUND_HALF_EVEN)
    return normalize_decimal(q)


def _finite_decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        d = value if isinstance(value, Decimal) else Decimal(str(value))
    except (decimal.InvalidOperation, ValueError):
        return None
    if not d.is_finite():
        return None
    return d


def _decimal_mean(values: Sequence[Decimal]) -> Decimal:
    with decimal.localcontext(_M07_DECIMAL_CONTEXT):
        return sum(values, Decimal("0")) / Decimal(len(values))


def _decimal_median(values: Sequence[Decimal]) -> Decimal:
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    with decimal.localcontext(_M07_DECIMAL_CONTEXT):
        if n % 2 == 1:
            return ordered[mid]
        return (ordered[mid - 1] + ordered[mid]) / _TWO


def _canonical_json(obj: Any) -> str:
    return json.dumps(
        obj,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _dedup_sort_diagnostics(
    diagnostics: Sequence[Diagnostic],
) -> tuple[Diagnostic, ...]:
    seen: dict[tuple[str, str, str, str], Diagnostic] = {}
    for d in diagnostics:
        key_list = list(d.key) if d.key is not None else []
        sort_key = (d.code, d.field or "", _canonical_json(key_list), d.message)
        if sort_key not in seen:
            seen[sort_key] = d
    return tuple(seen[k] for k in sorted(seen))


def _serialize_diagnostics_for_digest(
    diagnostics: Sequence[Diagnostic],
) -> list[dict[str, Any]]:
    ordered = _dedup_sort_diagnostics(diagnostics)
    return [
        {
            "code": d.code,
            "field": d.field,
            "key": list(d.key) if d.key is not None else [],
            "message": d.message,
        }
        for d in ordered
    ]


# ---------------------------------------------------------------------------
# Workshop Scope Content Digest & Real Cryptographic HMAC Verifier (§3.1(2))
# ---------------------------------------------------------------------------


def compute_workshop_scope_content_digest(
    *,
    trade_date: date,
    target_scope_ref: TargetScopeRef,
) -> str:
    """Compute canonical 64-char lowercase SHA-256 digest per M07-WS-SCOPE-DIGEST-v1."""

    spec = {
        "digest_schema_version": WORKSHOP_CREDENTIAL_DIGEST_SCHEMA,
        "explicit_stock_ids": (
            list(target_scope_ref.explicit_stock_ids)
            if target_scope_ref.explicit_stock_ids is not None
            else None
        ),
        "member_root_ids": list(target_scope_ref.member_root_ids),
        "representative_root_id": target_scope_ref.representative_root_id,
        "scope_granularity": target_scope_ref.scope_granularity.value,
        "scope_id": target_scope_ref.scope_id,
        "scope_version": target_scope_ref.scope_version,
        "trade_date": trade_date.isoformat(),
    }
    return hashlib.sha256(_canonical_json(spec).encode("utf-8")).hexdigest()


def _has_forbidden_workshop_write_permission(permissions: frozenset[str]) -> bool:
    for perm in permissions:
        low = perm.strip().lower()
        if any(kw in low for kw in FORBIDDEN_WORKSHOP_WRITE_PERMISSION_KEYWORDS):
            return True
    return False


class HmacWorkshopCredentialVerifier(M07WorkshopCredentialVerifierPort):
    """Real cryptographic HMAC-SHA256 verifier for WORKSHOP_EXPLICIT credentials.

    Token format: ``<canonical-claims-json>.<64-char-hex-hmac-sha256>`` (UTF-8).
    Verifies signature, trusted issuer allowlist, revocation set, UTC time order,
    expiration window, caller principal, scope binding, digest binding, and permissions.
    """

    def __init__(
        self,
        *,
        issuer_secrets: Mapping[str, bytes],
        revoked_credential_ids: frozenset[str] = frozenset(),
    ) -> None:
        self._issuer_secrets = dict(issuer_secrets)
        self._revoked_credential_ids = frozenset(revoked_credential_ids)

    @classmethod
    def issue_token(
        cls,
        *,
        claims: VerifiedWorkshopCredentialClaims,
        secret: bytes,
    ) -> str:
        payload = {
            "allowed_permissions": sorted(claims.allowed_permissions),
            "authorized_principal_id": claims.authorized_principal_id,
            "bound_scope_content_digest": claims.bound_scope_content_digest,
            "bound_scope_granularity": claims.bound_scope_granularity.value,
            "bound_scope_id": claims.bound_scope_id,
            "bound_scope_version": claims.bound_scope_version,
            "bound_trade_date": claims.bound_trade_date.isoformat(),
            "credential_id": claims.credential_id,
            "expires_at": to_utc_micro_iso(claims.expires_at),
            "issued_at": to_utc_micro_iso(claims.issued_at),
            "issuer_id": claims.issuer_id,
            "not_before": to_utc_micro_iso(claims.not_before),
            "revoked": claims.revoked,
        }
        body = _canonical_json(payload)
        sig = hmac.new(secret, body.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{body}.{sig}"

    def verify_workshop_scope_credential(
        self,
        *,
        credential_token: str,
        expected_principal_id: str,
        expected_scope_id: str,
        expected_scope_version: str,
        expected_trade_date: date,
        expected_scope_granularity: ScopeGranularity,
        expected_scope_content_digest: str,
        evaluation_cutoff_at: datetime,
        required_permission: str = WORKSHOP_REQUIRED_PERMISSION,
    ) -> WorkshopCredentialVerificationResult:
        if not isinstance(credential_token, str) or "." not in credential_token:
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.INVALID_SIGNATURE_OR_FORMAT,
                error_code="M07_WORKSHOP_CREDENTIAL_INVALID",
            )
        body, sig = credential_token.rsplit(".", 1)
        try:
            raw = json.loads(body)
        except Exception:
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.INVALID_SIGNATURE_OR_FORMAT,
                error_code="M07_WORKSHOP_CREDENTIAL_INVALID",
            )
        if not isinstance(raw, dict):
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.INVALID_SIGNATURE_OR_FORMAT,
                error_code="M07_WORKSHOP_CREDENTIAL_INVALID",
            )
        issuer_id = raw.get("issuer_id")
        if not is_non_empty_str(issuer_id) or issuer_id not in self._issuer_secrets:
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.UNTRUSTED_ISSUER,
                error_code="M07_WORKSHOP_CREDENTIAL_INVALID",
            )
        expected_sig = hmac.new(
            self._issuer_secrets[issuer_id],
            body.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.INVALID_SIGNATURE_OR_FORMAT,
                error_code="M07_WORKSHOP_CREDENTIAL_INVALID",
            )
        try:
            claims = VerifiedWorkshopCredentialClaims(
                credential_id=str(raw["credential_id"]),
                issuer_id=str(raw["issuer_id"]),
                authorized_principal_id=str(raw["authorized_principal_id"]),
                bound_scope_id=str(raw["bound_scope_id"]),
                bound_scope_version=str(raw["bound_scope_version"]),
                bound_trade_date=date.fromisoformat(str(raw["bound_trade_date"])),
                bound_scope_granularity=ScopeGranularity(
                    str(raw["bound_scope_granularity"])
                ),
                bound_scope_content_digest=str(raw["bound_scope_content_digest"]),
                issued_at=datetime.fromisoformat(
                    str(raw["issued_at"]).replace("Z", "+00:00")
                ),
                not_before=datetime.fromisoformat(
                    str(raw["not_before"]).replace("Z", "+00:00")
                ),
                expires_at=datetime.fromisoformat(
                    str(raw["expires_at"]).replace("Z", "+00:00")
                ),
                revoked=bool(raw["revoked"]),
                allowed_permissions=frozenset(str(p) for p in raw["allowed_permissions"]),
            )
        except Exception:
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.INVALID_SIGNATURE_OR_FORMAT,
                error_code="M07_WORKSHOP_CREDENTIAL_INVALID",
            )
        if claims.revoked or claims.credential_id in self._revoked_credential_ids:
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.REVOKED,
                claims=claims,
                error_code="M07_WORKSHOP_CREDENTIAL_REVOKED",
            )
        if (
            required_permission not in claims.allowed_permissions
            or _has_forbidden_workshop_write_permission(claims.allowed_permissions)
        ):
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.PERMISSION_DENIED,
                claims=claims,
                error_code="M07_WORKSHOP_CREDENTIAL_PERMISSION_DENIED",
            )
        if (
            claims.authorized_principal_id != expected_principal_id
            or claims.bound_scope_id != expected_scope_id
            or claims.bound_scope_version != expected_scope_version
            or claims.bound_trade_date != expected_trade_date
            or claims.bound_scope_granularity is not expected_scope_granularity
            or claims.bound_scope_content_digest != expected_scope_content_digest
        ):
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.BINDING_MISMATCH,
                claims=claims,
                error_code="M07_WORKSHOP_CREDENTIAL_BINDING_MISMATCH",
            )
        cutoff_utc = evaluation_cutoff_at.astimezone(timezone.utc)
        issued_utc = claims.issued_at.astimezone(timezone.utc)
        nbf_utc = claims.not_before.astimezone(timezone.utc)
        exp_utc = claims.expires_at.astimezone(timezone.utc)
        if issued_utc > nbf_utc or issued_utc > cutoff_utc or nbf_utc > exp_utc:
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.EXPIRED_OR_NOT_YET_VALID,
                claims=claims,
                error_code="M07_WORKSHOP_CREDENTIAL_TIME_ORDER_INVALID",
            )
        if cutoff_utc < nbf_utc or cutoff_utc > exp_utc:
            return WorkshopCredentialVerificationResult(
                status=WorkshopCredentialVerifyStatus.EXPIRED_OR_NOT_YET_VALID,
                claims=claims,
                error_code="M07_WORKSHOP_CREDENTIAL_EXPIRED",
            )
        return WorkshopCredentialVerificationResult(
            status=WorkshopCredentialVerifyStatus.VALID,
            claims=claims,
        )


# ---------------------------------------------------------------------------
# Deterministic study_version (natural_version_key) & M07-DIGEST-v2 (§5.1-§5.2)
# ---------------------------------------------------------------------------


def derive_m07_natural_version_key(
    *,
    trade_date: date,
    cutoff_at: datetime,
    contract_version: str,
    rule_version: str,
    parameter_version: str,
    scope_source_kind: ScopeSourceKind,
    scope_id: str,
    scope_version: str,
    representative_root_id: str | None,
    member_root_ids: Sequence[str],
    explicit_stock_ids: Sequence[str] | None,
    upstream_pinned_refs: Sequence[str],
    read_semantics: str = READ_SEMANTICS_PHASE1A,
) -> str:
    """Contract §5.2 deterministic natural_version_key: m07-{YYYYMMDD}-{fp16}."""

    sorted_explicit = (
        sorted(set(explicit_stock_ids)) if explicit_stock_ids is not None else []
    )
    key_spec: dict[str, Any] = {
        "artifact_kind": ARTIFACT_KIND_M07,
        "contract_version": contract_version,
        "cutoff_at_utc": to_utc_micro_iso(cutoff_at),
        "explicit_stock_ids": sorted_explicit,
        "member_root_ids": sorted(set(member_root_ids)),
        "parameter_version": parameter_version,
        "read_semantics": read_semantics,
        "representative_root_id": representative_root_id,
        "rule_version": rule_version,
        "scope_id": scope_id,
        "scope_source_kind": scope_source_kind.value,
        "scope_version": scope_version,
        "trade_date": trade_date.isoformat(),
        "upstream_pinned_refs": sorted(set(upstream_pinned_refs)),
    }
    fp16 = hashlib.sha256(_canonical_json(key_spec).encode("utf-8")).hexdigest()[:16]
    return f"m07-{trade_date:%Y%m%d}-{fp16}"


def _df07_pinned_ref(trade_date: date, content_hash: str) -> str:
    """M-01 单一真源：DF-07 稳定内容引用（B2/K1-only/EvidenceRef/verifier 共用）。"""
    return f"m01:df07:{trade_date.isoformat()}:{content_hash}"


def _b2_content_pinned_refs(trade_date: date, b2: B2MarketGradeRecord) -> tuple[str, str]:
    """H-01：B2 实际消费的 DF-07/THS 稳定内容身份，与 EvidenceRef 同形。

    集成合同 §11「哈希/快照变即新版本」：B2 实际产出时两绑定必须在派生
    study_version 之前进 upstream_pinned_refs（自然键种子），与韭研
    m01:jiuyan:{batch}:{sha} 同形传播；B2 未产出不得调用本函数伪造两源绑定
    （K1 实际消费 DF-07 的单源绑定见 _k1_df07_valued / _df07_pinned_ref）。
    """
    return (
        _df07_pinned_ref(trade_date, b2.df07_content_hash),
        f"m01:ths:{trade_date.isoformat()}:{b2.ths_content_hash}",
    )


def _k1_df07_valued(k1: K1LimitUpEchelonEvidence | None) -> bool:
    """M-01：K1 是否实际消费了可信 DF-07 并产出值。

    _compute_k1_from_df07 只有 DF-07 COMPLETE 且 known 分母非零时才产
    PARTIAL+count/ratio/denom；UNKNOWN（分母零）/BLOCKED/无值均不算消费，
    不得绑定（正式无 B2/K1 UNKNOWN 旧形逐字节不变）。LOCAL_REP_ONLY 的
    evidence 为全 UNKNOWN，同样不命中。
    """
    return (
        k1 is not None
        and k1.status is ArtifactStatus.PARTIAL
        and (k1.limit_up_count is not None
             or k1.limit_up_ratio is not None
             or (k1.known_limit_denom or 0) > 0)
    )


def _serialize_resolved_scope(scope: ResolvedScopeSnapshot) -> dict[str, Any]:
    sorted_roots = sorted(scope.root_resolution_statuses, key=lambda r: r.root_id)
    return {
        "deduplicated_stock_ids": sorted(set(scope.deduplicated_stock_ids)),
        "member_coverage_ratio": scope.member_coverage_ratio,
        "member_root_ids": sorted(set(scope.member_root_ids)),
        "representative_root_id": scope.representative_root_id,
        "root_resolution_statuses": [
            {
                "resolution_status": r.resolution_status.value,
                "root_id": r.root_id,
                "stock_count": r.stock_count,
            }
            for r in sorted_roots
        ],
        "scope_coverage_state": scope.scope_coverage_state.value,
        "scope_granularity": scope.scope_granularity.value,
        "scope_id": scope.scope_id,
        "scope_version": scope.scope_version,
        "theta_cov_applied": scope.theta_cov_applied,
        "total_dedup_stock_count": scope.total_dedup_stock_count,
        "valid_fact_stock_count": scope.valid_fact_stock_count,
    }


def _serialize_evidence_bundle(
    bundle: MarketRecognitionEvidenceBundle,
) -> dict[str, Any]:
    k1 = bundle.k1_limit_up_echelon
    k2 = bundle.k2_sector_effect
    k3 = bundle.k3_breadth
    k4 = bundle.k4_capital_participation
    k5 = bundle.k5_trading_activity
    k6 = bundle.k6_relative_performance
    k7 = bundle.k7_recognition_persistence
    bp = bundle.belief_proxy_reference_view

    sorted_top = sorted(
        k2.top_performers_evidence,
        key=lambda t: (-Decimal(t.pct_chg), t.stock_id),
    )
    sorted_echelon = sorted(k1.echelon_distribution, key=lambda pair: pair[0])

    return {
        "belief_proxy_reference_view": {
            "capital_participation_ref": bp.capital_participation_ref,
            "core_stock_performance_ref": bp.core_stock_performance_ref,
            "formal_belief_metric_frozen": bp.formal_belief_metric_frozen,
            "persistence_ref": bp.persistence_ref,
            "trading_activity_ref": bp.trading_activity_ref,
            "upward_breadth_ref": bp.upward_breadth_ref,
            "usage_mode": bp.usage_mode,
        },
        "k1_limit_up_echelon": {
            "echelon_distribution": [[h, c] for h, c in sorted_echelon],
            "known_limit_denom": k1.known_limit_denom,
            "limit_up_count": k1.limit_up_count,
            "limit_up_ratio": k1.limit_up_ratio,
            "max_streak": k1.max_streak,
            "reason_codes": sorted(set(k1.reason_codes)),
            "status": k1.status.value,
            "streak_count": k1.streak_count,
        },
        "k2_sector_effect": {
            "big_loss_count": k2.big_loss_count,
            "big_loss_ratio": k2.big_loss_ratio,
            "co_movement_strong_count": k2.co_movement_strong_count,
            "co_movement_strong_ratio": k2.co_movement_strong_ratio,
            "pct_chg_max": k2.pct_chg_max,
            "pct_chg_mean": k2.pct_chg_mean,
            "pct_chg_median": k2.pct_chg_median,
            "pct_chg_min": k2.pct_chg_min,
            "reason_codes": sorted(set(k2.reason_codes)),
            "status": k2.status.value,
            "top_performers_evidence": [
                {"pct_chg": t.pct_chg, "stock_id": t.stock_id} for t in sorted_top
            ],
        },
        "k3_breadth": {
            "adv_count": k3.adv_count,
            "adv_ratio": k3.adv_ratio,
            "big_loss_count": k3.big_loss_count,
            "breadth_coverage": k3.breadth_coverage,
            "dec_count": k3.dec_count,
            "flat_count": k3.flat_count,
            "known_denom": k3.known_denom,
            "reason_codes": sorted(set(k3.reason_codes)),
            "status": k3.status.value,
            "total_count": k3.total_count,
            "unknown_count": k3.unknown_count,
        },
        "k4_capital_participation": {
            "capital_coverage_ratio": k4.capital_coverage_ratio,
            "capital_missing_count": k4.capital_missing_count,
            "f10_net_yuan": k4.f10_net_yuan,
            "f10_status": k4.f10_status.value,
            "known_capital_count": k4.known_capital_count,
            "reason_codes": sorted(set(k4.reason_codes)),
            "status": k4.status.value,
            "tushare_inflow_stock_ratio": k4.tushare_inflow_stock_ratio,
            "tushare_large_net_sum_yuan": k4.tushare_large_net_sum_yuan,
            "tushare_net_to_amount_ratio": k4.tushare_net_to_amount_ratio,
        },
        "k5_trading_activity": {
            "cross_section_rank_status": k5.cross_section_rank_status.value,
            "cross_section_rank_value": k5.cross_section_rank_value,
            "flow_traded_amount_status": k5.flow_traded_amount_status.value,
            "flow_traded_amount_yuan": k5.flow_traded_amount_yuan,
            "m03_volume_relative_ma_status": k5.m03_volume_relative_ma_status.value,
            "member_amount_max_yuan": k5.member_amount_max_yuan,
            "member_amount_median_yuan": k5.member_amount_median_yuan,
            "member_amount_min_yuan": k5.member_amount_min_yuan,
            "reason_codes": sorted(set(k5.reason_codes)),
            "status": k5.status.value,
            "turnover_rate_f_pct_mean": k5.turnover_rate_f_pct_mean,
            "turnover_rate_f_pct_median": k5.turnover_rate_f_pct_median,
            "turnover_rate_pct_mean": k5.turnover_rate_pct_mean,
            "turnover_rate_pct_median": k5.turnover_rate_pct_median,
            "volume_ratio_mean": k5.volume_ratio_mean,
            "volume_ratio_missing_count": k5.volume_ratio_missing_count,
            "volume_ratio_valid_count": k5.volume_ratio_valid_count,
        },
        "k6_relative_performance": {
            "benchmark_id": k6.benchmark_id,
            "benchmark_return": k6.benchmark_return,
            "benchmark_return_m03_ref": k6.benchmark_return_m03_ref,
            "core_stocks_m03_status": k6.core_stocks_m03_status.value,
            "excess_return_mean": k6.excess_return_mean,
            "excess_return_median": k6.excess_return_median,
            "multi_day_excess_return": k6.multi_day_excess_return,
            "multi_day_excess_status": k6.multi_day_excess_status.value,
            "reason_codes": sorted(set(k6.reason_codes)),
            "return_interval": (
                k6.return_interval.value if k6.return_interval is not None else None
            ),
            "return_unit": k6.return_unit.value if k6.return_unit is not None else None,
            "scope_return_mean": k6.scope_return_mean,
            "scope_return_median": k6.scope_return_median,
            "status": k6.status.value,
        },
        "k7_recognition_persistence": {
            "activity_persist_days": k7.activity_persist_days,
            "breadth_persist_days": k7.breadth_persist_days,
            "capital_persist_days": k7.capital_persist_days,
            "echelon_persist_days": k7.echelon_persist_days,
            "historical_slice_refs": sorted(set(k7.historical_slice_refs)),
            "observed_trading_days": k7.observed_trading_days,
            "persistence_window_days": k7.persistence_window_days,
            "reason_codes": sorted(set(k7.reason_codes)),
            "status": k7.status.value,
        },
    }


def _serialize_local_rep(
    local_rep: LocalRepresentativeDiagnostics,
) -> dict[str, Any]:
    return {
        "diagnostic_refs": sorted(set(local_rep.diagnostic_refs)),
        "isolation_label": local_rep.isolation_label,
        "local_adv_ratio": local_rep.local_adv_ratio,
        "local_dedup_stock_count": local_rep.local_dedup_stock_count,
        "local_tushare_large_net_sum_yuan": local_rep.local_tushare_large_net_sum_yuan,
        "not_used_as_concept_grade": local_rep.not_used_as_concept_grade,
        "representative_root_id": local_rep.representative_root_id,
        "unresolved_non_rep_root_ids": sorted(set(local_rep.unresolved_non_rep_root_ids)),
    }


def _serialize_credibility(cred: CredibilityDiagnostics) -> dict[str, Any]:
    sorted_iq = sorted(cred.input_qualities, key=lambda e: e.source_id)
    return {
        "calendar_exchange": cred.calendar_exchange,
        "calendar_status": cred.calendar_status.value,
        "conflict_evidence_codes": sorted(set(cred.conflict_evidence_codes)),
        "diagnostic_refs": sorted(set(cred.diagnostic_refs)),
        "f10_source_status": cred.f10_source_status.value,
        "input_qualities": [
            {"source_id": e.source_id, "source_quality": e.source_quality}
            for e in sorted_iq
        ],
        "m01_bc_blocked_indicators": sorted(set(cred.m01_bc_blocked_indicators)),
        "missing_or_conflict_keys": sorted(set(cred.missing_or_conflict_keys)),
        "read_semantics": cred.read_semantics,
        "strict_pit_claimed": cred.strict_pit_claimed,
        "thresholds_frozen": cred.thresholds_frozen,
    }


def _serialize_semantic_slot(slot: SemanticEvaluationSlot) -> dict[str, Any]:
    pa = slot.producer_authority
    return {
        "diagnostics": _serialize_diagnostics_for_digest(slot.diagnostics),
        "producer_authority": {
            "authority_id": pa.authority_id,
            "authority_kind": pa.authority_kind.value,
            "authority_version": pa.authority_version,
        },
        "semantic_status": slot.semantic_status.value,
    }


def _serialize_b2(b2: B2MarketGradeRecord) -> dict[str, Any]:
    def basis(b: Any) -> dict[str, Any]:
        return {"N_hi": b.N_hi, "N_lo": b.N_lo, "grade": b.grade.value,
                "grade_hi": b.grade_hi.value, "grade_lo": b.grade_lo.value,
                "n_lo": b.n_lo, "rank": b.rank, "rank_hi": b.rank_hi,
                "rank_lo": b.rank_lo, "unknown": b.unknown}
    return {
        "dedup": basis(b2.dedup), "df07_content_hash": b2.df07_content_hash,
        "diagnostics": _serialize_diagnostics_for_digest(b2.diagnostics),
        "has_market_evidence": b2.has_market_evidence,
        "isolation_label": b2.isolation_label,
        "jiuyan_batch_id": b2.jiuyan_batch_id,
        "jiuyan_source_sha256": b2.jiuyan_source_sha256,
        "local_only": b2.local_only,
        "market_state_raw": b2.market_state_raw.value,
        "member_count_after_st_exclusion": b2.member_count_after_st_exclusion,
        "q09_pending": b2.q09_pending, "rank_universe_ref": b2.rank_universe_ref,
        "rank_universe_root_count": b2.rank_universe_root_count,
        "raw": basis(b2.raw), "root_id": b2.root_id, "root_name": b2.root_name,
        "st_excluded_count": b2.st_excluded_count,
        "ths_content_hash": b2.ths_content_hash,
    }


def canonical_digest_preimage(result: MarketRecognitionResult) -> bytes:
    """Build exact 29-key canonical UTF-8 JSON preimage per M07-DIGEST-v2 (Contract §5.1).

    Explicitly excludes content_digest, outer publish_eligibility, run_id, correlation_id,
    scope_source_credential, verified_caller_principal_id, and outer RunOutput fields.
    """

    preimage: dict[str, Any] = {
        "artifact_kind": result.artifact_kind,
        "artifact_status": result.artifact_status.value,
        "b2_market_grade": (
            _serialize_b2(result.b2_market_grade) if result.b2_market_grade is not None else None
        ),
        "belief_proxy_reference_view_ref": result.belief_proxy_reference_view_ref,
        "contract_version": result.contract_version,
        "credibility_diagnostics": _serialize_credibility(result.credibility_diagnostics),
        "cutoff_at": to_utc_micro_iso(result.cutoff_at),
        "diagnostics": _serialize_diagnostics_for_digest(result.diagnostics),
        "digest_publish_eligibility": result.digest_publish_eligibility.value,
        "digest_schema_version": result.digest_schema_version,
        "effective_market_state": result.effective_market_state.value,
        "evidence_bundle": (
            _serialize_evidence_bundle(result.evidence_bundle)
            if result.evidence_bundle is not None
            else None
        ),
        "evidence_bundle_ref": result.evidence_bundle_ref,
        "has_internal_scope_conflict": result.has_internal_scope_conflict,
        "local_representative_diagnostics": (
            _serialize_local_rep(result.local_representative_diagnostics)
            if result.local_representative_diagnostics is not None
            else None
        ),
        "member_root_ids": sorted(set(result.member_root_ids)),
        "parameter_version": result.parameter_version,
        "read_semantics": result.read_semantics,
        "representative_root_id": result.representative_root_id,
        "resolved_scope": (
            _serialize_resolved_scope(result.resolved_scope)
            if result.resolved_scope is not None
            else None
        ),
        "rule_version": result.rule_version,
        "scope_coverage_state": (
            result.scope_coverage_state.value
            if result.scope_coverage_state is not None
            else None
        ),
        "scope_id": result.scope_id,
        "scope_source_kind": result.scope_source_kind.value,
        "scope_version": result.scope_version,
        "semantic_evaluation_slot": _serialize_semantic_slot(
            result.semantic_evaluation_slot
        ),
        "study_version": result.study_version,
        "trade_date": result.trade_date.isoformat(),
        "upstream_pinned_refs": sorted(set(result.upstream_pinned_refs)),
    }
    return _canonical_json(preimage).encode("utf-8")


def compute_content_digest(result: MarketRecognitionResult) -> str:
    """Compute 64-char lowercase SHA-256 hex digest per M07-DIGEST-v2."""

    return hashlib.sha256(canonical_digest_preimage(result)).hexdigest()


# ---------------------------------------------------------------------------
# Stage B 40-Cell / 50-State Exhaustive Decision Table Pure Functions (§3.4-§3.5)
# ---------------------------------------------------------------------------


def map_core_dimension_partial_to_readiness(
    *,
    thresholds_frozen: bool,
    core_required_blocked: bool = False,
    core_required_missing_or_unknown: bool = False,
    core_partial_due_to_missing_required_fact: bool = False,
    core_business_precondition_not_evaluable: bool = False,
    only_non_core_or_auxiliary_limited: bool = False,
) -> CoreEvidenceReadiness:
    """Deterministic mapping to Stage B dimension E1-E5 (Contract §3.4).

    Enforces:
    - When OPEN-M07-01 thresholds are unfrozen (thresholds_frozen=False), never
      unilaterally promotes K1 BLOCKED to E3; evaluates to E5 CORE_NOT_EVALUABLE.
    - When thresholds_frozen=True, core PARTIAL caused by missing core required facts
      maps strictly to E4 CORE_UNKNOWN (never E1 or E2).
    """

    if not thresholds_frozen:
        return CoreEvidenceReadiness.CORE_NOT_EVALUABLE
    if core_required_blocked:
        return CoreEvidenceReadiness.CORE_BLOCKED
    if core_required_missing_or_unknown or core_partial_due_to_missing_required_fact:
        return CoreEvidenceReadiness.CORE_UNKNOWN
    if core_business_precondition_not_evaluable:
        return CoreEvidenceReadiness.CORE_NOT_EVALUABLE
    if only_non_core_or_auxiliary_limited:
        return CoreEvidenceReadiness.CORE_VALID_OPT_LIMITED
    return CoreEvidenceReadiness.CORE_VALID_FULL


def adjudicate_stage_b_cell(
    *,
    scope_coverage_state: ScopeCoverageState,
    evidence_readiness: CoreEvidenceReadiness,
    consistency: CoreEvidenceConsistency,
    has_internal_scope_conflict: bool,
    positive_grade: EffectiveMarketState | None = None,
) -> tuple[str, EffectiveMarketState, ArtifactStatus, PublishEligibility]:
    """Exhaustive 40-cell (and 50-refined-state S4a/S4b) deterministic Stage B decision table.

    Satisfies algebraic merge theorem:
      artifact_status == max_artifact_status(sev(S), sev(E), sev(C))
    Returns (priority_label, effective_market_state, artifact_status, digest_publish_eligibility).
    """

    if scope_coverage_state is not ScopeCoverageState.UNRESOLVED_OR_CONFLICT:
        if has_internal_scope_conflict:
            raise ValueError(
                f"has_internal_scope_conflict must be False for {scope_coverage_state.value}"
            )

    expected_status = max_artifact_status(
        SCOPE_COVERAGE_SEVERITY[scope_coverage_state],
        CORE_EVIDENCE_SEVERITY[evidence_readiness],
        CONSISTENCY_SEVERITY[consistency],
    )

    # P1(b): Core required dimension blocked (E3) -> BLOCKED across all S and C
    if evidence_readiness is CoreEvidenceReadiness.CORE_BLOCKED:
        assert expected_status is ArtifactStatus.BLOCKED
        return (
            "P1(b)",
            EffectiveMarketState.UNKNOWN,
            ArtifactStatus.BLOCKED,
            PublishEligibility.WITHHELD,
        )

    # P3: Scope coverage not FULL_COVERED (S2, S3, S4a, S4b)
    if scope_coverage_state is not ScopeCoverageState.FULL_COVERED:
        assert expected_status is ArtifactStatus.UNKNOWN
        return (
            "P3",
            EffectiveMarketState.UNKNOWN,
            ArtifactStatus.UNKNOWN,
            PublishEligibility.WITHHELD,
        )

    # Now S == S1 (FULL_COVERED) and E != E3
    # P4: Core missing/unknown (E4) OR core conflict (C2)
    if (
        evidence_readiness is CoreEvidenceReadiness.CORE_UNKNOWN
        or consistency is CoreEvidenceConsistency.CONFLICT
    ):
        assert expected_status is ArtifactStatus.UNKNOWN
        return (
            "P4",
            EffectiveMarketState.UNKNOWN,
            ArtifactStatus.UNKNOWN,
            PublishEligibility.WITHHELD,
        )

    # P5: Core business precondition not evaluable (E5, incl. OPEN-M07-01 unfrozen)
    if evidence_readiness is CoreEvidenceReadiness.CORE_NOT_EVALUABLE:
        assert expected_status is ArtifactStatus.NOT_EVALUABLE
        return (
            "P5",
            EffectiveMarketState.UNKNOWN,
            ArtifactStatus.NOT_EVALUABLE,
            PublishEligibility.WITHHELD,
        )

    # P6: S1 + (E1 or E2) + C1 (only 2 of 40 cells allow positive grade)
    if positive_grade not in (
        EffectiveMarketState.STRONG,
        EffectiveMarketState.MEDIUM,
        EffectiveMarketState.WEAK,
    ):
        raise ValueError(
            "P6 requires explicit frozen-threshold positive_grade in {STRONG, MEDIUM, WEAK}"
        )
    if evidence_readiness is CoreEvidenceReadiness.CORE_VALID_FULL:
        assert expected_status is ArtifactStatus.COMPLETE
        return (
            "P6",
            positive_grade,
            ArtifactStatus.COMPLETE,
            PublishEligibility.PUBLISHABLE,
        )
    assert evidence_readiness is CoreEvidenceReadiness.CORE_VALID_OPT_LIMITED
    assert expected_status is ArtifactStatus.PARTIAL
    return (
        "P6",
        positive_grade,
        ArtifactStatus.PARTIAL,
        PublishEligibility.PUBLISHABLE_WITH_LIMITS,
    )


# ---------------------------------------------------------------------------
# Unknown / Isolated Evidence Bundle Builders
# ---------------------------------------------------------------------------


def _build_belief_proxy_view(study_version: str) -> BeliefProxyReferenceView:
    return BeliefProxyReferenceView(
        upward_breadth_ref=f"{study_version}:k3",
        trading_activity_ref=f"{study_version}:k5",
        capital_participation_ref=f"{study_version}:k4",
        core_stock_performance_ref=f"{study_version}:k6",
        persistence_ref=f"{study_version}:k7",
        usage_mode=BELIEF_PROXY_USAGE_MODE,
        formal_belief_metric_frozen=False,
    )


def _build_unknown_evidence_bundle(
    *,
    study_version: str,
    reason_code: str,
) -> MarketRecognitionEvidenceBundle:
    """Build concept-level all-UNKNOWN evidence bundle (all numeric fields None; F10 SOURCE_RETIRED)."""

    return MarketRecognitionEvidenceBundle(
        k1_limit_up_echelon=K1LimitUpEchelonEvidence(
            status=ArtifactStatus.UNKNOWN,
            limit_up_count=None,
            streak_count=None,
            max_streak=None,
            echelon_distribution=(),
            limit_up_ratio=None,
            known_limit_denom=None,
            reason_codes=(reason_code,),
        ),
        k2_sector_effect=K2SectorEffectEvidence(
            status=ArtifactStatus.UNKNOWN,
            co_movement_strong_count=None,
            co_movement_strong_ratio=None,
            pct_chg_min=None,
            pct_chg_median=None,
            pct_chg_mean=None,
            pct_chg_max=None,
            big_loss_count=None,
            big_loss_ratio=None,
            top_performers_evidence=(),
            reason_codes=(reason_code,),
        ),
        k3_breadth=K3BreadthEvidence(
            status=ArtifactStatus.UNKNOWN,
            adv_count=None,
            dec_count=None,
            flat_count=None,
            known_denom=None,
            unknown_count=None,
            total_count=None,
            adv_ratio=None,
            big_loss_count=None,
            breadth_coverage=None,
            reason_codes=(reason_code,),
        ),
        k4_capital_participation=K4CapitalParticipationEvidence(
            status=ArtifactStatus.UNKNOWN,
            tushare_large_net_sum_yuan=None,
            tushare_inflow_stock_ratio=None,
            tushare_net_to_amount_ratio=None,
            known_capital_count=None,
            capital_missing_count=None,
            capital_coverage_ratio=None,
            f10_status=FieldStatus.SOURCE_RETIRED,
            f10_net_yuan=None,
            reason_codes=tuple(sorted({"M07_F10_SOURCE_RETIRED", reason_code})),
        ),
        k5_trading_activity=K5TradingActivityEvidence(
            status=ArtifactStatus.UNKNOWN,
            flow_traded_amount_status=FieldStatus.UNKNOWN,
            flow_traded_amount_yuan=None,
            cross_section_rank_status=FieldStatus.UNKNOWN,
            cross_section_rank_value=None,
            member_amount_min_yuan=None,
            member_amount_median_yuan=None,
            member_amount_max_yuan=None,
            turnover_rate_pct_median=None,
            turnover_rate_pct_mean=None,
            turnover_rate_f_pct_median=None,
            turnover_rate_f_pct_mean=None,
            volume_ratio_valid_count=None,
            volume_ratio_missing_count=None,
            volume_ratio_mean=None,
            m03_volume_relative_ma_status=FieldStatus.UNKNOWN,
            reason_codes=(reason_code,),
        ),
        k6_relative_performance=K6RelativePerformanceEvidence(
            status=ArtifactStatus.UNKNOWN,
            return_unit=None,
            return_interval=None,
            scope_return_mean=None,
            scope_return_median=None,
            benchmark_id=None,
            benchmark_return_m03_ref=None,
            benchmark_return=None,
            excess_return_mean=None,
            excess_return_median=None,
            multi_day_excess_status=FieldStatus.UNKNOWN,
            multi_day_excess_return=None,
            core_stocks_m03_status=FieldStatus.UNKNOWN,
            reason_codes=(reason_code,),
        ),
        k7_recognition_persistence=K7RecognitionPersistenceEvidence(
            status=ArtifactStatus.UNKNOWN,
            persistence_window_days=None,
            observed_trading_days=None,
            breadth_persist_days=None,
            capital_persist_days=None,
            activity_persist_days=None,
            echelon_persist_days=None,
            historical_slice_refs=(),
            reason_codes=(reason_code,),
        ),
        belief_proxy_reference_view=_build_belief_proxy_view(study_version),
    )


# ---------------------------------------------------------------------------
# Stage A / Stage B Assembly & Result Construction Helpers
# ---------------------------------------------------------------------------


def _build_cred_diagnostic_refs(
    study_version: str,
    diagnostics: Sequence[Diagnostic],
) -> tuple[str, ...]:
    count = len(diagnostics)
    return tuple(f"{study_version}:cred:{i:02d}" for i in range(1, count + 1))


def _finalize_result(
    *,
    request: MarketRecognitionRunRequest,
    study_version: str,
    member_root_ids: tuple[str, ...],
    representative_root_id: str | None,
    resolved_scope: ResolvedScopeSnapshot | None,
    scope_coverage_state: ScopeCoverageState | None,
    has_internal_scope_conflict: bool | None,
    effective_market_state: EffectiveMarketState,
    artifact_status: ArtifactStatus,
    digest_publish_eligibility: PublishEligibility,
    evidence_bundle: MarketRecognitionEvidenceBundle | None,
    local_representative_diagnostics: LocalRepresentativeDiagnostics | None,
    calendar_status: ArtifactStatus,
    input_qualities: Sequence[SourceQualityEntry],
    missing_or_conflict_keys: Sequence[str],
    conflict_evidence_codes: Sequence[str],
    m01_bc_blocked_indicators: Sequence[str],
    thresholds_frozen: bool,
    upstream_pinned_refs: Sequence[str],
    diagnostics: Sequence[Diagnostic],
    semantic_slot: SemanticEvaluationSlot | None = None,
    b2_market_grade: B2MarketGradeRecord | None = None,
) -> MarketRecognitionResult:
    dedup_diags = _dedup_sort_diagnostics(diagnostics)
    sorted_refs = tuple(sorted(set(upstream_pinned_refs)))
    sorted_iq = tuple(sorted(input_qualities, key=lambda e: e.source_id))
    sorted_missing = tuple(sorted(set(missing_or_conflict_keys)))
    sorted_conflicts = tuple(sorted(set(conflict_evidence_codes)))
    sorted_bc = tuple(sorted(set(m01_bc_blocked_indicators)))
    cred_refs = _build_cred_diagnostic_refs(study_version, dedup_diags)

    cred = CredibilityDiagnostics(
        read_semantics=READ_SEMANTICS_PHASE1A,
        strict_pit_claimed=False,
        calendar_exchange=request.calendar_exchange,
        calendar_status=calendar_status,
        input_qualities=sorted_iq,
        missing_or_conflict_keys=sorted_missing,
        conflict_evidence_codes=sorted_conflicts,
        m01_bc_blocked_indicators=sorted_bc,
        f10_source_status=FieldStatus.SOURCE_RETIRED,
        thresholds_frozen=thresholds_frozen or request.parameter_version == M07_PARAMETER_VERSION_B2,
        diagnostic_refs=cred_refs,
    )
    slot = (
        semantic_slot
        if semantic_slot is not None
        else SemanticEvaluationSlot(
            producer_authority=ProducerAuthorityRef(
                authority_kind=ProducerAuthorityKind.NOT_ENABLED,
                authority_id=None,
                authority_version=None,
            ),
            semantic_status=ArtifactStatus.NOT_EVALUABLE,
            diagnostics=(),
        )
    )
    ev_ref = f"{study_version}:evidence_bundle" if evidence_bundle is not None else None
    bp_ref = f"{study_version}:belief_proxy" if evidence_bundle is not None else None

    draft = MarketRecognitionResult(
        artifact_kind=ARTIFACT_KIND_M07,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        contract_version=request.contract_version,
        rule_version=request.rule_version,
        parameter_version=request.parameter_version,
        study_version=study_version,
        read_semantics=READ_SEMANTICS_PHASE1A,
        scope_source_kind=request.target_scope_ref.scope_source_kind,
        scope_id=request.target_scope_ref.scope_id,
        scope_version=request.target_scope_ref.scope_version,
        representative_root_id=representative_root_id,
        member_root_ids=tuple(sorted(set(member_root_ids))),
        resolved_scope=resolved_scope,
        scope_coverage_state=scope_coverage_state,
        has_internal_scope_conflict=has_internal_scope_conflict,
        effective_market_state=effective_market_state,
        artifact_status=artifact_status,
        digest_publish_eligibility=digest_publish_eligibility,
        publish_eligibility=digest_publish_eligibility,
        evidence_bundle_ref=ev_ref,
        belief_proxy_reference_view_ref=bp_ref,
        evidence_bundle=evidence_bundle,
        local_representative_diagnostics=local_representative_diagnostics,
        credibility_diagnostics=cred,
        semantic_evaluation_slot=slot,
        upstream_pinned_refs=sorted_refs,
        content_digest="",
        b2_market_grade=b2_market_grade,
        diagnostics=dedup_diags,
        digest_schema_version=DIGEST_SCHEMA_VERSION,
    )
    digest = compute_content_digest(draft)
    return replace(draft, content_digest=digest)


def _safe_study_version(
    request: MarketRecognitionRunRequest,
    upstream_pinned_refs: Sequence[str] = (),
) -> str:
    """Derive deterministic study_version; handles invalid cutoff_at safely for Stage A2 rejection."""

    tsr = request.target_scope_ref
    if is_valid_aware_datetime(request.cutoff_at):
        return derive_m07_natural_version_key(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            contract_version=request.contract_version,
            rule_version=request.rule_version,
            parameter_version=request.parameter_version,
            scope_source_kind=tsr.scope_source_kind,
            scope_id=tsr.scope_id,
            scope_version=tsr.scope_version,
            representative_root_id=tsr.representative_root_id,
            member_root_ids=tsr.member_root_ids,
            explicit_stock_ids=tsr.explicit_stock_ids,
            upstream_pinned_refs=upstream_pinned_refs,
        )
    # Only reached when cutoff_at is naive/invalid (Stage A2 rejection): deterministic fallback key without wall-clock
    key_spec = {
        "artifact_kind": ARTIFACT_KIND_M07,
        "contract_version": request.contract_version,
        "cutoff_at_raw": repr(request.cutoff_at),
        "scope_id": tsr.scope_id,
        "scope_source_kind": tsr.scope_source_kind.value,
        "scope_version": tsr.scope_version,
        "trade_date": request.trade_date.isoformat(),
    }
    fp16 = hashlib.sha256(_canonical_json(key_spec).encode("utf-8")).hexdigest()[:16]
    return f"m07-{request.trade_date:%Y%m%d}-{fp16}"


def _build_stage_a_terminal_output(
    *,
    request: MarketRecognitionRunRequest,
    artifact_status: ArtifactStatus,
    calendar_status: ArtifactStatus,
    diagnostics: Sequence[Diagnostic],
    input_qualities: Sequence[SourceQualityEntry] = (),
    upstream_pinned_refs: Sequence[str] = (),
    m12_context: ExecutionContext | None = None,
    handover_port: M07M12HandoverPort | None = None,
    pure_handover_receipt: M07HandoverReceipt | None = None,
    pure_handover_exception: str | None = None,
    semantic_slot: SemanticEvaluationSlot | None = None,
) -> MarketRecognitionRunOutput:
    """Build Stage A2 (BLOCKED) or A3 (NOT_EVALUABLE) immutable result and apply handover policy."""

    tsr = request.target_scope_ref
    sv = _safe_study_version(request, upstream_pinned_refs)
    dedup_diags = _dedup_sort_diagnostics(diagnostics)
    sorted_refs = tuple(sorted(set(upstream_pinned_refs)))
    sorted_iq = tuple(sorted(input_qualities, key=lambda e: e.source_id))
    cred_refs = _build_cred_diagnostic_refs(sv, dedup_diags)
    cred = CredibilityDiagnostics(
        read_semantics=READ_SEMANTICS_PHASE1A,
        strict_pit_claimed=False,
        calendar_exchange=request.calendar_exchange,
        calendar_status=calendar_status,
        input_qualities=sorted_iq,
        missing_or_conflict_keys=(),
        conflict_evidence_codes=(),
        m01_bc_blocked_indicators=(),
        f10_source_status=FieldStatus.SOURCE_RETIRED,
        thresholds_frozen=request.parameter_version == M07_PARAMETER_VERSION_B2,
        diagnostic_refs=cred_refs,
    )
    slot = (
        semantic_slot
        if semantic_slot is not None
        else SemanticEvaluationSlot(
            producer_authority=ProducerAuthorityRef(
                authority_kind=ProducerAuthorityKind.NOT_ENABLED,
                authority_id=None,
                authority_version=None,
            ),
            semantic_status=ArtifactStatus.NOT_EVALUABLE,
            diagnostics=(),
        )
    )
    draft = MarketRecognitionResult(
        artifact_kind=ARTIFACT_KIND_M07,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        contract_version=request.contract_version,
        rule_version=request.rule_version,
        parameter_version=request.parameter_version,
        study_version=sv,
        read_semantics=READ_SEMANTICS_PHASE1A,
        scope_source_kind=tsr.scope_source_kind,
        scope_id=tsr.scope_id,
        scope_version=tsr.scope_version,
        representative_root_id=tsr.representative_root_id,
        member_root_ids=tuple(sorted(set(tsr.member_root_ids))),
        resolved_scope=None,
        scope_coverage_state=None,
        has_internal_scope_conflict=None,
        effective_market_state=EffectiveMarketState.UNKNOWN,
        artifact_status=artifact_status,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        publish_eligibility=PublishEligibility.WITHHELD,
        evidence_bundle_ref=None,
        belief_proxy_reference_view_ref=None,
        evidence_bundle=None,
        local_representative_diagnostics=None,
        credibility_diagnostics=cred,
        semantic_evaluation_slot=slot,
        upstream_pinned_refs=sorted_refs,
        content_digest="",
        diagnostics=dedup_diags,
        digest_schema_version=DIGEST_SCHEMA_VERSION,
    )
    if is_valid_aware_datetime(request.cutoff_at):
        digest = compute_content_digest(draft)
    else:
        # Invalid cutoff_at rejected in Stage A2: deterministic non-empty digest over raw marker
        digest = hashlib.sha256(
            _canonical_json(
                {
                    "code": "M07_INVALID_CUTOFF",
                    "cutoff_at_raw": repr(request.cutoff_at),
                    "study_version": sv,
                }
            ).encode("utf-8")
        ).hexdigest()
    result = replace(draft, content_digest=digest)
    return _perform_handover(
        result=result,
        request=request,
        m12_context=m12_context,
        handover_port=handover_port,
        pure_handover_receipt=pure_handover_receipt,
        pure_handover_exception=pure_handover_exception,
    )


def _build_a1a_failed_output(
    diagnostics: Sequence[Diagnostic],
) -> MarketRecognitionRunOutput:
    """Stage A1a fatal pre-Stage-B read failure: result=None, job_status=FAILED, WITHHELD, NOT_ATTEMPTED."""

    return MarketRecognitionRunOutput(
        result=None,
        job_status=ArtifactStatus.FAILED,
        save_status=SaveStatus.NOT_ATTEMPTED,
        publish_eligibility=PublishEligibility.WITHHELD,
        pinned_version_ref=None,
        handover_diagnostics=_dedup_sort_diagnostics(diagnostics),
    )


# ---------------------------------------------------------------------------
# C1: Request Validation & Three-Source Scope Admission (§3.1)
# ---------------------------------------------------------------------------


def _contains_forbidden_token(value: str | None) -> bool:
    if not isinstance(value, str):
        return False
    low = value.strip().lower()
    if low in FORBIDDEN_INPUT_TOKENS:
        return True
    return any(tok in low for tok in ("raw[35]", "raw_35", "rc-02", "rc_02", "m06_", "m08_"))


def _validate_basic_request_and_forbidden(
    request: MarketRecognitionRunRequest,
    *,
    forbidden_input_markers: Sequence[str] = (),
) -> tuple[Diagnostic, ...]:
    diags: list[Diagnostic] = []
    tsr = request.target_scope_ref

    # 1. Forbidden input interception (AP-R5b(a)/(e), AP-R22(d))
    if forbidden_input_markers or any(
        _contains_forbidden_token(v)
        for v in (request.purpose, tsr.scope_id, tsr.scope_version)
    ):
        diags.append(
            Diagnostic(
                code="M07_FORBIDDEN_INPUT_DETECTED",
                field="request",
                key=tuple(sorted(set(forbidden_input_markers))),
                message="Forbidden upstream input detected (M06 logic / RC-02 industry gate / M08 verdict / Jiuyan raw[35])",
            )
        )
        return tuple(diags)

    # 2. Required non-empty context strings
    for fname, fval in (
        ("run_id", request.run_id),
        ("purpose", request.purpose),
        ("target_scope_ref.scope_id", tsr.scope_id),
        ("target_scope_ref.scope_version", tsr.scope_version),
        ("calendar_exchange", request.calendar_exchange),
    ):
        if not is_non_empty_str(fval):
            diags.append(
                Diagnostic(
                    code="M07_INVALID_REQUEST_CONTEXT",
                    field=fname,
                    key=(),
                    message=f"{fname} must be a non-empty non-whitespace string",
                )
            )
            return tuple(diags)

    # 3. Timezone-aware cutoff_at
    if not is_valid_aware_datetime(request.cutoff_at):
        diags.append(
            Diagnostic(
                code="M07_INVALID_CUTOFF",
                field="cutoff_at",
                key=(),
                message="cutoff_at must be a timezone-aware datetime with non-None utcoffset()",
            )
        )
        return tuple(diags)

    # 4. Phase 1A CURRENT_READ enforcement
    if request.read_semantics != READ_SEMANTICS_PHASE1A:
        diags.append(
            Diagnostic(
                code="M07_INVALID_READ_SEMANTICS",
                field="read_semantics",
                key=(str(request.read_semantics),),
                message="Phase 1A strictly requires read_semantics == 'CURRENT_READ'",
            )
        )
        return tuple(diags)

    # 5. Forbidden implicit latest / wildcard version tokens
    version_checks: list[tuple[str, str | None, bool]] = [
        ("target_scope_ref.scope_version", tsr.scope_version, True),
        ("target_scope_ref.m05_pinned_version_ref", tsr.m05_pinned_version_ref, False),
        ("target_scope_ref.live_snapshot_version", tsr.live_snapshot_version, False),
        ("m04_official_scope_pinned_ref", request.m04_official_scope_pinned_ref, False),
        ("m03_benchmark_pinned_ref", request.m03_benchmark_pinned_ref, False),
    ]
    for idx, (_, ref) in enumerate(request.m03_equity_pinned_refs):
        version_checks.append((f"m03_equity_pinned_refs[{idx}]", ref, True))
    for idx, ref in enumerate(request.m12_history_m07_refs):
        version_checks.append((f"m12_history_m07_refs[{idx}]", ref, True))

    for fname, ref, required in version_checks:
        if ref is None and not required:
            continue
        if is_forbidden_implicit_version(ref):
            diags.append(
                Diagnostic(
                    code="M07_IMPLICIT_LATEST_FORBIDDEN",
                    field=fname,
                    key=(str(ref),),
                    message=f"Implicit or blank version token forbidden for {fname}",
                )
            )
            return tuple(diags)

    # 6. Three-source exclusive field binding invariants (Contract §2.4 #2)
    if tsr.scope_source_kind is ScopeSourceKind.M05_CANDIDATE:
        if (
            not is_non_empty_str(tsr.m05_pinned_version_ref)
            or not is_non_empty_str(tsr.representative_root_id)
            or not tsr.member_root_ids
            or tuple(sorted(set(tsr.member_root_ids))) != tsr.member_root_ids
            or tsr.representative_root_id not in tsr.member_root_ids
            or tsr.mainline_id is not None
            or tsr.live_snapshot_version is not None
            or tsr.explicit_stock_ids is not None
            or tsr.scope_source_credential is not None
            or tsr.scope_granularity is ScopeGranularity.EXPLICIT_STOCK_BASKET
            or (
                tsr.scope_granularity is ScopeGranularity.SINGLE_ROOT
                and len(tsr.member_root_ids) != 1
            )
            or (
                tsr.scope_granularity is ScopeGranularity.AGGREGATE_CONCEPT
                and len(tsr.member_root_ids) < 2
            )
        ):
            diags.append(
                Diagnostic(
                    code="M07_INVALID_REQUEST_CONTEXT",
                    field="target_scope_ref",
                    key=(tsr.scope_source_kind.value,),
                    message="M05_CANDIDATE TargetScopeRef violates exclusive binding invariants",
                )
            )
            return tuple(diags)
    elif tsr.scope_source_kind is ScopeSourceKind.M12_LIVE_EXISTING:
        if (
            not is_non_empty_str(tsr.mainline_id)
            or not is_non_empty_str(tsr.live_snapshot_version)
            or tsr.m05_pinned_version_ref is not None
            or tsr.explicit_stock_ids is not None
            or tsr.scope_source_credential is not None
        ):
            diags.append(
                Diagnostic(
                    code="M07_INVALID_REQUEST_CONTEXT",
                    field="target_scope_ref",
                    key=(tsr.scope_source_kind.value,),
                    message="M12_LIVE_EXISTING TargetScopeRef violates exclusive binding invariants",
                )
            )
            return tuple(diags)
    elif tsr.scope_source_kind is ScopeSourceKind.WORKSHOP_EXPLICIT:
        if (
            tsr.m05_pinned_version_ref is not None
            or tsr.mainline_id is not None
            or tsr.live_snapshot_version is not None
        ):
            diags.append(
                Diagnostic(
                    code="M07_INVALID_REQUEST_CONTEXT",
                    field="target_scope_ref",
                    key=(tsr.scope_source_kind.value,),
                    message="WORKSHOP_EXPLICIT TargetScopeRef must not mix M05/M12 binding fields",
                )
            )
            return tuple(diags)
        # Structure pre-check (Contract §3.1(2) path 3)
        if tsr.scope_granularity is ScopeGranularity.EXPLICIT_STOCK_BASKET:
            if (
                tsr.explicit_stock_ids is None
                or tsr.representative_root_id is not None
                or tsr.member_root_ids != ()
                or any(not is_valid_stock_code(s) for s in tsr.explicit_stock_ids)
                or tuple(sorted(set(tsr.explicit_stock_ids))) != tsr.explicit_stock_ids
            ):
                diags.append(
                    Diagnostic(
                        code="M07_INVALID_EXPLICIT_SCOPE",
                        field="target_scope_ref.explicit_stock_ids",
                        key=(),
                        message="EXPLICIT_STOCK_BASKET requires sorted unique valid stock codes and no root fields",
                    )
                )
                return tuple(diags)
        else:
            if (
                tsr.explicit_stock_ids is not None
                or not is_non_empty_str(tsr.representative_root_id)
                or not tsr.member_root_ids
                or tuple(sorted(set(tsr.member_root_ids))) != tsr.member_root_ids
                or tsr.representative_root_id not in tsr.member_root_ids
                or (
                    tsr.scope_granularity is ScopeGranularity.SINGLE_ROOT
                    and len(tsr.member_root_ids) != 1
                )
                or (
                    tsr.scope_granularity is ScopeGranularity.AGGREGATE_CONCEPT
                    and len(tsr.member_root_ids) < 2
                )
            ):
                diags.append(
                    Diagnostic(
                        code="M07_INVALID_EXPLICIT_SCOPE",
                        field="target_scope_ref.member_root_ids",
                        key=(),
                        message="WORKSHOP_EXPLICIT root mode requires valid sorted unique member_root_ids matching granularity",
                    )
                )
                return tuple(diags)
    else:
        diags.append(
            Diagnostic(
                code="M07_INVALID_REQUEST_CONTEXT",
                field="target_scope_ref.scope_source_kind",
                key=(),
                message="Unrecognized scope_source_kind",
            )
        )
        return tuple(diags)

    return ()


def _verify_workshop_credential_guard(
    *,
    request: MarketRecognitionRunRequest,
    verified_caller_principal_id: str | None,
    verifier: M07WorkshopCredentialVerifierPort | None = None,
    precomputed_result: WorkshopCredentialVerificationResult | None = None,
    verifier_available: bool = True,
    verifier_exception: str | None = None,
) -> tuple[bool, Diagnostic | None]:
    """Contract §3.1(2) path 3 trusted credential verification + independent secondary claims check."""

    tsr = request.target_scope_ref
    if not is_non_empty_str(tsr.scope_source_credential):
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_INVALID",
                field="target_scope_ref.scope_source_credential",
                key=(),
                message="WORKSHOP_EXPLICIT requires non-empty trusted scope_source_credential",
            ),
        )
    if not is_non_empty_str(verified_caller_principal_id) or not verifier_available:
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_VERIFIER_UNAVAILABLE",
                field="workshop_credential_verifier",
                key=(),
                message="Controlled caller principal or M07WorkshopCredentialVerifierPort unavailable",
            ),
        )
    assert verified_caller_principal_id is not None
    expected_digest = compute_workshop_scope_content_digest(
        trade_date=request.trade_date,
        target_scope_ref=tsr,
    )

    if verifier_exception is not None:
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_VERIFIER_UNAVAILABLE",
                field="workshop_credential_verifier",
                key=(),
                message=f"Workshop credential verifier failed: {verifier_exception}",
            ),
        )

    res: WorkshopCredentialVerificationResult | None
    if verifier is not None:
        try:
            res = verifier.verify_workshop_scope_credential(
                credential_token=tsr.scope_source_credential,  # type: ignore[arg-type]
                expected_principal_id=verified_caller_principal_id,
                expected_scope_id=tsr.scope_id,
                expected_scope_version=tsr.scope_version,
                expected_trade_date=request.trade_date,
                expected_scope_granularity=tsr.scope_granularity,
                expected_scope_content_digest=expected_digest,
                evaluation_cutoff_at=request.cutoff_at,
                required_permission=WORKSHOP_REQUIRED_PERMISSION,
            )
        except Exception as exc:
            return (
                False,
                Diagnostic(
                    code="M07_WORKSHOP_CREDENTIAL_VERIFIER_UNAVAILABLE",
                    field="workshop_credential_verifier",
                    key=(),
                    message=f"Workshop credential verifier raised exception: {exc}",
                ),
            )
    else:
        res = precomputed_result

    if res is None or res.status is WorkshopCredentialVerifyStatus.VERIFIER_UNAVAILABLE:
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_VERIFIER_UNAVAILABLE",
                field="workshop_credential_verifier",
                key=(),
                message="Workshop credential verifier returned None or VERIFIER_UNAVAILABLE",
            ),
        )

    if res.status is not WorkshopCredentialVerifyStatus.VALID or res.claims is None:
        code_map = {
            WorkshopCredentialVerifyStatus.INVALID_SIGNATURE_OR_FORMAT: "M07_WORKSHOP_CREDENTIAL_INVALID",
            WorkshopCredentialVerifyStatus.UNTRUSTED_ISSUER: "M07_WORKSHOP_CREDENTIAL_INVALID",
            WorkshopCredentialVerifyStatus.EXPIRED_OR_NOT_YET_VALID: (
                "M07_WORKSHOP_CREDENTIAL_TIME_ORDER_INVALID"
                if res.error_code == "M07_WORKSHOP_CREDENTIAL_TIME_ORDER_INVALID"
                else "M07_WORKSHOP_CREDENTIAL_EXPIRED"
            ),
            WorkshopCredentialVerifyStatus.REVOKED: "M07_WORKSHOP_CREDENTIAL_REVOKED",
            WorkshopCredentialVerifyStatus.BINDING_MISMATCH: "M07_WORKSHOP_CREDENTIAL_BINDING_MISMATCH",
            WorkshopCredentialVerifyStatus.PERMISSION_DENIED: "M07_WORKSHOP_CREDENTIAL_PERMISSION_DENIED",
        }
        code = code_map.get(res.status, "M07_WORKSHOP_CREDENTIAL_INVALID")
        return (
            False,
            Diagnostic(
                code=code,
                field="target_scope_ref.scope_source_credential",
                key=(res.status.value,),
                message=f"Workshop credential rejected by verifier: {res.status.value}",
            ),
        )

    # Independent secondary verification on returned claims (Contract §3.1(2) path 3 #4)
    claims = res.claims
    if not is_non_empty_str(claims.credential_id) or not is_non_empty_str(
        claims.issuer_id
    ):
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_INVALID",
                field="workshop_credential.claims",
                key=(),
                message="Verified claims missing non-empty credential_id or issuer_id",
            ),
        )
    if claims.revoked is not False:
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_REVOKED",
                field="workshop_credential.revoked",
                key=(claims.credential_id,),
                message="Workshop credential is revoked",
            ),
        )
    if (
        WORKSHOP_REQUIRED_PERMISSION not in claims.allowed_permissions
        or _has_forbidden_workshop_write_permission(claims.allowed_permissions)
    ):
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_PERMISSION_DENIED",
                field="workshop_credential.allowed_permissions",
                key=(claims.credential_id,),
                message="Workshop credential lacks required permission or carries forbidden write/CMD permission",
            ),
        )

    # Deterministic time-order & validity check (F-04):
    # 1) aware check + issued_at <= not_before, issued_at <= cutoff_at, not_before <= expires_at
    if (
        not is_valid_aware_datetime(claims.issued_at)
        or not is_valid_aware_datetime(claims.not_before)
        or not is_valid_aware_datetime(claims.expires_at)
    ):
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_TIME_ORDER_INVALID",
                field="workshop_credential.timestamps",
                key=(claims.credential_id,),
                message="Workshop credential timestamps must all be timezone-aware",
            ),
        )
    issued_utc = claims.issued_at.astimezone(timezone.utc)
    nbf_utc = claims.not_before.astimezone(timezone.utc)
    exp_utc = claims.expires_at.astimezone(timezone.utc)
    cutoff_utc = request.cutoff_at.astimezone(timezone.utc)
    if issued_utc > nbf_utc or issued_utc > cutoff_utc or nbf_utc > exp_utc:
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_TIME_ORDER_INVALID",
                field="workshop_credential.timestamps",
                key=(claims.credential_id,),
                message="Workshop credential violates UTC time order issued_at <= not_before <= cutoff_at <= expires_at",
            ),
        )
    # 2) validity window: not_before <= cutoff_at <= expires_at
    if cutoff_utc < nbf_utc or cutoff_utc > exp_utc:
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_EXPIRED",
                field="workshop_credential.timestamps",
                key=(claims.credential_id,),
                message="Workshop credential expired or not yet valid at request.cutoff_at",
            ),
        )

    # Exact claim binding checks
    if (
        claims.authorized_principal_id != verified_caller_principal_id
        or claims.bound_scope_id != tsr.scope_id
        or claims.bound_scope_version != tsr.scope_version
        or claims.bound_trade_date != request.trade_date
        or claims.bound_scope_granularity is not tsr.scope_granularity
        or claims.bound_scope_content_digest != expected_digest
    ):
        return (
            False,
            Diagnostic(
                code="M07_WORKSHOP_CREDENTIAL_BINDING_MISMATCH",
                field="workshop_credential.bindings",
                key=(claims.credential_id,),
                message="Workshop credential claims do not exactly match principal, scope, trade_date, granularity, or content digest",
            ),
        )

    return (True, None)


# ---------------------------------------------------------------------------
# C4: K1-K7 Quantitative Evidence Computation Pure Functions (§3.3)
# ---------------------------------------------------------------------------


def _is_valid_equity_daily_row(row: EquityDailyRow) -> bool:
    close = _finite_decimal(row.close)
    pct = _finite_decimal(row.pct_chg)
    amt = _finite_decimal(row.amount_yuan)
    vol = _finite_decimal(row.volume_shou)
    return (
        close is not None
        and close > 0
        and pct is not None
        and amt is not None
        and amt >= 0
        and vol is not None
        and vol >= 0
    )


def _compute_k1(
    limit_up_view: M01LimitUpEchelonFactView | None,
) -> tuple[K1LimitUpEchelonEvidence, tuple[Diagnostic, ...], tuple[str, ...]]:
    """Compute K1 Limit-Up Echelon strictly from M01 B/C DF-07 facts (zero pct_chg fabrication)."""

    if limit_up_view is None or limit_up_view.status is ArtifactStatus.BLOCKED:
        return (
            K1LimitUpEchelonEvidence(
                status=ArtifactStatus.BLOCKED,
                limit_up_count=None,
                streak_count=None,
                max_streak=None,
                echelon_distribution=(),
                limit_up_ratio=None,
                known_limit_denom=None,
                reason_codes=("M07_UPSTREAM_M01_BC_UNAVAILABLE",),
            ),
            (
                Diagnostic(
                    code="M07_UPSTREAM_M01_BC_UNAVAILABLE",
                    field="k1_limit_up_echelon",
                    key=(),
                    message="M01 B/C limit-up facts BLOCKED",
                ),
            ),
            (
                "BREADTH.LIMIT_UP_COUNT",
                "BREADTH.MAX_STREAK",
                "BREADTH.STREAK_COUNT",
                "EQ.LIMIT_UP",
                "EQ.STREAK",
            ),
        )

    if limit_up_view.status is ArtifactStatus.UNKNOWN or (
        limit_up_view.known_limit_denom is None or limit_up_view.known_limit_denom <= 0
    ):
        return (
            K1LimitUpEchelonEvidence(
                status=ArtifactStatus.UNKNOWN,
                limit_up_count=None,
                streak_count=None,
                max_streak=None,
                echelon_distribution=(),
                limit_up_ratio=None,
                known_limit_denom=None,
                reason_codes=("M07_UPSTREAM_M01_BC_UNAVAILABLE",),
            ),
            (),
            (),
        )

    ratio_str: str | None = None
    if limit_up_view.limit_up_count is not None and limit_up_view.known_limit_denom > 0:
        with decimal.localcontext(_M07_DECIMAL_CONTEXT):
            ratio_str = quantize_and_format_decimal(
                Decimal(limit_up_view.limit_up_count)
                / Decimal(limit_up_view.known_limit_denom)
            )
    sorted_dist = tuple(sorted(limit_up_view.echelon_distribution, key=lambda x: x[0]))
    return (
        K1LimitUpEchelonEvidence(
            status=limit_up_view.status,
            limit_up_count=limit_up_view.limit_up_count,
            streak_count=limit_up_view.streak_count,
            max_streak=limit_up_view.max_streak,
            echelon_distribution=sorted_dist,
            limit_up_ratio=ratio_str,
            known_limit_denom=limit_up_view.known_limit_denom,
            reason_codes=(),
        ),
        (),
        (),
    )


def _compute_k3_via_m01_facts(
    *,
    trade_date: date,
    dedup_stock_ids: Sequence[str],
    equity_rows: Sequence[EquityDailyRow],
    m01_port: M07M01ReadPort | None = None,
) -> tuple[K3BreadthEvidence, M01BreadthFactView]:
    """Delegate K3 strictly to M01 authoritative m01_facts.compute_breadth (zero rewrite)."""

    if m01_port is not None:
        view = m01_port.compute_scope_breadth(
            trade_date=trade_date,
            dedup_stock_ids=dedup_stock_ids,
            equity_rows=equity_rows,
        )
    else:
        bf = compute_breadth(
            tuple((r.stock_id, r.pct_chg) for r in equity_rows),
            legal_scope_members=dedup_stock_ids,
            scope_complete=True,
        )
        if bf.quality == "OK":
            st = ArtifactStatus.COMPLETE
        elif bf.quality == "PARTIAL":
            st = ArtifactStatus.PARTIAL
        else:
            st = ArtifactStatus.UNKNOWN
        view = M01BreadthFactView(
            status=st,
            adv_count=bf.advance_count,
            dec_count=bf.decline_count,
            flat_count=bf.flat_count,
            known_denom=bf.known_count,
            unknown_count=bf.unknown_count,
            total_count=bf.total_count,
            adv_ratio=bf.advance_ratio,
            big_loss_count=bf.big_loss_count,
            diagnostics=tuple(
                Diagnostic(code=msg, message=msg) for msg in bf.diagnostics
            ),
        )

    if view.status is ArtifactStatus.UNKNOWN or not view.known_denom:
        k3 = K3BreadthEvidence(
            status=ArtifactStatus.UNKNOWN,
            adv_count=view.adv_count,
            dec_count=view.dec_count,
            flat_count=view.flat_count,
            known_denom=view.known_denom,
            unknown_count=view.unknown_count,
            total_count=view.total_count,
            adv_ratio=None,
            big_loss_count=view.big_loss_count,
            breadth_coverage=(
                quantize_and_format_decimal(
                    Decimal(view.known_denom or 0) / Decimal(view.total_count)
                )
                if view.total_count
                else None
            ),
            reason_codes=("M07_BREADTH_UNKNOWN",),
        )
        return (k3, view)

    adv_ratio_str = (
        quantize_and_format_decimal(view.adv_ratio)
        if view.adv_ratio is not None
        else None
    )
    cov_str: str | None = None
    if view.total_count and view.total_count > 0 and view.known_denom is not None:
        with decimal.localcontext(_M07_DECIMAL_CONTEXT):
            cov_str = quantize_and_format_decimal(
                Decimal(view.known_denom) / Decimal(view.total_count)
            )
    k3_status = (
        ArtifactStatus.PARTIAL
        if (view.unknown_count or 0) > 0
        else ArtifactStatus.COMPLETE
    )
    k3 = K3BreadthEvidence(
        status=k3_status,
        adv_count=view.adv_count,
        dec_count=view.dec_count,
        flat_count=view.flat_count,
        known_denom=view.known_denom,
        unknown_count=view.unknown_count,
        total_count=view.total_count,
        adv_ratio=adv_ratio_str,
        big_loss_count=view.big_loss_count,
        breadth_coverage=cov_str,
        reason_codes=(),
    )
    return (k3, view)


def _compute_k2(
    *,
    valid_rows_by_stock: Mapping[str, EquityDailyRow],
    breadth_view: M01BreadthFactView,
    limit_up_view: M01LimitUpEchelonFactView | None,
) -> tuple[K2SectorEffectEvidence, tuple[str, ...]]:
    """Compute K2 Sector Effect: pct_chg distribution, big_loss, objective top performers, B/C isolation."""

    pct_pairs: list[tuple[str, Decimal]] = []
    for sid in sorted(valid_rows_by_stock):
        pct = _finite_decimal(valid_rows_by_stock[sid].pct_chg)
        if pct is not None:
            pct_pairs.append((sid, pct))

    bc_blocked: list[str] = []
    reason_codes: list[str] = []

    if not pct_pairs:
        return (
            K2SectorEffectEvidence(
                status=ArtifactStatus.UNKNOWN,
                co_movement_strong_count=None,
                co_movement_strong_ratio=None,
                pct_chg_min=None,
                pct_chg_median=None,
                pct_chg_mean=None,
                pct_chg_max=None,
                big_loss_count=None,
                big_loss_ratio=None,
                top_performers_evidence=(),
                reason_codes=("M07_CO_MOVEMENT_THRESHOLD_TBD",),
            ),
            (),
        )

    pct_values = [p for _, p in pct_pairs]
    min_str = quantize_and_format_decimal(min(pct_values))
    max_str = quantize_and_format_decimal(max(pct_values))
    median_str = quantize_and_format_decimal(_decimal_median(pct_values))
    mean_str = quantize_and_format_decimal(_decimal_mean(pct_values))

    known_denom = len(pct_values)
    big_loss_count = (
        breadth_view.big_loss_count
        if breadth_view.big_loss_count is not None
        else sum(1 for p in pct_values if p <= Decimal("-5"))
    )
    with decimal.localcontext(_M07_DECIMAL_CONTEXT):
        big_loss_ratio_str = quantize_and_format_decimal(
            Decimal(big_loss_count) / Decimal(known_denom)
        )

    top_performers = tuple(
        TopPerformerFact(stock_id=sid, pct_chg=quantize_and_format_decimal(pct))
        for sid, pct in sorted(pct_pairs, key=lambda pair: (-pair[1], pair[0]))
    )

    co_strong_count: int | None = None
    co_strong_ratio: str | None = None
    if limit_up_view is None or limit_up_view.status is ArtifactStatus.BLOCKED:
        bc_blocked.append("EQ.BIG_BULL_AMPLITUDE")
        reason_codes.append("M07_UPSTREAM_M01_BC_UNAVAILABLE")
    elif (
        limit_up_view.limit_up_count is not None
        and limit_up_view.big_bull_count is not None
        and limit_up_view.big_bull_known_denom
    ):
        co_strong_count = limit_up_view.limit_up_count + limit_up_view.big_bull_count
        with decimal.localcontext(_M07_DECIMAL_CONTEXT):
            co_strong_ratio = quantize_and_format_decimal(
                Decimal(co_strong_count) / Decimal(limit_up_view.big_bull_known_denom)
            )

    # OPEN-M07-02: co-movement grading threshold TBD
    reason_codes.append("M07_CO_MOVEMENT_THRESHOLD_TBD")

    return (
        K2SectorEffectEvidence(
            status=ArtifactStatus.PARTIAL,
            co_movement_strong_count=co_strong_count,
            co_movement_strong_ratio=co_strong_ratio,
            pct_chg_min=min_str,
            pct_chg_median=median_str,
            pct_chg_mean=mean_str,
            pct_chg_max=max_str,
            big_loss_count=big_loss_count,
            big_loss_ratio=big_loss_ratio_str,
            top_performers_evidence=top_performers,
            reason_codes=tuple(sorted(set(reason_codes))),
        ),
        tuple(sorted(set(bc_blocked))),
    )


def _compute_k4(
    *,
    dedup_stock_ids: Sequence[str],
    moneyflow_rows: Sequence[MoneyFlowRow],
    valid_daily_by_stock: Mapping[str, EquityDailyRow],
    m01_port: M07M01ReadPort | None = None,
) -> tuple[K4CapitalParticipationEvidence, tuple[str, ...]]:
    """Compute K4 Capital Participation via M01 tushare_large_net + F10 SOURCE_RETIRED isolation."""

    mf_by_stock: dict[str, list[MoneyFlowRow]] = {}
    for r in moneyflow_rows:
        mf_by_stock.setdefault(r.stock_id, []).append(r)

    known_nets: dict[str, Decimal] = {}
    missing_keys: list[str] = []
    for sid in dedup_stock_ids:
        rows = mf_by_stock.get(sid, ())
        if len(rows) != 1:
            missing_keys.append(f"{sid}:FLOW.TUSHARE.LARGE_NET")
            continue
        row = rows[0]
        if m01_port is not None:
            net_val, net_status, _ = m01_port.compute_tushare_large_net(row=row)
            if net_status is FieldStatus.VALID and net_val is not None:
                known_nets[sid] = net_val
            else:
                missing_keys.append(f"{sid}:FLOW.TUSHARE.LARGE_NET")
        else:
            nf = tushare_large_net(
                row.buy_elg_yuan,
                row.buy_lg_yuan,
                row.sell_elg_yuan,
                row.sell_lg_yuan,
            )
            if nf.quality == "OK" and nf.value is not None:
                known_nets[sid] = nf.value
            else:
                missing_keys.append(f"{sid}:FLOW.TUSHARE.LARGE_NET")

    total_count = len(dedup_stock_ids)
    known_count = len(known_nets)
    missing_count = total_count - known_count
    cov_str: str | None = None
    if total_count > 0:
        with decimal.localcontext(_M07_DECIMAL_CONTEXT):
            cov_str = quantize_and_format_decimal(
                Decimal(known_count) / Decimal(total_count)
            )

    if known_count == 0:
        return (
            K4CapitalParticipationEvidence(
                status=ArtifactStatus.UNKNOWN,
                tushare_large_net_sum_yuan=None,
                tushare_inflow_stock_ratio=None,
                tushare_net_to_amount_ratio=None,
                known_capital_count=0,
                capital_missing_count=missing_count,
                capital_coverage_ratio=cov_str,
                f10_status=FieldStatus.SOURCE_RETIRED,
                f10_net_yuan=None,
                reason_codes=("M07_F10_SOURCE_RETIRED",),
            ),
            tuple(sorted(set(missing_keys))),
        )

    with decimal.localcontext(_M07_DECIMAL_CONTEXT):
        net_sum = sum(known_nets.values(), Decimal("0"))
        inflow_count = sum(1 for v in known_nets.values() if v > 0)
        inflow_ratio = Decimal(inflow_count) / Decimal(known_count)

    # Same-denominator check for net_to_amount_ratio
    same_denom_amounts: list[Decimal] = []
    denom_complete = True
    for sid in known_nets:
        daily = valid_daily_by_stock.get(sid)
        amt = _finite_decimal(daily.amount_yuan) if daily is not None else None
        if amt is None or amt < 0:
            denom_complete = False
            break
        same_denom_amounts.append(amt)

    net_to_amount_str: str | None = None
    if denom_complete:
        with decimal.localcontext(_M07_DECIMAL_CONTEXT):
            amt_sum = sum(same_denom_amounts, Decimal("0"))
            if amt_sum > 0:
                net_to_amount_str = quantize_and_format_decimal(net_sum / amt_sum)

    status = (
        ArtifactStatus.COMPLETE
        if missing_count == 0 and net_to_amount_str is not None
        else ArtifactStatus.PARTIAL
    )
    return (
        K4CapitalParticipationEvidence(
            status=status,
            tushare_large_net_sum_yuan=quantize_and_format_decimal(net_sum),
            tushare_inflow_stock_ratio=quantize_and_format_decimal(inflow_ratio),
            tushare_net_to_amount_ratio=net_to_amount_str,
            known_capital_count=known_count,
            capital_missing_count=missing_count,
            capital_coverage_ratio=cov_str,
            f10_status=FieldStatus.SOURCE_RETIRED,
            f10_net_yuan=None,
            reason_codes=("M07_F10_SOURCE_RETIRED",),
        ),
        tuple(sorted(set(missing_keys))),
    )


def _validate_m03_view_binding(
    *,
    view: PinnedM03ResultView,
    expected_ref: str,
    expected_date: date,
    expected_cutoff_at: datetime,
    expected_object_type: str,
    expected_object_id: str | None = None,
) -> tuple[bool, str | None]:
    if view.read_status is ArtifactStatus.FAILED:
        return (False, "M07_UPSTREAM_READ_FAILED")
    if (
        view.read_status is not ArtifactStatus.COMPLETE
        or view.save_status is not SaveStatus.SAVED
        or view.pinned_version_ref != expected_ref
        or view.analysis_date != expected_date
        or view.read_semantics != READ_SEMANTICS_PHASE1A
        or view.object_type != expected_object_type
        or not is_valid_aware_datetime(view.cutoff_at)
        or view.cutoff_at.astimezone(timezone.utc)
        > expected_cutoff_at.astimezone(timezone.utc)
    ):
        return (False, "M07_M03_INPUT_BINDING_MISMATCH")
    if expected_object_id is not None and view.object_id != expected_object_id:
        return (False, "M07_M03_INPUT_BINDING_MISMATCH")
    return (True, None)


def _compute_k5(
    *,
    dedup_stock_ids: Sequence[str],
    valid_daily_by_stock: Mapping[str, EquityDailyRow],
    equity_basic_rows: Sequence[EquityBasicRow],
    range_flow_view: M01RangeFlowFactView | None,
    m03_equity_views: Sequence[tuple[str, PinnedM03ResultView]],
    m03_equity_pinned_refs: Sequence[tuple[str, str]],
    request: MarketRecognitionRunRequest,
) -> tuple[K5TradingActivityEvidence, tuple[str, ...], tuple[str, ...]]:
    """Compute K5 Trading Activity: B-class pass-through, dual turnover separation, honest volume_ratio."""

    reason_codes: list[str] = []
    missing_keys: list[str] = []
    bc_blocked: list[str] = []

    # 1. M01 B-class range traded_amount & cross_section_rank (never self-computed!)
    if range_flow_view is None:
        flow_amt_status = FieldStatus.BLOCKED
        flow_amt_str = None
        rank_status = FieldStatus.BLOCKED
        rank_val = None
    else:
        flow_amt_status = range_flow_view.traded_amount_status
        flow_amt_str = (
            quantize_and_format_decimal(range_flow_view.traded_amount_yuan)
            if flow_amt_status is FieldStatus.VALID
            and range_flow_view.traded_amount_yuan is not None
            else None
        )
        rank_status = range_flow_view.rank_status
        rank_val = (
            range_flow_view.rank_value
            if rank_status is FieldStatus.VALID
            else None
        )

    if flow_amt_status is FieldStatus.BLOCKED:
        bc_blocked.append("FLOW.TRADED_AMOUNT")
        reason_codes.append("M07_UPSTREAM_M01_BC_UNAVAILABLE")
    if rank_status is FieldStatus.BLOCKED:
        bc_blocked.append("FLOW.RANK")
        reason_codes.append("M07_UPSTREAM_M01_BC_UNAVAILABLE")

    # 2. Member amount_yuan distribution from M01 A-class EquityDailyRow
    amounts: list[Decimal] = []
    for sid in dedup_stock_ids:
        daily = valid_daily_by_stock.get(sid)
        amt = _finite_decimal(daily.amount_yuan) if daily is not None else None
        if amt is not None and amt >= 0:
            amounts.append(amt)

    amt_min = quantize_and_format_decimal(min(amounts)) if amounts else None
    amt_med = quantize_and_format_decimal(_decimal_median(amounts)) if amounts else None
    amt_max = quantize_and_format_decimal(max(amounts)) if amounts else None

    # 3. Dual turnover rates & volume_ratio from M01 A-class EquityBasicRow (never reads float_share_raw!)
    basic_by_stock: dict[str, list[EquityBasicRow]] = {}
    for row in equity_basic_rows:
        basic_by_stock.setdefault(row.stock_id, []).append(row)

    tr_vals: list[Decimal] = []
    tr_f_vals: list[Decimal] = []
    vr_vals: list[Decimal] = []
    vr_missing = 0

    for sid in dedup_stock_ids:
        rows = basic_by_stock.get(sid, ())
        if len(rows) != 1:
            vr_missing += 1
            missing_keys.append(f"{sid}:EQ.VOLUME_RATIO")
            continue
        brow = rows[0]
        tr = _finite_decimal(brow.turnover_rate_pct)
        if tr is not None:
            tr_vals.append(tr)
        tr_f = _finite_decimal(brow.turnover_rate_f_pct)
        if tr_f is not None:
            tr_f_vals.append(tr_f)
        vr = _finite_decimal(brow.volume_ratio)
        if vr is not None:
            vr_vals.append(vr)
        else:
            vr_missing += 1
            missing_keys.append(f"{sid}:EQ.VOLUME_RATIO")

    if vr_missing > 0:
        reason_codes.append("M07_VOLUME_RATIO_MISSING")

    tr_med = quantize_and_format_decimal(_decimal_median(tr_vals)) if tr_vals else None
    tr_mean = quantize_and_format_decimal(_decimal_mean(tr_vals)) if tr_vals else None
    tr_f_med = (
        quantize_and_format_decimal(_decimal_median(tr_f_vals)) if tr_f_vals else None
    )
    tr_f_mean = (
        quantize_and_format_decimal(_decimal_mean(tr_f_vals)) if tr_f_vals else None
    )
    vr_valid = len(vr_vals)
    vr_mean = quantize_and_format_decimal(_decimal_mean(vr_vals)) if vr_vals else None

    # 4. Fixed M03 RC-03.2 volume_relative_ma status pass-through
    ref_map = dict(m03_equity_pinned_refs)
    m03_vol_status = FieldStatus.NOT_EVALUABLE
    if m03_equity_views:
        statuses: list[FieldStatus] = []
        for sid, view in m03_equity_views:
            expected_ref = ref_map.get(sid, view.pinned_version_ref or "")
            ok, err = _validate_m03_view_binding(
                view=view,
                expected_ref=expected_ref,
                expected_date=request.trade_date,
                expected_cutoff_at=request.cutoff_at,
                expected_object_type="EQUITY",
                expected_object_id=sid,
            )
            if not ok:
                statuses.append(FieldStatus.BLOCKED)
                if err is not None:
                    reason_codes.append(err)
            elif view.composite_status is ArtifactStatus.BLOCKED or (
                view.volume_relative_ma_status is FieldStatus.BLOCKED
            ):
                statuses.append(FieldStatus.BLOCKED)
                reason_codes.append("M07_M03_NON_SSE_BLOCKED")
            else:
                statuses.append(view.volume_relative_ma_status)
        if FieldStatus.BLOCKED in statuses:
            m03_vol_status = FieldStatus.BLOCKED
        elif all(s is FieldStatus.VALID for s in statuses):
            m03_vol_status = FieldStatus.VALID
        elif FieldStatus.UNKNOWN in statuses:
            m03_vol_status = FieldStatus.UNKNOWN
        else:
            m03_vol_status = FieldStatus.NOT_EVALUABLE
            reason_codes.append("M07_ACTIVITY_WINDOW_TBD")
    else:
        reason_codes.append("M07_ACTIVITY_WINDOW_TBD")

    if not amounts and not tr_vals and not tr_f_vals:
        k5_status = ArtifactStatus.UNKNOWN
    elif (
        flow_amt_status is FieldStatus.VALID
        and rank_status is FieldStatus.VALID
        and vr_missing == 0
        and m03_vol_status is FieldStatus.VALID
        and len(amounts) == len(dedup_stock_ids)
        and len(tr_vals) == len(dedup_stock_ids)
        and len(tr_f_vals) == len(dedup_stock_ids)
    ):
        k5_status = ArtifactStatus.COMPLETE
    else:
        k5_status = ArtifactStatus.PARTIAL

    return (
        K5TradingActivityEvidence(
            status=k5_status,
            flow_traded_amount_status=flow_amt_status,
            flow_traded_amount_yuan=flow_amt_str,
            cross_section_rank_status=rank_status,
            cross_section_rank_value=rank_val,
            member_amount_min_yuan=amt_min,
            member_amount_median_yuan=amt_med,
            member_amount_max_yuan=amt_max,
            turnover_rate_pct_median=tr_med,
            turnover_rate_pct_mean=tr_mean,
            turnover_rate_f_pct_median=tr_f_med,
            turnover_rate_f_pct_mean=tr_f_mean,
            volume_ratio_valid_count=vr_valid,
            volume_ratio_missing_count=vr_missing,
            volume_ratio_mean=vr_mean,
            m03_volume_relative_ma_status=m03_vol_status,
            reason_codes=tuple(sorted(set(reason_codes))),
        ),
        tuple(sorted(set(missing_keys))),
        tuple(sorted(set(bc_blocked))),
    )


def _compute_k6(
    *,
    dedup_stock_ids: Sequence[str],
    valid_daily_by_stock: Mapping[str, EquityDailyRow],
    m03_benchmark_view: PinnedM03ResultView | None,
    m03_equity_views: Sequence[tuple[str, PinnedM03ResultView]],
    request: MarketRecognitionRunRequest,
) -> tuple[K6RelativePerformanceEvidence, tuple[Diagnostic, ...], tuple[str, ...]]:
    """Compute K6 Relative Performance with mandatory unit alignment and k=1 interval pairing."""

    reason_codes: list[str] = ["M07_MULTI_DAY_WINDOW_UNAPPROVED"]
    diags: list[Diagnostic] = []
    consumed_refs: list[str] = []

    pcts: list[Decimal] = []
    for sid in dedup_stock_ids:
        daily = valid_daily_by_stock.get(sid)
        pct = _finite_decimal(daily.pct_chg) if daily is not None else None
        if pct is not None:
            pcts.append(pct)

    if not pcts:
        return (
            K6RelativePerformanceEvidence(
                status=ArtifactStatus.UNKNOWN,
                return_unit=None,
                return_interval=None,
                scope_return_mean=None,
                scope_return_median=None,
                benchmark_id=None,
                benchmark_return_m03_ref=None,
                benchmark_return=None,
                excess_return_mean=None,
                excess_return_median=None,
                multi_day_excess_status=FieldStatus.NOT_EVALUABLE,
                multi_day_excess_return=None,
                core_stocks_m03_status=FieldStatus.NOT_EVALUABLE,
                reason_codes=tuple(sorted(set(reason_codes))),
            ),
            (),
            (),
        )

    unit = request.requested_return_unit
    interval = ReturnInterval.K1_ADJACENT_TRADING_DAY
    with decimal.localcontext(_M07_DECIMAL_CONTEXT):
        raw_mean_pct = _decimal_mean(pcts)
        raw_median_pct = _decimal_median(pcts)
        if unit is ReturnUnit.RATIO:
            scope_mean_dec = raw_mean_pct / _HUNDRED
            scope_median_dec = raw_median_pct / _HUNDRED
        else:
            scope_mean_dec = raw_mean_pct
            scope_median_dec = raw_median_pct

    scope_mean_str = quantize_and_format_decimal(scope_mean_dec)
    scope_median_str = quantize_and_format_decimal(scope_median_dec)

    bench_id: str | None = None
    bench_ref: str | None = None
    bench_ret_str: str | None = None
    excess_mean_str: str | None = None
    excess_median_str: str | None = None
    bench_blocked = False
    bench_unknown = False

    if request.m03_benchmark_pinned_ref is not None and m03_benchmark_view is not None:
        ok, err = _validate_m03_view_binding(
            view=m03_benchmark_view,
            expected_ref=request.m03_benchmark_pinned_ref,
            expected_date=request.trade_date,
            expected_cutoff_at=request.cutoff_at,
            expected_object_type="MARKET_INDEX",
        )
        if not ok:
            bench_blocked = True
            code = err or "M07_M03_INPUT_BINDING_MISMATCH"
            reason_codes.append(code)
            diags.append(
                Diagnostic(
                    code=code,
                    field="k6_relative_performance.benchmark",
                    key=(request.m03_benchmark_pinned_ref,),
                    message="Pinned M03 benchmark failed binding validation and was rejected",
                )
            )
        elif m03_benchmark_view.composite_status is ArtifactStatus.BLOCKED or (
            m03_benchmark_view.index_period_return_status is FieldStatus.BLOCKED
        ):
            bench_blocked = True
            reason_codes.append("M07_M03_NON_SSE_BLOCKED")
        elif (
            m03_benchmark_view.index_period_return_status is FieldStatus.VALID
            and _finite_decimal(m03_benchmark_view.index_period_return_value) is not None
        ):
            bench_ratio = _finite_decimal(m03_benchmark_view.index_period_return_value)
            assert bench_ratio is not None
            with decimal.localcontext(_M07_DECIMAL_CONTEXT):
                bench_dec = (
                    bench_ratio if unit is ReturnUnit.RATIO else bench_ratio * _HUNDRED
                )
                ex_mean_dec = scope_mean_dec - bench_dec
                ex_median_dec = scope_median_dec - bench_dec
            bench_id = m03_benchmark_view.object_id
            bench_ref = m03_benchmark_view.pinned_version_ref
            bench_ret_str = quantize_and_format_decimal(bench_dec)
            excess_mean_str = quantize_and_format_decimal(ex_mean_dec)
            excess_median_str = quantize_and_format_decimal(ex_median_dec)
            if bench_ref is not None:
                consumed_refs.append(bench_ref)
        else:
            bench_unknown = True

    # Core stocks M03 RS status pass-through
    ref_map = dict(request.m03_equity_pinned_refs)
    core_m03_status = FieldStatus.NOT_EVALUABLE
    if m03_equity_views:
        eq_statuses: list[FieldStatus] = []
        for sid, view in m03_equity_views:
            expected_ref = ref_map.get(sid, view.pinned_version_ref or "")
            ok, err = _validate_m03_view_binding(
                view=view,
                expected_ref=expected_ref,
                expected_date=request.trade_date,
                expected_cutoff_at=request.cutoff_at,
                expected_object_type="EQUITY",
                expected_object_id=sid,
            )
            if not ok:
                eq_statuses.append(FieldStatus.BLOCKED)
                code = err or "M07_M03_INPUT_BINDING_MISMATCH"
                reason_codes.append(code)
                diags.append(
                    Diagnostic(
                        code=code,
                        field="k6_relative_performance.core_stocks_m03",
                        key=(sid, expected_ref),
                        message=f"Pinned M03 equity view for {sid} failed binding validation",
                    )
                )
            elif view.composite_status is ArtifactStatus.BLOCKED or (
                view.rs_metric_status is FieldStatus.BLOCKED
            ):
                eq_statuses.append(FieldStatus.BLOCKED)
                reason_codes.append("M07_M03_NON_SSE_BLOCKED")
            else:
                eq_statuses.append(view.rs_metric_status)
                if view.pinned_version_ref is not None:
                    consumed_refs.append(view.pinned_version_ref)
        if FieldStatus.BLOCKED in eq_statuses:
            core_m03_status = FieldStatus.BLOCKED
        elif all(s is FieldStatus.VALID for s in eq_statuses):
            core_m03_status = FieldStatus.VALID
        elif FieldStatus.UNKNOWN in eq_statuses:
            core_m03_status = FieldStatus.UNKNOWN
        else:
            core_m03_status = FieldStatus.NOT_EVALUABLE

    # Multi-day window is always NOT_EVALUABLE prior to OPEN-M07-02 approval
    if bench_blocked and bench_ret_str is None:
        k6_status = ArtifactStatus.PARTIAL
    elif bench_unknown:
        k6_status = ArtifactStatus.PARTIAL
    else:
        # Multi-day window & RS remain NOT_EVALUABLE -> PARTIAL
        k6_status = ArtifactStatus.PARTIAL

    return (
        K6RelativePerformanceEvidence(
            status=k6_status,
            return_unit=unit,
            return_interval=interval,
            scope_return_mean=scope_mean_str,
            scope_return_median=scope_median_str,
            benchmark_id=bench_id,
            benchmark_return_m03_ref=bench_ref,
            benchmark_return=bench_ret_str,
            excess_return_mean=excess_mean_str,
            excess_return_median=excess_median_str,
            multi_day_excess_status=FieldStatus.NOT_EVALUABLE,
            multi_day_excess_return=None,
            core_stocks_m03_status=core_m03_status,
            reason_codes=tuple(sorted(set(reason_codes))),
        ),
        tuple(diags),
        tuple(sorted(set(consumed_refs))),
    )


def _compute_k7(
    *,
    historical_views: Sequence[HistoricalM07SliceView],
) -> tuple[K7RecognitionPersistenceEvidence, tuple[Diagnostic, ...], tuple[str, ...]]:
    """Compute K7 Recognition Persistence (OPEN-M07-02 W_persist TBD -> NOT_EVALUABLE, zero 0 fabrication)."""

    valid_refs = tuple(
        sorted(
            {
                v.pinned_version_ref
                for v in historical_views
                if v.read_status is ArtifactStatus.COMPLETE
                and v.save_status is SaveStatus.SAVED
                and is_non_empty_str(v.pinned_version_ref)
                and v.read_semantics == READ_SEMANTICS_PHASE1A
            }
        )
    )
    return (
        K7RecognitionPersistenceEvidence(
            status=ArtifactStatus.NOT_EVALUABLE,
            persistence_window_days=None,
            observed_trading_days=None,
            breadth_persist_days=None,
            capital_persist_days=None,
            activity_persist_days=None,
            echelon_persist_days=None,
            historical_slice_refs=valid_refs,
            reason_codes=("M07_PERSISTENCE_WINDOW_TBD",),
        ),
        (
            Diagnostic(
                code="M07_PERSISTENCE_WINDOW_TBD",
                field="k7_recognition_persistence",
                key=(),
                message="OPEN-M07-02 W_persist TBD",
            ),
        ),
        valid_refs,
    )


def _compute_local_rep_diagnostics(
    *,
    study_version: str,
    representative_root_id: str,
    unresolved_non_rep_root_ids: Sequence[str],
    rep_dedup_stocks: Sequence[str],
    trade_date: date,
    local_daily_rows: Sequence[EquityDailyRow],
    local_moneyflow_rows: Sequence[MoneyFlowRow],
    m01_port: M07M01ReadPort | None = None,
) -> LocalRepresentativeDiagnostics:
    """Compute isolated local diagnostics strictly for S2 LOCAL_REP_ONLY (never concept grade)."""

    local_adv_ratio_str: str | None = None
    if rep_dedup_stocks and local_daily_rows:
        _, breadth_view = _compute_k3_via_m01_facts(
            trade_date=trade_date,
            dedup_stock_ids=rep_dedup_stocks,
            equity_rows=local_daily_rows,
            m01_port=m01_port,
        )
        if breadth_view.adv_ratio is not None:
            local_adv_ratio_str = quantize_and_format_decimal(breadth_view.adv_ratio)

    local_net_sum_str: str | None = None
    if rep_dedup_stocks and local_moneyflow_rows:
        k4_local, _ = _compute_k4(
            dedup_stock_ids=rep_dedup_stocks,
            moneyflow_rows=local_moneyflow_rows,
            valid_daily_by_stock={
                r.stock_id: r for r in local_daily_rows if _is_valid_equity_daily_row(r)
            },
            m01_port=m01_port,
        )
        local_net_sum_str = k4_local.tushare_large_net_sum_yuan

    return LocalRepresentativeDiagnostics(
        representative_root_id=representative_root_id,
        unresolved_non_rep_root_ids=tuple(sorted(set(unresolved_non_rep_root_ids))),
        local_dedup_stock_count=len(rep_dedup_stocks),
        local_adv_ratio=local_adv_ratio_str,
        local_tushare_large_net_sum_yuan=local_net_sum_str,
        diagnostic_refs=(f"{study_version}:local_rep:{representative_root_id}",),
        isolation_label=LOCAL_REP_ISOLATION_LABEL,
        not_used_as_concept_grade=True,
    )


# ---------------------------------------------------------------------------
# C6: M12 Controlled Context Validation, ArtifactSaveRequest, Verifier & Handover (§5.5 & §6.4)
# ---------------------------------------------------------------------------


def validate_m12_context_for_m07(
    m12_context: object,
    request: MarketRecognitionRunRequest,
) -> tuple[bool, tuple[Diagnostic, ...]]:
    """Validate controlled ExecutionContext & minimal-privilege VerifiedCallerPrincipal (Contract §6.4.1)."""

    if not isinstance(m12_context, ExecutionContext):
        return (
            False,
            (
                Diagnostic(
                    code="M07_M12_CONTEXT_INVALID",
                    field="m12_context",
                    key=(),
                    message="m12_context must be a valid ExecutionContext injected by controlled entry",
                ),
            ),
        )
    principal = m12_context.verified_caller_principal
    if not isinstance(principal, VerifiedCallerPrincipal):
        return (
            False,
            (
                Diagnostic(
                    code="M07_M12_CONTEXT_INVALID",
                    field="m12_context.verified_caller_principal",
                    key=(),
                    message="m12_context must carry a non-None VerifiedCallerPrincipal",
                ),
            ),
        )

    errors: list[str] = []
    if principal.principal_id != M07_PRODUCER_MODULE or m12_context.caller_id != M07_PRODUCER_MODULE:
        errors.append("caller_id and principal_id must equal 'M07'")
    if (
        principal.caller_kind is not CallerKind.CORE_PRODUCER
        or m12_context.caller_kind is not CallerKind.CORE_PRODUCER
    ):
        errors.append("caller_kind must be CORE_PRODUCER")
    if m12_context.execution_mode is not principal.execution_mode_bound:
        errors.append("execution_mode must match principal.execution_mode_bound")
    if m12_context.execution_mode in READONLY_EXECUTION_MODES:
        errors.append("readonly execution modes cannot execute RW save")
    upper = ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND[CallerKind.CORE_PRODUCER]
    if (
        WritePortKind.RW not in principal.allowed_write_ports
        or not principal.allowed_write_ports.issubset(upper)
    ):
        errors.append("principal.allowed_write_ports must authorize RW within CORE_PRODUCER upper bound")
    if M07_PRODUCER_MODULE not in principal.allowed_producer_modules:
        errors.append("principal.allowed_producer_modules must include 'M07'")
    allowed_kinds = principal.allowed_artifact_kinds_by_module.get(
        M07_PRODUCER_MODULE, frozenset()
    )
    if ARTIFACT_KIND_M07 not in allowed_kinds:
        errors.append("principal.allowed_artifact_kinds_by_module['M07'] must include MARKET_RECOGNITION_RESULT")
    if m12_context.run_id != request.run_id or not is_non_empty_str(m12_context.correlation_id):
        errors.append("context run_id must match request.run_id with non-empty correlation_id")
    if m12_context.trade_date != request.trade_date:
        errors.append("context trade_date must match request.trade_date")
    if (
        not is_valid_aware_datetime(m12_context.cutoff_at)
        or not is_valid_aware_datetime(request.cutoff_at)
        or m12_context.cutoff_at.astimezone(timezone.utc)
        != request.cutoff_at.astimezone(timezone.utc)
    ):
        errors.append("context cutoff_at must equal request.cutoff_at in UTC")
    if m12_context.read_semantics != READ_SEMANTICS_PHASE1A:
        errors.append("context read_semantics must be CURRENT_READ")
    if m12_context.purpose != request.purpose:
        errors.append("context purpose must match request.purpose")
    if m12_context.plan_id is not None or m12_context.plan_version is not None:
        errors.append("RW context must have plan_id=None and plan_version=None")

    if errors:
        return (
            False,
            (
                Diagnostic(
                    code="M07_M12_CONTEXT_INVALID",
                    field="m12_context",
                    key=(),
                    message="; ".join(errors),
                ),
            ),
        )
    return (True, ())


def derive_m07_subject_ref(
    *,
    scope_source_kind: ScopeSourceKind,
    scope_id: str,
    representative_root_id: str | None = None,
    mainline_id: str | None = None,
) -> str:
    """Contract §6.4.2 exact subject_ref derivation."""

    if scope_source_kind is ScopeSourceKind.M05_CANDIDATE:
        return f"root:{representative_root_id}"
    if scope_source_kind is ScopeSourceKind.M12_LIVE_EXISTING:
        return f"mainline:{mainline_id}"
    return f"workshop:{scope_id}"


def build_m07_evidence_refs(
    result: MarketRecognitionResult,
    request: MarketRecognitionRunRequest | None = None,
) -> tuple[EvidenceRef, ...]:
    """逐源确定性 EvidenceRef：真实稳定引用（pinned ref/content_hash/批次），
    无内容哈希的 CURRENT_READ 源明文受限说明；read_at 永不入。"""
    b2 = result.b2_market_grade
    upstream = result.upstream_pinned_refs
    def find(token: str) -> str | None:
        hits = [r for r in upstream if token in r]
        return hits[0] if len(hits) == 1 else None
    limits = ["CURRENT_READ_NOT_PIT", "MAIN_BOARD_IDENTITY_UNPROVEN",
              "SSE_CALENDAR_ONLY_UNPROVEN_FOR_SZSE_BSE", "F10_SOURCE_RETIRED",
              "DF08_STREAK_BIG_BULL_BLOCKED", "JYHF_SECONDARY_NOT_SUPPLIED_STAGE2"]
    if b2 is not None and b2.q09_pending:
        limits.append("Q09_PENDING_NOT_FROZEN")
    if result.credibility_diagnostics.m01_bc_blocked_indicators:
        limits.append("M01_BC_BLOCKED:" + ",".join(result.credibility_diagnostics.m01_bc_blocked_indicators))
    note = "; ".join(limits)
    common = dict(cutoff_at=result.cutoff_at,
                  adapter_or_rule_version=f"{M01_CONTRACT_VERSION_BOUND}/{M07_RULE_VERSION}",
                  license_and_retention_class="INTERNAL_RESEARCH_ONLY",
                  verification_limit_note=note)
    refs: dict[str, EvidenceRef] = {}
    def add(source, original, stable, quality="OK", content_hash=None, batch=None):
        if stable is None:
            return
        refs[source] = EvidenceRef(
            evidence_id=f"ev:m07:{source.lower().replace('.', '_')}:{result.trade_date:%Y%m%d}:{result.representative_root_id}",
            source_system=source, source_original_id=original, source_quality=quality,
            snapshot_or_stable_ref=stable, content_hash=content_hash,
            input_batch_or_revision=batch, **common)
    m05_ref = (request.target_scope_ref.m05_pinned_version_ref if request else None) or find("FIXED_CANDIDATE_SET")
    m04_ref = (request.m04_official_scope_pinned_ref if request else None) or find("OFFICIAL_ROOT_FUNDING_SCOPE")
    add("M05.FIXED_CANDIDATE_SET", m05_ref or "", m05_ref)
    add("M04.OFFICIAL_ROOT_SCOPE", m04_ref or "",
        b2.rank_universe_ref if b2 is not None else m04_ref,
        content_hash=(b2.rank_universe_ref.rsplit("@", 1)[-1] if b2 is not None else None))
    if b2 is not None:
        df07_ref, ths_ref = _b2_content_pinned_refs(result.trade_date, b2)
        add("M01.DF07_LIMIT_FACTS", f"df07:{result.trade_date.isoformat()}",
            df07_ref, content_hash=b2.df07_content_hash)
        add("M01.THS_HOT_REASONS", f"ths:{result.trade_date.isoformat()}",
            ths_ref, content_hash=b2.ths_content_hash)
        add("M01.JIUYAN_BATCH", b2.jiuyan_batch_id,
            f"m01:jiuyan:{b2.jiuyan_batch_id}:{b2.jiuyan_source_sha256}",
            content_hash=b2.jiuyan_source_sha256, batch=b2.jiuyan_batch_id)
    if b2 is None and _k1_df07_valued(
            result.evidence_bundle.k1_limit_up_echelon
            if result.evidence_bundle is not None else None):
        # M-01 K1-only：EvidenceRef 与 upstream 中唯一 DF-07 绑定同形同值；
        # 绑定缺失/重复/畸形时不在此伪造，verifier 封闭拒识。
        hits = [r for r in upstream if r.startswith("m01:df07:")]
        if len(hits) == 1:
            m = re.fullmatch(
                rf"m01:df07:{re.escape(result.trade_date.isoformat())}:([0-9a-f]{{64}})",
                hits[0])
            if m is not None:
                add("M01.DF07_LIMIT_FACTS", f"df07:{result.trade_date.isoformat()}",
                    _df07_pinned_ref(result.trade_date, m.group(1)),
                    content_hash=m.group(1))
    if b2 is None and request is not None and request.jiuyan_batch_id and request.jiuyan_source_sha256:
        add("M01.JIUYAN_BATCH", request.jiuyan_batch_id,
            f"m01:jiuyan:{request.jiuyan_batch_id}:{request.jiuyan_source_sha256}",
            quality=result.artifact_status.value,
            content_hash=request.jiuyan_source_sha256, batch=request.jiuyan_batch_id)
    for entry in result.credibility_diagnostics.input_qualities:
        if entry.source_id not in refs:
            # 日线/日历等无内容哈希源：稳定标识=源+日+scope 版本，受限说明明文在 note
            add(entry.source_id, f"{result.scope_id}:{result.scope_version}",
                f"m01:{entry.source_id}:{result.trade_date.isoformat()}:{result.scope_version}",
                quality=entry.source_quality)
    if not refs:
        add("M07.ADMISSION", result.study_version, result.study_version,
            quality=result.artifact_status.value)
    return tuple(sorted(refs.values(), key=lambda r: r.evidence_id))


def build_m12_artifact_save_request(
    *,
    result: MarketRecognitionResult,
    m12_context: ExecutionContext,
    request: MarketRecognitionRunRequest,
    parent_version_ref: str | None = None,
    handover_edges: tuple[Any, ...] = (),
) -> ArtifactSaveRequest:
    """真 core.contracts.m12 保存映射（阶段2：target_scope_key/披露/逐源证据）。"""
    if handover_edges:
        raise ValueError("阶段2真边未发：handover_edges 必须为空")
    tsr = request.target_scope_ref
    subject_ref = derive_m07_subject_ref(
        scope_source_kind=result.scope_source_kind, scope_id=result.scope_id,
        representative_root_id=result.representative_root_id, mainline_id=tsr.mainline_id)
    payload_for_save = replace(result, publish_eligibility=result.digest_publish_eligibility)
    disclosures = {d.code for d in result.diagnostics if is_non_empty_str(d.code)}
    disclosures |= {"HANDOVER_EDGES_NOT_ISSUED_STAGE2", "CURRENT_READ_NOT_PIT",
                    "MAIN_BOARD_IDENTITY_UNPROVEN", "SSE_CALENDAR_ONLY_UNPROVEN_FOR_SZSE_BSE",
                    "JYHF_SECONDARY_NOT_SUPPLIED_STAGE2",
                    "CONTRACT_M07_V0_1_EXPLICIT_DRAFT_REJECTED_C3_CONTRACT_BUMP_UNRULED"}
    if result.b2_market_grade is not None and result.b2_market_grade.q09_pending:
        disclosures.add("Q09_PENDING_NOT_FROZEN")
    if len(set(result.member_root_ids)) >= 2:
        disclosures.add("SCOPE_NOT_VERIFIED")
    return ArtifactSaveRequest(
        context=m12_context, operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW, asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module=M07_PRODUCER_MODULE, artifact_kind=ARTIFACT_KIND_M07,
        natural_version_key=result.study_version, subject_ref=subject_ref,
        target_scope_key=result.representative_root_id,
        trade_date=result.trade_date, cutoff_at=result.cutoff_at,
        read_semantics=READ_SEMANTICS_PHASE1A, contract_version=result.contract_version,
        rule_version=result.rule_version, digest_schema_version=DIGEST_SCHEMA_VERSION,
        content_digest=result.content_digest, artifact_status=result.artifact_status,
        digest_publish_eligibility=result.digest_publish_eligibility,
        payload_envelope=payload_for_save,
        evidence_refs=build_m07_evidence_refs(result, request),
        upstream_pinned_refs=result.upstream_pinned_refs, handover_edges=(),
        scope_version=result.scope_version, parent_version_ref=parent_version_ref,
        parameter_version=result.parameter_version,
        limitations_and_open_disclosures=tuple(sorted(disclosures)),
        plan_id=None, plan_version=None, scope_tag=None, filter_rationale_refs=(),
        pool_change_refs=(), report_type=None, template_version=None,
        referenced_pinned_versions=(), approval_state=None, stale_flag=None,
        human_confirmation_refs=(), contains_formal_state_mutation_intent=False,
    )


class M07DigestVerifier(M12DigestVerifierProtocol):
    """M07-DIGEST-v2 专属 verifier（注册即生效，无裸 frozen 开关；真 M12 类型）。

    M12 注册路由应为 ("M07", "M07-DIGEST-v2", artifact_kind="MARKET_RECOGNITION_RESULT")。
    """

    route_key: tuple[str, str, str] = M07_DIGEST_VERIFIER_ROUTE_KEY

    def verify_payload_and_metadata(self, *, request: ArtifactSaveRequest) -> PayloadIntegrityCheckResult:
        def bad(code, message, field="metadata"):
            return PayloadIntegrityCheckResult(False, None, code, (Diagnostic(
                code=code, field=field, key=(request.natural_version_key,), message=message),))
        p = request.payload_envelope
        if type(p) is not MarketRecognitionResult:
            return bad("M12_METADATA_PAYLOAD_MISMATCH", "payload 精确类型非 MarketRecognitionResult", "payload_envelope")
        problems: list[str] = []
        def check(name, actual, expected):
            if actual != expected:
                problems.append(f"{name}: {actual!r} != {expected!r}")
        check("producer_module", request.producer_module, M07_PRODUCER_MODULE)
        check("artifact_kind", request.artifact_kind, ARTIFACT_KIND_M07)
        check("operation_channel", request.operation_channel, OperationChannel.RW_SAVE)
        check("target_write_port", request.target_write_port, WritePortKind.RW)
        check("asset_category", request.asset_category, AssetCategory.CORE_AUTHORITATIVE)
        check("authority_class", request.authority_class, AuthorityClass.CORE_AUTHORITATIVE_RESEARCH)
        check("digest_schema_version", request.digest_schema_version, DIGEST_SCHEMA_VERSION)
        check("payload.digest_schema_version", p.digest_schema_version, DIGEST_SCHEMA_VERSION)
        check("contract_version", request.contract_version, CONTRACT_VERSION_FROZEN)  # 拒 DRAFT
        check("payload.contract_version", p.contract_version, CONTRACT_VERSION_FROZEN)
        check("rule_version", request.rule_version, p.rule_version)
        check("parameter_version", request.parameter_version, M07_PARAMETER_VERSION_B2)
        check("payload.parameter_version", p.parameter_version, M07_PARAMETER_VERSION_B2)
        check("natural_version_key", request.natural_version_key, p.study_version)
        check("trade_date", request.trade_date, p.trade_date)
        check("cutoff_at", request.cutoff_at, p.cutoff_at)
        check("read_semantics", request.read_semantics, READ_SEMANTICS_PHASE1A)
        check("scope_version", request.scope_version, p.scope_version)
        check("artifact_status", request.artifact_status, p.artifact_status)
        check("digest_publish", request.digest_publish_eligibility, p.digest_publish_eligibility)
        check("upstream", tuple(request.upstream_pinned_refs), tuple(p.upstream_pinned_refs))
        check("scope_source_kind", p.scope_source_kind, ScopeSourceKind.M05_CANDIDATE)
        if not p.representative_root_id or p.scope_coverage_state is None:
            problems.append("C2: representative_root_id/scope_coverage_state 必须非空")
        check("target_scope_key", request.target_scope_key, p.representative_root_id)
        check("subject_ref", request.subject_ref, f"root:{p.representative_root_id}")
        if type(p.has_internal_scope_conflict) is not bool:
            problems.append("has_internal_scope_conflict 必须 exact bool")
        if p.resolved_scope is None or p.resolved_scope.theta_cov_applied != THETA_COV_LO_HI_SENTINEL:
            problems.append("theta_cov_applied 必须 LO_HI_DUAL_SCENARIO")
        if request.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
            problems.append("digest_publish 不得 NOT_PUBLISHED")
        if not request.evidence_refs or any(
                not e.snapshot_or_stable_ref and not e.verification_limit_note
                for e in request.evidence_refs):
            problems.append("evidence_refs 非空且逐条须稳定引用或受限说明")
        if request.plan_id is not None or request.plan_version is not None:
            problems.append("plan 恒 None")
        if request.contains_formal_state_mutation_intent is not False:
            problems.append("contains_formal_state_mutation_intent 必须 False")
        if request.handover_edges or "HANDOVER_EDGES_NOT_ISSUED_STAGE2" not in request.limitations_and_open_disclosures:
            problems.append("阶段2 handover_edges 空且须披露 HANDOVER_EDGES_NOT_ISSUED_STAGE2")
        upstream = p.upstream_pinned_refs
        if not any("FIXED_CANDIDATE_SET" in r for r in upstream):
            problems.append("upstream 缺 M05 pinned ref")
        if not any("OFFICIAL_ROOT_FUNDING_SCOPE" in r for r in upstream):
            problems.append("upstream 缺 M04 pinned ref")
        if not any(r.startswith("m01:jiuyan:") for r in upstream):
            problems.append("upstream 缺韭研批次绑定")
        if p.b2_market_grade is not None:
            b2 = p.b2_market_grade
            if b2.root_id != p.representative_root_id:
                problems.append("B2 root_id 非代表根")
            m04_refs = [r for r in upstream if "OFFICIAL_ROOT_FUNDING_SCOPE" in r]
            if len(m04_refs) != 1 or not b2.rank_universe_ref.startswith(m04_refs[0] + "@"):
                problems.append("rank_universe_ref 非 M04 pinned ref+digest")
            if f"m01:jiuyan:{b2.jiuyan_batch_id}:{b2.jiuyan_source_sha256}" not in upstream:
                problems.append("B2 韭研绑定不在 upstream")
            # H-01：由 B2 哈希重算期望绑定（非 request/payload 回显），
            # 精确存在且每源恰一条；剥离/篡改任一条或多塞伪绑定均拒识。
            for expected_ref, prefix in zip(
                    _b2_content_pinned_refs(p.trade_date, b2),
                    ("m01:df07:", "m01:ths:")):
                hits = [r for r in upstream if r.startswith(prefix)]
                if hits != [expected_ref]:
                    problems.append(
                        f"B2 {prefix} 内容绑定非精确一条: {hits!r} != [{expected_ref!r}]")
        elif _k1_df07_valued(p.evidence_bundle.k1_limit_up_echelon
                              if p.evidence_bundle is not None else None):
            # M-01：B2 为空但 K1 实际消费 DF-07（PARTIAL/有值）时，upstream
            # 中 DF-07 绑定恰一条且日期/64 位哈希形状正确、THS 零条，且与
            # EvidenceRef 精确一致；剥离/重复/畸形/多塞 THS/证据不一致均
            # 拒识（摘要同步重算也不放行）。K1 未实际消费的旧形不进此段。
            df07_hits = [r for r in upstream if r.startswith("m01:df07:")]
            ths_hits = [r for r in upstream if r.startswith("m01:ths:")]
            if ths_hits:
                problems.append(f"K1-only m01:ths: 绑定必须零条: {ths_hits!r}")
            m = (re.fullmatch(
                    rf"m01:df07:{re.escape(p.trade_date.isoformat())}:([0-9a-f]{{64}})",
                    df07_hits[0]) if len(df07_hits) == 1 else None)
            if m is None:
                problems.append(
                    f"K1-only m01:df07: 内容绑定非恰一条合法形: {df07_hits!r}")
            else:
                expected_ref = _df07_pinned_ref(p.trade_date, m.group(1))
                ev = [e for e in request.evidence_refs
                      if e.source_system == "M01.DF07_LIMIT_FACTS"]
                if (len(ev) != 1
                        or ev[0].snapshot_or_stable_ref != expected_ref
                        or ev[0].content_hash != m.group(1)):
                    problems.append(
                        "K1-only m01:df07: EvidenceRef 与 upstream 绑定非精确一致: "
                        f"{[(e.snapshot_or_stable_ref, e.content_hash) for e in ev]!r} "
                        f"!= {expected_ref!r}")
        if problems:
            return bad("M12_METADATA_PAYLOAD_MISMATCH", "; ".join(problems))
        try:
            verified = compute_content_digest(p)
        except (TypeError, ValueError, AttributeError) as exc:
            return bad("M12_DIGEST_PAYLOAD_MISMATCH", f"摘要重算失败: {exc}", "content_digest")
        if verified != request.content_digest or verified != p.content_digest:
            return PayloadIntegrityCheckResult(False, verified, "M12_DIGEST_PAYLOAD_MISMATCH", (Diagnostic(
                code="M12_DIGEST_PAYLOAD_MISMATCH", field="content_digest",
                key=(request.content_digest, verified), message="M07-DIGEST-v2 重算不符"),))
        return PayloadIntegrityCheckResult(True, verified, None, ())


def apply_handover_receipt(
    *,
    result: MarketRecognitionResult,
    attempted: bool,
    receipt: M07HandoverReceipt | None = None,
    exception_message: str | None = None,
    context_diagnostics: Sequence[Diagnostic] = (),
) -> MarketRecognitionRunOutput:
    """Contract §3.5(三) exact 9-cell handover matrix (H0 / H1 / H2) with zero payload tampering."""

    # H0: NOT_REQUESTED (or WITHHELD skipped)
    if not attempted:
        outer_pub = (
            PublishEligibility.WITHHELD
            if result.digest_publish_eligibility is PublishEligibility.WITHHELD
            else PublishEligibility.NOT_PUBLISHED
        )
        updated = replace(result, publish_eligibility=outer_pub)
        return MarketRecognitionRunOutput(
            result=updated,
            job_status=updated.artifact_status,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=outer_pub,
            pinned_version_ref=None,
            handover_diagnostics=(),
        )

    # H2: Context invalid before save
    if context_diagnostics:
        updated = replace(result, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return MarketRecognitionRunOutput(
            result=updated,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=_dedup_sort_diagnostics(context_diagnostics),
        )

    # H2: Exception during save
    if exception_message is not None:
        updated = replace(result, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return MarketRecognitionRunOutput(
            result=updated,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M07_M12_SAVE_FAILED",
                    field="m12_handover",
                    key=(result.study_version,),
                    message=f"M12 handover raised exception: {exception_message}",
                ),
            ),
        )

    # H2: Receipt is None or not SAVED
    if receipt is None or receipt.save_status is not SaveStatus.SAVED:
        updated = replace(result, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        diags: list[Diagnostic] = list(receipt.diagnostics) if receipt is not None else []
        if receipt is not None and receipt.error_code == "M12_VERSION_CONFLICT":
            err_code = "M07_STUDY_VERSION_CONFLICT"
        elif receipt is not None and receipt.error_code in (
            "M07_STUDY_VERSION_CONFLICT",
            "M12_DIGEST_VERIFIER_UNFROZEN",
            "M12_DIGEST_PAYLOAD_MISMATCH",
            "M12_METADATA_PAYLOAD_MISMATCH",
            "M12_PERMISSION_DENIED",
        ):
            err_code = receipt.error_code
        else:
            err_code = "M07_M12_SAVE_FAILED"
        diags.append(
            Diagnostic(
                code=err_code,
                field="m12_handover",
                key=(result.study_version,),
                message=(
                    f"M12 save did not confirm SAVED (receipt={receipt.save_status.value if receipt else 'None'})"
                ),
            )
        )
        return MarketRecognitionRunOutput(
            result=updated,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=_dedup_sort_diagnostics(diags),
        )

    # H2: Blank pinned_version_ref
    if not is_non_empty_str(receipt.pinned_version_ref):
        updated = replace(result, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return MarketRecognitionRunOutput(
            result=updated,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M07_HANDOVER_BLANK_VERSION_REF",
                    field="pinned_version_ref",
                    key=(result.study_version,),
                    message="M12 returned SAVED with blank or None pinned_version_ref",
                ),
            ),
        )

    # H2: Echoed digest mismatch
    if receipt.echoed_content_digest != result.content_digest:
        updated = replace(result, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return MarketRecognitionRunOutput(
            result=updated,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M07_HANDOVER_DIGEST_MISMATCH",
                    field="echoed_content_digest",
                    key=(result.content_digest, str(receipt.echoed_content_digest)),
                    message="M12 returned SAVED with mismatched echoed_content_digest",
                ),
            ),
        )

    # H1: SAVED_OK (all 3 conditions satisfied)
    updated = replace(result, publish_eligibility=result.digest_publish_eligibility)
    return MarketRecognitionRunOutput(
        result=updated,
        job_status=updated.artifact_status,
        save_status=SaveStatus.SAVED,
        publish_eligibility=updated.digest_publish_eligibility,
        pinned_version_ref=receipt.pinned_version_ref,
        handover_diagnostics=_dedup_sort_diagnostics(receipt.diagnostics),
    )


def _perform_handover(
    *,
    result: MarketRecognitionResult,
    request: MarketRecognitionRunRequest,
    m12_context: ExecutionContext | None,
    handover_port: M07M12HandoverPort | None,
    pure_handover_receipt: M07HandoverReceipt | None,
    pure_handover_exception: str | None,
) -> MarketRecognitionRunOutput:
    if request.target_scope_ref.scope_source_kind is ScopeSourceKind.M05_CANDIDATE and (
            not result.representative_root_id or result.scope_coverage_state is None):
        # C2：None scope 产物不保存、不填默认，原诊断保留
        out = apply_handover_receipt(result=result, attempted=False)
        return replace(out, handover_diagnostics=_dedup_sort_diagnostics((
            *result.diagnostics,
            Diagnostic(code="M07_C2_NONE_SCOPE_NOT_SAVED", field="scope_coverage_state",
                       key=(result.study_version,),
                       message="C2: representative/coverage 为空，产物不保存（BLOCKED 登记）"))))
    should_persist = request.persist_to_m12 and (
        result.digest_publish_eligibility is not PublishEligibility.WITHHELD
        or request.persist_withheld
    )
    if not should_persist:
        return apply_handover_receipt(result=result, attempted=False)

    ctx_ok, ctx_diags = validate_m12_context_for_m07(m12_context, request)
    if not ctx_ok:
        return apply_handover_receipt(
            result=result,
            attempted=True,
            context_diagnostics=ctx_diags,
        )

    if handover_port is not None:
        try:
            receipt = handover_port.save_market_recognition_result(
                result,
                m12_context=m12_context,
                run_id=request.run_id,
                cutoff_at=request.cutoff_at,
            )
            return apply_handover_receipt(
                result=result,
                attempted=True,
                receipt=receipt,
            )
        except Exception as exc:
            return apply_handover_receipt(
                result=result,
                attempted=True,
                exception_message=str(exc),
            )

    return apply_handover_receipt(
        result=result,
        attempted=True,
        receipt=pure_handover_receipt,
        exception_message=pure_handover_exception,
    )


# ---------------------------------------------------------------------------
# Downstream M08 Lossless 19-Field Projection (Contract §6.2 & M08 v0.1.1 §2.2)
# ---------------------------------------------------------------------------


def project_to_m08_market_result_view(
    result: MarketRecognitionResult,
    *,
    save_status: SaveStatus,
    pinned_version_ref: str | None,
) -> M07MarketResultView:
    """Lossless 19-field projection to M08 M07MarketResultView (zero default backfill)."""

    local_refs = (
        result.local_representative_diagnostics.diagnostic_refs
        if result.local_representative_diagnostics is not None
        else ()
    )
    return M07MarketResultView(
        pinned_version_ref=pinned_version_ref,
        save_status=save_status,
        publish_eligibility=result.publish_eligibility,
        artifact_status=result.artifact_status,
        trade_date=result.trade_date,
        cutoff_at=result.cutoff_at,
        read_semantics=result.read_semantics,
        scope_source_kind=result.scope_source_kind.value,
        scope_version=result.scope_version,
        representative_root_id=result.representative_root_id,
        member_root_ids=result.member_root_ids,
        scope_coverage_state=result.scope_coverage_state,
        effective_market_state=result.effective_market_state,
        has_internal_scope_conflict=result.has_internal_scope_conflict,
        credibility_diagnostic_refs=result.credibility_diagnostics.diagnostic_refs,
        evidence_bundle_ref=result.evidence_bundle_ref,
        belief_proxy_reference_view_ref=result.belief_proxy_reference_view_ref,
        local_representative_diagnostic_refs=local_refs,
        diagnostics=result.diagnostics,
    )


# ---------------------------------------------------------------------------
# Core Unified Evaluation Pipeline (Pure Offline & Live Port Entrypoints)
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# 阶段2 B2 供应（DF-07 / 韭研显式批次 / 同花顺；BLOCKED/FAILED 分开，零兜底）
# ---------------------------------------------------------------------------


_B2_UNIVERSE_CACHE: dict[tuple, Any] = {}


def _b2_supply(request, *, bundle, m01_port, m04_view, conflicted_universe):
    """返回 (records|None, status, diagnostics, df07_snapshot|None, qualities)。

    status: COMPLETE / BLOCKED / FAILED。DF-07 快照在 B2 其他腿受阻时仍回传供 K1。
    """
    diags: list[Diagnostic] = []
    qualities: list[SourceQualityEntry] = []
    def blocked(code, message, df07=None):
        diags.append(Diagnostic(code=code, field="b2_market_grade", key=(), message=message))
        return (None, ArtifactStatus.BLOCKED, tuple(diags), df07, tuple(qualities))
    def failed(code, message, df07=None):
        diags.append(Diagnostic(code=code, field="b2_market_grade", key=(), message=message))
        return (None, ArtifactStatus.FAILED, tuple(diags), df07, tuple(qualities))

    if request.contract_version != CONTRACT_VERSION_FROZEN:
        return blocked("M07_CONTRACT_VERSION_REJECTED",
                       f"contract_version 必须显式 {CONTRACT_VERSION_FROZEN}（拒 DRAFT），得 {request.contract_version!r}")
    if request.parameter_version != M07_PARAMETER_VERSION_B2:
        return blocked("M07_B2_PARAMETER_VERSION_REJECTED", "parameter_version 非 B2 全字面常量")
    if request.rule_version != M07_RULE_VERSION:
        return blocked("M07_RULE_VERSION_REJECTED", f"rule_version 非 {M07_RULE_VERSION}")
    if m04_view is None or not m04_view.content_digest or not m04_view.pinned_version_ref:
        return blocked("M07_B2_M04_DIGEST_MISSING", "M04 pinned view 缺 content_digest/ref，拼不出 rank_universe_ref")
    if conflicted_universe:
        return blocked("M07_B2_UNIVERSE_CONFLICT",
                       f"排名宇宙含成员不一致重复根 {sorted(conflicted_universe)}，宇宙不可信")
    batch_id, sha = request.jiuyan_batch_id, request.jiuyan_source_sha256
    if not batch_id or not sha or not re.fullmatch(r"[0-9a-f]{64}", sha):
        return blocked("M07_B2_JIUYAN_BINDING_MISSING", "韭研 batch_id/SHA 缺失或 SHA 非 64 位小写十六进制；不猜批")
    root_members: dict[str, tuple[str, ...]] = {}
    for rid, stocks in m04_view.verified_root_stock_map:
        root_members.setdefault(rid, tuple(sorted(set(stocks))))
    if not root_members:
        return blocked("M07_B2_UNIVERSE_EMPTY", "M04 verified 根为空")
    root_names = dict(m04_view.root_name_map)
    missing_names = sorted(r for r in root_members if not root_names.get(r, "").strip())
    if missing_names:
        return blocked("M07_B2_ROOT_NAME_MISSING", f"verified 根缺根名: {missing_names[:20]}")

    # DF-07
    try:
        if m01_port is not None:
            df07 = m01_port.read_df07_limit_facts(trade_date=request.trade_date, purpose=request.purpose)
        elif bundle.df07_read_exception is not None:
            return failed("M07_UPSTREAM_READ_FAILED", f"DF-07 read failed: {bundle.df07_read_exception}")
        else:
            df07 = bundle.df07_snapshot
    except Exception as exc:
        return failed("M07_UPSTREAM_READ_FAILED", f"DF-07 read raised: {exc}")
    if df07 is None:
        return blocked("M07_B2_DF07_NOT_SUPPLIED", "DF-07 快照未供应")
    diags.extend(getattr(df07, "diagnostics", ()) or ())
    if df07.status == "FAILED":
        return failed("M07_UPSTREAM_READ_FAILED", "DF-07 FAILED", df07)
    if df07.status != "COMPLETE" or not df07.content_hash or df07.trade_date != request.trade_date:
        return blocked("M07_B2_DF07_BLOCKED", f"DF-07 status={df07.status} date={df07.trade_date}", df07)
    qualities.append(SourceQualityEntry("M01.DF07_LIMIT_FACTS", "OK"))
    diags.append(Diagnostic(
        code="M07_B2_DF07_LIMITS", field="b2_market_grade", key=(),
        message=(f"calendar_basis={df07.calendar_basis}; 主板身份未证明 ELSE=UNKNOWN 不放宽; "
                 "无 bar 只称无 bar 进 unknown（与 mf 口径差事前登记）; 87/88/91 未定登记")))

    # 韭研显式批次：committed/日期/batch/SHA/计数全核，CONFLICT_DECLARED_COUNTS 升阻断
    try:
        if m01_port is not None:
            jy = m01_port.read_jiuyan_batch(trade_date=request.trade_date, batch_id=batch_id, purpose=request.purpose)
        elif bundle.jiuyan_read_exception is not None:
            return failed("M07_UPSTREAM_READ_FAILED", f"韭研 read failed: {bundle.jiuyan_read_exception}", df07)
        else:
            jy = bundle.jiuyan_batch_result
    except Exception as exc:
        return failed("M07_UPSTREAM_READ_FAILED", f"韭研 read raised: {exc}", df07)
    if jy is None:
        return blocked("M07_B2_JIUYAN_NOT_SUPPLIED", "韭研批次未供应", df07)
    diags.extend(jy.diagnostics or ())
    if jy.quality == "FAILED":
        return failed("M07_UPSTREAM_READ_FAILED", "韭研 FAILED", df07)
    if any(d.code == "CONFLICT_DECLARED_COUNTS" for d in jy.diagnostics):
        return blocked("CONFLICT_DECLARED_COUNTS", "韭研头计数与行数不符，升为 B2 BLOCKED", df07)
    if len(jy.rows) != 1:
        return blocked("M07_B2_JIUYAN_BATCH_BLOCKED", f"韭研批次行数 {len(jy.rows)} quality={jy.quality}", df07)
    batch = jy.rows[0]
    if (batch.batch_id != batch_id or batch.trade_date != request.trade_date
            or batch.status != "committed" or batch.source_sha256.strip() != sha
            or len(batch.groups) != batch.declared_group_count
            or len(batch.members) != batch.declared_member_count):
        return blocked("M07_B2_JIUYAN_BINDING_MISMATCH",
                       "韭研 committed/日期/batch/SHA/计数绑定不符（jsonb 已失原字节形，不称字节级复算）", df07)
    qualities.append(SourceQualityEntry("M01.JIUYAN_BATCH", "OK"))
    group_names = {g.group_index: g.field_name for g in batch.groups}
    jiuyan_by_code: dict[str, list] = {}
    for m in batch.members:
        if m.stock_code:
            jiuyan_by_code.setdefault(m.stock_code.strip(), []).append(group_names.get(m.group_index))

    # 同花顺：目标=DF-07 LU∪UNKNOWN 非 ST_TRUE code6（归因目标集）
    targets = tuple(sorted(r.code6 for r in df07.rows
                           if r.status in ("LIMIT_UP", "UNKNOWN") and r.is_st is not True))
    try:
        if m01_port is not None:
            ths = m01_port.read_ths_hot_reasons(trade_date=request.trade_date, stock_codes=targets, purpose=request.purpose)
        elif bundle.ths_read_exception is not None:
            return failed("M07_UPSTREAM_READ_FAILED", f"同花顺 read failed: {bundle.ths_read_exception}", df07)
        else:
            ths = bundle.ths_snapshot
    except Exception as exc:
        return failed("M07_UPSTREAM_READ_FAILED", f"同花顺 read raised: {exc}", df07)
    if ths is None:
        return blocked("M07_B2_THS_NOT_SUPPLIED", "同花顺快照未供应", df07)
    diags.extend(getattr(ths, "diagnostics", ()) or ())
    if ths.status == "FAILED":
        return failed("M07_UPSTREAM_READ_FAILED", "同花顺 FAILED", df07)
    if ths.status != "COMPLETE" or not ths.content_hash or ths.trade_date != request.trade_date:
        return blocked("M07_B2_THS_BLOCKED", f"同花顺 status={ths.status}", df07)
    qualities.append(SourceQualityEntry("M01.THS_HOT_REASONS", "OK"))

    catalog_hash = (m04_view.directory_view.catalog.content_hash
                    if m04_view.directory_view is not None else None)
    cache_key = (m04_view.pinned_version_ref, m04_view.content_digest, catalog_hash,
                 df07.content_hash, ths.content_hash, batch_id, sha)
    if cache_key in _B2_UNIVERSE_CACHE:
        return (_B2_UNIVERSE_CACHE[cache_key], ArtifactStatus.COMPLETE,
                tuple(diags), df07, tuple(qualities))
    try:
        records = compute_b2_universe(
            root_members=root_members, root_names=root_names, df07_rows=df07.rows,
            jiuyan_field_names_by_code6={k: tuple(v) for k, v in jiuyan_by_code.items()},
            ths_rows=ths.rows,
            rank_universe_ref=f"{m04_view.pinned_version_ref}@{m04_view.content_digest}",
            df07_content_hash=df07.content_hash, ths_content_hash=ths.content_hash,
            jiuyan_batch_id=batch_id, jiuyan_source_sha256=sha)
    except ValueError as exc:
        code = str(exc).split(":", 1)[0]
        return blocked(code if code.startswith("M07_") else "M07_B2_SUPPLY_BLOCKED", str(exc), df07)
    _B2_UNIVERSE_CACHE[cache_key] = records  # 内容寻址：全域只算一次，键变必重算
    return (records, ArtifactStatus.COMPLETE, tuple(diags), df07, tuple(qualities))


def _compute_k1_from_df07(df07, dedup_stock_ids):
    """K1 由同一 DF-07 快照派生；连板/梯队/大阳线仍受限，不顶替。"""
    bc = ("BREADTH.MAX_STREAK", "BREADTH.STREAK_COUNT", "EQ.STREAK", "EQ.BIG_BULL_AMPLITUDE")
    if df07 is None or df07.status != "COMPLETE":
        return (K1LimitUpEchelonEvidence(ArtifactStatus.BLOCKED, None, None, None, (), None, None,
                                         ("M07_UPSTREAM_M01_BC_UNAVAILABLE",)),
                (Diagnostic(code="M07_UPSTREAM_M01_BC_UNAVAILABLE", field="k1_limit_up_echelon",
                            key=(), message="DF-07 不可信，K1 BLOCKED"),), (*bc, "EQ.LIMIT_UP"))
    facts = {r.stock_id: r for r in df07.rows}
    member = [facts[s] for s in dedup_stock_ids if s in facts]
    known = [r for r in member if r.status in ("LIMIT_UP", "LIMIT_DOWN", "NORMAL")]
    if not known:
        return (K1LimitUpEchelonEvidence(ArtifactStatus.UNKNOWN, None, None, None, (), None, 0,
                                         ("M07_K1_KNOWN_DENOM_ZERO",)), (), bc)
    lu_count = sum(1 for r in known if r.status == "LIMIT_UP")
    with decimal.localcontext(_M07_DECIMAL_CONTEXT):
        ratio = quantize_and_format_decimal(Decimal(lu_count) / Decimal(len(known)))
    return (K1LimitUpEchelonEvidence(
        ArtifactStatus.PARTIAL, lu_count, None, None, (), ratio, len(known),
        ("M07_K1_STREAK_BIG_BULL_BLOCKED",)), (), bc)



def _evaluate_core(
    request: MarketRecognitionRunRequest,
    *,
    bundle: M07PureInputBundle,
    m01_port: M07M01ReadPort | None = None,
    m12_read_port: M07M12ReadPort | None = None,
    workshop_verifier: M07WorkshopCredentialVerifierPort | None = None,
    handover_port: M07M12HandoverPort | None = None,
    verified_caller_principal_id: str | None = None,
    m12_context: ExecutionContext | None = None,
) -> MarketRecognitionRunOutput:
    tsr = request.target_scope_ref
    eff_context = m12_context if m12_context is not None else bundle.m12_context
    eff_principal_id = (
        verified_caller_principal_id
        if verified_caller_principal_id is not None
        else (
            bundle.verified_caller_principal_id
            if bundle.verified_caller_principal_id is not None
            else (
                eff_context.verified_caller_principal.principal_id
                if eff_context is not None
                and eff_context.verified_caller_principal is not None
                else None
            )
        )
    )

    # ------------------------------------------------------------------
    # Stage A - Step 1: Basic request validation & forbidden input guard
    # ------------------------------------------------------------------
    basic_diags = _validate_basic_request_and_forbidden(
        request, forbidden_input_markers=bundle.forbidden_input_markers
    )
    if basic_diags:
        return _build_stage_a_terminal_output(
            request=request,
            artifact_status=ArtifactStatus.BLOCKED,
            calendar_status=ArtifactStatus.NOT_EVALUABLE,
            diagnostics=basic_diags,
            m12_context=eff_context,
            handover_port=handover_port,
            pure_handover_receipt=bundle.handover_receipt,
            pure_handover_exception=bundle.handover_exception,
            semantic_slot=bundle.semantic_evaluation_slot,
        )

    input_qualities: list[SourceQualityEntry] = []
    upstream_pinned_refs: list[str] = []
    direct_stock_ids: tuple[str, ...] | None = None
    active_member_root_ids: tuple[str, ...] = tsr.member_root_ids
    active_rep_root_id: str | None = tsr.representative_root_id
    active_granularity: ScopeGranularity = tsr.scope_granularity

    # ------------------------------------------------------------------
    # Stage A - Step 2: Three-source scope admission
    # ------------------------------------------------------------------
    if tsr.scope_source_kind is ScopeSourceKind.M05_CANDIDATE:
        assert tsr.m05_pinned_version_ref is not None
        m05_view: PinnedM05CandidateSetView | None
        if m12_read_port is not None:
            try:
                m05_view = m12_read_port.read_pinned_m05_candidate_set(
                    pinned_version_ref=tsr.m05_pinned_version_ref,
                    purpose=request.purpose,
                )
            except Exception as exc:
                return _build_a1a_failed_output(
                    (
                        Diagnostic(
                            code="M07_UPSTREAM_READ_FAILED",
                            field="m05_candidate_set",
                            key=(tsr.m05_pinned_version_ref,),
                            message=f"M05 candidate set read raised exception: {exc}",
                        ),
                    )
                )
        else:
            if bundle.m05_read_exception is not None:
                return _build_a1a_failed_output(
                    (
                        Diagnostic(
                            code="M07_UPSTREAM_READ_FAILED",
                            field="m05_candidate_set",
                            key=(tsr.m05_pinned_version_ref,),
                            message=f"M05 candidate set read failed: {bundle.m05_read_exception}",
                        ),
                    )
                )
            m05_view = bundle.m05_candidate_set_view

        if (
            m05_view is None
            or m05_view.read_status is ArtifactStatus.FAILED
            or (
                m05_view.candidate_set is not None
                and m05_view.candidate_set.artifact_status is ArtifactStatus.FAILED
            )
        ):
            return _build_a1a_failed_output(
                (
                    Diagnostic(
                        code="M07_UPSTREAM_READ_FAILED",
                        field="m05_candidate_set",
                        key=(tsr.m05_pinned_version_ref,),
                        message="M05 candidate set read returned FAILED or None",
                    ),
                )
            )

        cs = m05_view.candidate_set
        set_ok = (
            m05_view.read_status is ArtifactStatus.COMPLETE
            and m05_view.save_status is SaveStatus.SAVED
            and m05_view.pinned_version_ref == tsr.m05_pinned_version_ref
            and cs is not None
            and cs.publish_eligibility
            in (
                PublishEligibility.PUBLISHABLE,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            )
            and cs.candidate_set_version == tsr.scope_version
            and cs.trade_date == request.trade_date
            and cs.read_semantics == READ_SEMANTICS_PHASE1A
            and is_valid_aware_datetime(cs.cutoff_at)
            and cs.cutoff_at.astimezone(timezone.utc)
            <= request.cutoff_at.astimezone(timezone.utc)
        )
        if not set_ok:
            return _build_stage_a_terminal_output(
                request=request,
                artifact_status=ArtifactStatus.BLOCKED,
                calendar_status=ArtifactStatus.NOT_EVALUABLE,
                diagnostics=(
                    Diagnostic(
                        code="M07_M05_SET_ADMISSION_DENIED",
                        field="m05_candidate_set",
                        key=(tsr.m05_pinned_version_ref,),
                        message="M05 FixedCandidateSet failed set-level admission gate",
                    ),
                ),
                input_qualities=(
                    SourceQualityEntry(
                        source_id="M05.FIXED_CANDIDATE_SET",
                        source_quality=m05_view.read_status.value,
                    ),
                ),
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
                semantic_slot=bundle.semantic_evaluation_slot,
            )

        assert cs is not None
        matched_cand = None
        for cand in cs.candidates:
            if (
                cand.representative_root_id == tsr.representative_root_id
                and cand.member_root_ids == tsr.member_root_ids
            ):
                matched_cand = cand
                break

        if (
            matched_cand is None
            or matched_cand.identity_classification
            not in (
                IdentityClassification.FIRST_TIME,
                IdentityClassification.HISTORICAL_RESTART,
            )
            or matched_cand.downstream_dispatch_eligibility
            is not DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION
        ):
            return _build_stage_a_terminal_output(
                request=request,
                artifact_status=ArtifactStatus.BLOCKED,
                calendar_status=ArtifactStatus.NOT_EVALUABLE,
                diagnostics=(
                    Diagnostic(
                        code="M07_M05_CANDIDATE_ADMISSION_DENIED",
                        field="m05_candidate",
                        key=(str(tsr.representative_root_id),),
                        message="M05 CandidateCluster failed candidate-level admission gate",
                    ),
                ),
                input_qualities=(
                    SourceQualityEntry(
                        source_id="M05.FIXED_CANDIDATE_SET",
                        source_quality="OK",
                    ),
                ),
                upstream_pinned_refs=(tsr.m05_pinned_version_ref,),
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
                semantic_slot=bundle.semantic_evaluation_slot,
            )

        upstream_pinned_refs.append(tsr.m05_pinned_version_ref)
        if request.jiuyan_batch_id and request.jiuyan_source_sha256:
            upstream_pinned_refs.append(
                f"m01:jiuyan:{request.jiuyan_batch_id}:{request.jiuyan_source_sha256}")
        input_qualities.append(
            SourceQualityEntry(source_id="M05.FIXED_CANDIDATE_SET", source_quality="OK")
        )

    elif tsr.scope_source_kind is ScopeSourceKind.M12_LIVE_EXISTING:
        assert tsr.mainline_id is not None and tsr.live_snapshot_version is not None
        snap: Any
        if m12_read_port is not None:
            try:
                snap = m12_read_port.read_live_existing_scope_snapshot(
                    snapshot_version=tsr.live_snapshot_version,
                    trade_date=request.trade_date,
                    mainline_id=tsr.mainline_id,
                    purpose=request.purpose,
                )
            except Exception as exc:
                return _build_a1a_failed_output(
                    (
                        Diagnostic(
                            code="M07_UPSTREAM_READ_FAILED",
                            field="live_existing_scope_snapshot",
                            key=(tsr.live_snapshot_version, tsr.mainline_id),
                            message=f"M12 LIVE_SCOPE read raised exception: {exc}",
                        ),
                    )
                )
        else:
            if bundle.live_scope_read_exception is not None:
                return _build_a1a_failed_output(
                    (
                        Diagnostic(
                            code="M07_UPSTREAM_READ_FAILED",
                            field="live_existing_scope_snapshot",
                            key=(tsr.live_snapshot_version, tsr.mainline_id),
                            message=f"M12 LIVE_SCOPE read failed: {bundle.live_scope_read_exception}",
                        ),
                    )
                )
            snap = bundle.live_scope_snapshot_view

        if snap is None:
            return _build_a1a_failed_output(
                (
                    Diagnostic(
                        code="M07_UPSTREAM_READ_FAILED",
                        field="live_existing_scope_snapshot",
                        key=(tsr.live_snapshot_version, tsr.mainline_id),
                        message="M12 LIVE_SCOPE read returned None",
                    ),
                )
            )

        raw_rs = getattr(snap, "read_status", None)
        snap_diags = tuple(getattr(snap, "diagnostics", ()) or ())

        # Exhaustive 6-state + out-of-range runtime guard (Contract §3.1(2) path 2 / F-03)
        if raw_rs is LiveScopeReadStatus.FAILED:
            return _build_a1a_failed_output(
                (
                    *snap_diags,
                    Diagnostic(
                        code="M07_UPSTREAM_READ_FAILED",
                        field="live_existing_scope_snapshot",
                        key=(tsr.live_snapshot_version, tsr.mainline_id),
                        message="M12 RS-05 LIVE_SCOPE returned FAILED",
                    ),
                )
            )

        if not isinstance(raw_rs, LiveScopeReadStatus):
            # Rejects ArtifactStatus.PARTIAL, ArtifactStatus.NOT_EVALUABLE, raw strings, or any out-of-range value
            return _build_stage_a_terminal_output(
                request=request,
                artifact_status=ArtifactStatus.BLOCKED,
                calendar_status=ArtifactStatus.NOT_EVALUABLE,
                diagnostics=(
                    *snap_diags,
                    Diagnostic(
                        code="M07_LIVE_SCOPE_ILLEGAL_READ_STATUS",
                        field="live_existing_scope_snapshot.read_status",
                        key=(repr(raw_rs),),
                        message="M12 RS-05 LIVE_SCOPE returned illegal read_status outside closed 4-state set",
                    ),
                ),
                input_qualities=(
                    SourceQualityEntry(
                        source_id="M12.LIVE_SCOPE",
                        source_quality="BLOCKED",
                    ),
                ),
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
                semantic_slot=bundle.semantic_evaluation_slot,
            )

        if raw_rs is LiveScopeReadStatus.BLOCKED:
            return _build_stage_a_terminal_output(
                request=request,
                artifact_status=ArtifactStatus.BLOCKED,
                calendar_status=ArtifactStatus.NOT_EVALUABLE,
                diagnostics=(
                    *snap_diags,
                    Diagnostic(
                        code="M07_LIVE_SCOPE_ADMISSION_DENIED",
                        field="live_existing_scope_snapshot",
                        key=(tsr.live_snapshot_version, tsr.mainline_id),
                        message="M12 RS-05 LIVE_SCOPE returned BLOCKED",
                    ),
                ),
                input_qualities=(
                    SourceQualityEntry(
                        source_id="M12.LIVE_SCOPE",
                        source_quality="BLOCKED",
                    ),
                ),
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
                semantic_slot=bundle.semantic_evaluation_slot,
            )

        if raw_rs is LiveScopeReadStatus.UNKNOWN:
            # Verify envelope consistency before classifying S4a (has_internal_scope_conflict=False)
            env_ok = (
                snap.echoed_snapshot_version == tsr.live_snapshot_version
                and snap.trade_date == request.trade_date
                and snap.read_semantics == READ_SEMANTICS_PHASE1A
                and snap.mainline_id == tsr.mainline_id
                and snap.is_verified_legal_empty is None
                and (
                    snap.cutoff_at is None
                    or (
                        is_valid_aware_datetime(snap.cutoff_at)
                        and snap.cutoff_at.astimezone(timezone.utc)
                        <= request.cutoff_at.astimezone(timezone.utc)
                    )
                )
            )
            if not env_ok:
                return _build_stage_a_terminal_output(
                    request=request,
                    artifact_status=ArtifactStatus.BLOCKED,
                    calendar_status=ArtifactStatus.NOT_EVALUABLE,
                    diagnostics=(
                        *snap_diags,
                        Diagnostic(
                            code="M07_LIVE_SCOPE_ADMISSION_DENIED",
                            field="live_existing_scope_snapshot",
                            key=(tsr.live_snapshot_version, tsr.mainline_id),
                            message="M12 RS-05 LIVE_SCOPE UNKNOWN snapshot failed envelope consistency check",
                        ),
                    ),
                    input_qualities=(
                        SourceQualityEntry(
                            source_id="M12.LIVE_SCOPE",
                            source_quality="BLOCKED",
                        ),
                    ),
                    m12_context=eff_context,
                    handover_port=handover_port,
                    pure_handover_receipt=bundle.handover_receipt,
                    pure_handover_exception=bundle.handover_exception,
                    semantic_slot=bundle.semantic_evaluation_slot,
                )
            # Short-circuit to Stage B S4a (coverage unknown, zero market reads, has_internal_scope_conflict=False)
            upstream_pinned_refs.append(tsr.live_snapshot_version)
            sv = derive_m07_natural_version_key(
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                contract_version=request.contract_version,
                rule_version=request.rule_version,
                parameter_version=request.parameter_version,
                scope_source_kind=tsr.scope_source_kind,
                scope_id=tsr.scope_id,
                scope_version=tsr.scope_version,
                representative_root_id=tsr.representative_root_id,
                member_root_ids=tsr.member_root_ids,
                explicit_stock_ids=None,
                upstream_pinned_refs=upstream_pinned_refs,
            )
            resolved = ResolvedScopeSnapshot(
                scope_id=tsr.scope_id,
                scope_version=tsr.scope_version,
                scope_granularity=tsr.scope_granularity,
                representative_root_id=tsr.representative_root_id,
                member_root_ids=tsr.member_root_ids,
                root_resolution_statuses=tuple(
                    RootResolutionEntry(
                        root_id=r,
                        resolution_status=RootResolutionStatus.UNRESOLVED,
                        stock_count=None,
                    )
                    for r in sorted(set(tsr.member_root_ids))
                ),
                deduplicated_stock_ids=(),
                scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
                total_dedup_stock_count=None,
                valid_fact_stock_count=None,
                member_coverage_ratio=None,
                theta_cov_applied=THETA_COV_LO_HI_SENTINEL,
            )
            ev_bundle = _build_unknown_evidence_bundle(
                study_version=sv,
                reason_code="M07_LIVE_SCOPE_COVERAGE_UNKNOWN",
            )
            result = _finalize_result(
                request=request,
                study_version=sv,
                member_root_ids=tsr.member_root_ids,
                representative_root_id=tsr.representative_root_id,
                resolved_scope=resolved,
                scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
                has_internal_scope_conflict=False,
                effective_market_state=EffectiveMarketState.UNKNOWN,
                artifact_status=ArtifactStatus.UNKNOWN,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                evidence_bundle=ev_bundle,
                local_representative_diagnostics=None,
                calendar_status=ArtifactStatus.NOT_EVALUABLE,
                input_qualities=(
                    SourceQualityEntry(
                        source_id="M12.LIVE_SCOPE",
                        source_quality="UNKNOWN",
                    ),
                ),
                missing_or_conflict_keys=(f"live_scope:{tsr.mainline_id}:UNKNOWN",),
                conflict_evidence_codes=(),
                m01_bc_blocked_indicators=(),
                thresholds_frozen=False,
                upstream_pinned_refs=upstream_pinned_refs,
                diagnostics=(
                    *snap_diags,
                    Diagnostic(
                        code="M07_LIVE_SCOPE_COVERAGE_UNKNOWN",
                        field="scope_coverage_state",
                        key=(tsr.live_snapshot_version, tsr.mainline_id),
                        message="M12 RS-05 LIVE_SCOPE returned UNKNOWN (ST3); fail-closed S4a with has_internal_scope_conflict=False",
                    ),
                ),
                semantic_slot=bundle.semantic_evaluation_slot,
            )
            return _perform_handover(
                result=result,
                request=request,
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
            )

        # Sole normal admission guard: read_status is LiveScopeReadStatus.COMPLETE
        assert raw_rs is LiveScopeReadStatus.COMPLETE
        complete_bind_ok = (
            snap.echoed_snapshot_version == tsr.live_snapshot_version
            and snap.trade_date == request.trade_date
            and snap.read_semantics == READ_SEMANTICS_PHASE1A
            and is_valid_aware_datetime(snap.cutoff_at)
            and snap.cutoff_at.astimezone(timezone.utc)
            <= request.cutoff_at.astimezone(timezone.utc)
            and snap.mainline_id == tsr.mainline_id
            and snap.scope_version == tsr.scope_version
            and isinstance(snap.is_verified_legal_empty, bool)
        )
        if not complete_bind_ok:
            return _build_stage_a_terminal_output(
                request=request,
                artifact_status=ArtifactStatus.BLOCKED,
                calendar_status=ArtifactStatus.NOT_EVALUABLE,
                diagnostics=(
                    *snap_diags,
                    Diagnostic(
                        code="M07_LIVE_SCOPE_ADMISSION_DENIED",
                        field="live_existing_scope_snapshot",
                        key=(tsr.live_snapshot_version, tsr.mainline_id),
                        message="M12 RS-05 LIVE_SCOPE COMPLETE snapshot failed full binding or is_verified_legal_empty check",
                    ),
                ),
                input_qualities=(
                    SourceQualityEntry(source_id="M12.LIVE_SCOPE", source_quality="BLOCKED"),
                ),
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
                semantic_slot=bundle.semantic_evaluation_slot,
            )

        if snap.is_verified_legal_empty is True:
            if (snap.pinned_member_stock_ids and len(snap.pinned_member_stock_ids) > 0) or (
                snap.member_root_ids and len(snap.member_root_ids) > 0
            ):
                return _build_stage_a_terminal_output(
                    request=request,
                    artifact_status=ArtifactStatus.BLOCKED,
                    calendar_status=ArtifactStatus.NOT_EVALUABLE,
                    diagnostics=(
                        Diagnostic(
                            code="M07_LIVE_SCOPE_ADMISSION_DENIED",
                            field="live_existing_scope_snapshot.is_verified_legal_empty",
                            key=(tsr.live_snapshot_version, tsr.mainline_id),
                            message="Contradictory LIVE_SCOPE snapshot: is_verified_legal_empty=True with non-empty members",
                        ),
                    ),
                    input_qualities=(
                        SourceQualityEntry(source_id="M12.LIVE_SCOPE", source_quality="BLOCKED"),
                    ),
                    m12_context=eff_context,
                    handover_port=handover_port,
                    pure_handover_receipt=bundle.handover_receipt,
                    pure_handover_exception=bundle.handover_exception,
                    semantic_slot=bundle.semantic_evaluation_slot,
                )
            return _build_stage_a_terminal_output(
                request=request,
                artifact_status=ArtifactStatus.NOT_EVALUABLE,
                calendar_status=ArtifactStatus.NOT_EVALUABLE,
                diagnostics=(
                    Diagnostic(
                        code="M07_EMPTY_VERIFIED_SCOPE",
                        field="target_scope_ref",
                        key=(tsr.live_snapshot_version, tsr.mainline_id),
                        message="Verified legal empty LIVE_SCOPE (0 members)",
                    ),
                ),
                input_qualities=(
                    SourceQualityEntry(source_id="M12.LIVE_SCOPE", source_quality="OK"),
                ),
                upstream_pinned_refs=(tsr.live_snapshot_version,),
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
                semantic_slot=bundle.semantic_evaluation_slot,
            )

        # Non-empty normal path guard: read_status == COMPLETE and is_verified_legal_empty is False
        has_valid_pinned_stocks = (
            snap.pinned_member_stock_ids is not None
            and len(snap.pinned_member_stock_ids) > 0
            and all(is_valid_stock_code(s) for s in snap.pinned_member_stock_ids)
            and tuple(sorted(set(snap.pinned_member_stock_ids)))
            == snap.pinned_member_stock_ids
        )
        has_valid_roots = (
            len(snap.member_root_ids) > 0
            and is_non_empty_str(snap.representative_root_id)
            and tuple(sorted(set(snap.member_root_ids))) == snap.member_root_ids
            and snap.representative_root_id in snap.member_root_ids
        )
        if not has_valid_pinned_stocks and not has_valid_roots:
            return _build_stage_a_terminal_output(
                request=request,
                artifact_status=ArtifactStatus.BLOCKED,
                calendar_status=ArtifactStatus.NOT_EVALUABLE,
                diagnostics=(
                    Diagnostic(
                        code="M07_LIVE_SCOPE_ADMISSION_DENIED",
                        field="live_existing_scope_snapshot",
                        key=(tsr.live_snapshot_version, tsr.mainline_id),
                        message="Non-empty COMPLETE LIVE_SCOPE snapshot missing valid pinned_member_stock_ids or member_root_ids",
                    ),
                ),
                input_qualities=(
                    SourceQualityEntry(source_id="M12.LIVE_SCOPE", source_quality="BLOCKED"),
                ),
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
                semantic_slot=bundle.semantic_evaluation_slot,
            )

        upstream_pinned_refs.append(tsr.live_snapshot_version)
        input_qualities.append(
            SourceQualityEntry(source_id="M12.LIVE_SCOPE", source_quality="OK")
        )
        if snap.scope_granularity is not None:
            active_granularity = snap.scope_granularity
        if has_valid_pinned_stocks:
            assert snap.pinned_member_stock_ids is not None
            direct_stock_ids = snap.pinned_member_stock_ids
        if has_valid_roots:
            active_member_root_ids = snap.member_root_ids
            active_rep_root_id = snap.representative_root_id

    elif tsr.scope_source_kind is ScopeSourceKind.WORKSHOP_EXPLICIT:
        # Trusted credential verification MUST execute BEFORE A3 empty-basket check
        cred_ok, cred_diag = _verify_workshop_credential_guard(
            request=request,
            verified_caller_principal_id=eff_principal_id,
            verifier=workshop_verifier,
            precomputed_result=bundle.workshop_credential_result,
            verifier_available=(
                workshop_verifier is not None or bundle.workshop_verifier_available
            ),
            verifier_exception=bundle.workshop_credential_exception,
        )
        if not cred_ok:
            assert cred_diag is not None
            return _build_stage_a_terminal_output(
                request=request,
                artifact_status=ArtifactStatus.BLOCKED,
                calendar_status=ArtifactStatus.NOT_EVALUABLE,
                diagnostics=(cred_diag,),
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
                semantic_slot=bundle.semantic_evaluation_slot,
            )

        if tsr.scope_granularity is ScopeGranularity.EXPLICIT_STOCK_BASKET:
            assert tsr.explicit_stock_ids is not None
            if len(tsr.explicit_stock_ids) == 0:
                return _build_stage_a_terminal_output(
                    request=request,
                    artifact_status=ArtifactStatus.NOT_EVALUABLE,
                    calendar_status=ArtifactStatus.NOT_EVALUABLE,
                    diagnostics=(
                        Diagnostic(
                            code="M07_EMPTY_VERIFIED_SCOPE",
                            field="target_scope_ref.explicit_stock_ids",
                            key=(),
                            message="Verified legal empty explicit stock basket (0 stocks)",
                        ),
                    ),
                    m12_context=eff_context,
                    handover_port=handover_port,
                    pure_handover_receipt=bundle.handover_receipt,
                    pure_handover_exception=bundle.handover_exception,
                    semantic_slot=bundle.semantic_evaluation_slot,
                )
            direct_stock_ids = tsr.explicit_stock_ids

    # ------------------------------------------------------------------
    # Stage A - Step 3: Exchange Calendar Admission (§3.1(3))
    # ------------------------------------------------------------------
    cal_res: ReadResult[CalendarRow] | None
    if m01_port is not None:
        try:
            cal_res = m01_port.read_calendar(
                exchange=request.calendar_exchange,
                start_date=request.trade_date,
                end_date=request.trade_date,
                purpose=request.purpose,
            )
        except Exception as exc:
            return _build_a1a_failed_output(
                (
                    Diagnostic(
                        code="M07_UPSTREAM_READ_FAILED",
                        field="calendar",
                        key=(request.calendar_exchange, request.trade_date.isoformat()),
                        message=f"M01 calendar read raised exception: {exc}",
                    ),
                )
            )
    else:
        if bundle.calendar_read_exception is not None:
            return _build_a1a_failed_output(
                (
                    Diagnostic(
                        code="M07_UPSTREAM_READ_FAILED",
                        field="calendar",
                        key=(request.calendar_exchange, request.trade_date.isoformat()),
                        message=f"M01 calendar read failed: {bundle.calendar_read_exception}",
                    ),
                )
            )
        cal_res = bundle.calendar_result

    if cal_res is None or cal_res.quality == "FAILED":
        return _build_a1a_failed_output(
            (
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="calendar",
                    key=(request.calendar_exchange, request.trade_date.isoformat()),
                    message="M01 calendar read returned FAILED or None",
                ),
            )
        )

    if cal_res.quality == "BLOCKED":
        return _build_stage_a_terminal_output(
            request=request,
            artifact_status=ArtifactStatus.BLOCKED,
            calendar_status=ArtifactStatus.BLOCKED,
            diagnostics=(
                Diagnostic(
                    code="M07_CALENDAR_PERMISSION_BLOCKED",
                    field="calendar",
                    key=(request.calendar_exchange, request.trade_date.isoformat()),
                    message=f"Exchange {request.calendar_exchange} calendar blocked by M01 permission gate",
                ),
            ),
            input_qualities=(
                *input_qualities,
                SourceQualityEntry(source_id="M01.CALENDAR", source_quality="BLOCKED"),
            ),
            upstream_pinned_refs=upstream_pinned_refs,
            m12_context=eff_context,
            handover_port=handover_port,
            pure_handover_receipt=bundle.handover_receipt,
            pure_handover_exception=bundle.handover_exception,
            semantic_slot=bundle.semantic_evaluation_slot,
        )

    matching_cal_rows = [
        r
        for r in cal_res.rows
        if r.exchange == request.calendar_exchange and r.trade_date == request.trade_date
    ]
    # Duplicate calendar rows -> Stage B S4b short-circuit (has_internal_scope_conflict=True)
    if len(matching_cal_rows) > 1:
        input_qualities.append(
            SourceQualityEntry(source_id="M01.CALENDAR", source_quality="UNKNOWN")
        )
        sv = derive_m07_natural_version_key(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            contract_version=request.contract_version,
            rule_version=request.rule_version,
            parameter_version=request.parameter_version,
            scope_source_kind=tsr.scope_source_kind,
            scope_id=tsr.scope_id,
            scope_version=tsr.scope_version,
            representative_root_id=active_rep_root_id,
            member_root_ids=active_member_root_ids,
            explicit_stock_ids=tsr.explicit_stock_ids,
            upstream_pinned_refs=upstream_pinned_refs,
        )
        resolved = ResolvedScopeSnapshot(
            scope_id=tsr.scope_id,
            scope_version=tsr.scope_version,
            scope_granularity=active_granularity,
            representative_root_id=active_rep_root_id,
            member_root_ids=active_member_root_ids,
            root_resolution_statuses=(),
            deduplicated_stock_ids=(),
            scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
            total_dedup_stock_count=None,
            valid_fact_stock_count=None,
            member_coverage_ratio=None,
            theta_cov_applied=THETA_COV_LO_HI_SENTINEL,
        )
        result = _finalize_result(
            request=request,
            study_version=sv,
            member_root_ids=active_member_root_ids,
            representative_root_id=active_rep_root_id,
            resolved_scope=resolved,
            scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
            has_internal_scope_conflict=True,
            effective_market_state=EffectiveMarketState.UNKNOWN,
            artifact_status=ArtifactStatus.UNKNOWN,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            evidence_bundle=_build_unknown_evidence_bundle(
                study_version=sv,
                reason_code="M07_CALENDAR_KEY_CONFLICT",
            ),
            local_representative_diagnostics=None,
            calendar_status=ArtifactStatus.UNKNOWN,
            input_qualities=input_qualities,
            missing_or_conflict_keys=(
                f"calendar:{request.calendar_exchange}:{request.trade_date.isoformat()}:CONFLICT",
            ),
            conflict_evidence_codes=("M07_CONFLICT_CALENDAR_KEY",),
            m01_bc_blocked_indicators=(),
            thresholds_frozen=False,
            upstream_pinned_refs=upstream_pinned_refs,
            diagnostics=(
                Diagnostic(
                    code="M07_CALENDAR_KEY_CONFLICT",
                    field="calendar",
                    key=(request.calendar_exchange, request.trade_date.isoformat()),
                    message="Duplicate conflicting calendar rows for same exchange and trade_date",
                ),
            ),
            semantic_slot=bundle.semantic_evaluation_slot,
        )
        return _perform_handover(
            result=result,
            request=request,
            m12_context=eff_context,
            handover_port=handover_port,
            pure_handover_receipt=bundle.handover_receipt,
            pure_handover_exception=bundle.handover_exception,
        )

    # Unverified calendar (UNKNOWN / PARTIAL / 0 rows, no key conflict) -> Stage B S4a short-circuit
    if cal_res.quality in ("UNKNOWN", "PARTIAL") or len(matching_cal_rows) == 0:
        input_qualities.append(
            SourceQualityEntry(source_id="M01.CALENDAR", source_quality=cal_res.quality)
        )
        sv = derive_m07_natural_version_key(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            contract_version=request.contract_version,
            rule_version=request.rule_version,
            parameter_version=request.parameter_version,
            scope_source_kind=tsr.scope_source_kind,
            scope_id=tsr.scope_id,
            scope_version=tsr.scope_version,
            representative_root_id=active_rep_root_id,
            member_root_ids=active_member_root_ids,
            explicit_stock_ids=tsr.explicit_stock_ids,
            upstream_pinned_refs=upstream_pinned_refs,
        )
        resolved = ResolvedScopeSnapshot(
            scope_id=tsr.scope_id,
            scope_version=tsr.scope_version,
            scope_granularity=active_granularity,
            representative_root_id=active_rep_root_id,
            member_root_ids=active_member_root_ids,
            root_resolution_statuses=(),
            deduplicated_stock_ids=(),
            scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
            total_dedup_stock_count=None,
            valid_fact_stock_count=None,
            member_coverage_ratio=None,
            theta_cov_applied=THETA_COV_LO_HI_SENTINEL,
        )
        result = _finalize_result(
            request=request,
            study_version=sv,
            member_root_ids=active_member_root_ids,
            representative_root_id=active_rep_root_id,
            resolved_scope=resolved,
            scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
            has_internal_scope_conflict=False,
            effective_market_state=EffectiveMarketState.UNKNOWN,
            artifact_status=ArtifactStatus.UNKNOWN,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            evidence_bundle=_build_unknown_evidence_bundle(
                study_version=sv,
                reason_code="M07_CALENDAR_UNVERIFIED",
            ),
            local_representative_diagnostics=None,
            calendar_status=ArtifactStatus.UNKNOWN,
            input_qualities=input_qualities,
            missing_or_conflict_keys=(
                f"calendar:{request.calendar_exchange}:{request.trade_date.isoformat()}:UNVERIFIED",
            ),
            conflict_evidence_codes=(),
            m01_bc_blocked_indicators=(),
            thresholds_frozen=False,
            upstream_pinned_refs=upstream_pinned_refs,
            diagnostics=(
                Diagnostic(
                    code="M07_CALENDAR_UNVERIFIED",
                    field="calendar",
                    key=(request.calendar_exchange, request.trade_date.isoformat()),
                    message="Calendar unverified (UNKNOWN/PARTIAL/0 rows); fail-closed S4a with has_internal_scope_conflict=False",
                ),
            ),
            semantic_slot=bundle.semantic_evaluation_slot,
        )
        return _perform_handover(
            result=result,
            request=request,
            m12_context=eff_context,
            handover_port=handover_port,
            pure_handover_receipt=bundle.handover_receipt,
            pure_handover_exception=bundle.handover_exception,
        )

    cal_row = matching_cal_rows[0]
    if cal_row.is_open is False:
        return _build_stage_a_terminal_output(
            request=request,
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            calendar_status=ArtifactStatus.COMPLETE,
            diagnostics=(
                Diagnostic(
                    code="M07_MARKET_CLOSED",
                    field="calendar",
                    key=(request.calendar_exchange, request.trade_date.isoformat()),
                    message=f"Market closed on {request.trade_date.isoformat()} for {request.calendar_exchange}",
                ),
            ),
            input_qualities=(
                *input_qualities,
                SourceQualityEntry(source_id="M01.CALENDAR", source_quality="OK"),
            ),
            upstream_pinned_refs=upstream_pinned_refs,
            m12_context=eff_context,
            handover_port=handover_port,
            pure_handover_receipt=bundle.handover_receipt,
            pure_handover_exception=bundle.handover_exception,
            semantic_slot=bundle.semantic_evaluation_slot,
        )

    input_qualities.append(
        SourceQualityEntry(source_id="M01.CALENDAR", source_quality="OK")
    )

    # ------------------------------------------------------------------
    # Stage B - C2: Scope Resolution & Cross-Root Deduplicated Union (§3.2)
    # ------------------------------------------------------------------
    root_resolution_entries: list[RootResolutionEntry] = []
    conflict_codes: list[str] = [
        c
        for c in bundle.explicit_conflict_evidence_codes
        if c in VERIFIABLE_SCOPE_CONFLICT_EVIDENCE_CODES
    ]
    missing_or_conflict_keys: list[str] = []
    root_stock_map: dict[str, tuple[str, ...]] = {}
    bound_m04_view: PinnedM04OfficialScopeView | None = None
    conflicted_universe: set[str] = set()

    if direct_stock_ids is not None:
        dedup_stock_ids = tuple(sorted(set(direct_stock_ids)))
    else:
        # Must resolve official L1 roots via M04 OfficialRootFundingScope (never Layer 1 Manifest)
        m04_view: PinnedM04OfficialScopeView | None = None
        if request.m04_official_scope_pinned_ref is not None:
            if m12_read_port is not None:
                try:
                    m04_view = m12_read_port.read_pinned_m04_official_root_scope(
                        pinned_version_ref=request.m04_official_scope_pinned_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    return _build_a1a_failed_output(
                        (
                            Diagnostic(
                                code="M07_UPSTREAM_READ_FAILED",
                                field="m04_official_scope",
                                key=(request.m04_official_scope_pinned_ref,),
                                message=f"M04 OfficialRootFundingScope read raised exception: {exc}",
                            ),
                        )
                    )
            else:
                if bundle.m04_read_exception is not None:
                    return _build_a1a_failed_output(
                        (
                            Diagnostic(
                                code="M07_UPSTREAM_READ_FAILED",
                                field="m04_official_scope",
                                key=(request.m04_official_scope_pinned_ref,),
                                message=f"M04 OfficialRootFundingScope read failed: {bundle.m04_read_exception}",
                            ),
                        )
                    )
                m04_view = bundle.m04_official_scope_view

            if (
                m04_view is None
                or m04_view.read_status is ArtifactStatus.FAILED
                or m04_view.artifact_status is ArtifactStatus.FAILED
            ):
                return _build_a1a_failed_output(
                    (
                        Diagnostic(
                            code="M07_UPSTREAM_READ_FAILED",
                            field="m04_official_scope",
                            key=(request.m04_official_scope_pinned_ref,),
                            message="M04 OfficialRootFundingScope read returned FAILED or None",
                        ),
                    )
                )

            if m04_view.artifact_kind != "OFFICIAL_ROOT_FUNDING_SCOPE":
                return _build_stage_a_terminal_output(
                    request=request,
                    artifact_status=ArtifactStatus.BLOCKED,
                    calendar_status=ArtifactStatus.COMPLETE,
                    diagnostics=(
                        Diagnostic(
                            code="M07_FORBIDDEN_M04_MANIFEST_AS_ROOT",
                            field="m04_official_scope",
                            key=(str(m04_view.artifact_kind),),
                            message="Layer-1 SubjectMembershipCoverageManifest or non-OFFICIAL_ROOT_FUNDING_SCOPE cannot substitute official L1 root scope",
                        ),
                    ),
                    input_qualities=input_qualities,
                    upstream_pinned_refs=upstream_pinned_refs,
                    m12_context=eff_context,
                    handover_port=handover_port,
                    pure_handover_receipt=bundle.handover_receipt,
                    pure_handover_exception=bundle.handover_exception,
                    semantic_slot=bundle.semantic_evaluation_slot,
                )

            m04_bind_ok = (
                m04_view.read_status is ArtifactStatus.COMPLETE
                and m04_view.save_status is SaveStatus.SAVED
                and m04_view.pinned_version_ref == request.m04_official_scope_pinned_ref
                and m04_view.trade_date == request.trade_date
                and m04_view.read_semantics == READ_SEMANTICS_PHASE1A
                and is_valid_aware_datetime(m04_view.cutoff_at)
                and m04_view.cutoff_at.astimezone(timezone.utc)
                <= request.cutoff_at.astimezone(timezone.utc)
            )
            if not m04_bind_ok:
                return _build_stage_a_terminal_output(
                    request=request,
                    artifact_status=ArtifactStatus.BLOCKED,
                    calendar_status=ArtifactStatus.COMPLETE,
                    diagnostics=(
                        Diagnostic(
                            code="M07_INVALID_REQUEST_CONTEXT",
                            field="m04_official_scope",
                            key=(request.m04_official_scope_pinned_ref,),
                            message="Pinned M04 OfficialRootFundingScope failed version/date/cutoff/save binding check",
                        ),
                    ),
                    input_qualities=input_qualities,
                    upstream_pinned_refs=upstream_pinned_refs,
                    m12_context=eff_context,
                    handover_port=handover_port,
                    pure_handover_receipt=bundle.handover_receipt,
                    pure_handover_exception=bundle.handover_exception,
                    semantic_slot=bundle.semantic_evaluation_slot,
                )

            upstream_pinned_refs.append(request.m04_official_scope_pinned_ref)
            bound_m04_view = m04_view
            # Detect duplicate conflicting root entries in verified_root_stock_map
            seen_roots: dict[str, tuple[str, ...]] = {}
            conflicted_roots: set[str] = set(m04_view.conflicted_root_ids)
            for rid, stocks in m04_view.verified_root_stock_map:
                canon = tuple(sorted(set(stocks)))
                if rid in seen_roots and seen_roots[rid] != canon:
                    conflicted_roots.add(rid)
                else:
                    seen_roots[rid] = canon
            conflicted_universe = set(conflicted_roots)

            resolved_count = 0
            for rid in sorted(set(active_member_root_ids)):
                if rid in conflicted_roots:
                    root_resolution_entries.append(
                        RootResolutionEntry(
                            root_id=rid,
                            resolution_status=RootResolutionStatus.CONFLICTED,
                            stock_count=None,
                        )
                    )
                    conflict_codes.append("M07_CONFLICT_MEMBER_RELATION")
                    missing_or_conflict_keys.append(f"root:{rid}:CONFLICTED")
                elif rid in seen_roots:
                    root_stock_map[rid] = seen_roots[rid]
                    root_resolution_entries.append(
                        RootResolutionEntry(
                            root_id=rid,
                            resolution_status=RootResolutionStatus.RESOLVED,
                            stock_count=len(seen_roots[rid]),
                        )
                    )
                    resolved_count += 1
                else:
                    root_resolution_entries.append(
                        RootResolutionEntry(
                            root_id=rid,
                            resolution_status=RootResolutionStatus.UNRESOLVED,
                            stock_count=None,
                        )
                    )
                    missing_or_conflict_keys.append(f"root:{rid}:UNRESOLVED")

            if resolved_count == len(set(active_member_root_ids)):  # 只看候选根；宇宙冲突另层 B2 BLOCKED
                m04_q = "OK"
            elif resolved_count > 0:
                m04_q = "PARTIAL"
            else:
                m04_q = "UNKNOWN"
            input_qualities.append(
                SourceQualityEntry(
                    source_id="M04.OFFICIAL_ROOT_SCOPE",
                    source_quality=m04_q,
                )
            )
        else:
            # No M04 ref provided for root-based scope -> all roots UNRESOLVED (S4a)
            for rid in sorted(set(active_member_root_ids)):
                root_resolution_entries.append(
                    RootResolutionEntry(
                        root_id=rid,
                        resolution_status=RootResolutionStatus.UNRESOLVED,
                        stock_count=None,
                    )
                )
                missing_or_conflict_keys.append(f"root:{rid}:UNRESOLVED")
            input_qualities.append(
                SourceQualityEntry(
                    source_id="M04.OFFICIAL_ROOT_SCOPE",
                    source_quality="UNKNOWN",
                )
            )

        # Evaluate root resolution outcome
        if conflict_codes:
            sv = derive_m07_natural_version_key(
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                contract_version=request.contract_version,
                rule_version=request.rule_version,
                parameter_version=request.parameter_version,
                scope_source_kind=tsr.scope_source_kind,
                scope_id=tsr.scope_id,
                scope_version=tsr.scope_version,
                representative_root_id=active_rep_root_id,
                member_root_ids=active_member_root_ids,
                explicit_stock_ids=None,
                upstream_pinned_refs=upstream_pinned_refs,
            )
            resolved = ResolvedScopeSnapshot(
                scope_id=tsr.scope_id,
                scope_version=tsr.scope_version,
                scope_granularity=active_granularity,
                representative_root_id=active_rep_root_id,
                member_root_ids=active_member_root_ids,
                root_resolution_statuses=tuple(root_resolution_entries),
                deduplicated_stock_ids=(),
                scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
                total_dedup_stock_count=None,
                valid_fact_stock_count=None,
                member_coverage_ratio=None,
                theta_cov_applied=THETA_COV_LO_HI_SENTINEL,
            )
            result = _finalize_result(
                request=request,
                study_version=sv,
                member_root_ids=active_member_root_ids,
                representative_root_id=active_rep_root_id,
                resolved_scope=resolved,
                scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
                has_internal_scope_conflict=True,
                effective_market_state=EffectiveMarketState.UNKNOWN,
                artifact_status=ArtifactStatus.UNKNOWN,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                evidence_bundle=_build_unknown_evidence_bundle(
                    study_version=sv,
                    reason_code="M07_SCOPE_INTERNAL_CONFLICT",
                ),
                local_representative_diagnostics=None,
                calendar_status=ArtifactStatus.COMPLETE,
                input_qualities=input_qualities,
                missing_or_conflict_keys=missing_or_conflict_keys,
                conflict_evidence_codes=conflict_codes,
                m01_bc_blocked_indicators=(),
                thresholds_frozen=False,
                upstream_pinned_refs=upstream_pinned_refs,
                diagnostics=(
                    Diagnostic(
                        code="M07_SCOPE_INTERNAL_CONFLICT",
                        field="scope_coverage_state",
                        key=active_member_root_ids,
                        message="Verifiable internal scope conflict detected during root resolution",
                    ),
                ),
                semantic_slot=bundle.semantic_evaluation_slot,
            )
            return _perform_handover(
                result=result,
                request=request,
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
            )

        resolved_roots = [
            e.root_id
            for e in root_resolution_entries
            if e.resolution_status is RootResolutionStatus.RESOLVED
        ]
        unresolved_roots = [
            e.root_id
            for e in root_resolution_entries
            if e.resolution_status is RootResolutionStatus.UNRESOLVED
        ]

        if len(unresolved_roots) > 0:
            sv = derive_m07_natural_version_key(
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                contract_version=request.contract_version,
                rule_version=request.rule_version,
                parameter_version=request.parameter_version,
                scope_source_kind=tsr.scope_source_kind,
                scope_id=tsr.scope_id,
                scope_version=tsr.scope_version,
                representative_root_id=active_rep_root_id,
                member_root_ids=active_member_root_ids,
                explicit_stock_ids=None,
                upstream_pinned_refs=upstream_pinned_refs,
            )

            # Check S2: LOCAL_REP_ONLY (aggregate concept, ONLY representative_root_id resolved, 0 non-rep resolved)
            is_local_rep_only = (
                len(active_member_root_ids) >= 2
                and active_rep_root_id is not None
                and resolved_roots == [active_rep_root_id]
            )
            if is_local_rep_only:
                assert active_rep_root_id is not None
                rep_stocks = root_stock_map.get(active_rep_root_id, ())
                local_daily_rows: tuple[EquityDailyRow, ...] = ()
                local_mf_rows: tuple[MoneyFlowRow, ...] = ()
                if m01_port is not None and rep_stocks:
                    try:
                        ld = m01_port.read_equity_daily(
                            start_date=request.trade_date,
                            end_date=request.trade_date,
                            scope=Scope.ids(*rep_stocks),
                            purpose=request.purpose,
                            strict_pit=False,
                        )
                        lm = m01_port.read_moneyflow(
                            start_date=request.trade_date,
                            end_date=request.trade_date,
                            scope=Scope.ids(*rep_stocks),
                            purpose=request.purpose,
                        )
                        if ld.quality == "FAILED" or lm.quality == "FAILED":
                            return _build_a1a_failed_output(
                                (
                                    Diagnostic(
                                        code="M07_UPSTREAM_READ_FAILED",
                                        field="local_representative_diagnostics",
                                        key=(active_rep_root_id,),
                                        message="M01 read returned FAILED during S2 local rep diagnostics",
                                    ),
                                )
                            )
                        local_daily_rows = ld.rows
                        local_mf_rows = lm.rows
                    except Exception as exc:
                        return _build_a1a_failed_output(
                            (
                                Diagnostic(
                                    code="M07_UPSTREAM_READ_FAILED",
                                    field="local_representative_diagnostics",
                                    key=(active_rep_root_id,),
                                    message=f"M01 read raised exception during S2 local rep diagnostics: {exc}",
                                ),
                            )
                        )
                else:
                    if bundle.local_rep_equity_daily_result is not None:
                        local_daily_rows = bundle.local_rep_equity_daily_result.rows
                    elif bundle.equity_daily_result is not None:
                        local_daily_rows = bundle.equity_daily_result.rows
                    if bundle.local_rep_moneyflow_result is not None:
                        local_mf_rows = bundle.local_rep_moneyflow_result.rows
                    elif bundle.moneyflow_result is not None:
                        local_mf_rows = bundle.moneyflow_result.rows

                s2_b2 = None
                s2_status = ArtifactStatus.UNKNOWN
                s2_diags: tuple[Diagnostic, ...] = ()
                if tsr.scope_source_kind is ScopeSourceKind.M05_CANDIDATE:
                    _recs, _st, s2_diags, _df, _q = _b2_supply(
                        request, bundle=bundle, m01_port=m01_port,
                        m04_view=bound_m04_view, conflicted_universe=conflicted_universe)
                    input_qualities.extend(_q)
                    if _st is ArtifactStatus.COMPLETE and _recs and active_rep_root_id in _recs:
                        s2_b2 = replace(_recs[active_rep_root_id], local_only=True,
                                        isolation_label=LOCAL_REP_ISOLATION_LABEL)
                    elif _st in (ArtifactStatus.BLOCKED, ArtifactStatus.FAILED):
                        s2_status = _st
                if s2_b2 is not None:
                    # H-01：B2 实际产出，DF-07/THS 内容身份先进自然键种子
                    # 再重派生 study_version（local diag/evidence 均用新键）。
                    upstream_pinned_refs.extend(
                        _b2_content_pinned_refs(request.trade_date, s2_b2))
                    sv = derive_m07_natural_version_key(
                        trade_date=request.trade_date,
                        cutoff_at=request.cutoff_at,
                        contract_version=request.contract_version,
                        rule_version=request.rule_version,
                        parameter_version=request.parameter_version,
                        scope_source_kind=tsr.scope_source_kind,
                        scope_id=tsr.scope_id,
                        scope_version=tsr.scope_version,
                        representative_root_id=active_rep_root_id,
                        member_root_ids=active_member_root_ids,
                        explicit_stock_ids=None,
                        upstream_pinned_refs=upstream_pinned_refs,
                    )
                local_rep_diag = _compute_local_rep_diagnostics(
                    study_version=sv,
                    representative_root_id=active_rep_root_id,
                    unresolved_non_rep_root_ids=unresolved_roots,
                    rep_dedup_stocks=rep_stocks,
                    trade_date=request.trade_date,
                    local_daily_rows=local_daily_rows,
                    local_moneyflow_rows=local_mf_rows,
                    m01_port=m01_port,
                )
                resolved = ResolvedScopeSnapshot(
                    scope_id=tsr.scope_id,
                    scope_version=tsr.scope_version,
                    scope_granularity=active_granularity,
                    representative_root_id=active_rep_root_id,
                    member_root_ids=active_member_root_ids,
                    root_resolution_statuses=tuple(root_resolution_entries),
                    deduplicated_stock_ids=(),
                    scope_coverage_state=ScopeCoverageState.LOCAL_REP_ONLY,
                    total_dedup_stock_count=None,
                    valid_fact_stock_count=None,
                    member_coverage_ratio=None,
                    theta_cov_applied=THETA_COV_LO_HI_SENTINEL,
                )
                unres_desc = ",".join(sorted(unresolved_roots))
                result = _finalize_result(
                    request=request,
                    study_version=sv,
                    member_root_ids=active_member_root_ids,
                    representative_root_id=active_rep_root_id,
                    resolved_scope=resolved,
                    scope_coverage_state=ScopeCoverageState.LOCAL_REP_ONLY,
                    has_internal_scope_conflict=False,
                    effective_market_state=EffectiveMarketState.UNKNOWN,
                    artifact_status=s2_status,
                    digest_publish_eligibility=PublishEligibility.WITHHELD,
                    evidence_bundle=_build_unknown_evidence_bundle(
                        study_version=sv,
                        reason_code="M07_SCOPE_LOCAL_REP_ONLY",
                    ),
                    b2_market_grade=s2_b2,
                    local_representative_diagnostics=local_rep_diag,
                    calendar_status=ArtifactStatus.COMPLETE,
                    input_qualities=input_qualities,
                    missing_or_conflict_keys=missing_or_conflict_keys,
                    conflict_evidence_codes=(),
                    m01_bc_blocked_indicators=(),
                    thresholds_frozen=False,
                    upstream_pinned_refs=upstream_pinned_refs,
                    diagnostics=(
                        *s2_diags,
                        *(s2_b2.diagnostics if s2_b2 is not None else ()),
                        Diagnostic(code="SCOPE_NOT_VERIFIED", field="scope_coverage_state",
                                   key=active_member_root_ids,
                                   message="聚合整簇未授权；代表根 B2 只作局部证据"),
                        Diagnostic(
                            code="M07_SCOPE_LOCAL_REP_ONLY",
                            field="scope_coverage_state",
                            key=active_member_root_ids,
                            message=f"AP-R5b(b): only representative root {active_rep_root_id} resolved; non-rep root {unres_desc} unresolved",
                        ),
                    ),
                    semantic_slot=bundle.semantic_evaluation_slot,
                )
                return _perform_handover(
                    result=result,
                    request=request,
                    m12_context=eff_context,
                    handover_port=handover_port,
                    pure_handover_receipt=bundle.handover_receipt,
                    pure_handover_exception=bundle.handover_exception,
                )

            # Otherwise S4a: UNRESOLVED_OR_CONFLICT with has_internal_scope_conflict=False
            resolved = ResolvedScopeSnapshot(
                scope_id=tsr.scope_id,
                scope_version=tsr.scope_version,
                scope_granularity=active_granularity,
                representative_root_id=active_rep_root_id,
                member_root_ids=active_member_root_ids,
                root_resolution_statuses=tuple(root_resolution_entries),
                deduplicated_stock_ids=(),
                scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
                total_dedup_stock_count=None,
                valid_fact_stock_count=None,
                member_coverage_ratio=None,
                theta_cov_applied=THETA_COV_LO_HI_SENTINEL,
            )
            result = _finalize_result(
                request=request,
                study_version=sv,
                member_root_ids=active_member_root_ids,
                representative_root_id=active_rep_root_id,
                resolved_scope=resolved,
                scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
                has_internal_scope_conflict=False,
                effective_market_state=EffectiveMarketState.UNKNOWN,
                artifact_status=ArtifactStatus.UNKNOWN,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                evidence_bundle=_build_unknown_evidence_bundle(
                    study_version=sv,
                    reason_code="M07_SCOPE_UNRESOLVED",
                ),
                local_representative_diagnostics=None,
                calendar_status=ArtifactStatus.COMPLETE,
                input_qualities=input_qualities,
                missing_or_conflict_keys=missing_or_conflict_keys,
                conflict_evidence_codes=(),
                m01_bc_blocked_indicators=(),
                thresholds_frozen=False,
                upstream_pinned_refs=upstream_pinned_refs,
                diagnostics=(
                    Diagnostic(
                        code="M07_SCOPE_UNRESOLVED",
                        field="scope_coverage_state",
                        key=active_member_root_ids,
                        message="Scope unresolved without internal conflict evidence (S4a; has_internal_scope_conflict=False)",
                    ),
                ),
                semantic_slot=bundle.semantic_evaluation_slot,
            )
            return _perform_handover(
                result=result,
                request=request,
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
            )

        # All roots RESOLVED -> compute cross-root deduplicated stock union (never sum!)
        dedup_stock_ids = tuple(
            sorted(set().union(*(root_stock_map[r] for r in active_member_root_ids)))
        )
        if len(dedup_stock_ids) == 0:
            return _build_stage_a_terminal_output(
                request=request,
                artifact_status=ArtifactStatus.NOT_EVALUABLE,
                calendar_status=ArtifactStatus.COMPLETE,
                diagnostics=(
                    Diagnostic(
                        code="M07_EMPTY_VERIFIED_SCOPE",
                        field="resolved_scope",
                        key=active_member_root_ids,
                        message="All roots resolved cleanly with 0 deduplicated member stocks",
                    ),
                ),
                input_qualities=input_qualities,
                upstream_pinned_refs=upstream_pinned_refs,
                m12_context=eff_context,
                handover_port=handover_port,
                pure_handover_receipt=bundle.handover_receipt,
                pure_handover_exception=bundle.handover_exception,
                semantic_slot=bundle.semantic_evaluation_slot,
            )

    # Check explicit conflict evidence codes on direct stock scopes as well (S4b)
    if conflict_codes:
        sv = derive_m07_natural_version_key(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            contract_version=request.contract_version,
            rule_version=request.rule_version,
            parameter_version=request.parameter_version,
            scope_source_kind=tsr.scope_source_kind,
            scope_id=tsr.scope_id,
            scope_version=tsr.scope_version,
            representative_root_id=active_rep_root_id,
            member_root_ids=active_member_root_ids,
            explicit_stock_ids=tsr.explicit_stock_ids,
            upstream_pinned_refs=upstream_pinned_refs,
        )
        resolved = ResolvedScopeSnapshot(
            scope_id=tsr.scope_id,
            scope_version=tsr.scope_version,
            scope_granularity=active_granularity,
            representative_root_id=active_rep_root_id,
            member_root_ids=active_member_root_ids,
            root_resolution_statuses=tuple(root_resolution_entries),
            deduplicated_stock_ids=(),
            scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
            total_dedup_stock_count=None,
            valid_fact_stock_count=None,
            member_coverage_ratio=None,
            theta_cov_applied=THETA_COV_LO_HI_SENTINEL,
        )
        result = _finalize_result(
            request=request,
            study_version=sv,
            member_root_ids=active_member_root_ids,
            representative_root_id=active_rep_root_id,
            resolved_scope=resolved,
            scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
            has_internal_scope_conflict=True,
            effective_market_state=EffectiveMarketState.UNKNOWN,
            artifact_status=ArtifactStatus.UNKNOWN,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            evidence_bundle=_build_unknown_evidence_bundle(
                study_version=sv,
                reason_code="M07_SCOPE_INTERNAL_CONFLICT",
            ),
            local_representative_diagnostics=None,
            calendar_status=ArtifactStatus.COMPLETE,
            input_qualities=input_qualities,
            missing_or_conflict_keys=missing_or_conflict_keys,
            conflict_evidence_codes=conflict_codes,
            m01_bc_blocked_indicators=(),
            thresholds_frozen=False,
            upstream_pinned_refs=upstream_pinned_refs,
            diagnostics=(
                Diagnostic(
                    code="M07_SCOPE_INTERNAL_CONFLICT",
                    field="scope_coverage_state",
                    key=(tsr.scope_id,),
                    message="Verifiable internal scope conflict detected",
                ),
            ),
            semantic_slot=bundle.semantic_evaluation_slot,
        )
        return _perform_handover(
            result=result,
            request=request,
            m12_context=eff_context,
            handover_port=handover_port,
            pure_handover_receipt=bundle.handover_receipt,
            pure_handover_exception=bundle.handover_exception,
        )

    # ------------------------------------------------------------------
    # Stage B - C3: M01 / M03 / M12 History Read-Only Ingestion
    # ------------------------------------------------------------------
    stock_scope = Scope.ids(*dedup_stock_ids)
    a1b_failures: list[Diagnostic] = []

    # 1. Equity daily
    eq_daily_res: ReadResult[EquityDailyRow] | None = None
    if m01_port is not None:
        try:
            eq_daily_res = m01_port.read_equity_daily(
                start_date=request.trade_date,
                end_date=request.trade_date,
                scope=stock_scope,
                purpose=request.purpose,
                strict_pit=False,
            )
        except Exception as exc:
            a1b_failures.append(
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="equity_daily",
                    key=(),
                    message=f"M01 read_equity_daily raised exception: {exc}",
                )
            )
    else:
        if bundle.equity_daily_read_exception is not None:
            a1b_failures.append(
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="equity_daily",
                    key=(),
                    message=f"M01 read_equity_daily failed: {bundle.equity_daily_read_exception}",
                )
            )
        else:
            eq_daily_res = bundle.equity_daily_result

    if eq_daily_res is not None and eq_daily_res.quality == "FAILED":
        a1b_failures.append(
            Diagnostic(
                code="M07_UPSTREAM_READ_FAILED",
                field="equity_daily",
                key=(),
                message="M01 read_equity_daily returned FAILED",
            )
        )
    elif eq_daily_res is not None:
        input_qualities.append(
            SourceQualityEntry(
                source_id="M01.EQUITY_DAILY", source_quality=eq_daily_res.quality
            )
        )

    # 2. Equity basic
    eq_basic_res: ReadResult[EquityBasicRow] | None = None
    if m01_port is not None:
        try:
            eq_basic_res = m01_port.read_equity_basic(
                start_date=request.trade_date,
                end_date=request.trade_date,
                scope=stock_scope,
                purpose=request.purpose,
            )
        except Exception as exc:
            a1b_failures.append(
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="equity_basic",
                    key=(),
                    message=f"M01 read_equity_basic raised exception: {exc}",
                )
            )
    else:
        if bundle.equity_basic_read_exception is not None:
            a1b_failures.append(
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="equity_basic",
                    key=(),
                    message=f"M01 read_equity_basic failed: {bundle.equity_basic_read_exception}",
                )
            )
        else:
            eq_basic_res = bundle.equity_basic_result

    if eq_basic_res is not None and eq_basic_res.quality == "FAILED":
        a1b_failures.append(
            Diagnostic(
                code="M07_UPSTREAM_READ_FAILED",
                field="equity_basic",
                key=(),
                message="M01 read_equity_basic returned FAILED",
            )
        )
    elif eq_basic_res is not None:
        input_qualities.append(
            SourceQualityEntry(
                source_id="M01.EQUITY_BASIC", source_quality=eq_basic_res.quality
            )
        )

    # 3. Moneyflow
    mf_res: ReadResult[MoneyFlowRow] | None = None
    if m01_port is not None:
        try:
            mf_res = m01_port.read_moneyflow(
                start_date=request.trade_date,
                end_date=request.trade_date,
                scope=stock_scope,
                purpose=request.purpose,
            )
        except Exception as exc:
            a1b_failures.append(
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="moneyflow",
                    key=(),
                    message=f"M01 read_moneyflow raised exception: {exc}",
                )
            )
    else:
        if bundle.moneyflow_read_exception is not None:
            a1b_failures.append(
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="moneyflow",
                    key=(),
                    message=f"M01 read_moneyflow failed: {bundle.moneyflow_read_exception}",
                )
            )
        else:
            mf_res = bundle.moneyflow_result

    if mf_res is not None and mf_res.quality == "FAILED":
        a1b_failures.append(
            Diagnostic(
                code="M07_UPSTREAM_READ_FAILED",
                field="moneyflow",
                key=(),
                message="M01 read_moneyflow returned FAILED",
            )
        )
    elif mf_res is not None:
        input_qualities.append(
            SourceQualityEntry(source_id="M01.MONEYFLOW", source_quality=mf_res.quality)
        )

    # 4. M01 B/C limit-up & range-flow facts
    limit_up_view: M01LimitUpEchelonFactView | None = None
    is_m05_b2 = tsr.scope_source_kind is ScopeSourceKind.M05_CANDIDATE
    if is_m05_b2:
        pass  # K1 由同一 DF-07 快照派生，旧口正向不可达
    elif m01_port is not None:
        try:
            limit_up_view = m01_port.read_limit_up_and_big_bull_facts(
                trade_date=request.trade_date,
                scope=stock_scope,
                purpose=request.purpose,
            )
        except Exception as exc:
            a1b_failures.append(
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="k1_limit_up_echelon",
                    key=(),
                    message=f"M01 limit-up read raised exception: {exc}",
                )
            )
    else:
        if bundle.limit_up_read_exception is not None:
            a1b_failures.append(
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="k1_limit_up_echelon",
                    key=(),
                    message=f"M01 limit-up read failed: {bundle.limit_up_read_exception}",
                )
            )
        else:
            limit_up_view = bundle.limit_up_fact_view
    if limit_up_view is not None and limit_up_view.status is ArtifactStatus.FAILED:
        a1b_failures.append(
            Diagnostic(
                code="M07_UPSTREAM_READ_FAILED",
                field="k1_limit_up_echelon",
                key=(),
                message="M01 limit-up read returned FAILED",
            )
        )

    range_flow_view: M01RangeFlowFactView | None = None
    if m01_port is not None:
        try:
            range_flow_view = m01_port.read_range_flow_and_rank_facts(
                trade_date=request.trade_date,
                scope=stock_scope,
                scope_version=tsr.scope_version,
                purpose=request.purpose,
            )
        except Exception as exc:
            a1b_failures.append(
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="k5_trading_activity",
                    key=(),
                    message=f"M01 range-flow read raised exception: {exc}",
                )
            )
    else:
        if bundle.range_flow_read_exception is not None:
            a1b_failures.append(
                Diagnostic(
                    code="M07_UPSTREAM_READ_FAILED",
                    field="k5_trading_activity",
                    key=(),
                    message=f"M01 range-flow read failed: {bundle.range_flow_read_exception}",
                )
            )
        else:
            range_flow_view = bundle.range_flow_fact_view
    if range_flow_view is not None and (
        range_flow_view.traded_amount_status is FieldStatus.FAILED
        or range_flow_view.rank_status is FieldStatus.FAILED
    ):
        a1b_failures.append(
            Diagnostic(
                code="M07_UPSTREAM_READ_FAILED",
                field="k5_trading_activity",
                key=(),
                message="M01 range-flow read returned FAILED",
            )
        )

    # 5. Optional pinned M03 benchmark & equity results
    m03_bench_view: PinnedM03ResultView | None = None
    if request.m03_benchmark_pinned_ref is not None:
        if m12_read_port is not None:
            try:
                m03_bench_view = m12_read_port.read_pinned_m03_result(
                    pinned_version_ref=request.m03_benchmark_pinned_ref,
                    purpose=request.purpose,
                )
            except Exception as exc:
                a1b_failures.append(
                    Diagnostic(
                        code="M07_UPSTREAM_READ_FAILED",
                        field="m03_benchmark",
                        key=(request.m03_benchmark_pinned_ref,),
                        message=f"M03 benchmark read raised exception: {exc}",
                    )
                )
        else:
            if bundle.m03_benchmark_read_exception is not None:
                a1b_failures.append(
                    Diagnostic(
                        code="M07_UPSTREAM_READ_FAILED",
                        field="m03_benchmark",
                        key=(request.m03_benchmark_pinned_ref,),
                        message=f"M03 benchmark read failed: {bundle.m03_benchmark_read_exception}",
                    )
                )
            else:
                m03_bench_view = bundle.m03_benchmark_view
        if m03_bench_view is not None:
            if m03_bench_view.read_status is ArtifactStatus.FAILED:
                a1b_failures.append(
                    Diagnostic(
                        code="M07_UPSTREAM_READ_FAILED",
                        field="m03_benchmark",
                        key=(request.m03_benchmark_pinned_ref,),
                        message="M03 benchmark read returned FAILED",
                    )
                )
            else:
                input_qualities.append(
                    SourceQualityEntry(
                        source_id="M03.PINNED_INDEX_RC031",
                        source_quality=(
                            "OK"
                            if m03_bench_view.read_status is ArtifactStatus.COMPLETE
                            else m03_bench_view.read_status.value
                        ),
                    )
                )

    m03_eq_views: list[tuple[str, PinnedM03ResultView]] = []
    if request.m03_equity_pinned_refs:
        if m12_read_port is not None:
            for sid, pref in request.m03_equity_pinned_refs:
                try:
                    ev = m12_read_port.read_pinned_m03_result(
                        pinned_version_ref=pref, purpose=request.purpose
                    )
                    if ev.read_status is ArtifactStatus.FAILED:
                        a1b_failures.append(
                            Diagnostic(
                                code="M07_UPSTREAM_READ_FAILED",
                                field="m03_equity",
                                key=(sid, pref),
                                message=f"M03 equity read returned FAILED for {sid}",
                            )
                        )
                    else:
                        m03_eq_views.append((sid, ev))
                except Exception as exc:
                    a1b_failures.append(
                        Diagnostic(
                            code="M07_UPSTREAM_READ_FAILED",
                            field="m03_equity",
                            key=(sid, pref),
                            message=f"M03 equity read raised exception for {sid}: {exc}",
                        )
                    )
        else:
            if bundle.m03_equity_read_exception is not None:
                a1b_failures.append(
                    Diagnostic(
                        code="M07_UPSTREAM_READ_FAILED",
                        field="m03_equity",
                        key=(),
                        message=f"M03 equity read failed: {bundle.m03_equity_read_exception}",
                    )
                )
            else:
                for sid, ev in bundle.m03_equity_views:
                    if ev.read_status is ArtifactStatus.FAILED:
                        a1b_failures.append(
                            Diagnostic(
                                code="M07_UPSTREAM_READ_FAILED",
                                field="m03_equity",
                                key=(sid,),
                                message=f"M03 equity read returned FAILED for {sid}",
                            )
                        )
                    else:
                        m03_eq_views.append((sid, ev))

    # 6. Optional historical M07 slices for K7
    hist_views: list[HistoricalM07SliceView] = []
    if request.m12_history_m07_refs:
        if m12_read_port is not None:
            for href in request.m12_history_m07_refs:
                try:
                    hv = m12_read_port.read_pinned_historical_m07_slice(
                        pinned_version_ref=href, purpose=request.purpose
                    )
                    if hv.read_status is ArtifactStatus.FAILED:
                        a1b_failures.append(
                            Diagnostic(
                                code="M07_UPSTREAM_READ_FAILED",
                                field="k7_recognition_persistence",
                                key=(href,),
                                message=f"Historical M07 slice read returned FAILED for {href}",
                            )
                        )
                    else:
                        hist_views.append(hv)
                except Exception as exc:
                    a1b_failures.append(
                        Diagnostic(
                            code="M07_UPSTREAM_READ_FAILED",
                            field="k7_recognition_persistence",
                            key=(href,),
                            message=f"Historical M07 slice read raised exception for {href}: {exc}",
                        )
                    )
        else:
            if bundle.historical_m07_read_exception is not None:
                a1b_failures.append(
                    Diagnostic(
                        code="M07_UPSTREAM_READ_FAILED",
                        field="k7_recognition_persistence",
                        key=(),
                        message=f"Historical M07 slice read failed: {bundle.historical_m07_read_exception}",
                    )
                )
            else:
                for hv in bundle.historical_m07_views:
                    if hv.read_status is ArtifactStatus.FAILED:
                        a1b_failures.append(
                            Diagnostic(
                                code="M07_UPSTREAM_READ_FAILED",
                                field="k7_recognition_persistence",
                                key=(str(hv.pinned_version_ref),),
                                message="Historical M07 slice read returned FAILED",
                            )
                        )
                    else:
                        hist_views.append(hv)

    # ------------------------------------------------------------------
    # Inspect EquityDailyRow for duplicate key conflicts (S4b) & coverage (S1/S3)
    # ------------------------------------------------------------------
    daily_rows_for_day: list[EquityDailyRow] = [
        r
        for r in (eq_daily_res.rows if eq_daily_res is not None else ())
        if r.trade_date == request.trade_date and r.stock_id in set(dedup_stock_ids)
    ]
    rows_by_stock: dict[str, list[EquityDailyRow]] = {}
    for row in daily_rows_for_day:
        rows_by_stock.setdefault(row.stock_id, []).append(row)

    duplicate_stock_ids = sorted(
        sid for sid, rlist in rows_by_stock.items() if len(rlist) > 1
    )
    if duplicate_stock_ids and not a1b_failures:
        # S4b: verifiable duplicate key conflict -> has_internal_scope_conflict=True
        for sid in duplicate_stock_ids:
            missing_or_conflict_keys.append(f"{sid}:EQ.DAILY_DUPLICATE_KEY")
        conflict_codes.append("M07_CONFLICT_DUPLICATE_KEY")
        sv = derive_m07_natural_version_key(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            contract_version=request.contract_version,
            rule_version=request.rule_version,
            parameter_version=request.parameter_version,
            scope_source_kind=tsr.scope_source_kind,
            scope_id=tsr.scope_id,
            scope_version=tsr.scope_version,
            representative_root_id=active_rep_root_id,
            member_root_ids=active_member_root_ids,
            explicit_stock_ids=tsr.explicit_stock_ids,
            upstream_pinned_refs=upstream_pinned_refs,
        )
        resolved = ResolvedScopeSnapshot(
            scope_id=tsr.scope_id,
            scope_version=tsr.scope_version,
            scope_granularity=active_granularity,
            representative_root_id=active_rep_root_id,
            member_root_ids=active_member_root_ids,
            root_resolution_statuses=tuple(root_resolution_entries),
            deduplicated_stock_ids=(),
            scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
            total_dedup_stock_count=None,
            valid_fact_stock_count=None,
            member_coverage_ratio=None,
            theta_cov_applied=THETA_COV_LO_HI_SENTINEL,
        )
        result = _finalize_result(
            request=request,
            study_version=sv,
            member_root_ids=active_member_root_ids,
            representative_root_id=active_rep_root_id,
            resolved_scope=resolved,
            scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
            has_internal_scope_conflict=True,
            effective_market_state=EffectiveMarketState.UNKNOWN,
            artifact_status=ArtifactStatus.UNKNOWN,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            evidence_bundle=_build_unknown_evidence_bundle(
                study_version=sv,
                reason_code="M07_SCOPE_INTERNAL_CONFLICT",
            ),
            local_representative_diagnostics=None,
            calendar_status=ArtifactStatus.COMPLETE,
            input_qualities=input_qualities,
            missing_or_conflict_keys=missing_or_conflict_keys,
            conflict_evidence_codes=conflict_codes,
            m01_bc_blocked_indicators=(),
            thresholds_frozen=False,
            upstream_pinned_refs=upstream_pinned_refs,
            diagnostics=(
                Diagnostic(
                    code="M07_SCOPE_INTERNAL_CONFLICT",
                    field="equity_daily",
                    key=tuple(duplicate_stock_ids),
                    message="Duplicate conflicting equity_daily rows detected for same stock and trade_date",
                ),
            ),
            semantic_slot=bundle.semantic_evaluation_slot,
        )
        return _perform_handover(
            result=result,
            request=request,
            m12_context=eff_context,
            handover_port=handover_port,
            pure_handover_receipt=bundle.handover_receipt,
            pure_handover_exception=bundle.handover_exception,
        )

    valid_daily_by_stock: dict[str, EquityDailyRow] = {}
    for sid in dedup_stock_ids:
        rlist = rows_by_stock.get(sid, ())
        if len(rlist) == 1 and _is_valid_equity_daily_row(rlist[0]):
            valid_daily_by_stock[sid] = rlist[0]
        else:
            missing_or_conflict_keys.append(f"{sid}:EQ.DAILY")

    total_dedup = len(dedup_stock_ids)
    valid_count = len(valid_daily_by_stock)
    with decimal.localcontext(_M07_DECIMAL_CONTEXT):
        cov_ratio_dec = Decimal(valid_count) / Decimal(total_dedup)
    cov_ratio_str = quantize_and_format_decimal(cov_ratio_dec)

    # 阶段2覆盖改义：根全解析（至此已立）+ B2 双情形取强后可定 = FULL；
    # 日线 valid/ratio 只作证据，不再作覆盖门。非 M05 纯路径保留旧日线门语义。
    b2_record = None
    b2_status = None
    b2_diags: tuple[Diagnostic, ...] = ()
    df07_snapshot = None
    if is_m05_b2:
        _recs, b2_status, b2_diags, df07_snapshot, _q = _b2_supply(
            request, bundle=bundle, m01_port=m01_port,
            m04_view=bound_m04_view, conflicted_universe=conflicted_universe)
        input_qualities.extend(_q)
        if b2_status is ArtifactStatus.FAILED:
            a1b_failures.extend(b2_diags)
        if _recs and active_rep_root_id in _recs:
            b2_record = _recs[active_rep_root_id]
            if len(set(active_member_root_ids)) >= 2:
                b2_record = replace(b2_record, local_only=True,
                                    isolation_label=LOCAL_REP_ISOLATION_LABEL)
            # H-01：B2 实际产出，DF-07/THS 内容身份在派生 study_version
            # 之前进 upstream（自然键种子）；未产出不伪造绑定。
            upstream_pinned_refs.extend(
                _b2_content_pinned_refs(request.trade_date, b2_record))
        determinable = (b2_record is not None and b2_record.has_market_evidence
                        and b2_record.market_state_raw is not B2MarketStateRaw.UNKNOWN)
        scope_cov_state = (ScopeCoverageState.FULL_COVERED if determinable
                           else ScopeCoverageState.INSUFFICIENT_COVERAGE)
    elif cov_ratio_dec >= Decimal("1"):
        scope_cov_state = ScopeCoverageState.FULL_COVERED
    else:
        scope_cov_state = ScopeCoverageState.INSUFFICIENT_COVERAGE

    resolved_scope = ResolvedScopeSnapshot(
        scope_id=tsr.scope_id,
        scope_version=tsr.scope_version,
        scope_granularity=active_granularity,
        representative_root_id=active_rep_root_id,
        member_root_ids=active_member_root_ids,
        root_resolution_statuses=tuple(root_resolution_entries),
        deduplicated_stock_ids=dedup_stock_ids,
        scope_coverage_state=scope_cov_state,
        total_dedup_stock_count=total_dedup,
        valid_fact_stock_count=valid_count,
        member_coverage_ratio=cov_ratio_str,
        theta_cov_applied=THETA_COV_LO_HI_SENTINEL,
    )

    # ------------------------------------------------------------------
    # Stage B - C4: Independent K1-K7 Quantitative Evidence Computation
    # ------------------------------------------------------------------
    all_diags: list[Diagnostic] = list(a1b_failures)
    bc_blocked_all: list[str] = []

    # K1
    if is_m05_b2:
        k1_ev, k1_diags, k1_bc = _compute_k1_from_df07(df07_snapshot, dedup_stock_ids)
        all_diags.extend(b2_diags)
        if b2_record is not None:
            all_diags.extend(b2_record.diagnostics)
        if len(set(active_member_root_ids)) >= 2:
            all_diags.append(Diagnostic(
                code="SCOPE_NOT_VERIFIED", field="effective_market_state",
                key=active_member_root_ids,
                message="多根聚合整簇未授权：effective=UNKNOWN，代表根 B2 局部隔离"))
    else:
        k1_ev, k1_diags, k1_bc = _compute_k1(limit_up_view)
    all_diags.extend(k1_diags)
    bc_blocked_all.extend(k1_bc)
    if (is_m05_b2 and b2_record is None and df07_snapshot is not None
            and _k1_df07_valued(k1_ev)):
        # M-01：B2 未产出（THS 未供应/FAILED/BLOCKED、韭研批次缺失/受阻、
        # 宇宙计算受阻等）但可信 DF-07 已被 K1 实际消费且有值时，恰一条
        # DF-07 内容绑定在派生 study_version 前进自然键种子，THS 零条；
        # B2 已产出路径已由 _b2_content_pinned_refs 绑定两源，此处不重复。
        df07_ref = _df07_pinned_ref(request.trade_date, df07_snapshot.content_hash)
        if df07_ref not in upstream_pinned_refs:
            upstream_pinned_refs.append(df07_ref)

    # K3 (strictly delegated to M01 compute_breadth)
    k3_ev, breadth_view = _compute_k3_via_m01_facts(
        trade_date=request.trade_date,
        dedup_stock_ids=dedup_stock_ids,
        equity_rows=tuple(valid_daily_by_stock.values()),
        m01_port=m01_port,
    )

    # K2
    k2_ev, k2_bc = _compute_k2(
        valid_rows_by_stock=valid_daily_by_stock,
        breadth_view=breadth_view,
        limit_up_view=limit_up_view,
    )
    bc_blocked_all.extend(k2_bc)

    # K4 (strictly delegated to M01 tushare_large_net + F10 SOURCE_RETIRED)
    mf_rows = tuple(
        r
        for r in (mf_res.rows if mf_res is not None else ())
        if r.trade_date == request.trade_date
    )
    k4_ev, k4_missing = _compute_k4(
        dedup_stock_ids=dedup_stock_ids,
        moneyflow_rows=mf_rows,
        valid_daily_by_stock=valid_daily_by_stock,
        m01_port=m01_port,
    )
    missing_or_conflict_keys.extend(k4_missing)

    # K5
    eb_rows = tuple(
        r
        for r in (eq_basic_res.rows if eq_basic_res is not None else ())
        if r.trade_date == request.trade_date
    )
    k5_ev, k5_missing, k5_bc = _compute_k5(
        dedup_stock_ids=dedup_stock_ids,
        valid_daily_by_stock=valid_daily_by_stock,
        equity_basic_rows=eb_rows,
        range_flow_view=range_flow_view,
        m03_equity_views=m03_eq_views,
        m03_equity_pinned_refs=request.m03_equity_pinned_refs,
        request=request,
    )
    missing_or_conflict_keys.extend(k5_missing)
    bc_blocked_all.extend(k5_bc)

    # K6
    k6_ev, k6_diags, k6_refs = _compute_k6(
        dedup_stock_ids=dedup_stock_ids,
        valid_daily_by_stock=valid_daily_by_stock,
        m03_benchmark_view=m03_bench_view,
        m03_equity_views=m03_eq_views,
        request=request,
    )
    all_diags.extend(k6_diags)
    upstream_pinned_refs.extend(k6_refs)

    # K7
    k7_ev, k7_diags, k7_refs = _compute_k7(historical_views=hist_views)
    all_diags.extend(k7_diags)
    upstream_pinned_refs.extend(k7_refs)

    # Derive study_version AFTER collecting all actually consumed upstream_pinned_refs
    sv = derive_m07_natural_version_key(
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        contract_version=request.contract_version,
        rule_version=request.rule_version,
        parameter_version=request.parameter_version,
        scope_source_kind=tsr.scope_source_kind,
        scope_id=tsr.scope_id,
        scope_version=tsr.scope_version,
        representative_root_id=active_rep_root_id,
        member_root_ids=active_member_root_ids,
        explicit_stock_ids=tsr.explicit_stock_ids,
        upstream_pinned_refs=upstream_pinned_refs,
    )

    evidence_bundle = MarketRecognitionEvidenceBundle(
        k1_limit_up_echelon=k1_ev,
        k2_sector_effect=k2_ev,
        k3_breadth=k3_ev,
        k4_capital_participation=k4_ev,
        k5_trading_activity=k5_ev,
        k6_relative_performance=k6_ev,
        k7_recognition_persistence=k7_ev,
        belief_proxy_reference_view=_build_belief_proxy_view(sv),
    )

    # ------------------------------------------------------------------
    # Stage B - C5: Final Decision (A1b FAILED vs 40-cell adjudication)
    # ------------------------------------------------------------------
    if a1b_failures:
        # Stage A1b: technical failure after ResolvedScopeSnapshot -> immutable FAILED result preserving valid evidence
        result = _finalize_result(
            request=request,
            study_version=sv,
            member_root_ids=active_member_root_ids,
            representative_root_id=active_rep_root_id,
            resolved_scope=resolved_scope,
            scope_coverage_state=scope_cov_state,
            has_internal_scope_conflict=False,
            effective_market_state=EffectiveMarketState.UNKNOWN,
            artifact_status=ArtifactStatus.FAILED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            evidence_bundle=evidence_bundle,
            local_representative_diagnostics=None,
            calendar_status=ArtifactStatus.COMPLETE,
            input_qualities=input_qualities,
            missing_or_conflict_keys=missing_or_conflict_keys,
            conflict_evidence_codes=(),
            m01_bc_blocked_indicators=bc_blocked_all,
            thresholds_frozen=False,
            upstream_pinned_refs=upstream_pinned_refs,
            diagnostics=all_diags,
            semantic_slot=bundle.semantic_evaluation_slot,
            b2_market_grade=b2_record,
        )
        return _perform_handover(
            result=result,
            request=request,
            m12_context=eff_context,
            handover_port=handover_port,
            pure_handover_receipt=bundle.handover_receipt,
            pure_handover_exception=bundle.handover_exception,
        )

    # B2 核心 / 非 M05 旧语义 -> E5 CORE_NOT_EVALUABLE (never unilaterally promotes K1 BLOCKED to E3)
    consistency = CoreEvidenceConsistency.CONSISTENT  # 无已定义核心冲突触发器，不自造仲裁
    positive_grade = None
    if is_m05_b2:
        if b2_status is ArtifactStatus.BLOCKED:
            readiness = CoreEvidenceReadiness.CORE_BLOCKED
        elif (b2_record is None or not b2_record.has_market_evidence
              or b2_record.market_state_raw is B2MarketStateRaw.UNKNOWN
              or len(set(active_member_root_ids)) >= 2):
            readiness = CoreEvidenceReadiness.CORE_UNKNOWN
        else:
            k_statuses = (k1_ev.status, k2_ev.status, k3_ev.status, k4_ev.status,
                          k5_ev.status, k6_ev.status, k7_ev.status)
            readiness = (CoreEvidenceReadiness.CORE_VALID_FULL
                         if all(x is ArtifactStatus.COMPLETE for x in k_statuses) and not bc_blocked_all
                         else CoreEvidenceReadiness.CORE_VALID_OPT_LIMITED)
            positive_grade = b2_effective_market_state(b2_record.market_state_raw)
    else:
        readiness = map_core_dimension_partial_to_readiness(thresholds_frozen=False)
    _, eff_market_state, art_status, dig_pub = adjudicate_stage_b_cell(
        scope_coverage_state=scope_cov_state,
        evidence_readiness=readiness,
        consistency=consistency,
        has_internal_scope_conflict=False,
        positive_grade=positive_grade,
    )
    if scope_cov_state is ScopeCoverageState.INSUFFICIENT_COVERAGE:
        all_diags.append(Diagnostic(
            code="M07_SCOPE_INSUFFICIENT_COVERAGE", field="scope_coverage_state",
            key=(cov_ratio_str,),
            message=("B2 lo/hi 档位 UNKNOWN/无证据/供应受阻 = INSUFFICIENT_COVERAGE；"
                     f"日线覆盖 {cov_ratio_str} 只作证据" if is_m05_b2
                     else f"Member market coverage ratio {cov_ratio_str} < 1")))
    elif not is_m05_b2:
        all_diags.append(Diagnostic(
            code="M07_GRADE_THRESHOLDS_UNFROZEN", field="effective_market_state", key=(),
            message="非 M05 路径阶段2不接 B2；OPEN-M07-01 旧语义 NOT_EVALUABLE"))

    result = _finalize_result(
        request=request,
        study_version=sv,
        member_root_ids=active_member_root_ids,
        representative_root_id=active_rep_root_id,
        resolved_scope=resolved_scope,
        scope_coverage_state=scope_cov_state,
        has_internal_scope_conflict=False,
        effective_market_state=eff_market_state,
        artifact_status=art_status,
        digest_publish_eligibility=dig_pub,
        evidence_bundle=evidence_bundle,
        local_representative_diagnostics=None,
        calendar_status=ArtifactStatus.COMPLETE,
        input_qualities=input_qualities,
        missing_or_conflict_keys=missing_or_conflict_keys,
        conflict_evidence_codes=(),
        m01_bc_blocked_indicators=bc_blocked_all,
        thresholds_frozen=False,
        upstream_pinned_refs=upstream_pinned_refs,
        diagnostics=all_diags,
        semantic_slot=bundle.semantic_evaluation_slot,
        b2_market_grade=b2_record,
    )
    return _perform_handover(
        result=result,
        request=request,
        m12_context=eff_context,
        handover_port=handover_port,
        pure_handover_receipt=bundle.handover_receipt,
        pure_handover_exception=bundle.handover_exception,
    )


def evaluate_market_recognition_from_inputs(
    request: MarketRecognitionRunRequest,
    inputs: M07PureInputBundle,
) -> MarketRecognitionRunOutput:
    """Pure offline deterministic M07 entrypoint (zero I/O, zero mocks/stubs/fakes)."""

    try:
        return _evaluate_core(request, bundle=inputs)
    except Exception as exc:
        return _build_a1a_failed_output(
            (
                Diagnostic(
                    code="M07_INTERNAL_ENGINE_FAILED",
                    field="engine",
                    key=(),
                    message=f"M07 internal engine error: {exc}",
                ),
            )
        )


def run_m07_market_recognition(
    request: MarketRecognitionRunRequest,
    *,
    m01_port: M07M01ReadPort,
    m12_read_port: M07M12ReadPort | None = None,
    workshop_verifier: M07WorkshopCredentialVerifierPort | None = None,
    handover_port: M07M12HandoverPort | None = None,
    verified_caller_principal_id: str | None = None,
    m12_context: ExecutionContext | None = None,
) -> MarketRecognitionRunOutput:
    """Live port-driven M07 entrypoint (strictly read-only M01/M12 + optional RW handover)."""

    try:
        return _evaluate_core(
            request,
            bundle=M07PureInputBundle(
                verified_caller_principal_id=verified_caller_principal_id,
                workshop_verifier_available=workshop_verifier is not None,
                m12_context=m12_context,
            ),
            m01_port=m01_port,
            m12_read_port=m12_read_port,
            workshop_verifier=workshop_verifier,
            handover_port=handover_port,
            verified_caller_principal_id=verified_caller_principal_id,
            m12_context=m12_context,
        )
    except Exception as exc:
        return _build_a1a_failed_output(
            (
                Diagnostic(
                    code="M07_INTERNAL_ENGINE_FAILED",
                    field="engine",
                    key=(),
                    message=f"M07 internal engine error: {exc}",
                ),
            )
        )


__all__ = [
    "CONSISTENCY_SEVERITY",
    "CORE_EVIDENCE_SEVERITY",
    "HmacWorkshopCredentialVerifier",
    "M07DigestVerifier",
    "M07_DIGEST_VERIFIER_ROUTE_KEY",
    "SCOPE_COVERAGE_SEVERITY",
    "STATUS_SEVERITY",
    "adjudicate_stage_b_cell",
    "apply_handover_receipt",
    "build_m07_evidence_refs",
    "build_m12_artifact_save_request",
    "canonical_digest_preimage",
    "compute_content_digest",
    "compute_workshop_scope_content_digest",
    "derive_m07_natural_version_key",
    "derive_m07_subject_ref",
    "evaluate_market_recognition_from_inputs",
    "is_forbidden_implicit_version",
    "is_non_empty_str",
    "is_valid_aware_datetime",
    "is_valid_stock_code",
    "map_core_dimension_partial_to_readiness",
    "max_artifact_status",
    "normalize_decimal",
    "project_to_m08_market_result_view",
    "quantize_and_format_decimal",
    "run_m07_market_recognition",
    "to_utc_micro_iso",
    "validate_m12_context_for_m07",
]
