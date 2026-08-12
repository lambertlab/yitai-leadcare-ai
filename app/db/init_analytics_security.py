"""初始化智能问数安全视图、专用 reader 角色及其最小数据库权限。"""

import os
from pathlib import Path

from psycopg import sql
from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.engine.url import make_url

from app.core.database import engine


ANALYTICS_READER_DATABASE_URL_ENV = "ANALYTICS_READER_DATABASE_URL"
ANALYTICS_READER_ROLE = "yitai_analytics_reader"
ANALYTICS_SAFE_SCHEMA = "analytics_safe"
SAFE_VIEW_NAMES = (
    "published_contents",
    "leads",
    "lead_stage_events",
)
SAFE_VIEWS_SQL_PATH = (
    Path(__file__).resolve().parents[1] / "sql" / "analytics" / "safe_views.sql"
)


def _load_reader_password_and_database() -> tuple[str, str]:
    """读取并校验 reader 连接配置，返回密码和目标数据库名。"""
    database_url = os.getenv(ANALYTICS_READER_DATABASE_URL_ENV)
    if not database_url:
        raise RuntimeError(
            f"缺失环境变量 {ANALYTICS_READER_DATABASE_URL_ENV}，无法初始化只读身份"
        )

    reader_url = make_url(database_url)
    if reader_url.username != ANALYTICS_READER_ROLE:
        raise RuntimeError(
            f"{ANALYTICS_READER_DATABASE_URL_ENV} 必须使用角色 "
            f"{ANALYTICS_READER_ROLE}"
        )
    if not reader_url.password:
        raise RuntimeError(
            f"{ANALYTICS_READER_DATABASE_URL_ENV} 必须包含 reader 密码"
        )
    if not reader_url.database:
        raise RuntimeError(
            f"{ANALYTICS_READER_DATABASE_URL_ENV} 必须指定目标数据库"
        )

    return reader_url.password, reader_url.database


def _execute_composed(connection: Connection, statement: sql.Composable) -> None:
    """通过当前 SQLAlchemy 事务安全执行带标识符或密码字面量的 SQL。"""
    driver_connection = connection.connection.driver_connection
    with driver_connection.cursor() as cursor:
        cursor.execute(statement)


def _create_or_calibrate_reader(connection: Connection, password: str) -> None:
    """创建或校准固定 reader 的登录属性和密码。"""
    role_exists = connection.scalar(
        text("SELECT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :role_name)"),
        {"role_name": ANALYTICS_READER_ROLE},
    )
    action = sql.SQL("ALTER ROLE") if role_exists else sql.SQL("CREATE ROLE")
    statement = sql.SQL(
        "{} {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
        "NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD {}"
    ).format(
        action,
        sql.Identifier(ANALYTICS_READER_ROLE),
        sql.Literal(password),
    )
    _execute_composed(connection, statement)


def _assert_reader_has_no_memberships(connection: Connection) -> None:
    """拒绝继续初始化带角色成员关系的 reader，避免继承额外权限。"""
    memberships = connection.scalars(
        text(
            """
            SELECT granted_role.rolname
            FROM pg_auth_members AS membership
            JOIN pg_roles AS granted_role ON granted_role.oid = membership.roleid
            JOIN pg_roles AS member_role ON member_role.oid = membership.member
            WHERE member_role.rolname = :role_name
            ORDER BY granted_role.rolname
            """
        ),
        {"role_name": ANALYTICS_READER_ROLE},
    ).all()
    if memberships:
        joined_memberships = ", ".join(memberships)
        raise RuntimeError(
            f"{ANALYTICS_READER_ROLE} 存在额外角色成员关系：{joined_memberships}"
        )


def _execute_safe_views_sql(connection: Connection) -> None:
    """在当前事务中执行已审核的安全视图定义。"""
    safe_views_sql = SAFE_VIEWS_SQL_PATH.read_text(encoding="utf-8")
    connection.exec_driver_sql(safe_views_sql)


def _calibrate_reader_privileges(connection: Connection, database_name: str) -> None:
    """撤销非目标权限，并只授予安全 Schema 和三个视图的读取权限。"""
    reader = sql.Identifier(ANALYTICS_READER_ROLE)
    database = sql.Identifier(database_name)
    safe_schema = sql.Identifier(ANALYTICS_SAFE_SCHEMA)
    safe_views = sql.SQL(", ").join(
        sql.Identifier(ANALYTICS_SAFE_SCHEMA, view_name)
        for view_name in SAFE_VIEW_NAMES
    )

    statements = (
        sql.SQL("REVOKE TEMPORARY ON DATABASE {} FROM PUBLIC").format(database),
        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database, reader),
        sql.SQL("REVOKE ALL ON SCHEMA analytics FROM PUBLIC"),
        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA analytics FROM PUBLIC"),
        sql.SQL("REVOKE ALL ON TABLE public.lead_records FROM PUBLIC"),
        sql.SQL("REVOKE ALL ON TABLE public.knowledge_chunks FROM PUBLIC"),
        sql.SQL("REVOKE ALL ON SCHEMA analytics FROM {}").format(reader),
        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA analytics FROM {}").format(
            reader
        ),
        sql.SQL("REVOKE ALL ON TABLE public.lead_records FROM {}").format(reader),
        sql.SQL("REVOKE ALL ON TABLE public.knowledge_chunks FROM {}").format(
            reader
        ),
        sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(safe_schema, reader),
        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM PUBLIC").format(
            safe_schema
        ),
        sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}").format(
            safe_schema, reader
        ),
        sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(safe_schema, reader),
        sql.SQL("GRANT SELECT ON TABLE {} TO {}").format(safe_views, reader),
        sql.SQL("ALTER ROLE {} SET default_transaction_read_only TO on").format(
            reader
        ),
        sql.SQL("ALTER ROLE {} SET search_path TO pg_catalog, {}").format(
            reader, safe_schema
        ),
    )
    for statement in statements:
        _execute_composed(connection, statement)


def init_analytics_security() -> dict[str, str]:
    """以管理连接幂等建立智能问数的最终数据库安全边界。"""
    reader_password, configured_database = _load_reader_password_and_database()

    with engine.begin() as connection:
        current_database = connection.scalar(text("SELECT current_database()"))
        if current_database != configured_database:
            raise RuntimeError(
                f"reader 配置指向 {configured_database}，"
                f"但管理连接指向 {current_database}"
            )

        _create_or_calibrate_reader(connection, reader_password)
        _assert_reader_has_no_memberships(connection)
        _execute_safe_views_sql(connection)
        _calibrate_reader_privileges(connection, current_database)

    return {
        "database": current_database,
        "reader_role": ANALYTICS_READER_ROLE,
        "safe_schema": ANALYTICS_SAFE_SCHEMA,
    }


if __name__ == "__main__":
    summary = init_analytics_security()
    print(
        "analytics security initialized: "
        f"database={summary['database']}, "
        f"reader_role={summary['reader_role']}, "
        f"safe_schema={summary['safe_schema']}"
    )
