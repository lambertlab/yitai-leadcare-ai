# Stage2-U7 检索上下文组装与 Prompt 预览记录

## Unit 结论

- 日期：2026-07-27 至 2026-07-28
- 状态：完成
- 实际投入：约 3 小时
- 平均能量：8/10
- 检索基线：`top_k=2`
- embedding 模型：`BAAI/bge-small-zh-v1.5`
- 本 Unit 停止点：生成完整可读 messages，不调用 DeepSeek

本 Unit 在 U6 检索结果和现有固定 Prompt 之间增加了独立的上下文组装层：

```text
脱敏线索
-> U6 使用相同 embedding 模型查询 Top2
-> KnowledgeRetrievalResult
-> 组装带请求内编号和来源的 retrieved_context
-> 组装固定规则和资料使用规则
-> 组装 retrieved_context + lead_input
-> system/user 两条 messages
-> 人工阅读完整 Prompt
```

当前尚未把 messages 提交给 DeepSeek，也没有修改稳定的
`POST /lead-records/ai-draft` 接口。

## 本 Unit 产物

- `app/services/rag_context_service.py`
- `app/rag_context_service_probe.py`
- `tests/test_rag_context_service.py`
- 本文档

## messages 中三类信息的职责

### 固定规则

固定合规规则、输出结构和资料使用规则放在 `system` message。
它们在当前任务中必须持续生效，不能被动态检索资料或线索原文覆盖。

RAG 资料使用规则明确：

- 检索资料只作为当前线索整理任务的参考；
- 只使用与当前线索直接相关的内容；
- 不得为了使用资料而强行关联；
- 不得编造资料编号、来源或资料中没有的业务规则；
- 空检索时不得把模型自身知识冒充为检索依据；
- 检索资料不构成医疗诊断、治疗、用药或其他专业结论。

### 检索资料

动态 Top2 放在同一条 `user` message 的 `<retrieved_context>` 中。
每条资料使用本次请求内编号 `K1`、`K2` 区分。

### 线索输入

本次脱敏线索及其来源平台、来源说明放在 `<lead_input>` 中，
并位于 `user` message 最后。

“检索资料在前、线索输入在后”只是同一请求内的文本顺序，
不是先后发送两次请求。

## 检索上下文字段边界

第一版进入 Prompt 的字段：

| 字段 | 作用 |
|---|---|
| `K1`、`K2` | 本次请求内区分和后续引用候选 |
| `source_title` | 告诉模型和人工资料名称 |
| `section_path` | 告诉模型和人工原文章节位置 |
| `content` | 提供可参考的已审核知识正文 |

第一版不进入 Prompt 的字段：

| 字段 | 不注入原因 |
|---|---|
| `source_file` | 本地工程路径，不是模型回答所需业务信息 |
| `knowledge_type` | 当前标题和章节已经足够说明资料性质 |
| `chunk_index` | 用于资料维护和顺序管理，不是生成依据 |
| `cosine_distance` | 只用于后端排序和调试，不代表业务可信度 |

`K1`、`K2` 不是数据库主键，也不是知识的长期稳定编号；
它们只表示当前 Top2 中的第一条和第二条。

## 余弦距离停在哪里

U6 查询仍会计算余弦距离，并按距离升序选择 Top2。
`KnowledgeRetrievalResult` 中也仍然保留 `cosine_distance`，
因此 probe 可以把它打印在“检索调试信息”中供人工审核。

`build_retrieved_context()` 接收到完整结果对象后，只选择允许进入
Prompt 的字段，不把 `cosine_distance` 序列化到字符串中：

```text
余弦距离
-> 参与 PostgreSQL/pgvector 排序
-> 保留在后端 KnowledgeRetrievalResult
-> 可进入 probe 调试区
-> 不进入 retrieved_context
-> 不发送给 DeepSeek
```

原因是距离只描述当前 embedding 空间中的相对接近程度，
不能告诉模型某条资料在业务上一定正确，也不应被模型误解为置信度。

## 空检索表现

空列表不会伪造 `K1`：

```xml
<retrieved_context status="empty">
  本次没有检索到可用的已审核资料。
</retrieved_context>
```

空检索不等于固定 Prompt 失效。后续模型仍可以整理用户明确表达的事实，
但不能声称使用了检索资料，也不能凭模型自身知识补造业务依据。

正式的 `used_rag` 和引用返回结构留到 U9 决定。

## 四个函数的职责

### `build_retrieved_context()`

- 接收已经完成排序的 `list[KnowledgeRetrievalResult]`；
- 保持现有排名，不自行查询或重新排序；
- 生成 `K1`、`K2` 和允许进入 Prompt 的来源字段；
- 处理空检索；
- 不承担距离阈值或业务相关性判断。

### `build_rag_system_prompt()`

- 复用现有 `build_system_prompt()`；
- 追加稳定的 `RAG_CONTEXT_USAGE_RULES`；
- 避免复制固定 Prompt 形成多个维护来源。

### `build_rag_user_prompt()`

- 复用现有 `build_user_prompt()`；
- 先放 `<retrieved_context>`；
- 最后放 `<lead_input>`；
- 明确区分知识来源与线索来源。

### `build_rag_lead_ai_draft_messages()`

- 只组装 system/user 两条 messages；
- 不查询数据库；
- 不调用 DeepSeek；
- 不修改现有 AI 草稿接口。

## 为什么检索和 Prompt 组装分开

`knowledge_retrieval_service` 负责“找出候选资料”，
`rag_context_service` 负责“把候选资料整理成模型可读上下文”。

拆分后可以独立定位：

```text
候选资料错误
-> 检查 embedding、过滤、排序和知识质量

候选资料正确但 Prompt 错误
-> 检查字段选择、编号、标签和顺序

Prompt 正确但生成错误
-> U8 再检查模型调用和模型行为
```

probe 是实验编排入口，可以同时调用两个 service；
这不代表两个 service 的职责重新耦合。

## 字符串组装实践

第一版三引号字符串会把代码缩进和多余空行带入最终 Prompt。
最终改用：

- 字符串列表表示明确的每一行；
- `"\n".join(...)` 连接同一块中的行；
- `"\n\n".join(...)` 分隔顶层区域；
- `textwrap.indent()` 统一处理单行和多行正文缩进。

这类写法适合需要稳定、可测试文本格式的 Prompt 组装场景。

## 自动化测试

`tests/test_rag_context_service.py` 覆盖：

- 空检索状态和不伪造 `K1`；
- 非空检索保持 Top2 顺序；
- `K1`、`K2` 编号；
- 允许字段正确进入上下文；
- 内部字段不会泄露到 Prompt；
- 固定 Prompt 被复用；
- RAG 使用规则被追加；
- `retrieved_context` 位于 `lead_input` 之前；
- 完整 messages 恰好包含 system/user 两条。

U7 测试和原有 AI 草稿测试联合运行结果为：

```text
10 passed
```

完整项目测试结果：

```text
39 passed, 1 个已知 TestClient 弃用警告
```

该警告来自现有 FastAPI/Starlette 测试依赖，不是 U7 新增失败。

## 真实 probe 验收

脱敏线索：

> 我最近久坐后脖子酸，偶尔手麻，还有之前拍的 MRI 报告。
> 我刚从小红书私信过来，想进一步了解。

真实 Top2：

| 排名 | 距离 | 章节 |
|---:|---:|---|
| 1 | 0.217440 | 二、承接链路 / 专业人员复核触发方向 |
| 2 | 0.288741 | 一、合规边界 / 允许表达的方向 |

probe 分为两个可观察区域：

1. 检索调试区：显示排名、距离和来源，供人工验收；
2. 完整 messages：显示实际准备交给模型的 system/user 内容，不含距离。

用户亲自阅读并运行 probe 后确认：

- 固定规则、检索资料和线索输入的边界清楚；
- 没有不该出现、缺失或容易误解的内容；
- Top2 来源和正文能够支持当前脱敏线索整理；
- 余弦距离只完成检索排序任务，不需要进入模型上下文。

## 学习验收

用户最终复述的数据流是：

```text
脱敏线索作为检索问题
-> 从数据库查询 embedding 空间中相对接近的知识候选
-> 问题和 Top2 候选准备完成
-> 固定规则和资料使用规则组成 system message
-> 检索资料和线索输入组成 user message
-> 形成可供后续模型调用的完整 messages
```

需要长期保留的校准：

- Top2 是“理论上相关、仍需验收的候选”，不是业务正确性的证明；
- system message 优先承载当前任务必须遵守的稳定规则；
- user message 同时承载动态资料和动态线索，但两者必须显式分区；
- `cosine_distance` 仍存在于后端结果对象，只是不进入 Prompt；
- U7 完成的是 context assembly，不是 generation。

## 节奏与感受

- 实际投入约 3 小时；
- 平均能量为 8/10；
- 没有明显学习卡点，技术实现过程未出现持续性阻塞；
- 情绪整体平稳，没有明显激昂或低落；
- 用户亲手完成四个上下文组装核心函数；
- Agent 按跟踪表分工补充测试、可读 probe、格式整理和本文档；
- probe 分工曾产生一次短暂误会，用户重新核对跟踪表后确认没有越过既定分工。

## 当前边界

U7 完成后，系统可以把真实 Top2 检索结果转换为完整、可读、
字段边界清楚的 RAG messages，但仍不具备：

- 独立 RAG DeepSeek 调用；
- 判断模型是否使用、忽略或曲解检索资料；
- 正式引用返回结构；
- 后端引用真实性校验；
- 自动判断资料不足的距离阈值；
- 无 RAG / 有 RAG 效果对比；
- 将 RAG 路径接入现有 AI 草稿接口。

这些内容分别留给 U8 至 U10 验证。
