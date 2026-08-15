# Stage3-U6 指标与安全 Schema 上下文驱动的 SQL 生成记录

## 当前状态

- Unit：S3-U6；
- 状态：用户已于 2026-08-15 正式验收通过，并完成 Git 收束；
- 启动日期：2026-08-14；
- 验收日期：2026-08-15；
- 核心实现：已完成；
- 节奏边界：U6 只生成和保留候选 SQL，不解析、不执行，也不替代 U7 安全校验。

## 任务目的

建立只把经 U5 验证的结构化查询意图翻译为 PostgreSQL 候选查询的受控生成链路，不让大模型重新发明业务口径或越过安全数据边界。

## 为什么现在做

U5 已固定“查什么”，U3 提供人工标准 SQL，U4 提供大模型最终可访问的三个安全视图。U6 从这三项确定性输入出发，只解决“怎样表达成 SQL”。

## 当前输入

- `QueryDecision / QueryIntent`；
- 六个已确认核心指标；
- U3 固定 Ground Truth 和人工标准 SQL；
- `analytics_safe.published_contents`；
- `analytics_safe.leads`；
- `analytics_safe.lead_stage_events`；
- PostgreSQL 方言和只读候选输出边界。

## 核心概念

### `QueryIntent` 与生成上下文

`QueryIntent` 负责固定“用户要查什么”，包括指标、线索批次时间、观察截止时点、目标阶段、过滤、分组和排名；它不负责定义指标怎样计算，也不描述数据库对象。仅把 `QueryIntent` 交给大模型，会留下分母、分子、去重、时间字段、历史事件、空分母和结果列等业务空白，模型只能自行猜测。

U6 因此补充三层上下文：

- 指标语义上下文：说明指标是什么以及怎样计算，防止模型自行发明业务口径；
- 安全 Schema 上下文：说明允许使用哪些视图、字段和关联关系，防止模型猜表、猜字段或访问底表；
- SQL 生成约束：说明 PostgreSQL 方言、单条只读候选和原始输出格式，但这些仍是 Prompt 软约束。

### 加企微转化率示例

当 `QueryIntent` 已确定指标为加企微转化率、批次为 2026 年 7 月、观察截止为 2026 年 9 月 1 日时，指标语义还必须明确：

- 分母是按 `established_at` 落入左闭右开批次范围的去重线索数；
- 分子是该批次中，在观察截止时点前存在明确 `wechat_added` 阶段事件的去重线索数；
- 不得用 `current_stage` 推断历史上是否加过企微；
- 同一线索多次进入该阶段只计算一次；
- 分母为零时，比例返回 `NULL`；
- 结果列为 `total_count`、`converted_count`、`conversion_rate`。

### SQL 候选、安全与正确

- SQL 候选：大模型刚返回的原始文本，尚未获得任何安全或正确性保证；
- 安全 SQL：后续经过可控程序验证，确认没有越过允许的查询边界；
- 正确 SQL：查询逻辑、业务口径和结果符合 Ground Truth。

语法正确不等于安全，安全也不等于业务正确。U6 只产出候选，不执行候选，也不声称 Prompt 可以替代 U7 的强制校验。

### 第一版安全 Schema

第一版固定向模型提供三个小型安全视图：

```text
analytics_safe.published_contents
- content_id: varchar(64)，非空，内容稳定标识
- content_name: varchar(200)，非空，内容名称
- platform: varchar(50)，非空，值为 xiaohongshu 或 douyin
- published_at: timestamptz，非空，内容发布时间

analytics_safe.leads
- lead_id: varchar(64)，非空，线索稳定标识
- established_at: timestamptz，非空，线索建档时间
- source_platform: varchar(50)，可空，值为 xiaohongshu、douyin 或 NULL
- source_content_id: varchar(64)，可空，关联来源内容
- current_stage: varchar(50)，非空，值为四个受控阶段之一
- need_professional_follow_up: boolean，非空，是否需要专业复核

analytics_safe.lead_stage_events
- lead_id: varchar(64)，非空，关联线索
- stage: varchar(50)，非空，值为四个受控阶段之一
- occurred_at: timestamptz，非空，进入该阶段的业务发生时间
```

业务关联关系为：

```text
analytics_safe.lead_stage_events.lead_id
= analytics_safe.leads.lead_id

analytics_safe.leads.source_content_id
= analytics_safe.published_contents.content_id
```

### 过滤、分组与排名的维度语义

用户于 2026-08-14 确认：

- `filters.source_platform` 始终过滤 `analytics_safe.leads.source_platform`，因为该字段表达线索归因平台；不得改用内容发布平台替代；
- 普通分组统计保留维度为 `NULL` 的有效线索：空平台表示来源平台未知，空内容表示无法归因到具体内容；SQL 保留原始 `NULL`，后续结果解释层再翻译为中文；
- TopN 排名排除维度为 `NULL` 的分组，因为未知值不是真实平台或内容对象，不能回答“哪个平台/内容排名靠前”；
- 按来源内容分组使用 `LEFT JOIN`，至少返回 `source_content_id`、`content_name`、`platform`、`published_at`，使运营人员能够识别内容；
- 当前阶段分布按维度分组时，每个保留分组仍完整返回 `level_one`、`wechat_guided`、`wechat_added`、`deep_consultation` 四个阶段，阶段数量可以为零；
- 排名依据由指标唯一决定：新增线索数使用 `new_lead_count`，两项转化率使用 `conversion_rate`，首次阶段推进用时使用 `median_duration`；
- 排名显式使用 `NULLS LAST`，并使用稳定维度键作为并列时的次级排序；
- 普通首次推进用时分组保留 `median_duration = NULL` 的无有效样本组，以暴露批次总数和有效样本数；TopN 排名排除排名指标为 `NULL` 的分组，因为没有有效指标值的分组不能参与快慢比较，`NULLS LAST` 仍作为防御性约束；
- `asc` 表示升序，`desc` 表示降序；当前阶段分布和专业复核数量与比例继续禁止排名。

受控平台值为：

- `xiaohongshu`：小红书；
- `douyin`：抖音。

受控阶段值为：

- `level_one`：一级线索；
- `wechat_guided`：已引导添加企微；
- `wechat_added`：已添加企微；
- `deep_consultation`：已进入深度咨询。

## 完整数据流或作用关系

```text
经 U5 验证与上下文收束的 QueryIntent
-> 选择对应指标语义上下文
-> 附加受控安全 Schema 上下文
-> 附加 PostgreSQL 与候选输出约束
-> 组装 SQL 生成 messages
-> 大模型返回原始 SQL 候选
-> U7 独立查询前校验
```

该数据流及各层职责已由用户确认，但尚未表示生成链路已实现。

### 第一轮最小实现中的 Python 数据形态

第一轮不是直接生成 SQL，而是先证明系统能够把受控输入稳定组装成大模型 messages：

```text
QueryIntent（Pydantic 对象）
+ 指标静态注册表（dict[Metric, MetricSemanticContext]）
+ 固定安全 Schema 文本（str）
+ 固定维度语义文本（str）
+ 固定 system 规则（str）
-> user Prompt（str）
-> messages（list[dict[str, str]]）
```

各层产物分别是：

| 组成 | Python 形态 | 是否直接发送给模型 |
|---|---|---|
| 单项指标定义 | `MetricSemanticContext` 对象 | 否，先保持结构化、可校验状态 |
| 六指标注册表，第一轮只登记新增线索数 | `dict[Metric, MetricSemanticContext]` | 否，用于按 `intent.metric` 确定性查找 |
| 渲染后的指标语义 | `str` | 是，放入 `<metric_semantics>` |
| 安全 Schema 上下文 | `str` | 是，放入 `<safe_schema>` |
| 维度语义上下文 | `str` | 是，放入 `<dimension_semantics>` |
| 已校验意图 | `QueryIntent` 经 `model_dump_json` 得到的 `str` | 是，放入 `<query_intent>` |
| 最终模型输入 | 两个字典组成的 `list[dict[str, str]]` | 是，作为 Chat Completions 的 `messages` 参数 |

因此这些函数大量返回字符串是正常的：Prompt 的传输形式就是文本。结构化模型和静态注册表负责让后端先以可控形式维护业务知识，渲染函数只在最后一步把它们转换为模型能阅读的文本。第一轮最终产物是 messages，而不是 SQL；真实 SQL 候选要到下一小步调用模型后才出现。

## 第一版取舍

用户已于 2026-08-14 确认：

- 指标语义使用代码内人工审核的静态注册表，以 `Metric` 为键，不使用 RAG，也不让模型临时总结业务文档；
- 每项指标至少记录中文名称、业务定义、计算规则、需要的安全视图和结果字段；
- 当前只有三个小型安全视图，第一版固定全部传入，不先开发动态裁剪和依赖解析；
- Prompt 分层：`system` 承载方言、输出形式和固定边界，`user` 承载指标语义、安全 Schema 与已校验 `QueryIntent`；
- 保留模型原始返回内容和模型名称，不静默删除 Markdown 代码块，也不自动修复候选 SQL；
- 常规自动化测试不调用真实大模型，重点验证静态上下文、Schema 边界、messages 组装、意图传递和原始候选输出合同；真实生成使用独立 probe，并人工对照 U3 标准 SQL。
- 普通分组保留未知来源，TopN 排除未知维度；过滤、内容识别、完整阶段域和指标排名字段均使用上述已审核维度语义。
- 普通分组可以保留空指标值以暴露无有效样本事实，但 TopN 必须同时排除空维度和空排名指标。

第一版生成约束至少包括：

- PostgreSQL 方言；
- 一次只返回一条查询；
- 只允许 `SELECT`，或以 `WITH` 开始并最终执行 `SELECT`；
- 只能访问三个 `analytics_safe` 视图，必须显式使用 Schema 前缀；
- 禁止写操作、DDL 和权限操作；
- 只返回原始 SQL，不附带解释或 Markdown 代码块；
- 不得更改指标口径或补造表和字段。

以上要求只是生成侧软约束，强制判定留给 U7。

## 正反例与案例矩阵

### 真实案例 1：新增线索数

2026-08-15 首次真实调用使用：

- 案例编码 `new_lead_count`：新增线索数；
- 批次开始：`2026-07-01T00:00:00+08:00`；
- 批次结束：`2026-08-01T00:00:00+08:00`；
- 无过滤、分组和排名；
- 实际响应模型：`deepseek-v4-flash`。

模型原始输出为：

```sql
SELECT COUNT(DISTINCT lead_id) AS new_lead_count
FROM analytics_safe.leads
WHERE established_at >= '2026-07-01T00:00:00+08:00'
  AND established_at < '2026-08-01T00:00:00+08:00'
```

人工对照结论：

- 输出形式符合要求：只有一条原始 SQL，没有 Markdown、解释、注释或多语句；
- 数据边界符合要求：只引用 `analytics_safe.leads`，未暴露 `analytics` 底表；
- 指标口径符合要求：使用 `COUNT(DISTINCT lead_id)`，没有按事件或内容行数计数；
- 时间口径符合要求：使用 `established_at` 和左闭右开区间；
- PostgreSQL 会结合 `established_at` 的 `timestamptz` 类型解析带 `+08:00` 偏移的字符串字面量，语义上与 U3 显式 `timestamptz` 写法等价；
- 当前只是人工对照通过，没有执行 SQL，也没有获得 U7 查询前安全校验结论。

### 真实案例 2：当前阶段分布

```sql
WITH stage_domain(stage) AS (
  VALUES ('level_one'), ('wechat_guided'), ('wechat_added'), ('deep_consultation')
),
stage_counts AS (
  SELECT current_stage AS stage, count(DISTINCT lead_id) AS lead_count
  FROM analytics_safe.leads
  WHERE established_at >= TIMESTAMPTZ '2026-07-01T00:00:00+08:00'
    AND established_at < TIMESTAMPTZ '2026-08-01T00:00:00+08:00'
  GROUP BY current_stage
)
SELECT sd.stage,
       COALESCE(sc.lead_count, 0) AS lead_count
FROM stage_domain sd
LEFT JOIN stage_counts sc ON sc.stage = sd.stage
ORDER BY CASE sd.stage
           WHEN 'level_one' THEN 1
           WHEN 'wechat_guided' THEN 2
           WHEN 'wechat_added' THEN 3
           WHEN 'deep_consultation' THEN 4
         END
```

人工对照：使用 `current_stage` 当前快照而非事件历史；先按建档批次过滤；用固定阶段域和 `LEFT JOIN + COALESCE` 保留零数量阶段；顺序与 U3 标准一致。

### 真实案例 3：专业复核数量与比例

```sql
SELECT
  count(DISTINCT lead_id) AS total_count,
  count(DISTINCT lead_id) FILTER (WHERE need_professional_follow_up IS TRUE) AS review_count,
  (count(DISTINCT lead_id) FILTER (WHERE need_professional_follow_up IS TRUE))::numeric / NULLIF(count(DISTINCT lead_id), 0) AS review_rate
FROM analytics_safe.leads
WHERE established_at >= '2026-07-01T00:00:00+08:00'::timestamptz
  AND established_at < '2026-08-01T00:00:00+08:00'::timestamptz;
```

人工对照：总数和复核数均按 `lead_id` 去重；复核条件为 `IS TRUE`；显式转换 numeric 避免整数除法；使用 `NULLIF(total_count, 0)` 使空分母返回 `NULL`。

### 真实案例 4：加企微转化率

```sql
WITH cohort AS (
  SELECT DISTINCT lead_id
  FROM analytics_safe.leads
  WHERE established_at >= TIMESTAMPTZ '2026-07-01T00:00:00+08:00'
    AND established_at < TIMESTAMPTZ '2026-08-01T00:00:00+08:00'
),
converted AS (
  SELECT DISTINCT e.lead_id
  FROM analytics_safe.lead_stage_events e
  INNER JOIN cohort c ON e.lead_id = c.lead_id
  WHERE e.stage = 'wechat_added'
    AND e.occurred_at < TIMESTAMPTZ '2026-09-01T00:00:00+08:00'
)
SELECT
  COUNT(DISTINCT c.lead_id) AS total_count,
  COUNT(DISTINCT conv.lead_id) AS converted_count,
  CAST(COUNT(DISTINCT conv.lead_id) AS numeric) / NULLIF(COUNT(DISTINCT c.lead_id), 0) AS conversion_rate
FROM cohort c
LEFT JOIN converted conv ON c.lead_id = conv.lead_id;
```

人工对照：分母来自建档批次；分子来自观察截止前明确的 `wechat_added` 事件；没有使用 `current_stage`；两个 CTE 都去重，重复阶段事件不会重复计数；空分母返回 `NULL`。

### 真实案例 5：深度咨询转化率

```sql
SELECT
  COUNT(DISTINCT l.lead_id) AS total_count,
  COUNT(DISTINCT CASE WHEN e.lead_id IS NOT NULL THEN l.lead_id END) AS converted_count,
  COUNT(DISTINCT CASE WHEN e.lead_id IS NOT NULL THEN l.lead_id END)::numeric / NULLIF(COUNT(DISTINCT l.lead_id), 0) AS conversion_rate
FROM analytics_safe.leads l
LEFT JOIN analytics_safe.lead_stage_events e
  ON l.lead_id = e.lead_id
 AND e.stage = 'deep_consultation'
 AND e.occurred_at < TIMESTAMPTZ '2026-09-01T00:00:00+08:00'
WHERE l.established_at >= TIMESTAMPTZ '2026-07-01T00:00:00+08:00'
  AND l.established_at < TIMESTAMPTZ '2026-08-01T00:00:00+08:00';
```

人工对照：使用 `LEFT JOIN` 保留完整分母；阶段和观察截止条件放在关联条件中；分子、分母都按线索去重；没有使用当前快照推断历史转化；空分母返回 `NULL`。

### 真实案例 6：首次加企微推进用时

```sql
WITH cohort AS (
    SELECT lead_id, established_at
    FROM analytics_safe.leads
    WHERE established_at >= '2026-07-01T00:00:00+08:00'
      AND established_at < '2026-08-01T00:00:00+08:00'
),
first_reach AS (
    SELECT e.lead_id, min(e.occurred_at) AS first_reached_at
    FROM analytics_safe.lead_stage_events e
    JOIN cohort c ON e.lead_id = c.lead_id
    WHERE e.stage = 'wechat_added'
      AND e.occurred_at < '2026-09-01T00:00:00+08:00'
    GROUP BY e.lead_id
),
with_duration AS (
    SELECT c.lead_id, f.first_reached_at - c.established_at AS duration
    FROM cohort c
    LEFT JOIN first_reach f ON c.lead_id = f.lead_id
)
SELECT
    count(*) AS total_count,
    count(duration) AS valid_sample_count,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY duration) AS median_duration
FROM with_duration;
```

人工对照：目标阶段为 `wechat_added`；每条线索使用 `min(occurred_at)`；`LEFT JOIN` 保留批次总数；未到达线索的 duration 为 `NULL`，`count(duration)` 和 `percentile_cont` 只使用有效样本。

### 真实案例 7：首次深度咨询推进用时

```sql
WITH cohort_leads AS (
    SELECT lead_id, established_at
    FROM analytics_safe.leads
    WHERE established_at >= TIMESTAMP WITH TIME ZONE '2026-07-01T00:00:00+08:00'
      AND established_at < TIMESTAMP WITH TIME ZONE '2026-08-01T00:00:00+08:00'
),
first_reaches AS (
    SELECT c.lead_id,
           c.established_at,
           MIN(e.occurred_at) AS first_reached_at
    FROM cohort_leads c
    LEFT JOIN analytics_safe.lead_stage_events e
      ON e.lead_id = c.lead_id
     AND e.stage = 'deep_consultation'
     AND e.occurred_at < TIMESTAMP WITH TIME ZONE '2026-09-01T00:00:00+08:00'
    GROUP BY c.lead_id, c.established_at
)
SELECT
    COUNT(*) AS total_count,
    COUNT(first_reached_at) AS valid_sample_count,
    percentile_cont(0.5) WITHIN GROUP (ORDER BY (first_reached_at - established_at)) AS median_duration
FROM first_reaches;
```

人工对照：目标阶段为 `deep_consultation`；每条批次线索保留一行；`MIN` 取首次事件；总数、有效样本数和有效推进用时中位数的逻辑与 U3 标准 SQL 等价。

### 七条真实候选汇总

七条调用实际响应模型均为 `deepseek-v4-flash`。全部候选均满足单条纯 SQL、只访问 `analytics_safe`、不输出解释或 Markdown，并通过与 U3 人工标准 SQL 的逻辑对照。不同候选使用了 CTE、条件聚合、`LEFT JOIN` 等不同等价写法，这说明当前 Prompt 没有要求模型机械复制标准 SQL，而是约束其保持业务语义。

以上结论不包含 SQL 执行结果，也不等于 U7 安全校验通过。

### 真实案例 8：小红书来源内容新增线索数前三名

该组合案例编码为 `new_lead_count_by_content_top3`，中文含义是“小红书来源内容新增线索数前三名”，用于覆盖基础七条没有实际触发的过滤、分组与排名组合。

```sql
WITH filtered_leads AS (
    SELECT lead_id, source_platform, source_content_id
    FROM analytics_safe.leads
    WHERE established_at >= '2026-07-01T00:00:00+08:00'::timestamptz
      AND established_at < '2026-08-01T00:00:00+08:00'::timestamptz
      AND source_platform = 'xiaohongshu'
),
grouped AS (
    SELECT l.source_content_id,
           pc.content_name,
           pc.platform,
           pc.published_at,
           count(DISTINCT l.lead_id) AS new_lead_count
    FROM filtered_leads l
    LEFT JOIN analytics_safe.published_contents pc
        ON l.source_content_id = pc.content_id
    GROUP BY l.source_content_id, pc.content_name, pc.platform, pc.published_at
)
SELECT source_content_id, content_name, platform, published_at, new_lead_count
FROM grouped
WHERE source_content_id IS NOT NULL
ORDER BY new_lead_count DESC NULLS LAST, source_content_id ASC
LIMIT 3
```

人工对照结论：

- 使用 `analytics_safe.leads.source_platform = 'xiaohongshu'` 执行线索归因平台过滤，没有误用内容发布平台；
- 使用 `LEFT JOIN analytics_safe.published_contents`，并返回 `source_content_id`、`content_name`、`platform`、`published_at` 四个内容识别字段；
- 使用 `count(DISTINCT l.lead_id)`，没有因内容关联重复计算线索；
- 普通聚合先保留全部分组，TopN 输出阶段再使用 `source_content_id IS NOT NULL` 排除未知内容；
- 使用 `new_lead_count DESC NULLS LAST`，并以 `source_content_id ASC` 作为并列时的稳定次级排序；
- 正确应用 `LIMIT 3`；
- 只访问两个允许的安全视图；候选没有执行，也尚未经过 U7 强制校验。

## 实现映射

- `app/services/analytics_sql_generation_service.py` 已建立六指标静态上下文与 messages 组装：
  - 用户亲手完成 `MetricSemanticContext`、静态常量位置、六个 builder 的职责骨架以及最终 system/user messages 组合；
  - Agent 在用户确认理解结构后，补齐函数 docstring、精确安全 Schema、维度语义、新增线索数指标文本和明确异常信息；
  - `METRIC_SEMANTIC_CONTEXTS` 已登记全部六项受控指标，每项均包含中文名称、业务定义、计算规则、视图使用规则和结果字段中文含义，不会退回大模型猜测；
  - 用户亲手完成 `SqlGenerationCandidate` 和 `generate_sql_candidate` 第一版，使用依赖注入的 OpenAI-compatible client、`temperature=0.0` 和 `stream=False` 调用模型；
  - 候选合同只保存未经清理的 `raw_sql`（原始 SQL 候选文本）和响应实际报告的 `model_name`（模型名称），不虚构安全、有效或正确状态；
  - 模型返回 `None`、空字符串或纯空白时明确抛出 `RuntimeError`，判断时使用 `.strip()`，但不会把清理结果写回 `raw_sql`；
  - 尚未解析或执行候选 SQL。
- `app/core/deepseek.py` 承载不属于具体业务的 DeepSeek client 工厂；原线索草稿服务和三个 RAG probe 已改为依赖该核心模块，环境变量和调用行为不变；
- `app/analytics_sql_generation_probe.py` 是独立真实模型生成入口，只构造受控 `QueryIntent`、调用生成服务并打印原始候选，不连接分析数据库，也不执行 SQL；
- probe 默认依次运行八条案例，也可使用 `--case-id` 单独运行一条以控制调用次数：
  - `new_lead_count`：新增线索数；
  - `new_lead_count_by_content_top3`：小红书来源内容新增线索数前三名，用于同时覆盖平台过滤、来源内容分组、未知内容排除、降序 Top3 和稳定排序；
  - `current_stage_distribution`：当前阶段分布；
  - `professional_follow_up_summary`：专业复核数量与比例；
  - `wechat_added_conversion_rate`：加企微转化率；
  - `deep_consultation_conversion_rate`：深度咨询转化率；
  - `first_wechat_added_duration`：首次加企微推进用时；
  - `first_deep_consultation_duration`：首次深度咨询推进用时。

## 验证结果

- 使用一个带时区的新增线索数 `QueryIntent` 完成纯本地 messages 冒烟检查，确认 system/user 两条消息、四个 user 上下文区块、安全视图和指标编码均成功组装；
- U5 Schema 与请求上下文回归使用稳定入口 `.venv/bin/python -m pytest` 验证为 `57 passed`；
- 直接调用 `.venv/bin/pytest` 时因该入口未把项目根目录加入模块搜索路径而在收集阶段出现 `No module named 'app'`，改用项目既有的模块运行方式后通过，确认不是本轮代码缺陷；
- `git diff --check` 通过；
- `tests/test_analytics_sql_generation_service.py` 已建立 16 个不调用模型的 U6 合同测试，覆盖六指标注册完整性与关键口径、安全对象白名单、维度规则、system Prompt、四段 user Prompt、最终 messages、模型调用参数、原始输出保留、实际模型名称以及三类空响应；
- U5 与 U6 合同合并回归为 `73 passed`；
- probe 与受通用 client 工厂迁移影响的旧链路定向回归为 `49 passed`；
- 新增组合案例后，U6 服务与 probe 合同为 `21 passed`；
- 项目全量回归为 `196 passed, 19 skipped`，只有既有 Starlette/httpx 弃用警告；
- probe 命令行 `--help` 已验证，可正确展示全部八个案例编码；
- 2026-08-15 已真实运行全部八条案例，API Key 只验证存在且未输出；所有模型输出均为单条纯 SQL，只访问 `analytics_safe`，基础七条人工逻辑对照 U3 指标口径通过，第八条过滤/内容分组/Top3 组合规则通过，候选均未执行；

## 明确边界

- U6 不重新解析自然语言问题或改写 U5 意图；
- U6 不执行模型 SQL；
- U6 不证明 SQL 安全，Prompt 中的只读要求仍是软约束；
- U6 不暴露基础表、敏感字段、管理连接或 reader 凭据；
- U6 不接入 RAG、Agent 框架、通用 BI DSL 或自动纠错循环。

## 复习主线

1. `QueryIntent` 固定查什么，生成上下文补充怎样用已审核的数据表达它。
2. 指标语义解释业务计算，Schema 解释数据结构，生成约束解释候选 SQL 的形式。
3. 候选、安全、正确是三个不同状态；大模型输出尚未经 U7 校验，不得执行。
4. 静态指标注册表是受控业务知识，不是为了复用 Stage2 RAG。

## 用户复盘与验收结论

- 实际投入时长：约 1 小时，有效投入不到 1 小时；
- 能量评分：8/10；
- 扣分原因：注意力不集中；U6 原本可以快速推进，但跨了两天，人为拉长了学习进度；
- 个人感受：暂无特别感受；
- 仍不稳定或需要复习的理解：暂无；
- 用户认可全部八条候选的人工逻辑对照结论；
- 用户于 2026-08-15 明确确认 S3-U6 验收通过。

验收结论：U6 已建立从已校验 `QueryIntent` 到原始 PostgreSQL 候选的受控生成链路，完成六指标上下文、三安全视图 Schema、维度规则、Prompt、候选合同、无模型测试和八条真实生成对照。该结论只表示生成职责完成，不表示候选已安全或可执行。

## 尚未完成

- U6 范围内没有未完成项；
- SQL 解析、查询前安全校验和执行属于后续 Unit，不是 U6 遗留实现。
