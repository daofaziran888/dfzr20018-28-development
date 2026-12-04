"""退件认领单领域服务。

业务背景：退货实物的外箱登记号（箱码）模糊/污损时，无法直接把实物核回某张
发运单。本服务登记「待认领退件」，按品名+货重扫描候选发运单；候选可能多张
（同品名、同货重），系统绝不自动任选，必须凭能把实物唯一核回候选的证据
（司机补来的、带独有箱号的签收证明）完成核定。

关键不变量：
1. 找不到候选 / 核查失败时保留原退货原因，并写明原因。
2. 原候选快照与最终核定的关联发运单都保存在认领单上，均可查询。
3. 缺发运编号时可以收回待核申请，但不向任何订单记扣减。
4. 司机补证与原待核申请/人工确认冲突时，转到场员工依据新材料重新确认。
5. 同一认领单的实际退回（实退）只记一次：重复确认/重复消费幂等返回。
6. 采购可结算数量只承认「已核定」归属（已核定/已办退回），待核、已收回、
   无候选一律不参与扣减。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 认领单状态生命周期
STATUS_PENDING_CLAIM = "待认领"      # 已登记，箱码模糊，尚未提交待核
STATUS_PENDING_VERIFY = "待核"       # 原认领者已提交待核申请 / 证据待人工复核
STATUS_ADJUDICATED = "已核定"         # 归属已凭唯一证据核定，待办实际退回
STATUS_RETURNED = "已办退回"          # 出库发运已消费认领单、补记实退（终态）
STATUS_NO_CANDIDATE = "无候选"       # 候选扫描为空，原因已记录、原退货原因保留
STATUS_WITHDRAWN = "已收回"           # 待核申请被收回（缺发运编号等），不扣减订单

# 接续状态（从原申请视角看签收证据补齐后的走向）
CONTINUE_AUTO = "自动接续"
CONTINUE_MANUAL = "待人工重新确认"
CONTINUE_DONE = "人工重新确认完成"
CONTINUE_WITHDRAWN = "已收回"

# 通用动作名 -> 内部处理动作（兼容多种叫法）
ACTION_ALIASES: dict[str, str] = {
    "匹配候选": "match",
    "查找候选": "match",
    "候选匹配": "match",
    "核查候选": "match",
    "扫描候选": "match",
    "提交待核": "apply",
    "认领待核": "apply",
    "申请待核": "apply",
    "提交认领申请": "apply",
    "登记待核申请": "apply",
    "司机补证": "evidence",
    "补交签收证明": "evidence",
    "提交签收证明": "evidence",
    "补充签收证明": "evidence",
    "补证": "evidence",
    "补充证据": "evidence",
    "人工确认": "manual_confirm",
    "到场确认": "manual_confirm",
    "到场员工确认": "manual_confirm",
    "人工核定": "manual_confirm",
    "确认核定": "manual_confirm",
    "依据新材料重新确认": "manual_confirm",
    "收回待核": "withdraw",
    "撤回待核": "withdraw",
    "收回申请": "withdraw",
    "收回待核申请": "withdraw",
    "办理退回": "consume",
    "确认实际退回": "consume",
    "登记实际退回": "consume",
    "记录实退": "consume",
    "补记实退": "consume",
    "消费认领单": "consume",
    "出库发运消费认领单": "consume",
    "重新确认": "reconfirm",
}

CONSUME_ACTIONS = {"办理退回", "确认实际退回", "记录实退", "补记实退",
                   "消费认领单", "出库发运消费认领单", "重新确认"}


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_text() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def parse_weight(value: Any) -> float | None:
    """从 12 / "12" / "12kg" / "12.5 公斤" 等形式解析公斤数。"""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return None
    match = re.search(r"\d+(?:\.\d+)?", text.replace(",", ""))
    return float(match.group(0)) if match else None


def normalize_name(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip()


def name_matches(claim_name: Any, box_name: Any) -> bool:
    """品名匹配：规范化后相同，或长度足够时互相包含（兼容「党参/党参片」）。"""
    a, b = normalize_name(claim_name), normalize_name(box_name)
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) >= 2 and len(b) >= 2 and (a in b or b in a):
        return True
    return False


class ReturnClaimService(BaseModuleService):
    MODULE = "return_claim"
    ENTITY = "退件认领单"
    OPERATION_TERM = "登记退件认领单"
    LIST_FIELDS = [
        "登记编号", "退货原因", "药材品种", "货重公斤", "外箱登记号",
        "申请日期", "认领人", "负责人", "接续状态", "处理结果",
        "最终关联发运单", "最终关联订单", "备注说明",
    ]
    REQUIRED_FIELDS = ["退货原因", "药材品种", "货重公斤"]
    STATUS_ORDER = [
        STATUS_PENDING_CLAIM, STATUS_PENDING_VERIFY, STATUS_ADJUDICATED,
        STATUS_RETURNED, STATUS_NO_CANDIDATE, STATUS_WITHDRAWN,
    ]
    ACTION_RULES = {
        "匹配候选": STATUS_PENDING_CLAIM,
        "提交待核": STATUS_PENDING_VERIFY,
        "司机补证": STATUS_PENDING_VERIFY,
        "人工确认": STATUS_ADJUDICATED,
        "收回待核": STATUS_WITHDRAWN,
        "办理退回": STATUS_RETURNED,
        "重新确认": STATUS_RETURNED,
    }
    NEGATIVE_ACTIONS = ["收回待核"]
    ACTION_HOLD = None

    # ------------------------------------------------------------------ 登记
    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        weight = parse_weight(values.get("货重公斤"))
        if str(values.get("货重公斤") or "").strip() and weight is None:
            errors.append("货重公斤必须是可识别的重量数值（如 12 或 12kg）")
        reason = str(values.get("退货原因") or "").strip()
        if reason and len(reason) < 4:
            errors.append("退货原因需完整描述实物与退回缘由，候选核查失败时也要保留该原因")
        return errors

    def _create_entry(self, values: dict[str, Any]):
        values = dict(values)
        values.setdefault("申请日期", today_text())
        if not str(values.get("登记编号") or "").strip():
            values["登记编号"] = self._next_claim_no()
        entry, errors = super()._create_entry(values)
        if entry is None:
            return None, errors
        self._initialize_claim(entry, values)
        return entry, []

    def _next_claim_no(self) -> str:
        max_no = 0
        for row in store.rows(self.MODULE):
            digits = re.search(r"(\d+)$", str(row.get("登记编号", "")))
            if digits:
                max_no = max(max_no, int(digits.group(1)))
        return f"CLAIM-{max_no + 1:03d}"

    def _initialize_claim(self, entry: dict[str, Any], values: dict[str, Any]) -> None:
        weight = parse_weight(values.get("货重公斤"))
        if weight is not None:
            entry["货重公斤"] = weight
        entry["单据类型"] = "退件认领单"
        entry["认领人"] = str(values.get("认领人") or values.get("登记人") or "").strip()
        entry["候选列表"] = self.scan_candidates(entry.get("药材品种"), weight)
        entry["候选快照"] = []
        entry["认领申请"] = None
        entry["证据列表"] = []
        entry["复核任务"] = []
        entry["核定信息"] = None
        entry["实退登记"] = None
        entry["实退记录"] = []
        entry["接续状态"] = ""
        entry["证据冲突"] = False
        entry["待人工复核"] = False
        entry["缺发运编号"] = False
        entry["流转记录"] = [{
            "时间": now_text(), "动作": "登记退件认领单",
            "操作人": entry.get("认领人") or entry.get("负责人") or "退货工作台",
            "说明": f"外箱登记号模糊，登记待认领退件；原退货原因：{entry.get('退货原因')}",
        }]
        self._apply_candidate_scan_result(entry, initial=True)

    # -------------------------------------------------------------- 候选扫描
    @staticmethod
    def _shipment_boxes(ship: dict[str, Any]) -> list[dict[str, Any]]:
        """提取一张发运单上的外箱清单（箱号/品名/货重）。"""
        boxes: list[dict[str, Any]] = []
        manifest = ship.get("外箱清单")
        if isinstance(manifest, list):
            for box in manifest:
                if isinstance(box, dict) and str(box.get("箱号") or "").strip():
                    boxes.append({
                        "箱号": str(box["箱号"]).strip(),
                        "品名": box.get("品名") or box.get("药材品种"),
                        "货重公斤": box.get("货重公斤") or box.get("货重"),
                        "箱内批次": box.get("箱内批次") or "",
                        "箱码状态": box.get("箱码状态") or "",
                    })
        # 兼容把箱号直接登记在发运单上的扁平数据
        flat_box = ship.get("箱号") or ship.get("外箱登记号")
        if flat_box and not any(b["箱号"] == str(flat_box).strip() for b in boxes):
            boxes.append({
                "箱号": str(flat_box).strip(),
                "品名": ship.get("药材品种"),
                "货重公斤": ship.get("货重公斤") or ship.get("发运重量公斤"),
                "箱内批次": ship.get("关联仓储批次") or "",
                "箱码状态": ship.get("箱码状态") or "",
            })
        return boxes

    def _candidate_from_box(self, ship: dict[str, Any], po: dict[str, Any] | None,
                            box: dict[str, Any], reasons: list[str] | None = None) -> dict[str, Any]:
        return {
            "发运单id": ship.get("id"),
            "发运单": ship.get("登记编号"),
            "发运批次": ship.get("发运批次") or ship.get("登记编号"),
            "发运日期": ship.get("发运日期") or "",
            "承运单位": ship.get("承运单位") or "",
            "收货地址": ship.get("收货地址") or "",
            "发运负责人": ship.get("负责人") or "",
            "发运状态": ship.get("status") or "",
            "关联订单": ship.get("关联订单") or "",
            "采购商": (po or {}).get("采购商") or "",
            "订单品种": (po or {}).get("药材品种") or "",
            "箱号": box["箱号"],
            "箱内批次": box.get("箱内批次") or ship.get("关联仓储批次") or "",
            "药材品种": box.get("品名") or (po or {}).get("药材品种") or "",
            "货重公斤": parse_weight(box.get("货重公斤")),
            "匹配依据": reasons or [],
        }

    def scan_candidates(self, product: Any, weight: float | None) -> list[dict[str, Any]]:
        """按品名+货重在「已确认实际发运」的发运单外箱中扫描候选。

        只返回所有已提供关键属性都相符的箱；多张同品名同重即构成歧义候选。
        """
        candidates: list[dict[str, Any]] = []
        for ship in store.rows("shipment"):
            # 只有发运人员确认实际发运的单子才能作为退回归属候选
            if ship.get("status") != "已确认":
                continue
            po = None
            if ship.get("关联订单"):
                po = store.find_by_field("purchase", "登记编号", str(ship["关联订单"]))
            for box in self._shipment_boxes(ship):
                reasons: list[str] = []
                box_name = box.get("品名") or (po or {}).get("药材品种")
                if normalize_name(product):
                    if not name_matches(product, box_name):
                        continue
                    reasons.append(
                        f"品名相同（{normalize_name(product)}＝{normalize_name(box_name)}）"
                        if normalize_name(product) == normalize_name(box_name)
                        else f"品名相近（{product}≈{box_name}）"
                    )
                box_weight = parse_weight(box.get("货重公斤"))
                if weight is not None:
                    if box_weight is None or abs(box_weight - weight) > 0.01:
                        continue
                    reasons.append(f"货重相同（{weight:g}kg）")
                if reasons:
                    candidates.append(self._candidate_from_box(ship, po, box, reasons))
        return candidates

    def find_box_candidates(self, box_no: str) -> list[dict[str, Any]]:
        """按独有箱号精确反查所有发运单外箱（不限候选扫描条件）。"""
        target = str(box_no or "").strip()
        if not target:
            return []
        matches: list[dict[str, Any]] = []
        for ship in store.rows("shipment"):
            po = None
            if ship.get("关联订单"):
                po = store.find_by_field("purchase", "登记编号", str(ship["关联订单"]))
            for box in self._shipment_boxes(ship):
                if box["箱号"] == target:
                    matches.append(self._candidate_from_box(ship, po, box, ["签收证明独有箱号精确匹配"]))
        return matches

    def _no_candidate_reason(self, entry: dict[str, Any]) -> str:
        product = entry.get("药材品种") or "未注明品名"
        weight = parse_weight(entry.get("货重公斤"))
        weight_text = f"{weight:g}kg" if weight is not None else "未注明货重"
        return (f">按品名「{product}」、货重「{weight_text}」扫描已确认发运单的外箱清单，"
                f"没有任何外箱同时满足品名与货重条件；模糊箱码「{entry.get('外箱登记号') or '未提供'}」无法辅助定位")

    def _apply_candidate_scan_result(self, entry: dict[str, Any], *, initial: bool = False) -> None:
        cands = entry.get("候选列表") or []
        settled = entry.get("status") in (STATUS_ADJUDICATED, STATUS_RETURNED)
        if not cands:
            reason = self._no_candidate_reason(entry)
            entry["候选核查说明"] = reason
            if not settled and entry.get("status") != STATUS_WITHDRAWN:
                entry["status"] = STATUS_NO_CANDIDATE
                entry["pending"] = True
                entry["abnormal"] = True
                entry["处理结果"] = f"未找到候选发运单：{reason}；原退货原因保留不变"
                self._log(entry, "候选核查失败", reason)
            return
        entry["候选核查说明"] = f"按品名/货重匹配到 {len(cands)} 张候选发运单"
        ships = "、".join(f"{c['发运单']}（{c['箱号']}）" for c in cands)
        if not settled:
            if len(cands) > 1:
                entry["abnormal"] = True
                entry["处理结果"] = (f"匹配到 {len(cands)} 张同品名同货重候选：{ships}；"
                                    f"箱码模糊不能自动任选，须凭带独有箱号的签收证明唯一核定")
            else:
                entry["处理结果"] = f"匹配到 1 张候选发运单 {ships}；仍需独有箱号证据核定归属"
        if initial:
            self._log(entry, "候选匹配", f"登记时自动扫描候选：{len(cands)} 张（{ships}）")

    # -------------------------------------------------------------- 流转日志
    @staticmethod
    def _log(entry: dict[str, Any], action: str, detail: str, actor: str = "系统") -> None:
        entry.setdefault("流转记录", []).append({
            "时间": now_text(), "动作": action, "操作人": actor, "说明": detail,
        })

    def _open_review_task(self, entry: dict[str, Any], evidence: dict[str, Any] | None,
                          resolved: dict[str, Any] | None, reason: str) -> dict[str, Any]:
        tasks = entry.setdefault("复核任务", [])
        task = {
            "任务编号": f"RV-{len(tasks) + 1:03d}",
            "类型": "依据新材料重新确认",
            "证据编号": (evidence or {}).get("证据编号", ""),
            "目标发运单": (resolved or {}).get("发运单", ""),
            "目标箱号": (resolved or {}).get("箱号", ""),
            "原因": reason,
            "状态": "待处理",
            "创建时间": now_text(),
        }
        tasks.append(task)
        return task

    # -------------------------------------------------------------- 核定
    def _adjudicate(self, entry: dict[str, Any], cand: dict[str, Any],
                    evidence: dict[str, Any] | None, *, mode: str, actor: str,
                    remark: str = "") -> dict[str, Any]:
        claim_no = entry["登记编号"]
        adj = {
            "核定编号": f"ADJ-{claim_no}",
            "核定方式": mode,
            "核定发运单": cand["发运单"],
            "核定箱号": cand["箱号"],
            "核定货重公斤": cand.get("货重公斤") or parse_weight(entry.get("货重公斤")),
            "最终关联订单": cand.get("关联订单") or "",
            "采购商": cand.get("采购商") or "",
            "依据证据编号": (evidence or {}).get("证据编号", "") or str((evidence or {}).get("证据编号", "")),
            "核定人": actor,
            "核定时间": now_text(),
            "说明": remark,
        }
        entry["核定信息"] = adj
        entry["最终关联发运单"] = cand["发运单"]
        entry["最终关联订单"] = adj["最终关联订单"]
        # 顶层跨模块引用与最终核定保持一致（候选仅留在候选快照/申请中）
        entry["关联发运单"] = cand["发运单"]
        entry["关联订单"] = adj["最终关联订单"]
        entry["status"] = STATUS_ADJUDICATED
        entry["pending"] = True   # 尚待发运人员确认实际发运后办理退回
        entry["abnormal"] = False
        entry["证据冲突"] = False
        entry["待人工复核"] = False
        entry["接续状态"] = CONTINUE_AUTO if mode == "自动接续" else CONTINUE_DONE
        app = entry.get("认领申请")
        if isinstance(app, dict):
            app["状态"] = STATUS_ADJUDICATED
            app["接续状态"] = entry["接续状态"]
            app["核定候选"] = cand["发运单"]
            app["核定箱号"] = cand["箱号"]
        for task in entry.get("复核任务", []):
            if task.get("状态") == "待处理":
                task["状态"] = "已完成"
                task["完成时间"] = now_text()
                task["核定发运单"] = cand["发运单"]
        entry["处理结果"] = (f"已核定归属：{cand['发运单']} / 箱号 {cand['箱号']}"
                            f"（订单 {adj['最终关联订单']}，{mode}）；待办理实际退回")
        self._log(entry, "核定归属",
                  f"依据证据 {adj['依据证据编号'] or '人工指认'} 以{mode}核定到 "
                  f"{cand['发运单']}（{cand['箱号']}，订单 {adj['最终关联订单']}）", actor)
        return adj

    def _supporting_evidence(self, entry: dict[str, Any], cand: dict[str, Any],
                             evidence_id: str = "") -> dict[str, Any] | None:
        """找到能把该候选唯一核回的签收证明证据。"""
        evidences = entry.get("证据列表") or []
        if evidence_id:
            ev = next((e for e in evidences if e.get("证据编号") == evidence_id), None)
            if ev and (ev.get("核验结果") or {}).get("结论") == "唯一匹配" \
                    and (ev.get("核验结果") or {}).get("发运单") == cand["发运单"] \
                    and (ev.get("核验结果") or {}).get("箱号") == cand["箱号"]:
                return ev
            return None
        for ev in reversed(evidences):
            result = ev.get("核验结果") or {}
            if result.get("结论") == "唯一匹配" and result.get("发运单") == cand["发运单"] \
                    and result.get("箱号") == cand["箱号"]:
                return ev
        return None

    # -------------------------------------------------------------- 动作分派
    def _run_action(self, entry_id: int, action: str, payload: Any | None = None):
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        raw_action = (action or "").strip()
        canonical = ACTION_ALIASES.get(raw_action)
        if canonical is None:
            return None, (f"动作「{raw_action}」不属于{self.ENTITY}可执行范围；"
                          f"支持：匹配候选、提交待核、司机补证、人工确认、收回待核、办理退回、重新确认")
        values = dict(getattr(payload, "values", None) or {})
        remark = str(getattr(payload, "remark", None) or values.get("备注") or "").strip()
        actor = str(values.get("操作人") or values.get("确认人") or values.get("提交人")
                    or values.get("认领者") or entry.get("负责人") or "退货工作台").strip()
        handler = getattr(self, f"_handle_{canonical}")
        return handler(entry, values, remark, actor)

    def _handle_match(self, entry: dict[str, Any], values: dict[str, Any],
                       remark: str, actor: str):
        entry["候选列表"] = self.scan_candidates(entry.get("药材品种"),
                                                 parse_weight(entry.get("货重公斤")))
        entry["候选核查时间"] = now_text()
        self._apply_candidate_scan_result(entry)
        cands = entry["候选列表"]
        if not cands:
            return entry, f"候选核查完成：没有候选发运单。原因：{entry['候选核查说明']}（原退货原因已保留）"
        self._log(entry, "匹配候选", f"重新扫描得到 {len(cands)} 张候选："
                  + "、".join(c["发运单"] for c in cands), actor)
        hint = "存在多张同品名同重候选，不能自动任选" if len(cands) > 1 else "需独有箱号证据核定"
        return entry, f"候选核查完成：共 {len(cands)} 张候选发运单（{hint}）"

    def _handle_apply(self, entry: dict[str, Any], values: dict[str, Any],
                      remark: str, actor: str):
        if entry.get("status") == STATUS_RETURNED:
            return None, "认领单已办理实际退回，不能再提交待核申请"
        ship_no = str(values.get("候选发运单") or values.get("发运单")
                       or values.get("候选") or "").strip()
        box_no = str(values.get("箱号") or "").strip()
        claimant = str(values.get("认领者") or values.get("申请人")
                       or entry.get("认领人") or "原认领者").strip()
        cands = entry.get("候选列表") or self.scan_candidates(
            entry.get("药材品种"), parse_weight(entry.get("货重公斤")))
        entry["候选列表"] = cands

        app = entry.get("认领申请") if isinstance(entry.get("认领申请"), dict) else {}
        if ship_no:
            cand = next((c for c in cands if c.get("发运单") == ship_no), None)
            if cand is None:
                return None, (f"候选发运单 {ship_no} 不在按品名/货重匹配的候选清单中"
                              f"（当前候选 {[c['发运单'] for c in cands]}），不能提交待核")
            chosen_box = box_no or cand["箱号"]
            if box_no and box_no != cand["箱号"]:
                box_matches = self.find_box_candidates(box_no)
                if not any(m["发运单"] == ship_no for m in box_matches):
                    return None, f"箱号 {box_no} 不属于候选发运单 {ship_no} 的外箱清单"
            app.update({
                "申请编号": app.get("申请编号") or f"APL-{entry['登记编号']}",
                "认领者": claimant,
                "申请候选": ship_no,
                "申请箱号": chosen_box,
                "申请时间": now_text(),
                "状态": STATUS_PENDING_VERIFY,
                "备注": remark,
                "候选快照": cand,
                "接续状态": app.get("接续状态", ""),
            })
            entry["候选快照"] = [dict(c) for c in cands]
            entry["缺发运编号"] = False
            detail = f"{claimant} 提交待核申请，原候选 {ship_no}（箱号 {chosen_box}）"
        else:
            # 缺发运编号：只能登记一条无法指向订单的待核申请，后续可收回
            clue = str(values.get("发运编号") or values.get("发运编号线索")
                       or entry.get("外箱登记号") or "").strip()
            app.update({
                "申请编号": app.get("申请编号") or f"APL-{entry['登记编号']}",
                "认领者": claimant,
                "申请候选": "",
                "申请箱号": "",
                "发运编号线索": clue,
                "申请时间": now_text(),
                "状态": STATUS_PENDING_VERIFY,
                "备注": remark,
                "接续状态": "",
            })
            entry["缺发运编号"] = True
            detail = f"{claimant} 提交待核申请，但缺少可识别的发运编号（线索：{clue or '无'}）"

        entry["认领申请"] = app
        entry["status"] = STATUS_PENDING_VERIFY
        entry["pending"] = True
        entry["abnormal"] = len(cands) > 1 or bool(entry.get("缺发运编号"))
        entry["处理结果"] = "原认领者待核申请办理中，等待独有箱号签收证明核查"
        self._log(entry, "提交待核", detail, claimant)
        if ship_no:
            return entry, f"已由 {claimant} 提交待核申请：候选 {ship_no}（{app['申请箱号']}），待证据核查"
        return entry, "已登记缺少发运编号的待核申请；该申请不能记给任一订单扣减，可在无法补证时收回"

    def _handle_evidence(self, entry: dict[str, Any], values: dict[str, Any],
                         remark: str, actor: str):
        if entry.get("status") == STATUS_RETURNED:
            return None, ("认领单已办理实际退回（终态），新补证仅可走售后核查更正流程；"
                          "本次实退只记一次，不能因新证据回退状态或重复记账")
        box_no = str(values.get("箱号") or values.get("独有箱号") or values.get("箱号") or "").strip()
        if not box_no:
            return None, "司机补证必须提供签收证明上的独有箱号（箱号）"
        ev = {
            "证据编号": f"EV-{len(entry.get('证据列表') or []) + 1:03d}",
            "证据类型": str(values.get("证据类型") or "签收证明"),
            "箱号": box_no,
            "签收人": str(values.get("签收人") or "").strip(),
            "提交人": str(values.get("提交人") or "司机").strip(),
            "提交时间": now_text(),
            "说明": remark,
            "核验结果": {},
        }
        matches = self.find_box_candidates(box_no)
        ev["核验结果"]["匹配箱数"] = len(matches)
        ev["核验结果"]["匹配发运单"] = [m["发运单"] for m in matches]
        entry.setdefault("证据列表", []).append(ev)

        if len(matches) == 1:
            resolved = matches[0]
            name_ok = name_matches(entry.get("药材品种"), resolved.get("药材品种"))
            weight = parse_weight(entry.get("货重公斤"))
            weight_ok = weight is None or resolved.get("货重公斤") is None or \
                abs(resolved["货重公斤"] - weight) <= 0.01
            ev["核验结果"].update({
                "结论": "唯一匹配",
                "发运单": resolved["发运单"],
                "箱号": resolved["箱号"],
                "关联订单": resolved["关联订单"],
                "品名一致": name_ok,
                "货重一致": weight_ok,
            })
            if not (name_ok and weight_ok):
                reason = (f"签收证明箱号 {box_no} 虽唯一指向 {resolved['发运单']}，"
                          f"但箱单品名/货重与认领实物（{entry.get('药材品种')}、"
                          f"{entry.get('货重公斤')}kg）不一致，核查失败")
                entry["核查失败原因"] = reason
                entry["证据冲突"] = True
                entry["待人工复核"] = True
                entry["接续状态"] = CONTINUE_MANUAL
                self._open_review_task(entry, ev, resolved, reason)
                self._log(entry, "补证核查失败", reason, ev["提交人"])
                return entry, f"司机补证已登记（{ev['证据编号']}），但核查失败：{reason}；须到场员工依据新材料重新确认"

            app = entry.get("认领申请") if isinstance(entry.get("认领申请"), dict) else None
            app_candidate = (app or {}).get("申请候选")
            if app and app.get("状态") == STATUS_PENDING_VERIFY and app_candidate \
                    and app_candidate != resolved["发运单"]:
                # 补证唯一核回的候选与原认领者待核申请不一致 -> 冲突，禁止自动选单
                reason = (f"司机签收证明独有箱号 {box_no} 唯一核回 {resolved['发运单']}"
                          f"（{resolved['箱号']}，订单 {resolved['关联订单']}），"
                          f"与原认领者待核申请候选 {app_candidate}"
                          f"（{(app or {}).get('申请箱号', '')}）冲突")
                entry["核查失败原因"] = ""
                entry["证据冲突"] = True
                entry["待人工复核"] = True
                entry["冲突说明"] = reason
                entry["接续状态"] = CONTINUE_MANUAL
                app["接续状态"] = CONTINUE_MANUAL
                app["最新证据编号"] = ev["证据编号"]
                self._open_review_task(entry, ev, resolved, reason)
                entry["status"] = STATUS_PENDING_VERIFY
                entry["pending"] = True
                entry["abnormal"] = True
                entry["处理结果"] = "司机补证与原待核申请候选冲突，须到场员工依据签收证明新材料重新确认"
                self._log(entry, "补证冲突", reason, ev["提交人"])
                return entry, (f"司机补证已登记（{ev['证据编号']}）：{reason}。"
                               f"系统不会在两张同品名同重单中自动任选；签收证据补齐后，"
                               f"该原申请须由到场员工依据新材料重新确认（人工确认），"
                               f"重新确认同一认领只记一次实际退回")

            # 无冲突：独有证据把实物唯一核回候选，原申请自动接续核定
            self._adjudicate(entry, resolved, ev, mode="自动接续",
                             actor="系统（签收证明唯一核验）",
                             remark="签收证明独有箱号与候选外箱精确一致，自动接续")
            return entry, (f"签收证明 {ev['证据编号']} 的独有箱号 {box_no} 唯一核回 "
                          f"{resolved['发运单']}（订单 {resolved['关联订单']}），"
                          f"原申请已自动接续核定；发运人员确认实际发运后可办理实际退回")

        if len(matches) == 0:
            reason = (f"签收证明箱号 {box_no} 未在任何已登记发运单的外箱清单中找到，"
                      f"无法把实物唯一核回候选")
            ev["核验结果"]["结论"] = "未找到箱号"
        else:
            reason = f"箱号 {box_no} 在 {len(matches)} 张发运单中重复出现，不具备唯一性"
            ev["核验结果"]["结论"] = "箱号不唯一"
        entry["核查失败原因"] = reason
        entry["待人工复核"] = True
        entry["接续状态"] = CONTINUE_MANUAL
        self._open_review_task(entry, ev, None, reason)
        if entry.get("status") not in (STATUS_ADJUDICATED, STATUS_RETURNED):
            entry["status"] = STATUS_PENDING_VERIFY if entry.get("认领申请") else STATUS_PENDING_CLAIM
            entry["pending"] = True
            entry["abnormal"] = True
        entry["处理结果"] = f"补证核查失败：{reason}；原退货原因保留"
        self._log(entry, "补证核查失败", reason, ev["提交人"])
        return entry, f"司机补证已登记（{ev['证据编号']}），但核查失败：{reason}；请到场员工核对新材料后重新确认"

    def _handle_manual_confirm(self, entry: dict[str, Any], values: dict[str, Any],
                              remark: str, actor: str):
        if entry.get("status") == STATUS_RETURNED:
            return None, "认领单已记录实际退回，不能再重复核定归属"
        if entry.get("status") == STATUS_ADJUDICATED and entry.get("核定信息"):
            adj = entry["核定信息"]
            return entry, f"认领单已核定归属 {adj['核定发运单']}（{adj.get('核定箱号')}），无需重复核定；可办理实际退回"

        chosen_ship = str(values.get("核定发运单") or values.get("候选发运单")
                          or values.get("发运单") or "").strip()
        chosen_box = str(values.get("核定箱号") or values.get("箱号") or "").strip()
        evidence_id = str(values.get("证据编号") or "").strip()
        confirmer = str(values.get("确认人") or actor).strip()

        cand: dict[str, Any] | None = None
        if chosen_ship:
            cands = entry.get("候选列表") or self.scan_candidates(
                entry.get("药材品种"), parse_weight(entry.get("货重公斤")))
            entry["候选列表"] = cands
            cand = next((c for c in cands if c.get("发运单") == chosen_ship), None)
            if cand is None and chosen_box:
                cand = next((m for m in self.find_box_candidates(chosen_box)
                             if m["发运单"] == chosen_ship), None)
            if cand is None:
                return None, f"核定发运单 {chosen_ship} 不在候选清单或证据匹配范围内，不能核定"
        else:
            for ev in reversed(entry.get("证据列表") or []):
                result = ev.get("核验结果") or {}
                if result.get("结论") == "唯一匹配":
                    cand = self._candidate_from_box(
                        store.find_by_field("shipment", "登记编号", result["发运单"]) or {},
                        store.find_by_field("purchase", "登记编号",
                                            result.get("关联订单") or "") if result.get("关联订单") else None,
                        {"箱号": result.get("箱号"), "品名": entry.get("药材品种"),
                         "货重公斤": entry.get("货重公斤")},
                        ["签收证明独有箱号精确匹配"],
                    )
                    cand["发运单"] = result["发运单"]
                    cand["箱号"] = result.get("箱号")
                    cand["关联订单"] = result.get("关联订单") or cand.get("关联订单", "")
                    evidence_id = evidence_id or ev.get("证据编号", "")
                    break
        if cand is None:
            return None, "人工确认需要指定核定发运单，或先提交带独有箱号的签收证明"

        evidence = self._supporting_evidence(entry, cand, evidence_id)
        if evidence is None:
            return None, (f"候选 {cand['发运单']}（箱号 {cand.get('箱号')}）缺少能把实物"
                          f"唯一核回的签收证明证据；两张同品名同重候选不得仅凭人工选择核定")

        mode = "到场员工依据新材料重新确认" if entry.get("证据冲突") or \
            entry.get("接续状态") == CONTINUE_MANUAL else "到场人工确认"
        self._adjudicate(entry, cand, evidence, mode=mode, actor=confirmer,
                         remark=remark or "到场员工核对签收证明新材料后确认")
        entry["待人工复核"] = False
        entry["证据冲突"] = False
        return entry, (f"到场员工 {confirmer} 已依据证据 {evidence['证据编号']} 的独有箱号 "
                       f"{cand['箱号']} 重新确认，核定归属 {cand['发运单']}（订单 "
                       f"{cand.get('关联订单')}）；发运人员确认实际发运后即可办理退回")

    def _handle_withdraw(self, entry: dict[str, Any], values: dict[str, Any],
                         remark: str, actor: str):
        if entry.get("status") == STATUS_RETURNED:
            return None, "已办退回的认领单不能收回待核"
        if entry.get("status") == STATUS_ADJUDICATED:
            return None, "认领单已核定唯一归属，不能收回；如归属有误请走核查更正流程"
        reason = str(values.get("原因") or values.get("收回原因") or remark
                     or "缺少可识别的发运编号/外箱码，无法核查候选，收回待核申请").strip()
        app = entry.get("认领申请") if isinstance(entry.get("认领申请"), dict) else None
        if app and app.get("状态") == STATUS_PENDING_VERIFY:
            app["状态"] = STATUS_WITHDRAWN
            app["收回时间"] = now_text()
            app["收回原因"] = reason
        entry["status"] = STATUS_WITHDRAWN
        entry["pending"] = False
        entry["abnormal"] = True
        entry["接续状态"] = CONTINUE_WITHDRAWN
        entry["收回原因"] = reason
        entry["收回操作人"] = actor
        entry["收回时间"] = now_text()
        # 关键不变量：收回绝不产生任何订单归属/扣减
        entry["核定信息"] = None
        entry["最终关联发运单"] = ""
        entry["最终关联订单"] = ""
        entry["关联发运单"] = ""
        entry["关联订单"] = ""
        entry["待人工复核"] = False
        entry["证据冲突"] = False
        entry["处理结果"] = f"已收回待核申请：{reason}；认领单与原退货原因保留，未向任何订单扣减"
        self._log(entry, "收回待核", f"操作人 {actor}：{reason}（未记任何订单扣减）", actor)
        return entry, f"已收回待核申请：{reason}。认领单保留原退货原因，不扣减任一订单数量（不产生任何订单扣减）"

    # -------------------------------------------------------------- 实退消费
    def _consume(self, entry: dict[str, Any], values: dict[str, Any],
                 remark: str, actor: str, *, action: str) -> tuple[dict[str, Any] | None, str]:
        existing = entry.get("实退登记")
        if isinstance(existing, dict) and existing:
            existing["重复确认次数"] = int(existing.get("重复确认次数") or 1) + 1
            self._log(entry, "重复确认幂等拦截",
                      f"同一认领单再次触发「{action}」，实退编号 {existing.get('实退编号')} "
                      f"（{existing.get('实退数量')}kg）已存在，只记一次实际退回，不重复扣减", actor)
            return entry, (f"该认领单已记录一次实际退回：{existing.get('实退数量')}kg"
                           f"（{existing.get('实退编号')}，关联 {existing.get('发运单')}）；"
                           f"重新确认同一认领只记一次，本次未重复记账/扣减")

        if entry.get("status") != STATUS_ADJUDICATED or not entry.get("核定信息"):
            return None, (f"认领单尚未核定唯一归属（当前状态：{entry.get('status')}）；"
                          f"只有已核定归属才能办理实际退回，采购可结算数量也只承认已核定归属")
        adj = entry["核定信息"]
        ship_no = adj.get("核定发运单") or entry.get("最终关联发运单")
        ship_rows = store.rows("shipment")
        ship = next((r for r in ship_rows if r.get("登记编号") == ship_no), None)
        if ship is None:
            return None, f"核定发运单 {ship_no} 不存在，无法补记实退"
        if ship.get("status") != "已确认":
            return None, (f"发运单 {ship_no} 当前状态为 {ship.get('status')}；"
                          f"须发运人员确认实际发运后才能办退回")

        qty = parse_weight(values.get("实退数量")) or parse_weight(entry.get("货重公斤")) \
            or parse_weight(adj.get("核定货重公斤"))
        if qty is None or qty <= 0:
            return None, "实退数量无效：请提供大于 0 的实退公斤数"
        ts = now_text()
        rec = {
            "实退编号": f"ACT-{entry['登记编号']}",
            "幂等键": f"return_claim:{entry['登记编号']}:actual-return",
            "实退数量": qty,
            "实退日期": str(values.get("实退日期") or today_text()),
            "发运单": ship_no,
            "关联订单": adj.get("最终关联订单") or entry.get("关联订单") or "",
            "箱号": adj.get("核定箱号") or "",
            "操作人": actor,
            "登记时间": ts,
            "来源动作": action,
            "重复确认次数": 1,
        }
        entry["实退登记"] = rec
        entry.setdefault("实退记录", []).append(dict(rec))
        entry["status"] = STATUS_RETURNED
        entry["pending"] = False
        entry["abnormal"] = False
        entry["处理结果"] = (f"出库发运消费退件认领单补记实退 {qty:g}kg → {ship_no}"
                            f"（{rec['关联订单']}），结算仅按此核定归属扣减一次")
        self._log(entry, "办理实际退回",
                  f"出库发运 {ship_no} 消费认领单，补记实退 {qty:g}kg，实退编号 {rec['实退编号']}", actor)

        # 跨模块同事务补记到发运单（出库发运消费认领单的落点）
        ship.setdefault("退件实退记录", []).append({
            "认领单": entry["登记编号"],
            "实退编号": rec["实退编号"],
            "实退数量": qty,
            "实退日期": rec["实退日期"],
            "发运单": ship_no,
            "关联订单": rec["关联订单"],
            "箱号": rec["箱号"],
            "登记时间": ts,
        })
        store.persist_module_on_active_db("shipment", ship_rows)
        return entry, (f"已消费退件认领单 {entry['登记编号']} 并补记实际退回 {qty:g}kg"
                       f"（实退编号 {rec['实退编号']}），关联发运单 {ship_no}、订单 "
                       f"{rec['关联订单']}；同一认领单再次确认不会重复记账")

    def _handle_consume(self, entry: dict[str, Any], values: dict[str, Any],
                        remark: str, actor: str):
        return self._consume(entry, values, remark, actor, action="办理退回")

    def _handle_reconfirm(self, entry: dict[str, Any], values: dict[str, Any],
                          remark: str, actor: str):
        # 重新确认同一认领：已记实退则幂等返回；已核定则补记；
        # 仍在待核但有新材料/人工决策时，先按人工重新确认核定，再记一次实退。
        if entry.get("实退登记"):
            return self._consume(entry, values, remark, actor, action="重新确认")
        if entry.get("status") == STATUS_ADJUDICATED:
            return self._consume(entry, values, remark, actor, action="重新确认")
        adj_entry, adj_msg = self._handle_manual_confirm(entry, values, remark, actor)
        if adj_entry is None:
            return None, adj_msg
        return self._consume(entry, values, remark, actor, action="重新确认")

    # -------------------------------------------------------------- 工作台/结算
    def workbench(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        counts = {status: 0 for status in self.STATUS_ORDER}
        for row in rows:
            counts[row.get("status", "")] = counts.get(row.get("status", ""), 0) + 1
        reconfirm = [
            {
                "id": r.get("id"), "登记编号": r.get("登记编号"),
                "退货原因": r.get("退货原因"), "药材品种": r.get("药材品种"),
                "货重公斤": r.get("货重公斤"), "状态": r.get("status"),
                "接续状态": r.get("接续状态"), "冲突说明": r.get("冲突说明") or r.get("核查失败原因"),
                "候选发运单": [c["发运单"] for c in (r.get("候选列表") or [])],
                "最新证据": (r.get("证据列表") or [{}])[-1].get("证据编号") if r.get("证据列表") else "",
            }
            for r in rows
            if r.get("待人工复核") or r.get("接续状态") == CONTINUE_MANUAL or r.get("证据冲突")
        ]
        return {
            "summary": {
                "total": len(rows),
                **counts,
                "待人工重新确认": len(reconfirm),
                "候选歧义": sum(1 for r in rows if len(r.get("候选列表") or []) > 1),
                "已记实退": sum(1 for r in rows if r.get("实退登记")),
            },
            "claims": rows,
            "reconfirm": reconfirm,
        }

    def settlement_overview(self, purchase_no: str | None = None) -> list[dict[str, Any]]:
        """采购可结算数量：仅承认已核定归属（已核定/已办退回）的退量。

        待核申请、候选涉及但未核定、无候选、已收回的认领单一律不参与扣减；
        但会按其原申请候选/候选清单把它们列到对应订单的「未承认归属明细」中，
        让采购能看到为什么暂不承认。
        """
        claims = store.rows(self.MODULE)
        recognized_map: dict[str, list[dict[str, Any]]] = {}
        unrecognized_map: dict[str, list[dict[str, Any]]] = {}

        def add_unrecognized(order_no: str, item: dict[str, Any]) -> None:
            if not order_no:
                return
            bucket = unrecognized_map.setdefault(order_no, [])
            if not any(x["认领单"] == item["认领单"] for x in bucket):
                bucket.append(item)

        for claim in claims:
            claim_no = claim.get("登记编号", "")
            adj = claim.get("核定信息")
            final_order = str(claim.get("最终关联订单") or claim.get("关联订单") or "")
            if claim.get("status") in (STATUS_ADJUDICATED, STATUS_RETURNED) and adj and final_order:
                rec = claim.get("实退登记")
                qty = parse_weight(rec.get("实退数量")) if isinstance(rec, dict) else None
                if qty is None:
                    qty = parse_weight(adj.get("核定货重公斤")) or parse_weight(claim.get("货重公斤")) or 0.0
                recognized_map.setdefault(final_order, []).append({
                    "认领单": claim_no,
                    "认领单id": claim.get("id"),
                    "状态": claim.get("status"),
                    "核定方式": adj.get("核定方式"),
                    "核定发运单": claim.get("最终关联发运单") or adj.get("核定发运单"),
                    "核定箱号": adj.get("核定箱号"),
                    "依据证据编号": adj.get("依据证据编号"),
                    "实退数量": qty,
                    "实退已记账": bool(rec),
                    "实退编号": (rec or {}).get("实退编号") if isinstance(rec, dict) else None,
                })
                continue

            # 未核定：收集它通过原申请候选/候选清单触及的所有订单（仅展示，不扣减）
            seen_orders: set[str] = set()
            app = claim.get("认领申请") if isinstance(claim.get("认领申请"), dict) else None
            if app and app.get("申请候选"):
                app_ship = store.find_by_field("shipment", "登记编号", str(app["申请候选"]))
                order_ref = str((app_ship or {}).get("关联订单") or "")
                if order_ref:
                    seen_orders.add(order_ref)
                    add_unrecognized(order_ref, {
                        "认领单": claim_no, "状态": claim.get("status"),
                        "关联方式": f"原待核申请候选 {app.get('申请候选')}"
                                   f"（{app.get('申请箱号') or '无箱号'}）",
                        "处理结果": claim.get("处理结果") or "",
                    })
            for cand in claim.get("候选列表") or []:
                order_ref = str(cand.get("关联订单") or "")
                if order_ref and order_ref not in seen_orders:
                    seen_orders.add(order_ref)
                    add_unrecognized(order_ref, {
                        "认领单": claim_no, "状态": claim.get("status"),
                        "关联方式": f"候选发运单 {cand.get('发运单')}（{cand.get('箱号')}）",
                        "处理结果": claim.get("处理结果") or "",
                    })
            if final_order and final_order not in seen_orders:
                add_unrecognized(final_order, {
                    "认领单": claim_no, "状态": claim.get("status"),
                    "关联方式": "顶层关联", "处理结果": claim.get("处理结果") or "",
                })

        result: list[dict[str, Any]] = []
        for po in store.rows("purchase"):
            order_no = str(po.get("登记编号") or "")
            if purchase_no and order_no != str(purchase_no):
                continue
            ordered = parse_weight(po.get("订购数量")) or 0.0
            recognized = recognized_map.get(order_no, [])
            deducted = round(sum(item["实退数量"] for item in recognized), 3)
            result.append({
                "订单": order_no,
                "采购商": po.get("采购商") or "",
                "药材品种": po.get("药材品种") or "",
                "订购数量": ordered,
                "已核定退量": deducted,
                "可结算数量": round(ordered - deducted, 3),
                "承认归属明细": recognized,
                "未承认归属明细": unrecognized_map.get(order_no, []),
            })
        return result
