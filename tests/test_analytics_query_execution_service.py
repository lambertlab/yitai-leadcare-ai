from collections.abc import Callable
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from sqlalchemy.engine import Connection
from sqlalchemy.exc import (
    DBAPIError,
    OperationalError,
    SQLAlchemyError,
    TimeoutError as SQLAlchemyTimeoutError,
)
from sqlalchemy.orm import Session

from app.schemas.analytics_query_execution import (
    AnalyticsQueryExecutionFailed,
    AnalyticsQueryExecutionReasonCode,
    AnalyticsQueryExecutionSucceeded,
)
from app.schemas.analytics_sql_validation import ValidatedSqlQuery
from app.services.analytics_query_execution_service import (
    EXPECTED_READER_ROLE,
    QUERY_CANCELED_SQLSTATE,
    _classify_dbapi_error,
    _execute_query_in_transaction,
    execute_validated_query,
)

TEST_SQL = "SELECT value FROM analytics_safe.leads"
TEST_QUERY = ValidatedSqlQuery(sql=TEST_SQL)


class FakeDriverError(Exception):
    """为单元测试提供可控 SQLSTATE 的最小驱动异常。"""

    def __init__(self, sqlstate: str | None = None) -> None:
        super().__init__("fake driver error")
        self.sqlstate = sqlstate


def _configure_query_result(
    connection: MagicMock,
    *,
    columns: tuple[str, ...] = ("value",),
    rows: list[dict[str, object]] | None = None,
) -> tuple[MagicMock, MagicMock, MagicMock]:
    """在 fake Connection 上配置可记录关闭与取数调用的查询结果。"""
    result_context = MagicMock(name="result_context")
    result = MagicMock(name="result")
    mapping_result = MagicMock(name="mapping_result")
    connection.exec_driver_sql.return_value = result_context
    result_context.__enter__.return_value = result
    result.keys.return_value = columns
    result.mappings.return_value = mapping_result
    mapping_result.fetchmany.return_value = rows if rows is not None else []
    return result_context, result, mapping_result


def _configure_session_execution(
    *,
    current_user: str = EXPECTED_READER_ROLE,
    transaction_read_only: str = "on",
) -> tuple[MagicMock, MagicMock, MagicMock]:
    """构造单一 Session、事务与 Connection 的无数据库执行边界。"""
    session = MagicMock(spec=Session)
    transaction = MagicMock(name="transaction")
    connection = MagicMock(spec=Connection)
    identity_result = MagicMock(name="identity_result")
    session.__enter__.return_value = session
    session.begin.return_value = transaction
    transaction.__enter__.return_value = transaction
    session.connection.return_value = connection
    identity_result.one.return_value = (
        current_user,
        transaction_read_only,
    )
    connection.execute.side_effect = [
        MagicMock(name="set_read_only_result"),
        identity_result,
        MagicMock(name="set_timeout_result"),
    ]
    return session, transaction, connection


def _session_factory(session: MagicMock) -> Callable[[], Session]:
    """把预先配置的 fake Session 包装为可注入工厂。"""
    return MagicMock(return_value=session)


def test_valid_query_result_is_converted_without_rewriting_sql() -> None:
    """合法行保留精确值，且执行 SQL 与 U7 合同原文一致。"""
    connection = MagicMock(spec=Connection)
    result_context, _, mapping_result = _configure_query_result(
        connection,
        columns=("total_count", "rate"),
        rows=[{"total_count": 6, "rate": Decimal("0.5")}],
    )

    decision = _execute_query_in_transaction(
        connection=connection,
        query=TEST_QUERY,
        max_rows=100,
        max_columns=20,
    )

    assert isinstance(decision, AnalyticsQueryExecutionSucceeded)
    assert decision.result.columns == ("total_count", "rate")
    assert decision.result.rows == ({"total_count": 6, "rate": Decimal("0.5")},)
    assert decision.result.row_count == 1
    connection.exec_driver_sql.assert_called_once_with(
        TEST_SQL,
        execution_options={"yield_per": 101},
    )
    mapping_result.fetchmany.assert_called_once_with(101)
    result_context.__exit__.assert_called_once()


def test_zero_row_result_preserves_columns() -> None:
    """零行结果仍保留数据库返回的列结构。"""
    connection = MagicMock(spec=Connection)
    _configure_query_result(
        connection,
        columns=("lead_id",),
        rows=[],
    )

    decision = _execute_query_in_transaction(
        connection=connection,
        query=TEST_QUERY,
        max_rows=100,
        max_columns=20,
    )

    assert isinstance(decision, AnalyticsQueryExecutionSucceeded)
    assert decision.result.columns == ("lead_id",)
    assert decision.result.rows == ()
    assert decision.result.row_count == 0


def test_query_result_over_max_rows_is_rejected_without_truncation() -> None:
    """第 max_rows + 1 行只用于证明超限，不返回截断结果。"""
    connection = MagicMock(spec=Connection)
    result_context, _, mapping_result = _configure_query_result(
        connection,
        rows=[{"value": 1}, {"value": 2}, {"value": 3}],
    )

    decision = _execute_query_in_transaction(
        connection=connection,
        query=TEST_QUERY,
        max_rows=2,
        max_columns=20,
    )

    assert isinstance(decision, AnalyticsQueryExecutionFailed)
    assert decision.reason_code is AnalyticsQueryExecutionReasonCode.RESULT_TOO_LARGE
    connection.exec_driver_sql.assert_called_once_with(
        TEST_SQL,
        execution_options={"yield_per": 3},
    )
    mapping_result.fetchmany.assert_called_once_with(3)
    result_context.__exit__.assert_called_once()


def test_query_result_at_max_rows_is_accepted() -> None:
    """返回行数恰好等于上限时仍是合法完整结果。"""
    connection = MagicMock(spec=Connection)
    _configure_query_result(
        connection,
        rows=[{"value": 1}, {"value": 2}],
    )

    decision = _execute_query_in_transaction(
        connection=connection,
        query=TEST_QUERY,
        max_rows=2,
        max_columns=20,
    )

    assert isinstance(decision, AnalyticsQueryExecutionSucceeded)
    assert decision.result.row_count == 2


def test_query_result_over_max_columns_is_rejected_before_reading_rows() -> None:
    """过宽结果在读取任何行前直接拒绝。"""
    connection = MagicMock(spec=Connection)
    _, _, mapping_result = _configure_query_result(
        connection,
        columns=("first", "second"),
    )

    decision = _execute_query_in_transaction(
        connection=connection,
        query=TEST_QUERY,
        max_rows=100,
        max_columns=1,
    )

    assert isinstance(decision, AnalyticsQueryExecutionFailed)
    assert decision.reason_code is AnalyticsQueryExecutionReasonCode.RESULT_TOO_LARGE
    mapping_result.fetchmany.assert_not_called()


@pytest.mark.parametrize(
    "columns",
    (
        pytest.param((), id="no_columns"),
        pytest.param((" ",), id="blank_column"),
        pytest.param(("value", "value"), id="duplicate_columns"),
    ),
)
def test_invalid_column_shapes_are_rejected(columns: tuple[str, ...]) -> None:
    """空列、空白列名和重复列名都不进入行映射。"""
    connection = MagicMock(spec=Connection)
    _, _, mapping_result = _configure_query_result(
        connection,
        columns=columns,
    )

    decision = _execute_query_in_transaction(
        connection=connection,
        query=TEST_QUERY,
        max_rows=100,
        max_columns=20,
    )

    assert isinstance(decision, AnalyticsQueryExecutionFailed)
    assert decision.reason_code is AnalyticsQueryExecutionReasonCode.INVALID_RESULT_SHAPE
    mapping_result.fetchmany.assert_not_called()


def test_unsupported_cell_value_is_rejected_as_invalid_result_shape() -> None:
    """动态数据库值无法通过严格合同时整体拒绝。"""
    connection = MagicMock(spec=Connection)
    _configure_query_result(
        connection,
        rows=[{"value": b"binary"}],
    )

    decision = _execute_query_in_transaction(
        connection=connection,
        query=TEST_QUERY,
        max_rows=100,
        max_columns=20,
    )

    assert isinstance(decision, AnalyticsQueryExecutionFailed)
    assert decision.reason_code is AnalyticsQueryExecutionReasonCode.INVALID_RESULT_SHAPE


@pytest.mark.parametrize(
    "error, expected_reason_code",
    (
        pytest.param(
            OperationalError(
                TEST_SQL,
                None,
                FakeDriverError(QUERY_CANCELED_SQLSTATE),
            ),
            AnalyticsQueryExecutionReasonCode.QUERY_TIMEOUT,
            id="query_timeout_before_operational_error",
        ),
        pytest.param(
            DBAPIError(
                TEST_SQL,
                None,
                FakeDriverError(),
                connection_invalidated=True,
            ),
            AnalyticsQueryExecutionReasonCode.DATABASE_UNAVAILABLE,
            id="connection_invalidated",
        ),
        pytest.param(
            OperationalError(TEST_SQL, None, FakeDriverError()),
            AnalyticsQueryExecutionReasonCode.DATABASE_UNAVAILABLE,
            id="other_operational_error",
        ),
        pytest.param(
            DBAPIError(TEST_SQL, None, FakeDriverError()),
            AnalyticsQueryExecutionReasonCode.DATABASE_EXECUTION_ERROR,
            id="other_dbapi_error",
        ),
    ),
)
def test_dbapi_errors_follow_fixed_classification_priority(
    error: DBAPIError,
    expected_reason_code: AnalyticsQueryExecutionReasonCode,
) -> None:
    """DBAPI 异常按超时、连接和其他执行错误的顺序分类。"""
    decision = _classify_dbapi_error(error)

    assert decision.reason_code is expected_reason_code


@pytest.mark.parametrize(
    "overrides",
    (
        pytest.param({"statement_timeout_ms": 0}, id="non_positive_timeout"),
        pytest.param({"max_rows": 0}, id="non_positive_max_rows"),
        pytest.param({"max_rows": 101}, id="max_rows_over_contract"),
        pytest.param({"max_columns": 0}, id="non_positive_max_columns"),
        pytest.param({"max_columns": 21}, id="max_columns_over_contract"),
    ),
)
def test_invalid_limits_are_rejected_before_session_creation(
    overrides: dict[str, int],
) -> None:
    """调用方限制配置错误不应触发任何数据库工厂调用。"""
    session_factory = MagicMock()

    with pytest.raises(ValueError, match="配置不合法"):
        execute_validated_query(
            TEST_QUERY,
            session_factory=session_factory,
            **overrides,
        )

    session_factory.assert_not_called()


@pytest.mark.parametrize(
    "factory_error",
    (
        pytest.param(RuntimeError("missing reader config"), id="runtime_error"),
        pytest.param(SQLAlchemyError("invalid reader config"), id="sqlalchemy_error"),
    ),
)
def test_session_factory_failure_is_database_unavailable(
    factory_error: Exception,
) -> None:
    """reader Session 无法创建时以受控不可用结果失败关闭。"""
    decision = execute_validated_query(
        TEST_QUERY,
        session_factory=MagicMock(side_effect=factory_error),
    )

    assert isinstance(decision, AnalyticsQueryExecutionFailed)
    assert decision.reason_code is AnalyticsQueryExecutionReasonCode.DATABASE_UNAVAILABLE


@pytest.mark.parametrize(
    "current_user, transaction_read_only",
    (
        pytest.param("unexpected_role", "on", id="unexpected_reader_role"),
        pytest.param(EXPECTED_READER_ROLE, "off", id="transaction_not_read_only"),
    ),
)
def test_unsafe_execution_context_stops_before_timeout_and_candidate(
    current_user: str,
    transaction_read_only: str,
) -> None:
    """身份或只读状态不符合时不设置超时、不执行候选。"""
    session, _, connection = _configure_session_execution(
        current_user=current_user,
        transaction_read_only=transaction_read_only,
    )

    decision = execute_validated_query(
        TEST_QUERY,
        session_factory=_session_factory(session),
    )

    assert isinstance(decision, AnalyticsQueryExecutionFailed)
    assert decision.reason_code is (
        AnalyticsQueryExecutionReasonCode.UNSAFE_EXECUTION_CONTEXT
    )
    assert connection.execute.call_count == 2
    connection.exec_driver_sql.assert_not_called()


def test_public_execution_sets_controls_before_candidate_and_closes_resources() -> None:
    """正常路径在候选前完成只读、身份和超时控制并关闭资源。"""
    session, transaction, connection = _configure_session_execution()
    result_context, _, _ = _configure_query_result(
        connection,
        rows=[{"value": 1}],
    )

    decision = execute_validated_query(
        TEST_QUERY,
        session_factory=_session_factory(session),
    )

    assert isinstance(decision, AnalyticsQueryExecutionSucceeded)
    assert [str(call.args[0]) for call in connection.execute.call_args_list] == [
        "SET TRANSACTION READ ONLY",
        "SELECT current_user, current_setting('transaction_read_only')",
        "SELECT set_config('statement_timeout', :timeout_value, true)",
    ]
    assert connection.execute.call_args_list[2].args[1] == {
        "timeout_value": "3000ms"
    }
    result_context.__exit__.assert_called_once()
    transaction.__exit__.assert_called_once()
    session.__exit__.assert_called_once()


def test_query_timeout_is_classified_after_transaction_and_session_exit() -> None:
    """查询超时先穿过事务与 Session 边界，再转换为受控编码。"""
    lifecycle_events: list[str] = []
    session, transaction, connection = _configure_session_execution()
    transaction.__exit__.side_effect = (
        lambda *args: lifecycle_events.append("transaction_exit") or False
    )
    session.__exit__.side_effect = (
        lambda *args: lifecycle_events.append("session_exit") or False
    )
    connection.exec_driver_sql.side_effect = OperationalError(
        TEST_SQL,
        None,
        FakeDriverError(QUERY_CANCELED_SQLSTATE),
    )

    decision = execute_validated_query(
        TEST_QUERY,
        session_factory=_session_factory(session),
    )

    assert isinstance(decision, AnalyticsQueryExecutionFailed)
    assert decision.reason_code is AnalyticsQueryExecutionReasonCode.QUERY_TIMEOUT
    assert lifecycle_events == ["transaction_exit", "session_exit"]
    assert transaction.__exit__.call_args.args[0] is OperationalError
    assert session.__exit__.call_args.args[0] is OperationalError


def test_pool_timeout_is_database_unavailable_after_context_exit() -> None:
    """等待连接池超时不误报为候选 SQL 语句超时。"""
    session, transaction, _ = _configure_session_execution()
    session.connection.side_effect = SQLAlchemyTimeoutError("pool timeout")

    decision = execute_validated_query(
        TEST_QUERY,
        session_factory=_session_factory(session),
    )

    assert isinstance(decision, AnalyticsQueryExecutionFailed)
    assert decision.reason_code is AnalyticsQueryExecutionReasonCode.DATABASE_UNAVAILABLE
    transaction.__exit__.assert_called_once()
    session.__exit__.assert_called_once()


def test_unexpected_python_error_is_not_hidden_as_database_failure() -> None:
    """普通编程错误必须继续暴露给测试和开发者。"""
    session, transaction, _ = _configure_session_execution()
    session.connection.side_effect = TypeError("programming bug")

    with pytest.raises(TypeError, match="programming bug"):
        execute_validated_query(
            TEST_QUERY,
            session_factory=_session_factory(session),
        )

    transaction.__exit__.assert_called_once()
    session.__exit__.assert_called_once()
