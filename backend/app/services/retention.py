"""合同履约与收尾结算的公共记账规则。

保留款不按整份合同笼统结案，而是逐条分项履约、逐条验收、逐张尾款放行凭单
放行、逐笔付款入账。这里集中保存跨模块共用的金额和状态判断，合同与善后
收尾服务都调用同一套规则，避免两边各算各的余额。
"""
from __future__ import annotations

from typing import Any, Iterable

# 分项履约状态只允许沿这条链路前进，补验是重新打开已验收分项的受控例外。
ITEM_STATUS_FLOW = ["未验收", "待验收", "验收通过", "已结算"]
ITEM_TERMINAL = "已结算"
ITEM_ACCEPTED = "验收通过"
ITEM_REJECTED = "验收退回"

# 尾款放行凭单状态：拟定 -> 待支付 -> 支付中 -> 已放行 / 支付失败。
RELEASE_STATUS_FLOW = ["拟定", "待支付", "支付中", "已放行", "支付失败"]
RELEASE_DRAFT = "拟定"
RELEASE_PENDING = "待支付"
RELEASE_PAYING = "支付中"
RELEASE_RELEASED = "已放行"
RELEASE_FAILED = "支付失败"

# 付款记录状态。
PAYMENT_STATUS_FLOW = ["待入账", "已到账", "部分到账", "支付失败"]
PAYMENT_PENDING = "待入账"
PAYMENT_RECEIVED = "已到账"
PAYMENT_PARTIAL = "部分到账"
PAYMENT_FAILED = "支付失败"

CENT = 0.01


def money(value: Any) -> float:
    """把界面或接口传入的金额规整到分，避免浮点尾差影响余额判断。"""
    if value in (None, ""):
        return 0.0
    try:
        return round(float(value), 2)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"金额「{value}」不是有效数字") from exc


def same_amount(left: Any, right: Any) -> bool:
    return abs(money(left) - money(right)) < CENT / 2


def accepted_total(items: Iterable[dict[str, Any]]) -> float:
    """可放行金额：只累计验收通过且已签收的分项。"""
    total = 0.0
    for item in items:
        if item.get("验收状态") != ITEM_ACCEPTED:
            continue
        if not str(item.get("签收凭据") or "").strip():
            continue
        total += money(item.get("分项金额"))
    return round(total, 2)


def settled_total(items: Iterable[dict[str, Any]]) -> float:
    """已结算金额：历史结算按当时保存的验收资料和金额计算，不随补验改写。"""
    total = 0.0
    for item in items:
        if item.get("验收状态") != ITEM_TERMINAL:
            continue
        total += money(item.get("结算金额", item.get("分项金额")))
    return round(total, 2)


def unpaid_item(item: dict[str, Any]) -> bool:
    """该分项是否还有未付部分可供下一次办理。"""
    return money(item.get("未付金额")) > 0


def allocate_payment(
    items: list[dict[str, Any]],
    amount: Any,
    allowed: set[str] | None = None,
    limits: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """把一笔到账金额按分项顺序分配到仍验收通过、尚未付清的分项。

    `allowed` 限定本次凭单放行的分项范围；`limits` 限定每个分项本次可扣的上限
    （扣除其他在途凭单的预留），避免同一笔余额被两张凭单重复使用。
    返回实际入账明细；金额不会跨到验收未通过的分项，也不会超过分项未付余额。
    """
    remaining = money(amount)
    allocations: list[dict[str, Any]] = []
    for item in items:
        if remaining <= 0:
            break
        item_no = str(item.get("分项编号"))
        if allowed is not None and item_no not in allowed:
            continue
        if item.get("验收状态") != ITEM_ACCEPTED:
            continue
        if not str(item.get("签收凭据") or "").strip():
            continue
        outstanding = money(item.get("未付金额"))
        if limits is not None:
            outstanding = min(outstanding, money(limits.get(item_no, 0)))
        if outstanding <= 0:
            continue
        applied = round(min(outstanding, remaining), 2)
        allocations.append(
            {
                "分项编号": item.get("分项编号"),
                "分项名称": item.get("分项名称"),
                "入账金额": applied,
            }
        )
        remaining = round(remaining - applied, 2)
    return allocations


def apply_allocations(items: list[dict[str, Any]], allocations: Iterable[dict[str, Any]]) -> float:
    """把入账明细写回分项：累加已付金额，重算未付余额，返回入账合计。"""
    by_number = {item.get("分项编号"): item for item in items}
    total = 0.0
    for allocation in allocations:
        item = by_number.get(allocation.get("分项编号"))
        if item is None:
            continue
        applied = money(allocation.get("入账金额"))
        item["已付金额"] = round(money(item.get("已付金额")) + applied, 2)
        item["未付金额"] = round(
            max(money(item.get("分项金额")) - money(item.get("已付金额")), 0), 2
        )
        total = round(total + applied, 2)
    return total


def payment_state(amount_due: Any, amount_received: Any) -> str:
    due = money(amount_due)
    received = money(amount_received)
    if received <= 0:
        return PAYMENT_FAILED
    if received + CENT / 2 >= due:
        return PAYMENT_RECEIVED
    return PAYMENT_PARTIAL


def item_balance(items: Iterable[dict[str, Any]]) -> dict[str, float]:
    """按合同汇总分项金额、已付和未付，供结案页面查清余额。"""
    items = list(items)
    total = round(sum(money(item.get("分项金额")) for item in items), 2)
    paid = round(sum(money(item.get("已付金额")) for item in items), 2)
    return {
        "分项总额": total,
        "已付金额": paid,
        "未付金额": round(max(total - paid, 0), 2),
    }
