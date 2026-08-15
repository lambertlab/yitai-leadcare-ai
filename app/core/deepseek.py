import os

from openai import OpenAI


def get_deepseek_client() -> OpenAI:
    """根据本地环境变量创建 OpenAI-compatible DeepSeek 客户端。"""
    api_key = os.getenv("DEEPSEEK_API_KEY")
    if not api_key:
        raise RuntimeError("请先设置环境变量 DEEPSEEK_API_KEY")

    return OpenAI(
        api_key=api_key,
        base_url=os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com"),
    )
