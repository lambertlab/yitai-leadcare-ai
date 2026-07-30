import json
import re
from pathlib import Path

from app.services.knowledge_chunk_service import parse_knowledge_chunks


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_PATH = PROJECT_ROOT / "data/Stage2-RAG检索评估集-v0.json"
NEGATIVE_CASE_TYPES = {"unrelated_negative", "hard_negative"}


def load_dataset() -> dict[str, object]:
    return json.loads(DATASET_PATH.read_text(encoding="utf-8"))


def chunk_identity(chunk: dict[str, object]) -> tuple[str, tuple[str, ...]]:
    return (
        str(chunk["source_file"]),
        tuple(str(section) for section in chunk["section_path"]),
    )


def test_evaluation_cases_follow_dataset_contract() -> None:
    dataset = load_dataset()
    cases = dataset["cases"]
    allowed_case_types = set(dataset["allowed_case_types"])
    allowed_relevance_levels = set(dataset["allowed_relevance_levels"])

    assert dataset["status"] == "reviewed"
    assert 20 <= len(cases) <= 30
    assert {case["case_type"] for case in cases} == allowed_case_types

    case_ids = [case["case_id"] for case in cases]
    assert len(case_ids) == len(set(case_ids))
    assert all(re.fullmatch(r"S2E-\d{3}", case_id) for case_id in case_ids)

    for case in cases:
        assert case["query_text"].strip()
        assert case["label_reason"].strip()

        relevant_chunks = case["expected_relevant_chunks"]
        distractor_chunks = case["known_distractor_chunks"]
        relevant_identities = {
            chunk_identity(chunk) for chunk in relevant_chunks
        }
        distractor_identities = {
            chunk_identity(chunk) for chunk in distractor_chunks
        }

        assert len(relevant_identities) == len(relevant_chunks)
        assert len(distractor_identities) == len(distractor_chunks)
        assert relevant_identities.isdisjoint(distractor_identities)

        if case["case_type"] in NEGATIVE_CASE_TYPES:
            assert relevant_chunks == []
        else:
            assert relevant_chunks
            assert any(
                chunk["relevance_level"] == "primary"
                for chunk in relevant_chunks
            )

        for chunk in relevant_chunks:
            assert chunk["relevance_level"] in allowed_relevance_levels
            assert chunk["reason"].strip()

        for chunk in distractor_chunks:
            assert chunk["reason"].strip()


def test_labeled_chunk_identities_exist_and_cover_approved_knowledge() -> None:
    dataset = load_dataset()
    knowledge_source = dataset["knowledge_source"]
    approved_chunks = parse_knowledge_chunks(knowledge_source)
    approved_identities = {
        (chunk.source_file, chunk.section_path) for chunk in approved_chunks
    }
    labeled_identities = {
        chunk_identity(chunk)
        for case in dataset["cases"]
        for chunk_group in (
            case["expected_relevant_chunks"],
            case["known_distractor_chunks"],
        )
        for chunk in chunk_group
    }

    assert labeled_identities == approved_identities
