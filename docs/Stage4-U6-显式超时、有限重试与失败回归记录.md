# Stage4-U6 显式超时、有限重试与失败回归记录

> 状态：已完成。参数、失败矩阵、退避和日志合同已经进入代码，自动化与真实 Compose 证据成立，第二组主动复盘和用户正式验收均已完成。

## 1. 任务目的

在 U4 请求关联和 U5 模型观测基础上，把模型调用从“依赖 SDK 隐式默认行为”改成“应用显式声明并能证明的可靠性合同”：明确等待边界、有限尝试、允许重试的暂时性失败、必须立即停止的永久性失败，以及重试带来的延迟和成本风险。

## 2. 与 AI 转型和就业目标的关系

AI 应用后端调用的是高延迟、按量计费且可能限流或过载的外部模型服务。工程可信度不只来自正常响应，还来自以下能力：

- 不让线程在未知默认值下等待过久；
- 不对错误 Key、余额不足或错误参数进行无意义重复请求；
- 暂时性失败只做有限重试，并留下可追踪证据；
- 知道重试可能增加延迟、并发压力和重复计费；
- 最终失败仍返回受控公共响应，不泄露内部现场。

这属于 AI 应用后端岗位常见的服务治理基本功。用户需要掌握策略、对象关系和故障判断，不需要深入 TCP 重传、HTTPX 连接池算法或 OpenAI SDK 源码实现。

## 3. 掌握深度与分工

### 用户必须亲自掌握

- timeout、attempt、retry 和 backoff 各自解决什么问题；
- 为什么一次业务调用可能包含多次网络尝试；
- 哪些失败重试可能恢复，哪些失败必须先改变外部条件；
- 为什么 SDK 内部重试与应用层重试不能叠加；
- 为什么重试成功后，成本仍可能是不完整的已知小计；
- 如何从 request ID、业务阶段和尝试序号阅读一条失败/恢复链。

### 用户能阅读理解即可

- OpenAI SDK/HTTPX 具体异常类继承关系；
- Retry-After、退避计算、sleep 注入和测试替身；
- Settings、Runtime、Formatter 和三处业务调用点的重复接线。

### Agent 负责的机械工程工作

- MockTransport/Fake 异常与重复测试；
- 日志白名单、配置示例、Compose 和 README；
- 敏感信息扫描、全量回归、跟踪表与 Git 收束。

## 4. 当前项目审计

### 4.1 当前 Client 实际默认值

项目固定：

```text
openai = 2.44.0
httpx  = 0.28.1
```

`AppRuntime` 当前只传入：

```python
OpenAI(
    api_key=...,
    base_url=...,
)
```

本地 SDK 审计结果：

```text
connect timeout = 5 秒
read timeout    = 600 秒
write timeout   = 600 秒
pool timeout    = 600 秒
max_retries     = 2
```

`max_retries=2` 表示初始尝试之外最多再重试两次，因此一次 SDK 方法调用最多可能发出三次 HTTP 尝试。

### 4.2 SDK 当前默认重试范围

本地 SDK 源码显示默认重试：

- 网络连接异常；
- HTTPX timeout；
- HTTP 408、409、429；
- HTTP 5xx；
- 供应商显式返回 `x-should-retry: true`。

退避优先读取合理范围内的 Retry-After，否则使用带抖动的指数退避。当前项目没有显式接受这些默认策略，也没有在 U5 日志中逐次显示 SDK 内部尝试。

### 4.3 DeepSeek 官方失败基线

当前官方错误表包含：

| HTTP | 中文含义 | 官方处理方向 | 初始重试判断 |
| ---: | --- | --- | --- |
| 400 | 请求格式错误 | 修改请求体 | 不重试 |
| 401 | 认证失败 | 检查 API Key | 不重试 |
| 402 | 余额不足 | 检查余额并充值 | 不重试 |
| 422 | 参数错误 | 修改请求参数 | 不重试 |
| 429 | 达到请求/并发限制 | 合理控制请求节奏 | 候选：有限退避后重试 |
| 500 | 供应商服务故障 | 短暂等待后重试 | 候选：有限重试 |
| 503 | 供应商服务繁忙 | 稍后重试 | 候选：有限重试 |

连接异常和客户端等待超时没有正常 HTTP 响应，但通常属于候选暂时性失败；是否重试仍受最大尝试次数约束。

### 4.4 U5 暴露出的观察缺口

当前结构是：

```text
U5 观察器开始计时
-> 调用 OpenAI SDK 方法
   -> SDK 可能在内部尝试 1～3 次 HTTP 请求
-> U5 只收到最终响应或最终异常
-> 只形成一条调用观测
```

因此 U5 当前的 `model_call_count` 准确统计了应用可见的 SDK 调用边界，但在 SDK 默认重试开启时，不能证明底层 HTTP 尝试次数。U6 需要消除这层黑盒。

### 4.5 当前公共失败边界

- 智能问数问题解析失败或 SQL 生成失败：返回安全 `503` 和固定原因编码；
- 线索草稿 `OpenAIError`：当前返回 `502 / 调用大模型服务失败`；
- 模型返回后出现 JSON 解析、SQL 安全拒绝或业务校验失败：属于业务/安全链失败，不等于传输暂时性失败；
- U5 日志只记录异常类型，不记录异常原文。

## 5. 第一版对象关系

```text
一次 HTTP 请求
-> 零个或多个模型业务阶段
   -> 每个业务阶段形成一次逻辑模型调用
      -> 每次逻辑调用包含 1～N 次有限网络尝试
         -> 每次尝试都有成功/失败、耗时和受控失败原因
      -> 暂时性失败且仍有次数：退避后再次尝试
      -> 成功：把响应交还原业务逻辑
      -> 不可重试或次数耗尽：重新抛出原异常
-> 公共业务层继续返回回答/澄清/拒绝或受控 502/503
```

U6 的关键不是“遇到异常就循环”，而是把每一层的责任分开：

- timeout：限制一次网络等待；
- failure classification：判断失败性质；
- retry policy：决定是否还有下一次尝试；
- backoff：避免立即连续施压；
- observation：记录事实，不决定公共文案；
- public mapping：对调用方隐藏底层细节并给出稳定响应。

## 6. 已确认实施合同

### 6.0 已确认的重试所有权

用户于 2026-08-30 确认：U6 关闭 OpenAI SDK 黑盒重试，由应用逐次观察和控制重试。实施时 `OpenAI(max_retries=0)`，每次 SDK 方法调用只代表一次 attempt；应用层根据受控失败分类、最大尝试次数和退避合同决定是否发起下一次 attempt。SDK 重试与应用重试不得叠加。

### 6.1 已确认配置

用户于 2026-08-30 确认以下第一版参数：

| 配置项 | 值 | 准确含义 | 校验与边界 |
| --- | ---: | --- | --- |
| `DEEPSEEK_CONNECT_TIMEOUT_SECONDS` | 5 | 单次 attempt 建立供应商连接的等待边界 | 大于 0；不是模型生成时长 |
| `DEEPSEEK_READ_TIMEOUT_SECONDS` | 30 | 两次收到响应字节之间允许的最长静默 | 大于 0；keep-alive 可能重置等待，不是硬 deadline |
| `DEEPSEEK_WRITE_TIMEOUT_SECONDS` | 10 | 单次 attempt 写出请求数据的等待边界 | 大于 0；当前只发送文本 JSON |
| `DEEPSEEK_POOL_TIMEOUT_SECONDS` | 5 | 从 HTTP 连接池取得可用连接的等待边界 | 大于 0；U6 不做连接池容量调优 |
| SDK `max_retries` | 0 | 关闭 SDK 内部黑盒重试 | 固定在 Runtime 创建 Client 时显式传入 |
| `DEEPSEEK_MAX_ATTEMPTS` | 2 | 一次逻辑模型调用最多初始一次加重试一次 | 整数且至少 1；第一版固定上限 2 |
| `DEEPSEEK_RETRY_BASE_DELAY_SECONDS` | 0.5 | 无可用 Retry-After 时的最小应用退避 | 大于等于 0；另加 0～0.25 秒内部 jitter |
| `DEEPSEEK_RETRY_MAX_DELAY_SECONDS` | 5 | 当前 HTTP 请求愿意承担的最大单次重试等待 | 大于等于基础退避；不是全请求 deadline |

这些值用于本地 AI 应用工程闭环，不声称是所有模型、网络和生产 SLA 的通用最优值。修改 Compose 环境配置后需要 recreate API 容器，不需要 rebuild 未变化的镜像。

### 6.2 已确认受控失败矩阵

用户于 2026-08-30 确认以下矩阵。编码只用于内部策略和安全日志，不把供应商异常原文直接返回给用户：

| 编码 | 中文名称 | SDK/HTTP 证据 | 典型现场 | 是否重试 | 原条件不变时的处理依据 | 恢复责任 |
| --- | --- | --- | --- | --- | --- | --- |
| `timeout` | 模型调用等待超时 | `APITimeoutError` 或 HTTP 408 | pool/connect/write/read 某阶段超过单次 attempt 等待边界 | 有限重试 | 网络静默或等待可能是暂时性；第一次是否到达、推理或计费未知 | 应用有限重试；持续发生时排查网络/供应商 |
| `connection_error` | 模型服务连接异常 | 非 timeout 的 `APIConnectionError` | DNS、TLS、连接建立、连接重置等未取得正常 HTTP 响应 | 有限重试 | 网络状态可能短暂恢复 | 应用有限重试；持续发生时排查网络、代理和域名 |
| `rate_limited` | 模型服务限速 | `RateLimitError` / HTTP 429 | 账号并发或请求节奏超过供应商限制 | 退避后有限重试 | 立即重复会继续施压；短暂退避可能跨过限速窗口 | 应用尊重退避；持续发生时做容量/限流治理（不在 U6 实现） |
| `provider_server_error` | 模型供应商服务异常 | `InternalServerError` 且 HTTP 500/502/503/504 | 供应商内部故障、过载、网关故障或网关超时 | 有限重试 | 请求可能正确，供应商状态可能短暂恢复 | 应用有限重试；持续发生时等待供应商恢复 |
| `invalid_request` | 模型请求不合法 | `BadRequestError` / HTTP 400，或 `UnprocessableEntityError` / HTTP 422 | 请求体格式、模型参数或字段合同错误 | 不重试 | 原样重发不会修正错误请求 | 开发者修代码、参数或配置 |
| `authentication_failed` | 模型认证失败 | `AuthenticationError` / HTTP 401 | Key 错误、撤销或失效 | 不重试 | 同一进程仍使用同一个无效 Key | 更新安全配置并 recreate API 容器 |
| `insufficient_balance` | 模型账户余额不足 | `APIStatusError.status_code == 402` | 账号没有可用余额 | 不重试 | 原账户状态不变不会恢复 | 充值或按授权流程更换账户配置 |
| `permission_denied` | 模型权限不足 | `PermissionDeniedError` / HTTP 403 | 身份成立但无模型或接口访问权限 | 不重试 | 重复请求不会授予权限 | 修正账号权限或资源授权 |
| `resource_not_found` | 模型资源不存在 | `NotFoundError` / HTTP 404 | 模型名、接口路径或资源配置不存在 | 不重试 | 原配置不变不会产生资源 | 修正模型、Base URL 或接口配置 |
| `unknown_provider_error` | 未归类供应商错误 | HTTP 409、其他未覆盖状态或无法安全归类的异常 | 当前 DeepSeek 合同未说明或应用没有证据判断暂时性 | 默认不重试 | 无法证明重复计费请求是安全且有效的 | 保留安全日志后人工定位，再扩展明确合同 |

以下失败发生在已经取得正常模型响应之后，不进入上述传输重试：

| 失败层 | 典型现场 | 不重试原因 | 后续处理 |
| --- | --- | --- | --- |
| 模型内容解析 | 模型正文不是合法 JSON | HTTP/模型调用已经成功，属于内容质量或合同问题 | 进入既有安全解析失败映射 |
| SQL 安全校验 | 候选 SQL 被 SQLGlot 或安全规则拒绝 | 安全边界正常生效，不能靠重复生成碰运气绕过 | 返回既有 SQL 校验失败 |
| 业务字段校验 | 草稿或回答字段不符合 Pydantic/业务规则 | 不是网络暂时故障 | 返回既有受控业务失败 |

### 6.3 已确认退避合同

| 条件 | 实际决定 | 延迟来源 | 日志口径 |
| --- | --- | --- | --- |
| 可重试失败且没有可用 Retry-After | 等待 0.5 秒加 0～0.25 秒 jitter 后尝试一次 | `policy_backoff`（应用退避策略） | 记录实际计划毫秒数 |
| 有效 Retry-After 且等待不超过 5 秒 | 使用供应商要求的等待时间，不叠加 jitter | `provider_retry_after`（供应商等待指示） | 只记录解析后毫秒数，不记录原始 Header |
| 有效 Retry-After 超过 5 秒 | 当前 HTTP 请求不继续重试 | 无 | `retry_delay_exceeds_budget` |
| Retry-After 缺失、非正数或无法解析 | 回退到应用退避加 jitter | `policy_backoff` | 不记录非法原始值 |
| 已经是第 2 次 attempt | 不再重试 | 无 | `attempts_exhausted` |

第一版最多只有一个重试间隔，因此不构造多轮指数退避；jitter 用于降低多个失败请求同时在固定 500ms 后再次施压的风险。

### 6.4 已确认日志字段

每次网络 attempt 结束继续写 `model_call_completed`，并保留同一 `request_id` 和 `model_call_stage`：

| 字段 | 中文名称 | 出现条件 | 示例/边界 |
| --- | --- | --- | --- |
| `model_attempt_number` | 当前尝试序号 | 每条 attempt 日志 | 从 1 开始 |
| `model_max_attempts` | 最大尝试次数 | 每条 attempt 日志 | 当前为 2 |
| `model_failure_reason_code` | 模型失败原因编码 | attempt 失败 | 使用 6.2 的十项受控值 |
| `model_retry_decision` | 本次失败后的重试决定 | attempt 失败 | 使用下表受控值 |
| `model_retry_delay_ms` | 计划退避毫秒数 | 确实安排重试 | 不表示整个请求剩余预算 |
| `model_retry_delay_source` | 退避来源 | 确实安排重试 | `policy_backoff` 或 `provider_retry_after` |

原有 provider、operation、请求/响应模型、status、duration、Token、成本和异常类型继续保留。禁止记录供应商异常原文、Retry-After 原始 Header、请求 URL、Prompt、响应正文、SQL、Key 和连接信息。

#### `model_retry_decision`：重试决定

| 编码 | 中文名称 | 准确含义 |
| --- | --- | --- |
| `scheduled` | 已安排重试 | 失败可重试、仍有次数，且等待时间没有超过本次请求预算 |
| `non_retryable` | 不可重试 | 失败矩阵明确要求立即停止 |
| `attempts_exhausted` | 尝试次数已耗尽 | 失败类型可重试，但当前已经是最后一次 attempt |
| `retry_delay_exceeds_budget` | 等待要求超过预算 | 有效 Retry-After 超过 5 秒，本次 HTTP 请求不继续等待 |

#### `model_retry_delay_source`：退避来源

| 编码 | 中文名称 | 准确含义 |
| --- | --- | --- |
| `policy_backoff` | 应用退避策略 | 使用 0.5 秒基础值和内部 jitter 形成等待 |
| `provider_retry_after` | 供应商等待指示 | 使用供应商返回且不超过 5 秒的 Retry-After |

### 6.5 已确认请求级计数

| 字段 | 中文名称 | 统计对象 | 正常 query | 问题解析重试一次后成功、SQL 首次成功 |
| --- | --- | --- | ---: | ---: |
| `model_call_count` | 逻辑模型调用数 | 业务阶段调用 | 2 | 2 |
| `model_attempt_count` | 模型网络尝试数 | SDK `max_retries=0` 后的真实 attempt | 2 | 3 |
| `model_retry_count` | 实际重试数 | attempt_number 大于 1 的已开始尝试 | 0 | 1 |

失败 attempt 没有正常 usage、后续重试成功时，请求可以业务成功并保留成功尝试的已知 Token/成本小计，但 `model_usage_complete=false`、`cost_estimate_complete=false`。

## 7. 重要边界：超时不是严格总时长

HTTPX 的 connect/read/write/pool timeout 分别限制某个网络阶段。read timeout 通常表示两次接收数据之间允许的最长静默时间，不是整个模型生成的硬性墙钟截止时间。

DeepSeek 官方说明，在等待非流式响应期间可能持续发送空行 keep-alive。持续收到字节可能让 read timeout 不触发，因此“read=30 秒”不能自动等价为“整个请求最多 30 秒”。要实现严格端到端 deadline、跨层取消和下游传播，需要另一套更完整的设计，本 Unit 只明确记录该边界，不冒充已经解决。

## 8. 重试与成本完整性

假设第一次尝试等待超时，第二次成功：

```text
attempt 1：失败，无正常 usage，是否已被供应商处理和计费未知
attempt 2：成功，取得 usage 和成本估算
```

请求可以业务成功，但成本只能记录第二次的已知小计：

```text
model_usage_complete = false
cost_estimate_complete = false
```

不能因为最终成功，就把第一次未知尝试当成零成本。重试提升的是暂时故障下的成功概率，代价可能包括更长尾延迟、更多并发和重复计费。

## 9. 实现映射与完整执行链

### 9.1 用户与 Agent 的真实分工

| 内容 | 完成者 | 当前结果 |
| --- | --- | --- |
| 纯失败分类核心第一版 | 用户 | 用模块级字典统一映射 HTTP 状态码、原因编码和是否可重试；网络异常和未知异常单独收束 |
| 分类代码格式、docstring 与矩阵回归 | Agent | 12 个已知状态码、两个网络异常入口和未知默认不重试均已覆盖 |
| Retry-After、退避、attempt 循环和测试替身 | Agent | 按已确认合同实现，不访问真实供应商制造故障 |
| Settings、Runtime、三处调用点和 Compose 接线 | Agent | 四类 timeout 显式传入 Client，SDK `max_retries=0`，应用策略传到三处生产调用点 |
| 日志白名单和请求级计数 | Agent | 每次 attempt 留证；逻辑调用、attempt、retry 分别统计 |

用户最初尝试把映射字典写在 `StrEnum` 类体中。类型 `dict[int, tuple[ModelFailureReasonCode, bool]]` 本身合法，问题是枚举类体中的普通赋值会被当作枚举成员，并且类构造完成前不能按该类名引用自己。最终映射放到枚举和结果对象定义后的模块级常量中。

### 9.2 代码对象关系

| 文件/对象 | 职责 | 明确不负责 |
| --- | --- | --- |
| `AppSettings` | 校验 timeout、最大尝试次数和退避配置 | 不连接供应商 |
| `AppRuntime` | 用四类 timeout 和 `max_retries=0` 创建共享 Client，并创建共享 `ModelRetryPolicy` | 不在启动时验证 DeepSeek Key 是否真实可用 |
| `classify_model_call_failure` | 只把原异常归入稳定失败原因，并声明该类失败是否具备重试资格 | 不判断次数、等待预算或公共响应 |
| `decide_model_retry` | 结合失败分类、attempt 序号、Retry-After 和等待预算生成重试决定 | 不发网络请求、不 sleep、不写公共文案 |
| `execute_observed_chat_completion` | 登记一次逻辑调用，逐次执行 SDK、记录 attempt，并在确实安排重试时 sleep 后再次调用 | 不解析模型 JSON、不校验 SQL、不改变业务失败文案 |
| 请求模型累计器 | 分别累计逻辑调用数、attempt 数、实际 retry 数和已知 Token/成本 | 不把失败 attempt 的未知用量伪造成零 |

### 9.3 正常与重试主线

```text
业务阶段调用统一执行器
-> 登记 model_call_count + 1
-> attempt 1 调用 SDK（SDK 自身 max_retries=0）
   -> 成功：记录 attempt 1，返回响应给原业务解析/校验
   -> 失败：分类 -> 重试决策 -> 记录失败 attempt
      -> 不重试：重新抛出本次原异常
      -> 已安排重试：等待 -> attempt 2
         -> 成功：记录 attempt 2，返回响应；成本完整性仍为 false
         -> 失败：记录 attempts_exhausted，重新抛出第 2 次原异常
-> 原业务层继续执行既有 JSON/SQL/业务校验或公共 502/503 映射
```

重试发生在取得正常模型响应之前。因此模型已经正常返回后的 JSON 解析失败、SQL 安全拒绝和业务字段校验失败不会重新进入这个循环。

## 10. 初始验证矩阵

1. 第一次成功：只尝试一次，不 sleep；
2. 连接异常后成功：失败一次、安排退避、第二次成功；
3. timeout 后成功：请求成功但成本完整性为 false；
4. 429 后成功：按合同有限重试；
5. 500/503 持续失败：达到最大尝试次数后抛出最后一次原异常；
6. 400/401/402/403/404/422：一次后立即停止；
7. 未知异常：默认不重试；
8. 模型成功但 JSON/SQL 校验失败：不触发传输重试；
9. 日志不含异常原文、Key、Prompt、模型输出、SQL 或连接信息；
10. 真实 Compose 正常路径和项目全量回归通过。

## 11. 明确不做

- 熔断器、应用层限流、队列和后台补偿；
- 多模型路由、供应商切换和降级模型；
- 无限重试或跨请求重试；
- 全链路硬 deadline/cancellation；
- async 全面改造；
- 用真实错误 Key、余额耗尽或供应商压测制造失败；
- 因模型内容、JSON、SQL 或业务结果不理想而自动重试。

## 12. 参考资料

- [DeepSeek 官方错误码](https://api-docs.deepseek.com/zh-cn/quick_start/error_codes/)：400、401、402、422、429、500、503 的原因与处理方向；
- [DeepSeek 官方限速与隔离](https://api-docs.deepseek.com/zh-cn/quick_start/rate_limit/)：当前并发限制、429 和非流式 keep-alive 行为；
- 本地 OpenAI SDK `2.44.0`：`openai/_constants.py` 和 `openai/_base_client.py` 的实际默认 timeout、重试范围、Retry-After 与退避实现。

## 13. 当前实施与验证记录

- 用户已完成纯失败分类核心第一版，并理解模块级状态码映射为什么不能放入 `StrEnum` 类体；Agent 已完成机械优化和测试；
- `AppSettings` 已加入四类 timeout、最大尝试次数和退避配置校验；`AppRuntime` 已显式创建 HTTPX timeout、关闭 SDK 重试并创建应用重试策略；
- 问题解析、SQL 生成和线索草稿三个生产调用点已经统一接入应用重试策略；
- 自动化已覆盖分类矩阵、Retry-After、退避预算、首次失败后成功、次数耗尽、不可重试立即停止、安全日志、成本完整性及最终公共 502/503 映射；
- Compose 配置展开检查通过；标准环境从无运行容器完成镜像重建和 `db -> db-init -> api` 启动；live/ready 均为 200；
- 固定 request ID 的真实线索草稿正常调用返回 200，调用日志为 `attempt 1 / max 2`，请求汇总为 `model_call_count=1`、`model_attempt_count=1`、`model_retry_count=0`；
- 显式连接 Compose 数据库后的最新项目全量回归为 `736 passed, 3 warnings in 8.39s`；两项 cache warning 来自当前 Agent 沙箱无法写仓库 `.pytest_cache`，另有一项既有 Starlette/httpx 弃用提醒；
- 用户已理解实现主线并读取代表性正常/故障日志，U4 至 U6 分组复盘及 U1 至 U3 修正后通过项回归已经完成；README、环境与 Git 随本 Unit 验收收束。

### 13.1 可控重试恢复证据

2026-09-02 使用本地确定性替身运行一次 `question_parsing` 逻辑调用：第一次人工抛出 `APIConnectionError`，第二次返回带完整 usage 的模拟正常响应。该验证不访问 DeepSeek、不读取真实 Key、不产生供应商费用，但经过与生产相同的分类、Plan、sleep、attempt 日志和请求累计代码。

| 证据层 | attempt 1 | attempt 2 / 请求汇总 |
| --- | --- | --- |
| 状态 | `failed` | `succeeded` |
| 失败原因 | `connection_error` | 无失败原因 |
| 重试决定 | `scheduled` | 成功后直接返回 |
| 退避 | `670ms / policy_backoff` | 实际日志时间相差约 675ms |
| Token/成本 | 无正常 usage，成本未知 | 已知 `1000/200/1200` Token，已知成本小计 `0.00081200 CNY` |
| 请求级结论 | 同一 `request_id`、同一业务阶段 | `model_call_count=1`、`model_attempt_count=2`、`model_retry_count=1`；两项完整性均为 `false` |

第二次 attempt 自身取得完整 usage，所以该条成功 attempt 的 `cost_estimate_complete=true`；整个请求包含第一次未知 attempt，因此请求级 `cost_estimate_complete=false`。attempt 日志的 `duration_ms` 只统计该次网络调用，不包含随后退避；请求总耗时包含退避。

### 13.2 公共失败边界回归

| 场景 | 内部证据 | 公共结果 | 泄露检查 |
| --- | --- | --- | --- |
| 线索草稿连接异常连续两次 | `connection_error -> scheduled -> attempts_exhausted` | HTTP 502，固定 `调用大模型服务失败` | 不返回供应商地址或异常原文 |
| 智能问数问题解析连接异常连续两次 | 同一请求汇总 `1/2/1`，完整性为 false | HTTP 503，`question_parsing_failed` | 不返回内部连接信息或供应商地址 |

供应商对应用返回的 401 表示应用自身的 DeepSeek 凭据失败，不能原样映射成调用本 API 用户的 401。内部记录 `authentication_failed + non_retryable`，公共层仍返回对应模型功能暂不可用的通用 502/503。

### 13.3 分组复盘暴露的定义缺口与补强结果

第一轮正常链中，用户能够准确判断两次逻辑调用、两次 attempt、零次 retry 和 request ID 关联。恢复链首次主动提取暴露：`model_usage_complete`、`cost_estimate_complete` 的统计对象和 `model_retry_count` 的计数时机尚未真正建立，容易用“最终业务成功”倒推观测事实完整，并把已安排重试误当成尚未发生 retry。后续定点补强以以下口径为准：

- 业务成功只表示最终取得了可继续处理的响应，不证明此前失败 attempt 的用量或费用为零；
- `model_usage_complete` 判断本请求内每个已观测 attempt 的供应商 usage 是否都已知；
- `cost_estimate_complete` 判断每个已观测 attempt 是否都有按当前价格合同可完整估算的成本；
- `scheduled` 只表示已安排下一次尝试，`model_retry_count` 统计 `attempt_number > 1` 的实际后续 attempt；当前实现随该 attempt 的成功或失败 observation 加入请求累计器时增加。

U4 至 U6 主线和 U1 至 U3 的“修正后通过”项目已完成主动回归。用户能够稳定解释正常 `2/2/0` 链、失效 Key 的健康边界与公共 503、代码变更需要 rebuild/recreate、配置变更只需 recreate、db-init 启动门禁、read timeout 的静默窗口和 Compose 项目网络隔离。本轮仍出现以下需要在 Stage4 总复习再次主动提取的精度点：

- 恢复链一度把三条 attempt 日志判断为两条，并把 `2/3/1` 判断为 `2/3/0`；经定义与计数时机补强后已理解；
- 一度用最终业务成功推导用量和成本完整，现已能区分业务结果与观测事实完整性；
- 一度认为容器 restart 后进程内 Settings、缓存和 Runtime 仍保留，现已校正为进程内对象全部重建，真正未更新的是旧容器创建时固化的环境；
- 数据库中断场景曾在 ready 503/500 间犹豫，且不清楚 Session 可惰性创建、通常到首次数据库 I/O 才取连接并失败；现已完成定点补强；
- 一度把 SDK 内部重试说成服务商内部重试；现已区分客户端 SDK 重试、项目应用层重试和不透明的服务商内部处理；
- Compose 端口回归中能够解释网络隔离和容器间 `db:5432`，但一度把 Mac 客户端地址写成 `db:25432`；现已校正为宿主机使用 `127.0.0.1:25432` 或 `localhost:25432`。

这些项目均属于精度与迁移表达需要继续巩固，不推翻当前对象关系和完整主线已建立的结论，也不要求在 U6 内反复背诵；Stage4 总复习将再次通过场景题检查。

### 13.4 U4 至 U6 完整链面试口条

> 项目先用纯 ASGI Middleware 为每个 HTTP 请求校验或生成 request ID，并通过 ContextVar 把它传到深层服务；请求结束时读取规范化路由和 request.state 中的业务结果，只按白名单输出结构化日志，避免记录 Prompt、原始问题、模型输出、SQL、Key 和连接串。每个业务阶段调用模型时都经过统一执行器：一次业务阶段算一个 logical call，执行器逐次记录真实 attempt。供应商正常返回的 usage 是 Token 事实，项目再按带版本的价格快照估算成本；估算用于工程分析，不等于最终账单。U6 把 SDK 的黑盒重试关闭，由应用按显式 timeout、失败分类、最大两次尝试和 Retry-After/退避预算决定是否重试。每次失败先分类，再由 Plan 结合剩余次数和等待预算决定实际动作，并在同一个 request ID 下记录原因、attempt 序号、决定和等待。暂时故障后重试成功可以继续业务，但失败 attempt 没有 usage 时，请求只能保留已知成本小计，完整性仍为 false；不可重试或重试耗尽时重新抛出原异常，由既有业务边界映射成安全的通用 502 或受控 503，内部原因不直接暴露给调用方。

## 14. 用户验收与正式结论

- 开始日期：2026-08-30；
- 验收日期：2026-09-03；
- 投入时长：用户无法准确评估；学习过程跨越多日且中间休息两天，不做推算；
- 当前能量：8/10；
- 个人感受：没有特别需要补充的感受；以往觉得不稳定的内容经过本轮再次巩固后，用户重新建立了信心；
- 后续安排：本轮修正后通过的精度点已记录，Stage4 总复习再次主动回归，不要求当前反复背诵。

用户于 2026-09-03 正式确认 S4-U6 验收通过。U6 已形成以下闭环：

- SDK 黑盒重试已关闭，四类单 attempt timeout、失败分类、实际重试 Plan、最多两次尝试和退避预算均为显式合同；
- 三个生产模型调用点统一接入同一执行器，每个 attempt 都能由 request ID、业务阶段和尝试序号关联；
- 正常、暂时失败后成功、不可重试立即停止、尝试耗尽、公共 502/503 和安全日志均有自动化证据；
- 重试恢复不会把未知失败 attempt 的 Token 或费用伪装成零，业务成功和成本完整性明确分离；
- 真实 Compose 正常链、确定性故障链、项目全量回归、学习笔记和第二组主动复盘均已完成。
- 验收后执行普通 Compose `down`，标准 API、db-init、DB 容器和项目网络均已删除；未使用 `--volumes`，命名卷 `yitai-leadcare-ai-u3_postgres_data` 已复查仍然存在。

因此 S4-U6“显式超时、有限重试与失败回归”正式验收通过。该结论不表示项目已经实现硬性端到端 deadline、熔断、限流、队列补偿、多供应商切换或长期监控平台。
