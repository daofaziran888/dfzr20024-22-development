"""数字发布领域服务：按扫描页验收清单确认刊行范围，并冻结图像证据。

刊行只允许引用「已验收」的扫描页；待复核/已撤回的图像不能刊行。
提交刊行时把当时选用的扫描页清单整体快照进数字版本，之后补扫导入、
复核或撤回都只改扫描页当前状态，不改写历史刊行版本的证据。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.services.base import BaseModuleService
from app.services.scan_page import STATUS_ACCEPTED, STATUS_REVIEW, ScanPageService
from app.store import store


class PublishService(BaseModuleService):
    MODULE = "publish"
    ENTITY = "数字版本"
    OPERATION_TERM = "提交确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "古籍编号", "文件大小", "开放范围", "发布平台", "发布人", "发布日期",
        "审核状态", "刊行页范围", "刊行页数",
    ]
    REQUIRED_FIELDS = ["古籍编号", "文件大小", "开放范围"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"提交确认": "待确认", "提交数字版本": "已确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]

    def __init__(self) -> None:
        self.scan_pages = ScanPageService()

    # ------------------------------------------------ 可刊行范围（依据验收清单）
    def eligible_pages(self, book_code: str) -> dict[str, Any]:
        """返回某古籍逐页的可刊行版本与待复核替换来源，供发布页选择。"""
        all_rows = [
            r for r in store.rows("scan_page") if str(r.get("古籍编号")) == book_code
        ]
        page_map: dict[int, dict[str, Any]] = {}
        for row in all_rows:
            try:
                page_no = int(row.get("页号"))
            except (TypeError, ValueError):
                continue
            bucket = page_map.setdefault(page_no, {"页号": page_no, "可刊行版本": [], "待复核来源": []})
            brief = {
                "扫描页ID": row["id"], "批次编号": row.get("批次编号"),
                "扫描批ID": row.get("扫描批ID"), "图像标识": row.get("图像标识"),
                "分辨率": row.get("分辨率"), "来源类型": row.get("来源类型"),
                "状态": row.get("status"),
            }
            if row.get("status") == STATUS_ACCEPTED:
                bucket["可刊行版本"].append(brief)
            elif row.get("status") == STATUS_REVIEW:
                bucket["待复核来源"].append(brief)
        pages = [page_map[k] for k in sorted(page_map)]
        return {
            "古籍编号": book_code,
            "pages": pages,
            "可刊行页数": sum(1 for p in pages if p["可刊行版本"]),
            "待复核页数": sum(1 for p in pages if p["待复核来源"]),
        }

    def evaluate_request(
        self, book_code: str, pages: list[int], selected: dict[int, int] | None = None,
    ) -> dict[str, Any]:
        """评估刊行申请：逐页判定是否存在已验收、可供新刊行选择的独立版本。"""
        selected = selected or {}
        catalog = self.eligible_pages(book_code)
        lookup = {item["页号"]: item for item in catalog["pages"]}
        details: list[dict[str, Any]] = []
        for page_no in sorted({int(p) for p in pages}):
            item = lookup.get(page_no)
            accepted = item["可刊行版本"] if item else []
            review = item["待复核来源"] if item else []
            chosen_id = selected.get(page_no)
            chosen = next((v for v in accepted if v["扫描页ID"] == chosen_id), None)
            if chosen is not None:
                decision, reason = "可刊行", "已选定已验收扫描页"
            elif len(accepted) == 1:
                chosen = accepted[0]
                decision, reason = "可刊行", "该页存在一个已验收版本，将默认采用"
            elif len(accepted) > 1:
                decision, reason = "待选择", "该页存在多个已验收独立版本，须明确刊行所用来源"
            elif review:
                decision = "不可刊行"
                reason = "该页仅有待复核的替换图像，复核结论未出，不能直接刊行"
            else:
                decision, reason = "不可刊行", "该页没有任何已验收扫描页"
            details.append({
                "页号": page_no, "判定": decision, "原因": reason,
                "可刊行版本": accepted, "待复核来源": review,
                "拟采用": chosen,
            })
        blocked = [d["页号"] for d in details if d["判定"] == "不可刊行"]
        need_choice = [d["页号"] for d in details if d["判定"] == "待选择"]
        return {
            "古籍编号": book_code,
            "申请页数": len(details),
            "可直接刊行页数": sum(1 for d in details if d["判定"] == "可刊行"),
            "需明确版本页数": len(need_choice),
            "受阻页号": blocked,
            "待选择页号": need_choice,
            "可否办理": not blocked and not need_choice,
            "逐页结论": details,
            "提示": self._build_hint(blocked, need_choice),
        }

    @staticmethod
    def _build_hint(blocked: list[int], need_choice: list[int]) -> str:
        parts: list[str] = []
        if blocked:
            parts.append(
                f"第 {'、'.join(map(str, blocked))} 页只有待验收/无来源图像，须等待导入清单补核，"
                "不能把待验收图像直接刊行"
            )
        if need_choice:
            parts.append(f"第 {'、'.join(map(str, need_choice))} 页有多个已验收版本，须明确刊行来源")
        return "；".join(parts) or "全部申请页均有已验收扫描页，可继续办理刊行"

    # ------------------------------------------------------------- 提交刊行
    def submit_publication(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        book_code = str(values.get("古籍编号") or "").strip()
        pages_raw = values.get("刊行页号") or values.get("页号清单") or []
        selected_raw = values.get("选定扫描页") or {}
        if not book_code:
            return None, "缺少古籍编号"
        try:
            pages = sorted({int(p) for p in pages_raw})
        except (TypeError, ValueError):
            return None, "刊行页号必须是正整数列表"
        if not pages:
            return None, "刊行页范围不能为空"
        selected: dict[int, int] = {}
        for key, val in selected_raw.items():
            try:
                selected[int(key)] = int(val)
            except (TypeError, ValueError):
                return None, f"选定扫描页参数非法：{key}={val}"

        evaluation = self.evaluate_request(book_code, pages, selected)
        if not evaluation["可否办理"]:
            return None, f"刊行范围未通过验收校验：{evaluation['提示']}"

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            entry = {"id": max((int(r.get("id", 0)) for r in rows), default=0) + 1}
            for field in self.LIST_FIELDS:
                entry[field] = values.get(field, "")
            entry["古籍编号"] = book_code
            entry["刊行页范围"] = _format_range(pages)
            entry["刊行页数"] = len(pages)
            entry["审核状态"] = values.get("审核状态") or "待刊行"
            entry["发布日期"] = values.get("发布日期") or now[:10]
            # 冻结证据快照：刊行后任何补扫/撤回都不能改写这里的图像来源记录。
            entry["刊行证据快照"] = {
                "快照时间": now,
                "古籍编号": book_code,
                "刊行页号": pages,
                "扫描页清单": [
                    {
                        "扫描页ID": p["扫描页ID"], "页号": d["页号"],
                        "批次编号": p["批次编号"], "扫描批ID": p["扫描批ID"],
                        "图像标识": p["图像标识"], "分辨率": p["分辨率"],
                        "来源类型": p["来源类型"], "验收状态": STATUS_ACCEPTED,
                    }
                    for d in evaluation["逐页结论"] for p in [d["拟采用"]]
                ],
            }
            entry["status"] = "草稿"
            entry["pending"] = True
            entry["abnormal"] = False
            rows.append(entry)
        return entry, f"刊行申请已登记（{entry['刊行页数']}页），证据快照已冻结，可提交确认后刊行"

    def publication_evidence(self, entry_id: int) -> dict[str, Any] | None:
        """回查历史刊行版本当初采用的扫描页清单，并附当前状态对照。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None
        snapshot = entry.get("刊行证据快照")
        if not snapshot:
            return {"数字版本ID": entry_id, "说明": "该数字版本未登记刊行证据快照（旧数据）"}
        current_rows = {
            int(r["id"]): r for r in store.rows("scan_page") if "id" in r
        }
        comparison = []
        for frozen in snapshot["扫描页清单"]:
            current = current_rows.get(int(frozen["扫描页ID"]))
            comparison.append({
                "刊行采用": frozen,
                "当前状态": (
                    {"状态": current.get("status"), "图像标识": current.get("图像标识"),
                     "批次编号": current.get("批次编号")}
                    if current else {"状态": "来源记录已归档", "图像标识": None, "批次编号": None}
                ),
                "证据是否被改写": False,
            })
        return {
            "数字版本ID": entry_id,
            "数字版本状态": entry.get("status"),
            "刊行页范围": entry.get("刊行页范围"),
            "冻结快照": snapshot,
            "当前对照": comparison,
            "说明": "冻结快照保持刊行当时的图像证据；当前状态仅供追溯，不回写历史版本",
        }

    def dag_graph(self) -> dict[str, Any]:
        """返回数字发布流程DAG图数据。"""
        rows = store.rows(self.MODULE)
        nodes = [
            {"id": "book", "label": "古籍登记", "type": "source"},
            {"id": "restore", "label": "修复工序", "type": "process"},
            {"id": "paper_test", "label": "纸页检测", "type": "process"},
            {"id": "scan", "label": "扫描批次", "type": "process"},
            {"id": "scan_page", "label": "扫描页验收", "type": "gate",
             "desc": "只有已验收扫描页可进入刊行选择"},
            {"id": "version_diff", "label": "版本比对", "type": "process"},
            {"id": "qaqc", "label": "质量审核", "type": "gate", "desc": "审核状态决定是否发布"},
            {"id": "publish", "label": "数字发布", "type": "sink"},
            {"id": "feedback", "label": "读者反馈", "type": "feedback_loop"},
        ]
        edges = [
            {"from": "book", "to": "restore"},
            {"from": "restore", "to": "paper_test"},
            {"from": "paper_test", "to": "scan"},
            {"from": "scan", "to": "scan_page"},
            {"from": "scan_page", "to": "version_diff"},
            {"from": "version_diff", "to": "qaqc"},
            {"from": "qaqc", "to": "publish"},
            {"from": "publish", "to": "feedback"},
            {"from": "feedback", "to": "book", "label": "勘误反馈"},
        ]
        stage_counts = {
            "book": len(store.rows("book")),
            "restore": len(store.rows("restore")),
            "paper_test": len(store.rows("paper_test")),
            "scan": len(store.rows("scan_batch")),
            "scan_page": len(store.rows("scan_page")),
            "version_diff": len(store.rows("version_diff")),
            "publish": len(rows),
            "feedback": len(store.rows("feedback")),
        }
        return {"nodes": nodes, "edges": edges, "stage_counts": stage_counts}

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE, "entity": self.ENTITY,
            "artifact": f"{self.ENTITY}状态记录", "count": len(rows),
            "by_status": by_status, "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "dag": self.dag_graph(),
        }


def _format_range(pages: list[int]) -> str:
    """[1,2,3,5,6,10] -> '1-3、5-6、10'。"""
    if not pages:
        return ""
    ranges: list[str] = []
    start = prev = pages[0]
    for page in pages[1:]:
        if page == prev + 1:
            prev = page
            continue
        ranges.append(str(start) if start == prev else f"{start}-{prev}")
        start = prev = page
    ranges.append(str(start) if start == prev else f"{start}-{prev}")
    return "、".join(ranges)
