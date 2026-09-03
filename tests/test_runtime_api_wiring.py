import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import APIConnectionError

from app.api.dependencies import get_app_runtime
from app.core.model_reliability import ModelRetryPolicy
from app.main import app
from app.services.lead_ai_draft_service import LeadAiDraft


REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def reset_dependency_overrides():
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()


def test_formal_app_import_does_not_load_legacy_runtime_modules() -> None:
    script = """
import sys
import app.main

forbidden = {
    'app.core.database',
    'app.core.analytics_database',
    'app.core.deepseek',
}
loaded = forbidden.intersection(sys.modules)
if loaded:
    raise AssertionError(f'legacy runtime modules loaded: {sorted(loaded)}')
"""

    result = subprocess.run(
        [sys.executable, "-B", "-c", script],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_ai_draft_endpoint_reuses_runtime_client_and_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import main as main_module

    runtime = Mock()
    runtime.settings.deepseek_model = "runtime-model"
    generated_draft = LeadAiDraft(
        draft_symptom_keywords=["脖子酸"],
        draft_context_keywords=["久坐"],
        draft_need_professional_follow_up=False,
        draft_summary="用户提到久坐后脖子酸。",
        risk_notes=[],
        current_stage_suggestion="小红书私信中",
    )
    generation_mock = Mock(return_value=generated_draft)
    monkeypatch.setattr(
        main_module,
        "generate_lead_ai_draft",
        generation_mock,
    )
    app.dependency_overrides[get_app_runtime] = lambda: runtime

    response = TestClient(app).post(
        "/lead-records/ai-draft",
        json={
            "text": "久坐后脖子酸",
            "source_platform": "小红书",
            "source_note": "科普笔记私信",
        },
    )

    assert response.status_code == 200
    generation_mock.assert_called_once_with(
        "久坐后脖子酸",
        source_platform="小红书",
        source_note="科普笔记私信",
        client=runtime.deepseek_client,
        model_name="runtime-model",
        retry_policy=runtime.model_retry_policy,
    )


def test_ai_draft_retry_exhaustion_returns_safe_public_502() -> None:
    runtime = Mock()
    runtime.settings.deepseek_model = "runtime-model"
    runtime.model_retry_policy = ModelRetryPolicy(
        max_attempts=2,
        base_delay_seconds=0,
        max_delay_seconds=0,
        jitter_max_seconds=0,
    )
    request = httpx.Request("POST", "https://secret-provider.test")
    runtime.deepseek_client.chat.completions.create.side_effect = (
        APIConnectionError(message="first secret", request=request),
        APIConnectionError(message="last secret", request=request),
    )
    app.dependency_overrides[get_app_runtime] = lambda: runtime

    response = TestClient(app).post(
        "/lead-records/ai-draft",
        json={
            "text": "久坐后脖子酸",
            "source_platform": "小红书",
            "source_note": "U6 失败映射测试",
        },
    )

    assert response.status_code == 502
    assert response.json() == {"detail": "调用大模型服务失败"}
    assert "secret" not in response.text
    assert "secret-provider" not in response.text
    assert runtime.deepseek_client.chat.completions.create.call_count == 2
