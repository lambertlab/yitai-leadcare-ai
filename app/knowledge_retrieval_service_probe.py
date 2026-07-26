from sentence_transformers import SentenceTransformer

from app.core.database import SessionLocal
from app.services.knowledge_retrieval_service import (
    retrieve_knowledge_chunks,
)


MODEL_NAME = "BAAI/bge-small-zh-v1.5"
TOP_K = 2

TEST_QUESTIONS = (
    (
        "合规边界",
        "用户问这个产品能不能治好颈椎病，回复时可以承诺治愈吗？",
    ),
    (
        "承接链路",
        "用户提到手麻、头晕，还有 MRI 报告，应该由谁继续跟进？",
    ),
    (
        "线索记录",
        "用户刚在小红书发出第一条私信，要等加企微后再记录吗？",
    ),
    (
        "完全无关",
        "今天深圳天气怎么样？",
    ),
)


def main() -> None:
    embedding_model = SentenceTransformer(MODEL_NAME, device="cpu")

    with SessionLocal() as db_session:
        for question_type, query_text in TEST_QUESTIONS:
            results = retrieve_knowledge_chunks(
                query_text=query_text,
                top_k=TOP_K,
                embedding_model=embedding_model,
                embedding_model_name=MODEL_NAME,
                db_session=db_session,
            )

            print("=" * 80)
            print(f"测试类型：{question_type}")
            print(f"问题：{query_text}")
            print(f"返回数量：{len(results)}")

            for rank, result in enumerate(results, start=1):
                print("-" * 80)
                print(f"排名：{rank}")
                print(f"余弦距离：{result.cosine_distance:.6f}")
                print(f"知识类型：{result.knowledge_type}")
                print(f"章节路径：{' > '.join(result.section_path)}")
                print(f"来源文件：{result.source_file}")
                print(f"正文：\n{result.content}")


if __name__ == "__main__":
    main()
