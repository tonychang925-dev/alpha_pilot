"""Stage-1 block-2 pure tests: closed anchor, digest, M12/M14/adapters.

Zero mocks/doubles.  Transaction reuse/rejection and trusted T15f are in
the own-temp-schema real-Postgres integration test.
"""

from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import unittest

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import ArtifactStatus, LivePresenceStatus
from core.contracts.m12 import (
    FormalHistorySnapshotEnvelope, FormalHistorySnapshotRequest, OperationChannel,
    Rs05InternalAnchorAuditRecord, SaveHandoverReceipt, SaveStatus, SnapshotDomain,
    SnapshotEmptyKind,
)
from core.contracts.m14 import LiveAnchorVerdict
from engines.support_engine.m12_collaboration import (
    check_snapshot_envelope, classify_receipt, default_digest_verifiers,
    determine_snapshot_truth, project_snapshot, save_request_guard,
)
from engines.support_engine.m14_assembly import project_live_anchor
from engines.support_engine.rs05_internal_anchor import *
from engines.support_engine.rs05_internal_anchor import (
    anchor_canonical_bytes, compute_internal_anchor_digest, member_set_sha256,
    validate_internal_anchor_row,
)
from runtime.e2e_stage1_adapters import (
    UNKNOWN_UPSTREAM_CODE, cross_boundary_diagnostic, history_identity_from_envelope,
)
from source_adapters.market.m12_postgres import (
    FROZEN_TYPED_JSON_CLASSES, decode_typed_json, encode_typed_json,
)
from tests.unit.test_m12_contract import context, save_request
from tests.unit.test_m14_contract import request as m14_request

TZ = timezone(timedelta(hours=8))
ATTESTED = datetime(2026, 11, 26, 15, 39, 24, tzinfo=TZ)
# RS05-INTERNAL-ANCHOR-DIGEST-v1 Golden Vector (filled from conda jcs run).
GOLDEN_BYTES = 1730
GOLDEN_DIGEST = "eddb09795c78d19278637686e573b0921af36482549bea776e1f358cdedbccbc"


def anchor_row():
    live_ids = ["ml_b", "ml_存储芯片_202605"]
    digest = member_set_sha256(live_ids)
    def record(mid, root, name, live, valid_from, valid_to):
        return {
            "mainline_id": mid, "root_id": root, "mainline_name": name,
            "identity_status": "confirmed", "is_live": live,
            "record_source": LIVE_RECORD_SOURCE if live else REGISTRY_RECORD_SOURCE,
            "is_confirmed": True, "is_cmd_effective": False, "cmd_applied_at": None,
            "attestation_id": ANCHOR_ATTESTATION_ID if live else None,
            "attested_at": ATTESTED if live else None,
            "member_set_sha256": digest if live else None,
            "valid_from": valid_from, "valid_to": valid_to}
    return {
        "snapshot_domain": ANCHOR_DOMAIN, "snapshot_version": ANCHOR_SNAPSHOT_VERSION,
        "trade_date": ANCHOR_TRADE_DATE, "cutoff_at": ANCHOR_CUTOFF_AT,
        "snapshot_as_of_basis": ANCHOR_BASIS,
        "contains_same_day_t_cmd_changes": False, "coverage_status": "VERIFIED",
        "is_verified_legal_empty": False, "seed_provenance": None,
        "isolated_unconfirmed_candidates": [], "candidate_channel_status": None,
        "records": [
            record("ml_存储芯片_202605", "存储芯片", "存储芯片", True,
                   date(2026, 5, 1), None),
            record("ml_a", "存储芯片", "同根旧线", False, "2026-01-02", "2026-10-03"),
            record("ml_b", "9013933", "国产算力", True, date(2026, 5, 2), None),
        ]}


def anchor_request(**over):
    base = dict(
        context=context(cutoff_at=ANCHOR_CUTOFF_AT),
        operation_channel=OperationChannel.READ_RS05_SNAPSHOT,
        snapshot_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
        snapshot_version=ANCHOR_SNAPSHOT_VERSION, trade_date=ANCHOR_TRADE_DATE,
        expected_as_of_basis=ANCHOR_BASIS)
    return FormalHistorySnapshotRequest(**{**base, **over})


class AnchorClassifierTests(unittest.TestCase):
    def test_positive_same_root_and_filters(self):
        row = anchor_row()
        self.assertIsNone(validate_internal_anchor_row(row))
        truth, code, records, _ = determine_snapshot_truth(anchor_request(), row)
        self.assertEqual(("ST1", None, 3), (truth, code, len(records)))
        self.assertEqual(2, len(determine_snapshot_truth(
            anchor_request(root_id_filter="存储芯片"), row)[2]))
        truth, _, records, _ = determine_snapshot_truth(
            anchor_request(root_id_filter="absent"), row)
        env = project_snapshot(anchor_request(root_id_filter="absent"), "HS1", truth,
                               row=row, records=records)
        self.assertEqual(SnapshotEmptyKind.FILTERED_EMPTY_NOT_LEGAL_EMPTY, env.empty_kind)
        self.assertFalse(env.is_verified_legal_empty)

    def test_every_closed_predicate_violation_blocks_all(self):
        mutations = []
        def add(name, fn): mutations.append((name, fn))
        for key, value in (
                ("snapshot_as_of_basis", "X"), ("coverage_status", "UNKNOWN"),
                ("cutoff_at", ANCHOR_CUTOFF_AT.replace(tzinfo=None)),
                ("cutoff_at", ANCHOR_CUTOFF_AT - timedelta(seconds=1)),
                ("contains_same_day_t_cmd_changes", True),
                ("contains_same_day_t_cmd_changes", 0),
                ("is_verified_legal_empty", True), ("seed_provenance", "seed"),
                ("isolated_unconfirmed_candidates", [{}]),
                ("candidate_channel_status", "COMPLETE"), ("records", [])):
            add(f"{key}={value!r}", lambda r, k=key, v=value: r.__setitem__(k, v))
        record_cases = (
            ("extra", lambda r: r["records"][0].__setitem__("extra", 1)),
            ("missing", lambda r: r["records"][0].pop("root_id")),
            ("blank root", lambda r: r["records"][0].__setitem__("root_id", " ")),
            ("duplicate", lambda r: r["records"][1].__setitem__(
                "mainline_id", r["records"][0]["mainline_id"])),
            ("unconfirmed", lambda r: r["records"][0].__setitem__("identity_status", "candidate")),
            ("confirmed int", lambda r: r["records"][0].__setitem__("is_confirmed", 1)),
            ("cmd true", lambda r: r["records"][0].__setitem__("is_cmd_effective", True)),
            ("cmd at", lambda r: r["records"][0].__setitem__("cmd_applied_at", ATTESTED)),
            ("live int", lambda r: r["records"][0].__setitem__("is_live", 1)),
            ("live source", lambda r: r["records"][0].__setitem__("record_source", REGISTRY_RECORD_SOURCE)),
            ("nonlive source", lambda r: r["records"][1].__setitem__("record_source", LIVE_RECORD_SOURCE)),
            ("nonlive credential", lambda r: r["records"][1].__setitem__("attestation_id", ANCHOR_ATTESTATION_ID)),
            ("attestation", lambda r: r["records"][0].__setitem__("attestation_id", "other")),
            ("naive attested", lambda r: r["records"][0].__setitem__(
                "attested_at", ATTESTED.replace(tzinfo=None))),
            ("late attested", lambda r: [x.__setitem__(
                "attested_at", ANCHOR_CUTOFF_AT + timedelta(seconds=1))
                for x in r["records"] if x["is_live"]]),
            ("member hash", lambda r: [x.__setitem__("member_set_sha256", "0" * 64)
                                       for x in r["records"] if x["is_live"]]),
            ("triple mismatch", lambda r: r["records"][2].__setitem__(
                "attested_at", ATTESTED + timedelta(seconds=1))),
            ("datetime date", lambda r: r["records"][0].__setitem__("valid_from", ATTESTED)),
            ("datetime string", lambda r: r["records"][0].__setitem__(
                "valid_from", "2026-05-01T00:00:00+08:00")),
            ("date order", lambda r: r["records"][1].__setitem__("valid_to", "2025-01-01")),
            ("zero live", lambda r: r.__setitem__("records", [r["records"][1]])),
            # A forged CMD-shaped row under anchor identity must not fall through.
            ("cmd forgery", lambda r: [x.update(
                record_source="CMD_REGISTRY", is_cmd_effective=True,
                cmd_applied_at="2026-12-02T16:00:00+08:00") for x in r["records"]]),
        )
        mutations.extend(record_cases)
        for name, mutate in mutations:
            with self.subTest(name=name):
                row = deepcopy(anchor_row()); mutate(row)
                truth, code, records, diagnostics = determine_snapshot_truth(anchor_request(), row)
                self.assertEqual("ST5", truth)
                self.assertEqual((), records)
                self.assertTrue(diagnostics)

    def test_digest_golden_order_and_business_changes(self):
        row = anchor_row()
        self.assertEqual(GOLDEN_BYTES, len(anchor_canonical_bytes(row)))
        self.assertEqual(GOLDEN_DIGEST, compute_internal_anchor_digest(row))
        reordered = deepcopy(row)
        reordered["records"] = [dict(reversed(list(r.items())))
                                for r in reversed(reordered["records"])]
        self.assertEqual(GOLDEN_DIGEST, compute_internal_anchor_digest(reordered))
        # Same instant in UTC is same business content.
        utc = deepcopy(row)
        for r in utc["records"]:
            if r["attested_at"]:
                r["attested_at"] = r["attested_at"].astimezone(timezone.utc)
        self.assertEqual(GOLDEN_DIGEST, compute_internal_anchor_digest(utc))
        for mutate in (
                lambda r: r["records"][0].__setitem__("mainline_name", "改名"),
                lambda r: r["records"][1].__setitem__("valid_to", None),
                lambda r: r["records"][1].__setitem__("root_id", "other"),
                lambda r: r.__setitem__("coverage_status", "UNKNOWN")):
            changed = deepcopy(row); mutate(changed)
            self.assertNotEqual(GOLDEN_DIGEST, compute_internal_anchor_digest(changed))
        self.assertNotIn(b"__type__", anchor_canonical_bytes(row))


class M12M14AdapterTests(unittest.TestCase):
    def envelope(self, records, status=ArtifactStatus.COMPLETE, legal=False, diagnostics=()):
        return FormalHistorySnapshotEnvelope(
            status, SnapshotDomain.REGISTRY_LIVE_IDENTITY, ANCHOR_SNAPSHOT_VERSION,
            ANCHOR_TRADE_DATE, ANCHOR_CUTOFF_AT, "CURRENT_READ", ANCHOR_BASIS, False,
            legal if status is ArtifactStatus.COMPLETE else None,
            records=tuple(records), diagnostics=diagnostics)

    def test_empty_kind_three_states(self):
        self.assertEqual(SnapshotEmptyKind.NON_EMPTY,
                         self.envelope(anchor_row()["records"]).empty_kind)
        self.assertEqual(SnapshotEmptyKind.VERIFIED_LEGAL_EMPTY,
                         self.envelope((), legal=True).empty_kind)
        self.assertEqual(SnapshotEmptyKind.FILTERED_EMPTY_NOT_LEGAL_EMPTY,
                         self.envelope((), legal=False).empty_kind)
        self.assertEqual(
            {"NON_EMPTY", "VERIFIED_LEGAL_EMPTY", "FILTERED_EMPTY_NOT_LEGAL_EMPTY"},
            {x.value for x in SnapshotEmptyKind})

    def test_history_24_cell_inputs_and_propagation(self):
        env = self.envelope(anchor_row()["records"])
        conflict = history_identity_from_envelope(
            env, root_id="存储芯片", requested_version=ANCHOR_SNAPSHOT_VERSION)
        self.assertEqual(LivePresenceStatus.LIVE_CONFLICT, conflict.live_status)
        self.assertEqual(2, len(conflict.active_permanent_mainline_ids))
        live = history_identity_from_envelope(
            env, root_id="9013933", requested_version=ANCHOR_SNAPSHOT_VERSION)
        self.assertEqual((LivePresenceStatus.LIVE_MATCH, "ml_b"),
                         (live.live_status, live.live_mainline_id))
        absent = history_identity_from_envelope(
            env, root_id="absent", requested_version=ANCHOR_SNAPSHOT_VERSION)
        self.assertEqual(LivePresenceStatus.NOT_LIVE, absent.live_status)
        for status in (ArtifactStatus.BLOCKED, ArtifactStatus.UNKNOWN, ArtifactStatus.FAILED):
            got = history_identity_from_envelope(
                self.envelope((), status=status,
                              diagnostics=(Diagnostic("M12_RS05_SNAPSHOT_NOT_FOUND", "x"),)),
                root_id="9013933", requested_version=ANCHOR_SNAPSHOT_VERSION)
            self.assertEqual(status, got.registry_status)
            self.assertEqual(LivePresenceStatus.LIVE_UNAVAILABLE, got.live_status)
            self.assertEqual((), got.active_permanent_mainline_ids)

    def test_m14_33_4_and_counterexamples(self):
        req = m14_request(cutoff_at=ANCHOR_CUTOFF_AT)
        records = tuple({"mainline_id": f"ml_{i:02d}", "is_live": i < 4}
                        for i in range(33))
        got = project_live_anchor(self.envelope(records), ANCHOR_SNAPSHOT_VERSION, req)
        self.assertEqual(LiveAnchorVerdict.VERIFIED_HAS_LIVE, got.live_anchor_verdict)
        self.assertEqual(4, got.verified_live_count)
        self.assertEqual(tuple(f"ml_{i:02d}" for i in range(4)),
                         got.verified_live_mainline_ids)
        zero = project_live_anchor(
            self.envelope(tuple({**r, "is_live": False} for r in records)),
            ANCHOR_SNAPSHOT_VERSION, req)
        self.assertEqual((LiveAnchorVerdict.VERIFIED_ZERO_LIVE, 0, False),
                         (zero.live_anchor_verdict, zero.verified_live_count,
                          zero.is_verified_legal_empty))
        legal = project_live_anchor(self.envelope((), legal=True),
                                    ANCHOR_SNAPSHOT_VERSION, req)
        self.assertEqual(LiveAnchorVerdict.VERIFIED_ZERO_LIVE, legal.live_anchor_verdict)
        for bad in (({"mainline_id": "x"},),
                    ({"mainline_id": "x", "is_live": 1},),
                    ({"mainline_id": "x", "is_live": True},
                     {"mainline_id": "x", "is_live": False})):
            self.assertEqual(LiveAnchorVerdict.ANCHOR_BLOCKED, project_live_anchor(
                self.envelope(bad), ANCHOR_SNAPSHOT_VERSION, req).live_anchor_verdict)
        self.assertEqual(LiveAnchorVerdict.ANCHOR_BLOCKED, project_live_anchor(
            self.envelope(records, legal=True), ANCHOR_SNAPSHOT_VERSION, req).live_anchor_verdict)

    def test_g5_f04_g10_attribution_and_typed_json(self):
        self.assertIsNotNone(save_request_guard(save_request(target_scope_key=" ")))
        self.assertIsNone(save_request_guard(save_request()))
        digest = "a" * 64
        self.assertEqual("RC2", classify_receipt(
            SaveHandoverReceipt(SaveStatus.SAVED, "ref", digest), digest))
        self.assertEqual("RC1", classify_receipt(
            SaveHandoverReceipt(SaveStatus.SAVED, "ref", digest,
                                persisted_at=datetime.now(timezone.utc)), digest))
        known = Diagnostic("NO_PARENT", "x")
        self.assertEqual(known, cross_boundary_diagnostic(known))
        unknown = cross_boundary_diagnostic(Diagnostic("WEIRD_X", "boom"))
        self.assertEqual(UNKNOWN_UPSTREAM_CODE, unknown.code)
        self.assertIn("original_code=WEIRD_X", unknown.message)
        verifier = default_digest_verifiers()
        self.assertTrue(verifier.verify(save_request()).is_valid)
        for over in (dict(target_scope_key="OTHER"), dict(subject_ref="market"),
                     dict(upstream_pinned_refs=()), dict(scope_version="s1")):
            self.assertFalse(verifier.verify(save_request(**over)).is_valid, over)
        audit = Rs05InternalAnchorAuditRecord(
            ANCHOR_DOMAIN, ANCHOR_SNAPSHOT_VERSION, "a" * 64,
            ANCHOR_DIGEST_SCHEMA_VERSION, "auth", ANCHOR_ATTESTATION_ID,
            "b" * 64, "c" * 64, "d" * 64, datetime.now(timezone.utc),
            "loader-v1", 3, 2)
        self.assertEqual(audit, decode_typed_json(encode_typed_json(audit)))
        self.assertIn(("core.contracts.m12", "Rs05InternalAnchorAuditRecord"),
                      FROZEN_TYPED_JSON_CLASSES)
        self.assertIn(("core.contracts.m01", "DirectorySnapshotRunAuditRecord"),
                      FROZEN_TYPED_JSON_CLASSES)


if __name__ == "__main__":
    unittest.main()
