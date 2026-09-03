from openai import OpenAI
from pydantic import BaseModel

from app.core.model_observability import (
    ModelCallStage,
    execute_observed_chat_completion,
)
from app.core.model_reliability import (
    DEFAULT_MODEL_RETRY_POLICY,
    ModelRetryPolicy,
)
from app.schemas.analytics_query import (
    Metric,
    QueryIntent,
)
from app.services.analytics_metric_catalog import METRIC_DEFINITIONS

SYSTEM_BASE_RULES = """
你是“已审核查询意图到 PostgreSQL 的翻译器”。你的唯一任务是把 user message
中已经校验的 QueryIntent，按照给定的指标语义、维度语义和安全 Schema，翻译为
一条 PostgreSQL 只读查询。

必须遵守以下规则：
1. 一次只返回一条查询，只允许 SELECT，或由只读 CTE 组成并最终执行 SELECT 的查询。
2. 只能访问 safe_schema 中明确列出的三个 analytics_safe 视图，所有对象必须使用完整 Schema 前缀。
3. 禁止 INSERT、UPDATE、DELETE、MERGE、DDL、权限操作、事务控制、函数调用副作用和多语句输出。
4. 不得使用 SELECT *，只选择本次指标和维度要求的结果字段。
5. 只输出原始 SQL 文本，不要 Markdown 代码块、解释、标题、前后缀或 SQL 注释。
6. 不得猜测或补造表、字段、关联关系、指标口径、过滤条件、分组条件、排序条件或时间范围。
7. 不得修改 QueryIntent；字段为 null 表示本次没有该项要求，不得自行补充。
8. Prompt 规则只是生成约束，不表示候选 SQL 已通过安全校验；不要声称查询安全或正确。
"""

SAFE_SCHEMA_CONTEXT = """
只允许使用以下三个 PostgreSQL 安全视图。未列出的 Schema、表、视图和字段一律不可使用。

视图：analytics_safe.published_contents（已发布内容）
- content_id: varchar(64)，非空，内容稳定标识。
- content_name: varchar(200)，非空，内容名称。
- platform: varchar(50)，非空，内容发布平台；xiaohongshu 表示小红书，douyin 表示抖音。
- published_at: timestamptz，非空，内容发布时间。

视图：analytics_safe.leads（线索当前快照）
- lead_id: varchar(64)，非空，线索稳定标识。
- established_at: timestamptz，非空，线索建档时间。
- source_platform: varchar(50)，可空，线索归因平台；xiaohongshu 表示小红书，douyin 表示抖音，NULL 表示来源平台未知。
- source_content_id: varchar(64)，可空，线索归因内容 ID；NULL 表示无法归因到具体内容。
- current_stage: varchar(50)，非空，线索当前阶段快照。
- need_professional_follow_up: boolean，非空，是否需要专业复核。

视图：analytics_safe.lead_stage_events（线索阶段历史事件）
- lead_id: varchar(64)，非空，关联线索。
- stage: varchar(50)，非空，本次事件进入的阶段。
- occurred_at: timestamptz，非空，进入该阶段的业务发生时间。

current_stage 和 stage 的受控值：
- level_one：一级线索。
- wechat_guided：已引导添加企微。
- wechat_added：已添加企微。
- deep_consultation：已进入深度咨询。

允许的关联关系：
- analytics_safe.lead_stage_events.lead_id = analytics_safe.leads.lead_id。
- analytics_safe.leads.source_content_id = analytics_safe.published_contents.content_id。

字段含义边界：
- analytics_safe.leads.source_platform 表示线索归因平台，用于 QueryIntent 中的来源平台过滤和来源平台分组。
- analytics_safe.published_contents.platform 表示内容发布平台，只用于识别来源内容，不能代替线索归因平台执行过滤。
"""

DIMENSION_SEMANTIC_CONTEXT = """
QueryIntent 中的维度编码及含义：
- source_platform：来源平台，映射到 analytics_safe.leads.source_platform。
- source_content：来源内容，映射到 analytics_safe.leads.source_content_id 及其关联内容。

过滤规则：
- filters.source_platform 不为 null 时，必须过滤 analytics_safe.leads.source_platform。
- xiaohongshu 表示小红书，douyin 表示抖音。

普通分组规则：
- group_by 为 null 时，不增加维度分组字段。
- group_by 为 source_platform 时，按 analytics_safe.leads.source_platform 分组并返回 source_platform。
- group_by 为 source_content 时，使用 LEFT JOIN 关联 analytics_safe.published_contents，并返回 source_content_id、content_name、platform、published_at。
- 普通分组保留维度值为 NULL 的有效线索；NULL 平台表示来源平台未知，NULL 内容表示无法归因到具体内容。
- 当前阶段分布按维度分组时，每个保留分组都必须完整返回四个阶段，阶段数量允许为零。

排名规则：
- ranking 为 null 时，不增加排名和 LIMIT。
- ranking 不为 null 时，只对已经分组的指标结果排名，并使用该指标语义指定的排名字段。
- asc 表示升序，desc 表示降序；必须显式使用 NULLS LAST。
- TopN 排名必须排除分组维度为 NULL 的分组，因为未知值不是真实平台或内容对象。
- TopN 排名还必须排除排名指标为 NULL 的分组；普通分组仍保留这类分组以暴露无有效样本事实。
- 并列时使用稳定维度键作为次级升序排序：来源平台使用 source_platform，来源内容使用 source_content_id。
- LIMIT 使用 ranking.limit；该值已经过后端校验，范围为 1 至 10。
- 当前阶段分布和专业复核数量与比例不允许排名；QueryIntent 校验层会在进入本链路前拒绝该组合。
"""


class MetricSemanticContext(BaseModel):
    """保存单项指标经过人工审核的业务定义和 SQL 生成规则。"""
    chinese_name: str
    business_definition: str
    calculation_rules: tuple[str, ...]
    required_views: tuple[str, ...]
    result_columns: dict[str, str]


class SqlGenerationCandidate(BaseModel):
    """保存模型返回的原始 SQL 候选及响应中报告的模型名称。"""
    raw_sql: str
    model_name: str


METRIC_SEMANTIC_CONTEXTS: dict[Metric, MetricSemanticContext] = {
    Metric.NEW_LEAD_COUNT: MetricSemanticContext(
        chinese_name=METRIC_DEFINITIONS[Metric.NEW_LEAD_COUNT].display_name,
        business_definition=METRIC_DEFINITIONS[
            Metric.NEW_LEAD_COUNT
        ].business_definition,
        calculation_rules=(
            "以 analytics_safe.leads 为线索批次来源，使用 established_at >= cohort_start_at "
            "且 established_at < cohort_end_at 过滤建档时间。",
            "新增线索数量必须使用 count(distinct lead_id)，不得按阶段事件行数或内容行数计数。",
            "filters.source_platform 不为 null 时，使用 analytics_safe.leads.source_platform 过滤。",
            "group_by 为 null 时，返回一行 new_lead_count。",
            "group_by 为 source_platform 时，按 leads.source_platform 分组，并返回 source_platform "
            "和 new_lead_count。",
            "group_by 为 source_content 时，按 leads.source_content_id 分组，使用 LEFT JOIN "
            "analytics_safe.published_contents 获取 content_name、platform、published_at，并返回 "
            "source_content_id、content_name、platform、published_at 和 new_lead_count。",
            "普通分组保留 NULL 来源；存在 ranking 时排除 NULL 维度，按 new_lead_count 和 "
            "ranking.direction 排序，显式使用 NULLS LAST，再按稳定维度键升序排序，最后使用 "
            "ranking.limit 限制数量。",
            "本指标不使用 current_stage 或 analytics_safe.lead_stage_events，不得根据阶段计算新增线索数。",
        ),
        required_views=(
            "analytics_safe.leads（始终使用）",
            "analytics_safe.published_contents（仅在 group_by 为 source_content 时使用）",
        ),
        result_columns={
            "new_lead_count": "新增线索数",
        },
    ),
    Metric.CURRENT_STAGE_DISTRIBUTION: MetricSemanticContext(
        chinese_name=METRIC_DEFINITIONS[
            Metric.CURRENT_STAGE_DISTRIBUTION
        ].display_name,
        business_definition=METRIC_DEFINITIONS[
            Metric.CURRENT_STAGE_DISTRIBUTION
        ].business_definition,
        calculation_rules=(
            "以 analytics_safe.leads 为线索批次来源，使用 established_at >= cohort_start_at "
            "且 established_at < cohort_end_at 过滤建档时间。",
            "filters.source_platform 不为 null 时，使用 analytics_safe.leads.source_platform 过滤。",
            "本指标只使用 analytics_safe.leads.current_stage 当前快照，不得使用阶段历史事件推导当前阶段。",
            "固定阶段域及顺序为 level_one、wechat_guided、wechat_added、deep_consultation；"
            "即使某阶段没有线索，也必须返回 lead_count = 0。",
            "各阶段数量使用 count(distinct lead_id)，不得因关联内容或其他行扩张重复计数。",
            "group_by 为 null 时，返回 stage 和 lead_count 共四行，并按固定阶段顺序排列。",
            "按来源平台或来源内容分组时，普通分组保留 NULL 来源；每个保留分组都与完整四阶段域组合，"
            "返回维度识别字段、stage 和 lead_count。",
            "本指标不允许 ranking；QueryIntent 校验层会在进入本链路前拒绝该组合。",
        ),
        required_views=(
            "analytics_safe.leads（始终使用）",
            "analytics_safe.published_contents（仅在 group_by 为 source_content 时使用）",
        ),
        result_columns={
            "stage": "当前阶段编码",
            "lead_count": "该当前阶段的去重线索数",
        },
    ),
    Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY: MetricSemanticContext(
        chinese_name=METRIC_DEFINITIONS[
            Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY
        ].display_name,
        business_definition=METRIC_DEFINITIONS[
            Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY
        ].business_definition,
        calculation_rules=(
            "以 analytics_safe.leads 为线索批次来源，使用 established_at >= cohort_start_at "
            "且 established_at < cohort_end_at 过滤建档时间。",
            "filters.source_platform 不为 null 时，使用 analytics_safe.leads.source_platform 过滤。",
            "total_count 使用 count(distinct lead_id)。",
            "review_count 只统计 need_professional_follow_up IS TRUE 的 distinct lead_id。",
            "review_rate 使用 review_count 的 numeric 数值除以 nullif(total_count, 0)；"
            "分母为零时必须返回 NULL，不得返回 0。",
            "group_by 为 null 时返回一行 total_count、review_count、review_rate；按来源平台或"
            "来源内容分组时返回维度识别字段和每个分组的三个指标，普通分组保留 NULL 来源。",
            "本指标不允许 ranking；QueryIntent 校验层会在进入本链路前拒绝该组合。",
        ),
        required_views=(
            "analytics_safe.leads（始终使用）",
            "analytics_safe.published_contents（仅在 group_by 为 source_content 时使用）",
        ),
        result_columns={
            "total_count": "批次去重线索总数",
            "review_count": "需要专业复核的去重线索数",
            "review_rate": "专业复核线索占批次线索的比例",
        },
    ),
    Metric.WECHAT_ADDED_CONVERSION_RATE: MetricSemanticContext(
        chinese_name=METRIC_DEFINITIONS[
            Metric.WECHAT_ADDED_CONVERSION_RATE
        ].display_name,
        business_definition=METRIC_DEFINITIONS[
            Metric.WECHAT_ADDED_CONVERSION_RATE
        ].business_definition,
        calculation_rules=(
            "先从 analytics_safe.leads 按 established_at >= cohort_start_at 且 established_at "
            "< cohort_end_at 确定线索批次；分母 total_count 是该批次的 distinct lead_id 数量。",
            "filters.source_platform 不为 null 时，在确定线索批次时使用 analytics_safe.leads.source_platform 过滤。",
            "分子 converted_count 只统计批次中存在 analytics_safe.lead_stage_events.stage = "
            "'wechat_added' 且 occurred_at < observation_end_at 事件的 distinct lead_id。",
            "不得根据 current_stage 推断历史转化；同一线索存在多个 wechat_added 事件时只计算一次。",
            "conversion_rate 使用 converted_count 的 numeric 数值除以 nullif(total_count, 0)；"
            "分母为零时必须返回 NULL。",
            "分组维度来自线索批次，不来自事件行；按来源内容分组时再关联 published_contents。"
            "普通分组保留 NULL 来源，并分别计算各组 total_count、converted_count 和 conversion_rate。",
            "存在 ranking 时，排除 NULL 维度和 NULL conversion_rate，按 conversion_rate 和"
            "ranking.direction 排序，显式使用 NULLS LAST，再按稳定维度键升序排序并应用 ranking.limit。",
        ),
        required_views=(
            "analytics_safe.leads（始终使用，用于批次和分母）",
            "analytics_safe.lead_stage_events（始终使用，用于明确转化事件）",
            "analytics_safe.published_contents（仅在 group_by 为 source_content 时使用）",
        ),
        result_columns={
            "total_count": "批次去重线索总数",
            "converted_count": "截至观察时点已加企微的去重线索数",
            "conversion_rate": "加企微转化率",
        },
    ),
    Metric.DEEP_CONSULTATION_CONVERSION_RATE: MetricSemanticContext(
        chinese_name=METRIC_DEFINITIONS[
            Metric.DEEP_CONSULTATION_CONVERSION_RATE
        ].display_name,
        business_definition=METRIC_DEFINITIONS[
            Metric.DEEP_CONSULTATION_CONVERSION_RATE
        ].business_definition,
        calculation_rules=(
            "先从 analytics_safe.leads 按 established_at >= cohort_start_at 且 established_at "
            "< cohort_end_at 确定线索批次；分母 total_count 是该批次的 distinct lead_id 数量。",
            "filters.source_platform 不为 null 时，在确定线索批次时使用 analytics_safe.leads.source_platform 过滤。",
            "分子 converted_count 只统计批次中存在 analytics_safe.lead_stage_events.stage = "
            "'deep_consultation' 且 occurred_at < observation_end_at 事件的 distinct lead_id。",
            "不得根据 current_stage 推断历史转化；同一线索存在多个 deep_consultation 事件时只计算一次。",
            "conversion_rate 使用 converted_count 的 numeric 数值除以 nullif(total_count, 0)；"
            "分母为零时必须返回 NULL。",
            "分组维度来自线索批次，不来自事件行；按来源内容分组时再关联 published_contents。"
            "普通分组保留 NULL 来源，并分别计算各组 total_count、converted_count 和 conversion_rate。",
            "存在 ranking 时，排除 NULL 维度和 NULL conversion_rate，按 conversion_rate 和"
            "ranking.direction 排序，显式使用 NULLS LAST，再按稳定维度键升序排序并应用 ranking.limit。",
        ),
        required_views=(
            "analytics_safe.leads（始终使用，用于批次和分母）",
            "analytics_safe.lead_stage_events（始终使用，用于明确转化事件）",
            "analytics_safe.published_contents（仅在 group_by 为 source_content 时使用）",
        ),
        result_columns={
            "total_count": "批次去重线索总数",
            "converted_count": "截至观察时点已进入深度咨询的去重线索数",
            "conversion_rate": "深度咨询转化率",
        },
    ),
    Metric.FIRST_STAGE_REACH_DURATION: MetricSemanticContext(
        chinese_name=METRIC_DEFINITIONS[
            Metric.FIRST_STAGE_REACH_DURATION
        ].display_name,
        business_definition=METRIC_DEFINITIONS[
            Metric.FIRST_STAGE_REACH_DURATION
        ].business_definition,
        calculation_rules=(
            "先从 analytics_safe.leads 按 established_at >= cohort_start_at 且 established_at "
            "< cohort_end_at 确定线索批次；filters.source_platform 不为 null 时在该批次上过滤。",
            "target_stage 只允许 wechat_added（已添加企微）或 deep_consultation（已进入深度咨询），"
            "并使用 analytics_safe.lead_stage_events.stage 与其精确匹配。",
            "对每条批次线索，first_reached_at 取 occurred_at < observation_end_at 的目标阶段事件中"
            "最早的 occurred_at，即 min(occurred_at)。",
            "duration 等于 first_reached_at - established_at；没有到达目标阶段的线索不构造 duration，"
            "不得把未到达线索混入中位数样本。",
            "total_count 是批次中的全部线索数；valid_sample_count 是存在有效 duration 的线索数；"
            "median_duration 使用 percentile_cont(0.5) within group (order by duration)。",
            "没有有效样本时 valid_sample_count 返回 0，median_duration 返回 NULL。",
            "按来源平台或来源内容分组时，分组来自完整线索批次，普通分组保留 NULL 来源和"
            "median_duration 为 NULL 的无有效样本组，并分别返回 total_count、valid_sample_count、median_duration。",
            "存在 ranking 时，排除 NULL 维度和 NULL median_duration，按 median_duration 和"
            "ranking.direction 排序，显式使用 NULLS LAST，再按稳定维度键升序排序并应用 ranking.limit。",
        ),
        required_views=(
            "analytics_safe.leads（始终使用，用于批次、建档时间和总数）",
            "analytics_safe.lead_stage_events（始终使用，用于首次目标阶段事件）",
            "analytics_safe.published_contents（仅在 group_by 为 source_content 时使用）",
        ),
        result_columns={
            "total_count": "批次线索总数",
            "valid_sample_count": "已到达目标阶段且可计算推进用时的线索数",
            "median_duration": "首次到达目标阶段的推进用时中位数",
        },
    ),
}


def build_metric_semantic_context(metric: Metric) -> str:
    """按指标编码取得已审核定义，并渲染为可注入 Prompt 的 JSON 文本。"""
    metric_context = METRIC_SEMANTIC_CONTEXTS.get(metric)
    if metric_context is None:
        raise ValueError(f"尚未配置指标语义上下文：{metric.value}")
    return metric_context.model_dump_json(indent=2)


def build_safe_schema_context() -> str:
    """返回只描述三个 analytics_safe 视图的受控 Schema 上下文。"""
    return SAFE_SCHEMA_CONTEXT.strip()


def build_dimension_semantic_context() -> str:
    """返回过滤、分组、未知来源和 TopN 排名的已审核维度规则。"""
    return DIMENSION_SEMANTIC_CONTEXT.strip()


def build_sql_generation_system_prompt() -> str:
    """组装 SQL 生成模型必须遵守的固定 system Prompt。"""
    return SYSTEM_BASE_RULES.strip()


def build_sql_generation_user_prompt(intent: QueryIntent) -> str:
    """把指标、维度、Schema 和已校验意图组装为单个 user Prompt。"""
    metric_semantics_context = build_metric_semantic_context(intent.metric)
    dimension_semantics_context = build_dimension_semantic_context()
    safe_schema_context = build_safe_schema_context()
    query_intent_context = intent.model_dump_json(indent=2)
    return "\n\n".join([
        f"<metric_semantics>\n{metric_semantics_context}\n</metric_semantics>",
        f"<dimension_semantics>\n{dimension_semantics_context}\n</dimension_semantics>",
        f"<safe_schema>\n{safe_schema_context}\n</safe_schema>",
        f"<query_intent>\n{query_intent_context}\n</query_intent>",
    ])


def build_sql_generation_messages(intent: QueryIntent) -> list[dict[str, str]]:
    """组装可直接传给 Chat Completions 的 system/user messages。"""
    return [
        {
            "role": "system",
            "content": build_sql_generation_system_prompt(),
        },
        {
            "role": "user",
            "content": build_sql_generation_user_prompt(intent),
        },
    ]


def generate_sql_candidate(
    intent: QueryIntent,
    client: OpenAI,
    model_name: str,
    retry_policy: ModelRetryPolicy = DEFAULT_MODEL_RETRY_POLICY,
) -> SqlGenerationCandidate:
    """调用注入的模型客户端，生成未经清理或安全校验的原始 SQL 候选。"""
    response = execute_observed_chat_completion(
        stage=ModelCallStage.SQL_GENERATION,
        requested_model=model_name,
        retry_policy=retry_policy,
        call=lambda: client.chat.completions.create(
            model=model_name,
            messages=build_sql_generation_messages(intent),
            stream=False,
            temperature=0.0,
        ),
    )
    raw_sql = response.choices[0].message.content
    if raw_sql is None or not raw_sql.strip():
        raise RuntimeError("模型没有返回 SQL 候选内容")
    model = response.model
    return SqlGenerationCandidate(
        raw_sql=raw_sql,
        model_name=model,
    )
