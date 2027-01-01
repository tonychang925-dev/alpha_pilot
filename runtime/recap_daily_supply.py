"""Daily trade-date supply & SHA-pinned manifest generator for AlphaPilot recap.

Produces a complete, immutable, SHA-256-pinned daily manifest
(``AP-RECAP-DAILY-MANIFEST-v1``) for any specified trading day (first verified
on ``2026-12-31``) using 100% real engines (M01 -> RS-05 -> M05 -> M02 +
000001.SZ equity anchor -> M04 -> M06 -> M07 -> M08) into a dedicated isolated
PostgreSQL database (``alphapilot_cmd_iso_recap_{YYYYMMDD}``, schema
``recap_{YYYYMMDD}_internal``).

Strict safety & discipline guarantees:
- Legacy ``2026-12-03`` acceptance pins are NEVER modified; passing
  ``2026-12-03`` here is rejected with an explicit pointer to the legacy chain.
- Stage-5b ``2026-12-07`` narrow-seed pins (``AP_STAGE5B_R_A3_SEED_20261204_FOR_20261207_V1``)
  are preserved untouched as the dedicated Stage-5b regression anchor; this
  disposition is recorded verbatim in every generated daily manifest.
- Formal DB ``alphapilot_m12`` is NEVER opened for DDL or writes; it is only
  inspected inside ``SET TRANSACTION READ ONLY`` before and after execution via
  ``runtime.formal_db_invariants.read_formal_db_state``.
- Source DB ``stock_data_test`` (5432) is strictly read-only.
- No mock, no stub, no fallback, no ``latest`` scan.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, is_dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import Enum
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Mapping, Sequence

from core.contracts.m01 import (
    DirectorySnapshotRunAuditRecord,
    DirectorySnapshotView,
    Scope,
    snapshot_run_audit_entry,
)
from core.contracts.m04 import CANONICAL_ARTIFACT_ORDER
from core.contracts.m05 import (
    ArtifactStatus,
    CandidateDiscoveryRequest,
    HotspotBatchReadResult,
    SaveStatus,
)
from core.contracts.m06 import DailyM04PinnedRefs
from core.contracts.m08 import (
    READ_SEMANTICS_PHASE1A,
    MainlineAdjudicationRequest,
)
from core.contracts.m12 import (
    AssetCategory,
    CallerKind,
    ExecutionContext,
    ExecutionMode,
    Rs05InternalAnchorAuditRecord,
    SnapshotDomain,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from engines.decision_engine.m08_mainline_adjudication import (
    run_m08_mainline_adjudication,
)
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.rs05_internal_anchor import (
    ANCHOR_ATTESTATION_ID,
    ANCHOR_BASIS,
    ANCHOR_DIGEST_SCHEMA_VERSION,
    ANCHOR_DOMAIN,
    LIVE_RECORD_SOURCE,
    REGISTRY_RECORD_SOURCE,
    compute_internal_anchor_digest,
    member_set_sha256,
    validate_internal_anchor_row,
)
from engines.support_engine.stage4_identity import (
    LEGACY_RS05_TRADE_DATE,
    rs05_snapshot_version_for_date,
)
from engines.theme_engine.m05_hotspot_discovery import run_m05_candidate_discovery
from runtime.e2e_stage1 import (
    M12_CONNECT_PARAMS,
    SIGNED_CATALOG_HASH,
    SIGNED_TAXONOMY_HASH,
    SIGNED_TAXONOMY_ROWS,
    SOURCE_DSN,
    VERIFIED_BATCH_ID,
)
from runtime.e2e_stage1_adapters import M12M05HistoryAdapter, M12M05SaveAdapter
from runtime.e2e_stage2_m02m04 import (
    ClaimsManifestError,
    FixedResearchClaimsPort,
    M02_INDEX_IDS,
    ResearchClaimsAssetRef,
    load_claims_assets,
    run_equity_daily_anchor,
    run_m02_day,
    run_m04_window,
)
from runtime.e2e_stage2_m06 import (
    M12M06SaveAdapter,
    M12M06UpstreamAdapter,
    build_m06_window,
    make_m06_contexts,
    run_m06_formal_candidates,
    split_candidates,
    verify_context_pair,
)
from runtime.e2e_stage2_m07 import make_m07_context, run_m07_for_candidates
from runtime.e2e_stage3_m08 import (
    BoundPinnedAsset,
    CandidateInputBinding,
    M12M08ReadAdapter,
    M12M08SaveAdapter,
    Stage3InputBindings,
    make_m08_context,
)
from runtime.e2e_stage4_adapters import (
    DAILY_MANIFEST_SCHEMA,
    SideEffectCheckFailed,
    THEME_FUND_RANKING_UNIVERSE_ID,
    THEME_FUND_SCOPE_ID,
    THEME_FUND_SNAPSHOT_SCHEMA,
)
from runtime.e2e_stage5b_seed import (
    ensure_isolated_seed_database,
    validate_isolated_seed_database,
)
from runtime.formal_db_invariants import (
    FORMAL_DB_BASELINE_20261228,
    FORMAL_DBNAME,
    SideEffectFailureKind,
    _compare_formal_before_after,
    _compare_formal_to_baseline,
    read_formal_db_state,
)
from source_adapters.jyhf.m05_m01_bridge import M04ToM05RootMapBridge
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter,
    psycopg2_connection_factory,
)
from source_adapters.market.m07_m01_bridge import M01PostgresM07Bridge
from source_adapters.market.m12_postgres import (
    ANCHOR_AUDIT_TABLE,
    DEFAULT_PGPASSFILE,
    STAGE1_SHAPE,
    bootstrap_m12,
    decode_typed_json,
    encode_typed_json,
)

CST = timezone(timedelta(hours=8))
STAGE5B_1207_DISPOSITION = (
    "Stage-5b 2026-12-07 narrow-seed acceptance fixture "
    "(AP_STAGE5B_R_A3_SEED_20261204_FOR_20261207_V1 in alphapilot_cmd_iso_stage5b / "
    "e2e_20261207_stage5b_seed_internal_r2) is preserved untouched as a dedicated "
    "narrow-seed regression anchor; daily production recap supply uses parameterized "
    "per-day manifests (AP-RECAP-DAILY-MANIFEST-v1) in isolated per-day databases."
)
INDEX_KLINE_LOOKBACK_CALENDAR_DAYS = 55
INDEX_KLINE_BAR_LIMIT = 30
THEME_FUND_FORMULA = (
    "buy_elg_amount_yuan + buy_lg_amount_yuan "
    "- sell_elg_amount_yuan - sell_lg_amount_yuan"
)
THEME_NAME_SOURCE_PRECEDENCE: tuple[str, ...] = (
    "snapshot_subject_name",
    "official_l1_catalog",
    "subject_node_staging",
    "theme_master",
    "jyhf_subject_node_staging",
    "subject_key_id",
)
_MEAN_PCT_QUANTUM = Decimal("0.000001")


class DailySupplyBlocked(RuntimeError):
    """Fail-closed error in daily supply / pinning."""


@dataclass(frozen=True)
class DailySupplySpec:
    trade_date: date
    cutoff_at: datetime
    dbname: str
    schema: str
    purpose: str
    rs05_snapshot_version: str


def build_daily_supply_spec(
    trade_date: date,
    *,
    dbname: str | None = None,
    schema: str | None = None,
    purpose: str | None = None,
) -> DailySupplySpec:
    """Deterministic per-day naming & pinning spec; rejects legacy 2026-12-03 & formal DB."""
    if type(trade_date) is not date:
        raise DailySupplyBlocked("trade_date must be exact date")
    if trade_date == LEGACY_RS05_TRADE_DATE:
        raise DailySupplyBlocked(
            "2026-12-03 is the frozen legacy acceptance day; rerun legacy "
            "runtime.e2e_stage4 directly without altering 12-03 pinned constants"
        )
    ymd = trade_date.strftime("%Y%m%d")
    resolved_db = dbname or f"alphapilot_cmd_iso_recap_{ymd}"
    validate_isolated_seed_database({"dbname": resolved_db})
    resolved_schema = schema or f"recap_{ymd}_internal"
    if resolved_schema in ("public", "cmd_core", "e2e_20261203_internal"):
        raise DailySupplyBlocked(f"refusing reserved schema {resolved_schema!r}")
    resolved_purpose = purpose or f"AP_RECAP_{ymd}_INTERNAL"
    cutoff_at = datetime(trade_date.year, trade_date.month, trade_date.day,
                         23, 59, 59, tzinfo=CST)
    return DailySupplySpec(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        dbname=resolved_db,
        schema=resolved_schema,
        purpose=resolved_purpose,
        rs05_snapshot_version=rs05_snapshot_version_for_date(trade_date),
    )


def _jsonable(value: Any) -> Any:
    if is_dataclass(value) and not isinstance(value, type):
        return {k: _jsonable(v) for k, v in asdict(value).items()}
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_jsonable(v) for v in value)
    return value


def _write_json_pinned(path: Path, payload: Mapping[str, Any]) -> tuple[int, str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    path.write_bytes(raw)
    return len(raw), hashlib.sha256(raw).hexdigest()


class _BoundDailyHotspotBatchPort:
    def __init__(self, result: HotspotBatchReadResult, *, trade_date: date, purpose: str) -> None:
        self._result = result
        self._trade_date = trade_date
        self._purpose = purpose

    def read_official_hotspots(self, *, trade_date: date, batch_id: str | None, purpose: str):
        if (trade_date != self._trade_date
                or batch_id != self._result.batch_id
                or purpose != self._purpose):
            raise DailySupplyBlocked("M05 hotspot request does not match bound daily read")
        return self._result


def _m05_principal() -> VerifiedCallerPrincipal:
    return VerifiedCallerPrincipal(
        principal_id="M05",
        caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.RW}),
        allowed_producer_modules=frozenset({"M05"}),
        allowed_artifact_kinds_by_module={"M05": frozenset({"FIXED_CANDIDATE_SET"})},
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}),
        allowed_formal_history_domains=frozenset({SnapshotDomain.REGISTRY_LIVE_IDENTITY}),
    )


def _dicts(cursor) -> list[dict[str, Any]]:
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def load_daily_rs05_anchor(
    *,
    spec: DailySupplySpec,
    source_dsn: str,
    iso_connect_params: Mapping[str, Any],
    pgpassfile: str | None = DEFAULT_PGPASSFILE,
) -> dict[str, Any]:
    """Read Tony-attested live mainline registry from 5432 (READ ONLY) and pin into isolated DB."""
    import psycopg2

    src_conn = psycopg2.connect(
        source_dsn,
        options="-c statement_timeout=30000 -c lock_timeout=10000",
    )
    src_conn.set_session(isolation_level="REPEATABLE READ", readonly=True, autocommit=False)
    try:
        with src_conn.cursor() as cur:
            cur.execute(
                "SELECT attestation_id, database_identity, member_mainline_ids, "
                "removed_mainline_ids, member_set_sha256::text AS member_set_sha256, "
                "attested_by, attested_at, basis, decision_ref, superseded_at "
                "FROM mainline_live_initialization_attestation ORDER BY attestation_id"
            )
            attestations = _dicts(cur)
            cur.execute("SELECT mainline_id FROM mainline_live ORDER BY mainline_id")
            live_ids = [r["mainline_id"] for r in _dicts(cur)]
            cur.execute(
                "SELECT mainline_id, mainline_name, canonical_subject_key, identity_status, "
                "valid_from, valid_to FROM mainline_registry ORDER BY mainline_id"
            )
            registry_rows = _dicts(cur)
        src_conn.rollback()
    finally:
        src_conn.close()

    active = [a for a in attestations if a["superseded_at"] is None]
    if len(active) != 1:
        raise DailySupplyBlocked(f"expected 1 active attestation, got {len(active)}")
    att = active[0]
    members = att["member_mainline_ids"]
    if (att["attestation_id"] != ANCHOR_ATTESTATION_ID
            or att["attested_by"] != "Tony"
            or not isinstance(members, list)
            or len(members) != len(set(members))
            or set(members) != set(live_ids)
            or member_set_sha256(members) != att["member_set_sha256"].strip()):
        raise DailySupplyBlocked("5432 mainline_live attestation validation failed")

    confirmed = [r for r in registry_rows if r["identity_status"] == "confirmed"]
    if not confirmed or not set(live_ids) <= {r["mainline_id"] for r in confirmed}:
        raise DailySupplyBlocked("confirmed registry / live mainline closure invalid")
    if any(r["valid_from"] is None for r in confirmed):
        raise DailySupplyBlocked("confirmed registry row missing valid_from")

    live_set = set(live_ids)
    records = []
    for r in sorted(confirmed, key=lambda x: x["mainline_id"]):
        is_live = r["mainline_id"] in live_set
        records.append({
            "mainline_id": r["mainline_id"],
            "root_id": r["canonical_subject_key"],
            "mainline_name": r["mainline_name"],
            "identity_status": "confirmed",
            "is_live": is_live,
            "record_source": LIVE_RECORD_SOURCE if is_live else REGISTRY_RECORD_SOURCE,
            "is_confirmed": True,
            "is_cmd_effective": False,
            "cmd_applied_at": None,
            "attestation_id": ANCHOR_ATTESTATION_ID if is_live else None,
            "attested_at": att["attested_at"].isoformat() if is_live else None,
            "member_set_sha256": att["member_set_sha256"].strip() if is_live else None,
            "valid_from": r["valid_from"].isoformat(),
            "valid_to": r["valid_to"].isoformat() if r["valid_to"] else None,
        })

    row = {
        "snapshot_domain": ANCHOR_DOMAIN,
        "snapshot_version": spec.rs05_snapshot_version,
        "trade_date": spec.trade_date,
        "cutoff_at": spec.cutoff_at,
        "snapshot_as_of_basis": ANCHOR_BASIS,
        "contains_same_day_t_cmd_changes": False,
        "coverage_status": "VERIFIED",
        "is_verified_legal_empty": False,
        "seed_provenance": None,
        "records": records,
        "isolated_unconfirmed_candidates": [],
        "candidate_channel_status": None,
    }
    violation = validate_internal_anchor_row(
        row,
        expected_trade_date=spec.trade_date,
        expected_cutoff_at=spec.cutoff_at,
        expected_snapshot_version=spec.rs05_snapshot_version,
    )
    if violation is not None:
        raise DailySupplyBlocked(f"daily RS-05 anchor predicate violation: {violation}")

    content_digest = compute_internal_anchor_digest(row)
    validate_isolated_seed_database(iso_connect_params)
    if pgpassfile and not os.environ.get("PGPASSFILE"):
        os.environ["PGPASSFILE"] = pgpassfile

    iso_conn = psycopg2.connect(
        options="-c statement_timeout=30000 -c lock_timeout=10000 -c timezone=UTC",
        **iso_connect_params,
    )
    reused = False
    try:
        with iso_conn.cursor() as cur:
            snap_table = f'"{spec.schema}"."m12_formal_history_snapshots"'
            audit_table = f'"{spec.schema}"."{ANCHOR_AUDIT_TABLE}"'
            cur.execute(
                f"SELECT snapshot_domain, snapshot_version, trade_date, cutoff_at, "
                f"snapshot_as_of_basis, contains_same_day_t_cmd_changes, coverage_status, "
                f"is_verified_legal_empty, seed_provenance, records, "
                f"isolated_unconfirmed_candidates, candidate_channel_status "
                f"FROM {snap_table} WHERE snapshot_domain=%s AND snapshot_version=%s",
                (ANCHOR_DOMAIN, spec.rs05_snapshot_version),
            )
            existing = _dicts(cur)
            if existing:
                stored = existing[0]
                if compute_internal_anchor_digest(stored) != content_digest:
                    raise DailySupplyBlocked("existing daily RS-05 snapshot digest conflict")
                reused = True
            else:
                cur.execute(
                    f"INSERT INTO {snap_table} "
                    "(snapshot_domain, snapshot_version, trade_date, cutoff_at, "
                    "snapshot_as_of_basis, contains_same_day_t_cmd_changes, coverage_status, "
                    "is_verified_legal_empty, seed_provenance, records, "
                    "isolated_unconfirmed_candidates, candidate_channel_status, content_digest) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s)",
                    (
                        ANCHOR_DOMAIN,
                        spec.rs05_snapshot_version,
                        spec.trade_date,
                        spec.cutoff_at,
                        ANCHOR_BASIS,
                        False,
                        "VERIFIED",
                        False,
                        None,
                        json.dumps(records, ensure_ascii=False),
                        json.dumps([], ensure_ascii=False),
                        None,
                        content_digest,
                    ),
                )
                audit = Rs05InternalAnchorAuditRecord(
                    snapshot_domain=ANCHOR_DOMAIN,
                    snapshot_version=spec.rs05_snapshot_version,
                    content_digest=content_digest,
                    digest_schema_version=ANCHOR_DIGEST_SCHEMA_VERSION,
                    authorization_ref="AP-RECAP-01 daily isolated supply",
                    source_attestation_id=ANCHOR_ATTESTATION_ID,
                    source_member_set_sha256=att["member_set_sha256"].strip(),
                    mainlines_input_sha256=content_digest,
                    mainlines_strong_input_sha256=content_digest,
                    produced_at=datetime.now(timezone.utc),
                    loader_version="recap-daily-supply-v1",
                    record_count=len(records),
                    live_count=len(live_ids),
                )
                cur.execute(
                    f"INSERT INTO {audit_table} "
                    "(snapshot_domain, snapshot_version, content_digest, record_json) "
                    "VALUES (%s,%s,%s,%s::jsonb)",
                    (
                        ANCHOR_DOMAIN,
                        spec.rs05_snapshot_version,
                        content_digest,
                        json.dumps(encode_typed_json(audit), ensure_ascii=False),
                    ),
                )
        iso_conn.commit()
    except Exception:
        iso_conn.rollback()
        raise
    finally:
        iso_conn.close()

    return {
        "snapshot_version": spec.rs05_snapshot_version,
        "content_digest": content_digest,
        "record_count": len(records),
        "live_count": len(live_ids),
        "live_mainline_ids": sorted(live_ids),
        "live_mainlines": [
            {"mainline_id": r["mainline_id"], "root_id": r["root_id"], "mainline_name": r["mainline_name"]}
            for r in records if r["is_live"]
        ],
        "attestation_id": ANCHOR_ATTESTATION_ID,
        "reused": reused,
    }


def build_pinned_index_kline_series(
    m01: PostgresM01Adapter,
    *,
    trade_date: date,
    purpose: str,
    m02_composite: Any,
) -> dict[str, Any]:
    """Read-only M01 index daily OHLC series cross-checked against M02 T-day OHLC."""
    start = trade_date - timedelta(days=INDEX_KLINE_LOOKBACK_CALENDAR_DAYS)
    res = m01.read_index_daily(
        start_date=start,
        end_date=trade_date,
        scope=Scope.ids(*M02_INDEX_IDS),
        purpose=purpose,
    )
    by_idx: dict[str, list[dict[str, Any]]] = {idx_id: [] for idx_id in M02_INDEX_IDS}
    for row in sorted(res.rows, key=lambda r: (r.index_id, r.trade_date)):
        if row.index_id not in by_idx:
            continue
        by_idx[row.index_id].append({
            "trade_date": row.trade_date.isoformat(),
            "open": str(row.open) if row.open is not None else None,
            "high": str(row.high) if row.high is not None else None,
            "low": str(row.low) if row.low is not None else None,
            "close": str(row.close) if row.close is not None else None,
        })

    # Cross-check T-day OHLC against M02 composite (zero divergence allowed).
    m02_f01: dict[tuple[str, str], Any] = {
        (f.index_id, f.field_name): f.value
        for f in m02_composite.e01.f01_fields
    }
    series_out: dict[str, Any] = {}
    for idx_id in M02_INDEX_IDS:
        bars = by_idx[idx_id][-INDEX_KLINE_BAR_LIMIT:]
        t_bars = [b for b in bars if b["trade_date"] == trade_date.isoformat()]
        has_t_day = len(t_bars) == 1
        if has_t_day:
            tb = t_bars[0]
            for field in ("open", "high", "low", "close"):
                m02_val = m02_f01.get((idx_id, field))
                if m02_val is not None and tb[field] is not None:
                    if Decimal(tb[field]) != m02_val:
                        raise DailySupplyBlocked(
                            f"index K-line T-day mismatch for {idx_id}.{field}: "
                            f"series={tb[field]} != m02={m02_val}"
                        )
        else:
            # Verify M02 also marks close as None / UNKNOWN on missing T-day
            if m02_f01.get((idx_id, "close")) is not None:
                raise DailySupplyBlocked(
                    f"index K-line missing T-day for {idx_id} while M02 has close"
                )
        series_out[idx_id] = {
            "index_id": idx_id,
            "has_t_day": has_t_day,
            "last_trade_date": bars[-1]["trade_date"] if bars else None,
            "bar_count": len(bars),
            "bars": bars,
        }
    return {
        "schema_version": "AP-RECAP-INDEX-KLINE-SERIES-v1",
        "trade_date": trade_date.isoformat(),
        "read_semantics": "CURRENT_READ",
        "source": "index_daily_kline (M01 read_index_daily, cross-checked against M02 T-day OHLC)",
        "indices": series_out,
    }


def _to_finite_decimal(value: Any, *, field_name: str) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise DailySupplyBlocked(f"{field_name} must not be bool")
    if isinstance(value, Decimal):
        dec = value
    elif isinstance(value, (int, str)):
        text = str(value).strip()
        if not text:
            return None
        try:
            dec = Decimal(text)
        except InvalidOperation as exc:
            raise DailySupplyBlocked(f"{field_name} invalid Decimal: {value!r}") from exc
    else:
        raise DailySupplyBlocked(
            f"{field_name} unsupported numeric type: {type(value).__name__}"
        )
    if not dec.is_finite():
        raise DailySupplyBlocked(f"{field_name} must be finite Decimal: {value!r}")
    return dec


def _usable_theme_name(raw_name: Any, subject_key: str) -> str | None:
    if not isinstance(raw_name, str):
        return None
    cleaned = raw_name.strip()
    if not cleaned or cleaned == subject_key:
        return None
    return cleaned


def _resolve_theme_name(
    *,
    subject_key: str,
    snapshot_subject_name: str | None,
    catalog_names: Mapping[str, str],
    staging_names: Mapping[str, str],
    theme_master_names: Mapping[str, str],
    jyhf_node_names: Mapping[str, str],
) -> tuple[str, str]:
    candidates: tuple[tuple[str, Any], ...] = (
        ("snapshot_subject_name", snapshot_subject_name),
        ("official_l1_catalog", catalog_names.get(subject_key)),
        ("subject_node_staging", staging_names.get(subject_key)),
        ("theme_master", theme_master_names.get(subject_key)),
        ("jyhf_subject_node_staging", jyhf_node_names.get(subject_key)),
    )
    for source_tag, raw in candidates:
        usable = _usable_theme_name(raw, subject_key)
        if usable is not None:
            return usable, source_tag
    return subject_key, "subject_key_id"


def aggregate_theme_fund_snapshot(
    *,
    trade_date: date,
    snapshot_rows: Sequence[Mapping[str, Any]],
    fund_flow_rows: Sequence[Mapping[str, Any]],
    official_l1_subject_keys: Sequence[str] | frozenset[str] | set[str] | None = None,
    official_l1_catalog_identity: Mapping[str, Any] | None = None,
    catalog_names: Mapping[str, str] = (),  # type: ignore[assignment]
    staging_names: Mapping[str, str] = (),  # type: ignore[assignment]
    theme_master_names: Mapping[str, str] = (),  # type: ignore[assignment]
    jyhf_node_names: Mapping[str, str] = (),  # type: ignore[assignment]
) -> dict[str, Any]:
    """Pure full-member theme capital & breadth aggregation matching client recap scope.

    Members = distinct ``stock_id`` per ``subject_key`` from T-day
    ``subject_stock_daily_snapshot``.
    Capital = Tushare large-order net amount in exact ``Decimal`` yuan:
    ``buy_elg_amount_yuan + buy_lg_amount_yuan - sell_elg_amount_yuan - sell_lg_amount_yuan``.
    Official-L1 marker ``in_official_l1_catalog`` is derived strictly from the
    pinned official L1 catalog ``subject_key`` set (never from name-source tags).
    Cross-theme member sets overlap and are NEVER summable across themes.
    """
    if type(trade_date) is not date:
        raise DailySupplyBlocked("trade_date must be exact date")
    if not snapshot_rows:
        raise DailySupplyBlocked(
            f"empty subject_stock_daily_snapshot rows for {trade_date.isoformat()}"
        )
    if not fund_flow_rows:
        raise DailySupplyBlocked(
            f"empty stock_fund_flow_daily rows for {trade_date.isoformat()}"
        )

    cat_map: Mapping[str, str] = catalog_names if isinstance(catalog_names, Mapping) else {}
    stg_map: Mapping[str, str] = staging_names if isinstance(staging_names, Mapping) else {}
    tm_map: Mapping[str, str] = theme_master_names if isinstance(theme_master_names, Mapping) else {}
    jyhf_map: Mapping[str, str] = jyhf_node_names if isinstance(jyhf_node_names, Mapping) else {}

    if official_l1_subject_keys is not None:
        normalized_l1: set[str] = set()
        for raw_key in official_l1_subject_keys:
            if not isinstance(raw_key, str) or not raw_key.strip():
                raise DailySupplyBlocked(
                    "official_l1_subject_keys must contain only non-empty strings"
                )
            normalized_l1.add(raw_key.strip())
        official_l1_set = frozenset(normalized_l1)
    else:
        official_l1_set = frozenset(
            k.strip() for k in cat_map.keys() if isinstance(k, str) and k.strip()
        )
    if not official_l1_set:
        raise DailySupplyBlocked(
            "pinned official L1 catalog subject_keys must be non-empty"
        )

    # 1. Index Tushare large-order net amount by exact ts_code and unique 6-digit code.
    fund_by_ts_code: dict[str, Decimal | None] = {}
    fund_by_code6: dict[str, tuple[str, Decimal | None]] = {}
    valid_fund_stock_count = 0
    for row in fund_flow_rows:
        raw_ts = row.get("ts_code")
        if not isinstance(raw_ts, str) or not raw_ts.strip():
            raise DailySupplyBlocked("stock_fund_flow_daily row missing non-empty ts_code")
        ts_code = raw_ts.strip()
        if ts_code in fund_by_ts_code:
            raise DailySupplyBlocked(f"duplicate ts_code in stock_fund_flow_daily: {ts_code}")
        code6 = ts_code.split(".", 1)[0].strip()
        if not code6:
            raise DailySupplyBlocked(f"invalid ts_code prefix in stock_fund_flow_daily: {ts_code}")
        if code6 in fund_by_code6:
            prev_ts = fund_by_code6[code6][0]
            raise DailySupplyBlocked(
                f"ambiguous 6-digit stock code {code6} in stock_fund_flow_daily: "
                f"{prev_ts} vs {ts_code}"
            )
        buy_elg = _to_finite_decimal(row.get("buy_elg_amount_yuan"), field_name="buy_elg_amount_yuan")
        buy_lg = _to_finite_decimal(row.get("buy_lg_amount_yuan"), field_name="buy_lg_amount_yuan")
        sell_elg = _to_finite_decimal(row.get("sell_elg_amount_yuan"), field_name="sell_elg_amount_yuan")
        sell_lg = _to_finite_decimal(row.get("sell_lg_amount_yuan"), field_name="sell_lg_amount_yuan")
        if None not in (buy_elg, buy_lg, sell_elg, sell_lg):
            large_net: Decimal | None = buy_elg + buy_lg - sell_elg - sell_lg
            valid_fund_stock_count += 1
        else:
            large_net = None
        fund_by_ts_code[ts_code] = large_net
        fund_by_code6[code6] = (ts_code, large_net)

    # 2. Deduplicate snapshot rows by (subject_key, stock_id) deterministically.
    by_subject: dict[str, dict[str, dict[str, Any]]] = {}
    snapshot_names: dict[str, str] = {}
    distinct_stocks: set[str] = set()
    duplicate_pair_count = 0

    for row in snapshot_rows:
        raw_sk = row.get("subject_key")
        raw_sid = row.get("stock_id")
        if not isinstance(raw_sk, str) or not raw_sk.strip():
            raise DailySupplyBlocked("subject_stock_daily_snapshot row missing subject_key")
        if not isinstance(raw_sid, str) or not raw_sid.strip():
            raise DailySupplyBlocked("subject_stock_daily_snapshot row missing stock_id")
        subject_key = raw_sk.strip()
        stock_id = raw_sid.strip()
        distinct_stocks.add(stock_id)

        sname = _usable_theme_name(row.get("subject_name"), subject_key)
        if sname is not None and subject_key not in snapshot_names:
            snapshot_names[subject_key] = sname

        subj_bucket = by_subject.setdefault(subject_key, {})
        if stock_id in subj_bucket:
            duplicate_pair_count += 1
            prev_id = subj_bucket[stock_id].get("id")
            curr_id = row.get("id")
            if isinstance(prev_id, int) and isinstance(curr_id, int) and curr_id < prev_id:
                continue
        subj_bucket[stock_id] = {
            "id": row.get("id"),
            "pct_chg": _to_finite_decimal(row.get("pct_chg"), field_name="pct_chg"),
            "limit_up": row.get("limit_up") is True,
        }

    # 3. Aggregate per subject_key in deterministic key order.
    themes_out: dict[str, dict[str, Any]] = {}
    name_source_counts: Counter[str] = Counter()
    official_l1_count = 0

    for subject_key in sorted(by_subject):
        members = by_subject[subject_key]
        member_count = len(members)
        fund_covered_count = 0
        net_sum = Decimal("0")
        inflow_stock_count = 0
        adv_count = 0
        dec_count = 0
        flat_count = 0
        pct_valid_count = 0
        pct_sum = Decimal("0")
        limit_up_count = 0

        for stock_id in sorted(members):
            entry = members[stock_id]
            large_net = fund_by_ts_code.get(stock_id)
            if large_net is None and stock_id not in fund_by_ts_code:
                code6 = stock_id.split(".", 1)[0].strip()
                pair = fund_by_code6.get(code6)
                if pair is not None:
                    large_net = pair[1]
            if large_net is not None:
                fund_covered_count += 1
                net_sum += large_net
                if large_net > 0:
                    inflow_stock_count += 1

            pct = entry["pct_chg"]
            if pct is not None:
                pct_valid_count += 1
                pct_sum += pct
                if pct > 0:
                    adv_count += 1
                elif pct < 0:
                    dec_count += 1
                else:
                    flat_count += 1

            if entry["limit_up"]:
                limit_up_count += 1

        theme_name, name_source = _resolve_theme_name(
            subject_key=subject_key,
            snapshot_subject_name=snapshot_names.get(subject_key),
            catalog_names=cat_map,
            staging_names=stg_map,
            theme_master_names=tm_map,
            jyhf_node_names=jyhf_map,
        )
        name_source_counts[name_source] += 1
        in_catalog = subject_key in official_l1_set
        if in_catalog:
            official_l1_count += 1

        mean_pct_str: str | None = None
        if pct_valid_count > 0:
            mean_pct = (pct_sum / Decimal(pct_valid_count)).quantize(
                _MEAN_PCT_QUANTUM, rounding=ROUND_HALF_UP
            )
            mean_pct_str = str(mean_pct)

        themes_out[subject_key] = {
            "subject_key": subject_key,
            "theme_name": theme_name,
            "theme_name_source": name_source,
            "in_official_l1_catalog": in_catalog,
            "member_count": member_count,
            "fund_covered_count": fund_covered_count,
            "tushare_large_net_yuan": str(net_sum) if fund_covered_count > 0 else None,
            "inflow_stock_count": inflow_stock_count,
            "adv_count": adv_count,
            "dec_count": dec_count,
            "flat_count": flat_count,
            "pct_chg_valid_count": pct_valid_count,
            "mean_pct_chg": mean_pct_str,
            "limit_up_count": limit_up_count,
        }

    if official_l1_count <= 0:
        raise DailySupplyBlocked(
            "no snapshot subjects matched pinned official L1 catalog subject_keys"
        )

    catalog_pin_meta: dict[str, Any] = {
        "marker_field": "in_official_l1_catalog",
        "source": "pinned_official_l1_catalog",
        "catalog_subject_count": len(official_l1_set),
    }
    if official_l1_catalog_identity is not None:
        for field_key in ("snapshot_kind", "snapshot_version", "content_hash", "row_count"):
            val = official_l1_catalog_identity.get(field_key)
            if val is not None:
                catalog_pin_meta[field_key] = val
        if (
            "row_count" in catalog_pin_meta
            and catalog_pin_meta["row_count"] != len(official_l1_set)
        ):
            raise DailySupplyBlocked(
                f"official L1 catalog row_count ({catalog_pin_meta['row_count']}) "
                f"!= unique official_l1_subject_keys ({len(official_l1_set)})"
            )

    return {
        "schema_version": THEME_FUND_SNAPSHOT_SCHEMA,
        "trade_date": trade_date.isoformat(),
        "read_semantics": "CURRENT_READ",
        "scope_id": THEME_FUND_SCOPE_ID,
        "ranking_universe": THEME_FUND_RANKING_UNIVERSE_ID,
        "official_l1_catalog": catalog_pin_meta,
        "fund_formula": THEME_FUND_FORMULA,
        "source": (
            "subject_stock_daily_snapshot + stock_fund_flow_daily "
            "(5432 SET TRANSACTION READ ONLY)"
        ),
        "name_source_precedence": list(THEME_NAME_SOURCE_PRECEDENCE),
        "cross_theme_summable": False,
        "summary": {
            "subject_count": len(themes_out),
            "official_l1_catalog_subject_count": official_l1_count,
            "non_official_l1_subject_count": len(themes_out) - official_l1_count,
            "snapshot_row_count": len(snapshot_rows),
            "dedup_pair_count": sum(t["member_count"] for t in themes_out.values()),
            "duplicate_pair_count": duplicate_pair_count,
            "distinct_stock_count": len(distinct_stocks),
            "fund_flow_row_count": len(fund_flow_rows),
            "fund_flow_valid_stock_count": valid_fund_stock_count,
            "name_source_counts": dict(sorted(name_source_counts.items())),
        },
        "themes": themes_out,
    }


def build_pinned_theme_fund_snapshot(
    *,
    trade_date: date,
    source_dsn: str,
    catalog_rows: Sequence[Any],
    catalog_content_identity: Any | None = None,
) -> dict[str, Any]:
    """Read-only 5432 query + pure full-member aggregation for theme fund snapshot."""
    import psycopg2

    official_l1_subject_keys: list[str] = []
    seen_catalog_keys: set[str] = set()
    catalog_names: dict[str, str] = {}
    for row in catalog_rows:
        sk = getattr(row, "subject_key", None)
        sn = getattr(row, "subject_name", None)
        if not isinstance(sk, str) or not sk.strip():
            raise DailySupplyBlocked("pinned official L1 catalog row missing subject_key")
        sk_clean = sk.strip()
        if sk_clean in seen_catalog_keys:
            raise DailySupplyBlocked(f"duplicate subject_key in pinned official L1 catalog: {sk_clean}")
        seen_catalog_keys.add(sk_clean)
        official_l1_subject_keys.append(sk_clean)
        if isinstance(sn, str) and sn.strip():
            catalog_names[sk_clean] = sn.strip()
    if not official_l1_subject_keys:
        raise DailySupplyBlocked("pinned official L1 catalog_rows must be non-empty")

    identity_meta: dict[str, Any] | None = None
    if catalog_content_identity is not None:
        identity_meta = {
            "snapshot_kind": getattr(catalog_content_identity, "snapshot_kind", None),
            "snapshot_version": getattr(catalog_content_identity, "snapshot_version", None),
            "content_hash": getattr(catalog_content_identity, "content_hash", None),
            "row_count": getattr(catalog_content_identity, "row_count", None),
        }

    src_conn = psycopg2.connect(
        source_dsn,
        options="-c statement_timeout=30000 -c lock_timeout=10000",
    )
    src_conn.set_session(isolation_level="REPEATABLE READ", readonly=True, autocommit=False)
    try:
        with src_conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute(
                "SELECT DISTINCT ON (subject_key, stock_id) "
                "id, subject_key::text AS subject_key, "
                "subject_name::text AS subject_name, "
                "stock_id::text AS stock_id, pct_chg, limit_up "
                "FROM subject_stock_daily_snapshot "
                "WHERE trade_date = %s "
                "ORDER BY subject_key, stock_id, id DESC",
                (trade_date,),
            )
            snapshot_rows = _dicts(cur)

            cur.execute(
                "SELECT ts_code::text AS ts_code, "
                "buy_elg_amount_yuan, buy_lg_amount_yuan, "
                "sell_elg_amount_yuan, sell_lg_amount_yuan "
                "FROM stock_fund_flow_daily "
                "WHERE trade_date = %s "
                "ORDER BY ts_code",
                (trade_date,),
            )
            fund_flow_rows = _dicts(cur)

            subject_keys = sorted({
                str(r["subject_key"]).strip()
                for r in snapshot_rows
                if isinstance(r.get("subject_key"), str) and r["subject_key"].strip()
            })
            staging_names: dict[str, str] = {}
            theme_master_names: dict[str, str] = {}
            jyhf_node_names: dict[str, str] = {}

            if subject_keys:
                cur.execute(
                    "SELECT DISTINCT ON (subject_key) "
                    "subject_key::text AS subject_key, "
                    "subject_name::text AS subject_name "
                    "FROM subject_node_staging "
                    "WHERE subject_key = ANY(%s) "
                    "  AND subject_name IS NOT NULL AND btrim(subject_name) <> '' "
                    "ORDER BY subject_key, (ingest_batch_id = %s) DESC, "
                    "node_level ASC NULLS LAST, id DESC",
                    (subject_keys, VERIFIED_BATCH_ID),
                )
                for r in _dicts(cur):
                    staging_names[r["subject_key"].strip()] = r["subject_name"].strip()

                cur.execute(
                    "SELECT DISTINCT ON (source_id) "
                    "source_id::text AS subject_key, name::text AS name "
                    "FROM theme_master "
                    "WHERE source_id = ANY(%s) "
                    "  AND name IS NOT NULL AND btrim(name) <> '' "
                    "ORDER BY source_id, id DESC",
                    (subject_keys,),
                )
                for r in _dicts(cur):
                    theme_master_names[r["subject_key"].strip()] = r["name"].strip()

                cur.execute(
                    "SELECT DISTINCT ON (subject_key) "
                    "subject_key::text AS subject_key, name::text AS name "
                    "FROM jyhf_subject_node_staging "
                    "WHERE subject_key = ANY(%s) "
                    "  AND name IS NOT NULL AND btrim(name) <> '' "
                    "ORDER BY subject_key, id DESC",
                    (subject_keys,),
                )
                for r in _dicts(cur):
                    jyhf_node_names[r["subject_key"].strip()] = r["name"].strip()
        src_conn.rollback()
    finally:
        src_conn.close()

    return aggregate_theme_fund_snapshot(
        trade_date=trade_date,
        snapshot_rows=snapshot_rows,
        fund_flow_rows=fund_flow_rows,
        official_l1_subject_keys=official_l1_subject_keys,
        official_l1_catalog_identity=identity_meta,
        catalog_names=catalog_names,
        staging_names=staging_names,
        theme_master_names=theme_master_names,
        jyhf_node_names=jyhf_node_names,
    )


RESEARCH_CLAIMS_BOUNDARY_DISCLOSURE = (
    "RESEARCH_AGENT capped (ATTRIBUTED forbidden, confirmed queues empty); "
    "OPEN-M04-06/07 and GOLD_PENDING remain open; formal S-leg NOT_ENABLED"
)


def load_daily_claims_inputs(
    claims_dir: Path | None,
) -> tuple[dict[tuple[date, str], ResearchClaimsAssetRef], dict[str, Any]]:
    """Load pre-pinned research claims assets fail-closed before any DB access.

    - ``claims_dir is None``: honest NOT_ENABLED (empty asset map, no silent fallback).
    - ``claims_dir`` provided: directory, ``manifest.json``, manifest schema/keys/paths,
      and every referenced asset file's existence + SHA-256 are verified up front via
      the shared ``load_claims_assets`` loader; any error raises ``DailySupplyBlocked``
      before opening or writing any database.
    """
    if claims_dir is None:
        return {}, {
            "enabled": False,
            "state": "ABSENT_PARAMETER",
            "claims_dir": None,
            "manifest_path": None,
            "manifest_sha256": None,
            "asset_count": 0,
            "authority_kind": "NOT_ENABLED",
            "authorities": [],
            "assets": [],
        }
    try:
        assets, state = load_claims_assets(
            Path(claims_dir),
            require_present=True,
            verify_files=True,
        )
    except ClaimsManifestError as exc:
        raise DailySupplyBlocked(f"claims directory invalid (fail-closed): {exc}") from exc
    return assets, {
        "enabled": True,
        "state": state["state"],
        "claims_dir": state["directory"],
        "manifest_path": state["manifest"],
        "manifest_sha256": state["manifest_sha256"],
        "asset_count": len(assets),
        "authority_kind": "RESEARCH_AGENT",
        "authorities": [],
        "assets": state["assets"],
        "boundary_disclosure": RESEARCH_CLAIMS_BOUNDARY_DISCLOSURE,
    }


def summarize_m04_claims_provenance(
    *,
    claims_state: Mapping[str, Any],
    m04_days: Sequence[Any],
    claims_assets: Mapping[tuple[date, str], ResearchClaimsAssetRef],
) -> dict[str, Any]:
    """Build manifest/summary provenance for research claims and M04 window tracks."""
    track_statuses_by_date: dict[str, dict[str, str]] = {}
    observed_authorities: dict[tuple[str, str | None, str | None], dict[str, Any]] = {}
    window_matched_count = 0
    for day_result in m04_days:
        out = day_result.output
        td_iso = out.trade_date.isoformat()
        track_statuses_by_date[td_iso] = {
            "JYHF_EVENT_EVIDENCE": out.jyhf_event_evidence.artifact_status.value,
            "JIUYAN_EVENT_EVIDENCE": out.jiuyan_event_evidence.artifact_status.value,
            "JIUYAN_INDUSTRY_LOGIC_EVIDENCE": out.jiuyan_industry_logic_evidence.artifact_status.value,
        }
        for leg, art in (
            ("EVENT", out.jiuyan_event_evidence),
            ("INDUSTRY_LOGIC", out.jiuyan_industry_logic_evidence),
        ):
            if (out.trade_date, leg) in claims_assets:
                window_matched_count += 1
            pa = getattr(art, "producer_authority", None)
            if pa is not None:
                kind_val = getattr(pa.authority_kind, "value", str(pa.authority_kind))
                key = (kind_val, pa.authority_id, pa.authority_version)
                observed_authorities[key] = {
                    "authority_kind": kind_val,
                    "authority_id": pa.authority_id,
                    "authority_version": pa.authority_version,
                }

    authority_list = [
        observed_authorities[k]
        for k in sorted(observed_authorities, key=lambda x: (x[0], x[1] or "", x[2] or ""))
    ]
    enabled_kinds = sorted(
        {a["authority_kind"] for a in authority_list if a["authority_kind"] != "NOT_ENABLED"}
    )
    if not claims_state.get("enabled"):
        authority_kind = "NOT_ENABLED"
    elif len(enabled_kinds) == 1:
        authority_kind = enabled_kinds[0]
    elif len(enabled_kinds) > 1:
        authority_kind = ",".join(enabled_kinds)
    else:
        authority_kind = "NOT_ENABLED"

    prov: dict[str, Any] = {
        "enabled": bool(claims_state.get("enabled")),
        "state": claims_state.get("state"),
        "claims_dir": claims_state.get("claims_dir"),
        "manifest_path": claims_state.get("manifest_path"),
        "manifest_sha256": claims_state.get("manifest_sha256"),
        "asset_count": int(claims_state.get("asset_count", 0)),
        "window_matched_asset_count": window_matched_count,
        "authority_kind": authority_kind,
        "authorities": authority_list,
        "m04_track_statuses_by_date": track_statuses_by_date,
    }
    if claims_state.get("enabled"):
        prov["boundary_disclosure"] = RESEARCH_CLAIMS_BOUNDARY_DISCLOSURE
    return prov


def run_daily_supply(
    *,
    trade_date: date,
    output_dir: Path,
    run_id: str,
    correlation_id: str | None = None,
    source_dsn: str = SOURCE_DSN,
    dbname: str | None = None,
    schema: str | None = None,
    purpose: str | None = None,
    claims_dir: Path | None = None,
    pgpassfile: str | None = DEFAULT_PGPASSFILE,
) -> dict[str, Any]:
    """Run full daily supply chain into isolated DB and emit SHA-pinned daily manifest."""
    if not run_id.strip():
        raise DailySupplyBlocked("run_id must be non-empty")
    correlation_id = correlation_id or run_id
    spec = build_daily_supply_spec(
        trade_date, dbname=dbname, schema=schema, purpose=purpose,
    )
    # Fail-closed claims validation BEFORE touching formal or isolated DBs.
    claims_assets, claims_state = load_daily_claims_inputs(claims_dir)
    started = time.monotonic()

    # Read-only pre-check of formal DB alphapilot_m12 (NEVER written!)
    formal_before = read_formal_db_state(
        connect_params=M12_CONNECT_PARAMS, pgpassfile=pgpassfile
    )
    stale_before = _compare_formal_to_baseline(formal_before, FORMAL_DB_BASELINE_20261228)
    if stale_before:
        raise SideEffectCheckFailed(
            "Formal DB baseline stale before daily supply: " + "; ".join(stale_before),
            failure_kind=SideEffectFailureKind.BASELINE_STALE,
            stale_diffs=tuple(stale_before),
        )

    iso_connect = {**M12_CONNECT_PARAMS, "dbname": spec.dbname}
    validate_isolated_seed_database(iso_connect)
    ensure_isolated_seed_database(connect_params=iso_connect, pgpassfile=pgpassfile)
    repository = bootstrap_m12(
        schema=spec.schema, shape=STAGE1_SHAPE, pgpassfile=pgpassfile, **iso_connect
    )
    service = M12Service(repository)
    m01 = PostgresM01Adapter(
        psycopg2_connection_factory(source_dsn),
        allowed_all_purposes={spec.purpose},
    )

    # 1. Directory snapshots (verified against signed L1 catalog & taxonomy pins)
    catalog = m01.read_official_l1_catalog(
        verified_batch_id=VERIFIED_BATCH_ID, purpose=spec.purpose,
        expected_content_hash=SIGNED_CATALOG_HASH,
    )
    taxonomy = m01.read_taxonomy_edges(
        purpose=spec.purpose, signed_row_count=SIGNED_TAXONOMY_ROWS,
        signed_content_hash=SIGNED_TAXONOMY_HASH,
    )
    if (catalog.status != "COMPLETE" or taxonomy.status != "COMPLETE"
            or catalog.content_identity is None or taxonomy.content_identity is None):
        raise DailySupplyBlocked(
            f"M01 directory read blocked: catalog={catalog.status} taxonomy={taxonomy.status}"
        )
    view = DirectorySnapshotView(catalog.content_identity, taxonomy.content_identity)
    existing_audit = repository.get_directory_snapshot_audit(run_id)
    if existing_audit is None:
        dir_audit = DirectorySnapshotRunAuditRecord(
            run_id=run_id,
            correlation_id=correlation_id,
            catalog=snapshot_run_audit_entry(
                catalog.content_identity, read_at=catalog.read_at,
                run_diagnostics=catalog.run_diagnostics),
            taxonomy=snapshot_run_audit_entry(
                taxonomy.content_identity, read_at=taxonomy.read_at,
                run_diagnostics=taxonomy.run_diagnostics),
        )
        repository.append_directory_snapshot_audit(dir_audit)

    # 2. RS-05 Daily Anchor
    rs05_info = load_daily_rs05_anchor(
        spec=spec, source_dsn=source_dsn, iso_connect_params=iso_connect,
        pgpassfile=pgpassfile,
    )

    # 3. M05 Candidate Discovery
    m05_principal = _m05_principal()
    m05_ctx = ExecutionContext(
        run_id=run_id, correlation_id=correlation_id,
        verified_caller_principal=m05_principal,
        caller_id=m05_principal.principal_id,
        caller_kind=m05_principal.caller_kind,
        execution_mode=m05_principal.execution_mode_bound,
        trade_date=spec.trade_date, cutoff_at=spec.cutoff_at,
        read_semantics=READ_SEMANTICS_PHASE1A, purpose=spec.purpose,
    )
    history = M12M05HistoryAdapter(
        service, context=m05_ctx, snapshot_version=spec.rs05_snapshot_version
    )
    envelope = history.load()
    if envelope.read_status is not ArtifactStatus.COMPLETE:
        raise DailySupplyBlocked(
            f"daily RS-05 read {envelope.read_status.value}: {envelope.diagnostics}"
        )
    hotspots = m01.read_official_hotspots(
        trade_date=spec.trade_date, batch_id=None, purpose=spec.purpose
    )
    if hotspots.status is not ArtifactStatus.COMPLETE or hotspots.credential is None or not hotspots.batch_id:
        raise DailySupplyBlocked(
            f"M01 hotspot read {hotspots.status.value}: {hotspots.diagnostics}"
        )
    root_bridge = M04ToM05RootMapBridge(
        catalog_snapshot=catalog, taxonomy_snapshot=taxonomy, cutoff_at=spec.cutoff_at
    )
    m05_saver = M12M05SaveAdapter(
        service, context=m05_ctx, credential=hotspots.credential,
        anchor_version=spec.rs05_snapshot_version,
        anchor_digest=rs05_info["content_digest"],
    )
    m05_out = run_m05_candidate_discovery(
        CandidateDiscoveryRequest(
            trade_date=spec.trade_date, cutoff_at=spec.cutoff_at, run_id=run_id,
            purpose=spec.purpose, hotspot_batch_id=hotspots.batch_id,
            directory_view=view, m12_snapshot_version=spec.rs05_snapshot_version,
            inclusion_rules=(),
        ),
        m01_hotspot_port=_BoundDailyHotspotBatchPort(
            hotspots, trade_date=spec.trade_date, purpose=spec.purpose
        ),
        m04_root_map_port=root_bridge,
        m12_history_port=history,
        m12_handover_port=m05_saver,
        verified_l1_catalog_roots=tuple(r.subject_key for r in catalog.rows),
        candidate_set_version_override=None,
    )
    if (m05_out.save_status is not SaveStatus.SAVED
            or m05_out.candidate_set is None
            or not m05_out.pinned_version_ref):
        raise DailySupplyBlocked(
            f"M05 save failed: {m05_out.save_status} {m05_out.handover_diagnostics}"
        )
    m05_ref = m05_out.pinned_version_ref
    candidate_set = m05_out.candidate_set

    # 4. M02 Composite + 000001.SZ Equity Daily Anchor
    m02 = run_m02_day(
        service=service, m01=m01, run_id=run_id, correlation_id=correlation_id,
        trade_date=spec.trade_date, cutoff_at=spec.cutoff_at, purpose=spec.purpose,
    )
    if (getattr(m02.output.save_status, "value", m02.output.save_status) != "SAVED"
            or m02.output.composite is None
            or not m02.output.pinned_version_ref):
        raise DailySupplyBlocked(f"M02 save failed: {m02.output.save_status}")
    m02_ref = m02.output.pinned_version_ref
    m02_composite = m02.output.composite

    hard_anchor = run_equity_daily_anchor(
        service=service, m01=m01, context=m02.context,
        stock_id="000001.SZ", purpose=spec.purpose,
    )
    if (hard_anchor.save_status != "SAVED"
            or hard_anchor.product is None
            or hard_anchor.receipt is None):
        raise DailySupplyBlocked(
            f"000001.SZ equity anchor save failed: {hard_anchor.save_status} "
            f"{hard_anchor.diagnostics}"
        )
    hard_ref = hard_anchor.receipt.pinned_version_ref

    # 5. M04 10-day window -> M06 formal -> M07 market recognition
    shadow_m06, real_m06 = make_m06_contexts(
        run_id=run_id, correlation_id=correlation_id,
        trade_date=spec.trade_date, cutoff_at=spec.cutoff_at, purpose=spec.purpose,
    )
    ctx_diags = verify_context_pair(shadow_m06, real_m06)
    if ctx_diags:
        raise DailySupplyBlocked(f"M06 context pair mismatch: {ctx_diags}")
    m06_upstream = M12M06UpstreamAdapter(
        service, real_context=real_m06, purpose=spec.purpose,
        cutoff_at=spec.cutoff_at, expected_directory_view=view,
    )
    m06_upstream.preload_m05(m05_ref)
    window, _cal_diags = build_m06_window(
        m01, trade_date=spec.trade_date, purpose=spec.purpose
    )
    eligible, _live, _other = split_candidates(candidate_set)

    semantic_port = (
        FixedResearchClaimsPort(m01=m01, purpose=spec.purpose, assets=claims_assets)
        if claims_dir is not None
        else None
    )
    m04_days, headers = run_m04_window(
        service=service, m01=m01, catalog=catalog, taxonomy=taxonomy,
        directory_view=view, trade_dates=window.trading_dates,
        run_id=run_id, correlation_id=correlation_id,
        semantic_port=semantic_port, cutoff_at=spec.cutoff_at, purpose=spec.purpose,
    )
    claims_provenance = summarize_m04_claims_provenance(
        claims_state=claims_state,
        m04_days=m04_days,
        claims_assets=claims_assets,
    )
    refs_by_date: list[DailyM04PinnedRefs] = []
    for day_result in m04_days:
        refs = day_result.pinned_refs
        needed = (
            refs.get("JYHF_EVENT_EVIDENCE"),
            refs.get("JIUYAN_EVENT_EVIDENCE"),
            refs.get("JIUYAN_INDUSTRY_LOGIC_EVIDENCE"),
        )
        if any(r is None for r in needed):
            raise DailySupplyBlocked(
                f"M04 pinned ref missing for {day_result.output.trade_date}"
            )
        refs_by_date.append(
            DailyM04PinnedRefs(day_result.output.trade_date, needed[0], needed[1], needed[2])
        )
    m06_upstream.preload_window(evaluation_window=window, refs_by_date=refs_by_date)
    m06_saver = M12M06SaveAdapter(service, real_context=real_m06, shadow_context=shadow_m06)
    m06_records = run_m06_formal_candidates(
        upstream=m06_upstream, saver=m06_saver, shadow_context=shadow_m06,
        evaluation_window=window, refs_by_date=refs_by_date,
        candidate_set=candidate_set, m05_pinned_version_ref=m05_ref,
        run_id=run_id, purpose=spec.purpose, cutoff_at=spec.cutoff_at,
        trade_date=spec.trade_date,
    )
    m06_bound: dict[str, BoundPinnedAsset] = {}
    m06_f5_unsaved_roots: list[str] = []
    m06_usable_track_counts: Counter[int] = Counter()
    for rec in m06_records:
        out_m06 = rec.output
        res_m06 = out_m06.result if out_m06 is not None else None
        if res_m06 is not None and res_m06.evidence_coverage_audit is not None:
            m06_usable_track_counts[res_m06.evidence_coverage_audit.usable_track_count] += 1
        save_val = getattr(out_m06.save_status, "value", out_m06.save_status) if out_m06 else None
        if save_val == "SAVED" and res_m06 is not None and out_m06.pinned_version_ref:
            m06_bound[rec.representative_root_id] = BoundPinnedAsset(
                out_m06.pinned_version_ref, res_m06.content_digest
            )
        elif (save_val == "NOT_ATTEMPTED"
              and res_m06 is not None
              and res_m06.rejection_info is not None
              and "M06_M04_ALL_TRACKS_BLOCKED" in res_m06.rejection_info.reason_codes):
            m06_f5_unsaved_roots.append(rec.representative_root_id)
        else:
            raise DailySupplyBlocked(
                f"M06 formal save failed unexpectedly for {rec.representative_root_id}: "
                f"save_status={save_val}"
            )
    if m06_bound and m06_f5_unsaved_roots:
        raise DailySupplyBlocked(
            "M06 partial F5 unsaved mix is not allowed; must be all SAVED or all F5 unsaved"
        )
    m06_f5_reason = "M06_M04_ALL_TRACKS_BLOCKED" if m06_f5_unsaved_roots else None

    t_day_m04 = next((d for d in m04_days if d.output.trade_date == spec.trade_date), None)
    funding_ref = t_day_m04.pinned_refs.get("OFFICIAL_ROOT_FUNDING_SCOPE") if t_day_m04 else None
    t_header = headers.get(spec.trade_date)
    if funding_ref is None or t_header is None:
        raise DailySupplyBlocked("T-day M04 funding scope ref or Jiuyan committed batch missing")

    m07_ctx = make_m07_context(
        run_id=run_id, correlation_id=correlation_id,
        trade_date=spec.trade_date, purpose=spec.purpose, cutoff_at=spec.cutoff_at,
    )
    m07_outputs = run_m07_for_candidates(
        eligible, service=service, context=m07_ctx, catalog_snapshot=catalog,
        m01_bridge=M01PostgresM07Bridge(m01),
        candidate_set_version=candidate_set.candidate_set_version,
        m05_pinned_version_ref=m05_ref,
        m04_official_scope_pinned_ref=funding_ref,
        jiuyan_batch_id=t_header.batch_id,
        jiuyan_source_sha256=t_header.source_sha256,
    )
    m07_bound: dict[str, BoundPinnedAsset] = {}
    for cand, (out, _adapter) in zip(eligible, m07_outputs):
        if (out.result is None
                or getattr(out.save_status, "value", out.save_status) != "SAVED"
                or not out.pinned_version_ref):
            raise DailySupplyBlocked(
                f"M07 save failed for {cand.representative_root_id}"
            )
        m07_bound[cand.representative_root_id] = BoundPinnedAsset(
            out.pinned_version_ref, out.result.content_digest
        )

    # 6. M08 Mainline Adjudication
    if m06_bound and set(m06_bound) != set(m07_bound):
        raise DailySupplyBlocked("M06 and M07 target sets do not match 1-1")
    m08_ctx = make_m08_context(
        run_id=run_id, correlation_id=correlation_id,
        trade_date=spec.trade_date, cutoff_at=spec.cutoff_at, purpose=spec.purpose,
    )
    m08_bindings = Stage3InputBindings(
        m05=BoundPinnedAsset(m05_ref, candidate_set.content_digest),
        candidates=tuple(
            CandidateInputBinding(rep, m06_bound.get(rep), m07_bound[rep])
            for rep in sorted(m07_bound)
        ),
    )
    m08_reader = M12M08ReadAdapter(service, context=m08_ctx, bindings=m08_bindings)
    m08_saver = M12M08SaveAdapter(
        service, context=m08_ctx, bindings=m08_bindings, read_adapter=m08_reader
    )
    m08_out = run_m08_mainline_adjudication(
        MainlineAdjudicationRequest(
            trade_date=spec.trade_date, cutoff_at=spec.cutoff_at, run_id=run_id,
            purpose=spec.purpose, m05_pinned_version_ref=m05_ref,
            candidate_eval_bindings=m08_bindings.candidate_eval_bindings(),
            target_representative_root_ids=None,
            read_semantics=READ_SEMANTICS_PHASE1A,
            adjudication_version=None, persist_to_m12=True,
        ),
        m12_read_port=m08_reader,
        m12_handover_port=m08_saver,
    )
    if (m08_out.batch_result is None
            or getattr(m08_out.save_status, "value", m08_out.save_status) != "SAVED"
            or not m08_out.pinned_version_ref):
        raise DailySupplyBlocked(
            f"M08 save failed: {m08_out.save_status} {m08_out.handover_diagnostics}"
        )
    m08_ref = m08_out.pinned_version_ref
    m08_batch = m08_out.batch_result

    # 7. Pinned Index K-Line Series (cross-checked against M02 T-day OHLC)
    kline_doc = build_pinned_index_kline_series(
        m01, trade_date=spec.trade_date, purpose=spec.purpose,
        m02_composite=m02_composite,
    )
    kline_name = f"index-kline-series-{spec.trade_date.isoformat()}.json"
    kline_path = output_dir / kline_name
    kline_bytes, kline_sha = _write_json_pinned(kline_path, kline_doc)

    # 7b. Pinned Full-Member Theme Fund & Breadth Snapshot (5432 READ ONLY)
    theme_fund_doc = build_pinned_theme_fund_snapshot(
        trade_date=spec.trade_date,
        source_dsn=source_dsn,
        catalog_rows=catalog.rows,
        catalog_content_identity=catalog.content_identity,
    )
    theme_fund_name = f"theme-fund-snapshot-{spec.trade_date.isoformat()}.json"
    theme_fund_path = output_dir / theme_fund_name
    theme_fund_bytes, theme_fund_sha = _write_json_pinned(theme_fund_path, theme_fund_doc)

    # 8. Supply Summary Artifact
    summary_doc = {
        "trade_date": spec.trade_date.isoformat(),
        "cutoff_at": spec.cutoff_at.isoformat(),
        "dbname": spec.dbname,
        "schema": spec.schema,
        "purpose": spec.purpose,
        "run_id": run_id,
        "directory": {
            "catalog": _jsonable(catalog.content_identity),
            "taxonomy": _jsonable(taxonomy.content_identity),
        },
        "rs05": rs05_info,
        "m05": {
            "pinned_version_ref": m05_ref,
            "content_digest": candidate_set.content_digest,
            "candidate_set_version": candidate_set.candidate_set_version,
            "hotspot_batch_id": hotspots.batch_id,
            "hotspot_count": len(hotspots.records),
            "candidate_count": len(candidate_set.candidates),
            "eligible_count": len(eligible),
            "unmapped_count": len(candidate_set.unmapped_hotspots),
        },
        "m02": {
            "pinned_version_ref": m02_ref,
            "content_digest": m02_composite.content_digest,
            "composite_status": m02_composite.composite_status.value,
        },
        "hard_anchor": {
            "stock_id": hard_anchor.product.stock_id,
            "pinned_version_ref": hard_ref,
            "content_digest": hard_anchor.product.content_digest,
            "artifact_status": hard_anchor.product.artifact_status.value,
        },
        "m06_count": len(m06_bound),
        "m06_f5_unsaved_count": len(m06_f5_unsaved_roots),
        "m06_f5_reason": m06_f5_reason,
        "m06_usable_track_counts": {
            str(k): v for k, v in sorted(m06_usable_track_counts.items())
        },
        "m04_window_dates": [d.isoformat() for d in window.trading_dates],
        "research_claims": claims_provenance,
        "m07_count": len(m07_bound),
        "m08": {
            "pinned_version_ref": m08_ref,
            "content_digest": m08_batch.content_digest,
            "adjudication_version": m08_batch.adjudication_version,
            "decision_count": len(m08_batch.decisions),
            "matrix_row_counts": dict(sorted(Counter(
                "null" if d.matched_matrix_row is None else d.matched_matrix_row.value
                for d in m08_batch.decisions
            ).items())),
        },
        "jiuyan_batch_id": t_header.batch_id,
        "jiuyan_source_sha256": t_header.source_sha256,
        "theme_fund_snapshot": {
            "artifact": theme_fund_name,
            "schema_version": THEME_FUND_SNAPSHOT_SCHEMA,
            "scope_id": THEME_FUND_SCOPE_ID,
            "ranking_universe": THEME_FUND_RANKING_UNIVERSE_ID,
            "official_l1_catalog": theme_fund_doc["official_l1_catalog"],
            "bytes": theme_fund_bytes,
            "sha256": theme_fund_sha,
            "summary": theme_fund_doc["summary"],
        },
        "timings_seconds": {"total": round(time.monotonic() - started, 3)},
    }
    summary_name = f"supply-summary-{spec.trade_date.isoformat()}.json"
    summary_path = output_dir / summary_name
    summary_bytes, summary_sha = _write_json_pinned(summary_path, summary_doc)

    # 9. Post-check Formal DB Invariants (strictly READ ONLY; ZERO writes allowed!)
    formal_after = read_formal_db_state(
        connect_params=M12_CONNECT_PARAMS, pgpassfile=pgpassfile
    )
    se_diffs = _compare_formal_before_after(formal_before, formal_after)
    if se_diffs:
        raise SideEffectCheckFailed(
            "Formal DB mutated during isolated daily supply: " + "; ".join(se_diffs),
            failure_kind=SideEffectFailureKind.REAL_SIDE_EFFECT,
            side_effect_diffs=tuple(se_diffs),
        )

    # 10. Write Daily Pinned Manifest
    manifest_doc: dict[str, Any] = {
        "schema_version": DAILY_MANIFEST_SCHEMA,
        "trade_date": spec.trade_date.isoformat(),
        "cutoff_at": spec.cutoff_at.isoformat(),
        "read_semantics": READ_SEMANTICS_PHASE1A,
        "dbname": spec.dbname,
        "schema": spec.schema,
        "purpose": spec.purpose,
        "rs05_snapshot_version": spec.rs05_snapshot_version,
        "rs05_content_digest": rs05_info["content_digest"],
        "m02_composite": {
            "pinned_version_ref": m02_ref,
            "content_digest": m02_composite.content_digest,
            "artifact_status": m02_composite.composite_status.value,
        },
        "hard_anchor": {
            "stock_id": hard_anchor.product.stock_id,
            "pinned_version_ref": hard_ref,
            "content_digest": hard_anchor.product.content_digest,
            "artifact_status": hard_anchor.product.artifact_status.value,
        },
        "m05": {
            "pinned_version_ref": m05_ref,
            "content_digest": candidate_set.content_digest,
            "candidate_set_version": candidate_set.candidate_set_version,
            "hotspot_batch_id": hotspots.batch_id,
        },
        "m08": {
            "pinned_version_ref": m08_ref,
            "content_digest": m08_batch.content_digest,
            "adjudication_version": m08_batch.adjudication_version,
        },
        "m06_count": len(m06_bound),
        "m06_f5_unsaved_count": len(m06_f5_unsaved_roots),
        "m06_f5_reason": m06_f5_reason,
        "m06_usable_track_counts": {
            str(k): v for k, v in sorted(m06_usable_track_counts.items())
        },
        "m07_count": len(m07_bound),
        "research_claims": {
            "enabled": claims_provenance["enabled"],
            "state": claims_provenance["state"],
            "claims_dir": claims_provenance["claims_dir"],
            "manifest_path": claims_provenance["manifest_path"],
            "manifest_sha256": claims_provenance["manifest_sha256"],
            "asset_count": claims_provenance["asset_count"],
            "window_matched_asset_count": claims_provenance["window_matched_asset_count"],
            "authority_kind": claims_provenance["authority_kind"],
            "authorities": claims_provenance["authorities"],
            **(
                {"boundary_disclosure": claims_provenance["boundary_disclosure"]}
                if "boundary_disclosure" in claims_provenance
                else {}
            ),
        },
        "artifacts": {
            kline_name: {"path": kline_name, "bytes": kline_bytes, "sha256": kline_sha},
            theme_fund_name: {
                "path": theme_fund_name,
                "bytes": theme_fund_bytes,
                "sha256": theme_fund_sha,
            },
            summary_name: {"path": summary_name, "bytes": summary_bytes, "sha256": summary_sha},
        },
        "index_kline_series_artifact": kline_name,
        "theme_fund_snapshot_artifact": theme_fund_name,
        "theme_fund_snapshot_schema_version": THEME_FUND_SNAPSHOT_SCHEMA,
        "theme_fund_scope": THEME_FUND_SCOPE_ID,
        "theme_fund_ranking_universe": THEME_FUND_RANKING_UNIVERSE_ID,
        "formal_db_invariant_check": {
            "status": SideEffectFailureKind.OK.value,
            "baseline_tag": FORMAL_DB_BASELINE_20261228.baseline_tag,
            "formal_db": formal_after,
        },
        "stage5b_1207_disposition": STAGE5B_1207_DISPOSITION,
    }
    manifest_path = output_dir / f"daily-manifest-{spec.trade_date.isoformat()}.json"
    manifest_bytes, manifest_sha = _write_json_pinned(manifest_path, manifest_doc)

    return {
        "manifest_path": str(manifest_path),
        "manifest_bytes": manifest_bytes,
        "manifest_sha256": manifest_sha,
        "trade_date": spec.trade_date.isoformat(),
        "dbname": spec.dbname,
        "schema": spec.schema,
        "purpose": spec.purpose,
        "rs05_snapshot_version": spec.rs05_snapshot_version,
        "m02_ref": m02_ref,
        "hard_anchor_ref": hard_ref,
        "m05_ref": m05_ref,
        "m08_ref": m08_ref,
        "m06_count": len(m06_bound),
        "m06_f5_unsaved_count": len(m06_f5_unsaved_roots),
        "m06_f5_reason": m06_f5_reason,
        "m06_usable_track_counts": {
            str(k): v for k, v in sorted(m06_usable_track_counts.items())
        },
        "m07_count": len(m07_bound),
        "research_claims_enabled": claims_provenance["enabled"],
        "research_claims_manifest_sha256": claims_provenance["manifest_sha256"],
        "research_claims_asset_count": claims_provenance["asset_count"],
        "research_claims_window_matched_asset_count": claims_provenance["window_matched_asset_count"],
        "research_claims_authority_kind": claims_provenance["authority_kind"],
        "theme_fund_snapshot_artifact": theme_fund_name,
        "theme_fund_snapshot_sha256": theme_fund_sha,
        "theme_fund_scope": THEME_FUND_SCOPE_ID,
        "theme_fund_ranking_universe": THEME_FUND_RANKING_UNIVERSE_ID,
        "theme_fund_subject_count": theme_fund_doc["summary"]["subject_count"],
        "theme_fund_official_l1_subject_count": theme_fund_doc["summary"]["official_l1_catalog_subject_count"],
        "formal_db_status": SideEffectFailureKind.OK.value,
        "timings_seconds": round(time.monotonic() - started, 3),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="AlphaPilot 按交易日供数与钉版 manifest 生成器（写隔离库，零正式库写）"
    )
    parser.add_argument("--trade-date", required=True, help="交易日 YYYY-MM-DD")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--correlation-id")
    parser.add_argument("--dbname", help="可选：隔离库名（必须 alphapilot_cmd_iso_*）")
    parser.add_argument("--schema", help="可选：schema 名（默认 recap_{YYYYMMDD}_internal）")
    parser.add_argument("--purpose", help="可选：purpose（默认 AP_RECAP_{YYYYMMDD}_INTERNAL）")
    parser.add_argument(
        "--claims-dir",
        type=Path,
        default=None,
        help="可选：预固定 SHA 的研究态韭研 claims 目录（含 manifest.json）；未给时如实 NOT_ENABLED",
    )
    args = parser.parse_args(argv)
    result = run_daily_supply(
        trade_date=date.fromisoformat(args.trade_date),
        output_dir=args.output_dir,
        run_id=args.run_id,
        correlation_id=args.correlation_id,
        dbname=args.dbname,
        schema=args.schema,
        purpose=args.purpose,
        claims_dir=args.claims_dir,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
