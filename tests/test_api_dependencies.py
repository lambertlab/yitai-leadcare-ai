from unittest.mock import Mock

import pytest

from app.api.dependencies import (
    get_app_runtime,
    get_primary_database_session,
)


def test_get_app_runtime_reads_lifespan_owned_state() -> None:
    runtime = Mock()
    request = Mock()
    request.app.state.runtime = runtime

    assert get_app_runtime(request) is runtime


def test_primary_database_session_is_request_scoped_and_closed() -> None:
    runtime = Mock()
    session = Mock()
    runtime.primary_session_factory.return_value = session
    dependency = get_primary_database_session(runtime)

    assert next(dependency) is session
    with pytest.raises(StopIteration):
        next(dependency)

    runtime.primary_session_factory.assert_called_once_with()
    session.close.assert_called_once_with()


def test_primary_database_session_closes_when_request_stops_early() -> None:
    runtime = Mock()
    session = Mock()
    runtime.primary_session_factory.return_value = session
    dependency = get_primary_database_session(runtime)

    assert next(dependency) is session
    dependency.close()

    session.close.assert_called_once_with()
