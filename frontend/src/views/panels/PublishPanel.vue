<template>
  <section class="page" data-module="publish">
    <header class="page-head">
      <div>
        <h2>数字发布</h2>
        <p class="page-desc">
          按扫描页验收清单确认实际刊行范围：只有已验收扫描页可刊行，待复核替换图不静默顶替原来源。
        </p>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">数字版本总数</span>
        <strong class="stat-value">{{ publications.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已确认刊行</span>
        <strong class="stat-value">{{ publications.filter((p) => p.status === '已确认').length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">草稿/待确认</span>
        <strong class="stat-value">{{ publications.filter((p) => p.status !== '已确认' && p.status !== '已撤回').length }}</strong>
      </article>
    </div>

    <!-- 刊行申请评估 -->
    <div class="workflow-card">
      <h3>刊行申请受理评估</h3>
      <form class="analysis-form" @submit.prevent="runEvaluation">
        <label>
          古籍编号
          <select v-model="bookCode" data-testid="publish-book" @change="onBookChange">
            <option v-for="book in books" :key="String(book['馆藏编号'])" :value="book['馆藏编号']">
              {{ book['馆藏编号'] }} · {{ book['书名'] }}
            </option>
          </select>
        </label>
        <label>
          刊行页号（逗号分隔，如 5,6,7,8,9,10）
          <input v-model="pageInput" data-testid="publish-pages" placeholder="5-10 或 5,6,7" />
        </label>
        <button class="btn primary" type="submit" data-testid="publish-evaluate">评估受理</button>
        <button class="btn ghost" type="button" @click="loadCatalog">读取验收清单</button>
      </form>

      <div v-if="catalog" class="catalog-summary">
        <span>可刊行页数：<strong>{{ catalog.可刊行页数 }}</strong></span>
        <span>存在待复核替换来源的页：<strong>{{ catalog.待复核页数 }}</strong></span>
      </div>

      <div v-if="evaluation" class="evaluation" data-testid="evaluation">
        <p :class="evaluation.可否办理 ? 'ok-text' : 'error-text'">
          受理结论：{{ evaluation.可否办理 ? '可继续办理刊行' : '不能直接刊行，须等待补核或明确版本' }}
        </p>
        <p class="page-desc">{{ evaluation.提示 }}</p>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th>页号</th><th>判定</th><th>原因</th><th>已验收可刊行版本</th><th>待复核替换来源</th><th>拟采用</th></tr>
            </thead>
            <tbody>
              <tr v-for="line in evaluation.逐页结论" :key="line.页号" :data-decision="line.判定">
                <td>{{ line.页号 }}</td>
                <td><span class="badge" :class="decisionClass(line.判定)">{{ line.判定 }}</span></td>
                <td>{{ line.原因 }}</td>
                <td>
                  <label v-if="line.可刊行版本.length > 1" class="version-pick">
                    <select
                      :value="pickedVersion(line.页号) ?? ''"
                      @change="pickVersion(line.页号, ($event.target as HTMLSelectElement).value)"
                    >
                      <option v-for="version in line.可刊行版本" :key="version.扫描页ID" :value="version.扫描页ID">
                        {{ version.批次编号 }} · {{ version.图像标识 }}
                      </option>
                    </select>
                  </label>
                  <span v-else-if="line.可刊行版本.length === 1">
                    {{ line.可刊行版本[0].批次编号 }} · {{ line.可刊行版本[0].图像标识 }}
                  </span>
                  <span v-else class="error-text">无</span>
                </td>
                <td>
                  <span v-for="version in line.待复核来源" :key="version.扫描页ID" class="badge badge-待复核">
                    {{ version.批次编号 }} · {{ version.图像标识 }}
                  </span>
                  <span v-if="!line.待复核来源.length">—</span>
                </td>
                <td>
                  <span v-if="line.拟采用">{{ line.拟采用.批次编号 }} · {{ line.拟采用.图像标识 }}</span>
                  <span v-else class="error-text">不可刊行</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <form class="analysis-form" @submit.prevent="doSubmit">
          <label>
            开放范围
            <input v-model="submitValues.开放范围" placeholder="馆内阅览" required />
          </label>
          <label>
            文件大小
            <input v-model="submitValues.文件大小" placeholder="1.8GB" required />
          </label>
          <label>
            发布平台
            <input v-model="submitValues.发布平台" placeholder="馆藏数字平台" />
          </label>
          <label>
            发布人
            <input v-model="submitValues.发布人" required />
          </label>
          <button class="btn primary" type="submit" :disabled="!evaluation.可否办理" data-testid="publish-submit">
            确认范围并提交刊行
          </button>
        </form>
      </div>
    </div>

    <!-- 数字版本列表与证据回查 -->
    <div class="workflow-card">
      <h3>刊行版本与证据回查</h3>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th v-for="column in meta.fields" :key="column">{{ column }}</th>
              <th>当前状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in publications" :key="String(row.id)" :data-status="String(row.status)">
              <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
              <td>{{ row.status }}</td>
              <td class="row-actions">
                <button
                  v-for="action in meta.actions"
                  :key="action"
                  class="link"
                  type="button"
                  @click="runAction(action, row)"
                >
                  {{ action }}
                </button>
                <button class="link" type="button" :data-testid="`evidence-${row.id}`" @click="openEvidence(Number(row.id))">
                  回查扫描页清单
                </button>
              </td>
            </tr>
            <tr v-if="!publications.length">
              <td :colspan="meta.fields.length + 2" class="empty-state">暂无数字版本</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <footer class="page-foot">
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
      <span v-if="noticeMessage" class="ok-text">{{ noticeMessage }}</span>
    </footer>

    <!-- 证据快照弹窗 -->
    <div v-if="evidence" class="modal-backdrop" data-testid="evidence-modal">
      <div class="modal modal-wide">
        <h3>刊行证据快照 · 数字版本 {{ evidence['数字版本ID'] }}</h3>
        <p class="page-desc">{{ evidence['说明'] }}</p>
        <p>刊行页范围：{{ evidence['刊行页范围'] }}</p>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr><th>页号</th><th>刊行采用批次</th><th>图像标识</th><th>分辨率</th><th>来源类型</th><th>当前状态</th><th>证据是否被改写</th></tr>
            </thead>
            <tbody>
              <tr v-for="item in evidence['当前对照'] ?? []" :key="item.刊行采用.扫描页ID">
                <td>{{ item.刊行采用.页号 }}</td>
                <td>{{ item.刊行采用.批次编号 }}</td>
                <td>{{ item.刊行采用.图像标识 }}</td>
                <td>{{ item.刊行采用.分辨率 }}</td>
                <td>{{ item.刊行采用.来源类型 }}</td>
                <td>
                  <span class="badge" :class="item.当前状态.状态 === '已验收' ? 'badge-通过' : 'badge-待复核'">
                    {{ item.当前状态.状态 }}
                  </span>
                </td>
                <td>{{ item.证据是否被改写 ? '是' : '否（快照冻结）' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="evidence = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import { listEntries, moduleMeta, runAction as applyAction } from '@/api/backend-service'
import {
  evaluatePublication,
  fetchEligiblePages,
  fetchPublicationEvidence,
  submitPublication,
  type EligiblePage,
  type Evaluation,
} from '@/api/scan-publish'
import type { EntryRow } from '@/data/types'

const meta = moduleMeta('publish')

const books = ref<EntryRow[]>([])
const publications = ref<EntryRow[]>([])
const bookCode = ref('BK-0001')
const pageInput = ref('')
const catalog = ref<{ pages: EligiblePage[]; 可刊行页数: number; 待复核页数: number } | null>(null)
const evaluation = ref<Evaluation | null>(null)
const explicitPicks = ref<Record<number, number>>({})
const evidence = ref<Record<string, any> | null>(null)
const errorMessage = ref('')
const noticeMessage = ref('')
const submitValues = ref({ 开放范围: '馆内阅览', 文件大小: '', 发布平台: '馆藏数字平台', 发布人: '' })

function parsePages(input: string): number[] {
  const pages = new Set<number>()
  for (const token of input.split(/[,，]/).map((t) => t.trim()).filter(Boolean)) {
    const rangeMatch = token.match(/^(\d+)\s*-\s*(\d+)$/)
    if (rangeMatch) {
      const start = Number(rangeMatch[1])
      const end = Number(rangeMatch[2])
      for (let page = Math.min(start, end); page <= Math.max(start, end); page += 1) pages.add(page)
    } else if (/^\d+$/.test(token)) {
      pages.add(Number(token))
    }
  }
  return [...pages].sort((a, b) => a - b)
}

async function onBookChange() {
  catalog.value = null
  evaluation.value = null
  explicitPicks.value = {}
  await loadCatalog()
}

async function loadCatalog() {
  errorMessage.value = ''
  try {
    catalog.value = await fetchEligiblePages(bookCode.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '验收清单读取失败'
  }
}

async function runEvaluation() {
  errorMessage.value = ''
  const pages = parsePages(pageInput.value)
  if (!pages.length) {
    errorMessage.value = '请输入至少一个刊行页号'
    return
  }
  try {
    evaluation.value = await evaluatePublication(bookCode.value, pages, explicitPicks.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '受理评估失败'
  }
}

function pickedVersion(pageNo: number): number | undefined {
  return explicitPicks.value[pageNo]
}

function pickVersion(pageNo: number, scanPageId: string) {
  explicitPicks.value = { ...explicitPicks.value, [pageNo]: Number(scanPageId) }
  void runEvaluation()
}

function decisionClass(decision: string): string {
  if (decision === '可刊行') return 'badge-通过'
  if (decision === '待选择') return 'badge-跳过'
  return 'badge-失败'
}

async function doSubmit() {
  if (!evaluation.value) return
  errorMessage.value = ''
  noticeMessage.value = ''
  const pages = evaluation.value.逐页结论.map((line) => line.页号)
  const result = await submitPublication({
    古籍编号: bookCode.value,
    刊行页号: pages,
    选定扫描页: explicitPicks.value,
    ...submitValues.value,
  })
  if (!result.ok) {
    errorMessage.value = result.message
    return
  }
  noticeMessage.value = result.message
  evaluation.value = null
  await reloadPublications()
}

async function openEvidence(entryId: number) {
  errorMessage.value = ''
  try {
    evidence.value = await fetchPublicationEvidence(entryId)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '证据回查失败'
  }
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  const result = await applyAction(meta.key, Number(row.id), action)
  if (!result.ok) {
    errorMessage.value = result.message
    return
  }
  await reloadPublications()
}

async function reloadPublications() {
  publications.value = (await listEntries(meta.key)).items
}

onMounted(async () => {
  const allBooks = (await listEntries('book')).items
  books.value = allBooks.filter((b) => b.status === '已确认')
  await reloadPublications()
  await loadCatalog()
})
</script>
