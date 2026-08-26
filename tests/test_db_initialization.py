import importlib

import pytest
from sqlalchemy.schema import CreateSchema


bootstrap_module = importlib.import_module("app.db.bootstrap")
init_db_module = importlib.import_module("app.db.init_db")


def test_init_db_enables_vector_before_schema_and_tables(monkeypatch) -> None:
    """全新数据库应先启用 vector，再创建 Schema 和数据表。"""
    events = []

    class FakeConnection:
        def execute(self, statement) -> None:
            events.append(statement)

    connection = FakeConnection()

    class FakeTransaction:
        def __enter__(self):
            return connection

        def __exit__(self, exc_type, exc_value, traceback) -> None:
            return None

    class FakeEngine:
        def begin(self):
            return FakeTransaction()

    def fake_create_all(*, bind) -> None:
        assert bind is connection
        events.append("create_all")

    monkeypatch.setattr(init_db_module, "engine", FakeEngine())
    monkeypatch.setattr(
        init_db_module.Base.metadata,
        "create_all",
        fake_create_all,
    )

    init_db_module.init_db()

    assert str(events[0]) == "CREATE EXTENSION IF NOT EXISTS vector"
    assert isinstance(events[1], CreateSchema)
    assert events[1].element == "analytics"
    assert events[1].if_not_exists is True
    assert events[2] == "create_all"


def test_bootstrap_database_combines_summaries_in_dependency_order(
    monkeypatch,
) -> None:
    """总入口应先初始化数据，再初始化依赖表结构的安全边界。"""
    events = []
    analytics_data = {"contents": 3, "leads": 8, "stage_events": 21}
    analytics_security = {
        "database": "yitai_leadcare",
        "reader_role": "yitai_analytics_reader",
        "safe_schema": "analytics_safe",
    }

    def fake_seed_analytics_data():
        events.append("analytics_data")
        return analytics_data

    def fake_init_analytics_security():
        events.append("analytics_security")
        return analytics_security

    monkeypatch.setattr(
        bootstrap_module,
        "seed_analytics_data",
        fake_seed_analytics_data,
    )
    monkeypatch.setattr(
        bootstrap_module,
        "init_analytics_security",
        fake_init_analytics_security,
    )

    summary = bootstrap_module.bootstrap_database()

    assert events == ["analytics_data", "analytics_security"]
    assert summary == {
        "analytics_data": analytics_data,
        "analytics_security": analytics_security,
    }


def test_bootstrap_database_stops_when_data_initialization_fails(
    monkeypatch,
) -> None:
    """数据初始化失败时应保留异常，并且不继续创建安全边界。"""
    events = []

    def fake_seed_analytics_data():
        events.append("analytics_data")
        raise RuntimeError("analytics data initialization failed")

    def fake_init_analytics_security():
        events.append("analytics_security")

    monkeypatch.setattr(
        bootstrap_module,
        "seed_analytics_data",
        fake_seed_analytics_data,
    )
    monkeypatch.setattr(
        bootstrap_module,
        "init_analytics_security",
        fake_init_analytics_security,
    )

    with pytest.raises(
        RuntimeError,
        match="analytics data initialization failed",
    ):
        bootstrap_module.bootstrap_database()

    assert events == ["analytics_data"]


def test_bootstrap_database_preserves_security_initialization_failure(
    monkeypatch,
) -> None:
    """安全初始化失败时应向外传播异常，不能冒充完整成功。"""
    events = []

    def fake_seed_analytics_data():
        events.append("analytics_data")
        return {"contents": 3, "leads": 8, "stage_events": 21}

    def fake_init_analytics_security():
        events.append("analytics_security")
        raise RuntimeError("analytics security initialization failed")

    monkeypatch.setattr(
        bootstrap_module,
        "seed_analytics_data",
        fake_seed_analytics_data,
    )
    monkeypatch.setattr(
        bootstrap_module,
        "init_analytics_security",
        fake_init_analytics_security,
    )

    with pytest.raises(
        RuntimeError,
        match="analytics security initialization failed",
    ):
        bootstrap_module.bootstrap_database()

    assert events == ["analytics_data", "analytics_security"]
