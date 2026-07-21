import hashlib
from dataclasses import dataclass
from pathlib import Path


# 项目根目录常量
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# 知识类型
KNOWLEDGE_TYPE_BY_SECTION_TITLE = {
    "一、合规边界": "compliance_boundary",
    "二、承接链路": "lead_handoff",
    "三、线索记录原则": "lead_recording",
}

# 准许处理的来源文件
APPROVED_SOURCE_FILES = (
    "docs/RAG-v0已审核知识资料包.md",
)
APPROVAL_STATUS = "approved"

# 排除标题常量
EXCLUDED_SECTION_TITLES = {
    "本类知识用途",
}

H1_PREFIX = "# "
H2_PREFIX = "## "
H3_PREFIX = "### "


@dataclass(frozen=True)
class KnowledgeChunkData:
    source_file: str  # 来源文件
    source_title: str  # 资料名称
    section_path: tuple[str, ...]  # 原文章节
    knowledge_type: str  # 业务类别
    chunk_index: int  # 保留原文顺序
    content: str  # 知识正文
    content_hash: str  # 识别正文变化
    approval_status: str  # 明确准入状态


# 解析chunk，负责把 Markdown 文本解析成 list[KnowledgeChunkData]
def parse_knowledge_chunks(
    source_file: str,
) -> list[KnowledgeChunkData]:
    if source_file not in APPROVED_SOURCE_FILES:
        raise ValueError(f"来源文件未通过审核：{source_file}")

    source_path = PROJECT_ROOT / source_file

    if not source_path.is_file():
        raise FileNotFoundError(f"找不到来源文件：{source_path}")

    with source_path.open("r", encoding="utf-8") as file:
        lines = file.read().splitlines()

    if not lines:
        raise RuntimeError("来源文件内容不能为空，请确认文件合规性")

    source_title: str = ""
    section_path_list: list[str] = []
    current_content_lines: list[str] = []
    current_knowledge_type: str | None = None

    is_into_valid_h2 = False
    is_into_valid_h3 = False

    chunk_list: list[KnowledgeChunkData] = []

    for line in lines:
        if line.startswith(H1_PREFIX):
            source_title = line[len(H1_PREFIX) :].strip()
        elif line.startswith(H2_PREFIX):
            if is_into_valid_h2:
                if is_into_valid_h3:
                    is_into_valid_h3 = False
                    knowledge_chunk_data = flush_current_chunk(
                        source_file,
                        source_title,
                        section_path_list,
                        current_knowledge_type,
                        len(chunk_list),
                        current_content_lines,
                    )
                    chunk_list.append(knowledge_chunk_data)
                    current_content_lines.clear()
                is_into_valid_h2 = False
                section_path_list.clear()
            current_section_title = line[len(H2_PREFIX) :].strip()
            current_knowledge_type = KNOWLEDGE_TYPE_BY_SECTION_TITLE.get(current_section_title)
            if not current_knowledge_type:
                continue
            else:
                is_into_valid_h2 = True
                section_path_list.append(current_section_title)
        elif is_into_valid_h2 and line.startswith(H3_PREFIX):
            if is_into_valid_h3:
                knowledge_chunk_data = flush_current_chunk(
                    source_file,
                    source_title,
                    section_path_list,
                    current_knowledge_type,
                    len(chunk_list),
                    current_content_lines,
                )
                chunk_list.append(knowledge_chunk_data)
                is_into_valid_h3 = False
                section_path_list.pop()
                current_content_lines.clear()
            current_subsection_title = line[len(H3_PREFIX) :].strip()
            if current_subsection_title not in EXCLUDED_SECTION_TITLES:
                is_into_valid_h3 = True
                section_path_list.append(current_subsection_title)
        else:
            if is_into_valid_h2 and is_into_valid_h3:
                current_content_lines.append(line)

    # 文件末尾兜底
    if is_into_valid_h2 and is_into_valid_h3:
        knowledge_chunk_data = flush_current_chunk(
            source_file,
            source_title,
            section_path_list,
            current_knowledge_type,
            len(chunk_list),
            current_content_lines,
        )
        chunk_list.append(knowledge_chunk_data)

    if not chunk_list:
        raise RuntimeError("资料结构异常：解析结果为零个 chunk。")

    return chunk_list


def flush_current_chunk(
    source_file: str,
    source_title: str,
    section_path_list: list[str],
    current_knowledge_type: str | None,
    chunk_index: int,
    current_content_lines: list[str],
) -> KnowledgeChunkData:
    if not source_file:
        raise RuntimeError("source_file 不能为空")
    if not source_title:
        raise RuntimeError("source_title 不能为空")
    if not section_path_list:
        raise RuntimeError("section_path_list 不能为空")
    if not current_knowledge_type:
        raise RuntimeError("current_knowledge_type 不能为空")
    if not current_content_lines:
        raise RuntimeError("current_content_lines 不能为空")
    content = normalize_content(current_content_lines)
    if not content:
        raise RuntimeError("content 不能为空")
    return KnowledgeChunkData(
        source_file=source_file,
        source_title=source_title,
        section_path=tuple(section_path_list),
        knowledge_type=current_knowledge_type,
        chunk_index=chunk_index,
        content=content,
        content_hash=calculate_content_hash(content),
        approval_status=APPROVAL_STATUS,
    )


# 返回 text 的 SHA-256 指纹
def calculate_content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# 逐行内容 → 用统一的 \n 重新连接，去掉整段正文开头和结尾的空白
def normalize_content(content_lines: list[str]) -> str:
    return "\n".join(content_lines).strip()
