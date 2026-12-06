"""扫描明细领域服务：逐页登记扫描页清单并管理验收结果。

一条扫描页记录是可核验的最小图像证据：所属古籍、页号、图像标识、分辨率、
以及它来自哪个扫描批/导入批次。同一页存在两份扫描时，各自保留独立的批次
来源与验收状态，互不覆盖；任何刊行只能引用「已验收」的扫描页。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 导入时无争议的新页直接验收通过；重扫替换已有验收来源的页面须人工复核。
RESULT_ACCEPTED = "通过"
RESULT_REVIEW = "待复核"
RESULT_WITHDRAWN = "已撤回"

STATUS_ACCEPTED = "已验收"
STATUS_REVIEW = "待复核"
STATUS_WITHDRAWN = "已撤回"


class ScanPageService(BaseModuleService):
    MODULE = "scan_page"
    ENTITY = "扫描页"
    OPERATION_TERM = "提交复核"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "古籍编号", "扫描批ID", "批次编号", "页号", "图像标识", "分辨率",
        "文件名", "来源类型", "验收结果", "验收说明", "导入批次ID",
        "导入时间", "验收时间",
    ]
    REQUIRED_FIELDS = ["古籍编号", "扫描批ID", "页号", "图像标识", "分辨率"]
    STATUS_ORDER = [STATUS_REVIEW, STATUS_ACCEPTED, STATUS_WITHDRAWN]
    ACTION_RULES = {
        "复核通过": STATUS_ACCEPTED,
        "复核驳回": STATUS_WITHDRAWN,
        "撤回记录": STATUS_WITHDRAWN,
    }
    NEGATIVE_ACTIONS = ["复核驳回", "撤回记录"]

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            target = self.ACTION_RULES.get(action)
            if target is None:
                return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
            # 已撤回的图像证据是终态，避免复核动作把历史状态静默改回。
            if entry.get("status") == STATUS_WITHDRAWN and action != "撤回记录":
                return None, "该扫描页已撤回，撤回为终态，不能再执行复核"
            entry["status"] = target
            entry["pending"] = target != STATUS_ACCEPTED
            entry["abnormal"] = action in self.NEGATIVE_ACTIONS
            if action == "复核通过":
                entry["验收结果"] = RESULT_ACCEPTED
                entry["验收说明"] = (entry.get("验收说明") or "") + " [人工复核通过]"
            elif action == "复核驳回":
                entry["验收结果"] = RESULT_WITHDRAWN
                entry["验收说明"] = (entry.get("验收说明") or "") + " [复核驳回，不可刊行]"
            return entry, f"{self.ENTITY}已{action}"

    def accepted_pages(
        self, book_code: str, pages: list[int] | None = None,
    ) -> list[dict[str, Any]]:
        """返回某古籍当前可用于刊行选择的已验收扫描页。"""
        rows = [
            row for row in store.rows(self.MODULE)
            if str(row.get("古籍编号")) == book_code
            and row.get("status") == STATUS_ACCEPTED
        ]
        if pages is not None:
            wanted = {int(p) for p in pages}
            rows = [row for row in rows if _to_int(row.get("页号")) in wanted]
        return sorted(rows, key=lambda row: (_to_int(row.get("页号")), int(row.get("id"))))

    def page_versions(self, book_code: str, page_no: int) -> list[dict[str, Any]]:
        """同一页的全部扫描来源（含各批次、验收状态），用于判断可刊行版本。"""
        return [
            row for row in store.rows(self.MODULE)
            if str(row.get("古籍编号")) == book_code
            and _to_int(row.get("页号")) == int(page_no)
        ]

    def acceptance_checklist(
        self, book_code: str | None = None, batch_id: int | None = None,
    ) -> dict[str, Any]:
        """扫描页验收清单：逐页列出验收结果，同页多份扫描各自成行。"""
        rows = store.rows(self.MODULE)
        if book_code:
            rows = [r for r in rows if str(r.get("古籍编号")) == book_code]
        if batch_id is not None:
            rows = [r for r in rows if int(r.get("扫描批ID") or 0) == int(batch_id)]
        rows = sorted(
            rows,
            key=lambda r: (str(r.get("古籍编号")), _to_int(r.get("页号")), int(r.get("id"))),
        )
        summary = {
            "total": len(rows),
            STATUS_ACCEPTED: sum(1 for r in rows if r.get("status") == STATUS_ACCEPTED),
            STATUS_REVIEW: sum(1 for r in rows if r.get("status") == STATUS_REVIEW),
            STATUS_WITHDRAWN: sum(1 for r in rows if r.get("status") == STATUS_WITHDRAWN),
        }
        # 按页聚合：同一页的独立版本数与当前可刊行来源，供发布页判断。
        pages: dict[str, dict[str, Any]] = {}
        for row in rows:
            key = str(row.get("页号"))
            bucket = pages.setdefault(key, {"页号": key, "版本数": 0, "可刊行版本": [], "全部状态": []})
            bucket["版本数"] += 1
            bucket["全部状态"].append(
                {"扫描页ID": row["id"], "批次编号": row.get("批次编号"),
                 "图像标识": row.get("图像标识"), "状态": row.get("status")}
            )
            if row.get("status") == STATUS_ACCEPTED:
                bucket["可刊行版本"].append(
                    {"扫描页ID": row["id"], "批次编号": row.get("批次编号"),
                     "图像标识": row.get("图像标识")}
                )
        return {
            "module": self.MODULE,
            "古籍编号": book_code,
            "扫描批ID": batch_id,
            "summary": summary,
            "pages": sorted(pages.values(), key=lambda item: _to_int(item["页号"])),
            "items": rows,
        }

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": "扫描页验收清单", "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for r in rows if r.get("abnormal")),
        }


def _to_int(value: Any) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return -1
