import json
from types import SimpleNamespace

import app.rag_comparison_probe as comparison_probe
from app.services.knowledge_retrieval_service import KnowledgeRetrievalResult
from app.services.rag_citation_service import RagLeadAiDraft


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


def make_payload(
    cited_knowledge_ids: list[str] | None = None,
) -> str:
    payload: dict[str, object] = {
        "draft_symptom_keywords": ["脖子酸"],
        "draft_context_keywords": ["久坐"],
        "draft_need_professional_follow_up": False,
        "draft_summary": "用户表示久坐后脖子酸，希望进一步了解情况。",
        "risk_notes": [],
        "current_stage_suggestion": "小红书私信中",
    }
    if cited_knowledge_ids is not None:
        payload["cited_knowledge_ids"] = cited_knowledge_ids
    return json.dumps(payload, ensure_ascii=False)


class FakeCompletions:
    def __init__(self, contents: list[str]) -> None:
        self.contents = contents
        self.calls: list[dict[str, object]] = []

    def create(self, **kwargs: object) -> SimpleNamespace:
        self.calls.append(kwargs)
        content = self.contents.pop(0)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=content),
                )
            ],
            model="fake-deepseek",
            usage=SimpleNamespace(
                prompt_tokens=100,
                completion_tokens=50,
                total_tokens=150,
            ),
        )


class FakeClient:
    def __init__(self, contents: list[str]) -> None:
        self.completions = FakeCompletions(contents)
        self.chat = SimpleNamespace(completions=self.completions)


def test_comparison_cases_cover_three_different_observation_goals() -> None:
    assert [case.name for case in comparison_probe.COMPARISON_CASES] == [
        "规则重叠样例",
        "可能存在 RAG 增量的样例",
        "范围外负样例",
    ]
    assert "手麻" in comparison_probe.COMPARISON_CASES[0].text
    assert "购买打算" in comparison_probe.COMPARISON_CASES[1].text
    assert "天气" in comparison_probe.COMPARISON_CASES[2].text


def test_run_comparison_case_keeps_inputs_and_model_parameters_fair(
    monkeypatch,
) -> None:
    retrieval_results = [
        make_retrieval_result(1),
        make_retrieval_result(2),
    ]
    retrieval_call: dict[str, object] = {}

    def fake_retrieve_knowledge_chunks(**kwargs):
        retrieval_call.update(kwargs)
        return retrieval_results

    monkeypatch.setattr(
        comparison_probe,
        "retrieve_knowledge_chunks",
        fake_retrieve_knowledge_chunks,
    )

    fake_client = FakeClient([
        make_payload(),
        make_payload(["K1"]),
    ])
    case = comparison_probe.COMPARISON_CASES[0]

    observation = comparison_probe.run_comparison_case(
        case=case,
        embedding_model=object(),
        db_session=object(),
        deepseek_client=fake_client,
    )

    assert retrieval_call["query_text"] == case.text
    assert retrieval_call["top_k"] == comparison_probe.TOP_K
    assert (
        retrieval_call["embedding_model_name"]
        == comparison_probe.EMBEDDING_MODEL_NAME
    )

    assert len(fake_client.completions.calls) == 2
    fixed_call, rag_call = fake_client.completions.calls
    for call in (fixed_call, rag_call):
        assert call["model"] == comparison_probe.DEEPSEEK_MODEL
        assert call["temperature"] == comparison_probe.TEMPERATURE
        assert call["stream"] is False

    fixed_messages = fixed_call["messages"]
    rag_messages = rag_call["messages"]
    assert case.text in fixed_messages[1]["content"]
    assert case.text in rag_messages[1]["content"]
    assert "<retrieved_context" not in fixed_messages[1]["content"]
    assert '<retrieved_context status="available">' in rag_messages[1]["content"]

    assert observation.fixed_prompt.validation_error is None
    assert observation.citation_rag.validation_error is None
    assert isinstance(observation.citation_rag.parsed_draft, RagLeadAiDraft)
    assert observation.citation_rag.parsed_draft.cited_knowledge_ids == ["K1"]
    assert observation.citation_rag.parsed_draft.used_rag is True


def test_run_comparison_case_preserves_invalid_rag_raw_output(
    monkeypatch,
) -> None:
    retrieval_results = [make_retrieval_result(1)]
    monkeypatch.setattr(
        comparison_probe,
        "retrieve_knowledge_chunks",
        lambda **kwargs: retrieval_results,
    )
    invalid_rag_content = make_payload(["K2"])
    fake_client = FakeClient([
        make_payload(),
        invalid_rag_content,
    ])

    observation = comparison_probe.run_comparison_case(
        case=comparison_probe.COMPARISON_CASES[0],
        embedding_model=object(),
        db_session=object(),
        deepseek_client=fake_client,
    )

    assert observation.fixed_prompt.parsed_draft is not None
    assert observation.citation_rag.raw_content == invalid_rag_content
    assert observation.citation_rag.parsed_draft is None
    assert "存在非法引用" in observation.citation_rag.validation_error
