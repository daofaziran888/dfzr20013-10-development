"""善后收尾领域服务：按分项办理尾款放行、付款请求、到账入账和剩余分项。"""
from __future__ import annotations

from typing import Any

from app.services import retention_store
from app.services.base import BaseModuleService
from app.services.retention import money
from app.store import store


class PostWeddingService(BaseModuleService):
    MODULE = "post_wedding"
    ENTITY = "收尾记录"
    OPERATION_TERM = "完成结算"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "归还事项", "结算金额", "完成日期", "确认人员", "合同编号", "登记编号",
        "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["归还事项", "结算金额", "完成日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回", "已结案"]
    ACTION_RULES = {
        "完成结算": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "办理尾款": "已确认",
        "剩余分项": "已确认",
        "结案": "已结案",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]
    SETTLEMENT_ACTIONS = ("办理尾款", "剩余分项", "结案", "完成结算")
    COLLABORATORS = (
        "contract",
        retention_store.ITEM,
        retention_store.RELEASE,
        retention_store.PAYMENT,
        retention_store.AUDIT,
    )
    CROSS_ACTIONS = SETTLEMENT_ACTIONS

    def _contract_no(self, entry: dict[str, Any]) -> str:
        return str(entry.get("合同编号") or entry.get("id") or "").strip()

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        row = self.get_entry(entry_id)
        if row is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action not in self.SETTLEMENT_ACTIONS:
            return super()._run_action(entry_id, action, values)

        contract_no = self._contract_no(row)
        if not contract_no:
            return None, "收尾记录未关联合同，无法办理尾款"
        # 收尾记录与合同履约分项、放行凭单、付款记录已在同一个事务里
        # （见 cross_action），这里直接办理，不会出现“只改了一半”的状态。
        return self._settle(row, action, values, contract_no)

    def _settle(
        self,
        entry: dict[str, Any],
        action: str,
        values: dict[str, Any],
        contract_no: str,
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "办理尾款":
            release, message = retention_store.prepare_release(contract_no, values)
            if release is None:
                return None, message
            entry["本次放行凭单"] = release["放行凭单号"]
            entry["本次放行金额"] = release["本次放行金额"]
            entry["status"] = "已确认"
            entry["pending"] = False
            entry["abnormal"] = False
            return entry, message

        if action == "剩余分项":
            detail = retention_store.settlement_detail(contract_no)
            outstanding = detail["未付分项"]
            if not outstanding:
                return entry, "该合同没有未付清的分项"
            summary = "、".join(
                f"{item['分项编号']} {item['分项名称']} {item['未付金额']:.2f}"
                for item in outstanding
            )
            return entry, f"剩余分项：{summary}"

        if action == "结案":
            balance = retention_store.contract_balance(contract_no)
            if balance["未付金额"] > 0:
                return None, f"仍有未付余额 {balance['未付金额']:.2f}，不能结案"
            unfinished = [
                item for item in balance["分项"]
                if item.get("验收状态") != "已结算"
            ]
            if unfinished:
                return None, (
                    "仍有分项未结算："
                    + "、".join(
                        f"{item['分项编号']} {item['验收状态']}" for item in unfinished
                    )
                )
            entry["status"] = "已结案"
            entry["pending"] = False
            entry["abnormal"] = False
            entry["结算金额"] = balance["已结算金额"]
            entry["保留款余额"] = balance["未付金额"]
            return entry, (
                f"合同 {contract_no} 尾款结清，结算 {balance['已结算金额']:.2f}，"
                f"已付 {balance['已付金额']:.2f}，余额 0.00"
            )

        # 完成结算：付款请求关联本次尾款放行凭单，入账记录列出实际支付分项。
        release_no = str(
            values.get("放行凭单号") or entry.get("本次放行凭单") or ""
        ).strip()
        if not release_no:
            return None, "完成结算前必须先办理尾款，生成本次尾款放行凭单"
        request: dict[str, Any] = {
            "放行凭单号": release_no,
            "备注": str(values.get("备注") or ""),
        }
        amount = values.get("本次支付金额", values.get("结算金额"))
        if amount not in (None, ""):
            request["本次支付金额"] = amount
        payment, message = retention_store.request_payment(contract_no, request)
        if payment is None:
            # 同一放行凭单已有在途付款请求时沿用它，不重复生成付款单。
            payment = retention_store.pending_payment(release_no)
            if payment is None:
                return None, message

        receipt = str(values.get("回执号") or "").strip()
        if receipt:
            payment, message = retention_store.confirm_receipt(
                payment["付款单号"],
                {
                    "到账金额": values.get("到账金额", payment["本次支付金额"]),
                    "回执号": receipt,
                },
            )
            if payment is None:
                return None, message

        detail = retention_store.settlement_detail(contract_no, release_no)
        paid_lines = [
            f"{line['分项编号']} {line['分项名称']} {line['入账金额']:.2f}"
            for line in detail["本次入账明细"]
        ]
        remaining_lines = [
            f"{item['分项编号']} {item['分项名称']} {item['未付金额']:.2f}"
            for item in detail["未付分项"]
        ]
        entry["结算金额"] = detail["本次入账金额"] or money(entry.get("结算金额"))
        entry["付款单号"] = payment["付款单号"]
        entry["本次放行凭单"] = release_no
        entry["本次入账金额"] = detail["本次入账金额"]
        entry["status"] = "已确认"
        entry["pending"] = bool(detail["未付分项"])
        entry["abnormal"] = bool(detail["未付分项"])
        note = f"付款单 {payment['付款单号']} 关联放行凭单 {release_no}"
        if paid_lines:
            note += f"，本次入账：{'、'.join(paid_lines)}"
        else:
            note += "，本次未到账"
        if remaining_lines:
            note += f"；未确认分项留待下一次：{'、'.join(remaining_lines)}"
        else:
            note += "；全部分项已付清"
        return entry, note

    def settlement(self, entry_id: int) -> dict[str, Any] | None:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None
        return retention_store.settlement_detail(
            self._contract_no(entry), entry.get("本次放行凭单") or None
        )
