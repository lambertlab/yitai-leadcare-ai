import pytest
from sqlalchemy import delete

from app.core.database import SessionLocal
from app.models.knowledge_chunk import KnowledgeChunk

from app.services.knowledge_retrieval_service import (
    retrieve_knowledge_chunks,
)

MODEL_NAME = "fake-retrieval-v1"
OTHER_MODEL_NAME = "another-model"
TEST_SOURCE_FILE = "tests/knowledge-retrieval-controlled-vectors.md"


def make_vector(x: float, y: float) -> list[float]:
    """构造只使用前两个维度的 512 维测试向量。"""
    return [x, y] + [0.0] * 510


class FakeQueryEmbeddingModel:
    """返回确定性的查询向量，避免检索测试下载真实 embedding 模型。"""

    def __init__(
        self,
        query_embedding: list[float] | None = None,
    ) -> None:
        """记录预设查询向量，默认使用与知识 A 同方向的单位向量。"""
        self.query_embedding = query_embedding or make_vector(1.0, 0.0)
        self.encoded_calls: list[tuple[str, bool]] = []

    def encode(
        self,
        text: str,
        normalize_embeddings: bool = False,
    ) -> list[float]:
        """返回预设向量，并记录文本与归一化参数。"""
        self.encoded_calls.append((text, normalize_embeddings))
        return self.query_embedding


def build_test_chunk(
    subsection_title: str,
    content: str,
    chunk_index: int,
    embedding: list[float],
    *,
    approval_status: str = "approved",
    embedding_model: str = MODEL_NAME,
) -> KnowledgeChunk:
    """构造一条使用可控向量的知识检索测试记录。"""
    return KnowledgeChunk(
        source_file=TEST_SOURCE_FILE,
        source_title="知识检索可控向量测试资料",
        section_path=["测试知识", subsection_title],
        knowledge_type="test_knowledge",
        chunk_index=chunk_index,
        content=content,
        content_hash=f"{chunk_index:064x}",
        approval_status=approval_status,
        embedding=embedding,
        embedding_model=embedding_model,
    )


def test_retrieve_knowledge_chunks_rejects_blank_query() -> None:
    """验证检索 service 拒绝空白问题。"""
    with pytest.raises(ValueError, match="query_text 不能为空"):
        retrieve_knowledge_chunks(
            query_text="   ",
            top_k=3,
            embedding_model=None,
            embedding_model_name="fake-embedding-v1",
            db_session=None,
        )


def test_retrieve_knowledge_chunks_filters_and_orders_by_cosine_distance() -> None:
    """验证审核和模型过滤、距离排序及可选门槛。"""
    query_text = "测试问题"
    embedding_model = FakeQueryEmbeddingModel()

    chunks = [
        build_test_chunk(
            "知识 A",
            "知识 A：与查询向量方向相同。",
            0,
            make_vector(1.0, 0.0),
        ),
        build_test_chunk(
            "知识 B",
            "知识 B：与查询向量较接近。",
            1,
            make_vector(0.8, 0.6),
        ),
        build_test_chunk(
            "知识 C",
            "知识 C：与查询向量方向垂直。",
            2,
            make_vector(0.0, 1.0),
        ),
        build_test_chunk(
            "已撤销知识",
            "这条知识距离最近，但已经被撤销。",
            3,
            make_vector(1.0, 0.0),
            approval_status="revoked",
        ),
        build_test_chunk(
            "其他模型知识",
            "这条知识距离最近，但由其他模型生成。",
            4,
            make_vector(1.0, 0.0),
            embedding_model=OTHER_MODEL_NAME,
        ),
    ]

    with SessionLocal() as db_session:
        try:
            db_session.execute(
                delete(KnowledgeChunk)
                .where(KnowledgeChunk.source_file == TEST_SOURCE_FILE)
            )
            db_session.add_all(chunks)
            db_session.commit()

            results = retrieve_knowledge_chunks(
                query_text=query_text,
                top_k=2,
                embedding_model=embedding_model,
                embedding_model_name=MODEL_NAME,
                db_session=db_session,
            )

            assert [result.content for result in results] == [
                "知识 A：与查询向量方向相同。",
                "知识 B：与查询向量较接近。",
            ]
            assert len(results) == 2
            assert results[0].cosine_distance == pytest.approx(
                0.0,
                abs=1e-6,
            )
            assert results[1].cosine_distance == pytest.approx(
                0.2,
                abs=1e-6,
            )
            assert (
                results[0].cosine_distance
                <= results[1].cosine_distance
            )
            assert all(
                result.source_file == TEST_SOURCE_FILE
                for result in results
            )
            assert all(
                isinstance(result.section_path, tuple)
                for result in results
            )
            assert embedding_model.encoded_calls == [
                (query_text, True),
            ]

            threshold_results = retrieve_knowledge_chunks(
                query_text=query_text,
                top_k=2,
                embedding_model=embedding_model,
                embedding_model_name=MODEL_NAME,
                db_session=db_session,
                max_cosine_distance=0.1,
            )
            assert [result.content for result in threshold_results] == [
                "知识 A：与查询向量方向相同。",
            ]

            empty_results = retrieve_knowledge_chunks(
                query_text=query_text,
                top_k=2,
                embedding_model=FakeQueryEmbeddingModel(
                    make_vector(-1.0, 0.0)
                ),
                embedding_model_name=MODEL_NAME,
                db_session=db_session,
                max_cosine_distance=0.4,
            )
            assert empty_results == []
        finally:
            db_session.rollback()
            db_session.execute(
                delete(KnowledgeChunk)
                .where(KnowledgeChunk.source_file == TEST_SOURCE_FILE)
            )
            db_session.commit()


@pytest.mark.parametrize("top_k", [0, -1])
def test_retrieve_knowledge_chunks_rejects_non_positive_top_k(
    top_k: int,
) -> None:
    """验证检索 service 拒绝非正数 TopK。"""
    with pytest.raises(ValueError, match="top_k 必须大于 0"):
        retrieve_knowledge_chunks(
            query_text="测试问题",
            top_k=top_k,
            embedding_model=None,
            embedding_model_name="fake-embedding-v1",
            db_session=None,
        )


@pytest.mark.parametrize("max_cosine_distance", [-0.01, 2.01])
def test_retrieve_knowledge_chunks_rejects_invalid_distance_threshold(
    max_cosine_distance: float,
) -> None:
    """验证检索 service 拒绝超出理论范围的余弦距离门槛。"""
    with pytest.raises(
        ValueError,
        match="max_cosine_distance 不为空时范围限制为 0～2",
    ):
        retrieve_knowledge_chunks(
            query_text="测试问题",
            top_k=2,
            embedding_model=None,
            embedding_model_name="fake-embedding-v1",
            db_session=None,
            max_cosine_distance=max_cosine_distance,
        )
