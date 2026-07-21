from app.services.knowledge_chunk_service import (
    parse_knowledge_chunks,
    APPROVED_SOURCE_FILES,
)


def main() -> None:
    for source_file in APPROVED_SOURCE_FILES:
        chunks = parse_knowledge_chunks(source_file)

        print(f"来源文件: {source_file}")
        print(f"chunk 数量: {len(chunks)}")

        for chunk in chunks:
            print("\n" + "=" * 80)
            print(f"资料名称: {chunk.source_title}")
            print(f"原文章节: {' > '.join(chunk.section_path)}")
            print(f"业务类别: {chunk.knowledge_type}")
            print(f"chunk 顺序: {chunk.chunk_index}")
            print(f"准入状态: {chunk.approval_status}")
            print(f"知识正文hash: {chunk.content_hash}")
            print("知识正文:")
            print("-" * 70)
            print(f"\n{chunk.content}")
            print("-" * 70)


if __name__ == "__main__":
    main()
