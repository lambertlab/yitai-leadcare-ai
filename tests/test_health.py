from unittest.mock import MagicMock, Mock, call

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.api import health as health_module
from app.api.dependencies import get_app_runtime
from app.api.health import (
    ANALYTICS_SAFE_VIEWS,
    PRIMARY_DATABASE_PROBE_SQL,
    check_analytics_reader,
    check_primary_database,
)


def _build_health_client(runtime: Mock) -> TestClient:
    app = FastAPI()
    app.include_router(health_module.router)
    app.dependency_overrides[get_app_runtime] = lambda: runtime
    return TestClient(app)


def test_liveness_routes_return_alive_without_runtime_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = FastAPI()
    app.include_router(health_module.router)
    primary_check = Mock(side_effect=AssertionError("不应访问主数据库"))
    reader_check = Mock(side_effect=AssertionError("不应访问 reader"))
    monkeypatch.setattr(health_module, "check_primary_database", primary_check)
    monkeypatch.setattr(health_module, "check_analytics_reader", reader_check)
    client = TestClient(app)

    for path in ("/health", "/health/live"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.json() == {"status": "alive"}

    primary_check.assert_not_called()
    reader_check.assert_not_called()


def test_readiness_returns_ready_when_both_components_pass(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime = Mock()
    primary_check = Mock(return_value=True)
    reader_check = Mock(return_value=True)
    monkeypatch.setattr(health_module, "check_primary_database", primary_check)
    monkeypatch.setattr(health_module, "check_analytics_reader", reader_check)

    response = _build_health_client(runtime).get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "components": {
            "primary_database": "ready",
            "analytics_reader": "ready",
        },
    }
    primary_check.assert_called_once_with(runtime.primary_engine)
    reader_check.assert_called_once_with(runtime.analytics_reader_engine)


@pytest.mark.parametrize(
    ("primary_ready", "reader_ready", "expected_components"),
    [
        (
            False,
            True,
            {"primary_database": "not_ready", "analytics_reader": "ready"},
        ),
        (
            True,
            False,
            {"primary_database": "ready", "analytics_reader": "not_ready"},
        ),
        (
            False,
            False,
            {
                "primary_database": "not_ready",
                "analytics_reader": "not_ready",
            },
        ),
    ],
)
def test_readiness_returns_coarse_503_if_any_component_fails(
    monkeypatch: pytest.MonkeyPatch,
    primary_ready: bool,
    reader_ready: bool,
    expected_components: dict[str, str],
) -> None:
    runtime = Mock()
    monkeypatch.setattr(
        health_module,
        "check_primary_database",
        Mock(return_value=primary_ready),
    )
    monkeypatch.setattr(
        health_module,
        "check_analytics_reader",
        Mock(return_value=reader_ready),
    )

    response = _build_health_client(runtime).get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "components": expected_components,
    }
    assert "traceback" not in response.text.lower()
    assert "postgresql" not in response.text.lower()


def test_primary_database_check_uses_lightweight_object_probe() -> None:
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value

    assert check_primary_database(engine) is True

    connection.exec_driver_sql.assert_called_once_with(
        PRIMARY_DATABASE_PROBE_SQL
    )


def test_primary_database_check_collapses_sqlalchemy_failure() -> None:
    engine = Mock()
    engine.connect.side_effect = SQLAlchemyError("internal database detail")

    assert check_primary_database(engine) is False


def test_reader_check_enforces_identity_read_only_and_safe_views() -> None:
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    identity_result = Mock()
    identity_result.one.return_value = ("yitai_analytics_reader", "on")
    connection.exec_driver_sql.side_effect = [
        Mock(),
        identity_result,
        Mock(),
        Mock(),
        Mock(),
    ]

    assert check_analytics_reader(engine) is True

    expected_calls = [
        call("SET TRANSACTION READ ONLY"),
        call(
            "SELECT current_user, "
            "current_setting('transaction_read_only')"
        ),
        *[
            call(f"SELECT 1 FROM {view_name} LIMIT 0")
            for view_name in ANALYTICS_SAFE_VIEWS
        ],
    ]
    assert connection.exec_driver_sql.call_args_list == expected_calls


@pytest.mark.parametrize(
    ("current_user", "read_only"),
    [
        ("wrong_reader", "on"),
        ("yitai_analytics_reader", "off"),
    ],
)
def test_reader_check_rejects_unsafe_execution_context(
    current_user: str,
    read_only: str,
) -> None:
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    identity_result = Mock()
    identity_result.one.return_value = (current_user, read_only)
    connection.exec_driver_sql.side_effect = [Mock(), identity_result]

    assert check_analytics_reader(engine) is False
    assert connection.exec_driver_sql.call_count == 2
