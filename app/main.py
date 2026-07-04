from pathlib import Path
from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel, field_validator
from app.core.config import KEYWORDS, PROFESSIONAL_KEYWORDS
from app.services.lead_text_service import (
    get_text_stats,
    get_case_stats,
    need_professional_follow_up,
    get_non_empty_line_count,
    find_keywords,
)

# 创建一个 Web 应用对象
app = FastAPI()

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

# 声明一个 GET 接口，路径是 /health
@app.get("/health")
def health_check():
    # “"status": "ok"” 是一个 dict，用{}包装起来后，FastAPI 会自动将其转成 JSON 响应
    return {"status": "ok"}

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
