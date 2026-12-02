"""统一资源接口：查询、导出、登记和动作按模块 key 分派到领域服务。"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.schemas import ActionPayload, ActionResult, EntryPayload, PageResult
from app.services import service_for

router = APIRouter(prefix="/api", tags=["业务资源"])


def require_service(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


@router.get("/{module}", response_model=PageResult[dict])
def list_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, total = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/{module}/export")
def export_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamingResponse:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, _ = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=1, size=1_000_000)
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", *service.LIST_FIELDS, "status"])
    for item in items:
        values = [item.get("id"), *(item.get(field, "") for field in service.LIST_FIELDS),
                  item.get("status", "")]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{module}.csv"'},
    )


@router.get("/{module}/{entry_id}", response_model=dict)
def get_entry(module: str, entry_id: int) -> dict[str, Any]:
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return entry


@router.get("/contract/{contract_id}/balance", response_model=dict)
def contract_balance(contract_id: int) -> dict[str, Any]:
    """合同保留款余额：分项、已付、未付、可放行和历史结算。"""
    service = require_service("contract")
    detail = service.balance(contract_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"服务合同 {contract_id} 不存在或已归档")
    return detail


@router.get("/retention_release/{release_ref}/voucher", response_model=dict)
def release_voucher(release_ref: str) -> dict[str, Any]:
    """费用凭单核对：按凭单号或记录 id 查看当次能付金额和验收认定变化。"""
    from app.services import retention_store

    detail = retention_store.voucher_detail(release_ref)
    if detail is None and release_ref.isdigit():
        release = require_service("retention_release").get_entry(int(release_ref))
        if release is not None:
            detail = retention_store.voucher_detail(str(release.get("放行凭单号")))
    if detail is None:
        raise HTTPException(status_code=404, detail=f"放行凭单 {release_ref} 不存在")
    return detail


@router.get("/post_wedding/{entry_id}/settlement", response_model=dict)
def post_wedding_settlement(entry_id: int) -> dict[str, Any]:
    """善后收尾结算视图：本次入账分项、以前到账记录和剩余分项。"""
    service = require_service("post_wedding")
    detail = service.settlement(entry_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"收尾记录 {entry_id} 不存在或已归档")
    return detail


@router.post("/{module}", response_model=ActionResult)
def create_entry(module: str, payload: EntryPayload) -> ActionResult:
    service = require_service(module)
    entry, missing = service.create_entry(payload.values)
    if missing:
        return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(missing)}")
    return ActionResult(ok=True, message=f"{service.ENTITY}已登记", entry=entry)


@router.post("/{module}/{entry_id}/actions", response_model=ActionResult)
def run_action(module: str, entry_id: int, payload: ActionPayload) -> ActionResult:
    service = require_service(module)
    values = dict(payload.values)
    if payload.remark:
        values.setdefault("备注", payload.remark)
    entry, message = service.run_action(entry_id, payload.action.strip(), values)
    return ActionResult(ok=entry is not None, message=message, entry=entry)
