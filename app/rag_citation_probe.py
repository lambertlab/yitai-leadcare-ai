import os

from sentence_transformers import SentenceTransformer

from app.core.database import SessionLocal
from app.services.lead_ai_draft_service import get_deepseek_client
from app.services.knowledge_retrieval_service import retrieve_knowledge_chunks
from app.services.rag_citation_service import (
    build_rag_citation_lead_ai_draft_messages,
    parse_and_validate_rag_lead_ai_draft,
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

    messages: list[dict[str, str]] = (
        build_rag_citation_lead_ai_draft_messages(
            text=LEAD_TEXT,
            source_platform=SOURCE_PLATFORM,
            source_note=SOURCE_NOTE,
            retrieval_results=retrieval_results,
        )
    )

    deepseek_client = get_deepseek_client()
    response = deepseek_client.chat.completions.create(
        model=os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash"),
        messages=messages,
        stream=False,
        temperature=0.2,
    )
    raw_content = response.choices[0].message.content
    if not raw_content:
        raise RuntimeError("模型没有返回内容")

    print("=" * 80)
    print("实际 Top2 检索结果")
    for index, result in enumerate(retrieval_results, start=1):
        print("-" * 80)
        print(f"编号：K{index}")
        print(f"余弦距离：{result.cosine_distance:.6f}")
        print(f"来源标题：{result.source_title}")
        print(f"章节路径：{' > '.join(result.section_path)}")

    print("=" * 80)
    print("完整 Citation RAG messages")
    for message in messages:
        print("-" * 80)
        print(f"role: {message['role']}")
        print(message["content"])

    print("=" * 80)
    print("DeepSeek 原始输出")
    print(raw_content)

    print("=" * 80)
    print("DeepSeek 调用信息")
    print(f"model: {response.model}")
    print(f"usage: {response.usage}")

    rag_lead_ai_draft = parse_and_validate_rag_lead_ai_draft(
        raw_content,
        retrieval_results,
    )
    retrieval_result_by_id = {
        f"K{index}": result
        for index, result in enumerate(retrieval_results, start=1)
    }

    print("=" * 80)
    print("后端引用校验通过")
    print(rag_lead_ai_draft.model_dump_json(indent=2))
    print(f"used_rag: {rag_lead_ai_draft.used_rag}")

    print("=" * 80)
    print("通过校验的引用来源")
    if not rag_lead_ai_draft.cited_knowledge_ids:
        print("本次草稿未声明使用任何检索资料。")
    else:
        for knowledge_id in rag_lead_ai_draft.cited_knowledge_ids:
            cited_result = retrieval_result_by_id[knowledge_id]
            print("-" * 80)
            print(f"引用编号：{knowledge_id}")
            print(f"来源标题：{cited_result.source_title}")
            print(f"章节路径：{' > '.join(cited_result.section_path)}")
            print(f"知识正文：\n{cited_result.content}")


if __name__ == "__main__":
    main()
