# Stage2-U5 知识片段向量化与可重复入库记录

学习日期：2026-07-21 至 2026-07-24

投入时长：至少 10 小时

能量：平均 7/10

学习范围：把 U4 产出的已审核知识 chunk 转成 512 维 embedding，与正文和来源元数据一起保存到 PostgreSQL，并建立可重复同步、更新、撤销和回滚规则

关联文档：

- [Stage2-U3 embedding 最小探针与模型选型记录](Stage2-U3-embedding最小探针与模型选型记录.md)
- [Stage2-U4 知识资料语义切片与元数据记录](Stage2-U4-知识资料语义切片与元数据记录.md)
- [RAG v0 已审核知识资料包](RAG-v0已审核知识资料包.md)

## 本次完成了什么

U5 建立了以下正式入库链路：

```text
已审核 Markdown
-> 解析为 KnowledgeChunkData
-> 校验 source_file + section_path 身份不重复
-> 查询同来源数据库记录
-> 比较新增、更新、撤销和未变化
-> 只为新增或需要重算的正文批量生成 embedding
-> 写入或更新 knowledge_chunks
-> commit；任一步失败则 rollback
-> 返回四类同步统计
```

本次产物包括：

- [knowledge_chunk.py](../app/models/knowledge_chunk.py)：`knowledge_chunks` SQLAlchemy ORM 模型。
- [knowledge_import_service.py](../app/services/knowledge_import_service.py)：已审核知识的向量化和可重复同步逻辑。
- [test_knowledge_import_service.py](../tests/test_knowledge_import_service.py)：单一临时文件驱动的完整同步生命周期测试。
- [init_db.py](../app/db/init_db.py)：加载 ORM 模型并通过 `Base.metadata.create_all()` 创建缺失表。
- [README](../README.md)：本地 PostgreSQL 连接与知识表查询速查。

正式资料已经入库为 13 条 `approved` 记录，每条记录保存正文、来源、章节路径、知识类型、正文指纹、embedding 模型和 512 维向量。

U5 仍然没有执行 top-k 检索，没有把知识片段交给 DeepSeek，也没有修改当前固定 Prompt 或 AI 草稿接口。

## `knowledge_chunks` 保存什么

| 字段 | 作用 |
| --- | --- |
| `id` | 数据库主键，用于标识一条真实持久化记录 |
| `source_file` | 已审核资料的项目相对路径 |
| `source_title` | 资料一级标题 |
| `section_path` | 二级、三级标题组成的 PostgreSQL `text[]` |
| `knowledge_type` | 合规边界、承接链路或线索记录原则 |
| `chunk_index` | 当前资料中的原文顺序 |
| `content` | 可返回、可追溯的知识正文 |
| `content_hash` | 规范化正文的 SHA-256 指纹 |
| `approval_status` | 当前是否允许进入正式检索候选 |
| `embedding` | BGE small 生成的 512 维 `vector` |
| `embedding_model` | 生成当前向量的模型名称 |
| `created_at` | 记录首次创建时间 |
| `updated_at` | 记录最后更新时间 |

向量不能代替原文和元数据：

- `embedding` 用于后续向量距离运算。
- `content` 用于返回真正的知识片段。
- 来源和章节用于追溯。
- hash、模型、状态和时间用于维护。

余弦相似度和余弦距离没有保存在表中，因为它们是某个查询向量与某个文档向量在一次检索中的计算结果，不是文档自身固定属性。

## 逻辑身份为什么是 `source_file + section_path`

当前使用数据库唯一约束：

```text
(source_file, section_path)
```

含义是：同一份资料中的同一个章节位置，对应同一条当前知识记录。

`content_hash` 不能作为唯一身份，因为正文更新后 hash 本来就应该改变；如果把它当身份，同一章节改一句话会被误认为一条全新的知识。

`chunk_index` 也不能作为身份，因为在前面插入或删除一个 chunk 后，后续所有序号都可能移动。

同步代码使用完全相同的 tuple key：

```python
(source_file, tuple(section_path))
```

这样代码中的匹配规则与数据库唯一约束表达同一件事，也避免了手工拼接字符串可能造成的歧义。

## 一次同步如何分类

比较新解析结果和数据库当前记录后，每条知识只进入以下一种主要结果：

| 情况 | 处理 | 是否生成 embedding |
| --- | --- | --- |
| 只在新资料中存在 | 新增记录 | 是 |
| 身份相同，正文 hash 改变 | 更新正文、hash、向量及当前元数据 | 是 |
| 身份相同，embedding 模型改变 | 用新模型重算并更新 | 是 |
| 只修改标题、知识类型、顺序或审核状态 | 更新元数据 | 否 |
| 资料中消失，数据库当前为 `approved` | 标记为 `revoked` | 否 |
| 已经 `revoked` 且仍未重新出现 | 记为未变化 | 否 |
| `revoked` 记录重新出现，正文和模型未变 | 恢复为 `approved` | 否 |
| 所有字段都一致 | 记为未变化 | 否 |

新增 chunk 没有旧向量，因此必须生成 embedding。

撤销时保留原 embedding。撤销表达的是「当前不再允许进入正式检索」，不是要求抹掉历史记录。后续如果同一章节恢复审核且正文未变，可以直接恢复状态；如果正文或模型同时改变，则重新生成 embedding。

## 为什么批量调用 `encode()`

同步代码先收集本轮真正需要生成向量的正文，再一次传给：

```python
embedding_model.encode(
    content_list,
    normalize_embeddings=True,
)
```

模型按照输入列表顺序返回向量矩阵：

```text
content_list[0] <-> embeddings[0]
content_list[1] <-> embeddings[1]
...
```

因此代码可以通过共同下标、`enumerate()` 或 `zip(..., strict=True)` 找回每个向量对应的 chunk。

批量调用减少重复模型调度，也便于检查输入数量与返回向量数量是否一致。当前 BGE small 返回的每一行都是一个 512 维单位向量。

## SQLAlchemy 更新为什么不能重新构造对象

第一次更新实现曾重新创建：

```python
KnowledgeChunk(...)
```

然后把它加入 Session。这个对象是一个新的 transient 实例，没有已经持久化记录的主键身份。`Session.add()` 会把它转成待新增对象，并在 commit 时生成 `INSERT`。

数据库中已经存在相同的 `(source_file, section_path)`，因此触发唯一约束并 rollback。

正确方式是使用当前 Session 查询得到的 `db_chunk`：

```text
查询得到的 db_chunk
-> 已处于 persistent 状态
-> 修改属性
-> Session 检测到 dirty
-> commit 时生成 UPDATE
```

决定性区别是 ORM 对象是否代表 Session 已知的持久化身份，尤其是是否带有数据库主键映射；`created_at` 和 `updated_at` 是时间字段，不是决定 INSERT 或 UPDATE 的身份依据。

## `Base`、模型注册和建表链路

仅创建 `knowledge_chunk.py` 不会自动让 `create_all()` 知道该表。

实际链路是：

```text
python -m app.db.init_db
-> 加载 app.core.database 中的 Base 和 engine
-> 导入 app.models
-> app.models.__init__ 导入 KnowledgeChunk
-> class KnowledgeChunk(Base) 执行声明式映射
-> 表结构注册到 Base.metadata
-> Base.metadata.create_all(engine)
-> PostgreSQL 创建尚不存在的 knowledge_chunks
```

`__all__` 只声明包对外公开哪些名称，不负责 ORM 注册。真正触发注册的是导入模型模块并执行类定义。

`create_all()` 适合创建缺失表，不会把既有表自动迁移成新的结构；后续真实出现表结构演进需求时，需要再引入明确的 migration 方案。

## 事务和失败边界

同步函数把整个作业视为一个事务：

```text
解析、查询、比较、向量生成、写入
-> 全部成功：commit
-> 任一步失败：rollback 后继续抛出异常
```

rollback 后重新 `raise` 很重要。如果只 rollback 但吞掉异常，调用方仍可能收到看起来正常的统计结果，误以为同步成功。

事务保证的是：同一批知识不会只成功一半。如果某条向量维度错误、唯一约束冲突或数据库写入失败，本批次不应留下部分新增、部分未更新的中间状态。

## 生命周期测试为什么只使用一份临时文件

`source_file` 是逻辑身份的一部分。如果为 v1、v2、v3 使用不同文件名，系统会把它们视为三份资料，而不是同一份资料的三个版本。

最终测试使用 pytest 的 `tmp_path` 创建一份临时 Markdown，并在同一个测试中依次改写：

```text
v1：A、B、C
-> 新增 3

v2：修改 A，保留 B、C，新增 D
-> 新增 1、更新 1、未变化 2

v3：移除 D
-> 撤销 1、未变化 3

再次同步 v3
-> 未变化 4

恢复 v2
-> 恢复 D，更新 1、未变化 3
```

测试使用确定性的假 embedding 模型生成 512 维单位向量。U5 测试关注同步与持久化，不需要重复下载或评估真实 BGE；正式资料验证仍使用真实 `BAAI/bge-small-zh-v1.5`。

测试还检查：

- 正文更新后数据库 `id` 不变。
- 正文指纹发生变化。
- 新增 section 产生新记录。
- 撤销不执行 DELETE，总记录数保持不变。
- 撤销时 embedding 不变。
- 恢复审核时复用未变化的 embedding。
- 只有新增或正文变化的 chunk 进入非空 embedding 批次。
- `finally` 清理测试来源，数据库没有临时记录残留。

## 正式资料的实际验证结果

正式来源：

```text
docs/RAG-v0已审核知识资料包.md
```

第一次收尾对比发现：

```text
解析结果：13
数据库记录：13
身份完全一致：是
正文 hash 一致：7/13
```

这说明此前用于更新实验的 6 处正文变化尚未成功落库。使用真实 BGE small 执行同步后：

```text
第一次：
inserted_count = 0
updated_count = 6
revoked_count = 0
unchanged_count = 7

第二次：
inserted_count = 0
updated_count = 0
revoked_count = 0
unchanged_count = 13
```

第一次同步前后的数据库 `id` 全部不变，证明执行的是原记录更新。第二次同步证明了幂等性：相同来源、正文、模型和状态不会重复插入、无效更新或重复生成正式向量。

最终数据库核验：

```text
正式知识记录：13
approved：13
唯一逻辑身份：13
正文 hash 匹配：13/13
embedding 模型：BAAI/bge-small-zh-v1.5
向量维度：全部 512
lead_records：仍为 1
```

测试结果：

```text
U5 生命周期测试：1 passed
项目全量回归：30 passed
测试来源残留：0
git diff --check：通过
```

两个 warning 分别是现有 Starlette TestClient 弃用提醒和 Agent 沙箱不能写入 `.pytest_cache`，不是 U5 功能失败。

## 我对 U5 的理解

我已经能够说明：

- 已审核资料先解析成 chunk，再按逻辑身份与数据库记录比较。
- 正文或 embedding 模型变化时需要重新生成向量。
- 只修改 `chunk_index`、`approval_status` 等元数据时不需要重新生成向量。
- 新增对象会走 `INSERT`；修改 Session 查询得到的持久化对象会走 `UPDATE`。
- 第二次同步得到 13 条未变化，说明同一状态重复执行不会制造重复记录或无效更新。

需要继续复习的一点是：不能只把「第二次资料没有变化」当作结论，还要说出它验证了同步链路的幂等性。

## 本次节奏与情绪复盘

U5 从 2026-07-21 晚持续到 2026-07-24 晚，总投入至少 10 小时，平均能量约 7/10。

主要时间用于：

- 设计知识表字段、唯一身份、审核撤销和更新规则。
- 理解 SQLAlchemy 模型注册、Session、persistent 与 transient 对象。
- 实现新旧 chunk 分类、批量 embedding、事务提交和回滚。
- 反复检查新增、更新、撤销、未变化和恢复审核场景。
- 边写边补 Python 类型、tuple、dict、`zip()` 和 pytest 等不熟悉写法。

主观感受是总体效率不高，一个 Unit 拉得较长，带来了一定负面情绪。但这次任务已经进入与熟悉的 Java 后端不同的 Python、SQLAlchemy、pgvector 和 embedding 组合领域，边学、边查、边写本来就会增加耗时。

更准确的结果不是「花了很久还只完成一个 Unit」，而是已经亲手完成了一条带业务状态、向量生成、数据库事务、幂等更新和自动化测试的知识同步链路。U3 至 U5 都包含新概念和真实失败样例，应安排回看，而不是用一次记住所有细节作为完成标准。

## U5 收尾状态

- `knowledge_chunks` 表、ORM 注册和 pgvector 512 维列已经完成。
- 已审核资料的正式入库、内容更新、审核撤销和恢复规则已经完成。
- 正式资料13条记录与当前原文完全一致。
- 生命周期测试和全量回归通过。
- 当前尚未具备输入问题并返回 top-k 片段的能力。
- 下一步是 Stage2-U6：top-k 语义检索与来源追溯。

## 我的复习自检

复习时，我应该能够回答：

1. 为什么知识表不能只保存 embedding？
2. 为什么逻辑身份使用 `source_file + section_path`，而不是 `content_hash` 或 `chunk_index`？
3. 哪些变化需要重新生成 embedding，哪些不需要？
4. 新增 chunk、撤销 chunk 和恢复审核分别怎样处理 embedding？
5. 为什么重新构造 `KnowledgeChunk(...)` 会触发 `INSERT`，而修改 `db_chunk` 会触发 `UPDATE`？
6. `Base.metadata`、模型导入和 `create_all()` 是怎样连接起来的？
7. 为什么同步失败时要 rollback 后继续抛出异常？
8. 为什么 v1、v2、v3 使用不同 `source_file` 无法测试同一资料更新？
9. 第二次同步得到13条未变化验证了什么？
10. U5 完成为什么仍然不等于已经完成 RAG 检索或生成？
