# 运行探针脚本

import os

from app.core.deepseek import get_deepseek_client
from app.services.lead_ai_draft_service import generate_lead_ai_draft

# 线索文本
lead_content = "你好，我妈妈今年50多岁，最近说有时候脖子不舒服，还偶尔手麻、头晕。之前好像拍过片，但报告现在不在我身边。想问下这种情况是不是再找医生看看？"

client = get_deepseek_client()
try:
    result = generate_lead_ai_draft(
        lead_content,
        source_platform="小红书",
        source_note="历史命令行探针",
        client=client,
        model_name=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
    )
    print(result)
finally:
    client.close()
