"""Stage-5a shared close-out: M11 M12 binding, legal-empty snapshot
write path, formal preflight and the formal double-run entry.

Approvals: Mira #15 7691420108, 7693668654, 7694194962, 7694640268,
7694938599, 7695241765 and the appendix final (2026-12-14).  Exactly
the 2026-12-03 internal sample, CURRENT_READ, isolated schema
``e2e_20261203_internal``; no stage-4 recipe, no 5b/seed/CMD/formal
identity pool history/publish, public never written, stage 1-4 assets
never covered.  M03 computation/save literals stay in
``runtime.e2e_stage5a_m03`` and M11 facts in ``runtime.e2e_stage5a_m11``;
this module only binds them to M12 and refuses anything outside the
approved shape.  The formal entry requires an explicit stage-4 dump
identity and an explicit M03-reconciled reference: importing or
preflighting writes nothing.  Credentials only via the existing
PGPASSFILE reference, never read or printed.  No mock/fallback/default
backfill.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m11 import IndependentTwoBoardObservationRequest
from core.contracts.m12 import (
    ArtifactSaveRequest, AssetCategory, AuthorityClass, CallerKind,
    EvidenceRef, ExecutionContext, ExecutionMode, OperationChannel,
    SnapshotDomain, VerifiedCallerPrincipal, WritePortKind,
)
from runtime.e2e_stage1 import M12_CONNECT_PARAMS
from runtime.e2e_stage2_common import save_and_readback
from runtime.e2e_stage5a_m11 import (
    CUTOFF_AT, ISOLATED_SCHEMA, LEGAL_EMPTY_DOMAIN, LEGAL_EMPTY_SOURCE,
    LEGAL_EMPTY_VERSION, M11_ARTIFACT_KIND, M11_RULE_VERSION,
    M11_SUBJECT_REF, M11_TARGET_SCOPE_KEY, SSE_ONLY_LIMITATIONS,
    STAGE5A_M11_EVIDENCE_DISCLOSURES, TRADE_DATE, code_table_ref,
    legal_empty_row, validate_legal_empty_row,
)

PURPOSE = "E2E_STAGE5A_20261203_INTERNAL"
ADAPTER_VERSION = "e2e-stage5a-closeout-v1"
M03_WINDOW_START = date(2025, 9, 29)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_DF07_REF = re.compile(r"^m01:df07:(\d{4}-\d{2}-\d{2}):([0-9a-f]{64})$")
_EXCLUDED_REF = re.compile(r"^(szse|bse)-excluded:(\d+):([0-9a-f]{64})$")


class Stage5aCloseoutBlocked(RuntimeError):
    """Fail-closed close-out state; never downgraded to a partial pass."""


# ---------------------------------------------------------------------------
# M11 principal / evidence / save request / closed attribution
# ---------------------------------------------------------------------------

def m11_principal() -> VerifiedCallerPrincipal:
    """Minimal M11 principal: RW, own kind, CORE read, one snapshot domain.

    The appendix common shape closes plan/formal history/AP-R50 in
    general; the legal-empty ruling (7694194962 item 7) binds the one
    authorised snapshot to principal M11, so exactly
    OBSERVATION_POOL_T_MINUS_1 is readable and nothing else is.
    """
    return VerifiedCallerPrincipal(
        principal_id="M11", caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.RW}),
        allowed_producer_modules=frozenset({"M11"}),
        allowed_artifact_kinds_by_module={"M11": frozenset({M11_ARTIFACT_KIND})},
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}),
        allowed_plan_ids=frozenset(),
        allowed_formal_history_domains=frozenset(
            {SnapshotDomain.OBSERVATION_POOL_T_MINUS_1}),
        on_demand_ap_r50_authorized=False)


def m11_context(*, run_id: str, correlation_id: str) -> ExecutionContext:
    p = m11_principal()
    return ExecutionContext(
        run_id=run_id, correlation_id=correlation_id,
        verified_caller_principal=p, caller_id="M11",
        caller_kind=p.caller_kind, execution_mode=p.execution_mode_bound,
        trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT,
        read_semantics="CURRENT_READ", purpose=PURPOSE)


def m11_evidence_refs(refs: Sequence[str]) -> tuple[EvidenceRef, ...]:
    """Deterministic EvidenceRef per M11 evidence string (never pinned)."""
    out = []
    for ref in refs:
        if _DF07_REF.fullmatch(ref):
            system, quality = "M01_DF07_READONLY", "COMPLETE"
        elif ref.startswith("SSE_BOARD_CODE_TABLE-v1:"):
            system, quality = "STAGE5A_BOARD_CODE_TABLE", "VERIFIED"
        elif ref.startswith(("legal-empty:", "internal-source:")):
            system, quality = "STAGE5A_INTERNAL_BASELINE", "VERIFIED"
        elif _EXCLUDED_REF.fullmatch(ref):
            system, quality = "M01_DF07_READONLY", "NOT_EVALUATED"
        else:
            raise Stage5aCloseoutBlocked(f"unapproved M11 evidence ref {ref!r}")
        out.append(EvidenceRef(
            evidence_id=f"m11-ev:{ref}", source_system=system,
            source_original_id=ref, cutoff_at=CUTOFF_AT,
            source_quality=quality, adapter_or_rule_version=ADAPTER_VERSION,
            license_and_retention_class="INTERNAL_READONLY_M01_FACT",
            snapshot_or_stable_ref=ref,
            content_hash=ref.rsplit(":", 1)[-1]
            if _SHA256.fullmatch(ref.rsplit(":", 1)[-1]) else None,
            verification_limit_note="; ".join(STAGE5A_M11_EVIDENCE_DISCLOSURES)
            if ref.startswith("SSE_BOARD_CODE_TABLE-v1:") else None))
    return tuple(out)


def m11_save_request(run: Any, context: ExecutionContext) -> ArtifactSaveRequest:
    """Save request from Stage5aM11Run.save_binding() literals only."""
    b, p = run.save_binding(), run.artifact
    expected = {
        "producer": "M11", "artifact_kind": M11_ARTIFACT_KIND,
        "digest_route": ("M11", "M11-DIGEST-v1", M11_ARTIFACT_KIND),
        "subject_ref": M11_SUBJECT_REF, "target_scope_key": M11_TARGET_SCOPE_KEY,
        "rule_version": M11_RULE_VERSION, "upstream_pinned_refs": (),
        "handover_edges": (), "legal_empty_version": LEGAL_EMPTY_VERSION,
        "principal_id": "M11", "schema": ISOLATED_SCHEMA,
        "trade_date": "2026-12-03", "cutoff_at": "2026-12-03T23:59:59+08:00",
        "read_semantics": "CURRENT_READ",
    }
    bad = {k: (b.get(k), v) for k, v in expected.items() if b.get(k) != v}
    if bad or b["scope_version"] != p.universe_scope_ref \
            or b["natural_version_key"] != p.study_version \
            or tuple(b["limitations"]) != SSE_ONLY_LIMITATIONS:
        raise Stage5aCloseoutBlocked(f"M11 save binding outside approval: {bad}")
    return ArtifactSaveRequest(
        context=context, operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW,
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module="M11", artifact_kind=M11_ARTIFACT_KIND,
        natural_version_key=p.study_version, subject_ref=M11_SUBJECT_REF,
        target_scope_key=M11_TARGET_SCOPE_KEY, trade_date=p.trade_date,
        cutoff_at=p.cutoff_at, read_semantics="CURRENT_READ",
        contract_version=M11_RULE_VERSION, rule_version=M11_RULE_VERSION,
        digest_schema_version="M11-DIGEST-v1", content_digest=p.content_digest,
        artifact_status=p.artifact_status,
        digest_publish_eligibility=p.digest_publish_eligibility,
        payload_envelope=p, evidence_refs=m11_evidence_refs(b["evidence_refs"]),
        upstream_pinned_refs=(), handover_edges=(),
        scope_version=p.universe_scope_ref, parameter_version=None,
        limitations_and_open_disclosures=SSE_ONLY_LIMITATIONS)


def m11_attribution_problems(req: ArtifactSaveRequest, p: Any,
                             verified: str) -> list[tuple[str, str]]:
    """Closed E2 attribution for the exact M11 verifier route.

    study_version is recomputed with the engine derivation from a
    request rebuilt out of the payload (study_version=None), so an
    explicit or run_id-bearing version cannot pass.  Evidence must be
    exactly the code table, legal-empty, internal source, one SZSE and
    one BSE excluded-set ref, and the DF-07 refs the items consumed.
    """
    from engines.theme_engine.m11_strong_stock import derive_study_version
    out: list[tuple[str, str]] = []

    def check(field, got, want):
        if got != want:
            out.append((field, f"{field}={got!r} != {want!r}"))

    check("artifact_kind", req.artifact_kind, M11_ARTIFACT_KIND)
    check("subject_ref", req.subject_ref, M11_SUBJECT_REF)
    check("target_scope_key", req.target_scope_key, M11_TARGET_SCOPE_KEY)
    check("contract_version", req.contract_version, M11_RULE_VERSION)
    check("rule_version", req.rule_version, M11_RULE_VERSION)
    check("payload.rule_version", p.rule_version, M11_RULE_VERSION)
    check("digest_schema_version", req.digest_schema_version, "M11-DIGEST-v1")
    check("payload.digest_schema_version", p.digest_schema_version, "M11-DIGEST-v1")
    check("entry_kind", p.entry_kind.value, "E2_INDEPENDENT_TWO_BOARD_OBSERVATION")
    check("trade_date", req.trade_date, TRADE_DATE)
    check("payload.trade_date", p.trade_date, TRADE_DATE)
    check("cutoff_at", req.cutoff_at, CUTOFF_AT)
    check("payload.cutoff_at", p.cutoff_at, CUTOFF_AT)
    check("payload.read_semantics", p.read_semantics, "CURRENT_READ")
    check("artifact_status", req.artifact_status, p.artifact_status)
    check("digest_publish_eligibility", req.digest_publish_eligibility,
          p.digest_publish_eligibility)
    if p.digest_publish_eligibility is PublishEligibility.PUBLISHABLE:
        out.append(("digest_publish_eligibility",
                    "SSE-only E2 is never unrestricted PUBLISHABLE"))
    check("scope_version", req.scope_version, p.universe_scope_ref)
    check("observation_pool_snapshot_version",
          p.observation_pool_snapshot_version, LEGAL_EMPTY_VERSION)
    check("natural_version_key", req.natural_version_key, p.study_version)
    check("upstream_pinned_refs", tuple(req.upstream_pinned_refs), ())
    check("handover_edges", tuple(req.handover_edges), ())
    check("parent_version_ref", req.parent_version_ref, None)
    check("parameter_version", req.parameter_version, None)
    check("limitations_and_open_disclosures",
          tuple(req.limitations_and_open_disclosures), SSE_ONLY_LIMITATIONS)
    for field in ("live_mainline_dependency", "m09_cycle_dependency",
                  "m10_role_dependency"):
        check(field, getattr(p, field), "NONE")
    for field in ("formal_mainline_pool_written",
                  "grants_mainline_or_leader_identity", "formal_pool_mutated",
                  "formal_cmd_triggered", "revokes_formal_role",
                  "trading_advice_generated", "truncation_applied",
                  "s_leg_invoked"):
        if getattr(p, field) is not False:
            out.append((field, f"{field} must be exact False"))
    ids = tuple(i.qualification_key.stock_id for i in p.observation_items)
    if ids != tuple(sorted(set(ids))) or any(
            len(s) != 9 or not s.endswith(".SH") for s in ids):
        out.append(("observation_items", "universe must be ascending unique .SH"))
    rebuilt = IndependentTwoBoardObservationRequest(
        trade_date=p.trade_date, cutoff_at=p.cutoff_at, run_id=p.run_id,
        purpose=PURPOSE, observation_pool_snapshot_version=LEGAL_EMPTY_VERSION,
        universe_scope_ref=p.universe_scope_ref, universe_stock_ids=ids,
        rule_version=M11_RULE_VERSION, study_version=None, persist_to_m12=False)
    check("study_version", p.study_version,
          derive_study_version(rebuilt, "e2", p.universe_scope_ref))
    table = code_table_ref()
    df07: set[str] = set()
    for i in p.observation_items:
        if i.observation_qualification_layer.c_gate_applied is not False:
            out.append(("c_gate_applied", "c_gate_applied must be exact False"))
            break
        if i.observation_qualification_layer.original_theme_attribution_ref \
                != "UNATTRIBUTED_OR_UNKNOWN":
            out.append(("original_theme_attribution_ref",
                        "theme attribution has no supplier this package"))
            break
        if i.two_board_fact_layer.board_and_st_regime_ref not in (None, table):
            out.append(("board_and_st_regime_ref", "code table binding mismatch"))
            break
        df07.update(i.two_board_fact_layer.df07_evidence_refs)
    refs = [e.source_original_id for e in req.evidence_refs]
    excluded = [r for r in refs if _EXCLUDED_REF.fullmatch(r)]
    fixed = {table, f"legal-empty:{LEGAL_EMPTY_VERSION}",
             f"internal-source:{LEGAL_EMPTY_SOURCE}"}
    if (set(refs) != fixed | df07 | set(excluded) or len(refs) != len(set(refs))
            or sorted(r.split("-")[0] for r in excluded) != ["bse", "szse"]
            or not df07 or any(not _DF07_REF.fullmatch(r) for r in df07)):
        out.append(("evidence_refs",
                    "evidence must be table+legal-empty+source+SZSE/BSE+consumed DF-07"))
    else:
        check("evidence_refs", tuple(req.evidence_refs),
              m11_evidence_refs(tuple(sorted(refs))))
    return out


def save_stage5a_m11(service: Any, run: Any, *, run_id: str,
                     correlation_id: str) -> dict[str, Any]:
    """Real save + pinned readback; conflict keeps the M11 contract code."""
    request = m11_save_request(
        run, m11_context(run_id=run_id, correlation_id=correlation_id))
    receipt, readback, diags = save_and_readback(
        service, request,
        # Digest excludes run_id; a reused asset keeps the first run_id.
        payload_equal=lambda got, want: replace(got, run_id=want.run_id) == want)
    diagnostics = list(diags)
    conflict = any(d.code == "M12_VERSION_CONFLICT" for d in diagnostics)
    if conflict:
        diagnostics.append(Diagnostic(
            "M11_STUDY_VERSION_CONFLICT",
            "same derived study_version, different digest/meta; stored "
            "version untouched", field="study_version"))
    saved = receipt.save_status is SaveStatus.SAVED and readback is not None \
        and not [d for d in diagnostics if d.code.endswith("READBACK_MISMATCH")]
    return {
        "study_version": run.artifact.study_version,
        "content_digest": run.artifact.content_digest,
        "save_status": receipt.save_status.value if saved or conflict
        else SaveStatus.SAVE_FAILED.value,
        "reused": bool(receipt.idempotent_reused),
        "pinned_version_ref": receipt.pinned_version_ref,
        "readback": bool(saved),
        "outer_publish_eligibility": "NOT_PUBLISHED",
        "job_status": "FAILED" if conflict or not saved
        else run.artifact.artifact_status.value,
        "diagnostics": [f"{d.code}:{d.message}" for d in diagnostics]}


# ---------------------------------------------------------------------------
# Legal-empty snapshot: isolated schema write path (existing table only)
# ---------------------------------------------------------------------------

def write_legal_empty_snapshot(repository: Any, context: ExecutionContext,
                               *, pgpassfile: str | None) -> dict[str, Any]:
    """Insert/reuse the one authorised legal-empty snapshot, then audit.

    Existing STAGE1_SHAPE snapshot table, no new table and no DDL.  The
    approved row carries no digest literal, so content_digest stays
    NULL and a stored digest is a conflict.  Same version with any
    other content is refused, never overwritten.
    """
    import psycopg2
    from core.contracts.m12 import AuthorizationDecisionKind
    from engines.support_engine.m12_collaboration import make_audit_record
    schema = getattr(repository, "schema", None)
    if schema != ISOLATED_SCHEMA:
        raise Stage5aCloseoutBlocked(
            f"legal-empty write refused outside {ISOLATED_SCHEMA}: {schema!r}")
    principal = context.verified_caller_principal
    if principal is None or principal.principal_id != "M11":
        raise Stage5aCloseoutBlocked("legal-empty write requires principal M11")
    row = legal_empty_row()
    existing = repository.get_snapshot(snapshot_domain=LEGAL_EMPTY_DOMAIN,
                                       snapshot_version=LEGAL_EMPTY_VERSION)
    reused = existing is not None
    if reused:
        violation = validate_legal_empty_row(existing, schema=schema,
                                             principal_id="M11")
        if violation or existing.get("content_digest") is not None:
            raise Stage5aCloseoutBlocked(
                f"same legal-empty version, different content: {violation}")
    else:
        if pgpassfile:
            os.environ["PGPASSFILE"] = pgpassfile  # reference only
        connection = psycopg2.connect(
            options="-c statement_timeout=30000 -c lock_timeout=10000",
            **M12_CONNECT_PARAMS)
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'INSERT INTO "{ISOLATED_SCHEMA}"."m12_formal_history_snapshots" '
                    "(snapshot_domain,snapshot_version,trade_date,cutoff_at,"
                    "snapshot_as_of_basis,contains_same_day_t_cmd_changes,"
                    "coverage_status,is_verified_legal_empty,seed_provenance,"
                    "records,isolated_unconfirmed_candidates,"
                    "candidate_channel_status,content_digest) VALUES "
                    "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,NULL)",
                    (row["snapshot_domain"], row["snapshot_version"],
                     row["trade_date"], row["cutoff_at"],
                     row["snapshot_as_of_basis"],
                     row["contains_same_day_t_cmd_changes"],
                     row["coverage_status"], row["is_verified_legal_empty"],
                     row["seed_provenance"], json.dumps(row["records"]),
                     json.dumps(row["isolated_unconfirmed_candidates"]),
                     row["candidate_channel_status"]))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        stored = repository.get_snapshot(snapshot_domain=LEGAL_EMPTY_DOMAIN,
                                         snapshot_version=LEGAL_EMPTY_VERSION)
        if stored is None or validate_legal_empty_row(
                stored, schema=schema, principal_id="M11") \
                or stored.get("content_digest") is not None:
            raise Stage5aCloseoutBlocked("legal-empty readback mismatch")
    repository.append_audit(make_audit_record(
        context, OperationChannel.READ_RS05_SNAPSHOT,
        f"{LEGAL_EMPTY_SOURCE}:{LEGAL_EMPTY_DOMAIN}:{LEGAL_EMPTY_VERSION}:"
        f"{'reused' if reused else 'inserted'}",
        declared_producer_module="M11",
        auth_decision=AuthorizationDecisionKind.ALLOWED))
    return {"snapshot_domain": LEGAL_EMPTY_DOMAIN,
            "snapshot_version": LEGAL_EMPTY_VERSION, "reused": reused,
            "records": 0, "content_digest": None}


# ---------------------------------------------------------------------------
# Formal preflight / identity list / double run (not run by import)
# ---------------------------------------------------------------------------

def _readonly_rows(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    import psycopg2
    from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    connection = psycopg2.connect(
        options="-c statement_timeout=30000 -c default_transaction_read_only=on",
        **M12_CONNECT_PARAMS)
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            names = [c[0] for c in cursor.description]
            return [dict(zip(names, r)) for r in cursor.fetchall()]
    finally:
        connection.rollback()
        connection.close()


def asset_identity_list() -> dict[str, Any]:
    """Stage 1-4 identity list (all non-5a modules) plus summary hash."""
    rows = _readonly_rows(
        f'SELECT pinned_version_ref,producer_module,artifact_kind,'
        f'natural_version_key,content_digest FROM "{ISOLATED_SCHEMA}".'
        '"m12_assets" WHERE producer_module NOT IN (%s,%s) '
        "ORDER BY pinned_version_ref", ("M03", "M11"))
    canonical = json.dumps(rows, ensure_ascii=False, sort_keys=True,
                           separators=(",", ":")).encode("utf-8")
    return {"count": len(rows), "rows": rows,
            "sha256": hashlib.sha256(canonical).hexdigest()}


def formal_preflight(repository: Any, *, stage4_dump: Path,
                     stage4_dump_sha256: str,
                     stage4_dump_bytes: int) -> dict[str, Any]:
    """Read-only gate: dump identity, budget, composition, public zero.

    Dump coverage of structure/stock is asserted by the caller supplying
    the stage-4 dump identity it verified; this function re-measures
    bytes/SHA and refuses any mismatch, a STOP budget, non-zero public,
    or a stage 1-4 stock other than the recorded 2,336.
    """
    if getattr(repository, "schema", None) != ISOLATED_SCHEMA:
        raise Stage5aCloseoutBlocked("formal preflight requires isolated schema")
    data = stage4_dump.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if len(data) != stage4_dump_bytes or digest != stage4_dump_sha256:
        raise Stage5aCloseoutBlocked(
            f"stage-4 dump identity mismatch: bytes={len(data)} sha256={digest}")
    budget = repository.check_budget()
    counts = repository.acceptance_row_counts()
    if budget.status == "STOP" or set(counts["public"].values()) != {0}:
        raise Stage5aCloseoutBlocked(
            f"budget/public gate: {budget.message} {counts['public']}")
    identity = asset_identity_list()
    if identity["count"] != 2336:
        raise Stage5aCloseoutBlocked(
            f"stage 1-4 stock is {identity['count']}, not recorded 2336")
    composition = _readonly_rows(
        f'SELECT producer_module,artifact_kind,count(*) AS n FROM '
        f'"{ISOLATED_SCHEMA}"."m12_assets" GROUP BY 1,2 ORDER BY 1,2')
    return {"stage4_dump": {"path": str(stage4_dump), "bytes": len(data),
                            "sha256": digest},
            "budget": {"status": budget.status,
                       "disk_avail_bytes": budget.disk_avail_bytes,
                       "db_bytes": budget.db_bytes},
            "row_counts": counts, "composition": composition,
            "stage1_4_identity": identity}


def run_formal_closeout(*, stage4_dump: Path, stage4_dump_sha256: str,
                        stage4_dump_bytes: int,
                        m03_reconciled_ref: str) -> dict[str, Any]:
    """Formal double run.  Call only after M03 reconciliation passes."""
    if not m03_reconciled_ref.strip():
        raise Stage5aCloseoutBlocked("M03 reconciliation reference required")
    from engines.support_engine.m12_collaboration import M12Service
    from runtime.e2e_stage5a_m03 import (
        PURPOSE as M03_PURPOSE, compute_stage5a_m03, save_stage5a_m03)
    from runtime.e2e_stage5a_m11 import run_stage5a_m11
    from runtime.e2e_stage1 import SOURCE_DSN
    from source_adapters.market.m01_postgres import (
        PostgresM01Adapter, psycopg2_connection_factory)
    from source_adapters.market.m12_postgres import (
        DEFAULT_PGPASSFILE, STAGE1_SHAPE, bootstrap_m12)
    repository = bootstrap_m12(schema=ISOLATED_SCHEMA, shape=STAGE1_SHAPE,
                               pgpassfile=DEFAULT_PGPASSFILE,
                               **M12_CONNECT_PARAMS)
    before = formal_preflight(repository, stage4_dump=stage4_dump,
                              stage4_dump_sha256=stage4_dump_sha256,
                              stage4_dump_bytes=stage4_dump_bytes)
    service = M12Service(repository)
    m01 = PostgresM01Adapter(psycopg2_connection_factory(SOURCE_DSN),
                             allowed_all_purposes={M03_PURPOSE})
    computation = compute_stage5a_m03(m01, window_start=M03_WINDOW_START)
    runs = []
    for suffix in ("a", "b"):  # same inputs, different run_id
        legal = write_legal_empty_snapshot(
            repository, m11_context(run_id=f"stage5a-formal-{suffix}",
                                    correlation_id=f"stage5a-formal-{suffix}"),
            pgpassfile=DEFAULT_PGPASSFILE)
        m03 = save_stage5a_m03(service, computation,
                               run_id=f"stage5a-formal-m03-{suffix}",
                               correlation_id=f"stage5a-formal-{suffix}")
        m11_run = run_stage5a_m11(run_id=f"stage5a-formal-m11-{suffix}")
        m11 = save_stage5a_m11(service, m11_run,
                               run_id=f"stage5a-formal-m11-{suffix}",
                               correlation_id=f"stage5a-formal-{suffix}")
        if any(r["save_status"] != "SAVED" or not r["readback"] for r in m03) \
                or m11["save_status"] != "SAVED" or not m11["readback"]:
            raise Stage5aCloseoutBlocked(
                f"formal run {suffix} save/readback failure: {m11} "
                f"{[r for r in m03 if r['save_status'] != 'SAVED'][:3]}")
        runs.append({"legal_empty": legal, "m03": m03, "m11": m11,
                     "m03_summary": dict(computation.summary)})
    if [r["pinned_version_ref"] for r in runs[0]["m03"]] != \
            [r["pinned_version_ref"] for r in runs[1]["m03"]] \
            or runs[0]["m11"]["pinned_version_ref"] != \
            runs[1]["m11"]["pinned_version_ref"] or not runs[1]["m11"]["reused"]:
        raise Stage5aCloseoutBlocked("double run did not reuse identical refs")
    after_counts = repository.acceptance_row_counts()
    after_identity = asset_identity_list()
    if after_identity != before["stage1_4_identity"] \
            or set(after_counts["public"].values()) != {0}:
        raise Stage5aCloseoutBlocked("stage 1-4 identity or public zero changed")
    return {"m03_reconciled_ref": m03_reconciled_ref, "before": before,
            "runs": runs, "after_row_counts": after_counts,
            "after_composition": _readonly_rows(
                f'SELECT producer_module,artifact_kind,count(*) AS n FROM '
                f'"{ISOLATED_SCHEMA}"."m12_assets" GROUP BY 1,2 ORDER BY 1,2'),
            "stage1_4_identity_unchanged": True}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage4-dump", required=True)
    ap.add_argument("--stage4-dump-sha256", required=True)
    ap.add_argument("--stage4-dump-bytes", required=True, type=int)
    ap.add_argument("--m03-reconciled-ref", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--execute-formal", action="store_true",
                    help="without this flag only the read-only preflight runs")
    args = ap.parse_args()
    if args.execute_formal:
        result = run_formal_closeout(
            stage4_dump=Path(args.stage4_dump),
            stage4_dump_sha256=args.stage4_dump_sha256,
            stage4_dump_bytes=args.stage4_dump_bytes,
            m03_reconciled_ref=args.m03_reconciled_ref)
    else:
        from source_adapters.market.m12_postgres import (
            DEFAULT_PGPASSFILE, STAGE1_SHAPE, PostgresM12Repository)
        repository = PostgresM12Repository(
            schema=ISOLATED_SCHEMA, shape=STAGE1_SHAPE,
            pgpassfile=DEFAULT_PGPASSFILE, **M12_CONNECT_PARAMS)
        result = {"preflight_only": True, "preflight": formal_preflight(
            repository, stage4_dump=Path(args.stage4_dump),
            stage4_dump_sha256=args.stage4_dump_sha256,
            stage4_dump_bytes=args.stage4_dump_bytes)}
    Path(args.output).write_text(json.dumps(
        result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({"output": args.output,
                      "execute_formal": bool(args.execute_formal)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
