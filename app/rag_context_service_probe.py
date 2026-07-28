from sentence_transformers import SentenceTransformer

from app.core.database import SessionLocal
from app.services.knowledge_retrieval_service import (
    retrieve_knowledge_chunks,
)
from app.services.rag_context_service import (
    build_rag_lead_ai_draft_messages,
)


MODEL_NAME = "BAAI/bge-small-zh-v1.5"
TOP_K = 2

LEAD_TEXT = (
    "我最近久坐后脖子酸，偶尔手麻，还有之前拍的 MRI 报告。"
    "我刚从小红书私信过来，想进一步了解。"
)
SOURCE_PLATFORM = "小红书"
SOURCE_NOTE = "用户首次私信，内容来自脱敏测试样例"


def main() -> None:
    embedding_model = SentenceTransformer(MODEL_NAME, device="cpu")

    with SessionLocal() as db_session:
        retrieval_results = retrieve_knowledge_chunks(
            query_text=LEAD_TEXT,
            top_k=TOP_K,
            embedding_model=embedding_model,
            embedding_model_name=MODEL_NAME,
            db_session=db_session,
        )

    messages = build_rag_lead_ai_draft_messages(
        text=LEAD_TEXT,
        source_platform=SOURCE_PLATFORM,
        source_note=SOURCE_NOTE,
        retrieval_results=retrieval_results,
    )

    print("=" * 80)
    print("检索调试信息（仅供人工审核，不会注入 messages）")
    for rank, result in enumerate(retrieval_results, start=1):
        print("-" * 80)
        print(f"排名：{rank}")
        print(f"余弦距离：{result.cosine_distance:.6f}")
        print(f"来源标题：{result.source_title}")
        print(f"章节路径：{' > '.join(result.section_path)}")

    print("=" * 80)
    print("完整 messages 预览（U7 不调用 DeepSeek）")
    for message in messages:
        print("-" * 80)
        print(f"role: {message['role']}")
        print(message["content"])


if __name__ == "__main__":
    main()
