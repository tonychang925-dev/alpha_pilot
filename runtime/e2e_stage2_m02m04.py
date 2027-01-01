"""Stage-2 M02/M04 production: real M12 save adapters, controlled research
claims loading, and per-day functions for the assembly root.

Business engines are the existing run_market_environment / run_m04_evidence;
nothing here recomputes their rules.  Literals are the 13-item ruling
items 2/3/4/5/6/7: M02 seven indices, CURRENT_READ, full-digest natural
key; M04 MARKET_WIDE, explicit M04-v0.1, all five artifacts saved with
their original status/diagnostics (BLOCKED and FAILED included).
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from datetime import date, datetime
from pathlib import Path
from typing import Any, Mapping, Sequence

from core.contracts.m01 import (
    Diagnostic,
    Scope,
    DirectorySnapshotView,
    JiuyanCommittedBatchHeader,
    OfficialL1CatalogSnapshot,
    TaxonomyEdgesSnapshot,
)
from core.contracts.m02 import (
    M02_EQUITY_ANCHOR_ARTIFACT_KIND,
    M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION,
    EquityDailyAnchorSnapshot,
    HandoverReceipt as M02Receipt,
    MarketEnvironmentComposite,
    MarketEnvironmentRequest,
    MarketEnvironmentRunOutput,
    SaveStatus as M02SaveStatus,
)
from core.contracts.m04 import (
    CONTRACT_VERSION_FROZEN,
    M04_RULE_VERSION,
    ArtifactStatus as M04Status,
    AttributionState,
    HandoverReceipt as M04Receipt,
    JiuyanPrepRecord,
    M04EvidenceRunOutput,
    M04EvidenceRunRequest,
    ProducerAuthorityKind,
    ProducerAuthorityRef,
    SaveStatus as M04SaveStatus,
    SemanticClaimCandidate,
    SemanticLegOutput,
    SpanReference,
)
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    ArtifactSaveRequest,
    AssetCategory,
    AuthorityClass,
    EvidenceRef,
    ExecutionContext,
    OperationChannel,
    WritePortKind,
)
from engines.market_state_engine.m02_equity_anchor import (
    assemble_equity_daily_anchor,
    derive_equity_anchor_natural_version_key,
)
from engines.market_state_engine.m02_market_env import run_market_environment
from engines.support_engine.rs05_internal_anchor import (
    ANCHOR_CUTOFF_AT,
    ANCHOR_TRADE_DATE,
)
from engines.theme_engine.m04_root_evidence import (
    build_m12_artifact_save_request,
    derive_m04_natural_version_key,
    derive_scope_version,
    run_m04_evidence,
)
from runtime.e2e_stage2_common import (
    PURPOSE,
    contexts_match,
    cross_boundary,
    real_save_request_from_shadow,
    save_and_readback,
    shadow_context,
    stage2_context,
)
from source_adapters.jyhf.m04_m01_bridge import M01PostgresM04Bridge

M02_INDEX_IDS = ("1:000001", "1:000300", "1:000905", "1:000852",
                 "0:399001", "0:399006", "1:000688")
M02_KIND = "MARKET_ENVIRONMENT_COMPOSITE"
M02_SUBJECT_REF = "market:m02_market_environment"
M02_CONTRACT_VERSION = "M02-v0.3"
M02_DIGEST_SCHEMA = "M02-DIGEST-v2"
M04_TARGET_SCOPE_KEY = "MARKET_WIDE"

# CH4 rule sources a research claims asset must bind (measured 2026-12-13;
# the mapping draft is RESEARCH_ONLY, D1-D14 unruled, GOLD_PENDING).
CH4_DESIGN_SHA256 = "82f4fb8f7528f24e52c85d782e569ed66614843abb3144c8b3b4b7f1653668fb"
MAPPING_DRAFT_SHA256 = "69e956e8ca76e3384423148c583a796e2d316226dbf6abf64e1afcf13b5e290f"
MAPPING_CONFIG_SHA256 = "920cd477050ea8d6caff5861ab018ebe97eb94c51008bb81a14aa5470e19cce6"
RESEARCH_CLAIMS_SCHEMA = "M04_RESEARCH_CLAIMS_V1"
CLAIMS_MANIFEST_SCHEMA = "M04-RESEARCH-CLAIMS-MANIFEST-v1"
_CLAIMS_LEGS = frozenset({"EVENT", "INDUSTRY_LOGIC"})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class ClaimsManifestError(RuntimeError):
    """Fail-closed error when a claims directory or manifest is invalid."""


# ---------------------------------------------------------------------------
# M02
# ---------------------------------------------------------------------------

def m02_evidence_refs(payload: MarketEnvironmentComposite) -> tuple[EvidenceRef, ...]:
    """One ref per provenance input source; content identity only.

    No invented snapshot ref, no run_id/read_at, and no available_at range
    (CURRENT_READ source times can drift; they stay in the payload under
    its digest, out of the idempotency surface).
    """
    refs = []
    for s in payload.provenance.input_sources:
        note = "; ".join(x for x in (
            "CURRENT_READ; not PIT",
            s.provenance_limitation,
            f"rows={s.row_count}",
            f"versions={','.join(s.source_versions)}" if s.source_versions else None,
        ) if x)
        refs.append(EvidenceRef(
            evidence_id=f"ev:m02:{s.capability_id}:{payload.trade_date:%Y%m%d}",
            source_system="M01_ATA_READONLY",
            source_original_id=f"{s.capability_id}:{s.source}",
            cutoff_at=payload.cutoff_at,
            source_quality=s.input_quality.value,
            adapter_or_rule_version="M01-v0.3/M02-v0.3",
            license_and_retention_class="INTERNAL_READONLY_M01_FACT",
            input_batch_or_revision=s.input_snapshot_ref,
            unit_and_basis=(f"capability={s.capability_id};source={s.source};"
                            f"rows={s.row_count}"),
            snapshot_or_stable_ref=s.input_snapshot_ref,
            verification_limit_note=note))
    return tuple(sorted(refs, key=lambda r: r.evidence_id))


def m02_limitations(payload: MarketEnvironmentComposite) -> tuple[str, ...]:
    items = [
        "CURRENT_READ internal acceptance; not PIT, not then-visible",
        "market_scope unproven; M02_SCOPE_COMPLETENESS_UNPROVEN",
        "index source rows may be created/updated after cutoff; E01 is no PIT proof",
        "same-content rerun: persisted payload.run_id and E02/E05 "
        "shared_breadth_snapshot_id are the first run's values",
    ]
    items += [f"deferred_gap {g.capability_id}: {g.reason_code}"
              for g in payload.deferred_gaps]
    return tuple(items)


def build_m02_save_request(payload: MarketEnvironmentComposite, *,
                           context: ExecutionContext) -> ArtifactSaveRequest:
    return ArtifactSaveRequest(
        context=context, operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW,
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module="M02", artifact_kind=M02_KIND,
        natural_version_key=f"m02-{payload.trade_date:%Y%m%d}-{payload.content_digest}",
        subject_ref=M02_SUBJECT_REF, target_scope_key="MARKET_WIDE",
        trade_date=payload.trade_date, cutoff_at=payload.cutoff_at,
        read_semantics="CURRENT_READ", contract_version=M02_CONTRACT_VERSION,
        rule_version=payload.rule_version, digest_schema_version=M02_DIGEST_SCHEMA,
        content_digest=payload.content_digest,
        artifact_status=ArtifactStatus(payload.composite_status.value),
        digest_publish_eligibility=PublishEligibility(
            payload.digest_publish_eligibility.value),
        payload_envelope=payload, evidence_refs=m02_evidence_refs(payload),
        upstream_pinned_refs=(), handover_edges=(), scope_version=None,
        parameter_version=None,
        limitations_and_open_disclosures=m02_limitations(payload))


def m02_payload_equal(readback: Any, expected: Any) -> bool:
    """Exact except the three registered first-run fields."""
    return replace(
        readback, run_id=expected.run_id,
        e02=replace(readback.e02,
                    shared_breadth_snapshot_id=expected.e02.shared_breadth_snapshot_id),
        e05=replace(readback.e05,
                    shared_breadth_snapshot_id=expected.e05.shared_breadth_snapshot_id),
    ) == expected


class M12M02SaveAdapter:
    """M02 M12HandoverPort over the real M12Service, F-04 readback included."""

    def __init__(self, service: Any, *, context: ExecutionContext) -> None:
        self._service, self._context = service, context
        self.last_receipt = None
        self.last_readback = None
        self.last_diagnostics: tuple[Diagnostic, ...] = ()

    def save_core_research(self, composite: MarketEnvironmentComposite, *,
                           run_id: str, cutoff_at: datetime) -> M02Receipt:
        # Aware-instant equality: the engine normalises cutoff to UTC.
        if run_id != self._context.run_id or cutoff_at != self._context.cutoff_at \
                or composite.trade_date != self._context.trade_date \
                or composite.cutoff_at != self._context.cutoff_at:
            raise ValueError("M02 save run/date/cutoff does not match bound context")
        request = build_m02_save_request(composite, context=self._context)
        receipt, readback, diagnostics = save_and_readback(
            self._service, request, payload_equal=m02_payload_equal)
        self.last_receipt, self.last_readback = receipt, readback
        self.last_diagnostics = diagnostics
        if receipt.save_status is not SaveStatus.SAVED:
            return M02Receipt(M02SaveStatus.SAVE_FAILED, None, None, receipt.error_code)
        if any(d.code == "STAGE2_READBACK_MISMATCH" for d in diagnostics):
            self.last_diagnostics = (*diagnostics, Diagnostic(
                "M02_M12_SAVE_FAILED", "F-04 pinned readback mismatch",
                field="pinned_version_ref"))
            return M02Receipt(M02SaveStatus.SAVE_FAILED, None, None, "M02_M12_SAVE_FAILED")
        return M02Receipt(M02SaveStatus.SAVED, receipt.pinned_version_ref,
                          receipt.echoed_content_digest)


@dataclass(frozen=True)
class M02DayResult:
    output: MarketEnvironmentRunOutput
    adapter: M12M02SaveAdapter
    context: ExecutionContext


def run_m02_day(*, service: Any, m01: Any, run_id: str, correlation_id: str,
                trade_date: date = ANCHOR_TRADE_DATE,
                cutoff_at: datetime = ANCHOR_CUTOFF_AT,
                purpose: str = PURPOSE) -> M02DayResult:
    """One CURRENT_READ M02 day: fixed seven indices, real save + readback."""
    context = stage2_context("M02", run_id=run_id, correlation_id=correlation_id,
                             trade_date=trade_date, cutoff_at=cutoff_at,
                             purpose=purpose)
    adapter = M12M02SaveAdapter(service, context=context)
    request = MarketEnvironmentRequest(
        trade_date=trade_date, cutoff_at=cutoff_at, index_ids=M02_INDEX_IDS,
        purpose=purpose, run_id=run_id, rule_version="M02-v0.3",
        strict_pit=False, market_scope=None, input_snapshot_refs=(),
        live_context=None)
    output = run_market_environment(request, m01=m01, m12=adapter,
                                    allow_current_read=True)
    return M02DayResult(output, adapter, context)


# ---------------------------------------------------------------------------
# M02 equity daily hard anchor (stage-2 fix item 2)
# ---------------------------------------------------------------------------

def equity_anchor_evidence_refs(
        payload: EquityDailyAnchorSnapshot) -> tuple[EvidenceRef, ...]:
    """One content-identity ref for the M01 true read; no run_id/read_at."""
    return (EvidenceRef(
        evidence_id=(f"ev:m02:equity-anchor:{payload.stock_id}:"
                     f"{payload.trade_date:%Y%m%d}"),
        source_system="M01_ATA_READONLY",
        source_original_id=(f"{payload.read_source}:{payload.stock_id}:"
                            f"{payload.trade_date.isoformat()}"),
        cutoff_at=payload.cutoff_at, source_quality=payload.read_quality,
        adapter_or_rule_version=f"M01-v0.3/{payload.rule_version}",
        license_and_retention_class="INTERNAL_READONLY_M01_FACT",
        unit_and_basis=("capability=read_equity_daily;"
                        f"source={payload.read_source};rows=1;"
                        "price=CNY/share numeric(12,4) source original"),
        verification_limit_note="CURRENT_READ; not PIT"),)


def equity_anchor_limitations(
        payload: EquityDailyAnchorSnapshot) -> tuple[str, ...]:
    return (
        "CURRENT_READ internal acceptance; not PIT, not then-visible",
        "single explicitly requested stock/day hard-anchor snapshot; "
        "not a full-market equity daily asset",
        "kind/digest/rule literals are stage-2 engineering form, "
        "not Owner/contract frozen literals",
        "WITHHELD internal acceptance asset; never formal consumption or publication",
    )


def build_equity_anchor_save_request(
        payload: EquityDailyAnchorSnapshot, *,
        context: ExecutionContext) -> ArtifactSaveRequest:
    return ArtifactSaveRequest(
        context=context, operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW,
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module="M02",
        artifact_kind=M02_EQUITY_ANCHOR_ARTIFACT_KIND,
        natural_version_key=derive_equity_anchor_natural_version_key(
            payload, verified_digest=payload.content_digest),
        subject_ref=f"equity:{payload.stock_id}",
        target_scope_key=payload.stock_id,
        trade_date=payload.trade_date, cutoff_at=payload.cutoff_at,
        read_semantics="CURRENT_READ",
        contract_version=payload.contract_version,
        rule_version=payload.rule_version,
        digest_schema_version=M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION,
        content_digest=payload.content_digest,
        artifact_status=ArtifactStatus(payload.artifact_status.value),
        digest_publish_eligibility=PublishEligibility(
            payload.digest_publish_eligibility.value),
        payload_envelope=payload,
        evidence_refs=equity_anchor_evidence_refs(payload),
        upstream_pinned_refs=(), handover_edges=(), scope_version=None,
        parameter_version=None,
        limitations_and_open_disclosures=equity_anchor_limitations(payload))


@dataclass(frozen=True)
class EquityAnchorResult:
    product: EquityDailyAnchorSnapshot | None
    save_status: str  # SAVED / SAVE_FAILED / NOT_ATTEMPTED (readback mismatch = SAVE_FAILED)
    receipt: Any
    readback: Any
    diagnostics: tuple[Diagnostic, ...]


def run_equity_daily_anchor(*, service: Any, m01: Any,
                            context: ExecutionContext, stock_id: str,
                            purpose: str = PURPOSE) -> EquityAnchorResult:
    """M01 true read (Scope.ids) -> assemble -> real M12 save + pinned readback.

    A blocked read/assembly returns product=None with the original
    diagnostics and saves nothing; the assembly root records the failure
    instead of inventing an asset or substituting SQL.
    """
    result = m01.read_equity_daily(
        start_date=context.trade_date, end_date=context.trade_date,
        scope=Scope.ids(stock_id), purpose=purpose)
    product, diagnostics = assemble_equity_daily_anchor(
        result, stock_id=stock_id, trade_date=context.trade_date,
        cutoff_at=context.cutoff_at)
    if product is None:
        return EquityAnchorResult(None, "NOT_ATTEMPTED", None, None, diagnostics)
    request = build_equity_anchor_save_request(product, context=context)
    receipt, readback, save_diagnostics = save_and_readback(service, request)
    if receipt.save_status is SaveStatus.SAVED and any(
            d.code == "STAGE2_READBACK_MISMATCH" for d in save_diagnostics):
        save_diagnostics = (*save_diagnostics, Diagnostic(
            "M02_M12_SAVE_FAILED", "F-04 pinned readback mismatch",
            field="pinned_version_ref"))
    save_status = ("SAVE_FAILED" if any(
        d.code == "M02_M12_SAVE_FAILED" for d in save_diagnostics)
        else receipt.save_status.value)
    return EquityAnchorResult(product, save_status, receipt, readback,
                              save_diagnostics)


# ---------------------------------------------------------------------------
# M04 save adapter
# ---------------------------------------------------------------------------

class M12M04SaveAdapter:
    """M04M12HandoverPort: shadow mapping -> real types -> save + readback.

    All five artifacts are handed over with original status/diagnostics,
    BLOCKED/FAILED/UNKNOWN/NOT_EVALUABLE included (ruling item 3); the
    real receipt (persisted_at) and readback are kept per kind because the
    shadow receipt has no persisted_at slot.
    """

    def __init__(self, service: Any, *, context: ExecutionContext) -> None:
        self._service, self._context = service, context
        self.receipts: dict[str, Any] = {}
        self.readbacks: dict[str, Any] = {}
        self.diagnostics: dict[str, tuple[Diagnostic, ...]] = {}

    def save_m04_artifact(self, artifact_kind: str, artifact: Any, *,
                          m12_context: Any, evidence_refs: tuple,
                          natural_version_key: str,
                          parent_version_ref: str | None = None) -> M04Receipt:
        if artifact_kind != artifact.artifact_kind:
            raise ValueError("M04 kind does not match artifact")
        if natural_version_key != derive_m04_natural_version_key(artifact):
            raise ValueError("M04 natural key does not match artifact derivation")
        if artifact.contract_version != CONTRACT_VERSION_FROZEN:
            raise ValueError("M04 contract_version must be the explicit M04-v0.1")
        if artifact.directory_view is None:
            raise ValueError("stage-2 M04 save requires the bound directory_view")
        if artifact.trade_date != self._context.trade_date \
                or artifact.cutoff_at != self._context.cutoff_at:
            raise ValueError("M04 artifact date/cutoff does not match bound context")
        if not contexts_match(m12_context, self._context):
            raise ValueError("shadow and real M04 contexts do not match")
        shadow_request = build_m12_artifact_save_request(
            artifact=artifact, m12_context=m12_context,
            evidence_refs=evidence_refs, parent_version_ref=parent_version_ref)
        request = real_save_request_from_shadow(
            shadow_request, context=self._context,
            target_scope_key=M04_TARGET_SCOPE_KEY)
        receipt, readback, diagnostics = save_and_readback(self._service, request)
        self.receipts[artifact_kind] = receipt
        self.readbacks[artifact_kind] = readback
        self.diagnostics[artifact_kind] = diagnostics
        if receipt.save_status is not SaveStatus.SAVED:
            return M04Receipt(M04SaveStatus.SAVE_FAILED, None, None,
                              receipt.idempotent_reused, receipt.error_code, diagnostics)
        if any(d.code == "STAGE2_READBACK_MISMATCH" for d in diagnostics):
            diagnostics = (*diagnostics, Diagnostic(
                "M04_M12_SAVE_FAILED", "F-04 pinned readback mismatch",
                field="pinned_version_ref", key=(artifact_kind,)))
            self.diagnostics[artifact_kind] = diagnostics
            return M04Receipt(M04SaveStatus.SAVE_FAILED, None, None,
                              receipt.idempotent_reused, "M04_M12_SAVE_FAILED",
                              diagnostics)
        return M04Receipt(M04SaveStatus.SAVED, receipt.pinned_version_ref,
                          receipt.echoed_content_digest, receipt.idempotent_reused,
                          None, diagnostics)


# ---------------------------------------------------------------------------
# Controlled research claims (fixed asset; no asset = NOT_ENABLED)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ResearchClaimsAssetRef:
    path: Path
    sha256: str


def load_claims_assets(
    claims_dir: Path | None,
    *,
    require_present: bool = False,
    verify_files: bool = False,
) -> tuple[dict[tuple[date, str], ResearchClaimsAssetRef], dict[str, Any]]:
    """claims 目录只认预先固定的 manifest SHA；现场不把自算 SHA 冒充 pin。

    - 未给目录（``claims_dir is None``）时返回空表与 ``ABSENT_PARAMETER``。
    - ``require_present=False``（阶段2既有默认）：目录或 manifest 缺席返回如实
      无资产；manifest 一旦存在但形状无效则在写库前抛出 ``ClaimsManifestError``。
    - ``require_present=True``（日常供数显式启用）：目录/manifest 缺席或资产为空
      均 fail-closed 阻断，杜绝静默降级混口径。
    - ``verify_files=True``：进一步在写库前核验每份登记文件在场且字节 SHA 与
      manifest 预固定值一致。
    """
    if claims_dir is None:
        return {}, {"state": "ABSENT_PARAMETER", "assets": []}
    if not claims_dir.is_dir():
        if require_present:
            raise ClaimsManifestError(f"claims 目录不存在: {claims_dir}")
        return {}, {"state": "ABSENT_DIRECTORY", "directory": str(claims_dir), "assets": []}
    manifest_path = claims_dir / "manifest.json"
    if not manifest_path.is_file():
        if require_present:
            raise ClaimsManifestError(f"claims manifest 缺失: {manifest_path}")
        return {}, {"state": "ABSENT_MANIFEST", "directory": str(claims_dir), "assets": []}
    try:
        manifest_bytes = manifest_path.read_bytes()
        doc = json.loads(manifest_bytes.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ClaimsManifestError(f"claims manifest 不可读: {exc}") from exc
    if not isinstance(doc, dict) or set(doc) != {"schema", "assets"} \
            or doc["schema"] != CLAIMS_MANIFEST_SCHEMA or not isinstance(doc["assets"], list):
        raise ClaimsManifestError("claims manifest 形状/schema 无效")
    if require_present and not doc["assets"]:
        raise ClaimsManifestError("claims manifest assets 不能为空")
    assets: dict[tuple[date, str], ResearchClaimsAssetRef] = {}
    rows = []
    root = claims_dir.resolve()
    for item in doc["assets"]:
        if not isinstance(item, dict) or set(item) != {"trade_date", "leg", "path", "sha256"}:
            raise ClaimsManifestError("claims manifest asset 键集无效")
        try:
            day = date.fromisoformat(item["trade_date"])
        except (TypeError, ValueError) as exc:
            raise ClaimsManifestError("claims manifest trade_date 无效") from exc
        leg, rel, sha = item["leg"], item["path"], item["sha256"]
        if leg not in _CLAIMS_LEGS or not isinstance(rel, str) or not rel \
                or Path(rel).is_absolute() or not isinstance(sha, str) \
                or _SHA256.fullmatch(sha) is None:
            raise ClaimsManifestError("claims manifest leg/path/sha256 无效")
        path = (root / rel).resolve()
        if root not in path.parents:
            raise ClaimsManifestError("claims asset 路径越出 claims 目录")
        if verify_files:
            if not path.is_file():
                raise ClaimsManifestError(f"claims asset 文件缺失: {rel}")
            actual_sha = hashlib.sha256(path.read_bytes()).hexdigest()
            if actual_sha != sha:
                raise ClaimsManifestError(
                    f"claims asset SHA-256 不符: {rel} actual={actual_sha} expected={sha}"
                )
        key = (day, leg)
        if key in assets:
            raise ClaimsManifestError(f"claims manifest 重复键 {day} {leg}")
        assets[key] = ResearchClaimsAssetRef(path, sha)
        rows.append({"trade_date": day.isoformat(), "leg": leg,
                     "path": str(path), "sha256": sha})
    return assets, {
        "state": "MANIFEST_LOADED", "directory": str(claims_dir),
        "manifest": str(manifest_path),
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "assets": rows,
    }


_CLAIMS_KEYS = {"schema", "trade_date", "leg", "batch_id", "source_sha256",
                "directory_scope_version", "ch4_design_sha256",
                "mapping_draft_sha256", "mapping_config_sha256",
                "authority_id", "authority_version", "status", "claims",
                "diagnostics"}
_CLAIM_KEYS = {"claim_id", "group_index", "member_index", "stock_id",
               "claim_text", "span", "attribution_state",
               "candidate_l1_root_id", "reason_code"}


class FixedResearchClaimsPort:
    """M04SemanticLegPort over pinned execution-agent claims files.

    Judgement lives in the fixed asset (agent read the evidence; CH4
    section 3.2/3.3/3.5); runtime only verifies deterministically: file
    SHA, batch/SHA/counts/committed/date against a re-read explicit M01
    batch (CONFLICT_DECLARED_COUNTS blocks; jsonb has lost the source
    bytes, so no byte-level source claim), member/stock identity, expound
    character-offset spans, and the research cap.  A missing asset is
    honest NOT_ENABLED/NOT_EVALUABLE -- claims are never invented, and no
    keyword, alias table or unauthorised model runs here.
    """

    def __init__(self, *, m01: Any, purpose: str = PURPOSE,
                 assets: Mapping[tuple[date, str], ResearchClaimsAssetRef] | None = None,
                 ch4_design_sha256: str = CH4_DESIGN_SHA256,
                 mapping_draft_sha256: str = MAPPING_DRAFT_SHA256,
                 mapping_config_sha256: str = MAPPING_CONFIG_SHA256) -> None:
        self._m01, self._purpose = m01, purpose
        self._assets = dict(assets or {})
        self._rule_shas = (ch4_design_sha256, mapping_draft_sha256,
                           mapping_config_sha256)

    def extract_and_attribute_events(self, *, trade_date: date,
                                     prep: JiuyanPrepRecord,
                                     directory_view: DirectorySnapshotView | None
                                     ) -> SemanticLegOutput:
        return self._load("EVENT", trade_date, prep, directory_view)

    def extract_and_attribute_industry_logic(self, *, trade_date: date,
                                             prep: JiuyanPrepRecord,
                                             directory_view: DirectorySnapshotView | None
                                             ) -> SemanticLegOutput:
        return self._load("INDUSTRY_LOGIC", trade_date, prep, directory_view)

    @staticmethod
    def _failed(message: str, authority: ProducerAuthorityRef | None = None
                ) -> SemanticLegOutput:
        return SemanticLegOutput(
            M04Status.FAILED,
            authority or ProducerAuthorityRef(ProducerAuthorityKind.NOT_ENABLED),
            (), (Diagnostic("M04_RESEARCH_CLAIMS_ASSET_INVALID", message),))

    def _load(self, leg: str, trade_date: date, prep: JiuyanPrepRecord,
              directory_view: DirectorySnapshotView | None) -> SemanticLegOutput:
        ref = self._assets.get((trade_date, leg))
        if ref is None or not Path(ref.path).is_file():
            return SemanticLegOutput(
                M04Status.NOT_EVALUABLE,
                ProducerAuthorityRef(ProducerAuthorityKind.NOT_ENABLED), (),
                (Diagnostic("M04_RESEARCH_CLAIMS_ASSET_MISSING",
                            f"no fixed research claims asset for {trade_date} {leg}; "
                            "formal S-leg NOT_ENABLED (OPEN-M04-06/07, GOLD_PENDING)"),))
        raw = Path(ref.path).read_bytes()
        if not _SHA256.fullmatch(ref.sha256) \
                or hashlib.sha256(raw).hexdigest() != ref.sha256:
            return self._failed("claims file SHA-256 does not match its pinned ref")
        try:
            doc = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            return self._failed(f"claims file is not UTF-8 JSON: {type(exc).__name__}")
        if not isinstance(doc, dict) or set(doc) != _CLAIMS_KEYS:
            return self._failed("claims file key set does not match the fixed schema")
        authority = None
        if isinstance(doc["authority_id"], str) and doc["authority_id"].strip() \
                and isinstance(doc["authority_version"], str) \
                and doc["authority_version"].strip():
            authority = ProducerAuthorityRef(
                ProducerAuthorityKind.RESEARCH_AGENT, doc["authority_id"],
                doc["authority_version"])
        if authority is None:
            return self._failed("research authority_id/authority_version must be non-empty")
        bindings = (
            doc["schema"] == RESEARCH_CLAIMS_SCHEMA
            and doc["trade_date"] == trade_date.isoformat() and doc["leg"] == leg
            and prep.batch_id is not None and doc["batch_id"] == prep.batch_id
            and prep.source_sha256 is not None
            and doc["source_sha256"] == prep.source_sha256
            and directory_view is not None
            and doc["directory_scope_version"] == derive_scope_version(directory_view)
            and (doc["ch4_design_sha256"], doc["mapping_draft_sha256"],
                 doc["mapping_config_sha256"]) == self._rule_shas)
        if not bindings:
            return self._failed("claims bindings (schema/date/leg/batch/SHA/scope/"
                                "rule SHAs) do not match this run", authority)
        if doc["status"] not in ("COMPLETE", "PARTIAL", "UNKNOWN", "NOT_EVALUABLE") \
                or not isinstance(doc["claims"], list) \
                or not isinstance(doc["diagnostics"], list):
            return self._failed("claims status/claims/diagnostics shape invalid", authority)

        read = self._m01.read_jiuyan_batch(
            trade_date=trade_date, batch_id=prep.batch_id, purpose=self._purpose)
        if len(read.rows) != 1 or any(
                d.code == "CONFLICT_DECLARED_COUNTS" for d in read.diagnostics):
            return self._failed("explicit Jiuyan batch re-read missing or "
                                "CONFLICT_DECLARED_COUNTS", authority)
        batch = read.rows[0]
        if (batch.batch_id, batch.trade_date, batch.status, batch.source_sha256) != (
                prep.batch_id, trade_date, "committed", prep.source_sha256) \
                or batch.declared_group_count != len(batch.groups) \
                or batch.declared_member_count != len(batch.members) \
                or (prep.group_count, prep.member_count) != (
                    batch.declared_group_count, batch.declared_member_count):
            return self._failed("batch header SHA/counts/committed/date do not "
                                "match prep and raw rows", authority)
        members = {(m.group_index, m.member_index): m for m in batch.members}
        groups = {g.group_index for g in batch.groups}

        claims: list[SemanticClaimCandidate] = []
        seen: set[str] = set()
        for item in doc["claims"]:
            if not isinstance(item, dict) or set(item) != _CLAIM_KEYS \
                    or not isinstance(item["span"], dict) \
                    or set(item["span"]) != {"start_offset", "end_offset", "quoted_text"}:
                return self._failed("claim key set does not match the fixed schema", authority)
            try:
                state = AttributionState(item["attribution_state"])
            except ValueError:
                return self._failed(f"unknown attribution_state {item['attribution_state']!r}",
                                    authority)
            if state is AttributionState.ATTRIBUTED:
                return self._failed("RESEARCH_AGENT asset contains ATTRIBUTED; "
                                    "formal S-leg NOT_ENABLED", authority)
            member = members.get((item["group_index"], item["member_index"]))
            if member is None or item["group_index"] not in groups:
                return self._failed("claim group/member not in the explicit batch", authority)
            code = (member.stock_code or "").strip()
            stock_id = (f"{code}.{member.exchange_prefix.strip().upper()}"
                        if code and member.exchange_prefix else code or None)
            if item["stock_id"] != stock_id:
                return self._failed("claim stock_id does not match the raw member", authority)
            span, expound = item["span"], member.expound or ""
            start, end = span["start_offset"], span["end_offset"]
            if type(start) is not int or type(end) is not int \
                    or not isinstance(span["quoted_text"], str) \
                    or not (0 <= start < end <= len(expound)) \
                    or expound[start:end] != span["quoted_text"]:
                return self._failed("claim span is not an exact expound character slice",
                                    authority)
            if not isinstance(item["claim_id"], str) or not item["claim_id"].strip() \
                    or item["claim_id"] in seen \
                    or not isinstance(item["claim_text"], str) \
                    or (state is AttributionState.UNIQUE_CANDIDATE
                        and not (isinstance(item["candidate_l1_root_id"], str)
                                 and item["candidate_l1_root_id"].strip())):
                return self._failed("claim identity/text/candidate root invalid", authority)
            seen.add(item["claim_id"])
            claims.append(SemanticClaimCandidate(
                claim_id=item["claim_id"], group_index=item["group_index"],
                member_index=item["member_index"], stock_id=item["stock_id"],
                claim_text=item["claim_text"],
                span_ref=SpanReference(item["claim_id"], start, end, span["quoted_text"]),
                attribution_state=state,
                candidate_l1_root_id=item["candidate_l1_root_id"],
                reason_code=item["reason_code"]))
        diagnostics = []
        for item in doc["diagnostics"]:
            if not isinstance(item, dict) or set(item) != {"code", "message"} \
                    or not all(isinstance(item[k], str) and item[k].strip()
                               for k in item):
                return self._failed("claims diagnostic shape invalid", authority)
            diagnostics.append(Diagnostic(item["code"], item["message"]))
        return SemanticLegOutput(M04Status(doc["status"]), authority,
                                 tuple(claims), tuple(diagnostics))


# ---------------------------------------------------------------------------
# Per-day / window production for the assembly root
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class M04DayResult:
    output: M04EvidenceRunOutput
    adapter: M12M04SaveAdapter
    context: ExecutionContext
    discovery_diagnostics: tuple[Diagnostic, ...] = ()

    @property
    def pinned_refs(self) -> Mapping[str, str | None]:
        return {r.artifact_kind: r.pinned_version_ref
                for r in self.output.handover_results}


def run_m04_day(*, service: Any, m01: Any, catalog: OfficialL1CatalogSnapshot,
                taxonomy: TaxonomyEdgesSnapshot,
                directory_view: DirectorySnapshotView, trade_date: date,
                jiuyan_batch_id: str | None, run_id: str, correlation_id: str,
                semantic_port: Any | None = None,
                cutoff_at: datetime = ANCHOR_CUTOFF_AT, purpose: str = PURPOSE,
                discovery_diagnostics: Sequence[Diagnostic] = ()) -> M04DayResult:
    """One true M04 day on the bound dual snapshot; cutoff is chain-wide.

    semantic_port=None and a claims port without that day's asset both
    leave the Jiuyan legs NOT_ENABLED/NOT_EVALUABLE, saved as such.
    """
    if catalog.content_identity != directory_view.catalog \
            or taxonomy.content_identity != directory_view.taxonomy:
        raise ValueError("snapshots do not match the bound directory_view")
    context = stage2_context("M04", run_id=run_id, correlation_id=correlation_id,
                             trade_date=trade_date, cutoff_at=cutoff_at,
                             purpose=purpose)
    engine_context = shadow_context(
        "M04", run_id=run_id, correlation_id=correlation_id,
        trade_date=trade_date, cutoff_at=cutoff_at, purpose=purpose)
    adapter = M12M04SaveAdapter(service, context=context)
    request = M04EvidenceRunRequest(
        trade_date=trade_date, cutoff_at=cutoff_at, run_id=run_id,
        purpose=purpose, jiuyan_batch_id=jiuyan_batch_id,
        directory_view=directory_view, strict_pit=False,
        contract_version=CONTRACT_VERSION_FROZEN)
    output = run_m04_evidence(
        request, m01=M01PostgresM04Bridge(m01), catalog_snapshot=catalog,
        taxonomy_snapshot=taxonomy, semantic_port=semantic_port,
        handover_port=adapter, m12_context=engine_context)
    return M04DayResult(output, adapter, context, tuple(discovery_diagnostics))


def run_m04_window(*, service: Any, m01: Any, catalog: OfficialL1CatalogSnapshot,
                   taxonomy: TaxonomyEdgesSnapshot,
                   directory_view: DirectorySnapshotView,
                   trade_dates: Sequence[date], run_id: str, correlation_id: str,
                   semantic_port: Any | None = None,
                   cutoff_at: datetime = ANCHOR_CUTOFF_AT,
                   purpose: str = PURPOSE
                   ) -> tuple[tuple[M04DayResult, ...],
                              Mapping[date, JiuyanCommittedBatchHeader | None]]:
    """Discover each day's committed batch, then produce every day.

    No window shrink and no skipped day: 0 batches (UNKNOWN) or many
    (BLOCKED) still run the day with no guessed batch id, the discovery
    diagnostics ride on the day result, and the Jiuyan artifacts save in
    their honest blocked shape.
    """
    headers: dict[date, JiuyanCommittedBatchHeader | None] = {}
    results = []
    for trade_date in trade_dates:
        found = m01.discover_jiuyan_committed_batch(
            trade_date=trade_date, purpose=purpose)
        header = found.rows[0] if found.quality == "OK" and len(found.rows) == 1 else None
        headers[trade_date] = header
        results.append(run_m04_day(
            service=service, m01=m01, catalog=catalog, taxonomy=taxonomy,
            directory_view=directory_view, trade_date=trade_date,
            jiuyan_batch_id=header.batch_id if header else None,
            run_id=run_id, correlation_id=correlation_id,
            semantic_port=semantic_port, cutoff_at=cutoff_at, purpose=purpose,
            discovery_diagnostics=cross_boundary(found.diagnostics)))
    return tuple(results), headers
