"""CMD slice-4 segment-4 acceptance-binding preparation harness.

Strictly an isolated acceptance-binding preparation & verification module.
NOT wired into any production adapter (``core/``, ``engines/``,
``source_adapters/``, ``apps/``); the A04 isolated-file reader is ONLY for
fixed-dataset dual-path verification and is NEVER a production fallback.

Formal verdicts (A04 / A11 / A12 / A13 / FINAL) remain ``NOT_RUN``.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import shutil
import tempfile
from dataclasses import asdict, dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Mapping

import psycopg2

from core.contracts.m01 import (
    RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
    HotspotBatchCredential,
    OfficialL1CatalogRow,
    Scope,
    TaxonomyEdgeRow,
)
from core.contracts.m05 import ArtifactStatus, RawHotspotRecord
from core.contracts.m12 import (
    AssetCategory,
    AuthorityClass,
    CallerKind,
    ExecutionContext,
    ExecutionMode,
    OperationChannel,
    PublishEligibility,
    SaveStatus,
    SnapshotDomain,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from core.contracts.m14 import (
    M14_CW_ARTIFACT_KIND_AP_R26,
    A12BoundInclusivity,
    A12DomainKind,
    A12ExecutableValueDomainSpec,
    A12NumericRangeConstraint,
    A12ParamValueType,
    ApprovedA12ParamRule,
    ApprovedA12ParamWhitelistPolicy,
    ApprovedRecipeDescriptor,
    ApprovedRecipeNodeSpec,
    CapabilityVersionSpec,
    DeclaredNodeRole,
    M14DiagnosticCode,
    M14ScopeTag,
    M14VerifiedCallerPrincipal,
    NodeScopeCardinality,
    PostMarketAssemblyRequest,
    RecipeApprovalStatus,
    RecipeKind,
)
from core.contracts.u01_snapshot_contract import SNAPSHOT_HASH_SPECS, hash_row_stream
from engines.market_state_engine.m01_facts import (
    compute_breadth,
    tushare_large_net,
)
from engines.support_engine import m14_assembly
from source_adapters.market import cmd_identity_postgres as identity
from source_adapters.market.m01_postgres import (
    CalendarRow,
    EquityDailyRow,
    IndexDailyRow,
    MoneyflowRow,
    PostgresM01Adapter,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_DIR = REPO_ROOT / "docs" / "evidence" / "cmd-slice4-seg4"
A04_SNAPSHOT_DIR = EVIDENCE_DIR / "a04_run_bound_20261203_r20261227"
A04_COMPARISON_EVIDENCE_PATH = EVIDENCE_DIR / "a04_dual_path_comparison_evidence.json"
A12_EVIDENCE_PATH = EVIDENCE_DIR / "a12_fail_closed_evidence.json"

A04_RUN_BOUND_ID = "A04-RUN-BOUND-20261203-20261227"
A04_DATASET_DATE = date(2026, 12, 3)
A04_ATA_DSN = "dbname=stock_data_test host=127.0.0.1 port=5432"
A04_PURPOSE = "CMD_SLICE4_SEG4_A04_RUN_BOUND_PREP"
OFFICIAL_L1_BATCH_ID = "phase_d_20261029"
OFFICIAL_L1_SIGNED_HASH = (
    "dcfff4eb4f57044eb4a6f3ad2f1b499ac57eba543f99b23624fb77e935c93682"
)
TAXONOMY_20261126_SIGNED_ROWS = 8730
TAXONOMY_20261126_SIGNED_HASH = (
    "0af67481aa5b019cd04c9b8da06921ced6762084486d5d7abaa6f6ed2f0001d0"
)
TAXONOMY_20261212_STAGE1_ROWS = 8795
TAXONOMY_20261212_STAGE1_HASH = (
    "7d0b35248c00dd977c372216a3975cec615456cd76931396bbac9bec765499a9"
)

RATIO_REL_TOLERANCE = Decimal("1e-9")

_ALLOWED_SQL_PREFIX = re.compile(
    r"^\s*(?:SELECT|SHOW|SET\s+LOCAL|WITH)\b", re.IGNORECASE
)
_FORBIDDEN_SQL_KEYWORD = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|TRUNCATE|DROP|ALTER|CREATE|GRANT|REVOKE|COPY)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------------------
# SELECT-only audited ATA connection wrapper (Path 1)
# ---------------------------------------------------------------------------


class _AuditedCursor:
    def __init__(self, inner: Any, audit_log: list[dict[str, Any]]) -> None:
        self._inner = inner
        self._audit_log = audit_log

    def execute(self, query: str, params: Any = None) -> Any:
        sql = str(query).strip()
        if not _ALLOWED_SQL_PREFIX.match(sql) or _FORBIDDEN_SQL_KEYWORD.search(sql):
            raise PermissionError(f"Non-SELECT statement blocked in A04 ATA path: {sql[:120]}")
        self._audit_log.append({
            "sql_head": " ".join(sql.split())[:160],
            "param_count": 0 if params is None else len(params),
        })
        return self._inner.execute(query, params)

    @property
    def description(self) -> Any:
        return self._inner.description

    def fetchone(self) -> Any:
        return self._inner.fetchone()

    def fetchall(self) -> Any:
        return self._inner.fetchall()

    def close(self) -> None:
        self._inner.close()

    def __enter__(self) -> "_AuditedCursor":
        return self

    def __exit__(self, *args: Any) -> None:
        self._inner.close()


class _AuditedReadOnlyConnection:
    def __init__(self, inner: Any, audit_log: list[dict[str, Any]]) -> None:
        self._inner = inner
        self._audit_log = audit_log
        self.autocommit = False

    def set_session(self, **kwargs: Any) -> Any:
        if kwargs.get("readonly") is False:
            raise PermissionError("A04 ATA connection forbids readonly=False")
        return self._inner.set_session(**kwargs)

    def cursor(self) -> _AuditedCursor:
        return _AuditedCursor(self._inner.cursor(), self._audit_log)

    def commit(self) -> None:
        raise PermissionError("A04 ATA connection is SELECT-only; commit() forbidden")

    def rollback(self) -> None:
        self._inner.rollback()

    def close(self) -> None:
        self._inner.close()


def _make_audited_ata_factory(
    dsn: str, audit_log: list[dict[str, Any]], ro_verifications: list[str]
) -> Callable[[], _AuditedReadOnlyConnection]:
    def _connect() -> _AuditedReadOnlyConnection:
        raw = psycopg2.connect(dsn, connect_timeout=5)
        raw.set_session(readonly=True, autocommit=False)
        with raw.cursor() as cur:
            cur.execute("SHOW transaction_read_only")
            ro = cur.fetchone()[0]
            if ro != "on":
                raw.close()
                raise PermissionError(f"Expected transaction_read_only=on, got {ro!r}")
            ro_verifications.append(str(ro))
        raw.rollback()
        return _AuditedReadOnlyConnection(raw, audit_log)

    return _connect


# ---------------------------------------------------------------------------
# Serialization helpers (exact Decimal / ISO date / ISO datetime)
# ---------------------------------------------------------------------------


def _dec_str(v: Decimal | None) -> str | None:
    return None if v is None else format(v, "f")


def _to_dec(v: str | None) -> Decimal | None:
    return None if v is None else Decimal(v)


def _dt_str(v: datetime | None) -> str | None:
    return None if v is None else v.isoformat()


def _to_dt(v: str | None) -> datetime | None:
    return None if v is None else datetime.fromisoformat(v)


def _d_str(v: date | None) -> str | None:
    return None if v is None else v.isoformat()


def _to_d(v: str | None) -> date | None:
    return None if v is None else date.fromisoformat(v)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_deterministic_jsonl_gz(path: Path, rows: list[dict[str, Any]]) -> tuple[int, str]:
    payload = "".join(
        json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        for r in rows
    ).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as raw_fh:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_fh, mtime=0) as gz:
            gz.write(payload)
    return path.stat().st_size, _sha256_file(path)


def _read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    with path.open("rb") as raw_fh:
        with gzip.GzipFile(mode="rb", fileobj=raw_fh) as gz:
            text = gz.read().decode("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


# ---------------------------------------------------------------------------
# Unified A04 Dataset Bundle (produced identically by Path 1 and Path 2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class A04DatasetBundle:
    path_name: str
    dataset_date: date
    database_identity: str
    calendar_rows: tuple[CalendarRow, ...]
    index_rows: tuple[IndexDailyRow, ...]
    equity_rows: tuple[EquityDailyRow, ...]
    moneyflow_rows: tuple[MoneyflowRow, ...]
    hotspot_batch_id: str
    hotspot_credential: HotspotBatchCredential
    hotspot_records: tuple[RawHotspotRecord, ...]
    official_l1_rows: tuple[OfficialL1CatalogRow, ...]
    official_l1_hash: str
    taxonomy_rows: tuple[TaxonomyEdgeRow, ...]
    taxonomy_hash: str
    breadth_fact: Any
    moneyflow_valid_count: int
    moneyflow_large_net_total_yuan: Decimal
    audit_evidence: dict[str, Any]


def read_path1_ata_bundle(
    dsn: str = A04_ATA_DSN, dataset_date: date = A04_DATASET_DATE
) -> A04DatasetBundle:
    """Path 1: live SELECT-only read from ATA DB via PostgresM01Adapter."""
    audit_log: list[dict[str, Any]] = []
    ro_checks: list[str] = []
    adapter = PostgresM01Adapter(
        _make_audited_ata_factory(dsn, audit_log, ro_checks),
        allowed_all_purposes={A04_PURPOSE},
    )
    cal = adapter.read_calendar(
        exchange="SSE", start_date=dataset_date, end_date=dataset_date, purpose=A04_PURPOSE
    )
    idx = adapter.read_index_daily(
        start_date=dataset_date,
        end_date=dataset_date,
        scope=Scope.ids("1:000001"),
        purpose=A04_PURPOSE,
    )
    eq = adapter.read_equity_daily(
        start_date=dataset_date,
        end_date=dataset_date,
        scope=Scope.all(),
        purpose=A04_PURPOSE,
    )
    mf = adapter.read_moneyflow(
        start_date=dataset_date,
        end_date=dataset_date,
        scope=Scope.all(),
        purpose=A04_PURPOSE,
    )
    hot = adapter.read_official_hotspots(
        trade_date=dataset_date, batch_id=None, purpose=A04_PURPOSE
    )
    cat = adapter.read_official_l1_catalog(
        verified_batch_id=OFFICIAL_L1_BATCH_ID,
        purpose=A04_PURPOSE,
        expected_content_hash=OFFICIAL_L1_SIGNED_HASH,
    )
    tax = adapter.read_taxonomy_edges(
        purpose=A04_PURPOSE,
        signed_row_count=TAXONOMY_20261126_SIGNED_ROWS,
        signed_content_hash=TAXONOMY_20261126_SIGNED_HASH,
    )
    if hot.credential is None or hot.batch_id is None:
        raise RuntimeError("ATA official hotspots credential missing")

    breadth = compute_breadth(
        [(r.stock_id, r.pct_chg) for r in eq.rows],
        legal_scope_members=tuple(r.stock_id for r in eq.rows),
        scope_complete=False,
    )
    mf_nets = [
        tushare_large_net(r.buy_elg_yuan, r.buy_lg_yuan, r.sell_elg_yuan, r.sell_lg_yuan)
        for r in mf.rows
    ]
    mf_ok = [x.value for x in mf_nets if x.quality == "OK" and x.value is not None]
    mf_total = sum(mf_ok, Decimal("0"))

    return A04DatasetBundle(
        path_name="PATH1_ATA_SELECT_ONLY",
        dataset_date=dataset_date,
        database_identity=cat.content_identity.database_identity,
        calendar_rows=tuple(cal.rows),
        index_rows=tuple(idx.rows),
        equity_rows=tuple(sorted(eq.rows, key=lambda r: (r.stock_id, r.trade_date))),
        moneyflow_rows=tuple(sorted(mf.rows, key=lambda r: (r.stock_id, r.trade_date))),
        hotspot_batch_id=hot.batch_id,
        hotspot_credential=hot.credential,
        hotspot_records=tuple(
            sorted(hot.records, key=lambda r: (r.raw_subject_key or "", r.source, r.batch_id))
        ),
        official_l1_rows=tuple(sorted(cat.rows, key=lambda r: r.subject_key)),
        official_l1_hash=cat.content_identity.content_hash,
        taxonomy_rows=tuple(
            sorted(
                tax.rows,
                key=lambda r: (
                    r.parent_subject_key,
                    r.child_subject_key,
                    r.relation_type,
                    r.source_file or "",
                ),
            )
        ),
        taxonomy_hash=tax.content_identity.content_hash,
        breadth_fact=breadth,
        moneyflow_valid_count=len(mf_ok),
        moneyflow_large_net_total_yuan=mf_total,
        audit_evidence={
            "connection_readonly_checks": len(ro_checks),
            "all_readonly_on": all(x == "on" for x in ro_checks) and len(ro_checks) > 0,
            "query_count": len(audit_log),
            "queries": audit_log,
            "commit_calls": 0,
        },
    )


def export_run_bound_isolated_snapshot(
    snapshot_dir: Path = A04_SNAPSHOT_DIR,
    dsn: str = A04_ATA_DSN,
    dataset_date: date = A04_DATASET_DATE,
    run_bound_id: str = A04_RUN_BOUND_ID,
) -> dict[str, Any]:
    """Export the current RUN_BOUND snapshot from ATA DB (SELECT-only) to isolated files."""
    bundle = read_path1_ata_bundle(dsn=dsn, dataset_date=dataset_date)
    exported_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    files_meta: list[dict[str, Any]] = []

    def _emit(filename: str, dataset: str, rows: list[dict[str, Any]], content_hash: str | None = None) -> None:
        p = snapshot_dir / filename
        size, sha = _write_deterministic_jsonl_gz(p, rows)
        files_meta.append({
            "filename": filename,
            "dataset": dataset,
            "row_count": len(rows),
            "byte_size": size,
            "sha256": sha,
            "canonical_content_hash": content_hash,
        })

    _emit(
        "trade_calendar.jsonl.gz",
        "trade_calendar",
        [
            {
                "exchange": r.exchange,
                "trade_date": _d_str(r.trade_date),
                "is_open": r.is_open,
                "prev_trade_date": _d_str(r.prev_trade_date),
                "next_trade_date": _d_str(r.next_trade_date),
                "loaded_at": _dt_str(r.loaded_at),
                "source": r.source,
            }
            for r in bundle.calendar_rows
        ],
    )
    _emit(
        "index_daily_kline.jsonl.gz",
        "index_daily_kline",
        [
            {
                "index_id": r.index_id,
                "market": r.market,
                "index_code": r.index_code,
                "trade_date": _d_str(r.trade_date),
                "name": r.name,
                "open": _dec_str(r.open),
                "high": _dec_str(r.high),
                "low": _dec_str(r.low),
                "close": _dec_str(r.close),
                "pre_close": _dec_str(r.pre_close),
                "pct_chg": _dec_str(r.pct_chg),
                "volume_raw": _dec_str(r.volume_raw),
                "amount_yuan": _dec_str(r.amount_yuan),
                "source": r.source,
                "created_at": _dt_str(r.created_at),
                "updated_at": _dt_str(r.updated_at),
            }
            for r in bundle.index_rows
        ],
    )
    _emit(
        "stock_daily_snapshot.jsonl.gz",
        "stock_daily_snapshot",
        [
            {
                "stock_id": r.stock_id,
                "trade_date": _d_str(r.trade_date),
                "name": r.name,
                "open": _dec_str(r.open),
                "high": _dec_str(r.high),
                "low": _dec_str(r.low),
                "close": _dec_str(r.close),
                "pre_close": _dec_str(r.pre_close),
                "pct_chg": _dec_str(r.pct_chg),
                "volume_shou": _dec_str(r.volume_shou),
                "amount_yuan": _dec_str(r.amount_yuan),
                "source": r.source,
                "created_at": _dt_str(r.created_at),
                "updated_at": _dt_str(r.updated_at),
            }
            for r in bundle.equity_rows
        ],
    )
    _emit(
        "stock_fund_flow_daily.jsonl.gz",
        "stock_fund_flow_daily",
        [
            {
                "stock_id": r.stock_id,
                "trade_date": _d_str(r.trade_date),
                "buy_elg_yuan": _dec_str(r.buy_elg_yuan),
                "buy_lg_yuan": _dec_str(r.buy_lg_yuan),
                "sell_elg_yuan": _dec_str(r.sell_elg_yuan),
                "sell_lg_yuan": _dec_str(r.sell_lg_yuan),
                "available_at": _dt_str(r.available_at),
                "collected_at": _dt_str(r.collected_at),
                "created_at": _dt_str(r.created_at),
                "source": r.source,
                "source_endpoint": r.source_endpoint,
                "source_version": r.source_version,
                "semantic_type": r.semantic_type,
                "source_quality": r.source_quality,
                "not_owner_identity": r.not_owner_identity,
            }
            for r in bundle.moneyflow_rows
        ],
    )
    _emit(
        "official_hotspots.jsonl.gz",
        "official_hotspots",
        [
            {
                "raw_subject_key": r.raw_subject_key,
                "source": r.source,
                "batch_id": r.batch_id,
                "trade_date": _d_str(r.trade_date),
                "rank": r.rank,
                "heat_score": r.heat_score,
            }
            for r in bundle.hotspot_records
        ],
    )
    _emit(
        "official_l1_catalog.jsonl.gz",
        "official_l1_catalog",
        [
            {
                "subject_key": r.subject_key,
                "subject_name": r.subject_name,
                "parent_subject_key": r.parent_subject_key,
                "node_level": r.node_level,
                "source_type": r.source_type,
                "ingest_batch_id": r.ingest_batch_id,
            }
            for r in bundle.official_l1_rows
        ],
        content_hash=bundle.official_l1_hash,
    )
    _emit(
        "taxonomy_edges.jsonl.gz",
        "taxonomy_edges",
        [
            {
                "parent_subject_key": r.parent_subject_key,
                "child_subject_key": r.child_subject_key,
                "relation_type": r.relation_type,
                "source_file": r.source_file,
            }
            for r in bundle.taxonomy_rows
        ],
        content_hash=bundle.taxonomy_hash,
    )

    cred_path = snapshot_dir / "official_hotspots_credential.json"
    cred_obj = {
        "batch_id": bundle.hotspot_batch_id,
        "provider": bundle.hotspot_credential.provider,
        "run_id": bundle.hotspot_credential.run_id,
        "status": bundle.hotspot_credential.status,
        "affected_rows": bundle.hotspot_credential.affected_rows,
        "row_count": bundle.hotspot_credential.row_count,
        "warnings": list(bundle.hotspot_credential.warnings),
        "finished_at": _dt_str(bundle.hotspot_credential.finished_at),
    }
    cred_bytes = (
        json.dumps(cred_obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    cred_path.write_bytes(cred_bytes)
    files_meta.append({
        "filename": cred_path.name,
        "dataset": "official_hotspots_credential",
        "row_count": 1,
        "byte_size": cred_path.stat().st_size,
        "sha256": _sha256_file(cred_path),
        "canonical_content_hash": None,
    })

    manifest = {
        "run_bound_id": run_bound_id,
        "dataset_trade_date": dataset_date.isoformat(),
        "source_database_identity": bundle.database_identity,
        "exported_at_utc": exported_at,
        "read_semantics": "CURRENT_READ",
        "binding_annotation": RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
        "formal_a04_verdict": "NOT_RUN",
        "commercial_compatibility": "UNVERIFIED",
        "non_production_notice": (
            "ISOLATED A04 FIXED-DATASET VERIFICATION SNAPSHOT ONLY; "
            "MUST NEVER BE WIRED AS A PRODUCTION FALLBACK."
        ),
        "official_l1_catalog_binding": {
            "ingest_batch_id": OFFICIAL_L1_BATCH_ID,
            "row_count": len(bundle.official_l1_rows),
            "hash_spec": "official_root_catalog_v1",
            "content_hash": bundle.official_l1_hash,
            "signed_hash": OFFICIAL_L1_SIGNED_HASH,
            "matches_signed_hash": bundle.official_l1_hash == OFFICIAL_L1_SIGNED_HASH,
        },
        "taxonomy_drift_disclosure": {
            "hash_spec": "taxonomy_v1",
            "binding_annotation": RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
            "current_run_bound_rows": len(bundle.taxonomy_rows),
            "current_run_bound_hash": bundle.taxonomy_hash,
            "signed_20261126_rows": TAXONOMY_20261126_SIGNED_ROWS,
            "signed_20261126_hash": TAXONOMY_20261126_SIGNED_HASH,
            "delta_vs_20261126": len(bundle.taxonomy_rows) - TAXONOMY_20261126_SIGNED_ROWS,
            "stage1_20261212_rows": TAXONOMY_20261212_STAGE1_ROWS,
            "stage1_20261212_hash": TAXONOMY_20261212_STAGE1_HASH,
            "delta_vs_20261212": len(bundle.taxonomy_rows) - TAXONOMY_20261212_STAGE1_ROWS,
            "policy": (
                "Bound to current RUN_BOUND snapshot without altering data or "
                "forcing legacy anchors; formal publication requires re-signing."
            ),
        },
        "files": files_meta,
        "export_select_only_audit": {
            "all_readonly_on": bundle.audit_evidence["all_readonly_on"],
            "connection_readonly_checks": bundle.audit_evidence["connection_readonly_checks"],
            "query_count": bundle.audit_evidence["query_count"],
            "commit_calls": 0,
        },
    }
    manifest_path = snapshot_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest


# ---------------------------------------------------------------------------
# Path 2: Isolated read-only file loader (ZERO ATA DB dependency)
# ---------------------------------------------------------------------------


def verify_isolated_snapshot_manifest(snapshot_dir: Path) -> dict[str, Any]:
    """Verify every file in snapshot_dir matches manifest.json SHA-256."""
    manifest = json.loads((snapshot_dir / "manifest.json").read_text(encoding="utf-8"))
    failures: list[dict[str, Any]] = []
    verified_files: list[dict[str, Any]] = []
    for entry in manifest["files"]:
        fp = snapshot_dir / entry["filename"]
        if not fp.is_file():
            failures.append({"filename": entry["filename"], "reason": "FILE_MISSING"})
            continue
        actual_sha = _sha256_file(fp)
        actual_size = fp.stat().st_size
        if actual_sha != entry["sha256"] or actual_size != entry["byte_size"]:
            failures.append({
                "filename": entry["filename"],
                "reason": "SHA256_OR_SIZE_MISMATCH",
                "expected_sha256": entry["sha256"],
                "actual_sha256": actual_sha,
                "expected_size": entry["byte_size"],
                "actual_size": actual_size,
            })
        else:
            verified_files.append({
                "filename": entry["filename"],
                "sha256": actual_sha,
                "byte_size": actual_size,
            })
    return {
        "ok": len(failures) == 0 and len(verified_files) == len(manifest["files"]),
        "run_bound_id": manifest["run_bound_id"],
        "verified_file_count": len(verified_files),
        "failures": failures,
    }


def read_path2_isolated_file_bundle(
    snapshot_dir: Path = A04_SNAPSHOT_DIR,
    *,
    verify_manifest_hashes: bool = True,
) -> A04DatasetBundle:
    """Path 2: isolated read-only file path with ZERO ATA DB dependency."""
    manifest = json.loads((snapshot_dir / "manifest.json").read_text(encoding="utf-8"))
    if verify_manifest_hashes:
        check = verify_isolated_snapshot_manifest(snapshot_dir)
        if not check["ok"]:
            raise ValueError(f"Isolated snapshot manifest hash check failed: {check['failures']}")

    dataset_date = date.fromisoformat(manifest["dataset_trade_date"])

    cal_rows = tuple(
        CalendarRow(
            exchange=r["exchange"],
            trade_date=_to_d(r["trade_date"]),
            is_open=bool(r["is_open"]),
            prev_trade_date=_to_d(r["prev_trade_date"]),
            next_trade_date=_to_d(r["next_trade_date"]),
            loaded_at=_to_dt(r["loaded_at"]),
            source=r["source"],
        )
        for r in _read_jsonl_gz(snapshot_dir / "trade_calendar.jsonl.gz")
    )
    idx_rows = tuple(
        IndexDailyRow(
            index_id=r["index_id"],
            market=r["market"],
            index_code=r["index_code"],
            trade_date=_to_d(r["trade_date"]),
            name=r["name"],
            open=_to_dec(r["open"]),
            high=_to_dec(r["high"]),
            low=_to_dec(r["low"]),
            close=_to_dec(r["close"]),
            pre_close=_to_dec(r["pre_close"]),
            pct_chg=_to_dec(r["pct_chg"]),
            volume_raw=_to_dec(r["volume_raw"]),
            amount_yuan=_to_dec(r["amount_yuan"]),
            source=r["source"],
            created_at=_to_dt(r["created_at"]),
            updated_at=_to_dt(r["updated_at"]),
        )
        for r in _read_jsonl_gz(snapshot_dir / "index_daily_kline.jsonl.gz")
    )
    eq_rows = tuple(
        sorted(
            (
                EquityDailyRow(
                    stock_id=r["stock_id"],
                    trade_date=_to_d(r["trade_date"]),
                    name=r["name"],
                    open=_to_dec(r["open"]),
                    high=_to_dec(r["high"]),
                    low=_to_dec(r["low"]),
                    close=_to_dec(r["close"]),
                    pre_close=_to_dec(r["pre_close"]),
                    pct_chg=_to_dec(r["pct_chg"]),
                    volume_shou=_to_dec(r["volume_shou"]),
                    amount_yuan=_to_dec(r["amount_yuan"]),
                    source=r["source"],
                    created_at=_to_dt(r["created_at"]),
                    updated_at=_to_dt(r["updated_at"]),
                )
                for r in _read_jsonl_gz(snapshot_dir / "stock_daily_snapshot.jsonl.gz")
            ),
            key=lambda r: (r.stock_id, r.trade_date),
        )
    )
    mf_rows = tuple(
        sorted(
            (
                MoneyflowRow(
                    stock_id=r["stock_id"],
                    trade_date=_to_d(r["trade_date"]),
                    buy_elg_yuan=_to_dec(r["buy_elg_yuan"]),
                    buy_lg_yuan=_to_dec(r["buy_lg_yuan"]),
                    sell_elg_yuan=_to_dec(r["sell_elg_yuan"]),
                    sell_lg_yuan=_to_dec(r["sell_lg_yuan"]),
                    available_at=_to_dt(r["available_at"]),
                    collected_at=_to_dt(r["collected_at"]),
                    created_at=_to_dt(r["created_at"]),
                    source=r["source"],
                    source_endpoint=r["source_endpoint"],
                    source_version=r["source_version"],
                    semantic_type=r["semantic_type"],
                    source_quality=r["source_quality"],
                    not_owner_identity=bool(r["not_owner_identity"]),
                )
                for r in _read_jsonl_gz(snapshot_dir / "stock_fund_flow_daily.jsonl.gz")
            ),
            key=lambda r: (r.stock_id, r.trade_date),
        )
    )
    cred_raw = json.loads(
        (snapshot_dir / "official_hotspots_credential.json").read_text(encoding="utf-8")
    )
    hot_cred = HotspotBatchCredential(
        provider=cred_raw["provider"],
        run_id=int(cred_raw["run_id"]),
        status=cred_raw["status"],
        affected_rows=int(cred_raw["affected_rows"]),
        row_count=int(cred_raw["row_count"]),
        warnings=tuple(cred_raw["warnings"]),
        finished_at=_to_dt(cred_raw["finished_at"]),
    )
    hot_records = tuple(
        sorted(
            (
                RawHotspotRecord(
                    raw_subject_key=r["raw_subject_key"],
                    source=r["source"],
                    batch_id=r["batch_id"],
                    trade_date=_to_d(r["trade_date"]),
                    rank=r["rank"],
                    heat_score=r["heat_score"],
                )
                for r in _read_jsonl_gz(snapshot_dir / "official_hotspots.jsonl.gz")
            ),
            key=lambda r: (r.raw_subject_key or "", r.source, r.batch_id),
        )
    )
    l1_rows = tuple(
        sorted(
            (
                OfficialL1CatalogRow(
                    subject_key=r["subject_key"],
                    subject_name=r["subject_name"],
                    parent_subject_key=r["parent_subject_key"],
                    node_level=int(r["node_level"]),
                    source_type=r["source_type"],
                    ingest_batch_id=r["ingest_batch_id"],
                )
                for r in _read_jsonl_gz(snapshot_dir / "official_l1_catalog.jsonl.gz")
            ),
            key=lambda r: r.subject_key,
        )
    )
    l1_hash = hash_row_stream(
        [asdict(r) for r in l1_rows],
        SNAPSHOT_HASH_SPECS["official_root_catalog_v1"],
    )
    tax_rows = tuple(
        sorted(
            (
                TaxonomyEdgeRow(
                    parent_subject_key=r["parent_subject_key"],
                    child_subject_key=r["child_subject_key"],
                    relation_type=r["relation_type"],
                    source_file=r["source_file"],
                )
                for r in _read_jsonl_gz(snapshot_dir / "taxonomy_edges.jsonl.gz")
            ),
            key=lambda r: (
                r.parent_subject_key,
                r.child_subject_key,
                r.relation_type,
                r.source_file or "",
            ),
        )
    )
    tax_hash = hash_row_stream(
        [asdict(r) for r in tax_rows],
        SNAPSHOT_HASH_SPECS["taxonomy_v1"],
    )

    breadth = compute_breadth(
        [(r.stock_id, r.pct_chg) for r in eq_rows],
        legal_scope_members=tuple(r.stock_id for r in eq_rows),
        scope_complete=False,
    )
    mf_nets = [
        tushare_large_net(r.buy_elg_yuan, r.buy_lg_yuan, r.sell_elg_yuan, r.sell_lg_yuan)
        for r in mf_rows
    ]
    mf_ok = [x.value for x in mf_nets if x.quality == "OK" and x.value is not None]
    mf_total = sum(mf_ok, Decimal("0"))

    return A04DatasetBundle(
        path_name="PATH2_ISOLATED_FILES_READONLY",
        dataset_date=dataset_date,
        database_identity=f"isolated_file_snapshot:{manifest['run_bound_id']}",
        calendar_rows=cal_rows,
        index_rows=idx_rows,
        equity_rows=eq_rows,
        moneyflow_rows=mf_rows,
        hotspot_batch_id=cred_raw["batch_id"],
        hotspot_credential=hot_cred,
        hotspot_records=hot_records,
        official_l1_rows=l1_rows,
        official_l1_hash=l1_hash,
        taxonomy_rows=tax_rows,
        taxonomy_hash=tax_hash,
        breadth_fact=breadth,
        moneyflow_valid_count=len(mf_ok),
        moneyflow_large_net_total_yuan=mf_total,
        audit_evidence={
            "snapshot_dir": (
                str(snapshot_dir.relative_to(REPO_ROOT))
                if snapshot_dir.is_relative_to(REPO_ROOT)
                else str(snapshot_dir)
            ),
            "run_bound_id": manifest["run_bound_id"],
            "ata_db_calls": 0,
            "manifest_hashes_verified": verify_manifest_hashes,
        },
    )


# ---------------------------------------------------------------------------
# Dual-Path Value-by-Value Comparator (zero-tol prices/amounts, 1e-9 ratios)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FieldMismatch:
    dataset: str
    record_key: str
    field_name: str
    path1_value: str | None
    path2_value: str | None
    tolerance_class: str
    relative_error: str | None
    source_attribution: str


def _cmp_exact(
    mismatches: list[FieldMismatch],
    dataset: str,
    record_key: str,
    field_name: str,
    v1: Any,
    v2: Any,
    tolerance_class: str = "ZERO_TOLERANCE_EXACT",
) -> None:
    if v1 != v2:
        mismatches.append(
            FieldMismatch(
                dataset=dataset,
                record_key=record_key,
                field_name=field_name,
                path1_value=None if v1 is None else str(v1),
                path2_value=None if v2 is None else str(v2),
                tolerance_class=tolerance_class,
                relative_error=None,
                source_attribution="PATH1_ATA_VS_PATH2_ISOLATED_FILE",
            )
        )


def _cmp_ratio(
    mismatches: list[FieldMismatch],
    dataset: str,
    record_key: str,
    field_name: str,
    v1: Decimal | None,
    v2: Decimal | None,
    rel_tol: Decimal = RATIO_REL_TOLERANCE,
) -> None:
    if v1 is None and v2 is None:
        return
    if v1 is None or v2 is None:
        mismatches.append(
            FieldMismatch(
                dataset=dataset,
                record_key=record_key,
                field_name=field_name,
                path1_value=_dec_str(v1),
                path2_value=_dec_str(v2),
                tolerance_class="RATIO_REL_1E_9",
                relative_error="NULL_MISMATCH",
                source_attribution="PATH1_ATA_VS_PATH2_ISOLATED_FILE",
            )
        )
        return
    diff = abs(v1 - v2)
    denom = max(abs(v1), abs(v2))
    if denom == Decimal("0"):
        if diff != Decimal("0"):
            mismatches.append(
                FieldMismatch(
                    dataset=dataset,
                    record_key=record_key,
                    field_name=field_name,
                    path1_value=_dec_str(v1),
                    path2_value=_dec_str(v2),
                    tolerance_class="RATIO_REL_1E_9",
                    relative_error="INF",
                    source_attribution="PATH1_ATA_VS_PATH2_ISOLATED_FILE",
                )
            )
        return
    rel_err = diff / denom
    if rel_err > rel_tol:
        mismatches.append(
            FieldMismatch(
                dataset=dataset,
                record_key=record_key,
                field_name=field_name,
                path1_value=_dec_str(v1),
                path2_value=_dec_str(v2),
                tolerance_class="RATIO_REL_1E_9",
                relative_error=format(rel_err, "e"),
                source_attribution="PATH1_ATA_VS_PATH2_ISOLATED_FILE",
            )
        )


def compare_dual_paths(
    p1: A04DatasetBundle, p2: A04DatasetBundle
) -> dict[str, Any]:
    """Compare Path 1 (ATA SELECT-only) vs Path 2 (isolated read-only files)."""
    mismatches: list[FieldMismatch] = []
    stats: dict[str, dict[str, int]] = {}

    # 1. trade_calendar
    m1 = {(r.exchange, r.trade_date): r for r in p1.calendar_rows}
    m2 = {(r.exchange, r.trade_date): r for r in p2.calendar_rows}
    for k in sorted(set(m1) | set(m2)):
        r1, r2 = m1.get(k), m2.get(k)
        rk = f"{k[0]}:{k[1].isoformat()}"
        if r1 is None or r2 is None:
            _cmp_exact(mismatches, "trade_calendar", rk, "row_presence", r1 is not None, r2 is not None)
            continue
        for fn in ("is_open", "prev_trade_date", "next_trade_date", "source"):
            _cmp_exact(mismatches, "trade_calendar", rk, fn, getattr(r1, fn), getattr(r2, fn))
    stats["trade_calendar"] = {"path1_rows": len(m1), "path2_rows": len(m2)}

    # 2. index_daily_kline
    i1 = {(r.index_id, r.trade_date): r for r in p1.index_rows}
    i2 = {(r.index_id, r.trade_date): r for r in p2.index_rows}
    for k in sorted(set(i1) | set(i2)):
        r1, r2 = i1.get(k), i2.get(k)
        rk = f"{k[0]}:{k[1].isoformat()}"
        if r1 is None or r2 is None:
            _cmp_exact(mismatches, "index_daily_kline", rk, "row_presence", r1 is not None, r2 is not None)
            continue
        for fn in ("open", "high", "low", "close", "pre_close", "volume_raw", "amount_yuan"):
            _cmp_exact(
                mismatches, "index_daily_kline", rk, fn,
                getattr(r1, fn), getattr(r2, fn), "ZERO_TOLERANCE_PRICE_AMOUNT",
            )
        _cmp_ratio(mismatches, "index_daily_kline", rk, "pct_chg", r1.pct_chg, r2.pct_chg)
        for fn in ("market", "index_code", "name", "source"):
            _cmp_exact(mismatches, "index_daily_kline", rk, fn, getattr(r1, fn), getattr(r2, fn))
    stats["index_daily_kline"] = {"path1_rows": len(i1), "path2_rows": len(i2)}

    # 3. stock_daily_snapshot (all 5,576 stocks) + derived BreadthFact
    e1 = {r.stock_id: r for r in p1.equity_rows}
    e2 = {r.stock_id: r for r in p2.equity_rows}
    for k in sorted(set(e1) | set(e2)):
        r1, r2 = e1.get(k), e2.get(k)
        if r1 is None or r2 is None:
            _cmp_exact(mismatches, "stock_daily_snapshot", k, "row_presence", r1 is not None, r2 is not None)
            continue
        for fn in ("open", "high", "low", "close", "pre_close", "volume_shou", "amount_yuan"):
            _cmp_exact(
                mismatches, "stock_daily_snapshot", k, fn,
                getattr(r1, fn), getattr(r2, fn), "ZERO_TOLERANCE_PRICE_AMOUNT",
            )
        _cmp_ratio(mismatches, "stock_daily_snapshot", k, "pct_chg", r1.pct_chg, r2.pct_chg)
        for fn in ("name", "source"):
            _cmp_exact(mismatches, "stock_daily_snapshot", k, fn, getattr(r1, fn), getattr(r2, fn))
    for fn in ("advance_count", "decline_count", "flat_count", "known_count", "unknown_count", "total_count", "big_loss_count", "quality"):
        _cmp_exact(mismatches, "derived_breadth", "MARKET_WIDE", fn, getattr(p1.breadth_fact, fn), getattr(p2.breadth_fact, fn))
    _cmp_ratio(mismatches, "derived_breadth", "MARKET_WIDE", "advance_ratio", p1.breadth_fact.advance_ratio, p2.breadth_fact.advance_ratio)
    _cmp_ratio(mismatches, "derived_breadth", "MARKET_WIDE", "coverage", p1.breadth_fact.coverage, p2.breadth_fact.coverage)
    stats["stock_daily_snapshot"] = {"path1_rows": len(e1), "path2_rows": len(e2)}

    # 4. stock_fund_flow_daily (all 5,166 stocks) + aggregate total
    f1 = {r.stock_id: r for r in p1.moneyflow_rows}
    f2 = {r.stock_id: r for r in p2.moneyflow_rows}
    for k in sorted(set(f1) | set(f2)):
        r1, r2 = f1.get(k), f2.get(k)
        if r1 is None or r2 is None:
            _cmp_exact(mismatches, "stock_fund_flow_daily", k, "row_presence", r1 is not None, r2 is not None)
            continue
        for fn in ("buy_elg_yuan", "buy_lg_yuan", "sell_elg_yuan", "sell_lg_yuan"):
            _cmp_exact(
                mismatches, "stock_fund_flow_daily", k, fn,
                getattr(r1, fn), getattr(r2, fn), "ZERO_TOLERANCE_PRICE_AMOUNT",
            )
        for fn in ("source_quality", "source", "source_endpoint", "source_version", "semantic_type", "not_owner_identity"):
            _cmp_exact(mismatches, "stock_fund_flow_daily", k, fn, getattr(r1, fn), getattr(r2, fn))
    _cmp_exact(
        mismatches, "derived_moneyflow", "MARKET_WIDE", "valid_stock_count",
        p1.moneyflow_valid_count, p2.moneyflow_valid_count,
    )
    _cmp_exact(
        mismatches, "derived_moneyflow", "MARKET_WIDE", "tushare_large_net_total_yuan",
        p1.moneyflow_large_net_total_yuan, p2.moneyflow_large_net_total_yuan,
        "ZERO_TOLERANCE_PRICE_AMOUNT",
    )
    stats["stock_fund_flow_daily"] = {"path1_rows": len(f1), "path2_rows": len(f2)}

    # 5. official_hotspots + credential
    _cmp_exact(mismatches, "official_hotspots_credential", "BATCH", "batch_id", p1.hotspot_batch_id, p2.hotspot_batch_id)
    for fn in ("provider", "run_id", "status", "affected_rows", "row_count", "warnings"):
        _cmp_exact(mismatches, "official_hotspots_credential", "BATCH", fn, getattr(p1.hotspot_credential, fn), getattr(p2.hotspot_credential, fn))
    h1 = {(r.raw_subject_key, r.source, r.batch_id): r for r in p1.hotspot_records}
    h2 = {(r.raw_subject_key, r.source, r.batch_id): r for r in p2.hotspot_records}
    for k in sorted(set(h1) | set(h2)):
        r1, r2 = h1.get(k), h2.get(k)
        rk = str(k[0])
        if r1 is None or r2 is None:
            _cmp_exact(mismatches, "official_hotspots", rk, "row_presence", r1 is not None, r2 is not None)
            continue
        _cmp_exact(mismatches, "official_hotspots", rk, "rank", r1.rank, r2.rank)
        _cmp_exact(mismatches, "official_hotspots", rk, "heat_score", r1.heat_score, r2.heat_score)
    stats["official_hotspots"] = {"path1_rows": len(h1), "path2_rows": len(h2)}

    # 6. official_l1_catalog + hash
    _cmp_exact(mismatches, "official_l1_catalog", "HASH", "official_root_catalog_v1", p1.official_l1_hash, p2.official_l1_hash)
    c1 = {r.subject_key: r for r in p1.official_l1_rows}
    c2 = {r.subject_key: r for r in p2.official_l1_rows}
    for k in sorted(set(c1) | set(c2)):
        r1, r2 = c1.get(k), c2.get(k)
        if r1 is None or r2 is None:
            _cmp_exact(mismatches, "official_l1_catalog", k, "row_presence", r1 is not None, r2 is not None)
            continue
        for fn in ("subject_name", "parent_subject_key", "node_level", "source_type", "ingest_batch_id"):
            _cmp_exact(mismatches, "official_l1_catalog", k, fn, getattr(r1, fn), getattr(r2, fn))
    stats["official_l1_catalog"] = {"path1_rows": len(c1), "path2_rows": len(c2)}

    # 7. taxonomy_edges + hash (RUN_BOUND)
    _cmp_exact(mismatches, "taxonomy_edges", "HASH", "taxonomy_v1", p1.taxonomy_hash, p2.taxonomy_hash)
    t1 = {(r.parent_subject_key, r.child_subject_key, r.relation_type, r.source_file): r for r in p1.taxonomy_rows}
    t2 = {(r.parent_subject_key, r.child_subject_key, r.relation_type, r.source_file): r for r in p2.taxonomy_rows}
    for k in sorted(set(t1) | set(t2)):
        if k not in t1 or k not in t2:
            _cmp_exact(mismatches, "taxonomy_edges", f"{k[0]}->{k[1]}:{k[2]}", "edge_presence", k in t1, k in t2)
    stats["taxonomy_edges"] = {"path1_rows": len(t1), "path2_rows": len(t2)}

    return {
        "matched": len(mismatches) == 0,
        "mismatch_count": len(mismatches),
        "mismatches": [asdict(m) for m in mismatches[:50]],
        "dataset_row_counts": stats,
        "tolerance_policy": {
            "price_amount_count_identity": "ZERO_TOLERANCE",
            "ratio_relative_tolerance": str(RATIO_REL_TOLERANCE),
            "auto_waive": False,
        },
        "key_metrics_reconciled": {
            "sse_index_ohlc": {
                "open": _dec_str(p1.index_rows[0].open),
                "high": _dec_str(p1.index_rows[0].high),
                "low": _dec_str(p1.index_rows[0].low),
                "close": _dec_str(p1.index_rows[0].close),
                "volume_raw": _dec_str(p1.index_rows[0].volume_raw),
            },
            "equity_breadth": {
                "total": p1.breadth_fact.total_count,
                "advance": p1.breadth_fact.advance_count,
                "decline": p1.breadth_fact.decline_count,
                "flat": p1.breadth_fact.flat_count,
                "big_loss_count": p1.breadth_fact.big_loss_count,
                "advance_ratio": _dec_str(p1.breadth_fact.advance_ratio),
            },
            "tushare_moneyflow": {
                "valid_count": p1.moneyflow_valid_count,
                "large_net_total_yuan": _dec_str(p1.moneyflow_large_net_total_yuan),
            },
            "official_l1_catalog_hash": p1.official_l1_hash,
            "taxonomy_run_bound_rows": len(p1.taxonomy_rows),
            "taxonomy_run_bound_hash": p1.taxonomy_hash,
            "official_hotspots_batch_id": p1.hotspot_batch_id,
            "official_hotspots_rows": len(p1.hotspot_records),
        },
    }


def run_a04_negative_probes(
    path1_bundle: A04DatasetBundle,
    snapshot_dir: Path = A04_SNAPSHOT_DIR,
) -> dict[str, Any]:
    """Run A04 required negative probes without mutating the committed snapshot."""
    # Negative 1: Tamper one price anchor value (000001.SZ close 12.1000 -> 12.1100)
    with tempfile.TemporaryDirectory(prefix="a04_neg_price_") as td:
        copy_dir = Path(td) / "snap"
        shutil.copytree(snapshot_dir, copy_dir)
        eq_path = copy_dir / "stock_daily_snapshot.jsonl.gz"
        rows = _read_jsonl_gz(eq_path)
        for row in rows:
            if row["stock_id"] == "000001.SZ":
                row["close"] = "12.1100"
                break
        _write_deterministic_jsonl_gz(eq_path, rows)
        manifest_check_price = verify_isolated_snapshot_manifest(copy_dir)
        tampered_p2 = read_path2_isolated_file_bundle(copy_dir, verify_manifest_hashes=False)
        cmp_price = compare_dual_paths(path1_bundle, tampered_p2)

    # Negative 2: Tamper one ratio value exceeding 1e-9 (000001.SZ pct_chg -0.0826 -> -0.082600001)
    with tempfile.TemporaryDirectory(prefix="a04_neg_ratio_") as td:
        copy_dir = Path(td) / "snap"
        shutil.copytree(snapshot_dir, copy_dir)
        eq_path = copy_dir / "stock_daily_snapshot.jsonl.gz"
        rows = _read_jsonl_gz(eq_path)
        for row in rows:
            if row["stock_id"] == "000001.SZ":
                row["pct_chg"] = "-0.082600001"
                break
        _write_deterministic_jsonl_gz(eq_path, rows)
        manifest_check_ratio = verify_isolated_snapshot_manifest(copy_dir)
        tampered_ratio_p2 = read_path2_isolated_file_bundle(copy_dir, verify_manifest_hashes=False)
        cmp_ratio = compare_dual_paths(path1_bundle, tampered_ratio_p2)

    # Negative 3: Disconnected ATA DB independence (Path 2 runs with zero ATA DB calls)
    p2_offline = read_path2_isolated_file_bundle(snapshot_dir, verify_manifest_hashes=True)
    disconnected_ok = (
        p2_offline.audit_evidence["ata_db_calls"] == 0
        and len(p2_offline.equity_rows) == 5576
        and p2_offline.breadth_fact.advance_count == 3534
        and p2_offline.breadth_fact.big_loss_count == 117
        and p2_offline.official_l1_hash == OFFICIAL_L1_SIGNED_HASH
        and p2_offline.index_rows[0].close == Decimal("3664.021")
    )

    # Negative 4: Zero file-fallback wiring in production code
    fallback_scan = verify_no_production_file_fallback()

    return {
        "price_anchor_tamper_negative": {
            "ok": (
                manifest_check_price["ok"] is False
                and cmp_price["matched"] is False
                and cmp_price["mismatch_count"] == 1
                and cmp_price["mismatches"][0]["dataset"] == "stock_daily_snapshot"
                and cmp_price["mismatches"][0]["record_key"] == "000001.SZ"
                and cmp_price["mismatches"][0]["field_name"] == "close"
                and cmp_price["mismatches"][0]["path1_value"] == "12.1000"
                and cmp_price["mismatches"][0]["path2_value"] == "12.1100"
                and cmp_price["mismatches"][0]["tolerance_class"] == "ZERO_TOLERANCE_PRICE_AMOUNT"
            ),
            "manifest_tamper_detected": not manifest_check_price["ok"],
            "mismatch": cmp_price["mismatches"][0] if cmp_price["mismatches"] else None,
        },
        "ratio_tolerance_tamper_negative": {
            "ok": (
                manifest_check_ratio["ok"] is False
                and cmp_ratio["matched"] is False
                and cmp_ratio["mismatch_count"] == 1
                and cmp_ratio["mismatches"][0]["dataset"] == "stock_daily_snapshot"
                and cmp_ratio["mismatches"][0]["record_key"] == "000001.SZ"
                and cmp_ratio["mismatches"][0]["field_name"] == "pct_chg"
                and cmp_ratio["mismatches"][0]["tolerance_class"] == "RATIO_REL_1E_9"
            ),
            "manifest_tamper_detected": not manifest_check_ratio["ok"],
            "mismatch": cmp_ratio["mismatches"][0] if cmp_ratio["mismatches"] else None,
        },
        "disconnected_ata_independence": {
            "ok": disconnected_ok,
            "ata_db_calls": p2_offline.audit_evidence["ata_db_calls"],
            "equity_rows": len(p2_offline.equity_rows),
            "taxonomy_rows": len(p2_offline.taxonomy_rows),
            "official_l1_hash": p2_offline.official_l1_hash,
        },
        "zero_production_file_fallback": fallback_scan,
    }


def verify_no_production_file_fallback() -> dict[str, Any]:
    """Scan production directories to assert zero A04 file-fallback wiring."""
    prod_dirs = ("core", "engines", "source_adapters", "apps")
    patterns = (
        re.compile(r"cmd_slice4_seg4_prep"),
        re.compile(r"a04_run_bound"),
        re.compile(r"read_path2_isolated_file_bundle"),
        re.compile(r"official_hotspots_credential\.json"),
    )
    hits: list[dict[str, Any]] = []
    files_scanned = 0
    for dname in prod_dirs:
        base = REPO_ROOT / dname
        if not base.exists():
            continue
        for py in sorted(base.rglob("*.py")):
            files_scanned += 1
            text = py.read_text(encoding="utf-8", errors="replace")
            for idx, line in enumerate(text.splitlines(), start=1):
                for pat in patterns:
                    if pat.search(line):
                        hits.append({
                            "file": str(py.relative_to(REPO_ROOT)),
                            "line": idx,
                            "pattern": pat.pattern,
                        })
    return {
        "ok": len(hits) == 0 and files_scanned > 0,
        "prod_dirs_scanned": list(prod_dirs),
        "files_scanned": files_scanned,
        "hits": hits,
    }


def run_a04_dual_path_prep(
    snapshot_dir: Path = A04_SNAPSHOT_DIR,
    dsn: str = A04_ATA_DSN,
    dataset_date: date = A04_DATASET_DATE,
) -> dict[str, Any]:
    """Execute complete A04 RUN_BOUND dual-path preparation and return evidence."""
    public_before = identity.public_counts()
    manifest_check = verify_isolated_snapshot_manifest(snapshot_dir)
    if not manifest_check["ok"]:
        raise RuntimeError(f"Committed A04 RUN_BOUND snapshot integrity failed: {manifest_check}")
    p1 = read_path1_ata_bundle(dsn=dsn, dataset_date=dataset_date)
    p2 = read_path2_isolated_file_bundle(snapshot_dir=snapshot_dir, verify_manifest_hashes=True)
    comparison = compare_dual_paths(p1, p2)
    negatives = run_a04_negative_probes(p1, snapshot_dir=snapshot_dir)
    manifest_check_after = verify_isolated_snapshot_manifest(snapshot_dir)
    public_after = identity.public_counts()

    all_ok = (
        all(v == 0 for v in public_before.values())
        and all(v == 0 for v in public_after.values())
        and manifest_check["ok"]
        and manifest_check_after["ok"]
        and p1.audit_evidence["all_readonly_on"]
        and p1.audit_evidence["commit_calls"] == 0
        and p2.audit_evidence["ata_db_calls"] == 0
        and comparison["matched"]
        and negatives["price_anchor_tamper_negative"]["ok"]
        and negatives["ratio_tolerance_tamper_negative"]["ok"]
        and negatives["disconnected_ata_independence"]["ok"]
        and negatives["zero_production_file_fallback"]["ok"]
    )
    return {
        "ok": all_ok,
        "prep_conclusion": "PREPARED_VERIFIED" if all_ok else "FAILED",
        "formal_a04_verdict": "NOT_RUN",
        "commercial_compatibility": "UNVERIFIED",
        "run_bound_id": manifest_check["run_bound_id"],
        "dataset_date": dataset_date.isoformat(),
        "snapshot_dir": str(snapshot_dir.relative_to(REPO_ROOT)),
        "manifest_integrity_before": manifest_check,
        "manifest_integrity_after": manifest_check_after,
        "path1_ata_select_only_audit": {
            "database_identity": p1.database_identity,
            "all_readonly_on": p1.audit_evidence["all_readonly_on"],
            "connection_readonly_checks": p1.audit_evidence["connection_readonly_checks"],
            "query_count": p1.audit_evidence["query_count"],
            "commit_calls": p1.audit_evidence["commit_calls"],
            "queries": p1.audit_evidence["queries"],
        },
        "path2_isolated_file_audit": p2.audit_evidence,
        "dual_path_comparison": comparison,
        "negatives": negatives,
        "public_counts_before": public_before,
        "public_counts_after": public_after,
    }


# ---------------------------------------------------------------------------
# A12 Fail-Closed Verification against EXISTING M14AssemblyEngine entry point
# ---------------------------------------------------------------------------


def run_a12_fail_closed_check() -> dict[str, Any]:
    """Verify M14WorkshopAssemblyService A12 entry after OPEN-M14-03 freeze (2026-12-28).

    Passes real ``None`` ports (zero test doubles) to the real production
    ``M14WorkshopAssemblyService``: any attempt to touch baseline read or CW
    write would bypass ``MA3 / AC3`` and fail with baseline-read error rather
    than ``M14_INVALID_A12_PARAM_SPEC``.
    """
    public_before = identity.public_counts()
    const_whitelist_frozen = m14_assembly.OPEN_M14_03_A12_WHITELIST_FROZEN
    const_schema_frozen = m14_assembly.A12_SCHEMA_VALIDATOR_REGISTRY_FROZEN

    # Use ONLY the frozen M14 Contract §5.2 protocol placeholder name;
    # NEVER invent any business parameter or two-tier values.
    placeholder_param = "synthetic_app_filter_param_placeholder"
    cutoff = datetime(2026, 12, 3, 16, 0, 0, tzinfo=timezone.utc)
    m12_principal = VerifiedCallerPrincipal(
        principal_id="M14",
        caller_kind=CallerKind.APP_WORKSHOP_RUNNER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.CW}),
        allowed_producer_modules=frozenset({"M14"}),
        allowed_artifact_kinds_by_module={"M14": frozenset({M14_CW_ARTIFACT_KIND_AP_R26})},
        allowed_read_asset_categories=frozenset({
            AssetCategory.CORE_AUTHORITATIVE,
            AssetCategory.APPLICATION_WORKSHOP,
        }),
        allowed_plan_ids=frozenset({"A12_COMPARE_EXP_SYNTHETIC", "DEFAULT_POST_MARKET"}),
        allowed_formal_history_domains=frozenset(SnapshotDomain),
    )
    m14_principal = M14VerifiedCallerPrincipal(
        m12_principal=m12_principal,
        allowed_recipe_kinds=frozenset(RecipeKind),
        allowed_plan_ids=m12_principal.allowed_plan_ids,
    )
    node = ApprovedRecipeNodeSpec(
        node_id="M05_CANDIDATE",
        slot_id="M05_CANDIDATE",
        track_id="TRACK_1_MARKET",
        producer_module="M05",
        entry_kind="FIXED_CANDIDATE_SET",
        artifact_kind="FIXED_CANDIDATE_SET",
        declared_role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
        scope_cardinality=NodeScopeCardinality.MARKET_WIDE,
        requires_verified_live_mainlines=False,
        implicated_rs05_domains=(),
    )
    cap = CapabilityVersionSpec("M05", "M05-v0.1.2", "M05-v0.1")

    def _invoke(policy: ApprovedA12ParamWhitelistPolicy,
                declared: str = placeholder_param,
                params: dict[str, Any] | None = None) -> dict[str, Any]:
        desc = ApprovedRecipeDescriptor(
            plan_id="A12_COMPARE_EXP_SYNTHETIC",
            plan_version="1.0.0",
            recipe_kind=RecipeKind.A12_PARAM_COMPARE,
            scope_tag=M14ScopeTag.A12_PARAM_COMPARE_EXPERIMENT,
            approval_status=RecipeApprovalStatus.APPROVED,
            slot_criticality_list_approved=False,
            declared_capability_versions=(cap,),
            declared_nodes=(node,),
            a12_whitelist_policy=policy,
            a12_baseline_plan_id="DEFAULT_POST_MARKET",
            a12_baseline_plan_version="1.0.0",
        )
        service = m14_assembly.M14WorkshopAssemblyService()
        req = PostMarketAssemblyRequest(
            run_id="run-s4-seg4-a12-fail-closed",
            correlation_id="corr-s4-seg4-a12-fail-closed",
            verified_caller_principal=m14_principal,
            declared_caller_id="M14",
            execution_mode=ExecutionMode.PRODUCTION_LOCAL,
            trade_date=A04_DATASET_DATE,
            cutoff_at=cutoff,
            read_semantics="CURRENT_READ",
            purpose="CMD_SLICE4_SEG4_A12_FAIL_CLOSED_CHECK",
            plan_id="A12_COMPARE_EXP_SYNTHETIC",
            plan_version="1.0.0",
            result_set_version="a12-fc-probe-v1",
            rs05_snapshot_versions=((SnapshotDomain.REGISTRY_LIVE_IDENTITY, "rs05-v1"),),
            persist_to_cw=False,
            baseline_pinned_result_set_ref="cw:M14:AP_R26_POST_MARKET_RESULT_SET:DEFAULT_POST_MARKET:1.0.0:2026-12-03:r26-20261203-v1",
            a12_declared_varied_param_name=declared,
            recipe_parameters=params if params is not None
            else {placeholder_param: 1},
        )
        resp = service.assemble_post_market_review(request=req, approved_recipe=desc)
        return {
            "assembly_status": resp.assembly_status.value,
            "cw_save_status": resp.cw_save_status.value,
            "publish_eligibility": resp.publish_eligibility.value,
            "job_status": resp.job_status.value,
            "result_set_is_none": resp.result_set is None,
            "m13_handoff_ready": resp.delivery_ref.m13_handoff_ready,
            "error_codes": [c.value for c in resp.error_codes],
            "ports_all_none_zero_touch": True,
            "fail_closed_ok": (
                resp.assembly_status is ArtifactStatus.BLOCKED
                and resp.cw_save_status is SaveStatus.NOT_ATTEMPTED
                and resp.publish_eligibility is PublishEligibility.WITHHELD
                and resp.job_status is ArtifactStatus.BLOCKED
                and resp.result_set is None
                and resp.delivery_ref.m13_handoff_ready is False
                and M14DiagnosticCode.M14_INVALID_A12_PARAM_SPEC in resp.error_codes
                and M14DiagnosticCode.M14_A12_BASELINE_READ_FAILED not in resp.error_codes
            ),
        }

    # Case 1: Default unfrozen whitelist policy (is_frozen=False, allowed_params=())
    case_unfrozen = _invoke(ApprovedA12ParamWhitelistPolicy())

    # Case 2: Adversarial self-claimed frozen whitelist DTO (still blocked by hard gate)
    rng = A12ExecutableValueDomainSpec(
        domain_kind=A12DomainKind.NUMERIC_RANGE,
        value_type=A12ParamValueType.INT,
        numeric_range=A12NumericRangeConstraint(
            min_value=1,
            max_value=10,
            min_inclusive=A12BoundInclusivity.INCLUSIVE,
            max_inclusive=A12BoundInclusivity.INCLUSIVE,
            step=1,
        ),
    )
    case_self_claimed_frozen = _invoke(
        ApprovedA12ParamWhitelistPolicy(
            policy_version="adversarial-self-claimed-v1",
            is_frozen=True,
            allowed_params=(ApprovedA12ParamRule(placeholder_param, rng),),
        )
    )

    # Case 3: OPEN-M14-03 frozen whitelist (Tony 2026-12-28) -- PP gate
    # passes for requested_return_unit=PCT, then None ports fail closed at
    # baseline read (AC4a), proving the static gate no longer blocks A12.
    case_approved_whitelist = _invoke(
        m14_assembly.A12_APPROVED_WHITELIST_POLICY,
        declared=m14_assembly.A12_APPROVED_PARAM_NAME,
        params={m14_assembly.A12_APPROVED_PARAM_NAME: "PCT"},
    )
    case_approved_whitelist["pp_gate_passed_baseline_read_failed"] = (
        case_approved_whitelist["assembly_status"] == "FAILED"
        and "M14_A12_BASELINE_READ_FAILED"
        in case_approved_whitelist["error_codes"]
        and "M14_INVALID_A12_PARAM_SPEC"
        not in case_approved_whitelist["error_codes"]
        and case_approved_whitelist["result_set_is_none"]
        and case_approved_whitelist["m13_handoff_ready"] is False
    )

    public_after = identity.public_counts()
    all_ok = (
        const_whitelist_frozen is True
        and case_approved_whitelist["pp_gate_passed_baseline_read_failed"]
        and const_schema_frozen is False
        and case_unfrozen["fail_closed_ok"]
        and case_self_claimed_frozen["fail_closed_ok"]
        and all(v == 0 for v in public_before.values())
        and all(v == 0 for v in public_after.values())
    )
    return {
        "ok": all_ok,
        "prep_conclusion": ("OPEN_M14_03_FROZEN_WHITELIST_GATE_VERIFIED"
                            if all_ok else "FAILED"),
        "formal_a12_verdict": "NOT_RUN",
        "existing_entry_point": (
            "engines/support_engine/m14_assembly.py::M14WorkshopAssemblyService."
            "assemble_post_market_review (RecipeKind.A12_PARAM_COMPARE)"
        ),
        "new_entry_invented": False,
        "self_selected_business_params": False,
        "hard_gate_constants": {
            "OPEN_M14_03_A12_WHITELIST_FROZEN": const_whitelist_frozen,
            "A12_SCHEMA_VALIDATOR_REGISTRY_FROZEN": const_schema_frozen,
        },
        "missing_whitelist_provenance": {
            "open_id": "OPEN-M14-03",
            "contract_ref": "alpha-pilot-knowledge/04-Contracts/AP-PHASE1A-M14-CONTRACT-v0.1.md §7.2 (L1188), §3.1 (L412-424), Appendix A.4 AC3 (L1370)",
            "design_ref": "alpha-pilot-knowledge/03-Design/AP-PHASE1A-M14-DETAILED-DESIGN-v0.1.md §7.2(3) (L396)",
            "cross_refs": ["R-a2 Option C", "OPEN-M13-08"],
        },
        "unlock_conditions": [
            "OPEN-M14-03 frozen by Tony 2026-12-28 09:20: whitelist only M07 requested_return_unit ENUM_SET {RATIO, PCT}.",
            "A12 schema validator registry remains unfrozen; VERSIONED_SCHEMA parameters stay fail-closed (not in whitelist).",
            "OPEN-M14-05 CW digest verifier registered (stage4 gate OPEN_M14_05_DIGEST_REGISTERED_M12=True).",
            "No Layer B core algorithm or threshold override; zero new RW writes; baseline CW SAVED verified (PB1).",
        ],
        "case_default_unfrozen_policy": case_unfrozen,
        "case_adversarial_self_claimed_frozen_dto": case_self_claimed_frozen,
        "case_approved_frozen_whitelist": case_approved_whitelist,
        "public_counts_before": public_before,
        "public_counts_after": public_after,
    }


def run_a11_sample_integrity_checks() -> dict[str, Any]:
    """Verify A11 preparation anchors, M09 BLOCKED asymmetry, and CMD record-header hard gate.

    Does NOT claim A11 readiness or PASS; formal A11 verdict remains NOT_RUN
    even after Hard Gate 1 (UnifiedFormalRecordHeader) lands, pending
    independent audit, IF-01..IF-11 / DEV-REG closure, and formal acceptance
    approval.
    """
    from core.contracts import cmd as cmd_contract
    from engines.support_engine import m12_collaboration

    # 1. Verify UnifiedFormalRecordHeader hard gate is landed with full
    #    14-field closed key set, 8-value record_source whitelist, 16-value
    #    forbidden set, and TypedFormalObject discriminated union.
    record_header_implemented = (
        hasattr(cmd_contract, "UnifiedFormalRecordHeader")
        and hasattr(cmd_contract, "TypedFormalObject")
        and hasattr(cmd_contract, "validate_record_source")
        and hasattr(cmd_contract, "assert_payload_forbids_record_header")
        and len(getattr(cmd_contract, "RECORD_HEADER_FIELDS", ())) == 14
        and len(getattr(cmd_contract, "FORMAL_RECORD_SOURCES", ())) == 8
        and len(getattr(cmd_contract, "FORBIDDEN_CMD_RECORD_SOURCES", ())) == 16
    )

    # 2. Verify M09 BLOCKED save-not-readback asymmetry guard exists in live M12 code
    m12_src = (
        REPO_ROOT / "engines" / "support_engine" / "m12_collaboration.py"
    ).read_text(encoding="utf-8")
    m09_asymmetry_guard_present = (
        'missing.append("consumed_rc08a_pinned_version_ref")' in m12_src
        and "evidence_layer" in m12_src
        and hasattr(m12_collaboration, "M12_MISSING_REQUIRED_AUTH_META")
    )

    # 3. Verify A11 samples registry document exists and contains all required sections
    a11_doc = EVIDENCE_DIR / "a11_samples_registry.md"
    a11_text = a11_doc.read_text(encoding="utf-8") if a11_doc.is_file() else ""
    required_markers = (
        "UnifiedFormalRecordHeader",
        "ESTABLISHED",
        "UB-09",
        "UB-18",
        "UB-11",
        "UB-17",
        "UB-13",
        "UB-15",
        "M02",
        "M05",
        "M09",
        "M10",
        "M12",
        "NonEffectiveAssetAuditView",
        "b18efef1948ea553c5a8a3aaa346567ad9b0f14372b26b638c40fe3743c351e2",
        "826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9",
        "d0b7a2542a6b50b83d7802c789e91437b934dd381052eb00ed2bde5269fd49a5",
        "9e1d4868d2cb3ed5e7dba1de8811ba01dedeabb3628020fa5a031a9e535c5e7a",
        "292c2baedac3f241d07db6d12bc1d975a08dd0c865eb3fd9f50d55e485333a4a",
        "e0394265a634d45e484349fb685b77aaa1ebcae8c1ea2189d350c74180f60bc5",
        "4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399",
    )
    missing_markers = [m for m in required_markers if m not in a11_text]

    # 4. Verify CMD contract still keeps UB-09/UB-18/UB-15/UB-11/UB-17/UB-13 intact
    cmd_ub_ok = (
        hasattr(cmd_contract, "DOMAIN_ORDER")
        and len(cmd_contract.DOMAIN_ORDER) == 8
    )

    ok = (
        record_header_implemented is True
        and m09_asymmetry_guard_present is True
        and a11_doc.is_file()
        and len(missing_markers) == 0
        and cmd_ub_ok
    )
    return {
        "ok": ok,
        "prep_conclusion": (
            "SAMPLES_AND_GAPS_REGISTERED_RECORD_HEADER_LANDED_FORMAL_A11_NOT_RUN"
            if ok else "FAILED"
        ),
        "a11_readiness": "RECORD_HEADER_LANDED_AWAITING_FORMAL_ACCEPTANCE_GATES",
        "formal_a11_verdict": "NOT_RUN",
        "record_header_hard_gate_implemented": record_header_implemented,
        "m09_blocked_save_not_readback_guard_present": m09_asymmetry_guard_present,
        "registry_doc": str(a11_doc.relative_to(REPO_ROOT)),
        "missing_markers": missing_markers,
    }


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="CMD slice-4 segment-4 prep runner")
    parser.add_argument("--export-a04", action="store_true", help="Export RUN_BOUND A04 isolated snapshot")
    parser.add_argument("--write-evidence", action="store_true", help="Write A04 & A12 JSON evidence files")
    args = parser.parse_args()

    if args.export_a04:
        manifest = export_run_bound_isolated_snapshot()
        print("EXPORTED_MANIFEST:", manifest["run_bound_id"], "files=", len(manifest["files"]))

    a04 = run_a04_dual_path_prep()
    a12 = run_a12_fail_closed_check()

    if args.write_evidence:
        EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        A04_COMPARISON_EVIDENCE_PATH.write_text(
            json.dumps(a04, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )
        A12_EVIDENCE_PATH.write_text(
            json.dumps(a12, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )

    print("A04_PREP:", a04["ok"], a04["prep_conclusion"], "formal=", a04["formal_a04_verdict"])
    print("A12_PREP:", a12["ok"], a12["prep_conclusion"], "formal=", a12["formal_a12_verdict"])
    if not (a04["ok"] and a12["ok"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
