from datetime import datetime

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.analytics_query import RefuseReasonCode
from app.schemas.analytics_question_answering import (
    AnalyticsQuestionFailureReasonCode,
    AnalyticsQuestionRefused,
    AnalyticsQuestionRequest,
    AnalyticsQuestionResponse,
)


REQUEST_AT = datetime.fromisoformat("2026-08-23T12:00:00+08:00")


def test_request_normalizes_question_and_forbids_extra_fields() -> None:
    request = AnalyticsQuestionRequest(question="  7 月新增线索数  ")

    assert request.question == "7 月新增线索数"

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        AnalyticsQuestionRequest(
            question="7 月新增线索数",
            request_at=REQUEST_AT,
        )


@pytest.mark.parametrize(
    "question",
    [
        "",
        "   ",
        "问" * 1001,
    ],
)
def test_request_rejects_blank_or_oversized_question(question: str) -> None:
    with pytest.raises(ValidationError):
        AnalyticsQuestionRequest(question=question)


def test_public_response_uses_status_discriminator() -> None:
    adapter = TypeAdapter(AnalyticsQuestionResponse)

    response = adapter.validate_python(
        {
            "status": "refused",
            "request_at": REQUEST_AT,
            "reason_code": "unsupported_question",
            "message": "该问题不属于当前线索运营复盘问数范围。",
        }
    )

    assert isinstance(response, AnalyticsQuestionRefused)
    assert response.reason_code == RefuseReasonCode.UNSUPPORTED_QUESTION

    with pytest.raises(ValidationError, match="union_tag_invalid"):
        adapter.validate_python(
            {
                "status": "unknown",
                "request_at": REQUEST_AT,
            }
        )


def test_public_failure_reason_codes_are_stable() -> None:
    assert {code.value for code in AnalyticsQuestionFailureReasonCode} == {
        "service_unavailable",
        "question_parsing_failed",
        "sql_generation_failed",
        "sql_validation_failed",
        "query_execution_failed",
        "answer_building_failed",
    }
