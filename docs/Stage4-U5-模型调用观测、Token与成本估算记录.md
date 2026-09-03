# Stage4-U5 模型调用观测、Token 与成本估算记录

> 状态：已于 2026-08-30 完成学习、实现、自动化、真实 Compose、安全检查、用户验收和 Git 工程闭环。

## 1. 任务目的

在 U4 请求关联与结构化日志基础上，为每次在线 DeepSeek 调用建立安全、可关联、可计算的调用事实，并形成同一个 HTTP 请求的模型调用汇总。

U5 不增加新的 AI 业务能力。它解决的是：模型调用究竟发生了几次、发生在哪个阶段、耗时和 Token 是多少、成本估算依据是什么，以及这些信息如何在不记录 Prompt、输出和隐私的前提下用于排障与工程决策。

## 2. 与 AI 转型和就业目标的关系

普通后端主要观察 HTTP 和数据库；AI 应用还依赖高延迟、按量计费且可能存在上下文缓存的外部模型调用。面试或真实交付中，只说“接入了大模型”不够，还需要解释一次业务请求如何拆成物理调用、如何取得供应商用量、如何评估成本，以及为什么观测不能泄露 Prompt 和模型原文。

行业正在使用 OpenTelemetry GenAI 语义统一供应商、模型和 Token 字段。本项目当前没有 Collector、Exporter、链路存储或监控平台，因此 U5 不为了展示名词而安装一整套空壳基础设施；第一版使用 U4 已验证的 JSON 日志和 `request_id`，字段含义参考通用 GenAI 语义，使后续迁移到 trace/span 时不必推翻业务观测模型。

## 3. 掌握深度与分工

### 用户必须亲自掌握

- 一次 HTTP 请求与零次、一次、两次模型调用的关系；
- 调用级观测和请求级汇总分别解决什么问题；
- 实际 Token、估算成本和供应商最终账单的区别；
- 输入 Token、缓存命中输入 Token、缓存未命中输入 Token、输出 Token、总 Token 的关系；
- 为什么成功响应、调用异常和响应缺字段时可以记录的事实不同；
- 为什么观测字段必须低基数，且不能记录 Prompt、模型原文、SQL 或业务隐私。

### 用户能阅读理解即可

- OpenAI Python SDK 如何把 DeepSeek 的额外缓存字段保留在 Pydantic 模型中；
- `perf_counter`、日志 Formatter 白名单和请求级累计器的机械接线；
- OpenTelemetry SDK、Collector 和 Exporter 的具体 API。

### Agent 负责的机械工程工作

- Mock/Fake 响应、异常分支和日志捕获测试；
- 三个现有调用点的重复接线、Formatter 白名单和敏感信息扫描；
- Compose 验证、README、跟踪表和 Git 收束。

## 4. 当前项目审计

### 4.1 三处在线 Chat Completions 调用

| 受控调用阶段 | 中文名称 | 所在业务链 | 当前行为 |
| --- | --- | --- | --- |
| `question_parsing` | 问题解析 | `POST /analytics/questions` 的第一步 | 读取正文和响应模型名，丢弃 `usage` |
| `sql_generation` | SQL 生成 | 只有 query 路径进入的第二步 | 读取 SQL 正文和响应模型名，丢弃 `usage` |
| `lead_draft_generation` | 线索草稿生成 | `POST /lead-records/ai-draft` | 读取草稿正文，不保存响应模型名和 `usage` |

因此：

- 智能问数 query 路径通常调用两次模型；
- 智能问数澄清和拒绝路径在问题解析后终止，只调用一次模型；
- 请求校验失败、健康接口和不使用模型的接口调用零次模型；
- 线索草稿路径调用一次模型。

### 4.2 当前可复用基础

- U4 已有合法请求 ID、`ContextVar`、JSON Formatter 和 `request_completed` 日志；
- 日志已经输出到 stdout，可由 Docker/Compose 收集；
- 当前使用 OpenAI Python SDK `2.44.0` 调用 DeepSeek 的 OpenAI-compatible Chat Completions；
- SDK 标准 `CompletionUsage` 声明 `prompt_tokens`、`completion_tokens` 和 `total_tokens`，并会把 DeepSeek 返回的 `prompt_cache_hit_tokens`、`prompt_cache_miss_tokens` 保留为额外字段；
- 当前日志白名单不包含任何模型调用字段，也没有请求级模型用量累计器。

### 4.3 调用点不等于模型种类

“覆盖三个在线模型调用点”是指覆盖三处生产代码位置，不是分别验证三种 DeepSeek 模型：

- 自动化测试使用 Mock/Fake 响应，不访问真实供应商；
- 真实 Compose 只验证当前项目配置的 `deepseek-v4-flash`；
- 观测实现不得把模型名写死，必须分别记录请求模型和响应模型；
- U5 不专门验证 `deepseek-v4-pro`、视觉实验模型或多模型兼容矩阵；
- U5 不实现视觉输入、多模型路由或模型降级。

## 5. 外部事实基线

### 5.1 DeepSeek 用量事实

DeepSeek Chat Completions 的成功响应 `usage` 可以提供：

- `prompt_tokens`：输入 Token 总数；
- `prompt_cache_hit_tokens`：输入中命中上下文缓存的 Token；
- `prompt_cache_miss_tokens`：输入中未命中上下文缓存的 Token；
- `completion_tokens`：模型输出 Token；
- `total_tokens`：输入与输出 Token 总和；
- `completion_tokens_details.reasoning_tokens`：思考模式下属于推理过程的输出 Token 明细。

应满足的主要关系：

```text
prompt_tokens
= prompt_cache_hit_tokens + prompt_cache_miss_tokens

total_tokens
= prompt_tokens + completion_tokens
```

在线观测优先使用供应商响应中的 `usage`；字符数与 Token 的换算只能用于容量预估，不作为本 Unit 的真实调用用量。

### 5.2 成本为什么只能叫估算

供应商响应提供 Token 数，但没有返回“本次最终扣费金额”。应用需要把 Token 数与某个时间点的价格规则相乘，因此结果受以下因素影响：

- 实际响应模型；
- 缓存命中与未命中 Token；
- 输入与输出单价不同；
- 价格版本和峰谷时段可能变化；
- 供应商最终结算、赠送余额和账单口径不由本应用控制。

所以应用只能输出带价格快照和计价依据的 `estimated_cost`，不能命名为 `actual_cost` 或声称等于供应商账单。

### 5.3 OpenTelemetry GenAI 语义的影响

当前通用语义已经定义供应商、请求模型、响应模型、操作名、输入 Token、输出 Token、缓存读取 Token 等概念，并明确 Prompt/输出消息可能含敏感信息。U5 采用这些对象关系和命名方向，但不安装完整遥测链路。

## 6. 已确认并实施的合同

### 6.1 已确认的三个方向

- 覆盖问题解析、SQL 生成和线索草稿生成三个生产代码调用点；
- 同时保留调用级日志和请求级汇总；
- 字段含义参考 OpenTelemetry GenAI 语义，但当前不安装完整遥测平台。

### 6.2 调用级事实

每次物理模型调用形成一条 `model_call_completed` 事件，包含：

- `request_id`：沿用 U4 请求关联 ID；
- `model_call_stage`：三项受控业务阶段之一；
- `gen_ai.provider.name`：供应商，当前为 `deepseek`；
- `gen_ai.operation.name`：操作类型，当前为 `chat`；
- `gen_ai.request.model`：请求时指定的模型；
- `gen_ai.response.model`：成功响应实际报告的模型；
- `model_call_status`：`succeeded`（调用成功）或 `failed`（调用失败）；
- `duration_ms`：本次物理调用耗时；
- 输入、缓存命中、缓存未命中、输出和总 Token；
- `estimated_cost_cny`、`pricing_version`、`pricing_tier` 和 `cost_estimate_basis`；
- 失败时只记录安全异常类型，不记录异常原文。

### 6.3 请求级汇总

U4 的 `request_completed` 日志新增：

- `model_call_count`：本次 HTTP 请求实际完成观测的物理模型调用次数；
- 输入、输出、总 Token 汇总；
- `estimated_cost_cny`：各调用估算成本之和；
- `model_usage_complete`：是否每次调用都取得自洽的供应商用量；
- `cost_estimate_complete`：是否每次调用都取得足够用量与计价依据。

调用级日志负责定位哪一步慢或贵；请求级汇总负责回答一次业务请求的总资源消耗。两者通过同一个 `request_id` 关联。

### 6.4 缺失与失败边界

- 调用抛出异常且没有正常响应：记录失败和耗时，Token/成本未知，不能写成零；
- 响应成功但 `usage` 缺失：业务响应仍继续，观测标记不完整；
- 有总输入 Token 但没有缓存拆分：不能冒充精确缓存成本；是否记录保守上界由实施合同确认；
- 观测和成本计算异常：不得反向打断已经成功的模型业务调用；
- Prompt、问题、模型输出、SQL、Key、连接串和供应商异常原文始终禁止进入日志。

### 6.5 已确认价格快照

当前项目真实模型为 `deepseek-v4-flash`。根据 2026-08-28 审计到的 DeepSeek 官方人民币价格，建议建立版本化快照 `deepseek-v4-cny-2026-08-17`：

| 计费项 | 非高峰单价（每百万 Token） | 高峰单价 |
| --- | ---: | ---: |
| 缓存命中输入 | ¥0.02 | 非高峰的 2 倍 |
| 缓存未命中输入 | ¥1.00 | 非高峰的 2 倍 |
| 输出 | ¥2.00 | 非高峰的 2 倍 |

官方定义的高峰时段为北京时间每日 09:00–12:00、14:00–18:00。价格会变化，因此快照包含版本、币种、时区、生效依据和单价，不读取为永远有效的魔法常量。

完整缓存拆分时，建议公式为：

```text
非高峰基础估算
= cache_hit_input_tokens  / 1_000_000 × 0.02
+ cache_miss_input_tokens / 1_000_000 × 1.00
+ output_tokens           / 1_000_000 × 2.00

高峰估算 = 非高峰基础估算 × 2
```

计算过程使用 Python `Decimal`，避免二进制浮点数给小额成本带来不可控尾差；日志只保留固定精度的估算结果，不承担财务账本职责。

### 6.6 已确认受控值

#### `model_call_stage`：模型调用业务阶段

- `question_parsing`：问题解析；把用户问题收束为查询、澄清或拒绝决策；
- `sql_generation`：SQL 生成；只在 query 路径根据受控意图生成 SQL 候选；
- `lead_draft_generation`：线索草稿生成；生成不直接写库的线索整理草稿。

#### `model_call_status`：物理调用结果

- `succeeded`：供应商调用返回了正常响应；不表示后续业务解析或安全校验一定成功；
- `failed`：调用阶段抛出异常，没有取得可作为正常响应处理的结果。

#### `pricing_tier`：本次价格时段

- `off_peak`：非高峰，使用价格快照基础单价；
- `peak`：官方定义的北京时间高峰窗口，基础单价乘以 2。

#### `cost_estimate_basis`：成本估算依据

- `provider_cache_breakdown`：供应商返回完整缓存命中/未命中拆分，按两类输入单价计算；
- `cache_miss_upper_bound`：缺少缓存拆分，把全部输入 Token 暂按缓存未命中计算，结果是保守上界而非精确估算；
- `unavailable`：调用失败、用量缺失、模型无价格快照或字段不自洽，无法形成可信成本估算。

请求级 `cost_estimate_complete` 只有在所有物理调用都使用 `provider_cache_breakdown` 完成估算时才为 `true`；只要出现上界或不可估算就为 `false`。

### 6.7 已确认用户亲手实现内容

用户在理解价格快照、Token 关系和缺失边界后，亲手完成一个纯计算函数第一版：输入结构化 Token 用量、调用时间和版本化价格快照，输出价格时段、估算依据与估算成本。该函数不调用 DeepSeek、不写日志、不依赖 FastAPI，Agent 再负责把它接入三处调用和请求级汇总。

### 6.8 纯计算核心实际结果

用户已亲手完成 `estimate_model_call_cost()` 第一版，实现了：

- 拒绝无时区调用时间，并按价格快照的 `Asia/Shanghai` 转换后判断峰谷；
- 使用左闭右开窗口判断 09:00–12:00、14:00–18:00；
- `usage=None` 时返回 `unavailable`、未知金额和不完整标记，而不是零；
- 缓存拆分完整时按命中/未命中分别计价并标记完整；
- 缓存拆分缺失时把全部输入按未命中计算保守上界；
- 使用 `Decimal`、百万 Token 基数、高峰倍率和八位小数完成估算。

定向结果为 `12 passed in 0.13s`。覆盖非高峰、高峰、五个窗口边界、UTC 转上海时区、无时区拒绝、缓存上界、未知用量和不自洽 Token 拒绝。

### 6.9 当前实现映射

核心对象和代码职责如下：

| 对象 | 代码位置 | 职责 |
| --- | --- | --- |
| `ModelTokenUsage` | `app/core/model_cost.py` | 把供应商 Token 事实收束为自洽、不可变的结构 |
| `ModelPricingSnapshot` | `app/core/model_cost.py` | 保存带版本、模型、时区、峰谷窗口和单价的价格规则 |
| `estimate_model_call_cost()` | `app/core/model_cost.py` | 只做纯成本计算，不调用模型、不写日志 |
| `ModelCallObservation` | `app/core/model_observability.py` | 表示一次物理模型调用的阶段、状态、耗时、用量与成本估算 |
| `execute_observed_chat_completion()` | `app/core/model_observability.py` | 包裹真正的 SDK 调用，在成功或异常出口形成观测，同时保持原返回值或原异常 |
| 请求级累计器 | `app/core/model_observability.py` | 通过 `ContextVar` 隔离每个 HTTP 请求，累计已知 Token 和成本并保留不完整标记 |
| `RequestLoggingMiddleware` | `app/api/request_logging.py` | 请求开始时绑定累计器，请求结束时把快照加入 `request_completed`，最后恢复上下文 |
| 三个业务服务 | `app/services/` | 只声明稳定调用阶段和请求模型，具体观测由公共包装器完成 |

完整作用链为：

```text
HTTP 请求进入 Middleware
-> 为当前请求绑定独立累计器
-> 业务服务进入某个模型调用点
-> 公共包装器计时并执行原 SDK call
-> 从正常响应提取 usage，或从异常出口记录未知
-> 纯成本函数按价格快照估算
-> 形成调用级观测
-> 写 model_call_completed，并加入请求累计器
-> 原响应继续交还业务代码，或重新抛出原异常
-> 请求结束读取累计器快照
-> 写 request_completed
-> 恢复 ContextVar，避免污染后续请求
```

当一次请求中一部分调用有完整 `usage`、另一部分调用没有时，汇总保留已经知道的 Token 与成本小计，同时把 `model_usage_complete` 或 `cost_estimate_complete` 标为 `false`。这不是“完整请求总量”，也不是把未知调用记成零。

### 6.10 自动化验证结果

- 成本纯函数：`12 passed`；
- U5 观测、日志、中间件和三个业务服务的扩展回归：`101 passed`；
- 项目全量回归：`662 passed, 38 skipped, 1 warning in 8.33s`；
- warning 为既有 Starlette/httpx TestClient 弃用提醒，不是 U5 新故障；
- 覆盖成功、原异常重抛、异常信息不入日志、`usage` 缺失、缓存拆分缺失、未知模型价格、观测自身失败、多调用部分未知和三个真实调用阶段接线。

### 6.11 真实 Compose 验证结果

2026-08-30 使用标准入口 `scripts/compose-local up --build -d` 从无运行容器状态重新构建并启动。构建复用了依赖层，只重新执行代码复制层；最终状态为 `db healthy`、`db-init Exited (0)`、`api Up`，live 与 ready 均返回 200。

验证时显式传入三个不含业务数据的请求 ID，实际结果如下：

| 请求 ID | 业务路径 | 调用阶段 | 请求汇总 |
| --- | --- | --- | --- |
| `u5-one-call-20260830` | 指标有歧义，返回 `clarification_required / ambiguous_metric` | 仅 `question_parsing` | 1 次调用，输入 1816、输出 160、总计 1976 Token，估算 ¥0.00101056 |
| `u5-two-calls-20260830` | 2026 年 7 月新增线索数，返回 `answered / 6` | `question_parsing` + `sql_generation` | 2 次调用，输入 3640、输出 534、总计 4174 Token，估算 ¥0.00264224 |
| `u5-lead-draft-20260830` | 脱敏合成线索草稿，返回受控草稿且不写库 | 仅 `lead_draft_generation` | 1 次调用，输入 642、输出 433、总计 1075 Token，估算 ¥0.00301600 |

三条路径均由供应商返回完整缓存命中/未命中拆分，发生在北京时间高峰窗口，因此 `pricing_tier=peak`、`cost_estimate_basis=provider_cache_breakdown`、两项完整性均为 `true`。两调用请求的汇总可以人工核算：

```text
input:  1819 + 1821 = 3640
output:  289 + 245 = 534
total:  2108 + 2066 = 4174
cost:   0.00153256 + 0.00110968 = 0.00264224
```

请求总耗时 `4838.17ms` 略大于两次模型调用耗时之和，剩余时间属于业务编排、SQL 安全校验、数据库查询和响应序列化。线索草稿虽然输入 Token 更少，但缓存命中为 0 且输出更多，因此估算成本高于另外两次单调用案例；真实证据说明不能只按输入文本长度猜测模型成本。

用户已亲自通过容器日志复查入口查看 U5 结果。验收后标准 Compose 容器与网络由 Agent 清理，命名数据卷继续保留。

## 7. 初始验收场景

1. query：两条调用日志 + 一条请求日志，request ID 一致，请求汇总等于两次调用之和；
2. clarification/refuse：一条问题解析调用日志，请求汇总调用次数为一；
3. lead draft：一条线索草稿调用日志；
4. 模型调用失败：有失败耗时，无伪造 Token 和成本；
5. usage 缺失：主业务不被观测失败破坏；
6. 缓存拆分完整/缺失：估算依据不同且不会冒充账单；
7. 日志安全：不出现 Prompt、原始问题、模型原文、SQL、Key、连接串或隐私；
8. 真实 Compose：至少观察一次一调用路径和一次两调用路径；
9. 项目全量回归通过。

## 8. 明确不做

- Langfuse、Phoenix、Prometheus、Grafana；
- 完整 OpenTelemetry SDK、Collector、Exporter 和 trace 存储；
- 监控大盘、告警、长期账单数据库、租户额度与预算控制；
- 在线字符估算 Token；
- 超时、重试、限流、熔断和多模型路由；
- Prompt 或模型输出内容采集。

## 9. 参考资料

- [DeepSeek Chat Completions API](https://api-docs.deepseek.com/api/create-chat-completion/)：成功响应、Token、缓存与推理 Token 字段；
- [DeepSeek Token 与 Token 用量](https://api-docs.deepseek.com/quick_start/token_usage)：在线用量以模型响应为准；
- [DeepSeek 模型与价格](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/)：当前模型价格、缓存差异和价格变化边界；
- [OpenTelemetry GenAI Attributes](https://opentelemetry.io/docs/specs/semconv/registry/attributes/gen-ai/)：供应商、模型、操作名、Token 和敏感消息字段语义。

## 10. 当前待完成

- 用户已确认 U5 与就业目标的对齐结论；
- 用户已确认三个生产代码调用点、调用级事实和请求级汇总方向；
- 用户已确认参考 OpenTelemetry GenAI 语义但不安装完整遥测平台；
- 用户已确认价格快照、峰谷时段、三项成本估算依据和五条缺失/失败边界；
- 用户已确认亲手完成纯成本计算核心第一版；
- 用户已完成纯成本计算函数第一版，定向测试 `12 passed`；
- Agent 已完成调用观察器、SDK 用量提取、请求级累计器、三处业务接线、日志白名单和自动化测试；
- 用户已阅读并确认理解调用包装器、用量提取、观测对象、请求累计器、日志映射和安全白名单的代码关系；
- 真实 Compose 已覆盖问题解析、SQL 生成和线索草稿三个调用阶段，并验证一次调用、两次调用及请求汇总；
- 真实日志敏感信息扫描中，问题原文、线索原文、SQL、API Key 形态和数据库连接串五项均未出现；
- 用户确认 U5 大致投入约 1.5 小时，能量 6/10；主要感受是时间拆分较碎、连贯性一般，但没有明确不稳定内容；
- 用户于 2026-08-30 正式确认 S4-U5 验收通过；
- Git 工程收束已完成，最终提交哈希记录在学习工作区执行跟踪表。

## 11. U5 验收结论

U5 已经形成以下闭环：

- 用户能够区分物理模型调用、调用级事实、请求级汇总和最终供应商账单；
- 三个生产调用点使用统一观察器，并通过稳定阶段编码区分业务目的；
- Token、缓存拆分、峰谷价格、估算依据与完整性具有严格合同；
- 观测失败不改变原业务返回或原异常，未知用量不伪装成零；
- 自动化、项目全量回归、真实 Compose、人工加总和敏感信息扫描均通过；
- 学习笔记、README 和执行记录与最终实现一致。

因此 S4-U5“模型调用观测、Token 与成本估算”正式验收通过。该结论不表示估算金额等于供应商账单，也不表示项目已具备长期指标存储、监控平台、预算控制、限流或重试能力。

## 12. U6 后分组复习校正

用户能够稳定判断日志金额只是基于供应商 `usage` 和版本化价格快照形成的估算，不能声称是实际扣费；其工程价值是比较不同请求、调用阶段和版本的成本量级，发现异常增长，并辅助容量与预算预估，而不是替代财务对账。最终扣费事实以供应商账单或账户流水为准。

本轮需要校正的是“服务商内部重试”的表达：

| 层次 | 准确含义 | 本项目状态 | 成本边界 |
| --- | --- | --- | --- |
| SDK 内部重试 | OpenAI-compatible 客户端库替应用再次发起 HTTP 请求 | U6 已通过 `max_retries=0` 关闭 | 若开启，额外请求可能增加耗时和费用，但 U5 观察器未必能逐次看见 |
| 应用层重试 | 项目执行器根据显式策略发起后续 attempt | U6 最多 2 次 attempt，逐次记录 | 后续 attempt 可能产生额外费用；失败 attempt 没有 `usage` 时只能保留已知小计并标记不完整 |
| 服务商内部处理 | DeepSeek 服务端内部怎样调度、恢复或计算 | 对调用方通常不透明 | 没有官方计费规则或账单证据时，不能断言“内部重试导致重复收费” |

估算与最终账单不一致的可能来源包括：价格快照已过期，供应商舍入、优惠、余额抵扣或计费档位不同，缓存拆分或 `usage` 不完整，超时/失败 attempt 已被服务端处理但没有返回正常用量，应用层主动重试，以及同一账号下其他应用实例产生了调用。排查时应先用 `request_id` 和 attempt 日志解释本应用已观察到的调用，再与供应商账户流水核对，不能用本地估算反推实际扣费事实。
