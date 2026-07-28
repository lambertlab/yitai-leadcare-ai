# Stage2-U8 独立 RAG 生成 Probe 记录

## Unit 结论

- 日期：2026-07-28
- 状态：完成
- 实际投入：约 1.5 小时
- 平均能量：8/10
- 生成模型：`deepseek-v4-flash`
- embedding 模型：`BAAI/bge-small-zh-v1.5`
- 检索基线：`top_k=2`

本 Unit 在 U7 已验收的 messages 后增加了一次独立 DeepSeek 调用：

```text
脱敏线索
-> 使用 BGE 生成查询向量
-> PostgreSQL/pgvector 返回 Top2
-> U7 组装 system/user messages
-> DeepSeek 生成原始 JSON 字符串
-> 保留原始输出和调用信息
-> Pydantic 解析为 LeadAiDraft
-> 人工判断业务结果和 RAG 增量价值
```

本次生成技术成功，草稿业务可接受，但当前样例尚不能证明
RAG 相对固定 Prompt 带来了额外价值。

## 本 Unit 产物

- `app/rag_lead_ai_draft_probe.py`
- 本文档

U8 没有修改：

- `POST /lead-records/ai-draft`；
- 现有固定 Prompt 生成路径；
- 数据库中的线索或知识记录；
- `LeadAiDraft` 返回结构。

## 为什么不能直接调用旧生成函数

现有 `generate_lead_ai_draft()` 内部会重新调用
`build_lead_ai_draft_messages()`，生成不含检索资料的旧 messages。

如果 U8 直接调用该函数：

```text
已经完成 Top2 检索
-> generate_lead_ai_draft() 重新组装固定 Prompt messages
-> Top2 没有进入请求
-> 调用了 DeepSeek，但不是 RAG
```

因此 U8 复用的是更底层的组件：

- `retrieve_knowledge_chunks()`；
- `build_rag_lead_ai_draft_messages()`；
- `get_deepseek_client()`；
- `parse_lead_ai_draft()`。

真实 API 调用放在独立 probe 中完成，不覆盖稳定接口。

## 为什么必须保留原始输出

`response.choices[0].message.content` 是 DeepSeek 返回的原始字符串。
probe 在调用 Pydantic 前先保存并打印它。

如果解析失败，原始输出可以帮助区分：

- 返回了 Markdown 代码块；
- JSON 语法错误；
- 字段缺失或类型错误；
- 出现了额外字段；
- `current_stage_suggestion` 不在允许范围；
- 模型返回了空内容或其他非预期文本。

只保留解析后的对象，会丢失生成问题的第一现场。

Pydantic 解析成功只证明结构、类型和当前业务阶段校验通过，
不能证明内容一定正确，也不能证明模型使用了检索资料。

## Probe 可观察区域

U8 probe 依次打印：

1. 实际 Top2 的排名、余弦距离、来源标题和章节路径；
2. 完整 system/user RAG messages；
3. DeepSeek 原始输出；
4. 实际模型名称和 token 用量；
5. Pydantic 解析后的 `LeadAiDraft`。

这种顺序保证生成或解析异常时，仍可分别检查 retrieval、
context assembly、generation 和 validation。

probe 不打印 API Key，不写数据库。

## 首次真实生成

脱敏线索：

> 我最近久坐后脖子酸，偶尔手麻，还有之前拍的 MRI 报告。
> 我刚从小红书私信过来，想进一步了解。

Top2：

| 排名 | 余弦距离 | 章节 |
|---:|---:|---|
| 1 | 0.217440 | 二、承接链路 / 专业人员复核触发方向 |
| 2 | 0.288741 | 一、合规边界 / 允许表达的方向 |

DeepSeek 原始输出：

```json
{
  "draft_symptom_keywords": ["脖子酸", "手麻"],
  "draft_context_keywords": ["久坐", "小红书私信", "MRI报告"],
  "draft_need_professional_follow_up": true,
  "draft_summary": "用户表示久坐后脖子酸，偶尔手麻，并持有MRI报告，从小红书私信过来想进一步了解情况。",
  "risk_notes": ["用户提到手麻、既往检查资料（MRI报告），建议转专业人员复核。"],
  "current_stage_suggestion": "小红书私信中"
}
```

实际调用信息：

```text
model = deepseek-v4-flash
prompt_tokens = 1050
completion_tokens = 359
total_tokens = 1409
cached_tokens = 1024
```

token 数据只记录本次调用事实。当前没有无 RAG 同样例数据，
因此 U8 不对成本和延迟差异下结论。

## 技术与业务验收

### 技术结果

- DeepSeek 调用成功；
- 返回内容非空；
- 原始输出是可解析 JSON；
- 六个字段齐全；
- `current_stage_suggestion` 属于允许值；
- Pydantic 解析成功；
- 进程退出码为 0；
- 没有发生数据库写入。

### 业务结果

用户人工确认：

- 六个字段均可接受；
- 没有曲解线索原文；
- 没有医疗诊断、治疗、用药或科室建议；
- 症状关键词和上下文关键词边界正确；
- `risk_notes` 保持为内部运营复核提醒；
- 当前阶段建议符合“小红书私信中”。

## 为什么尚未观察到 RAG 增量

### 固定 Prompt 已覆盖 K1

K1 说明手麻和 MRI 等资料更倾向专业人员复核。
固定 Prompt 中也已经明确：

```text
如果用户提到手麻、头晕、既往检查资料、报告，
draft_need_professional_follow_up 应优先为 true。
```

因此模型输出“建议转专业人员复核”与 K1 一致，
但无法判断它来自 K1 还是固定 Prompt。

### 线索原文已经足够明确

“脖子酸、手麻、MRI、小红书私信”已经直接提供了关键词、
摘要和当前阶段所需事实。

### 输出字段较窄

当前 `LeadAiDraft` 只包含关键词、摘要、是否专业复核、
风险提醒和阶段建议。

知识包中的首次私信建档时机、完整承接路径、公开内容表达限制等知识，
在这六个字段中没有直接输出位置，即使被检索到也未必能显现。

### 当前结论

```text
生成结果正确
!= 模型一定使用了检索资料
!= RAG 带来了增量价值
```

任务约束窄、固定 Prompt 稳定不是缺陷，也不应为了证明 RAG 有用
而故意削弱安全和业务规则。

RAG 更适合补充动态增长、经常变化、需要追溯来源且不适合全部
硬编码进固定 Prompt 的知识。它是否在乙太当前任务中产生真实收益，
需要 U9 的引用链路和 U10 的同样例对比继续验证。

## U8 能证明什么

U8 已证明：

- U6 retrieval、U7 context assembly 和 DeepSeek generation 可以串联；
- RAG messages 能被模型正常接受；
- 原始输出可以继续通过现有 Pydantic 校验；
- 独立实验路径不需要修改稳定 AI 草稿接口。

U8 不能证明：

- 模型内部因果上使用了 K1 或 K2；
- 输出中的某句话来自哪条知识；
- 模型没有借助预训练知识；
- RAG 比固定 Prompt 更好；
- 当前额外 token 和复杂度值得投入。

## 为什么 U8 不增加真实 API pytest

真实 DeepSeek 调用依赖：

- API Key；
- 网络；
- 账户额度；
- 模型版本；
- 非确定性输出。

把它放进常规 pytest 会造成测试不稳定和外部调用成本。
因此 U8 使用人工运行的独立 probe 做集成验证。

自动化测试继续覆盖可确定的 Prompt 组装和 Pydantic 解析，
真实模型行为由 probe 和后续评测记录观察。

U8 收尾验证：

```text
probe 模块只导入：通过，未触发 DeepSeek 调用
完整项目测试：39 passed，1 个已知 TestClient 弃用警告
```

该警告来自现有 FastAPI/Starlette 测试依赖，不是 U8 新增失败。

## 学习验收

用户能够解释：

- 直接调用旧 `generate_lead_ai_draft()` 为什么不构成 RAG；
- 为什么必须在 Pydantic 解析前保留原始输出；
- U8 没有输出与 K1/K2 的正式映射，所以不能证明引用来源；
- 正确生成与 RAG 增量价值不是一回事；
- 当前未观察到增量，主要来自固定规则重叠、输入事实明确和任务范围较窄。

## 节奏与感受

- 实际投入约 1.5 小时；
- 平均能量为 8/10，与同一天的 U7 一致；
- 没有明显学习卡点；
- 没有特殊的激昂、低落或其他情绪波动；
- 用户亲手完成独立 RAG 调用 probe 第一版，并亲自运行和审核输出；
- Agent 负责检查调用边界、整理非功能格式、记录结论和执行回归测试。

## 当前边界

U8 完成后，项目已经具备独立的 RAG 生成实验路径，但仍不具备：

- 结构化知识引用字段；
- 后端引用真实性校验；
- 对输出观点与引用正文的一致性检查；
- 无 RAG / 有 RAG 的同样例对比；
- 经评估确认的距离阈值或拒绝策略；
- 将 RAG 接入现有 AI 草稿接口的产品决策。

这些内容留给 U9 和 U10。
