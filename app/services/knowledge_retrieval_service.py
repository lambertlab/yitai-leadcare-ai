from dataclasses import dataclass

from sentence_transformers import SentenceTransformer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge_chunk import KnowledgeChunk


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
    embedding_model: SentenceTransformer,
    embedding_model_name: str,
    db_session: Session,
) -> list[KnowledgeRetrievalResult]:
    # query_text 和 top_k 的参数校验
    if not query_text.strip():
        raise ValueError('query_text 不能为空')
    if top_k <= 0:
        raise ValueError('top_k 必须大于 0')

    query_embedding = embedding_model.encode(query_text, normalize_embeddings=True)
    distance_expression = KnowledgeChunk.embedding.cosine_distance(query_embedding).label("cosine_distance")
    statement = (
        select(KnowledgeChunk, distance_expression)
        .where(KnowledgeChunk.approval_status == 'approved',
               KnowledgeChunk.embedding_model == embedding_model_name)
        .order_by(distance_expression)
        .limit(top_k)
    )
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
