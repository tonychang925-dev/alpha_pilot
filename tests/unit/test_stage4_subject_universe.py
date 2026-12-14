"""阶段4包 B-universe：M05 封闭全集谓词与迁移纯逻辑离线验收。

零 mock/替身/fake：真实 contracts DTO 构造行、真实 snapshot fixture
哈希、真实 M05-DIGEST-v2 ``compute_content_digest`` 重算、全集/分区
摘要在本文件独立 hashlib 前镜像重算。样本基数不进判据：正向用任意
小基数与空集证明代码未硬编码样本计数。畸形探针沿现行 M14 测试先例
以 ``object.__setattr__`` 构造构造时点后被篡改的真实 DTO。
"""

from __future__ import annotations

import hashlib
import json
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    CONTRACT_VERSION_M05, DIGEST_SCHEMA_VERSION, READ_SEMANTICS_PHASE1A,
    RULE_VERSION_DEFAULT, AggregationEvidence, ArtifactStatus as AS,
    CandidateCluster, DownstreamDispatchEligibility as EL, FixedCandidateSet,
    IdentityClassification as IC, PublishEligibility as PE, RawHotspotRef,
)
from core.contracts.m12 import (
    AssetCategory, AssetDescriptor, AuthorityClass, SnapshotDomain,
    WritePortKind,
)
from core.contracts.m14 import (
    SubjectUniverseCompletenessProofKind as PK,
    SubjectUniverseFieldCompletenessSpec, SubjectUniverseSourceKind as SK,
    SubjectUniverseSourceSpec,
)
from engines.support_engine.subject_universe import (
    M05_UNIVERSE_PREDICATE_ID, M05_UNIVERSE_PREDICATE_VERSION,
    M05_UNIVERSE_SOURCE_NODE_ID, M05_UNIVERSE_SUBJECT_ID_FIELD_PATH,
    SubjectUniverseSourceFacts, admit_subject_universe,
    evaluate_m05_candidate_universe, extract_subject_ids, parse_subject_path,
    proof_structure_ok,
)
from engines.theme_engine.m05_hotspot_discovery import compute_content_digest
from tests.unit.snapshot_fixtures import snapshot_view

DAY = date(2026, 12, 3)
TZ8 = timezone(timedelta(hours=8))
CUTOFF = datetime(2026, 12, 3, 23, 59, 59, tzinfo=TZ8)
BATCH = "hot-20261203-01"
VERSION = "m05-20261203-v1-stage4universe"
PREDICATE_DIGEST = hashlib.sha256(
    b"AP-M05-CANDIDATE-UNIVERSE-COMPLETE v0.1 test registry text").hexdigest()

_ELIGIBILITY = {
    IC.FIRST_TIME: EL.ELIGIBLE_FOR_EVALUATION,
    IC.HISTORICAL_RESTART: EL.ELIGIBLE_FOR_EVALUATION,
    IC.LIVE_EXISTING: EL.SKIPPED_LIVE_EXISTING,
    IC.BLOCKED: EL.STOPPED_BLOCKED,
}


def candidate(root: str, identity: IC = IC.FIRST_TIME) -> CandidateCluster:
    return CandidateCluster(
        representative_root_id=root,
        member_root_ids=(root,),
        aggregation_evidence=AggregationEvidence(raw_hotspot_refs=(
            RawHotspotRef(root, "official_hotspot_rank", BATCH, root,
                          (root,), ((root,),)),)),
        identity_classification=identity,
        resolved_mainline_id=None if identity in (IC.FIRST_TIME, IC.BLOCKED)
        else f"ML-{root}",
        downstream_dispatch_eligibility=_ELIGIBILITY[identity])


def resign(payload: FixedCandidateSet) -> FixedCandidateSet:
    """真实 M05-DIGEST-v2 重算后回填（前镜像不含 content_digest 自身）。"""
    return replace(payload, content_digest=compute_content_digest(payload))


def make_payload(candidates=None, **kw) -> FixedCandidateSet:
    base = dict(
        trade_date=DAY, cutoff_at=CUTOFF, run_id="stage4-universe-unit",
        rule_version=RULE_VERSION_DEFAULT, candidate_set_version=VERSION,
        parent_candidate_set_version=None, hotspot_batch_id=BATCH,
        directory_view=snapshot_view(), read_semantics=READ_SEMANTICS_PHASE1A,
        artifact_status=AS.PARTIAL,
        digest_publish_eligibility=PE.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=PE.PUBLISHABLE_WITH_LIMITS,
        candidates=(candidate("3003", IC.LIVE_EXISTING), candidate("1001"),
                    candidate("2002", IC.HISTORICAL_RESTART), candidate("1002"))
        if candidates is None else candidates,
        unmapped_hotspots=(), content_digest="0" * 64,
        diagnostics=(Diagnostic("M05_UNIT", "constructed row"),),
        digest_schema_version=DIGEST_SCHEMA_VERSION)
    return resign(FixedCandidateSet(**{**base, **kw}))


def make_descriptor(payload: FixedCandidateSet, **kw) -> AssetDescriptor:
    base = dict(
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        write_port=WritePortKind.RW, producer_module="M05",
        artifact_kind="FIXED_CANDIDATE_SET",
        natural_version_key=payload.candidate_set_version,
        pinned_version_ref=("m12:CORE_AUTHORITATIVE:M05:FIXED_CANDIDATE_SET:"
                            + payload.candidate_set_version),
        subject_ref="market:m05_fixed_candidate_set", trade_date=payload.trade_date,
        cutoff_at=payload.cutoff_at, read_semantics=payload.read_semantics,
        contract_version=CONTRACT_VERSION_M05, rule_version=payload.rule_version,
        digest_schema_version=DIGEST_SCHEMA_VERSION,
        content_digest=payload.content_digest,
        artifact_status=payload.artifact_status,
        digest_publish_eligibility=payload.digest_publish_eligibility,
        persisted_at=CUTOFF + timedelta(hours=1), target_scope_key="MARKET_WIDE")
    return AssetDescriptor(**{**base, **kw})


def make_source(**kw) -> SubjectUniverseSourceSpec:
    base = dict(
        source_kind=SK.UPSTREAM_FIXED_ARTIFACT,
        source_node_id=M05_UNIVERSE_SOURCE_NODE_ID, source_producer_module="M05",
        source_target_scope_key="MARKET_WIDE", source_rs05_domain=None,
        source_artifact_kind="FIXED_CANDIDATE_SET",
        subject_id_field_path=M05_UNIVERSE_SUBJECT_ID_FIELD_PATH,
        field_completeness_proof=SubjectUniverseFieldCompletenessSpec(
            PK.CLOSED_COMPLETENESS_PREDICATE,
            predicate_id=M05_UNIVERSE_PREDICATE_ID,
            predicate_version=M05_UNIVERSE_PREDICATE_VERSION,
            predicate_digest=PREDICATE_DIGEST))
    return SubjectUniverseSourceSpec(**{**base, **kw})


def evaluate(payload=None, descriptor=None, source=None, **kw):
    payload = make_payload() if payload is None else payload
    args = dict(payload=payload,
                descriptor=make_descriptor(payload) if descriptor is None
                else descriptor,
                source=make_source() if source is None else source,
                trade_date=DAY, cutoff_at=CUTOFF,
                read_semantics=READ_SEMANTICS_PHASE1A)
    return evaluate_m05_candidate_universe(**{**args, **kw})


def independent_digest(preimage) -> str:
    return hashlib.sha256(json.dumps(
        preimage, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False).encode("utf-8")).hexdigest()


class M05UniversePositive(unittest.TestCase):
    def test_partition_and_independent_digests(self):
        out = evaluate()
        self.assertIsNotNone(out)
        self.assertEqual(("1001", "1002", "2002", "3003"), out.universe_ids)
        self.assertEqual(("1001", "1002", "2002"), out.eligible_ids)
        self.assertEqual(("3003",), out.skipped_live_existing_ids)
        common = {"predicate_id": "AP-M05-CANDIDATE-UNIVERSE-COMPLETE",
                  "predicate_version": "v0.1",
                  "subject_id_field_path":
                      "$.candidates[].representative_root_id"}
        self.assertEqual(independent_digest(
            {**common, "universe_ids": list(out.universe_ids)}),
            out.universe_digest)
        self.assertEqual(independent_digest(
            {**common, "universe_ids": list(out.universe_ids),
             "eligible_ids": list(out.eligible_ids),
             "skipped_live_existing_ids": list(out.skipped_live_existing_ids)}),
            out.partition_digest)
        # 双跑确定性；分区变则 partition 摘要变、全集摘要不变
        self.assertEqual(out, evaluate())
        flipped = make_payload((candidate("3003"), candidate("1001"),
                                candidate("2002", IC.HISTORICAL_RESTART),
                                candidate("1002", IC.LIVE_EXISTING)))
        other = evaluate(flipped)
        self.assertEqual(out.universe_digest, other.universe_digest)
        self.assertNotEqual(out.partition_digest, other.partition_digest)

    def test_no_hardcoded_cardinality(self):
        many = make_payload(tuple(
            candidate(f"{1000 + i}", IC.LIVE_EXISTING if i % 5 == 4
                      else IC.FIRST_TIME) for i in range(12)))
        out = evaluate(many)
        self.assertEqual((12, 10, 2), (len(out.universe_ids),
                                       len(out.eligible_ids),
                                       len(out.skipped_live_existing_ids)))
        empty = evaluate(make_payload(()))
        self.assertEqual(((), (), ()), (empty.universe_ids, empty.eligible_ids,
                                        empty.skipped_live_existing_ids))
        only_skipped = evaluate(make_payload((candidate("3003", IC.LIVE_EXISTING),)))
        self.assertEqual((("3003",), (), ("3003",)),
                         (only_skipped.universe_ids, only_skipped.eligible_ids,
                          only_skipped.skipped_live_existing_ids))

    def test_complete_status_and_cutoff_window(self):
        done = make_payload(artifact_status=AS.COMPLETE,
                            digest_publish_eligibility=PE.PUBLISHABLE,
                            publish_eligibility=PE.PUBLISHABLE)
        self.assertIsNotNone(evaluate(done))
        # 请求 cutoff 晚于资产、或同一瞬间换时区，均成立
        self.assertIsNotNone(evaluate(cutoff_at=CUTOFF + timedelta(days=1)))
        self.assertIsNotNone(evaluate(cutoff_at=CUTOFF.astimezone(timezone.utc)))


class M05UniverseFailClosed(unittest.TestCase):
    def test_exact_type_and_source(self):
        payload = make_payload()

        class _Sub(FixedCandidateSet):
            pass

        sub = _Sub(**{f: getattr(payload, f) for f in payload.__dataclass_fields__})
        self.assertIsNone(evaluate(sub, make_descriptor(payload)))
        self.assertIsNone(evaluate({"candidates": []}, make_descriptor(payload)))
        self.assertIsNone(evaluate(payload, {"producer_module": "M05"}))
        proof = make_source().field_completeness_proof
        bad_sources = (
            make_source(source_node_id="M05_CANDIDATE"),
            make_source(source_node_id=None),
            make_source(source_producer_module="M06"),
            make_source(source_artifact_kind="OTHER"),
            make_source(source_target_scope_key="ML-1"),
            make_source(source_kind=SK.IMPLICATED_RS05_SNAPSHOT),
            make_source(source_rs05_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY),
            make_source(subject_id_field_path="$.candidates[].resolved_mainline_id"),
            make_source(subject_id_field_path="$.candidates[]"),
            make_source(field_completeness_proof=None),
            make_source(field_completeness_proof=replace(proof, predicate_id="OTHER")),
            make_source(field_completeness_proof=replace(proof, predicate_version="v9")),
            make_source(field_completeness_proof=replace(proof, predicate_digest="x")),
            make_source(field_completeness_proof=SubjectUniverseFieldCompletenessSpec(
                PK.FIELD_COMPLETENESS_ATTESTATION, "$.complete", True,
                M05_UNIVERSE_SUBJECT_ID_FIELD_PATH)),
        )
        for source in bad_sources:
            with self.subTest(source=source):
                self.assertIsNone(evaluate(payload, source=source))

    def test_descriptor_binding_each_item(self):
        payload = make_payload()
        good = make_descriptor(payload)
        bad = (
            dict(producer_module="M06"), dict(artifact_kind="OTHER"),
            dict(target_scope_key="ML-1"),
            dict(asset_category=AssetCategory.APPLICATION_WORKSHOP),
            dict(authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY),
            dict(write_port=WritePortKind.CW), dict(subject_ref="market:other"),
            dict(scope_version=VERSION), dict(plan_id="DEFAULT_POST_MARKET"),
            dict(plan_version="v0.1"), dict(scope_tag="DEFAULT_POST_MARKET_RECIPE"),
            dict(natural_version_key="other-version"),
            dict(pinned_version_ref="latest"),
            dict(pinned_version_ref=good.pinned_version_ref + "-x"),
            dict(content_digest="0" * 64), dict(contract_version="M05-v9"),
            dict(rule_version="M05-v9"), dict(digest_schema_version="M05-DIGEST-v1"),
            dict(artifact_status=AS.COMPLETE),
            dict(digest_publish_eligibility=PE.WITHHELD),
            dict(trade_date=DAY + timedelta(days=1)),
            dict(cutoff_at=CUTOFF - timedelta(seconds=1)),
            dict(read_semantics="STRICT_PIT"),
            dict(persisted_at=datetime(2026, 12, 4)),
        )
        for kw in bad:
            with self.subTest(**kw):
                self.assertIsNone(evaluate(payload, replace(good, **kw)))

    def test_request_and_payload_binding(self):
        self.assertIsNone(evaluate(trade_date=DAY + timedelta(days=1)))
        self.assertIsNone(evaluate(cutoff_at=CUTOFF - timedelta(seconds=1)))
        self.assertIsNone(evaluate(cutoff_at=datetime(2026, 12, 3, 23, 59, 59)))
        self.assertIsNone(evaluate(read_semantics="STRICT_PIT"))
        for status in (AS.BLOCKED, AS.UNKNOWN, AS.NOT_EVALUABLE, AS.FAILED):
            with self.subTest(status=status):
                self.assertIsNone(evaluate(make_payload(artifact_status=status)))
        self.assertIsNone(evaluate(make_payload(directory_view=None)))
        self.assertIsNone(evaluate(make_payload(hotspot_batch_id=None)))
        self.assertIsNone(evaluate(make_payload(candidate_set_version="latest")))
        # 载荷篡改未重算摘要：descriptor/payload 摘要面与重算不符
        payload = make_payload()
        tampered = replace(payload, candidates=payload.candidates + (candidate("4004"),))
        self.assertIsNone(evaluate(tampered, make_descriptor(payload)))
        self.assertIsNone(evaluate(replace(payload, content_digest="0" * 64),
                                   make_descriptor(payload)))

    def test_universe_shape(self):
        cases = (
            (candidate("1001"), candidate("1001", IC.LIVE_EXISTING)),   # 重复 root
            (candidate("MARKET_WIDE"),),                                # 保留键
            (candidate("SUBJECTS_ALL"),),
            (candidate("1001", IC.BLOCKED),),                           # STOPPED
            (candidate("1001"), candidate("1002", IC.BLOCKED)),
        )
        for candidates in cases:
            with self.subTest(candidates=candidates):
                self.assertIsNone(evaluate(make_payload(candidates)))
        # 截断信号：构造时点后附加属性，白名单扫描拒识（摘要面不变）
        payload = make_payload()
        object.__setattr__(payload, "truncated", True)
        self.assertIsNone(evaluate(payload))
        # 信号名二元组藏诊断 key
        self.assertIsNone(evaluate(make_payload(diagnostics=(
            Diagnostic("X", "m", key=("truncated", True)),))))
        # identity/eligibility 不自洽、resolved 面篡改、空 root：重算摘要后仍拒
        for field_name, value in (
                ("downstream_dispatch_eligibility", EL.SKIPPED_LIVE_EXISTING),
                ("resolved_mainline_id", "ML-x"),
                ("representative_root_id", " "),
                ("member_root_ids", ())):
            with self.subTest(field=field_name):
                cand = candidate("1001")
                object.__setattr__(cand, field_name, value)
                self.assertIsNone(evaluate(make_payload((cand, candidate("1002")))))
        live = candidate("3003", IC.LIVE_EXISTING)
        object.__setattr__(live, "resolved_mainline_id", None)
        self.assertIsNone(evaluate(make_payload((live,))))
        # candidates 非 exact tuple
        payload = make_payload()
        object.__setattr__(payload, "candidates", list(payload.candidates))
        self.assertIsNone(evaluate(payload, make_descriptor(make_payload())))


class MigratedPureLogic(unittest.TestCase):
    """迁移段同名对象行为抽核（M14 现行测试仍核旧副本，接线后归一）。"""

    def test_path_and_extract_fail_closed(self):
        for bad in ("$..a[]", "$.*[]", "$.a[0]", "$.a", "a[]", "$.a []"):
            self.assertIsNone(parse_subject_path(bad), bad)
        path = "$.candidates[].subject_id"
        for payload in ({}, {"candidates": None},
                        {"candidates": [{"subject_id": 1}]},
                        {"candidates": [{"subject_id": "a"}] * 2},
                        {"candidates": [], "truncated": True},
                        {"candidates": [], "has_more": True},
                        {"candidates": [{"subject_id": "a"}], "total_count": 2},
                        {"candidates": [{"subject_id": "SUBJECTS_ALL"}]},
                        {"candidates": [{"subject_id": "a", "x": {"s"}}]}):
            self.assertIsNone(extract_subject_ids(payload, path), payload)
        self.assertEqual((), extract_subject_ids({"candidates": []}, path))
        self.assertEqual(("a", "b"), extract_subject_ids(
            {"candidates": [{"subject_id": "b"}, {"subject_id": "a"}]}, path))

    def test_admit_channel_a_and_partial_still_refused(self):
        spec = SubjectUniverseSourceSpec(
            SK.UPSTREAM_FIXED_ARTIFACT, "M05_CANDIDATE", "M05", "MARKET_WIDE",
            None, "M05_ART", "$.candidates[].subject_id", None)
        digest = hashlib.sha256(b"universe").hexdigest()

        def facts(status=AS.COMPLETE, **kw):
            base = dict(artifact_status=status,
                        payload={"candidates": [{"subject_id": "b"},
                                                {"subject_id": "a"}],
                                 "complete": True},
                        node_id="M05_CANDIDATE", producer_module="M05",
                        artifact_kind="M05_ART", target_scope_key="MARKET_WIDE",
                        pinned_version_ref="rw:M05:v1", content_digest=digest,
                        expected_pinned_version_ref="rw:M05:v1",
                        expected_content_digest=digest, forward_consumable=True)
            return SubjectUniverseSourceFacts(**{**base, **kw})

        self.assertTrue(proof_structure_ok(spec))
        ok = admit_subject_universe(spec, facts())
        self.assertEqual(("NONEMPTY", ("a", "b")), (ok.branch, ok.universe))
        # DEV-M14-01：PARTIAL 自报 complete 恒拒，封闭谓词正向只走新函数
        out = admit_subject_universe(spec, facts(AS.PARTIAL))
        self.assertEqual(("BLOCKED", (), True),
                         (out.branch, out.universe, out.nc2_violation))
        for kw in (dict(node_id="X"), dict(producer_module="M06"),
                   dict(pinned_version_ref="rw:other"),
                   dict(content_digest="0" * 64), dict(forward_consumable=False)):
            self.assertEqual("BLOCKED",
                             admit_subject_universe(spec, facts(**kw)).branch, kw)


if __name__ == "__main__":
    unittest.main()
