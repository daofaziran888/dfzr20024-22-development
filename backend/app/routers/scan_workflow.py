"""扫描工作流路由：扫描页清单导入、导入结果下载与验收清单查询。"""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from app.schemas import ActionResult
from app.services.scan_batch import ScanBatchService
from app.services.scan_import import ScanImportService
from app.services.scan_page import ScanPageService

router = APIRouter(prefix="/api/scan", tags=["扫描明细导入"])

batch_svc = ScanBatchService()
page_svc = ScanPageService()
import_svc = ScanImportService()

RESULT_HEADER = ["行号", "古籍编号", "页号", "图像标识", "分辨率", "结果", "扫描页ID", "失败原因"]


def _parse_manifest(content: bytes) -> list[dict[str, str]]:
    """解析上传的 CSV 清单（兼容带 BOM 的 UTF-8 与常见 GBK 导出）。"""
    for encoding in ("utf-8-sig", "gbk"):
        try:
            text = content.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise HTTPException(status_code=400, detail="清单文件编码无法识别，请使用 UTF-8 的 CSV")
    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise HTTPException(status_code=400, detail="清单文件缺少表头")
    return [dict(row) for row in reader]


@router.post("/batches/{batch_id}/import", response_model=ActionResult)
async def import_manifest(
    batch_id: int,
    file: UploadFile = File(..., description="扫描页清单 CSV"),
    operator: str = Form(default=""),
) -> ActionResult:
    """扫描人员选择扫描批后上载清单，系统逐行校验并返回验收结果。"""
    content = await file.read()
    if not content.strip():
        raise HTTPException(status_code=400, detail="清单文件为空")
    rows = _parse_manifest(content)
    event, message = batch_svc.import_manifest(
        batch_id, rows, file.filename or "manifest.csv", operator.strip())
    if event is None:
        return ActionResult(ok=False, message=message)
    ok = event["状态"] != "全部失败"
    return ActionResult(ok=ok, message=message, entry=event)


@router.get("/batches/{batch_id}/imports")
def list_imports(batch_id: int) -> dict:
    """某扫描批的历次导入事件（不含逐行明细，明细走详情/下载接口）。"""
    events = batch_svc.list_imports(batch_id)
    keep = {"id", *import_svc.LIST_FIELDS}
    return {
        "items": [{k: e.get(k) for k in keep} for e in events],
        "total": len(events),
    }


@router.get("/imports/{import_id}")
def get_import(import_id: int) -> dict:
    event = batch_svc.get_import(import_id)
    if event is None:
        raise HTTPException(status_code=404, detail=f"导入批次 {import_id} 不存在")
    return event


@router.get("/imports/{import_id}/download")
def download_import_result(import_id: int) -> StreamingResponse:
    """下载可核查的逐行验收明细（含每行失败原因）。"""
    event = batch_svc.get_import(import_id)
    if event is None:
        raise HTTPException(status_code=404, detail=f"导入批次 {import_id} 不存在")
    output = io.StringIO()
    output.write("﻿")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(RESULT_HEADER)
    for row in event.get("rows", []):
        writer.writerow([row.get(col, "") for col in RESULT_HEADER])
    filename = f"import-{import_id}-acceptance.csv"
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/pages/checklist")
def acceptance_checklist(
    古籍编号: str | None = None, 扫描批ID: int | None = None,
) -> dict:
    """扫描页验收清单：逐页列出验收结果，同页多份扫描各自成行。"""
    return page_svc.acceptance_checklist(古籍编号, 扫描批ID)
