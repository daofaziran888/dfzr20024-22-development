<template>
  <section class="page" data-module="scan_import">
    <header class="page-head">
      <div>
        <h2>扫描明细导入</h2>
        <p class="page-desc">每次清单导入的逐行验收结果都在此留痕，可下载核查失败原因与跳过记录。</p>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">导入批次总数</span>
        <strong class="stat-value">{{ rows.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">部分成功</span>
        <strong class="stat-value">{{ rows.filter((r) => r['状态'] === '部分成功').length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待复核行合计</span>
        <strong class="stat-value">{{ reviewTotal }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">失败行合计</span>
        <strong class="stat-value">{{ failedTotal }}</strong>
      </article>
    </div>

    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th v-for="column in meta.fields" :key="column">{{ column }}</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`">
            <td v-for="column in meta.fields" :key="column">
              <span v-if="column === '状态'" class="badge" :class="`badge-${row[column]}`">{{ row[column] }}</span>
              <template v-else>{{ row[column] ?? '—' }}</template>
            </td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`detail-${row.id}`" @click="openDetail(Number(row.id))">
                查看逐行结果
              </button>
              <button class="link" type="button" @click="download(Number(row.id))">下载验收明细</button>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td :colspan="meta.fields.length + 1" class="empty-state">
              暂无导入记录，请先在「扫描批次」上载扫描页清单
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <footer class="page-foot">
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>

    <div v-if="detail" class="modal-backdrop" data-testid="import-detail-modal">
      <div class="modal modal-wide">
        <h3>导入验收明细 · {{ detail['批次编号'] }}（{{ detail['文件名'] }}）</h3>
        <p class="page-desc">
          操作员 {{ detail['操作员'] }} ｜ {{ detail['导入时间'] }} ｜
          通过 {{ detail['成功数'] }}，待复核 {{ detail['待复核数'] }}，跳过 {{ detail['跳过数'] }}，失败 {{ detail['失败数'] }}
        </p>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th v-for="col in lineColumns" :key="col">{{ col }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="line in detail.rows" :key="line.行号" :data-result="line.结果">
                <td v-for="col in lineColumns" :key="col">
                  <span v-if="col === '结果'" class="badge" :class="`badge-${line.结果}`">{{ line[col] }}</span>
                  <template v-else>{{ line[col] ?? '' }}</template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="download(detail.id)">下载 CSV</button>
          <button class="btn" type="button" @click="detail = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { listEntries } from '@/api/backend-service'
import { downloadImportResult, getImportEvent, type ImportEvent, type ImportLine } from '@/api/scan-publish'
import { moduleMeta } from '@/data/modules'
import type { EntryRow } from '@/data/types'

const meta = moduleMeta('scan_import')
const lineColumns: (keyof ImportLine)[] = ['行号', '古籍编号', '页号', '图像标识', '分辨率', '结果', '扫描页ID', '失败原因']

const rows = ref<EntryRow[]>([])
const detail = ref<ImportEvent | null>(null)
const errorMessage = ref('')

const reviewTotal = computed(() =>
  rows.value.reduce((sum, row) => sum + Number(row['待复核数'] ?? 0), 0))
const failedTotal = computed(() =>
  rows.value.reduce((sum, row) => sum + Number(row['失败数'] ?? 0), 0))

async function openDetail(id: number) {
  try {
    detail.value = await getImportEvent(id)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '明细读取失败'
  }
}

async function download(id: number) {
  try {
    await downloadImportResult(id)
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
