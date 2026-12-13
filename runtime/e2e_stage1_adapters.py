"""Stage-1 M05 <-> real M12 adapters (integration v0.1 sections 6-8)."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import date, datetime
from typing import Any

from core.contracts.m01 import Diagnostic, HotspotBatchCredential
from core.contracts.m05 import (
    CONTRACT_VERSION_M05, M05_ARTIFACT_KIND, ArtifactStatus, FixedCandidateSet,
    HandoverReceipt, HistoryIdentityRecord, LivePresenceStatus, SaveStatus,
)
from core.contracts.m12 import (
    M12_ERROR_CODES, ArtifactSaveRequest, AssetCategory, AuthorityClass,
    EvidenceRef, ExecutionContext, FormalHistorySnapshotEnvelope,
    FormalHistorySnapshotRequest, OperationChannel, PinnedAssetReadRequest,
    SnapshotDomain, WritePortKind,
)
from engines.support_engine.rs05_internal_anchor import ANCHOR_DOMAIN

ADAPTER_VERSION = "e2e-stage1-adapters-v1"
M05_SUBJECT_REF = "market:m05_fixed_candidate_set"  # B-1
M05_TARGET_SCOPE_KEY = "MARKET_WIDE"
UNKNOWN_UPSTREAM_CODE = "STAGE1_UNKNOWN_UPSTREAM_DIAGNOSTIC"
STAGE1_KNOWN_DIAGNOSTIC_CODES = frozenset(M12_ERROR_CODES | {
    "FAILED_SOURCE", "M01_HOTSPOT_CREDENTIAL_BLOCKED", "M01_OFFICIAL_CATALOG_BLOCKED",
    "M01_OFFICIAL_CATALOG_EMPTY", "M01_OFFICIAL_CATALOG_HASH_MISMATCH",
    "M01_TAXONOMY_EDGES_EMPTY", "M04_DIRECTORY_VIEW_MISMATCH", "M04_SNAPSHOT_BLOCKED",
    "M04_SNAPSHOT_CONTRACT_ERROR", "M04_SNAPSHOT_NOT_SUPPLIED", "M05_IDENTITY_LIVE_CONFLICT",
    "M05_IDENTITY_MULTI_PERMANENT_CONFLICT", "M05_IDENTITY_SOURCE_UNAVAILABLE",
    "M05_M12_SAVE_FAILED", "M05_UNMAPPED_HOTSPOT", "M05_VERSION_OVERRIDE_MISMATCH", "MULTI_PARENT", "MULTI_ROOT",
    "NON_OFFICIAL_TERMINAL", "NO_PARENT", "PURPOSE_REQUIRED",
    "RUN_BOUND_SNAPSHOT_NOT_PUBLICATION", "TAXONOMY_CYCLE",
})


def cross_boundary_diagnostic(diagnostic: Diagnostic) -> Diagnostic:
    """G10: known stage-1 codes verbatim; unknown closed code + original."""
    if diagnostic.code in STAGE1_KNOWN_DIAGNOSTIC_CODES:
        return diagnostic
    return Diagnostic(
        UNKNOWN_UPSTREAM_CODE,
        f"original_code={diagnostic.code}; {diagnostic.message}",
        field=diagnostic.field, key=diagnostic.key)


def _cross(diagnostics) -> tuple[Diagnostic, ...]:
    return tuple(cross_boundary_diagnostic(d) for d in diagnostics)


def history_identity_from_envelope(
    envelope: FormalHistorySnapshotEnvelope, *, root_id: str, requested_version: str,
) -> HistoryIdentityRecord:
    """One root from an already-read full section; 24-cell inputs only."""
    if envelope.read_status is not ArtifactStatus.COMPLETE:
        status = envelope.read_status if envelope.read_status in (
            ArtifactStatus.BLOCKED, ArtifactStatus.UNKNOWN, ArtifactStatus.FAILED
        ) else ArtifactStatus.BLOCKED
        return HistoryIdentityRecord(
            root_id, status, (), LivePresenceStatus.LIVE_UNAVAILABLE, None,
            envelope.echoed_snapshot_version, _cross(envelope.diagnostics))
    if envelope.echoed_snapshot_version != requested_version:
        return HistoryIdentityRecord(
            root_id, ArtifactStatus.BLOCKED, (), LivePresenceStatus.LIVE_UNAVAILABLE,
            None, envelope.echoed_snapshot_version,
            (Diagnostic("M05_IDENTITY_SOURCE_UNAVAILABLE",
                        f"anchor version echo {envelope.echoed_snapshot_version!r} != {requested_version!r}",
                        field="m12_snapshot_version", key=(root_id,)),))
    if any(not isinstance(r, dict) or type(r.get("is_live")) is not bool
           or not isinstance(r.get("mainline_id"), str)
           or not isinstance(r.get("root_id"), str) for r in envelope.records):
        records = None
    else:
        records = [r for r in envelope.records if r["root_id"] == root_id]
    if records is None:
        return HistoryIdentityRecord(
            root_id, ArtifactStatus.BLOCKED, (), LivePresenceStatus.LIVE_UNAVAILABLE,
            None, envelope.echoed_snapshot_version,
            (Diagnostic("M05_IDENTITY_SOURCE_UNAVAILABLE", "malformed anchor record",
                        field="records", key=(root_id,)),))
    records.sort(key=lambda r: r["mainline_id"])
    ids = tuple(r["mainline_id"] for r in records)
    if len(ids) >= 2:
        live_status, live_id = LivePresenceStatus.LIVE_CONFLICT, None
    elif len(ids) == 1 and records[0]["is_live"] is True:
        live_status, live_id = LivePresenceStatus.LIVE_MATCH, ids[0]
    else:
        live_status, live_id = LivePresenceStatus.NOT_LIVE, None
    # COMPLETE is issued by M12 only after its classifier accepts the full
    # VERIFIED section; a missing anchor never reaches this branch.
    return HistoryIdentityRecord(
        root_id, ArtifactStatus.COMPLETE, ids, live_status, live_id,
        envelope.echoed_snapshot_version, _cross(envelope.diagnostics))


class M12M05HistoryAdapter:
    """Reads the unfiltered anchor once, then groups in memory per root."""

    def __init__(self, service: Any, *, context: ExecutionContext, snapshot_version: str) -> None:
        self._service, self._context = service, context
        self._version = snapshot_version
        self._envelope: FormalHistorySnapshotEnvelope | None = None

    @property
    def envelope(self) -> FormalHistorySnapshotEnvelope | None:
        return self._envelope

    def load(self) -> FormalHistorySnapshotEnvelope:
        if self._envelope is None:
            self._envelope = self._service.read_formal_history_snapshot(
                FormalHistorySnapshotRequest(
                    context=self._context,
                    operation_channel=OperationChannel.READ_RS05_SNAPSHOT,
                    snapshot_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                    snapshot_version=self._version,
                    trade_date=self._context.trade_date,
                    mainline_id_filter=None, root_id_filter=None, domain_filter=None))
        return self._envelope

    def read_root_history_identity(self, *, trade_date: date, root_id: str,
                                   m12_snapshot_version: str | None, purpose: str) -> HistoryIdentityRecord:
        if trade_date != self._context.trade_date or m12_snapshot_version != self._version:
            return HistoryIdentityRecord(
                root_id, ArtifactStatus.BLOCKED, (), LivePresenceStatus.LIVE_UNAVAILABLE,
                None, None, (Diagnostic(
                    "M05_IDENTITY_SOURCE_UNAVAILABLE",
                    "history request does not match assembly-bound date/version",
                    field="m12_snapshot_version", key=(root_id,)),))
        return history_identity_from_envelope(
            self.load(), root_id=root_id, requested_version=self._version)


def _evidence(candidate: FixedCandidateSet, credential: HotspotBatchCredential,
              anchor_version: str, anchor_digest: str) -> tuple[EvidenceRef, ...]:
    view = candidate.directory_view
    assert view is not None and candidate.hotspot_batch_id is not None
    common = dict(cutoff_at=candidate.cutoff_at, adapter_or_rule_version=ADAPTER_VERSION,
                  license_and_retention_class="INTERNAL_RESEARCH")
    refs = [EvidenceRef(
        evidence_id=f"m01:hotspot:{candidate.hotspot_batch_id}",
        source_system="M01_ATA_READONLY", source_original_id=candidate.hotspot_batch_id,
        source_quality="OK", input_batch_or_revision=candidate.hotspot_batch_id,
        unit_and_basis=(f"provider={credential.provider};status={credential.status};"
                        f"affected_rows={credential.affected_rows};row_count={credential.row_count}"),
        snapshot_or_stable_ref=candidate.hotspot_batch_id, **common)]
    for identity in (view.catalog, view.taxonomy):
        refs.append(EvidenceRef(
            evidence_id=f"m01:{identity.snapshot_kind}:{identity.snapshot_id}",
            source_system="M01_ATA_READONLY", source_original_id=identity.snapshot_id,
            source_quality="OK", input_batch_or_revision=identity.snapshot_id,
            unit_and_basis=(f"hash_spec={identity.hash_spec_name};rows={identity.row_count};"
                            f"database={identity.database_identity};"
                            f"binding={identity.binding_annotation}"),
            snapshot_or_stable_ref=identity.snapshot_id,
            content_hash=identity.content_hash, **common))
    refs.append(EvidenceRef(
        evidence_id=f"rs05:{ANCHOR_DOMAIN}:{anchor_version}",
        source_system="ALPHAPILOT_M12_INTERNAL_ANCHOR", source_original_id=anchor_version,
        source_quality="VERIFIED", input_batch_or_revision=anchor_version,
        unit_and_basis="internal acceptance anchor; source DB-LIVE-001; not formal history",
        snapshot_or_stable_ref=f"rs05:{ANCHOR_DOMAIN}:{anchor_version}",
        content_hash=anchor_digest, **common))
    return tuple(refs)


def build_m05_save_request(candidate: FixedCandidateSet, *, context: ExecutionContext,
                           credential: HotspotBatchCredential, anchor_version: str,
                           anchor_digest: str) -> ArtifactSaveRequest:
    view = candidate.directory_view
    if view is None or candidate.hotspot_batch_id is None:
        raise ValueError("M05 save requires directory_view and credentialed hotspot batch")
    expected_batch = f"snapshot_agg:{candidate.trade_date.isoformat()}:{credential.run_id}"
    if candidate.hotspot_batch_id != expected_batch:
        raise ValueError("hotspot credential does not match candidate batch")
    codes = Counter(d.code for d in candidate.diagnostics)
    limitations = (
        "内部验收锚，源 DB-LIVE-001，非 AlphaPilot 正式历史",
        f"taxonomy {view.taxonomy.binding_annotation}; snapshot_id={view.taxonomy.snapshot_id}",
        (f"unmapped_hotspots={len(candidate.unmapped_hotspots)} rows retained explicitly "
         f"(stage-1 measured 95); diagnostic_counts={dict(sorted(codes.items()))}"),
        "CURRENT_READ internal acceptance; not PIT, seed, CMD, or formal history",
        "same-content rerun: persisted payload.run_id is the first run's value",
    )
    return ArtifactSaveRequest(
        context=context, operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW, asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module="M05", artifact_kind=M05_ARTIFACT_KIND,
        natural_version_key=candidate.candidate_set_version,
        subject_ref=M05_SUBJECT_REF, target_scope_key=M05_TARGET_SCOPE_KEY,
        trade_date=candidate.trade_date, cutoff_at=candidate.cutoff_at,
        read_semantics=candidate.read_semantics, contract_version=CONTRACT_VERSION_M05,
        rule_version=candidate.rule_version, digest_schema_version=candidate.digest_schema_version,
        content_digest=candidate.content_digest, artifact_status=candidate.artifact_status,
        digest_publish_eligibility=candidate.digest_publish_eligibility,
        payload_envelope=candidate,
        evidence_refs=_evidence(candidate, credential, anchor_version, anchor_digest),
        upstream_pinned_refs=(
            f"m01:hotspot:{candidate.hotspot_batch_id}",
            f"m01:{view.catalog.snapshot_kind}:{view.catalog.snapshot_id}:{view.catalog.content_hash}",
            view.taxonomy.snapshot_id,
            f"rs05:{ANCHOR_DOMAIN}:{anchor_version}",
        ),
        parent_version_ref=candidate.parent_candidate_set_version,
        limitations_and_open_disclosures=limitations)


class M12M05SaveAdapter:
    """Real M12 RW save plus mandatory F-04 pinned readback."""

    def __init__(self, service: Any, *, context: ExecutionContext,
                 credential: HotspotBatchCredential, anchor_version: str,
                 anchor_digest: str) -> None:
        self._service, self._context, self._credential = service, context, credential
        self._anchor_version, self._anchor_digest = anchor_version, anchor_digest
        self.last_receipt = None
        self.last_readback = None
        self.last_diagnostics: tuple[Diagnostic, ...] = ()

    def save_candidate_set(self, candidate_set: FixedCandidateSet, *, run_id: str,
                           cutoff_at: datetime) -> HandoverReceipt:
        if run_id != self._context.run_id or cutoff_at != self._context.cutoff_at:
            raise ValueError("M05 save run/cutoff does not match assembly-bound context")
        request = build_m05_save_request(
            candidate_set, context=self._context, credential=self._credential,
            anchor_version=self._anchor_version, anchor_digest=self._anchor_digest)
        receipt = self._service.save_artifact(request)
        self.last_receipt = receipt
        self.last_diagnostics = _cross(receipt.diagnostics)
        if receipt.save_status is not SaveStatus.SAVED:
            return HandoverReceipt(SaveStatus.SAVE_FAILED, None, None, receipt.error_code)
        readback = self._service.read_pinned_asset(PinnedAssetReadRequest(
            context=self._context, operation_channel=OperationChannel.READ_PINNED,
            pinned_version_ref=receipt.pinned_version_ref,
            expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
            expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            expected_producer_module="M05", expected_artifact_kind=M05_ARTIFACT_KIND))
        self.last_readback = readback
        descriptor, payload = readback.descriptor, readback.payload_view
        ok = (
            readback.read_status is ArtifactStatus.COMPLETE and descriptor is not None
            and isinstance(payload, FixedCandidateSet)
            and descriptor.persisted_at == receipt.persisted_at
            and descriptor.target_scope_key == M05_TARGET_SCOPE_KEY
            and descriptor.subject_ref == M05_SUBJECT_REF
            and descriptor.content_digest == candidate_set.content_digest
            # Registered run_id rule: same-content rerun reuses first row,
            # so payload equality is exact except that one field.
            and replace(payload, run_id=candidate_set.run_id) == candidate_set)
        if not ok:
            self.last_diagnostics = (*self.last_diagnostics, *_cross(readback.diagnostics),
                                     Diagnostic("M05_M12_SAVE_FAILED",
                                                "F-04 pinned readback mismatch (persisted_at/payload/descriptor)",
                                                field="pinned_version_ref"))
            return HandoverReceipt(SaveStatus.SAVE_FAILED, None, None, "M05_M12_SAVE_FAILED")
        return HandoverReceipt(SaveStatus.SAVED, receipt.pinned_version_ref,
                               receipt.echoed_content_digest)
