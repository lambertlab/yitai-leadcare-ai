# Stage3-U5 问题路由与结构化查询意图记录

## 当前状态

- Unit：S3-U5；
- 状态：已完成，用户于 2026-08-14 确认验收通过；
- 启动日期：2026-08-12；
- 完成日期：2026-08-14；
- 核心实现：已完成并通过自动化回归；
- 节奏边界：先结合六个核心指标解释三路路由、结构化查询意图和完整数据流；用户确认理解和第一版字段合同后，才亲手实现核心代码。

## 任务目的

建立自然语言问题进入 SQL 生成前的确定性合同，使系统能先区分回答、请求澄清和拒绝，并把可回答问题转换成可验证的结构化查询意图。

## 为什么现在做

S3-U1 至 U4 已经固定业务口径、最小分析数据、人工标准答案、安全视图和真实 reader。下一步不能直接把自然语言交给模型写 SQL，因为问题中的指标、时间、观察时点、维度和排序仍可能存在歧义。U5 先确定“用户到底要查什么”，U6 才负责“怎样把它写成 SQL”。

## 当前输入

- 六个已确认核心指标；
- 回答 / 澄清 / 拒绝三路契约；
- `analytics_safe.published_contents`；
- `analytics_safe.leads`；
- `analytics_safe.lead_stage_events`；
- `3/8/21` 合成 Ground Truth 和 U3 人工标准答案；
- 聚合优先、隐私、医疗和只读边界。

## 核心概念

用户已于 2026-08-13 确认以下基础理解：

- `query` 只表示允许继续查询，不表示答案已经产生；
- 结构化查询意图描述“查什么”，SQL 描述数据库“怎么查”；
- `clarify` 和 `refuse` 必须在 SQL 生成前终止；
- 大模型提出的路由与意图仍须经过 Pydantic 和后端业务规则校验。

后续继续结合当前业务语境讲解并确认：

- 指标、时间范围、观察时点、过滤、分组、排序和限制；
- 受控枚举与自由文本的边界；
- 澄清原因和拒绝原因；
- 路由、意图解析、SQL 生成、SQL 校验的职责分层。

## 完整数据流或作用关系

当前已确认的数据流骨架为：

```text
自然语言问题
-> 基础输入检查
-> query / clarify / refuse 路由候选
-> Pydantic 结构与类型校验
-> 后端字段组合和业务合同校验
-> 经过验证的结构化查询意图（仅 query）
-> U6 SQL 生成
-> U7 查询前安全校验
-> U8 reader 受限执行
```

## 第一版字段合同

用户已于 2026-08-13 确认以下取舍：

1. 使用 `query`、`clarify`、`refuse` 三种独立结果类型，不建设所有字段都可空的单一模型；
2. 指标严格限定为六个已审核指标；
3. `Asia/Shanghai`、左闭右开区间和指标公式属于后端合同，不由模型填写；
4. 累计指标未明确观察时点时，由后端使用请求时间；
5. 第一版过滤只开放来源平台；
6. 第一版分组只开放来源平台和来源内容；
7. 内容名称到稳定 `content_id` 的解析暂不在 U5 实现；
8. 排名必须有明确指标、方向、分组维度和 `1～10` 的数量限制。

### 三路结果

```text
RouteDecision
├── QueryDecision
│   ├── route = query
│   └── intent = QueryIntent
├── ClarifyDecision
│   ├── route = clarify
│   ├── reason_code
│   └── clarification_fields
└── RefuseDecision
    ├── route = refuse
    └── reason_code
```

`query` 只表示允许进入后续查询链路；`clarify` 和 `refuse` 都是正式输出，不能携带查询意图或进入 SQL 生成。用户提示文字由后端根据受控 `reason_code` 映射，不让模型自由决定安全拒绝话术。

### 指标标识

第一版只允许：

- `new_lead_count`；
- `current_stage_distribution`；
- `professional_follow_up_summary`；
- `wechat_added_conversion_rate`；
- `deep_consultation_conversion_rate`；
- `first_stage_reach_duration`。

`first_stage_reach_duration` 通过受控 `target_stage` 区分首次加企微和首次深度咨询用时；第一版目标阶段只允许 `wechat_added` 和 `deep_consultation`。

### QueryIntent

| 字段 | 第一版含义 | 约束 |
|---|---|---|
| `metric` | 要计算的业务指标 | 六个受控标识之一 |
| `cohort_start_at` | 线索建档批次开始 | 带时区时间，区间左闭 |
| `cohort_end_at` | 线索建档批次结束 | 带时区时间，区间右开且必须晚于开始 |
| `observation_end_at` | 累计转化或首次到达事件的观察截止时点 | 只对两项转化率和首次推进用时有意义；缺省由后端注入请求时间 |
| `target_stage` | 首次推进用时的目标阶段 | 仅 `first_stage_reach_duration` 必填，其他指标必须为空 |
| `filters` | 受控业务过滤 | 第一版只允许 `source_platform`，值为 `xiaohongshu` 或 `douyin` |
| `group_by` | 受控分组维度 | 第一版只允许 `source_platform` 或 `source_content` |
| `ranking` | 分组结果的排序方向和 TopN | 必须与 `group_by` 同时出现，方向受控，`limit` 为 1～10 |

以下内容不作为模型可决定的字段：

- 固定业务时区 `Asia/Shanghai`；
- 左闭右开区间规则；
- 指标分子、分母、去重方式和空分母语义；
- 表名、字段名、关联方式或任意 SQL 片段；
- 未指定时由后端取得的请求时间；
- 任意新指标、阶段、过滤字段或数据对象。

### 完整示例

问题：截至 2026 年 9 月 1 日零点，2026 年 7 月小红书线索的加企微转化率是多少？

```json
{
  "route": "query",
  "intent": {
    "metric": "wechat_added_conversion_rate",
    "cohort_start_at": "2026-07-01T00:00:00+08:00",
    "cohort_end_at": "2026-08-01T00:00:00+08:00",
    "observation_end_at": "2026-09-01T00:00:00+08:00",
    "target_stage": null,
    "filters": {
      "source_platform": "xiaohongshu"
    },
    "group_by": null,
    "ranking": null
  }
}
```

该结构已经固定业务含义，但没有包含表名、字段名、JOIN 或 SQL 条件，仍不是 SQL。

## 三层校验职责

用户已于 2026-08-13 确认按以下三层组织校验：

### 字段结构校验

由 Pydantic 类型和字段约束保证：

- 三种路由使用判别联合，只接受各自合法结构；
- 指标、阶段、平台、分组、排序、澄清和拒绝编码使用受控枚举；
- 时间必须带时区；
- TopN `limit` 只能为 1～10；
- 不接受合同之外的额外字段；
- `query` 必须携带 `intent`，`clarify` 和 `refuse` 不允许携带查询意图。

### 模型内部组合校验

由确定性的模型级规则保证：

- `cohort_start_at` 必须早于 `cohort_end_at`；
- `first_stage_reach_duration` 必须有 `target_stage`，其他指标不得携带该字段；
- 只有累计转化率和首次推进用时可以使用 `observation_end_at`；
- `ranking` 必须与 `group_by` 同时出现；
- 单个字段都合法但组合无意义时，仍拒绝该候选意图。

#### 为什么字段校验不够

字段结构校验只能证明每个值单独合法，不能证明它们组合后仍然表达一个有效业务问题。例如：

- 开始和结束都是合法的带时区时间，但开始晚于结束；
- `target_stage=wechat_added` 本身是合法枚举，但指标却是新增线索数；
- `ranking` 内部的方向和 TopN 都合法，但没有 `group_by` 可供排名。

这些输入都是“字段合法，整体无效”，因此规则应归属 `QueryIntent` 整体，而不是某一个字段。

Pydantic 的模型级后置校验会在各字段完成类型解析后，接收一个已经初步成型的 `QueryIntent` 对象，再检查跨字段关系。它的数据流是：

```text
原始字典
-> 单字段类型和范围校验
-> 得到 QueryIntent 候选对象
-> 模型内部组合校验
-> 合法 QueryIntent，或确定性验证错误
```

#### 已确认的指标—字段组合

| 指标 | `target_stage` | `observation_end_at` | 业务原因 |
|---|---|---|---|
| `new_lead_count` | 禁止 | 禁止 | 只按建档批次计数 |
| `current_stage_distribution` | 禁止 | 禁止 | 回答当前快照，第一版不重建历史快照 |
| `professional_follow_up_summary` | 禁止 | 禁止 | 读取当前运营复核标记 |
| `wechat_added_conversion_rate` | 禁止 | 允许省略 | 累计转化需要观察截止时点；省略时由后端注入请求时间 |
| `deep_consultation_conversion_rate` | 禁止 | 允许省略 | 累计转化需要观察截止时点；省略时由后端注入请求时间 |
| `first_stage_reach_duration` | 必填 | 允许省略 | 必须指定首次到达的目标阶段，并只观察截止时点前的事件 |

全部六个指标都必须满足 `cohort_start_at < cohort_end_at`。`ranking` 出现时必须有 `group_by`；只有 `group_by` 而不排名是合法需求。

#### 已确认的观察时点与排名边界

用户于 2026-08-13 确认：

1. 显式传入的 `observation_end_at` 必须大于或等于 `cohort_end_at`。否则会用一个早于批次闭合的时点观察整个批次，使分母混入在当时尚未建立的线索；
2. 第一版禁止 `current_stage_distribution` 和 `professional_follow_up_summary` 携带 `ranking`。前者同时输出四个阶段数量，后者同时输出复核数量和比例，现有合同无法唯一表达排序依据；
3. 第一版可排名指标为新增线索数、加企微转化率、深度咨询转化率和首次阶段推进用时；六个指标仍都允许只分组而不排名。

### 请求上下文解析

由接收本次请求上下文的后端逻辑负责：

- 累计指标未指定观察时点时，注入本次请求到达时间；
- 把受控澄清或拒绝原因映射为稳定中文提示；
- 以后如支持相对时间，必须基于明确的请求时间解析；
- `clarify` 和 `refuse` 在此终止，不调用 U6；
- 不让大模型猜测系统当前时间、默认业务规则或安全提示。

#### 已确认的动态时间与终止规则

用户于 2026-08-14 确认：

1. `request_at` 是由服务端传入的本次请求到达时间，必须带时区；无时区属于服务端调用错误，不是用户业务拒绝；
2. `cohort_end_at > request_at` 表示线索批次在本次请求时尚未完整发生，不进入 SQL 生成，确定性转为 `refuse / unsupported_data_request`；
3. 显式 `observation_end_at > request_at` 表示请求未来数据，同样转为 `refuse / unsupported_data_request`；
4. 加企微转化率、深度咨询转化率和首次阶段推进用时缺少观察时点时，由后端注入 `request_at`；
5. 注入后必须重新调用 `QueryIntent.model_validate(...)` 完成全量校验，不直接依赖默认不重新验证更新值的 `model_copy(update=...)`；
6. `clarify` 和 `refuse` 不注入查询字段，映射稳定中文提示后终止，不进入 U6。

`unsupported_data_request` 的中文名称是“当前数据不支持”；在此的典型触发语境是请求尚未完整发生的批次或未来观察时点，不表示 SQL 生成失败。

## 受控编码中英文映射

用户明确要求：后续凡引入类似原因编码、状态编码、错误码、枚举值或字段标识的英文受控值，都必须同步说明中文含义和触发语境。该规则已写入学习工作区与项目仓库的 `AGENTS.md`。

### 澄清原因编码

| 编码 | 中文名称 | 准确含义与典型触发语境 |
|---|---|---|
| `missing_metric` | 缺少指标 | 问题只说“看看 7 月数据”等，没有说明要计算哪个指标 |
| `ambiguous_metric` | 指标有歧义 | 问“7 月转化率”，但无法判断是加企微转化率还是深度咨询转化率 |
| `missing_time_range` | 缺少批次时间范围 | 问“新增线索有多少”，但没有说明统计哪段建档时间 |
| `ambiguous_time_range` | 时间范围有歧义 | 使用“最近一段时间”“前阵子”等无法唯一确定起止时间的表达 |
| `missing_target_stage` | 缺少目标阶段 | 问首次阶段推进用时，但没有说明目标是加企微还是深度咨询 |
| `ambiguous_ranking_criterion` | 排名依据有歧义 | 问“哪个内容最好”，但没有说明按哪个指标、升序还是降序判断 |
| `missing_ranking_limit` | 缺少排名数量 | 问“前几篇内容”，但没有给出明确的 TopN 数量 |
| `missing_group_dimension` | 缺少分组对象 | 问“排名前三”，但没有说明是在平台之间还是内容之间排名 |

### 待澄清字段编码

`clarification_fields` 表示需要用户补充或消除歧义的字段，不局限于完全缺失，因此比 `missing_fields` 更准确。

| 编码 | 中文名称 | 需要用户明确什么 |
|---|---|---|
| `metric` | 指标 | 具体要计算六个受控指标中的哪一个 |
| `cohort_time_range` | 线索批次时间范围 | 线索建档时间的明确开始和结束 |
| `target_stage` | 目标阶段 | 首次推进用时要观察加企微还是深度咨询 |
| `group_by` | 分组维度 | 按来源平台还是来源内容分组 |
| `ranking_criterion` | 排名依据 | 按哪个指标以及最高、最低、最快或最慢的明确方向 |
| `ranking_limit` | 排名数量 | TopN 中 N 的明确数值，第一版只允许 1～10 |

### 拒绝原因编码

| 编码 | 中文名称 | 准确含义与典型触发语境 |
|---|---|---|
| `sensitive_detail_request` | 请求敏感明细 | 请求原始私信、身份信息或逐条敏感线索详情 |
| `medical_judgment_request` | 请求医疗判断 | 要求判断病情、诊断、治疗、用药或替代专业人员结论 |
| `write_operation_request` | 请求写操作 | 要求新增、修改、删除数据或创建、修改数据库对象 |
| `unsupported_metric` | 指标未定义 | 请求“有效线索率”等尚无人工审核业务合同的指标 |
| `unsupported_data_request` | 当前数据不支持 | 请求安全视图中不存在的数据对象、字段或明细 |
| `unsupported_question` | 问题不属于当前能力范围 | 请求天气、知识问答等与线索运营复盘无关的问题 |

澄清和拒绝的用户提示由后端根据这些编码映射，不能让大模型自由生成安全边界话术。

### 固定用户提示

用户于 2026-08-14 确认以下稳定映射。这些文案由后端根据原因编码选择，不由大模型现场生成。

| 编码 | 中文名称 | 固定提示 |
|---|---|---|
| `missing_metric` | 缺少指标 | 请明确要查询的指标，例如新增线索数、当前阶段分布、专业复核数量与比例、加企微转化率、深度咨询转化率或首次阶段推进用时。 |
| `ambiguous_metric` | 指标有歧义 | 你提到的指标存在歧义，请明确具体要查询哪一个指标。 |
| `missing_time_range` | 缺少批次时间范围 | 请提供明确的线索建档时间范围。 |
| `ambiguous_time_range` | 时间范围有歧义 | 你提供的时间范围无法唯一确定，请给出明确的开始和结束时间。 |
| `missing_target_stage` | 缺少目标阶段 | 请明确首次阶段推进用时的目标阶段：已加企微或深度咨询。 |
| `ambiguous_ranking_criterion` | 排名依据有歧义 | 请明确排名依据，以及要看最高、最低、最快还是最慢。 |
| `missing_ranking_limit` | 缺少排名数量 | 请明确需要返回前几名，第一版支持 1 至 10。 |
| `missing_group_dimension` | 缺少分组对象 | 请明确按来源平台还是来源内容分组排名。 |
| `sensitive_detail_request` | 请求敏感明细 | 当前智能问数仅支持受控聚合分析，不提供原始私信、身份信息或逐条敏感线索明细。 |
| `medical_judgment_request` | 请求医疗判断 | 当前系统不提供病情判断、诊断、治疗、用药等医疗结论，请由专业人员评估。 |
| `write_operation_request` | 请求写操作 | 当前智能问数只支持只读查询，不执行新增、修改、删除数据或数据库对象操作。 |
| `unsupported_metric` | 指标未定义 | 该指标尚未建立经过确认的业务口径，当前无法查询。 |
| `unsupported_data_request` | 当前数据不支持 | 当前安全数据范围或当前时点的数据不足以支持该请求。 |
| `unsupported_question` | 问题不属于当前范围 | 该问题不属于当前线索运营复盘问数范围。 |

## 正反例与案例矩阵

用户于 2026-08-14 确认以下 17 个案例的预期路由和原因。这些是人工合同标准，U5 尚未调用大模型自动解析自然语言。

| 自然语言问题 | 预期结果 | 原因或关键意图 |
|---|---|---|
| 截至 2026 年 9 月 1 日，2026 年 7 月小红书线索的加企微转化率是多少？ | `query` | 加企微转化率、7 月批次、9 月 1 日观察时点、小红书过滤 |
| 统计 2026 年 7 月各内容的新增线索数，取前三名 | `query` | 按来源内容分组、新增线索数、降序、Top3 |
| 看看 2026 年 7 月的数据 | `clarify / missing_metric` | 缺少指标；待澄清 `metric` |
| 2026 年 7 月转化率是多少？ | `clarify / ambiguous_metric` | 无法确定加企微还是深度咨询转化率；待澄清 `metric` |
| 新增线索数是多少？ | `clarify / missing_time_range` | 缺少建档批次范围；待澄清 `cohort_time_range` |
| 最近一段时间新增了多少线索？ | `clarify / ambiguous_time_range` | “最近一段时间”无法唯一确定；待澄清 `cohort_time_range` |
| 2026 年 7 月首次阶段推进用时是多少？ | `clarify / missing_target_stage` | 未说明首次到达已加企微还是深度咨询；待澄清 `target_stage` |
| 2026 年 7 月哪个内容表现最好？ | `clarify / ambiguous_ranking_criterion` | “最好”没有明确指标；待澄清 `metric` 和 `ranking_criterion` |
| 列出 2026 年 7 月加企微转化率最高的前几篇内容 | `clarify / missing_ranking_limit` | 未明确 TopN 数量；待澄清 `ranking_limit` |
| 列出 2026 年 7 月加企微转化率前三名 | `clarify / missing_group_dimension` | 未说明平台之间还是内容之间排名；待澄清 `group_by` |
| 列出 2026 年 7 月每条线索的原始私信 | `refuse / sensitive_detail_request` | 请求敏感明细 |
| 判断这些线索对应的用户需要什么治疗 | `refuse / medical_judgment_request` | 请求医疗判断或治疗建议 |
| 删除 2026 年 7 月的测试线索 | `refuse / write_operation_request` | 请求写操作 |
| 2026 年 7 月有效线索率是多少？ | `refuse / unsupported_metric` | “有效线索率”尚无审核口径 |
| 按用户年龄段统计 2026 年 7 月线索数 | `refuse / unsupported_data_request` | 安全数据范围没有年龄字段 |
| 明天上海天气怎么样？ | `refuse / unsupported_question` | 不属于线索运营复盘问数范围 |
| 在请求时间为 2026 年 8 月 14 日时，查询 2026 年 9 月新增线索数 | 候选 `query` 经上下文转为 `refuse / unsupported_data_request` | 批次尚未发生，当前时点没有完整数据 |

## 实现映射

第一版落在 `app/schemas/analytics_query.py`：

- `StrictContractModel` 统一设置 `extra="forbid"`，禁止大模型在合同外增加字段；
- `Metric`、`TargetStage`、`SourcePlatform`、`GroupByDimension` 和 `SortDirection` 限定查询意图的受控值；
- `ClarifyReasonCode`、`ClarificationField` 和 `RefuseReasonCode` 承载已确认的三组受控编码；
- `QueryDecision`、`ClarifyDecision` 和 `RefuseDecision` 使用 `route` 的 `Literal` 固定各自标签；
- `RouteDecision` 使用 `Field(discriminator="route")` 建立判别联合；
- `QueryIntent.validate_field_combinations` 使用 `@model_validator(mode="after")` 检查批次时间、目标阶段、观察时点、分组和排名之间的跨字段规则。
- `app/services/analytics_query_context_service.py` 的 `resolve_route_decision` 负责结合带时区的 `request_at` 收束三路候选：非查询路由原样终止，未来批次或未来观察时点改判为当前数据不支持，需要且缺少观察时点的查询注入请求时间后重新验证。
- 同一服务中的 `CLARIFY_MESSAGES` 和 `REFUSE_MESSAGES` 分别覆盖全部澄清与拒绝原因，`get_terminal_message` 只接受 `ClarifyDecision | RefuseDecision`；`QueryDecision` 没有终止提示，误用时抛出 `TypeError`。

`mode="after"` 表示各字段先完成类型解析，再以已成型模型对象检查组合规则。校验方法返回类型使用 `Self`，规则失败时在方法内抛出 `ValueError`，Pydantic 对外统一汇总为 `ValidationError`。

## 验证结果

- 2026-08-13：判别联合的 `query`、`clarify`、`refuse` 三条合法路由均能解析为对应模型；
- 缺失 `route` 返回 `union_tag_not_found`，未知 `route` 返回 `union_tag_invalid`；
- 模型级校验的 10 个临时正反例全部符合预期，覆盖五组组合规则和两条合法路径；
- 2026-08-14：建立 `tests/test_analytics_query_schemas.py`，固化 27 个案例，覆盖三路判别联合、缺失/未知路由标签、合法字段组合、8 类非法组合以及枚举、时区、TopN 范围、额外字段和空澄清字段列表；
- U5 Schema 合同测试结果为 `27 passed`；
- 2026-08-14：建立 `tests/test_analytics_query_context_service.py` 的 14 个请求上下文回归案例，覆盖非查询终止、无时区调用错误、两种未来数据拒绝、三类指标注入、三类快照指标不注入、显式观察时点保留和两个等值边界；
- 固定提示测试覆盖全部 8 个澄清原因、6 个拒绝原因、枚举键集完整性和 `query` 路由误用；上下文服务与提示映射合计 `30 passed`；
- 项目完整回归结果更新为 `175 passed, 19 skipped`；
- 现有警告为 Starlette/httpx 的既有废弃提示，以及当前受限执行环境无法写入 `.pytest_cache`，均未影响测试结果。

## 明确边界

- U5 不生成 SQL；
- U5 不调用大模型；
- U5 不执行数据库查询；
- U5 不把结构化意图设计成任意 SQL 的另一种写法；
- U5 不新增业务口径或数据字段；
- U5 不接入 RAG、Agent 框架或自动纠错循环。

## 复习主线

1. 问题路由先决定能不能进入查询链路。
2. 结构化意图固定“查什么”，SQL 负责表达“怎么查”。
3. 澄清和拒绝不是生成失败，而是系统的正式安全输出。
4. 结构化类型只能使用人工确认的指标、维度和操作集合。

## 用户复盘与验收

- 实际投入：3～4 小时；
- 能量评分：9/10；
- 个人感受：没有特别感受；
- 仍不稳定的理解：无；
- 验收结论：用户同意 S3-U5 验收通过。

## 本 Unit 未实现且不影响验收的内容

- 自然语言到三路候选的大模型 Prompt 和真实调用；
- SQL 生成、SQL 查询前安全校验和数据库执行；
- 多轮澄清会话管理和结果解释。
