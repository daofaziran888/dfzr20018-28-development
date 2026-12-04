/** 退件认领单工作台接口：聚合视图、场景动作与采购可结算数量。 */
import { fetchJson, postJson } from './client'
import type { ActionResult, EntryRow } from '@/data/types'

export type ClaimCandidate = {
  发运单id?: number
  发运单?: string
  发运批次?: string
  发运日期?: string
  承运单位?: string
  收货地址?: string
  发运负责人?: string
  发运状态?: string
  关联订单?: string
  采购商?: string
  订单品种?: string
  箱号?: string
  箱内批次?: string
  药材品种?: string
  货重公斤?: number | null
  匹配依据?: string[]
}

export type ClaimEvidenceResult = {
  结论?: string
  匹配箱数?: number
  匹配发运单?: string[]
  发运单?: string
  箱号?: string
  关联订单?: string
  品名一致?: boolean
  货重一致?: boolean
}

export type ClaimEvidence = {
  证据编号: string
  证据类型?: string
  箱号: string
  签收人?: string
  提交人?: string
  提交时间?: string
  说明?: string
  核验结果?: ClaimEvidenceResult
}

export type ClaimApplication = {
  申请编号?: string
  认领者?: string
  申请候选?: string
  申请箱号?: string
  发运编号线索?: string
  申请时间?: string
  状态?: string
  备注?: string
  接续状态?: string
  核定候选?: string
  核定箱号?: string
  最新证据编号?: string
  候选快照?: ClaimCandidate
  收回时间?: string
  收回原因?: string
}

export type ClaimAdjudication = {
  核定编号?: string
  核定方式?: string
  核定发运单?: string
  核定箱号?: string
  核定货重公斤?: number | null
  最终关联订单?: string
  采购商?: string
  依据证据编号?: string
  核定人?: string
  核定时间?: string
  说明?: string
}

export type ActualReturnRecord = {
  实退编号: string
  幂等键?: string
  实退数量: number
  实退日期?: string
  发运单: string
  关联订单?: string
  箱号?: string
  操作人?: string
  登记时间?: string
  来源动作?: string
  重复确认次数?: number
}

export type ClaimFlowEvent = {
  时间: string
  动作: string
  操作人: string
  说明: string
}

export type ClaimRecord = EntryRow & {
  单据类型?: string
  登记编号: string
  退货原因: string
  药材品种: string
  货重公斤: number | string
  外箱登记号?: string
  申请日期?: string
  认领人?: string
  负责人?: string
  接续状态?: string
  处理结果?: string
  候选核查说明?: string
  最终关联发运单?: string
  最终关联订单?: string
  关联发运单?: string
  关联订单?: string
  候选列表: ClaimCandidate[]
  候选快照?: ClaimCandidate[]
  认领申请?: ClaimApplication | null
  证据列表: ClaimEvidence[]
  复核任务?: Array<Record<string, unknown>>
  核定信息?: ClaimAdjudication | null
  实退登记?: ActualReturnRecord | null
  实退记录?: ActualReturnRecord[]
  流转记录?: ClaimFlowEvent[]
  证据冲突?: boolean
  待人工复核?: boolean
  缺发运编号?: boolean
  核查失败原因?: string
  冲突说明?: string
  收回原因?: string
  收回操作人?: string
  收回时间?: string
}

export type ReconfirmItem = {
  id: number
  登记编号: string
  退货原因: string
  药材品种: string
  货重公斤: number | string
  状态: string
  接续状态: string
  冲突说明?: string
  候选发运单: string[]
  最新证据?: string
}

export type ClaimWorkbench = {
  summary: Record<string, number> & {
    total: number
    待认领: number
    待核: number
    已核定: number
    已办退回: number
    无候选: number
    已收回: number
    待人工重新确认: number
    候选歧义: number
    已记实退: number
  }
  claims: ClaimRecord[]
  reconfirm: ReconfirmItem[]
}

export type SettlementRecognized = {
  认领单: string
  认领单id?: number
  状态: string
  核定方式?: string
  核定发运单?: string
  核定箱号?: string
  依据证据编号?: string
  实退数量: number
  实退已记账: boolean
  实退编号?: string | null
}

export type SettlementUnrecognized = {
  认领单: string
  状态: string
  关联方式?: string
  处理结果?: string
}

export type SettlementRow = {
  订单: string
  采购商: string
  药材品种: string
  订购数量: number
  已核定退量: number
  可结算数量: number
  承认归属明细: SettlementRecognized[]
  未承认归属明细: SettlementUnrecognized[]
}

export type ClaimActionResult = ActionResult & { entry?: ClaimRecord | null }

export function getClaimWorkbench(): Promise<ClaimWorkbench> {
  return fetchJson<ClaimWorkbench>('/api/return_claim/workbench')
}

export function getClaimDetail(id: number): Promise<{
  claim: ClaimRecord
  settlement: SettlementRow | null
  settlement_all: SettlementRow[]
}> {
  return fetchJson(`/api/return_claim/${id}/detail`)
}

export function getSettlement(): Promise<{ items: SettlementRow[]; count: number }> {
  return fetchJson('/api/purchase/settlement')
}

export function createClaim(values: Record<string, string | number>): Promise<ClaimActionResult> {
  return postJson<ClaimActionResult>('/api/return_claim', { values })
}

/** 通用动作入口：action 为后端动作名，values 携带候选/箱号/确认人/实退数量等参数。 */
export function claimAction(
  id: number,
  action: string,
  values: Record<string, unknown> = {},
): Promise<ClaimActionResult> {
  return postJson<ClaimActionResult>(`/api/return_claim/${id}/actions`, { action, values })
}
