"""合同管理领域服务：签署合同之外，承载保留款结案和合同级余额查询。"""
from __future__ import annotations

from typing import Any

from app.services import retention_store
from app.services.base import BaseModuleService
from app.services.retention import money


class ContractService(BaseModuleService):
    MODULE = "contract"
    ENTITY = "服务合同"
    OPERATION_TERM = "签署合同"
    ACTION_HOLD = None
    LIST_FIELDS = ["签约方", "服务内容", "合同金额", "签署日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["签约方", "服务内容", "合同金额"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回", "已结案"]
    ACTION_RULES = {
        "签署合同": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "保留款结案": "已结案",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action != "保留款结案":
            return super()._run_action(entry_id, action, values)

        contract_no = str(entry_id)
        balance = retention_store.contract_balance(contract_no)
        items = balance["分项"]
        if not items:
            return None, "合同尚无履约分项，不能办理保留款结案"
        pending = [
            f"{item['分项编号']} {item['验收状态']}"
            for item in items
            if item.get("验收状态") != "已结算"
        ]
        if pending:
            return None, f"仍有分项未验收结算：{'、'.join(pending)}"
        if money(balance["未付金额"]) > 0:
            return None, f"仍有未付余额 {balance['未付金额']:.2f}，不能结案"
        entry["status"] = "已结案"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["保留款结案金额"] = balance["已结算金额"]
        entry["保留款已付金额"] = balance["已付金额"]
        entry["保留款余额"] = balance["未付金额"]
        return entry, (
            f"合同 {entry_id} 保留款已结案，结算 {balance['已结算金额']:.2f}，"
            f"已付 {balance['已付金额']:.2f}，余额 {balance['未付金额']:.2f}"
        )

    def balance(self, entry_id: int) -> dict[str, Any] | None:
        if self.get_entry(entry_id) is None:
            return None
        return retention_store.contract_balance(str(entry_id))
