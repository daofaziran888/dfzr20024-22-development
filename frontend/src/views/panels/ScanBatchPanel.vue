<template>
  <section class="page" data-module="scan_batch">
    <header class="page-head">
      <div>
        <h2>扫描批次</h2>
        <p class="page-desc">选择扫描批导入扫描页清单，取得逐页列出验收结果的扫描页验收清单。</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记扫描批
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">扫描批次总数</span>
        <strong class="stat-value">{{ rows.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已确认扫描批</span>
        <strong class="stat-value">{{ rows.filter((r) => r.status === '已确认').length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">含批次编号</span>
        <strong class="stat-value">{{ rows.filter((r) => r['批次编号']).length }}</strong>
      </article>
    </div>

    <div class="table-scroll">
      <table class="data-table">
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
              <button class="link" type="button" :data-testid="`import-${row.id}`" @click="openImport(row)">
                导入扫描页清单
              </button>
              <button
                v-for="action in meta.actions"
                :key="action"
                class="link"
                type="button"
                @click="runAction(action, row)"
              >
                {{ action }}
              </button>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td :colspan="meta.fields.length + 2" class="empty-state">暂无扫描批次，可先登记</td>
          </tr>
        </tbody>
      </table>
    </div>

    <footer class="page-foot">
      <span>共 {{ rows.length }} 个扫描批</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>

    <!-- 登记扫描批 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记扫描批</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" type="submit">确认登记</button>
        </div>
      </form>
    </div>

    <!-- 导入清单 -->
    <div v-if="importTarget" class="modal-backdrop" data-testid="import-modal">
      <div class="modal modal-wide">
        <h3>导入扫描页清单 · {{ importTarget['批次编号'] || `扫描批${importTarget.id}` }}</h3>
        <p class="page-desc">
          归属古籍 {{ importTarget['古籍编号'] }}，登记分辨率 {{ importTarget['分辨率'] }}。
          清单须含列：古籍编号、页号、图像标识、分辨率；同页两份扫描保留各自批次来源。
        </p>

        <div v-if="!lastResult" class="import-form">
          <label class="create-field">
            <span>操作员</span>
            <input v-model="operator" data-testid="import-operator" />
          </label>
          <label class="create-field">
            <span>清单文件（CSV，UTF-8）</span>
            <input ref="fileInput" type="file" accept=".csv,text/csv" data-testid="import-file" @change="onFileChange" />
          </label>
          <div class="page-actions">
            <button class="btn" type="button" @click="importTarget = null">取消</button>
            <button class="btn primary" type="button" :disabled="!selectedFile || uploading" data-testid="import-submit" @click="doImport">
              {{ uploading ? '导入中…' : '上载并校验' }}
            </button>
          </div>
        </div>

        <div v-else class="import-result">
          <p :class="lastResult.ok ? 'ok-text' : 'error-text'" data-testid="import-message">
            {{ lastResult.message }}
          </p>
          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr>
                  <th v-for="col in lineColumns" :key="col">{{ col }}</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="line in lastResult.entry?.rows ?? []" :key="line.行号" :data-result="line.结果">
                  <td v-for="col in lineColumns" :key="col">
                    <span v-if="col === '结果'" class="badge" :class="`badge-${line.结果}`">{{ line[col] }}</span>
                    <template v-else>{{ line[col] ?? '' }}</template>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <div class="page-actions">
            <button class="btn" type="button" @click="downloadResult(lastResult!.entry!.id)">
              下载验收明细 CSV
            </button>
            <button class="btn ghost" type="button" @click="resetImport">继续导入</button>
            <button class="btn primary" type="button" @click="closeImport">完成</button>
          </div>
        </div>

        <section v-if="history.length" class="import-history">
          <h4>本批历次导入</h4>
          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr><th>导入时间</th><th>文件</th><th>状态</th><th>通过</th><th>待复核</th><th>跳过</th><th>失败</th><th>操作</th></tr>
              </thead>
              <tbody>
                <tr v-for="event in history" :key="event.id">
                  <td>{{ event['导入时间'] }}</td>
                  <td>{{ event['文件名'] }}</td>
                  <td><span class="badge" :class="`badge-${event['状态']}`">{{ event['状态'] }}</span></td>
                  <td>{{ event['成功数'] }}</td>
                  <td>{{ event['待复核数'] }}</td>
                  <td>{{ event['跳过数'] }}</td>
                  <td>{{ event['失败数'] }}</td>
                  <td><button class="link" type="button" @click="downloadResult(event.id)">下载明细</button></td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  createEntry,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import {
  downloadImportResult,
  listBatchImports,
  uploadScanManifest,
  type ImportEvent,
  type ImportLine,
} from '@/api/scan-publish'
import type { EntryRow } from '@/data/types'

const meta = moduleMeta('scan_batch')
const lineColumns: (keyof ImportLine)[] = ['行号', '古籍编号', '页号', '图像标识', '分辨率', '结果', '扫描页ID', '失败原因']

const rows = ref<EntryRow[]>([])
const errorMessage = ref('')
const showCreate = ref(false)
const createValues = ref<Record<string, string>>({})

const importTarget = ref<EntryRow | null>(null)
const operator = ref('')
const selectedFile = ref<File | null>(null)
const uploading = ref(false)
const lastResult = ref<{ ok: boolean; message: string; entry: ImportEvent | null } | null>(null)
const history = ref<ImportEvent[]>([])
const fileInput = ref<HTMLInputElement | null>(null)

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  showCreate.value = true
}

async function submitCreate() {
  const result = await createEntry(meta.key, createValues.value)
  if (!result.ok) {
    errorMessage.value = result.message
    return
  }
  showCreate.value = false
  await reload()
}

async function runAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  const result = await applyAction(meta.key, Number(row.id), action)
  if (!result.ok) {
    errorMessage.value = result.message
    return
  }
  await reload()
}

async function openImport(row: EntryRow) {
  importTarget.value = row
  operator.value = String(row['操作员'] ?? '')
  resetImport()
  const payload = await listBatchImports(Number(row.id))
  history.value = payload.items
}

function resetImport() {
  lastResult.value = null
  selectedFile.value = null
  if (fileInput.value) fileInput.value.value = ''
}

function closeImport() {
  importTarget.value = null
  resetImport()
  void reload()
}

function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement
  selectedFile.value = input.files?.[0] ?? null
}

async function doImport() {
  if (!importTarget.value || !selectedFile.value) return
  uploading.value = true
  errorMessage.value = ''
  try {
    lastResult.value = await uploadScanManifest(
      Number(importTarget.value.id),
      selectedFile.value,
      operator.value,
    )
    const payload = await listBatchImports(Number(importTarget.value.id))
    history.value = payload.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导入失败'
  } finally {
    uploading.value = false
  }
}

async function downloadResult(importId: number) {
  try {
    await downloadImportResult(importId)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '下载失败'
  }
}

async function reload() {
  const payload = await listEntries(meta.key)
  rows.value = payload.items
}

onMounted(reload)
</script>
