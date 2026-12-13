"""Pure M06 Industry Logic Evaluation engine (Frozen Design v0.1.1, Contract v0.1, RC-05).

Implements C1-C6 strict M/S separation plus DEV-M06-01 & DEV-M06-02:
- C1: Request validation, 3-source legal scope admission, CURRENT_READ/aware enforcement,
      forbidden market-field / raw-data / authority-self-declaration interception
- C2: M04 3-track pinned read contract enforcement, 216-state window aggregation (Proof B),
      confirmed vs isolated candidate/rejected hard separation
- C3: M-leg deterministic fact timeline & Root-level fact grouping (OPEN-M06-09 & DEV-M06-02:
      VERIFIED_L1_ROOT_ONLY, multi_source_corroborated=False, single_source_only=True,
      corroboration_status=UNKNOWN, zero polarity judgments in M-leg timeline)
- C4: Trusted Composition Root S-leg assembly & signed/expiring verifier authentication
      (DEV-M06-01), zero-confirmed-evidence deterministic early return, controlled S-leg port
- C5: 48-cell triplet closed check, WEAK unique triplet invariant, TRUE supporting-evidence
      guard, FALSE sufficient counter-evidence guard, unfrozen logic_type=="UNKNOWN" gate,
      confirmed-pool closure & polarity consistency check, zero silent correction
- C6: M06-DIGEST-v1 canonical SHA-256 & evaluation_version derivation, append-only M12 RW
      handover (9-cell Proof D, F10 write-failure non-swallowing), M06DigestVerifier,
      M08 M06LogicResultView projection, and 16-cell isolated batch aggregation

Zero SQL, zero direct DB connections, zero market fields, zero raw JYHF/Jiuyan re-reads,
zero Root re-resolution, zero Claim/Span re-extraction, zero fallback/mock/stub logic.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
import hashlib
import hmac
import json
import re
import secrets
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Diagnostic, DirectorySnapshotView
from core.contracts.m04 import (
    ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND,
    READONLY_EXECUTION_MODES,
    ArtifactSaveRequest,
    AssetCategory,
    AttributionState,
    AuthorityClass,
    CallerKind,
    EvidenceQueueType,
    EvidenceRef,
    ExecutionContext,
    ExecutionMode,
    FieldStatus,
    JiuyanClaimEvidenceRecord,
    JiuyanEventEvidenceArtifact,
    JiuyanIndustryLogicEvidenceArtifact,
    JiuyanRejectedAttributionRecord,
    JyhfEventEvidenceArtifact,
    JyhfEventEvidenceRecord,
    M12DigestVerifierProtocol,
    OperationChannel,
    PayloadIntegrityCheckResult,
    RootMapEntry,
    SnapshotDomain,
    TripartiteTimestamps,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from core.contracts.m05 import (
    ArtifactStatus,
    CandidateCluster,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    IdentityClassification,
    PublishEligibility,
    SaveStatus,
)
from core.contracts.m06 import (
    DIGEST_SCHEMA_VERSION,
    EVENT_GROUPING_BASIS_ROOT_ONLY,
    FORBIDDEN_AUTHORITY_SELF_DECL_KEYS,
    FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    FORBIDDEN_MARKET_KEYS,
    FORBIDDEN_MARKET_OR_RAW_KEYS,
    FORBIDDEN_RAW_DATA_KEYS,
    LEGAL_TRIPLETS,
    LOGIC_TYPE_ENUM_FROZEN,
    LOGIC_TYPE_UNFROZEN_SLOT_VALUE,
    M04_TRACK_KEY_SLUGS,
    M06_ARTIFACT_KIND,
    M06_M_LEG_RULE_VERSION,
    M06_OPEN_ITEMS,
    M06_PRODUCER_MODULE,
    READ_SEMANTICS_PHASE1A,
    READ_SEMANTICS_PIT_REJECTED,
    ConfirmedEvidenceRef,
    ConflictAndCandidateAudit,
    ControlledM06Evaluator,
    CounterEvidenceSufficiency,
    CrossDayEventGroup,
    CrossDayLogicTimeline,
    DailyM04PinnedRefs,
    EvaluationWindow,
    EvidenceCoverageAudit,
    EvidencePolarity,
    EvidencePolarityAssessment,
    HandoverEdgeRecord,
    IndustryLogicBatchEvalRequest,
    IndustryLogicBatchEvalRunOutput,
    IndustryLogicEvalRequest,
    IndustryLogicEvalRunOutput,
    IndustryLogicEvaluationResult,
    IsolatedAuditEvidenceRef,
    LegalResearchScopeRef,
    LineClassification,
    LiveMainlineScopeReadResult,
    LiveMainlineScopeRecord,
    LogicLevel,
    LogicState,
    M04EvidenceTrack,
    M06HandoverReceipt,
    M06LogicResultView,
    M06M12HandoverPort,
    M06SemanticEvalPort,
    M06SlegAuthorityVerificationPort,
    M06UpstreamReadPort,
    PinnedM04TrackReadResult,
    PinnedM05CandidateReadResult,
    PinnedReadStatus,
    QualitativeBeliefOutput,
    RejectionInfo,
    RejectionStage,
    RootMatchRole,
    ScopeSourceType,
    SlegAuthorityKind,
    SlegAuthorityVerificationResult,
    SlegAuthorizationVerificationStatus,
    SlegEvaluationInput,
    SlegProducerAuthorityMeta,
    SlegSemanticDraft,
    StageStatusAudit,
    TimelineEventEntry,
    TrackCoverageSummary,
    TrustedSlegAuthorityBinding,
    TrustedSlegVerifierIdentity,
    VerifiedSlegAuthorityGrant,
    WorkshopL1ProofReadResult,
)


# ---------------------------------------------------------------------------
# Strict 6-State Total Order & Canonical Helpers (Contract §3.3 & §5.1)
# ---------------------------------------------------------------------------

STATUS_SEVERITY: Mapping[ArtifactStatus, int] = {
    ArtifactStatus.COMPLETE: 1,
    ArtifactStatus.PARTIAL: 2,
    ArtifactStatus.NOT_EVALUABLE: 3,
    ArtifactStatus.UNKNOWN: 4,
    ArtifactStatus.BLOCKED: 5,
    ArtifactStatus.FAILED: 6,
}

CANONICAL_TRACK_ORDER: tuple[M04EvidenceTrack, ...] = (
    M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE,
    M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE,
    M04EvidenceTrack.JYHF_EVENT_EVIDENCE,
)

_TRACK_ARTIFACT_TYPES: Mapping[M04EvidenceTrack, type] = {
    M04EvidenceTrack.JYHF_EVENT_EVIDENCE: JyhfEventEvidenceArtifact,
    M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE: JiuyanEventEvidenceArtifact,
    M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE: JiuyanIndustryLogicEvidenceArtifact,
}

_MARKET_TOKEN_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_])("
    + "|".join(re.escape(k) for k in sorted(FORBIDDEN_MARKET_OR_RAW_KEYS))
    + r")(?![A-Za-z0-9_])",
    re.IGNORECASE,
)


def max_artifact_status(*statuses: ArtifactStatus) -> ArtifactStatus:
    """Return unique supremum in 6-state total order: FAILED > BLOCKED > UNKNOWN > NOT_EVALUABLE > PARTIAL > COMPLETE."""

    if not statuses:
        return ArtifactStatus.COMPLETE
    return max(statuses, key=lambda s: STATUS_SEVERITY[s])


def _normalize_artifact_status(value: object) -> ArtifactStatus | None:
    if isinstance(value, ArtifactStatus):
        return value
    val = getattr(value, "value", value)
    if isinstance(val, str):
        try:
            return ArtifactStatus(val)
        except ValueError:
            return None
    return None


def _normalize_pinned_read_status(value: object) -> PinnedReadStatus | None:
    if isinstance(value, PinnedReadStatus):
        return value
    return None


def _normalize_save_status(value: object) -> SaveStatus | None:
    if isinstance(value, SaveStatus):
        return value
    val = getattr(value, "value", value)
    if isinstance(val, str):
        try:
            return SaveStatus(val)
        except ValueError:
            return None
    return None


def _normalize_publish_eligibility(value: object) -> PublishEligibility | None:
    if isinstance(value, PublishEligibility):
        return value
    val = getattr(value, "value", value)
    if isinstance(val, str):
        try:
            return PublishEligibility(val)
        except ValueError:
            return None
    return None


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


def is_non_blank_str(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def is_forbidden_implicit_version(token: object) -> bool:
    if not isinstance(token, str):
        return True
    stripped = token.strip()
    if stripped == "":
        return True
    return stripped.lower() in FORBIDDEN_IMPLICIT_VERSION_TOKENS


def _canonical_json(obj: Any) -> str:
    return json.dumps(
        obj,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _diagnostic_sort_key(d: Diagnostic) -> tuple[str, str, str, str]:
    key_str = _canonical_json(list(d.key)) if d.key is not None else ""
    return (d.code, d.field or "", key_str, d.message)


def _dedup_sort_diagnostics(
    diagnostics: Sequence[Diagnostic],
) -> tuple[Diagnostic, ...]:
    seen: set[tuple[str, str, str, str]] = set()
    unique: list[Diagnostic] = []
    for d in diagnostics:
        sk = _diagnostic_sort_key(d)
        if sk not in seen:
            seen.add(sk)
            unique.append(d)
    unique.sort(key=_diagnostic_sort_key)
    return tuple(unique)


def _serialize_diagnostic(d: Diagnostic) -> dict[str, Any]:
    return {
        "code": d.code,
        "field": d.field,
        "key": list(d.key) if d.key is not None else None,
        "message": d.message,
    }


# ---------------------------------------------------------------------------
# DEV-M06-01: Trusted Composition Root & Signed/Expiring Verifier Registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TrustedSlegVerifierRegistration:
    """Signed, time-bounded verifier registration issued exclusively by a TrustedM06CompositionRoot.

    Satisfies Contract §2.2/§3.1(4) AND DEV-M06-01:
    - Issued by an explicit trusted issuer
    - Binds exact verifier object identity and class (defeating caller-crafted Protocol shams)
    - Carries issued_at / expires_at validity window (checked against request cutoff_at)
    - Authenticated via HMAC-SHA256 signature with composition-root secret key
    """

    issuer_id: str
    verifier_identity: TrustedSlegVerifierIdentity
    verifier_cls_qualname: str
    verifier_object_id: int
    issued_at: datetime
    expires_at: datetime
    signature: str


@dataclass(frozen=True)
class _SealedSlegAssembly:
    """Private cryptographic seal binding a composition-root-verified TrustedSlegAuthorityBinding."""

    binding: TrustedSlegAuthorityBinding
    registration: TrustedSlegVerifierRegistration
    composition_root_id: str
    assembly_signature: str


class TrustedM06CompositionRoot:
    """Sole trusted composition root authorized to assemble S-leg-enabled ControlledM06Evaluator.

    Enforces DEV-M06-01:
    1. Only registered, authorized assembler principals with M06 S-leg injection privilege may bind S-leg.
    2. Verifiers must be registered and cryptographically signed by a trusted issuer with a valid
       time window (issued_at <= cutoff_at <= expires_at).
    3. Exact verifier instance identity (`verifier is reg_instance`) and class identity are verified;
       caller-crafted duck-typed Protocol verifiers echoing VERIFIED_APPROVED are unconditionally rejected.
    4. Public evaluate_industry_logic / evaluate_industry_logic_batch functions never accept grant/verifier.
    """

    def __init__(
        self,
        *,
        root_id: str,
        trusted_issuer_ids: frozenset[str],
        authorized_assembler_principal_ids: frozenset[str],
    ) -> None:
        if not is_non_blank_str(root_id):
            raise ValueError("root_id must be a non-blank string")
        self._root_id = root_id.strip()
        self._secret_key: bytes = secrets.token_bytes(32)
        self._trusted_issuer_ids: frozenset[str] = frozenset(
            i.strip() for i in trusted_issuer_ids if is_non_blank_str(i)
        )
        self._authorized_assembler_principal_ids: frozenset[str] = frozenset(
            p.strip() for p in authorized_assembler_principal_ids if is_non_blank_str(p)
        )
        # Map (verifier_impl_id, verifier_impl_version, attestation_ref) -> (instance, registration)
        self._registered_verifiers: dict[
            tuple[str, str, str],
            tuple[M06SlegAuthorityVerificationPort, TrustedSlegVerifierRegistration],
        ] = {}

    @property
    def root_id(self) -> str:
        return self._root_id

    def _sign_verifier_registration(
        self,
        *,
        issuer_id: str,
        identity: TrustedSlegVerifierIdentity,
        verifier_cls_qualname: str,
        verifier_object_id: int,
        issued_at: datetime,
        expires_at: datetime,
    ) -> str:
        payload = _canonical_json(
            {
                "attestation_ref": identity.attestation_ref,
                "expires_at_utc": to_utc_micro_iso(expires_at),
                "issued_at_utc": to_utc_micro_iso(issued_at),
                "issuer_id": issuer_id,
                "root_id": self._root_id,
                "verifier_cls_qualname": verifier_cls_qualname,
                "verifier_impl_id": identity.verifier_impl_id,
                "verifier_impl_version": identity.verifier_impl_version,
                "verifier_object_id": verifier_object_id,
            }
        )
        return hmac.new(
            self._secret_key, payload.encode("utf-8"), hashlib.sha256
        ).hexdigest()

    def _sign_assembly(
        self,
        *,
        principal_id: str,
        grant: VerifiedSlegAuthorityGrant,
        reg: TrustedSlegVerifierRegistration,
    ) -> str:
        payload = _canonical_json(
            {
                "authority_id": grant.authority_id,
                "authority_kind": grant.authority_kind.value,
                "authority_version": grant.authority_version,
                "owner_authorization_record_ref": grant.owner_authorization_record_ref,
                "principal_id": principal_id,
                "reg_signature": reg.signature,
                "root_id": self._root_id,
                "rule_version": grant.rule_version,
            }
        )
        return hmac.new(
            self._secret_key, payload.encode("utf-8"), hashlib.sha256
        ).hexdigest()

    def register_verifier(
        self,
        *,
        verifier: M06SlegAuthorityVerificationPort,
        issuer_id: str,
        issued_at: datetime,
        expires_at: datetime,
    ) -> TrustedSlegVerifierRegistration:
        """Issue a signed, time-bounded registration for an approved verifier implementation."""

        if not is_non_blank_str(issuer_id) or issuer_id.strip() not in self._trusted_issuer_ids:
            raise ValueError(f"untrusted verifier issuer: {issuer_id!r}")
        if not is_valid_aware_datetime(issued_at) or not is_valid_aware_datetime(expires_at):
            raise ValueError("issued_at and expires_at must be timezone-aware datetimes")
        if expires_at.astimezone(timezone.utc) <= issued_at.astimezone(timezone.utc):
            raise ValueError("expires_at must be strictly after issued_at")

        identity = verifier.verifier_identity
        if (
            not isinstance(identity, TrustedSlegVerifierIdentity)
            or not is_non_blank_str(identity.verifier_impl_id)
            or not is_non_blank_str(identity.verifier_impl_version)
            or not is_non_blank_str(identity.attestation_ref)
        ):
            raise ValueError("verifier must expose a valid non-blank TrustedSlegVerifierIdentity")

        cls_qual = f"{type(verifier).__module__}.{type(verifier).__qualname__}"
        obj_id = id(verifier)
        sig = self._sign_verifier_registration(
            issuer_id=issuer_id.strip(),
            identity=identity,
            verifier_cls_qualname=cls_qual,
            verifier_object_id=obj_id,
            issued_at=issued_at,
            expires_at=expires_at,
        )
        reg = TrustedSlegVerifierRegistration(
            issuer_id=issuer_id.strip(),
            verifier_identity=identity,
            verifier_cls_qualname=cls_qual,
            verifier_object_id=obj_id,
            issued_at=issued_at,
            expires_at=expires_at,
            signature=sig,
        )
        key = (
            identity.verifier_impl_id,
            identity.verifier_impl_version,
            identity.attestation_ref,
        )
        self._registered_verifiers[key] = (verifier, reg)
        return reg

    def _is_authorized_assembler_principal(
        self, principal: VerifiedCallerPrincipal | None
    ) -> bool:
        if not isinstance(principal, VerifiedCallerPrincipal):
            return False
        if not is_non_blank_str(principal.principal_id):
            return False
        if principal.principal_id.strip() not in self._authorized_assembler_principal_ids:
            return False
        if principal.caller_kind is not CallerKind.CORE_PRODUCER:
            return False
        if principal.execution_mode_bound is not ExecutionMode.PRODUCTION_LOCAL:
            return False
        if M06_PRODUCER_MODULE not in principal.allowed_producer_modules:
            return False
        allowed_kinds = principal.allowed_artifact_kinds_by_module.get(
            M06_PRODUCER_MODULE, frozenset()
        )
        if M06_ARTIFACT_KIND not in allowed_kinds:
            return False
        return True

    def verify_sealed_assembly(
        self,
        sealed: _SealedSlegAssembly | None,
        *,
        cutoff_at: datetime,
    ) -> tuple[bool, str | None]:
        """Runtime cryptographic, principal, identity, and validity-window check (DEV-M06-01)."""

        if not isinstance(sealed, _SealedSlegAssembly):
            return (False, "missing composition-root sealed S-leg assembly")
        if sealed.composition_root_id != self._root_id:
            return (False, "assembly composition_root_id mismatch")

        binding = sealed.binding
        reg = sealed.registration

        # 1. Verify assembler principal authorization
        if not self._is_authorized_assembler_principal(binding.assembler_principal):
            return (False, "assembler_principal lacks S-leg authority injection privilege")

        # 2. Verify trusted issuer
        if reg.issuer_id not in self._trusted_issuer_ids:
            return (False, f"verifier issuer {reg.issuer_id!r} is not trusted")

        # 3. Verify verifier is in composition root registry by EXACT instance & class
        ident = binding.registered_verifier_identity
        key = (ident.verifier_impl_id, ident.verifier_impl_version, ident.attestation_ref)
        registered = self._registered_verifiers.get(key)
        if registered is None:
            return (False, "verifier identity not registered in trusted composition root")
        reg_instance, reg_record = registered
        if binding.verifier is not reg_instance:
            return (False, "verifier object identity does not match registered trusted instance")
        if type(binding.verifier) is not type(reg_instance):
            return (False, "verifier class does not match registered trusted class")
        try:
            actual_ident = binding.verifier.verifier_identity
        except Exception:
            return (False, "failed reading verifier_identity from verifier")
        if actual_ident != ident or reg.verifier_identity != ident or reg_record != reg:
            return (False, "verifier_identity does not match registered attestation record")

        # 4. Verify registration HMAC signature (tamper-proof)
        expected_reg_sig = self._sign_verifier_registration(
            issuer_id=reg.issuer_id,
            identity=reg.verifier_identity,
            verifier_cls_qualname=reg.verifier_cls_qualname,
            verifier_object_id=reg.verifier_object_id,
            issued_at=reg.issued_at,
            expires_at=reg.expires_at,
        )
        if not hmac.compare_digest(reg.signature, expected_reg_sig):
            return (False, "verifier registration signature verification failed")

        # 5. Verify validity window against request cutoff_at (reject expired or not-yet-valid)
        if (
            not is_valid_aware_datetime(reg.issued_at)
            or not is_valid_aware_datetime(reg.expires_at)
            or not is_valid_aware_datetime(cutoff_at)
        ):
            return (False, "verifier validity window or cutoff_at is not timezone-aware")
        cutoff_utc = cutoff_at.astimezone(timezone.utc)
        if cutoff_utc < reg.issued_at.astimezone(timezone.utc):
            return (False, "verifier registration is not yet valid at cutoff_at")
        if cutoff_utc > reg.expires_at.astimezone(timezone.utc):
            return (False, "verifier registration has expired at cutoff_at")

        # 6. Verify assembly HMAC signature (binds principal + grant + verifier registration)
        expected_asm_sig = self._sign_assembly(
            principal_id=binding.assembler_principal.principal_id,
            grant=binding.grant,
            reg=reg,
        )
        if not hmac.compare_digest(sealed.assembly_signature, expected_asm_sig):
            return (False, "sealed S-leg assembly signature verification failed")

        return (True, None)

    def assemble_evaluator(
        self,
        *,
        upstream_port: M06UpstreamReadPort,
        semantic_port: M06SemanticEvalPort | None = None,
        handover_port: M06M12HandoverPort | None = None,
        authority_binding: TrustedSlegAuthorityBinding | None = None,
    ) -> "ControlledM06EvaluatorImpl":
        """Assemble ControlledM06Evaluator; invalid/unregistered bindings fail-closed at evaluation time."""

        if authority_binding is None:
            return ControlledM06EvaluatorImpl(
                upstream_port=upstream_port,
                semantic_port=semantic_port,
                handover_port=handover_port,
                _composition_root=self,
                _sealed_assembly=None,
                _assembly_untrusted_reason=None,
            )

        # Validate principal and verifier registration immediately; never seal an untrusted binding!
        if not self._is_authorized_assembler_principal(authority_binding.assembler_principal):
            return ControlledM06EvaluatorImpl(
                upstream_port=upstream_port,
                semantic_port=semantic_port,
                handover_port=handover_port,
                _composition_root=self,
                _sealed_assembly=None,
                _assembly_untrusted_reason=(
                    "assembler_principal missing or lacks S-leg authority injection privilege"
                ),
            )

        ident = authority_binding.registered_verifier_identity
        if (
            not isinstance(ident, TrustedSlegVerifierIdentity)
            or not is_non_blank_str(ident.verifier_impl_id)
            or not is_non_blank_str(ident.verifier_impl_version)
            or not is_non_blank_str(ident.attestation_ref)
        ):
            return ControlledM06EvaluatorImpl(
                upstream_port=upstream_port,
                semantic_port=semantic_port,
                handover_port=handover_port,
                _composition_root=self,
                _sealed_assembly=None,
                _assembly_untrusted_reason="invalid registered_verifier_identity",
            )

        key = (ident.verifier_impl_id, ident.verifier_impl_version, ident.attestation_ref)
        registered = self._registered_verifiers.get(key)
        if registered is None:
            return ControlledM06EvaluatorImpl(
                upstream_port=upstream_port,
                semantic_port=semantic_port,
                handover_port=handover_port,
                _composition_root=self,
                _sealed_assembly=None,
                _assembly_untrusted_reason=(
                    "verifier is not registered in trusted composition root "
                    "(self-made Protocol verifier rejected)"
                ),
            )
        reg_instance, reg_record = registered
        if authority_binding.verifier is not reg_instance:
            return ControlledM06EvaluatorImpl(
                upstream_port=upstream_port,
                semantic_port=semantic_port,
                handover_port=handover_port,
                _composition_root=self,
                _sealed_assembly=None,
                _assembly_untrusted_reason=(
                    "verifier instance does not match registered trusted verifier "
                    "(self-made Protocol verifier rejected)"
                ),
            )

        asm_sig = self._sign_assembly(
            principal_id=authority_binding.assembler_principal.principal_id,
            grant=authority_binding.grant,
            reg=reg_record,
        )
        sealed = _SealedSlegAssembly(
            binding=authority_binding,
            registration=reg_record,
            composition_root_id=self._root_id,
            assembly_signature=asm_sig,
        )
        return ControlledM06EvaluatorImpl(
            upstream_port=upstream_port,
            semantic_port=semantic_port,
            handover_port=handover_port,
            _composition_root=self,
            _sealed_assembly=sealed,
            _assembly_untrusted_reason=None,
        )


# ---------------------------------------------------------------------------
# Deterministic Version & M06-DIGEST-v1 Computation (Contract §5.1)
# ---------------------------------------------------------------------------


def build_evaluation_version_seed(
    *,
    contract_version: str,
    cutoff_at: datetime,
    evaluation_window: EvaluationWindow,
    m04_pinned_refs: Sequence[str],
    m_leg_rule_version: str,
    member_root_ids: Sequence[str],
    representative_root_id: str,
    verified_authority: VerifiedSlegAuthorityGrant | None,
    scope_source_type: ScopeSourceType,
    scope_version: str,
    trade_date: date,
) -> dict[str, Any]:
    """Build exact 11-key deterministic version_seed per Contract §5.1(2)."""

    if (
        verified_authority is not None
        and verified_authority.authority_kind is not SlegAuthorityKind.NOT_ENABLED
        and verified_authority.verification_status
        is SlegAuthorizationVerificationStatus.VERIFIED_APPROVED
    ):
        s_leg_authority_dict = {
            "authority_id": verified_authority.authority_id,
            "authority_kind": verified_authority.authority_kind.value,
            "authority_version": verified_authority.authority_version,
            "owner_authorization_record_ref": verified_authority.owner_authorization_record_ref,
            "rule_version": verified_authority.rule_version,
        }
    else:
        s_leg_authority_dict = {
            "authority_id": None,
            "authority_kind": SlegAuthorityKind.NOT_ENABLED.value,
            "authority_version": None,
            "owner_authorization_record_ref": None,
            "rule_version": None,
        }

    return {
        "contract_version": contract_version,
        "cutoff_at_utc": to_utc_micro_iso(cutoff_at),
        "evaluation_window": [d.isoformat() for d in sorted(evaluation_window.trading_dates)],
        "m04_pinned_refs": sorted(set(m04_pinned_refs)),
        "m_leg_rule_version": m_leg_rule_version,
        "member_root_ids": sorted(set(member_root_ids)),
        "representative_root_id": representative_root_id,
        "s_leg_authority": s_leg_authority_dict,
        "scope_source_type": scope_source_type.value,
        "scope_version": scope_version,
        "trade_date": trade_date.isoformat(),
    }


def derive_evaluation_version(
    *,
    explicit_evaluation_version: str | None,
    contract_version: str,
    cutoff_at: datetime,
    evaluation_window: EvaluationWindow,
    m04_pinned_refs: Sequence[str],
    m_leg_rule_version: str,
    member_root_ids: Sequence[str],
    representative_root_id: str,
    verified_authority: VerifiedSlegAuthorityGrant | None,
    scope_source_type: ScopeSourceType,
    scope_version: str,
    trade_date: date,
) -> str:
    """Derive deterministic evaluation_version (M12 natural_version_key) per Contract §5.1(2)."""

    if explicit_evaluation_version is not None:
        return explicit_evaluation_version
    seed = build_evaluation_version_seed(
        contract_version=contract_version,
        cutoff_at=cutoff_at,
        evaluation_window=evaluation_window,
        m04_pinned_refs=m04_pinned_refs,
        m_leg_rule_version=m_leg_rule_version,
        member_root_ids=member_root_ids,
        representative_root_id=representative_root_id,
        verified_authority=verified_authority,
        scope_source_type=scope_source_type,
        scope_version=scope_version,
        trade_date=trade_date,
    )
    ver_fp = hashlib.sha256(_canonical_json(seed).encode("utf-8")).hexdigest()[:16]
    return f"m06-{trade_date.strftime('%Y%m%d')}-root{representative_root_id}-{ver_fp}"


def build_digest_preimage(result: IndustryLogicEvaluationResult) -> dict[str, Any]:
    """Construct the exact 31-key canonical M06-DIGEST-v1 preimage (Contract §5.1(3)).

    Explicitly excludes content_digest, outer publish_eligibility, run_id, correlation_id,
    and outer handover/job fields.
    """

    confirmed_list = [
        {
            "batch_id": c.batch_id,
            "captured_at_status": c.captured_at_status.value,
            "captured_at_utc": c.captured_at_utc,
            "evidence_ref_id": c.evidence_ref_id,
            "imported_at_status": c.imported_at_status.value,
            "imported_at_utc": c.imported_at_utc,
            "m04_pinned_version_ref": c.m04_pinned_version_ref,
            "match_role": c.match_role.value,
            "source_record_id": c.source_record_id,
            "source_track": c.source_track.value,
            "source_visible_at_status": c.source_visible_at_status.value,
            "source_visible_at_utc": c.source_visible_at_utc,
            "span_end": c.span_end,
            "span_quoted_text": c.span_quoted_text,
            "span_start": c.span_start,
            "trade_date": c.trade_date.isoformat(),
            "verified_l1_root_id": c.verified_l1_root_id,
        }
        for c in sorted(result.confirmed_evidence_catalog, key=lambda x: x.evidence_ref_id)
    ]

    def _ser_isolated(ref: IsolatedAuditEvidenceRef) -> dict[str, Any]:
        return {
            "audit_ref_id": ref.audit_ref_id,
            "m04_pinned_version_ref": ref.m04_pinned_version_ref,
            "not_used_in_formal_judgment": ref.not_used_in_formal_judgment,
            "origin_pool": ref.origin_pool,
            "reason_code": ref.reason_code,
            "source_record_id": ref.source_record_id,
            "source_track": ref.source_track.value,
            "trade_date": ref.trade_date.isoformat(),
        }

    conflict_dict = {
        "conflict_summary": result.conflict_and_candidate_audit.conflict_summary,
        "has_pro_con_conflict": result.conflict_and_candidate_audit.has_pro_con_conflict,
        "isolated_candidate_refs": [
            _ser_isolated(r)
            for r in sorted(
                result.conflict_and_candidate_audit.isolated_candidate_refs,
                key=lambda x: x.audit_ref_id,
            )
        ],
        "isolated_from_confirmed_pool": result.conflict_and_candidate_audit.isolated_from_confirmed_pool,
        "isolated_rejected_refs": [
            _ser_isolated(r)
            for r in sorted(
                result.conflict_and_candidate_audit.isolated_rejected_refs,
                key=lambda x: x.audit_ref_id,
            )
        ],
    }

    coverage_dict: dict[str, Any] | None = None
    if result.evidence_coverage_audit is not None:
        cov = result.evidence_coverage_audit
        coverage_dict = {
            "has_captured_time_unknown": cov.has_captured_time_unknown,
            "has_non_blocking_gap": cov.has_non_blocking_gap,
            "has_source_visible_time_unknown": cov.has_source_visible_time_unknown,
            "member_root_hit_count": cov.member_root_hit_count,
            "representative_root_hit_count": cov.representative_root_hit_count,
            "track_summaries": [
                {
                    "confirmed_matched_count": ts.confirmed_matched_count,
                    "gap_dates": [d.isoformat() for d in sorted(ts.gap_dates)],
                    "isolated_candidate_count": ts.isolated_candidate_count,
                    "isolated_rejected_count": ts.isolated_rejected_count,
                    "source_track": ts.source_track.value,
                    "usable_days_count": ts.usable_days_count,
                    "window_track_status": ts.window_track_status.value,
                }
                for ts in sorted(cov.track_summaries, key=lambda x: x.source_track.value)
            ],
            "usable_track_count": cov.usable_track_count,
            "window_gap_dates": [d.isoformat() for d in sorted(cov.window_gap_dates)],
        }

    polarity_list = [
        {
            "evidence_ref_id": p.evidence_ref_id,
            "polarity": p.polarity.value,
        }
        for p in sorted(result.evidence_polarity_assessments, key=lambda x: x.evidence_ref_id)
    ]

    timeline_dict: dict[str, Any] | None = None
    if result.timeline is not None:
        tl = result.timeline
        timeline_dict = {
            "active_confirmed_days": tl.active_confirmed_days,
            "confirmed_evidence_empty": tl.confirmed_evidence_empty,
            "cross_day_event_groups": [
                {
                    "event_dates": [d.isoformat() for d in sorted(set(g.event_dates))],
                    "evidence_ref_ids": sorted(set(g.evidence_ref_ids)),
                    "group_id": g.group_id,
                    "grouping_basis": g.grouping_basis,
                    "grouping_key": g.grouping_key,
                    "multi_source_corroborated": g.multi_source_corroborated,
                    "single_source_only": g.single_source_only,
                    "verified_l1_root_ids": sorted(set(g.verified_l1_root_ids)),
                }
                for g in sorted(tl.cross_day_event_groups, key=lambda x: x.group_id)
            ],
            "first_confirmed_date": (
                tl.first_confirmed_date.isoformat() if tl.first_confirmed_date is not None else None
            ),
            "has_intraday_time_precision_gap": tl.has_intraday_time_precision_gap,
            "latest_confirmed_date": (
                tl.latest_confirmed_date.isoformat() if tl.latest_confirmed_date is not None else None
            ),
            "timeline_entries": [
                {
                    "evidence_ref_id": e.evidence_ref_id,
                    "intraday_order_known": e.intraday_order_known,
                    "match_role": e.match_role.value,
                    "source_track": e.source_track.value,
                    "trade_date": e.trade_date.isoformat(),
                    "verified_l1_root_id": e.verified_l1_root_id,
                }
                for e in sorted(
                    tl.timeline_entries,
                    key=lambda x: (x.trade_date, x.evidence_ref_id),
                )
            ],
            "timeline_ref": tl.timeline_ref,
            "window_end_date": tl.window_end_date.isoformat(),
            "window_gap_dates": [d.isoformat() for d in sorted(tl.window_gap_dates)],
            "window_start_date": tl.window_start_date.isoformat(),
        }

    sr = result.scope_ref
    scope_dict = {
        "l1_verification_refs": sorted(set(sr.l1_verification_refs)),
        "m05_candidate_set_version": sr.m05_candidate_set_version,
        "m05_identity_classification": (
            sr.m05_identity_classification.value
            if sr.m05_identity_classification is not None
            else None
        ),
        "m05_pinned_version_ref": sr.m05_pinned_version_ref,
        "m12_live_snapshot_version": sr.m12_live_snapshot_version,
        "mainline_id": sr.mainline_id,
        "member_root_ids": sorted(set(sr.member_root_ids)),
        "representative_root_id": sr.representative_root_id,
        "scope_source_type": sr.scope_source_type.value,
        "scope_version": sr.scope_version,
        "workshop_authorization_ref": sr.workshop_authorization_ref,
    }

    pa = result.s_leg_producer_authority
    pa_dict = {
        "authority_id": pa.authority_id,
        "authority_kind": pa.authority_kind.value,
        "authority_version": pa.authority_version,
        "calls_consumed": pa.calls_consumed,
        "owner_authorization_record_ref": pa.owner_authorization_record_ref,
    }

    qb = result.qualitative_belief
    qb_dict = {
        "belief_layer_qualitative_refs": sorted(set(qb.belief_layer_qualitative_refs)),
        "causality_summary": qb.causality_summary,
        "drivers_and_cohesion": qb.drivers_and_cohesion,
        "formal_belief_metric_frozen": qb.formal_belief_metric_frozen,
        "line_classification_rationale": qb.line_classification_rationale,
        "reasoning_summary": qb.reasoning_summary,
    }

    rj = result.rejection_info
    rj_dict = {
        "detail": rj.detail,
        "is_rejected": rj.is_rejected,
        "reason_codes": sorted(set(rj.reason_codes)),
        "stage": rj.stage.value,
    }

    st = result.stage_statuses
    st_dict = {
        "admission_status": st.admission_status.value,
        "evidence_timeline_status": st.evidence_timeline_status.value,
        "s_leg_status": st.s_leg_status.value,
        "validation_gate_status": st.validation_gate_status.value,
    }

    ew = result.evaluation_window
    ew_dict = {
        "end_date": ew.end_date.isoformat(),
        "start_date": ew.start_date.isoformat(),
        "trading_dates": [d.isoformat() for d in ew.trading_dates],
    }

    return {
        "artifact_kind": result.artifact_kind,
        "artifact_status": result.artifact_status.value,
        "confirmed_evidence_catalog": confirmed_list,
        "conflict_and_candidate_audit": conflict_dict,
        "contract_version": result.contract_version,
        "counter_evidence_refs": sorted(set(result.counter_evidence_refs)),
        "counter_evidence_sufficiency": (
            result.counter_evidence_sufficiency.value
            if result.counter_evidence_sufficiency is not None
            else None
        ),
        "counter_evidence_sufficiency_rationale": result.counter_evidence_sufficiency_rationale,
        "cutoff_at": to_utc_micro_iso(result.cutoff_at),
        "diagnostics": [_serialize_diagnostic(d) for d in _dedup_sort_diagnostics(result.diagnostics)],
        "digest_publish_eligibility": result.digest_publish_eligibility.value,
        "digest_schema_version": result.digest_schema_version,
        "evaluation_version": result.evaluation_version,
        "evaluation_window": ew_dict,
        "evidence_coverage_audit": coverage_dict,
        "evidence_polarity_assessments": polarity_list,
        "line_classification": (
            result.line_classification.value if result.line_classification is not None else None
        ),
        "logic_level": result.logic_level.value if result.logic_level is not None else None,
        "logic_state": result.logic_state.value if result.logic_state is not None else None,
        "logic_type": result.logic_type,
        "m04_pinned_refs": sorted(set(result.m04_pinned_refs)),
        "m_leg_rule_version": result.m_leg_rule_version,
        "qualitative_belief": qb_dict,
        "read_semantics": result.read_semantics,
        "rejection_info": rj_dict,
        "s_leg_producer_authority": pa_dict,
        "scope_ref": scope_dict,
        "stage_statuses": st_dict,
        "supporting_evidence_refs": sorted(set(result.supporting_evidence_refs)),
        "timeline": timeline_dict,
        "trade_date": result.trade_date.isoformat(),
    }


def serialize_digest_preimage(result: IndustryLogicEvaluationResult) -> str:
    """Return canonical UTF-8 JSON string of the exact 31-key M06-DIGEST-v1 preimage."""

    return _canonical_json(build_digest_preimage(result))


def compute_content_digest(result: IndustryLogicEvaluationResult) -> str:
    """Compute M06-DIGEST-v1 SHA-256 (64 lowercase hex chars)."""

    return hashlib.sha256(serialize_digest_preimage(result).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Pure Validation Helpers: C1 Payload Scan, 216-State Aggregation, 48-Cell Gate
# ---------------------------------------------------------------------------


def _scan_extra_attributes_for_forbidden_keys(
    extra: Mapping[str, object] | None,
) -> list[Diagnostic]:
    if extra is None:
        return []
    diags: list[Diagnostic] = []

    def _walk(obj: object, path: str) -> None:
        if isinstance(obj, Mapping):
            for raw_k, v in obj.items():
                k_str = str(raw_k).strip()
                k_low = k_str.lower()
                child_path = f"{path}.{k_str}" if path else k_str
                if k_low in FORBIDDEN_MARKET_KEYS:
                    diags.append(
                        Diagnostic(
                            code="M06_FORBIDDEN_MARKET_FIELD",
                            field=child_path,
                            key=(k_str,),
                            message=f"forbidden market field injected in request: {k_str!r}",
                        )
                    )
                elif k_low in FORBIDDEN_RAW_DATA_KEYS:
                    diags.append(
                        Diagnostic(
                            code="M06_FORBIDDEN_RAW_DATA",
                            field=child_path,
                            key=(k_str,),
                            message=f"forbidden raw unmapped source data injected in request: {k_str!r}",
                        )
                    )
                elif k_low in FORBIDDEN_AUTHORITY_SELF_DECL_KEYS:
                    diags.append(
                        Diagnostic(
                            code="M06_INVALID_REQUEST_CONTEXT",
                            field=child_path,
                            key=(k_str,),
                            message=(
                                f"S-leg authority self-declaration key forbidden in request: {k_str!r} "
                                "(DEV-M06-01)"
                            ),
                        )
                    )
                _walk(v, child_path)
        elif isinstance(obj, (list, tuple, set, frozenset)):
            for idx, item in enumerate(obj):
                _walk(item, f"{path}[{idx}]")

    _walk(extra, "extra_attributes")
    return diags


def _collect_all_m04_pinned_refs(
    refs_by_date: Sequence[DailyM04PinnedRefs],
) -> tuple[str, ...]:
    collected: set[str] = set()
    for daily in refs_by_date:
        for token in (
            daily.jyhf_event_ref,
            daily.jiuyan_event_ref,
            daily.jiuyan_industry_logic_ref,
        ):
            if isinstance(token, str) and token.strip() != "":
                collected.add(token)
    return tuple(sorted(collected))


def aggregate_m04_three_track_statuses(
    track_statuses: tuple[ArtifactStatus, ArtifactStatus, ArtifactStatus],
    *,
    has_intraday_time_precision_gap: bool = False,
) -> tuple[ArtifactStatus, int, str | None]:
    """216-state exhaustive aggregation of 3 M04 window track statuses (Contract §3.3 Proof B).

    Returns (evidence_bundle_status, usable_track_count, diagnostic_code_or_None).
    """

    usable = sum(
        1 for st in track_statuses if st in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
    )
    if usable == 0:
        sup = max_artifact_status(*track_statuses)
        if sup is ArtifactStatus.FAILED:
            return (ArtifactStatus.FAILED, 0, "M06_M04_ALL_TRACKS_FAILED")
        if sup is ArtifactStatus.BLOCKED:
            return (ArtifactStatus.BLOCKED, 0, "M06_M04_ALL_TRACKS_BLOCKED")
        if sup is ArtifactStatus.UNKNOWN:
            return (ArtifactStatus.UNKNOWN, 0, "M06_M04_ALL_TRACKS_UNKNOWN")
        return (ArtifactStatus.NOT_EVALUABLE, 0, "M06_M04_ALL_TRACKS_NOT_EVALUABLE")

    if all(st is ArtifactStatus.COMPLETE for st in track_statuses):
        if has_intraday_time_precision_gap:
            return (ArtifactStatus.PARTIAL, 3, None)
        return (ArtifactStatus.COMPLETE, 3, None)

    gap_code = "M06_M04_TRACK_GAP_PARTIAL" if usable < 3 else None
    return (ArtifactStatus.PARTIAL, usable, gap_code)


def validate_triplet_48_cells(
    logic_state: LogicState | None,
    logic_level: LogicLevel | None,
    line_classification: LineClassification | None,
) -> tuple[bool, str | None, str | None]:
    """Pure 48-cell Cartesian product closed invariant checker (Contract §3.3 Proof A).

    Returns (is_legal, error_code, error_message).
    """

    if (
        not isinstance(logic_state, LogicState)
        or not isinstance(logic_level, LogicLevel)
        or not isinstance(line_classification, LineClassification)
    ):
        return (
            False,
            "M06_ILLEGAL_TRIPLET_VIOLATION",
            "logic triplet contains None or non-enum member",
        )

    weak_level = logic_level is LogicLevel.WEAK
    weak_pair = (
        logic_state is LogicState.TRUE
        and line_classification is LineClassification.WEAK_LOGIC_CANDIDATE
    )
    if weak_level != weak_pair:
        return (
            False,
            "M06_WEAK_INVARIANT_VIOLATION",
            (
                f"WEAK unique triplet invariant violated: "
                f"({logic_state.value}, {logic_level.value}, {line_classification.value})"
            ),
        )

    if (logic_state, logic_level, line_classification) not in LEGAL_TRIPLETS:
        return (
            False,
            "M06_ILLEGAL_TRIPLET_VIOLATION",
            (
                f"illegal logic triplet in 48-cell space: "
                f"({logic_state.value}, {logic_level.value}, {line_classification.value})"
            ),
        )

    return (True, None, None)


def _check_draft_market_contamination(draft: SlegSemanticDraft) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    text_fields = (
        ("drivers_and_cohesion", draft.drivers_and_cohesion),
        ("causality_summary", draft.causality_summary),
        ("reasoning_summary", draft.reasoning_summary),
        ("line_classification_rationale", draft.line_classification_rationale),
        ("conflict_summary", draft.conflict_summary),
        ("counter_evidence_sufficiency_rationale", draft.counter_evidence_sufficiency_rationale),
    )
    for fname, val in text_fields:
        if isinstance(val, str) and val:
            m = _MARKET_TOKEN_PATTERN.search(val)
            if m is not None:
                diags.append(
                    Diagnostic(
                        code="M06_FORBIDDEN_MARKET_FIELD",
                        field=fname,
                        key=(m.group(1),),
                        message=f"S-leg draft contaminated with forbidden market/raw token {m.group(1)!r}",
                    )
                )
    for d in draft.diagnostics:
        if d.field and d.field.strip().lower() in FORBIDDEN_MARKET_OR_RAW_KEYS:
            diags.append(
                Diagnostic(
                    code="M06_FORBIDDEN_MARKET_FIELD",
                    field=d.field,
                    key=(d.field,),
                    message=f"S-leg diagnostic contaminated with forbidden field {d.field!r}",
                )
            )
    return diags


# 研究面（m06_research）复用同一市场污染守卫，禁复制第二套 token 表。
check_draft_market_contamination = _check_draft_market_contamination


# ---------------------------------------------------------------------------
# C1: Request & 3-Source Scope Admission (M-Leg)
# ---------------------------------------------------------------------------


def _build_rejected_result(
    *,
    request: IndustryLogicEvalRequest,
    artifact_status: ArtifactStatus,
    stage: RejectionStage,
    reason_codes: Sequence[str],
    detail: str,
    diagnostics: Sequence[Diagnostic],
    read_semantics: str,
    stage_statuses: StageStatusAudit,
    m04_pinned_refs: tuple[str, ...],
    confirmed_catalog: tuple[ConfirmedEvidenceRef, ...] = (),
    conflict_audit: ConflictAndCandidateAudit | None = None,
    timeline: CrossDayLogicTimeline | None = None,
    coverage_audit: EvidenceCoverageAudit | None = None,
    s_leg_meta: SlegProducerAuthorityMeta | None = None,
    verified_grant_for_version: VerifiedSlegAuthorityGrant | None = None,
) -> IndustryLogicEvaluationResult:
    safe_eval_ver = (
        request.evaluation_version
        if (
            request.evaluation_version is not None
            and not is_forbidden_implicit_version(request.evaluation_version)
        )
        else derive_evaluation_version(
            explicit_evaluation_version=None,
            contract_version=request.contract_version,
            cutoff_at=request.cutoff_at,
            evaluation_window=request.evaluation_window,
            m04_pinned_refs=m04_pinned_refs,
            m_leg_rule_version=request.m_leg_rule_version,
            member_root_ids=request.scope_ref.member_root_ids,
            representative_root_id=request.scope_ref.representative_root_id,
            verified_authority=verified_grant_for_version,
            scope_source_type=request.scope_ref.scope_source_type,
            scope_version=request.scope_ref.scope_version,
            trade_date=request.trade_date,
        )
    )
    audit = conflict_audit or ConflictAndCandidateAudit(
        has_pro_con_conflict=False,
        conflict_summary=None,
        isolated_candidate_refs=(),
        isolated_rejected_refs=(),
        isolated_from_confirmed_pool=True,
    )
    pa_meta = s_leg_meta or SlegProducerAuthorityMeta(
        authority_kind=SlegAuthorityKind.NOT_ENABLED,
        authority_id=None,
        authority_version=None,
        owner_authorization_record_ref=None,
        calls_consumed=0,
    )
    qual = QualitativeBeliefOutput(
        belief_layer_qualitative_refs=(),
        drivers_and_cohesion=None,
        causality_summary=None,
        reasoning_summary=None,
        line_classification_rationale=None,
        formal_belief_metric_frozen=False,
    )
    rej = RejectionInfo(
        is_rejected=True,
        stage=stage,
        reason_codes=tuple(sorted(set(reason_codes))),
        detail=detail,
    )
    tmp = IndustryLogicEvaluationResult(
        artifact_kind=M06_ARTIFACT_KIND,
        evaluation_version=safe_eval_ver,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        evaluation_window=request.evaluation_window,
        scope_ref=request.scope_ref,
        m04_pinned_refs=m04_pinned_refs,
        read_semantics=read_semantics,
        contract_version=request.contract_version,
        m_leg_rule_version=request.m_leg_rule_version,
        s_leg_producer_authority=pa_meta,
        logic_state=None,
        logic_level=None,
        line_classification=None,
        logic_type=None,
        supporting_evidence_refs=(),
        counter_evidence_refs=(),
        counter_evidence_sufficiency=None,
        counter_evidence_sufficiency_rationale=None,
        evidence_polarity_assessments=(),
        confirmed_evidence_catalog=confirmed_catalog,
        conflict_and_candidate_audit=audit,
        timeline=timeline,
        qualitative_belief=qual,
        artifact_status=artifact_status,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        publish_eligibility=PublishEligibility.WITHHELD,
        rejection_info=rej,
        evidence_coverage_audit=coverage_audit,
        stage_statuses=stage_statuses,
        diagnostics=_dedup_sort_diagnostics(diagnostics),
        content_digest="",
        digest_schema_version=DIGEST_SCHEMA_VERSION,
    )
    return replace(tmp, content_digest=compute_content_digest(tmp))


def _precheck_request_local(
    request: IndustryLogicEvalRequest,
) -> tuple[list[Diagnostic], str]:
    """Pure local C1 request checks (before any upstream read port calls).

    Returns (diagnostics, effective_read_semantics). Empty diagnostics means pass.
    """

    diags: list[Diagnostic] = []
    effective_read_semantics = READ_SEMANTICS_PHASE1A

    # 1. strict_pit & read_semantics
    if request.strict_pit is True or request.read_semantics != READ_SEMANTICS_PHASE1A:
        effective_read_semantics = READ_SEMANTICS_PIT_REJECTED
        diags.append(
            Diagnostic(
                code="M06_STRICT_PIT_REJECTED",
                field="read_semantics",
                key=(str(request.read_semantics), str(request.strict_pit)),
                message=(
                    "Phase 1A M06 exclusively supports CURRENT_READ; "
                    "STRICT_PIT or strict_pit=True is rejected"
                ),
            )
        )

    # 2. run_id / purpose / versions
    if not is_non_blank_str(request.run_id):
        diags.append(
            Diagnostic(
                code="M06_INVALID_REQUEST_CONTEXT",
                field="run_id",
                message="run_id must be a non-blank string",
            )
        )
    if not is_non_blank_str(request.purpose):
        diags.append(
            Diagnostic(
                code="M06_INVALID_REQUEST_CONTEXT",
                field="purpose",
                message="purpose must be a non-blank string",
            )
        )
    if not is_non_blank_str(request.m_leg_rule_version):
        diags.append(
            Diagnostic(
                code="M06_INVALID_REQUEST_CONTEXT",
                field="m_leg_rule_version",
                message="m_leg_rule_version must be a non-blank string",
            )
        )
    if not is_non_blank_str(request.contract_version):
        diags.append(
            Diagnostic(
                code="M06_INVALID_REQUEST_CONTEXT",
                field="contract_version",
                message="contract_version must be a non-blank string",
            )
        )
    if request.evaluation_version is not None:
        if not isinstance(request.evaluation_version, str) or request.evaluation_version.strip() == "":
            diags.append(
                Diagnostic(
                    code="M06_INVALID_REQUEST_CONTEXT",
                    field="evaluation_version",
                    message="explicit evaluation_version must be non-blank",
                )
            )
        elif request.evaluation_version.strip().lower() in FORBIDDEN_IMPLICIT_VERSION_TOKENS:
            diags.append(
                Diagnostic(
                    code="M06_IMPLICIT_LATEST_FORBIDDEN",
                    field="evaluation_version",
                    key=(request.evaluation_version,),
                    message="implicit version token forbidden in evaluation_version",
                )
            )

    # 3. Forbidden market fields / raw data / authority self-declaration in extra_attributes
    diags.extend(_scan_extra_attributes_for_forbidden_keys(request.extra_attributes))

    # 4. EvaluationWindow invariants
    ew = request.evaluation_window
    if (
        not isinstance(ew, EvaluationWindow)
        or not ew.trading_dates
        or ew.trading_dates[0] != ew.start_date
        or ew.trading_dates[-1] != ew.end_date
        or ew.end_date != request.trade_date
        or ew.start_date > ew.end_date
        or any(d > request.trade_date for d in ew.trading_dates)
        or any(
            ew.trading_dates[i] >= ew.trading_dates[i + 1]
            for i in range(len(ew.trading_dates) - 1)
        )
    ):
        diags.append(
            Diagnostic(
                code="M06_INVALID_EVALUATION_WINDOW",
                field="evaluation_window",
                key=(request.trade_date.isoformat(),),
                message=(
                    "evaluation_window must be non-empty, strictly increasing, "
                    "bounded by start_date..end_date == trade_date, with no future dates"
                ),
            )
        )

    # 5. m04_pinned_refs_by_date 1-to-1 coverage & anti-implicit-latest
    refs_dates = [r.trade_date for r in request.m04_pinned_refs_by_date]
    expected_dates = list(ew.trading_dates) if isinstance(ew, EvaluationWindow) else []
    if len(refs_dates) != len(set(refs_dates)) or set(refs_dates) != set(expected_dates):
        diags.append(
            Diagnostic(
                code="M06_MISSING_M04_PINNED_REF",
                field="m04_pinned_refs_by_date",
                message="m04_pinned_refs_by_date must cover evaluation_window.trading_dates 1-to-1 with no duplicates",
            )
        )
    for daily in request.m04_pinned_refs_by_date:
        for fname, token in (
            ("jyhf_event_ref", daily.jyhf_event_ref),
            ("jiuyan_event_ref", daily.jiuyan_event_ref),
            ("jiuyan_industry_logic_ref", daily.jiuyan_industry_logic_ref),
        ):
            if not is_non_blank_str(token):
                diags.append(
                    Diagnostic(
                        code="M06_IMPLICIT_LATEST_FORBIDDEN",
                        field=fname,
                        key=(daily.trade_date.isoformat(), fname),
                        message=f"M04 pinned ref {fname} on {daily.trade_date.isoformat()} must be non-blank",
                    )
                )
            elif is_forbidden_implicit_version(token):
                diags.append(
                    Diagnostic(
                        code="M06_IMPLICIT_LATEST_FORBIDDEN",
                        field=fname,
                        key=(daily.trade_date.isoformat(), token),
                        message=f"implicit version token {token!r} forbidden in {fname}",
                    )
                )

    # 6. ScopeRef structural invariants & 3-source mutual exclusion
    sr = request.scope_ref
    if not isinstance(sr, LegalResearchScopeRef) or not isinstance(
        sr.scope_source_type, ScopeSourceType
    ):
        diags.append(
            Diagnostic(
                code="M06_INVALID_SCOPE_SOURCE",
                field="scope_ref.scope_source_type",
                message="scope_source_type must be a valid ScopeSourceType",
            )
        )
        return diags, effective_read_semantics

    if is_forbidden_implicit_version(sr.scope_version):
        diags.append(
            Diagnostic(
                code="M06_IMPLICIT_LATEST_FORBIDDEN",
                field="scope_ref.scope_version",
                key=(str(sr.scope_version),),
                message="scope_version must be explicit non-blank and not an implicit version token",
            )
        )

    if (
        not is_non_blank_str(sr.representative_root_id)
        or not sr.member_root_ids
        or any(not is_non_blank_str(r) for r in sr.member_root_ids)
        or tuple(sorted(set(sr.member_root_ids))) != sr.member_root_ids
        or sr.representative_root_id not in sr.member_root_ids
    ):
        diags.append(
            Diagnostic(
                code="M06_SCOPE_INVARIANT_VIOLATION",
                field="scope_ref.member_root_ids",
                key=(str(sr.representative_root_id),),
                message=(
                    "representative_root_id must be non-blank and contained in "
                    "non-empty sorted deduplicated member_root_ids"
                ),
            )
        )

    if (
        not sr.l1_verification_refs
        or any(not is_non_blank_str(r) for r in sr.l1_verification_refs)
        or tuple(sorted(set(sr.l1_verification_refs))) != sr.l1_verification_refs
    ):
        code = (
            "M06_L1_VERIFICATION_INVALID"
            if sr.scope_source_type is ScopeSourceType.WORKSHOP_SPECIFIED
            else "M06_SCOPE_INVARIANT_VIOLATION"
        )
        diags.append(
            Diagnostic(
                code=code,
                field="scope_ref.l1_verification_refs",
                message="l1_verification_refs must be non-empty, sorted, deduplicated, and non-blank",
            )
        )

    if sr.scope_source_type is ScopeSourceType.M05_CANDIDATE:
        if sr.m12_live_snapshot_version is not None or sr.workshop_authorization_ref is not None:
            diags.append(
                Diagnostic(
                    code="M06_INVALID_SCOPE_SOURCE",
                    field="scope_ref",
                    message="M05_CANDIDATE must not set m12_live_snapshot_version or workshop_authorization_ref",
                )
            )
        if is_forbidden_implicit_version(sr.m05_pinned_version_ref):
            diags.append(
                Diagnostic(
                    code="M06_IMPLICIT_LATEST_FORBIDDEN",
                    field="scope_ref.m05_pinned_version_ref",
                    message="M05_CANDIDATE requires explicit non-blank m05_pinned_version_ref",
                )
            )
        if not is_non_blank_str(sr.m05_candidate_set_version) or (
            sr.m05_candidate_set_version != sr.scope_version
        ):
            diags.append(
                Diagnostic(
                    code="M06_INVALID_SCOPE_SOURCE",
                    field="scope_ref.m05_candidate_set_version",
                    message="M05_CANDIDATE requires m05_candidate_set_version == scope_version",
                )
            )
        if sr.m05_identity_classification in (
            IdentityClassification.BLOCKED,
            IdentityClassification.LIVE_EXISTING,
        ):
            diags.append(
                Diagnostic(
                    code="M06_M05_CANDIDATE_DISALLOWED",
                    field="scope_ref.m05_identity_classification",
                    key=(sr.m05_identity_classification.value,),
                    message=(
                        f"M05_CANDIDATE rejects {sr.m05_identity_classification.value}; "
                        "only FIRST_TIME / HISTORICAL_RESTART are eligible"
                    ),
                )
            )
        elif sr.m05_identity_classification not in (
            IdentityClassification.FIRST_TIME,
            IdentityClassification.HISTORICAL_RESTART,
        ):
            diags.append(
                Diagnostic(
                    code="M06_INVALID_SCOPE_SOURCE",
                    field="scope_ref.m05_identity_classification",
                    message="M05_CANDIDATE requires m05_identity_classification in {FIRST_TIME, HISTORICAL_RESTART}",
                )
            )
        else:
            if (
                sr.m05_identity_classification is IdentityClassification.FIRST_TIME
                and sr.mainline_id is not None
            ):
                diags.append(
                    Diagnostic(
                        code="M06_SCOPE_INVARIANT_VIOLATION",
                        field="scope_ref.mainline_id",
                        message="FIRST_TIME M05 candidate must have mainline_id=None",
                    )
                )
            if (
                sr.m05_identity_classification is IdentityClassification.HISTORICAL_RESTART
                and not is_non_blank_str(sr.mainline_id)
            ):
                diags.append(
                    Diagnostic(
                        code="M06_SCOPE_INVARIANT_VIOLATION",
                        field="scope_ref.mainline_id",
                        message="HISTORICAL_RESTART M05 candidate requires non-blank mainline_id",
                    )
                )

    elif sr.scope_source_type is ScopeSourceType.M12_LIVE_MAINLINE:
        if (
            sr.m05_pinned_version_ref is not None
            or sr.m05_candidate_set_version is not None
            or sr.m05_identity_classification is not None
            or sr.workshop_authorization_ref is not None
        ):
            diags.append(
                Diagnostic(
                    code="M06_INVALID_SCOPE_SOURCE",
                    field="scope_ref",
                    message="M12_LIVE_MAINLINE must not set M05 or workshop fields",
                )
            )
        if not is_non_blank_str(sr.mainline_id):
            diags.append(
                Diagnostic(
                    code="M06_SCOPE_INVARIANT_VIOLATION",
                    field="scope_ref.mainline_id",
                    message="M12_LIVE_MAINLINE requires non-blank mainline_id",
                )
            )
        if is_forbidden_implicit_version(sr.m12_live_snapshot_version):
            diags.append(
                Diagnostic(
                    code="M06_IMPLICIT_LATEST_FORBIDDEN",
                    field="scope_ref.m12_live_snapshot_version",
                    message="M12_LIVE_MAINLINE requires explicit non-blank m12_live_snapshot_version",
                )
            )

    elif sr.scope_source_type is ScopeSourceType.WORKSHOP_SPECIFIED:
        if (
            sr.mainline_id is not None
            or sr.m05_pinned_version_ref is not None
            or sr.m05_candidate_set_version is not None
            or sr.m05_identity_classification is not None
            or sr.m12_live_snapshot_version is not None
        ):
            diags.append(
                Diagnostic(
                    code="M06_INVALID_SCOPE_SOURCE",
                    field="scope_ref",
                    message="WORKSHOP_SPECIFIED must not set mainline_id, M05, or M12 live fields",
                )
            )
        if not is_non_blank_str(sr.workshop_authorization_ref):
            diags.append(
                Diagnostic(
                    code="M06_L1_VERIFICATION_INVALID",
                    field="scope_ref.workshop_authorization_ref",
                    message="WORKSHOP_SPECIFIED requires non-blank workshop_authorization_ref",
                )
            )

    return diags, effective_read_semantics


def _verify_upstream_scope_authority(
    request: IndustryLogicEvalRequest,
    upstream_port: M06UpstreamReadPort,
) -> tuple[ArtifactStatus, list[Diagnostic]]:
    """Verify scope against upstream read port per Contract §3.1 table.

    Returns (ArtifactStatus.COMPLETE | BLOCKED | FAILED, diagnostics).
    """

    sr = request.scope_ref
    req_cutoff_utc = request.cutoff_at.astimezone(timezone.utc)

    if sr.scope_source_type is ScopeSourceType.M05_CANDIDATE:
        assert sr.m05_pinned_version_ref is not None
        try:
            read_res = upstream_port.read_pinned_m05_candidate_set(
                pinned_version_ref=sr.m05_pinned_version_ref,
                purpose=request.purpose,
            )
        except Exception as exc:
            return (
                ArtifactStatus.FAILED,
                [
                    Diagnostic(
                        code="M06_M12_READ_FAILED",
                        field="m05_pinned_version_ref",
                        key=(sr.m05_pinned_version_ref,),
                        message=f"read_pinned_m05_candidate_set raised {type(exc).__name__}: {exc}",
                    )
                ],
            )
        if read_res is None or not isinstance(read_res, PinnedM05CandidateReadResult):
            return (
                ArtifactStatus.FAILED,
                [
                    Diagnostic(
                        code="M06_M12_READ_FAILED",
                        field="m05_pinned_version_ref",
                        message="read_pinned_m05_candidate_set returned None or invalid object",
                    )
                ],
            )
        diags = list(read_res.diagnostics)
        prs = _normalize_pinned_read_status(read_res.read_status)
        if prs is PinnedReadStatus.FAILED or (
            getattr(read_res.read_status, "value", read_res.read_status) == "FAILED"
        ):
            diags.append(
                Diagnostic(
                    code="M06_M12_READ_FAILED",
                    field="m05_pinned_version_ref",
                    key=(sr.m05_pinned_version_ref,),
                    message="read_pinned_m05_candidate_set returned FAILED",
                )
            )
            return (ArtifactStatus.FAILED, diags)

        if prs is PinnedReadStatus.BLOCKED:
            diags.append(
                Diagnostic(
                    code="M06_M05_CANDIDATE_DISALLOWED",
                    field="m05_pinned_version_ref",
                    key=(sr.m05_pinned_version_ref,),
                    message="M05 candidate set read_status is BLOCKED",
                )
            )
            return (ArtifactStatus.BLOCKED, diags)

        if prs is not PinnedReadStatus.COMPLETE:
            diags.extend(
                [
                    Diagnostic(
                        code="M06_M05_CANDIDATE_DISALLOWED",
                        field="m05_pinned_version_ref",
                        message="M05 candidate set read_status out of narrowed domain",
                    ),
                    Diagnostic(
                        code="M06_READ_RESULT_CONTRACT_INVALID",
                        field="read_status",
                        message=f"PinnedM05CandidateReadResult.read_status invalid: {read_res.read_status!r}",
                    ),
                ]
            )
            return (ArtifactStatus.BLOCKED, diags)

        # COMPLETE hard invariants
        save_st = _normalize_save_status(read_res.save_status)
        if (
            read_res.candidate_set is None
            or not isinstance(read_res.candidate_set, FixedCandidateSet)
            or save_st is not SaveStatus.SAVED
            or not is_non_blank_str(read_res.pinned_version_ref)
            or read_res.pinned_version_ref != sr.m05_pinned_version_ref
        ):
            diags.extend(
                [
                    Diagnostic(
                        code="M06_M05_CANDIDATE_DISALLOWED",
                        field="m05_pinned_version_ref",
                        message="M05 COMPLETE read result violated persistence/echo invariants",
                    ),
                    Diagnostic(
                        code="M06_READ_RESULT_CONTRACT_INVALID",
                        field="PinnedM05CandidateReadResult",
                        message="COMPLETE requires non-None FixedCandidateSet, SAVED, and exact pinned_version_ref",
                    ),
                ]
            )
            return (ArtifactStatus.BLOCKED, diags)

        cs = read_res.candidate_set
        if not is_valid_aware_datetime(cs.cutoff_at):
            diags.extend(
                [
                    Diagnostic(
                        code="M06_INVALID_CUTOFF",
                        field="candidate_set.cutoff_at",
                        message="M05 FixedCandidateSet cutoff_at is not timezone-aware",
                    ),
                    Diagnostic(
                        code="M06_M05_CANDIDATE_DISALLOWED",
                        field="candidate_set.cutoff_at",
                        message="M05 FixedCandidateSet has invalid cutoff_at",
                    ),
                ]
            )
            return (ArtifactStatus.BLOCKED, diags)

        if (
            cs.publish_eligibility
            not in (PublishEligibility.PUBLISHABLE, PublishEligibility.PUBLISHABLE_WITH_LIMITS)
            or cs.trade_date != request.trade_date
            or cs.read_semantics != READ_SEMANTICS_PHASE1A
            or cs.candidate_set_version != sr.m05_candidate_set_version
            or cs.cutoff_at.astimezone(timezone.utc) > req_cutoff_utc
        ):
            diags.append(
                Diagnostic(
                    code="M06_M05_CANDIDATE_DISALLOWED",
                    field="candidate_set",
                    key=(cs.candidate_set_version,),
                    message="M05 FixedCandidateSet unpublished, trade_date/version mismatch, or cutoff_at > request.cutoff_at",
                )
            )
            return (ArtifactStatus.BLOCKED, diags)

        matched_cluster: CandidateCluster | None = None
        for cluster in cs.candidates:
            if cluster.representative_root_id == sr.representative_root_id:
                matched_cluster = cluster
                break

        if (
            matched_cluster is None
            or matched_cluster.member_root_ids != sr.member_root_ids
            or matched_cluster.identity_classification is not sr.m05_identity_classification
            or matched_cluster.identity_classification
            not in (
                IdentityClassification.FIRST_TIME,
                IdentityClassification.HISTORICAL_RESTART,
            )
            or matched_cluster.downstream_dispatch_eligibility
            is not DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION
            or matched_cluster.resolved_mainline_id != sr.mainline_id
        ):
            diags.append(
                Diagnostic(
                    code="M06_M05_CANDIDATE_DISALLOWED",
                    field="candidate_cluster",
                    key=(sr.representative_root_id,),
                    message="target M05 CandidateCluster missing, ineligible, or scope/identity mismatch",
                )
            )
            return (ArtifactStatus.BLOCKED, diags)

        return (ArtifactStatus.COMPLETE, [])

    if sr.scope_source_type is ScopeSourceType.M12_LIVE_MAINLINE:
        assert sr.mainline_id is not None and sr.m12_live_snapshot_version is not None
        try:
            live_res = upstream_port.read_live_mainline_scope(
                mainline_id=sr.mainline_id,
                snapshot_version=sr.m12_live_snapshot_version,
                trade_date=request.trade_date,
                purpose=request.purpose,
            )
        except Exception as exc:
            return (
                ArtifactStatus.FAILED,
                [
                    Diagnostic(
                        code="M06_M12_READ_FAILED",
                        field="m12_live_snapshot_version",
                        key=(sr.mainline_id, sr.m12_live_snapshot_version),
                        message=f"read_live_mainline_scope raised {type(exc).__name__}: {exc}",
                    )
                ],
            )
        if live_res is None or not isinstance(live_res, LiveMainlineScopeReadResult):
            return (
                ArtifactStatus.FAILED,
                [
                    Diagnostic(
                        code="M06_M12_READ_FAILED",
                        field="m12_live_snapshot_version",
                        message="read_live_mainline_scope returned None or invalid object",
                    )
                ],
            )
        diags = list(live_res.diagnostics)
        rst = _normalize_artifact_status(live_res.read_status)
        if rst is ArtifactStatus.FAILED:
            diags.append(
                Diagnostic(
                    code="M06_M12_READ_FAILED",
                    field="m12_live_snapshot_version",
                    key=(sr.mainline_id,),
                    message="read_live_mainline_scope returned FAILED",
                )
            )
            return (ArtifactStatus.FAILED, diags)

        if rst in (ArtifactStatus.BLOCKED, ArtifactStatus.UNKNOWN):
            diags.append(
                Diagnostic(
                    code="M06_LIVE_SCOPE_UNAVAILABLE",
                    field="m12_live_snapshot_version",
                    key=(sr.mainline_id, rst.value),
                    message=f"M12 RS-05 LIVE_SCOPE unavailable ({rst.value})",
                )
            )
            return (ArtifactStatus.BLOCKED, diags)

        if rst is not ArtifactStatus.COMPLETE:
            diags.extend(
                [
                    Diagnostic(
                        code="M06_LIVE_SCOPE_UNAVAILABLE",
                        field="m12_live_snapshot_version",
                        message=f"M12 RS-05 LIVE_SCOPE invalid read_status {live_res.read_status!r}",
                    ),
                    Diagnostic(
                        code="M06_READ_RESULT_CONTRACT_INVALID",
                        field="read_status",
                        message="LiveMainlineScopeReadResult non-COMPLETE/BLOCKED/UNKNOWN/FAILED read_status",
                    ),
                ]
            )
            return (ArtifactStatus.BLOCKED, diags)

        # COMPLETE hard invariants
        if live_res.cutoff_at is not None and not is_valid_aware_datetime(live_res.cutoff_at):
            diags.extend(
                [
                    Diagnostic(
                        code="M06_INVALID_CUTOFF",
                        field="live_scope.cutoff_at",
                        message="LiveMainlineScopeReadResult cutoff_at is not timezone-aware",
                    ),
                    Diagnostic(
                        code="M06_LIVE_SCOPE_UNAVAILABLE",
                        field="m12_live_snapshot_version",
                        message="LiveMainlineScopeReadResult has naive cutoff_at",
                    ),
                    Diagnostic(
                        code="M06_READ_RESULT_CONTRACT_INVALID",
                        field="LiveMainlineScopeReadResult",
                        message="COMPLETE LiveMainlineScopeReadResult requires aware cutoff_at",
                    ),
                ]
            )
            return (ArtifactStatus.BLOCKED, diags)

        rec = live_res.record
        if (
            live_res.is_verified_legal_empty is not False
            or rec is None
            or not isinstance(rec, LiveMainlineScopeRecord)
            or not is_non_blank_str(live_res.echoed_snapshot_version)
            or live_res.echoed_snapshot_version != sr.m12_live_snapshot_version
            or live_res.read_semantics != READ_SEMANTICS_PHASE1A
            or live_res.trade_date != request.trade_date
            or live_res.cutoff_at is None
            or live_res.cutoff_at.astimezone(timezone.utc) > req_cutoff_utc
            or rec.mainline_id != sr.mainline_id
            or rec.scope_version != sr.scope_version
            or rec.representative_root_id != sr.representative_root_id
            or rec.member_root_ids != sr.member_root_ids
        ):
            diags.extend(
                [
                    Diagnostic(
                        code="M06_LIVE_SCOPE_UNAVAILABLE",
                        field="m12_live_snapshot_version",
                        key=(sr.mainline_id, sr.m12_live_snapshot_version),
                        message="M12 RS-05 LIVE_SCOPE COMPLETE result violated binding or echo invariants",
                    ),
                    Diagnostic(
                        code="M06_READ_RESULT_CONTRACT_INVALID",
                        field="LiveMainlineScopeReadResult",
                        message="COMPLETE LiveMainlineScopeReadResult invariants failed",
                    ),
                ]
            )
            return (ArtifactStatus.BLOCKED, diags)

        return (ArtifactStatus.COMPLETE, [])

    # ScopeSourceType.WORKSHOP_SPECIFIED
    try:
        proof_res = upstream_port.verify_workshop_l1_roots(
            member_root_ids=sr.member_root_ids,
            l1_verification_refs=sr.l1_verification_refs,
            cutoff_at=request.cutoff_at,
            purpose=request.purpose,
        )
    except Exception as exc:
        return (
            ArtifactStatus.FAILED,
            [
                Diagnostic(
                    code="M06_M12_READ_FAILED",
                    field="l1_verification_refs",
                    message=f"verify_workshop_l1_roots raised {type(exc).__name__}: {exc}",
                )
            ],
        )
    if proof_res is None or not isinstance(proof_res, WorkshopL1ProofReadResult):
        return (
            ArtifactStatus.FAILED,
            [
                Diagnostic(
                    code="M06_M12_READ_FAILED",
                    field="l1_verification_refs",
                    message="verify_workshop_l1_roots returned None or invalid object",
                )
            ],
        )
    diags = list(proof_res.diagnostics)
    rst = _normalize_artifact_status(proof_res.read_status)
    if rst is ArtifactStatus.FAILED:
        diags.append(
            Diagnostic(
                code="M06_M12_READ_FAILED",
                field="l1_verification_refs",
                message="verify_workshop_l1_roots returned FAILED",
            )
        )
        return (ArtifactStatus.FAILED, diags)

    if rst is None:
        diags.extend(
            [
                Diagnostic(
                    code="M06_L1_VERIFICATION_INVALID",
                    field="l1_verification_refs",
                    message="verify_workshop_l1_roots returned out-of-domain read_status",
                ),
                Diagnostic(
                    code="M06_READ_RESULT_CONTRACT_INVALID",
                    field="read_status",
                    message=f"WorkshopL1ProofReadResult.read_status invalid: {proof_res.read_status!r}",
                ),
            ]
        )
        return (ArtifactStatus.BLOCKED, diags)

    if rst is not ArtifactStatus.COMPLETE:
        diags.append(
            Diagnostic(
                code="M06_L1_VERIFICATION_INVALID",
                field="l1_verification_refs",
                key=(rst.value,),
                message=f"WORKSHOP_SPECIFIED L1 verification non-COMPLETE ({rst.value})",
            )
        )
        return (ArtifactStatus.BLOCKED, diags)

    # COMPLETE hard invariants: directory_view non-None & entries cover every member_root_id with COMPLETE
    dv = proof_res.directory_view
    # F-01/F-02 阶段2改形：双凭据精确类型；内部不变式（catalog/taxonomy
    # kind、SHA、RUN_BOUND 绑定）由 DirectorySnapshotView.__post_init__
    # 承担。旧三元组正向消费在此被拒（type 精确相等，非 isinstance）。
    dv_valid = type(dv) is DirectorySnapshotView
    entries_by_root: dict[str, list[RootMapEntry]] = defaultdict(list)
    for entry in proof_res.entries:
        if isinstance(entry, RootMapEntry):
            entries_by_root[entry.raw_subject_key].append(entry)
            if entry.verified_l1_root_id is not None:
                entries_by_root[entry.verified_l1_root_id].append(entry)

    all_roots_verified = True
    for root_id in sr.member_root_ids:
        candidates = entries_by_root.get(root_id, [])
        if not any(
            _normalize_artifact_status(e.status) is ArtifactStatus.COMPLETE
            and e.verified_l1_root_id == root_id
            for e in candidates
        ):
            all_roots_verified = False
            break
        if any(
            e.raw_subject_key == root_id
            and _normalize_artifact_status(e.status) is not ArtifactStatus.COMPLETE
            for e in candidates
        ):
            all_roots_verified = False
            break

    if not dv_valid or not proof_res.entries or not all_roots_verified:
        diags.extend(
            [
                Diagnostic(
                    code="M06_L1_VERIFICATION_INVALID",
                    field="l1_verification_refs",
                    message="WORKSHOP_SPECIFIED L1 proof missing directory_view or unverified member_root_ids",
                ),
                Diagnostic(
                    code="M06_READ_RESULT_CONTRACT_INVALID",
                    field="WorkshopL1ProofReadResult",
                    message="COMPLETE WorkshopL1ProofReadResult must carry valid directory_view and COMPLETE entries for all member_root_ids",
                ),
            ]
        )
        return (ArtifactStatus.BLOCKED, diags)

    return (ArtifactStatus.COMPLETE, [])


# ---------------------------------------------------------------------------
# C2 & C3: M04 3-Track Read, Confirmed/Isolated Split & M-Leg Fact Timeline
# ---------------------------------------------------------------------------


def _extract_time_field_utc(
    tf: Any,
) -> tuple[str | None, FieldStatus]:
    """Extract UTC 6-digit microsecond string ONLY when status == VALID and datetime is aware.

    Never backfills source_visible_at or captured_at from imported_at.
    """

    st = getattr(tf, "status", FieldStatus.UNKNOWN)
    if not isinstance(st, FieldStatus):
        try:
            st = FieldStatus(getattr(st, "value", str(st)))
        except ValueError:
            st = FieldStatus.UNKNOWN
    val = getattr(tf, "value", None)
    if st is FieldStatus.VALID and is_valid_aware_datetime(val):
        return (to_utc_micro_iso(val), FieldStatus.VALID)
    if st is FieldStatus.VALID:
        return (None, FieldStatus.UNKNOWN)
    return (None, st)


def _match_track_artifact(
    *,
    track: M04EvidenceTrack,
    trade_date: date,
    pinned_ref: str,
    artifact: JyhfEventEvidenceArtifact | JiuyanEventEvidenceArtifact | JiuyanIndustryLogicEvidenceArtifact,
    representative_root_id: str,
    member_root_set: frozenset[str],
    confirmed_by_id: dict[str, ConfirmedEvidenceRef],
    isolated_cand_by_id: dict[str, IsolatedAuditEvidenceRef],
    isolated_rej_by_id: dict[str, IsolatedAuditEvidenceRef],
) -> None:
    slug = M04_TRACK_KEY_SLUGS[track.value]

    def _role(root_id: str) -> RootMatchRole:
        return (
            RootMatchRole.REPRESENTATIVE_ROOT
            if root_id == representative_root_id
            else RootMatchRole.MEMBER_ROOT
        )

    if track is M04EvidenceTrack.JYHF_EVENT_EVIDENCE:
        assert isinstance(artifact, JyhfEventEvidenceArtifact)
        for rec in artifact.records:
            rec_st = _normalize_artifact_status(rec.status)
            if rec_st is ArtifactStatus.COMPLETE and rec.verified_l1_root_id in member_root_set:
                assert rec.verified_l1_root_id is not None
                ev_id = f"m04:{slug}:{trade_date.isoformat()}:{rec.event_id}:{rec.verified_l1_root_id}"
                sv_utc, sv_st = _extract_time_field_utc(rec.timestamps.source_visible_at)
                cap_utc, cap_st = _extract_time_field_utc(rec.timestamps.captured_at)
                imp_utc, imp_st = _extract_time_field_utc(rec.timestamps.imported_at)
                confirmed_by_id.setdefault(
                    ev_id,
                    ConfirmedEvidenceRef(
                        evidence_ref_id=ev_id,
                        source_track=track,
                        trade_date=trade_date,
                        m04_pinned_version_ref=pinned_ref,
                        source_record_id=rec.event_id,
                        verified_l1_root_id=rec.verified_l1_root_id,
                        match_role=_role(rec.verified_l1_root_id),
                        batch_id=None,
                        span_start=None,
                        span_end=None,
                        span_quoted_text=None,
                        source_visible_at_utc=sv_utc,
                        source_visible_at_status=sv_st,
                        captured_at_utc=cap_utc,
                        captured_at_status=cap_st,
                        imported_at_utc=imp_utc,
                        imported_at_status=imp_st,
                    ),
                )
            elif rec_st is not ArtifactStatus.COMPLETE and (
                rec.verified_l1_root_id in member_root_set
                or rec.raw_subject_key in member_root_set
            ):
                key_root = rec.verified_l1_root_id or rec.raw_subject_key
                audit_id = f"audit:jyhf_unconfirmed:{slug}:{trade_date.isoformat()}:{rec.event_id}:{key_root}"
                reason = rec.diagnostics[0].code if rec.diagnostics else (
                    rec_st.value if rec_st is not None else "UNCONFIRMED"
                )
                isolated_rej_by_id.setdefault(
                    audit_id,
                    IsolatedAuditEvidenceRef(
                        audit_ref_id=audit_id,
                        source_track=track,
                        trade_date=trade_date,
                        m04_pinned_version_ref=pinned_ref,
                        source_record_id=rec.event_id,
                        origin_pool="JYHF_UNCONFIRMED",
                        reason_code=reason,
                        not_used_in_formal_judgment=True,
                    ),
                )
        return

    # Jiuyan Event (Product 2) or Jiuyan Industry Logic (Product 3)
    if track is M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE:
        assert isinstance(artifact, JiuyanEventEvidenceArtifact)
        confirmed_records = artifact.confirmed_queue
        candidate_records = artifact.candidate_queue
        rejected_records = artifact.rejected_diagnostics
    else:
        assert isinstance(artifact, JiuyanIndustryLogicEvidenceArtifact)
        confirmed_records = artifact.confirmed_dataset
        candidate_records = artifact.candidate_dataset
        rejected_records = artifact.rejected_diagnostics

    for rec in confirmed_records:
        span_st = _normalize_artifact_status(rec.span_validation.status)
        if (
            rec.attribution_state is AttributionState.ATTRIBUTED
            and rec.queue_type is EvidenceQueueType.CONFIRMED
            and span_st is ArtifactStatus.COMPLETE
            and rec.verified_l1_root_id in member_root_set
        ):
            ev_id = f"m04:{slug}:{trade_date.isoformat()}:{rec.claim_id}:{rec.verified_l1_root_id}"
            sv_utc, sv_st = _extract_time_field_utc(rec.timestamps.source_visible_at)
            cap_utc, cap_st = _extract_time_field_utc(rec.timestamps.captured_at)
            imp_utc, imp_st = _extract_time_field_utc(rec.timestamps.imported_at)
            confirmed_by_id.setdefault(
                ev_id,
                ConfirmedEvidenceRef(
                    evidence_ref_id=ev_id,
                    source_track=track,
                    trade_date=trade_date,
                    m04_pinned_version_ref=pinned_ref,
                    source_record_id=rec.claim_id,
                    verified_l1_root_id=rec.verified_l1_root_id,
                    match_role=_role(rec.verified_l1_root_id),
                    batch_id=rec.batch_id,
                    span_start=rec.span_validation.validated_start,
                    span_end=rec.span_validation.validated_end,
                    span_quoted_text=rec.span_validation.matched_text,
                    source_visible_at_utc=sv_utc,
                    source_visible_at_status=sv_st,
                    captured_at_utc=cap_utc,
                    captured_at_status=cap_st,
                    imported_at_utc=imp_utc,
                    imported_at_status=imp_st,
                ),
            )

    for rec in candidate_records:
        if rec.verified_l1_root_id in member_root_set:
            audit_id = (
                f"audit:jiuyan_unique_candidate:{slug}:{trade_date.isoformat()}:"
                f"{rec.claim_id}:{rec.verified_l1_root_id}"
            )
            isolated_cand_by_id.setdefault(
                audit_id,
                IsolatedAuditEvidenceRef(
                    audit_ref_id=audit_id,
                    source_track=track,
                    trade_date=trade_date,
                    m04_pinned_version_ref=pinned_ref,
                    source_record_id=rec.claim_id,
                    origin_pool="JIUYAN_UNIQUE_CANDIDATE",
                    reason_code=rec.attribution_state.value,
                    not_used_in_formal_judgment=True,
                ),
            )

    for rrec in rejected_records:
        hit_cand = rrec.candidate_l1_root_id in member_root_set
        hit_obs = any(r in member_root_set for r in rrec.observed_member_l1_root_ids)
        if hit_cand or hit_obs:
            key_root = rrec.candidate_l1_root_id or (
                next((r for r in rrec.observed_member_l1_root_ids if r in member_root_set), "none")
            )
            audit_id = (
                f"audit:jiuyan_rejected_diagnostic:{slug}:{trade_date.isoformat()}:"
                f"{rrec.claim_id}:{key_root}"
            )
            isolated_rej_by_id.setdefault(
                audit_id,
                IsolatedAuditEvidenceRef(
                    audit_ref_id=audit_id,
                    source_track=track,
                    trade_date=trade_date,
                    m04_pinned_version_ref=pinned_ref,
                    source_record_id=rrec.claim_id,
                    origin_pool="JIUYAN_REJECTED_DIAGNOSTIC",
                    reason_code=rrec.reason_code,
                    not_used_in_formal_judgment=True,
                ),
            )


def build_cross_day_logic_timeline(
    *,
    evaluation_version: str,
    evaluation_window: EvaluationWindow,
    confirmed_catalog: tuple[ConfirmedEvidenceRef, ...],
    window_gap_dates: tuple[date, ...],
) -> CrossDayLogicTimeline:
    """C3 pure M-leg deterministic fact timeline builder (OPEN-M06-09 & DEV-M06-02).

    - TimelineEventEntry carries strictly deterministic M-leg facts (zero polarity fields).
    - CrossDayEventGroup strictly groups by single verified_l1_root_id (VERIFIED_L1_ROOT_ONLY):
      even if the same Root has confirmed records across multiple M04EvidenceTracks,
      multi_source_corroborated is ALWAYS False and single_source_only is ALWAYS True
      (uncorroborated; corroboration_status == FieldStatus.UNKNOWN) until OPEN-M06-09 freezes.
    """

    entries = tuple(
        TimelineEventEntry(
            trade_date=c.trade_date,
            evidence_ref_id=c.evidence_ref_id,
            source_track=c.source_track,
            verified_l1_root_id=c.verified_l1_root_id,
            match_role=c.match_role,
            intraday_order_known=(
                c.source_visible_at_status is FieldStatus.VALID
                and c.source_visible_at_utc is not None
            ),
        )
        for c in sorted(confirmed_catalog, key=lambda x: (x.trade_date, x.evidence_ref_id))
    )

    by_root: dict[str, list[ConfirmedEvidenceRef]] = defaultdict(list)
    for c in confirmed_catalog:
        by_root[c.verified_l1_root_id].append(c)

    groups: list[CrossDayEventGroup] = []
    for root_id, items in by_root.items():
        ev_dates = tuple(sorted({i.trade_date for i in items}))
        ev_refs = tuple(sorted({i.evidence_ref_id for i in items}))
        group_id = f"grp:root:{root_id}:{ev_dates[0].isoformat()}..{ev_dates[-1].isoformat()}"
        groups.append(
            CrossDayEventGroup(
                group_id=group_id,
                grouping_key=f"root:{root_id}",
                grouping_basis=EVENT_GROUPING_BASIS_ROOT_ONLY,
                verified_l1_root_ids=(root_id,),
                event_dates=ev_dates,
                evidence_ref_ids=ev_refs,
                multi_source_corroborated=False,
                single_source_only=True,
            )
        )
    groups.sort(key=lambda g: g.group_id)

    all_confirmed_dates = sorted({c.trade_date for c in confirmed_catalog})
    has_intraday_gap = any(
        c.source_visible_at_status is not FieldStatus.VALID or c.source_visible_at_utc is None
        for c in confirmed_catalog
    )

    return CrossDayLogicTimeline(
        timeline_ref=f"{evaluation_version}:timeline",
        window_start_date=evaluation_window.start_date,
        window_end_date=evaluation_window.end_date,
        timeline_entries=entries,
        cross_day_event_groups=tuple(groups),
        active_confirmed_days=len(all_confirmed_dates),
        first_confirmed_date=all_confirmed_dates[0] if all_confirmed_dates else None,
        latest_confirmed_date=all_confirmed_dates[-1] if all_confirmed_dates else None,
        window_gap_dates=tuple(sorted(window_gap_dates)),
        has_intraday_time_precision_gap=has_intraday_gap,
        confirmed_evidence_empty=(len(confirmed_catalog) == 0),
    )


def _read_and_match_m04_tracks(
    request: IndustryLogicEvalRequest,
    upstream_port: M06UpstreamReadPort,
) -> tuple[
    ArtifactStatus,
    bool,
    tuple[ConfirmedEvidenceRef, ...],
    tuple[IsolatedAuditEvidenceRef, ...],
    tuple[IsolatedAuditEvidenceRef, ...],
    EvidenceCoverageAudit | None,
    list[Diagnostic],
]:
    """C2 M04 3-track pinned reads, 216-state aggregation, and confirmed/isolated matching.

    Returns (bundle_status, is_read_tech_failed, confirmed, iso_cand, iso_rej, coverage_audit, diags).
    """

    req_cutoff_utc = request.cutoff_at.astimezone(timezone.utc)
    refs_by_date_map = {r.trade_date: r for r in request.m04_pinned_refs_by_date}
    trading_dates = request.evaluation_window.trading_dates
    member_root_set = frozenset(request.scope_ref.member_root_ids)
    rep_root_id = request.scope_ref.representative_root_id

    daily_track_statuses: dict[M04EvidenceTrack, dict[date, ArtifactStatus]] = {
        t: {} for t in CANONICAL_TRACK_ORDER
    }
    usable_artifacts: list[
        tuple[
            M04EvidenceTrack,
            date,
            str,
            JyhfEventEvidenceArtifact | JiuyanEventEvidenceArtifact | JiuyanIndustryLogicEvidenceArtifact,
        ]
    ] = []
    diags: list[Diagnostic] = []

    for d in trading_dates:
        daily_ref = refs_by_date_map[d]
        track_ref_map = {
            M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE: daily_ref.jiuyan_event_ref,
            M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE: daily_ref.jiuyan_industry_logic_ref,
            M04EvidenceTrack.JYHF_EVENT_EVIDENCE: daily_ref.jyhf_event_ref,
        }
        for track in CANONICAL_TRACK_ORDER:
            pinned_ref = track_ref_map[track]
            try:
                read_res = upstream_port.read_pinned_m04_track(
                    track=track,
                    trade_date=d,
                    pinned_version_ref=pinned_ref,
                    purpose=request.purpose,
                )
            except Exception as exc:
                diags.append(
                    Diagnostic(
                        code="M06_M12_READ_FAILED",
                        field=track.value,
                        key=(d.isoformat(), pinned_ref),
                        message=f"read_pinned_m04_track raised {type(exc).__name__}: {exc}",
                    )
                )
                return (ArtifactStatus.FAILED, True, (), (), (), None, diags)

            if read_res is None or not isinstance(read_res, PinnedM04TrackReadResult):
                diags.append(
                    Diagnostic(
                        code="M06_M12_READ_FAILED",
                        field=track.value,
                        key=(d.isoformat(), pinned_ref),
                        message="read_pinned_m04_track returned None or invalid object",
                    )
                )
                return (ArtifactStatus.FAILED, True, (), (), (), None, diags)

            diags.extend(read_res.diagnostics)
            prs = _normalize_pinned_read_status(read_res.read_status)
            if prs is PinnedReadStatus.FAILED or (
                getattr(read_res.read_status, "value", read_res.read_status) == "FAILED"
            ):
                diags.append(
                    Diagnostic(
                        code="M06_M12_READ_FAILED",
                        field=track.value,
                        key=(d.isoformat(), pinned_ref),
                        message="read_pinned_m04_track returned FAILED",
                    )
                )
                return (ArtifactStatus.FAILED, True, (), (), (), None, diags)

            if prs is PinnedReadStatus.BLOCKED:
                daily_track_statuses[track][d] = ArtifactStatus.BLOCKED
                continue

            if prs is not PinnedReadStatus.COMPLETE:
                daily_track_statuses[track][d] = ArtifactStatus.BLOCKED
                diags.append(
                    Diagnostic(
                        code="M06_READ_RESULT_CONTRACT_INVALID",
                        field=track.value,
                        key=(d.isoformat(), pinned_ref),
                        message=(
                            f"PinnedM04TrackReadResult.read_status out of narrowed domain: "
                            f"{read_res.read_status!r}; fail-closed BLOCKED"
                        ),
                    )
                )
                continue

            # Validate ALL COMPLETE hard invariants (Contract §3.1 table)
            art = read_res.artifact
            expected_cls = _TRACK_ARTIFACT_TYPES[track]
            save_st = _normalize_save_status(read_res.save_status)
            art_st = _normalize_artifact_status(getattr(art, "artifact_status", None))
            art_pub = _normalize_publish_eligibility(getattr(art, "publish_eligibility", None))

            invariants_ok = (
                art is not None
                and isinstance(art, expected_cls)
                and getattr(art, "artifact_kind", None) == track.value
                and save_st is SaveStatus.SAVED
                and is_non_blank_str(read_res.pinned_version_ref)
                and read_res.pinned_version_ref == pinned_ref
                and getattr(art, "trade_date", None) == d
                and getattr(art, "read_semantics", None) == READ_SEMANTICS_PHASE1A
                and is_valid_aware_datetime(getattr(art, "cutoff_at", None))
                and art.cutoff_at.astimezone(timezone.utc) <= req_cutoff_utc
                and art_st is not None
                and not (
                    art_st in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
                    and art_pub in (PublishEligibility.WITHHELD, PublishEligibility.NOT_PUBLISHED)
                )
            )
            if not invariants_ok:
                daily_track_statuses[track][d] = ArtifactStatus.BLOCKED
                diags.append(
                    Diagnostic(
                        code="M06_READ_RESULT_CONTRACT_INVALID",
                        field=track.value,
                        key=(d.isoformat(), pinned_ref),
                        message=(
                            "PinnedM04TrackReadResult COMPLETE violated hard invariants; "
                            "artifact ignored and day-track marked BLOCKED"
                        ),
                    )
                )
                continue

            assert art_st is not None and art is not None
            daily_track_statuses[track][d] = art_st
            if art_st in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
                usable_artifacts.append((track, d, pinned_ref, art))

    # Compute per-track window status T_k (Proof B)
    track_window_statuses: dict[M04EvidenceTrack, ArtifactStatus] = {}
    track_usable_days: dict[M04EvidenceTrack, int] = {}
    track_gap_dates: dict[M04EvidenceTrack, tuple[date, ...]] = {}

    for track in CANONICAL_TRACK_ORDER:
        day_map = daily_track_statuses[track]
        usable_days = [
            d for d in trading_dates if day_map[d] in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
        ]
        gaps = tuple(
            d
            for d in trading_dates
            if day_map[d] not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
        )
        track_usable_days[track] = len(usable_days)
        track_gap_dates[track] = gaps
        if len(usable_days) == 0:
            track_window_statuses[track] = max_artifact_status(*(day_map[d] for d in trading_dates))
        elif all(day_map[d] is ArtifactStatus.COMPLETE for d in trading_dates):
            track_window_statuses[track] = ArtifactStatus.COMPLETE
        else:
            track_window_statuses[track] = ArtifactStatus.PARTIAL

    window_gap_dates = tuple(
        d
        for d in trading_dates
        if all(
            daily_track_statuses[t][d] not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
            for t in CANONICAL_TRACK_ORDER
        )
    )

    # Match confirmed and isolated records across usable artifacts
    confirmed_by_id: dict[str, ConfirmedEvidenceRef] = {}
    isolated_cand_by_id: dict[str, IsolatedAuditEvidenceRef] = {}
    isolated_rej_by_id: dict[str, IsolatedAuditEvidenceRef] = {}

    for track, d, pinned_ref, art in usable_artifacts:
        _match_track_artifact(
            track=track,
            trade_date=d,
            pinned_ref=pinned_ref,
            artifact=art,
            representative_root_id=rep_root_id,
            member_root_set=member_root_set,
            confirmed_by_id=confirmed_by_id,
            isolated_cand_by_id=isolated_cand_by_id,
            isolated_rej_by_id=isolated_rej_by_id,
        )

    confirmed_catalog = tuple(
        sorted(confirmed_by_id.values(), key=lambda c: c.evidence_ref_id)
    )
    isolated_candidates = tuple(
        sorted(isolated_cand_by_id.values(), key=lambda r: r.audit_ref_id)
    )
    isolated_rejected = tuple(
        sorted(isolated_rej_by_id.values(), key=lambda r: r.audit_ref_id)
    )

    has_sv_unknown = any(
        c.source_visible_at_status is not FieldStatus.VALID for c in confirmed_catalog
    )
    has_cap_unknown = any(
        c.captured_at_status is not FieldStatus.VALID for c in confirmed_catalog
    )
    for c in confirmed_catalog:
        if c.source_visible_at_status is not FieldStatus.VALID:
            diags.append(
                Diagnostic(
                    code="M06_SOURCE_TIME_PRECISION_UNKNOWN",
                    field="source_visible_at",
                    key=(c.evidence_ref_id,),
                    message="intraday order unknown because source_visible_at is UNKNOWN",
                )
            )

    t_triple = (
        track_window_statuses[M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE],
        track_window_statuses[M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE],
        track_window_statuses[M04EvidenceTrack.JYHF_EVENT_EVIDENCE],
    )
    bundle_status, usable_track_count, agg_code = aggregate_m04_three_track_statuses(
        t_triple,
        has_intraday_time_precision_gap=has_sv_unknown,
    )

    if agg_code is not None:
        diags.append(
            Diagnostic(
                code=agg_code,
                field="m04_tracks",
                key=tuple(st.value for st in t_triple),
                message=f"M04 3-track window aggregation yielded {bundle_status.value} ({agg_code})",
            )
        )
    elif usable_track_count >= 1 and (
        bool(window_gap_dates) or any(bool(track_gap_dates[t]) for t in CANONICAL_TRACK_ORDER)
    ):
        diags.append(
            Diagnostic(
                code="M06_M04_TRACK_GAP_PARTIAL",
                field="m04_tracks",
                key=tuple(d.isoformat() for d in window_gap_dates),
                message="non-blocking window/track gap dates present; artifact capped at PARTIAL",
            )
        )

    track_summaries = tuple(
        TrackCoverageSummary(
            source_track=track,
            window_track_status=track_window_statuses[track],
            usable_days_count=track_usable_days[track],
            gap_dates=track_gap_dates[track],
            confirmed_matched_count=sum(1 for c in confirmed_catalog if c.source_track is track),
            isolated_candidate_count=sum(
                1 for r in isolated_candidates if r.source_track is track
            ),
            isolated_rejected_count=sum(
                1 for r in isolated_rejected if r.source_track is track
            ),
        )
        for track in CANONICAL_TRACK_ORDER
    )

    has_non_blocking_gap = (
        any(ts.window_track_status is not ArtifactStatus.COMPLETE for ts in track_summaries)
        or any(bool(ts.gap_dates) for ts in track_summaries)
        or bool(window_gap_dates)
        or has_sv_unknown
        or has_cap_unknown
    )
    if usable_track_count >= 1 and has_non_blocking_gap:
        bundle_status = ArtifactStatus.PARTIAL

    coverage_audit = EvidenceCoverageAudit(
        track_summaries=track_summaries,
        usable_track_count=usable_track_count,
        representative_root_hit_count=sum(
            1 for c in confirmed_catalog if c.match_role is RootMatchRole.REPRESENTATIVE_ROOT
        ),
        member_root_hit_count=sum(
            1 for c in confirmed_catalog if c.match_role is RootMatchRole.MEMBER_ROOT
        ),
        window_gap_dates=window_gap_dates,
        has_source_visible_time_unknown=has_sv_unknown,
        has_captured_time_unknown=has_cap_unknown,
        has_non_blocking_gap=has_non_blocking_gap,
    )

    return (
        bundle_status,
        False,
        confirmed_catalog,
        isolated_candidates,
        isolated_rejected,
        coverage_audit,
        diags,
    )


# ---------------------------------------------------------------------------
# C4: S-Leg Trusted Authorization Gate (Contract §3.1(4) & DEV-M06-01)
# ---------------------------------------------------------------------------


def _authorize_s_leg(
    *,
    request: IndustryLogicEvalRequest,
    semantic_port: M06SemanticEvalPort | None,
    composition_root: TrustedM06CompositionRoot | None,
    sealed_assembly: _SealedSlegAssembly | None,
    assembly_untrusted_reason: str | None,
    invoked_via_controlled_evaluator: bool,
) -> tuple[VerifiedSlegAuthorityGrant | None, str | None, list[Diagnostic]]:
    """Verify S-leg authority via trusted composition root + authenticated verifier.

    Returns (verified_grant_or_None, fail_code_or_None, diagnostics).
    """

    # 1. Explicit assembly untrusted error recorded during composition root assembly
    if assembly_untrusted_reason is not None:
        return (
            None,
            "M06_S_LEG_ASSEMBLY_UNTRUSTED",
            [
                Diagnostic(
                    code="M06_S_LEG_ASSEMBLY_UNTRUSTED",
                    field="s_leg_assembly",
                    message=assembly_untrusted_reason,
                )
            ],
        )

    # 2. Direct unprivileged call (not via ControlledM06Evaluator assembled by trusted composition root)
    if not invoked_via_controlled_evaluator or composition_root is None:
        code = (
            "M06_S_LEG_ASSEMBLY_UNTRUSTED"
            if semantic_port is not None
            else "M06_S_LEG_NOT_ENABLED"
        )
        msg = (
            "unprivileged public entrypoint cannot enable S-leg; "
            "ControlledM06Evaluator assembled by TrustedM06CompositionRoot is required (DEV-M06-01)"
            if semantic_port is not None
            else "S-leg authority is NOT_ENABLED"
        )
        return (
            None,
            code,
            [Diagnostic(code=code, field="s_leg_authority", message=msg)],
        )

    # 3. No sealed assembly bound inside ControlledM06Evaluator -> NOT_ENABLED
    if sealed_assembly is None:
        return (
            None,
            "M06_S_LEG_NOT_ENABLED",
            [
                Diagnostic(
                    code="M06_S_LEG_NOT_ENABLED",
                    field="s_leg_authority",
                    message="S-leg authority binding is not configured (NOT_ENABLED)",
                )
            ],
        )

    # 4. Runtime cryptographic, principal, identity, and validity-window verification
    asm_ok, asm_err = composition_root.verify_sealed_assembly(
        sealed_assembly, cutoff_at=request.cutoff_at
    )
    if not asm_ok:
        return (
            None,
            "M06_S_LEG_ASSEMBLY_UNTRUSTED",
            [
                Diagnostic(
                    code="M06_S_LEG_ASSEMBLY_UNTRUSTED",
                    field="s_leg_assembly",
                    message=asm_err or "trusted composition root assembly verification failed",
                )
            ],
        )

    binding = sealed_assembly.binding
    grant = binding.grant

    # 5. Check semantic_port & grant enabled state
    if semantic_port is None or grant.authority_kind is SlegAuthorityKind.NOT_ENABLED:
        return (
            None,
            "M06_S_LEG_NOT_ENABLED",
            [
                Diagnostic(
                    code="M06_S_LEG_NOT_ENABLED",
                    field="s_leg_authority",
                    message="S-leg authority_kind is NOT_ENABLED or semantic_port is None",
                )
            ],
        )

    if (
        not is_non_blank_str(grant.authority_id)
        or not is_non_blank_str(grant.authority_version)
        or not is_non_blank_str(grant.owner_authorization_record_ref)
    ):
        return (
            None,
            "M06_S_LEG_AUTHORITY_UNVERIFIED",
            [
                Diagnostic(
                    code="M06_S_LEG_AUTHORITY_UNVERIFIED",
                    field="s_leg_authority",
                    message=(
                        "enabled S-leg grant requires non-blank authority_id, "
                        "authority_version, and owner_authorization_record_ref"
                    ),
                )
            ],
        )

    # 6. Invoke authenticated verifier port
    try:
        v_res = binding.verifier.verify_s_leg_authority(
            injected_grant=grant,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            purpose=request.purpose,
        )
    except Exception as exc:
        return (
            None,
            "M06_S_LEG_AUTHORITY_UNVERIFIED",
            [
                Diagnostic(
                    code="M06_S_LEG_AUTHORITY_UNVERIFIED",
                    field="s_leg_verifier",
                    message=f"S-leg authority verifier raised {type(exc).__name__}: {exc}",
                )
            ],
        )

    if v_res is None or not isinstance(v_res, SlegAuthorityVerificationResult):
        return (
            None,
            "M06_S_LEG_AUTHORITY_UNVERIFIED",
            [
                Diagnostic(
                    code="M06_S_LEG_AUTHORITY_UNVERIFIED",
                    field="s_leg_verifier",
                    message="S-leg authority verifier returned None or invalid object",
                )
            ],
        )

    diags = list(v_res.diagnostics)
    vg = v_res.verified_grant
    if (
        v_res.verification_status is not SlegAuthorizationVerificationStatus.VERIFIED_APPROVED
        or v_res.verifier_identity != binding.registered_verifier_identity
        or vg is None
        or not isinstance(vg, VerifiedSlegAuthorityGrant)
        or vg.verification_status is not SlegAuthorizationVerificationStatus.VERIFIED_APPROVED
        or vg.authority_kind is SlegAuthorityKind.NOT_ENABLED
        or vg.authority_kind is not grant.authority_kind
        or vg.authority_id != grant.authority_id
        or vg.authority_version != grant.authority_version
        or vg.rule_version != grant.rule_version
        or vg.owner_authorization_record_ref != grant.owner_authorization_record_ref
        or not is_non_blank_str(vg.owner_authorization_record_ref)
    ):
        diags.append(
            Diagnostic(
                code="M06_S_LEG_AUTHORITY_UNVERIFIED",
                field="s_leg_verifier",
                key=(v_res.verification_status.value,),
                message="S-leg authority verification did not pass VERIFIED_APPROVED exact binding check",
            )
        )
        return (None, "M06_S_LEG_AUTHORITY_UNVERIFIED", diags)

    return (vg, None, diags)


# ---------------------------------------------------------------------------
# C5: Deterministic Invariant Gate (Contract §2.4 & §3.2)
# ---------------------------------------------------------------------------


def validate_s_leg_draft_invariants(
    *,
    draft: SlegSemanticDraft,
    confirmed_catalog: tuple[ConfirmedEvidenceRef, ...],
    isolated_candidate_refs: tuple[IsolatedAuditEvidenceRef, ...],
    isolated_rejected_refs: tuple[IsolatedAuditEvidenceRef, ...],
    max_calls_per_object: int | None,
) -> tuple[bool, list[str], list[Diagnostic]]:
    """C5 pure deterministic validation gate. Zero silent correction or downgrade."""

    reason_codes: list[str] = []
    diags: list[Diagnostic] = []

    # 1. Budget check (OPEN-M06-02 explicit cap if configured)
    if (
        isinstance(draft.calls_consumed, bool)
        or not isinstance(draft.calls_consumed, int)
        or draft.calls_consumed < 0
    ):
        reason_codes.append("M06_S_LEG_EXECUTION_FAILED")
        diags.append(
            Diagnostic(
                code="M06_S_LEG_EXECUTION_FAILED",
                field="calls_consumed",
                message=f"invalid calls_consumed: {draft.calls_consumed!r}",
            )
        )
        return (False, reason_codes, diags)

    if max_calls_per_object is not None and draft.calls_consumed > max_calls_per_object:
        reason_codes.append("M06_S_LEG_BUDGET_EXCEEDED")
        diags.append(
            Diagnostic(
                code="M06_S_LEG_BUDGET_EXCEEDED",
                field="calls_consumed",
                key=(str(draft.calls_consumed), str(max_calls_per_object)),
                message=(
                    f"S-leg calls_consumed ({draft.calls_consumed}) exceeded "
                    f"configured max_calls_per_object ({max_calls_per_object})"
                ),
            )
        )
        return (False, reason_codes, diags)

    # 2. Draft execution status check
    draft_st = _normalize_artifact_status(draft.status)
    if draft_st not in (ArtifactStatus.COMPLETE, ArtifactStatus.UNKNOWN):
        reason_codes.append("M06_S_LEG_EXECUTION_FAILED")
        diags.append(
            Diagnostic(
                code="M06_S_LEG_EXECUTION_FAILED",
                field="draft.status",
                message=f"S-leg draft status invalid or FAILED: {draft.status!r}",
            )
        )
        return (False, reason_codes, diags)

    # 3. Zero market field contamination guard
    market_diags = _check_draft_market_contamination(draft)
    if market_diags:
        reason_codes.append("M06_FORBIDDEN_MARKET_FIELD")
        diags.extend(market_diags)
        return (False, reason_codes, diags)

    # 4. 48-cell triplet & WEAK unique triplet invariant check
    triplet_ok, triplet_code, triplet_msg = validate_triplet_48_cells(
        draft.logic_state,
        draft.logic_level,
        draft.line_classification,
    )
    if not triplet_ok:
        assert triplet_code is not None and triplet_msg is not None
        reason_codes.append(triplet_code)
        diags.append(
            Diagnostic(code=triplet_code, field="logic_triplet", message=triplet_msg)
        )
        return (False, reason_codes, diags)

    # 5. OPEN-M06-04 unfrozen logic_type closed gate (zero silent rewrite!)
    if not LOGIC_TYPE_ENUM_FROZEN:
        if (
            not isinstance(draft.logic_type, str)
            or draft.logic_type != LOGIC_TYPE_UNFROZEN_SLOT_VALUE
        ):
            reason_codes.append("M06_UNFROZEN_LOGIC_TYPE_VIOLATION")
            diags.append(
                Diagnostic(
                    code="M06_UNFROZEN_LOGIC_TYPE_VIOLATION",
                    field="logic_type",
                    key=(str(draft.logic_type),),
                    message=(
                        f"OPEN-M06-04 unfrozen logic_type must be {LOGIC_TYPE_UNFROZEN_SLOT_VALUE!r}, "
                        f"got {draft.logic_type!r}; rejected without silent rewrite"
                    ),
                )
            )
            return (False, reason_codes, diags)

    confirmed_ids = {c.evidence_ref_id for c in confirmed_catalog}
    isolated_ids = {r.audit_ref_id for r in isolated_candidate_refs} | {
        r.audit_ref_id for r in isolated_rejected_refs
    }

    # 6. TRUE supporting evidence non-empty guard
    if draft.logic_state is LogicState.TRUE:
        if len(draft.supporting_evidence_refs) < 1 or any(
            not is_non_blank_str(ref) for ref in draft.supporting_evidence_refs
        ):
            reason_codes.append("M06_TRUE_SUPPORTING_EVIDENCE_MISSING")
            diags.append(
                Diagnostic(
                    code="M06_TRUE_SUPPORTING_EVIDENCE_MISSING",
                    field="supporting_evidence_refs",
                    message="logic_state=TRUE requires >= 1 non-blank confirmed supporting_evidence_ref",
                )
            )
            return (False, reason_codes, diags)

    # 7. FALSE sufficient counter-evidence hard guard
    if draft.logic_state is LogicState.FALSE:
        if (
            len(draft.counter_evidence_refs) < 1
            or any(not is_non_blank_str(ref) for ref in draft.counter_evidence_refs)
            or draft.counter_evidence_sufficiency is not CounterEvidenceSufficiency.SUFFICIENT
            or not is_non_blank_str(draft.counter_evidence_sufficiency_rationale)
        ):
            reason_codes.append("M06_FALSE_COUNTER_EVIDENCE_INSUFFICIENT")
            diags.append(
                Diagnostic(
                    code="M06_FALSE_COUNTER_EVIDENCE_INSUFFICIENT",
                    field="counter_evidence_refs",
                    message=(
                        "logic_state=FALSE requires >= 1 confirmed counter_evidence_ref, "
                        "counter_evidence_sufficiency=SUFFICIENT, and non-blank rationale"
                    ),
                )
            )
            return (False, reason_codes, diags)

    # 8. Evidence reference closure & 1-to-1 polarity mapping consistency check
    for ref in draft.supporting_evidence_refs:
        if ref not in confirmed_ids or ref in isolated_ids:
            reason_codes.append("M06_EVIDENCE_REF_CLOSURE_VIOLATION")
            diags.append(
                Diagnostic(
                    code="M06_EVIDENCE_REF_CLOSURE_VIOLATION",
                    field="supporting_evidence_refs",
                    key=(ref,),
                    message=f"supporting_evidence_ref {ref!r} not in confirmed_evidence_catalog",
                )
            )
            return (False, reason_codes, diags)

    for ref in draft.counter_evidence_refs:
        if ref not in confirmed_ids or ref in isolated_ids:
            reason_codes.append("M06_EVIDENCE_REF_CLOSURE_VIOLATION")
            diags.append(
                Diagnostic(
                    code="M06_EVIDENCE_REF_CLOSURE_VIOLATION",
                    field="counter_evidence_refs",
                    key=(ref,),
                    message=f"counter_evidence_ref {ref!r} not in confirmed_evidence_catalog",
                )
            )
            return (False, reason_codes, diags)

    polarity_map: dict[str, EvidencePolarity] = {}
    for assess in draft.evidence_polarity_assessments:
        if (
            not isinstance(assess, EvidencePolarityAssessment)
            or not isinstance(assess.polarity, EvidencePolarity)
            or assess.evidence_ref_id not in confirmed_ids
            or assess.evidence_ref_id in isolated_ids
            or assess.evidence_ref_id in polarity_map
        ):
            reason_codes.append("M06_EVIDENCE_REF_CLOSURE_VIOLATION")
            diags.append(
                Diagnostic(
                    code="M06_EVIDENCE_REF_CLOSURE_VIOLATION",
                    field="evidence_polarity_assessments",
                    message="evidence_polarity_assessments has invalid, duplicate, or non-confirmed evidence_ref_id",
                )
            )
            return (False, reason_codes, diags)
        polarity_map[assess.evidence_ref_id] = assess.polarity

    if set(polarity_map.keys()) != confirmed_ids:
        reason_codes.append("M06_EVIDENCE_REF_CLOSURE_VIOLATION")
        diags.append(
            Diagnostic(
                code="M06_EVIDENCE_REF_CLOSURE_VIOLATION",
                field="evidence_polarity_assessments",
                message="evidence_polarity_assessments must map confirmed_evidence_catalog 1-to-1",
            )
        )
        return (False, reason_codes, diags)

    for ref in draft.supporting_evidence_refs:
        if polarity_map[ref] not in (EvidencePolarity.SUPPORTING, EvidencePolarity.CONFLICTING):
            reason_codes.append("M06_EVIDENCE_REF_CLOSURE_VIOLATION")
            diags.append(
                Diagnostic(
                    code="M06_EVIDENCE_REF_CLOSURE_VIOLATION",
                    field="evidence_polarity_assessments",
                    key=(ref, polarity_map[ref].value),
                    message=(
                        f"supporting_evidence_ref {ref!r} contradicts polarity "
                        f"{polarity_map[ref].value}"
                    ),
                )
            )
            return (False, reason_codes, diags)

    for ref in draft.counter_evidence_refs:
        if polarity_map[ref] not in (EvidencePolarity.COUNTER, EvidencePolarity.CONFLICTING):
            reason_codes.append("M06_EVIDENCE_REF_CLOSURE_VIOLATION")
            diags.append(
                Diagnostic(
                    code="M06_EVIDENCE_REF_CLOSURE_VIOLATION",
                    field="evidence_polarity_assessments",
                    key=(ref, polarity_map[ref].value),
                    message=(
                        f"counter_evidence_ref {ref!r} contradicts polarity "
                        f"{polarity_map[ref].value}"
                    ),
                )
            )
            return (False, reason_codes, diags)

    return (True, [], [])


# ---------------------------------------------------------------------------
# C6: M12 Context Validation, Save Mapping, Handover & Digest Verifier (Contract §5.3 & §6.3)
# ---------------------------------------------------------------------------


def validate_m12_context_for_m06(
    m12_context: ExecutionContext | None,
    request: IndustryLogicEvalRequest,
) -> tuple[bool, tuple[Diagnostic, ...]]:
    """Validate controlled ExecutionContext & VerifiedCallerPrincipal for M06 RW save (Contract §6.3(1))."""

    if m12_context is None or not isinstance(m12_context, ExecutionContext):
        return (
            False,
            (
                Diagnostic(
                    code="M06_M12_CONTEXT_INVALID",
                    field="m12_context",
                    message="m12_context is required for M12 persistence",
                ),
            ),
        )

    errors: list[str] = []
    principal = m12_context.verified_caller_principal
    if principal is None or not isinstance(principal, VerifiedCallerPrincipal):
        errors.append("verified_caller_principal is missing")
    else:
        if principal.principal_id != M06_PRODUCER_MODULE:
            errors.append(f"principal_id must be {M06_PRODUCER_MODULE!r}")
        if principal.caller_kind is not CallerKind.CORE_PRODUCER:
            errors.append("principal.caller_kind must be CORE_PRODUCER")
        if (
            principal.execution_mode_bound is not ExecutionMode.PRODUCTION_LOCAL
            or principal.execution_mode_bound in READONLY_EXECUTION_MODES
        ):
            errors.append("principal.execution_mode_bound must be PRODUCTION_LOCAL")
        upper = ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND.get(
            principal.caller_kind, frozenset()
        )
        if (
            WritePortKind.RW not in principal.allowed_write_ports
            or not principal.allowed_write_ports.issubset(upper)
        ):
            errors.append("principal.allowed_write_ports lacks RW or exceeds caller_kind bound")
        if M06_PRODUCER_MODULE not in principal.allowed_producer_modules:
            errors.append("principal.allowed_producer_modules lacks M06")
        if M06_ARTIFACT_KIND not in principal.allowed_artifact_kinds_by_module.get(
            M06_PRODUCER_MODULE, frozenset()
        ):
            errors.append("principal.allowed_artifact_kinds_by_module lacks INDUSTRY_LOGIC_EVALUATION")
        if m12_context.caller_id != principal.principal_id:
            errors.append("context.caller_id does not match verified_caller_principal.principal_id")
        if m12_context.caller_kind is not principal.caller_kind:
            errors.append("context.caller_kind does not match verified_caller_principal.caller_kind")
        if m12_context.execution_mode is not principal.execution_mode_bound:
            errors.append("context.execution_mode does not match verified_caller_principal.execution_mode_bound")

    if not is_non_blank_str(m12_context.run_id) or m12_context.run_id != request.run_id:
        errors.append("context.run_id mismatch")
    if not is_non_blank_str(m12_context.correlation_id):
        errors.append("context.correlation_id must be non-blank")
    if m12_context.purpose != request.purpose:
        errors.append("context.purpose mismatch")
    if m12_context.trade_date != request.trade_date:
        errors.append("context.trade_date mismatch")
    if (
        not is_valid_aware_datetime(m12_context.cutoff_at)
        or not is_valid_aware_datetime(request.cutoff_at)
        or to_utc_micro_iso(m12_context.cutoff_at) != to_utc_micro_iso(request.cutoff_at)
    ):
        errors.append("context.cutoff_at UTC mismatch or naive")
    if m12_context.read_semantics != READ_SEMANTICS_PHASE1A:
        errors.append("context.read_semantics must be CURRENT_READ")
    if m12_context.plan_id is not None or m12_context.plan_version is not None:
        errors.append("context.plan_id and plan_version must be None for M06 RW")

    if errors:
        return (
            False,
            (
                Diagnostic(
                    code="M06_M12_CONTEXT_INVALID",
                    field="m12_context",
                    message="; ".join(errors),
                ),
            ),
        )
    return (True, ())


def derive_m06_subject_ref(scope_ref: LegalResearchScopeRef) -> str:
    """Derive canonical M12 subject_ref per Contract §6.3(2)."""

    if scope_ref.scope_source_type is ScopeSourceType.M12_LIVE_MAINLINE or (
        scope_ref.scope_source_type is ScopeSourceType.M05_CANDIDATE
        and scope_ref.m05_identity_classification is IdentityClassification.HISTORICAL_RESTART
    ):
        return f"mainline:{scope_ref.mainline_id}"
    return f"root:{scope_ref.representative_root_id}"


def derive_m06_upstream_pinned_refs(
    result: IndustryLogicEvaluationResult,
) -> tuple[str, ...]:
    """Derive sorted deduplicated upstream_pinned_refs per Contract §6.3(2)."""

    refs = set(result.m04_pinned_refs)
    sr = result.scope_ref
    if sr.scope_source_type is ScopeSourceType.M05_CANDIDATE and sr.m05_pinned_version_ref:
        refs.add(sr.m05_pinned_version_ref)
    elif sr.scope_source_type is ScopeSourceType.M12_LIVE_MAINLINE and sr.m12_live_snapshot_version:
        refs.add(sr.m12_live_snapshot_version)
    return tuple(sorted(refs))


def build_m06_evidence_refs(
    result: IndustryLogicEvaluationResult,
) -> tuple[EvidenceRef, ...]:
    """Build RS-03 EvidenceRef tuple for M06 -> M12 handover (Contract §6.3(2))."""

    cov = result.evidence_coverage_audit
    limit_reasons: list[str] = []
    if cov is not None and cov.has_non_blocking_gap:
        limit_reasons.append("M04 track/window gap or source timestamp precision UNKNOWN")
    if result.timeline is not None and result.timeline.confirmed_evidence_empty:
        limit_reasons.append("confirmed M04 evidence empty")
    if result.s_leg_producer_authority.authority_kind is SlegAuthorityKind.NOT_ENABLED:
        limit_reasons.append("M06 S-leg authority NOT_ENABLED (OPEN-M06-07)")
    limit_note = "; ".join(limit_reasons) if limit_reasons else None

    refs: list[EvidenceRef] = []
    sr = result.scope_ref
    if sr.scope_source_type is ScopeSourceType.M05_CANDIDATE and sr.m05_pinned_version_ref:
        refs.append(
            EvidenceRef(
                evidence_id=f"m06-ev:scope:{sr.m05_pinned_version_ref}",
                source_system="M12_PINNED_M05",
                source_original_id=sr.m05_pinned_version_ref,
                cutoff_at=result.cutoff_at,
                source_quality="OK",
                adapter_or_rule_version=result.m_leg_rule_version,
                license_and_retention_class="INTERNAL_CORE_RESEARCH",
                snapshot_or_stable_ref=sr.m05_pinned_version_ref,
                verification_limit_note=limit_note,
            )
        )
    elif sr.scope_source_type is ScopeSourceType.M12_LIVE_MAINLINE and sr.m12_live_snapshot_version:
        refs.append(
            EvidenceRef(
                evidence_id=f"m06-ev:scope:{sr.m12_live_snapshot_version}",
                source_system="M12_RS05_LIVE_SCOPE",
                source_original_id=sr.m12_live_snapshot_version,
                cutoff_at=result.cutoff_at,
                source_quality="OK",
                adapter_or_rule_version=result.m_leg_rule_version,
                license_and_retention_class="INTERNAL_CORE_RESEARCH",
                snapshot_or_stable_ref=sr.m12_live_snapshot_version,
                verification_limit_note=limit_note,
            )
        )

    for m04_ref in sorted(set(result.m04_pinned_refs)):
        quality = (
            "PARTIAL"
            if (cov is not None and cov.has_non_blocking_gap)
            else (
                "UNKNOWN"
                if result.artifact_status is ArtifactStatus.UNKNOWN
                else (
                    "NOT_EVALUABLE"
                    if result.artifact_status is ArtifactStatus.NOT_EVALUABLE
                    else "OK"
                )
            )
        )
        refs.append(
            EvidenceRef(
                evidence_id=f"m06-ev:m04:{m04_ref}",
                source_system="M12_PINNED_M04",
                source_original_id=m04_ref,
                cutoff_at=result.cutoff_at,
                source_quality=quality,
                adapter_or_rule_version=result.m_leg_rule_version,
                license_and_retention_class="INTERNAL_CORE_RESEARCH",
                snapshot_or_stable_ref=m04_ref,
                verification_limit_note=(
                    limit_note
                    if limit_note is not None
                    else (
                        f"M06 status {result.artifact_status.value}"
                        if quality != "OK"
                        else None
                    )
                ),
            )
        )

    refs.sort(key=lambda e: e.evidence_id)
    return tuple(refs)


def _derive_limitations_and_disclosures(
    result: IndustryLogicEvaluationResult,
) -> tuple[str, ...]:
    items: set[str] = {d.code for d in result.diagnostics}
    items.add("OPEN-M06-01")  # formal_belief_metric_frozen=False
    if result.logic_type == LOGIC_TYPE_UNFROZEN_SLOT_VALUE:
        items.add("OPEN-M06-04")
    if result.s_leg_producer_authority.authority_kind is SlegAuthorityKind.NOT_ENABLED:
        items.add("OPEN-M06-07")
    items.add("OPEN-M06-09")  # VERIFIED_L1_ROOT_ONLY grouping
    return tuple(sorted(items))


def build_m12_artifact_save_request(
    *,
    result: IndustryLogicEvaluationResult,
    m12_context: ExecutionContext,
    evidence_refs: tuple[EvidenceRef, ...],
    upstream_pinned_refs: tuple[str, ...],
    handover_edges: tuple[HandoverEdgeRecord, ...] = (),
    parent_version_ref: str | None = None,
) -> ArtifactSaveRequest:
    """Contract §6.3(2) exact mapping from M06 result to M12 RW ArtifactSaveRequest."""

    if result.scope_ref.scope_source_type is ScopeSourceType.WORKSHOP_SPECIFIED:
        raise ValueError(
            "M06_WORKSHOP_SAVE_POLICY_UNFROZEN: WORKSHOP_SPECIFIED M12 save domain "
            "(RW vs CW) is unfrozen (OPEN-M06-08)"
        )
    if result.read_semantics != READ_SEMANTICS_PHASE1A:
        raise ValueError("PIT_REJECTED or non-CURRENT_READ result must never enter M12")
    if result.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
        raise ValueError("digest_publish_eligibility must never be NOT_PUBLISHED")
    if parent_version_ref is not None and is_forbidden_implicit_version(parent_version_ref):
        raise ValueError(f"invalid parent_version_ref: {parent_version_ref!r}")

    pa = result.s_leg_producer_authority
    parameter_version: str | None = None
    if pa.authority_kind is not SlegAuthorityKind.NOT_ENABLED:
        parameter_version = (
            f"{pa.authority_kind.value}:{pa.authority_id}:"
            f"{pa.authority_version}:{pa.owner_authorization_record_ref}"
        )

    # Ensure submitted payload_envelope has publish_eligibility == digest_publish_eligibility
    envelope = (
        result
        if result.publish_eligibility is result.digest_publish_eligibility
        else replace(result, publish_eligibility=result.digest_publish_eligibility)
    )

    return ArtifactSaveRequest(
        context=m12_context,
        operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW,
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module=M06_PRODUCER_MODULE,
        artifact_kind=M06_ARTIFACT_KIND,
        natural_version_key=result.evaluation_version,
        subject_ref=derive_m06_subject_ref(result.scope_ref),
        trade_date=result.trade_date,
        cutoff_at=result.cutoff_at,
        read_semantics=READ_SEMANTICS_PHASE1A,
        contract_version=result.contract_version,
        rule_version=result.m_leg_rule_version,
        digest_schema_version=DIGEST_SCHEMA_VERSION,
        content_digest=result.content_digest,
        artifact_status=result.artifact_status,  # type: ignore[arg-type]
        digest_publish_eligibility=result.digest_publish_eligibility,  # type: ignore[arg-type]
        payload_envelope=envelope,
        evidence_refs=tuple(sorted(evidence_refs, key=lambda e: e.evidence_id)),
        upstream_pinned_refs=tuple(sorted(set(upstream_pinned_refs))),
        handover_edges=tuple(handover_edges),
        scope_version=result.scope_ref.scope_version,
        parent_version_ref=parent_version_ref,
        parameter_version=parameter_version,
        limitations_and_open_disclosures=_derive_limitations_and_disclosures(result),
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


class M06DigestVerifier(M12DigestVerifierProtocol):
    """M06-DIGEST-v1 verifier implementing M12DigestVerifierProtocol (Contract §5.3(3))."""

    def verify_payload_and_metadata(
        self,
        *,
        request: ArtifactSaveRequest,
    ) -> PayloadIntegrityCheckResult:
        payload = request.payload_envelope
        if type(payload) is not IndustryLogicEvaluationResult:
            return PayloadIntegrityCheckResult(
                is_valid=False,
                verified_digest=None,
                error_code="M12_METADATA_PAYLOAD_MISMATCH",
                diagnostics=(
                    Diagnostic(
                        code="M12_METADATA_PAYLOAD_MISMATCH",
                        message=(
                            f"payload type {type(payload).__name__} is not "
                            "IndustryLogicEvaluationResult"
                        ),
                    ),
                ),
            )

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
                        message="recomputed M06-DIGEST-v1 does not match request or payload content_digest",
                    ),
                ),
            )

        mismatches: list[str] = []
        if payload.scope_ref.scope_source_type is ScopeSourceType.WORKSHOP_SPECIFIED:
            mismatches.append("M06_WORKSHOP_SAVE_POLICY_UNFROZEN")
        if request.operation_channel is not OperationChannel.RW_SAVE:
            mismatches.append("operation_channel != RW_SAVE")
        if request.target_write_port is not WritePortKind.RW:
            mismatches.append("target_write_port != RW")
        if request.asset_category is not AssetCategory.CORE_AUTHORITATIVE:
            mismatches.append("asset_category != CORE_AUTHORITATIVE")
        if request.authority_class is not AuthorityClass.CORE_AUTHORITATIVE_RESEARCH:
            mismatches.append("authority_class != CORE_AUTHORITATIVE_RESEARCH")
        if request.producer_module != M06_PRODUCER_MODULE:
            mismatches.append("producer_module != M06")
        if request.artifact_kind != M06_ARTIFACT_KIND or payload.artifact_kind != M06_ARTIFACT_KIND:
            mismatches.append("artifact_kind != INDUSTRY_LOGIC_EVALUATION")
        if request.subject_ref != derive_m06_subject_ref(payload.scope_ref):
            mismatches.append("subject_ref mismatch")
        if request.trade_date != payload.trade_date:
            mismatches.append("trade_date mismatch")
        if (
            not is_valid_aware_datetime(request.cutoff_at)
            or not is_valid_aware_datetime(payload.cutoff_at)
            or to_utc_micro_iso(request.cutoff_at) != to_utc_micro_iso(payload.cutoff_at)
        ):
            mismatches.append("cutoff_at mismatch")
        if (
            request.read_semantics != READ_SEMANTICS_PHASE1A
            or payload.read_semantics != READ_SEMANTICS_PHASE1A
        ):
            mismatches.append("read_semantics must be CURRENT_READ")
        if request.contract_version != payload.contract_version:
            mismatches.append("contract_version mismatch")
        if request.rule_version != payload.m_leg_rule_version:
            mismatches.append("rule_version mismatch")
        if (
            request.digest_schema_version != DIGEST_SCHEMA_VERSION
            or payload.digest_schema_version != DIGEST_SCHEMA_VERSION
        ):
            mismatches.append("digest_schema_version mismatch")
        if _normalize_artifact_status(request.artifact_status) is not payload.artifact_status:
            mismatches.append("artifact_status mismatch")
        req_pub = _normalize_publish_eligibility(request.digest_publish_eligibility)
        if (
            req_pub is PublishEligibility.NOT_PUBLISHED
            or req_pub is not payload.digest_publish_eligibility
        ):
            mismatches.append("digest_publish_eligibility mismatch or NOT_PUBLISHED")
        if request.natural_version_key != payload.evaluation_version:
            mismatches.append("natural_version_key mismatch")
        if request.scope_version != payload.scope_ref.scope_version:
            mismatches.append("scope_version mismatch")
        if request.plan_id is not None or request.plan_version is not None:
            mismatches.append("plan_id/plan_version must be None for RW")
        if request.contains_formal_state_mutation_intent is not False:
            mismatches.append("contains_formal_state_mutation_intent must be False")

        expected_up = derive_m06_upstream_pinned_refs(payload)
        if tuple(sorted(set(request.upstream_pinned_refs))) != expected_up:
            mismatches.append("upstream_pinned_refs incomplete or mismatch")
        if any(is_forbidden_implicit_version(r) for r in request.upstream_pinned_refs):
            mismatches.append("upstream_pinned_refs contains blank or implicit version token")

        if len(request.evidence_refs) < 1:
            mismatches.append("evidence_refs must be non-empty")
        for ev in request.evidence_refs:
            if (
                not is_non_blank_str(ev.evidence_id)
                or not is_non_blank_str(ev.source_system)
                or not is_non_blank_str(ev.source_original_id)
                or not is_non_blank_str(ev.source_quality)
                or not is_non_blank_str(ev.adapter_or_rule_version)
                or not is_non_blank_str(ev.license_and_retention_class)
                or not is_valid_aware_datetime(ev.cutoff_at)
            ):
                mismatches.append(f"invalid EvidenceRef {ev.evidence_id!r}")

        if mismatches:
            return PayloadIntegrityCheckResult(
                is_valid=False,
                verified_digest=verified_digest,
                error_code="M12_METADATA_PAYLOAD_MISMATCH",
                diagnostics=(
                    Diagnostic(
                        code="M12_METADATA_PAYLOAD_MISMATCH",
                        message="; ".join(mismatches),
                    ),
                ),
            )

        return PayloadIntegrityCheckResult(
            is_valid=True,
            verified_digest=verified_digest,
            error_code=None,
            diagnostics=(),
        )


class M06DigestVerifierRegistry:
    """M06-DIGEST-v1 verifier dispatch registry aligned with Contract §5.3 & OPEN-M12-05."""

    ROUTE_KEY: tuple[str, str, str] = (
        M06_PRODUCER_MODULE,
        M06_ARTIFACT_KIND,
        DIGEST_SCHEMA_VERSION,
    )

    def __init__(self, *, register_frozen_m06: bool = False) -> None:
        self._verifiers: dict[tuple[str, str, str], M12DigestVerifierProtocol] = {}
        if register_frozen_m06:
            self._verifiers[self.ROUTE_KEY] = M06DigestVerifier()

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
                        message=f"digest verifier not registered for route {route_key!r}",
                    ),
                ),
            )
        return verifier.verify_payload_and_metadata(request=request)


def _apply_handover(
    *,
    request: IndustryLogicEvalRequest,
    result: IndustryLogicEvaluationResult,
    is_savable_path: bool,
    handover_port: M06M12HandoverPort | None,
    m12_context: ExecutionContext | None,
    parent_version_ref: str | None,
) -> IndustryLogicEvalRunOutput:
    """C6 9-cell handover state machine (Contract §3.3 Proof D & F10 non-swallowing)."""

    if not is_savable_path or not request.persist_to_m12:
        if result.digest_publish_eligibility is PublishEligibility.WITHHELD:
            outer_pub = PublishEligibility.WITHHELD
        else:
            outer_pub = PublishEligibility.NOT_PUBLISHED
        outer_result = (
            result
            if result.publish_eligibility is outer_pub
            else replace(result, publish_eligibility=outer_pub)
        )
        return IndustryLogicEvalRunOutput(
            result=outer_result,
            job_status=result.artifact_status,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=outer_pub,
            pinned_version_ref=None,
            handover_diagnostics=(),
        )

    def _f10_failure(handover_diags: Sequence[Diagnostic]) -> IndustryLogicEvalRunOutput:
        # Never tamper with artifact_status, digest_publish_eligibility, or content_digest
        outer_result = replace(result, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return IndustryLogicEvalRunOutput(
            result=outer_result,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=_dedup_sort_diagnostics(handover_diags),
        )

    # OPEN-M06-08: WORKSHOP_SPECIFIED save domain unfrozen -> F10
    if request.scope_ref.scope_source_type is ScopeSourceType.WORKSHOP_SPECIFIED:
        return _f10_failure(
            (
                Diagnostic(
                    code="M06_WORKSHOP_SAVE_POLICY_UNFROZEN",
                    field="scope_ref.scope_source_type",
                    message=(
                        "WORKSHOP_SPECIFIED M12 save domain (RW vs CW) is unfrozen "
                        "(OPEN-M06-08); fail-closed F10"
                    ),
                ),
            )
        )

    # Validate controlled m12_context
    ctx_ok, ctx_diags = validate_m12_context_for_m06(m12_context, request)
    if not ctx_ok:
        return _f10_failure(ctx_diags)
    assert m12_context is not None

    if handover_port is None:
        return _f10_failure(
            (
                Diagnostic(
                    code="M06_M12_SAVE_FAILED",
                    field="handover_port",
                    message="persist_to_m12=True requested but handover_port is None",
                ),
            )
        )

    ev_refs = build_m06_evidence_refs(result)
    up_refs = derive_m06_upstream_pinned_refs(result)

    try:
        receipt = handover_port.save_industry_logic_result(
            result,
            m12_context=m12_context,
            evidence_refs=ev_refs,
            upstream_pinned_refs=up_refs,
            handover_edges=(),
            parent_version_ref=parent_version_ref,
        )
    except Exception as exc:
        return _f10_failure(
            (
                Diagnostic(
                    code="M06_M12_SAVE_FAILED",
                    field="handover_port",
                    message=f"M12 save_industry_logic_result raised {type(exc).__name__}: {exc}",
                ),
            )
        )

    if receipt is None or not isinstance(receipt, M06HandoverReceipt):
        return _f10_failure(
            (
                Diagnostic(
                    code="M06_M12_SAVE_FAILED",
                    field="handover_receipt",
                    message="M12 handover returned None or invalid receipt",
                ),
            )
        )

    r_diags = list(receipt.diagnostics)
    rec_save_st = _normalize_save_status(receipt.save_status)

    if rec_save_st is not SaveStatus.SAVED:
        if receipt.error_code == "M12_VERSION_CONFLICT":
            r_diags.append(
                Diagnostic(
                    code="M06_EVALUATION_VERSION_CONFLICT",
                    field="evaluation_version",
                    key=(result.evaluation_version,),
                    message="M12 reported M12_VERSION_CONFLICT for existing evaluation_version",
                )
            )
        else:
            r_diags.append(
                Diagnostic(
                    code="M06_M12_SAVE_FAILED",
                    field="save_status",
                    key=(str(receipt.save_status), str(receipt.error_code)),
                    message=f"M12 handover did not succeed (save_status={receipt.save_status!r}, error_code={receipt.error_code!r})",
                )
            )
        return _f10_failure(r_diags)

    if not is_non_blank_str(receipt.pinned_version_ref):
        r_diags.append(
            Diagnostic(
                code="M06_HANDOVER_BLANK_VERSION_REF",
                field="pinned_version_ref",
                message="M12 returned SAVED with blank or None pinned_version_ref",
            )
        )
        return _f10_failure(r_diags)

    if receipt.echoed_content_digest != result.content_digest:
        r_diags.append(
            Diagnostic(
                code="M06_HANDOVER_DIGEST_MISMATCH",
                field="echoed_content_digest",
                key=(str(receipt.echoed_content_digest), result.content_digest),
                message="M12 echoed_content_digest does not match computed M06-DIGEST-v1",
            )
        )
        return _f10_failure(r_diags)

    # VALID_SAVED_TRIPLE satisfied!
    outer_pub = result.digest_publish_eligibility
    outer_result = (
        result
        if result.publish_eligibility is outer_pub
        else replace(result, publish_eligibility=outer_pub)
    )
    return IndustryLogicEvalRunOutput(
        result=outer_result,
        job_status=result.artifact_status,
        save_status=SaveStatus.SAVED,
        publish_eligibility=outer_pub,
        pinned_version_ref=receipt.pinned_version_ref,
        handover_diagnostics=_dedup_sort_diagnostics(r_diags),
    )


# ---------------------------------------------------------------------------
# M06 -> M08 Projection (Contract §6.2 & U-M06-15)
# ---------------------------------------------------------------------------


def project_to_m08_logic_view(
    *,
    result: IndustryLogicEvaluationResult,
    pinned_version_ref: str | None,
    save_status: SaveStatus,
) -> M06LogicResultView:
    """Exact 1-to-1 25-field projection onto M08 Contract v0.1.1 §2.2 M06LogicResultView."""

    return M06LogicResultView(
        pinned_version_ref=pinned_version_ref,
        save_status=save_status,
        publish_eligibility=result.publish_eligibility,
        artifact_status=result.artifact_status,
        trade_date=result.trade_date,
        cutoff_at=result.cutoff_at,
        evaluation_window_end_date=result.evaluation_window.end_date,
        read_semantics=result.read_semantics,
        scope_source_type=result.scope_ref.scope_source_type.value,
        m05_candidate_set_version=result.scope_ref.m05_candidate_set_version,
        representative_root_id=result.scope_ref.representative_root_id,
        member_root_ids=result.scope_ref.member_root_ids,
        m05_identity_classification=result.scope_ref.m05_identity_classification,
        mainline_id=result.scope_ref.mainline_id,
        logic_state=result.logic_state,
        logic_level=result.logic_level,
        line_classification=result.line_classification,
        logic_type=result.logic_type,
        supporting_evidence_refs=result.supporting_evidence_refs,
        counter_evidence_refs=result.counter_evidence_refs,
        counter_evidence_sufficiency=result.counter_evidence_sufficiency,
        timeline_ref=result.timeline.timeline_ref if result.timeline is not None else None,
        belief_layer_qualitative_refs=result.qualitative_belief.belief_layer_qualitative_refs,
        m04_pinned_refs=result.m04_pinned_refs,
        diagnostics=result.diagnostics,
    )


# ---------------------------------------------------------------------------
# Core Single-Object & Batch Evaluation Pipeline (C1 -> C6)
# ---------------------------------------------------------------------------


def _evaluate_single_internal(
    request: IndustryLogicEvalRequest,
    *,
    upstream_port: M06UpstreamReadPort,
    semantic_port: M06SemanticEvalPort | None,
    handover_port: M06M12HandoverPort | None,
    m12_context: ExecutionContext | None,
    parent_version_ref: str | None,
    composition_root: TrustedM06CompositionRoot | None,
    sealed_assembly: _SealedSlegAssembly | None,
    assembly_untrusted_reason: str | None,
    invoked_via_controlled_evaluator: bool,
) -> IndustryLogicEvalRunOutput:
    try:
        return _evaluate_single_core(
            request,
            upstream_port=upstream_port,
            semantic_port=semantic_port,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
            composition_root=composition_root,
            sealed_assembly=sealed_assembly,
            assembly_untrusted_reason=assembly_untrusted_reason,
            invoked_via_controlled_evaluator=invoked_via_controlled_evaluator,
        )
    except Exception as exc:
        # F1: unexpected internal engine failure
        return IndustryLogicEvalRunOutput(
            result=None,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M06_INTERNAL_ENGINE_FAILED",
                    field="m06_engine",
                    message=f"unexpected M06 internal error: {type(exc).__name__}: {exc}",
                ),
            ),
        )


def _evaluate_single_core(
    request: IndustryLogicEvalRequest,
    *,
    upstream_port: M06UpstreamReadPort,
    semantic_port: M06SemanticEvalPort | None,
    handover_port: M06M12HandoverPort | None,
    m12_context: ExecutionContext | None,
    parent_version_ref: str | None,
    composition_root: TrustedM06CompositionRoot | None,
    sealed_assembly: _SealedSlegAssembly | None,
    assembly_untrusted_reason: str | None,
    invoked_via_controlled_evaluator: bool,
) -> IndustryLogicEvalRunOutput:
    # C1 Step 0: cutoff_at aware check (cannot serialize UTC if naive -> result=None, F2 BLOCKED)
    if not is_valid_aware_datetime(request.cutoff_at):
        return IndustryLogicEvalRunOutput(
            result=None,
            job_status=ArtifactStatus.BLOCKED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M06_INVALID_CUTOFF",
                    field="cutoff_at",
                    message="request.cutoff_at must be a timezone-aware datetime",
                ),
            ),
        )

    m04_refs_all = _collect_all_m04_pinned_refs(request.m04_pinned_refs_by_date)

    # C1 Step 1: Pure local request, window, pinned-ref & scope invariants
    pre_diags, eff_read_semantics = _precheck_request_local(request)
    if pre_diags:
        reason_codes = tuple(sorted({d.code for d in pre_diags}))
        res = _build_rejected_result(
            request=request,
            artifact_status=ArtifactStatus.BLOCKED,
            stage=RejectionStage.PRECHECK_ADMISSION,
            reason_codes=reason_codes,
            detail="C1 precheck admission blocked",
            diagnostics=pre_diags,
            read_semantics=eff_read_semantics,
            stage_statuses=StageStatusAudit(
                admission_status=ArtifactStatus.BLOCKED,
                evidence_timeline_status=ArtifactStatus.NOT_EVALUABLE,
                s_leg_status=ArtifactStatus.NOT_EVALUABLE,
                validation_gate_status=ArtifactStatus.NOT_EVALUABLE,
            ),
            m04_pinned_refs=m04_refs_all,
        )
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=False,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    # C1 Step 2: Upstream scope authority verification
    scope_status, scope_diags = _verify_upstream_scope_authority(request, upstream_port)
    if scope_status is not ArtifactStatus.COMPLETE:
        reason_codes = tuple(sorted({d.code for d in scope_diags}))
        is_failed = scope_status is ArtifactStatus.FAILED
        res = _build_rejected_result(
            request=request,
            artifact_status=scope_status,
            stage=(
                RejectionStage.EVIDENCE_READ_AND_MATCH
                if is_failed
                else RejectionStage.PRECHECK_ADMISSION
            ),
            reason_codes=reason_codes,
            detail=(
                "upstream scope authority read failed"
                if is_failed
                else "upstream scope authority admission blocked"
            ),
            diagnostics=scope_diags,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stage_statuses=StageStatusAudit(
                admission_status=(
                    ArtifactStatus.COMPLETE if is_failed else ArtifactStatus.BLOCKED
                ),
                evidence_timeline_status=(
                    ArtifactStatus.FAILED if is_failed else ArtifactStatus.NOT_EVALUABLE
                ),
                s_leg_status=ArtifactStatus.NOT_EVALUABLE,
                validation_gate_status=ArtifactStatus.NOT_EVALUABLE,
            ),
            m04_pinned_refs=m04_refs_all,
        )
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=False,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    # C2: M04 3-track pinned reads, 216-state aggregation, confirmed/isolated matching
    (
        ev_status,
        read_tech_failed,
        confirmed_catalog,
        isolated_candidates,
        isolated_rejected,
        coverage_audit,
        c2_diags,
    ) = _read_and_match_m04_tracks(request, upstream_port)

    conflict_audit_base = ConflictAndCandidateAudit(
        has_pro_con_conflict=False,
        conflict_summary=None,
        isolated_candidate_refs=isolated_candidates,
        isolated_rejected_refs=isolated_rejected,
        isolated_from_confirmed_pool=True,
    )

    # F4: read port technical failure or M1 (0 usable tracks with FAILED)
    if read_tech_failed or ev_status is ArtifactStatus.FAILED:
        reason_codes = tuple(sorted({d.code for d in c2_diags})) or ("M06_M04_ALL_TRACKS_FAILED",)
        res = _build_rejected_result(
            request=request,
            artifact_status=ArtifactStatus.FAILED,
            stage=RejectionStage.EVIDENCE_READ_AND_MATCH,
            reason_codes=reason_codes,
            detail="M04 evidence read failed or all 3 tracks unavailable with FAILED",
            diagnostics=c2_diags,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stage_statuses=StageStatusAudit(
                admission_status=ArtifactStatus.COMPLETE,
                evidence_timeline_status=ArtifactStatus.FAILED,
                s_leg_status=ArtifactStatus.NOT_EVALUABLE,
                validation_gate_status=ArtifactStatus.NOT_EVALUABLE,
            ),
            m04_pinned_refs=m04_refs_all,
            confirmed_catalog=confirmed_catalog,
            conflict_audit=conflict_audit_base,
            timeline=None,
            coverage_audit=coverage_audit,
        )
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=False,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    # F5: M2 (0 usable tracks, no FAILED, at least 1 BLOCKED — includes Phase 1A day-1 baseline)
    if ev_status is ArtifactStatus.BLOCKED:
        reason_codes = tuple(sorted({d.code for d in c2_diags})) or ("M06_M04_ALL_TRACKS_BLOCKED",)
        res = _build_rejected_result(
            request=request,
            artifact_status=ArtifactStatus.BLOCKED,
            stage=RejectionStage.EVIDENCE_READ_AND_MATCH,
            reason_codes=reason_codes,
            detail="all 3 M04 tracks unavailable with BLOCKED (M2 / F5)",
            diagnostics=c2_diags,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stage_statuses=StageStatusAudit(
                admission_status=ArtifactStatus.COMPLETE,
                evidence_timeline_status=ArtifactStatus.BLOCKED,
                s_leg_status=ArtifactStatus.NOT_EVALUABLE,
                validation_gate_status=ArtifactStatus.NOT_EVALUABLE,
            ),
            m04_pinned_refs=m04_refs_all,
            confirmed_catalog=confirmed_catalog,
            conflict_audit=conflict_audit_base,
            timeline=None,
            coverage_audit=coverage_audit,
        )
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=False,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    # M4 (0 usable tracks, all 3 tracks NOT_EVALUABLE) -> F7 (savable optional audit)
    if ev_status is ArtifactStatus.NOT_EVALUABLE:
        eval_ver = derive_evaluation_version(
            explicit_evaluation_version=request.evaluation_version,
            contract_version=request.contract_version,
            cutoff_at=request.cutoff_at,
            evaluation_window=request.evaluation_window,
            m04_pinned_refs=m04_refs_all,
            m_leg_rule_version=request.m_leg_rule_version,
            member_root_ids=request.scope_ref.member_root_ids,
            representative_root_id=request.scope_ref.representative_root_id,
            verified_authority=None,
            scope_source_type=request.scope_ref.scope_source_type,
            scope_version=request.scope_ref.scope_version,
            trade_date=request.trade_date,
        )
        assert coverage_audit is not None
        tl = build_cross_day_logic_timeline(
            evaluation_version=eval_ver,
            evaluation_window=request.evaluation_window,
            confirmed_catalog=(),
            window_gap_dates=coverage_audit.window_gap_dates,
        )
        res = _build_rejected_result(
            request=request,
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            stage=RejectionStage.EVIDENCE_READ_AND_MATCH,
            reason_codes=("M06_M04_ALL_TRACKS_NOT_EVALUABLE",),
            detail="all 3 M04 tracks are NOT_EVALUABLE (M4 / F7)",
            diagnostics=c2_diags,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stage_statuses=StageStatusAudit(
                admission_status=ArtifactStatus.COMPLETE,
                evidence_timeline_status=ArtifactStatus.NOT_EVALUABLE,
                s_leg_status=ArtifactStatus.NOT_EVALUABLE,
                validation_gate_status=ArtifactStatus.NOT_EVALUABLE,
            ),
            m04_pinned_refs=m04_refs_all,
            confirmed_catalog=(),
            conflict_audit=conflict_audit_base,
            timeline=tl,
            coverage_audit=coverage_audit,
        )
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=True,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    # C4 Step 1: S-leg Trusted Composition Root & Authenticated Verifier Authorization Gate
    verified_grant, auth_fail_code, auth_diags = _authorize_s_leg(
        request=request,
        semantic_port=semantic_port,
        composition_root=composition_root,
        sealed_assembly=sealed_assembly,
        assembly_untrusted_reason=assembly_untrusted_reason,
        invoked_via_controlled_evaluator=invoked_via_controlled_evaluator,
    )

    eval_ver = derive_evaluation_version(
        explicit_evaluation_version=request.evaluation_version,
        contract_version=request.contract_version,
        cutoff_at=request.cutoff_at,
        evaluation_window=request.evaluation_window,
        m04_pinned_refs=m04_refs_all,
        m_leg_rule_version=request.m_leg_rule_version,
        member_root_ids=request.scope_ref.member_root_ids,
        representative_root_id=request.scope_ref.representative_root_id,
        verified_authority=verified_grant,
        scope_source_type=request.scope_ref.scope_source_type,
        scope_version=request.scope_ref.scope_version,
        trade_date=request.trade_date,
    )

    assert coverage_audit is not None
    timeline = build_cross_day_logic_timeline(
        evaluation_version=eval_ver,
        evaluation_window=request.evaluation_window,
        confirmed_catalog=confirmed_catalog,
        window_gap_dates=coverage_audit.window_gap_dates,
    )

    # M3 (0 usable tracks, UNKNOWN): F6a (S authorized -> Cell 48) vs F6b (S unauthorized -> None / WITHHELD)
    if ev_status is ArtifactStatus.UNKNOWN:
        all_diags = [*c2_diags, *auth_diags]
        if verified_grant is None:
            # F6b: UNKNOWN > NOT_EVALUABLE, triplet None, WITHHELD
            r_codes = ["M06_M04_ALL_TRACKS_UNKNOWN"]
            if auth_fail_code is not None:
                r_codes.append(auth_fail_code)
            res = _build_rejected_result(
                request=request,
                artifact_status=ArtifactStatus.UNKNOWN,
                stage=RejectionStage.S_LEG_AUTHORIZATION,
                reason_codes=r_codes,
                detail="all 3 M04 tracks UNKNOWN and S-leg unauthorized (M3 / F6b)",
                diagnostics=all_diags,
                read_semantics=READ_SEMANTICS_PHASE1A,
                stage_statuses=StageStatusAudit(
                    admission_status=ArtifactStatus.COMPLETE,
                    evidence_timeline_status=ArtifactStatus.UNKNOWN,
                    s_leg_status=ArtifactStatus.NOT_EVALUABLE,
                    validation_gate_status=ArtifactStatus.NOT_EVALUABLE,
                ),
                m04_pinned_refs=m04_refs_all,
                confirmed_catalog=confirmed_catalog,
                conflict_audit=conflict_audit_base,
                timeline=timeline,
                coverage_audit=coverage_audit,
            )
            return _apply_handover(
                request=request,
                result=res,
                is_savable_path=True,
                handover_port=handover_port,
                m12_context=m12_context,
                parent_version_ref=parent_version_ref,
            )

        # F6a: S authorized, 0 usable tracks -> deterministic early return Cell 48 (zero S-leg calls!)
        pa_meta = SlegProducerAuthorityMeta(
            authority_kind=verified_grant.authority_kind,
            authority_id=verified_grant.authority_id,
            authority_version=verified_grant.authority_version,
            owner_authorization_record_ref=verified_grant.owner_authorization_record_ref,
            calls_consumed=0,
        )
        qual = QualitativeBeliefOutput(
            belief_layer_qualitative_refs=(f"{eval_ver}:qual:summary",),
            drivers_and_cohesion=None,
            causality_summary=None,
            reasoning_summary="M04三路证据全部为UNKNOWN，无法证实或证伪产业逻辑，确定性早返UNKNOWN",
            line_classification_rationale=None,
            formal_belief_metric_frozen=False,
        )
        tmp = IndustryLogicEvaluationResult(
            artifact_kind=M06_ARTIFACT_KIND,
            evaluation_version=eval_ver,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            evaluation_window=request.evaluation_window,
            scope_ref=request.scope_ref,
            m04_pinned_refs=m04_refs_all,
            read_semantics=READ_SEMANTICS_PHASE1A,
            contract_version=request.contract_version,
            m_leg_rule_version=request.m_leg_rule_version,
            s_leg_producer_authority=pa_meta,
            logic_state=LogicState.UNKNOWN,
            logic_level=LogicLevel.UNKNOWN,
            line_classification=LineClassification.UNKNOWN,
            logic_type=LOGIC_TYPE_UNFROZEN_SLOT_VALUE,
            supporting_evidence_refs=(),
            counter_evidence_refs=(),
            counter_evidence_sufficiency=None,
            counter_evidence_sufficiency_rationale=None,
            evidence_polarity_assessments=(),
            confirmed_evidence_catalog=(),
            conflict_and_candidate_audit=conflict_audit_base,
            timeline=timeline,
            qualitative_belief=qual,
            artifact_status=ArtifactStatus.UNKNOWN,
            digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            rejection_info=RejectionInfo(
                is_rejected=False,
                stage=RejectionStage.NONE,
                reason_codes=(),
                detail=None,
            ),
            evidence_coverage_audit=coverage_audit,
            stage_statuses=StageStatusAudit(
                admission_status=ArtifactStatus.COMPLETE,
                evidence_timeline_status=ArtifactStatus.UNKNOWN,
                s_leg_status=ArtifactStatus.UNKNOWN,
                validation_gate_status=ArtifactStatus.COMPLETE,
            ),
            diagnostics=_dedup_sort_diagnostics(all_diags),
            content_digest="",
            digest_schema_version=DIGEST_SCHEMA_VERSION,
        )
        res = replace(tmp, content_digest=compute_content_digest(tmp))
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=True,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    # M5 / M6 (>= 1 usable track): check S-leg authorization -> F7 if unauthorized
    if verified_grant is None:
        all_diags = [*c2_diags, *auth_diags]
        r_code = auth_fail_code or "M06_S_LEG_NOT_ENABLED"
        res = _build_rejected_result(
            request=request,
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            stage=RejectionStage.S_LEG_AUTHORIZATION,
            reason_codes=(r_code,),
            detail=f"S-leg not enabled or unauthorized ({r_code}); M-leg timeline preserved (F7)",
            diagnostics=all_diags,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stage_statuses=StageStatusAudit(
                admission_status=ArtifactStatus.COMPLETE,
                evidence_timeline_status=ev_status,
                s_leg_status=ArtifactStatus.NOT_EVALUABLE,
                validation_gate_status=ArtifactStatus.NOT_EVALUABLE,
            ),
            m04_pinned_refs=m04_refs_all,
            confirmed_catalog=confirmed_catalog,
            conflict_audit=conflict_audit_base,
            timeline=timeline,
            coverage_audit=coverage_audit,
        )
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=True,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    # C4 Guard 2: Zero confirmed evidence deterministic early return (DO NOT call semantic_port!)
    if timeline.confirmed_evidence_empty:
        all_diags = [
            *c2_diags,
            *auth_diags,
            Diagnostic(
                code="M06_CONFIRMED_EVIDENCE_EMPTY",
                field="confirmed_evidence_catalog",
                key=(request.scope_ref.representative_root_id,),
                message=(
                    "confirmed evidence pool is empty (0 confirmed items); "
                    "deterministic early return UNKNOWN without invoking S-leg"
                ),
            ),
        ]
        pa_meta = SlegProducerAuthorityMeta(
            authority_kind=verified_grant.authority_kind,
            authority_id=verified_grant.authority_id,
            authority_version=verified_grant.authority_version,
            owner_authorization_record_ref=verified_grant.owner_authorization_record_ref,
            calls_consumed=0,
        )
        qual = QualitativeBeliefOutput(
            belief_layer_qualitative_refs=(f"{eval_ver}:qual:summary",),
            drivers_and_cohesion=None,
            causality_summary=None,
            reasoning_summary="确认证据池为空，不得判FALSE或WEAK，确定性早返UNKNOWN",
            line_classification_rationale=None,
            formal_belief_metric_frozen=False,
        )
        tmp = IndustryLogicEvaluationResult(
            artifact_kind=M06_ARTIFACT_KIND,
            evaluation_version=eval_ver,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            evaluation_window=request.evaluation_window,
            scope_ref=request.scope_ref,
            m04_pinned_refs=m04_refs_all,
            read_semantics=READ_SEMANTICS_PHASE1A,
            contract_version=request.contract_version,
            m_leg_rule_version=request.m_leg_rule_version,
            s_leg_producer_authority=pa_meta,
            logic_state=LogicState.UNKNOWN,
            logic_level=LogicLevel.UNKNOWN,
            line_classification=LineClassification.UNKNOWN,
            logic_type=LOGIC_TYPE_UNFROZEN_SLOT_VALUE,
            supporting_evidence_refs=(),
            counter_evidence_refs=(),
            counter_evidence_sufficiency=None,
            counter_evidence_sufficiency_rationale=None,
            evidence_polarity_assessments=(),
            confirmed_evidence_catalog=(),
            conflict_and_candidate_audit=conflict_audit_base,
            timeline=timeline,
            qualitative_belief=qual,
            artifact_status=ArtifactStatus.UNKNOWN,
            digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            rejection_info=RejectionInfo(
                is_rejected=False,
                stage=RejectionStage.NONE,
                reason_codes=(),
                detail=None,
            ),
            evidence_coverage_audit=coverage_audit,
            stage_statuses=StageStatusAudit(
                admission_status=ArtifactStatus.COMPLETE,
                evidence_timeline_status=ev_status,
                s_leg_status=ArtifactStatus.UNKNOWN,
                validation_gate_status=ArtifactStatus.COMPLETE,
            ),
            diagnostics=_dedup_sort_diagnostics(all_diags),
            content_digest="",
            digest_schema_version=DIGEST_SCHEMA_VERSION,
        )
        res = replace(tmp, content_digest=compute_content_digest(tmp))
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=True,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    # C4 Step 2: Invoke controlled S-leg semantic evaluation port
    assert semantic_port is not None
    eval_input = SlegEvaluationInput(
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        evaluation_window=request.evaluation_window,
        scope_ref=request.scope_ref,
        confirmed_evidence_catalog=confirmed_catalog,
        timeline=timeline,
        isolated_audit_context=conflict_audit_base,
        verified_authority=verified_grant,
    )
    try:
        draft = semantic_port.evaluate_industry_logic_semantics(eval_input=eval_input)
    except Exception as exc:
        all_diags = [
            *c2_diags,
            *auth_diags,
            Diagnostic(
                code="M06_S_LEG_EXECUTION_FAILED",
                field="semantic_port",
                message=f"S-leg semantic evaluation raised {type(exc).__name__}: {exc}",
            ),
        ]
        pa_meta = SlegProducerAuthorityMeta(
            authority_kind=verified_grant.authority_kind,
            authority_id=verified_grant.authority_id,
            authority_version=verified_grant.authority_version,
            owner_authorization_record_ref=verified_grant.owner_authorization_record_ref,
            calls_consumed=0,
        )
        res = _build_rejected_result(
            request=request,
            artifact_status=ArtifactStatus.FAILED,
            stage=RejectionStage.S_LEG_EXECUTION,
            reason_codes=("M06_S_LEG_EXECUTION_FAILED",),
            detail="S-leg execution exception (F8)",
            diagnostics=all_diags,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stage_statuses=StageStatusAudit(
                admission_status=ArtifactStatus.COMPLETE,
                evidence_timeline_status=ev_status,
                s_leg_status=ArtifactStatus.FAILED,
                validation_gate_status=ArtifactStatus.NOT_EVALUABLE,
            ),
            m04_pinned_refs=m04_refs_all,
            confirmed_catalog=confirmed_catalog,
            conflict_audit=conflict_audit_base,
            timeline=timeline,
            coverage_audit=coverage_audit,
            s_leg_meta=pa_meta,
            verified_grant_for_version=verified_grant,
        )
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=False,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    if draft is None or not isinstance(draft, SlegSemanticDraft):
        all_diags = [
            *c2_diags,
            *auth_diags,
            Diagnostic(
                code="M06_S_LEG_EXECUTION_FAILED",
                field="semantic_port",
                message="S-leg semantic evaluation returned None or non-SlegSemanticDraft",
            ),
        ]
        pa_meta = SlegProducerAuthorityMeta(
            authority_kind=verified_grant.authority_kind,
            authority_id=verified_grant.authority_id,
            authority_version=verified_grant.authority_version,
            owner_authorization_record_ref=verified_grant.owner_authorization_record_ref,
            calls_consumed=0,
        )
        res = _build_rejected_result(
            request=request,
            artifact_status=ArtifactStatus.FAILED,
            stage=RejectionStage.S_LEG_EXECUTION,
            reason_codes=("M06_S_LEG_EXECUTION_FAILED",),
            detail="S-leg returned invalid draft (F8)",
            diagnostics=all_diags,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stage_statuses=StageStatusAudit(
                admission_status=ArtifactStatus.COMPLETE,
                evidence_timeline_status=ev_status,
                s_leg_status=ArtifactStatus.FAILED,
                validation_gate_status=ArtifactStatus.NOT_EVALUABLE,
            ),
            m04_pinned_refs=m04_refs_all,
            confirmed_catalog=confirmed_catalog,
            conflict_audit=conflict_audit_base,
            timeline=timeline,
            coverage_audit=coverage_audit,
            s_leg_meta=pa_meta,
            verified_grant_for_version=verified_grant,
        )
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=False,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    # C5: Deterministic Invariant Gate (zero silent correction)
    gate_ok, gate_codes, gate_diags = validate_s_leg_draft_invariants(
        draft=draft,
        confirmed_catalog=confirmed_catalog,
        isolated_candidate_refs=isolated_candidates,
        isolated_rejected_refs=isolated_rejected,
        max_calls_per_object=verified_grant.max_calls_per_object,
    )

    calls_used = (
        draft.calls_consumed
        if (isinstance(draft.calls_consumed, int) and not isinstance(draft.calls_consumed, bool) and draft.calls_consumed >= 0)
        else 0
    )
    pa_meta = SlegProducerAuthorityMeta(
        authority_kind=verified_grant.authority_kind,
        authority_id=verified_grant.authority_id,
        authority_version=verified_grant.authority_version,
        owner_authorization_record_ref=verified_grant.owner_authorization_record_ref,
        calls_consumed=calls_used,
    )

    if not gate_ok:
        is_exec_fail = any(
            c in ("M06_S_LEG_EXECUTION_FAILED", "M06_S_LEG_BUDGET_EXCEEDED") for c in gate_codes
        )
        all_diags = [*c2_diags, *auth_diags, *draft.diagnostics, *gate_diags]
        res = _build_rejected_result(
            request=request,
            artifact_status=ArtifactStatus.FAILED,
            stage=(
                RejectionStage.S_LEG_EXECUTION
                if is_exec_fail
                else RejectionStage.INVARIANT_VALIDATION
            ),
            reason_codes=gate_codes,
            detail="C5 invariant gate rejected S-leg draft (zero silent correction, F8)",
            diagnostics=all_diags,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stage_statuses=StageStatusAudit(
                admission_status=ArtifactStatus.COMPLETE,
                evidence_timeline_status=ev_status,
                s_leg_status=(
                    ArtifactStatus.FAILED
                    if is_exec_fail
                    else (_normalize_artifact_status(draft.status) or ArtifactStatus.FAILED)
                ),
                validation_gate_status=(
                    ArtifactStatus.NOT_EVALUABLE if is_exec_fail else ArtifactStatus.FAILED
                ),
            ),
            m04_pinned_refs=m04_refs_all,
            confirmed_catalog=confirmed_catalog,
            conflict_audit=conflict_audit_base,
            timeline=timeline,
            coverage_audit=coverage_audit,
            s_leg_meta=pa_meta,
            verified_grant_for_version=verified_grant,
        )
        return _apply_handover(
            request=request,
            result=res,
            is_savable_path=False,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
        )

    # C5 Passed -> Determine final artifact_status & digest_publish_eligibility (F9a / F9b / F9c / F9d)
    assert draft.logic_state is not None
    assert draft.logic_level is not None
    assert draft.line_classification is not None
    assert draft.logic_type is not None

    all_diags = [*c2_diags, *auth_diags, *draft.diagnostics]

    if draft.logic_state is LogicState.UNKNOWN:
        # F9a (Cell 48)
        final_status = ArtifactStatus.UNKNOWN
        digest_pub = PublishEligibility.PUBLISHABLE_WITH_LIMITS
        s_stage_status = ArtifactStatus.UNKNOWN
        if not any(d.code == "M06_EVIDENCE_INSUFFICIENT_OR_CONFLICT" for d in all_diags):
            all_diags.append(
                Diagnostic(
                    code="M06_EVIDENCE_INSUFFICIENT_OR_CONFLICT",
                    field="logic_state",
                    key=(request.scope_ref.representative_root_id,),
                    message="confirmed evidence insufficient or pro/con conflict unresolved; output UNKNOWN",
                )
            )
    elif draft.logic_state is LogicState.FALSE:
        # F9b (Cell 32): structural logic_type=="UNKNOWN" does NOT degrade FALSE
        s_stage_status = ArtifactStatus.COMPLETE
        if coverage_audit.has_non_blocking_gap:
            final_status = ArtifactStatus.PARTIAL
            digest_pub = PublishEligibility.PUBLISHABLE_WITH_LIMITS
        else:
            final_status = ArtifactStatus.COMPLETE
            digest_pub = PublishEligibility.PUBLISHABLE
    else:
        # LogicState.TRUE (F9c: Cells 4/8; F9d: Cells 1/2/5/6/11)
        s_stage_status = ArtifactStatus.COMPLETE
        line_unknown = draft.line_classification is LineClassification.UNKNOWN
        logic_type_unknown = draft.logic_type == LOGIC_TYPE_UNFROZEN_SLOT_VALUE
        if line_unknown:
            all_diags.append(
                Diagnostic(
                    code="M06_LINE_CLASSIFICATION_UNKNOWN",
                    field="line_classification",
                    key=(request.scope_ref.representative_root_id,),
                    message="line_classification cannot be reliably determined; capped at PARTIAL",
                )
            )
        if logic_type_unknown:
            all_diags.append(
                Diagnostic(
                    code="M06_LOGIC_TYPE_UNFROZEN_UNKNOWN",
                    field="logic_type",
                    key=(request.scope_ref.representative_root_id,),
                    message="logic_type enum unfrozen (OPEN-M06-04); kept at UNKNOWN",
                )
            )
        if coverage_audit.has_non_blocking_gap or line_unknown or logic_type_unknown:
            final_status = ArtifactStatus.PARTIAL
            digest_pub = PublishEligibility.PUBLISHABLE_WITH_LIMITS
        else:
            final_status = ArtifactStatus.COMPLETE
            digest_pub = PublishEligibility.PUBLISHABLE

    conflict_audit_final = ConflictAndCandidateAudit(
        has_pro_con_conflict=bool(draft.has_pro_con_conflict),
        conflict_summary=draft.conflict_summary,
        isolated_candidate_refs=isolated_candidates,
        isolated_rejected_refs=isolated_rejected,
        isolated_from_confirmed_pool=True,
    )
    qual = QualitativeBeliefOutput(
        belief_layer_qualitative_refs=(f"{eval_ver}:qual:summary",),
        drivers_and_cohesion=draft.drivers_and_cohesion,
        causality_summary=draft.causality_summary,
        reasoning_summary=draft.reasoning_summary,
        line_classification_rationale=draft.line_classification_rationale,
        formal_belief_metric_frozen=False,
    )

    tmp = IndustryLogicEvaluationResult(
        artifact_kind=M06_ARTIFACT_KIND,
        evaluation_version=eval_ver,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        evaluation_window=request.evaluation_window,
        scope_ref=request.scope_ref,
        m04_pinned_refs=m04_refs_all,
        read_semantics=READ_SEMANTICS_PHASE1A,
        contract_version=request.contract_version,
        m_leg_rule_version=request.m_leg_rule_version,
        s_leg_producer_authority=pa_meta,
        logic_state=draft.logic_state,
        logic_level=draft.logic_level,
        line_classification=draft.line_classification,
        logic_type=draft.logic_type,
        supporting_evidence_refs=tuple(sorted(set(draft.supporting_evidence_refs))),
        counter_evidence_refs=tuple(sorted(set(draft.counter_evidence_refs))),
        counter_evidence_sufficiency=draft.counter_evidence_sufficiency,
        counter_evidence_sufficiency_rationale=draft.counter_evidence_sufficiency_rationale,
        evidence_polarity_assessments=tuple(
            sorted(draft.evidence_polarity_assessments, key=lambda p: p.evidence_ref_id)
        ),
        confirmed_evidence_catalog=confirmed_catalog,
        conflict_and_candidate_audit=conflict_audit_final,
        timeline=timeline,
        qualitative_belief=qual,
        artifact_status=final_status,
        digest_publish_eligibility=digest_pub,
        publish_eligibility=digest_pub,
        rejection_info=RejectionInfo(
            is_rejected=False,
            stage=RejectionStage.NONE,
            reason_codes=(),
            detail=None,
        ),
        evidence_coverage_audit=coverage_audit,
        stage_statuses=StageStatusAudit(
            admission_status=ArtifactStatus.COMPLETE,
            evidence_timeline_status=ev_status,
            s_leg_status=s_stage_status,
            validation_gate_status=ArtifactStatus.COMPLETE,
        ),
        diagnostics=_dedup_sort_diagnostics(all_diags),
        content_digest="",
        digest_schema_version=DIGEST_SCHEMA_VERSION,
    )
    res = replace(tmp, content_digest=compute_content_digest(tmp))
    return _apply_handover(
        request=request,
        result=res,
        is_savable_path=True,
        handover_port=handover_port,
        m12_context=m12_context,
        parent_version_ref=parent_version_ref,
    )


def aggregate_batch_statuses(
    results: Sequence[IndustryLogicEvalRunOutput],
) -> tuple[ArtifactStatus, ArtifactStatus]:
    """16-combination + FAILED-dominance batch aggregation (Contract §3.3 Proof D(2)).

    Returns (batch_status, job_status).
    """

    if not results:
        return (ArtifactStatus.NOT_EVALUABLE, ArtifactStatus.NOT_EVALUABLE)

    compute_statuses: list[ArtifactStatus] = [
        (r.result.artifact_status if r.result is not None else r.job_status)
        for r in results
    ]
    any_job_failed = any(r.job_status is ArtifactStatus.FAILED for r in results)
    any_compute_failed = any(st is ArtifactStatus.FAILED for st in compute_statuses)

    if any_compute_failed:
        return (ArtifactStatus.FAILED, ArtifactStatus.FAILED)

    has_definitive = any(
        st in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL) for st in compute_statuses
    )
    has_unknown = any(st is ArtifactStatus.UNKNOWN for st in compute_statuses)
    has_ne = any(st is ArtifactStatus.NOT_EVALUABLE for st in compute_statuses)
    has_blocked = any(st is ArtifactStatus.BLOCKED for st in compute_statuses)

    if has_definitive:
        if (
            not has_unknown
            and not has_ne
            and not has_blocked
            and all(st is ArtifactStatus.COMPLETE for st in compute_statuses)
        ):
            batch_status = ArtifactStatus.COMPLETE
        else:
            batch_status = ArtifactStatus.PARTIAL
    elif has_unknown:
        batch_status = ArtifactStatus.UNKNOWN
    elif has_blocked:
        # 0001 (BLOCKED only) or 0011 (BLOCKED + NOT_EVALUABLE) -> BLOCKED > NOT_EVALUABLE
        batch_status = ArtifactStatus.BLOCKED
    else:
        # 0010 (NOT_EVALUABLE only)
        batch_status = ArtifactStatus.NOT_EVALUABLE

    job_status = ArtifactStatus.FAILED if any_job_failed else batch_status
    return (batch_status, job_status)


def _evaluate_batch_internal(
    request: IndustryLogicBatchEvalRequest,
    *,
    upstream_port: M06UpstreamReadPort,
    semantic_port: M06SemanticEvalPort | None,
    handover_port: M06M12HandoverPort | None,
    m12_context: ExecutionContext | None,
    composition_root: TrustedM06CompositionRoot | None,
    sealed_assembly: _SealedSlegAssembly | None,
    assembly_untrusted_reason: str | None,
    invoked_via_controlled_evaluator: bool,
) -> IndustryLogicBatchEvalRunOutput:
    # F3: legal empty target set (0 objects)
    if len(request.targets) == 0:
        return IndustryLogicBatchEvalRunOutput(
            run_id=request.run_id,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            batch_status=ArtifactStatus.NOT_EVALUABLE,
            job_status=ArtifactStatus.NOT_EVALUABLE,
            results=(),
            batch_diagnostics=(
                Diagnostic(
                    code="M06_EMPTY_BATCH_TARGETS",
                    field="targets",
                    message="batch target list is empty (legal empty F3 -> NOT_EVALUABLE)",
                ),
            ),
        )

    outputs: list[IndustryLogicEvalRunOutput] = []
    for target in request.targets:
        out = _evaluate_single_internal(
            target,
            upstream_port=upstream_port,
            semantic_port=semantic_port,
            handover_port=handover_port,
            m12_context=m12_context,
            parent_version_ref=None,
            composition_root=composition_root,
            sealed_assembly=sealed_assembly,
            assembly_untrusted_reason=assembly_untrusted_reason,
            invoked_via_controlled_evaluator=invoked_via_controlled_evaluator,
        )
        outputs.append(out)

    batch_status, job_status = aggregate_batch_statuses(outputs)
    return IndustryLogicBatchEvalRunOutput(
        run_id=request.run_id,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        batch_status=batch_status,
        job_status=job_status,
        results=tuple(outputs),
        batch_diagnostics=(),
    )


# ---------------------------------------------------------------------------
# Controlled Evaluator Implementation & Public Entrypoints (Contract §2.3 & DEV-M06-01)
# ---------------------------------------------------------------------------


class ControlledM06EvaluatorImpl(ControlledM06Evaluator):
    """Concrete ControlledM06Evaluator assembled by TrustedM06CompositionRoot.

    Public methods strictly omit s_leg_authority_grant / s_leg_authority_verifier parameters.
    Direct instantiation outside TrustedM06CompositionRoot without a valid sealed assembly
    always fails closed (M06_S_LEG_ASSEMBLY_UNTRUSTED / NOT_EVALUABLE / WITHHELD).
    """

    def __init__(
        self,
        *,
        upstream_port: M06UpstreamReadPort,
        semantic_port: M06SemanticEvalPort | None = None,
        handover_port: M06M12HandoverPort | None = None,
        _composition_root: TrustedM06CompositionRoot | None = None,
        _sealed_assembly: _SealedSlegAssembly | None = None,
        _assembly_untrusted_reason: str | None = None,
    ) -> None:
        self._upstream_port = upstream_port
        self._semantic_port = semantic_port
        self._handover_port = handover_port
        self._composition_root = _composition_root
        self._sealed_assembly = _sealed_assembly
        self._assembly_untrusted_reason = _assembly_untrusted_reason

    def evaluate_industry_logic(
        self,
        request: IndustryLogicEvalRequest,
        *,
        m12_context: ExecutionContext | None = None,
        parent_version_ref: str | None = None,
    ) -> IndustryLogicEvalRunOutput:
        return _evaluate_single_internal(
            request,
            upstream_port=self._upstream_port,
            semantic_port=self._semantic_port,
            handover_port=self._handover_port,
            m12_context=m12_context,
            parent_version_ref=parent_version_ref,
            composition_root=self._composition_root,
            sealed_assembly=self._sealed_assembly,
            assembly_untrusted_reason=self._assembly_untrusted_reason,
            invoked_via_controlled_evaluator=True,
        )

    def evaluate_industry_logic_batch(
        self,
        request: IndustryLogicBatchEvalRequest,
        *,
        m12_context: ExecutionContext | None = None,
    ) -> IndustryLogicBatchEvalRunOutput:
        return _evaluate_batch_internal(
            request,
            upstream_port=self._upstream_port,
            semantic_port=self._semantic_port,
            handover_port=self._handover_port,
            m12_context=m12_context,
            composition_root=self._composition_root,
            sealed_assembly=self._sealed_assembly,
            assembly_untrusted_reason=self._assembly_untrusted_reason,
            invoked_via_controlled_evaluator=True,
        )


def evaluate_industry_logic(
    request: IndustryLogicEvalRequest,
    *,
    upstream_port: M06UpstreamReadPort,
    semantic_port: M06SemanticEvalPort | None = None,
    handover_port: M06M12HandoverPort | None = None,
    m12_context: ExecutionContext | None = None,
    parent_version_ref: str | None = None,
) -> IndustryLogicEvalRunOutput:
    """Unprivileged public entrypoint (Contract §2.3 & DEV-M06-01).

    Structurally omits s_leg_authority_grant / s_leg_authority_verifier; S-leg always fails
    closed (NOT_EVALUABLE / WITHHELD) unless invoked via TrustedM06CompositionRoot-assembled
    ControlledM06Evaluator.
    """

    return _evaluate_single_internal(
        request,
        upstream_port=upstream_port,
        semantic_port=semantic_port,
        handover_port=handover_port,
        m12_context=m12_context,
        parent_version_ref=parent_version_ref,
        composition_root=None,
        sealed_assembly=None,
        assembly_untrusted_reason=None,
        invoked_via_controlled_evaluator=False,
    )


def evaluate_industry_logic_batch(
    request: IndustryLogicBatchEvalRequest,
    *,
    upstream_port: M06UpstreamReadPort,
    semantic_port: M06SemanticEvalPort | None = None,
    handover_port: M06M12HandoverPort | None = None,
    m12_context: ExecutionContext | None = None,
) -> IndustryLogicBatchEvalRunOutput:
    """Unprivileged public batch entrypoint (Contract §2.3 & DEV-M06-01)."""

    return _evaluate_batch_internal(
        request,
        upstream_port=upstream_port,
        semantic_port=semantic_port,
        handover_port=handover_port,
        m12_context=m12_context,
        composition_root=None,
        sealed_assembly=None,
        assembly_untrusted_reason=None,
        invoked_via_controlled_evaluator=False,
    )


__all__ = [
    "CANONICAL_TRACK_ORDER",
    "ControlledM06EvaluatorImpl",
    "M06DigestVerifier",
    "M06DigestVerifierRegistry",
    "M06_OPEN_ITEMS",
    "STATUS_SEVERITY",
    "TrustedM06CompositionRoot",
    "TrustedSlegVerifierRegistration",
    "aggregate_batch_statuses",
    "aggregate_m04_three_track_statuses",
    "build_cross_day_logic_timeline",
    "build_digest_preimage",
    "check_draft_market_contamination",
    "build_evaluation_version_seed",
    "build_m06_evidence_refs",
    "build_m12_artifact_save_request",
    "compute_content_digest",
    "derive_evaluation_version",
    "derive_m06_subject_ref",
    "derive_m06_upstream_pinned_refs",
    "evaluate_industry_logic",
    "evaluate_industry_logic_batch",
    "is_forbidden_implicit_version",
    "is_valid_aware_datetime",
    "max_artifact_status",
    "project_to_m08_logic_view",
    "serialize_digest_preimage",
    "to_utc_micro_iso",
    "validate_m12_context_for_m06",
    "validate_s_leg_draft_invariants",
    "validate_triplet_48_cells",
]
