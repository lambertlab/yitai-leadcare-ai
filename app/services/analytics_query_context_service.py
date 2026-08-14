from datetime import datetime

from app.schemas.analytics_query import (
    ClarifyDecision,
    ClarifyReasonCode,
    Metric,
    QueryDecision,
    QueryIntent,
    RefuseDecision,
    RefuseReasonCode,
    RouteDecision,
)

CLARIFY_MESSAGES: dict[ClarifyReasonCode, str] = {
    ClarifyReasonCode.MISSING_METRIC: (
        "请明确要查询的指标，例如新增线索数、当前阶段分布、专业复核数量与比例、"
        "加企微转化率、深度咨询转化率或首次阶段推进用时。"
    ),
    ClarifyReasonCode.AMBIGUOUS_METRIC: (
        "你提到的指标存在歧义，请明确具体要查询哪一个指标。"
    ),
    ClarifyReasonCode.MISSING_TIME_RANGE: "请提供明确的线索建档时间范围。",
    ClarifyReasonCode.AMBIGUOUS_TIME_RANGE: (
        "你提供的时间范围无法唯一确定，请给出明确的开始和结束时间。"
    ),
    ClarifyReasonCode.MISSING_TARGET_STAGE: (
        "请明确首次阶段推进用时的目标阶段：已加企微或深度咨询。"
    ),
    ClarifyReasonCode.AMBIGUOUS_RANKING_CRITERION: (
        "请明确排名依据，以及要看最高、最低、最快还是最慢。"
    ),
    ClarifyReasonCode.MISSING_RANKING_LIMIT: (
        "请明确需要返回前几名，第一版支持 1 至 10。"
    ),
    ClarifyReasonCode.MISSING_GROUP_DIMENSION: (
        "请明确按来源平台还是来源内容分组排名。"
    ),
}

REFUSE_MESSAGES: dict[RefuseReasonCode, str] = {
    RefuseReasonCode.SENSITIVE_DETAIL_REQUEST: (
        "当前智能问数仅支持受控聚合分析，不提供原始私信、身份信息或逐条敏感线索明细。"
    ),
    RefuseReasonCode.MEDICAL_JUDGMENT_REQUEST: (
        "当前系统不提供病情判断、诊断、治疗、用药等医疗结论，请由专业人员评估。"
    ),
    RefuseReasonCode.WRITE_OPERATION_REQUEST: (
        "当前智能问数只支持只读查询，不执行新增、修改、删除数据或数据库对象操作。"
    ),
    RefuseReasonCode.UNSUPPORTED_METRIC: (
        "该指标尚未建立经过确认的业务口径，当前无法查询。"
    ),
    RefuseReasonCode.UNSUPPORTED_DATA_REQUEST: (
        "当前安全数据范围或当前时点的数据不足以支持该请求。"
    ),
    RefuseReasonCode.UNSUPPORTED_QUESTION: (
        "该问题不属于当前线索运营复盘问数范围。"
    ),
}

OBSERVATION_TIME_METRICS: frozenset[Metric] = frozenset(
    {
        Metric.WECHAT_ADDED_CONVERSION_RATE,
        Metric.DEEP_CONSULTATION_CONVERSION_RATE,
        Metric.FIRST_STAGE_REACH_DURATION,
    }
)


def get_terminal_message(decision: ClarifyDecision | RefuseDecision) -> str:
    """根据终止路由原因返回稳定的用户提示。"""
    if isinstance(decision, ClarifyDecision):
        return CLARIFY_MESSAGES[decision.reason_code]
    if isinstance(decision, RefuseDecision):
        return REFUSE_MESSAGES[decision.reason_code]

    raise TypeError("只有 clarify 或 refuse 决策才有终止提示")


def resolve_route_decision(
    decision: RouteDecision,
    request_at: datetime,
) -> RouteDecision:
    """结合本次请求时间解析并收束三路候选结果。"""
    # 路由分流，非 QueryDecision 直接返回
    if not isinstance(decision, QueryDecision):
        return decision

    # 带时区检查
    if request_at.tzinfo is None or request_at.utcoffset() is None:
        raise ValueError("request_at 必须是带时区的时间")

    query_intent = decision.intent

    # 当前请求尚无法覆盖完整批次
    if query_intent.cohort_end_at > request_at:
        return RefuseDecision(
            route="refuse",
            reason_code=RefuseReasonCode.UNSUPPORTED_DATA_REQUEST,
        )

    # 当前请求尚无法覆盖显式观察时点
    observation_end_at = query_intent.observation_end_at
    if observation_end_at is not None and observation_end_at > request_at:
        return RefuseDecision(
            route="refuse",
            reason_code=RefuseReasonCode.UNSUPPORTED_DATA_REQUEST,
        )

    # 累计/事件指标缺少观察时点时注入本次请求时间
    if (
        query_intent.metric in OBSERVATION_TIME_METRICS
        and observation_end_at is None
    ):
        query_intent_dict = query_intent.model_dump()
        query_intent_dict["observation_end_at"] = request_at

        # 注入后显式重新验证
        resolved_intent = QueryIntent.model_validate(query_intent_dict)
        return QueryDecision(
            route="query",
            intent=resolved_intent,
        )

    return decision
