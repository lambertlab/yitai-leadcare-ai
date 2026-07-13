from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_lead_text_stats_file_success():
    # 正常.txt文件返回200
    response = client.post("/lead-text/stats/file", files={
        # "接口参数名": ("文件名"，文件字节内容（可指定编码），content-type)
        "file": (
            "sample.txt", "你好，我最近久坐后脖子酸".encode("utf-8"), "text/plain"
        ),
    })
    assert response.status_code == 200


def test_lead_text_stats_file_failed_with_empty():
    # 空.txt文件返回400
    response = client.post("/lead-text/stats/file", files={
        "file": ("sample.txt", b"", "text/plain"),
    })
    assert response.status_code == 400


def test_lead_text_stats_file_failed_with_markdown():
    # 非.txt，如.md，返回400
    response = client.post("/lead-text/stats/file", files={
        "file": ("sample.md", b"# hello", "text/markdown"),
    })
    assert response.status_code == 400


def test_lead_text_stats_file_success_with_gbk():
    # GBK 编码 .txt 文件返回 200
    response = client.post("/lead-text/stats/file", files={
        "file": ("sample.txt", "你好，我最近久坐后脖子酸".encode("gbk"), "text/plain"),
    })
    assert response.status_code == 200
