"""Stage-1 negative probes in own disposable schemas (real Postgres).

Zero mocks/doubles: real M01 adapter SQL against real temp tables, real
M12Service/repository, and the real stage-1 assembly for audit failure.
Never touches e2e_20261203_internal or public data; 5432 reads only.
Classifier per-item violations, M04/M05 second-path and edge-hash
counterexamples, M14 33/4 and anchor digest classes live in the unit /
temp-db suites and are not duplicated here.
"""

from datetime import date
import os
from pathlib import Path
import unittest

from core.contracts.m01 import DirectorySnapshotRunAuditRecord, snapshot_run_audit_entry
from core.contracts.m12 import ArtifactStatus, SaveStatus
from engines.support_engine.m12_collaboration import M12Service
from runtime.e2e_stage1 import run_stage1
from source_adapters.market.m01_postgres import PostgresM01Adapter
from source_adapters.market.m12_postgres import (
    DEFAULT_PGPASSFILE, PostgresM12Repository, STAGE1_SHAPE,
)
from tests.unit.snapshot_fixtures import READ_AT, catalog_snapshot, taxonomy_snapshot
from tests.unit.test_m12_contract import REF, read_request, save_request

RUN = os.environ.get("STAGE1_TEMP_DB") == "1"
PARAMS = {"host": "127.0.0.1", "port": 5434, "dbname": "alphapilot_m12",
          "user": "alphapilot"}
DAY = date(2026, 12, 3)


def connect(**extra):
    import psycopg2
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(**PARAMS, **extra)


@unittest.skipUnless(RUN, "set STAGE1_TEMP_DB=1 for own-temp-schema 5434 probes")
class Stage1Probes(unittest.TestCase):
    def setUp(self):
        self.schema = f"e2e_stage1_probe_{os.getpid()}"
        self._drop()
        conn = connect()
        with conn.cursor() as cur:
            cur.execute(f'CREATE SCHEMA "{self.schema}"')
        conn.commit(); conn.close()

    def tearDown(self):
        self._drop()

    def _drop(self):
        conn = connect()
        with conn.cursor() as cur:
            cur.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
        conn.commit(); conn.close()

    def sql(self, *statements):
        conn = connect()
        try:
            with conn.cursor() as cur:
                for statement, params in statements:
                    cur.execute(statement, params)
                rows = cur.fetchall() if cur.description else []
            conn.commit()
            return rows
        finally:
            conn.close()

    def test_hotspot_credential_gate_real_tables(self):
        s = self.schema
        self.sql(
            (f'CREATE TABLE "{s}".subject_rank_daily_build_run '
             "(id bigint, trade_date date, provider text, status text, "
             "affected_rows int, warnings_json jsonb, finished_at timestamp)", ()),
            (f'CREATE TABLE "{s}".subject_rank_daily '
             "(subject_key text, rank_date date, heat int, source_system text)", ()))
        adapter = PostgresM01Adapter(
            lambda: connect(options=f"-c search_path={s}"),
            allowed_all_purposes={"PROBE"})

        def load(runs, rows):
            self.sql((f'TRUNCATE "{s}".subject_rank_daily_build_run, '
                      f'"{s}".subject_rank_daily', ()))
            for run in runs:
                self.sql((f'INSERT INTO "{s}".subject_rank_daily_build_run '
                          "VALUES (%s,%s,%s,%s,%s,'[]'::jsonb,now())", run))
            for row in rows:
                self.sql((f'INSERT INTO "{s}".subject_rank_daily VALUES (%s,%s,%s,%s)', row))
            return adapter.read_official_hotspots(
                trade_date=DAY, batch_id=None, purpose="PROBE")

        good_rows = [("1001", DAY, 90, "snapshot_agg"), ("1002", DAY, 80, "snapshot_agg")]
        ok = load([(166, DAY, "snapshot_agg", "ok", 2)], good_rows)
        self.assertEqual(ArtifactStatus.COMPLETE, ok.status, ok.diagnostics)
        cases = {
            # Credential count includes another day's row: mixed-day batch
            # cannot pass (SQL pins rank_date, affected_rows then mismatch).
            "mixed_day_count": ([(166, DAY, "snapshot_agg", "ok", 3)],
                                good_rows + [("1003", date(2026, 12, 4), 70, "snapshot_agg")]),
            "affected_mismatch": ([(166, DAY, "snapshot_agg", "ok", 1)], good_rows),
            "non_ok": ([(166, DAY, "snapshot_agg", "failed", 2)], good_rows),
            "wrong_provider": ([(166, DAY, "other", "ok", 2)], good_rows),
            "two_runs": ([(166, DAY, "snapshot_agg", "ok", 2),
                          (167, DAY, "snapshot_agg", "ok", 2)], good_rows),
            "no_run": ([], good_rows),
            "mixed_source": ([(166, DAY, "snapshot_agg", "ok", 2)],
                             [good_rows[0], ("1002", DAY, 80, "other")]),
        }
        for name, (runs, rows) in cases.items():
            with self.subTest(name=name):
                got = load(runs, rows)
                self.assertEqual(ArtifactStatus.BLOCKED, got.status)
                self.assertEqual((), got.records)
                self.assertEqual("M01_HOTSPOT_CREDENTIAL_BLOCKED",
                                 got.diagnostics[0].code)
        # Requested batch that is not the credential batch is refused.
        load([(166, DAY, "snapshot_agg", "ok", 2)], good_rows)
        got = adapter.read_official_hotspots(
            trade_date=DAY, batch_id="snapshot_agg:2026-12-03:999", purpose="PROBE")
        self.assertEqual(ArtifactStatus.BLOCKED, got.status)

    def test_tampered_ref_and_digest_refused(self):
        repo = PostgresM12Repository(schema=self.schema, shape=STAGE1_SHAPE)
        repo.ensure_schema(); service = M12Service(repo)
        bad_digest = service.save_artifact(save_request(content_digest="0" * 64))
        self.assertNotEqual(SaveStatus.SAVED, bad_digest.save_status)
        self.assertEqual([(0,)], self.sql(
            (f'SELECT count(*) FROM "{self.schema}".m12_assets', ())))
        saved = service.save_artifact(save_request())
        self.assertEqual(SaveStatus.SAVED, saved.save_status, saved.diagnostics)
        for ref in (REF + "x", "latest", "current", REF.replace("M05", "M06")):
            with self.subTest(ref=ref):
                got = service.read_pinned_asset(read_request(pinned_version_ref=ref))
                self.assertNotEqual(ArtifactStatus.COMPLETE, got.read_status)

    def test_directory_audit_failure_stops_whole_run(self):
        repo = PostgresM12Repository(schema=self.schema, shape=STAGE1_SHAPE)
        repo.ensure_schema()
        catalog, taxonomy = catalog_snapshot(), taxonomy_snapshot()
        repo.append_directory_snapshot_audit(DirectorySnapshotRunAuditRecord(
            "probe-audit-fail", "probe-audit-fail",
            snapshot_run_audit_entry(catalog.content_identity, read_at=READ_AT),
            snapshot_run_audit_entry(taxonomy.content_identity, read_at=READ_AT)))
        with self.assertRaises(Exception):
            run_stage1(run_id="probe-audit-fail",
                       output_path=Path("/tmp/stage1-probe-should-not-exist.json"),
                       schema=self.schema)
        for table in ("m12_assets", "m12_formal_history_snapshots"):
            self.assertEqual([(0,)], self.sql(
                (f'SELECT count(*) FROM "{self.schema}".{table}', ())), table)


if __name__ == "__main__":
    unittest.main()
