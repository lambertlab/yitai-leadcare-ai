import pytest

from app.services.knowledge_chunk_service import (
    APPROVAL_STATUS,
    KNOWLEDGE_TYPE_BY_SECTION_TITLE,
    KnowledgeChunkData,
    calculate_content_hash,
    flush_current_chunk,
    normalize_content,
    parse_knowledge_chunks,
)


def test_parse_knowledge_chunks_success():
    chunks = parse_knowledge_chunks("docs/RAG-v0已审核知识资料包.md")
    assert len(chunks) == 13
    assert (
        len(
            [
                chunk
                for chunk in chunks
                if chunk.knowledge_type
                in KNOWLEDGE_TYPE_BY_SECTION_TITLE.values()
            ]
        )
        == 13
    )
    assert set([chunk.section_path[0] for chunk in chunks]) == set(
        KNOWLEDGE_TYPE_BY_SECTION_TITLE.keys()
    )
    assert chunks[0].section_path == (
        "一、合规边界",
        "允许表达的方向",
    ) and chunks[0].chunk_index == 0
    assert chunks[1].section_path == (
        "一、合规边界",
        "禁止表达的方向",
    ) and chunks[1].chunk_index == 1
    assert chunks[2].section_path == (
        "一、合规边界",
        "高风险场景",
    ) and chunks[2].chunk_index == 2
    assert chunks[3].section_path == (
        "一、合规边界",
        "对 AI 草稿的约束",
    ) and chunks[3].chunk_index == 3
    assert chunks[4].section_path == (
        "二、承接链路",
        "最小承接路径",
    ) and chunks[4].chunk_index == 4
    assert chunks[5].section_path == (
        "二、承接链路",
        "当前业务阶段",
    ) and chunks[5].chunk_index == 5
    assert chunks[6].section_path == (
        "二、承接链路",
        "专业人员复核触发方向",
    ) and chunks[6].chunk_index == 6
    assert chunks[7].section_path == (
        "二、承接链路",
        "对 AI 草稿的约束",
    ) and chunks[7].chunk_index == 7
    assert chunks[8].section_path == (
        "三、线索记录原则",
        "线索触发时机",
    ) and chunks[8].chunk_index == 8
    assert chunks[9].section_path == (
        "三、线索记录原则",
        "必须记录的信息",
    ) and chunks[9].chunk_index == 9
    assert chunks[10].section_path == (
        "三、线索记录原则",
        "来源记录原则",
    ) and chunks[10].chunk_index == 10
    assert chunks[11].section_path == (
        "三、线索记录原则",
        "症状关键词记录原则",
    ) and chunks[11].chunk_index == 11
    assert chunks[12].section_path == (
        "三、线索记录原则",
        "对 AI 草稿的约束",
    ) and chunks[12].chunk_index == 12


def test_parse_knowledge_chunks_failed():
    with pytest.raises(ValueError):
        parse_knowledge_chunks("docs/AI草稿测试清单.md")


def test_calculate_content_hash_success():
    str1 = "hello"
    str2 = "hello"
    str3 = " hello   \n"
    assert calculate_content_hash(str1) == calculate_content_hash(str2)
    assert calculate_content_hash(str1) == calculate_content_hash(str3.strip())


def test_calculate_content_hash_failed():
    str1 = "hello"
    str2 = "hello "
    assert calculate_content_hash(str1) != calculate_content_hash(str2)


def test_flush_current_chunk_success():
    source_file = "source_file"
    source_title = "source_title"
    section_path = ["section", "path"]
    current_knowledge_type = "compliance_boundary"
    chunk_index = 0
    current_content_lines = ["current", "content", "lines"]
    knowledge_chunk_data_1 = flush_current_chunk(
        source_file,
        source_title,
        section_path,
        current_knowledge_type,
        chunk_index,
        current_content_lines,
    )
    knowledge_chunk_data_2 = KnowledgeChunkData(
        source_file,
        source_title,
        tuple(section_path),
        current_knowledge_type,
        chunk_index,
        normalize_content(current_content_lines),
        calculate_content_hash(normalize_content(current_content_lines)),
        APPROVAL_STATUS,
    )
    assert knowledge_chunk_data_1 == knowledge_chunk_data_2


def test_flush_current_chunk_failed_with_empty_source_file():
    with pytest.raises(RuntimeError):
        flush_current_chunk(
            "",
            "source_title",
            ["section", "path"],
            "current_knowledge_type",
            0,
            ["current", "content", "lines"],
        )


def test_flush_current_chunk_failed_with_empty_source_title():
    with pytest.raises(RuntimeError):
        flush_current_chunk(
            "source_file",
            "",
            ["section", "path"],
            "current_knowledge_type",
            0,
            ["current", "content", "lines"],
        )


def test_flush_current_chunk_failed_with_empty_source_section_path_list():
    with pytest.raises(RuntimeError):
        flush_current_chunk(
            "source_file",
            "source_title",
            list(),
            "current_knowledge_type",
            0,
            ["current", "content", "lines"],
        )


def test_flush_current_chunk_failed_with_empty_current_knowledge_type():
    with pytest.raises(RuntimeError):
        flush_current_chunk(
            "source_file",
            "source_title",
            ["section", "path"],
            "",
            0,
            ["current", "content", "lines"],
        )


def test_flush_current_chunk_failed_with_empty_current_content_lines():
    with pytest.raises(RuntimeError):
        flush_current_chunk(
            "source_file",
            "source_title",
            ["section", "path"],
            "current_knowledge_type",
            0,
            list(),
        )


def test_normalize_content_success():
    text_lst1 = [" ", "", "hello", "", "world", "", " "]
    text_lst2 = [" ", "", "hello", " ", "world", "", " "]
    text_lst3 = [" ", "", "hello", "world", "", " "]
    assert normalize_content(text_lst1) == "hello\n\nworld"
    assert normalize_content(text_lst2) == "hello\n \nworld"
    assert normalize_content(text_lst3) == "hello\nworld"
