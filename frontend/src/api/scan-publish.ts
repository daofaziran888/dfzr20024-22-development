import { request } from './client'

/** 扫描明细导入与数字发布刊行工作流的专用接口封装。 */

export type ImportLine = {
  行号: number
  古籍编号: string
  页号: string
  图像标识: string
  分辨率: string
  结果: '通过' | '待复核' | '跳过' | '失败'
  扫描页ID: number | null
  失败原因: string
}

export type ImportEvent = {
  id: number
  扫描批ID: number
  批次编号: string
  古籍编号: string
  文件名: string
  操作员: string
  导入时间: string
  状态: string
  总行数: number
  成功数: number
  待复核数: number
  跳过数: number
  失败数: number
  rows: ImportLine[]
}

export type PageVersion = {
  扫描页ID: number
  批次编号: string
  扫描批ID?: number
  图像标识: string
  分辨率: string
  来源类型: string
  状态: string
}

export type EligiblePage = {
  页号: number
  可刊行版本: PageVersion[]
  待复核来源: PageVersion[]
}

export type EvaluationLine = {
  页号: number
  判定: '可刊行' | '待选择' | '不可刊行'
  原因: string
  可刊行版本: PageVersion[]
  待复核来源: PageVersion[]
  拟采用: PageVersion | null
}

export type Evaluation = {
  古籍编号: string
  申请页数: number
  可直接刊行页数: number
  需明确版本页数: number
  受阻页号: number[]
  待选择页号: number[]
  可否办理: boolean
  逐页结论: EvaluationLine[]
  提示: string
}

async function parseJson<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error(`接口返回 ${response.status}`)
  return (await response.json()) as T
}

export async function uploadScanManifest(
  batchId: number,
  file: File,
  operator: string,
): Promise<{ ok: boolean; message: string; entry: ImportEvent | null }> {
  const form = new FormData()
  form.append('file', file)
  form.append('operator', operator)
  const response = await fetch(`/api/scan/batches/${batchId}/import`, { method: 'POST', body: form })
  return parseJson(response)
}

export async function listBatchImports(batchId: number): Promise<{ items: ImportEvent[]; total: number }> {
  const response = await request(`/api/scan/batches/${batchId}/imports`)
  return parseJson(response)
}

export async function getImportEvent(importId: number): Promise<ImportEvent> {
  const response = await request(`/api/scan/imports/${importId}`)
  return parseJson(response)
}

export function importResultDownloadUrl(importId: number): string {
  return `/api/scan/imports/${importId}/download`
}

export async function downloadImportResult(importId: number): Promise<void> {
  const response = await request(importResultDownloadUrl(importId))
  if (!response.ok) throw new Error('验收明细下载失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `import-${importId}-acceptance.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function fetchAcceptanceChecklist(
  bookCode?: string,
  batchId?: number,
): Promise<{
  summary: Record<string, number>
  pages: { 页号: string; 版本数: number; 可刊行版本: PageVersion[]; 全部状态: PageVersion[] }[]
  items: Record<string, unknown>[]
}> {
  const query = new URLSearchParams()
  if (bookCode) query.set('古籍编号', bookCode)
  if (batchId !== undefined) query.set('扫描批ID', String(batchId))
  const suffix = query.toString()
  const response = await request(`/api/scan/pages/checklist${suffix ? `?${suffix}` : ''}`)
  return parseJson(response)
}

export async function fetchEligiblePages(bookCode: string): Promise<{
  古籍编号: string
  pages: EligiblePage[]
  可刊行页数: number
  待复核页数: number
}> {
  const response = await request(`/api/publish/eligible/${encodeURIComponent(bookCode)}`)
  return parseJson(response)
}

export async function evaluatePublication(
  bookCode: string,
  pages: number[],
  selected: Record<number, number> = {},
): Promise<Evaluation> {
  const response = await request('/api/publish/evaluate', {
    method: 'POST',
    body: JSON.stringify({ 古籍编号: bookCode, 刊行页号: pages, 选定扫描页: selected }),
  })
  return parseJson(response)
}

export async function submitPublication(values: Record<string, unknown>): Promise<{
  ok: boolean
  message: string
  entry: Record<string, unknown> | null
}> {
  const response = await request('/api/publish/submissions', {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return parseJson(response)
}

export async function fetchPublicationEvidence(entryId: number): Promise<Record<string, unknown>> {
  const response = await request(`/api/publish/submissions/${entryId}/evidence`)
  return parseJson(response)
}
