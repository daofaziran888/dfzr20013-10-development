"""合同履约分项：合同下的验收、补验、尾款放行凭单和付款入账记录。

一份合同由若干分项组成，每个分项单独验收、单独计价、单独累计已付和未付。
尾款放行凭单只放行“验收通过且有签收凭据”的分项金额；付款请求必须关联本次
放行凭单，入账时按已到账金额逐分项扣减，失败或重复回执都不会多扣一次。
"""
from __future__ import annotations

from typing import Any

from app.services import retention
from app.services.retention import money
from app.store import store

CONTRACT = "contract"
ITEM = "contract_item"
RELEASE = "retention_release"
PAYMENT = "retention_payment"
AUDIT = "retention_audit"

ITEM_FIELDS = [
    "合同编号", "分项编号", "分项名称", "分项金额", "原分项金额", "已付金额",
    "未付金额", "验收状态", "验收资料", "签收凭据", "结算金额", "结算凭据", "备注",
]
RELEASE_FIELDS = [
    "合同编号", "放行凭单号", "本次放行金额", "已入账金额", "未入账金额",
    "关联付款单", "办理人员", "备注",
]
PAYMENT_FIELDS = [
    "合同编号", "付款单号", "放行凭单号", "本次支付金额", "已到账金额",
    "入账分项", "回执号", "办理状态", "备注",
]
AUDIT_FIELDS = ["合同编号", "操作", "对象", "原认定", "新认定"]


def _next_number(module: str, field: str, prefix: str) -> str:
    rows = store.rows(module)
    largest = 0
    for row in rows:
        value = str(row.get(field) or "")
        if value.startswith(prefix):
            try:
                largest = max(largest, int(value[len(prefix):]))
            except ValueError:
                continue
    return f"{prefix}{largest + 1:04d}"


def _next_id(module: str) -> int:
    return max((int(row.get("id", 0)) for row in store.rows(module)), default=0) + 1


def _items_of(contract_no: str, status: str | None = None) -> list[dict[str, Any]]:
    rows = [row for row in store.rows(ITEM) if str(row.get("合同编号")) == contract_no]
    if status:
        rows = [row for row in rows if row.get("验收状态") == status]
    return rows


def _release_of(release_no: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows(RELEASE) if row.get("放行凭单号") == release_no), None
    )


def _payment_of(payment_no: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows(PAYMENT) if row.get("付款单号") == payment_no), None
    )


def _audit(
    contract_no: str,
    action: str,
    subject: str,
    before: str,
    after: str,
    amount: float | None = None,
) -> None:
    """冲突和变更留痕：后一次认定不覆盖前一次，只追加一条可追溯记录。"""
    store.rows(AUDIT).append(
        {
            "id": _next_id(AUDIT),
            "status": after,
            "pending": False,
            "abnormal": action in ("验收退回", "补验冲突", "支付失败"),
            "合同编号": contract_no,
            "操作": action,
            "对象": subject,
            "原认定": before,
            "新认定": after,
            "金额": money(amount) if amount is not None else 0.0,
        }
    )


def _release_lines(
    items: list[dict[str, Any]],
    reserved: dict[str, float] | None = None,
) -> list[dict[str, Any]]:
    """凭单放行分项快照：每条记录本次实际放行的金额（已扣其他在途凭单预留）。"""
    reserved = reserved or {}
    lines = []
    for item in items:
        item_no = str(item.get("分项编号"))
        effective = round(
            money(item.get("未付金额")) - reserved.get(item_no, 0.0), 2
        )
        if effective <= 0:
            continue
        lines.append(
            {
                "分项编号": item.get("分项编号"),
                "分项名称": item.get("分项名称"),
                "分项金额": money(item.get("分项金额")),
                "原分项金额": money(item.get("原分项金额") or item.get("分项金额")),
                "未付金额": effective,
                "放行金额": effective,
                "验收状态": item.get("验收状态"),
                "验收资料": item.get("验收资料"),
                "签收凭据": item.get("签收凭据"),
            }
        )
    return lines


def _acceptance_snapshot(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "分项编号": item.get("分项编号"),
            "分项名称": item.get("分项名称"),
            "分项金额": money(item.get("分项金额")),
            "原分项金额": money(item.get("原分项金额") or item.get("分项金额")),
            "未付金额": money(item.get("未付金额")),
            "验收状态": item.get("验收状态"),
            "验收资料": item.get("验收资料"),
            "签收凭据": item.get("签收凭据"),
        }
        for item in items
    ]


def create_item(contract_no: str, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    contract = store.find(CONTRACT, int(contract_no)) if contract_no.isdigit() else None
    with store.edit(ITEM, AUDIT):
        if contract is None:
            return None, f"合同 {contract_no} 不存在或已归档"
        try:
            amount = money(values.get("分项金额"))
        except ValueError as exc:
            return None, str(exc)
        if amount <= 0:
            return None, "分项金额必须大于 0"
        name = str(values.get("分项名称") or "").strip()
        if not name:
            return None, "缺少分项名称"
        items = store.rows(ITEM)
        for item in _items_of(contract_no):
            if item.get("分项名称") == name:
                return None, f"合同 {contract_no} 已有同名分项 {item.get('分项编号')}"
        contract_amount = money(contract.get("合同金额"))
        used = round(
            sum(money(item.get("分项金额")) for item in _items_of(contract_no)), 2
        )
        if contract_amount > 0 and used + amount > contract_amount + retention.CENT / 2:
            return None, (
                f"分项金额合计 {used + amount:.2f} 超出合同金额 {contract_amount:.2f}，"
                "请先调整合同金额"
            )
        row = {
            "id": _next_id(ITEM),
            "status": "待验收",
            "pending": True,
            "abnormal": False,
            "合同编号": contract_no,
            "分项编号": _next_number(ITEM, "分项编号", "ITEM-"),
            "分项名称": name,
            "分项金额": amount,
            "原分项金额": amount,
            "已付金额": 0.0,
            "未付金额": amount,
            "验收状态": "待验收",
            "验收资料": str(values.get("验收资料") or ""),
            "签收凭据": str(values.get("签收凭据") or ""),
            "结算金额": 0.0,
            "结算凭据": "",
            "备注": str(values.get("备注") or ""),
        }
        items.append(row)
        return row, f"分项 {row['分项编号']} 已登记"


def accept_item(
    item_no: str,
    values: dict[str, Any],
    *,
    recheck: bool = False,
) -> tuple[dict[str, Any] | None, str]:
    """验收或补验。补验只能改未结算分项的验收认定，不能改写已结算凭据。"""
    with store.edit(ITEM, RELEASE, AUDIT):
        item = next((row for row in store.rows(ITEM) if row.get("分项编号") == item_no), None)
        if item is None:
            return None, f"分项 {item_no} 不存在"
        status = item.get("验收状态")
        contract_no = str(item.get("合同编号") or "")
        if status == retention.ITEM_TERMINAL:
            _audit(
                contract_no, "补验冲突" if recheck else "验收冲突", item_no,
                f"{status}：{item.get('验收资料') or '无资料'} / 已付 {money(item.get('已付金额')):.2f}",
                "已结算凭据保持不变，本次认定不生效",
            )
            return None, (
                f"分项 {item_no} 已按上次到账凭据结算，验收资料和结算金额不能改写；"
                "本次认定已记入操作留痕"
            )
        if not recheck and status not in ("未验收", "待验收", "验收退回"):
            return None, f"分项 {item_no} 当前为{status}，请走补验"
        if recheck and status == retention.ITEM_ACCEPTED and money(item.get("已付金额")) > 0:
            _audit(
                contract_no,
                "补验冲突",
                item_no,
                f"验收通过：{item.get('验收资料') or '无资料'} / "
                f"已付 {money(item.get('已付金额')):.2f}",
                "已有到账记录，验收认定保持不变；本次认定不生效",
            )
            return None, (
                f"分项 {item_no} 已有到账记录 {money(item.get('已付金额')):.2f}，"
                "先前认定的验收资料和金额不能改写；本次认定已记入操作留痕"
            )
        evidence = str(values.get("验收资料") or "").strip()
        signature = str(values.get("签收凭据") or "").strip()
        if not evidence:
            return None, "缺少验收资料，无法认定"
        if not signature:
            return None, "缺少签收凭据，无法认定"

        before = f"{status}：{item.get('验收资料') or '无资料'} / 金额 {money(item.get('分项金额')):.2f}"
        item["验收资料"] = evidence
        item["签收凭据"] = signature
        item["验收状态"] = retention.ITEM_ACCEPTED
        item["status"] = retention.ITEM_ACCEPTED
        item["pending"] = False
        item["abnormal"] = False
        item["备注"] = str(values.get("备注") or item.get("备注") or "")

        # 扣款发生在验收时：按现场认定调整分项金额，未付余额随金额重算，
        # 已付部分保留，剩余部分在补验或下次放行时恢复。
        if values.get("认定金额") not in (None, ""):
            try:
                agreed = money(values.get("认定金额"))
            except ValueError as exc:
                return None, str(exc)
            if agreed <= 0:
                return None, "认定金额必须大于 0"
            if agreed > money(item.get("分项金额")) + retention.CENT / 2:
                return None, "认定金额不能超过分项金额，超出部分请登记新分项"
            if agreed + retention.CENT / 2 < money(item.get("已付金额")):
                return None, (
                    f"认定金额不能低于已付金额 {money(item.get('已付金额')):.2f}"
                )
            item["分项金额"] = agreed
            item["未付金额"] = round(max(agreed - money(item.get("已付金额")), 0), 2)
            before = f"{before} -> 认定金额 {agreed:.2f}"
        if item["未付金额"] <= 0:
            item["验收状态"] = retention.ITEM_TERMINAL
            item["status"] = retention.ITEM_TERMINAL
            item["结算金额"] = money(item.get("分项金额"))
            item["结算凭据"] = signature
        reconcile_releases(contract_no, store.rows(ITEM))
        _audit(
            contract_no, "补验" if recheck else "验收", item_no, before,
            f"{item['验收状态']}：{evidence} / 未付 {money(item['未付金额']):.2f}",
            item.get("分项金额"),
        )
        return item, (
            f"分项 {item_no} 已{('补验' if recheck else '验收')}通过，"
            f"未付 {money(item['未付金额']):.2f}"
        )


def reject_item(item_no: str, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """返工未过：分项退回，已付金额保留，未付部分留待补验通过后再放行。"""
    with store.edit(ITEM, RELEASE, AUDIT):
        item = next((row for row in store.rows(ITEM) if row.get("分项编号") == item_no), None)
        if item is None:
            return None, f"分项 {item_no} 不存在"
        contract_no = str(item.get("合同编号") or "")
        if item.get("验收状态") == retention.ITEM_TERMINAL:
            _audit(
                contract_no, "验收退回冲突", item_no,
                f"{item.get('验收状态')} / 已付 {money(item.get('已付金额')):.2f}",
                "已结算凭据保持不变，退回不生效",
            )
            return None, f"分项 {item_no} 已结算，不能再退回；本次认定已记入操作留痕"
        before = f"{item.get('验收状态')}：{item.get('验收资料') or '无资料'}"
        item["验收状态"] = retention.ITEM_REJECTED
        item["status"] = retention.ITEM_REJECTED
        item["pending"] = True
        item["abnormal"] = True
        item["验收资料"] = str(values.get("验收资料") or item.get("验收资料") or "")
        item["签收凭据"] = str(values.get("签收凭据") or item.get("签收凭据") or "")
        item["备注"] = str(values.get("备注") or item.get("备注") or "")
        reconcile_releases(contract_no, store.rows(ITEM))
        _audit(
            contract_no, "验收退回", item_no, before,
            f"{retention.ITEM_REJECTED}：{item['验收资料'] or '返工未过'} / "
            f"未付 {money(item.get('未付金额')):.2f} 保留",
            item.get("分项金额"),
        )
        return item, (
            f"分项 {item_no} 已退回，未付 {money(item.get('未付金额')):.2f} 暂不放行"
        )


def settle_item(
    contract_no: str, values: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    """分项结案：把实际使用的验收资料、金额和凭据固定下来，后续补验不得改写。"""
    item_no = str(values.get("分项编号") or "").strip()
    with store.edit(ITEM, RELEASE, AUDIT):
        item = next(
            (row for row in _items_of(contract_no) if row.get("分项编号") == item_no), None
        )
        if item is None:
            return None, f"合同 {contract_no} 下没有分项 {item_no or '（空）'}"
        if item.get("验收状态") != retention.ITEM_ACCEPTED:
            return None, f"分项 {item_no} 尚未验收通过，不能结算"
        evidence = str(values.get("验收资料") or item.get("验收资料") or "").strip()
        signature = str(values.get("签收凭据") or item.get("签收凭据") or "").strip()
        if not evidence or not signature:
            return None, "结算缺少验收资料或签收凭据"
        try:
            settled = money(values.get("结算金额", item.get("分项金额")))
        except ValueError as exc:
            return None, str(exc)
        item["结算金额"] = settled
        item["结算凭据"] = str(values.get("结算凭据") or signature)
        item["验收资料"] = evidence
        item["签收凭据"] = signature
        item["验收状态"] = retention.ITEM_TERMINAL
        item["status"] = retention.ITEM_TERMINAL
        item["pending"] = False
        _audit(
            contract_no, "分项结算", item_no, retention.ITEM_ACCEPTED,
            f"{retention.ITEM_TERMINAL} 金额 {settled:.2f}", settled,
        )
        return item, f"分项 {item_no} 已结算 {settled:.2f}"


def _scope_items(release: dict[str, Any], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    scope = {
        str(line.get("分项编号")) for line in release.get("放行分项") or []
    }
    return [
        item for item in items
        if not scope or str(item.get("分项编号")) in scope
    ]


def _reserved_amounts(
    contract_no: str,
    items: list[dict[str, Any]],
    exclude: dict[str, Any] | None = None,
) -> dict[str, float]:
    """统计其他在途凭单为每个分项预留的额度。

    预留按凭单上的放行分项顺序还原，额度不超过分项当前未付金额，和实际入账
    的分配顺序保持一致，避免同一分项被两张凭单重复放行。
    """
    by_number = {str(item.get("分项编号")): item for item in items}
    reserved: dict[str, float] = {}
    exclude_no = (exclude or {}).get("放行凭单号")
    for other in store.rows(RELEASE):
        if exclude_no and other.get("放行凭单号") == exclude_no:
            continue
        if str(other.get("合同编号")) != contract_no:
            continue
        if other.get("status") not in (
            retention.RELEASE_PENDING,
            retention.RELEASE_PAYING,
            retention.RELEASE_FAILED,
        ):
            continue
        remaining = money(other.get("未入账金额"))
        if remaining <= 0:
            continue
        # 凭单自己的放行分项已写明每条放行多少，优先按它预留，
        # 这样后生成的凭单只会拿到剩余额度。
        for line in other.get("放行分项") or []:
            item_no = str(line.get("分项编号"))
            item = by_number.get(item_no)
            if item is None:
                continue
            if item.get("验收状态") != retention.ITEM_ACCEPTED:
                continue
            capacity = round(
                money(item.get("未付金额")) - reserved.get(item_no, 0.0), 2
            )
            if capacity <= 0:
                continue
            line_cap = money(line.get("放行金额", line.get("未付金额")))
            take = round(min(capacity, line_cap, remaining), 2)
            if take <= 0:
                continue
            reserved[item_no] = round(reserved.get(item_no, 0.0) + take, 2)
            remaining = round(remaining - take, 2)
            if remaining <= 0:
                break
    return reserved


def _release_capacity(
    release: dict[str, Any],
    items: list[dict[str, Any]],
    reserved: dict[str, float] | None = None,
) -> float:
    """该凭单可放行的有效余额：逐条不超过凭单放行额度和分项当前有效余额。

    分项有效余额已扣除其他在途凭单的预留，因此同一笔分项余额不会被重复放行。
    """
    reserved = reserved or {}
    by_number = {str(item.get("分项编号")): item for item in items}
    capacity = 0.0
    for line in release.get("放行分项") or []:
        item_no = str(line.get("分项编号"))
        item = by_number.get(item_no)
        if item is None:
            continue
        if item.get("验收状态") != retention.ITEM_ACCEPTED:
            continue
        if not retention.unpaid_item(item):
            continue
        if not str(item.get("签收凭据") or "").strip():
            continue
        effective = round(
            money(item.get("未付金额")) - reserved.get(item_no, 0.0), 2
        )
        line_cap = money(line.get("放行金额", line.get("未付金额")))
        capacity += max(min(line_cap, effective), 0)
    return round(capacity, 2)


def reconcile_releases(contract_no: str, items: list[dict[str, Any]]) -> None:
    """验收认定或金额变化后，把在途凭单的可付额度同步到有效余额。

    只调整本次放行金额和未入账金额，凭单生成时保存的放行分项和验收资料快照
    保持不变，变化通过费用凭单的“验收认定变化”展示。
    """
    for release in store.rows(RELEASE):
        if str(release.get("合同编号")) != contract_no:
            continue
        if release.get("status") not in (
            retention.RELEASE_PENDING,
            retention.RELEASE_PAYING,
            retention.RELEASE_FAILED,
        ):
            continue
        paid = money(release.get("已入账金额"))
        reserved = _reserved_amounts(contract_no, items, exclude=release)
        capacity = _release_capacity(release, items, reserved)
        new_total = round(paid + capacity, 2)
        if new_total <= 0:
            # 放行依据已全部被扣减或退回，凭单不再有可付款项。
            release["本次放行金额"] = paid
            release["未入账金额"] = 0.0
            release["status"] = retention.RELEASE_RELEASED if paid > 0 else retention.RELEASE_FAILED
            release["pending"] = paid <= 0
            continue
        release["本次放行金额"] = new_total
        release["未入账金额"] = round(max(new_total - paid, 0), 2)
        if release["未入账金额"] <= 0:
            release["status"] = retention.RELEASE_RELEASED
            release["pending"] = False


def prepare_release(
    contract_no: str, values: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    """按当前验收认定生成尾款放行凭单，金额只覆盖验收通过且有签收凭据的分项。"""
    contract = store.find(CONTRACT, int(contract_no)) if contract_no.isdigit() else None
    with store.edit(ITEM, RELEASE, AUDIT):
        if contract is None:
            return None, f"合同 {contract_no} 不存在或已归档"
        items = _items_of(contract_no)
        if not items:
            return None, f"合同 {contract_no} 尚无履约分项"
        payable = [
            item for item in items
            if item.get("验收状态") == retention.ITEM_ACCEPTED
            and retention.unpaid_item(item)
            and str(item.get("签收凭据") or "").strip()
        ]
        reserved = _reserved_amounts(contract_no, items)
        capacity = 0.0
        for item in payable:
            effective = round(
                money(item.get("未付金额"))
                - reserved.get(str(item.get("分项编号")), 0.0),
                2,
            )
            capacity += max(effective, 0)
        available = round(capacity, 2)
        if available <= 0:
            return None, (
                "当前验收通过的分项已被在途尾款放行凭单覆盖"
                "（或全部付清），请用原凭单发起付款，或先办理剩余分项"
            )
        release_lines = [
            line for line in _release_lines(payable, reserved)
            if money(line.get("放行金额")) > 0
        ]
        release = {
            "id": _next_id(RELEASE),
            "status": retention.RELEASE_PENDING,
            "pending": True,
            "abnormal": False,
            "合同编号": contract_no,
            "放行凭单号": _next_number(RELEASE, "放行凭单号", "REL-"),
            "本次放行金额": available,
            "已入账金额": 0.0,
            "未入账金额": available,
            "关联付款单": "",
            "办理人员": str(values.get("办理人员") or ""),
            "备注": str(values.get("备注") or ""),
            "放行分项": release_lines,
            "生成时验收认定": _acceptance_snapshot(items),
            "合同金额": money(contract.get("合同金额")),
        }
        store.rows(RELEASE).append(release)
        _audit(
            contract_no, "生成尾款放行凭单", release["放行凭单号"], "—",
            f"{retention.RELEASE_PENDING} 金额 {available:.2f}", available,
        )
        return release, (
            f"尾款放行凭单 {release['放行凭单号']} 待支付，"
            f"本次可放行 {available:.2f}"
        )


def payable_amount(contract_no: str, release_no: str) -> float:
    """该凭单当前实际能付的金额：凭单剩余额度与放行分项有效余额取较小值。"""
    release = _release_of(release_no)
    if release is None:
        return 0.0
    items = _items_of(contract_no)
    reserved = _reserved_amounts(contract_no, items, exclude=release)
    return round(
        min(money(release.get("未入账金额")), _release_capacity(release, items, reserved)),
        2,
    )


def request_payment(
    contract_no: str, values: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    """付款请求必须关联本次尾款放行凭单，逐项列出本次可付的分项金额。"""
    release_no = str(values.get("放行凭单号") or "").strip()
    with store.edit(ITEM, RELEASE, PAYMENT, AUDIT):
        release = _release_of(release_no)
        if release is None:
            return None, f"放行凭单 {release_no or '（空）'} 不存在"
        if str(release.get("合同编号")) != contract_no:
            return None, f"放行凭单 {release_no} 不属于合同 {contract_no}"
        if release.get("status") not in (
            retention.RELEASE_PENDING, retention.RELEASE_FAILED, retention.RELEASE_DRAFT
        ):
            return None, (
                f"放行凭单 {release_no} 当前为{release.get('status')}，不能再发起付款"
            )
        pending_payment = next(
            (
                row for row in store.rows(PAYMENT)
                if row.get("放行凭单号") == release_no
                and row.get("办理状态") == retention.PAYMENT_PENDING
            ),
            None,
        )
        if pending_payment is not None:
            return None, f"放行凭单 {release_no} 已有在途付款单 {pending_payment['付款单号']}"

        items = _items_of(contract_no)
        payable = [
            item for item in items
            if item.get("验收状态") == retention.ITEM_ACCEPTED
            and retention.unpaid_item(item)
        ]
        remaining_on_release = money(release.get("未入账金额"))
        if remaining_on_release <= 0:
            return None, f"放行凭单 {release_no} 已全部入账"
        # 本次支付额默认是凭单剩余额度，收尾也可以只结算当次能付的部分；
        # 但既不能超过凭单冻结额度，也不能超过放行分项的当前未付余额。
        try:
            request_amount = money(
                values.get("本次支付金额", values.get("结算金额", remaining_on_release))
            )
        except ValueError as exc:
            return None, str(exc)
        if request_amount <= 0:
            return None, "本次支付金额必须大于 0"
        limit = payable_amount(contract_no, release_no)
        if request_amount > limit + retention.CENT / 2:
            return None, (
                f"本次支付 {request_amount:.2f} 超出当次能付金额 {limit:.2f}"
                "（凭单只放行生成时验收通过且有签收凭据的分项）；"
                "补验通过的分项请先办理尾款生成新凭单"
            )
        scope = {
            str(line.get("分项编号")) for line in release.get("放行分项") or []
        }
        if scope:
            payable = [
                item for item in payable if str(item.get("分项编号")) in scope
            ]
            if not payable:
                return None, "放行凭单上的分项当前都不再可付，请重新办理尾款"
        scope_total = retention.accepted_total(payable)
        if request_amount > scope_total + retention.CENT / 2:
            return None, (
                f"本次支付 {request_amount:.2f} 超出发行凭单放行分项的未付余额 "
                f"{scope_total:.2f}"
            )

        payment = {
            "id": _next_id(PAYMENT),
            "status": retention.PAYMENT_PENDING,
            "pending": True,
            "abnormal": False,
            "合同编号": contract_no,
            "付款单号": _next_number(PAYMENT, "付款单号", "PAY-"),
            "放行凭单号": release_no,
            "本次支付金额": request_amount,
            "已到账金额": 0.0,
            "入账分项": "、".join(
                f"{item.get('分项编号')} {item.get('分项名称')} "
                f"{money(item.get('未付金额')):.2f}"
                for item in payable
            ),
            "回执号": "",
            "办理状态": retention.PAYMENT_PENDING,
            "备注": str(values.get("备注") or ""),
            "入账明细": [],
            "合同金额": money(release.get("合同金额")),
        }
        store.rows(PAYMENT).append(payment)
        release["status"] = retention.RELEASE_PAYING
        release["pending"] = True
        release["关联付款单"] = payment["付款单号"]
        _audit(
            contract_no, "发起付款请求", payment["付款单号"], release_no,
            f"{retention.PAYMENT_PENDING} 金额 {request_amount:.2f}，"
            f"分项：{payment['入账分项'] or '无'}",
            request_amount,
        )
        return payment, (
            f"付款单 {payment['付款单号']} 关联放行凭单 {release_no}，"
            f"本次可付 {request_amount:.2f}"
        )


def _settle_paid_items(contract_no: str, items: list[dict[str, Any]]) -> None:
    """分项付清即结算：保存当次实际使用的验收资料、金额和签收凭据。"""
    for item in items:
        if item.get("验收状态") != retention.ITEM_ACCEPTED:
            continue
        if money(item.get("未付金额")) > 0:
            continue
        item["验收状态"] = retention.ITEM_TERMINAL
        item["status"] = retention.ITEM_TERMINAL
        item["pending"] = False
        item["abnormal"] = False
        item["结算金额"] = money(item.get("分项金额"))
        item["结算凭据"] = str(item.get("签收凭据") or "")
        _audit(
            contract_no, "分项结算", str(item.get("分项编号")),
            f"{retention.ITEM_ACCEPTED} / 已付 {money(item.get('已付金额')):.2f}",
            f"{retention.ITEM_TERMINAL} 金额 {money(item.get('结算金额')):.2f}",
            item.get("结算金额"),
        )


def pending_payment(release_no: str) -> dict[str, Any] | None:
    """同一放行凭单尚未到账的付款单，供收尾结算继续办理。"""
    return next(
        (
            row for row in store.rows(PAYMENT)
            if row.get("放行凭单号") == release_no
            and row.get("办理状态") in (
                retention.PAYMENT_PENDING, retention.PAYMENT_PARTIAL
            )
        ),
        None,
    )


def confirm_receipt(
    payment_no: str, values: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    """到账登记：按实际到账金额分项扣减；重复回执只计一次。"""
    receipt_no = str(values.get("回执号") or "").strip()
    with store.edit(ITEM, RELEASE, PAYMENT, AUDIT):
        payment = _payment_of(payment_no)
        if payment is None:
            return None, f"付款单 {payment_no} 不存在"
        if not receipt_no:
            return None, "缺少回执号，无法确认到账"
        contract_no = str(payment.get("合同编号") or "")
        if payment.get("回执号") == receipt_no:
            return payment, f"回执 {receipt_no} 已登记，本次不重复入账"
        used = next(
            (
                row for row in store.rows(PAYMENT)
                if row.get("回执号") == receipt_no and row.get("付款单号") != payment_no
            ),
            None,
        )
        if used is not None:
            _audit(
                contract_no, "重复回执", payment_no,
                f"回执 {receipt_no} 已用于 {used.get('付款单号')}", "不重复入账",
            )
            return None, (
                f"回执 {receipt_no} 已用于付款单 {used.get('付款单号')}，"
                "同一回执只能入账一次"
            )

        release = _release_of(str(payment.get("放行凭单号") or ""))
        items = _items_of(contract_no)
        try:
            received = money(values.get("到账金额", payment.get("本次支付金额")))
        except ValueError as exc:
            return None, str(exc)
        if received < 0:
            return None, "到账金额不能为负数"
        if received > money(payment.get("本次支付金额")) + retention.CENT / 2:
            return None, "到账金额超过本次支付金额，超出部分请另行登记付款"
        already = money(payment.get("已到账金额"))
        delta = round(received - already, 2)
        if delta < 0 and received > 0:
            return None, (
                f"到账金额 {received:.2f} 低于已入账 {already:.2f}，"
                "请核对回执后按累计到账金额重新登记"
            )
        if delta < 0:
            # 到账 0 的失败回执：不改动任何已到账分项，只记录本次失败。
            # 已有部分到账时保留“部分到账”，剩余部分可继续凭原凭单恢复。
            if already > 0:
                payment["办理状态"] = retention.PAYMENT_PARTIAL
                payment["status"] = retention.PAYMENT_PARTIAL
                payment["pending"] = True
                payment["abnormal"] = True
                if release is not None:
                    release["status"] = retention.RELEASE_PENDING
                    release["pending"] = True
                note = "已到账部分保留，剩余未付可凭原放行凭单恢复"
            else:
                payment["办理状态"] = retention.PAYMENT_FAILED
                payment["status"] = retention.PAYMENT_FAILED
                payment["pending"] = True
                payment["abnormal"] = True
                if release is not None:
                    release["status"] = retention.RELEASE_FAILED
                    release["pending"] = True
                note = "本次未到账，已付分项保持不变"
            payment["回执号"] = receipt_no
            _audit(
                contract_no, "支付失败", payment_no,
                f"已到账 {already:.2f} / 回执 {receipt_no}",
                note, 0,
            )
            return payment, (
                f"付款单 {payment_no} 本次未到账，状态更新为{payment['办理状态']}；{note}"
            )
        if delta == 0 and not (received == 0 and already == 0):
            return payment, f"付款单 {payment_no} 到账金额未新增，无需入账"
        if delta == 0 and received == 0:
            # 支付失败：没有实际到账，不扣任何分项，凭单和余额留待下一次办理。
            payment["回执号"] = receipt_no
            payment["办理状态"] = retention.PAYMENT_FAILED
            payment["status"] = retention.PAYMENT_FAILED
            payment["pending"] = True
            payment["abnormal"] = True
            payment["入账明细"] = []
            if release is not None:
                release["status"] = retention.RELEASE_FAILED
                release["pending"] = True
            _audit(
                contract_no, "支付失败", payment_no,
                f"应到账 {money(payment.get('本次支付金额')):.2f}",
                f"实到账 0，未付部分保留（回执 {receipt_no}）", 0,
            )
            return payment, (
                f"付款单 {payment_no} 未到账，办理状态更新为支付失败；"
                "已付分项和余额不变，可凭原放行凭单再次发起付款"
            )

        scope = {
            str(line.get("分项编号")) for line in (release or {}).get("放行分项") or []
        }
        limits = None
        if release is not None:
            reserved = _reserved_amounts(contract_no, items, exclude=release)
            limits = {}
            for line in release.get("放行分项") or []:
                item_no = str(line.get("分项编号"))
                item = next(
                    (row for row in items if str(row.get("分项编号")) == item_no), None
                )
                if item is None:
                    continue
                limits[item_no] = round(
                    min(
                        money(line.get("放行金额", line.get("未付金额"))),
                        money(item.get("未付金额")) - reserved.get(item_no, 0.0),
                    ),
                    2,
                )
        allocations = retention.allocate_payment(
            items, delta, scope if release is not None else None, limits
        )
        applied = retention.apply_allocations(items, allocations)
        if applied + retention.CENT / 2 < delta:
            return None, (
                f"本次到账 {delta:.2f} 中有 {round(delta - applied, 2):.2f} "
                "不在该凭单的放行范围（仅验收通过且有签收凭据的分项可入账）"
            )
        payment["已到账金额"] = round(already + applied, 2)
        payment["回执号"] = receipt_no
        payment["办理状态"] = retention.payment_state(
            payment.get("本次支付金额"), payment["已到账金额"]
        )
        payment["status"] = payment["办理状态"]
        payment["pending"] = payment["办理状态"] != retention.PAYMENT_RECEIVED
        payment["abnormal"] = payment["办理状态"] == retention.PAYMENT_FAILED
        payment["入账明细"] = allocations
        if release is not None:
            release["已入账金额"] = round(money(release.get("已入账金额")) + applied, 2)
            release["未入账金额"] = round(
                max(money(release.get("本次放行金额")) - release["已入账金额"], 0), 2
            )
            if payment["办理状态"] == retention.PAYMENT_FAILED:
                release["status"] = retention.RELEASE_FAILED
            elif release["未入账金额"] <= 0:
                release["status"] = retention.RELEASE_RELEASED
            else:
                release["status"] = retention.RELEASE_PENDING
            release["pending"] = release["status"] in (
                retention.RELEASE_PENDING, retention.RELEASE_FAILED
            )
        _settle_paid_items(contract_no, items)
        summary = "、".join(
            f"{line['分项编号']} {line['入账金额']:.2f}" for line in allocations
        )
        _audit(
            contract_no, "到账入账", payment_no,
            f"已到账 {already:.2f} / 回执 {receipt_no}",
            f"本次入账 {applied:.2f}" + (f"（{summary}）" if summary else ""),
            applied,
        )
        if payment["办理状态"] == retention.PAYMENT_FAILED:
            _audit(
                contract_no, "支付失败", payment_no,
                f"应到账 {money(payment.get('本次支付金额')):.2f}",
                f"实到账 0，未付部分保留", 0,
            )
        message = (
            f"付款单 {payment_no} 入账 {applied:.2f}"
            + (f"（{summary}）" if summary else "")
            + f"，累计到账 {payment['已到账金额']:.2f}"
        )
        if payment["办理状态"] != retention.PAYMENT_RECEIVED:
            message += "；未到账部分留待下一次办理"
        return payment, message


def contract_balance(contract_no: str) -> dict[str, Any]:
    """合同保留款余额：分项金额、可放行、已付、未付和历史结算一次查清。"""
    contract = store.find(CONTRACT, int(contract_no)) if contract_no.isdigit() else None
    items = _items_of(contract_no)
    balance = retention.item_balance(items)
    releases = [
        row for row in store.rows(RELEASE) if str(row.get("合同编号")) == contract_no
    ]
    payments = [
        row for row in store.rows(PAYMENT) if str(row.get("合同编号")) == contract_no
    ]
    audits = [
        row for row in store.rows(AUDIT) if str(row.get("合同编号")) == contract_no
    ]
    return {
        "合同编号": contract_no,
        "合同金额": money(contract.get("合同金额")) if contract else 0.0,
        "签约方": contract.get("签约方") if contract else "",
        "服务内容": contract.get("服务内容") if contract else "",
        "合同状态": contract.get("status") if contract else "",
        "分项": items,
        "分项总额": balance["分项总额"],
        "已付金额": balance["已付金额"],
        "未付金额": balance["未付金额"],
        "可放行金额": retention.accepted_total(
            [item for item in items if retention.unpaid_item(item)]
        ),
        "已结算金额": retention.settled_total(items),
        "放行凭单": releases,
        "付款记录": payments,
        "操作留痕": audits,
    }


def voucher_detail(release_no: str) -> dict[str, Any] | None:
    """费用凭单：凭单冻结金额、当次能付金额、放行分项和后续变化一并核对。"""
    release = _release_of(release_no)
    if release is None:
        return None
    contract_no = str(release.get("合同编号") or "")
    contract = store.find(CONTRACT, int(contract_no)) if contract_no.isdigit() else None
    items = _items_of(contract_no)
    scoped_items = [
        item for item in _scope_items(release, items)
        if item.get("验收状态") == retention.ITEM_ACCEPTED
        and retention.unpaid_item(item)
        and str(item.get("签收凭据") or "").strip()
    ]
    payable_now = [
        {
            "分项编号": item.get("分项编号"),
            "分项名称": item.get("分项名称"),
            "分项金额": money(item.get("分项金额")),
            "已付金额": money(item.get("已付金额")),
            "未付金额": money(item.get("未付金额")),
            "验收状态": item.get("验收状态"),
            "验收资料": item.get("验收资料"),
            "签收凭据": item.get("签收凭据"),
        }
        for item in scoped_items
    ]
    snapshot = {
        str(line.get("分项编号")): line
        for line in (release.get("放行分项") or [])
    }
    changes = []
    current = {item.get("分项编号"): item for item in items}
    for item_no, line in snapshot.items():
        item = current.get(item_no)
        if item is None:
            changes.append(f"{item_no} 已不存在")
            continue
        if item.get("验收状态") != line.get("验收状态"):
            changes.append(
                f"{item_no} {line.get('验收状态')} → {item.get('验收状态')}"
            )
        if money(item.get("分项金额")) != money(line.get("分项金额")):
            changes.append(
                f"{item_no} 分项金额 {money(line.get('分项金额')):.2f} → "
                f"{money(item.get('分项金额')):.2f}"
            )
    for item in items:
        if item.get("分项编号") not in snapshot and retention.unpaid_item(item):
            changes.append(f"{item.get('分项编号')} 新增，不在本凭单放行范围")
    frozen = money(release.get("未入账金额"))
    current_available = retention.accepted_total(payable_now)
    return {
        "凭单": release,
        "合同": {
            "合同编号": contract_no,
            "合同金额": money(contract.get("合同金额")) if contract else 0.0,
            "签约方": contract.get("签约方") if contract else "",
            "服务内容": contract.get("服务内容") if contract else "",
        },
        "凭单放行金额": money(release.get("本次放行金额")),
        "已入账金额": money(release.get("已入账金额")),
        "未入账金额": frozen,
        "当次能付金额": payable_amount(contract_no, release_no),
        "当前可放行金额": current_available,
        "放行分项": release.get("放行分项") or [],
        "当前可付分项": payable_now,
        "验收认定变化": changes,
        "付款记录": [
            row for row in store.rows(PAYMENT)
            if row.get("放行凭单号") == release_no
        ],
    }


def payment_detail(payment_no: str) -> dict[str, Any] | None:
    payment = _payment_of(payment_no)
    if payment is None:
        return None
    contract_no = str(payment.get("合同编号") or "")
    return {
        "付款记录": payment,
        "入账明细": payment.get("入账明细") or [],
        "历史到账": [
            row for row in store.rows(PAYMENT)
            if str(row.get("合同编号")) == contract_no and money(row.get("已到账金额")) > 0
        ],
        "凭单": _release_of(str(payment.get("放行凭单号") or "")),
    }


def settlement_detail(contract_no: str, release_no: str | None = None) -> dict[str, Any]:
    """善后收尾结算视图：本次付款单、实际入账分项、以前到账和剩余分项。"""
    balance = contract_balance(contract_no)
    payments = balance["付款记录"]
    target = None
    if release_no:
        target = next(
            (
                row for row in payments
                if row.get("放行凭单号") == release_no
                and money(row.get("已到账金额")) > 0
            ),
            None,
        )
        if target is None:
            target = next(
                (row for row in payments if row.get("放行凭单号") == release_no), None
            )
    if target is None and payments:
        target = payments[-1]
    allocations = (target or {}).get("入账明细") or []
    paid_numbers = {line.get("分项编号") for line in allocations}
    items = balance["分项"]
    return {
        **balance,
        "本次放行凭单": release_no or (target or {}).get("放行凭单号"),
        "本次付款单": target,
        "本次入账明细": allocations,
        "本次入账金额": round(
            sum(money(line.get("入账金额")) for line in allocations), 2
        ),
        "本次未入账分项": [
            row for row in items
            if row.get("分项编号") not in paid_numbers
            and retention.unpaid_item(row)
        ],
        "未付分项": [row for row in items if retention.unpaid_item(row)],
        "以前到账记录": [
            row for row in payments
            if money(row.get("已到账金额")) > 0
            and (target is None or row.get("付款单号") != target.get("付款单号"))
        ],
    }


def list_items(
    *,
    contract_no: str | None = None,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    rows = list(store.rows(ITEM))
    if contract_no:
        rows = [row for row in rows if str(row.get("合同编号")) == contract_no]
    if status:
        rows = [row for row in rows if row.get("验收状态") == status]
    total = len(rows)
    start = (page - 1) * size
    return rows[start:start + size], total


def list_releases(
    *,
    contract_no: str | None = None,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    rows = list(store.rows(RELEASE))
    if contract_no:
        rows = [row for row in rows if str(row.get("合同编号")) == contract_no]
    if status:
        rows = [row for row in rows if row.get("status") == status]
    total = len(rows)
    start = (page - 1) * size
    return rows[start:start + size], total


def list_payments(
    *,
    contract_no: str | None = None,
    status: str | None = None,
    page: int = 1,
    size: int = 20,
) -> tuple[list[dict[str, Any]], int]:
    rows = list(store.rows(PAYMENT))
    if contract_no:
        rows = [row for row in rows if str(row.get("合同编号")) == contract_no]
    if status:
        rows = [row for row in rows if row.get("status") == status]
    total = len(rows)
    start = (page - 1) * size
    return rows[start:start + size], total


def list_audit(
    *,
    contract_no: str | None = None,
    page: int = 1,
    size: int = 50,
) -> tuple[list[dict[str, Any]], int]:
    rows = list(store.rows(AUDIT))
    if contract_no:
        rows = [row for row in rows if str(row.get("合同编号")) == contract_no]
    total = len(rows)
    start = (page - 1) * size
    return rows[start:start + size], total
