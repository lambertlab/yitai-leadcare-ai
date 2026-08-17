import pytest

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


U6_ACCEPTED_SQL_CANDIDATES = [
    pytest.param(
        """SELECT COUNT(DISTINCT lead_id) AS new_lead_count
FROM analytics_safe.leads
WHERE established_at >= '2026-07-01T00:00:00+08:00'
  AND established_at < '2026-08-01T00:00:00+08:00'""",
        id="new_lead_count",
    ),
    pytest.param(
        """WITH stage_domain(stage) AS (
  VALUES ('level_one'), ('wechat_guided'), ('wechat_added'), ('deep_consultation')
),
stage_counts AS (
  SELECT current_stage AS stage, count(DISTINCT lead_id) AS lead_count
  FROM analytics_safe.leads
  WHERE established_at >= TIMESTAMPTZ '2026-07-01T00:00:00+08:00'
    AND established_at < TIMESTAMPTZ '2026-08-01T00:00:00+08:00'
  GROUP BY current_stage
)
SELECT sd.stage,
       COALESCE(sc.lead_count, 0) AS lead_count
FROM stage_domain sd
LEFT JOIN stage_counts sc ON sc.stage = sd.stage
ORDER BY CASE sd.stage
           WHEN 'level_one' THEN 1
           WHEN 'wechat_guided' THEN 2
           WHEN 'wechat_added' THEN 3
           WHEN 'deep_consultation' THEN 4
         END""",
        id="current_stage_distribution",
    ),
    pytest.param(
        """SELECT
  count(DISTINCT lead_id) AS total_count,
  count(DISTINCT lead_id) FILTER (WHERE need_professional_follow_up IS TRUE) AS review_count,
  (count(DISTINCT lead_id) FILTER (WHERE need_professional_follow_up IS TRUE))::numeric / NULLIF(count(DISTINCT lead_id), 0) AS review_rate
FROM analytics_safe.leads
WHERE established_at >= '2026-07-01T00:00:00+08:00'::timestamptz
  AND established_at < '2026-08-01T00:00:00+08:00'::timestamptz;""",
        id="professional_follow_up_summary",
    ),
    pytest.param(
        """WITH cohort AS (
  SELECT DISTINCT lead_id
  FROM analytics_safe.leads
  WHERE established_at >= TIMESTAMPTZ '2026-07-01T00:00:00+08:00'
    AND established_at < TIMESTAMPTZ '2026-08-01T00:00:00+08:00'
),
converted AS (
  SELECT DISTINCT e.lead_id
  FROM analytics_safe.lead_stage_events e
  INNER JOIN cohort c ON e.lead_id = c.lead_id
  WHERE e.stage = 'wechat_added'
    AND e.occurred_at < TIMESTAMPTZ '2026-09-01T00:00:00+08:00'
)
SELECT
  COUNT(DISTINCT c.lead_id) AS total_count,
  COUNT(DISTINCT conv.lead_id) AS converted_count,
  CAST(COUNT(DISTINCT conv.lead_id) AS numeric) / NULLIF(COUNT(DISTINCT c.lead_id), 0) AS conversion_rate
FROM cohort c
LEFT JOIN converted conv ON c.lead_id = conv.lead_id;""",
        id="wechat_added_conversion_rate",
    ),
    pytest.param(
        """SELECT
  COUNT(DISTINCT l.lead_id) AS total_count,
  COUNT(DISTINCT CASE WHEN e.lead_id IS NOT NULL THEN l.lead_id END) AS converted_count,
  COUNT(DISTINCT CASE WHEN e.lead_id IS NOT NULL THEN l.lead_id END)::numeric / NULLIF(COUNT(DISTINCT l.lead_id), 0) AS conversion_rate
FROM analytics_safe.leads l
LEFT JOIN analytics_safe.lead_stage_events e
  ON l.lead_id = e.lead_id
 AND e.stage = 'deep_consultation'
 AND e.occurred_at < TIMESTAMPTZ '2026-09-01T00:00:00+08:00'
WHERE l.established_at >= TIMESTAMPTZ '2026-07-01T00:00:00+08:00'
  AND l.established_at < TIMESTAMPTZ '2026-08-01T00:00:00+08:00';""",
        id="deep_consultation_conversion_rate",
    ),
    pytest.param(
        """WITH cohort AS (
    SELECT lead_id, established_at
    FROM analytics_safe.leads
    WHERE established_at >= '2026-07-01T00:00:00+08:00'
      AND established_at < '2026-08-01T00:00:00+08:00'
),
first_reach AS (
    SELECT e.lead_id, min(e.occurred_at) AS first_reached_at
    FROM analytics_safe.lead_stage_events e
    JOIN cohort c ON e.lead_id = c.lead_id
    WHERE e.stage = 'wechat_added'
      AND e.occurred_at < '2026-09-01T00:00:00+08:00'
    GROUP BY e.lead_id
),
with_duration AS (
    SELECT c.lead_id, f.first_reached_at - c.established_at AS duration
    FROM cohort c
    LEFT JOIN first_reach f ON c.lead_id = f.lead_id
)
SELECT
    count(*) AS total_count,
    count(duration) AS valid_sample_count,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY duration) AS median_duration
FROM with_duration;""",
        id="first_wechat_added_duration",
    ),
    pytest.param(
        """WITH cohort_leads AS (
    SELECT lead_id, established_at
    FROM analytics_safe.leads
    WHERE established_at >= TIMESTAMP WITH TIME ZONE '2026-07-01T00:00:00+08:00'
      AND established_at < TIMESTAMP WITH TIME ZONE '2026-08-01T00:00:00+08:00'
),
first_reaches AS (
    SELECT c.lead_id,
           c.established_at,
           MIN(e.occurred_at) AS first_reached_at
    FROM cohort_leads c
    LEFT JOIN analytics_safe.lead_stage_events e
      ON e.lead_id = c.lead_id
     AND e.stage = 'deep_consultation'
     AND e.occurred_at < TIMESTAMP WITH TIME ZONE '2026-09-01T00:00:00+08:00'
    GROUP BY c.lead_id, c.established_at
)
SELECT
    COUNT(*) AS total_count,
    COUNT(first_reached_at) AS valid_sample_count,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY (first_reached_at - established_at)) AS median_duration
FROM first_reaches;""",
        id="first_deep_consultation_duration",
    ),
    pytest.param(
        """WITH filtered_leads AS (
    SELECT lead_id, source_platform, source_content_id
    FROM analytics_safe.leads
    WHERE established_at >= '2026-07-01T00:00:00+08:00'::timestamptz
      AND established_at < '2026-08-01T00:00:00+08:00'::timestamptz
      AND source_platform = 'xiaohongshu'
),
grouped AS (
    SELECT l.source_content_id,
           pc.content_name,
           pc.platform,
           pc.published_at,
           count(DISTINCT l.lead_id) AS new_lead_count
    FROM filtered_leads l
    LEFT JOIN analytics_safe.published_contents pc
        ON l.source_content_id = pc.content_id
    GROUP BY l.source_content_id, pc.content_name, pc.platform, pc.published_at
)
SELECT source_content_id, content_name, platform, published_at, new_lead_count
FROM grouped
WHERE source_content_id IS NOT NULL
ORDER BY new_lead_count DESC NULLS LAST, source_content_id ASC
LIMIT 3""",
        id="new_lead_count_by_content_top3",
    ),
]


@pytest.mark.parametrize("raw_sql", U6_ACCEPTED_SQL_CANDIDATES)
def test_u6_real_candidates_are_accepted_without_rewrite(raw_sql: str) -> None:
    result = validate_sql_candidate(raw_sql)

    assert isinstance(result, SqlValidationAccepted)
    assert result.query.sql == raw_sql
