"""在数据库执行前对大模型产生的 PostgreSQL 候选执行确定性安全校验。"""

import sqlglot
from sqlglot import (
    ParseError,
    exp,
)
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.scope import build_scope
from sqlglot.optimizer.qualify import qualify

from app.schemas.analytics_sql_validation import (
    SqlValidationAccepted,
    SqlValidationDecision,
    SqlValidationReasonCode,
    SqlValidationRejected,
    ValidatedSqlQuery,
)

# 经人工审核的非只读 AST 节点类型
NON_READ_ONLY_NODE_TYPES = (
    # 数据写入
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    # 对象变更
    exp.Create,
    exp.Alter,
    exp.Drop,
    exp.TruncateTable,
    exp.Comment,
    # 权限变更
    exp.Grant,
    exp.Revoke,
    # 事务、会话及外部操作
    exp.Transaction,
    exp.Commit,
    exp.Rollback,
    exp.Copy,
    exp.Execute,
    exp.Use,
    exp.Set,
    exp.Analyze,
    # 藏在 SELECT 内的非只读结构
    exp.Into,
    exp.Lock,
)

# 授权数据对象
ALLOWED_OBJECTS = {
    ("analytics_safe", "published_contents"),
    ("analytics_safe", "leads"),
    ("analytics_safe", "lead_stage_events"),
}

# 安全 Schema
SAFE_SCHEMA = {
    "analytics_safe": {
        "published_contents": {
            "content_id": "VARCHAR",
            "content_name": "VARCHAR",
            "platform": "VARCHAR",
            "published_at": "TIMESTAMPTZ",
        },
        "leads": {
            "lead_id": "VARCHAR",
            "established_at": "TIMESTAMPTZ",
            "source_platform": "VARCHAR",
            "source_content_id": "VARCHAR",
            "current_stage": "VARCHAR",
            "need_professional_follow_up": "BOOLEAN",
        },
        "lead_stage_events": {
            "lead_id": "VARCHAR",
            "stage": "VARCHAR",
            "occurred_at": "TIMESTAMPTZ",
        },
    },
}

# 函数名称白名单
ALLOWED_FUNCTION_NAMES = {
    "COUNT",
    "COALESCE",
    "NULLIF",
    "MIN",
    "PERCENTILE_CONT",
    "CAST",
    "EXISTS",
}


def _contains_non_read_only_operation(statement: exp.Expr) -> bool:
    """遍历整棵 AST，判断是否包含已审核的非只读节点。"""

    return any(
        isinstance(node, NON_READ_ONLY_NODE_TYPES)
        for node in statement.walk()
    )


def _has_unsupported_query_shape(statement: exp.Expr) -> bool:
    """判断查询是否超出第一版已审核结构范围。"""

    if not isinstance(statement, exp.Select):
        return True
    if statement.find(exp.SetOperation) is not None:
        return True
    with_nodes = statement.find_all(exp.With)
    if any(with_node.args.get("recursive") for with_node in with_nodes):
        return True
    return False


def _contains_disallowed_object(statement: exp.Expr) -> bool:
    """按作用域检查持久数据来源，无法可靠解析时失败关闭。"""

    try:
        root_scope = build_scope(statement)

        # 无法可靠确认数据来源
        if root_scope is None:
            return True

        # 遍历所有作用域
        for scope in root_scope.traverse():
            # value: (FROM/JOIN 中的引用节点, 解析后的真实来源)
            for _, source in scope.selected_sources.values():
                if isinstance(source, exp.Table):
                    if (
                        source.catalog
                        or (source.db, source.name) not in ALLOWED_OBJECTS
                    ):
                        return True

        return False
    except OptimizeError:
        return True


def _contains_disallowed_column(statement: exp.Expr) -> bool:
    """在 AST 副本上校验字段来源、歧义和派生作用域。"""

    try:
        qualify(
            expression=statement.copy(),
            dialect="postgres",
            schema=SAFE_SCHEMA,
            validate_qualify_columns=True,
            quote_identifiers=False,
            identify=False,
        )
        return False
    except OptimizeError:
        return True


def _is_allowed_count_star(star: exp.Star) -> bool:
    """判断星号是否为明确允许的标准 count(*) 参数。"""

    return isinstance(star.parent, exp.Count) and star.arg_key == "this"


def _is_synthetic_values_star(star: exp.Star) -> bool:
    """识别 SQLGlot 30.17.0 为 CTE VALUES 合成的内部星号。"""

    if not (
        isinstance(star.parent, exp.Select)
        and star.arg_key == "expressions"
        and star.meta.get("start") == 0
        and star.meta.get("end") == 0
    ):
        return False

    from_clause = star.parent.args.get("from_")
    if not isinstance(from_clause, exp.From):
        return False

    values_source = from_clause.this
    return (
        isinstance(values_source, exp.Values)
        and values_source.alias == "_values"
    )


def _contains_wildcard_projection(statement: exp.Expr) -> bool:
    """拒绝投影内除 count(*) 与合成 VALUES 星号外的通配符。"""

    # 遍历所有 Select 节点
    for select in statement.find_all(exp.Select):
        # 遍历当前 Select 节点后面的投影列表，也就是当前 Select 要输出的每一个表达式
        for projection in select.expressions:
            # 递归检查当前 projection 内部有没有 *
            for star in projection.find_all(exp.Star):
                if _is_allowed_count_star(star) or _is_synthetic_values_star(star):
                    continue
                return True
    return False


def _get_function_name(function: exp.Func) -> str:
    """获取自由名称或 SQLGlot 已识别函数的大写规范名。"""

    if isinstance(function, exp.Anonymous):
        # 无法映射到内置类型的自由名称函数
        return function.name.upper()

    # SQLGlot 已识别的函数
    return function.sql_name().upper()


def _contains_disallowed_function(statement: exp.Expr) -> bool:
    """跳过 SQLGlot 语法结构后，按规范名检查函数白名单。"""

    for function in statement.find_all(exp.Func):
        if (
            isinstance(function, exp.Connector)
            or isinstance(function, exp.Case)
            or (
                isinstance(function, exp.If)
                and isinstance(function.parent, exp.Case)
            )
        ):
            continue

        function_name = _get_function_name(function)
        if function_name not in ALLOWED_FUNCTION_NAMES:
            return True
    return False


def validate_sql_candidate(raw_sql: str) -> SqlValidationDecision:
    """按固定优先级校验原始 SQL，并返回接受或结构化拒绝结果。"""

    # 空内容
    if not raw_sql.strip():
        return SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.EMPTY_SQL,
        )

    # SQLGlot 解析异常
    try:
        expressions = sqlglot.parse(raw_sql, dialect="postgres")
        statements = [
            expression
            for expression in expressions
            if expression is not None
        ]
    except ParseError:
        return SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.PARSE_ERROR,
        )
    if not statements:
        return SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.EMPTY_SQL,
        )

    # 有效语句数量大于 1
    if len(statements) > 1:
        return SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.MULTIPLE_STATEMENTS,
        )

    statement = statements[0]

    # 包含非只读节点
    if _contains_non_read_only_operation(statement):
        return SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.NON_READ_ONLY_STATEMENT,
        )

    # 属于不支持结构
    if _has_unsupported_query_shape(statement):
        return SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.UNSUPPORTED_QUERY_SHAPE,
        )

    # 对象未授权
    if _contains_disallowed_object(statement):
        return SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.DISALLOWED_OBJECT,
        )

    # 未达到安全 Schema 的标准
    if _contains_disallowed_column(statement):
        return SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.DISALLOWED_COLUMN,
        )

    # 包含通配投影
    if _contains_wildcard_projection(statement):
        return SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.WILDCARD_PROJECTION,
        )

    # 包含未授权函数
    if _contains_disallowed_function(statement):
        return SqlValidationRejected(
            status="rejected",
            reason_code=SqlValidationReasonCode.DISALLOWED_FUNCTION,
        )

    return SqlValidationAccepted(
        status="accepted",
        query=ValidatedSqlQuery(
            sql=raw_sql,
        ),
    )
