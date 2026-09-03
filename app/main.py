from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from openai import OpenAIError
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_app_runtime, get_primary_database_session
from app.api.health import router as health_router
from app.api.request_logging import RequestLoggingMiddleware
from app.api.analytics_question_answering import (
    router as analytics_question_answering_router,
)
from app.core.config import KEYWORDS, PROFESSIONAL_KEYWORDS
from app.core.runtime import AppRuntime, app_lifespan
from app.models.lead_record import LeadRecord
from app.services.lead_ai_draft_service import LeadAiDraft, generate_lead_ai_draft
from app.services.lead_text_service import (
    get_text_stats,
    get_case_stats,
    need_professional_follow_up,
    get_non_empty_line_count,
    find_keywords,
)

# 创建一个带显式资源生命周期的 Web 应用对象
app = FastAPI(lifespan=app_lifespan)
app.add_middleware(RequestLoggingMiddleware)
app.include_router(health_router)
app.include_router(analytics_question_answering_router)

class LeadTextStatsRequest(BaseModel):
    text: str

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value):
        if not value.strip():
            raise ValueError("text 不能为空")
        return value

class LeadTextStatsResponse(BaseModel):
    char_count: int
    line_count: int
    case_count: int
    matched_keywords: list[str]
    need_professional_follow_up: bool
    non_empty_line_count: int

class LeadRecordCreateRequest(BaseModel):
    source_platform: str
    source_note: str
    raw_text: str
    symptom_keywords: list[str]
    current_stage: str
    remark: str | None = None

    # 验证传入的参数不为空
    @field_validator("source_platform", "source_note", "raw_text", "current_stage")
    @classmethod
    def required_text_must_not_be_blank(cls, value):
        if not value.strip():
            raise ValueError("必填文本字段不能为空")
        return value

    # 验证症状关键词列表不为空
    @field_validator("symptom_keywords")
    @classmethod
    def symptom_keywords_must_not_be_empty(cls, value):
        if not value:
            raise ValueError("症状关键词不能为空")

        for keyword in value:
            if not keyword.strip():
                raise ValueError("症状关键词不能包含空字符串")

        return [keyword.strip() for keyword in value]

class LeadRecordCreateResponse(BaseModel):
    id: int
    source_platform: str
    source_note: str
    symptom_keywords: list[str]
    matched_keywords: list[str]
    current_stage: str
    need_professional_follow_up: bool
    char_count: int
    line_count: int
    non_empty_line_count: int
    created_at: datetime

class LeadRecordListItem(BaseModel):
    id: int
    source_platform: str
    source_note: str
    symptom_keywords: list[str]
    matched_keywords: list[str]
    current_stage: str
    need_professional_follow_up: bool
    char_count: int
    line_count: int
    non_empty_line_count: int
    created_at: datetime

class LeadRecordSummaryResponse(BaseModel):
    total_count: int
    need_professional_follow_up_count: int

class LeadAiDraftRequest(BaseModel):
    text: str
    source_platform: str
    source_note: str

    @field_validator("text", "source_platform", "source_note")
    @classmethod
    def text_must_not_be_blank(cls, value):
        if not value.strip():
            raise ValueError("必填文本字段不能为空")
        return value


@app.post("/lead-text/stats", response_model=LeadTextStatsResponse)
def lead_text_stats(request: LeadTextStatsRequest):
    text = request.text
    result = build_lead_text_stats(text)
    return result

@app.post("/debug/upload-info")
async def upload_info(file: UploadFile = File(...)):
    content = await file.read()

    return {
        "filename": file.filename,
        "content_type": file.content_type,
        "size": len(content),
    }

@app.post("/lead-text/stats/file", response_model=LeadTextStatsResponse)
async def lead_text_stats_from_file(file: UploadFile = File(...)):
    validate_text_file(file)

    content = await file.read()
    text = decode_text_content(content)
    validate_text_not_blank(text)

    result = build_lead_text_stats(text)
    return result

@app.post("/lead-records", response_model=LeadRecordCreateResponse)
def create_lead_record(
    request: LeadRecordCreateRequest,
    db: Annotated[Session, Depends(get_primary_database_session)],
):
    stats = build_lead_text_stats(request.raw_text)

    record = LeadRecord(
        source_platform=request.source_platform,
        source_note=request.source_note,
        raw_text=request.raw_text,
        symptom_keywords=request.symptom_keywords,
        matched_keywords=stats["matched_keywords"],
        current_stage=request.current_stage,
        need_professional_follow_up=stats["need_professional_follow_up"],
        remark=request.remark,
        char_count=stats["char_count"],
        line_count=stats["line_count"],
        non_empty_line_count=stats["non_empty_line_count"],
    )

    try:
        # 将Python对象加入待保存队列
        db.add(record)
        # 提交保存到数据库
        db.commit()
        # 刷新record即可读到提交到数据库后的生成的字段，如id、created_at等
        db.refresh(record)

        return {
            "id": record.id,
            "source_platform": record.source_platform,
            "source_note": record.source_note,
            "symptom_keywords": record.symptom_keywords,
            "matched_keywords": record.matched_keywords,
            "current_stage": record.current_stage,
            "need_professional_follow_up": record.need_professional_follow_up,
            "char_count": record.char_count,
            "line_count": record.line_count,
            "non_empty_line_count": record.non_empty_line_count,
            "created_at": record.created_at,
        }
    except Exception:
        db.rollback()
        raise

@app.get("/lead-records", response_model=list[LeadRecordListItem])
def list_lead_records(
    db: Annotated[Session, Depends(get_primary_database_session)],
    need_follow_up: bool | None = Query(default=None, alias="need_professional_follow_up"),
):
    stmt = select(LeadRecord).order_by(LeadRecord.id.desc())

    if need_follow_up is not None:
        stmt = stmt.where(LeadRecord.need_professional_follow_up.is_(need_follow_up))

    records = db.execute(stmt).scalars().all()

    return [
        {
            "id": record.id,
            "source_platform": record.source_platform,
            "source_note": record.source_note,
            "symptom_keywords": record.symptom_keywords,
            "matched_keywords": record.matched_keywords,
            "current_stage": record.current_stage,
            "need_professional_follow_up": record.need_professional_follow_up,
            "char_count": record.char_count,
            "line_count": record.line_count,
            "non_empty_line_count": record.non_empty_line_count,
            "created_at": record.created_at,
        }
        for record in records
    ]

@app.get("/lead-records/summary", response_model=LeadRecordSummaryResponse)
def summarize_lead_records(
    db: Annotated[Session, Depends(get_primary_database_session)],
):
    total_count = db.execute(
        select(func.count()).select_from(LeadRecord)
    ).scalar_one()

    need_follow_up_count = db.execute(
        select(func.count())
        .select_from(LeadRecord)
        .where(LeadRecord.need_professional_follow_up.is_(True))
    ).scalar_one()

    return {
        "total_count": total_count,
        "need_professional_follow_up_count": need_follow_up_count,
    }

@app.post("/lead-records/ai-draft", response_model=LeadAiDraft)
def create_lead_ai_draft(
    request: LeadAiDraftRequest,
    runtime: Annotated[AppRuntime, Depends(get_app_runtime)],
):
    try:
        return generate_lead_ai_draft(
            request.text,
            source_platform=request.source_platform,
            source_note=request.source_note,
            client=runtime.deepseek_client,
            model_name=runtime.settings.deepseek_model,
            retry_policy=runtime.model_retry_policy,
        )
    except OpenAIError as e:
        raise HTTPException(status_code=502, detail="调用大模型服务失败") from e
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=502, detail=f"AI 草稿格式不符合预期: {e}") from e

# 校验文件是否文本文件
def validate_text_file(file: UploadFile):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix != ".txt":
        raise HTTPException(status_code=400, detail="当前仅支持 .txt 文本文件")

# 文本多编码解析
def decode_text_content(content: bytes):
    for encoding in ("utf-8", "gbk"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise HTTPException(status_code=400, detail="文件编码不支持，请使用 UTF-8 或 GBK 编码的文本文件")

# 验证上传文件的内容不为空
def validate_text_not_blank(text: str):
    if not text.strip():
        raise HTTPException(status_code=400, detail="上传文件内容不能为空")

# 组装返回结果
def build_lead_text_stats(text: str):
    char_count, line_count = get_text_stats(text)
    case_count = get_case_stats(text)
    matched_keywords = find_keywords(text, KEYWORDS)
    need_follow_up = need_professional_follow_up(text, PROFESSIONAL_KEYWORDS)
    non_empty_line_count = get_non_empty_line_count(text)

    return {
        "char_count": char_count,
        "line_count": line_count,
        "case_count": case_count,
        "matched_keywords": matched_keywords,
        "need_professional_follow_up": need_follow_up,
        "non_empty_line_count": non_empty_line_count,
    }
