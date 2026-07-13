from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_lead_text_stats_success():
    # 模拟发起一次请求，请求体是 JSON
    response = client.post("/lead-text/stats", json={"text": "你好，我最近久坐后脖子酸"})
    # 检查状态码
    assert response.status_code == 200
    # 检查响应内容
    data = response.json()
    assert data["matched_keywords"] == ["久坐", "脖子酸"]


def test_lead_text_stats_failed_with_empty_content():
    response = client.post("/lead-text/stats", json={"text": ""})
    assert response.status_code == 422


def test_lead_text_stats_failed_with_blank_content():
    response = client.post("/lead-text/stats", json={"text": "    "})
    assert response.status_code == 422
