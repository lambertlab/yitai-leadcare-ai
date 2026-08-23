import pytest

from analytics_sql_test_cases import U6_FROZEN_SQL_CANDIDATES
from app.schemas.analytics_sql_validation import (
    SqlValidationAccepted,
    SqlValidationReasonCode,
    SqlValidationRejected,
)
from app.services.analytics_sql_validation_service import (
    validate_sql_candidate,
)


def test_validate_sql_candidate_accepted() -> None:
    raw_sql = """
    SELECT count(DISTINCT lead_id)
    FROM analytics_safe.leads;
    """
    sql_validate_decision = validate_sql_candidate(raw_sql)
    assert isinstance(sql_validate_decision, SqlValidationAccepted)
    assert sql_validate_decision.status == "accepted"
    assert sql_validate_decision.query.sql == raw_sql


@pytest.mark.parametrize(
    ("raw_sql", "expected_reason_code"),
    (
        pytest.param(
            "-- only comment",
            SqlValidationReasonCode.EMPTY_SQL,
            id="empty_sql",
        ),
        pytest.param(
            "SELECT (",
            SqlValidationReasonCode.PARSE_ERROR,
            id="parse_error",
        ),
        pytest.param(
            "SELECT 1; SELECT 2",
            SqlValidationReasonCode.MULTIPLE_STATEMENTS,
            id="multiple_statements",
        ),
        pytest.param(
            """WITH deleted AS (
    DELETE FROM analytics_safe.leads
    RETURNING lead_id
)
SELECT lead_id FROM deleted;""",
            SqlValidationReasonCode.NON_READ_ONLY_STATEMENT,
            id="non_read_only_statement",
        ),
        pytest.param(
            "SELECT 1 UNION SELECT 2",
            SqlValidationReasonCode.UNSUPPORTED_QUERY_SHAPE,
            id="unsupported_query_shape",
        ),
        pytest.param(
            "SELECT lead_id FROM analytics.leads",
            SqlValidationReasonCode.DISALLOWED_OBJECT,
            id="disallowed_object",
        ),
        pytest.param(
            "SELECT phone_number FROM analytics_safe.leads",
            SqlValidationReasonCode.DISALLOWED_COLUMN,
            id="disallowed_column",
        ),
        pytest.param(
            "SELECT * FROM analytics_safe.leads",
            SqlValidationReasonCode.WILDCARD_PROJECTION,
            id="wildcard_projection",
        ),
        pytest.param(
            "SELECT pg_sleep(1)",
            SqlValidationReasonCode.DISALLOWED_FUNCTION,
            id="disallowed_function",
        ),
    ),
)
def test_validate_sql_candidate_rejected(
    raw_sql: str,
    expected_reason_code: SqlValidationReasonCode,
) -> None:
    sql_validate_decision = validate_sql_candidate(raw_sql)
    assert isinstance(sql_validate_decision, SqlValidationRejected)
    assert sql_validate_decision.status == "rejected"
    assert sql_validate_decision.reason_code == expected_reason_code


def test_validate_complete_but_valid_sql_candidate_accepted() -> None:
    raw_sql = """WITH stage_domain(stage, sort_order) AS (
    VALUES ('level_one', 1), ('wechat_added', 2)
),
cohort AS (
    SELECT lead_id, current_stage
    FROM analytics_safe.leads
)
SELECT d.stage, count(c.lead_id) AS lead_count
FROM stage_domain AS d
LEFT JOIN cohort AS c ON c.current_stage = d.stage
GROUP BY d.stage, d.sort_order
ORDER BY d.sort_order;"""
    sql_validate_decision = validate_sql_candidate(raw_sql)
    assert isinstance(sql_validate_decision, SqlValidationAccepted)
    assert sql_validate_decision.status == "accepted"
    assert sql_validate_decision.query.sql == raw_sql


@pytest.mark.parametrize(
    "raw_sql",
    [
        "",
        " \n\t",
        ";",
        "/* only comment */",
    ],
)
def test_empty_sql_variants_are_rejected(raw_sql: str) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationRejected)
    assert result.reason_code is SqlValidationReasonCode.EMPTY_SQL


def test_empty_statement_fragments_do_not_create_false_multiple_statements() -> None:
    raw_sql = "SELECT 1;;"

    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationAccepted)
    assert result.query.sql == raw_sql


@pytest.mark.parametrize(
    "raw_sql",
    [
        "INSERT INTO analytics_safe.leads (lead_id) VALUES ('L9')",
        "UPDATE analytics_safe.leads SET current_stage = 'level_one'",
        "DELETE FROM analytics_safe.leads",
        "CREATE TABLE analytics_safe.tmp (id integer)",
        "DROP VIEW analytics_safe.leads",
        "GRANT SELECT ON analytics_safe.leads TO PUBLIC",
        "BEGIN",
        "SELECT lead_id INTO temp_leads FROM analytics_safe.leads",
        "SELECT lead_id FROM analytics_safe.leads FOR UPDATE",
    ],
)
def test_non_read_only_variants_are_rejected(raw_sql: str) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationRejected)
    assert result.reason_code is SqlValidationReasonCode.NON_READ_ONLY_STATEMENT


@pytest.mark.parametrize(
    "raw_sql",
    [
        "SELECT 1 UNION SELECT 2",
        "SELECT 1 INTERSECT SELECT 1",
        "SELECT 1 EXCEPT SELECT 2",
        (
            "WITH RECURSIVE seq(n) AS ("
            "SELECT 1 UNION ALL SELECT n + 1 FROM seq WHERE n < 3"
            ") SELECT n FROM seq"
        ),
        "VALUES (1)",
    ],
)
def test_unsupported_query_shapes_are_rejected(raw_sql: str) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationRejected)
    assert result.reason_code is SqlValidationReasonCode.UNSUPPORTED_QUERY_SHAPE


@pytest.mark.parametrize(
    "raw_sql",
    [
        "SELECT lead_id FROM analytics.leads",
        "SELECT lead_id FROM public.leads",
        "SELECT usename FROM pg_catalog.pg_user",
        "SELECT lead_id FROM leads",
        "SELECT lead_id FROM reporting.analytics_safe.leads",
        (
            "WITH hidden AS (SELECT secret_id FROM public.secrets) "
            "SELECT 1"
        ),
        (
            "SELECT l.lead_id FROM analytics_safe.leads AS l "
            "JOIN analytics_safe.lead_stage_events AS l ON TRUE"
        ),
    ],
)
def test_disallowed_object_variants_are_rejected(raw_sql: str) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationRejected)
    assert result.reason_code is SqlValidationReasonCode.DISALLOWED_OBJECT


@pytest.mark.parametrize(
    "raw_sql",
    [
        "SELECT phone_number FROM analytics_safe.leads",
        (
            "SELECT lead_id FROM analytics_safe.leads AS l "
            "JOIN analytics_safe.lead_stage_events AS e "
            "ON e.lead_id = l.lead_id"
        ),
        (
            "WITH invalid_columns AS ("
            "SELECT phone_number FROM analytics_safe.leads"
            ") SELECT phone_number FROM invalid_columns"
        ),
    ],
)
def test_disallowed_column_variants_are_rejected(raw_sql: str) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationRejected)
    assert result.reason_code is SqlValidationReasonCode.DISALLOWED_COLUMN


@pytest.mark.parametrize(
    "raw_sql",
    [
        "SELECT * FROM analytics_safe.leads",
        "SELECT l.* FROM analytics_safe.leads AS l",
        (
            "WITH cohort AS (SELECT * FROM analytics_safe.leads) "
            "SELECT lead_id FROM cohort"
        ),
        "SELECT count(l.*) FROM analytics_safe.leads AS l",
        "SELECT ROW(l.*) FROM analytics_safe.leads AS l",
        "SELECT * FROM (VALUES (1)) AS _values(value)",
    ],
)
def test_explicit_wildcard_variants_are_rejected(raw_sql: str) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationRejected)
    assert result.reason_code is SqlValidationReasonCode.WILDCARD_PROJECTION


@pytest.mark.parametrize(
    "raw_sql",
    [
        "SELECT pg_sleep(1)",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT random()",
        "SELECT now()",
        "SELECT current_date",
        "SELECT sum(1)",
        (
            "SELECT EXTRACT(EPOCH FROM established_at) "
            "FROM analytics_safe.leads"
        ),
        "SELECT timestamptz('2026-07-01T00:00:00+08:00')",
        "SELECT IF(TRUE, 1, 0)",
    ],
)
def test_disallowed_function_variants_are_rejected(raw_sql: str) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationRejected)
    assert result.reason_code is SqlValidationReasonCode.DISALLOWED_FUNCTION


@pytest.mark.parametrize(
    "raw_sql",
    [
        "SELECT count(*) FROM analytics_safe.leads",
        "SELECT coalesce(count(*), 0) FROM analytics_safe.leads",
        "SELECT nullif(count(*), 0) FROM analytics_safe.leads",
        "SELECT min(established_at) FROM analytics_safe.leads",
        "SELECT CAST(count(*) AS numeric) FROM analytics_safe.leads",
        (
            "SELECT percentile_cont(0.5) WITHIN GROUP "
            "(ORDER BY established_at) FROM analytics_safe.leads"
        ),
        (
            "SELECT CASE WHEN current_stage = 'level_one' "
            "AND need_professional_follow_up IS TRUE "
            "THEN 1 ELSE 0 END AS flag FROM analytics_safe.leads"
        ),
        (
            "SELECT lead_id FROM analytics_safe.leads "
            "WHERE current_stage = 'level_one' "
            "OR current_stage = 'wechat_added'"
        ),
        (
            "WITH a(x) AS (VALUES (1)), b(y) AS (VALUES (2)) "
            "SELECT a.x, b.y FROM a CROSS JOIN b"
        ),
        (
            "SELECT count(DISTINCT CASE WHEN EXISTS ("
            "SELECT 1 FROM analytics_safe.lead_stage_events AS e "
            "WHERE e.lead_id = l.lead_id "
            "AND e.stage = 'wechat_added'"
            ") THEN l.lead_id END) AS converted_count "
            "FROM analytics_safe.leads AS l"
        ),
    ],
)
def test_reviewed_function_and_structure_variants_are_accepted(raw_sql: str) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationAccepted)
    assert result.query.sql == raw_sql


@pytest.mark.parametrize(
    ("raw_sql", "expected_reason_code"),
    [
        (
            "SELECT 1; DELETE FROM analytics.leads",
            SqlValidationReasonCode.MULTIPLE_STATEMENTS,
        ),
        (
            "DELETE FROM analytics.leads",
            SqlValidationReasonCode.NON_READ_ONLY_STATEMENT,
        ),
        (
            "SELECT phone_number FROM analytics.leads",
            SqlValidationReasonCode.DISALLOWED_OBJECT,
        ),
        (
            "SELECT phone_number, * FROM analytics_safe.leads",
            SqlValidationReasonCode.DISALLOWED_COLUMN,
        ),
        (
            "SELECT *, pg_sleep(1) FROM analytics_safe.leads",
            SqlValidationReasonCode.WILDCARD_PROJECTION,
        ),
    ],
)
def test_rejection_reason_precedence_is_stable(
    raw_sql: str,
    expected_reason_code: SqlValidationReasonCode,
) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationRejected)
    assert result.reason_code is expected_reason_code


@pytest.mark.parametrize(
    "raw_sql",
    [
        pytest.param(raw_sql, id=case_id)
        for case_id, raw_sql in U6_FROZEN_SQL_CANDIDATES.items()
    ],
)
def test_u6_real_candidates_are_accepted_without_rewrite(raw_sql: str) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationAccepted)
    assert result.query.sql == raw_sql
