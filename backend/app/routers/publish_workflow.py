"""数字发布工作流路由：依据扫描页验收清单确认刊行范围并回查证据。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services.publish import PublishService

router = APIRouter(prefix="/api/publish", tags=["数字发布刊行"])

publish_svc = PublishService()


class EvaluatePayload(BaseModel):
    古籍编号: str
    刊行页号: list[int] = Field(default_factory=list)
    选定扫描页: dict[str, int] = Field(default_factory=dict)


class SubmitPayload(BaseModel):
    values: dict = Field(default_factory=dict)


@router.get("/eligible/{book_code}")
def eligible_pages(book_code: str) -> dict:
    """逐页返回已验收可刊行版本与待复核替换来源。"""
    return publish_svc.eligible_pages(book_code)


@router.post("/evaluate")
def evaluate_request(payload: EvaluatePayload) -> dict:
    """下一轮刊行申请的受理评估：能否直接依据无争议验收页办理。"""
    selected = {int(k): v for k, v in payload.选定扫描页.items()}
    return publish_svc.evaluate_request(payload.古籍编号, payload.刊行页号, selected)


@router.post("/submissions", response_model=ActionResult)
def submit_publication(payload: SubmitPayload) -> ActionResult:
    """按验收清单确认实际刊行范围并提交，提交时冻结扫描页证据快照。"""
    entry, message = publish_svc.submit_publication(payload.values)
    if entry is None:
        return ActionResult(ok=False, message=message)
    return ActionResult(ok=True, message=message, entry=entry)


@router.get("/submissions/{entry_id}/evidence")
def publication_evidence(entry_id: int) -> dict:
    """回查历史刊行版本当初采用的扫描页清单。"""
    evidence = publish_svc.publication_evidence(entry_id)
    if evidence is None:
        raise HTTPException(status_code=404, detail=f"数字版本 {entry_id} 不存在")
    return evidence
