"""Stage-3 M08 M12 verifier closure (approval 7673494118 items 2 and 4).

Real M08 batches from the real pure engine into the real digest registry;
zero doubles of any layer, no database.
"""

from __future__ import annotations

from dataclasses import replace
import hashlib
import unittest

from core.contracts.m05 import ArtifactStatus, PublishEligibility
from core.contracts.m08 import (
    CONTRACT_VERSION_M08,
    DIGEST_SCHEMA_VERSION,
    M08_ARTIFACT_KIND,
    M08_STAGE3_REQUIRED_LIMITATIONS,
    M08_SUBJECT_REF,
    RULE_VERSION_DEFAULT,
    CandidateEvalBinding,
    M08PureInputBundle,
    PinnedM06ReadResult,
    PinnedM07ReadResult,
)
from core.contracts.m12 import (
    ArtifactSaveRequest,
    AssetCategory,
    AuthorityClass,
    CallerKind,
    DependencyHandoverVerdict,
    EvidenceRef,
    ExecutionContext,
    ExecutionMode,
    HandoverEdgeKind,
    HandoverEdgeRecord,
    OperationChannel,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from engines.decision_engine.m08_mainline_adjudication import (
    evaluate_mainline_adjudication_from_inputs,
)
from engines.support_engine.m12_collaboration import default_digest_verifiers
from tests.unit.test_m08_contract import (
    _build_golden_inputs,
    _make_cluster,
    _make_m05_read,
    _make_m05_set,
    _make_m06_view,
    _make_m07_view,
    _make_req,
)


def _evidence(module: str, ref: str, cutoff, quality: str = "COMPLETE"):
    return EvidenceRef(
        evidence_id=f"m08-ev:{module}:{ref}",
        source_system=f"M12_PINNED_{module.upper()}",
        source_original_id=ref,
        cutoff_at=cutoff,
        source_quality=quality,
        adapter_or_rule_version=RULE_VERSION_DEFAULT,
        license_and_retention_class="INTERNAL_CORE_RESEARCH",
        snapshot_or_stable_ref=ref,
        content_hash=hashlib.sha256(ref.encode("utf-8")).hexdigest(),
    )


def _request(batch, inputs, **over):
    """inputs: tuple of (module, pinned_ref) actually bound for this batch."""
    principal = VerifiedCallerPrincipal(
        principal_id="M08",
        caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.RW}),
        allowed_producer_modules=frozenset({"M08"}),
        allowed_artifact_kinds_by_module={"M08": frozenset({M08_ARTIFACT_KIND})},
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}),
    )
    context = ExecutionContext(
        run_id=batch.run_id,
        correlation_id=batch.run_id,
        verified_caller_principal=principal,
        caller_id="M08",
        caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode=ExecutionMode.PRODUCTION_LOCAL,
        trade_date=batch.trade_date,
        cutoff_at=batch.cutoff_at,
        read_semantics="CURRENT_READ",
        purpose="E2E_STAGE3_20261203_INTERNAL",
    )
    base = dict(
        context=context,
        operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW,
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module="M08",
        artifact_kind=M08_ARTIFACT_KIND,
        natural_version_key=batch.adjudication_version,
        subject_ref=M08_SUBJECT_REF,
        target_scope_key="MARKET_WIDE",
        trade_date=batch.trade_date,
        cutoff_at=batch.cutoff_at,
        read_semantics="CURRENT_READ",
        contract_version=CONTRACT_VERSION_M08,
        rule_version=RULE_VERSION_DEFAULT,
        digest_schema_version=DIGEST_SCHEMA_VERSION,
        content_digest=batch.content_digest,
        artifact_status=batch.artifact_status,
        digest_publish_eligibility=batch.digest_publish_eligibility,
        payload_envelope=batch,
        evidence_refs=tuple(
            _evidence(m, ref, batch.cutoff_at) for m, ref in inputs),
        upstream_pinned_refs=tuple(sorted({ref for _, ref in inputs})),
        handover_edges=(),
        scope_version=batch.m05_candidate_set_version,
        parent_version_ref=None,
        parameter_version=None,
        limitations_and_open_disclosures=M08_STAGE3_REQUIRED_LIMITATIONS,
    )
    return ArtifactSaveRequest(**{**base, **over})


def _golden():
    req, bundle = _build_golden_inputs()
    batch = evaluate_mainline_adjudication_from_inputs(req, bundle).batch_result
    assert batch is not None
    # Pre-save shape: outer eligibility equals the digest eligibility.
    batch = replace(batch, publish_eligibility=batch.digest_publish_eligibility)
    inputs = [("m05", batch.m05_pinned_version_ref)]
    for dec in batch.decisions:
        if dec.m06_pinned_version_ref:
            inputs.append(("m06", dec.m06_pinned_version_ref))
        if dec.m07_pinned_version_ref:
            inputs.append(("m07", dec.m07_pinned_version_ref))
    return batch, tuple(inputs)


class M08Stage3VerifierTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = default_digest_verifiers()
        self.batch, self.inputs = _golden()
        self.req = _request(self.batch, self.inputs)

    def test_valid_golden_and_blocked_withheld_batches(self) -> None:
        ok = self.registry.verify(self.req)
        self.assertTrue(ok.is_valid, ok.diagnostics)
        self.assertEqual(self.batch.content_digest, ok.verified_digest)
        self.assertIn(
            ("M08", "M08-DIGEST-v1", M08_ARTIFACT_KIND),
            self.registry.registered_routes())
        self.assertNotIn(("M08", "M08-DIGEST-v1", None),
                         self.registry.registered_routes())

        # BLOCKED/WITHHELD keeps its original state; business state is not
        # a save gate.
        m06 = replace(_make_m06_view("1"),
                      publish_eligibility=PublishEligibility.WITHHELD)
        m07 = _make_m07_view("1")
        out = evaluate_mainline_adjudication_from_inputs(
            _make_req(bindings=(CandidateEvalBinding(
                "1", m06.pinned_version_ref, m07.pinned_version_ref),)),
            M08PureInputBundle(
                m05_read_result=_make_m05_read(_make_m05_set((_make_cluster("1"),))),
                m06_reads_by_ref=((
                    m06.pinned_version_ref or "",
                    PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06)),),
                m07_reads_by_ref=((
                    m07.pinned_version_ref or "",
                    PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07)),),
            ),
        )
        assert out.batch_result is not None
        blocked = replace(
            out.batch_result,
            publish_eligibility=out.batch_result.digest_publish_eligibility)
        self.assertEqual(ArtifactStatus.BLOCKED, blocked.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD,
                         blocked.digest_publish_eligibility)
        result = self.registry.verify(_request(blocked, (
            ("m05", blocked.m05_pinned_version_ref),
            ("m06", m06.pinned_version_ref),
            ("m07", m07.pinned_version_ref),
        )))
        self.assertTrue(result.is_valid, result.diagnostics)

    def test_closed_attribution_counterexamples(self) -> None:
        req = self.req
        edge = HandoverEdgeRecord(
            edge_id="edge-1", issued_by_coordinator_id="coord-1",
            bound_consumer_node_id="M08", bound_principal_id="M08",
            bound_correlation_id=self.batch.run_id,
            edge_kind=HandoverEdgeKind.REQUIRED, opt_fail_policy=None,
            source_channel="PINNED_ASSET",
            asset_category=AssetCategory.CORE_AUTHORITATIVE,
            authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            producer_module="M05", artifact_kind="FIXED_CANDIDATE_SET",
            requested_ref=self.batch.m05_pinned_version_ref,
            echoed_ref=self.batch.m05_pinned_version_ref,
            upstream_content_digest="0" * 64,
            read_status=ArtifactStatus.COMPLETE,
            upstream_artifact_status=ArtifactStatus.PARTIAL,
            upstream_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            upstream_has_coexisting_not_evaluable=None,
            coexisting_ne_present=False, consumption_cap_reasons=(),
            verdict=DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE,
            reason_codes=(),
        )
        without_m05 = tuple(
            (m, r) for m, r in self.inputs if m != "m05")
        cases = {
            "subject": replace(req, subject_ref="market:other"),
            "target": replace(req, target_scope_key="1"),
            "contract": replace(req, contract_version="M08-v0.1"),
            "rule": replace(req, rule_version="M08-v9"),
            "natural_key": replace(req, natural_version_key="other"),
            "scope": replace(req, scope_version="m05-other-v9"),
            "parent": replace(req, parent_version_ref="m12:m08:old"),
            "parameter": replace(req, parameter_version="p1"),
            "edges": replace(req, handover_edges=(edge,)),
            "missing_disclosure": replace(
                req,
                limitations_and_open_disclosures=tuple(
                    x for x in M08_STAGE3_REQUIRED_LIMITATIONS
                    if x != "HANDOVER_EDGES_NOT_ISSUED_STAGE3")),
            "missing_c4_disclosure": replace(
                req,
                limitations_and_open_disclosures=tuple(
                    x for x in M08_STAGE3_REQUIRED_LIMITATIONS
                    if x != "C4_CREDIBLE_UNKNOWN_PROTOCOL_STAGE3")),
            "unsorted_limitations": replace(
                req,
                limitations_and_open_disclosures=tuple(
                    reversed(M08_STAGE3_REQUIRED_LIMITATIONS))),
            "upstream_unsorted": replace(
                req,
                upstream_pinned_refs=tuple(reversed(req.upstream_pinned_refs))),
            "upstream_duplicate": replace(
                req,
                upstream_pinned_refs=(
                    *req.upstream_pinned_refs, req.upstream_pinned_refs[-1])),
            "upstream_missing_m05": _request(self.batch, without_m05),
            "evidence_missing": replace(req, evidence_refs=req.evidence_refs[:-1]),
            "evidence_wrong_ref": replace(
                req,
                evidence_refs=(
                    *req.evidence_refs[:-1],
                    _evidence("m07", "m12:m07:other", self.batch.cutoff_at))),
            "evidence_bad_hash": replace(
                req,
                evidence_refs=(
                    replace(req.evidence_refs[0], content_hash="not-a-digest"),
                    *req.evidence_refs[1:])),
            "evidence_wrong_system": replace(
                req,
                evidence_refs=(
                    replace(req.evidence_refs[0], source_system="TUSHARE"),
                    *req.evidence_refs[1:])),
            "evidence_wrong_quality": replace(
                req,
                evidence_refs=(
                    replace(req.evidence_refs[0], source_quality="OK"),
                    *req.evidence_refs[1:])),
            "rw_extension": replace(req, stale_flag=True),
            "formal_intent": replace(
                req, contains_formal_state_mutation_intent=True),
            "outer_not_published": replace(
                req,
                payload_envelope=replace(
                    self.batch,
                    publish_eligibility=PublishEligibility.NOT_PUBLISHED)),
        }
        for name, bad in cases.items():
            with self.subTest(case=name):
                result = self.registry.verify(bad)
                self.assertFalse(result.is_valid, name)
                self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH", result.error_code)
        # Exact-kind route: another kind has no kind=None fallback.
        result = self.registry.verify(replace(req, artifact_kind="OTHER_KIND"))
        self.assertFalse(result.is_valid)
        self.assertEqual("M12_DIGEST_VERIFIER_UNFROZEN", result.error_code)


if __name__ == "__main__":
    unittest.main()
