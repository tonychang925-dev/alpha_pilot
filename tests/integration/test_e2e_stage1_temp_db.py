"""Stage-1 block-2 real Postgres test in an own disposable schema.

Never touches e2e_20261203_internal or public data.  The anchor row is the
pure Golden-shaped test row, not acceptance data; schema is dropped after.
"""

from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import os
import unittest

from core.contracts.m01 import DirectorySnapshotRunAuditRecord, snapshot_run_audit_entry
from core.contracts.m12 import *
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.rs05_internal_anchor import *
from engines.support_engine.rs05_internal_anchor import compute_internal_anchor_digest
from runtime.rs05_anchor_loader import AnchorLoadError, write_anchor_transaction
from source_adapters.market.m12_postgres import (
    ANCHOR_AUDIT_TABLE, DEFAULT_PGPASSFILE, DIRECTORY_AUDIT_TABLE,
    PUBLIC_SHAPE, PostgresM12Repository, STAGE1_SHAPE,
)
from tests.unit.snapshot_fixtures import READ_AT, catalog_snapshot, taxonomy_snapshot
from tests.unit.test_e2e_stage1_block2 import anchor_request, anchor_row
from tests.unit.test_m12_contract import context, principal, read_request, save_request

RUN = os.environ.get("STAGE1_TEMP_DB") == "1"
PARAMS = {"host": "127.0.0.1", "port": 5434, "dbname": "alphapilot_m12",
          "user": "alphapilot"}


def connect():
    import psycopg2
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(**PARAMS)


@unittest.skipUnless(RUN, "set STAGE1_TEMP_DB=1 for own-temp-schema 5434 test")
class Stage1TempDb(unittest.TestCase):
    def setUp(self):
        self.schema = f"e2e_stage1_test_{os.getpid()}"
        conn = connect()
        with conn.cursor() as cur:
            cur.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
        conn.commit(); conn.close()
        self.repo = PostgresM12Repository(schema=self.schema, shape=STAGE1_SHAPE)
        self.repo.ensure_schema()
        self.service = M12Service(self.repo)

    def tearDown(self):
        conn = connect()
        with conn.cursor() as cur:
            cur.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
        conn.commit(); conn.close()

    def query(self, sql, params=()):
        conn = connect()
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall() if cur.description else []
        finally:
            conn.rollback(); conn.close()

    def test_shape_anchor_t15f_and_save_idempotency(self):
        tables = {r[0] for r in self.query(
            "SELECT table_name FROM information_schema.tables WHERE table_schema=%s",
            (self.schema,))}
        self.assertEqual({"m12_assets", "m12_audit_records",
                          "m12_formal_history_snapshots", DIRECTORY_AUDIT_TABLE,
                          ANCHOR_AUDIT_TABLE}, tables)
        columns = {(r[0], r[1]) for r in self.query(
            "SELECT table_name,column_name FROM information_schema.columns "
            "WHERE table_schema=%s", (self.schema,))}
        self.assertIn(("m12_assets", "target_scope_key"), columns)
        self.assertIn(("m12_formal_history_snapshots", "content_digest"), columns)

        catalog, taxonomy = catalog_snapshot(), taxonomy_snapshot()
        audit = DirectorySnapshotRunAuditRecord(
            "run-a", "corr-a",
            snapshot_run_audit_entry(catalog.content_identity, read_at=READ_AT),
            snapshot_run_audit_entry(taxonomy.content_identity, read_at=READ_AT))
        self.repo.append_directory_snapshot_audit(audit)
        self.assertEqual(audit, self.repo.get_directory_snapshot_audit("run-a"))
        with self.assertRaises(Exception):
            self.repo.append_directory_snapshot_audit(audit)

        row = anchor_row()
        for record in row["records"]:
            for key in ("valid_from", "valid_to", "attested_at"):
                if record[key] is not None and not isinstance(record[key], str):
                    record[key] = record[key].isoformat()
        digest = compute_internal_anchor_digest(row)
        def anchor_audit(produced, value=digest):
            return Rs05InternalAnchorAuditRecord(
                ANCHOR_DOMAIN, ANCHOR_SNAPSHOT_VERSION, value,
                ANCHOR_DIGEST_SCHEMA_VERSION, "test-only", ANCHOR_ATTESTATION_ID,
                row["records"][0]["member_set_sha256"], "c" * 64, "d" * 64,
                produced, "test-loader", 3, 2)
        first = write_anchor_transaction(
            row=row, audit=anchor_audit(datetime(2026, 12, 12, tzinfo=timezone.utc)),
            schema=self.schema, connect_params=PARAMS, pgpassfile=DEFAULT_PGPASSFILE)
        reused = write_anchor_transaction(
            row=row, audit=anchor_audit(datetime(2026, 12, 13, tzinfo=timezone.utc)),
            schema=self.schema, connect_params=PARAMS, pgpassfile=DEFAULT_PGPASSFILE)
        self.assertFalse(first.reused); self.assertTrue(reused.reused)
        self.assertEqual(first.audit, reused.audit)
        changed = deepcopy(row); changed["records"][0]["mainline_name"] = "改名"
        with self.assertRaises(AnchorLoadError):
            write_anchor_transaction(
                row=changed,
                audit=anchor_audit(datetime.now(timezone.utc),
                                   compute_internal_anchor_digest(changed)),
                schema=self.schema, connect_params=PARAMS, pgpassfile=DEFAULT_PGPASSFILE)
        conn = connect()
        with self.assertRaises(Exception):
            with conn.cursor() as cur:
                cur.execute(f'UPDATE "{self.schema}"."{ANCHOR_AUDIT_TABLE}" SET content_digest=%s',
                            ("0" * 64,))
            conn.commit()
        conn.rollback(); conn.close()

        ctx = context(cutoff_at=ANCHOR_CUTOFF_AT)
        env = self.service.read_formal_history_snapshot(anchor_request(context=ctx))
        self.assertEqual(ArtifactStatus.COMPLETE, env.read_status, env.diagnostics)
        def verify(envelope, expectation, verify_ctx=ctx):
            return self.service.verify_rs05_handover_edge(Rs05HandoverVerifyRequest(
                verify_ctx, OperationChannel.VERIFY_HANDOVER, "M05",
                HandoverEdgeKind.REQUIRED, None, Rs05HandoverKind.FORMAL_HISTORY_SNAPSHOT,
                snapshot_expectation=expectation, snapshot_envelope=envelope))
        expectation = Rs05SnapshotExpectation(
            SnapshotDomain.REGISTRY_LIVE_IDENTITY, ANCHOR_SNAPSHOT_VERSION,
            ANCHOR_TRADE_DATE, ANCHOR_BASIS)
        self.assertEqual(DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE,
                         verify(env, expectation).verdict)
        mismatch = verify(env, replace(expectation, expected_root_id_filter="absent"))
        self.assertEqual((M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH,), mismatch.reason_codes)
        self.assertNotIn(M12_PERMISSION_DENIED, mismatch.reason_codes)
        tampered = verify(replace(env, diagnostics=()), expectation) \
            if env.diagnostics else verify(replace(env, seed_provenance="x"), expectation)
        self.assertIn(M12_PERMISSION_DENIED, tampered.reason_codes)
        denied_ctx = context(principal(allowed_formal_history_domains=frozenset()),
                             cutoff_at=ANCHOR_CUTOFF_AT)
        self.assertIn(M12_PERMISSION_DENIED,
                      verify(env, expectation, denied_ctx).reason_codes)

        one = self.service.save_artifact(save_request(ctx=context(run_id="run-a")))
        two = self.service.save_artifact(save_request(ctx=context(run_id="run-b")))
        self.assertEqual(SaveStatus.SAVED, one.save_status, one.diagnostics)
        self.assertTrue(two.idempotent_reused)
        self.assertEqual(one.persisted_at, two.persisted_at)
        self.assertEqual(timezone.utc, one.persisted_at.tzinfo)
        got = self.service.read_pinned_asset(read_request())
        self.assertEqual(ArtifactStatus.COMPLETE, got.read_status, got.diagnostics)
        self.assertEqual("MARKET_WIDE", got.descriptor.target_scope_key)
        self.assertEqual(one.persisted_at, got.descriptor.persisted_at)

    def test_public_shape_own_schema_not_migrated(self):
        schema = self.schema + "_public"
        conn = connect()
        with conn.cursor() as cur:
            cur.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
        conn.commit(); conn.close()
        try:
            repo = PostgresM12Repository(schema=schema, shape=PUBLIC_SHAPE)
            repo.ensure_schema(); service = M12Service(repo)
            tables = {r[0] for r in self.query(
                "SELECT table_name FROM information_schema.tables WHERE table_schema=%s",
                (schema,))}
            self.assertEqual(3, len(tables))
            self.assertEqual([], self.query(
                "SELECT 1 FROM information_schema.columns WHERE table_schema=%s "
                "AND column_name IN ('target_scope_key')", (schema,)))
            receipt = service.save_artifact(save_request())
            self.assertEqual(SaveStatus.SAVED, receipt.save_status, receipt.diagnostics)
            got = service.read_pinned_asset(read_request())
            self.assertEqual("MARKET_WIDE", got.descriptor.target_scope_key)
        finally:
            conn = connect()
            with conn.cursor() as cur:
                cur.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')
            conn.commit(); conn.close()


if __name__ == "__main__":
    unittest.main()
