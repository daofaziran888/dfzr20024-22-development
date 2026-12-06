"""扫描批次领域服务：批次登记、扫描页清单导入与逐行验收。

导入在一次事务内同时写「扫描明细 scan_page」与「导入事件 scan_import」：
- 每行校验所属古籍、页号、图像标识、分辨率，以及与所选扫描批的归属关系；
- 无争议条目（新书页）直接验收通过，重扫替换已验收来源的条目进入待复核；
- 部分错误不影响其他行，逐行给出失败原因；
- 补传同一清单按（扫描批、图像标识）幂等跳过，不会重复新增已验收记录。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.scan_page import STATUS_ACCEPTED, STATUS_REVIEW
from app.store import store

REQUIRED_IMPORT_COLUMNS = ["古籍编号", "页号", "图像标识", "分辨率"]
DPI_PATTERN = re.compile(r"^\d{2,4}\s*dpi$", re.IGNORECASE)

ROW_PASSED = "通过"
ROW_REVIEW = "待复核"
ROW_SKIPPED = "跳过"
ROW_FAILED = "失败"
ROW_STORED = (ROW_PASSED, ROW_REVIEW)


class ScanBatchService(BaseModuleService):
    MODULE = "scan_batch"
    ENTITY = "扫描批"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["古籍编号", "扫描页数", "分辨率", "文件格式", "扫描日期", "设备编号", "操作员", "批次编号"]
    REQUIRED_FIELDS = ["古籍编号", "扫描页数", "分辨率"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交扫描批": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ------------------------------------------------------------------ 导入
    def import_manifest(
        self, batch_id: int, rows: list[dict[str, str]], filename: str, operator: str,
    ) -> tuple[dict[str, Any] | None, str]:
        batch = store.find(self.MODULE, batch_id)
        if batch is None:
            return None, f"扫描批 {batch_id} 不存在，无法导入清单"
        if not rows:
            return None, "清单文件没有可导入的数据行"
        missing_columns = [c for c in REQUIRED_IMPORT_COLUMNS if c not in rows[0]]
        if missing_columns:
            return None, f"清单缺少必填列：{'、'.join(missing_columns)}"

        with store.edit_modules("scan_page", "scan_import", "book") as bucket:
            return self._process_rows(
                batch, bucket["scan_page"], bucket["scan_import"], bucket["book"],
                rows, filename, operator)

    def _process_rows(
        self, batch: dict[str, Any], pages: list[dict[str, Any]],
        imports: list[dict[str, Any]], books: list[dict[str, Any]],
        rows: list[dict[str, str]], filename: str, operator: str,
    ) -> tuple[dict[str, Any], str]:
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        batch_id = int(batch["id"])
        batch_book = str(batch.get("古籍编号", "")).strip()
        batch_dpi = str(batch.get("分辨率", "")).strip().lower().replace(" ", "")
        book_codes = {str(b.get("馆藏编号", "")).strip() for b in books}
        import_id = max((int(r.get("id", 0)) for r in imports), default=0) + 1
        batch_label = batch.get("批次编号") or f"扫描批{batch_id}"

        line_results: list[dict[str, Any]] = []
        seen_pages: set[int] = set()
        seen_images: set[str] = set()
        counters = {ROW_PASSED: 0, ROW_REVIEW: 0, ROW_SKIPPED: 0, ROW_FAILED: 0}

        for line_no, raw in enumerate(rows, start=2):  # 含表头，数据行从第2行起
            values = {k: ("" if v is None else str(v).strip()) for k, v in raw.items()}
            if not any(values.values()):
                continue
            result = self._validate_and_store(
                values, line_no, batch_id, batch_label, batch_book, batch_dpi,
                book_codes, pages, seen_pages, seen_images, now, import_id)
            line_results.append(result)
            counters[result["结果"]] += 1

        if counters[ROW_FAILED] == len(line_results):
            import_status = "全部失败"
        elif counters[ROW_FAILED]:
            import_status = "部分成功"
        else:
            import_status = "全部成功"
        event = {
            "id": import_id,
            "扫描批ID": batch_id,
            "批次编号": batch_label,
            "古籍编号": batch_book,
            "文件名": filename,
            "操作员": operator or batch.get("操作员", ""),
            "导入时间": now,
            "状态": import_status,
            "总行数": len(line_results),
            "成功数": counters[ROW_PASSED],
            "待复核数": counters[ROW_REVIEW],
            "跳过数": counters[ROW_SKIPPED],
            "失败数": counters[ROW_FAILED],
            "rows": line_results,
        }
        imports.append(event)
        return event, (
            f"导入完成：通过 {counters[ROW_PASSED]} 行，待复核 {counters[ROW_REVIEW]} 行，"
            f"跳过 {counters[ROW_SKIPPED]} 行，失败 {counters[ROW_FAILED]} 行"
        )

    def _validate_and_store(
        self, values: dict[str, str], line_no: int, batch_id: int, batch_label: str,
        batch_book: str, batch_dpi: str, book_codes: set[str], pages: list[dict[str, Any]],
        seen_pages: set[int], seen_images: set[str], now: str, import_id: int,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "行号": line_no,
            "古籍编号": values.get("古籍编号", ""),
            "页号": values.get("页号", ""),
            "图像标识": values.get("图像标识", ""),
            "分辨率": values.get("分辨率", ""),
            "结果": ROW_FAILED, "扫描页ID": None, "失败原因": "",
        }
        # 1) 必填字段
        missing = [c for c in REQUIRED_IMPORT_COLUMNS if not values.get(c)]
        if missing:
            result["失败原因"] = f"缺少必填字段：{'、'.join(missing)}"
            return result
        book_code, image_id, dpi = values["古籍编号"], values["图像标识"], values["分辨率"]

        # 2) 所属古籍必须存在，且必须属于所选扫描批（防止乙册同页混入甲册）
        if book_code not in book_codes:
            result["失败原因"] = f"古籍编号 {book_code} 未在古籍登记中找到"
            return result
        if book_code != batch_book:
            result["失败原因"] = (
                f"古籍 {book_code} 不属于扫描批 {batch_id}（该批归属 {batch_book}），"
                "不得把其他册的页面混入本批"
            )
            return result

        # 3) 页号必须是正整数
        page_no = _to_positive_int(values["页号"])
        if page_no is None:
            result["失败原因"] = f"页号「{values['页号']}」不是正整数"
            return result

        # 4) 分辨率格式且与批次登记一致
        if not DPI_PATTERN.match(dpi):
            result["失败原因"] = f"分辨率「{dpi}」格式无效，应为如 600dpi 的正整数dpi"
            return result
        if dpi.lower().replace(" ", "") != batch_dpi:
            result["失败原因"] = f"分辨率 {dpi} 与扫描批登记的 {batch_dpi} 不一致"
            return result

        # 5) 清单内部页号/图像标识不得重复
        if page_no in seen_pages:
            result["失败原因"] = f"清单内第 {page_no} 页重复出现，同一清单每页只能登记一行"
            return result
        if image_id in seen_images:
            result["失败原因"] = f"图像标识 {image_id} 在清单内重复"
            return result

        # 6) 图像标识全局唯一；同批补传已存在图像则幂等跳过
        existing_image = next((p for p in pages if p.get("图像标识") == image_id), None)
        same_page = [
            p for p in pages
            if str(p.get("古籍编号")) == book_code and str(p.get("页号")) == str(page_no)
        ]
        if existing_image is not None:
            if int(existing_image.get("扫描批ID", 0)) == batch_id:
                result["结果"] = ROW_SKIPPED
                result["扫描页ID"] = existing_image["id"]
                result["失败原因"] = "该图像此前已导入并验收，补传重复提交，已跳过未新增"
                seen_pages.add(page_no)
                seen_images.add(image_id)
                return result
            result["失败原因"] = (
                f"图像标识 {image_id} 已被扫描批 {existing_image.get('扫描批ID')} 占用，"
                "图像标识必须全局唯一"
            )
            return result

        # 同批同页出现第二份不同图像：同一批次内不允许一页两图
        same_batch_page = next(
            (p for p in same_page if int(p.get("扫描批ID", 0)) == batch_id), None)
        if same_batch_page is not None:
            result["失败原因"] = (
                f"扫描批 {batch_id} 已存在第 {page_no} 页"
                f"（图像 {same_batch_page.get('图像标识')}），同批同页不得重复登记"
            )
            return result

        # 7) 同一页在其他批次已有扫描：保留各自批次来源；替换已验收来源须复核
        has_accepted = any(p.get("status") == STATUS_ACCEPTED for p in same_page)
        new_id = max((int(p.get("id", 0)) for p in pages), default=0) + 1
        if same_page:
            source_type = "重扫替换"
        else:
            source_type = "首轮扫描"
        if has_accepted:
            status, row_status, note = (
                STATUS_REVIEW, ROW_REVIEW,
                "同页在其他批次已有验收来源，重扫新图须复核后才能用于刊行",
            )
        else:
            status, row_status, note = (
                STATUS_ACCEPTED, ROW_PASSED,
                "无争议条目，导入即验收通过" if not same_page
                else "同页既有来源均未验收，本图作为无争议新来源验收通过",
            )
        pages.append({
            "id": new_id,
            "status": status,
            "pending": status != STATUS_ACCEPTED,
            "abnormal": False,
            "古籍编号": book_code,
            "扫描批ID": batch_id,
            "批次编号": batch_label,
            "页号": str(page_no),
            "图像标识": image_id,
            "分辨率": dpi,
            "文件名": image_id,
            "来源类型": source_type,
            "验收结果": "通过" if status == STATUS_ACCEPTED else "待复核",
            "验收说明": note,
            "导入批次ID": import_id,
            "导入时间": now,
            "验收时间": now if status == STATUS_ACCEPTED else "",
        })
        seen_pages.add(page_no)
        seen_images.add(image_id)
        result["结果"] = row_status
        result["扫描页ID"] = new_id
        result["失败原因"] = note if row_status == ROW_REVIEW else ""
        return result

    def list_imports(self, batch_id: int | None = None) -> list[dict[str, Any]]:
        rows = store.rows("scan_import")
        if batch_id is not None:
            rows = [r for r in rows if int(r.get("扫描批ID", 0)) == int(batch_id)]
        return sorted(rows, key=lambda r: int(r.get("id", 0)), reverse=True)

    def get_import(self, import_id: int) -> dict[str, Any] | None:
        return store.find("scan_import", import_id)


def _to_positive_int(value: str) -> int | None:
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None
