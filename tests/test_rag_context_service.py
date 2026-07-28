from app.services.knowledge_retrieval_service import KnowledgeRetrievalResult
from app.services.lead_ai_draft_service import (
    build_system_prompt,
    build_user_prompt,
)
from app.services.rag_context_service import (
    RAG_CONTEXT_USAGE_RULES,
    build_rag_lead_ai_draft_messages,
    build_rag_system_prompt,
    build_rag_user_prompt,
    build_retrieved_context,
)


def make_retrieval_results() -> list[KnowledgeRetrievalResult]:
    return [
        KnowledgeRetrievalResult(
            content="出现手麻、头晕等情况时，建议由专业人员复核。",
            source_file="internal/path/never-expose-first.md",
            source_title="承接链路已审核资料",
            section_path=("二、承接链路", "专业人员复核触发方向"),
            knowledge_type="internal_lead_handoff_never_expose",
            chunk_index=987654,
            cosine_distance=0.123456789,
        ),
        KnowledgeRetrievalResult(
            content="可以围绕颈椎健康做科普，并引导用户补充具体情况。",
            source_file="internal/path/never-expose-second.md",
            source_title="合规边界已审核资料",
            section_path=("一、合规边界", "允许表达的方向"),
            knowledge_type="internal_compliance_never_expose",
            chunk_index=876543,
            cosine_distance=0.234567891,
        ),
    ]


def test_build_retrieved_context_with_empty_results() -> None:
    context = build_retrieved_context([])

    assert context == "\n".join([
        '<retrieved_context status="empty">',
        "  本次没有检索到可用的已审核资料。",
        "</retrieved_context>",
    ])
    assert "<knowledge " not in context
    assert 'id="K1"' not in context


def test_build_retrieved_context_preserves_order_and_field_boundary() -> None:
    retrieval_results = make_retrieval_results()

    context = build_retrieved_context(retrieval_results)

    assert context.startswith('<retrieved_context status="available">')
    assert context.endswith("</retrieved_context>")
    assert context.count("<knowledge ") == 2
    assert context.count("</knowledge>") == 2

    first_knowledge_position = context.index('<knowledge id="K1">')
    second_knowledge_position = context.index('<knowledge id="K2">')
    assert first_knowledge_position < second_knowledge_position
    assert (
        first_knowledge_position
        < context.index(retrieval_results[0].content)
        < second_knowledge_position
    )
    assert second_knowledge_position < context.index(
        retrieval_results[1].content
    )

    for retrieval_result in retrieval_results:
        assert retrieval_result.source_title in context
        assert " > ".join(retrieval_result.section_path) in context
        assert retrieval_result.content in context

        assert retrieval_result.source_file not in context
        assert retrieval_result.knowledge_type not in context
        assert str(retrieval_result.chunk_index) not in context
        assert str(retrieval_result.cosine_distance) not in context


def test_build_rag_system_prompt_reuses_fixed_rules() -> None:
    rag_system_prompt = build_rag_system_prompt()
    fixed_system_prompt = build_system_prompt()

    assert rag_system_prompt == (
        f"{fixed_system_prompt}\n\n{RAG_CONTEXT_USAGE_RULES.strip()}"
    )
    assert "不做医疗诊断" in rag_system_prompt
    assert "<retrieved_context>" in rag_system_prompt
    assert "不得为了使用资料而强行关联无关内容" in rag_system_prompt


def test_build_rag_user_prompt_with_empty_results() -> None:
    text = "我最近久坐后脖子酸，想进一步了解。"
    source_platform = "小红书"
    source_note = "用户首次私信"

    user_prompt = build_rag_user_prompt(
        text=text,
        source_platform=source_platform,
        source_note=source_note,
        retrieval_results=[],
    )
    retrieved_context = build_retrieved_context([])
    lead_input = "\n".join([
        "<lead_input>",
        build_user_prompt(text, source_platform, source_note),
        "</lead_input>",
    ])

    assert user_prompt == f"{retrieved_context}\n\n{lead_input}"
    assert user_prompt.index("<retrieved_context") < user_prompt.index(
        "<lead_input>"
    )
    assert '<retrieved_context status="empty">' in user_prompt
    assert "<knowledge " not in user_prompt
    assert source_platform in user_prompt
    assert source_note in user_prompt
    assert text in user_prompt


def test_build_rag_lead_ai_draft_messages_with_available_results() -> None:
    text = "我最近久坐后脖子酸，偶尔手麻。"
    source_platform = "小红书"
    source_note = "用户首次私信"
    retrieval_results = make_retrieval_results()

    messages = build_rag_lead_ai_draft_messages(
        text=text,
        source_platform=source_platform,
        source_note=source_note,
        retrieval_results=retrieval_results,
    )

    assert messages == [
        {
            "role": "system",
            "content": build_rag_system_prompt(),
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
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    assert '<retrieved_context status="available">' in messages[1]["content"]
    assert messages[1]["content"].index("</retrieved_context>") < (
        messages[1]["content"].index("<lead_input>")
    )
