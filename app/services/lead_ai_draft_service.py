import os

from openai import OpenAI
from pydantic import BaseModel, field_validator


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


def get_deepseek_client():
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise RuntimeError("请先设置环境变量 DEEPSEEK_API_KEY")

    client = OpenAI(
        api_key=api_key,
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    )
    return client

def build_lead_ai_draft_messages(text: str):
    # 负责组装 system/user prompt
    return [
        {
            "role": "system",
            "content": """
                不做医疗诊断，
                不判断病情严重程度，
                不提供治疗建议，
                不提供用药建议，
                不替代专业人员判断，
                只做线索信息整理草稿，
                只输出 JSON，不要 Markdown，JSON结构为:
                    {
                      "draft_symptom_keywords": [],
                      "draft_context_keywords": [],
                      "draft_need_professional_follow_up": false,
                      "draft_summary": "",
                      "risk_notes": [],
                      "current_stage_suggestion": ""
                    }，
                current_stage_suggestion 只能从以下四个业务阶段中选择一个：小红书私信中、已引导加企微、已加企微、已进入深度咨询。不要在这个字段中写就医、检查、科室、治疗、诊断等建议，
                risk_notes 只能写内部运营复核提醒。不要输出疾病名、病因推断、科室建议、检查建议、治疗建议。可以写“用户提到手麻、头晕、既往检查资料，建议转专业人员复核”，
                draft_summary 只复述用户表达的事实、诉求和上下文，不要输出建议、判断、就医、检查、治疗、评估等行动建议。
            """
        },
        {
            "role": "user",
            "content": text
        }
    ]

def generate_lead_ai_draft(text: str):
    # 负责调用 DeepSeek，并拿到模型返回内容
    client = get_deepseek_client()
    messages = build_lead_ai_draft_messages(text)
    response = client.chat.completions.create(
        model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
        messages=messages,
        stream=False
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