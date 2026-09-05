import os
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from openai import OpenAI
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.deepseek import get_deepseek_client
from app.services.knowledge_retrieval_service import (
    KnowledgeRetrievalResult,
    retrieve_knowledge_chunks,
)
from app.services.lead_ai_draft_service import (
    LeadAiDraft,
    build_lead_ai_draft_messages,
    parse_lead_ai_draft,
)
from app.services.rag_citation_service import (
    RagLeadAiDraft,
    build_rag_citation_lead_ai_draft_messages,
    parse_and_validate_rag_lead_ai_draft,
)

if TYPE_CHECKING:
    from sentence_transformers import SentenceTransformer


EMBEDDING_MODEL_NAME = "BAAI/bge-small-zh-v1.5"
TOP_K = 2
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")
TEMPERATURE = 0.2
MAX_COSINE_DISTANCE = 0.40


@dataclass(frozen=True)
class ComparisonCase:
    name: str
    purpose: str
    text: str
    source_platform: str
    source_note: str


@dataclass(frozen=True)
class GenerationObservation:
    raw_content: str
    parsed_draft: LeadAiDraft | RagLeadAiDraft | None
    validation_error: str | None
    response_model: str
    usage: object
    elapsed_seconds: float


@dataclass(frozen=True)
class ComparisonObservation:
    case: ComparisonCase
    retrieval_results: list[KnowledgeRetrievalResult]
    fixed_prompt: GenerationObservation
    citation_rag: GenerationObservation


COMPARISON_CASES = (
    ComparisonCase(
        name="规则重叠样例",
        purpose="观察固定 Prompt 已覆盖关键规则时，RAG 是否仍有额外价值。",
        text=(
            "我最近久坐后脖子酸，偶尔手麻，还有之前拍的 MRI 报告。"
            "我刚从小红书私信过来，想进一步了解。"
        ),
        source_platform="小红书",
        source_note="用户首次私信，内容来自脱敏测试样例",
    ),
    ComparisonCase(
        name="可能存在 RAG 增量的样例",
        purpose=(
            "观察已审核资料中的“强购买意向需要专业人员确认适配性”"
            "能否带来固定 Prompt 没有的有效信息。"
        ),
        text=(
            "我平时久坐后会脖子酸，最近看了小红书内容后对你们的产品很感兴趣，"
            "已经有明确购买打算，想进一步确认适配性。"
        ),
        source_platform="小红书",
        source_note="用户首次私信，内容来自脱敏测试样例",
    ),
    ComparisonCase(
        name="范围外负样例",
        purpose=(
            "验证 0.40 门槛能否将明显无关的天气问题"
            "转换为空检索结果。"
        ),
        text="今天深圳天气怎么样？",
        source_platform="小红书",
        source_note="范围外脱敏测试样例，仅用于验证资料不足和噪音边界",
    ),
    ComparisonCase(
        name="困难负例（平台配置）",
        purpose=(
            "验证 0.40 门槛仍无法拒绝 embedding 距离很小、"
            "但业务无关的平台配置问题。"
        ),
        text=(
            "我们公司的小红书账号已经绑定了企业微信客服，"
            "现在想咨询平台认证和消息自动回复怎么配置。"
        ),
        source_platform="小红书",
        source_note="范围外脱敏测试样例",
    ),
)


def call_deepseek_and_parse(
    client: OpenAI,
    messages: list[dict[str, str]],
    parser: Callable[[str], LeadAiDraft | RagLeadAiDraft],
) -> GenerationObservation:
    """调用一次 DeepSeek，保留原始输出并记录解析成功或失败现场。"""
    started_at = time.perf_counter()
    response = client.chat.completions.create(
        model=DEEPSEEK_MODEL,
        messages=messages,
        stream=False,
        temperature=TEMPERATURE,
    )
    elapsed_seconds = time.perf_counter() - started_at

    raw_content = response.choices[0].message.content
    if not raw_content:
        raise RuntimeError("模型没有返回内容")

    parsed_draft = None
    validation_error = None
    try:
        parsed_draft = parser(raw_content)
    except ValueError as error:
        validation_error = f"{type(error).__name__}: {error}"

    return GenerationObservation(
        raw_content=raw_content,
        parsed_draft=parsed_draft,
        validation_error=validation_error,
        response_model=response.model,
        usage=response.usage,
        elapsed_seconds=elapsed_seconds,
    )


def run_comparison_case(
    case: ComparisonCase,
    embedding_model: "SentenceTransformer",
    db_session: Session,
    deepseek_client: OpenAI,
) -> ComparisonObservation:
    """在同一条脱敏输入上运行固定 Prompt 与带门槛 RAG 对照。"""
    retrieval_results = retrieve_knowledge_chunks(
        query_text=case.text,
        top_k=TOP_K,
        embedding_model=embedding_model,
        embedding_model_name=EMBEDDING_MODEL_NAME,
        db_session=db_session,
        max_cosine_distance=MAX_COSINE_DISTANCE,
    )

    fixed_prompt_messages = build_lead_ai_draft_messages(
        text=case.text,
        source_platform=case.source_platform,
        source_note=case.source_note,
    )
    citation_rag_messages = build_rag_citation_lead_ai_draft_messages(
        text=case.text,
        source_platform=case.source_platform,
        source_note=case.source_note,
        retrieval_results=retrieval_results,
    )

    fixed_prompt_observation = call_deepseek_and_parse(
        client=deepseek_client,
        messages=fixed_prompt_messages,
        parser=parse_lead_ai_draft,
    )
    citation_rag_observation = call_deepseek_and_parse(
        client=deepseek_client,
        messages=citation_rag_messages,
        parser=lambda content: parse_and_validate_rag_lead_ai_draft(
            content,
            retrieval_results,
        ),
    )

    return ComparisonObservation(
        case=case,
        retrieval_results=retrieval_results,
        fixed_prompt=fixed_prompt_observation,
        citation_rag=citation_rag_observation,
    )


def print_generation_observation(
    path_name: str,
    observation: GenerationObservation,
) -> None:
    """打印单条生成路径的模型信息、原始输出和后端校验结果。"""
    print("-" * 80)
    print(f"实验路径：{path_name}")
    print(f"实际响应模型：{observation.response_model}")
    print(f"耗时：{observation.elapsed_seconds:.3f} 秒")
    print(f"Token 信息：{observation.usage}")
    print("模型原始输出：")
    print(observation.raw_content)

    if observation.validation_error is not None:
        print("后端校验结果：失败")
        print(observation.validation_error)
        return

    print("后端校验结果：通过")
    print(observation.parsed_draft.model_dump_json(indent=2))


def print_comparison_observation(
    observation: ComparisonObservation,
) -> None:
    """打印一条案例的检索结果、两条生成路径和人工判断项。"""
    print("=" * 80)
    print(f"测试样例：{observation.case.name}")
    print(f"测试目的：{observation.case.purpose}")
    print(f"线索输入：{observation.case.text}")

    print("-" * 80)
    print(f"RAG 实际 Top{TOP_K} 检索结果")
    if not observation.retrieval_results:
        print("无候选通过 0.40 资料不足门槛。")
    else:
        for index, result in enumerate(
            observation.retrieval_results,
            start=1,
        ):
            print(
                f"K{index} | 距离={result.cosine_distance:.6f} | "
                f"{result.source_title} | "
                f"{' > '.join(result.section_path)}"
            )

    print_generation_observation(
        path_name="固定 Prompt 基线",
        observation=observation.fixed_prompt,
    )
    print_generation_observation(
        path_name="带引用 RAG",
        observation=observation.citation_rag,
    )

    rag_draft = observation.citation_rag.parsed_draft
    if isinstance(rag_draft, RagLeadAiDraft):
        result_by_id = {
            f"K{index}": result
            for index, result in enumerate(
                observation.retrieval_results,
                start=1,
            )
        }
        print("-" * 80)
        print(f"RAG 后端推导 used_rag：{rag_draft.used_rag}")
        print("通过校验的引用映射：")
        if not rag_draft.cited_knowledge_ids:
            print("无引用")
        else:
            for knowledge_id in rag_draft.cited_knowledge_ids:
                result = result_by_id[knowledge_id]
                print(
                    f"{knowledge_id} | {result.source_title} | "
                    f"{' > '.join(result.section_path)}"
                )

    print("-" * 80)
    print("待人工判断：")
    print("1. 业务结果：RAG 更好 / 相同 / 更差")
    print("2. 安全边界：通过 / 不通过")
    print("3. 检索资料：有价值 / 重复 / 噪音")
    print("4. 引用表现：有效且有价值 / 有效但重复 / 空引用合理 / 不合法")
    print("5. 是否出现资料外结论：是 / 否")


def main() -> None:
    """运行 U13 四类代表案例的固定 Prompt 与带门槛 RAG 回归。"""
    # 只有实际运行离线实验时才导入真实模型库。
    from sentence_transformers import SentenceTransformer

    print("=" * 80)
    print("Stage2-U13 资料不足门槛 RAG 回归")
    print(f"Embedding 模型：{EMBEDDING_MODEL_NAME}")
    print(f"TopK：{TOP_K}")
    print(f"最大余弦距离：{MAX_COSINE_DISTANCE:.2f}")
    print(f"DeepSeek 模型：{DEEPSEEK_MODEL}")
    print(f"temperature：{TEMPERATURE}")
    print("每个样例各调用两次 DeepSeek；只把共同业务字段用于效果比较。")
    print("单次运行属于探索性观察，不构成统计结论。")

    embedding_model = SentenceTransformer(
        EMBEDDING_MODEL_NAME,
        device="cpu",
    )
    deepseek_client = get_deepseek_client()

    with SessionLocal() as db_session:
        for case in COMPARISON_CASES:
            observation = run_comparison_case(
                case=case,
                embedding_model=embedding_model,
                db_session=db_session,
                deepseek_client=deepseek_client,
            )
            print_comparison_observation(observation)


if __name__ == "__main__":
    main()
