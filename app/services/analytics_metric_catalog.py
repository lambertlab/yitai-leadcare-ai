"""集中定义 SQL 生成与结果解释共同使用的指标展示语义。"""

from pydantic import BaseModel, ConfigDict

from app.schemas.analytics_query import Metric


class AnalyticsMetricDefinition(BaseModel):
    """保存单项指标经过人工审核的展示名称和核心业务定义。"""

    model_config = ConfigDict(frozen=True)

    display_name: str
    business_definition: str


METRIC_DEFINITIONS: dict[Metric, AnalyticsMetricDefinition] = {
    Metric.NEW_LEAD_COUNT: AnalyticsMetricDefinition(
        display_name="新增线索数",
        business_definition=(
            "统计建档时间位于所选左闭右开区间内、按 lead_id 去重的首次私信线索数量。"
        ),
    ),
    Metric.CURRENT_STAGE_DISTRIBUTION: AnalyticsMetricDefinition(
        display_name="当前阶段分布",
        business_definition=(
            "先按建档时间选择线索批次，再统计这些线索在本次查询时点的当前承接阶段快照，并完整展示四个阶段。"
        ),
    ),
    Metric.PROFESSIONAL_FOLLOW_UP_SUMMARY: AnalyticsMetricDefinition(
        display_name="专业复核数量与比例",
        business_definition=(
            "统计所选建档批次中当前被标记为需要专业复核的去重线索数量及其占批次总数的比例；该标记仅用于运营分流。"
        ),
    ),
    Metric.WECHAT_ADDED_CONVERSION_RATE: AnalyticsMetricDefinition(
        display_name="加企微转化率",
        business_definition=(
            "统计所选建档批次中，截至观察截止时点曾出现明确加企微阶段事件的去重线索数量及其占批次总数的比例。"
        ),
    ),
    Metric.DEEP_CONSULTATION_CONVERSION_RATE: AnalyticsMetricDefinition(
        display_name="深度咨询转化率",
        business_definition=(
            "统计所选建档批次中，截至观察截止时点曾出现明确深度咨询阶段事件的去重线索数量及其占批次总数的比例。"
        ),
    ),
    Metric.FIRST_STAGE_REACH_DURATION: AnalyticsMetricDefinition(
        display_name="首次阶段推进用时",
        business_definition=(
            "统计所选建档批次中，截至观察截止时点首次到达指定目标阶段的有效线索，从建档到首次到达的用时中位数，并同时报告有效样本数和批次总数。"
        ),
    ),
}
