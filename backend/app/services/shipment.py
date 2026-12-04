"""出库发运领域服务：校验订单和仓储批次已确认后才允许发运。

额外承担「出库发运消费退件认领单、补记实退」的跨模块入口：发运人员在核定的
发运单上消费认领单，实际退回只在认领单事务内记一次，并同事务回写发运单。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 出库发运侧触发认领单消费的动作名（与退件认领单服务的别名保持一致）
CLAIM_CONSUME_ACTIONS = {
    "消费退件认领单", "消费认领单", "出库发运消费认领单", "补记实退", "记录实退",
}


class ShipmentService(BaseModuleService):
    MODULE = "shipment"
    ENTITY = "发运单"
    OPERATION_TERM = "登记发运"
    LIST_FIELDS = ["发运批次", "承运单位", "发运日期", "收货地址", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["发运批次", "承运单位", "发运日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"登记发运": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        purchase_id = values.get("关联订单")
        if purchase_id:
            po = store.find_by_field("purchase", "登记编号", purchase_id)
            if po is None:
                errors.append(f"采购订单 {purchase_id} 不存在")
            elif po.get("status") != "已确认":
                errors.append(f"采购订单 {purchase_id} 状态为 {po.get('status')}，需先确认订单")
        warehouse_id = values.get("关联仓储批次")
        if warehouse_id:
            wh = store.find_by_field("warehouse", "登记编号", warehouse_id)
            if wh is None:
                errors.append(f"仓储批次 {warehouse_id} 不存在")
            elif wh.get("status") != "已确认":
                errors.append(f"仓储批次 {warehouse_id} 状态为 {wh.get('status')}，需先确认入库")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action in ("登记发运", "提交确认"):
            purchase_id = entry.get("关联订单")
            if purchase_id:
                po = store.find_by_field("purchase", "登记编号", purchase_id)
                if po and po.get("status") != "已确认":
                    return f"采购订单 {purchase_id} 未确认，无法{action}"
        return None

    def run_action(self, entry_id: int, action: str, payload: Any | None = None):
        # 认领单消费必须在认领单自己的写事务里完成（内部会同事务回写发运单），
        # 不能嵌套进发运单事务，否则两个连接争用 SQLite 写锁。
        if (action or "").strip() in CLAIM_CONSUME_ACTIONS:
            return self._consume_claim(entry_id, payload)
        return super().run_action(entry_id, action, payload)

    def _consume_claim(self, shipment_id: int, payload: Any | None):
        from app.services import service_for  # 惰性导入避免注册表循环

        values = dict(getattr(payload, "values", None) or {})
        claim_ref = str(values.get("认领单") or values.get("认领单编号")
                        or values.get("claim_no") or "").strip()
        claim_id = values.get("认领单id") or values.get("claim_id")
        claim_svc = service_for("return_claim")
        if claim_svc is None:
            return None, "退件认领单服务未注册"

        claim = None
        if claim_ref:
            if claim_ref.isdigit():
                claim = store.find("return_claim", int(claim_ref))
            if claim is None:
                claim = store.find_by_field("return_claim", "登记编号", claim_ref)
        if claim is None and claim_id is not None:
            claim = store.find("return_claim", int(claim_id))
        if claim is None:
            return None, f"消费失败：找不到退件认领单 {claim_ref or claim_id or '（未提供认领单编号）'}"

        shipment = store.find(self.MODULE, shipment_id)
        if shipment is None:
            return None, f"发运单 {shipment_id} 不存在或已归档"

        final_ship = (claim.get("核定信息") or {}).get("核定发运单") \
            or claim.get("最终关联发运单") or ""
        if final_ship and shipment.get("登记编号") != final_ship:
            return None, (f"当前发运单 {shipment.get('登记编号')} 不是认领单 "
                          f"{claim.get('登记编号')} 最终核定的发运单 {final_ship}，不能由本单消费")

        # 统一走认领单的幂等消费入口（同一认领只记一次实退）
        return claim_svc.run_action(claim["id"], "办理退回", payload)
