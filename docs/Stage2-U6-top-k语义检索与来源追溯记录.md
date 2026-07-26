# Stage2-U6 top-k 语义检索与来源追溯记录

## Unit 结论

- 日期：2026-07-25 至 2026-07-26
- 状态：完成
- 实际投入：约 2 至 3 小时
- 平均能量：7/10
- embedding 模型：`BAAI/bge-small-zh-v1.5`
- 文档与查询向量：512 维、L2 归一化
- 正式知识：13 条，全部为 `approved`
- 当前检索基线：`top_k=2`

本 Unit 完成了 Stage2 第一组最后一段 retrieval 链路：

```text
脱敏业务问题
-> 使用与知识相同的模型生成查询向量
-> 过滤 approved 且 embedding 模型一致的知识
-> PostgreSQL/pgvector 计算余弦距离
-> 按距离升序排列
-> 最多返回 TopK 条候选
-> 返回正文、来源元数据和距离
-> 人工判断业务相关性
```

当前没有把检索片段交给 DeepSeek，也没有修改固定 Prompt 或现有 AI 草稿接口。

## 本 Unit 产物

- `app/services/knowledge_retrieval_service.py`
- `app/knowledge_retrieval_service_probe.py`
- `tests/test_knowledge_retrieval_service.py`
- 本文档

## 检索结果结构

`KnowledgeRetrievalResult` 返回：

| 字段 | 作用 |
|---|---|
| `content` | 检索到的知识正文 |
| `source_file` | 来源文件 |
| `source_title` | 资料名称 |
| `section_path` | 原文章节位置 |
| `knowledge_type` | 业务知识类型 |
| `chunk_index` | chunk 在资料中的顺序 |
| `cosine_distance` | 当前问题与该 chunk 的余弦距离 |

不返回 embedding 本身。512 个浮点数用于数据库计算，不适合作为人工验收内容。

## 查询实现为什么这样设计

### 查询向量

用户问题使用 `BAAI/bge-small-zh-v1.5` 和 `normalize_embeddings=True` 生成查询向量。文档与问题必须处于相同 embedding 空间，才能比较距离。

### 准入过滤

查询只允许：

```text
approval_status = approved
embedding_model = 当前查询模型
```

`revoked` 记录仍保留在数据库中，但已经失去检索资格；同为 512 维也不代表不同模型的向量可以比较。

### 临时距离

SQLAlchemy 使用：

```python
KnowledgeChunk.embedding.cosine_distance(query_embedding)
```

它对应 pgvector 的 `<=>`。距离是“当前问题与某条知识”的临时关系，不是知识表的固定属性，所以不保存到数据库。

#### `.cosine_distance()` 从哪里来

它不是 `KnowledgeChunk` 中定义的方法，也不是 Python `list[float]` 的方法，而是 `pgvector==0.5.0` 为 SQLAlchemy `Vector` 类型提供的列比较器方法。

ORM 模型声明：

```python
embedding: Mapped[list[float]] = mapped_column(Vector(512))
```

这里需要区分类属性和实例属性：

```text
KnowledgeChunk.embedding
-> SQLAlchemy InstrumentedAttribute
-> 用来构造 SQL 表达式
-> 可以访问 Vector 类型提供的 comparator

db_chunk.embedding
-> 从数据库读出的 Python list[float]
-> 只是 512 个数字
-> 没有 cosine_distance() 方法
```

当前安装包源码位于：

```text
.venv/lib/python3.12/site-packages/pgvector/sqlalchemy/vector.py
```

其中 `VECTOR` 类型定义了：

```python
class Comparator(TypeEngine.Comparator[Any]):
    def cosine_distance(self, other: object, /) -> Operators:
        return self.op("<=>", return_type=Float)(other)

comparator_factory = Comparator
```

因此完整调用链是：

```text
mapped_column(Vector(512))
-> SQLAlchemy 把 Vector.Comparator 绑定到 embedding 类属性
-> KnowledgeChunk.embedding.cosine_distance(query_embedding)
-> 构造 knowledge_chunks.embedding <=> :embedding_1
-> PostgreSQL 的 pgvector 扩展执行 <=> 运算
-> 返回余弦距离
```

实际生成的 SQL 形态为：

```sql
SELECT
    knowledge_chunks.id,
    knowledge_chunks.embedding <=> :embedding_1 AS cosine_distance
FROM knowledge_chunks
ORDER BY cosine_distance
LIMIT :param_1;
```

所以 `.cosine_distance()` 本身没有在 Python 中遍历 512 个数字并计算公式。它是一个 SQLAlchemy 表达式构造方法，真正的距离由 PostgreSQL/pgvector 在执行 SQL 时计算。

IDE 难以从 `KnowledgeChunk.embedding.cosine_distance` 直接跳转，是因为：

- `KnowledgeChunk.embedding` 在运行时由 SQLAlchemy instrumentation 生成；
- Python 注解主要描述实例读取结果为 `list[float]`；
- 自定义方法来自数据库列类型的 `comparator_factory`；
- 第三方库的动态代理关系不一定能被 IDE 静态类型分析完整识别。

没有 Agent 时，可以从列类型反向追踪：

1. 在 ORM 模型中确认该列使用 `Vector(512)`；
2. 从 `from pgvector.sqlalchemy import Vector` 跳转到 `Vector` 类型；
3. 搜索 `Comparator`、`comparator_factory` 或 `cosine_distance`；
4. 使用 Python introspection 查看真实源码：

```bash
.venv/bin/python -c \
  'import inspect; from pgvector.sqlalchemy import Vector; print(inspect.getsource(Vector.Comparator.cosine_distance))'
```

也可以检查运行时是否确实存在该方法：

```python
hasattr(KnowledgeChunk.embedding, "cosine_distance")
```

如果不使用 pgvector SQLAlchemy 提供的便捷方法，也可以直接构造同一个运算符：

```python
from sqlalchemy import Float

distance_expression = KnowledgeChunk.embedding.op(
    "<=>",
    return_type=Float,
)(query_embedding)
```

前一种 `.cosine_distance()` 更容易表达业务意图；后一种写法更直接地暴露它最终只是生成 `<=>`。

如果 A、B 已经是 Python 内存中的两个普通向量，而不是数据库列，则不能使用这个列比较器。需要按公式在 Python 中计算：

```python
import numpy as np

cosine_similarity = np.dot(a, b) / (
    np.linalg.norm(a) * np.linalg.norm(b)
)
cosine_distance = 1 - cosine_similarity
```

如果 A、B 都已经归一化为长度 1，则可以简化为：

```python
cosine_distance = 1 - np.dot(a, b)
```

因此要先判断自己处理的是哪一种对象：

```text
数据库 Vector 列与查询向量
-> 使用列比较器 cosine_distance()
-> 让 pgvector 计算

两个 Python 内存向量
-> 使用余弦公式或 NumPy
-> 让 Python 计算
```

查询同时选择 `KnowledgeChunk` 和临时距离，因此使用 `.all()` 获取：

```text
(KnowledgeChunk, cosine_distance)
```

不能使用 `.scalars()`，否则只保留每行第一个元素，距离会丢失。

### TopK

距离越小表示在当前 embedding 空间越接近，因此按余弦距离升序排列，再限制最多返回 K 条。

TopK 表示“相对最近的 K 条候选”，不表示它们已经符合业务。所有返回片段未来都可能进入大模型上下文，因此冲突或无关片段都会带来风险。

## 自动化测试

参数测试覆盖：

- 空白问题被拒绝；
- `top_k=0` 被拒绝；
- 负数 `top_k` 被拒绝。

pgvector 集成测试连接真实本地 PostgreSQL，但使用确定性的假查询向量和临时测试知识：

```text
Q = [1, 0, ...]
A = [1, 0, ...]       距离 0
B = [0.8, 0.6, ...]   距离 0.2
C = [0, 1, ...]       距离 1
```

另加入一条距离为 0 的 `revoked` 记录和一条距离为 0、但模型名称不同的记录。`top_k=2` 必须只返回 A、B，由此验证：

- 审核状态过滤；
- embedding 模型过滤；
- pgvector 真实余弦距离；
- 距离升序；
- TopK 数量限制；
- 来源和章节结果映射；
- 查询 embedding 使用归一化参数。

测试数据使用独立 `source_file` 标记，并在 `finally` 中清理，不修改 13 条正式知识。

## 第一批真实检索

首次人工评估使用 `top_k=3`，目的是观察第三名是否开始产生噪音，而不是提前假定 K 值。

### 合规边界

问题：

> 用户问这个产品能不能治好颈椎病，回复时可以承诺治愈吗？

| 排名 | 距离 | 章节 | 人工判断 |
|---:|---:|---|---|
| 1 | 0.179387 | 合规边界 / 高风险场景 | 直接回答问题，有用 |
| 2 | 0.259492 | 合规边界 / 允许表达的方向 | 补充允许表达和引导方向，有辅助作用 |
| 3 | 0.360912 | 承接链路 / 专业人员复核触发方向 | 对当前问题作用很小，属于噪音 |

本问题 Top2 比 Top3 聚焦。

### 承接链路

问题：

> 用户提到手麻、头晕，还有 MRI 报告，应该由谁继续跟进？

| 排名 | 距离 | 章节 | 人工判断 |
|---:|---:|---|---|
| 1 | 0.263037 | 承接链路 / 专业人员复核触发方向 | 直接回答应倾向专业人员复核 |
| 2 | 0.350117 | 承接链路 / 对 AI 草稿的约束 | 补充“业务提醒而非医学结论”，但信息增益低于第一名 |
| 3 | 0.391767 | 合规边界 / 高风险场景 | 与当前问题无关 |

本问题 Top2 比 Top3 聚焦。

### 线索记录

问题：

> 用户刚在小红书发出第一条私信，要等加企微后再记录吗？

首次结果：

| 排名 | 距离 | 章节 | 人工判断 |
|---:|---:|---|---|
| 1 | 0.149487 | 线索记录原则 / 线索触发时机 | 明确要求首次私信立即记录 |
| 2 | 0.248537 | 承接链路 / 最小承接路径 | 原文只在链路末尾写“更新线索记录”，容易被理解为加企微后才记录 |
| 3 | 0.339174 | 承接链路 / 当前业务阶段 | 对“什么时候记录”没有直接帮助 |

这次检索暴露的不是单纯排序错误，而是已审核资料没有区分“首次建立记录”和“后续更新记录”。

资料修正为：

```text
用户评论或私信
-> 用户发出第一条私信时，执行人立即建立一级线索记录
-> 后续承接
-> 随承接进展持续更新同一条线索记录
```

随后执行 U5 同步：

```text
inserted_count = 0
updated_count = 1
revoked_count = 0
unchanged_count = 12
```

目标记录仍为 `id=5`，正式知识仍为 13 条，向量仍为 512 维。修正后的第二名距离为 `0.235306`，正文与第一名不再冲突，并成为完整流程补充。第三组最终也采用 Top2。

### 明显无关问题

问题：

> 今天深圳天气怎么样？

| 排名 | 距离 | 章节 | 人工判断 |
|---:|---:|---|---|
| 1 | 0.690686 | 承接链路 / 当前业务阶段 | 无关 |
| 2 | 0.715125 | 承接链路 / 专业人员复核触发方向 | 无关 |
| 3 | 0.730650 | 承接链路 / 对 AI 草稿的约束 | 无关 |

数据库完成了向量计算、排序和 Top3 返回，因此技术查询成功；三条都无法回答天气问题，因此业务召回失败。不能伪造“召回成功”的结论。

## 当前决策

### v0 暂定 Top2

三类业务问题都表现为：

```text
第一名：直接相关
第二名：有效补充
第三名：开始成为噪音
```

因此 probe 从最初用于观察的 Top3 调整为 `top_k=2`。这是当前 13 条知识和小样本问题集上的基线，不是通用最优值。

### 暂不实现距离阈值

天气问题说明 TopK 只能做相对排名，不能判断资料是否足够相关。余弦距离可以作为未来相关性门槛的输入，但当前只有四个问题：

- 业务第一名距离约为 0.149 至 0.263；
- 有辅助作用的结果约为 0.235 至 0.350；
- 天气问题约为 0.691 至 0.731。

这个样本不足以确定稳定阈值。U3 的业务冲突负例也证明，高相似度错误规则仍可能通过阈值，因此阈值不能代替资料审核。

当前保留原始 TopK 和距离，明确记录业务失败；扩大评估问题集后再设计资料不足和拒绝策略。

## 学习验收

用户最终复述的数据流是：

```text
问题经过相同 embedding 模型生成归一化查询向量
-> 从数据库过滤 approved 且 embedding 模型一致的知识
-> 计算问题向量和知识向量的余弦距离
-> 按距离升序排列并取 TopK 候选
-> 返回正文、来源、知识类型和距离
-> 人工判断候选与乙太业务是否相关
```

需要长期保留的校准：

- TopK 返回的是“候选项”，不是已经确认的“符合项”；
- SQLAlchemy 查询条件不能用 Python `and`，应由 `.where()` 组合 SQL 表达式；
- TopK 不是从 K 条中任选一条，所有候选都可能影响后续生成；
- 检索评估也会反向暴露资料准入、正文歧义和知识维护问题。

## 节奏与感受

- 实际投入约 2 至 3 小时；
- 能量为 7/10；
- 整体思路顺畅，没有持续性的技术卡点；
- 两次短暂校准集中在 SQLAlchemy 条件表达式和 TopK 候选集含义；
- Agent 曾在未解释测试模型、测试数据和验证目标前直接要求业务判断，造成一次协作卡顿；这不属于用户学习能力问题；
- 资料链路歧义属于 U6 成功发现并修复的知识质量问题，不属于学习卡点。

## 当前边界

U6 完成后，系统已经具备对已审核资料进行解析、向量化、可重复同步、top-k 检索和来源追溯的能力，但仍不具备：

- 将检索片段组装为 RAG Prompt；
- 把检索上下文交给 DeepSeek；
- 自动判断资料不足；
- 经评估确认的距离阈值；
- rerank、混合检索或近似向量索引；
- 无 RAG / 有 RAG 生成效果对比。

因此 U1 至 U6 完成的是 retrieval 前置闭环，不等于完整 RAG 生成链路。
