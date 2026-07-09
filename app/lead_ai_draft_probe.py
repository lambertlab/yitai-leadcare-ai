# 运行探针脚本

from app.services.lead_ai_draft_service import generate_lead_ai_draft

# 线索文本
lead_content = "你好，我妈妈今年50多岁，最近说有时候脖子不舒服，还偶尔手麻、头晕。之前好像拍过片，但报告现在不在我身边。想问下这种情况是不是再找医生看看？"

result = generate_lead_ai_draft(lead_content)
print(result)
