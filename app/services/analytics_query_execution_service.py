"""使用独立只读 Session 受限执行已通过 U7 校验的分析 SQL。"""

from collections.abc import Callable

from pydantic import ValidationError
from sqlalchemy import text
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
    AnalyticsQueryExecutionDecision,
    AnalyticsQueryExecutionReasonCode,
    AnalyticsQueryExecutionSucceeded,
    AnalyticsQueryResult,
)
from app.schemas.analytics_sql_validation import ValidatedSqlQuery

EXPECTED_READER_ROLE = "yitai_analytics_reader"
DEFAULT_STATEMENT_TIMEOUT_MS = 3000
DEFAULT_MAX_ROWS = 100
DEFAULT_MAX_COLUMNS = 20
QUERY_CANCELED_SQLSTATE = "57014"

SessionFactory = Callable[[], Session]


def _create_default_reader_session() -> Session:
    """延迟导入并创建默认分析 reader Session。"""
    from app.core.analytics_database import AnalyticsReaderSessionLocal

    return AnalyticsReaderSessionLocal()


def _validate_execution_limits(
    statement_timeout_ms: int,
    max_rows: int,
    max_columns: int,
) -> None:
    """在建立数据库连接前校验单次查询执行限制。"""
    if not all(
        (
            statement_timeout_ms > 0,
            1 <= max_rows <= 100,
            1 <= max_columns <= 20,
        )
    ):
        raise ValueError(
            "配置不合法: "
            f"statement_timeout_ms: {statement_timeout_ms}, "
            f"max_rows: {max_rows}, "
            f"max_columns: {max_columns}"
        )


def _failed(
    reason_code: AnalyticsQueryExecutionReasonCode,
) -> AnalyticsQueryExecutionFailed:
    """按稳定原因编码构造受控执行失败结果。"""
    return AnalyticsQueryExecutionFailed(
        status="failed",
        reason_code=reason_code,
    )


def _has_safe_execution_context(connection: Connection) -> bool:
    """强制只读事务并核对固定 reader 身份与只读状态。"""
    connection.execute(text("SET TRANSACTION READ ONLY"))
    result = connection.execute(
        text(
            "SELECT current_user, "
            "current_setting('transaction_read_only')"
        )
    )
    current_user, transaction_read_only = result.one()
    return (
        current_user == EXPECTED_READER_ROLE
        and transaction_read_only == "on"
    )


def _set_statement_timeout(connection: Connection, timeout_ms: int) -> None:
    """使用参数绑定设置仅当前事务生效的语句超时。"""
    connection.execute(
        text("SELECT set_config('statement_timeout', :timeout_value, true)"),
        {
            "timeout_value": f"{timeout_ms}ms",
        },
    )


def execute_validated_query(
    query: ValidatedSqlQuery,
    *,
    session_factory: SessionFactory | None = None,
    statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS,
    max_rows: int = DEFAULT_MAX_ROWS,
    max_columns: int = DEFAULT_MAX_COLUMNS,
) -> AnalyticsQueryExecutionDecision:
    """创建固定 reader 事务并把受限查询结果转换为稳定合同。"""
    _validate_execution_limits(statement_timeout_ms, max_rows, max_columns)

    selected_session_factory = (
        session_factory
        if session_factory is not None
        else _create_default_reader_session
    )

    try:
        session = selected_session_factory()
    except (RuntimeError, SQLAlchemyError):
        return _failed(AnalyticsQueryExecutionReasonCode.DATABASE_UNAVAILABLE)

    try:
        with session:
            with session.begin():
                connection = session.connection()
                if not _has_safe_execution_context(connection):
                    return _failed(
                        AnalyticsQueryExecutionReasonCode.UNSAFE_EXECUTION_CONTEXT
                    )
                _set_statement_timeout(connection, statement_timeout_ms)
                return _execute_query_in_transaction(
                    connection=connection,
                    query=query,
                    max_rows=max_rows,
                    max_columns=max_columns,
                )
    except SQLAlchemyTimeoutError:
        return _failed(AnalyticsQueryExecutionReasonCode.DATABASE_UNAVAILABLE)
    except DBAPIError as error:
        return _classify_dbapi_error(error)


def _execute_query_in_transaction(
    connection: Connection,
    query: ValidatedSqlQuery,
    max_rows: int,
    max_columns: int,
) -> AnalyticsQueryExecutionDecision:
    """在已受控的事务中原样执行 SQL 并限量转换结果。"""
    with connection.exec_driver_sql(
        query.sql,
        execution_options={"yield_per": max_rows + 1},
    ) as result:
        columns = tuple(result.keys())
        if len(columns) > max_columns:
            return _failed(AnalyticsQueryExecutionReasonCode.RESULT_TOO_LARGE)
        if not columns:
            return _failed(AnalyticsQueryExecutionReasonCode.INVALID_RESULT_SHAPE)
        if any(not column.strip() for column in columns):
            return _failed(AnalyticsQueryExecutionReasonCode.INVALID_RESULT_SHAPE)
        if len(set(columns)) != len(columns):
            return _failed(AnalyticsQueryExecutionReasonCode.INVALID_RESULT_SHAPE)

        row_mappings = result.mappings().fetchmany(max_rows + 1)
        if len(row_mappings) > max_rows:
            return _failed(AnalyticsQueryExecutionReasonCode.RESULT_TOO_LARGE)

        rows = tuple(dict(row) for row in row_mappings)

        try:
            analytics_result = AnalyticsQueryResult(
                columns=columns,
                rows=rows,
                row_count=len(rows),
            )
        except ValidationError:
            return _failed(AnalyticsQueryExecutionReasonCode.INVALID_RESULT_SHAPE)

    return AnalyticsQueryExecutionSucceeded(
        status="succeeded",
        result=analytics_result,
    )


def _classify_dbapi_error(error: DBAPIError) -> AnalyticsQueryExecutionFailed:
    """按固定优先级把驱动异常分类为受控执行失败。"""
    sqlstate = getattr(error.orig, "sqlstate", None)

    if sqlstate == QUERY_CANCELED_SQLSTATE:
        return _failed(AnalyticsQueryExecutionReasonCode.QUERY_TIMEOUT)

    if error.connection_invalidated:
        return _failed(AnalyticsQueryExecutionReasonCode.DATABASE_UNAVAILABLE)

    if isinstance(error, OperationalError):
        return _failed(AnalyticsQueryExecutionReasonCode.DATABASE_UNAVAILABLE)

    return _failed(AnalyticsQueryExecutionReasonCode.DATABASE_EXECUTION_ERROR)
