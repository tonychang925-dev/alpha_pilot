"""M02 阶段2个股日线硬锚组装与摘要（纯函数）。

输入只认 M01 ``read_equity_daily`` 的真实 ``ReadResult``：缺行、多行、
行身份不符、读质量非 OK/PARTIAL、必填 OHLC/pre_close/pct_chg 缺失
（源零值已由 M01 适配器转 None+诊断）一律 fail-closed 返诊断、不造
资产。不查库、不保存 M12、不硬编码任何锚期望值。
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass, replace
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
import hashlib
import json
from typing import Any

from core.contracts.m01 import Diagnostic, ReadResult
from core.contracts.m02 import (
    DEFAULT_RULE_VERSION,
    M02_EQUITY_ANCHOR_ARTIFACT_KIND,
    M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION,
    M02_EQUITY_ANCHOR_RULE_VERSION,
    EquityDailyAnchorSnapshot,
    PublishEligibility,
)
from core.contracts.m05 import ArtifactStatus
from source_adapters.market.m01_postgres import EquityDailyRow


def _jsonable(value: Any) -> Any:
    """确定性序列化：Decimal 保原精度字面，其余拒识（同 M06 研究摘要口径）。"""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("non-finite Decimal in equity anchor digest preimage")
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("naive datetime in equity anchor digest preimage")
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _jsonable(getattr(value, f.name)) for f in fields(value)}
    raise ValueError(
        f"unsupported type in equity anchor digest preimage: {type(value).__name__}")


def build_equity_anchor_digest_preimage(
    product: EquityDailyAnchorSnapshot,
) -> dict[str, Any]:
    """除 content_digest 与外层 publish_eligibility 外的全部业务字段；
    自然键不入前镜像（自然键含全长 digest，防循环定义）。"""
    return {
        f.name: _jsonable(getattr(product, f.name))
        for f in fields(product)
        if f.name not in ("content_digest", "publish_eligibility")
    }


def compute_equity_anchor_content_digest(product: EquityDailyAnchorSnapshot) -> str:
    return hashlib.sha256(json.dumps(
        build_equity_anchor_digest_preimage(product), ensure_ascii=False,
        sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")).hexdigest()


def derive_equity_anchor_natural_version_key(
    product: EquityDailyAnchorSnapshot, *, verified_digest: str,
) -> str:
    """m02-equity-anchor-{yyyymmdd}-{stock_id}-{content_digest全长}。
    verified_digest 必须来自真实重算，禁拿请求自报摘要派生自证。"""
    return (f"m02-equity-anchor-{product.trade_date:%Y%m%d}-"
            f"{product.stock_id}-{verified_digest}")


def assemble_equity_daily_anchor(
    result: ReadResult[EquityDailyRow], *, stock_id: str, trade_date: date,
    cutoff_at: datetime,
) -> tuple[EquityDailyAnchorSnapshot | None, tuple[Diagnostic, ...]]:
    """真读结果 -> 硬锚资产；任一不符返 (None, 诊断)，绝不补值造资产。"""
    key = (stock_id, trade_date)
    if result.read_semantics != "CURRENT_READ" or result.quality not in ("OK", "PARTIAL"):
        return None, (*result.diagnostics, Diagnostic(
            "M02_EQUITY_ANCHOR_READ_BLOCKED",
            f"read_equity_daily quality={result.quality!r} "
            f"read_semantics={result.read_semantics!r}; no anchor asset",
            key=key))
    if len(result.rows) != 1:
        return None, (*result.diagnostics, Diagnostic(
            "M02_EQUITY_ANCHOR_ROW_COUNT",
            f"expected exactly 1 equity daily row, got {len(result.rows)}",
            key=key))
    row = result.rows[0]
    if type(row) is not EquityDailyRow or row.stock_id != stock_id \
            or row.trade_date != trade_date:
        return None, (*result.diagnostics, Diagnostic(
            "M02_EQUITY_ANCHOR_ROW_IDENTITY",
            f"row identity {row.stock_id!r}@{row.trade_date} != requested",
            key=key))
    missing = [f for f in ("open", "high", "low", "close", "pre_close", "pct_chg")
               if getattr(row, f) is None]
    if missing:
        return None, (*result.diagnostics, Diagnostic(
            "M02_EQUITY_ANCHOR_FIELD_MISSING",
            f"required equity daily fields missing (source zero is None): {missing}",
            key=key))
    try:
        product = EquityDailyAnchorSnapshot(
            artifact_kind=M02_EQUITY_ANCHOR_ARTIFACT_KIND,
            trade_date=trade_date, cutoff_at=cutoff_at, stock_id=row.stock_id,
            stock_name=row.name, open=row.open, high=row.high, low=row.low,
            close=row.close, pre_close=row.pre_close, pct_chg=row.pct_chg,
            volume_shou=row.volume_shou, amount_yuan=row.amount_yuan,
            source=row.source, read_source=result.source,
            read_quality=result.quality, read_semantics=result.read_semantics,
            source_created_at=row.created_at, source_updated_at=row.updated_at,
            contract_version=DEFAULT_RULE_VERSION,
            rule_version=M02_EQUITY_ANCHOR_RULE_VERSION,
            artifact_status=(ArtifactStatus.PARTIAL if result.diagnostics
                             else ArtifactStatus.COMPLETE),
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            diagnostics=tuple(result.diagnostics), content_digest="",
            digest_schema_version=M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION)
    except ValueError as exc:
        return None, (*result.diagnostics, Diagnostic(
            "M02_EQUITY_ANCHOR_INVALID_ROW", str(exc), key=key))
    return replace(product,
                   content_digest=compute_equity_anchor_content_digest(product)), ()


__all__ = [
    "assemble_equity_daily_anchor", "build_equity_anchor_digest_preimage",
    "compute_equity_anchor_content_digest",
    "derive_equity_anchor_natural_version_key",
]
