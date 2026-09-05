from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge_chunk import KnowledgeChunk

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer


@dataclass(frozen=True)
class KnowledgeRetrievalResult:
    content: str
    source_file: str
    source_title: str
    section_path: tuple[str, ...]
    knowledge_type: str
    chunk_index: int
    cosine_distance: float


def retrieve_knowledge_chunks(
    query_text: str,
    top_k: int,
    embedding_model: "SentenceTransformer",
    embedding_model_name: str,
    db_session: Session,
    max_cosine_distance: float | None = None,
) -> list[KnowledgeRetrievalResult]:
    """按余弦距离检索已审核知识，并可选拒绝超过距离门槛的候选。"""
    if max_cosine_distance is not None and not 0 <= max_cosine_distance <= 2:
        raise ValueError("max_cosine_distance 不为空时范围限制为 0～2")
    # query_text 和 top_k 的参数校验
    if not query_text.strip():
        raise ValueError('query_text 不能为空')
    if top_k <= 0:
        raise ValueError('top_k 必须大于 0')

    query_embedding = embedding_model.encode(query_text, normalize_embeddings=True)
    cosine_distance = KnowledgeChunk.embedding.cosine_distance(query_embedding)
    distance_expression = cosine_distance.label("cosine_distance")
    statement = (
        select(KnowledgeChunk, distance_expression)
        .where(
            KnowledgeChunk.approval_status == 'approved',
            KnowledgeChunk.embedding_model == embedding_model_name,
        )
        .order_by(distance_expression)
        .limit(top_k)
    )
    if max_cosine_distance is not None:
        statement = statement.where(cosine_distance <= max_cosine_distance)
    rows = db_session.execute(statement).all()
    knowledge_retrieval_result_list = [
        KnowledgeRetrievalResult(
            content=knowledge_chunk.content,
            source_file=knowledge_chunk.source_file,
            source_title=knowledge_chunk.source_title,
            section_path=tuple(knowledge_chunk.section_path),
            knowledge_type=knowledge_chunk.knowledge_type,
            chunk_index=knowledge_chunk.chunk_index,
            cosine_distance=float(cosine_distance),
        ) for knowledge_chunk, cosine_distance in rows
    ]
    return knowledge_retrieval_result_list
