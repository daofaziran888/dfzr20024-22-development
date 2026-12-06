"""扫描明细导入事件服务：登记每次清单导入的逐行验收结果。

导入事件由扫描批次导入动作写入，本服务只提供列表/详情查询与统计；
逐行结果（通过/待复核/跳过/失败）是操作员下载验收明细、核查失败原因的依据。
"""
from __future__ import annotations

from app.services.base import BaseModuleService

# 事件本身不走草稿状态机，用导入结果作为状态展示。
IMPORT_STATUSES = ["全部成功", "部分成功", "全部失败"]


class ScanImportService(BaseModuleService):
    MODULE = "scan_import"
    ENTITY = "导入批次"
    OPERATION_TERM = ""
    ACTION_HOLD = None
    LIST_FIELDS = [
        "扫描批ID", "批次编号", "古籍编号", "文件名", "操作员", "导入时间",
        "状态", "总行数", "成功数", "待复核数", "跳过数", "失败数",
    ]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = IMPORT_STATUSES
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []

    def _run_action(self, entry_id: int, action: str):  # pragma: no cover - 事件不可手工流转
        return None, "导入事件由扫描页清单导入自动生成，不支持手工状态流转"

    def domain_snapshot(self) -> dict:
        rows = self._snapshot_rows()
        by_status = {s: sum(1 for r in rows if r.get("状态") == s) for s in self.STATUS_ORDER}
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": "扫描页导入验收明细", "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for r in rows if r.get("状态") == "全部失败"),
            "失败行合计": sum(int(r.get("失败数", 0)) for r in rows),
            "待复核行合计": sum(int(r.get("待复核数", 0)) for r in rows),
        }

    def _snapshot_rows(self):
        from app.store import store
        return store.rows(self.MODULE)
