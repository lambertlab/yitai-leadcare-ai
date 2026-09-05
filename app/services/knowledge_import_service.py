from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.knowledge_chunk import KnowledgeChunk
from app.services.knowledge_chunk_service import (
    parse_knowledge_chunks,
    KnowledgeChunkData,
)

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer


@dataclass(frozen=True)
class KnowledgeSyncResult:
    inserted_count: int  # 新增知识条数
    updated_count: int  # 更新知识条数
    revoked_count: int  # 撤销知识条数
    unchanged_count: int  # 未变化知识条数


def sync_knowledge_chunks(
    source_file: str,
    embedding_model: "SentenceTransformer",
    embedding_model_name: str,
    db_session: Session,
) -> KnowledgeSyncResult:
    """使用传入的 embedding 模型同步已审核资料及知识块生命周期。"""
    try:
        # 将已审核资料解析成 KnowledgeChunkData
        chunk_data_list = parse_knowledge_chunks(source_file)
        # 从数据库中查询相同资料来源的 chunk
        db_chunk_list = db_session.execute(
            select(KnowledgeChunk)
            .where(KnowledgeChunk.source_file == source_file)
        ).scalars().all()

        update_list: list[KnowledgeChunk] = []
        insert_list: list[KnowledgeChunk] = []
        updated_count = 0
        revoked_count = 0
        unchanged_count = 0

        KnowledgeChunkKey = tuple[str, tuple[str, ...]]

        # 以 source_file+section_path 为 key，chunk_data 为 value 构造 dict
        db_chunk_dict: dict[KnowledgeChunkKey, KnowledgeChunk] = {
            (db_chunk.source_file, tuple(db_chunk.section_path)): db_chunk for db_chunk in db_chunk_list
        }
        chunk_data_dict: dict[KnowledgeChunkKey, KnowledgeChunkData] = {
            (chunk_data.source_file, tuple(chunk_data.section_path)): chunk_data for chunk_data in chunk_data_list
        }

        # 如果数量不一致，也别考虑数据是否一致了，直接抛异常
        if len(chunk_data_dict) != len(chunk_data_list):
            raise RuntimeError("新解析结果中存在重复的 source_file + section_path")

        # 以资料来源为同步基准，如果未曾入库，则全部 chunks 都可视为新知识，全部加入需要 embedding 的字典中
        if not db_chunk_list:
            content_list = [chunk_data.content for chunk_data in chunk_data_list]
            embeddings = embedding_model.encode(content_list, normalize_embeddings=True)
            insert_list += [
                KnowledgeChunk(
                    source_file=chunk_data.source_file, source_title=chunk_data.source_title,
                    section_path=list(chunk_data.section_path), knowledge_type=chunk_data.knowledge_type,
                    chunk_index=chunk_data.chunk_index, content=chunk_data.content,
                    content_hash=chunk_data.content_hash, approval_status=chunk_data.approval_status, embedding=embeddings[index],
                    embedding_model=embedding_model_name,
                ) for index, chunk_data in enumerate(chunk_data_list)
            ]

        # 如果同一份资料来源在数据库中已存在 chunks
        else:
            re_embedding_chunk_list: list[tuple[KnowledgeChunk, KnowledgeChunkData]] = []
            # 对比共同存在的 key，即同时在 db_chunk_dict 和 chunk_data_dict 中存在
            for key in [k for k in db_chunk_dict if k in chunk_data_dict]:
                db_chunk = db_chunk_dict[key]
                chunk_data = chunk_data_dict[key]

                if not db_chunk or not chunk_data:
                    raise RuntimeError(f"source_file+section_path [{key} 在新解析的 chunk data 和库中的 chunk 不一致]")

                # content_hash 或 embedding_model 不一致，需要重新计算 embedding
                if db_chunk.content_hash != chunk_data.content_hash or db_chunk.embedding_model != embedding_model_name:
                    re_embedding_chunk_list.append((db_chunk, chunk_data))

                # 元数据不一致，需要更新元数据
                elif db_chunk.chunk_index != chunk_data.chunk_index \
                        or db_chunk.approval_status != chunk_data.approval_status \
                        or db_chunk.source_title != chunk_data.source_title \
                        or db_chunk.knowledge_type != chunk_data.knowledge_type:
                    db_chunk.chunk_index = chunk_data.chunk_index
                    db_chunk.approval_status = chunk_data.approval_status
                    db_chunk.source_title = chunk_data.source_title
                    db_chunk.knowledge_type = chunk_data.knowledge_type
                    update_list.append(db_chunk)
                    updated_count+=1

                # 没有不一致的，什么都不做
                else:
                    unchanged_count+=1

            # 重新 embedding
            content_list = [chunk_data.content for db_chunk, chunk_data in re_embedding_chunk_list]
            embeddings = embedding_model.encode(content_list, normalize_embeddings=True)
            for index, (db_chunk, chunk_data) in enumerate(re_embedding_chunk_list):
                db_chunk.source_title = chunk_data.source_title
                db_chunk.knowledge_type = chunk_data.knowledge_type
                db_chunk.chunk_index = chunk_data.chunk_index
                db_chunk.content = chunk_data.content
                db_chunk.content_hash = chunk_data.content_hash
                db_chunk.approval_status = chunk_data.approval_status
                db_chunk.embedding = embeddings[index]
                db_chunk.embedding_model = embedding_model_name
                update_list.append(db_chunk)
                updated_count+=1

            # 只在当前资料中存在，加入 embedding 列表，embedding 后加入 insert 列表：
            embedding_dict = {k: v for k, v in chunk_data_dict.items() if k not in db_chunk_dict}
            content_list = [v.content for k, v in embedding_dict.items()]
            embeddings = embedding_model.encode(content_list, normalize_embeddings=True)
            insert_list += [
                KnowledgeChunk(source_file=knowledge_chunk_data.source_file, source_title=knowledge_chunk_data.source_title,
                               section_path=list(knowledge_chunk_data.section_path), knowledge_type=knowledge_chunk_data.knowledge_type,
                               chunk_index=knowledge_chunk_data.chunk_index, content=knowledge_chunk_data.content,
                               content_hash=knowledge_chunk_data.content_hash, approval_status=knowledge_chunk_data.approval_status, embedding=embedding,
                               embedding_model=embedding_model_name,
                ) for (key, knowledge_chunk_data), embedding in zip(embedding_dict.items(), embeddings, strict=True)
            ]

            # 只在数据库中存在，加入 update 列表：
            for k, db_chunk in db_chunk_dict.items():
                if k in chunk_data_dict:
                    continue
                if db_chunk.approval_status == "approved":
                    db_chunk.approval_status = "revoked"
                    update_list.append(db_chunk)
                    revoked_count+=1
                elif db_chunk.approval_status == "revoked":
                    unchanged_count+=1

        db_session.add_all(insert_list)
        db_session.commit()
    except Exception:
        db_session.rollback()
        raise

    result = KnowledgeSyncResult(
        inserted_count=len(insert_list),
        revoked_count=revoked_count,
        updated_count=updated_count,
        unchanged_count=unchanged_count,
    )

    return result
