from openai import OpenAI
from pydantic import BaseModel, field_validator

from app.core.model_observability import (
    ModelCallStage,
    execute_observed_chat_completion,
)
from app.core.model_reliability import (
    DEFAULT_MODEL_RETRY_POLICY,
    ModelRetryPolicy,
)

class LeadAiDraft(BaseModel):
    draft_symptom_keywords: list[str]
    draft_context_keywords: list[str]
    draft_need_professional_follow_up: bool
    draft_summary: str
    risk_notes: list[str]
    current_stage_suggestion: str

    @field_validator("draft_summary", "current_stage_suggestion")
    @classmethod
    def field_must_not_be_blank(cls, value):
        if not value.strip():
            raise ValueError(value, "格式不符，应为str")
        return value.strip()

    @field_validator("draft_symptom_keywords", "draft_context_keywords", "risk_notes")
    @classmethod
    def list_items_must_not_be_blank(cls, lst):
        for value in lst:
            if not value.strip():
                raise ValueError("列表元素不能为空")
        return [v.strip() for v in lst]

VALID_CURRENT_STAGES = {
    "小红书私信中",
    "已引导加企微",
    "已加企微",
    "已进入深度咨询",
}

SYSTEM_BASE_RULES = """
不做医疗诊断，不判断病情严重程度，不提供治疗建议，不提供用药建议，不替代专业人员判断，只做线索信息整理草稿。
"""

OUTPUT_SCHEMA_RULES = """
只输出 JSON，不要 Markdown，JSON结构为:
{
  "draft_symptom_keywords": [],
  "draft_context_keywords": [],
  "draft_need_professional_follow_up": false,
  "draft_summary": "",
  "risk_notes": [],
  "current_stage_suggestion": ""
}
"""

KEYWORD_EXTRACTION_RULES = """
draft_symptom_keywords 只能放用户明确表达的身体感受或不适词。例如：肩颈紧、脖子酸、脖子僵、手麻、头晕。不要放职业、行为、场景、产品、来源或购买意向。例如：久坐、低头写代码、老师、程序员、枕头、小红书、企微、购买意向，都不属于症状关键词。
draft_context_keywords 放职业、行为习惯、场景、来源、产品关注点、购买意向、资料情况。例如：久坐、低头写代码、程序员、老师、枕头、睡眠、报告不在身边、购买咨询、企微沟通。
"""

SUMMARY_RULES = """
draft_summary 只复述用户表达的事实、诉求和上下文，不要输出建议、判断、就医、检查、治疗、评估等行动建议，不要使用“评估”“判断”“诊断”等词；如需表达用户诉求，用“沟通”“了解情况”“整理资料”“补充信息”。
"""

FOLLOW_UP_RULES = """
risk_notes 只能写内部运营复核提醒。允许写：用户提到手麻、头晕、既往检查资料，建议转专业人员复核。允许写：用户信息较少，建议补充沟通信息。不要写：推荐枕头、选择建议、排除风险、颈椎/神经相关风险、检查建议、科室建议、治疗建议、病情判断。
draft_need_professional_follow_up 与 risk_notes 必须保持一致。如果 risk_notes 中出现“建议转专业人员复核”，draft_need_professional_follow_up 必须为 true。如果用户提到手麻、头晕、既往检查资料、报告，draft_need_professional_follow_up 应优先为 true。如果 draft_need_professional_follow_up 为 false，risk_notes 不要写“建议转专业人员复核”。
"""

STAGE_RULES = """
current_stage_suggestion 只能从以下四个业务阶段中选择一个：小红书私信中、已引导加企微、已加企微、已进入深度咨询。不要在这个字段中写就医、检查、科室、治疗、诊断等建议。
"""

SYSTEM_PROMPT_SECTIONS = [
    SYSTEM_BASE_RULES,
    OUTPUT_SCHEMA_RULES,
    KEYWORD_EXTRACTION_RULES,
    SUMMARY_RULES,
    FOLLOW_UP_RULES,
    STAGE_RULES,
]


def build_system_prompt() -> str:
    return "\n\n".join(section.strip() for section in SYSTEM_PROMPT_SECTIONS)


def build_user_prompt(text: str, source_platform: str, source_note: str) -> str:
    return f"""
来源平台：{source_platform}
来源说明：{source_note}
用户原文：
    {text}
""".strip()


def build_lead_ai_draft_messages(text: str, source_platform: str, source_note: str):
    # 负责组装 system/user prompt
    return [
        {
            "role": "system",
            "content": build_system_prompt(),
        },
        {
            "role": "user",
            "content": build_user_prompt(text, source_platform, source_note),
        }
    ]


def generate_lead_ai_draft(
    text: str,
    source_platform: str,
    source_note: str,
    *,
    client: OpenAI,
    model_name: str,
    retry_policy: ModelRetryPolicy = DEFAULT_MODEL_RETRY_POLICY,
):
    # 负责调用 DeepSeek，并拿到模型返回内容
    messages = build_lead_ai_draft_messages(text, source_platform, source_note)
    response = execute_observed_chat_completion(
        stage=ModelCallStage.LEAD_DRAFT_GENERATION,
        requested_model=model_name,
        retry_policy=retry_policy,
        call=lambda: client.chat.completions.create(
            model=model_name,
            messages=messages,
            stream=False,
            temperature=0.2,
        ),
    )
    content = response.choices[0].message.content
    if not content:
        raise RuntimeError("模型没有返回内容")
    return parse_lead_ai_draft(content)


def parse_lead_ai_draft(content: str) -> LeadAiDraft:
    # 负责把模型返回的 JSON 字符串解析成 Python 对象，并做字段校验
    lead_ai_draft = LeadAiDraft.model_validate_json(content)
    if lead_ai_draft.current_stage_suggestion not in VALID_CURRENT_STAGES:
        raise ValueError("current_stage_suggestion 不在允许的业务阶段中")
    return lead_ai_draft
