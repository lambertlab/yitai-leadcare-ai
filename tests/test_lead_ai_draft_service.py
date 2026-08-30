from unittest.mock import Mock

import pytest

from app.core.model_observability import ModelCallStage
from app.services import lead_ai_draft_service
from app.services.lead_ai_draft_service import (
    build_system_prompt,
    build_user_prompt,
    generate_lead_ai_draft,
    build_lead_ai_draft_messages,
    parse_lead_ai_draft,
    VALID_CURRENT_STAGES,
)


VALID_DRAFT_JSON = """{
  "draft_symptom_keywords": ["脖子酸"],
  "draft_context_keywords": ["久坐"],
  "draft_need_professional_follow_up": false,
  "draft_summary": "用户提到久坐后脖子酸。",
  "risk_notes": [],
  "current_stage_suggestion": "小红书私信中"
}"""


def test_build_system_prompt():
    system_prompt = build_system_prompt()
    assert "不做医疗诊断" in system_prompt
    assert "不提供治疗建议" in system_prompt
    assert "不替代专业人员判断" in system_prompt


def test_build_user_prompt():
    user_prompt = build_user_prompt(
        text="你好，我最近久坐后脖子酸",
        source_platform="小红书",
        source_note="程序员久坐科普笔记评论区私信"
    )
    assert "来源平台：小红书" in user_prompt
    assert "来源说明：程序员久坐科普笔记评论区私信" in user_prompt
    assert "你好，我最近久坐后脖子酸" in user_prompt


def test_build_lead_ai_draft_messages():
    messages = build_lead_ai_draft_messages(
        text="你好，我最近久坐后脖子酸",
        source_platform="小红书",
        source_note="程序员久坐科普笔记评论区私信"
    )
    assert len(messages) == 2
    assert messages[0]["role"] == "system"
    assert messages[1]["role"] == "user"
    assert "不做医疗诊断" in messages[0]["content"]
    assert "来源平台：小红书" in messages[1]["content"]


def test_generate_lead_ai_draft_uses_explicit_runtime_dependencies(
    monkeypatch: pytest.MonkeyPatch,
):
    client = Mock()
    client.chat.completions.create.return_value.choices = [
        Mock(message=Mock(content=VALID_DRAFT_JSON))
    ]
    observer = Mock(side_effect=lambda **kwargs: kwargs["call"]())
    monkeypatch.setattr(
        lead_ai_draft_service,
        "execute_observed_chat_completion",
        observer,
    )

    draft = generate_lead_ai_draft(
        "久坐后脖子酸",
        source_platform="小红书",
        source_note="科普笔记私信",
        client=client,
        model_name="runtime-model",
    )

    assert draft.draft_context_keywords == ["久坐"]
    assert observer.call_args.kwargs["stage"] is (
        ModelCallStage.LEAD_DRAFT_GENERATION
    )
    assert observer.call_args.kwargs["requested_model"] == "runtime-model"
    client.chat.completions.create.assert_called_once_with(
        model="runtime-model",
        messages=build_lead_ai_draft_messages(
            "久坐后脖子酸",
            "小红书",
            "科普笔记私信",
        ),
        stream=False,
        temperature=0.2,
    )


def test_parse_lead_ai_draft_success():
    content = """{
      "draft_symptom_keywords": ["手麻", "头晕"],
      "draft_context_keywords": ["50多岁", "报告不在身边"],
      "draft_need_professional_follow_up": true,
      "draft_summary": "用户提到母亲有手麻、头晕，且报告不在身边，想进一步沟通。",
      "risk_notes": ["用户提到手麻、头晕、既往检查资料，建议转专业人员复核"],
      "current_stage_suggestion": "小红书私信中"
    }"""
    draft = parse_lead_ai_draft(content)
    assert draft.draft_symptom_keywords == ["手麻", "头晕"]
    assert draft.draft_context_keywords == ["50多岁", "报告不在身边"]
    assert draft.draft_need_professional_follow_up is True
    assert draft.draft_summary == "用户提到母亲有手麻、头晕，且报告不在身边，想进一步沟通。"
    assert draft.risk_notes == ["用户提到手麻、头晕、既往检查资料，建议转专业人员复核"]
    assert draft.current_stage_suggestion in VALID_CURRENT_STAGES


def test_parse_lead_ai_draft_failed():
    content = """{
      "draft_symptom_keywords": ["手麻"],
      "draft_context_keywords": ["小红书"],
      "draft_need_professional_follow_up": true,
      "draft_summary": "用户提到手麻，想进一步沟通。",
      "risk_notes": ["用户提到手麻，建议转专业人员复核"],
      "current_stage_suggestion": "建议去医院检查"
    }"""
    with pytest.raises(ValueError):
        parse_lead_ai_draft(content)
