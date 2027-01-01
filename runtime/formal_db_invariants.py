"""Formal database side-effect invariants (12-28 narrow first-order baseline).

Reads the formal PostgreSQL database (``alphapilot_m12``) strictly inside a
``SET TRANSACTION READ ONLY`` transaction — zero DDL, zero writes, zero WR
writes — and distinguishes two distinct failure modes:

- ``BASELINE_STALE`` (口径过期): ``before == after`` (the current run caused
  zero mutation), but ``before`` already differs from the registered 2026-12-28
  narrow first-order formal baseline (47 ``cmd_core`` tables, 94 ``cmd_core``
  RLS policies, 17 ``u_cmd_formal_*`` login roles, ``public.m12_assets=0``,
  ``public.m12_audit_records=0``, ``public.m12_formal_history_snapshots=6``).
- ``REAL_SIDE_EFFECT`` (真副作用): ``before != after`` on any formal DB count
  or snapshot set, or unexpected asset/snapshot/WR mutation in the target run
  schema during execution.
- ``BOTH_STALE_AND_SIDE_EFFECT``: both pre-existing baseline drift and a real
  mutation during the run occurred.

Credentials are referenced solely via ``PGPASSFILE``; no password is read,
printed or embedded.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum
import os
from typing import Any, Mapping

from engines.support_engine.rs05_stage5b_seed import SEED_SPECS
from runtime.e2e_stage1 import M12_CONNECT_PARAMS
from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE

FORMAL_DBNAME = "alphapilot_m12"
FORMAL_BASELINE_TAG = "2026-12-28-narrow-first-order-pr32"
FORMAL_CMD_CORE_SCHEMA = "cmd_core"
FORMAL_CMD_CORE_TABLE_COUNT = 47
FORMAL_CMD_CORE_POLICY_COUNT = 94
FORMAL_LOGIN_ROLE_PREFIX = "u_cmd_formal_"
FORMAL_LOGIN_ROLE_COUNT = 17
FORMAL_PUBLIC_ASSETS_COUNT = 0
FORMAL_PUBLIC_AUDIT_COUNT = 0
FORMAL_PUBLIC_SNAPSHOT_COUNT = 6
FORMAL_PUBLIC_SNAPSHOT_KEYS: tuple[tuple[str, str], ...] = tuple(
    sorted((domain, spec.version) for domain, spec in SEED_SPECS.items())
)


class SideEffectFailureKind(str, Enum):
    OK = "OK"
    BASELINE_STALE = "BASELINE_STALE"
    REAL_SIDE_EFFECT = "REAL_SIDE_EFFECT"
    BOTH_STALE_AND_SIDE_EFFECT = "BOTH_STALE_AND_SIDE_EFFECT"


@dataclass(frozen=True)
class FormalDbBaseline:
    baseline_tag: str = FORMAL_BASELINE_TAG
    dbname: str = FORMAL_DBNAME
    cmd_core_tables: int = FORMAL_CMD_CORE_TABLE_COUNT
    cmd_core_policies: int = FORMAL_CMD_CORE_POLICY_COUNT
    formal_login_roles: int = FORMAL_LOGIN_ROLE_COUNT
    public_m12_assets: int = FORMAL_PUBLIC_ASSETS_COUNT
    public_m12_audit_records: int = FORMAL_PUBLIC_AUDIT_COUNT
    public_m12_formal_history_snapshots: int = FORMAL_PUBLIC_SNAPSHOT_COUNT
    public_snapshot_keys: tuple[tuple[str, str], ...] = FORMAL_PUBLIC_SNAPSHOT_KEYS


FORMAL_DB_BASELINE_20261228 = FormalDbBaseline()


@dataclass(frozen=True)
class SideEffectVerdict:
    kind: SideEffectFailureKind
    baseline_tag: str
    stale_diffs: tuple[str, ...]
    side_effect_diffs: tuple[str, ...]
    asset_delta: int
    audit_delta: int
    wr_asset_delta: int | None
    formal_before: Mapping[str, Any] | None
    formal_after: Mapping[str, Any] | None


def read_formal_db_state(
    *,
    connect_params: Mapping[str, Any] = M12_CONNECT_PARAMS,
    pgpassfile: str | None = DEFAULT_PGPASSFILE,
) -> dict[str, Any]:
    """Read-only snapshot of formal DB ``alphapilot_m12`` invariants."""
    dbname = connect_params.get("dbname")
    if dbname != FORMAL_DBNAME:
        raise ValueError(
            f"formal DB invariant check must target {FORMAL_DBNAME!r}, "
            f"got {dbname!r}"
        )
    import psycopg2

    if pgpassfile and not os.environ.get("PGPASSFILE"):
        os.environ["PGPASSFILE"] = pgpassfile
    conn = psycopg2.connect(
        options="-c statement_timeout=30000 -c default_transaction_read_only=on -c timezone=UTC",
        **connect_params,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SELECT current_database()")
            actual_db = str(cur.fetchone()[0])
            if actual_db != FORMAL_DBNAME:
                raise RuntimeError(
                    f"formal DB mismatch: expected {FORMAL_DBNAME!r}, got {actual_db!r}"
                )
            cur.execute("SHOW transaction_read_only")
            if str(cur.fetchone()[0]).strip().lower() != "on":
                raise RuntimeError("formal DB invariant check requires READ ONLY transaction")

            cur.execute(
                "SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema = %s AND table_type = 'BASE TABLE'",
                (FORMAL_CMD_CORE_SCHEMA,),
            )
            cmd_core_tables = int(cur.fetchone()[0])

            cur.execute(
                "SELECT count(*) FROM pg_policies WHERE schemaname = %s",
                (FORMAL_CMD_CORE_SCHEMA,),
            )
            cmd_core_policies = int(cur.fetchone()[0])

            cur.execute(
                "SELECT rolname FROM pg_roles "
                "WHERE rolcanlogin = true AND rolname LIKE %s "
                "ORDER BY rolname",
                (f"{FORMAL_LOGIN_ROLE_PREFIX}%",),
            )
            formal_login_role_names = [str(r[0]) for r in cur.fetchall()]

            public_tables = (
                "m12_assets",
                "m12_audit_records",
                "m12_formal_history_snapshots",
            )
            cur.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_name = ANY(%s)",
                (list(public_tables),),
            )
            present = {str(r[0]) for r in cur.fetchall()}
            public_counts: dict[str, int | None] = {}
            for table in public_tables:
                if table not in present:
                    public_counts[table] = None
                else:
                    cur.execute(f'SELECT count(*) FROM "public"."{table}"')
                    public_counts[table] = int(cur.fetchone()[0])

            snapshot_keys: list[list[str]] = []
            if "m12_formal_history_snapshots" in present:
                cur.execute(
                    'SELECT snapshot_domain, snapshot_version '
                    'FROM "public"."m12_formal_history_snapshots" '
                    "ORDER BY snapshot_domain, snapshot_version"
                )
                snapshot_keys = [[str(r[0]), str(r[1])] for r in cur.fetchall()]
    finally:
        conn.rollback()
        conn.close()

    return {
        "dbname": actual_db,
        "cmd_core_tables": cmd_core_tables,
        "cmd_core_policies": cmd_core_policies,
        "formal_login_roles": len(formal_login_role_names),
        "formal_login_role_names": formal_login_role_names,
        "public_m12_assets": public_counts["m12_assets"],
        "public_m12_audit_records": public_counts["m12_audit_records"],
        "public_m12_formal_history_snapshots": public_counts["m12_formal_history_snapshots"],
        "public_snapshot_keys": snapshot_keys,
    }


def read_wr_asset_count(repository: Any) -> int:
    """Read-only count of M13_REPORT_DRAFT WR assets in repository's own schema."""
    assets = repository.list_assets(
        producer_module="M13",
        date_from=date(2000, 1, 1),
        date_to=date(2099, 12, 31),
    )
    return sum(1 for a in assets if a.get("artifact_kind") == "M13_REPORT_DRAFT")


def _compare_formal_to_baseline(
    state: Mapping[str, Any], baseline: FormalDbBaseline
) -> list[str]:
    diffs: list[str] = []
    scalar_checks = (
        ("dbname", baseline.dbname),
        ("cmd_core_tables", baseline.cmd_core_tables),
        ("cmd_core_policies", baseline.cmd_core_policies),
        ("formal_login_roles", baseline.formal_login_roles),
        ("public_m12_assets", baseline.public_m12_assets),
        ("public_m12_audit_records", baseline.public_m12_audit_records),
        ("public_m12_formal_history_snapshots", baseline.public_m12_formal_history_snapshots),
    )
    for key, expected in scalar_checks:
        actual = state.get(key)
        if actual != expected:
            diffs.append(
                f"formal.{key}: observed={actual!r} != baseline({baseline.baseline_tag})={expected!r}"
            )
    if "public_snapshot_keys" in state:
        actual_keys = tuple(sorted((str(k[0]), str(k[1])) for k in (state.get("public_snapshot_keys") or ())))
        if actual_keys != baseline.public_snapshot_keys:
            diffs.append(
                f"formal.public_snapshot_keys: observed={list(actual_keys)!r} "
                f"!= baseline={list(baseline.public_snapshot_keys)!r}"
            )
    return diffs


def _compare_formal_before_after(
    before: Mapping[str, Any], after: Mapping[str, Any]
) -> list[str]:
    diffs: list[str] = []
    for key in (
        "dbname",
        "cmd_core_tables",
        "cmd_core_policies",
        "formal_login_roles",
        "formal_login_role_names",
        "public_m12_assets",
        "public_m12_audit_records",
        "public_m12_formal_history_snapshots",
        "public_snapshot_keys",
    ):
        if key in before or key in after:
            if before.get(key) != after.get(key):
                diffs.append(
                    f"formal.{key} mutated during run: before={before.get(key)!r} -> after={after.get(key)!r}"
                )
    return diffs


def evaluate_side_effects(
    before: Mapping[str, Any],
    after: Mapping[str, Any],
    *,
    schema: str,
    expected_new_assets: int,
    forbid_wr_writes: bool = False,
    baseline: FormalDbBaseline = FORMAL_DB_BASELINE_20261228,
) -> SideEffectVerdict:
    """Evaluate formal & own-schema side effects, distinguishing stale baseline from real mutation."""
    stale_diffs: list[str] = []
    side_effect_diffs: list[str] = []

    formal_before = before.get("formal_db")
    formal_after = after.get("formal_db")
    if formal_before is not None or formal_after is not None:
        if not isinstance(formal_before, Mapping) or not isinstance(formal_after, Mapping):
            side_effect_diffs.append("formal_db snapshot missing on one side of comparison")
        else:
            stale_diffs.extend(_compare_formal_to_baseline(formal_before, baseline))
            side_effect_diffs.extend(_compare_formal_before_after(formal_before, formal_after))
    else:
        # Legacy lightweight snapshot without formal_db (e.g. unit-test fixtures).
        pub_b = before["row_counts"]["public"]
        pub_a = after["row_counts"]["public"]
        if pub_b != pub_a:
            side_effect_diffs.append(
                f"public row counts mutated during run: before={pub_b!r} -> after={pub_a!r}"
            )
        for table in ("m12_assets", "m12_audit_records"):
            if pub_b.get(table) != 0:
                stale_diffs.append(
                    f"public.{table} pre-existing={pub_b.get(table)!r} != expected 0"
                )
        snap_b = pub_b.get("m12_formal_history_snapshots")
        if snap_b not in (0, baseline.public_m12_formal_history_snapshots):
            stale_diffs.append(
                f"public.m12_formal_history_snapshots pre-existing={snap_b!r} "
                f"not in (0, {baseline.public_m12_formal_history_snapshots})"
            )

    own_b = before["row_counts"][schema]
    own_a = after["row_counts"][schema]
    asset_delta = int(own_a["m12_assets"]) - int(own_b["m12_assets"])
    audit_delta = int(own_a["m12_audit_records"]) - int(own_b["m12_audit_records"])
    if asset_delta != expected_new_assets:
        side_effect_diffs.append(
            f"{schema}.m12_assets delta={asset_delta} != expected={expected_new_assets}"
        )
    if own_b["m12_formal_history_snapshots"] != own_a["m12_formal_history_snapshots"]:
        side_effect_diffs.append(
            f"{schema}.m12_formal_history_snapshots mutated: "
            f"{own_b['m12_formal_history_snapshots']} -> {own_a['m12_formal_history_snapshots']}"
        )

    wr_delta: int | None = None
    if "wr_asset_count" in before and "wr_asset_count" in after:
        wr_delta = int(after["wr_asset_count"]) - int(before["wr_asset_count"])
        if forbid_wr_writes and wr_delta != 0:
            side_effect_diffs.append(
                f"{schema} WR M13_REPORT_DRAFT mutated under forbid_wr_writes: delta={wr_delta}"
            )

    if stale_diffs and side_effect_diffs:
        kind = SideEffectFailureKind.BOTH_STALE_AND_SIDE_EFFECT
    elif side_effect_diffs:
        kind = SideEffectFailureKind.REAL_SIDE_EFFECT
    elif stale_diffs:
        kind = SideEffectFailureKind.BASELINE_STALE
    else:
        kind = SideEffectFailureKind.OK

    return SideEffectVerdict(
        kind=kind,
        baseline_tag=baseline.baseline_tag,
        stale_diffs=tuple(stale_diffs),
        side_effect_diffs=tuple(side_effect_diffs),
        asset_delta=asset_delta,
        audit_delta=audit_delta,
        wr_asset_delta=wr_delta,
        formal_before=formal_before if isinstance(formal_before, Mapping) else None,
        formal_after=formal_after if isinstance(formal_after, Mapping) else None,
    )
