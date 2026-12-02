"""操作留痕领域服务：记录验收、补验、放行和付款认定的前后变化。"""
from __future__ import annotations

from typing import Any

from app.services import retention_store
from app.services.base import BaseModuleService


class RetentionAuditService(BaseModuleService):
    MODULE = "retention_audit"
    ENTITY = "操作留痕"
    OPERATION_TERM = "记录留痕"
    LIST_FIELDS = retention_store.AUDIT_FIELDS
    REQUIRED_FIELDS = ["合同编号", "操作", "对象"]
    STATUS_ORDER = ["已记录"]
    ACTION_RULES = {}

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows, total = retention_store.list_audit(
            contract_no=(filters or {}).get("合同编号"), page=page, size=size
        )
        return rows, total
