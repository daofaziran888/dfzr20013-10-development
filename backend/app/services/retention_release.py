"""尾款放行凭单领域服务：按验收通过分项生成凭单，关联付款请求。"""
from __future__ import annotations

from typing import Any

from app.services import retention_store
from app.services.base import BaseModuleService


class RetentionReleaseService(BaseModuleService):
    MODULE = "retention_release"
    ENTITY = "尾款放行凭单"
    OPERATION_TERM = "生成放行凭单"
    LIST_FIELDS = retention_store.RELEASE_FIELDS
    REQUIRED_FIELDS = ["合同编号"]
    STATUS_ORDER = ["拟定", "待支付", "支付中", "已放行", "支付失败"]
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
        return retention_store.list_releases(
            contract_no=(filters or {}).get("合同编号"), status=status, page=page, size=size
        )

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return retention_store.store.find(self.MODULE, entry_id)

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        contract_no = str(values.get("合同编号") or "").strip()
        if not contract_no:
            return None, ["合同编号"]
        release, message = retention_store.prepare_release(contract_no, values)
        if release is None:
            return None, [message]
        return release, []
