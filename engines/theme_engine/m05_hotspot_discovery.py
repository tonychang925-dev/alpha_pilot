"""Pure M05 Hotspot Candidate Discovery engine (Contract v0.1.2, Design v0.1.2, RC-07a).

100% deterministic module:
- C1: Request validation, forbidden-source rejection, row integrity check, M04 RC-01(M) root verification
- C2: Deterministic deduplication, directional inclusion aggregation, anti-prohibition guards, analyst merge versioning
- C3: 24-cell exhaustive representative-root history identity classification & member diagnostic isolation
- C4: Immutable FixedCandidateSet assembly, M05-DIGEST-v2 deterministic SHA-256, and M12 append-only handover

Zero SQL, zero database connections, zero LLM calls, zero fallback/mock/stub logic,
and strict Phase 1A CURRENT_READ enforcement.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime, timezone
import hashlib
import json
import re
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Diagnostic, DirectorySnapshotView, directory_view_digest_json
from core.contracts.m05 import (
    DIGEST_SCHEMA_VERSION,
    FORBIDDEN_AGGREGATION_BASES,
    FORBIDDEN_HOTSPOT_SOURCE_TOKENS,
    FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    READ_SEMANTICS_PHASE1A,
    AggregationEvidence,
    AggregationProposal,
    AnalystMergeDirective,
    AppliedInclusionRecord,
    ArtifactStatus,
    CandidateCluster,
    CandidateDiscoveryRequest,
    CandidateDiscoveryRunOutput,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    HandoverReceipt,
    HistoryIdentityRecord,
    HotspotBatchReadResult,
    IdentityClassification,
    InclusionRule,
    LivePresenceStatus,
    M01HotspotReadPort,
    M04RootMapEntry,
    M04RootMapPort,
    M05PureInputBundle,
    M12CandidateHandoverPort,
    M12HistoryIdentityPort,
    MemberIdentityDiagnostic,
    PublishEligibility,
    RawHotspotRecord,
    RawHotspotRef,
    SaveStatus,
    UnmappedHotspotRecord,
)


# ---------------------------------------------------------------------------
# Status Total Order, Time & Validation Helpers
# ---------------------------------------------------------------------------

STATUS_SEVERITY: Mapping[ArtifactStatus, int] = {
    ArtifactStatus.COMPLETE: 1,
    ArtifactStatus.PARTIAL: 2,
    ArtifactStatus.NOT_EVALUABLE: 3,
    ArtifactStatus.UNKNOWN: 4,
    ArtifactStatus.BLOCKED: 5,
    ArtifactStatus.FAILED: 6,
}

_FORBIDDEN_SOURCE_SUBSTRINGS: tuple[str, ...] = (
    "ap-r38",
    "ap_r38",
    "ap-r39a",
    "ap_r39a",
    "ap-r39b",
    "ap_r39b",
    "jyhf_event",
    "jyhf_raw",
    "jiuyan",
    "recap_news",
    "raw_news",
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


def is_forbidden_implicit_version(token: str | None) -> bool:
    if token is None or not isinstance(token, str):
        return True
    stripped = token.strip()
    if stripped == "":
        return True
    return stripped.lower() in FORBIDDEN_IMPLICIT_VERSION_TOKENS


def is_forbidden_hotspot_source(source: str | None) -> bool:
    """Detect forbidden AP-R38 / AP-R39a / AP-R39b recap-news or Jiuyan attribution sources."""

    if source is None or not isinstance(source, str):
        return False
    norm = source.strip().lower()
    if norm in FORBIDDEN_HOTSPOT_SOURCE_TOKENS:
        return True
    return any(sub in norm for sub in _FORBIDDEN_SOURCE_SUBSTRINGS)


def _candidate_set_seq(parent_candidate_set_version: str | None) -> int:
    if parent_candidate_set_version is None:
        return 1
    m = re.search(r"-v(\d+)(?:-[0-9a-f]{16})?$", parent_candidate_set_version.strip())
    if m is None:
        m = re.search(r"[vV](\d+)$", parent_candidate_set_version.strip())
    return int(m.group(1)) + 1 if m else 2


def derive_content_candidate_set_version(candidate_set: "FixedCandidateSet") -> str:
    """B-2: m05-{yyyymmdd}-v{seq}-{fp16}; fp16 is the first 16 hex of the
    SHA-256 of the complete new digest preimage excluding
    candidate_set_version / content_digest / run_id.  content_digest then
    includes the full version, so there is no cycle and identical content
    reruns to the identical version."""
    preimage = _digest_preimage_dict(candidate_set)
    preimage.pop("candidate_set_version")
    fp16 = hashlib.sha256(_canonical_json(preimage).encode("utf-8")).hexdigest()[:16]
    seq = _candidate_set_seq(candidate_set.parent_candidate_set_version)
    return f"m05-{candidate_set.trade_date:%Y%m%d}-v{seq}-{fp16}"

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


def _sort_raw_hotspot_refs(
    refs: Sequence[RawHotspotRef],
) -> tuple[RawHotspotRef, ...]:
    seen: dict[tuple, RawHotspotRef] = {}
    for ref in refs:
        k = (
            ref.raw_subject_key,
            ref.source,
            ref.batch_id,
            ref.verified_l1_root_id or "",
            tuple(ref.root_mapping_path),
            tuple(ref.mapping_paths),
        )
        if k not in seen:
            seen[k] = ref
    return tuple(seen[k] for k in sorted(seen))


def _sort_applied_inclusions(
    rules: Sequence[AppliedInclusionRecord],
) -> tuple[AppliedInclusionRecord, ...]:
    seen: dict[tuple[str, str, str], AppliedInclusionRecord] = {}
    for r in rules:
        k = (r.rule_id, r.small_root_id, r.large_root_id)
        if k not in seen:
            seen[k] = r
    return tuple(seen[k] for k in sorted(seen))


def _sort_unmapped_hotspots(
    records: Sequence[UnmappedHotspotRecord],
) -> tuple[UnmappedHotspotRecord, ...]:
    return tuple(
        sorted(
            records,
            key=lambda u: (
                u.raw_subject_key or "",
                u.source,
                u.batch_id,
                u.status.value,
                u.reason_code,
                tuple(u.mapping_paths),
            ),
        )
    )


# ---------------------------------------------------------------------------
# Deterministic Digest Engine (M05-DIGEST-v2, Contract §4.1 & §4.2)
# ---------------------------------------------------------------------------


def _serialize_diagnostics_for_digest(
    diagnostics: Sequence[Diagnostic],
) -> list[dict[str, Any]]:
    ordered = _dedup_sort_diagnostics(diagnostics)
    return [
        {
            "code": d.code,
            "field": d.field,
            "key": list(d.key) if d.key is not None else None,
            "message": d.message,
        }
        for d in ordered
    ]


def _serialize_member_diagnostic_for_digest(
    m: MemberIdentityDiagnostic,
) -> dict[str, Any]:
    return {
        "active_permanent_mainline_ids": sorted(m.active_permanent_mainline_ids),
        "diagnostics": _serialize_diagnostics_for_digest(m.diagnostics),
        "live_mainline_id": m.live_mainline_id,
        "live_status": m.live_status.value,
        "member_root_id": m.member_root_id,
        "query_status": m.query_status.value,
    }


def _serialize_candidate_for_digest(c: CandidateCluster) -> dict[str, Any]:
    ordered_inclusions = _sort_applied_inclusions(
        c.aggregation_evidence.inclusion_rules_applied
    )
    ordered_refs = _sort_raw_hotspot_refs(c.aggregation_evidence.raw_hotspot_refs)
    ordered_member_diags = sorted(
        c.member_identity_diagnostics,
        key=lambda m: m.member_root_id,
    )
    return {
        "aggregation_evidence": {
            "analyst_merge_ref": c.aggregation_evidence.analyst_merge_ref,
            "inclusion_rules_applied": [
                {
                    "large_root_id": r.large_root_id,
                    "rule_id": r.rule_id,
                    "small_root_id": r.small_root_id,
                }
                for r in ordered_inclusions
            ],
            "raw_hotspot_refs": [
                {
                    "batch_id": ref.batch_id,
                    "raw_subject_key": ref.raw_subject_key,
                    "mapping_paths": [list(x) for x in ref.mapping_paths],
                    "root_mapping_path": list(ref.root_mapping_path),
                    "source": ref.source,
                    "verified_l1_root_id": ref.verified_l1_root_id,
                }
                for ref in ordered_refs
            ],
        },
        "downstream_dispatch_eligibility": c.downstream_dispatch_eligibility.value,
        "identity_classification": c.identity_classification.value,
        "member_identity_diagnostics": [
            _serialize_member_diagnostic_for_digest(m)
            for m in ordered_member_diags
        ],
        "member_root_ids": sorted(c.member_root_ids),
        "representative_root_id": c.representative_root_id,
        "resolved_mainline_id": c.resolved_mainline_id,
    }


def _digest_preimage_dict(candidate_set: FixedCandidateSet) -> dict[str, Any]:
    """Build canonical UTF-8 JSON preimage for M05-DIGEST-v2 (Contract §4.1).

    Includes exactly the 14 contract top-level keys; explicitly excludes
    content_digest, publish_eligibility, run_id, and handover output fields.
    """

    ordered_candidates = sorted(
        candidate_set.candidates,
        key=lambda c: c.representative_root_id,
    )
    ordered_unmapped = _sort_unmapped_hotspots(candidate_set.unmapped_hotspots)

    preimage: dict[str, Any] = {
        "artifact_status": candidate_set.artifact_status.value,
        "candidate_set_version": candidate_set.candidate_set_version,
        "candidates": [
            _serialize_candidate_for_digest(c) for c in ordered_candidates
        ],
        "cutoff_at": to_utc_micro_iso(candidate_set.cutoff_at),
        "diagnostics": _serialize_diagnostics_for_digest(candidate_set.diagnostics),
        "digest_publish_eligibility": candidate_set.digest_publish_eligibility.value,
        "digest_schema_version": candidate_set.digest_schema_version,
        "directory_view": directory_view_digest_json(candidate_set.directory_view),
        "hotspot_batch_id": candidate_set.hotspot_batch_id,
        "parent_candidate_set_version": candidate_set.parent_candidate_set_version,
        "read_semantics": candidate_set.read_semantics,
        "rule_version": candidate_set.rule_version,
        "trade_date": candidate_set.trade_date.isoformat(),
        "unmapped_hotspots": [
            {
                "batch_id": u.batch_id,
                "raw_subject_key": u.raw_subject_key,
                "reason_code": u.reason_code,
                "mapping_paths": [list(x) for x in u.mapping_paths],
                "root_mapping_path": list(u.root_mapping_path),
                "source": u.source,
                "status": u.status.value,
                "verified_l1_root_id": u.verified_l1_root_id,
            }
            for u in ordered_unmapped
        ],
    }
    return preimage


def canonical_digest_preimage(candidate_set: FixedCandidateSet) -> bytes:
    return _canonical_json(_digest_preimage_dict(candidate_set)).encode("utf-8")


def compute_content_digest(candidate_set: FixedCandidateSet) -> str:
    """Compute 64-char lowercase hex SHA-256 per M05-DIGEST-v2."""

    return hashlib.sha256(canonical_digest_preimage(candidate_set)).hexdigest()


def verify_m05_digest(
    candidate_set: FixedCandidateSet,
    claimed_digest: str | None = None,
) -> bool:
    """Verify M05-DIGEST-v2 payload digest integrity (M12 Contract §5.2 M12-GV-01 alignment)."""

    expected = claimed_digest if claimed_digest is not None else candidate_set.content_digest
    return compute_content_digest(candidate_set) == expected


def _build_fixed_candidate_set(
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    rule_version: str,
    candidate_set_version: str | None,
    parent_candidate_set_version: str | None,
    hotspot_batch_id: str | None,
    directory_view: DirectorySnapshotView | None,
    artifact_status: ArtifactStatus,
    digest_publish_eligibility: PublishEligibility,
    candidates: Sequence[CandidateCluster],
    unmapped_hotspots: Sequence[UnmappedHotspotRecord],
    diagnostics: Sequence[Diagnostic],
) -> FixedCandidateSet:
    ordered_candidates = tuple(
        sorted(candidates, key=lambda c: c.representative_root_id)
    )
    ordered_unmapped = _sort_unmapped_hotspots(unmapped_hotspots)
    ordered_diags = _dedup_sort_diagnostics(diagnostics)
    draft = FixedCandidateSet(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id=run_id,
        rule_version=rule_version,
        candidate_set_version=candidate_set_version or "",
        parent_candidate_set_version=parent_candidate_set_version,
        hotspot_batch_id=hotspot_batch_id,
        directory_view=directory_view,
        read_semantics=READ_SEMANTICS_PHASE1A,
        artifact_status=artifact_status,
        digest_publish_eligibility=digest_publish_eligibility,
        publish_eligibility=digest_publish_eligibility,
        candidates=ordered_candidates,
        unmapped_hotspots=ordered_unmapped,
        content_digest="0" * 64,
        diagnostics=ordered_diags,
        digest_schema_version=DIGEST_SCHEMA_VERSION,
    )
    derived = derive_content_candidate_set_version(draft)
    if candidate_set_version is not None and candidate_set_version != derived:
        # M-01: an explicit version is only an assertion of the B-2
        # content-derived value, never an alternative naming path.  The
        # whole run is BLOCKED with no candidate asset, and _finalize
        # refuses handover for this diagnostic (zero persistence).
        draft = replace(
            draft,
            candidate_set_version="",
            artifact_status=ArtifactStatus.BLOCKED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            candidates=(),
            unmapped_hotspots=(),
            diagnostics=_dedup_sort_diagnostics((
                *draft.diagnostics,
                Diagnostic(
                    code="M05_VERSION_OVERRIDE_MISMATCH",
                    field="candidate_set_version",
                    message=(
                        f"explicit candidate_set_version {candidate_set_version!r} "
                        f"!= B-2 content-derived {derived!r}"
                    ),
                ),
            )),
        )
        derived = derive_content_candidate_set_version(draft)
    draft = replace(draft, candidate_set_version=derived)
    return replace(draft, content_digest=compute_content_digest(draft))


# ---------------------------------------------------------------------------
# C3 Pure 24-Cell Exhaustive Identity Classification (Design §4.3 & Contract §3.1(5))
# ---------------------------------------------------------------------------


def classify_identity_24_cell(
    *,
    precondition_and_registry_ok: bool,
    reg_count: int,
    live_status: LivePresenceStatus,
    unique_mainline_id: str | None = None,
    live_mainline_id: str | None = None,
) -> tuple[
    IdentityClassification,
    str | None,
    DownstreamDispatchEligibility,
    tuple[str, ...],
]:
    """Deterministic 2 x 3 x 4 = 24-cell exhaustive classification (P1 > P2 > P3 > P4).

    Returns (classification, resolved_mainline_id, dispatch_eligibility, diagnostic_codes).
    """

    # Cells 1-12: Dimension A == INVALID_OR_FAILED -> P1 BLOCKED
    if not precondition_and_registry_ok:
        return (
            IdentityClassification.BLOCKED,
            None,
            DownstreamDispatchEligibility.STOPPED_BLOCKED,
            ("M05_IDENTITY_SOURCE_UNAVAILABLE",),
        )

    if reg_count < 0:
        return (
            IdentityClassification.BLOCKED,
            None,
            DownstreamDispatchEligibility.STOPPED_BLOCKED,
            ("M05_IDENTITY_SOURCE_UNAVAILABLE",),
        )

    # Cells 21-24: Dimension A == OK, reg_count >= 2 -> P1 BLOCKED (multi-permanent conflict)
    if reg_count >= 2:
        codes = ["M05_IDENTITY_MULTI_PERMANENT_CONFLICT"]
        if live_status is LivePresenceStatus.LIVE_CONFLICT:
            codes.append("M05_IDENTITY_LIVE_CONFLICT")
        elif live_status is LivePresenceStatus.LIVE_UNAVAILABLE:
            codes.append("M05_IDENTITY_SOURCE_UNAVAILABLE")
        return (
            IdentityClassification.BLOCKED,
            None,
            DownstreamDispatchEligibility.STOPPED_BLOCKED,
            tuple(codes),
        )

    # Cells 13-16: Dimension A == OK, reg_count == 0
    if reg_count == 0:
        if live_status is LivePresenceStatus.NOT_LIVE:
            # Cell 13: P4 FIRST_TIME
            return (
                IdentityClassification.FIRST_TIME,
                None,
                DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
                (),
            )
        if live_status is LivePresenceStatus.LIVE_UNAVAILABLE:
            # Cell 16: P1 BLOCKED
            return (
                IdentityClassification.BLOCKED,
                None,
                DownstreamDispatchEligibility.STOPPED_BLOCKED,
                ("M05_IDENTITY_SOURCE_UNAVAILABLE",),
            )
        # Cell 14 (LIVE_MATCH impossible when reg_count==0) & Cell 15 (LIVE_CONFLICT) -> P1 BLOCKED
        return (
            IdentityClassification.BLOCKED,
            None,
            DownstreamDispatchEligibility.STOPPED_BLOCKED,
            ("M05_IDENTITY_LIVE_CONFLICT",),
        )

    # Cells 17-20: Dimension A == OK, reg_count == 1
    if (
        unique_mainline_id is None
        or not isinstance(unique_mainline_id, str)
        or unique_mainline_id.strip() == ""
    ):
        return (
            IdentityClassification.BLOCKED,
            None,
            DownstreamDispatchEligibility.STOPPED_BLOCKED,
            ("M05_IDENTITY_SOURCE_UNAVAILABLE",),
        )

    if live_status is LivePresenceStatus.LIVE_UNAVAILABLE:
        # Cell 20: P1 BLOCKED
        return (
            IdentityClassification.BLOCKED,
            None,
            DownstreamDispatchEligibility.STOPPED_BLOCKED,
            ("M05_IDENTITY_SOURCE_UNAVAILABLE",),
        )

    if live_status is LivePresenceStatus.LIVE_CONFLICT:
        # Cell 19: P1 BLOCKED
        return (
            IdentityClassification.BLOCKED,
            None,
            DownstreamDispatchEligibility.STOPPED_BLOCKED,
            ("M05_IDENTITY_LIVE_CONFLICT",),
        )

    if live_status is LivePresenceStatus.LIVE_MATCH:
        # Defensive consistency check: if live_mainline_id is supplied, it must match unique_mainline_id
        if live_mainline_id is not None and live_mainline_id != unique_mainline_id:
            return (
                IdentityClassification.BLOCKED,
                None,
                DownstreamDispatchEligibility.STOPPED_BLOCKED,
                ("M05_IDENTITY_LIVE_CONFLICT",),
            )
        # Cell 18: P2 LIVE_EXISTING
        return (
            IdentityClassification.LIVE_EXISTING,
            unique_mainline_id,
            DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
            (),
        )

    # Cell 17: live_status is NOT_LIVE -> P3 HISTORICAL_RESTART
    return (
        IdentityClassification.HISTORICAL_RESTART,
        unique_mainline_id,
        DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        (),
    )


# ---------------------------------------------------------------------------
# C2 Directional Concept Aggregation & Anti-Prohibition Engine (AP-R3)
# ---------------------------------------------------------------------------


def _aggregate_accepted_roots(
    *,
    accepted_refs_by_root: Mapping[str, Sequence[RawHotspotRef]],
    inclusion_rules: Sequence[InclusionRule],
    aggregation_proposals: Sequence[AggregationProposal],
    verified_l1_catalog_roots: frozenset[str],
) -> tuple[
    list[tuple[str, tuple[str, ...], AggregationEvidence]],
    list[CandidateCluster],
    list[Diagnostic],
    bool,
]:
    """Run C2 deduplication, directional inclusion, anti-prohibition checks, and conflict isolation.

    Returns:
      - legal_groups: list of (representative_root_id, member_root_ids, AggregationEvidence) for C3
      - c2_blocked_clusters: candidate-level BLOCKED clusters (do NOT enter C3)
      - diagnostics: list of C2 diagnostics
      - has_c2_conflict: True iff any candidate-level cyclic/multi-inclusion conflict occurred
    """

    accepted_root_set = frozenset(accepted_refs_by_root.keys())
    diagnostics: list[Diagnostic] = []
    valid_rules: list[InclusionRule] = []
    seen_rule_edges: set[tuple[str, str, str]] = set()

    # 1. Validate authoritative InclusionRules (rejecting malformed or virtual-root rules)
    for rule in inclusion_rules:
        if (
            not isinstance(rule.rule_id, str)
            or rule.rule_id.strip() == ""
            or not isinstance(rule.authority_version, str)
            or rule.authority_version.strip() == ""
            or not isinstance(rule.small_root_id, str)
            or rule.small_root_id.strip() == ""
            or not isinstance(rule.large_root_id, str)
            or rule.large_root_id.strip() == ""
        ):
            diagnostics.append(
                Diagnostic(
                    code="M05_AGGREGATION_RULE_REJECTED",
                    field="inclusion_rules",
                    key=(rule.rule_id, rule.small_root_id, rule.large_root_id),
                    message="InclusionRule missing required rule_id/authority_version/root_id; rejected without blocking valid L1 candidates",
                )
            )
            continue

        if rule.small_root_id == rule.large_root_id:
            diagnostics.append(
                Diagnostic(
                    code="M05_AGGREGATION_RULE_REJECTED",
                    field="inclusion_rules",
                    key=(rule.rule_id, rule.small_root_id, rule.large_root_id),
                    message="Self-inclusion rule rejected; original L1 candidate preserved",
                )
            )
            continue

        # Rule irrelevant if neither root is present in today's accepted hotspots
        if (
            rule.small_root_id not in accepted_root_set
            and rule.large_root_id not in accepted_root_set
        ):
            continue

        # Anti-prohibition: forbidden virtual/unverified root fabrication
        if rule.large_root_id not in verified_l1_catalog_roots:
            diagnostics.append(
                Diagnostic(
                    code="M05_AGGREGATION_RULE_REJECTED",
                    field="inclusion_rules",
                    key=(rule.rule_id, rule.small_root_id, rule.large_root_id),
                    message=(
                        f"Target large_root_id {rule.large_root_id!r} is not a verified official L1 root; "
                        "virtual/unverified root creation forbidden; original L1 candidates preserved independently"
                    ),
                )
            )
            continue

        if rule.small_root_id not in verified_l1_catalog_roots:
            diagnostics.append(
                Diagnostic(
                    code="M05_AGGREGATION_RULE_REJECTED",
                    field="inclusion_rules",
                    key=(rule.rule_id, rule.small_root_id, rule.large_root_id),
                    message=(
                        f"Source small_root_id {rule.small_root_id!r} is not a verified official L1 root; "
                        "rule rejected and original L1 candidates preserved independently"
                    ),
                )
            )
            continue

        edge_key = (rule.rule_id, rule.small_root_id, rule.large_root_id)
        if edge_key not in seen_rule_edges:
            seen_rule_edges.add(edge_key)
            valid_rules.append(rule)

    # 2. Evaluate anti-prohibition AggregationProposals (never triggers candidate BLOCKED)
    authoritative_pairs: set[tuple[str, str]] = {
        (r.small_root_id, r.large_root_id) for r in valid_rules
    }
    for prop in aggregation_proposals:
        norm_basis = prop.basis.strip().upper() if isinstance(prop.basis, str) else ""
        if norm_basis in FORBIDDEN_AGGREGATION_BASES or norm_basis != "AUTHORITATIVE_INCLUSION":
            diagnostics.append(
                Diagnostic(
                    code="M05_AGGREGATION_RULE_REJECTED",
                    field="aggregation_proposals",
                    key=(prop.proposal_id, prop.source_root_id, prop.target_root_id),
                    message=(
                        f"Forbidden aggregation basis {prop.basis!r} rejected; "
                        "original valid L1 candidates preserved independently"
                    ),
                )
            )
            continue
        if prop.target_root_id not in verified_l1_catalog_roots:
            diagnostics.append(
                Diagnostic(
                    code="M05_AGGREGATION_RULE_REJECTED",
                    field="aggregation_proposals",
                    key=(prop.proposal_id, prop.source_root_id, prop.target_root_id),
                    message=(
                        f"Target {prop.target_root_id!r} is not a verified official L1 root; "
                        "forbidden virtual root creation rejected"
                    ),
                )
            )
            continue
        if (prop.target_root_id, prop.source_root_id) in authoritative_pairs:
            diagnostics.append(
                Diagnostic(
                    code="M05_AGGREGATION_RULE_REJECTED",
                    field="aggregation_proposals",
                    key=(prop.proposal_id, prop.source_root_id, prop.target_root_id),
                    message=(
                        f"Reverse big-into-small merge {prop.source_root_id!r} -> {prop.target_root_id!r} "
                        "rejected; original valid L1 candidates preserved independently"
                    ),
                )
            )
            continue
        if (prop.source_root_id, prop.target_root_id) not in authoritative_pairs:
            diagnostics.append(
                Diagnostic(
                    code="M05_AGGREGATION_RULE_REJECTED",
                    field="aggregation_proposals",
                    key=(prop.proposal_id, prop.source_root_id, prop.target_root_id),
                    message=(
                        "Aggregation proposal lacks matching authoritative InclusionRule; "
                        "original valid L1 candidates preserved independently"
                    ),
                )
            )

    # 3. Build active directed inclusion graph over relevant roots
    outgoing: dict[str, set[str]] = defaultdict(set)
    undirected: dict[str, set[str]] = defaultdict(set)
    rules_by_edge: dict[tuple[str, str], list[InclusionRule]] = defaultdict(list)
    graph_nodes: set[str] = set(accepted_root_set)

    for rule in valid_rules:
        if rule.small_root_id in accepted_root_set:
            outgoing[rule.small_root_id].add(rule.large_root_id)
            undirected[rule.small_root_id].add(rule.large_root_id)
            undirected[rule.large_root_id].add(rule.small_root_id)
            rules_by_edge[(rule.small_root_id, rule.large_root_id)].append(rule)
            graph_nodes.add(rule.small_root_id)
            graph_nodes.add(rule.large_root_id)

    # Include transitive rules starting from nodes reachable from accepted roots
    changed = True
    while changed:
        changed = False
        for rule in valid_rules:
            if rule.small_root_id in graph_nodes and rule.large_root_id not in outgoing[rule.small_root_id]:
                outgoing[rule.small_root_id].add(rule.large_root_id)
                undirected[rule.small_root_id].add(rule.large_root_id)
                undirected[rule.large_root_id].add(rule.small_root_id)
                rules_by_edge[(rule.small_root_id, rule.large_root_id)].append(rule)
                if rule.large_root_id not in graph_nodes:
                    graph_nodes.add(rule.large_root_id)
                changed = True

    # 4. Cycle detection & maximal sink reachability
    def _reaches_cycle_or_sinks(start: str) -> tuple[bool, set[str]]:
        sinks: set[str] = set()
        has_cycle = False
        visiting: set[str] = set()
        visited_acyclic: set[str] = set()

        def dfs(node: str) -> None:
            nonlocal has_cycle
            if node in visiting:
                has_cycle = True
                return
            if node in visited_acyclic:
                return
            visiting.add(node)
            nbrs = outgoing.get(node, set())
            if not nbrs:
                sinks.add(node)
            else:
                for nxt in sorted(nbrs):
                    dfs(nxt)
            visiting.remove(node)
            if not has_cycle:
                visited_acyclic.add(node)

        dfs(start)
        return has_cycle, sinks

    cycle_nodes: set[str] = set()
    multi_parent_nodes: set[str] = set()
    unique_sink_by_node: dict[str, str] = {}

    for node in sorted(graph_nodes):
        in_cycle, sinks = _reaches_cycle_or_sinks(node)
        if in_cycle:
            cycle_nodes.add(node)
        elif len(sinks) >= 2:
            multi_parent_nodes.add(node)
        else:
            unique_sink_by_node[node] = next(iter(sinks))

    # 5. Partition into weakly connected components; isolate conflicted components only
    visited_comp: set[str] = set()
    legal_groups: list[tuple[str, tuple[str, ...], AggregationEvidence]] = []
    c2_blocked_clusters: list[CandidateCluster] = []
    has_c2_conflict = False

    for root in sorted(accepted_root_set):
        if root in visited_comp:
            continue
        comp: set[str] = set()
        stack = [root]
        while stack:
            cur = stack.pop()
            if cur in comp:
                continue
            comp.add(cur)
            for nxt in undirected.get(cur, set()):
                if nxt not in comp:
                    stack.append(nxt)
        visited_comp.update(comp)

        comp_accepted = sorted(comp & accepted_root_set)
        comp_cycles = sorted(comp & cycle_nodes)
        comp_multi = sorted(comp & multi_parent_nodes)

        if comp_cycles or comp_multi:
            # A4 / frozen U02: no covering evidence or a non-unique/cyclic
            # target means keep independent with diagnostics; the stricter
            # candidate-level BLOCKED is not the frozen design.
            reason_detail = []
            if comp_cycles:
                reason_detail.append(f"cyclic_inclusion={comp_cycles}")
            if comp_multi:
                reason_detail.append(f"multi_non_unique_inclusion={comp_multi}")
            detail_str = "; ".join(reason_detail)
            for r in comp_accepted:
                legal_groups.append((r, (r,), AggregationEvidence(
                    raw_hotspot_refs=_sort_raw_hotspot_refs(accepted_refs_by_root[r]),
                    inclusion_rules_applied=(), analyst_merge_ref=None,
                )))
                diagnostics.append(Diagnostic(
                    code="M05_AGGREGATION_KEPT_INDEPENDENT",
                    field="representative_root_id", key=(r,),
                    message=f"Candidate root {r!r} kept independent ({detail_str}); unique broader target not proven",
                ))
            continue

        # Acyclic & every node in comp has a unique maximal sink -> group by representative sink
        by_rep: dict[str, set[str]] = defaultdict(set)
        for r in comp_accepted:
            rep = unique_sink_by_node[r]
            by_rep[rep].add(r)
            by_rep[rep].add(rep)

        for rep in sorted(by_rep.keys()):
            members = tuple(sorted(by_rep[rep]))
            member_set = set(members)
            refs_collected: list[RawHotspotRef] = []
            for m in members:
                if m in accepted_refs_by_root:
                    refs_collected.extend(accepted_refs_by_root[m])
            applied: list[AppliedInclusionRecord] = []
            for (src, dst), rule_list in rules_by_edge.items():
                if src in member_set and dst in member_set:
                    for rl in rule_list:
                        applied.append(
                            AppliedInclusionRecord(
                                rule_id=rl.rule_id,
                                small_root_id=rl.small_root_id,
                                large_root_id=rl.large_root_id,
                            )
                        )
            evidence = AggregationEvidence(
                raw_hotspot_refs=_sort_raw_hotspot_refs(refs_collected),
                inclusion_rules_applied=_sort_applied_inclusions(applied),
                analyst_merge_ref=None,
            )
            legal_groups.append((rep, members, evidence))

    return legal_groups, c2_blocked_clusters, diagnostics, has_c2_conflict


# ---------------------------------------------------------------------------
# C3 Cluster Identity Evaluation (Representative Authoritative + Member Isolated)
# ---------------------------------------------------------------------------


def evaluate_cluster_identity(
    *,
    representative_root_id: str,
    member_root_ids: tuple[str, ...],
    aggregation_evidence: AggregationEvidence,
    trade_date: date,
    m12_snapshot_version: str | None,
    purpose: str,
    verified_l1_catalog_roots: frozenset[str],
    m12_history_port: M12HistoryIdentityPort | None = None,
    history_by_root: Mapping[str, HistoryIdentityRecord] | None = None,
    history_exception_by_root: Mapping[str, str] | None = None,
) -> tuple[CandidateCluster, list[Diagnostic], bool]:
    """Evaluate C3 for a single legal C2 cluster.

    Returns (CandidateCluster, diagnostics, is_technical_failure).
    Member diagnostic failures are strictly isolated and never flip is_technical_failure or representative classification.
    """

    diags: list[Diagnostic] = []

    # Step 1 (P1(a)): Representative AND every member must hold verified official L1 qualification
    invalid_roots = [
        r
        for r in sorted(set((representative_root_id, *member_root_ids)))
        if r not in verified_l1_catalog_roots
    ]
    if invalid_roots:
        for r in invalid_roots:
            diags.append(
                Diagnostic(
                    code="M05_ROOT_L1_QUALIFICATION_INVALID",
                    field="member_root_ids" if r != representative_root_id else "representative_root_id",
                    key=(r,),
                    message=f"Root {r!r} lacks verified official L1 qualification (P1(a)); candidate BLOCKED",
                )
            )
        cluster = CandidateCluster(
            representative_root_id=representative_root_id,
            member_root_ids=tuple(sorted(set(member_root_ids))),
            aggregation_evidence=aggregation_evidence,
            identity_classification=IdentityClassification.BLOCKED,
            resolved_mainline_id=None,
            downstream_dispatch_eligibility=DownstreamDispatchEligibility.STOPPED_BLOCKED,
            member_identity_diagnostics=(),
        )
        return cluster, diags, False

    def _query_history(root_id: str) -> tuple[HistoryIdentityRecord | None, str | None]:
        if history_exception_by_root is not None and root_id in history_exception_by_root:
            return None, history_exception_by_root[root_id]
        if history_by_root is not None and root_id in history_by_root:
            return history_by_root[root_id], None
        if m12_history_port is not None:
            try:
                rec = m12_history_port.read_root_history_identity(
                    trade_date=trade_date,
                    root_id=root_id,
                    m12_snapshot_version=m12_snapshot_version,
                    purpose=purpose,
                )
                return rec, None
            except Exception as exc:  # noqa: BLE001
                return None, f"{type(exc).__name__}: {exc}"
        return (
            HistoryIdentityRecord(
                root_id=root_id,
                registry_status=ArtifactStatus.BLOCKED,
                active_permanent_mainline_ids=(),
                live_status=LivePresenceStatus.LIVE_UNAVAILABLE,
                live_mainline_id=None,
                echoed_m12_snapshot_version=None,
                diagnostics=(
                    Diagnostic(
                        code="M05_IDENTITY_SOURCE_UNAVAILABLE",
                        field="root_id",
                        key=(root_id,),
                        message="M12 history identity port unavailable",
                    ),
                ),
            ),
            None,
        )

    # Step 2: Representative root authoritative query & snapshot version binding
    is_technical_failure = False
    snapshot_valid = not is_forbidden_implicit_version(m12_snapshot_version)

    if not snapshot_valid:
        classification = IdentityClassification.BLOCKED
        resolved_mainline_id = None
        dispatch = DownstreamDispatchEligibility.STOPPED_BLOCKED
        diags.append(
            Diagnostic(
                code="M05_IDENTITY_SOURCE_UNAVAILABLE",
                field="m12_snapshot_version",
                key=(representative_root_id,),
                message=(
                    f"Missing or invalid m12_snapshot_version {m12_snapshot_version!r} for representative "
                    f"root {representative_root_id!r}; candidate BLOCKED (not escalated to FAILED)"
                ),
            )
        )
    else:
        rep_rec, rep_exc = _query_history(representative_root_id)
        if rep_exc is not None:
            is_technical_failure = True
            classification = IdentityClassification.BLOCKED
            resolved_mainline_id = None
            dispatch = DownstreamDispatchEligibility.STOPPED_BLOCKED
            diags.append(
                Diagnostic(
                    code="M05_IDENTITY_SOURCE_UNAVAILABLE",
                    field="representative_root_id",
                    key=(representative_root_id,),
                    message=f"M12 history read raised exception for {representative_root_id!r}: {rep_exc}",
                )
            )
        elif rep_rec is None:
            is_technical_failure = True
            classification = IdentityClassification.BLOCKED
            resolved_mainline_id = None
            dispatch = DownstreamDispatchEligibility.STOPPED_BLOCKED
            diags.append(
                Diagnostic(
                    code="M05_IDENTITY_SOURCE_UNAVAILABLE",
                    field="representative_root_id",
                    key=(representative_root_id,),
                    message=f"M12 history read returned None for {representative_root_id!r}",
                )
            )
        else:
            diags.extend(rep_rec.diagnostics)
            if rep_rec.registry_status is ArtifactStatus.FAILED:
                is_technical_failure = True
                classification = IdentityClassification.BLOCKED
                resolved_mainline_id = None
                dispatch = DownstreamDispatchEligibility.STOPPED_BLOCKED
                diags.append(
                    Diagnostic(
                        code="M05_IDENTITY_SOURCE_UNAVAILABLE",
                        field="representative_root_id",
                        key=(representative_root_id,),
                        message=(
                            f"M12 history read returned FAILED for representative root "
                            f"{representative_root_id!r}; propagating batch/job FAILED"
                        ),
                    )
                )
            elif rep_rec.registry_status is not ArtifactStatus.COMPLETE:
                # BLOCKED (or non-COMPLETE non-FAILED): candidate BLOCKED, never escalated to FAILED
                classification = IdentityClassification.BLOCKED
                resolved_mainline_id = None
                dispatch = DownstreamDispatchEligibility.STOPPED_BLOCKED
                diags.append(
                    Diagnostic(
                        code="M05_IDENTITY_SOURCE_UNAVAILABLE",
                        field="representative_root_id",
                        key=(representative_root_id,),
                        message=(
                            f"M12 history read returned {rep_rec.registry_status.value} for representative "
                            f"root {representative_root_id!r}; candidate BLOCKED"
                        ),
                    )
                )
            elif (
                rep_rec.root_id != representative_root_id
                or rep_rec.echoed_m12_snapshot_version is None
                or rep_rec.echoed_m12_snapshot_version.strip() == ""
                or rep_rec.echoed_m12_snapshot_version != m12_snapshot_version
            ):
                # Snapshot version conflict / untrusted echo -> BLOCKED branch, never escalated to FAILED
                classification = IdentityClassification.BLOCKED
                resolved_mainline_id = None
                dispatch = DownstreamDispatchEligibility.STOPPED_BLOCKED
                diags.append(
                    Diagnostic(
                        code="M05_IDENTITY_SOURCE_UNAVAILABLE",
                        field="echoed_m12_snapshot_version",
                        key=(representative_root_id,),
                        message=(
                            f"M12 snapshot version mismatch or root echo conflict for {representative_root_id!r}: "
                            f"requested={m12_snapshot_version!r}, echoed={rep_rec.echoed_m12_snapshot_version!r}, "
                            f"echoed_root={rep_rec.root_id!r}"
                        ),
                    )
                )
            else:
                perm_ids = rep_rec.active_permanent_mainline_ids
                unique_id = perm_ids[0] if len(perm_ids) == 1 else None
                classification, resolved_mainline_id, dispatch, cell_codes = (
                    classify_identity_24_cell(
                        precondition_and_registry_ok=True,
                        reg_count=len(perm_ids),
                        live_status=rep_rec.live_status,
                        unique_mainline_id=unique_id,
                        live_mainline_id=rep_rec.live_mainline_id,
                    )
                )
                for code in cell_codes:
                    diags.append(
                        Diagnostic(
                            code=code,
                            field="representative_root_id",
                            key=(representative_root_id,),
                            message=(
                                f"Representative root {representative_root_id!r} identity classification "
                                f"blocked ({code}): reg_count={len(perm_ids)}, live_status={rep_rec.live_status.value}"
                            ),
                        )
                    )

    # Step 3: Non-representative member diagnostic reads (strictly isolated per R-02)
    member_diags: list[MemberIdentityDiagnostic] = []
    non_rep_members = sorted(
        m for m in set(member_root_ids) if m != representative_root_id
    )
    for member_id in non_rep_members:
        if not snapshot_valid:
            member_diags.append(
                MemberIdentityDiagnostic(
                    member_root_id=member_id,
                    query_status=ArtifactStatus.BLOCKED,
                    active_permanent_mainline_ids=(),
                    live_status=LivePresenceStatus.LIVE_UNAVAILABLE,
                    live_mainline_id=None,
                    diagnostics=(
                        Diagnostic(
                            code="M05_IDENTITY_SOURCE_UNAVAILABLE",
                            field="member_root_id",
                            key=(member_id,),
                            message="Missing or invalid m12_snapshot_version for member diagnostic read",
                        ),
                    ),
                )
            )
            continue

        m_rec, m_exc = _query_history(member_id)
        if m_exc is not None or m_rec is None:
            member_diags.append(
                MemberIdentityDiagnostic(
                    member_root_id=member_id,
                    query_status=ArtifactStatus.FAILED,
                    active_permanent_mainline_ids=(),
                    live_status=LivePresenceStatus.LIVE_UNAVAILABLE,
                    live_mainline_id=None,
                    diagnostics=(
                        Diagnostic(
                            code="M05_MEMBER_DIAGNOSTIC_READ_FAILED",
                            field="member_root_id",
                            key=(member_id,),
                            message=f"Member diagnostic read failed for {member_id!r}: {m_exc or 'None returned'}",
                        ),
                    ),
                )
            )
            continue

        if m_rec.registry_status is ArtifactStatus.FAILED:
            m_diag_list = list(m_rec.diagnostics)
            m_diag_list.append(
                Diagnostic(
                    code="M05_MEMBER_DIAGNOSTIC_READ_FAILED",
                    field="member_root_id",
                    key=(member_id,),
                    message=f"Member diagnostic read returned FAILED for {member_id!r}",
                )
            )
            member_diags.append(
                MemberIdentityDiagnostic(
                    member_root_id=member_id,
                    query_status=ArtifactStatus.FAILED,
                    active_permanent_mainline_ids=(),
                    live_status=m_rec.live_status,
                    live_mainline_id=None,
                    diagnostics=_dedup_sort_diagnostics(m_diag_list),
                )
            )
            continue

        if (
            m_rec.registry_status is not ArtifactStatus.COMPLETE
            or m_rec.root_id != member_id
            or m_rec.echoed_m12_snapshot_version != m12_snapshot_version
        ):
            m_diag_list = list(m_rec.diagnostics)
            m_diag_list.append(
                Diagnostic(
                    code="M05_IDENTITY_SOURCE_UNAVAILABLE",
                    field="member_root_id",
                    key=(member_id,),
                    message=(
                        f"Member diagnostic read unavailable or snapshot mismatch for {member_id!r} "
                        "(isolated; does not affect representative classification)"
                    ),
                )
            )
            member_diags.append(
                MemberIdentityDiagnostic(
                    member_root_id=member_id,
                    query_status=ArtifactStatus.BLOCKED,
                    active_permanent_mainline_ids=(),
                    live_status=m_rec.live_status,
                    live_mainline_id=None,
                    diagnostics=_dedup_sort_diagnostics(m_diag_list),
                )
            )
            continue

        member_diags.append(
            MemberIdentityDiagnostic(
                member_root_id=member_id,
                query_status=ArtifactStatus.COMPLETE,
                active_permanent_mainline_ids=tuple(
                    sorted(m_rec.active_permanent_mainline_ids)
                ),
                live_status=m_rec.live_status,
                live_mainline_id=m_rec.live_mainline_id,
                diagnostics=_dedup_sort_diagnostics(m_rec.diagnostics),
            )
        )

    cluster = CandidateCluster(
        representative_root_id=representative_root_id,
        member_root_ids=tuple(sorted(set(member_root_ids))),
        aggregation_evidence=aggregation_evidence,
        identity_classification=classification,
        resolved_mainline_id=resolved_mainline_id,
        downstream_dispatch_eligibility=dispatch,
        member_identity_diagnostics=tuple(member_diags),
    )
    return cluster, diags, is_technical_failure


# ---------------------------------------------------------------------------
# C4 M12 Handover Receipt Verification (Contract §5(3) & U-M05-09)
# ---------------------------------------------------------------------------


def apply_handover_receipt(
    candidate_set: FixedCandidateSet,
    receipt: HandoverReceipt | None,
    *,
    exception_message: str | None = None,
) -> CandidateDiscoveryRunOutput:
    """Verify M12 save_candidate_set receipt (3-condition success vs strict complement failure).

    On ANY save failure: returns an immutable copy with publish_eligibility=NOT_PUBLISHED,
    save_status=SAVE_FAILED, job_status=FAILED, pinned_version_ref=None, without mutating
    artifact_status, digest_publish_eligibility, or content_digest.
    """

    if exception_message is not None:
        updated = replace(
            candidate_set, publish_eligibility=PublishEligibility.NOT_PUBLISHED
        )
        return CandidateDiscoveryRunOutput(
            candidate_set=updated,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M05_M12_SAVE_FAILED",
                    message=f"M12 save_candidate_set raised exception: {exception_message}",
                ),
            ),
        )

    if receipt is None:
        updated = replace(
            candidate_set, publish_eligibility=PublishEligibility.NOT_PUBLISHED
        )
        return CandidateDiscoveryRunOutput(
            candidate_set=updated,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M05_M12_SAVE_FAILED",
                    message="M12 save_candidate_set returned None receipt",
                ),
            ),
        )

    if receipt.save_status is not SaveStatus.SAVED:
        updated = replace(
            candidate_set, publish_eligibility=PublishEligibility.NOT_PUBLISHED
        )
        diags = [
            Diagnostic(
                code="M05_M12_SAVE_FAILED",
                message=(
                    f"M12 save_candidate_set failed with save_status={receipt.save_status.value}"
                    + (f", error_code={receipt.error_code}" if receipt.error_code else "")
                ),
            )
        ]
        if receipt.error_code and receipt.error_code != "M05_M12_SAVE_FAILED":
            diags.append(
                Diagnostic(
                    code=receipt.error_code,
                    message=f"Upstream M12 handover error code: {receipt.error_code}",
                )
            )
        return CandidateDiscoveryRunOutput(
            candidate_set=updated,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            handover_diagnostics=_dedup_sort_diagnostics(diags),
        )

    if (
        receipt.pinned_version_ref is None
        or not isinstance(receipt.pinned_version_ref, str)
        or receipt.pinned_version_ref.strip() == ""
    ):
        updated = replace(
            candidate_set, publish_eligibility=PublishEligibility.NOT_PUBLISHED
        )
        return CandidateDiscoveryRunOutput(
            candidate_set=updated,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M05_M12_SAVE_FAILED",
                    field="pinned_version_ref",
                    message="M12 returned SAVED with None or blank pinned_version_ref",
                ),
            ),
        )

    if receipt.echoed_content_digest != candidate_set.content_digest:
        updated = replace(
            candidate_set, publish_eligibility=PublishEligibility.NOT_PUBLISHED
        )
        return CandidateDiscoveryRunOutput(
            candidate_set=updated,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M05_PINNED_VERSION_MISMATCH",
                    field="echoed_content_digest",
                    message=(
                        f"M12 echoed_content_digest mismatch: expected={candidate_set.content_digest!r}, "
                        f"echoed={receipt.echoed_content_digest!r}"
                    ),
                ),
            ),
        )

    # All 3 success conditions hold
    return CandidateDiscoveryRunOutput(
        candidate_set=candidate_set,
        job_status=candidate_set.artifact_status,
        save_status=SaveStatus.SAVED,
        pinned_version_ref=receipt.pinned_version_ref,
        handover_diagnostics=(),
    )


def _finalize_with_optional_handover(
    *,
    candidate_set: FixedCandidateSet,
    request: CandidateDiscoveryRequest,
    handover_port: M12CandidateHandoverPort | None = None,
    attempt_pure_handover: bool = False,
    pure_handover_receipt: HandoverReceipt | None = None,
    pure_handover_exception: str | None = None,
) -> CandidateDiscoveryRunOutput:
    if any(d.code == "M05_VERSION_OVERRIDE_MISMATCH"
           for d in candidate_set.diagnostics):
        return CandidateDiscoveryRunOutput(
            candidate_set=candidate_set,
            job_status=ArtifactStatus.BLOCKED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            handover_diagnostics=candidate_set.diagnostics,
        )
    if handover_port is not None:
        try:
            receipt = handover_port.save_candidate_set(
                candidate_set,
                run_id=request.run_id,
                cutoff_at=request.cutoff_at,
            )
            return apply_handover_receipt(candidate_set, receipt)
        except Exception as exc:  # noqa: BLE001
            return apply_handover_receipt(
                candidate_set,
                None,
                exception_message=f"{type(exc).__name__}: {exc}",
            )

    if attempt_pure_handover:
        return apply_handover_receipt(
            candidate_set,
            pure_handover_receipt,
            exception_message=pure_handover_exception,
        )

    return CandidateDiscoveryRunOutput(
        candidate_set=candidate_set,
        job_status=candidate_set.artifact_status,
        save_status=SaveStatus.NOT_ATTEMPTED,
        pinned_version_ref=None,
        handover_diagnostics=(),
    )


# ---------------------------------------------------------------------------
# Artifact Status Synthesis Helper (Contract §3.1(2) & §3.1(6))
# ---------------------------------------------------------------------------


def _synthesize_artifact_status_and_eligibility(
    *,
    candidates: Sequence[CandidateCluster],
    unmapped_hotspots: Sequence[UnmappedHotspotRecord],
    has_technical_failure: bool,
    has_c2_conflict: bool,
) -> tuple[ArtifactStatus, PublishEligibility]:
    if has_technical_failure:
        return ArtifactStatus.FAILED, PublishEligibility.WITHHELD

    non_blocked = [
        c
        for c in candidates
        if c.identity_classification is not IdentityClassification.BLOCKED
    ]
    if not non_blocked:
        return ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD

    if (
        len(unmapped_hotspots) > 0
        or len(non_blocked) < len(candidates)
        or has_c2_conflict
    ):
        return ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS

    return ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE


# ---------------------------------------------------------------------------
# Analyst Merge Versioning Entrypoint (M05.ANALYST_MERGE_VERSION, U-M05-08)
# ---------------------------------------------------------------------------


def _run_analyst_merge_core(
    *,
    request: CandidateDiscoveryRequest,
    directive: AnalystMergeDirective,
    parent_candidate_set: FixedCandidateSet | None,
    candidate_set_version_override: str | None = None,
    verified_l1_catalog_roots: frozenset[str] | None = None,
    m12_history_port: M12HistoryIdentityPort | None = None,
    history_by_root: Mapping[str, HistoryIdentityRecord] | None = None,
    history_exception_by_root: Mapping[str, str] | None = None,
    handover_port: M12CandidateHandoverPort | None = None,
    attempt_pure_handover: bool = False,
    pure_handover_receipt: HandoverReceipt | None = None,
    pure_handover_exception: str | None = None,
) -> CandidateDiscoveryRunOutput:
    def _deny(message: str, field: str = "analyst_merge") -> CandidateDiscoveryRunOutput:
        version_for_blocked = (
            candidate_set_version_override
            if candidate_set_version_override
            and not is_forbidden_implicit_version(candidate_set_version_override)
            else None
        )
        blocked_set = _build_fixed_candidate_set(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            candidate_set_version=version_for_blocked,
            parent_candidate_set_version=(
                parent_candidate_set.candidate_set_version
                if parent_candidate_set is not None
                else directive.parent_candidate_set_version
            ),
            hotspot_batch_id=(
                parent_candidate_set.hotspot_batch_id
                if parent_candidate_set is not None
                else request.hotspot_batch_id
            ),
            directory_view=(
                parent_candidate_set.directory_view
                if parent_candidate_set is not None
                else request.directory_view
            ),
            artifact_status=ArtifactStatus.BLOCKED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            candidates=(),
            unmapped_hotspots=(),
            diagnostics=(
                Diagnostic(
                    code="M05_ANALYST_MERGE_OVERWRITE_DENIED",
                    field=field,
                    key=(directive.directive_id,),
                    message=message,
                ),
            ),
        )
        return CandidateDiscoveryRunOutput(
            candidate_set=blocked_set,
            job_status=ArtifactStatus.BLOCKED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            handover_diagnostics=blocked_set.diagnostics,
        )

    if parent_candidate_set is None:
        return _deny(
            "Analyst merge requires an existing immutable parent_candidate_set"
        )

    if is_forbidden_implicit_version(directive.parent_candidate_set_version):
        return _deny(
            f"Invalid parent_candidate_set_version {directive.parent_candidate_set_version!r}",
            field="parent_candidate_set_version",
        )

    if directive.parent_candidate_set_version != parent_candidate_set.candidate_set_version:
        return _deny(
            f"parent_candidate_set_version mismatch: directive={directive.parent_candidate_set_version!r}, "
            f"actual={parent_candidate_set.candidate_set_version!r}",
            field="parent_candidate_set_version",
        )

    new_version = candidate_set_version_override  # None: B-2 content-derived
    if new_version is not None and (
        is_forbidden_implicit_version(new_version)
        or new_version == parent_candidate_set.candidate_set_version
        or new_version == directive.parent_candidate_set_version
    ):
        return _deny(
            f"In-place overwrite of existing candidate_set_version {parent_candidate_set.candidate_set_version!r} is forbidden",
            field="candidate_set_version",
        )

    if (
        not directive.operator_id.strip()
        or not directive.reason.strip()
        or not directive.directive_id.strip()
        or not directive.representative_root_id.strip()
        or not directive.member_root_ids
    ):
        return _deny(
            "AnalystMergeDirective requires non-empty operator_id, reason, directive_id, representative_root_id, and member_root_ids"
        )

    if directive.representative_root_id not in directive.member_root_ids:
        return _deny(
            "AnalystMergeDirective representative_root_id must be included in member_root_ids"
        )

    parent_verified_roots: set[str] = set()
    for c in parent_candidate_set.candidates:
        if c.identity_classification is not IdentityClassification.BLOCKED:
            parent_verified_roots.update(c.member_root_ids)

    effective_verified_catalog = (
        verified_l1_catalog_roots & frozenset(parent_verified_roots)
        if verified_l1_catalog_roots is not None
        else frozenset(parent_verified_roots)
    )

    requested_roots = set(directive.member_root_ids) | {
        directive.representative_root_id
    }
    unverified_roots = sorted(r for r in requested_roots if r not in effective_verified_catalog)
    if unverified_roots:
        return _deny(
            f"AnalystMergeDirective references unverified or ineligible L1 roots: {unverified_roots}",
            field="member_root_ids",
        )

    # Combine affected parent clusters into one merged cluster; keep untouched clusters immutable
    touched: list[CandidateCluster] = []
    untouched: list[CandidateCluster] = []
    for c in parent_candidate_set.candidates:
        if set(c.member_root_ids) & requested_roots:
            touched.append(c)
        else:
            untouched.append(c)

    if not touched:
        return _deny("AnalystMergeDirective matched no existing candidate clusters")

    merged_members = tuple(
        sorted(
            set(directive.member_root_ids)
            | {m for c in touched for m in c.member_root_ids}
        )
    )
    merged_refs = _sort_raw_hotspot_refs(
        [ref for c in touched for ref in c.aggregation_evidence.raw_hotspot_refs]
    )
    merged_inclusions = _sort_applied_inclusions(
        [
            inc
            for c in touched
            for inc in c.aggregation_evidence.inclusion_rules_applied
        ]
    )
    merged_evidence = AggregationEvidence(
        raw_hotspot_refs=merged_refs,
        inclusion_rules_applied=merged_inclusions,
        analyst_merge_ref=directive.directive_id,
    )

    # Re-evaluate identity for the newly merged cluster via C3
    merged_cluster, merged_diags, has_tech_fail = evaluate_cluster_identity(
        representative_root_id=directive.representative_root_id,
        member_root_ids=merged_members,
        aggregation_evidence=merged_evidence,
        trade_date=request.trade_date,
        m12_snapshot_version=request.m12_snapshot_version,
        purpose=request.purpose,
        verified_l1_catalog_roots=effective_verified_catalog,
        m12_history_port=m12_history_port,
        history_by_root=history_by_root,
        history_exception_by_root=history_exception_by_root,
    )

    all_candidates = [*untouched, merged_cluster]
    all_diags = list(parent_candidate_set.diagnostics)
    all_diags.extend(merged_diags)

    artifact_status, digest_publish_elig = _synthesize_artifact_status_and_eligibility(
        candidates=all_candidates,
        unmapped_hotspots=parent_candidate_set.unmapped_hotspots,
        has_technical_failure=has_tech_fail,
        has_c2_conflict=False,
    )

    new_set = _build_fixed_candidate_set(
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        run_id=request.run_id,
        rule_version=request.rule_version,
        candidate_set_version=new_version,
        parent_candidate_set_version=parent_candidate_set.candidate_set_version,
        hotspot_batch_id=parent_candidate_set.hotspot_batch_id,
        directory_view=(
            request.directory_view
            if request.directory_view is not None
            else parent_candidate_set.directory_view
        ),
        artifact_status=artifact_status,
        digest_publish_eligibility=digest_publish_elig,
        candidates=all_candidates,
        unmapped_hotspots=parent_candidate_set.unmapped_hotspots,
        diagnostics=all_diags,
    )

    return _finalize_with_optional_handover(
        candidate_set=new_set,
        request=request,
        handover_port=handover_port,
        attempt_pure_handover=attempt_pure_handover,
        pure_handover_receipt=pure_handover_receipt,
        pure_handover_exception=pure_handover_exception,
    )


def apply_analyst_merge(
    *,
    request: CandidateDiscoveryRequest,
    parent_candidate_set: FixedCandidateSet,
    new_candidate_set_version: str | None = None,
    verified_l1_catalog_roots: Sequence[str] | None = None,
    m12_history_port: M12HistoryIdentityPort | None = None,
    history_by_root: Mapping[str, HistoryIdentityRecord] | None = None,
    history_exception_by_root: Mapping[str, str] | None = None,
    handover_port: M12CandidateHandoverPort | None = None,
) -> CandidateDiscoveryRunOutput:
    """Public entrypoint for analyst merge versioning (derives immutable new candidate_set_version)."""

    if not is_valid_aware_datetime(request.cutoff_at):
        return CandidateDiscoveryRunOutput(
            candidate_set=None,
            job_status=ArtifactStatus.BLOCKED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M05_INVALID_CUTOFF",
                    field="cutoff_at",
                    message="cutoff_at must be timezone-aware with non-None utcoffset",
                ),
            ),
        )
    if request.analyst_merge is None:
        raise ValueError("apply_analyst_merge requires request.analyst_merge")

    catalog = (
        frozenset(verified_l1_catalog_roots)
        if verified_l1_catalog_roots is not None
        else None
    )
    return _run_analyst_merge_core(
        request=request,
        directive=request.analyst_merge,
        parent_candidate_set=parent_candidate_set,
        candidate_set_version_override=new_candidate_set_version,
        verified_l1_catalog_roots=catalog,
        m12_history_port=m12_history_port,
        history_by_root=history_by_root,
        history_exception_by_root=history_exception_by_root,
        handover_port=handover_port,
    )


# ---------------------------------------------------------------------------
# Core Unified Pure Evaluation Pipeline (C1 -> C2 -> C3 -> C4)
# ---------------------------------------------------------------------------


def _evaluate_pipeline(
    *,
    request: CandidateDiscoveryRequest,
    hotspot_batch_result: HotspotBatchReadResult | None,
    hotspot_read_exception: str | None,
    m04_port: M04RootMapPort | None,
    m04_entries_override: Sequence[M04RootMapEntry] | None,
    m04_read_exception: str | None,
    m12_history_port: M12HistoryIdentityPort | None,
    history_by_root: Mapping[str, HistoryIdentityRecord] | None,
    history_exception_by_root: Mapping[str, str] | None,
    verified_l1_catalog_roots: frozenset[str] | None,
    aggregation_proposals: Sequence[AggregationProposal],
    parent_candidate_set: FixedCandidateSet | None,
    candidate_set_version_override: str | None,
    handover_port: M12CandidateHandoverPort | None,
    attempt_pure_handover: bool,
    pure_handover_receipt: HandoverReceipt | None,
    pure_handover_exception: str | None,
) -> CandidateDiscoveryRunOutput:
    # 1. C1 Precondition check: cutoff_at aware datetime (Contract §3.1(1))
    if not is_valid_aware_datetime(request.cutoff_at):
        return CandidateDiscoveryRunOutput(
            candidate_set=None,
            job_status=ArtifactStatus.BLOCKED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M05_INVALID_CUTOFF",
                    field="cutoff_at",
                    message="cutoff_at must be a timezone-aware datetime with non-None utcoffset",
                ),
            ),
        )

    candidate_set_version = candidate_set_version_override  # None: B-2

    def _batch_blocked(
        diags: Sequence[Diagnostic],
        *,
        batch_id: str | None = request.hotspot_batch_id,
    ) -> CandidateDiscoveryRunOutput:
        blocked_set = _build_fixed_candidate_set(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            candidate_set_version=candidate_set_version,
            parent_candidate_set_version=None,
            hotspot_batch_id=batch_id,
            directory_view=request.directory_view,
            artifact_status=ArtifactStatus.BLOCKED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            candidates=(),
            unmapped_hotspots=(),
            diagnostics=diags,
        )
        return CandidateDiscoveryRunOutput(
            candidate_set=blocked_set,
            job_status=ArtifactStatus.BLOCKED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            handover_diagnostics=blocked_set.diagnostics,
        )

    if (
        not isinstance(request.run_id, str)
        or request.run_id.strip() == ""
        or not isinstance(request.purpose, str)
        or request.purpose.strip() == ""
    ):
        return _batch_blocked(
            (
                Diagnostic(
                    code="M05_HOTSPOT_PORT_BLOCKED",
                    field="request",
                    message="run_id and purpose must be non-empty strings",
                ),
            )
        )

    # Analyst merge path (M05.ANALYST_MERGE_VERSION)
    if request.analyst_merge is not None:
        return _run_analyst_merge_core(
            request=request,
            directive=request.analyst_merge,
            parent_candidate_set=parent_candidate_set,
            candidate_set_version_override=candidate_set_version_override,
            verified_l1_catalog_roots=verified_l1_catalog_roots,
            m12_history_port=m12_history_port,
            history_by_root=history_by_root,
            history_exception_by_root=history_exception_by_root,
            handover_port=handover_port,
            attempt_pure_handover=attempt_pure_handover,
            pure_handover_receipt=pure_handover_receipt,
            pure_handover_exception=pure_handover_exception,
        )

    # 2. C1 M01 Hotspot Supply Check (Contract §3.1(1)-(3))
    if hotspot_read_exception is not None:
        return CandidateDiscoveryRunOutput(
            candidate_set=None,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M05_M01_READ_FAILED",
                    message=f"M01 read_official_hotspots raised exception: {hotspot_read_exception}",
                ),
            ),
        )

    if hotspot_batch_result is None:
        return _batch_blocked(
            (
                Diagnostic(
                    code="M05_HOTSPOT_PORT_BLOCKED",
                    message="M01 official hotspot batch result is missing / port unauthorized",
                ),
            )
        )

    # M01 status == FAILED (regardless of records being empty or non-empty) -> terminate FAILED (U-M05-02(d))
    if hotspot_batch_result.status is ArtifactStatus.FAILED:
        fail_diags = list(hotspot_batch_result.diagnostics)
        if not fail_diags:
            fail_diags.append(
                Diagnostic(
                    code="M05_M01_READ_FAILED",
                    message="M01 read_official_hotspots returned FAILED",
                )
            )
        return CandidateDiscoveryRunOutput(
            candidate_set=None,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            handover_diagnostics=_dedup_sort_diagnostics(fail_diags),
        )

    # Forbidden hotspot source check (AP-R38 / AP-R39a / AP-R39b)
    if is_forbidden_hotspot_source(hotspot_batch_result.source):
        return _batch_blocked(
            (
                Diagnostic(
                    code="M05_HOTSPOT_SOURCE_FORBIDDEN",
                    field="source",
                    key=(hotspot_batch_result.source,),
                    message=(
                        f"Forbidden hotspot source {hotspot_batch_result.source!r} rejected "
                        "(AP-R38 / AP-R39a / AP-R39b cannot substitute official hotspots)"
                    ),
                ),
            ),
            batch_id=hotspot_batch_result.batch_id,
        )
    for rec in hotspot_batch_result.records:
        if is_forbidden_hotspot_source(rec.source):
            return _batch_blocked(
                (
                    Diagnostic(
                        code="M05_HOTSPOT_SOURCE_FORBIDDEN",
                        field="source",
                        key=(rec.source,),
                        message=(
                            f"Forbidden record hotspot source {rec.source!r} rejected "
                            "(AP-R38 / AP-R39a / AP-R39b cannot substitute official hotspots)"
                        ),
                    ),
                ),
                batch_id=hotspot_batch_result.batch_id,
            )

    if hotspot_batch_result.read_semantics != READ_SEMANTICS_PHASE1A:
        return _batch_blocked(
            (
                Diagnostic(
                    code="M05_HOTSPOT_PORT_BLOCKED",
                    field="read_semantics",
                    message=(
                        f"Invalid hotspot read_semantics {hotspot_batch_result.read_semantics!r}; "
                        f"Phase 1A requires {READ_SEMANTICS_PHASE1A!r}"
                    ),
                ),
            ),
            batch_id=hotspot_batch_result.batch_id,
        )

    if hotspot_batch_result.status is ArtifactStatus.BLOCKED:
        diags = list(hotspot_batch_result.diagnostics)
        if not any(d.code == "M05_HOTSPOT_PORT_BLOCKED" for d in diags):
            diags.append(
                Diagnostic(
                    code="M05_HOTSPOT_PORT_BLOCKED",
                    message="M01 official hotspot port returned BLOCKED (unauthorized or missing credentials)",
                )
            )
        return _batch_blocked(diags, batch_id=hotspot_batch_result.batch_id)

    if hotspot_batch_result.status is not ArtifactStatus.COMPLETE:
        diags = list(hotspot_batch_result.diagnostics)
        diags.append(
            Diagnostic(
                code="M05_HOTSPOT_PORT_BLOCKED",
                message=(
                    f"M01 official hotspot port returned non-COMPLETE status "
                    f"{hotspot_batch_result.status.value}; fail-closed BLOCKED"
                ),
            )
        )
        return _batch_blocked(diags, batch_id=hotspot_batch_result.batch_id)

    if (
        hotspot_batch_result.batch_id is None
        or not isinstance(hotspot_batch_result.batch_id, str)
        or hotspot_batch_result.batch_id.strip() == ""
    ):
        return _batch_blocked(
            (
                Diagnostic(
                    code="M05_HOTSPOT_PORT_BLOCKED",
                    field="batch_id",
                    message="Hotspot batch credential (batch_id) is missing",
                ),
            ),
            batch_id=None,
        )

    effective_batch_id = hotspot_batch_result.batch_id

    # True empty input (M01 status == COMPLETE and raw records == ()) -> NOT_EVALUABLE (U-M05-02(a))
    if len(hotspot_batch_result.records) == 0:
        empty_set = _build_fixed_candidate_set(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            candidate_set_version=candidate_set_version,
            parent_candidate_set_version=None,
            hotspot_batch_id=effective_batch_id,
            directory_view=request.directory_view,
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            candidates=(),
            unmapped_hotspots=(),
            diagnostics=hotspot_batch_result.diagnostics,
        )
        return _finalize_with_optional_handover(
            candidate_set=empty_set,
            request=request,
            handover_port=handover_port,
            attempt_pure_handover=attempt_pure_handover,
            pure_handover_receipt=pure_handover_receipt,
            pure_handover_exception=pure_handover_exception,
        )

    # 3. C1 Row-Level Integrity & Basis Check (BEFORE calling M04; never filter into NOT_EVALUABLE)
    diagnostics: list[Diagnostic] = list(hotspot_batch_result.diagnostics)
    unmapped_hotspots: list[UnmappedHotspotRecord] = []
    valid_records: list[RawHotspotRecord] = []

    for rec in hotspot_batch_result.records:
        invalid_reason: str | None = None
        if (
            rec.raw_subject_key is None
            or not isinstance(rec.raw_subject_key, str)
            or rec.raw_subject_key.strip() == ""
        ):
            invalid_reason = "missing or blank raw_subject_key"
        elif rec.trade_date != request.trade_date:
            invalid_reason = (
                f"record trade_date {rec.trade_date.isoformat()} != request trade_date "
                f"{request.trade_date.isoformat()}"
            )
        elif (
            not isinstance(rec.batch_id, str)
            or rec.batch_id.strip() == ""
            or rec.batch_id != effective_batch_id
        ):
            invalid_reason = (
                f"record batch_id {rec.batch_id!r} conflicts with batch credential {effective_batch_id!r}"
            )
        elif not isinstance(rec.source, str) or rec.source.strip() == "":
            invalid_reason = "missing or blank record source"

        if invalid_reason is not None:
            unmapped_hotspots.append(
                UnmappedHotspotRecord(
                    raw_subject_key=rec.raw_subject_key,
                    source=rec.source if rec.source else hotspot_batch_result.source,
                    batch_id=rec.batch_id if rec.batch_id else effective_batch_id,
                    status=ArtifactStatus.UNKNOWN,
                    reason_code="M05_HOTSPOT_ROW_INVALID",
                    verified_l1_root_id=None,
                    root_mapping_path=(),
                )
            )
            diagnostics.append(
                Diagnostic(
                    code="M05_HOTSPOT_ROW_INVALID",
                    field="raw_subject_key",
                    key=(rec.raw_subject_key,),
                    message=f"Hotspot record failed row integrity check ({invalid_reason}); M04 not called",
                )
            )
        else:
            valid_records.append(rec)

    # Original batch had >=1 records and ALL failed row validation -> UNKNOWN (never NOT_EVALUABLE!)
    if not valid_records:
        unknown_set = _build_fixed_candidate_set(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            candidate_set_version=candidate_set_version,
            parent_candidate_set_version=None,
            hotspot_batch_id=effective_batch_id,
            directory_view=request.directory_view,
            artifact_status=ArtifactStatus.UNKNOWN,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            candidates=(),
            unmapped_hotspots=unmapped_hotspots,
            diagnostics=diagnostics,
        )
        return _finalize_with_optional_handover(
            candidate_set=unknown_set,
            request=request,
            handover_port=handover_port,
            attempt_pure_handover=attempt_pure_handover,
            pure_handover_receipt=pure_handover_receipt,
            pure_handover_exception=pure_handover_exception,
        )

    # 4. C1 M04 RC-01(M) Deterministic Root Resolution (zero fuzzy matching)
    has_technical_failure = False
    unique_keys = tuple(sorted({rec.raw_subject_key for rec in valid_records if rec.raw_subject_key is not None}))
    m04_entries: tuple[M04RootMapEntry, ...] | None = None
    m04_exc_msg = m04_read_exception

    if m04_exc_msg is None:
        if m04_entries_override is not None:
            m04_entries = tuple(m04_entries_override)
        elif m04_port is not None:
            try:
                raw_entries = m04_port.resolve_deterministic_roots(
                    subject_keys=unique_keys,
                    directory_view=request.directory_view,
                    purpose=request.purpose,
                )
                # Normalize entries cleanly if coming from M04 RootMapEntry or M05 M04RootMapEntry
                m04_entries = tuple(
                    e
                    if isinstance(e, M04RootMapEntry)
                    else M04RootMapEntry(
                        raw_subject_key=e.raw_subject_key,
                        status=ArtifactStatus(e.status.value),
                        verified_l1_root_id=e.verified_l1_root_id,
                        root_mapping_path=tuple(e.root_mapping_path),
                        diagnostics=tuple(e.diagnostics),
                        mapping_paths=tuple(tuple(x) for x in e.mapping_paths),
                    )
                    for e in raw_entries
                )
            except Exception as exc:  # noqa: BLE001
                m04_exc_msg = f"{type(exc).__name__}: {exc}"
        else:
            m04_exc_msg = "M04RootMapPort not provided"

    accepted_refs_by_root: dict[str, list[RawHotspotRef]] = defaultdict(list)

    if m04_exc_msg is not None or m04_entries is None:
        has_technical_failure = True
        for rec in valid_records:
            unmapped_hotspots.append(
                UnmappedHotspotRecord(
                    raw_subject_key=rec.raw_subject_key,
                    source=rec.source,
                    batch_id=rec.batch_id,
                    status=ArtifactStatus.FAILED,
                    reason_code="M05_M04_CALL_FAILED",
                    verified_l1_root_id=None,
                    root_mapping_path=(),
                )
            )
        diagnostics.append(
            Diagnostic(
                code="M05_M04_CALL_FAILED",
                field="m04_port",
                message=f"M04 resolve_deterministic_roots failed: {m04_exc_msg}",
            )
        )
    else:
        entry_by_key: dict[str, M04RootMapEntry] = {
            e.raw_subject_key: e for e in m04_entries
        }
        for rec in valid_records:
            assert rec.raw_subject_key is not None
            entry = entry_by_key.get(rec.raw_subject_key)
            if entry is None or entry.status is ArtifactStatus.FAILED:
                has_technical_failure = True
                if entry is not None:
                    diagnostics.extend(entry.diagnostics)
                unmapped_hotspots.append(
                    UnmappedHotspotRecord(
                        raw_subject_key=rec.raw_subject_key,
                        source=rec.source,
                        batch_id=rec.batch_id,
                        status=ArtifactStatus.FAILED,
                        reason_code="M05_M04_CALL_FAILED",
                        verified_l1_root_id=None,
                        root_mapping_path=(),
                    )
                )
                diagnostics.append(
                    Diagnostic(
                        code="M05_M04_CALL_FAILED",
                        field="raw_subject_key",
                        key=(rec.raw_subject_key,),
                        message=(
                            f"M04 RC-01(M) returned FAILED or missing entry for {rec.raw_subject_key!r}"
                        ),
                    )
                )
            elif entry.status is ArtifactStatus.COMPLETE and entry.verified_l1_root_id is not None:
                diagnostics.extend(entry.diagnostics)
                accepted_refs_by_root[entry.verified_l1_root_id].append(
                    RawHotspotRef(
                        raw_subject_key=rec.raw_subject_key,
                        source=rec.source,
                        batch_id=rec.batch_id,
                        verified_l1_root_id=entry.verified_l1_root_id,
                        root_mapping_path=entry.root_mapping_path,
                        mapping_paths=entry.mapping_paths,
                    )
                )
            else:
                diagnostics.extend(entry.diagnostics)
                unmapped_hotspots.append(
                    UnmappedHotspotRecord(
                        raw_subject_key=rec.raw_subject_key,
                        source=rec.source,
                        batch_id=rec.batch_id,
                        status=ArtifactStatus.UNKNOWN,
                        reason_code="M05_UNMAPPED_HOTSPOT",
                        verified_l1_root_id=None,
                        root_mapping_path=(),
                    )
                )
                diagnostics.append(
                    Diagnostic(
                        code="M05_UNMAPPED_HOTSPOT",
                        field="raw_subject_key",
                        key=(rec.raw_subject_key,),
                        message="m04 returned UNKNOWN",
                    )
                )

    # If 0 accepted L1 roots after C1 -> terminate before C2/C3 (E1 or E3)
    if not accepted_refs_by_root:
        c1_terminal_status = (
            ArtifactStatus.FAILED if has_technical_failure else ArtifactStatus.UNKNOWN
        )
        terminal_set = _build_fixed_candidate_set(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            candidate_set_version=candidate_set_version,
            parent_candidate_set_version=None,
            hotspot_batch_id=effective_batch_id,
            directory_view=request.directory_view,
            artifact_status=c1_terminal_status,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            candidates=(),
            unmapped_hotspots=unmapped_hotspots,
            diagnostics=diagnostics,
        )
        return _finalize_with_optional_handover(
            candidate_set=terminal_set,
            request=request,
            handover_port=handover_port,
            attempt_pure_handover=attempt_pure_handover,
            pure_handover_receipt=pure_handover_receipt,
            pure_handover_exception=pure_handover_exception,
        )

    # 5. C2 Concept Aggregation, Deduplication & Anti-Prohibition Guards
    # Stage-1 registration (A6, assembly block): the controlled assembly
    # must inject verified_l1_catalog_roots derived from the same catalog
    # snapshot; deleting this pure-entry default is not in block-1 scope.
    effective_l1_catalog = (
        verified_l1_catalog_roots
        if verified_l1_catalog_roots is not None
        else frozenset(accepted_refs_by_root.keys())
    )
    legal_groups, c2_blocked_clusters, c2_diags, has_c2_conflict = (
        _aggregate_accepted_roots(
            accepted_refs_by_root=accepted_refs_by_root,
            inclusion_rules=request.inclusion_rules,
            aggregation_proposals=aggregation_proposals,
            verified_l1_catalog_roots=effective_l1_catalog,
        )
    )
    diagnostics.extend(c2_diags)

    # 6. C3 Representative-Root Historical Identity Classification & Member Isolation
    c3_clusters: list[CandidateCluster] = []
    for rep_id, member_ids, agg_evidence in legal_groups:
        cluster, c3_diags, c3_tech_fail = evaluate_cluster_identity(
            representative_root_id=rep_id,
            member_root_ids=member_ids,
            aggregation_evidence=agg_evidence,
            trade_date=request.trade_date,
            m12_snapshot_version=request.m12_snapshot_version,
            purpose=request.purpose,
            verified_l1_catalog_roots=effective_l1_catalog,
            m12_history_port=m12_history_port,
            history_by_root=history_by_root,
            history_exception_by_root=history_exception_by_root,
        )
        c3_clusters.append(cluster)
        diagnostics.extend(c3_diags)
        if c3_tech_fail:
            has_technical_failure = True

    all_candidates = [*c2_blocked_clusters, *c3_clusters]

    # 7. C4 Artifact Status Synthesis, Digest Computation & Optional M12 Handover
    artifact_status, digest_publish_elig = _synthesize_artifact_status_and_eligibility(
        candidates=all_candidates,
        unmapped_hotspots=unmapped_hotspots,
        has_technical_failure=has_technical_failure,
        has_c2_conflict=has_c2_conflict,
    )

    candidate_set = _build_fixed_candidate_set(
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        run_id=request.run_id,
        rule_version=request.rule_version,
        candidate_set_version=candidate_set_version,
        parent_candidate_set_version=None,
        hotspot_batch_id=effective_batch_id,
        directory_view=request.directory_view,
        artifact_status=artifact_status,
        digest_publish_eligibility=digest_publish_elig,
        candidates=all_candidates,
        unmapped_hotspots=unmapped_hotspots,
        diagnostics=diagnostics,
    )

    return _finalize_with_optional_handover(
        candidate_set=candidate_set,
        request=request,
        handover_port=handover_port,
        attempt_pure_handover=attempt_pure_handover,
        pure_handover_receipt=pure_handover_receipt,
        pure_handover_exception=pure_handover_exception,
    )


# ---------------------------------------------------------------------------
# Public Entrypoints: Pure Offline Evaluation & Port-Wired Orchestration
# ---------------------------------------------------------------------------


def evaluate_candidate_discovery_from_inputs(
    request: CandidateDiscoveryRequest,
    bundle: M05PureInputBundle,
) -> CandidateDiscoveryRunOutput:
    """Pure deterministic offline evaluation consuming typed M05PureInputBundle (zero mocks/stubs)."""

    history_map = dict(bundle.history_by_root) if bundle.history_by_root else None
    history_exc_map = (
        dict(bundle.history_exception_by_root)
        if bundle.history_exception_by_root
        else None
    )
    catalog = (
        frozenset(bundle.verified_l1_catalog_roots)
        if bundle.verified_l1_catalog_roots is not None
        else None
    )
    return _evaluate_pipeline(
        request=request,
        hotspot_batch_result=bundle.hotspot_batch_result,
        hotspot_read_exception=bundle.hotspot_read_exception,
        m04_port=None,
        m04_entries_override=bundle.m04_entries,
        m04_read_exception=bundle.m04_read_exception,
        m12_history_port=None,
        history_by_root=history_map,
        history_exception_by_root=history_exc_map,
        verified_l1_catalog_roots=catalog,
        aggregation_proposals=bundle.aggregation_proposals,
        parent_candidate_set=bundle.parent_candidate_set,
        candidate_set_version_override=bundle.candidate_set_version_override,
        handover_port=None,
        attempt_pure_handover=bundle.attempt_handover,
        pure_handover_receipt=bundle.handover_receipt,
        pure_handover_exception=bundle.handover_exception,
    )


def run_m05_candidate_discovery(
    request: CandidateDiscoveryRequest,
    *,
    m01_hotspot_port: M01HotspotReadPort,
    m04_root_map_port: M04RootMapPort,
    m12_history_port: M12HistoryIdentityPort,
    m12_handover_port: M12CandidateHandoverPort | None = None,
    parent_candidate_set: FixedCandidateSet | None = None,
    candidate_set_version_override: str | None = None,
    verified_l1_catalog_roots: Sequence[str] | None = None,
    aggregation_proposals: Sequence[AggregationProposal] = (),
) -> CandidateDiscoveryRunOutput:
    """End-to-end M05 RC-07a orchestrator consuming authorized M01, M04, and M12 ports."""

    if not is_valid_aware_datetime(request.cutoff_at):
        return CandidateDiscoveryRunOutput(
            candidate_set=None,
            job_status=ArtifactStatus.BLOCKED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M05_INVALID_CUTOFF",
                    field="cutoff_at",
                    message="cutoff_at must be a timezone-aware datetime with non-None utcoffset",
                ),
            ),
        )

    catalog = (
        frozenset(verified_l1_catalog_roots)
        if verified_l1_catalog_roots is not None
        else None
    )

    # Analyst merge does not re-read M01 hotspots
    if request.analyst_merge is not None:
        return _run_analyst_merge_core(
            request=request,
            directive=request.analyst_merge,
            parent_candidate_set=parent_candidate_set,
            candidate_set_version_override=candidate_set_version_override,
            verified_l1_catalog_roots=catalog,
            m12_history_port=m12_history_port,
            handover_port=m12_handover_port,
        )

    hotspot_result: HotspotBatchReadResult | None = None
    hotspot_exc: str | None = None
    try:
        hotspot_result = m01_hotspot_port.read_official_hotspots(
            trade_date=request.trade_date,
            batch_id=request.hotspot_batch_id,
            purpose=request.purpose,
        )
    except Exception as exc:  # noqa: BLE001
        hotspot_exc = f"{type(exc).__name__}: {exc}"

    return _evaluate_pipeline(
        request=request,
        hotspot_batch_result=hotspot_result,
        hotspot_read_exception=hotspot_exc,
        m04_port=m04_root_map_port,
        m04_entries_override=None,
        m04_read_exception=None,
        m12_history_port=m12_history_port,
        history_by_root=None,
        history_exception_by_root=None,
        verified_l1_catalog_roots=catalog,
        aggregation_proposals=aggregation_proposals,
        parent_candidate_set=parent_candidate_set,
        candidate_set_version_override=candidate_set_version_override,
        handover_port=m12_handover_port,
        attempt_pure_handover=False,
        pure_handover_receipt=None,
        pure_handover_exception=None,
    )
