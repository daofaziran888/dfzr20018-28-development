"""退件认领单专用接口。

通用资源路由（/api/{module}、/api/{module}/{id}/actions）已覆盖登记与全部动作；
本路由只补充工作台聚合视图、场景化语义端点和采购可结算数量查询，以及把认领单
挂在「退货处理」下的兼容入口（/api/return_order/claims...）。

所有写操作最终都分派到 ReturnClaimService 的同一套状态机，保证与通用动作接口
语义、幂等规则完全一致。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.schemas import ActionPayload, ActionResult, EntryPayload
from app.services import service_for

router = APIRouter(prefix="/api", tags=["退件认领单"])


def claim_service():
    service = service_for("return_claim")
    if service is None:  # pragma: no cover - 注册表必然包含
        raise HTTPException(status_code=500, detail="退件认领单服务未注册")
    return service


class EvidenceBody(BaseModel):
    箱号: str = ""
    证据类型: str = "签收证明"
    签收人: str | None = None
    提交人: str | None = None
    说明: str | None = None
    remark: str | None = None


class DecisionBody(BaseModel):
    核定发运单: str | None = None
    核定箱号: str | None = None
    候选发运单: str | None = None
    箱号: str | None = None
    证据编号: str | None = None
    确认人: str | None = None
    操作人: str | None = None
    原因: str | None = None
    实退数量: float | None = None
    实退日期: str | None = None
    认领单: str | None = None
    remark: str | None = None
    values: dict[str, Any] = Field(default_factory=dict)


def _payload(action: str, body: DecisionBody | EvidenceBody | dict | None = None,
             *, extra: dict[str, Any] | None = None) -> ActionPayload:
    values: dict[str, Any] = {}
    remark = None
    if isinstance(body, BaseModel):
        dumped = body.model_dump(exclude_none=True)
        remark = dumped.pop("remark", None)
        nested = dumped.pop("values", None)
        if isinstance(nested, dict):
            values.update(nested)
        values.update({k: v for k, v in dumped.items() if v is not None})
    elif isinstance(body, dict):
        values.update(body)
    if extra:
        values.update({k: v for k, v in extra.items() if v is not None})
    return ActionPayload(action=action, remark=remark, values=values)


@router.get("/return_claim/workbench")
def claim_workbench() -> dict[str, Any]:
    """退货工作台聚合：状态计数、须人工重新确认的原申请、全部认领单。"""
    return claim_service().workbench()


@router.get("/return_claim/{claim_id}/detail")
def claim_detail(claim_id: int) -> dict[str, Any]:
    """认领单详情：原候选快照、原申请、证据、核定、实退与本单结算影响。"""
    svc = claim_service()
    entry = svc.get_entry(claim_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"退件认领单 {claim_id} 不存在")
    settlement = svc.settlement_overview()
    order_no = entry.get("最终关联订单") or entry.get("关联订单") or ""
    impact = next((row for row in settlement if row["订单"] == order_no), None) if order_no else None
    return {"claim": entry, "settlement": impact, "settlement_all": settlement}


@router.post("/return_claim/{claim_id}/match", response_model=ActionResult)
def claim_match(claim_id: int) -> ActionResult:
    entry, message = claim_service().run_action(claim_id, "匹配候选", ActionPayload(action="匹配候选"))
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/return_claim/{claim_id}/evidence", response_model=ActionResult)
def claim_submit_evidence(claim_id: int, body: EvidenceBody) -> ActionResult:
    payload = _payload("司机补证", body)
    entry, message = claim_service().run_action(claim_id, "司机补证", payload)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/return_claim/{claim_id}/adjudicate", response_model=ActionResult)
def claim_adjudicate(claim_id: int, body: DecisionBody | None = None) -> ActionResult:
    payload = _payload("人工确认", body or DecisionBody())
    entry, message = claim_service().run_action(claim_id, "人工确认", payload)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/return_claim/{claim_id}/withdraw", response_model=ActionResult)
def claim_withdraw(claim_id: int, body: DecisionBody | None = None) -> ActionResult:
    payload = _payload("收回待核", body or DecisionBody())
    entry, message = claim_service().run_action(claim_id, "收回待核", payload)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/return_claim/{claim_id}/consume", response_model=ActionResult)
def claim_consume(claim_id: int, body: DecisionBody | None = None) -> ActionResult:
    payload = _payload("办理退回", body or DecisionBody())
    entry, message = claim_service().run_action(claim_id, "办理退回", payload)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/return_claim/{claim_id}/reconfirm", response_model=ActionResult)
def claim_reconfirm(claim_id: int, body: DecisionBody | None = None) -> ActionResult:
    payload = _payload("重新确认", body or DecisionBody())
    entry, message = claim_service().run_action(claim_id, "重新确认", payload)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/purchase/settlement")
def purchase_settlement() -> dict[str, Any]:
    """采购可结算数量总览：只承认已核定归属的退量。"""
    rows = claim_service().settlement_overview()
    return {"items": rows, "count": len(rows)}


@router.get("/purchase/{purchase_no}/settlement")
def purchase_settlement_one(purchase_no: str) -> dict[str, Any]:
    rows = claim_service().settlement_overview(purchase_no)
    if not rows:
        raise HTTPException(status_code=404, detail=f"采购订单 {purchase_no} 不存在")
    return rows[0]


# ----------------------------------------------- 退货处理模块下的兼容入口
@router.get("/return_order/claims")
def return_order_claims() -> dict[str, Any]:
    """从退货处理工作台查看全部退件认领单。"""
    svc = claim_service()
    items, total = svc.list_entries(page=1, size=200)
    return {"items": items, "total": total, "page": 1, "size": 200}


@router.post("/return_order/claims", response_model=ActionResult)
def create_return_order_claim(body: EntryPayload) -> ActionResult:
    svc = claim_service()
    entry, missing = svc.create_entry(body.values)
    if missing:
        return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(missing)}")
    return ActionResult(ok=True, message=f"{svc.ENTITY}已登记", entry=entry)


@router.post("/return_order/claims/{claim_id}/actions", response_model=ActionResult)
def return_order_claim_action(claim_id: int, payload: ActionPayload) -> ActionResult:
    svc = claim_service()
    entry, message = svc.run_action(claim_id, payload.action.strip(), payload)
    return ActionResult(ok=entry is not None, message=message, entry=entry)
