<template>
  <section class="purchase-settlement" data-testid="purchase-settlement-panel">
    <header class="ps-head">
      <h3>可结算数量（退件归属核定口径）</h3>
      <button class="btn ghost small" type="button" :disabled="loading" @click="load">
        {{ loading ? '刷新中…' : '刷新' }}
      </button>
    </header>
    <p class="ps-note">采购结算只承认退件认领单中「已核定 / 已办退回」的归属；待核申请、候选未核定、无候选、已收回均不扣减。</p>
    <p v-if="error" class="error-text" role="alert">{{ error }}</p>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>采购订单</th><th>采购商</th><th>品种</th>
            <th>订购数量(kg)</th><th>已核定退量(kg)</th><th>可结算数量(kg)</th><th>核定认领单</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="row.订单" :data-testid="`purchase-settlement-row-${row.订单}`">
            <td class="mono">{{ row.订单 }}</td>
            <td>{{ row.采购商 }}</td>
            <td>{{ row.药材品种 }}</td>
            <td>{{ row.订购数量 }}</td>
            <td>{{ row.已核定退量 }}</td>
            <td><strong class="settle-num">{{ row.可结算数量 }}</strong></td>
            <td>
              <span v-for="ack in row.承认归属明细" :key="ack.认领单" class="ack-tag">
                {{ ack.认领单 }}：{{ ack.实退数量 }}kg{{ ack.实退已记账 ? '（实退已记）' : '（已核定）' }}
              </span>
              <span v-if="!row.承认归属明细.length" class="muted">无已核定退件</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { getSettlement, type SettlementRow } from '@/api/claim'

const rows = ref<SettlementRow[]>([])
const loading = ref(false)
const error = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await getSettlement()
    rows.value = data.items
  } catch (e) {
    error.value = e instanceof Error ? e.message : '可结算数量读取失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.purchase-settlement {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
  margin: 14px 0 18px;
}
.ps-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.ps-head h3 { margin: 0; font-size: 16px; color: #173c32; }
.ps-note { color: var(--muted); font-size: 12px; margin: 6px 0 10px; }
.btn.small { min-height: 32px; padding: 4px 12px; font-size: 13px; }
.mono { font-family: 'IBM Plex Mono', ui-monospace, monospace; }
.muted { color: var(--muted); }
.settle-num { font-family: 'IBM Plex Mono', monospace; color: #166534; font-size: 15px; }
.ack-tag {
  display: inline-block; margin: 0 6px 4px 0; padding: 2px 8px;
  background: #dcfce7; color: #166534; border-radius: 999px; font-size: 12px;
}
</style>
