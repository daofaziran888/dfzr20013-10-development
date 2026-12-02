<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="beginAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="settlementModules.includes(meta.key)"
              class="link"
              type="button"
              :data-testid="`inspect-${row.id}`"
              @click="inspect(row)"
            >
              对账
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <section v-if="inspected" class="settlement" data-testid="settlement-panel">
      <header class="settlement-head">
        <h3>{{ inspectTitle }}</h3>
        <button class="btn ghost" type="button" data-testid="close-inspect" @click="inspected = null">关闭</button>
      </header>
      <p v-if="inspectError" class="error-text">{{ inspectError }}</p>

      <div v-if="balance" class="stat-row">
        <article class="stat-card">
          <span class="stat-label">分项总额</span>
          <strong class="stat-value">{{ money(balance.分项总额) }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">已付金额</span>
          <strong class="stat-value">{{ money(balance.已付金额) }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">未付余额</span>
          <strong class="stat-value">{{ money(balance.未付金额) }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">已结算</span>
          <strong class="stat-value">{{ money(balance.已结算金额) }}</strong>
        </article>
      </div>

      <div v-if="balance" class="table-scroll"><table class="data-table">
        <thead>
          <tr>
            <th>分项编号</th><th>分项名称</th><th>分项金额</th><th>已付</th><th>未付</th>
            <th>验收状态</th><th>验收资料</th><th>签收凭据</th><th>结算金额</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in balance.分项" :key="item.分项编号">
            <td>{{ item.分项编号 }}</td><td>{{ item.分项名称 }}</td>
            <td>{{ money(item.分项金额) }}</td><td>{{ money(item.已付金额) }}</td>
            <td>{{ money(item.未付金额) }}</td><td>{{ item.验收状态 }}</td>
            <td>{{ item.验收资料 || '—' }}</td><td>{{ item.签收凭据 || '—' }}</td>
            <td>{{ item.结算金额 ? money(item.结算金额) : '—' }}</td>
          </tr>
        </tbody>
      </table></div>

      <template v-if="voucher">
        <h4>费用凭单 {{ voucher.凭单.放行凭单号 }}</h4>
        <div class="stat-row">
          <article class="stat-card">
            <span class="stat-label">凭单放行金额</span>
            <strong class="stat-value">{{ money(voucher.凭单放行金额) }}</strong>
          </article>
          <article class="stat-card">
            <span class="stat-label">当次能付金额</span>
            <strong class="stat-value" data-testid="voucher-payable">{{ money(voucher.当次能付金额) }}</strong>
          </article>
          <article class="stat-card">
            <span class="stat-label">凭单状态</span>
            <strong class="stat-value">{{ voucher.凭单.status }}</strong>
          </article>
        </div>
        <ul v-if="voucher.验收认定变化.length" class="change-list">
          <li v-for="change in voucher.验收认定变化" :key="change">{{ change }}</li>
        </ul>
        <div class="table-scroll"><table class="data-table">
          <thead><tr><th>凭单放行分项</th><th>分项金额</th><th>未付</th><th>验收状态</th></tr></thead>
          <tbody>
            <tr v-for="item in voucher.放行分项" :key="item.分项编号">
              <td>{{ item.分项编号 }} {{ item.分项名称 }}</td>
              <td>{{ money(item.分项金额) }}</td><td>{{ money(item.未付金额) }}</td>
              <td>{{ item.验收状态 }}</td>
            </tr>
          </tbody>
        </table></div>
      </template>

      <template v-if="settlement">
        <h4>本次结算</h4>
        <p data-testid="settlement-summary">
          放行凭单 {{ settlement.本次放行凭单 || '—' }}，
          本次入账 {{ money(settlement.本次入账金额) }}
          <template v-if="settlement.本次付款单">
            （付款单 {{ settlement.本次付款单.付款单号 }}：{{ settlement.本次付款单.办理状态 }}）
          </template>
        </p>
        <div class="table-scroll"><table class="data-table">
          <thead><tr><th>本次入账分项</th><th>分项名称</th><th>入账金额</th></tr></thead>
          <tbody>
            <tr v-for="line in settlement.本次入账明细" :key="line.分项编号">
              <td>{{ line.分项编号 }}</td><td>{{ line.分项名称 }}</td><td>{{ money(line.入账金额) }}</td>
            </tr>
            <tr v-if="!settlement.本次入账明细.length"><td colspan="3" class="empty-state">本次尚未入账</td></tr>
          </tbody>
        </table></div>
        <h4>以前到账记录</h4>
        <div class="table-scroll"><table class="data-table">
          <thead><tr><th>付款单号</th><th>放行凭单号</th><th>本次支付</th><th>已到账</th><th>办理状态</th></tr></thead>
          <tbody>
            <tr v-for="payment in settlement.以前到账记录" :key="payment.付款单号">
              <td>{{ payment.付款单号 }}</td><td>{{ payment.放行凭单号 }}</td>
              <td>{{ money(payment.本次支付金额) }}</td><td>{{ money(payment.已到账金额) }}</td>
              <td>{{ payment.办理状态 }}</td>
            </tr>
            <tr v-if="!settlement.以前到账记录.length"><td colspan="5" class="empty-state">暂无历史到账</td></tr>
          </tbody>
        </table></div>
        <h4>剩余分项</h4>
        <p v-if="!settlement.未付分项.length">全部分项已付清</p>
        <ul v-else class="change-list">
          <li v-for="item in settlement.未付分项" :key="item.分项编号">
            {{ item.分项编号 }} {{ item.分项名称 }} 未付 {{ money(item.未付金额) }}（{{ item.验收状态 }}）
          </li>
        </ul>
      </template>
    </section>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="requiredFields.includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <div v-if="pendingAction" class="modal-backdrop" data-testid="action-modal">
      <form class="modal" @submit.prevent="submitAction">
        <h3>{{ pendingAction.action }} · {{ pendingAction.row.id }}</h3>
        <p class="page-desc">{{ meta.name }}当前状态：{{ pendingAction.row.status }}</p>
        <label v-for="field in pendingAction.fields" :key="field.name" class="create-field">
          <span>{{ field.label }}</span>
          <input
            v-model="actionValues[field.name]"
            :data-testid="`action-field-${field.name}`"
            :required="field.required"
            :placeholder="field.placeholder"
          />
        </label>
        <p v-if="actionHint" class="page-desc">{{ actionHint }}</p>
        <p v-if="actionError" class="error-text">{{ actionError }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="pendingAction = null">取消</button>
          <button class="btn primary" data-testid="submit-action" type="submit" :disabled="acting">
            {{ acting ? '提交中…' : '确认执行' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  loadContractBalance,
  loadSettlement,
  loadVoucher,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import { actionFormFields } from '@/data/action-forms'
import type { ActionFormField } from '@/data/action-forms'
import type {
  ContractBalance,
  SettlementDetail,
  VoucherDetail,
} from '@/data/retention-types'
import type { EntryRow } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const requiredFields = meta.requiredFields ?? meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const pendingAction = ref<{ action: string; row: EntryRow; fields: ActionFormField[] } | null>(null)
const actionValues = ref<Record<string, string>>({})
const actionError = ref('')
const acting = ref(false)
const inspected = ref<EntryRow | null>(null)
const inspectError = ref('')
const balance = ref<ContractBalance | null>(null)
const voucher = ref<VoucherDetail | null>(null)
const settlement = ref<SettlementDetail | null>(null)
const settlementModules = ['contract', 'post_wedding', 'contract_item', 'retention_release', 'retention_payment']
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)
const inspectTitle = computed(() => {
  if (!inspected.value) return ''
  if (meta.key === 'post_wedding') return `收尾结算 · ${inspected.value.id}`
  return `保留款对账 · 合同 ${contractOf(inspected.value)}`
})
const actionHint = computed(() => {
  if (!pendingAction.value) return ''
  if (pendingAction.value.action === '完成结算') {
    return '完成结算会把本次付款请求挂到已办理的尾款放行凭单上，只入账有验收和签收依据的分项。'
  }
  if (pendingAction.value.action === '补验认定') {
    return '补验只重新认定未结算分项；已按上次到账凭据结算的分项不会被改写。'
  }
  return ''
})

function money(value: number | undefined): string {
  return Number(value || 0).toFixed(2)
}

function contractOf(row: EntryRow): string {
  return String(row.合同编号 || row.id)
}

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

function beginAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  const fields = actionFormFields(meta.key, action)
  if (!fields.length) {
    void runAction(action, row, {})
    return
  }
  actionValues.value = Object.fromEntries(fields.map((field) => [field.name, '']))
  actionError.value = ''
  pendingAction.value = { action, row, fields }
}

async function submitAction() {
  if (!pendingAction.value) return
  const { action, row } = pendingAction.value
  const values = Object.fromEntries(
    Object.entries(actionValues.value).filter(([, value]) => String(value ?? '').trim() !== ''),
  )
  acting.value = true
  actionError.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action, values)
    if (!result.ok) throw new Error(result.message)
    pendingAction.value = null
    await reload()
    if (inspected.value) await inspect(inspected.value)
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    acting.value = false
  }
}

async function runAction(action: string, row: EntryRow, values: Record<string, string>) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action, values)
    if (!result.ok) throw new Error(result.message)
    await reload()
    if (inspected.value) await inspect(inspected.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function inspect(row: EntryRow) {
  inspected.value = row
  inspectError.value = ''
  balance.value = null
  voucher.value = null
  settlement.value = null
  try {
    if (meta.key === 'post_wedding') {
      const detail = await loadSettlement(Number(row.id))
      settlement.value = detail
      balance.value = detail
      const releases = detail.放行凭单
      const releaseNo = detail.本次放行凭单 || String(releases[releases.length - 1]?.放行凭单号 ?? '')
      if (releaseNo) {
        voucher.value = await loadVoucher(releaseNo)
      }
      return
    }
    const contractId = Number(contractOf(row))
    balance.value = await loadContractBalance(contractId)
    const rowRelease = String(row.放行凭单号 ?? '')
    const lastRelease = balance.value.放行凭单[balance.value.放行凭单.length - 1]
    const releaseNo = rowRelease || String(lastRelease?.放行凭单号 ?? '')
    if (releaseNo) {
      voucher.value = await loadVoucher(releaseNo)
    }
  } catch (error) {
    inspectError.value = error instanceof Error ? error.message : '对账读取失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
