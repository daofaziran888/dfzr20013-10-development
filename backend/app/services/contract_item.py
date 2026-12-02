"""合同履约分项领域服务：一个分项一次验收认定，可补验，可查余额。"""
from __future__ import annotations

from typing import Any

from app.services import retention_store
from app.services.base import BaseModuleService


class ContractItemService(BaseModuleService):
    MODULE = "contract_item"
    ENTITY = "履约分项"
    OPERATION_TERM = "登记分项"
    LIST_FIELDS = retention_store.ITEM_FIELDS
    REQUIRED_FIELDS = ["合同编号", "分项名称", "分项金额"]
    STATUS_ORDER = ["未验收", "待验收", "验收通过", "验收退回", "已结算"]
    ACTION_RULES = {}
    NEGATIVE_ACTIONS = []

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = list(retention_store.store.rows(self.MODULE))
        contract_no = (filters or {}).get("合同编号")
        accepted = (filters or {}).get("验收状态") or status
        if contract_no:
            rows = [row for row in rows if contract_no in str(row.get("合同编号", ""))]
        if accepted:
            rows = [row for row in rows if row.get("验收状态") == accepted]
        if keyword:
            rows = [
                row for row in rows
                if keyword.casefold() in str(row.get("分项名称", "")).casefold()
            ]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        contract_no = str(values.get("合同编号") or "").strip()
        if not contract_no:
            return None, ["合同编号"]
        if not str(values.get("分项名称") or "").strip():
            return None, ["分项名称"]
        if values.get("分项金额") in (None, ""):
            return None, ["分项金额"]
        item, message = retention_store.create_item(contract_no, values)
        if item is None:
            return None, [message]
        return item, []

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        item_no = str(entry.get("分项编号"))
        if action == "验收通过":
            return retention_store.accept_item(item_no, values)
        if action == "补验认定":
            return retention_store.accept_item(item_no, values, recheck=True)
        if action == "验收退回":
            return retention_store.reject_item(item_no, values)
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    def domain_snapshot(self) -> dict[str, Any]:
        rows = retention_store.store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("验收状态") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": "履约分项验收记录",
            "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }
