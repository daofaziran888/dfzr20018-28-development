<template>
  <section class="page claim-page" data-testid="claim-page">
    <header class="page-head">
      <div>
        <h2>退件认领单</h2>
        <p class="page-desc">
          外箱登记号模糊时登记待认领退件：按品名与货重匹配候选发运单；同品名同重的多张候选不得自动任选，
          须凭带独有箱号的签收证明唯一核定。同一认领单的实际退回只记一次，采购可结算数量只承认已核定归属。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-claim-create" type="button" @click="openCreate">
          登记待认领退件
        </button>
        <button class="btn" data-testid="claim-refresh" type="button" :disabled="loading" @click="reloadAll">
          {{ loading ? '刷新中…' : '刷新工作台' }}
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="card in statCards" :key="card.label" class="stat-card">
        <span class="stat-label">{{ card.label }}</span>
        <strong class="stat-value" :class="card.tone">{{ card.value }}</strong>
      </article>
    </div>

    <div v-if="pageError" class="notice error" role="alert" data-testid="claim-page-error">{{ pageError }}</div>

    <!-- 须到场员工依据新材料重新确认的原申请 -->
    <div v-if="wb && wb.reconfirm.length" class="review-banner" data-testid="reconfirm-banner">
      <div class="review-banner-head">
        <strong>⚠ {{ wb.reconfirm.length }} 张原申请在签收证据补齐后仍须到场员工依据新材料重新确认</strong>
      </div>
      <div class="review-banner-list">
        <button
          v-for="item in wb.reconfirm"
          :key="item.id"
          class="review-chip"
          type="button"
          :data-testid="`reconfirm-chip-${item.id}`"
          @click="openDetail(item.id)"
        >
          <span class="mono">{{ item.登记编号 }}</span>
          <span>{{ item.药材品种 }} {{ item.货重公斤 }}kg</span>
          <span class="badge amber">{{ item.接续状态 || '待人工复核' }}</span>
          <span class="review-reason">{{ item.冲突说明 || '新材料与原候选需人工核对' }}</span>
          <span class="link">去重新确认 →</span>
        </button>
      </div>
    </div>

    <div class="table-scroll">
      <table class="data-table claim-table">
        <thead>
          <tr>
            <th>认领单 / 申请日期</th>
            <th>实物（品名 / 货重 / 模糊箱码）</th>
            <th>状态与接续</th>
            <th>候选发运单（原候选）</th>
            <th>最终核定 / 实退</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="row in wb?.claims ?? []"
            :key="String(row.id)"
            :data-testid="`claim-row-${row.id}`"
            :data-status="String(row.status)"
            @click="openDetail(Number(row.id))"
          >
            <td>
              <div class="mono strong">{{ row.登记编号 }}</div>
              <div class="muted small">{{ row.申请日期 || '—' }} · {{ row.认领人 || row.负责人 || '—' }}</div>
            </td>
            <td>
              <div>{{ row.药材品种 }} · {{ row.货重公斤 }}kg</div>
              <div class="muted small box-code" :title="String(row.外箱登记号 ?? '')">{{ row.外箱登记号 || '箱码缺失' }}</div>
            </td>
            <td>
              <span class="badge" :class="statusTone(row.status)">{{ row.status }}</span>
              <div v-if="row.接续状态" class="mt4">
                <span class="badge" :class="continueTone(row.接续状态)">{{ continueLabel(row.接续状态) }}</span>
              </div>
            </td>
            <td>
              <div v-if="row.候选列表?.length" class="cand-list">
                <span v-for="c in row.候选列表" :key="`${c.发运单}-${c.箱号}`" class="cand-chip">
                  {{ c.发运单 }} <span class="mono">{{ c.箱号 }}</span>
                </span>
                <div v-if="row.认领申请?.申请候选" class="muted small">
                  原认领候选：<span class="mono">{{ row.认领申请.申请候选 }}</span>
                </div>
              </div>
              <span v-else class="muted small">{{ row.status === '无候选' ? '无候选（原因已记录）' : '尚未扫描' }}</span>
            </td>
            <td>
              <template v-if="row.最终关联发运单">
                <div class="mono strong">{{ row.最终关联发运单 }}</div>
                <div class="muted small">{{ row.最终关联订单 }}</div>
                <div v-if="row.实退登记" class="mt4">
                  <span class="badge green">已记实退 {{ row.实退登记.实退数量 }}kg ×1</span>
                </div>
                <div v-else-if="row.status === '已核定'" class="mt4"><span class="badge blue">待办实际退回</span></div>
              </template>
              <span v-else class="muted small">未核定归属</span>
            </td>
            <td class="row-actions" @click.stop>
              <button class="link" :data-testid="`claim-detail-${row.id}`" type="button" @click="openDetail(Number(row.id))">
                查看/处理
              </button>
            </td>
          </tr>
          <tr v-if="!wb || !wb.claims.length">
            <td colspan="6" class="empty-state">暂无退件认领单，可先登记外箱码模糊的待认领退件</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 采购可结算数量核查 -->
    <section class="settlement-panel" data-testid="settlement-panel">
      <header class="panel-head">
        <div>
          <h3>采购可结算数量核查</h3>
          <p class="muted small">只承认已经核定的归属：待核申请、候选未核定、无候选、已收回的认领单均不扣减。</p>
        </div>
        <button class="btn ghost" data-testid="settlement-refresh" type="button" :disabled="loading" @click="loadSettlement">
          刷新结算
        </button>
      </header>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>采购订单</th><th>采购商</th><th>品种</th><th>订购数量(kg)</th>
              <th>已核定退量(kg)</th><th>可结算数量(kg)</th><th>承认的认领归属</th><th>未承认（不扣减）</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="s in settlement" :key="s.订单" :data-testid="`settlement-row-${s.订单}`">
              <td class="mono strong">{{ s.订单 }}</td>
              <td>{{ s.采购商 }}</td>
              <td>{{ s.药材品种 }}</td>
              <td>{{ s.订购数量 }}</td>
              <td>{{ s.已核定退量 }}</td>
              <td><strong class="settle-value">{{ s.可结算数量 }}</strong></td>
              <td>
                <div v-for="r in s.承认归属明细" :key="r.认领单" class="ack-chip">
                  <span class="mono">{{ r.认领单 }}</span>
                  {{ r.核定发运单 }}/{{ r.核定箱号 }} · {{ r.实退数量 }}kg
                  <span class="badge" :class="r.实退已记账 ? 'green' : 'blue'">
                    {{ r.实退已记账 ? '实退已记' : '已核定待实退' }}
                  </span>
                </div>
                <span v-if="!s.承认归属明细.length" class="muted small">无</span>
              </td>
              <td>
                <div v-for="u in s.未承认归属明细" :key="`${u.认领单}-${u.关联方式 ?? ''}`" class="unack-chip" :title="u.处理结果">
                  <span class="mono">{{ u.认领单 }}</span>
                  <span class="badge gray">{{ u.状态 }}</span>
                  <span class="muted small">{{ u.关联方式 || u.处理结果 }}</span>
                </div>
                <span v-if="!s.未承认归属明细.length" class="muted small">无</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- 登记新认领单 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="claim-create-modal">
      <form class="modal claim-create-modal" @submit.prevent="submitCreate">
        <h3>登记待认领退件（外箱登记号模糊）</h3>
        <p class="muted small">原退货原因会随认领单永久保留；候选核查失败也不会改写。</p>
        <label class="create-field">
          <span>原退货原因 *</span>
          <textarea v-model="createForm.退货原因" data-testid="claim-create-退货原因" rows="3" required
            placeholder="例如：客户退回党参片一箱，称品相不符；箱码磨损无法扫码，内件党参片复称12kg"></textarea>
        </label>
        <div class="form-grid">
          <label class="create-field">
            <span>药材品种 / 品名 *</span>
            <input v-model="createForm.药材品种" data-testid="claim-create-药材品种" required placeholder="如：党参片" />
          </label>
          <label class="create-field">
            <span>货重公斤 *</span>
            <input v-model="createForm.货重公斤" data-testid="claim-create-货重公斤" required inputmode="decimal" placeholder="如：12" />
          </label>
        </div>
        <label class="create-field">
          <span>外箱登记号（模糊描述 / 残留线索）</span>
          <input v-model="createForm.外箱登记号" data-testid="claim-create-外箱登记号"
            placeholder="如：箱码污损，仅可辨前缀 BX-DS 与尾号疑似07" />
        </label>
        <div class="form-grid">
          <label class="create-field">
            <span>认领人（实物登记人）</span>
            <input v-model="createForm.认领人" data-testid="claim-create-认领人" placeholder="如：仓储当班-李铁柱" />
          </label>
          <label class="create-field">
            <span>退货负责人</span>
            <input v-model="createForm.负责人" data-testid="claim-create-负责人" placeholder="如：售后-郑海燕" />
          </label>
        </div>
        <label class="create-field">
          <span>申请日期</span>
          <input v-model="createForm.申请日期" data-testid="claim-create-申请日期" type="date" />
        </label>
        <div v-if="createNotice" class="notice" :class="createNotice.kind === 'ok' ? 'ok' : 'error'">{{ createNotice.text }}</div>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="claim-create-submit" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '登记并自动匹配候选' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 认领单详情 / 核查处理 -->
    <div v-if="detail" class="modal-backdrop" data-testid="claim-detail-modal" @click.self="closeDetail">
      <div class="modal claim-detail-modal">
        <header class="detail-head">
          <div>
            <h3>
              退件认领单 <span class="mono">{{ detail.登记编号 }}</span>
              <span class="badge" :class="statusTone(detail.status)">{{ detail.status }}</span>
              <span v-if="detail.接续状态" class="badge" :class="continueTone(detail.接续状态)">
                {{ continueLabel(detail.接续状态) }}
              </span>
            </h3>
            <p class="muted small">{{ detail.处理结果 }}</p>
          </div>
          <button class="btn ghost close-btn" type="button" aria-label="关闭" @click="closeDetail">×</button>
        </header>

        <div v-if="detailNotice" class="notice" :class="detailNotice.kind === 'ok' ? 'ok' : 'error'"
          data-testid="claim-action-notice">{{ detailNotice.text }}</div>

        <!-- 原退货原因（保留） -->
        <section class="detail-section">
          <h4>原退货原因（登记后保留，核查失败不改写）</h4>
          <p class="reason-box" data-testid="claim-original-reason">{{ detail.退货原因 }}</p>
          <div class="meta-grid">
            <div><span class="muted">药材品种：</span>{{ detail.药材品种 }}</div>
            <div><span class="muted">货重：</span>{{ detail.货重公斤 }} kg</div>
            <div class="meta-span"><span class="muted">外箱登记号：</span>{{ detail.外箱登记号 || '缺失' }}</div>
            <div><span class="muted">申请日期：</span>{{ detail.申请日期 || '—' }}</div>
            <div><span class="muted">认领人：</span>{{ detail.认领人 || '—' }}</div>
            <div><span class="muted">退货负责人：</span>{{ detail.负责人 || '—' }}</div>
          </div>
        </section>

        <!-- 候选发运单 -->
        <section class="detail-section">
          <div class="section-head">
            <h4>候选发运单（按品名+货重扫描，共 {{ detail.候选列表?.length ?? 0 }} 张）</h4>
            <button class="btn small" :data-testid="`claim-action-${detail.id}-匹配候选`" type="button"
              :disabled="busy === '匹配候选'" @click="runAction('匹配候选')">重新匹配候选</button>
          </div>
          <div v-if="detail.候选列表?.length" class="candidate-grid">
            <label
              v-for="c in detail.候选列表"
              :key="`${c.发运单}-${c.箱号}`"
              class="candidate-card"
              :class="{ selected: selectedShip === c.发运单, original: detail.认领申请?.申请候选 === c.发运单 }"
            >
              <input v-model="selectedShip" type="radio" name="candidate" :value="c.发运单" />
              <div class="cand-title">
                <span class="mono strong">{{ c.发运单 }}</span>
                <span v-if="detail.认领申请?.申请候选 === c.发运单" class="badge amber">原认领候选</span>
              </div>
              <dl class="cand-meta">
                <dt>独有箱号</dt><dd class="mono">{{ c.箱号 }}</dd>
                <dt>品名 / 货重</dt><dd>{{ c.药材品种 }} / {{ c.货重公斤 }}kg</dd>
                <dt>关联订单</dt><dd class="mono">{{ c.关联订单 }}（{{ c.采购商 }}）</dd>
                <dt>发运信息</dt><dd>{{ c.发运日期 }} · {{ c.承运单位 }} · {{ c.发运状态 }}</dd>
                <dt>匹配依据</dt><dd>{{ (c.匹配依据 ?? []).join('；') }}</dd>
              </dl>
            </label>
          </div>
          <p v-else class="muted small reason-box">
            {{ detail.候选核查说明 || '当前没有候选发运单；可补充新材料后重新匹配。' }}
          </p>
          <div class="apply-bar">
            <input v-model="claimant" class="inline-input" data-testid="claim-apply-claimant" placeholder="认领者姓名" />
            <button class="btn primary small"
              :data-testid="`claim-action-${detail.id}-提交待核`" type="button"
              :disabled="busy === '提交待核' || detail.status === '已办退回'"
              @click="submitApply">
              以选中候选提交待核
            </button>
            <button class="btn small"
              :data-testid="`claim-action-${detail.id}-缺编号待核`" type="button"
              :disabled="busy === '提交待核' || detail.status === '已办退回'"
              @click="submitMissingNumberApply">
              缺发运编号登记待核
            </button>
          </div>
        </section>

        <!-- 原认领申请：接续状态 -->
        <section v-if="detail.认领申请" class="detail-section">
          <h4>原认领申请（工作台据此判断接续方式）</h4>
          <div class="application-card" :class="applicationTone(detail.认领申请.接续状态 || detail.认领申请.状态)">
            <div class="app-row">
              <span>申请编号：<span class="mono">{{ detail.认领申请.申请编号 }}</span></span>
              <span>认领者：{{ detail.认领申请.认领者 }}</span>
              <span>申请时间：{{ detail.认领申请.申请时间 }}</span>
              <span class="badge" :class="appStatusTone(detail.认领申请.状态)">{{ detail.认领申请.状态 }}</span>
              <span class="badge" :class="continueTone(detail.认领申请.接续状态 || '')">
                {{ continueLabel(detail.认领申请.接续状态 || '') || '待证据核查' }}
              </span>
            </div>
            <div class="app-row">
              <span>申请候选发运单：<span class="mono strong">{{ detail.认领申请.申请候选 || '（缺发运编号）' }}</span></span>
              <span>申请箱号：<span class="mono">{{ detail.认领申请.申请箱号 || '—' }}</span></span>
              <span v-if="detail.认领申请.发运编号线索">编号线索：{{ detail.认领申请.发运编号线索 }}</span>
            </div>
            <div v-if="detail.认领申请.核定候选" class="app-row">
              <span>最终核定候选：<span class="mono strong">{{ detail.认领申请.核定候选 }}</span>
                / <span class="mono">{{ detail.认领申请.核定箱号 }}</span></span>
            </div>
            <div v-if="detail.认领申请.收回原因" class="app-row error-text">收回原因：{{ detail.认领申请.收回原因 }}</div>
            <div v-if="detail.认领申请.备注" class="muted small">备注：{{ detail.认领申请.备注 }}</div>
          </div>
        </section>

        <!-- 签收证据 / 司机补证 -->
        <section class="detail-section">
          <h4>签收证明与补证（必须含独有箱号，才能唯一核回候选）</h4>
          <div v-if="detail.证据列表?.length" class="evidence-list">
            <article v-for="ev in detail.证据列表" :key="ev.证据编号" class="evidence-card">
              <div class="ev-head">
                <span class="mono strong">{{ ev.证据编号 }}</span>
                <span>{{ ev.证据类型 }}</span>
                <span class="mono">箱号 {{ ev.箱号 }}</span>
                <span class="muted small">{{ ev.提交人 }} · {{ ev.提交时间 }}</span>
                <span class="badge" :class="evidenceTone(ev.核验结果?.结论)">{{ ev.核验结果?.结论 || '已登记' }}</span>
              </div>
              <div v-if="ev.核验结果?.发运单" class="muted small">
                唯一核回：<span class="mono strong">{{ ev.核验结果.发运单 }}</span>
                （订单 {{ ev.核验结果.关联订单 }}，品名一致={{ String(ev.核验结果.品名一致) }}，货重一致={{ String(ev.核验结果.货重一致) }}）
              </div>
              <div v-if="ev.说明" class="muted small">说明：{{ ev.说明 }}</div>
            </article>
          </div>
          <div class="evidence-form">
            <input v-model="evidenceForm.箱号" class="inline-input mono" data-testid="claim-evidence-box"
              placeholder="签收证明上的独有箱号，如 BX-DS-1129-12" />
            <input v-model="evidenceForm.签收人" class="inline-input" placeholder="签收人" />
            <input v-model="evidenceForm.提交人" class="inline-input" placeholder="提交人（司机）" />
            <input v-model="evidenceForm.说明" class="inline-input grow" placeholder="补证说明（可选）" />
            <button class="btn primary small" data-testid="claim-evidence-submit" type="button"
              :disabled="busy === '司机补证' || !evidenceForm.箱号.trim()"
              @click="submitEvidence">
              司机补证 / 提交签收证明
            </button>
          </div>
        </section>

        <!-- 人工确认 / 收回 -->
        <section class="detail-section action-section">
          <h4>到场核定与收回</h4>
          <div class="action-grid">
            <div class="action-box">
              <label class="action-label">到场员工依据新材料人工确认（选定候选须有唯一箱号证据）</label>
              <div class="apply-bar">
                <input v-model="decisionConfirmer" class="inline-input" data-testid="claim-manual-confirmer" placeholder="确认人" />
                <button class="btn primary small"
                  :data-testid="`claim-action-${detail.id}-人工确认`" type="button"
                  :disabled="busy === '人工确认' || detail.status === '已办退回'"
                  @click="manualConfirm">
                  人工确认核定
                </button>
              </div>
            </div>
            <div class="action-box">
              <label class="action-label">缺发运编号 / 无法核查时收回待核（不扣减任何订单）</label>
              <div v-if="!showWithdrawForm" class="apply-bar">
                <button class="btn small danger-ghost"
                  :data-testid="`claim-action-${detail.id}-收回待核`" type="button"
                  :disabled="busy === '收回待核' || ['已核定', '已办退回'].includes(detail.status)"
                  @click="showWithdrawForm = true">
                  收回待核
                </button>
                <span class="muted small">收回后保留原退货原因，不写订单归属</span>
              </div>
              <div v-else class="withdraw-form">
                <textarea v-model="withdrawReason" data-testid="claim-withdraw-reason" rows="2"
                  placeholder="收回原因，如：缺发运编号且无清晰箱码，无法核查候选"></textarea>
                <div class="apply-bar">
                  <button class="btn small" type="button" @click="showWithdrawForm = false">取消</button>
                  <button class="btn danger small" data-testid="claim-withdraw-submit" type="button"
                    :disabled="busy === '收回待核'" @click="withdraw">确认收回</button>
                </div>
              </div>
            </div>
          </div>
        </section>

        <!-- 实退消费 -->
        <section class="detail-section">
          <h4>实际退回（出库发运消费认领单补记实退）</h4>
          <div v-if="detail.实退登记" class="returned-box">
            <div class="app-row">
              <span class="badge green">实际退回已记录（仅一次）</span>
              <span>实退编号：<span class="mono">{{ detail.实退登记.实退编号 }}</span></span>
              <span>实退数量：<strong>{{ detail.实退登记.实退数量 }}kg</strong></span>
              <span>关联发运单：<span class="mono">{{ detail.实退登记.发运单 }}</span></span>
              <span>重复确认次数：{{ detail.实退登记.重复确认次数 ?? 1 }}</span>
            </div>
            <div class="apply-bar">
              <button class="btn small" :data-testid="`claim-action-${detail.id}-重新确认`" type="button"
                :disabled="busy === '重新确认'" @click="runAction('重新确认')">
                重新确认同一认领（幂等，不重复记账）
              </button>
            </div>
          </div>
          <div v-else class="apply-bar consume-bar">
            <input v-model="consumeQty" class="inline-input" data-testid="claim-consume-qty" inputmode="decimal" placeholder="实退数量 kg" />
            <button class="btn primary small" data-testid="claim-consume-submit" type="button"
              :disabled="busy === '办理退回' || detail.status !== '已核定'"
              @click="consume">
              发运人员确认实际发运后办理退回 / 补记实退
            </button>
            <span v-if="detail.status !== '已核定'" class="muted small">
              当前状态「{{ detail.status }}」，须先凭证据核定唯一归属
            </span>
          </div>
        </section>

        <!-- 流转记录 -->
        <section class="detail-section">
          <h4>流转记录</h4>
          <ol class="flow-list" data-testid="claim-flow">
            <li v-for="(ev, idx) in detail.流转记录 ?? []" :key="idx" class="flow-item">
              <span class="flow-time">{{ ev.时间 }}</span>
              <span class="flow-action">{{ ev.动作 }}</span>
              <span class="flow-actor">{{ ev.操作人 }}</span>
              <span class="flow-detail">{{ ev.说明 }}</span>
            </li>
          </ol>
        </section>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'

import {
  claimAction,
  createClaim,
  getClaimDetail,
  getClaimWorkbench,
  getSettlement,
  type ClaimRecord,
  type ClaimWorkbench,
  type SettlementRow,
} from '@/api/claim'

const loading = ref(false)
const wb = ref<ClaimWorkbench | null>(null)
const settlement = ref<SettlementRow[]>([])
const pageError = ref('')

const showCreate = ref(false)
const creating = ref(false)
const createNotice = ref<{ kind: 'ok' | 'err'; text: string } | null>(null)
const createForm = reactive({
  退货原因: '',
  药材品种: '',
  货重公斤: '',
  外箱登记号: '',
  认领人: '',
  负责人: '',
  申请日期: new Date().toISOString().slice(0, 10),
})

const detail = ref<ClaimRecord | null>(null)
const detailNotice = ref<{ kind: 'ok' | 'err'; text: string } | null>(null)
const busy = ref('')
const selectedShip = ref('')
const claimant = ref('')
const decisionConfirmer = ref('到场员工')
const consumeQty = ref('')
const withdrawReason = ref('')
const showWithdrawForm = ref(false)
const evidenceForm = reactive({ 箱号: '', 签收人: '', 提交人: '司机', 说明: '' })

const statCards = computed(() => {
  const s = wb.value?.summary
  return [
    { label: '认领单总数', value: s?.total ?? 0, tone: '' },
    { label: '待核申请', value: s?.待核 ?? 0, tone: 'tone-amber' },
    { label: '须人工重新确认', value: s?.待人工重新确认 ?? 0, tone: 'tone-red' },
    { label: '已核定待办退回', value: s?.已核定 ?? 0, tone: 'tone-blue' },
    { label: '已办退回（实退已记）', value: s?.已办退回 ?? 0, tone: 'tone-green' },
    { label: '无候选 / 已收回', value: (s?.无候选 ?? 0) + (s?.已收回 ?? 0), tone: 'tone-muted' },
  ]
})

function statusTone(status: string): string {
  switch (status) {
    case '已办退回': return 'green'
    case '已核定': return 'blue'
    case '待核': return 'amber'
    case '无候选': return 'red'
    case '已收回': return 'gray'
    default: return 'gray'
  }
}

function continueTone(state: string): string {
  if (state === '自动接续') return 'green'
  if (state === '待人工重新确认') return 'amber'
  if (state === '人工重新确认完成') return 'blue'
  return 'gray'
}

function continueLabel(state: string): string {
  if (state === '自动接续') return '已自动接续'
  if (state === '待人工重新确认') return '须到场员工重新确认'
  if (state === '人工重新确认完成') return '已人工重新确认'
  if (state === '已收回') return '申请已收回'
  return state
}

function appStatusTone(status?: string): string {
  if (status === '已核定') return 'green'
  if (status === '已收回') return 'gray'
  return 'amber'
}

function applicationTone(state?: string): string {
  if (state === '待人工重新确认') return 'conflict'
  if (state === '自动接续' || state === '人工重新确认完成') return 'resolved'
  return ''
}

function evidenceTone(conclusion?: string): string {
  if (conclusion === '唯一匹配') return 'green'
  if (conclusion && conclusion !== '已登记') return 'red'
  return 'gray'
}

async function loadWorkbench() {
  wb.value = await getClaimWorkbench()
}

async function loadSettlement() {
  const data = await getSettlement()
  settlement.value = data.items
}

async function reloadAll() {
  loading.value = true
  pageError.value = ''
  try {
    await Promise.all([loadWorkbench(), loadSettlement()])
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '认领工作台读取失败'
  } finally {
    loading.value = false
  }
}

function openCreate() {
  Object.assign(createForm, {
    退货原因: '', 药材品种: '', 货重公斤: '', 外箱登记号: '',
    认领人: '', 负责人: '', 申请日期: new Date().toISOString().slice(0, 10),
  })
  createNotice.value = null
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  createNotice.value = null
  try {
    const res = await createClaim({ ...createForm })
    if (!res.ok || !res.entry) throw new Error(res.message || '登记失败')
    showCreate.value = false
    await reloadAll()
    await openDetail(Number(res.entry.id))
  } catch (error) {
    createNotice.value = { kind: 'err', text: error instanceof Error ? error.message : '登记失败' }
  } finally {
    creating.value = false
  }
}

async function refreshDetail() {
  if (!detail.value) return
  const data = await getClaimDetail(detail.value.id)
  detail.value = data.claim
  // 选择项保持与最新申请/候选同步
  if (!selectedShip.value) {
    selectedShip.value = data.claim.认领申请?.申请候选 || data.claim.候选列表?.[0]?.发运单 || ''
  }
  if (!claimant.value) claimant.value = data.claim.认领申请?.认领者 || data.claim.认领人 || ''
  if (!consumeQty.value) consumeQty.value = String(data.claim.货重公斤 ?? '')
}

async function openDetail(id: number) {
  pageError.value = ''
  detailNotice.value = null
  try {
    const data = await getClaimDetail(id)
    detail.value = data.claim
    selectedShip.value = data.claim.认领申请?.申请候选 || data.claim.候选列表?.[0]?.发运单 || ''
    claimant.value = data.claim.认领申请?.认领者 || data.claim.认领人 || ''
    consumeQty.value = String(data.claim.货重公斤 ?? '')
    withdrawReason.value = data.claim.收回原因 || ''
    showWithdrawForm.value = data.claim.status === '已收回'
    evidenceForm.箱号 = ''
    evidenceForm.签收人 = ''
    evidenceForm.说明 = ''
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '认领单详情读取失败'
  }
}

function closeDetail() {
  detail.value = null
  detailNotice.value = null
  showWithdrawForm.value = false
}

async function runAction(action: string, values: Record<string, unknown> = {}) {
  if (!detail.value) return
  busy.value = action
  detailNotice.value = null
  try {
    const res = await claimAction(detail.value.id, action, values)
    detailNotice.value = { kind: res.ok ? 'ok' : 'err', text: res.message }
    await Promise.all([refreshDetail(), loadWorkbench(), loadSettlement()])
  } catch (error) {
    detailNotice.value = { kind: 'err', text: error instanceof Error ? error.message : '操作失败' }
  } finally {
    busy.value = ''
  }
}

async function submitApply() {
  if (!selectedShip.value) {
    detailNotice.value = { kind: 'err', text: '请先在候选卡片中选择一张候选发运单' }
    return
  }
  await runAction('提交待核', {
    候选发运单: selectedShip.value,
    认领者: claimant.value || detail.value?.认领人 || '原认领者',
  })
}

async function submitMissingNumberApply() {
  await runAction('提交待核', {
    发运编号: detail.value?.外箱登记号 || '',
    认领者: claimant.value || detail.value?.认领人 || '原认领者',
  })
}

async function submitEvidence() {
  if (!evidenceForm.箱号.trim()) {
    detailNotice.value = { kind: 'err', text: '请填写签收证明上的独有箱号' }
    return
  }
  await runAction('司机补证', { ...evidenceForm })
  evidenceForm.箱号 = ''
  evidenceForm.签收人 = ''
  evidenceForm.说明 = ''
}

async function manualConfirm() {
  const evidenceList = detail.value?.证据列表 ?? []
  const latestEvidence = evidenceList.length ? evidenceList[evidenceList.length - 1].证据编号 : ''
  await runAction('人工确认', {
    核定发运单: selectedShip.value || undefined,
    证据编号: latestEvidence || undefined,
    确认人: decisionConfirmer.value || '到场员工',
  })
}

async function withdraw() {
  if (!withdrawReason.value.trim()) {
    detailNotice.value = { kind: 'err', text: '请填写收回原因（如缺发运编号）' }
    return
  }
  await runAction('收回待核', { 原因: withdrawReason.value, 操作人: decisionConfirmer.value || '退货工作台' })
  showWithdrawForm.value = false
}

async function consume() {
  await runAction('办理退回', {
    实退数量: consumeQty.value || undefined,
    操作人: '发运人员-吴志强',
  })
}

onMounted(reloadAll)
</script>

<style scoped>
.claim-page { max-width: 1480px; }
.mono { font-family: 'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, monospace; }
.strong { font-weight: 700; }
.small { font-size: 12px; }
.muted { color: var(--muted); }
.mt4 { margin-top: 4px; }

.stat-value.tone-amber { color: #b45309; }
.stat-value.tone-red { color: #b42318; }
.stat-value.tone-blue { color: #1d4ed8; }
.stat-value.tone-green { color: #15803d; }
.stat-value.tone-muted { color: var(--muted); }

.badge {
  display: inline-block; padding: 2px 8px; border-radius: 999px;
  font-size: 12px; line-height: 1.7; white-space: nowrap;
  background: #eef2f7; color: #475569; border: 1px solid transparent;
}
.badge.gray { background: #eef2f7; color: #475569; }
.badge.amber { background: #fef3c7; color: #92400e; border-color: #fde68a; }
.badge.blue { background: #dbeafe; color: #1e40af; border-color: #bfdbfe; }
.badge.green { background: #dcfce7; color: #166534; border-color: #bbf7d0; }
.badge.red { background: #fee2e2; color: #991b1b; border-color: #fecaca; }

.notice { border-radius: 8px; padding: 10px 14px; font-size: 13px; margin: 10px 0; }
.notice.ok { background: #ecfdf3; color: #166534; border: 1px solid #bbf7d0; }
.notice.error { background: #fef3f2; color: #b42318; border: 1px solid #fecdca; }

.review-banner {
  background: #fffbeb; border: 1px solid #fcd34d; border-radius: 10px;
  padding: 12px 14px; margin-bottom: 14px;
}
.review-banner-head { color: #92400e; font-size: 14px; margin-bottom: 8px; }
.review-banner-list { display: flex; flex-direction: column; gap: 8px; }
.review-chip {
  display: flex; flex-wrap: wrap; align-items: center; gap: 10px;
  background: #fff; border: 1px solid #fde68a; border-radius: 8px;
  padding: 8px 12px; cursor: pointer; text-align: left; font: inherit;
}
.review-chip:hover { border-color: #d97706; }
.review-reason { color: #92400e; font-size: 12px; flex: 1; min-width: 220px; }

.claim-table td { vertical-align: top; cursor: pointer; }
.claim-table .row-actions { cursor: default; }
.box-code { max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.cand-list { display: flex; flex-direction: column; gap: 4px; }
.cand-chip {
  display: inline-block; background: #f1f5f9; border-radius: 6px;
  padding: 2px 8px; font-size: 12px; width: fit-content;
}

.settlement-panel {
  background: #fff; border: 1px solid var(--border); border-radius: 10px;
  padding: 14px; margin-top: 22px;
}
.panel-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 10px; }
.panel-head h3 { margin: 0; font-size: 17px; }
.settle-value { font-family: 'IBM Plex Mono', monospace; color: #166534; font-size: 15px; }
.ack-chip, .unack-chip { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 12px; margin-bottom: 4px; }
.unack-chip { color: #64748b; }

.form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0 12px; }
.claim-create-modal { width: min(620px, 100%); }
.create-field textarea {
  width: 100%; box-sizing: border-box; border: 1px solid #9eafa4;
  border-radius: 6px; padding: 8px; font: inherit; resize: vertical;
}

.claim-detail-modal {
  width: min(1040px, 96vw); max-height: 92vh; overflow-y: auto;
  padding: 22px 26px;
}
.detail-head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; }
.detail-head h3 { margin: 0 0 6px; font-size: 20px; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.close-btn { min-height: 36px; padding: 4px 12px; font-size: 18px; line-height: 1; }
.detail-section { border-top: 1px solid var(--border); padding-top: 14px; margin-top: 16px; }
.detail-section h4 { margin: 0 0 10px; font-size: 15px; color: #173c32; }
.section-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.section-head h4 { margin: 0; }
.btn.small { min-height: 32px; padding: 4px 12px; font-size: 13px; }
.btn.danger { background: #b42318; border-color: #b42318; color: #fff; }
.btn.danger-ghost { color: #b42318; border-color: #fecdca; background: #fff; }

.reason-box {
  background: #f6f8f4; border-left: 4px solid #708c70; border-radius: 6px;
  padding: 10px 12px; margin: 0 0 10px; font-size: 13px; line-height: 1.7;
}
.meta-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px 14px; font-size: 13px; }
.meta-span { grid-column: span 2; }

.candidate-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; }
.candidate-card {
  display: block; border: 1.5px solid var(--border); border-radius: 10px;
  padding: 12px; cursor: pointer; background: #fbfcfb; transition: border-color .15s, box-shadow .15s;
}
.candidate-card:hover { border-color: #708c70; }
.candidate-card.selected { border-color: #175849; box-shadow: 0 0 0 3px rgb(23 88 73 / 12%); background: #f2f8f4; }
.candidate-card.original { border-style: dashed; }
.cand-title { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; font-size: 14px; }
.cand-meta { margin: 0; display: grid; grid-template-columns: 86px 1fr; gap: 4px 8px; font-size: 12px; }
.cand-meta dt { color: var(--muted); }
.cand-meta dd { margin: 0; word-break: break-all; }

.apply-bar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 10px; }
.inline-input {
  border: 1px solid #9eafa4; border-radius: 6px; padding: 7px 10px;
  font: inherit; font-size: 13px; min-width: 150px;
}
.inline-input.grow { flex: 1; min-width: 180px; }

.application-card { border: 1px solid var(--border); border-radius: 10px; padding: 12px; background: #fbfcfb; display: flex; flex-direction: column; gap: 8px; }
.application-card.conflict { border-color: #fcd34d; background: #fffbeb; }
.application-card.resolved { border-color: #bbf7d0; background: #f6fef9; }
.app-row { display: flex; flex-wrap: wrap; gap: 8px 18px; font-size: 13px; align-items: center; }

.evidence-list { display: flex; flex-direction: column; gap: 8px; margin-bottom: 10px; }
.evidence-card { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; background: #fbfcfb; display: flex; flex-direction: column; gap: 4px; }
.ev-head { display: flex; flex-wrap: wrap; gap: 8px 14px; align-items: center; font-size: 13px; }
.evidence-form { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }

.action-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.action-box { border: 1px solid var(--border); border-radius: 10px; padding: 12px; background: #fbfcfb; }
.action-label { display: block; font-size: 13px; color: #344e40; margin-bottom: 8px; font-weight: 600; }
.withdraw-form textarea { width: 100%; box-sizing: border-box; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px; font: inherit; resize: vertical; }

.returned-box { border: 1px solid #bbf7d0; background: #f6fef9; border-radius: 10px; padding: 12px; }
.consume-bar .inline-input { width: 160px; }

.flow-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 0; }
.flow-item {
  display: grid; grid-template-columns: 150px 110px 120px 1fr; gap: 10px;
  padding: 8px 4px; border-bottom: 1px solid #f0f2f5; font-size: 12px; align-items: baseline;
}
.flow-time { color: var(--muted); font-family: 'IBM Plex Mono', monospace; }
.flow-action { font-weight: 700; color: #173c32; }
.flow-actor { color: #475569; }
.flow-detail { color: #334155; line-height: 1.6; }

@media (max-width: 900px) {
  .meta-grid { grid-template-columns: 1fr; }
  .meta-span { grid-column: span 1; }
  .action-grid, .form-grid { grid-template-columns: 1fr; }
  .flow-item { grid-template-columns: 1fr; gap: 2px; }
  .claim-detail-modal { padding: 16px; }
}
</style>
