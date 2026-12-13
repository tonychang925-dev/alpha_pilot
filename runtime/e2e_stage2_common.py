"""Stage-2 shared assembly pieces: dual contexts, shadow->real M12 types,
save + mandatory pinned readback, root names, cross-boundary diagnostics.

One binding source: the assembly parameters.  M04/M06/M07 engine guards
recognise only the core.contracts.m04 shadow context (isinstance + shadow
enum identity), while M12Service takes real core.contracts.m12 types, so
the assembly builds both from the same parameters and adapters verify the
two field by field before saving (F-05; no duck-typed pass-through).
"""

from __future__ import annotations

from datetime import date, datetime
from types import MappingProxyType
from typing import Any, Callable, Mapping, Sequence

from core.contracts import m04 as shadow
from core.contracts.m01 import (
    Diagnostic,
    DirectorySnapshotView,
    OfficialL1CatalogSnapshot,
)
from core.contracts.m04 import CANONICAL_ARTIFACT_ORDER
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    M12_ERROR_CODES,
    ArtifactSaveRequest,
    AssetCategory,
    AuthorityClass,
    CallerKind,
    EvidenceRef,
    ExecutionContext,
    ExecutionMode,
    OperationChannel,
    PinnedAssetReadRequest,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from engines.support_engine.rs05_internal_anchor import ANCHOR_CUTOFF_AT
from runtime.e2e_stage1_adapters import STAGE1_KNOWN_DIAGNOSTIC_CODES

PURPOSE = "E2E_STAGE2_20261203_INTERNAL"
SCHEMA = "e2e_20261203_internal"
ADAPTER_VERSION = "e2e-stage2-adapters-v1"
UNKNOWN_UPSTREAM_CODE = "STAGE2_UNKNOWN_UPSTREAM_DIAGNOSTIC"

STAGE2_ARTIFACT_KINDS: Mapping[str, frozenset[str]] = {
    "M02": frozenset({"MARKET_ENVIRONMENT_COMPOSITE",
                      "EQUITY_DAILY_ANCHOR_SNAPSHOT"}),
    "M04": frozenset(CANONICAL_ARTIFACT_ORDER),
    "M06": frozenset({"INDUSTRY_LOGIC_EVALUATION",
                      "INDUSTRY_LOGIC_RESEARCH_EVALUATION"}),
    "M07": frozenset({"MARKET_RECOGNITION_RESULT"}),
}

STAGE2_KNOWN_DIAGNOSTIC_CODES = frozenset(
    M12_ERROR_CODES | STAGE1_KNOWN_DIAGNOSTIC_CODES | {
        "BLOCKED_INDEX_PRICE_PRECISION", "BLOCKED_MULTIPLE_COMMITTED_BATCHES",
        "BLOCKED_SOURCE_PERMISSION",
        "CONFLICT_DECLARED_COUNTS", "DF07_CALENDAR_INCONSISTENT",
        "DF07_CALENDAR_MISSING", "DF07_DUPLICATE_CODE6",
        "DF07_DUPLICATE_STOCK_ID", "DF07_IDENTITY_INVALID", "DF07_NO_FACT_ROWS",
        "EXPLICIT_VERSION_REQUIRED", "HANDOVER_EDGES_NOT_ISSUED_STAGE2",
        "INVALID_STOCK_CODE_6", "M02_EQUITY_ANCHOR_FIELD_MISSING", "M02_EQUITY_ANCHOR_INVALID_ROW",
        "M02_EQUITY_ANCHOR_READ_BLOCKED", "M02_EQUITY_ANCHOR_ROW_COUNT",
        "M02_EQUITY_ANCHOR_ROW_IDENTITY", "M02_M12_SAVE_FAILED",
        "M02_SCOPE_COMPLETENESS_UNPROVEN", "M04_BINDING_SOURCE_BLOCKED",
        "M04_BINDING_SOURCE_FAILED", "M04_DIRECTORY_ENUMERABLE_ONLY",
        "M04_JIUYAN_BATCH_INCONSISTENT", "M04_JYHF_EVENT_PORT_UNAVAILABLE",
        "M04_M12_CONTEXT_INVALID", "M04_M12_SAVE_FAILED",
        "M04_NO_VERIFIED_L1_ROOT_FOR_SCOPE", "M04_RESEARCH_CLAIMS_ASSET_INVALID",
        "M04_RESEARCH_CLAIMS_ASSET_MISSING", "M04_S_LEG_CONTRACT_VIOLATION",
        "M04_S_LEG_EMPTY_CLAIMS", "M04_S_LEG_EXECUTION_FAILED",
        "M04_S_LEG_NOT_ENABLED", "M04_TIME_SOURCE_UNAVAILABLE",
        "M06_M12_SAVE_FAILED", "M07_B2_MEMBER_FACT_MISSING",
        "M07_B2_Q09_PENDING", "M07_B2_RANK_UNDETERMINED",
        "M07_M04_DUPLICATE_ROOT_SAME_MEMBERS", "M07_M12_SAVE_FAILED",
        "NON_TRADING_DAY", "SCOPE_NOT_VERIFIED",
        "SSE_ONLY_UNPROVEN_FOR_SZSE_BSE", "STAGE2_CONTEXT_MISMATCH",
        "STAGE2_PINNED_READ_MISMATCH", "STAGE2_READBACK_MISMATCH",
        "THS_REASON_TAGS_INVALID", "UNKNOWN_BATCH",
    })


def cross_boundary_diagnostic(diagnostic: Diagnostic) -> Diagnostic:
    """Known stage-2 codes verbatim; unknown closed code + original text."""
    if diagnostic.code in STAGE2_KNOWN_DIAGNOSTIC_CODES:
        return diagnostic
    return Diagnostic(
        UNKNOWN_UPSTREAM_CODE,
        f"original_code={diagnostic.code}; {diagnostic.message}",
        field=diagnostic.field, key=diagnostic.key)


def cross_boundary(diagnostics: Sequence[Diagnostic]) -> tuple[Diagnostic, ...]:
    return tuple(cross_boundary_diagnostic(d) for d in diagnostics)


def stage2_principal(module: str) -> VerifiedCallerPrincipal:
    """Minimal real principal: own module, RW only, CORE read only."""
    return VerifiedCallerPrincipal(
        principal_id=module, caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.RW}),
        allowed_producer_modules=frozenset({module}),
        allowed_artifact_kinds_by_module={module: STAGE2_ARTIFACT_KINDS[module]},
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}))


def stage2_context(module: str, *, run_id: str, correlation_id: str,
                   trade_date: date, cutoff_at: datetime = ANCHOR_CUTOFF_AT,
                   purpose: str = PURPOSE) -> ExecutionContext:
    p = stage2_principal(module)
    return ExecutionContext(
        run_id=run_id, correlation_id=correlation_id,
        verified_caller_principal=p, caller_id=p.principal_id,
        caller_kind=p.caller_kind, execution_mode=p.execution_mode_bound,
        trade_date=trade_date, cutoff_at=cutoff_at,
        read_semantics="CURRENT_READ", purpose=purpose)


def shadow_context(module: str, *, run_id: str, correlation_id: str,
                   trade_date: date, cutoff_at: datetime = ANCHOR_CUTOFF_AT,
                   purpose: str = PURPOSE) -> shadow.ExecutionContext:
    """Same binding parameters, core.contracts.m04 shadow types for engines."""
    p = shadow.VerifiedCallerPrincipal(
        principal_id=module, caller_kind=shadow.CallerKind.CORE_PRODUCER,
        execution_mode_bound=shadow.ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({shadow.WritePortKind.RW}),
        allowed_producer_modules=frozenset({module}),
        allowed_artifact_kinds_by_module={module: STAGE2_ARTIFACT_KINDS[module]},
        allowed_read_asset_categories=frozenset(
            {shadow.AssetCategory.CORE_AUTHORITATIVE}))
    return shadow.ExecutionContext(
        run_id=run_id, correlation_id=correlation_id,
        verified_caller_principal=p, caller_id=p.principal_id,
        caller_kind=p.caller_kind, execution_mode=p.execution_mode_bound,
        trade_date=trade_date, cutoff_at=cutoff_at,
        read_semantics="CURRENT_READ", purpose=purpose)


def _principal_values(p: Any) -> tuple:
    return (
        p.principal_id, p.caller_kind.value, p.execution_mode_bound.value,
        frozenset(x.value for x in p.allowed_write_ports),
        frozenset(p.allowed_producer_modules),
        {k: frozenset(v) for k, v in p.allowed_artifact_kinds_by_module.items()},
        frozenset(x.value for x in p.allowed_read_asset_categories),
        frozenset(p.allowed_plan_ids),
        frozenset(x.value for x in p.allowed_formal_history_domains),
        p.allowed_historical_e1_series,
        p.allowed_coexisting_ne_withheld_observe,
        p.on_demand_ap_r50_authorized,
    )


def contexts_match(shadow_ctx: Any, real_ctx: ExecutionContext) -> bool:
    if shadow_ctx is None or real_ctx.verified_caller_principal is None \
            or shadow_ctx.verified_caller_principal is None:
        return False
    return (
        _principal_values(shadow_ctx.verified_caller_principal)
        == _principal_values(real_ctx.verified_caller_principal)
        and shadow_ctx.run_id == real_ctx.run_id
        and shadow_ctx.correlation_id == real_ctx.correlation_id
        and shadow_ctx.caller_id == real_ctx.caller_id
        and shadow_ctx.caller_kind.value == real_ctx.caller_kind.value
        and shadow_ctx.execution_mode.value == real_ctx.execution_mode.value
        and shadow_ctx.trade_date == real_ctx.trade_date
        and shadow_ctx.cutoff_at == real_ctx.cutoff_at
        and shadow_ctx.read_semantics == real_ctx.read_semantics
        and shadow_ctx.purpose == real_ctx.purpose
        and shadow_ctx.plan_id == real_ctx.plan_id
        and shadow_ctx.plan_version == real_ctx.plan_version)


def real_evidence_ref(ref: Any) -> EvidenceRef:
    """Shadow EvidenceRef -> real, all 14 fields written out."""
    return EvidenceRef(
        evidence_id=ref.evidence_id, source_system=ref.source_system,
        source_original_id=ref.source_original_id, cutoff_at=ref.cutoff_at,
        source_quality=ref.source_quality,
        adapter_or_rule_version=ref.adapter_or_rule_version,
        license_and_retention_class=ref.license_and_retention_class,
        input_batch_or_revision=ref.input_batch_or_revision,
        event_time=ref.event_time,
        visible_or_imported_at=ref.visible_or_imported_at,
        unit_and_basis=ref.unit_and_basis,
        snapshot_or_stable_ref=ref.snapshot_or_stable_ref,
        content_hash=ref.content_hash,
        verification_limit_note=ref.verification_limit_note)


def real_save_request_from_shadow(
    shadow_request: Any, *, context: ExecutionContext, target_scope_key: str,
    extra_limitations: Sequence[str] = (),
) -> ArtifactSaveRequest:
    """Convert an engine shadow save request; refuse, never rewrite, anything
    outside the stage-2 RW shape (channel/category/authority, plan and
    CW/WR extensions all default, no handover edges issued this stage)."""
    r = shadow_request
    if (r.operation_channel.value, r.target_write_port.value,
            r.asset_category.value, r.authority_class.value) != (
            "RW_SAVE", "RW", "CORE_AUTHORITATIVE", "CORE_AUTHORITATIVE_RESEARCH"):
        raise ValueError("shadow save request is not the RW core triple")
    if r.handover_edges != ():
        raise ValueError("stage 2 issues no handover edges; non-empty edges refused")
    if (r.plan_id, r.plan_version, r.scope_tag, r.filter_rationale_refs,
            r.pool_change_refs, r.report_type, r.template_version,
            r.referenced_pinned_versions, r.approval_state, r.stale_flag,
            r.human_confirmation_refs) != (None, None, None, (), (), None, None,
                                           (), None, None, ()):
        raise ValueError("shadow save request carries CW/WR extension fields")
    if r.contains_formal_state_mutation_intent is not False:
        raise ValueError("contains_formal_state_mutation_intent must be False")
    if not contexts_match(r.context, context):
        raise ValueError("shadow and real contexts do not match field by field")
    return ArtifactSaveRequest(
        context=context, operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW,
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module=r.producer_module, artifact_kind=r.artifact_kind,
        natural_version_key=r.natural_version_key, subject_ref=r.subject_ref,
        target_scope_key=target_scope_key, trade_date=r.trade_date,
        cutoff_at=r.cutoff_at, read_semantics=r.read_semantics,
        contract_version=r.contract_version, rule_version=r.rule_version,
        digest_schema_version=r.digest_schema_version,
        content_digest=r.content_digest,
        artifact_status=ArtifactStatus(r.artifact_status.value),
        digest_publish_eligibility=PublishEligibility(
            r.digest_publish_eligibility.value),
        payload_envelope=r.payload_envelope,
        evidence_refs=tuple(real_evidence_ref(e) for e in r.evidence_refs),
        upstream_pinned_refs=r.upstream_pinned_refs, handover_edges=(),
        scope_version=r.scope_version, parent_version_ref=r.parent_version_ref,
        parameter_version=r.parameter_version,
        limitations_and_open_disclosures=tuple(dict.fromkeys(
            (*r.limitations_and_open_disclosures, *extra_limitations))))


def save_and_readback(
    service: Any, request: ArtifactSaveRequest, *,
    payload_equal: Callable[[Any, Any], bool] | None = None,
) -> tuple[Any, Any, tuple[Diagnostic, ...]]:
    """Real M12 save plus mandatory F-04 pinned readback.

    Returns (receipt, readback_or_None, diagnostics).  A non-SAVED receipt
    is returned with its original code; a readback mismatch yields
    diagnostics and the caller must report SAVE_FAILED, never SAVED.
    Descriptor/receipt are the only save-status and ref sources.
    """
    receipt = service.save_artifact(request)
    diagnostics = cross_boundary(receipt.diagnostics)
    if receipt.save_status is not SaveStatus.SAVED:
        return receipt, None, diagnostics
    readback = service.read_pinned_asset(PinnedAssetReadRequest(
        context=request.context, operation_channel=OperationChannel.READ_PINNED,
        pinned_version_ref=receipt.pinned_version_ref,
        expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
        expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        expected_producer_module=request.producer_module,
        expected_artifact_kind=request.artifact_kind))
    d, payload = readback.descriptor, readback.payload_view
    equal = payload_equal or (lambda got, want: got == want)
    ok = (
        readback.read_status is ArtifactStatus.COMPLETE
        and readback.save_status is SaveStatus.SAVED
        and readback.pinned_version_ref == receipt.pinned_version_ref
        and d is not None and type(payload) is type(request.payload_envelope)
        and d.persisted_at == receipt.persisted_at
        and d.pinned_version_ref == receipt.pinned_version_ref
        and d.producer_module == request.producer_module
        and d.artifact_kind == request.artifact_kind
        and d.natural_version_key == request.natural_version_key
        and d.subject_ref == request.subject_ref
        and d.target_scope_key == request.target_scope_key
        and d.trade_date == request.trade_date
        and d.cutoff_at == request.cutoff_at
        and d.read_semantics == request.read_semantics
        and d.contract_version == request.contract_version
        and d.rule_version == request.rule_version
        and d.digest_schema_version == request.digest_schema_version
        and d.content_digest == request.content_digest == receipt.echoed_content_digest
        and d.artifact_status is request.artifact_status
        and d.digest_publish_eligibility is request.digest_publish_eligibility
        and d.scope_version == request.scope_version
        and tuple(d.upstream_pinned_refs) == tuple(request.upstream_pinned_refs)
        and equal(payload, request.payload_envelope))
    if not ok:
        diagnostics = (*diagnostics, *cross_boundary(readback.diagnostics),
                       Diagnostic("STAGE2_READBACK_MISMATCH",
                                  "F-04 pinned readback mismatch "
                                  "(persisted_at/descriptor/payload)",
                                  field="pinned_version_ref",
                                  key=(request.producer_module, request.artifact_kind)))
    return receipt, readback, diagnostics


def root_names_from_catalog(
    catalog: OfficialL1CatalogSnapshot, view: DirectorySnapshotView
) -> Mapping[str, str]:
    """Root names from the same bound catalog snapshot (ruling item 12).

    No second query, no name lookup, and no DTO reshape: DirectorySnapshotView
    and the catalog DTOs are inside pinned stage-1 payloads, whose typed-JSON
    decoding requires the exact field set.
    """
    if catalog.status != "COMPLETE" or catalog.content_identity != view.catalog:
        raise ValueError("catalog snapshot does not match directory view")
    if len(catalog.rows) != view.catalog.row_count:
        raise ValueError("catalog row count does not match identity")
    names: dict[str, str] = {}
    for row in catalog.rows:
        if row.subject_key in names or not row.subject_name.strip():
            raise ValueError("duplicate root key or blank root name")
        names[row.subject_key] = row.subject_name
    return MappingProxyType(names)
