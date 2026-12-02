"""付款入账记录领域服务：付款请求关联放行凭单，入账按实际到账分项扣押。"""
from __future__ import annotations

from typing import Any

from app.services import retention_store
from app.services.base import BaseModuleService


class RetentionPaymentService(BaseModuleService):
    MODULE = "retention_payment"
    ENTITY = "付款入账记录"
    OPERATION_TERM = "发起付款请求"
    LIST_FIELDS = retention_store.PAYMENT_FIELDS
    REQUIRED_FIELDS = ["合同编号", "放行凭单号"]
    STATUS_ORDER = ["待入账", "已到账", "部分到账", "支付失败"]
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
        return retention_store.list_payments(
            contract_no=(filters or {}).get("合同编号"), status=status, page=page, size=size
        )

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return retention_store.store.find(self.MODULE, entry_id)

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        contract_no = str(values.get("合同编号") or "").strip()
        release_no = str(values.get("放行凭单号") or "").strip()
        if not contract_no:
            return None, ["合同编号"]
        if not release_no:
            return None, ["放行凭单号"]
        payment, message = retention_store.request_payment(contract_no, values)
        if payment is None:
            return None, [message]
        return payment, []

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
        if action in ("确认到账", "登记到账"):
            return retention_store.confirm_receipt(str(entry.get("付款单号")), values)
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
