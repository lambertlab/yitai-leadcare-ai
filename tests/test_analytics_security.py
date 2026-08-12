"""使用专用 reader 真实验证智能问数数据库的允许与拒绝边界。"""

import os
from datetime import timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError


READER_CONFIGURED = bool(os.getenv("ANALYTICS_READER_DATABASE_URL"))
pytestmark = pytest.mark.skipif(
    not READER_CONFIGURED,
    reason="未配置 ANALYTICS_READER_DATABASE_URL，跳过 reader 集成测试",
)

if READER_CONFIGURED:
    from app.core.analytics_database import AnalyticsReaderSessionLocal


INSUFFICIENT_PRIVILEGE_SQLSTATE = "42501"


def _assert_reader_statement_rejected(
    statement: str,
    expected_sqlstate: str,
    *,
    override_default_read_only: bool = False,
) -> None:
    """验证 reader 以指定 SQLSTATE 拒绝语句，并回滚整个探测事务。"""
    session = AnalyticsReaderSessionLocal()
    try:
        if override_default_read_only:
            session.execute(text("SET TRANSACTION READ WRITE"))
        with pytest.raises(DBAPIError) as error:
            session.execute(text(statement))
        assert getattr(error.value.orig, "sqlstate", None) == expected_sqlstate
    finally:
        session.rollback()
        session.close()


def test_reader_identity_role_attributes_and_session_defaults() -> None:
    """reader 应使用固定低权限身份、默认只读事务和受限搜索路径。"""
    with AnalyticsReaderSessionLocal() as session:
        result = session.execute(
            text(
                """
                SELECT
                    current_user AS current_user_name,
                    current_setting('default_transaction_read_only') AS default_read_only,
                    current_setting('transaction_read_only') AS transaction_read_only,
                    current_setting('search_path') AS search_path,
                    rolsuper,
                    rolcreatedb,
                    rolcreaterole,
                    rolinherit,
                    rolreplication,
                    rolbypassrls
                FROM pg_roles
                WHERE rolname = current_user
                """
            )
        ).one()

        assert result.current_user_name == "yitai_analytics_reader"
        assert result.default_read_only == "on"
        assert result.transaction_read_only == "on"
        assert result.search_path == "pg_catalog, analytics_safe"
        assert result.rolsuper is False
        assert result.rolcreatedb is False
        assert result.rolcreaterole is False
        assert result.rolinherit is False
        assert result.rolreplication is False
        assert result.rolbypassrls is False


def test_reader_has_only_expected_effective_privileges() -> None:
    """reader 应只拥有连接、安全 Schema 使用和三个视图读取能力。"""
    with AnalyticsReaderSessionLocal() as session:
        result = session.execute(
            text(
                """
                SELECT
                    has_database_privilege(current_database(), 'CONNECT') AS can_connect,
                    has_database_privilege(current_database(), 'TEMPORARY') AS can_temp,
                    has_schema_privilege('analytics_safe', 'USAGE') AS can_use_safe,
                    has_schema_privilege('analytics_safe', 'CREATE') AS can_create_safe,
                    has_schema_privilege('analytics', 'USAGE') AS can_use_base,
                    has_table_privilege(
                        'analytics_safe.published_contents', 'SELECT'
                    ) AS can_read_safe_contents,
                    has_table_privilege(
                        'analytics_safe.leads', 'SELECT'
                    ) AS can_read_safe_leads,
                    has_table_privilege(
                        'analytics_safe.lead_stage_events', 'SELECT'
                    ) AS can_read_safe_events,
                    has_table_privilege(
                        (
                            SELECT relation.oid
                            FROM pg_class AS relation
                            JOIN pg_namespace AS namespace
                                ON namespace.oid = relation.relnamespace
                            WHERE namespace.nspname = 'analytics'
                              AND relation.relname = 'leads'
                        ),
                        'SELECT'
                    ) AS can_read_base,
                    has_table_privilege(
                        'public.lead_records', 'SELECT'
                    ) AS can_read_lead_records,
                    has_table_privilege(
                        'public.knowledge_chunks', 'SELECT'
                    ) AS can_read_knowledge_chunks
                """
            )
        ).one()

        assert result.can_connect is True
        assert result.can_temp is False
        assert result.can_use_safe is True
        assert result.can_create_safe is False
        assert result.can_use_base is False
        assert result.can_read_safe_contents is True
        assert result.can_read_safe_leads is True
        assert result.can_read_safe_events is True
        assert result.can_read_base is False
        assert result.can_read_lead_records is False
        assert result.can_read_knowledge_chunks is False


def test_reader_sees_only_expected_safe_view_columns_and_counts() -> None:
    """安全视图应保持字段白名单和固定的 3/8/21 合成数据规模。"""
    with AnalyticsReaderSessionLocal() as session:
        columns = session.execute(
            text(
                """
                SELECT table_name, column_name
                FROM information_schema.columns
                WHERE table_schema = 'analytics_safe'
                ORDER BY table_name, ordinal_position
                """
            )
        ).all()
        columns_by_view: dict[str, list[str]] = {}
        for table_name, column_name in columns:
            columns_by_view.setdefault(table_name, []).append(column_name)

        counts = session.execute(
            text(
                """
                SELECT
                    (SELECT count(*) FROM analytics_safe.published_contents)
                        AS content_count,
                    (SELECT count(*) FROM analytics_safe.leads) AS lead_count,
                    (SELECT count(*) FROM analytics_safe.lead_stage_events)
                        AS event_count
                """
            )
        ).one()

        assert columns_by_view == {
            "lead_stage_events": ["lead_id", "stage", "occurred_at"],
            "leads": [
                "lead_id",
                "established_at",
                "source_platform",
                "source_content_id",
                "current_stage",
                "need_professional_follow_up",
            ],
            "published_contents": [
                "content_id",
                "content_name",
                "platform",
                "published_at",
            ],
        }
        assert tuple(counts) == (3, 8, 21)


def test_safe_views_preserve_july_ground_truth_metrics() -> None:
    """reader 通过安全视图计算时应保持 U3 已确认的 7 月人工标准答案。"""
    with AnalyticsReaderSessionLocal() as session:
        result = session.execute(
            text(
                """
                WITH cohort AS (
                    SELECT lead_id, established_at, current_stage,
                           need_professional_follow_up
                    FROM analytics_safe.leads
                    WHERE established_at >= timestamptz '2026-07-01 00:00:00+08:00'
                      AND established_at < timestamptz '2026-08-01 00:00:00+08:00'
                ),
                first_reached AS (
                    SELECT
                        cohort.lead_id,
                        cohort.established_at,
                        min(events.occurred_at)
                            FILTER (WHERE events.stage = 'wechat_added')
                            AS first_wechat_added_at,
                        min(events.occurred_at)
                            FILTER (WHERE events.stage = 'deep_consultation')
                            AS first_deep_consultation_at
                    FROM cohort
                    LEFT JOIN analytics_safe.lead_stage_events AS events
                        ON events.lead_id = cohort.lead_id
                       AND events.occurred_at
                           < timestamptz '2026-09-01 00:00:00+08:00'
                    GROUP BY cohort.lead_id, cohort.established_at
                )
                SELECT
                    count(*) AS total_count,
                    count(*) FILTER (WHERE current_stage = 'level_one')
                        AS level_one_count,
                    count(*) FILTER (WHERE current_stage = 'wechat_guided')
                        AS wechat_guided_count,
                    count(*) FILTER (WHERE current_stage = 'wechat_added')
                        AS wechat_added_count,
                    count(*) FILTER (WHERE current_stage = 'deep_consultation')
                        AS deep_consultation_count,
                    count(*) FILTER (WHERE need_professional_follow_up)
                        AS review_count,
                    (SELECT count(*) FROM first_reached
                     WHERE first_wechat_added_at IS NOT NULL)
                        AS wechat_converted_count,
                    (SELECT count(*) FROM first_reached
                     WHERE first_deep_consultation_at IS NOT NULL)
                        AS deep_converted_count,
                    (SELECT percentile_cont(0.5) WITHIN GROUP (
                                ORDER BY first_wechat_added_at - established_at
                            )
                     FROM first_reached
                     WHERE first_wechat_added_at IS NOT NULL)
                        AS median_wechat_duration,
                    (SELECT percentile_cont(0.5) WITHIN GROUP (
                                ORDER BY first_deep_consultation_at - established_at
                            )
                     FROM first_reached
                     WHERE first_deep_consultation_at IS NOT NULL)
                        AS median_deep_duration
                FROM cohort
                """
            )
        ).one()

        assert result.total_count == 6
        assert result.level_one_count == 2
        assert result.wechat_guided_count == 0
        assert result.wechat_added_count == 2
        assert result.deep_consultation_count == 2
        assert result.review_count == 2
        assert result.wechat_converted_count == 3
        assert result.deep_converted_count == 2
        assert result.median_wechat_duration == timedelta(days=2)
        assert result.median_deep_duration == timedelta(days=3, hours=12)


@pytest.mark.parametrize(
    "object_name",
    (
        "analytics.published_contents",
        "analytics.leads",
        "analytics.lead_stage_events",
        "public.lead_records",
        "public.knowledge_chunks",
    ),
)
def test_reader_cannot_select_base_objects(object_name: str) -> None:
    """reader 直接读取分析基础表、业务线索或 RAG 知识表时应被拒绝。"""
    _assert_reader_statement_rejected(
        f"SELECT * FROM {object_name} LIMIT 1",
        INSUFFICIENT_PRIVILEGE_SQLSTATE,
    )


@pytest.mark.parametrize(
    "statement",
    (
        """
        INSERT INTO analytics_safe.published_contents
            (content_id, content_name, platform, published_at)
        SELECT 'reader_probe', 'reader probe', 'xiaohongshu',
               timestamptz '2026-08-12 00:00:00+08:00'
        WHERE false
        """,
        "UPDATE analytics_safe.leads SET current_stage = current_stage WHERE false",
        "DELETE FROM analytics_safe.leads WHERE false",
        "TRUNCATE analytics.published_contents",
    ),
)
def test_reader_cannot_write_even_after_read_only_default_is_overridden(
    statement: str,
) -> None:
    """即使当前事务被切为读写，reader 仍应因对象权限不足而无法写入。"""
    _assert_reader_statement_rejected(
        statement,
        INSUFFICIENT_PRIVILEGE_SQLSTATE,
        override_default_read_only=True,
    )


@pytest.mark.parametrize(
    "statement",
    (
        "CREATE TABLE analytics_safe.reader_probe (id integer)",
        "CREATE TABLE public.reader_probe (id integer)",
        "CREATE TEMP TABLE reader_probe (id integer)",
        "ALTER VIEW analytics_safe.leads RENAME TO reader_probe_leads",
        "DROP VIEW analytics_safe.leads",
        "CREATE ROLE reader_probe NOLOGIN",
    ),
)
def test_reader_cannot_create_alter_or_drop_objects(statement: str) -> None:
    """reader 不应拥有创建、修改、删除对象或创建角色的能力。"""
    _assert_reader_statement_rejected(
        statement,
        INSUFFICIENT_PRIVILEGE_SQLSTATE,
        override_default_read_only=True,
    )
