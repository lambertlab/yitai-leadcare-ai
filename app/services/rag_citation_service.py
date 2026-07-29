from pydantic import ConfigDict, field_validator

from app.services.knowledge_retrieval_service import KnowledgeRetrievalResult
from app.services.lead_ai_draft_service import (
    LeadAiDraft,
    VALID_CURRENT_STAGES,
)
from app.services.rag_context_service import (
    build_rag_system_prompt,
    build_rag_user_prompt,
)


RAG_CITATION_RULES = """
这是带知识引用的 RAG 线索整理草稿。

在前述 JSON 结构中必须额外增加：
"cited_knowledge_ids": []

cited_knowledge_ids 必须是字符串列表，用来声明整份草稿实际使用了哪些检索资料。

只能引用 <retrieved_context> 中实际提供的 <knowledge id="..."> 编号，不得编造其他编号。

只引用生成草稿时实际使用的资料。看到了资料但没有使用时，返回空列表。

如果 <retrieved_context status="empty">，cited_knowledge_ids 必须为空列表。

同一个知识编号不得重复引用。

不要输出 used_rag，该值由后端根据通过校验的 cited_knowledge_ids 推导。
"""


class RagLeadAiDraft(LeadAiDraft):
    model_config = ConfigDict(extra="forbid")

    cited_knowledge_ids: list[str]

    @property
    def used_rag(self) -> bool:
        # 由引用列表是否非空推导 used_rag
        return bool(self.cited_knowledge_ids)

    @field_validator("cited_knowledge_ids")
    @classmethod
    def cited_knowledge_ids_validate(
        cls,
        value: list[str],
    ) -> list[str]:
        if any(not knowledge_id.strip() for knowledge_id in value):
            raise ValueError("cited_knowledge_ids 不能包含空字符串")

        return [knowledge_id.strip() for knowledge_id in value]


def parse_and_validate_rag_lead_ai_draft(
    content: str,
    retrieval_results: list[KnowledgeRetrievalResult],
) -> RagLeadAiDraft:
    # 负责把模型返回的带引用 JSON 字符串解析成 Python 对象，并做字段校验
    rag_lead_ai_draft = RagLeadAiDraft.model_validate_json(content)
    if rag_lead_ai_draft.current_stage_suggestion not in VALID_CURRENT_STAGES:
        raise ValueError("current_stage_suggestion 不在允许的业务阶段中")

    # 检查 cited_knowledge_ids 是否重复
    if len(rag_lead_ai_draft.cited_knowledge_ids) != len(
        set(rag_lead_ai_draft.cited_knowledge_ids)
    ):
        raise ValueError("cited_knowledge_ids 存在重复值")

    # 构造允许引用的 id 列表
    allowed_ids = {
        f"K{index}"
        for index, _ in enumerate(retrieval_results, start=1)
    }

    # 找出不属于本次 allowed_ids 的引用
    invalid_ids = set(rag_lead_ai_draft.cited_knowledge_ids) - allowed_ids
    if invalid_ids:
        raise ValueError(f"存在非法引用：{sorted(invalid_ids)}")

    return rag_lead_ai_draft


def build_rag_citation_system_prompt() -> str:
    # 负责 U7 的 build_rag_system_prompt() + 两个换行 + RAG_CITATION_RULES
    return f"{build_rag_system_prompt()}\n\n{RAG_CITATION_RULES.strip()}"


def build_rag_citation_lead_ai_draft_messages(
    text: str,
    source_platform: str,
    source_note: str,
    retrieval_results: list[KnowledgeRetrievalResult],
) -> list[dict[str, str]]:
    # 返回：
    # system：build_rag_citation_system_prompt()
    # user：直接复用 U7 的 build_rag_user_prompt(...)
    return [
        {
            "role": "system",
            "content": build_rag_citation_system_prompt(),
        },
        {
            "role": "user",
            "content": build_rag_user_prompt(
                text=text,
                source_platform=source_platform,
                source_note=source_note,
                retrieval_results=retrieval_results,
            ),
        },
    ]
