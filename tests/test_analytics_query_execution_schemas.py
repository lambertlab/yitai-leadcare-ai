from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import TypeAdapter, ValidationError

from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionDecision,
    AnalyticsQueryExecutionFailed,
    AnalyticsQueryExecutionReasonCode,
    AnalyticsQueryExecutionSucceeded,
    AnalyticsQueryResult,
)

EXECUTION_DECISION_ADAPTER = TypeAdapter(AnalyticsQueryExecutionDecision)
OCCURRED_AT = datetime.fromisoformat("2026-07-01T00:00:00+08:00")


def test_result_preserves_supported_values_and_serializes_stably() -> None:
    """结果合同保留精确类型，并在 JSON 模式下稳定序列化。"""
    result = AnalyticsQueryResult(
        columns=("amount", "occurred_at", "duration"),
        rows=(
            {
                "amount": Decimal("0.50"),
                "occurred_at": OCCURRED_AT,
                "duration": timedelta(hours=1, minutes=30),
            },
        ),
        row_count=1,
    )

    assert result.rows[0]["amount"] == Decimal("0.50")
    assert result.rows[0]["occurred_at"] == OCCURRED_AT
    assert result.rows[0]["duration"] == timedelta(hours=1, minutes=30)
    assert result.model_dump(mode="json") == {
        "columns": ["amount", "occurred_at", "duration"],
        "rows": [
            {
                "amount": "0.50",
                "occurred_at": "2026-07-01T00:00:00+08:00",
                "duration": "PT1H30M",
            }
        ],
        "row_count": 1,
    }


@pytest.mark.parametrize(
    "unsupported_value",
    (
        pytest.param(b"binary", id="bytes"),
        pytest.param(date(2026, 7, 1), id="date"),
        pytest.param(datetime(2026, 7, 1), id="naive_datetime"),
    ),
)
def test_result_rejects_unsupported_values(unsupported_value: object) -> None:
    """结果合同拒绝第一版不支持的单元格类型。"""
    with pytest.raises(ValidationError):
        AnalyticsQueryResult(
            columns=("value",),
            rows=({"value": unsupported_value},),
            row_count=1,
        )


@pytest.mark.parametrize(
    "columns, rows, row_count, expected_message",
    (
        pytest.param(
            (" ",),
            ({" ": 1},),
            1,
            "列名不能是空字符串或纯空白",
            id="blank_column",
        ),
        pytest.param(
            ("value", "value"),
            ({"value": 1},),
            1,
            "列名不能重复",
            id="duplicate_columns",
        ),
        pytest.param(
            ("value",),
            ({"value": 1},),
            0,
            "row_count 必须等于 rows 的实际行数",
            id="row_count_mismatch",
        ),
        pytest.param(
            ("value",),
            ({"other": 1},),
            1,
            "每一行字典的 key 集合必须和 columns 完全一致",
            id="row_keys_mismatch",
        ),
    ),
)
def test_result_rejects_invalid_structure(
    columns: tuple[str, ...],
    rows: tuple[dict[str, object], ...],
    row_count: int,
    expected_message: str,
) -> None:
    """结果合同拒绝列名、行数和行键不自洽的结构。"""
    with pytest.raises(ValidationError, match=expected_message):
        AnalyticsQueryResult(
            columns=columns,
            rows=rows,
            row_count=row_count,
        )


def test_result_rejects_extra_fields() -> None:
    """结果合同不静默忽略未声明字段。"""
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        AnalyticsQueryResult.model_validate(
            {
                "columns": ("value",),
                "rows": ({"value": 1},),
                "row_count": 1,
                "truncated": True,
            }
        )


@pytest.mark.parametrize(
    "payload, expected_type",
    (
        pytest.param(
            {
                "status": "succeeded",
                "result": {
                    "columns": ("value",),
                    "rows": ({"value": 1},),
                    "row_count": 1,
                },
            },
            AnalyticsQueryExecutionSucceeded,
            id="succeeded",
        ),
        pytest.param(
            {
                "status": "failed",
                "reason_code": "query_timeout",
            },
            AnalyticsQueryExecutionFailed,
            id="failed",
        ),
    ),
)
def test_execution_decision_uses_status_discriminator(
    payload: dict[str, object],
    expected_type: type,
) -> None:
    """执行决策按 status 鉴别成功和失败合同。"""
    decision = EXECUTION_DECISION_ADAPTER.validate_python(payload)

    assert isinstance(decision, expected_type)
    if isinstance(decision, AnalyticsQueryExecutionFailed):
        assert decision.reason_code is AnalyticsQueryExecutionReasonCode.QUERY_TIMEOUT
