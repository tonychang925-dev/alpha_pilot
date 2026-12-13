"""阶段2临时 schema 真 PG 探针。

5432 只读生产真 M02+M04 单日；5434 只写自有 ``e2e_stage2_test_{pid}``，
setUp/tearDown 均 DROP 自有 schema。永不碰正式隔离 schema 或 public 数据。
M06/M07 typed-JSON 与负向面用真实 DTO+真实引擎函数的确定性夹具，明文
不冒充真候选链；真候选链属阶段2真跑。
"""

from __future__ import annotations

from dataclasses import replace
import json
import os
import time
import unittest

from core.contracts.m01 import DirectorySnapshotRunAuditRecord, snapshot_run_audit_entry
from core.contracts.m04 import CANONICAL_ARTIFACT_ORDER
from core.contracts.m06 import JiuyanSourceShaVerification
from core.contracts.m12 import (
    AssetCategory, AuthorityClass, OperationChannel, PinnedAssetReadRequest,
)
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.rs05_internal_anchor import ANCHOR_TRADE_DATE
from engines.theme_engine.m06_industry_logic import evaluate_industry_logic
from engines.theme_engine.m06_research import assemble_research_evaluation
from engines.theme_engine.m07_market_recognition import (
    build_m12_artifact_save_request, evaluate_market_recognition_from_inputs,
)
from runtime.e2e_stage1 import SOURCE_DSN
from runtime.e2e_stage2_common import PURPOSE
from runtime.e2e_stage2_m02m04 import (
    FixedResearchClaimsPort, build_m02_save_request, run_m02_day, run_m04_day,
)
from runtime.e2e_stage2_m07 import M12M07SaveAdapter, make_m07_context
from source_adapters.market.m01_postgres import PostgresM01Adapter, psycopg2_connection_factory
from source_adapters.market.m12_postgres import (
    DEFAULT_PGPASSFILE, PostgresM12Repository, STAGE1_SHAPE,
    decode_typed_json, encode_typed_json,
)
from tests.integration.stage1_directory import load_directory_snapshots
from tests.unit import test_e2e_stage2_m06 as m06_fixtures
from tests.unit import test_e2e_stage2_m07 as m07_fixtures

RUN = os.environ.get("STAGE2_TEMP_DB") == "1"
PARAMS = {"host": "127.0.0.1", "port": 5434, "dbname": "alphapilot_m12",
          "user": "alphapilot"}
_M04_FIELDS = ("membership_manifest", "official_root_funding_scope",
               "jyhf_event_evidence", "jiuyan_event_evidence",
               "jiuyan_industry_logic_evidence")


def _connect():
    import psycopg2
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(**PARAMS)


def _value(value):
    return getattr(value, "value", value)


@unittest.skipUnless(RUN, "set STAGE2_TEMP_DB=1 for own-temp-schema 5434 probes")
class Stage2TempDbProbes(unittest.TestCase):
    def setUp(self):
        self.schema = f"e2e_stage2_test_{os.getpid()}"
        conn = _connect()
        with conn.cursor() as cur:
            cur.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
        conn.commit()
        conn.close()
        self.repo = PostgresM12Repository(schema=self.schema, shape=STAGE1_SHAPE)
        self.repo.ensure_schema()
        self.service = M12Service(self.repo)

    def tearDown(self):
        conn = _connect()
        with conn.cursor() as cur:
            cur.execute(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE')
        conn.commit()
        conn.close()

    def _own_counts(self):
        conn = _connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                counts = {}
                for table in ("m12_assets", "m12_audit_records",
                              "m12_formal_history_snapshots"):
                    cur.execute(f'SELECT count(*) FROM "{self.schema}"."{table}"')
                    counts[table] = int(cur.fetchone()[0])
                return counts
        finally:
            conn.rollback()
            conn.close()

    def test_real_m02_m04_temp_schema_and_negative_probes(self):
        started = time.monotonic()
        run_id = f"stage2-temp-probe-{os.getpid()}"
        m01 = PostgresM01Adapter(psycopg2_connection_factory(SOURCE_DSN),
                                 allowed_all_purposes={PURPOSE})
        catalog, taxonomy, view = load_directory_snapshots(m01, PURPOSE)
        self.repo.append_directory_snapshot_audit(DirectorySnapshotRunAuditRecord(
            run_id=run_id, correlation_id=run_id,
            catalog=snapshot_run_audit_entry(
                catalog.content_identity, read_at=catalog.read_at,
                run_diagnostics=catalog.run_diagnostics),
            taxonomy=snapshot_run_audit_entry(
                taxonomy.content_identity, read_at=taxonomy.read_at,
                run_diagnostics=taxonomy.run_diagnostics)))

        t0 = time.monotonic()
        m02 = run_m02_day(service=self.service, m01=m01, run_id=run_id,
                          correlation_id=run_id)
        m02_seconds = time.monotonic() - t0
        self.assertEqual("SAVED", _value(m02.output.save_status),
                         m02.adapter.last_diagnostics)
        assert m02.output.composite is not None
        assert m02.adapter.last_readback is not None
        self.assertEqual("COMPLETE", _value(m02.adapter.last_readback.read_status))

        found = m01.discover_jiuyan_committed_batch(
            trade_date=ANCHOR_TRADE_DATE, purpose=PURPOSE)
        self.assertEqual(("OK", 1), (found.quality, len(found.rows)), found.diagnostics)
        header = found.rows[0]
        t0 = time.monotonic()
        m04 = run_m04_day(
            service=self.service, m01=m01, catalog=catalog, taxonomy=taxonomy,
            directory_view=view, trade_date=ANCHOR_TRADE_DATE,
            jiuyan_batch_id=header.batch_id, run_id=run_id, correlation_id=run_id,
            semantic_port=FixedResearchClaimsPort(m01=m01, purpose=PURPOSE, assets={}))
        m04_seconds = time.monotonic() - t0
        payloads = dict(zip(CANONICAL_ARTIFACT_ORDER,
                            (getattr(m04.output, f) for f in _M04_FIELDS)))
        handovers = {r.artifact_kind: r for r in m04.output.handover_results}
        self.assertEqual(set(CANONICAL_ARTIFACT_ORDER), set(handovers))
        for kind, payload in payloads.items():
            self.assertIsNotNone(payload, kind)
            self.assertEqual("SAVED", _value(handovers[kind].save_status),
                             (kind, m04.adapter.diagnostics.get(kind)))
            self.assertEqual("COMPLETE",
                             _value(m04.adapter.readbacks[kind].read_status), kind)
        self.assertEqual("BLOCKED",
                         _value(payloads["JYHF_EVENT_EVIDENCE"].artifact_status))

        # 幂等 / KV3 / 篡改 digest / DRAFT：全走真 M12Service。
        request = build_m02_save_request(m02.output.composite, context=m02.context)
        again = self.service.save_artifact(request)
        self.assertEqual("SAVED", _value(again.save_status), again.diagnostics)
        self.assertTrue(again.idempotent_reused)
        self.assertEqual(m02.adapter.last_receipt.persisted_at, again.persisted_at)
        kv3 = self.service.save_artifact(replace(
            request,
            limitations_and_open_disclosures=(
                *request.limitations_and_open_disclosures, "KV3_TEMP_PROBE")))
        self.assertNotEqual("SAVED", _value(kv3.save_status))
        self.assertEqual("M12_VERSION_CONFLICT", kv3.error_code, kv3.diagnostics)
        tampered_digest = self.service.save_artifact(
            replace(request, content_digest="0" * 64))
        self.assertNotEqual("SAVED", _value(tampered_digest.save_status))
        draft = self.service.save_artifact(
            replace(request, contract_version="M02-v0.3-DRAFT"))
        self.assertNotEqual("SAVED", _value(draft.save_status))
        tampered_ref = self.service.read_pinned_asset(PinnedAssetReadRequest(
            context=m02.context, operation_channel=OperationChannel.READ_PINNED,
            pinned_version_ref=m02.output.pinned_version_ref + "-tampered",
            expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
            expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            expected_producer_module="M02",
            expected_artifact_kind="MARKET_ENVIRONMENT_COMPOSITE"))
        self.assertNotEqual("COMPLETE", _value(tampered_ref.read_status))
        self.assertIsNone(tampered_ref.payload_view)

        # M06 正式/研究真实 DTO 夹具（不冒充真候选链）。
        formal_case = m06_fixtures.FormalFailClosedTests()
        formal = evaluate_industry_logic(
            formal_case._request(), upstream_port=formal_case._adapter()).result
        research_case = m06_fixtures.ResearchTests()
        research_case.setUp()
        pack = research_case._pack()
        research = assemble_research_evaluation(
            trade_date=m06_fixtures.T, cutoff_at=m06_fixtures.CUTOFF,
            evaluation_window=m06_fixtures.WINDOW, scope_ref=pack.request.scope_ref,
            m04_pinned_refs=pack.m04_pinned_refs,
            formal_evaluation_version="m06-test",
            formal_artifact_status=formal.artifact_status,
            formal_pinned_version_ref=None,
            research_evidence_catalog=research_case.citable,
            research_audit_catalog=research_case.audit,
            evidence_ref_set_digest=pack.evidence_ref_set_digest,
            draft=m06_fixtures._draft(research_case.citable),
            draft_file_sha256="b" * 64, judge_id="julia",
            judge_rule_version="D08-research-v1",
            source_sha_verifications=(JiuyanSourceShaVerification(
                m06_fixtures.T, "jy-batch", "a" * 64, "a" * 64, 1, 1, 2, 2, True),))

        # M07 真实 DTO 夹具：真 verifier+真 PG 保存、DRAFT 拒、None scope 不保存。
        req7, bundle7 = m07_fixtures._engine_case()
        result7 = evaluate_market_recognition_from_inputs(req7, bundle7).result
        context7 = make_m07_context(run_id=req7.run_id, correlation_id="probe",
                                    trade_date=ANCHOR_TRADE_DATE, purpose=PURPOSE)
        save7 = build_m12_artifact_save_request(
            result=result7, m12_context=context7, request=req7)
        saved7 = self.service.save_artifact(save7)
        self.assertEqual("SAVED", _value(saved7.save_status), saved7.diagnostics)
        draft7 = self.service.save_artifact(
            replace(save7, contract_version="M07-v0.1-DRAFT"))
        self.assertNotEqual("SAVED", _value(draft7.save_status))
        none_result = evaluate_market_recognition_from_inputs(
            req7, replace(bundle7, forbidden_input_markers=("m06_logic_conclusion",))
        ).result
        self.assertIsNone(none_result.scope_coverage_state)
        none_receipt = M12M07SaveAdapter(
            self.service, context=context7, request=req7
        ).save_market_recognition_result(
            none_result, m12_context=context7, run_id=req7.run_id,
            cutoff_at=req7.cutoff_at)
        self.assertEqual("SAVE_FAILED", _value(none_receipt.save_status))
        self.assertIn("C2 None scope", " ".join(
            d.message for d in none_receipt.diagnostics))

        typed = {
            "MARKET_ENVIRONMENT_COMPOSITE": m02.output.composite,
            **payloads,
            "INDUSTRY_LOGIC_EVALUATION": formal,
            "INDUSTRY_LOGIC_RESEARCH_EVALUATION": research,
            "MARKET_RECOGNITION_RESULT": result7,
        }
        typed_bytes = {}
        for kind, payload in typed.items():
            encoded = json.dumps(encode_typed_json(payload), ensure_ascii=False,
                                 sort_keys=True)
            typed_bytes[kind] = len(encoded.encode())
            self.assertEqual(payload, decode_typed_json(json.loads(encoded)), kind)

        funding = payloads["OFFICIAL_ROOT_FUNDING_SCOPE"]
        probe = {
            "schema": self.schema,
            "real_chain": "5432 M02+M04 single day -> temp M12",
            "fixture_chain": "M06/M07 real DTO engine fixtures; not real candidates",
            "m02": {
                "status": _value(m02.output.composite.composite_status),
                "digest": m02.output.composite.content_digest,
                "ref": m02.output.pinned_version_ref,
                "seconds": m02_seconds,
                "breadth": [m02.output.composite.e02.total_count,
                            m02.output.composite.e02.advance_count,
                            m02.output.composite.e02.decline_count,
                            m02.output.composite.e02.flat_count],
                "big_loss": m02.output.composite.e05.big_loss_count,
            },
            "m04": {
                "seconds": m04_seconds,
                "jiuyan_batch_id": header.batch_id,
                "jiuyan_source_sha256": header.source_sha256,
                "kinds": {kind: {
                    "status": _value(payload.artifact_status),
                    "publish": _value(payload.digest_publish_eligibility),
                    "digest": payload.content_digest,
                    "ref": handovers[kind].pinned_version_ref,
                    "diagnostic_codes": sorted({d.code for d in payload.diagnostics}),
                } for kind, payload in payloads.items()},
                "verified_roots": len(funding.verified_root_scopes),
                "f13_codes": sorted({d.code for d in funding.diagnostics}
                                    & {"MULTI_ROOT", "CYCLE", "TAXONOMY_CYCLE"}),
            },
            "idempotent_reused": again.idempotent_reused,
            "kv3_error": kv3.error_code,
            "tampered_digest_error": tampered_digest.error_code,
            "draft_m02_error": draft.error_code,
            "draft_m07_error": draft7.error_code,
            "tampered_ref_status": _value(tampered_ref.read_status),
            "none_scope_error": none_receipt.error_code,
            "m07_fixture_ref": saved7.pinned_version_ref,
            "typed_json_bytes": typed_bytes,
            "own_row_counts": self._own_counts(),
            "budget": {"status": self.repo.check_budget().status,
                       "db_bytes": self.repo.check_budget().db_bytes},
            "total_seconds": time.monotonic() - started,
            "not_run": ["formal schema", "public", "real M06/M07 candidate chain",
                        "000001.SZ OHLC from saved asset"],
        }
        print("STAGE2_TEMP_PROBE=" + json.dumps(
            probe, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
