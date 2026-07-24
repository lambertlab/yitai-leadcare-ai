from pathlib import Path

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.models.knowledge_chunk import KnowledgeChunk
from app.services import knowledge_chunk_service
from app.services.knowledge_import_service import (
    KnowledgeSyncResult,
    sync_knowledge_chunks,
)

MODEL_NAME = "fake-embedding-v1"

VERSION_1 = """\
# RAG 同步生命周期测试资料

## 一、合规边界

### 测试知识 A

规则 A 第一版。

### 测试知识 B

规则 B 保持不变。

### 测试知识 C

规则 C 保持不变。
"""

VERSION_2 = """\
# RAG 同步生命周期测试资料

## 一、合规边界

### 测试知识 A

规则 A 第二版，正文已经更新。

### 测试知识 B

规则 B 保持不变。

### 测试知识 C

规则 C 保持不变。

### 测试知识 D

规则 D 是新增知识。
"""

VERSION_3 = """\
# RAG 同步生命周期测试资料

## 一、合规边界

### 测试知识 A

规则 A 第二版，正文已经更新。

### 测试知识 B

规则 B 保持不变。

### 测试知识 C

规则 C 保持不变。
"""


class FakeEmbeddingModel:
    """为同步测试生成确定性的 512 维单位向量，不下载真实模型。"""

    def __init__(self) -> None:
        self.encoded_batches: list[list[str]] = []

    def encode(
        self,
        texts: list[str],
        normalize_embeddings: bool = False,
    ) -> np.ndarray:
        self.encoded_batches.append(list(texts))
        embeddings = np.zeros((len(texts), 512), dtype=np.float32)

        for row_index, text in enumerate(texts):
            vector_index = len(text.encode("utf-8")) % 512
            embeddings[row_index, vector_index] = 1.0

        return embeddings


def load_source_chunks(
    db_session: Session,
    source_file: str,
) -> list[KnowledgeChunk]:
    return list(
        db_session.scalars(
            select(KnowledgeChunk)
            .where(KnowledgeChunk.source_file == source_file)
            .order_by(KnowledgeChunk.chunk_index)
        )
    )


def find_chunk(
    chunks: list[KnowledgeChunk],
    subsection_title: str,
) -> KnowledgeChunk:
    return next(
        chunk
        for chunk in chunks
        if chunk.section_path[-1] == subsection_title
    )


def test_sync_knowledge_chunks_lifecycle(
    tmp_path: Path,
    monkeypatch,
) -> None:
    source_path = tmp_path / "rag-sync-lifecycle.md"
    source_file = str(source_path)
    embedding_model = FakeEmbeddingModel()

    monkeypatch.setattr(
        knowledge_chunk_service,
        "APPROVED_SOURCE_FILES",
        (source_file,),
    )

    with SessionLocal() as db_session:
        try:
            source_path.write_text(VERSION_1, encoding="utf-8")
            inserted_result = sync_knowledge_chunks(
                source_file=source_file,
                embedding_model=embedding_model,
                embedding_model_name=MODEL_NAME,
                db_session=db_session,
            )

            assert inserted_result == KnowledgeSyncResult(
                inserted_count=3,
                updated_count=0,
                revoked_count=0,
                unchanged_count=0,
            )

            version_1_chunks = load_source_chunks(db_session, source_file)
            assert len(version_1_chunks) == 3
            assert all(
                chunk.approval_status == "approved"
                for chunk in version_1_chunks
            )
            assert all(
                len(chunk.embedding) == 512
                for chunk in version_1_chunks
            )

            chunk_a_v1 = find_chunk(version_1_chunks, "测试知识 A")
            chunk_a_id = chunk_a_v1.id
            chunk_a_hash_v1 = chunk_a_v1.content_hash

            source_path.write_text(VERSION_2, encoding="utf-8")
            updated_result = sync_knowledge_chunks(
                source_file=source_file,
                embedding_model=embedding_model,
                embedding_model_name=MODEL_NAME,
                db_session=db_session,
            )

            assert updated_result == KnowledgeSyncResult(
                inserted_count=1,
                updated_count=1,
                revoked_count=0,
                unchanged_count=2,
            )

            version_2_chunks = load_source_chunks(db_session, source_file)
            assert len(version_2_chunks) == 4

            chunk_a_v2 = find_chunk(version_2_chunks, "测试知识 A")
            chunk_d_v2 = find_chunk(version_2_chunks, "测试知识 D")
            assert chunk_a_v2.id == chunk_a_id
            assert chunk_a_v2.content_hash != chunk_a_hash_v1
            assert chunk_d_v2.approval_status == "approved"

            chunk_d_id = chunk_d_v2.id
            chunk_d_embedding = np.asarray(chunk_d_v2.embedding).copy()

            source_path.write_text(VERSION_3, encoding="utf-8")
            revoked_result = sync_knowledge_chunks(
                source_file=source_file,
                embedding_model=embedding_model,
                embedding_model_name=MODEL_NAME,
                db_session=db_session,
            )

            assert revoked_result == KnowledgeSyncResult(
                inserted_count=0,
                updated_count=0,
                revoked_count=1,
                unchanged_count=3,
            )

            version_3_chunks = load_source_chunks(db_session, source_file)
            assert len(version_3_chunks) == 4

            chunk_d_revoked = find_chunk(version_3_chunks, "测试知识 D")
            assert chunk_d_revoked.id == chunk_d_id
            assert chunk_d_revoked.approval_status == "revoked"
            assert np.array_equal(
                np.asarray(chunk_d_revoked.embedding),
                chunk_d_embedding,
            )

            unchanged_result = sync_knowledge_chunks(
                source_file=source_file,
                embedding_model=embedding_model,
                embedding_model_name=MODEL_NAME,
                db_session=db_session,
            )

            assert unchanged_result == KnowledgeSyncResult(
                inserted_count=0,
                updated_count=0,
                revoked_count=0,
                unchanged_count=4,
            )

            source_path.write_text(VERSION_2, encoding="utf-8")
            restored_result = sync_knowledge_chunks(
                source_file=source_file,
                embedding_model=embedding_model,
                embedding_model_name=MODEL_NAME,
                db_session=db_session,
            )

            assert restored_result == KnowledgeSyncResult(
                inserted_count=0,
                updated_count=1,
                revoked_count=0,
                unchanged_count=3,
            )

            restored_chunks = load_source_chunks(db_session, source_file)
            chunk_d_restored = find_chunk(restored_chunks, "测试知识 D")
            assert len(restored_chunks) == 4
            assert chunk_d_restored.id == chunk_d_id
            assert chunk_d_restored.approval_status == "approved"
            assert np.array_equal(
                np.asarray(chunk_d_restored.embedding),
                chunk_d_embedding,
            )

            non_empty_embedding_batches = [
                batch
                for batch in embedding_model.encoded_batches
                if batch
            ]
            assert [len(batch) for batch in non_empty_embedding_batches] == [
                3,
                1,
                1,
            ]
        finally:
            db_session.execute(
                delete(KnowledgeChunk)
                .where(KnowledgeChunk.source_file == source_file)
            )
            db_session.commit()
