"""Pure M04 Theme Root Mapping & Evidence Organization engine (Contract v0.1, RC-01 / RC-02).

Zero SQL, zero direct database connections, zero ATA/Gateway dependencies,
zero fallback/mock/stub logic, zero M01/M02/M03 modifications,
zero invented S-leg thresholds, and strict Phase 1A CURRENT_READ enforcement.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
import decimal
from decimal import Decimal
import hashlib
import json
from typing import Any, Mapping, Sequence

from core.contracts.m01 import (
    Diagnostic,
    DirectorySnapshotView,
    OfficialL1CatalogSnapshot,
    ReadResult,
    Scope,
    TaxonomyEdgesSnapshot,
    directory_view_digest_json,
)
from core.contracts.u01_snapshot_contract import (
    SNAPSHOT_HASH_SPECS,
    ContractError,
    PITStatus,
    SnapshotRef,
)
from engines.theme_engine.official_root_resolver import (
    OfficialRootResolver,
    RootResolutionStatus,
)
from core.contracts.m04 import (
    ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND,
    CANONICAL_ARTIFACT_ORDER,
    CROSS_ROOT_UNION_RULE,
    DIGEST_SCHEMA_VERSION,
    FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    INDUSTRY_LOGIC_CLAIM_DOMAIN,
    M01_CONTRACT_VERSION_BOUND,
    M04_ARTIFACT_KEY_SLUGS,
    M04_ARTIFACT_SUBJECT_REFS,
    M04_PRODUCER_MODULE,
    M04_RULE_VERSION,
    READONLY_EXECUTION_MODES,
    ArtifactHandoverResult,
    ArtifactSaveRequest,
    ArtifactStatus,
    AssetCategory,
    AttributionState,
    AuthorityClass,
    CallerKind,
    CoverageScope,
    DeterministicRootMapRequest,
    DeterministicRootMapResponse,
    EvidenceQueueType,
    EvidenceRef,
    ExecutionContext,
    FieldStatus,
    HandoverReceipt,
    JiuyanBatchRow,
    JiuyanClaimEvidenceRecord,
    JiuyanEventEvidenceArtifact,
    JiuyanIndustryLogicEvidenceArtifact,
    JiuyanPrepRecord,
    JiuyanRejectedAttributionRecord,
    JyhfEventEvidenceArtifact,
    JyhfEventEvidenceRecord,
    JyhfMatchedEventRow,
    M04ArtifactUnion,
    M04EvidenceRunOutput,
    M04EvidenceRunRequest,
    M04M01ReadPort,
    M04M12HandoverPort,
    M04PureInputBundle,
    M04SemanticLegPort,
    M12DigestVerifierProtocol,
    OfficialRootFundingScope,
    OperationChannel,
    PayloadIntegrityCheckResult,
    ProducerAuthorityKind,
    ProducerAuthorityRef,
    PublishEligibility,
    RootMapEntry,
    SaveStatus,
    SemanticClaimCandidate,
    SemanticLegOutput,
    SpanReference,
    SpanValidationResult,
    SubjectMembershipCoverageManifest,
    SubjectStockMembershipRecord,
    ThemeDirectoryRow,
    ThemeMemberRow,
    TimeFieldValue,
    TripartiteTimestamps,
    VerifiedRootMemberScope,
    WritePortKind,
)


# ---------------------------------------------------------------------------
# Strict 6-State Total Order & Decimal / Timestamp Helpers (Contract §3.4 & §5.1)
# ---------------------------------------------------------------------------

_M04_DECIMAL_CONTEXT = decimal.Context(prec=28, rounding=decimal.ROUND_HALF_EVEN)
_QUANT_8 = Decimal("0.00000001")

STATUS_SEVERITY: Mapping[ArtifactStatus, int] = {
    ArtifactStatus.COMPLETE: 1,
    ArtifactStatus.PARTIAL: 2,
    ArtifactStatus.NOT_EVALUABLE: 3,
    ArtifactStatus.UNKNOWN: 4,
    ArtifactStatus.BLOCKED: 5,
    ArtifactStatus.FAILED: 6,
}

_M01_QUALITY_MAP: Mapping[str, ArtifactStatus] = {
    "OK": ArtifactStatus.COMPLETE,
    "COMPLETE": ArtifactStatus.COMPLETE,
    "PARTIAL": ArtifactStatus.PARTIAL,
    "NOT_EVALUABLE": ArtifactStatus.NOT_EVALUABLE,
    "UNKNOWN": ArtifactStatus.UNKNOWN,
    "BLOCKED": ArtifactStatus.BLOCKED,
    "FAILED": ArtifactStatus.FAILED,
}

_FIELD_STATUS_MAP: Mapping[FieldStatus, ArtifactStatus] = {
    FieldStatus.VALID: ArtifactStatus.COMPLETE,
    FieldStatus.NOT_EVALUABLE: ArtifactStatus.NOT_EVALUABLE,
    FieldStatus.UNKNOWN: ArtifactStatus.UNKNOWN,
    FieldStatus.BLOCKED: ArtifactStatus.BLOCKED,
    FieldStatus.FAILED: ArtifactStatus.FAILED,
}

_EXPECTED_PAYLOAD_TYPES: Mapping[str, type] = {
    "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": SubjectMembershipCoverageManifest,
    "OFFICIAL_ROOT_FUNDING_SCOPE": OfficialRootFundingScope,
    "JYHF_EVENT_EVIDENCE": JyhfEventEvidenceArtifact,
    "JIUYAN_EVENT_EVIDENCE": JiuyanEventEvidenceArtifact,
    "JIUYAN_INDUSTRY_LOGIC_EVIDENCE": JiuyanIndustryLogicEvidenceArtifact,
}

_LIMITED_SOURCE_QUALITIES: frozenset[str] = frozenset(
    {"BLOCKED", "FAILED", "UNKNOWN", "NOT_EVALUABLE", "PARTIAL"}
)


def max_artifact_status(*statuses: ArtifactStatus) -> ArtifactStatus:
    """Return unique supremum in strict 6-state total order: FAILED > BLOCKED > UNKNOWN > NOT_EVALUABLE > PARTIAL > COMPLETE."""

    if not statuses:
        return ArtifactStatus.COMPLETE
    return max(statuses, key=lambda s: STATUS_SEVERITY[s])


def map_m01_quality(quality: str) -> ArtifactStatus:
    """Upstream M01 quality mapping function phi (unrecognized quality fails closed to FAILED)."""

    mapped = _M01_QUALITY_MAP.get(quality)
    return mapped if mapped is not None else ArtifactStatus.FAILED


def map_field_status(
    status: FieldStatus, *, is_essential: bool = False
) -> ArtifactStatus:
    """Field status mapping function psi (NOT_APPLICABLE on essential field is contract violation -> FAILED)."""

    if status is FieldStatus.NOT_APPLICABLE:
        return ArtifactStatus.FAILED if is_essential else ArtifactStatus.COMPLETE
    return _FIELD_STATUS_MAP[status]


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


def normalize_decimal(d: Decimal) -> str:
    """Canonical fixed-point Decimal expansion via as_tuple() (no scientific notation, strip trailing frac zeros, -0 -> '0')."""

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


def compute_coverage_ratio_str(
    returned_subject_count: int, requested_subject_count: int
) -> str | None:
    """Contract §3.2(2): Decimal(prec=28, ROUND_HALF_EVEN) quantized to 8 dp; requested==0 -> None."""

    if requested_subject_count == 0:
        return None
    with decimal.localcontext(_M04_DECIMAL_CONTEXT):
        raw = Decimal(returned_subject_count) / Decimal(requested_subject_count)
        quantized = raw.quantize(_QUANT_8, rounding=decimal.ROUND_HALF_EVEN)
    return normalize_decimal(quantized)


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


def _unknown_time_field(reason: str = "M04_TIME_SOURCE_UNAVAILABLE") -> TimeFieldValue:
    return TimeFieldValue(value=None, status=FieldStatus.UNKNOWN, reason=reason)


def _valid_or_unknown_time_field(
    dt: datetime | None,
    *,
    missing_reason: str = "M04_TIME_SOURCE_UNAVAILABLE",
) -> TimeFieldValue:
    if dt is None:
        return _unknown_time_field(missing_reason)
    if not is_valid_aware_datetime(dt):
        return TimeFieldValue(
            value=None,
            status=FieldStatus.UNKNOWN,
            reason="M04_TIME_TZ_UNVERIFIED",
        )
    return TimeFieldValue(value=dt, status=FieldStatus.VALID, reason=None)


# ---------------------------------------------------------------------------
# Proof A, C, D, E Pure State Propagation Functions (Contract §3.4)
# ---------------------------------------------------------------------------


def aggregate_field_statuses(
    essential_agg: ArtifactStatus, supplementary_agg: ArtifactStatus
) -> ArtifactStatus:
    """Proof A: 6x6 field-domain to component/artifact aggregation F_field(e_agg, a_agg)."""

    if (
        essential_agg is ArtifactStatus.FAILED
        or supplementary_agg is ArtifactStatus.FAILED
    ):
        return ArtifactStatus.FAILED
    if (
        essential_agg is ArtifactStatus.BLOCKED
        or supplementary_agg is ArtifactStatus.BLOCKED
    ):
        return ArtifactStatus.BLOCKED
    if essential_agg in (ArtifactStatus.UNKNOWN, ArtifactStatus.NOT_EVALUABLE):
        return essential_agg
    if essential_agg is ArtifactStatus.PARTIAL:
        return ArtifactStatus.PARTIAL
    # essential_agg == COMPLETE
    if supplementary_agg is ArtifactStatus.COMPLETE:
        return ArtifactStatus.COMPLETE
    return ArtifactStatus.PARTIAL


def evaluate_manifest_status(
    q_dir: ArtifactStatus,
    q_mem: ArtifactStatus,
    requested_subject_count: int,
    returned_subject_count: int,
    enumeration_completeness: FieldStatus,
) -> ArtifactStatus:
    """Proof C.1: Layer 1 SubjectMembershipCoverageManifest 36-cell + G_cov status propagation."""

    s_src = max_artifact_status(q_dir, q_mem)
    if s_src in (
        ArtifactStatus.FAILED,
        ArtifactStatus.BLOCKED,
        ArtifactStatus.UNKNOWN,
        ArtifactStatus.NOT_EVALUABLE,
    ):
        return s_src
    # s_src in {COMPLETE, PARTIAL} -> G_cov(s_src)
    if requested_subject_count == 0:
        return ArtifactStatus.NOT_EVALUABLE
    if returned_subject_count == 0:
        return ArtifactStatus.UNKNOWN
    if (
        s_src is ArtifactStatus.COMPLETE
        and returned_subject_count == requested_subject_count
        and enumeration_completeness is FieldStatus.VALID
    ):
        return ArtifactStatus.COMPLETE
    return ArtifactStatus.PARTIAL


def evaluate_funding_scope_status(
    s_c3: ArtifactStatus,
    s_manifest: ArtifactStatus,
    verified_root_count: int,
) -> ArtifactStatus:
    """Proof C.2: Layer 2 OfficialRootFundingScope 72-cell status propagation."""

    s_base = max_artifact_status(s_c3, s_manifest)
    if s_base in (
        ArtifactStatus.FAILED,
        ArtifactStatus.BLOCKED,
        ArtifactStatus.UNKNOWN,
        ArtifactStatus.NOT_EVALUABLE,
    ):
        return s_base
    if verified_root_count == 0:
        return ArtifactStatus.UNKNOWN
    return s_base


def evaluate_jyhf_event_status(
    s_jyhf: ArtifactStatus,
    s_c3: ArtifactStatus,
    n_ev: int,
    m_ok: int,
) -> ArtifactStatus:
    """Proof D.1: Product 1 JyhfEventEvidenceArtifact 36-cell + strict 4-way H_ev(b)."""

    s_base = max_artifact_status(s_jyhf, s_c3)
    if s_base in (
        ArtifactStatus.FAILED,
        ArtifactStatus.BLOCKED,
        ArtifactStatus.UNKNOWN,
        ArtifactStatus.NOT_EVALUABLE,
    ):
        return s_base
    # H_ev(b) strict mutually exclusive 4-way
    if n_ev == 0:
        return ArtifactStatus.NOT_EVALUABLE
    if m_ok == 0:
        return ArtifactStatus.UNKNOWN
    if s_base is ArtifactStatus.COMPLETE and m_ok == n_ev:
        return ArtifactStatus.COMPLETE
    return ArtifactStatus.PARTIAL


def evaluate_jiuyan_product_status(
    s_prep: ArtifactStatus,
    s_leg: ArtifactStatus,
) -> ArtifactStatus:
    """Proof D.2 Step 3: s(P_X) = max(s_prep, s_leg_X); independent for X in {A, B}."""

    return max_artifact_status(s_prep, s_leg)


def derive_digest_publish_eligibility(status: ArtifactStatus) -> PublishEligibility:
    """Proof E(1): 6-state artifact_status -> digest_publish_eligibility (never NOT_PUBLISHED)."""

    if status is ArtifactStatus.COMPLETE:
        return PublishEligibility.PUBLISHABLE
    if status is ArtifactStatus.PARTIAL:
        return PublishEligibility.PUBLISHABLE_WITH_LIMITS
    return PublishEligibility.WITHHELD


# ---------------------------------------------------------------------------
# Public Entrypoint 2: Deterministic Span Validator (M-Leg Pure Function, §3.2(3))
# ---------------------------------------------------------------------------


def validate_claim_span(
    *,
    source_expound: str,
    span_ref: SpanReference,
) -> SpanValidationResult:
    """Exact character-offset Span validator (M-leg algorithm; never produces Claims or guesses offsets)."""

    if (
        not isinstance(source_expound, str)
        or not isinstance(span_ref.quoted_text, str)
        or span_ref.quoted_text == ""
        or not isinstance(span_ref.start_offset, int)
        or isinstance(span_ref.start_offset, bool)
        or not isinstance(span_ref.end_offset, int)
        or isinstance(span_ref.end_offset, bool)
        or not (0 <= span_ref.start_offset < span_ref.end_offset <= len(source_expound))
    ):
        return SpanValidationResult(
            claim_id=span_ref.claim_id,
            status=ArtifactStatus.UNKNOWN,
            validated_start=None,
            validated_end=None,
            matched_text=None,
            reason_code="INVALID_SPAN",
        )
    sliced = source_expound[span_ref.start_offset : span_ref.end_offset]
    if sliced != span_ref.quoted_text:
        return SpanValidationResult(
            claim_id=span_ref.claim_id,
            status=ArtifactStatus.UNKNOWN,
            validated_start=None,
            validated_end=None,
            matched_text=None,
            reason_code="INVALID_SPAN",
        )
    return SpanValidationResult(
        claim_id=span_ref.claim_id,
        status=ArtifactStatus.COMPLETE,
        validated_start=span_ref.start_offset,
        validated_end=span_ref.end_offset,
        matched_text=span_ref.quoted_text,
        reason_code=None,
    )


# ---------------------------------------------------------------------------
# Public Entrypoint 1: RC-01(M) Deterministic L1 Root Mapping (§3.1 & Proof B)
# ---------------------------------------------------------------------------


def _snapshot_ref(identity) -> SnapshotRef:
    # CURRENT_READ: PIT_UNVERIFIED + empty refs (registered; no PIT claim).
    return SnapshotRef(
        snapshot_kind=identity.snapshot_kind,
        snapshot_id=identity.snapshot_id,
        database_identity=identity.database_identity,
        content_hash=identity.content_hash,
        hash_spec=SNAPSHOT_HASH_SPECS[identity.hash_spec_name],
        pit_status=PITStatus.PIT_UNVERIFIED,
        pit_evidence_refs=(),
    )


def _resolver_diagnostic(raw: str, key: str) -> Diagnostic:
    # Registered split: code = segment before the first colon, original
    # string verbatim in message.
    return Diagnostic(code=raw.split(":", 1)[0], message=raw, key=(key,))


def evaluate_deterministic_root_map_from_directory(
    request: DeterministicRootMapRequest,
    catalog_snapshot: OfficialL1CatalogSnapshot | None = None,
    taxonomy_snapshot: TaxonomyEdgesSnapshot | None = None,
    *,
    snapshot_exception: str | None = None,
) -> DeterministicRootMapResponse:
    """RC-01(M) via the transplanted OfficialRootResolver, the sole root
    path (integration v0.1 §5.3).  The old ancestors_raw/parent main chain
    is deleted, not kept as fallback or positive control.  Both snapshots
    are read once by the assembly and injected here."""

    def respond(status, entries, diags, view=request.directory_view, semantics="CURRENT_READ"):
        return DeterministicRootMapResponse(
            directory_view=view, read_semantics=semantics, status=status,
            entries=tuple(entries), diagnostics=_dedup_sort_diagnostics(diags),
        )

    def all_entries(status, diags):
        return [RootMapEntry(k, status, None, (), tuple(diags)) for k in request.subject_keys]

    pre: list[Diagnostic] = []
    if not is_valid_aware_datetime(request.cutoff_at):
        pre.append(Diagnostic("M04_INVALID_CUTOFF", "cutoff_at must be a timezone-aware datetime with non-None utcoffset", field="cutoff_at"))
    if not isinstance(request.purpose, str) or request.purpose.strip() == "":
        pre.append(Diagnostic("M04_UNAUTHORIZED_PURPOSE", "purpose must be a non-empty non-whitespace string", field="purpose"))
    if pre:
        return respond(ArtifactStatus.BLOCKED, (), pre)
    if request.strict_pit:
        d = Diagnostic("M04_STRICT_PIT_REJECTED", "Phase 1A runs exclusively under CURRENT_READ; strict_pit=True is rejected", field="strict_pit")
        return respond(ArtifactStatus.UNKNOWN, all_entries(ArtifactStatus.UNKNOWN, (d,)), (d,), semantics="PIT_REJECTED")
    if snapshot_exception is not None:
        d = Diagnostic("FAILED_SOURCE", f"snapshot read failed: {snapshot_exception}", field="directory")
        return respond(ArtifactStatus.FAILED, all_entries(ArtifactStatus.FAILED, (d,)), (d,))
    if catalog_snapshot is None or taxonomy_snapshot is None:
        d = Diagnostic("M04_SNAPSHOT_NOT_SUPPLIED", "official catalog and taxonomy snapshots must be injected by the assembly", field="directory")
        return respond(ArtifactStatus.BLOCKED, all_entries(ArtifactStatus.BLOCKED, (d,)), (d,))
    for snap in (catalog_snapshot, taxonomy_snapshot):
        if snap.status == "FAILED":
            diags = snap.run_diagnostics or (Diagnostic("FAILED_SOURCE", "snapshot read failed"),)
            return respond(ArtifactStatus.FAILED, all_entries(ArtifactStatus.FAILED, diags), diags)
        if snap.status != "COMPLETE" or snap.content_identity is None:
            diags = snap.run_diagnostics or (Diagnostic("M04_SNAPSHOT_BLOCKED", f"snapshot status {snap.status}"),)
            return respond(ArtifactStatus.BLOCKED, all_entries(ArtifactStatus.BLOCKED, diags), diags)
    view = DirectorySnapshotView(catalog_snapshot.content_identity, taxonomy_snapshot.content_identity)
    if request.directory_view is not None and request.directory_view != view:
        d = Diagnostic("M04_DIRECTORY_VIEW_MISMATCH", "request directory_view differs from the injected snapshot content identities", field="directory_view")
        return respond(ArtifactStatus.BLOCKED, all_entries(ArtifactStatus.BLOCKED, (d,)), (d,), view=view)
    if len(request.subject_keys) == 0:
        d = Diagnostic("M04_EMPTY_SUBJECT_KEYS", "subject_keys is empty; nothing to resolve", field="subject_keys")
        return respond(ArtifactStatus.NOT_EVALUABLE, (), (d,), view=view)
    try:
        resolver = OfficialRootResolver(
            catalog_snapshot.rows,
            catalog_snapshot_ref=_snapshot_ref(catalog_snapshot.content_identity),
            taxonomy_records=taxonomy_snapshot.rows,
            taxonomy_snapshot_ref=_snapshot_ref(taxonomy_snapshot.content_identity),
        )
    except ContractError as exc:
        d = Diagnostic("M04_SNAPSHOT_CONTRACT_ERROR", str(exc), field="directory")
        return respond(ArtifactStatus.BLOCKED, all_entries(ArtifactStatus.BLOCKED, (d,)), (d,), view=view)

    entries: list[RootMapEntry] = []
    for key in request.subject_keys:
        if not isinstance(key, str) or not key.isdigit() or key != key.strip():
            d = Diagnostic("NON_NUMERIC_KEY", f"subject_key must be a numeric key: {key!r}", key=(str(key),))
            entries.append(RootMapEntry(key, ArtifactStatus.UNKNOWN, None, (), (d,)))
            continue
        res = resolver.resolve(key)
        diags = tuple(_resolver_diagnostic(x, key) for x in res.diagnostics)
        if res.status is RootResolutionStatus.RESOLVED:
            paths = tuple(sorted({tuple(reversed(x)) for x in res.mapping_paths}))
            entries.append(RootMapEntry(
                raw_subject_key=key, status=ArtifactStatus.COMPLETE,
                verified_l1_root_id=res.root_keys[0], root_mapping_path=paths[0],
                diagnostics=diags, mapping_paths=paths,
            ))
        else:
            status_diag = Diagnostic(res.status.value, f"official root resolution {res.status.value} for {key}", key=(key,))
            entries.append(RootMapEntry(key, ArtifactStatus.UNKNOWN, None, (), _dedup_sort_diagnostics((*diags, status_diag))))
    complete = sum(1 for e in entries if e.status is ArtifactStatus.COMPLETE)
    batch = ArtifactStatus.UNKNOWN if complete == 0 else ArtifactStatus.COMPLETE if complete == len(entries) else ArtifactStatus.PARTIAL
    return respond(batch, entries, [d for e in entries for d in e.diagnostics], view=view)


def resolve_deterministic_root_map(
    request: DeterministicRootMapRequest,
    *,
    catalog_snapshot: OfficialL1CatalogSnapshot | None = None,
    taxonomy_snapshot: TaxonomyEdgesSnapshot | None = None,
) -> DeterministicRootMapResponse:
    """Snapshots are read once by the assembly; this entrypoint never
    re-reads a directory behind the caller's back."""
    return evaluate_deterministic_root_map_from_directory(request, catalog_snapshot, taxonomy_snapshot)


def project_entries_for_m05(
    entries: Sequence[RootMapEntry],
) -> tuple[RootMapEntry, ...]:
    """Thin M05 Contract v0.1.2 compatible 3-state closed projection: {COMPLETE, UNKNOWN, FAILED}.

    Native NOT_EVALUABLE (B6b) and BLOCKED (B4) fail-closed project to UNKNOWN
    while preserving all original diagnostics verbatim.
    """

    projected: list[RootMapEntry] = []
    for entry in entries:
        if entry.status in (
            ArtifactStatus.COMPLETE,
            ArtifactStatus.UNKNOWN,
            ArtifactStatus.FAILED,
        ):
            projected.append(entry)
        else:
            projected.append(
                RootMapEntry(
                    raw_subject_key=entry.raw_subject_key,
                    status=ArtifactStatus.UNKNOWN,
                    verified_l1_root_id=None,
                    root_mapping_path=(),
                    diagnostics=entry.diagnostics,
                )
            )
    return tuple(projected)


class M04RootMapPortAdapter:
    """Bound adapter exposing exact M05 Contract v0.1.2 M04RootMapPort signature."""

    def __init__(
        self,
        *,
        catalog_snapshot: OfficialL1CatalogSnapshot,
        taxonomy_snapshot: TaxonomyEdgesSnapshot,
        cutoff_at: datetime,
    ) -> None:
        # F-10: cutoff is required injection; no default now().
        self._catalog = catalog_snapshot
        self._taxonomy = taxonomy_snapshot
        self._cutoff_at = cutoff_at

    def resolve_deterministic_roots(
        self,
        *,
        subject_keys: Sequence[str],
        directory_view: DirectorySnapshotView | None,
        purpose: str,
    ) -> tuple[RootMapEntry, ...]:
        cutoff = self._cutoff_at
        req = DeterministicRootMapRequest(
            subject_keys=tuple(subject_keys),
            purpose=purpose,
            cutoff_at=cutoff,
            directory_view=directory_view,
            strict_pit=False,
        )
        resp = resolve_deterministic_root_map(req, catalog_snapshot=self._catalog, taxonomy_snapshot=self._taxonomy)
        return project_entries_for_m05(resp.entries)


# ---------------------------------------------------------------------------
# Cross-Root Union Helper & Deterministic Digest Engine (M04-DIGEST-v2, §5.1)
# ---------------------------------------------------------------------------


def compute_cross_root_deduplicated_stock_union(
    verified_root_scopes: Sequence[VerifiedRootMemberScope],
) -> tuple[str, ...]:
    """Contract §3.2(2): cross-root member stocks must be deduplicated union, never summed."""

    return tuple(
        sorted(
            {
                stock_id
                for scope in verified_root_scopes
                for stock_id in scope.deduplicated_stock_ids
            }
        )
    )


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


def _serialize_time_field(tf: TimeFieldValue) -> dict[str, Any]:
    return {
        "reason": tf.reason,
        "status": tf.status.value,
        "value": to_utc_micro_iso(tf.value) if tf.value is not None else None,
    }


def _serialize_tripartite_timestamps(ts: TripartiteTimestamps) -> dict[str, Any]:
    return {
        "captured_at": _serialize_time_field(ts.captured_at),
        "imported_at": _serialize_time_field(ts.imported_at),
        "source_visible_at": _serialize_time_field(ts.source_visible_at),
    }


def _serialize_producer_authority(pa: ProducerAuthorityRef) -> dict[str, Any]:
    return {
        "authority_id": pa.authority_id,
        "authority_kind": pa.authority_kind.value,
        "authority_version": pa.authority_version,
    }


def _serialize_span_validation(sv: SpanValidationResult) -> dict[str, Any]:
    return {
        "claim_id": sv.claim_id,
        "matched_text": sv.matched_text,
        "reason_code": sv.reason_code,
        "status": sv.status.value,
        "validated_end": sv.validated_end,
        "validated_start": sv.validated_start,
    }


def _serialize_claim_evidence_record(
    rec: JiuyanClaimEvidenceRecord,
) -> dict[str, Any]:
    return {
        "attribution_state": rec.attribution_state.value,
        "batch_id": rec.batch_id,
        "claim_id": rec.claim_id,
        "claim_text": rec.claim_text,
        "group_index": rec.group_index,
        "member_index": rec.member_index,
        "official_member_subject_keys": sorted(set(rec.official_member_subject_keys)),
        "producer_authority": _serialize_producer_authority(rec.producer_authority),
        "queue_type": rec.queue_type.value,
        "span_validation": _serialize_span_validation(rec.span_validation),
        "stock_id": rec.stock_id,
        "timestamps": _serialize_tripartite_timestamps(rec.timestamps),
        "trade_date": rec.trade_date.isoformat(),
        "verified_l1_root_id": rec.verified_l1_root_id,
    }


def _serialize_rejected_record(
    rec: JiuyanRejectedAttributionRecord,
) -> dict[str, Any]:
    return {
        "attribution_state": rec.attribution_state.value,
        "batch_id": rec.batch_id,
        "candidate_l1_root_id": rec.candidate_l1_root_id,
        "claim_id": rec.claim_id,
        "group_index": rec.group_index,
        "member_index": rec.member_index,
        "observed_member_l1_root_ids": sorted(set(rec.observed_member_l1_root_ids)),
        "producer_authority": _serialize_producer_authority(rec.producer_authority),
        "queue_type": rec.queue_type.value,
        "reason_code": rec.reason_code,
        "span_validation": _serialize_span_validation(rec.span_validation),
        "stock_id": rec.stock_id,
        "timestamps": _serialize_tripartite_timestamps(rec.timestamps),
    }


def canonical_digest_preimage(artifact: M04ArtifactUnion) -> bytes:
    """Build exact UTF-8 canonical JSON preimage per M04-DIGEST-v2 (Contract §5.1).

    Explicitly excludes content_digest, outer publish_eligibility, run_id, and correlation_id.
    """

    dir_view_json = directory_view_digest_json(artifact.directory_view)
    cutoff_utc = to_utc_micro_iso(artifact.cutoff_at)
    diags_json = _serialize_diagnostics_for_digest(artifact.diagnostics)

    if isinstance(artifact, SubjectMembershipCoverageManifest):
        sorted_memberships = sorted(
            artifact.memberships, key=lambda m: (m.subject_key, m.stock_id)
        )
        preimage: dict[str, Any] = {
            "absent_within_requested_count": artifact.absent_within_requested_count,
            "artifact_kind": artifact.artifact_kind,
            "artifact_status": artifact.artifact_status.value,
            "contract_version": artifact.contract_version,
            "coverage_scope": artifact.coverage_scope.value,
            "cutoff_at": cutoff_utc,
            "diagnostics": diags_json,
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "directory_request_coverage_ratio": artifact.directory_request_coverage_ratio,
            "directory_view": dir_view_json,
            "enumeration_completeness": artifact.enumeration_completeness.value,
            "full_table_coverage_status": artifact.full_table_coverage_status.value,
            "memberships": [
                {
                    "member_date": m.member_date.isoformat(),
                    "source_batch": m.source_batch,
                    "stock_id": m.stock_id,
                    "subject_key": m.subject_key,
                }
                for m in sorted_memberships
            ],
            "read_semantics": artifact.read_semantics,
            "requested_subject_count": artifact.requested_subject_count,
            "returned_subject_count": artifact.returned_subject_count,
            "trade_date": artifact.trade_date.isoformat(),
        }
    elif isinstance(artifact, OfficialRootFundingScope):
        sorted_scopes = sorted(
            artifact.verified_root_scopes, key=lambda s: s.verified_l1_root_id
        )
        preimage = {
            "artifact_kind": artifact.artifact_kind,
            "artifact_status": artifact.artifact_status.value,
            "contract_version": artifact.contract_version,
            "cross_root_union_rule": artifact.cross_root_union_rule,
            "cutoff_at": cutoff_utc,
            "diagnostics": diags_json,
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "directory_view": dir_view_json,
            "read_semantics": artifact.read_semantics,
            "trade_date": artifact.trade_date.isoformat(),
            "verified_root_scopes": [
                {
                    "deduplicated_stock_ids": sorted(set(s.deduplicated_stock_ids)),
                    "member_subject_keys": sorted(set(s.member_subject_keys)),
                    "verified_l1_root_id": s.verified_l1_root_id,
                }
                for s in sorted_scopes
            ],
        }
    elif isinstance(artifact, JyhfEventEvidenceArtifact):
        sorted_records = sorted(
            artifact.records,
            key=lambda r: (r.event_id, r.raw_subject_key, r.verified_l1_root_id or ""),
        )
        preimage = {
            "artifact_kind": artifact.artifact_kind,
            "artifact_status": artifact.artifact_status.value,
            "contract_version": artifact.contract_version,
            "cutoff_at": cutoff_utc,
            "diagnostics": diags_json,
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "directory_view": dir_view_json,
            "read_semantics": artifact.read_semantics,
            "records": [
                {
                    "diagnostics": _serialize_diagnostics_for_digest(r.diagnostics),
                    "event_id": r.event_id,
                    "raw_subject_key": r.raw_subject_key,
                    "mapping_paths": [list(x) for x in r.mapping_paths],
                    "root_mapping_path": list(r.root_mapping_path),
                    "source": r.source,
                    "status": r.status.value,
                    "timestamps": _serialize_tripartite_timestamps(r.timestamps),
                    "verified_l1_root_id": r.verified_l1_root_id,
                }
                for r in sorted_records
            ],
            "trade_date": artifact.trade_date.isoformat(),
        }
    elif isinstance(artifact, JiuyanEventEvidenceArtifact):
        sorted_conf = sorted(
            artifact.confirmed_queue,
            key=lambda c: (c.claim_id, c.group_index, c.member_index, c.verified_l1_root_id),
        )
        sorted_cand = sorted(
            artifact.candidate_queue,
            key=lambda c: (c.claim_id, c.group_index, c.member_index, c.verified_l1_root_id),
        )
        sorted_rej = sorted(
            artifact.rejected_diagnostics,
            key=lambda r: (
                r.claim_id,
                r.group_index,
                r.member_index,
                r.candidate_l1_root_id or "",
                r.reason_code,
            ),
        )
        preimage = {
            "artifact_kind": artifact.artifact_kind,
            "artifact_status": artifact.artifact_status.value,
            "batch_id": artifact.batch_id,
            "candidate_queue": [
                _serialize_claim_evidence_record(c) for c in sorted_cand
            ],
            "confirmed_queue": [
                _serialize_claim_evidence_record(c) for c in sorted_conf
            ],
            "contract_version": artifact.contract_version,
            "cutoff_at": cutoff_utc,
            "diagnostics": diags_json,
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "directory_view": dir_view_json,
            "producer_authority": _serialize_producer_authority(
                artifact.producer_authority
            ),
            "read_semantics": artifact.read_semantics,
            "rejected_diagnostics": [
                _serialize_rejected_record(r) for r in sorted_rej
            ],
            "trade_date": artifact.trade_date.isoformat(),
        }
    elif isinstance(artifact, JiuyanIndustryLogicEvidenceArtifact):
        sorted_conf = sorted(
            artifact.confirmed_dataset,
            key=lambda c: (c.claim_id, c.group_index, c.member_index, c.verified_l1_root_id),
        )
        sorted_cand = sorted(
            artifact.candidate_dataset,
            key=lambda c: (c.claim_id, c.group_index, c.member_index, c.verified_l1_root_id),
        )
        sorted_rej = sorted(
            artifact.rejected_diagnostics,
            key=lambda r: (
                r.claim_id,
                r.group_index,
                r.member_index,
                r.candidate_l1_root_id or "",
                r.reason_code,
            ),
        )
        preimage = {
            "artifact_kind": artifact.artifact_kind,
            "artifact_status": artifact.artifact_status.value,
            "batch_id": artifact.batch_id,
            "candidate_dataset": [
                _serialize_claim_evidence_record(c) for c in sorted_cand
            ],
            "candidate_eligible_for_formal_mainline": artifact.candidate_eligible_for_formal_mainline,
            "claim_domain": artifact.claim_domain,
            "confirmed_dataset": [
                _serialize_claim_evidence_record(c) for c in sorted_conf
            ],
            "contract_version": artifact.contract_version,
            "cutoff_at": cutoff_utc,
            "diagnostics": diags_json,
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "directory_view": dir_view_json,
            "producer_authority": _serialize_producer_authority(
                artifact.producer_authority
            ),
            "read_semantics": artifact.read_semantics,
            "rejected_diagnostics": [
                _serialize_rejected_record(r) for r in sorted_rej
            ],
            "trade_date": artifact.trade_date.isoformat(),
        }
    else:
        raise TypeError(f"unsupported M04 artifact type: {type(artifact)!r}")

    return _canonical_json(preimage).encode("utf-8")


def compute_content_digest(artifact: M04ArtifactUnion) -> str:
    """Compute 64-char lowercase SHA-256 hex digest per M04-DIGEST-v2."""

    return hashlib.sha256(canonical_digest_preimage(artifact)).hexdigest()


# ---------------------------------------------------------------------------
# M04 -> M12 Mapping, Natural Version Key, Evidence Refs & Digest Verifier (§5.3 & §6.2)
# ---------------------------------------------------------------------------


def derive_scope_version(
    directory_view: DirectorySnapshotView | None,
) -> str | None:
    if directory_view is None:
        return None
    fingerprint = hashlib.sha256(
        _canonical_json(directory_view_digest_json(directory_view)).encode("utf-8")
    ).hexdigest()
    return f"dir:{fingerprint}"


def derive_m04_natural_version_key(artifact: M04ArtifactUnion) -> str:
    """Contract §6.2.3 deterministic natural_version_key (excludes run_id / correlation_id)."""

    slug = M04_ARTIFACT_KEY_SLUGS[artifact.artifact_kind]
    key_spec: dict[str, Any] = {
        "artifact_kind": artifact.artifact_kind,
        "contract_version": artifact.contract_version,
        "cutoff_at_utc": to_utc_micro_iso(artifact.cutoff_at),
        # B-2: full content_digest in the key spec (preimage excludes it,
        # so no cycle); changing only a second path changes both.
        "content_digest": artifact.content_digest,
        "directory_view": directory_view_digest_json(artifact.directory_view),
        "rule_version": M04_RULE_VERSION,
        "trade_date": artifact.trade_date.isoformat(),
    }
    if isinstance(
        artifact, (JiuyanEventEvidenceArtifact, JiuyanIndustryLogicEvidenceArtifact)
    ):
        key_spec["batch_id"] = artifact.batch_id
        key_spec["producer_authority"] = _serialize_producer_authority(
            artifact.producer_authority
        )
    fingerprint = hashlib.sha256(
        _canonical_json(key_spec).encode("utf-8")
    ).hexdigest()[:16]
    return f"m04-{slug}-{artifact.trade_date:%Y%m%d}-{fingerprint}"


def validate_m12_context_for_m04(
    m12_context: ExecutionContext | None,
    request: M04EvidenceRunRequest,
) -> tuple[bool, tuple[Diagnostic, ...]]:
    """Contract §6.2.1 controlled ExecutionContext and VerifiedCallerPrincipal guard."""

    if m12_context is None:
        return False, (
            Diagnostic(
                code="M04_M12_CONTEXT_INVALID",
                message="m12_context is required for M12 handover and must not be None",
                field="m12_context",
            ),
        )
    principal = m12_context.verified_caller_principal
    if principal is None:
        return False, (
            Diagnostic(
                code="M04_M12_CONTEXT_INVALID",
                message="m12_context.verified_caller_principal must be bound by trusted entry",
                field="verified_caller_principal",
            ),
        )

    errors: list[str] = []
    if not isinstance(principal.principal_id, str) or principal.principal_id.strip() != M04_PRODUCER_MODULE:
        errors.append("principal_id must be 'M04'")
    if m12_context.caller_id != M04_PRODUCER_MODULE or m12_context.caller_id != principal.principal_id:
        errors.append("caller_id must match verified_caller_principal.principal_id == 'M04'")
    if (
        m12_context.caller_kind is not CallerKind.CORE_PRODUCER
        or principal.caller_kind is not CallerKind.CORE_PRODUCER
    ):
        errors.append("caller_kind must be CORE_PRODUCER")
    if m12_context.execution_mode is not principal.execution_mode_bound:
        errors.append("execution_mode must match verified_caller_principal.execution_mode_bound")
    if m12_context.execution_mode in READONLY_EXECUTION_MODES:
        errors.append("readonly execution_mode forbids RW writes")
    upper = ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND.get(
        principal.caller_kind, frozenset()
    )
    if not (principal.allowed_write_ports <= upper):
        errors.append("principal.allowed_write_ports exceeds caller_kind upper bound")
    if WritePortKind.RW not in principal.allowed_write_ports:
        errors.append("principal lacks WritePortKind.RW permission")
    if M04_PRODUCER_MODULE not in principal.allowed_producer_modules:
        errors.append("principal lacks 'M04' in allowed_producer_modules")
    allowed_kinds = principal.allowed_artifact_kinds_by_module.get(
        M04_PRODUCER_MODULE, frozenset()
    )
    if not (frozenset(CANONICAL_ARTIFACT_ORDER) <= allowed_kinds):
        errors.append("principal allowed_artifact_kinds_by_module['M04'] incomplete")
    if not isinstance(m12_context.run_id, str) or m12_context.run_id.strip() == "" or m12_context.run_id != request.run_id:
        errors.append("m12_context.run_id must be non-empty and match request.run_id")
    if not isinstance(m12_context.correlation_id, str) or m12_context.correlation_id.strip() == "":
        errors.append("m12_context.correlation_id must be non-empty")
    if m12_context.trade_date != request.trade_date:
        errors.append("m12_context.trade_date must match request.trade_date")
    if (
        not is_valid_aware_datetime(m12_context.cutoff_at)
        or not is_valid_aware_datetime(request.cutoff_at)
        or to_utc_micro_iso(m12_context.cutoff_at) != to_utc_micro_iso(request.cutoff_at)
    ):
        errors.append("m12_context.cutoff_at must be aware and UTC-equal to request.cutoff_at")
    if m12_context.read_semantics != "CURRENT_READ":
        errors.append("m12_context.read_semantics must be 'CURRENT_READ'")
    if m12_context.purpose != request.purpose:
        errors.append("m12_context.purpose must match request.purpose")
    if m12_context.plan_id is not None or m12_context.plan_version is not None:
        errors.append("RW core producer context must have plan_id=None and plan_version=None")

    if errors:
        return False, (
            Diagnostic(
                code="M04_M12_CONTEXT_INVALID",
                message="; ".join(errors),
                field="m12_context",
            ),
        )
    return True, ()


def build_m04_evidence_refs(
    *,
    artifact: M04ArtifactUnion,
    dir_quality: str,
    mem_quality: str,
    jyhf_quality: str,
    jiuyan_quality: str,
    manifest: SubjectMembershipCoverageManifest,
    jiuyan_prep: JiuyanPrepRecord,
) -> tuple[EvidenceRef, ...]:
    """Contract §6.2.4 deterministic non-empty EvidenceRef builder (run_id excluded)."""

    slug = M04_ARTIFACT_KEY_SLUGS[artifact.artifact_kind]
    day_str = f"{artifact.trade_date:%Y%m%d}"
    adapter_ver = f"{M01_CONTRACT_VERSION_BOUND}/{M04_RULE_VERSION}"
    dir_orig = (
        derive_scope_version(artifact.directory_view)
        if artifact.directory_view is not None
        else "dir:UNSPECIFIED_VIEW"
    )
    dir_note = (
        f"M01_THEME_DIRECTORY quality={dir_quality}; L2/L3 identity only"
        if dir_quality in _LIMITED_SOURCE_QUALITIES
        else None
    )
    if artifact.directory_view is None:
        dir_note = "; ".join(x for x in (
            dir_note, "directory_view unspecified; no stable snapshot ref") if x)
    ev_dir = EvidenceRef(
        evidence_id=f"ev:m04:{slug}:dir:{day_str}",
        source_system="M01_THEME_DIRECTORY",
        source_original_id=dir_orig,
        cutoff_at=artifact.cutoff_at,
        source_quality=dir_quality,
        adapter_or_rule_version=adapter_ver,
        license_and_retention_class=(
            "INTERNAL_READONLY_M01_FACT"
            if dir_quality not in ("BLOCKED", "FAILED")
            else "UNAVAILABLE_SOURCE_AUDIT_NOTE"
        ),
        # Stage 2: content identity of the bound dual snapshot, so a clean
        # directory read still carries a stable ref into real M12.
        snapshot_or_stable_ref=dir_orig if artifact.directory_view is not None else None,
        verification_limit_note=dir_note,
    )

    mem_notes: list[str] = []
    if manifest.coverage_scope is CoverageScope.DIRECTORY_ENUMERABLE_ONLY:
        mem_notes.append(
            "DIRECTORY_ENUMERABLE_ONLY; full_table_coverage_status=UNKNOWN (OPEN-M04-03)"
        )
    if isinstance(artifact, OfficialRootFundingScope) and len(artifact.verified_root_scopes) == 0:
        mem_notes.append(
            "M04_NO_VERIFIED_L1_ROOT_FOR_SCOPE"
        )
    if mem_quality in _LIMITED_SOURCE_QUALITIES and not mem_notes:
        mem_notes.append(f"M01_THEME_MEMBERS quality={mem_quality}")
    if not mem_notes:
        mem_notes.append("CURRENT_READ members; no stable snapshot ref")
    ev_mem = EvidenceRef(
        evidence_id=f"ev:m04:{slug}:mem:{day_str}",
        source_system="M01_THEME_MEMBERS",
        source_original_id=(
            f"members:{artifact.trade_date:%Y-%m-%d}:req={manifest.requested_subject_count}"
        ),
        cutoff_at=artifact.cutoff_at,
        source_quality=mem_quality,
        adapter_or_rule_version=adapter_ver,
        license_and_retention_class=(
            "INTERNAL_READONLY_M01_FACT"
            if mem_quality not in ("BLOCKED", "FAILED")
            else "UNAVAILABLE_SOURCE_AUDIT_NOTE"
        ),
        verification_limit_note="; ".join(mem_notes) if mem_notes else None,
    )

    refs: list[EvidenceRef]
    if isinstance(
        artifact, (SubjectMembershipCoverageManifest, OfficialRootFundingScope)
    ):
        refs = [ev_dir, ev_mem]
    elif isinstance(artifact, JyhfEventEvidenceArtifact):
        jyhf_unavail = jyhf_quality in ("BLOCKED", "FAILED")
        jyhf_note: str | None = None
        if jyhf_quality == "BLOCKED":
            jyhf_note = "M04_JYHF_EVENT_PORT_UNAVAILABLE (OPEN-M04-01)"
        elif jyhf_quality in _LIMITED_SOURCE_QUALITIES:
            jyhf_note = f"M01_JYHF_MATCHED_EVENTS quality={jyhf_quality} (OPEN-M04-01)"
        else:
            jyhf_note = "CURRENT_READ JYHF events; no stable snapshot ref"
        ev_jyhf = EvidenceRef(
            evidence_id=f"ev:m04:{slug}:jyhf:{day_str}",
            source_system="M01_JYHF_MATCHED_EVENTS",
            source_original_id=f"jyhf_events:{artifact.trade_date:%Y-%m-%d}",
            cutoff_at=artifact.cutoff_at,
            source_quality=jyhf_quality,
            adapter_or_rule_version=adapter_ver,
            license_and_retention_class=(
                "UNAVAILABLE_SOURCE_AUDIT_NOTE"
                if jyhf_unavail
                else "INTERNAL_READONLY_M01_FACT"
            ),
            snapshot_or_stable_ref=None,
            content_hash=None,
            verification_limit_note=jyhf_note,
        )
        refs = [ev_dir, ev_jyhf]
    elif isinstance(
        artifact, (JiuyanEventEvidenceArtifact, JiuyanIndustryLogicEvidenceArtifact)
    ):
        jiuyan_notes: list[str] = []
        if jiuyan_prep.batch_id is None or jiuyan_prep.batch_id.strip() == "":
            jiuyan_notes.append("EXPLICIT_VERSION_REQUIRED: missing jiuyan_batch_id")
        if jiuyan_quality in _LIMITED_SOURCE_QUALITIES:
            jiuyan_notes.append(f"M01_JIUYAN_BATCH quality={jiuyan_quality}")
        if (
            jiuyan_prep.timestamps.source_visible_at.status is not FieldStatus.VALID
            or jiuyan_prep.timestamps.captured_at.status is not FieldStatus.VALID
        ):
            jiuyan_notes.append(
                "source_visible_at/captured_at=UNKNOWN (OPEN-M04-04)"
            )
        if artifact.producer_authority.authority_kind is ProducerAuthorityKind.NOT_ENABLED:
            jiuyan_notes.append(
                "M04_S_LEG_NOT_ENABLED; S-leg NOT_EVALUABLE (OPEN-M04-06)"
            )
        event_time = (
            jiuyan_prep.timestamps.source_visible_at.value
            if jiuyan_prep.timestamps.source_visible_at.status is FieldStatus.VALID
            else None
        )
        imported_val = (
            jiuyan_prep.timestamps.imported_at.value
            if jiuyan_prep.timestamps.imported_at.status is FieldStatus.VALID
            else None
        )
        ev_jiuyan = EvidenceRef(
            evidence_id=f"ev:m04:{slug}:jiuyan:{day_str}",
            source_system="M01_JIUYAN_BATCH",
            source_original_id=jiuyan_prep.batch_id or "MISSING_BATCH_ID",
            cutoff_at=artifact.cutoff_at,
            source_quality=jiuyan_quality,
            adapter_or_rule_version=adapter_ver,
            license_and_retention_class=(
                "UNAVAILABLE_SOURCE_AUDIT_NOTE"
                if jiuyan_quality in ("BLOCKED", "FAILED")
                else "INTERNAL_READONLY_M01_FACT"
            ),
            input_batch_or_revision=jiuyan_prep.batch_id,
            snapshot_or_stable_ref=jiuyan_prep.batch_id,
            event_time=event_time,
            visible_or_imported_at=imported_val,
            content_hash=jiuyan_prep.source_sha256,
            verification_limit_note="; ".join(jiuyan_notes) if jiuyan_notes else None,
        )
        refs = [ev_dir, ev_mem, ev_jiuyan]
    else:
        raise TypeError(f"unsupported artifact type: {type(artifact)!r}")

    return tuple(sorted(refs, key=lambda r: r.evidence_id))


def derive_m04_limitations_and_disclosures(
    artifact: M04ArtifactUnion,
) -> tuple[str, ...]:
    items = {d.code for d in artifact.diagnostics if d.code.strip() != ""}
    if isinstance(artifact, SubjectMembershipCoverageManifest):
        if artifact.coverage_scope is CoverageScope.DIRECTORY_ENUMERABLE_ONLY:
            items.add("OPEN-M04-03")
    elif isinstance(artifact, JyhfEventEvidenceArtifact):
        if artifact.artifact_status is ArtifactStatus.BLOCKED:
            items.add("OPEN-M04-01")
    elif isinstance(
        artifact, (JiuyanEventEvidenceArtifact, JiuyanIndustryLogicEvidenceArtifact)
    ):
        if artifact.producer_authority.authority_kind is ProducerAuthorityKind.NOT_ENABLED:
            items.add("OPEN-M04-06")
        elif artifact.producer_authority.authority_kind is ProducerAuthorityKind.RESEARCH_AGENT:
            # 13-item ruling item 6: research isolation stays explicit;
            # OPEN-M04-06/07 are not closed by the research path.
            items.update({"RESEARCH_ISOLATED", "OPEN-M04-06", "OPEN-M04-07",
                          "GOLD_PENDING"})
    return tuple(sorted(items))


_derive_limitations_and_disclosures = derive_m04_limitations_and_disclosures


def derive_m04_parameter_version(artifact: M04ArtifactUnion) -> str | None:
    """One derivation shared by shadow mapping, real adapter and verifier."""
    if isinstance(
        artifact, (JiuyanEventEvidenceArtifact, JiuyanIndustryLogicEvidenceArtifact)
    ):
        pa = artifact.producer_authority
        if pa.authority_kind is not ProducerAuthorityKind.NOT_ENABLED:
            return f"{pa.authority_kind.value}:{pa.authority_id}:{pa.authority_version or ''}"
    return None


def build_m12_artifact_save_request(
    *,
    artifact: M04ArtifactUnion,
    m12_context: ExecutionContext,
    evidence_refs: tuple[EvidenceRef, ...],
    parent_version_ref: str | None = None,
) -> ArtifactSaveRequest:
    """Contract §6.2.2 deterministic mapping from M04 artifact to M12 RW ArtifactSaveRequest.

    Never fabricates or mutates m12_context.verified_caller_principal.
    """

    if artifact.artifact_kind not in CANONICAL_ARTIFACT_ORDER:
        raise ValueError(f"unknown M04 artifact_kind: {artifact.artifact_kind!r}")
    if artifact.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
        raise ValueError("digest_publish_eligibility must never be NOT_PUBLISHED")
    if parent_version_ref is not None:
        token = parent_version_ref.strip().lower()
        if token == "" or token in FORBIDDEN_IMPLICIT_VERSION_TOKENS:
            raise ValueError(
                f"invalid parent_version_ref: {parent_version_ref!r}"
            )

    parameter_version = derive_m04_parameter_version(artifact)

    return ArtifactSaveRequest(
        context=m12_context,
        operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW,
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module=M04_PRODUCER_MODULE,
        artifact_kind=artifact.artifact_kind,
        natural_version_key=derive_m04_natural_version_key(artifact),
        subject_ref=M04_ARTIFACT_SUBJECT_REFS[artifact.artifact_kind],
        trade_date=artifact.trade_date,
        cutoff_at=artifact.cutoff_at,
        read_semantics=artifact.read_semantics,
        contract_version=artifact.contract_version,
        rule_version=M04_RULE_VERSION,
        digest_schema_version=artifact.digest_schema_version,
        content_digest=artifact.content_digest,
        artifact_status=artifact.artifact_status,
        digest_publish_eligibility=artifact.digest_publish_eligibility,
        payload_envelope=artifact,
        evidence_refs=tuple(sorted(evidence_refs, key=lambda e: e.evidence_id)),
        upstream_pinned_refs=(),
        handover_edges=(),
        scope_version=derive_scope_version(artifact.directory_view),
        parent_version_ref=parent_version_ref,
        parameter_version=parameter_version,
        limitations_and_open_disclosures=_derive_limitations_and_disclosures(artifact),
        plan_id=None,
        plan_version=None,
        scope_tag=None,
        filter_rationale_refs=(),
        pool_change_refs=(),
        report_type=None,
        template_version=None,
        referenced_pinned_versions=(),
        approval_state=None,
        stale_flag=None,
        human_confirmation_refs=(),
        contains_formal_state_mutation_intent=False,
    )


class M04DigestVerifier(M12DigestVerifierProtocol):
    """M04-DIGEST-v2 verifier implementing M12DigestVerifierProtocol (Contract §5.3(3))."""

    def __init__(self, expected_payload_type: type) -> None:
        self._expected_payload_type = expected_payload_type

    def verify_payload_and_metadata(
        self,
        *,
        request: ArtifactSaveRequest,
    ) -> PayloadIntegrityCheckResult:
        payload = request.payload_envelope
        # 1. Exact payload type check
        if type(payload) is not self._expected_payload_type:
            return PayloadIntegrityCheckResult(
                is_valid=False,
                verified_digest=None,
                error_code="M12_METADATA_PAYLOAD_MISMATCH",
                diagnostics=(
                    Diagnostic(
                        code="M12_METADATA_PAYLOAD_MISMATCH",
                        message=(
                            f"payload type {type(payload).__name__} does not match expected "
                            f"{self._expected_payload_type.__name__}"
                        ),
                    ),
                ),
            )

        # 2. Tamper-proof digest recomputation
        try:
            verified_digest = compute_content_digest(payload)
        except Exception as exc:
            return PayloadIntegrityCheckResult(
                is_valid=False,
                verified_digest=None,
                error_code="M12_DIGEST_PAYLOAD_MISMATCH",
                diagnostics=(
                    Diagnostic(
                        code="M12_DIGEST_PAYLOAD_MISMATCH",
                        message=f"digest recomputation failed: {type(exc).__name__}",
                    ),
                ),
            )

        if (
            verified_digest != request.content_digest
            or verified_digest != payload.content_digest
        ):
            return PayloadIntegrityCheckResult(
                is_valid=False,
                verified_digest=verified_digest,
                error_code="M12_DIGEST_PAYLOAD_MISMATCH",
                diagnostics=(
                    Diagnostic(
                        code="M12_DIGEST_PAYLOAD_MISMATCH",
                        message="recomputed M04-DIGEST-v2 digest does not match request or payload content_digest",
                    ),
                ),
            )

        # 3. External attribution metadata consistency check
        metadata_mismatches: list[str] = []
        if request.operation_channel is not OperationChannel.RW_SAVE:
            metadata_mismatches.append("operation_channel != RW_SAVE")
        if request.target_write_port is not WritePortKind.RW:
            metadata_mismatches.append("target_write_port != RW")
        if request.asset_category is not AssetCategory.CORE_AUTHORITATIVE:
            metadata_mismatches.append("asset_category != CORE_AUTHORITATIVE")
        if request.authority_class is not AuthorityClass.CORE_AUTHORITATIVE_RESEARCH:
            metadata_mismatches.append("authority_class != CORE_AUTHORITATIVE_RESEARCH")
        if request.producer_module != M04_PRODUCER_MODULE:
            metadata_mismatches.append("producer_module != M04")
        if request.artifact_kind != payload.artifact_kind or request.artifact_kind not in CANONICAL_ARTIFACT_ORDER:
            metadata_mismatches.append("artifact_kind mismatch")
        expected_subject_ref = M04_ARTIFACT_SUBJECT_REFS.get(payload.artifact_kind)
        if request.subject_ref != expected_subject_ref:
            metadata_mismatches.append("subject_ref mismatch")
        if request.trade_date != payload.trade_date:
            metadata_mismatches.append("trade_date mismatch")
        if (
            not is_valid_aware_datetime(request.cutoff_at)
            or not is_valid_aware_datetime(payload.cutoff_at)
            or to_utc_micro_iso(request.cutoff_at) != to_utc_micro_iso(payload.cutoff_at)
        ):
            metadata_mismatches.append("cutoff_at mismatch")
        if request.read_semantics != "CURRENT_READ" or payload.read_semantics != "CURRENT_READ":
            metadata_mismatches.append("read_semantics must be CURRENT_READ")
        if request.contract_version != payload.contract_version:
            metadata_mismatches.append("contract_version mismatch")
        if request.rule_version != M04_RULE_VERSION:
            metadata_mismatches.append("rule_version mismatch")
        if (
            request.digest_schema_version != DIGEST_SCHEMA_VERSION
            or payload.digest_schema_version != DIGEST_SCHEMA_VERSION
        ):
            metadata_mismatches.append("digest_schema_version mismatch")
        if request.artifact_status is not payload.artifact_status:
            metadata_mismatches.append("artifact_status mismatch")
        if (
            request.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED
            or request.digest_publish_eligibility is not payload.digest_publish_eligibility
        ):
            metadata_mismatches.append("digest_publish_eligibility mismatch or NOT_PUBLISHED")
        if request.natural_version_key != derive_m04_natural_version_key(payload):
            metadata_mismatches.append("natural_version_key mismatch")
        if request.scope_version != derive_scope_version(payload.directory_view):
            metadata_mismatches.append("scope_version mismatch")
        if request.plan_id is not None or request.plan_version is not None:
            metadata_mismatches.append("plan_id/plan_version must be None for RW")
        if request.upstream_pinned_refs != ():
            metadata_mismatches.append("upstream_pinned_refs must be empty")
        if request.handover_edges != ():
            metadata_mismatches.append("handover_edges must be empty")
        if request.contains_formal_state_mutation_intent is not False:
            metadata_mismatches.append("contains_formal_state_mutation_intent must be False")

        # 4. EvidenceRef completeness check
        if len(request.evidence_refs) < 1:
            metadata_mismatches.append("evidence_refs must be non-empty")
        for ev in request.evidence_refs:
            if (
                not ev.evidence_id.strip()
                or not ev.source_system.strip()
                or not ev.source_original_id.strip()
                or not ev.source_quality.strip()
                or not ev.adapter_or_rule_version.strip()
                or not ev.license_and_retention_class.strip()
                or not is_valid_aware_datetime(ev.cutoff_at)
            ):
                metadata_mismatches.append(f"invalid EvidenceRef {ev.evidence_id!r}")
            if ev.event_time is not None and not is_valid_aware_datetime(ev.event_time):
                metadata_mismatches.append(f"naive event_time in {ev.evidence_id!r}")
            if ev.visible_or_imported_at is not None and not is_valid_aware_datetime(
                ev.visible_or_imported_at
            ):
                metadata_mismatches.append(
                    f"naive visible_or_imported_at in {ev.evidence_id!r}"
                )
            if (
                ev.source_quality in _LIMITED_SOURCE_QUALITIES
                or ev.license_and_retention_class == "UNAVAILABLE_SOURCE_AUDIT_NOTE"
            ) and (
                ev.verification_limit_note is None
                or ev.verification_limit_note.strip() == ""
            ):
                metadata_mismatches.append(
                    f"limited/unavailable EvidenceRef {ev.evidence_id!r} requires verification_limit_note"
                )

        if metadata_mismatches:
            return PayloadIntegrityCheckResult(
                is_valid=False,
                verified_digest=verified_digest,
                error_code="M12_METADATA_PAYLOAD_MISMATCH",
                diagnostics=(
                    Diagnostic(
                        code="M12_METADATA_PAYLOAD_MISMATCH",
                        message="; ".join(metadata_mismatches),
                    ),
                ),
            )

        return PayloadIntegrityCheckResult(
            is_valid=True,
            verified_digest=verified_digest,
            error_code=None,
            diagnostics=(),
        )


class M04DigestVerifierRegistry:
    """5-tuple M04-DIGEST-v2 verifier dispatch registry aligned with M12 OPEN-M12-05."""

    def __init__(self, *, register_frozen_m04: bool = False) -> None:
        self._verifiers: dict[tuple[str, str, str], M12DigestVerifierProtocol] = {}
        if register_frozen_m04:
            for kind, payload_cls in _EXPECTED_PAYLOAD_TYPES.items():
                self._verifiers[(M04_PRODUCER_MODULE, kind, DIGEST_SCHEMA_VERSION)] = (
                    M04DigestVerifier(payload_cls)
                )

    def register(
        self,
        route_key: tuple[str, str, str],
        verifier: M12DigestVerifierProtocol,
    ) -> None:
        self._verifiers[route_key] = verifier

    def registered_routes(self) -> tuple[tuple[str, str, str], ...]:
        return tuple(sorted(self._verifiers.keys()))

    def verify(self, request: ArtifactSaveRequest) -> PayloadIntegrityCheckResult:
        route_key = (
            request.producer_module,
            request.artifact_kind,
            request.digest_schema_version,
        )
        verifier = self._verifiers.get(route_key)
        if verifier is None:
            return PayloadIntegrityCheckResult(
                is_valid=False,
                verified_digest=None,
                error_code="M12_DIGEST_VERIFIER_UNFROZEN",
                diagnostics=(
                    Diagnostic(
                        code="M12_DIGEST_VERIFIER_UNFROZEN",
                        message=f"no frozen digest verifier registered for route {route_key!r} (OPEN-M12-05)",
                    ),
                ),
            )
        return verifier.verify_payload_and_metadata(request=request)


def apply_handover_receipt(
    artifact: M04ArtifactUnion,
    receipt: HandoverReceipt | None,
    *,
    exception_message: str | None = None,
    context_diagnostics: tuple[Diagnostic, ...] = (),
) -> tuple[M04ArtifactUnion, ArtifactHandoverResult]:
    """Proof E(2): VALID_SAVED_TRIPLE vs strict COMPLEMENT_FAILURE without mutating digest/status."""

    if context_diagnostics:
        copy_art = replace(artifact, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return copy_art, ArtifactHandoverResult(
            artifact_kind=artifact.artifact_kind,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            handover_diagnostics=_dedup_sort_diagnostics(context_diagnostics),
        )

    if exception_message is not None:
        copy_art = replace(artifact, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return copy_art, ArtifactHandoverResult(
            artifact_kind=artifact.artifact_kind,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            handover_diagnostics=(
                Diagnostic(
                    code="M04_M12_SAVE_FAILED",
                    message=f"M12 save_m04_artifact raised exception: {exception_message}",
                ),
            ),
        )

    if receipt is None:
        copy_art = replace(artifact, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return copy_art, ArtifactHandoverResult(
            artifact_kind=artifact.artifact_kind,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            handover_diagnostics=(
                Diagnostic(
                    code="M04_M12_SAVE_FAILED",
                    message="M12 save_m04_artifact returned None",
                ),
            ),
        )

    if receipt.save_status is not SaveStatus.SAVED:
        diags = list(receipt.diagnostics)
        code = receipt.error_code or "M04_M12_SAVE_FAILED"
        if not any(d.code == code for d in diags):
            diags.append(
                Diagnostic(
                    code=code,
                    message=f"M12 handover failed with save_status={receipt.save_status.value}",
                )
            )
        copy_art = replace(artifact, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return copy_art, ArtifactHandoverResult(
            artifact_kind=artifact.artifact_kind,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            handover_diagnostics=_dedup_sort_diagnostics(diags),
        )

    if (
        receipt.pinned_version_ref is None
        or not isinstance(receipt.pinned_version_ref, str)
        or receipt.pinned_version_ref.strip() == ""
    ):
        diags = list(receipt.diagnostics)
        diags.append(
            Diagnostic(
                code="M04_HANDOVER_BLANK_VERSION_REF",
                message="M12 returned SAVED with None or blank pinned_version_ref",
            )
        )
        copy_art = replace(artifact, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return copy_art, ArtifactHandoverResult(
            artifact_kind=artifact.artifact_kind,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            handover_diagnostics=_dedup_sort_diagnostics(diags),
        )

    if receipt.echoed_content_digest != artifact.content_digest:
        diags = list(receipt.diagnostics)
        diags.append(
            Diagnostic(
                code="M04_HANDOVER_DIGEST_MISMATCH",
                message="M12 echoed_content_digest does not match artifact.content_digest",
            )
        )
        copy_art = replace(artifact, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return copy_art, ArtifactHandoverResult(
            artifact_kind=artifact.artifact_kind,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            handover_diagnostics=_dedup_sort_diagnostics(diags),
        )

    # VALID_SAVED_TRIPLE satisfied
    return artifact, ArtifactHandoverResult(
        artifact_kind=artifact.artifact_kind,
        save_status=SaveStatus.SAVED,
        pinned_version_ref=receipt.pinned_version_ref,
        publish_eligibility=artifact.publish_eligibility,
        handover_diagnostics=_dedup_sort_diagnostics(receipt.diagnostics),
    )


# ---------------------------------------------------------------------------
# Internal Builders for C4, C5, C6-Prep, C6-A, C6-B, and S2 Strict-PIT Objects
# ---------------------------------------------------------------------------


def _build_strict_pit_output(request: M04EvidenceRunRequest) -> M04EvidenceRunOutput:
    """Contract §2.3(4) S2: all 6 optional objects materialized with UNKNOWN / PIT_REJECTED / WITHHELD."""

    pit_diag = Diagnostic(
        code="M04_STRICT_PIT_REJECTED",
        message="Phase 1A runs exclusively under CURRENT_READ; strict_pit=True is rejected",
        field="strict_pit",
    )
    pit_time = TimeFieldValue(
        value=None, status=FieldStatus.UNKNOWN, reason="M04_STRICT_PIT_REJECTED"
    )
    pit_ts = TripartiteTimestamps(
        source_visible_at=pit_time,
        captured_at=pit_time,
        imported_at=pit_time,
    )
    prep = JiuyanPrepRecord(
        trade_date=request.trade_date,
        batch_id=request.jiuyan_batch_id,
        source_sha256=None,
        timestamps=pit_ts,
        group_count=None,
        member_count=None,
        recall_coverage_scope=CoverageScope.DIRECTORY_ENUMERABLE_ONLY,
        status=ArtifactStatus.UNKNOWN,
        diagnostics=(pit_diag,),
    )
    not_enabled_pa = ProducerAuthorityRef(ProducerAuthorityKind.NOT_ENABLED)

    manifest_tmp = SubjectMembershipCoverageManifest(
        artifact_kind="SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST",
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        directory_view=request.directory_view,
        read_semantics="PIT_REJECTED",
        contract_version=request.contract_version,
        artifact_status=ArtifactStatus.UNKNOWN,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        publish_eligibility=PublishEligibility.WITHHELD,
        requested_subject_count=0,
        returned_subject_count=0,
        absent_within_requested_count=0,
        enumeration_completeness=FieldStatus.UNKNOWN,
        coverage_scope=CoverageScope.DIRECTORY_ENUMERABLE_ONLY,
        directory_request_coverage_ratio=None,
        full_table_coverage_status=FieldStatus.UNKNOWN,
        memberships=(),
        content_digest="",
        diagnostics=(pit_diag,),
    )
    manifest = replace(manifest_tmp, content_digest=compute_content_digest(manifest_tmp))

    scope_tmp = OfficialRootFundingScope(
        artifact_kind="OFFICIAL_ROOT_FUNDING_SCOPE",
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        directory_view=request.directory_view,
        read_semantics="PIT_REJECTED",
        contract_version=request.contract_version,
        artifact_status=ArtifactStatus.UNKNOWN,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        publish_eligibility=PublishEligibility.WITHHELD,
        verified_root_scopes=(),
        cross_root_union_rule=CROSS_ROOT_UNION_RULE,
        content_digest="",
        diagnostics=(pit_diag,),
    )
    funding_scope = replace(scope_tmp, content_digest=compute_content_digest(scope_tmp))

    p1_tmp = JyhfEventEvidenceArtifact(
        artifact_kind="JYHF_EVENT_EVIDENCE",
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        directory_view=request.directory_view,
        read_semantics="PIT_REJECTED",
        contract_version=request.contract_version,
        artifact_status=ArtifactStatus.UNKNOWN,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        publish_eligibility=PublishEligibility.WITHHELD,
        records=(),
        content_digest="",
        diagnostics=(pit_diag,),
    )
    p1 = replace(p1_tmp, content_digest=compute_content_digest(p1_tmp))

    p2_tmp = JiuyanEventEvidenceArtifact(
        artifact_kind="JIUYAN_EVENT_EVIDENCE",
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        batch_id=request.jiuyan_batch_id,
        directory_view=request.directory_view,
        read_semantics="PIT_REJECTED",
        contract_version=request.contract_version,
        producer_authority=not_enabled_pa,
        artifact_status=ArtifactStatus.UNKNOWN,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        publish_eligibility=PublishEligibility.WITHHELD,
        confirmed_queue=(),
        candidate_queue=(),
        rejected_diagnostics=(),
        content_digest="",
        diagnostics=(pit_diag,),
    )
    p2 = replace(p2_tmp, content_digest=compute_content_digest(p2_tmp))

    p3_tmp = JiuyanIndustryLogicEvidenceArtifact(
        artifact_kind="JIUYAN_INDUSTRY_LOGIC_EVIDENCE",
        claim_domain=INDUSTRY_LOGIC_CLAIM_DOMAIN,
        candidate_eligible_for_formal_mainline=False,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        batch_id=request.jiuyan_batch_id,
        directory_view=request.directory_view,
        read_semantics="PIT_REJECTED",
        contract_version=request.contract_version,
        producer_authority=not_enabled_pa,
        artifact_status=ArtifactStatus.UNKNOWN,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        publish_eligibility=PublishEligibility.WITHHELD,
        confirmed_dataset=(),
        candidate_dataset=(),
        rejected_diagnostics=(),
        content_digest="",
        diagnostics=(pit_diag,),
    )
    p3 = replace(p3_tmp, content_digest=compute_content_digest(p3_tmp))

    handover_results = tuple(
        ArtifactHandoverResult(
            artifact_kind=kind,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            publish_eligibility=PublishEligibility.WITHHELD,
            handover_diagnostics=(),
        )
        for kind in CANONICAL_ARTIFACT_ORDER
    )

    return M04EvidenceRunOutput(
        run_id=request.run_id,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        job_status=ArtifactStatus.COMPLETE,
        jiuyan_prep=prep,
        membership_manifest=manifest,
        official_root_funding_scope=funding_scope,
        jyhf_event_evidence=p1,
        jiuyan_event_evidence=p2,
        jiuyan_industry_logic_evidence=p3,
        handover_results=handover_results,
        job_diagnostics=(pit_diag,),
    )


def _evaluate_jiuyan_prep(
    *,
    request: M04EvidenceRunRequest,
    q_dir: ArtifactStatus,
    q_mem: ArtifactStatus,
    jiuyan_result: ReadResult[JiuyanBatchRow] | None,
    jiuyan_exception: str | None,
    coverage_scope: CoverageScope,
    enumeration_completeness: FieldStatus,
    source_visible_override: TimeFieldValue | None,
    captured_at_override: TimeFieldValue | None,
) -> tuple[JiuyanPrepRecord, JiuyanBatchRow | None, str]:
    """Build C6-Prep shared M-leg record per Proof D.2 Step 1."""

    default_sv = (
        source_visible_override
        if source_visible_override is not None
        else _unknown_time_field()
    )
    default_cap = (
        captured_at_override
        if captured_at_override is not None
        else _unknown_time_field()
    )
    default_imp_unknown = _unknown_time_field("M04_JIUYAN_BATCH_UNAVAILABLE")

    # 1. Explicit batch_id required (unless upstream dir/mem FAILED)
    if (
        jiuyan_exception is not None
        or q_dir is ArtifactStatus.FAILED
        or q_mem is ArtifactStatus.FAILED
    ):
        fail_msg = jiuyan_exception or "upstream directory/members read FAILED"
        diag = Diagnostic(
            code="FAILED_SOURCE",
            message=f"C6-Prep upstream read failed: {fail_msg}",
            field="jiuyan_batch",
        )
        return (
            JiuyanPrepRecord(
                trade_date=request.trade_date,
                batch_id=request.jiuyan_batch_id,
                source_sha256=None,
                timestamps=TripartiteTimestamps(
                    source_visible_at=TimeFieldValue(None, FieldStatus.FAILED, "FAILED_SOURCE"),
                    captured_at=TimeFieldValue(None, FieldStatus.FAILED, "FAILED_SOURCE"),
                    imported_at=TimeFieldValue(None, FieldStatus.FAILED, "FAILED_SOURCE"),
                ),
                group_count=None,
                member_count=None,
                recall_coverage_scope=coverage_scope,
                status=ArtifactStatus.FAILED,
                diagnostics=(diag,),
            ),
            None,
            "FAILED",
        )

    if request.jiuyan_batch_id is None or request.jiuyan_batch_id.strip() == "":
        diag = Diagnostic(
            code="EXPLICIT_VERSION_REQUIRED",
            message="jiuyan_batch_id is required; batches are never merged",
            field="jiuyan_batch_id",
        )
        return (
            JiuyanPrepRecord(
                trade_date=request.trade_date,
                batch_id=None,
                source_sha256=None,
                timestamps=TripartiteTimestamps(
                    source_visible_at=TimeFieldValue(None, FieldStatus.BLOCKED, "EXPLICIT_VERSION_REQUIRED"),
                    captured_at=TimeFieldValue(None, FieldStatus.BLOCKED, "EXPLICIT_VERSION_REQUIRED"),
                    imported_at=TimeFieldValue(None, FieldStatus.BLOCKED, "EXPLICIT_VERSION_REQUIRED"),
                ),
                group_count=None,
                member_count=None,
                recall_coverage_scope=coverage_scope,
                status=ArtifactStatus.BLOCKED,
                diagnostics=(diag,),
            ),
            None,
            "BLOCKED",
        )

    if jiuyan_result is None:
        diag = Diagnostic(
            code="FAILED_SOURCE",
            message="read_jiuyan_batch returned None",
            field="jiuyan_batch",
        )
        return (
            JiuyanPrepRecord(
                trade_date=request.trade_date,
                batch_id=request.jiuyan_batch_id,
                source_sha256=None,
                timestamps=TripartiteTimestamps(
                    source_visible_at=TimeFieldValue(None, FieldStatus.FAILED, "FAILED_SOURCE"),
                    captured_at=TimeFieldValue(None, FieldStatus.FAILED, "FAILED_SOURCE"),
                    imported_at=TimeFieldValue(None, FieldStatus.FAILED, "FAILED_SOURCE"),
                ),
                group_count=None,
                member_count=None,
                recall_coverage_scope=coverage_scope,
                status=ArtifactStatus.FAILED,
                diagnostics=(diag,),
            ),
            None,
            "FAILED",
        )

    q_jiuyan = map_m01_quality(jiuyan_result.quality)
    jiuyan_diags = list(jiuyan_result.diagnostics)

    # Check FAILED in jiuyan or any field
    if (
        q_jiuyan is ArtifactStatus.FAILED
        or default_sv.status is FieldStatus.FAILED
        or default_cap.status is FieldStatus.FAILED
        or enumeration_completeness is FieldStatus.FAILED
    ):
        if not jiuyan_diags:
            jiuyan_diags.append(
                Diagnostic(
                    code="FAILED_SOURCE",
                    message="read_jiuyan_batch returned FAILED",
                    field="jiuyan_batch",
                )
            )
        return (
            JiuyanPrepRecord(
                trade_date=request.trade_date,
                batch_id=request.jiuyan_batch_id,
                source_sha256=None,
                timestamps=TripartiteTimestamps(
                    source_visible_at=default_sv,
                    captured_at=default_cap,
                    imported_at=TimeFieldValue(None, FieldStatus.FAILED, "FAILED_SOURCE"),
                ),
                group_count=None,
                member_count=None,
                recall_coverage_scope=coverage_scope,
                status=ArtifactStatus.FAILED,
                diagnostics=_dedup_sort_diagnostics(jiuyan_diags),
            ),
            None,
            "FAILED",
        )

    # Check BLOCKED in jiuyan, dir, mem, or any field
    if (
        q_jiuyan is ArtifactStatus.BLOCKED
        or q_dir is ArtifactStatus.BLOCKED
        or q_mem is ArtifactStatus.BLOCKED
        or default_sv.status is FieldStatus.BLOCKED
        or default_cap.status is FieldStatus.BLOCKED
        or enumeration_completeness is FieldStatus.BLOCKED
    ):
        return (
            JiuyanPrepRecord(
                trade_date=request.trade_date,
                batch_id=request.jiuyan_batch_id,
                source_sha256=None,
                timestamps=TripartiteTimestamps(
                    source_visible_at=default_sv,
                    captured_at=default_cap,
                    imported_at=TimeFieldValue(None, FieldStatus.BLOCKED, "BLOCKED"),
                ),
                group_count=None,
                member_count=None,
                recall_coverage_scope=coverage_scope,
                status=ArtifactStatus.BLOCKED,
                diagnostics=_dedup_sort_diagnostics(jiuyan_diags),
            ),
            None,
            "BLOCKED",
        )

    # Check UNKNOWN (missing batch, mismatched header counts, wrong trade_date, naive imported_at, or UNKNOWN upstream)
    if (
        q_jiuyan is ArtifactStatus.UNKNOWN
        or q_dir is ArtifactStatus.UNKNOWN
        or q_mem is ArtifactStatus.UNKNOWN
        or len(jiuyan_result.rows) != 1
    ):
        if len(jiuyan_result.rows) != 1 and not any(
            d.code == "M04_JIUYAN_BATCH_INCONSISTENT" for d in jiuyan_diags
        ):
            jiuyan_diags.append(
                Diagnostic(
                    code="M04_JIUYAN_BATCH_INCONSISTENT",
                    message=f"expected 1 jiuyan batch row, observed {len(jiuyan_result.rows)}",
                    field="jiuyan_batch",
                )
            )
        return (
            JiuyanPrepRecord(
                trade_date=request.trade_date,
                batch_id=request.jiuyan_batch_id,
                source_sha256=None,
                timestamps=TripartiteTimestamps(
                    source_visible_at=default_sv,
                    captured_at=default_cap,
                    imported_at=default_imp_unknown,
                ),
                group_count=None,
                member_count=None,
                recall_coverage_scope=coverage_scope,
                status=ArtifactStatus.UNKNOWN,
                diagnostics=_dedup_sort_diagnostics(jiuyan_diags),
            ),
            None,
            "UNKNOWN",
        )

    batch = jiuyan_result.rows[0]
    counts_ok = (
        batch.batch_id == request.jiuyan_batch_id
        and batch.trade_date == request.trade_date
        and batch.group_count == len(batch.groups)
        and batch.member_count == len(batch.members)
        and is_valid_aware_datetime(batch.imported_at)
    )
    if not counts_ok:
        jiuyan_diags.append(
            Diagnostic(
                code="M04_JIUYAN_BATCH_INCONSISTENT",
                message="jiuyan batch_id, header counts, trade_date, or imported_at timezone failed verification",
                field="jiuyan_batch",
            )
        )
        return (
            JiuyanPrepRecord(
                trade_date=request.trade_date,
                batch_id=batch.batch_id,
                source_sha256=batch.source_sha256,
                timestamps=TripartiteTimestamps(
                    source_visible_at=default_sv,
                    captured_at=default_cap,
                    imported_at=_valid_or_unknown_time_field(batch.imported_at),
                ),
                group_count=batch.group_count,
                member_count=batch.member_count,
                recall_coverage_scope=coverage_scope,
                status=ArtifactStatus.UNKNOWN,
                diagnostics=_dedup_sort_diagnostics(jiuyan_diags),
            ),
            None,
            "UNKNOWN",
        )

    imported_tf = TimeFieldValue(
        value=batch.imported_at, status=FieldStatus.VALID, reason=None
    )
    ts = TripartiteTimestamps(
        source_visible_at=default_sv,
        captured_at=default_cap,
        imported_at=imported_tf,
    )

    if q_jiuyan is ArtifactStatus.NOT_EVALUABLE or (
        batch.group_count == 0 and batch.member_count == 0
    ):
        return (
            JiuyanPrepRecord(
                trade_date=request.trade_date,
                batch_id=batch.batch_id,
                source_sha256=batch.source_sha256,
                timestamps=ts,
                group_count=batch.group_count,
                member_count=batch.member_count,
                recall_coverage_scope=coverage_scope,
                status=ArtifactStatus.NOT_EVALUABLE,
                diagnostics=_dedup_sort_diagnostics(jiuyan_diags),
            ),
            batch,
            "NOT_EVALUABLE",
        )

    # Proof A aggregation for C6-Prep
    essential_agg = max_artifact_status(
        map_field_status(imported_tf.status, is_essential=True),
        q_jiuyan,
    )
    supplementary_agg = max_artifact_status(
        map_field_status(default_sv.status, is_essential=False),
        map_field_status(default_cap.status, is_essential=False),
        map_field_status(enumeration_completeness, is_essential=False),
        q_dir,
        q_mem,
    )
    prep_status = aggregate_field_statuses(essential_agg, supplementary_agg)
    if coverage_scope is CoverageScope.DIRECTORY_ENUMERABLE_ONLY:
        jiuyan_diags.append(
            Diagnostic(
                code="M04_DIRECTORY_ENUMERABLE_ONLY",
                message="member recall limited to directory-enumerable subjects (OPEN-M04-03)",
                field="recall_coverage_scope",
            )
        )
    if default_sv.status is FieldStatus.UNKNOWN or default_cap.status is FieldStatus.UNKNOWN:
        jiuyan_diags.append(
            Diagnostic(
                code="M04_TIME_SOURCE_UNAVAILABLE",
                message="source_visible_at and/or captured_at unavailable from M01 JiuyanBatchRow (OPEN-M04-04)",
                field="timestamps",
            )
        )

    return (
        JiuyanPrepRecord(
            trade_date=request.trade_date,
            batch_id=batch.batch_id,
            source_sha256=batch.source_sha256,
            timestamps=ts,
            group_count=batch.group_count,
            member_count=batch.member_count,
            recall_coverage_scope=coverage_scope,
            status=prep_status,
            diagnostics=_dedup_sort_diagnostics(jiuyan_diags),
        ),
        batch,
        jiuyan_result.quality,
    )


_M04_BINDING_EXCHANGES = frozenset({"SZ", "SH", "BJ"})


def normalize_m04_binding_stock_keys(
    membership_stock_ids: Sequence[str],
    claim_stock_ids: Sequence[str],
) -> tuple[dict[str, str], tuple[str, ...]]:
    """M04 三方绑定层唯一股票键规范化真源。

    官方成员 manifest 实测为裸 6 位码，claims 为带市场后缀的 stock_id；
    两边只在此处对齐，原始资产与 claims 均不改写。同一裸码在本次绑定
    输入中只许出现一个市场后缀；出现多个后缀即返回碰撞码，由调用方整腿
    BLOCKED。绝不按代码前缀猜市场：无后缀证据时裸码仍为裸码。非 A 股
    6 位码形状的既有身份保持原样精确匹配。
    """
    originals = tuple(dict.fromkeys(
        value.strip()
        for value in (*membership_stock_ids, *claim_stock_ids)
        if isinstance(value, str) and value.strip()
    ))
    suffixes_by_code: dict[str, set[str]] = {}
    parsed: dict[str, tuple[str, str | None] | None] = {}
    for original in originals:
        code, dot, suffix = original.partition(".")
        suffix = suffix.upper()
        if len(code) == 6 and code.isdigit() and (
            not dot or suffix in _M04_BINDING_EXCHANGES
        ):
            parsed[original] = (code, suffix if dot else None)
            if dot:
                suffixes_by_code.setdefault(code, set()).add(suffix)
        else:
            parsed[original] = None
    collisions = tuple(sorted(
        code for code, suffixes in suffixes_by_code.items() if len(suffixes) > 1
    ))
    if collisions:
        return {}, collisions
    normalized: dict[str, str] = {}
    for original, item in parsed.items():
        if item is None:
            normalized[original] = original
            continue
        code, _suffix = item
        suffixes = suffixes_by_code.get(code, set())
        normalized[original] = f"{code}.{next(iter(suffixes))}" if suffixes else code
    return normalized, ()


def _evaluate_s_leg_and_sort(
    *,
    request: M04EvidenceRunRequest,
    prep: JiuyanPrepRecord,
    batch: JiuyanBatchRow | None,
    manifest: SubjectMembershipCoverageManifest,
    q_mem: ArtifactStatus,
    catalog_snapshot: OfficialL1CatalogSnapshot | None,
    taxonomy_snapshot: TaxonomyEdgesSnapshot | None,
    snapshot_exception: str | None,
    effective_directory_view: DirectorySnapshotView | None,
    leg_enabled: bool,
    leg_output: SemanticLegOutput | None,
    leg_exception: str | None,
    binding_source_override_status: ArtifactStatus | None = None,
) -> tuple[
    ArtifactStatus,
    ProducerAuthorityRef,
    tuple[JiuyanClaimEvidenceRecord, ...],
    tuple[JiuyanClaimEvidenceRecord, ...],
    tuple[JiuyanRejectedAttributionRecord, ...],
    tuple[Diagnostic, ...],
]:
    """Proof D.2 Step 2 & §3.3: Derive effective S-leg state D_leg and execute M-leg tripartite binding."""

    not_enabled_pa = ProducerAuthorityRef(ProducerAuthorityKind.NOT_ENABLED)

    # Short-circuit when C6-Prep is FAILED / BLOCKED / UNKNOWN / NOT_EVALUABLE
    if prep.status in (
        ArtifactStatus.FAILED,
        ArtifactStatus.BLOCKED,
        ArtifactStatus.UNKNOWN,
        ArtifactStatus.NOT_EVALUABLE,
    ):
        return (
            ArtifactStatus.NOT_EVALUABLE,
            not_enabled_pa,
            (),
            (),
            (),
            prep.diagnostics,
        )

    # L1: S-leg port not mounted
    if not leg_enabled:
        return (
            ArtifactStatus.NOT_EVALUABLE,
            not_enabled_pa,
            (),
            (),
            (),
            (
                Diagnostic(
                    code="M04_S_LEG_NOT_ENABLED",
                    message="Jiuyan S-leg is not enabled/verified in Phase 1A (OPEN-M04-06)",
                ),
            ),
        )

    # L2(a): Exception, None output, or FAILED self-report
    if leg_exception is not None or leg_output is None:
        return (
            ArtifactStatus.FAILED,
            not_enabled_pa,
            (),
            (),
            (),
            (
                Diagnostic(
                    code="M04_S_LEG_EXECUTION_FAILED",
                    message=f"S-leg execution failed: {leg_exception or 'returned None'}",
                ),
            ),
        )

    pa = leg_output.producer_authority
    out_diags = list(leg_output.diagnostics)

    if leg_output.status is ArtifactStatus.FAILED:
        out_diags.append(
            Diagnostic(
                code="M04_S_LEG_EXECUTION_FAILED",
                message="S-leg port returned FAILED",
            )
        )
        return (
            ArtifactStatus.FAILED,
            pa,
            (),
            (),
            (),
            _dedup_sort_diagnostics(out_diags),
        )

    # L2(b): NOT_ENABLED contract violation
    if pa.authority_kind is ProducerAuthorityKind.NOT_ENABLED:
        if (
            len(leg_output.claims) > 0
            or pa.authority_id is not None
            or pa.authority_version is not None
            or leg_output.status
            not in (
                ArtifactStatus.NOT_EVALUABLE,
                ArtifactStatus.BLOCKED,
                ArtifactStatus.FAILED,
            )
        ):
            out_diags.append(
                Diagnostic(
                    code="M04_S_LEG_CONTRACT_VIOLATION",
                    message="NOT_ENABLED S-leg violated authority/claims/status contract",
                )
            )
            return (
                ArtifactStatus.FAILED,
                pa,
                (),
                (),
                (),
                _dedup_sort_diagnostics(out_diags),
            )
    else:
        # L2(c): Enabled authority must carry non-empty authority_id
        if pa.authority_id is None or pa.authority_id.strip() == "":
            out_diags.append(
                Diagnostic(
                    code="M04_S_LEG_CONTRACT_VIOLATION",
                    message="enabled S-leg producer_authority missing non-empty authority_id",
                )
            )
            return (
                ArtifactStatus.FAILED,
                pa,
                (),
                (),
                (),
                _dedup_sort_diagnostics(out_diags),
            )

    # Stage-2 research cap (13-item ruling item 6): RESEARCH_AGENT is a
    # candidate/research authority only.  Any ATTRIBUTED claim is a whole-
    # leg contract violation -- never silently downgraded -- so confirmed
    # queues stay empty and OPEN-M04-06 stays open.
    if pa.authority_kind is ProducerAuthorityKind.RESEARCH_AGENT:
        if pa.authority_version is None or pa.authority_version.strip() == "":
            out_diags.append(
                Diagnostic(
                    code="M04_S_LEG_CONTRACT_VIOLATION",
                    message="RESEARCH_AGENT producer_authority missing non-empty authority_version",
                )
            )
            return (
                ArtifactStatus.FAILED,
                pa,
                (),
                (),
                (),
                _dedup_sort_diagnostics(out_diags),
            )
        if any(c.attribution_state is AttributionState.ATTRIBUTED
               for c in leg_output.claims):
            out_diags.append(
                Diagnostic(
                    code="M04_S_LEG_CONTRACT_VIOLATION",
                    message="RESEARCH_AGENT leg returned ATTRIBUTED; formal S-leg "
                            "is NOT_ENABLED (OPEN-M04-06/07, GOLD_PENDING)",
                )
            )
            return (
                ArtifactStatus.FAILED,
                pa,
                (),
                (),
                (),
                _dedup_sort_diagnostics(out_diags),
            )

    # L2(d): BLOCKED / NOT_EVALUABLE with non-empty claims
    if (
        leg_output.status in (ArtifactStatus.BLOCKED, ArtifactStatus.NOT_EVALUABLE)
        and len(leg_output.claims) > 0
    ):
        out_diags.append(
            Diagnostic(
                code="M04_S_LEG_CONTRACT_VIOLATION",
                message=f"S-leg returned {leg_output.status.value} with non-empty claims",
            )
        )
        return (
            ArtifactStatus.FAILED,
            pa,
            (),
            (),
            (),
            _dedup_sort_diagnostics(out_diags),
        )

    # L3(a): Port self-reported BLOCKED (claims guaranteed empty)
    if leg_output.status is ArtifactStatus.BLOCKED:
        return (
            ArtifactStatus.BLOCKED,
            pa,
            (),
            (),
            (),
            _dedup_sort_diagnostics(out_diags),
        )

    # L4(a)(b): NOT_ENABLED or self-reported NOT_EVALUABLE
    if pa.authority_kind is ProducerAuthorityKind.NOT_ENABLED:
        out_diags.append(
            Diagnostic(
                code="M04_S_LEG_NOT_ENABLED",
                message="S-leg producer_authority is NOT_ENABLED (OPEN-M04-06)",
            )
        )
        return (
            ArtifactStatus.NOT_EVALUABLE,
            pa,
            (),
            (),
            (),
            _dedup_sort_diagnostics(out_diags),
        )

    if leg_output.status is ArtifactStatus.NOT_EVALUABLE:
        return (
            ArtifactStatus.NOT_EVALUABLE,
            pa,
            (),
            (),
            (),
            _dedup_sort_diagnostics(out_diags),
        )

    # L4(c): Enabled, COMPLETE/PARTIAL, and 0 claims -> NOT_EVALUABLE (M04_S_LEG_EMPTY_CLAIMS)
    if (
        leg_output.status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
        and len(leg_output.claims) == 0
    ):
        out_diags.append(
            Diagnostic(
                code="M04_S_LEG_EMPTY_CLAIMS",
                message="enabled S-leg returned empty claims tuple",
            )
        )
        return (
            ArtifactStatus.NOT_EVALUABLE,
            pa,
            (),
            (),
            (),
            _dedup_sort_diagnostics(out_diags),
        )

    # L5(a) with 0 claims and out.status == UNKNOWN
    if leg_output.status is ArtifactStatus.UNKNOWN and len(leg_output.claims) == 0:
        return (
            ArtifactStatus.UNKNOWN,
            pa,
            (),
            (),
            (),
            _dedup_sort_diagnostics(out_diags),
        )

    # Duplicate key conflict check before binding (L2(d2))
    dedup_map: dict[tuple[str, int, int, str | None], SemanticClaimCandidate] = {}
    for c in leg_output.claims:
        ckey = (c.claim_id, c.group_index, c.member_index, c.candidate_l1_root_id)
        existing = dedup_map.get(ckey)
        if existing is not None:
            if existing != c:
                out_diags.append(
                    Diagnostic(
                        code="M04_S_LEG_CONTRACT_VIOLATION",
                        message=f"conflicting duplicate claim candidate for key {ckey!r}",
                    )
                )
                return (
                    ArtifactStatus.FAILED,
                    pa,
                    (),
                    (),
                    (),
                    _dedup_sort_diagnostics(out_diags),
                )
        else:
            dedup_map[ckey] = c
    effective_claims = tuple(dedup_map.values())

    # Tripartite binding source check (L2(e) FAILED / L3(b) BLOCKED)
    if binding_source_override_status is ArtifactStatus.FAILED:
        out_diags.append(
            Diagnostic(
                code="M04_BINDING_SOURCE_FAILED",
                message="tripartite binding truth source failed",
            )
        )
        return (
            ArtifactStatus.FAILED,
            pa,
            (),
            (),
            (),
            _dedup_sort_diagnostics(out_diags),
        )
    if binding_source_override_status is ArtifactStatus.BLOCKED:
        out_diags.append(
            Diagnostic(
                code="M04_BINDING_SOURCE_BLOCKED",
                message="tripartite binding truth source blocked",
            )
        )
        return (
            ArtifactStatus.BLOCKED,
            pa,
            (),
            (),
            (),
            _dedup_sort_diagnostics(out_diags),
        )

    # 绑定层唯一键口径：manifest 裸 6 位码与 claims 带后缀 stock_id 在此
    # 规范化；同一裸码多市场后缀 = 身份碰撞，整腿 BLOCKED，不猜市场。
    t_day_memberships = tuple(
        m for m in manifest.memberships if m.member_date == request.trade_date
    )
    binding_keys, stock_key_collisions = normalize_m04_binding_stock_keys(
        tuple(m.stock_id for m in t_day_memberships),
        tuple(c.stock_id for c in effective_claims
              if isinstance(c.stock_id, str)),
    )
    if stock_key_collisions:
        out_diags.append(
            Diagnostic(
                code="M04_STOCK_KEY_COLLISION_BLOCKED",
                message=(
                    "同一裸 6 位码在成员/claims 中出现多个市场后缀，"
                    "绑定身份不唯一，整腿 BLOCKED；不按前缀猜市场: "
                    + ",".join(stock_key_collisions)
                ),
                field="stock_id",
                key=stock_key_collisions,
            )
        )
        return (
            ArtifactStatus.BLOCKED,
            pa,
            (),
            (),
            (),
            _dedup_sort_diagnostics(out_diags),
        )

    # Build M_T(stock_id) from manifest.memberships (same M01 T-day truth source)
    stock_to_subjects: dict[str, set[str]] = {}
    for m in t_day_memberships:
        stock_to_subjects.setdefault(
            binding_keys[m.stock_id.strip()], set()
        ).add(m.subject_key)

    # Collect all subjects and candidate_l1_root_ids to resolve in one deterministic RC-01(M) pass
    keys_to_resolve: set[str] = set()
    for c in effective_claims:
        sid = c.stock_id.strip() if isinstance(c.stock_id, str) else ""
        if sid:
            keys_to_resolve.update(stock_to_subjects.get(binding_keys[sid], ()))
        if c.candidate_l1_root_id is not None and c.candidate_l1_root_id.strip() != "":
            keys_to_resolve.add(c.candidate_l1_root_id.strip())

    rc01_by_key: dict[str, RootMapEntry] = {}
    if keys_to_resolve:
        rc01_req = DeterministicRootMapRequest(
            subject_keys=tuple(sorted(keys_to_resolve)),
            purpose=request.purpose,
            cutoff_at=request.cutoff_at,
            directory_view=effective_directory_view,
            strict_pit=False,
        )
        rc01_resp = evaluate_deterministic_root_map_from_directory(
            rc01_req, catalog_snapshot, taxonomy_snapshot,
            snapshot_exception=snapshot_exception,
        )
        if rc01_resp.status is ArtifactStatus.FAILED:
            out_diags.append(
                Diagnostic(
                    code="M04_BINDING_SOURCE_FAILED",
                    message="RC-01(M) root verification failed during tripartite binding",
                )
            )
            return (
                ArtifactStatus.FAILED,
                pa,
                (),
                (),
                (),
                _dedup_sort_diagnostics(out_diags),
            )
        if rc01_resp.status is ArtifactStatus.BLOCKED:
            out_diags.append(
                Diagnostic(
                    code="M04_BINDING_SOURCE_BLOCKED",
                    message="RC-01(M) root verification blocked during tripartite binding",
                )
            )
            return (
                ArtifactStatus.BLOCKED,
                pa,
                (),
                (),
                (),
                _dedup_sort_diagnostics(out_diags),
            )
        rc01_by_key = {e.raw_subject_key: e for e in rc01_resp.entries}

    # FullMemberEnumVerified_T predicate (§3.3(1))
    full_member_enum_verified = (
        manifest.coverage_scope is CoverageScope.FULL_ENUMERATION_VERIFIED
        and manifest.enumeration_completeness is FieldStatus.VALID
        and manifest.full_table_coverage_status is FieldStatus.VALID
        and q_mem is ArtifactStatus.COMPLETE
    )

    expound_map: dict[tuple[int, int], str] = {}
    member_stock_map: dict[tuple[int, int], str | None] = {}
    if batch is not None:
        for bm in batch.members:
            expound_map[(bm.group_index, bm.member_index)] = bm.expound or ""
            if bm.stock_code:
                code = bm.stock_code.strip()
                member_stock_map[(bm.group_index, bm.member_index)] = (
                    f"{code}.{bm.exchange_prefix.strip().upper()}"
                    if bm.exchange_prefix
                    else code
                )
            else:
                member_stock_map[(bm.group_index, bm.member_index)] = None

    batch_id_str = prep.batch_id or ""
    confirmed: list[JiuyanClaimEvidenceRecord] = []
    candidate: list[JiuyanClaimEvidenceRecord] = []
    rejected: list[JiuyanRejectedAttributionRecord] = []
    incomplete_coverage_hit = False

    def _stock_binding_sets(
        sid: str,
    ) -> tuple[set[str], dict[str, list[str]], set[str], tuple[str, ...]]:
        m_t = stock_to_subjects.get(binding_keys[sid], set())
        proof: dict[str, list[str]] = {}
        u_t: set[str] = set()
        for subj in sorted(m_t):
            entry = rc01_by_key.get(subj)
            if entry is not None and entry.status is ArtifactStatus.COMPLETE and entry.verified_l1_root_id is not None:
                proof.setdefault(entry.verified_l1_root_id, []).append(subj)
            else:
                u_t.add(subj)
        observed = tuple(sorted(proof.keys()))
        return m_t, proof, u_t, observed

    # 6-step mutually exclusive verification (§3.3(4))
    for c in effective_claims:
        source_expound = expound_map.get((c.group_index, c.member_index), "")
        span_res = validate_claim_span(
            source_expound=source_expound,
            span_ref=c.span_ref,
        )
        sid = c.stock_id.strip() if isinstance(c.stock_id, str) else ""
        if sid:
            m_t, proof_map, u_t, observed_roots = _stock_binding_sets(sid)
        else:
            m_t, proof_map, u_t, observed_roots = set(), {}, set(), ()

        # Step 1: Span check
        if span_res.status is not ArtifactStatus.COMPLETE:
            attr_s = c.attribution_state
            if attr_s is AttributionState.NO_OFFICIAL_MEMBER_ROOT and not (
                full_member_enum_verified and sid != "" and len(m_t) == 0
            ):
                attr_s = AttributionState.UNMAPPED
            rejected.append(
                JiuyanRejectedAttributionRecord(
                    claim_id=c.claim_id,
                    batch_id=batch_id_str,
                    group_index=c.group_index,
                    member_index=c.member_index,
                    stock_id=sid or None,
                    attribution_state=attr_s,
                    queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                    reason_code="INVALID_SPAN",
                    span_validation=span_res,
                    timestamps=prep.timestamps,
                    producer_authority=pa,
                    candidate_l1_root_id=c.candidate_l1_root_id,
                    observed_member_l1_root_ids=observed_roots,
                )
            )
            continue

        # Step 2: stock_id check
        if sid == "":
            attr_s = (
                AttributionState.UNMAPPED
                if c.attribution_state is AttributionState.NO_OFFICIAL_MEMBER_ROOT
                else c.attribution_state
            )
            rejected.append(
                JiuyanRejectedAttributionRecord(
                    claim_id=c.claim_id,
                    batch_id=batch_id_str,
                    group_index=c.group_index,
                    member_index=c.member_index,
                    stock_id=None,
                    attribution_state=attr_s,
                    queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                    reason_code="M04_MISSING_STOCK_ID",
                    span_validation=span_res,
                    timestamps=prep.timestamps,
                    producer_authority=pa,
                    candidate_l1_root_id=c.candidate_l1_root_id,
                    observed_member_l1_root_ids=(),
                )
            )
            continue

        # Step 2b: claim stock must match referenced raw member (Codex PR#3 P1)
        expected_sid = member_stock_map.get((c.group_index, c.member_index))
        if expected_sid is None or sid.upper() != expected_sid.upper():
            attr_s = (
                AttributionState.UNMAPPED
                if c.attribution_state is AttributionState.NO_OFFICIAL_MEMBER_ROOT
                else c.attribution_state
            )
            rejected.append(
                JiuyanRejectedAttributionRecord(
                    claim_id=c.claim_id,
                    batch_id=batch_id_str,
                    group_index=c.group_index,
                    member_index=c.member_index,
                    stock_id=sid or None,
                    attribution_state=attr_s,
                    queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                    reason_code="M04_STOCK_ID_MEMBER_MISMATCH",
                    span_validation=span_res,
                    timestamps=prep.timestamps,
                    producer_authority=pa,
                    candidate_l1_root_id=c.candidate_l1_root_id,
                    observed_member_l1_root_ids=(),
                )
            )
            continue

        # Step 3: S-leg self-reported rejected states
        if c.attribution_state in (
            AttributionState.AMBIGUOUS_ROOT,
            AttributionState.CONFLICTED,
            AttributionState.UNMAPPED,
        ):
            rejected.append(
                JiuyanRejectedAttributionRecord(
                    claim_id=c.claim_id,
                    batch_id=batch_id_str,
                    group_index=c.group_index,
                    member_index=c.member_index,
                    stock_id=sid,
                    attribution_state=c.attribution_state,
                    queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                    reason_code=c.reason_code or c.attribution_state.value,
                    span_validation=span_res,
                    timestamps=prep.timestamps,
                    producer_authority=pa,
                    candidate_l1_root_id=c.candidate_l1_root_id,
                    observed_member_l1_root_ids=observed_roots,
                )
            )
            continue

        if c.attribution_state is AttributionState.NO_OFFICIAL_MEMBER_ROOT:
            if full_member_enum_verified and len(m_t) == 0:
                rejected.append(
                    JiuyanRejectedAttributionRecord(
                        claim_id=c.claim_id,
                        batch_id=batch_id_str,
                        group_index=c.group_index,
                        member_index=c.member_index,
                        stock_id=sid,
                        attribution_state=AttributionState.NO_OFFICIAL_MEMBER_ROOT,
                        queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                        reason_code="M04_NO_OFFICIAL_MEMBER_ROOT",
                        span_validation=span_res,
                        timestamps=prep.timestamps,
                        producer_authority=pa,
                        candidate_l1_root_id=c.candidate_l1_root_id,
                        observed_member_l1_root_ids=(),
                    )
                )
            elif (not full_member_enum_verified) and len(m_t) == 0:
                incomplete_coverage_hit = True
                rejected.append(
                    JiuyanRejectedAttributionRecord(
                        claim_id=c.claim_id,
                        batch_id=batch_id_str,
                        group_index=c.group_index,
                        member_index=c.member_index,
                        stock_id=sid,
                        attribution_state=AttributionState.UNMAPPED,
                        queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                        reason_code="M04_MEMBER_COVERAGE_INCOMPLETE_UNKNOWN",
                        span_validation=span_res,
                        timestamps=prep.timestamps,
                        producer_authority=pa,
                        candidate_l1_root_id=c.candidate_l1_root_id,
                        observed_member_l1_root_ids=(),
                    )
                )
            else:
                rejected.append(
                    JiuyanRejectedAttributionRecord(
                        claim_id=c.claim_id,
                        batch_id=batch_id_str,
                        group_index=c.group_index,
                        member_index=c.member_index,
                        stock_id=sid,
                        attribution_state=AttributionState.CONFLICTED,
                        queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                        reason_code="CONFLICTED",
                        span_validation=span_res,
                        timestamps=prep.timestamps,
                        producer_authority=pa,
                        candidate_l1_root_id=c.candidate_l1_root_id,
                        observed_member_l1_root_ids=observed_roots,
                    )
                )
            continue

        # Step 4: Self-reported ATTRIBUTED / UNIQUE_CANDIDATE with empty M_T(stock_id)
        if len(m_t) == 0:
            if full_member_enum_verified:
                rejected.append(
                    JiuyanRejectedAttributionRecord(
                        claim_id=c.claim_id,
                        batch_id=batch_id_str,
                        group_index=c.group_index,
                        member_index=c.member_index,
                        stock_id=sid,
                        attribution_state=AttributionState.NO_OFFICIAL_MEMBER_ROOT,
                        queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                        reason_code="M04_NO_OFFICIAL_MEMBER_ROOT",
                        span_validation=span_res,
                        timestamps=prep.timestamps,
                        producer_authority=pa,
                        candidate_l1_root_id=c.candidate_l1_root_id,
                        observed_member_l1_root_ids=(),
                    )
                )
            else:
                incomplete_coverage_hit = True
                rejected.append(
                    JiuyanRejectedAttributionRecord(
                        claim_id=c.claim_id,
                        batch_id=batch_id_str,
                        group_index=c.group_index,
                        member_index=c.member_index,
                        stock_id=sid,
                        attribution_state=c.attribution_state,
                        queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                        reason_code="M04_MEMBER_COVERAGE_INCOMPLETE_UNKNOWN",
                        span_validation=span_res,
                        timestamps=prep.timestamps,
                        producer_authority=pa,
                        candidate_l1_root_id=c.candidate_l1_root_id,
                        observed_member_l1_root_ids=(),
                    )
                )
            continue

        # Step 5: Candidate L1 Root verification via RC-01(M)
        cand_root = (
            c.candidate_l1_root_id.strip()
            if isinstance(c.candidate_l1_root_id, str)
            else ""
        )
        cand_entry = rc01_by_key.get(cand_root) if cand_root else None
        if (
            cand_root == ""
            or cand_entry is None
            or cand_entry.status is not ArtifactStatus.COMPLETE
            or cand_entry.verified_l1_root_id != cand_root
        ):
            rejected.append(
                JiuyanRejectedAttributionRecord(
                    claim_id=c.claim_id,
                    batch_id=batch_id_str,
                    group_index=c.group_index,
                    member_index=c.member_index,
                    stock_id=sid,
                    attribution_state=c.attribution_state,
                    queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                    reason_code="M04_CANDIDATE_ROOT_UNVERIFIED",
                    span_validation=span_res,
                    timestamps=prep.timestamps,
                    producer_authority=pa,
                    candidate_l1_root_id=c.candidate_l1_root_id,
                    observed_member_l1_root_ids=observed_roots,
                )
            )
            continue

        # Step 6: Stock-TradeDate-OfficialMember-CandidateRoot tripartite binding
        if cand_root in proof_map:
            # 6a: Positive proof preserved regardless of FullMemberEnumVerified_T
            q_type = (
                EvidenceQueueType.CONFIRMED
                if c.attribution_state is AttributionState.ATTRIBUTED
                else EvidenceQueueType.CANDIDATE
            )
            rec = JiuyanClaimEvidenceRecord(
                claim_id=c.claim_id,
                batch_id=batch_id_str,
                trade_date=request.trade_date,
                group_index=c.group_index,
                member_index=c.member_index,
                stock_id=sid,
                verified_l1_root_id=cand_root,
                official_member_subject_keys=tuple(sorted(set(proof_map[cand_root]))),
                attribution_state=c.attribution_state,
                queue_type=q_type,
                claim_text=c.claim_text,
                span_validation=span_res,
                timestamps=prep.timestamps,
                producer_authority=pa,
            )
            if q_type is EvidenceQueueType.CONFIRMED:
                confirmed.append(rec)
            else:
                candidate.append(rec)
        elif len(u_t) > 0:
            # 6b: Unresolved member subject root
            rejected.append(
                JiuyanRejectedAttributionRecord(
                    claim_id=c.claim_id,
                    batch_id=batch_id_str,
                    group_index=c.group_index,
                    member_index=c.member_index,
                    stock_id=sid,
                    attribution_state=c.attribution_state,
                    queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                    reason_code="M04_MEMBER_ROOT_RESOLUTION_UNKNOWN",
                    span_validation=span_res,
                    timestamps=prep.timestamps,
                    producer_authority=pa,
                    candidate_l1_root_id=cand_root,
                    observed_member_l1_root_ids=observed_roots,
                )
            )
        elif full_member_enum_verified:
            # 6c-1: Full enumeration verified deterministic mismatch
            rejected.append(
                JiuyanRejectedAttributionRecord(
                    claim_id=c.claim_id,
                    batch_id=batch_id_str,
                    group_index=c.group_index,
                    member_index=c.member_index,
                    stock_id=sid,
                    attribution_state=c.attribution_state,
                    queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                    reason_code="M04_STOCK_NOT_MEMBER_OF_CANDIDATE_ROOT",
                    span_validation=span_res,
                    timestamps=prep.timestamps,
                    producer_authority=pa,
                    candidate_l1_root_id=cand_root,
                    observed_member_l1_root_ids=observed_roots,
                )
            )
        else:
            # 6c-2: Incomplete member coverage -> UNKNOWN-class rejection
            incomplete_coverage_hit = True
            rejected.append(
                JiuyanRejectedAttributionRecord(
                    claim_id=c.claim_id,
                    batch_id=batch_id_str,
                    group_index=c.group_index,
                    member_index=c.member_index,
                    stock_id=sid,
                    attribution_state=c.attribution_state,
                    queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
                    reason_code="M04_MEMBER_COVERAGE_INCOMPLETE_UNKNOWN",
                    span_validation=span_res,
                    timestamps=prep.timestamps,
                    producer_authority=pa,
                    candidate_l1_root_id=cand_root,
                    observed_member_l1_root_ids=observed_roots,
                )
            )

    if incomplete_coverage_hit and manifest.coverage_scope is CoverageScope.DIRECTORY_ENUMERABLE_ONLY:
        out_diags.append(
            Diagnostic(
                code="M04_DIRECTORY_ENUMERABLE_ONLY",
                message="member coverage is directory-enumerable only; negative claims failed closed to UNKNOWN",
            )
        )

    confirmed_t = tuple(
        sorted(
            confirmed,
            key=lambda c: (c.claim_id, c.group_index, c.member_index, c.verified_l1_root_id),
        )
    )
    candidate_t = tuple(
        sorted(
            candidate,
            key=lambda c: (c.claim_id, c.group_index, c.member_index, c.verified_l1_root_id),
        )
    )
    rejected_t = tuple(
        sorted(
            rejected,
            key=lambda r: (
                r.claim_id,
                r.group_index,
                r.member_index,
                r.candidate_l1_root_id or "",
                r.reason_code,
            ),
        )
    )

    n_eff = len(effective_claims)
    n_conf = len(confirmed_t)
    n_cand = len(candidate_t)
    n_rej = len(rejected_t)

    # L5 / L6 / L7
    if leg_output.status is ArtifactStatus.UNKNOWN or (
        n_eff >= 1 and n_conf == 0 and n_cand == 0
    ):
        if n_eff >= 1 and n_conf == 0 and n_cand == 0:
            out_diags.append(
                Diagnostic(
                    code="M04_S_LEG_ALL_CLAIMS_REJECTED",
                    message="all S-leg claims were rejected by M-leg verification",
                )
            )
        s_leg = ArtifactStatus.UNKNOWN
    elif n_cand > 0 or n_rej > 0 or leg_output.status is ArtifactStatus.PARTIAL:
        s_leg = ArtifactStatus.PARTIAL
    else:
        s_leg = ArtifactStatus.COMPLETE

    return (
        s_leg,
        pa,
        confirmed_t,
        candidate_t,
        rejected_t,
        _dedup_sort_diagnostics(out_diags),
    )


# ---------------------------------------------------------------------------
# Pure Full-Evidence Evaluation & Port-Wired Public Entrypoint (RC-02)
# ---------------------------------------------------------------------------


def evaluate_m04_evidence_from_inputs(
    request: M04EvidenceRunRequest,
    inputs: M04PureInputBundle,
    *,
    handover_receipts: Mapping[str, HandoverReceipt | None] | None = None,
    handover_exceptions: Mapping[str, str] | None = None,
    m12_context: ExecutionContext | None = None,
    attempt_handover: bool = False,
) -> M04EvidenceRunOutput:
    """Pure offline deterministic evaluation of RC-02 (all 5 artifacts + C6-Prep + handover)."""

    # S1: Pre-request validation
    pre_diags: list[Diagnostic] = []
    if not is_valid_aware_datetime(request.cutoff_at):
        pre_diags.append(
            Diagnostic(
                code="M04_INVALID_CUTOFF",
                message="cutoff_at must be a timezone-aware datetime with non-None utcoffset",
                field="cutoff_at",
            )
        )
    if not isinstance(request.purpose, str) or request.purpose.strip() == "":
        pre_diags.append(
            Diagnostic(
                code="M04_UNAUTHORIZED_PURPOSE",
                message="purpose must be a non-empty non-whitespace string",
                field="purpose",
            )
        )
    if pre_diags:
        return M04EvidenceRunOutput(
            run_id=request.run_id,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            job_status=ArtifactStatus.BLOCKED,
            jiuyan_prep=None,
            membership_manifest=None,
            official_root_funding_scope=None,
            jyhf_event_evidence=None,
            jiuyan_event_evidence=None,
            jiuyan_industry_logic_evidence=None,
            handover_results=(),
            job_diagnostics=_dedup_sort_diagnostics(pre_diags),
        )

    # S2: strict_pit == True
    if request.strict_pit:
        return _build_strict_pit_output(request)

    # Determine directory quality & effective view
    dir_result = inputs.directory_result
    dir_exc = inputs.directory_exception
    if dir_exc is not None or dir_result is None:
        q_dir = ArtifactStatus.FAILED
        dir_quality_str = "FAILED"
        dir_diags: list[Diagnostic] = [
            Diagnostic(
                code="FAILED_SOURCE",
                message=f"read_theme_directory failed: {dir_exc or 'missing directory result'}",
                field="directory",
            )
        ]
        effective_dir_view = request.directory_view
        requested_dir_keys: tuple[str, ...] = ()
    else:
        q_dir = map_m01_quality(dir_result.quality)
        dir_quality_str = dir_result.quality
        dir_diags = list(dir_result.diagnostics)
        # Registered (§3): L2/L3 scope keeps the unspecified-view = all-rows
        # semantics (the L2/L3 table holds two views; none is pretended
        # unique) and root mapping goes only through the Resolver.  The
        # snapshot directory_view never filters L2/L3 identity rows.
        effective_dir_view = request.directory_view
        if effective_dir_view is None and inputs.catalog_snapshot is not None and inputs.taxonomy_snapshot is not None and inputs.catalog_snapshot.content_identity is not None and inputs.taxonomy_snapshot.content_identity is not None:
            effective_dir_view = DirectorySnapshotView(inputs.catalog_snapshot.content_identity, inputs.taxonomy_snapshot.content_identity)
        scoped_dir_rows = list(dir_result.rows)
        requested_dir_keys = tuple(
            dict.fromkeys(r.raw_subject_id for r in scoped_dir_rows)
        )

    # Determine members quality & deduplicated T-day memberships
    mem_result = inputs.members_result
    mem_exc = inputs.members_exception
    if mem_exc is not None or mem_result is None:
        q_mem = ArtifactStatus.FAILED
        mem_quality_str = "FAILED"
        mem_diags: list[Diagnostic] = [
            Diagnostic(
                code="FAILED_SOURCE",
                message=f"read_theme_members failed: {mem_exc or 'missing members result'}",
                field="members",
            )
        ]
        memberships: tuple[SubjectStockMembershipRecord, ...] = ()
        returned_subject_count = 0
    else:
        q_mem = map_m01_quality(mem_result.quality)
        mem_quality_str = mem_result.quality
        mem_diags = list(mem_result.diagnostics)
        req_set = set(requested_dir_keys)
        mem_dedup: dict[tuple[str, str], SubjectStockMembershipRecord] = {}
        for row in mem_result.rows:
            if row.member_date != request.trade_date:
                continue
            mkey = (row.subject_source_id, row.stock_source_id)
            existing = mem_dedup.get(mkey)
            if existing is None or (row.source_batch or "") < (existing.source_batch or ""):
                mem_dedup[mkey] = SubjectStockMembershipRecord(
                    subject_key=row.subject_source_id,
                    stock_id=row.stock_source_id,
                    member_date=row.member_date,
                    source_batch=row.source_batch,
                )
        memberships = tuple(
            mem_dedup[k] for k in sorted(mem_dedup.keys())
        )
        returned_subjects = {m.subject_key for m in memberships}
        if req_set:
            returned_subjects = returned_subjects & req_set
        returned_subject_count = len(returned_subjects)

    requested_subject_count = (
        len(requested_dir_keys)
        if q_dir in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
        and q_mem not in (ArtifactStatus.FAILED, ArtifactStatus.BLOCKED)
        else 0
    )
    if requested_subject_count == 0:
        returned_subject_count = 0
        memberships = ()
    absent_count = requested_subject_count - returned_subject_count

    coverage_scope = (
        CoverageScope.FULL_ENUMERATION_VERIFIED
        if inputs.full_enumeration_verified
        else CoverageScope.DIRECTORY_ENUMERABLE_ONLY
    )
    enum_completeness = (
        FieldStatus.VALID
        if coverage_scope is CoverageScope.FULL_ENUMERATION_VERIFIED
        else FieldStatus.UNKNOWN
    )
    full_table_cov_status = (
        FieldStatus.VALID
        if coverage_scope is CoverageScope.FULL_ENUMERATION_VERIFIED
        else FieldStatus.UNKNOWN
    )

    # Layer 1: SubjectMembershipCoverageManifest
    manifest_status = evaluate_manifest_status(
        q_dir,
        q_mem,
        requested_subject_count,
        returned_subject_count,
        enum_completeness,
    )
    manifest_pub = derive_digest_publish_eligibility(manifest_status)
    manifest_diags = list(dir_diags) + list(mem_diags)
    if coverage_scope is CoverageScope.DIRECTORY_ENUMERABLE_ONLY:
        manifest_diags.append(
            Diagnostic(
                code="M04_DIRECTORY_ENUMERABLE_ONLY",
                message="memberships enumerated via directory keys only; full-table coverage is UNKNOWN (OPEN-M04-03)",
                field="coverage_scope",
            )
        )
    manifest_tmp = SubjectMembershipCoverageManifest(
        artifact_kind="SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST",
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        directory_view=effective_dir_view,
        read_semantics="CURRENT_READ",
        contract_version=request.contract_version,
        artifact_status=manifest_status,
        digest_publish_eligibility=manifest_pub,
        publish_eligibility=manifest_pub,
        requested_subject_count=requested_subject_count,
        returned_subject_count=returned_subject_count,
        absent_within_requested_count=absent_count,
        enumeration_completeness=enum_completeness,
        coverage_scope=coverage_scope,
        directory_request_coverage_ratio=compute_coverage_ratio_str(
            returned_subject_count, requested_subject_count
        ),
        full_table_coverage_status=full_table_cov_status,
        memberships=memberships,
        content_digest="",
        diagnostics=_dedup_sort_diagnostics(manifest_diags),
    )
    manifest = replace(manifest_tmp, content_digest=compute_content_digest(manifest_tmp))

    # Layer 2: OfficialRootFundingScope (via C3 RC-01(M) on returned member subject keys)
    member_subject_keys = tuple(sorted({m.subject_key for m in memberships}))
    if member_subject_keys:
        c3_scope_req = DeterministicRootMapRequest(
            subject_keys=member_subject_keys,
            purpose=request.purpose,
            cutoff_at=request.cutoff_at,
            directory_view=request.directory_view,
            strict_pit=False,
        )
        c3_scope_resp = evaluate_deterministic_root_map_from_directory(
            c3_scope_req,
            inputs.catalog_snapshot, inputs.taxonomy_snapshot,
            snapshot_exception=inputs.snapshot_exception,
        )
    else:
        # Still evaluate C3 status on directory keys if any, else q_dir
        c3_scope_req = DeterministicRootMapRequest(
            subject_keys=requested_dir_keys,
            purpose=request.purpose,
            cutoff_at=request.cutoff_at,
            directory_view=request.directory_view,
            strict_pit=False,
        )
        c3_scope_resp = evaluate_deterministic_root_map_from_directory(
            c3_scope_req,
            inputs.catalog_snapshot, inputs.taxonomy_snapshot,
            snapshot_exception=inputs.snapshot_exception,
        )

    root_to_subjects: dict[str, set[str]] = {}
    root_to_stocks: dict[str, set[str]] = {}
    subj_to_stocks: dict[str, set[str]] = {}
    for m in memberships:
        subj_to_stocks.setdefault(m.subject_key, set()).add(m.stock_id)

    for entry in c3_scope_resp.entries:
        if (
            entry.status is ArtifactStatus.COMPLETE
            and entry.verified_l1_root_id is not None
            and entry.raw_subject_key in subj_to_stocks
        ):
            root_to_subjects.setdefault(entry.verified_l1_root_id, set()).add(
                entry.raw_subject_key
            )
            root_to_stocks.setdefault(entry.verified_l1_root_id, set()).update(
                subj_to_stocks[entry.raw_subject_key]
            )

    verified_root_scopes = tuple(
        VerifiedRootMemberScope(
            verified_l1_root_id=root_id,
            member_subject_keys=tuple(sorted(root_to_subjects[root_id])),
            deduplicated_stock_ids=tuple(sorted(root_to_stocks[root_id])),
        )
        for root_id in sorted(root_to_subjects.keys())
    )
    funding_scope_status = evaluate_funding_scope_status(
        c3_scope_resp.status,
        manifest_status,
        len(verified_root_scopes),
    )
    funding_scope_pub = derive_digest_publish_eligibility(funding_scope_status)
    scope_diags = list(c3_scope_resp.diagnostics)
    if len(verified_root_scopes) == 0 and funding_scope_status is ArtifactStatus.UNKNOWN:
        scope_diags.append(
            Diagnostic(
                code="M04_NO_VERIFIED_L1_ROOT_FOR_SCOPE",
                message="0 verified official L1 roots in scope; official_root_funding_scope fails closed to UNKNOWN",
            )
        )
    scope_tmp = OfficialRootFundingScope(
        artifact_kind="OFFICIAL_ROOT_FUNDING_SCOPE",
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        directory_view=c3_scope_resp.directory_view,
        read_semantics="CURRENT_READ",
        contract_version=request.contract_version,
        artifact_status=funding_scope_status,
        digest_publish_eligibility=funding_scope_pub,
        publish_eligibility=funding_scope_pub,
        verified_root_scopes=verified_root_scopes,
        cross_root_union_rule=CROSS_ROOT_UNION_RULE,
        content_digest="",
        diagnostics=_dedup_sort_diagnostics(scope_diags),
    )
    funding_scope = replace(
        scope_tmp, content_digest=compute_content_digest(scope_tmp)
    )

    # Product 1 (C5): JyhfEventEvidenceArtifact (AP-R38)
    jyhf_result = inputs.jyhf_events_result
    jyhf_exc = inputs.jyhf_events_exception
    if jyhf_exc is not None:
        s_jyhf = ArtifactStatus.FAILED
        jyhf_quality_str = "FAILED"
        jyhf_diags: list[Diagnostic] = [
            Diagnostic(
                code="FAILED_SOURCE",
                message=f"read_jyhf_matched_events failed: {jyhf_exc}",
                field="jyhf_events",
            )
        ]
        jyhf_rows: tuple[JyhfMatchedEventRow, ...] = ()
    elif jyhf_result is None:
        s_jyhf = ArtifactStatus.BLOCKED
        jyhf_quality_str = "BLOCKED"
        jyhf_diags = [
            Diagnostic(
                code="M04_JYHF_EVENT_PORT_UNAVAILABLE",
                message="M01 does not expose an authorized JYHF matched-event read port (OPEN-M04-01)",
                field="jyhf_events",
            )
        ]
        jyhf_rows = ()
    else:
        s_jyhf = map_m01_quality(jyhf_result.quality)
        jyhf_quality_str = jyhf_result.quality
        jyhf_diags = list(jyhf_result.diagnostics)
        jyhf_rows = tuple(
            r for r in jyhf_result.rows if r.trade_date == request.trade_date
        )

    p1_records_list: list[JyhfEventEvidenceRecord] = []
    if s_jyhf in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL) and jyhf_rows:
        ev_subject_keys = tuple(sorted({r.raw_subject_key for r in jyhf_rows}))
        c3_ev_resp = evaluate_deterministic_root_map_from_directory(
            DeterministicRootMapRequest(
                subject_keys=ev_subject_keys,
                purpose=request.purpose,
                cutoff_at=request.cutoff_at,
                directory_view=request.directory_view,
                strict_pit=False,
            ),
            inputs.catalog_snapshot, inputs.taxonomy_snapshot,
            snapshot_exception=inputs.snapshot_exception,
        )
        s_c3_ev = c3_ev_resp.status
        jyhf_diags.extend(c3_ev_resp.diagnostics)
        ev_entry_map = {e.raw_subject_key: e for e in c3_ev_resp.entries}
        seen_ev_keys: set[tuple[str, str, str | None]] = set()
        for row in jyhf_rows:
            entry = ev_entry_map[row.raw_subject_key]
            rec_key = (row.event_id, row.raw_subject_key, entry.verified_l1_root_id)
            if rec_key in seen_ev_keys:
                continue
            seen_ev_keys.add(rec_key)
            p1_records_list.append(
                JyhfEventEvidenceRecord(
                    event_id=row.event_id,
                    raw_subject_key=row.raw_subject_key,
                    verified_l1_root_id=entry.verified_l1_root_id,
                    root_mapping_path=entry.root_mapping_path,
                    source=row.source,
                    timestamps=TripartiteTimestamps(
                        source_visible_at=_valid_or_unknown_time_field(
                            row.source_visible_at
                        ),
                        captured_at=_valid_or_unknown_time_field(row.captured_at),
                        imported_at=_valid_or_unknown_time_field(row.imported_at),
                    ),
                    status=entry.status,
                    diagnostics=entry.diagnostics,
                    mapping_paths=entry.mapping_paths,
                )
            )
    else:
        # When jyhf_rows is empty or s_jyhf is not COMPLETE/PARTIAL, determine s_c3 from q_dir/c3_scope_resp
        if s_jyhf in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL) and len(jyhf_rows) == 0:
            s_c3_ev = (
                q_dir
                if q_dir in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
                else c3_scope_resp.status
            )
        else:
            s_c3_ev = c3_scope_resp.status

    p1_records = tuple(
        sorted(
            p1_records_list,
            key=lambda r: (r.event_id, r.raw_subject_key, r.verified_l1_root_id or ""),
        )
    )
    m_ok = sum(1 for r in p1_records if r.status is ArtifactStatus.COMPLETE)
    p1_status = evaluate_jyhf_event_status(
        s_jyhf, s_c3_ev, len(p1_records), m_ok
    )
    p1_pub = derive_digest_publish_eligibility(p1_status)
    p1_tmp = JyhfEventEvidenceArtifact(
        artifact_kind="JYHF_EVENT_EVIDENCE",
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        directory_view=effective_dir_view,
        read_semantics="CURRENT_READ",
        contract_version=request.contract_version,
        artifact_status=p1_status,
        digest_publish_eligibility=p1_pub,
        publish_eligibility=p1_pub,
        records=p1_records,
        content_digest="",
        diagnostics=_dedup_sort_diagnostics(jyhf_diags),
    )
    p1 = replace(p1_tmp, content_digest=compute_content_digest(p1_tmp))

    # C6-Prep: Shared Jiuyan batch M-leg preparation
    jiuyan_prep, jiuyan_batch, jiuyan_quality_str = _evaluate_jiuyan_prep(
        request=request,
        q_dir=q_dir,
        q_mem=q_mem,
        jiuyan_result=inputs.jiuyan_batch_result,
        jiuyan_exception=inputs.jiuyan_batch_exception,
        coverage_scope=coverage_scope,
        enumeration_completeness=enum_completeness,
        source_visible_override=inputs.jiuyan_source_visible_at,
        captured_at_override=inputs.jiuyan_captured_at,
    )

    # C6-A (Product 2: JiuyanEventEvidenceArtifact) — strictly isolated from C6-B
    s_leg_a, pa_a, conf_a, cand_a, rej_a, diags_a = _evaluate_s_leg_and_sort(
        request=request,
        prep=jiuyan_prep,
        batch=jiuyan_batch,
        manifest=manifest,
        q_mem=q_mem,
        catalog_snapshot=inputs.catalog_snapshot,
        taxonomy_snapshot=inputs.taxonomy_snapshot,
        snapshot_exception=inputs.snapshot_exception,
        effective_directory_view=request.directory_view,
        leg_enabled=inputs.event_leg_enabled,
        leg_output=inputs.event_leg_output,
        leg_exception=inputs.event_leg_exception,
        binding_source_override_status=inputs.binding_source_override_status,
    )
    p2_status = evaluate_jiuyan_product_status(jiuyan_prep.status, s_leg_a)
    p2_pub = derive_digest_publish_eligibility(p2_status)
    p2_tmp = JiuyanEventEvidenceArtifact(
        artifact_kind="JIUYAN_EVENT_EVIDENCE",
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        batch_id=jiuyan_prep.batch_id,
        directory_view=effective_dir_view,
        read_semantics="CURRENT_READ",
        contract_version=request.contract_version,
        producer_authority=pa_a,
        artifact_status=p2_status,
        digest_publish_eligibility=p2_pub,
        publish_eligibility=p2_pub,
        confirmed_queue=conf_a,
        candidate_queue=cand_a,
        rejected_diagnostics=rej_a,
        content_digest="",
        diagnostics=_dedup_sort_diagnostics((*jiuyan_prep.diagnostics, *diags_a)),
    )
    p2 = replace(p2_tmp, content_digest=compute_content_digest(p2_tmp))

    # C6-B (Product 3: JiuyanIndustryLogicEvidenceArtifact) — strictly isolated from C6-A
    s_leg_b, pa_b, conf_b, cand_b, rej_b, diags_b = _evaluate_s_leg_and_sort(
        request=request,
        prep=jiuyan_prep,
        batch=jiuyan_batch,
        manifest=manifest,
        q_mem=q_mem,
        catalog_snapshot=inputs.catalog_snapshot,
        taxonomy_snapshot=inputs.taxonomy_snapshot,
        snapshot_exception=inputs.snapshot_exception,
        effective_directory_view=request.directory_view,
        leg_enabled=inputs.industry_logic_leg_enabled,
        leg_output=inputs.industry_logic_leg_output,
        leg_exception=inputs.industry_logic_leg_exception,
        binding_source_override_status=inputs.binding_source_override_status,
    )
    p3_status = evaluate_jiuyan_product_status(jiuyan_prep.status, s_leg_b)
    p3_pub = derive_digest_publish_eligibility(p3_status)
    p3_tmp = JiuyanIndustryLogicEvidenceArtifact(
        artifact_kind="JIUYAN_INDUSTRY_LOGIC_EVIDENCE",
        claim_domain=INDUSTRY_LOGIC_CLAIM_DOMAIN,
        candidate_eligible_for_formal_mainline=False,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        batch_id=jiuyan_prep.batch_id,
        directory_view=effective_dir_view,
        read_semantics="CURRENT_READ",
        contract_version=request.contract_version,
        producer_authority=pa_b,
        artifact_status=p3_status,
        digest_publish_eligibility=p3_pub,
        publish_eligibility=p3_pub,
        confirmed_dataset=conf_b,
        candidate_dataset=cand_b,
        rejected_diagnostics=rej_b,
        content_digest="",
        diagnostics=_dedup_sort_diagnostics((*jiuyan_prep.diagnostics, *diags_b)),
    )
    p3 = replace(p3_tmp, content_digest=compute_content_digest(p3_tmp))

    # C7: Assemble & optional M12 handover (S3 vs S4)
    artifacts_by_kind: dict[str, M04ArtifactUnion] = {
        "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": manifest,
        "OFFICIAL_ROOT_FUNDING_SCOPE": funding_scope,
        "JYHF_EVENT_EVIDENCE": p1,
        "JIUYAN_EVENT_EVIDENCE": p2,
        "JIUYAN_INDUSTRY_LOGIC_EVIDENCE": p3,
    }

    handover_results_list: list[ArtifactHandoverResult] = []
    job_diags: list[Diagnostic] = []

    if not attempt_handover:
        # S3: handover_port not mounted
        for kind in CANONICAL_ARTIFACT_ORDER:
            art = artifacts_by_kind[kind]
            handover_results_list.append(
                ArtifactHandoverResult(
                    artifact_kind=kind,
                    save_status=SaveStatus.NOT_ATTEMPTED,
                    pinned_version_ref=None,
                    publish_eligibility=art.publish_eligibility,
                    handover_diagnostics=(),
                )
            )
    else:
        # S4: validate controlled m12_context & apply handover receipts
        ctx_ok, ctx_diags = validate_m12_context_for_m04(m12_context, request)
        if not ctx_ok:
            job_diags.extend(ctx_diags)
        for kind in CANONICAL_ARTIFACT_ORDER:
            art = artifacts_by_kind[kind]
            if not ctx_ok:
                updated_art, h_res = apply_handover_receipt(
                    art,
                    None,
                    context_diagnostics=ctx_diags,
                )
            else:
                exc_msg = (
                    handover_exceptions.get(kind)
                    if handover_exceptions is not None
                    else None
                )
                receipt = (
                    handover_receipts.get(kind)
                    if handover_receipts is not None
                    else None
                )
                updated_art, h_res = apply_handover_receipt(
                    art,
                    receipt,
                    exception_message=exc_msg,
                )
            artifacts_by_kind[kind] = updated_art
            handover_results_list.append(h_res)
            if h_res.save_status is SaveStatus.SAVE_FAILED:
                job_diags.extend(h_res.handover_diagnostics)

    final_manifest = artifacts_by_kind["SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST"]
    final_scope = artifacts_by_kind["OFFICIAL_ROOT_FUNDING_SCOPE"]
    final_p1 = artifacts_by_kind["JYHF_EVENT_EVIDENCE"]
    final_p2 = artifacts_by_kind["JIUYAN_EVENT_EVIDENCE"]
    final_p3 = artifacts_by_kind["JIUYAN_INDUSTRY_LOGIC_EVIDENCE"]
    assert isinstance(final_manifest, SubjectMembershipCoverageManifest)
    assert isinstance(final_scope, OfficialRootFundingScope)
    assert isinstance(final_p1, JyhfEventEvidenceArtifact)
    assert isinstance(final_p2, JiuyanEventEvidenceArtifact)
    assert isinstance(final_p3, JiuyanIndustryLogicEvidenceArtifact)

    any_failed = (
        jiuyan_prep.status is ArtifactStatus.FAILED
        or final_manifest.artifact_status is ArtifactStatus.FAILED
        or final_scope.artifact_status is ArtifactStatus.FAILED
        or final_p1.artifact_status is ArtifactStatus.FAILED
        or final_p2.artifact_status is ArtifactStatus.FAILED
        or final_p3.artifact_status is ArtifactStatus.FAILED
        or any(hr.save_status is SaveStatus.SAVE_FAILED for hr in handover_results_list)
    )
    job_status = ArtifactStatus.FAILED if any_failed else ArtifactStatus.COMPLETE

    return M04EvidenceRunOutput(
        run_id=request.run_id,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        job_status=job_status,
        jiuyan_prep=jiuyan_prep,
        membership_manifest=final_manifest,
        official_root_funding_scope=final_scope,
        jyhf_event_evidence=final_p1,
        jiuyan_event_evidence=final_p2,
        jiuyan_industry_logic_evidence=final_p3,
        handover_results=tuple(handover_results_list),
        job_diagnostics=_dedup_sort_diagnostics(job_diags),
    )


def run_m04_evidence(
    request: M04EvidenceRunRequest,
    *,
    m01: M04M01ReadPort,
    catalog_snapshot: OfficialL1CatalogSnapshot | None = None,
    taxonomy_snapshot: TaxonomyEdgesSnapshot | None = None,
    semantic_port: M04SemanticLegPort | None = None,
    handover_port: M04M12HandoverPort | None = None,
    m12_context: ExecutionContext | None = None,
) -> M04EvidenceRunOutput:
    """Port-wired RC-02 full-evidence organization public entrypoint (Contract §2.3(3)–(4))."""

    # S1 & S2: zero upstream reads and zero M12 calls
    if (
        not is_valid_aware_datetime(request.cutoff_at)
        or not isinstance(request.purpose, str)
        or request.purpose.strip() == ""
        or request.strict_pit
    ):
        return evaluate_m04_evidence_from_inputs(request, M04PureInputBundle())

    # C2: Read M01 Theme Directory
    dir_result: ReadResult[ThemeDirectoryRow] | None = None
    dir_exc: str | None = None
    try:
        dir_result = m01.read_theme_directory(
            scope=Scope.all(),
            purpose=request.purpose,
        )
    except Exception as exc:
        dir_exc = f"{type(exc).__name__}: {exc}"

    # Determine directory keys to query read_theme_members
    mem_result: ReadResult[ThemeMemberRow] | None = None
    mem_exc: str | None = None
    if dir_exc is None and dir_result is not None:
        q_dir = map_m01_quality(dir_result.quality)
        if q_dir in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
            dir_rows = list(dir_result.rows)  # L2/L3 all-rows semantics (§3)
            dir_keys = tuple(dict.fromkeys(r.raw_subject_id for r in dir_rows))
            try:
                mem_result = m01.read_theme_members(
                    trade_date=request.trade_date,
                    subject_ids=dir_keys,
                    purpose=request.purpose,
                )
            except Exception as exc:
                mem_exc = f"{type(exc).__name__}: {exc}"
        else:
            mem_result = ReadResult(
                rows=(),
                quality=dir_result.quality,
                source="subject_stock_daily_snapshot",
                scope=Scope.empty(),
                diagnostics=dir_result.diagnostics,
            )

    # C2: Read JYHF matched events (independent of Jiuyan)
    jyhf_result: ReadResult[JyhfMatchedEventRow] | None = None
    jyhf_exc: str | None = None
    try:
        jyhf_result = m01.read_jyhf_matched_events(
            trade_date=request.trade_date,
            purpose=request.purpose,
        )
    except Exception as exc:
        jyhf_exc = f"{type(exc).__name__}: {exc}"

    # C2: Read Jiuyan batch (independent of JYHF)
    jiuyan_result: ReadResult[JiuyanBatchRow] | None = None
    jiuyan_exc: str | None = None
    if request.jiuyan_batch_id is not None and request.jiuyan_batch_id.strip() != "":
        try:
            jiuyan_result = m01.read_jiuyan_batch(
                trade_date=request.trade_date,
                batch_id=request.jiuyan_batch_id,
                purpose=request.purpose,
            )
        except Exception as exc:
            jiuyan_exc = f"{type(exc).__name__}: {exc}"

    # Run M-leg pre-pass to obtain C6-Prep when semantic_port is mounted
    event_leg_out: SemanticLegOutput | None = None
    event_leg_exc: str | None = None
    logic_leg_out: SemanticLegOutput | None = None
    logic_leg_exc: str | None = None

    if semantic_port is not None:
        prelim = evaluate_m04_evidence_from_inputs(
            request,
            M04PureInputBundle(
                directory_result=dir_result,
                directory_exception=dir_exc,
                catalog_snapshot=catalog_snapshot,
                taxonomy_snapshot=taxonomy_snapshot,
                members_result=mem_result,
                members_exception=mem_exc,
                jyhf_events_result=jyhf_result,
                jyhf_events_exception=jyhf_exc,
                jiuyan_batch_result=jiuyan_result,
                jiuyan_batch_exception=jiuyan_exc,
            ),
        )
        assert prelim.jiuyan_prep is not None
        if prelim.jiuyan_prep.status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
            # Strictly isolated C6-A and C6-B invocations
            try:
                event_leg_out = semantic_port.extract_and_attribute_events(
                    trade_date=request.trade_date,
                    prep=prelim.jiuyan_prep,
                    directory_view=prelim.membership_manifest.directory_view
                    if prelim.membership_manifest is not None
                    else request.directory_view,
                )
            except Exception as exc:
                event_leg_exc = f"{type(exc).__name__}: {exc}"

            try:
                logic_leg_out = semantic_port.extract_and_attribute_industry_logic(
                    trade_date=request.trade_date,
                    prep=prelim.jiuyan_prep,
                    directory_view=prelim.membership_manifest.directory_view
                    if prelim.membership_manifest is not None
                    else request.directory_view,
                )
            except Exception as exc:
                logic_leg_exc = f"{type(exc).__name__}: {exc}"

    bundle = M04PureInputBundle(
        directory_result=dir_result,
        directory_exception=dir_exc,
        catalog_snapshot=catalog_snapshot,
        taxonomy_snapshot=taxonomy_snapshot,
        members_result=mem_result,
        members_exception=mem_exc,
        jyhf_events_result=jyhf_result,
        jyhf_events_exception=jyhf_exc,
        jiuyan_batch_result=jiuyan_result,
        jiuyan_batch_exception=jiuyan_exc,
        event_leg_enabled=semantic_port is not None,
        event_leg_output=event_leg_out,
        event_leg_exception=event_leg_exc,
        industry_logic_leg_enabled=semantic_port is not None,
        industry_logic_leg_output=logic_leg_out,
        industry_logic_leg_exception=logic_leg_exc,
    )

    if handover_port is None:
        return evaluate_m04_evidence_from_inputs(request, bundle, attempt_handover=False)

    # S4: compute artifacts first, validate m12_context, then invoke append-only handover port
    computed = evaluate_m04_evidence_from_inputs(request, bundle, attempt_handover=False)
    assert computed.jiuyan_prep is not None
    assert computed.membership_manifest is not None
    assert computed.official_root_funding_scope is not None
    assert computed.jyhf_event_evidence is not None
    assert computed.jiuyan_event_evidence is not None
    assert computed.jiuyan_industry_logic_evidence is not None

    ctx_ok, _ = validate_m12_context_for_m04(m12_context, request)
    if not ctx_ok:
        return evaluate_m04_evidence_from_inputs(
            request,
            bundle,
            m12_context=m12_context,
            attempt_handover=True,
        )

    assert m12_context is not None
    dir_q_str = "FAILED" if dir_exc is not None or dir_result is None else dir_result.quality
    mem_q_str = "FAILED" if mem_exc is not None or mem_result is None else mem_result.quality
    jyhf_q_str = (
        "FAILED"
        if jyhf_exc is not None
        else ("BLOCKED" if jyhf_result is None else jyhf_result.quality)
    )
    jiuyan_q_str = (
        "FAILED"
        if jiuyan_exc is not None
        else (
            "BLOCKED"
            if request.jiuyan_batch_id is None or request.jiuyan_batch_id.strip() == ""
            else ("FAILED" if jiuyan_result is None else jiuyan_result.quality)
        )
    )

    artifacts_map: dict[str, M04ArtifactUnion] = {
        "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": computed.membership_manifest,
        "OFFICIAL_ROOT_FUNDING_SCOPE": computed.official_root_funding_scope,
        "JYHF_EVENT_EVIDENCE": computed.jyhf_event_evidence,
        "JIUYAN_EVENT_EVIDENCE": computed.jiuyan_event_evidence,
        "JIUYAN_INDUSTRY_LOGIC_EVIDENCE": computed.jiuyan_industry_logic_evidence,
    }
    receipts: dict[str, HandoverReceipt | None] = {}
    exceptions: dict[str, str] = {}

    for kind in CANONICAL_ARTIFACT_ORDER:
        art = artifacts_map[kind]
        ev_refs = build_m04_evidence_refs(
            artifact=art,
            dir_quality=dir_q_str,
            mem_quality=mem_q_str,
            jyhf_quality=jyhf_q_str,
            jiuyan_quality=jiuyan_q_str,
            manifest=computed.membership_manifest,
            jiuyan_prep=computed.jiuyan_prep,
        )
        nvk = derive_m04_natural_version_key(art)
        try:
            receipts[kind] = handover_port.save_m04_artifact(
                kind,
                art,
                m12_context=m12_context,
                evidence_refs=ev_refs,
                natural_version_key=nvk,
            )
        except Exception as exc:
            exceptions[kind] = f"{type(exc).__name__}: {exc}"

    return evaluate_m04_evidence_from_inputs(
        request,
        bundle,
        handover_receipts=receipts,
        handover_exceptions=exceptions,
        m12_context=m12_context,
        attempt_handover=True,
    )
