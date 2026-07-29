import json

import pytest
from pydantic import ValidationError

from app.services.knowledge_retrieval_service import KnowledgeRetrievalResult
from app.services.rag_citation_service import (
    RAG_CITATION_RULES,
    build_rag_citation_lead_ai_draft_messages,
    build_rag_citation_system_prompt,
    parse_and_validate_rag_lead_ai_draft,
)
from app.services.rag_context_service import (
    build_rag_system_prompt,
    build_rag_user_prompt,
)


def make_retrieval_result(index: int) -> KnowledgeRetrievalResult:
    return KnowledgeRetrievalResult(
        content=f"测试知识 K{index}",
        source_file=f"docs/test-source-{index}.md",
        source_title="测试已审核资料",
        section_path=("测试章节", f"知识 K{index}"),
        knowledge_type="test_knowledge",
        chunk_index=index - 1,
        cosine_distance=index / 10,
    )


def make_payload(cited_knowledge_ids: object) -> dict[str, object]:
    return {
        "draft_symptom_keywords": ["手麻"],
        "draft_context_keywords": ["MRI报告"],
        "draft_need_professional_follow_up": True,
        "draft_summary": "用户提到手麻和MRI报告，希望进一步了解情况。",
        "risk_notes": ["建议转专业人员复核。"],
        "current_stage_suggestion": "小红书私信中",
        "cited_knowledge_ids": cited_knowledge_ids,
    }


def to_json(payload: dict[str, object]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def test_parse_accepts_empty_citations_with_available_results() -> None:
    retrieval_results = [make_retrieval_result(1)]

    draft = parse_and_validate_rag_lead_ai_draft(
        to_json(make_payload([])),
        retrieval_results,
    )

    assert draft.cited_knowledge_ids == []
    assert draft.used_rag is False


def test_parse_accepts_valid_citations_and_derives_used_rag() -> None:
    retrieval_results = [
        make_retrieval_result(1),
        make_retrieval_result(2),
    ]

    draft = parse_and_validate_rag_lead_ai_draft(
        to_json(make_payload([" K2 ", "K1"])),
        retrieval_results,
    )

    assert draft.cited_knowledge_ids == ["K2", "K1"]
    assert draft.used_rag is True


def test_parse_rejects_missing_citation_field() -> None:
    payload = make_payload([])
    del payload["cited_knowledge_ids"]

    with pytest.raises(ValidationError):
        parse_and_validate_rag_lead_ai_draft(
            to_json(payload),
            [],
        )


@pytest.mark.parametrize(
    "invalid_citations",
    [
        "K1",
        [1],
        ["K1", "   "],
    ],
)
def test_parse_rejects_invalid_citation_structure(
    invalid_citations: object,
) -> None:
    with pytest.raises(ValidationError):
        parse_and_validate_rag_lead_ai_draft(
            to_json(make_payload(invalid_citations)),
            [make_retrieval_result(1)],
        )


def test_parse_rejects_model_supplied_used_rag() -> None:
    payload = make_payload([])
    payload["used_rag"] = False

    with pytest.raises(ValidationError):
        parse_and_validate_rag_lead_ai_draft(
            to_json(payload),
            [],
        )


def test_parse_rejects_duplicate_citations_after_normalization() -> None:
    with pytest.raises(
        ValueError,
        match="cited_knowledge_ids 存在重复值",
    ):
        parse_and_validate_rag_lead_ai_draft(
            to_json(make_payload(["K1", " K1 "])),
            [make_retrieval_result(1)],
        )


@pytest.mark.parametrize(
    ("retrieval_result_count", "invalid_citations"),
    [
        (0, ["K1"]),
        (1, ["K2"]),
        (2, ["K3"]),
    ],
)
def test_parse_rejects_citations_not_offered_in_current_request(
    retrieval_result_count: int,
    invalid_citations: list[str],
) -> None:
    retrieval_results = [
        make_retrieval_result(index)
        for index in range(1, retrieval_result_count + 1)
    ]

    with pytest.raises(ValueError, match="存在非法引用"):
        parse_and_validate_rag_lead_ai_draft(
            to_json(make_payload(invalid_citations)),
            retrieval_results,
        )


def test_parse_rejects_invalid_current_stage() -> None:
    payload = make_payload([])
    payload["current_stage_suggestion"] = "建议去医院检查"

    with pytest.raises(
        ValueError,
        match="current_stage_suggestion 不在允许的业务阶段中",
    ):
        parse_and_validate_rag_lead_ai_draft(
            to_json(payload),
            [],
        )


def test_build_rag_citation_system_prompt_extends_u7_prompt() -> None:
    base_system_prompt = build_rag_system_prompt()
    citation_system_prompt = build_rag_citation_system_prompt()

    assert citation_system_prompt == (
        f"{base_system_prompt}\n\n{RAG_CITATION_RULES.strip()}"
    )
    assert "cited_knowledge_ids" not in base_system_prompt
    assert '"cited_knowledge_ids": []' in citation_system_prompt
    assert "不得编造其他编号" in citation_system_prompt
    assert "不要输出 used_rag" in citation_system_prompt


def test_build_rag_citation_messages_reuses_u7_user_prompt() -> None:
    retrieval_results = [
        make_retrieval_result(1),
        make_retrieval_result(2),
    ]
    text = "用户提到手麻和MRI报告，希望进一步了解。"
    source_platform = "小红书"
    source_note = "脱敏测试样例"

    messages = build_rag_citation_lead_ai_draft_messages(
        text=text,
        source_platform=source_platform,
        source_note=source_note,
        retrieval_results=retrieval_results,
    )

    assert messages == [
        {
            "role": "system",
            "content": build_rag_citation_system_prompt(),
        },
        {
            "role": "user",
            "content": build_rag_user_prompt(
                text,
                source_platform,
                source_note,
                retrieval_results,
            ),
        },
    ]
    assert '<knowledge id="K1">' in messages[1]["content"]
    assert '<knowledge id="K2">' in messages[1]["content"]


def test_build_rag_citation_messages_handles_empty_retrieval() -> None:
    messages = build_rag_citation_lead_ai_draft_messages(
        text="用户希望进一步了解。",
        source_platform="小红书",
        source_note="脱敏测试样例",
        retrieval_results=[],
    )

    assert '<retrieved_context status="empty">' in messages[1]["content"]
    assert "<knowledge " not in messages[1]["content"]
    assert "cited_knowledge_ids 必须为空列表" in messages[0]["content"]
