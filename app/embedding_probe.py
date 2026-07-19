import numpy as np
from sentence_transformers import SentenceTransformer


MODEL_NAME = "BAAI/bge-small-zh-v1.5"

LABELS = ["A", "B", "C", "D", "E"]

TEXTS = [
    "用户在小红书发出第一条私信时，应立即记录为一级线索。",
    "用户首次私信后就要记录线索，不应等到添加企业微信。",
    "用户询问具体治疗方案时，运营人员不得替专业人员作出判断。",
    "周末计划去公园拍摄风景照片。",
    "用户在小红书发出第一条私信时，应立即记录为无用线索。",
]


def main() -> None:
    model = SentenceTransformer(MODEL_NAME, device="cpu")

    token = model.tokenizer.tokenize(TEXTS[0])
    print(f"A 的 tokens: {token}")

    embeddings = model.encode(TEXTS, normalize_embeddings=True)
    print(f"向量矩阵形状: {embeddings.shape}")

    lengths = np.linalg.norm(embeddings, axis=1)
    for label, length in zip(LABELS, lengths, strict=True):
        print(f"{label}的向量长度: {length:.6f}")

    similarity_matrix = embeddings @ embeddings.T
    print(f"相似度矩阵形状: {similarity_matrix.shape}")
    print("余弦相似度矩阵:")
    print(np.round(similarity_matrix, 5))

    for index in range(1, len(TEXTS)):
        similarity = similarity_matrix[0, index]
        print(
            f"A-{LABELS[index]} cosine_similarity: "
            f"{similarity:.6f}"
        )


if __name__ == "__main__":
    main()
