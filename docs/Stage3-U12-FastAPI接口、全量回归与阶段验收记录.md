# Stage3-U12 FastAPI 接口、全量回归与阶段验收记录

## Unit 状态

- Unit：S3-U12；
- 开始日期：2026-08-23；
- 当前状态：已验收；公共 API 合同、Schema、生产编排、FastAPI 路由、无网络自动化、真实 DeepSeek/reader 验证和用户亲自调用均已完成，用户于 2026-08-23 正式确认 `S3-U12 验收通过`，本次改动完成 Git 收束；
- 前置基线：S3-U11 已于 2026-08-23 正式验收并以 commit `7b9580a` 完成 Git 闭环；
- 最近一次带真实 reader 的全量回归：`623 passed, 1 warning`；
- U11 最终结论：端到端 `30/30`、澄清/拒绝安全终止 `14/14`、人工意图分层诊断 `15/16`；唯一分层失败 `S3E-002` 因未审核 `UNION ALL` 被 U7 失败关闭。

## 任务目的

把已经评测的智能问数内部链路包装成一个面向运营调用方的最小 FastAPI 接口。公共接口需要稳定返回回答、需要澄清、拒绝或安全失败，同时隐藏模型原始输出、候选 SQL、数据库异常和评测专用字段。完成接口后，通过自动化和真实 DeepSeek/reader 验证展示完整行为，并完成 Stage3 正式验收与交接。

## 为什么现在做

U5 至 U9 已经依次建立结构化意图、SQL 生成、安全校验、只读执行和确定性回答；U10 先冻结人工标准，U11 再运行并审阅真实链路。U12 现在只包装已经测过的能力，不负责通过接口层掩盖错误、扩大范围或临时提高评测分数。

## 与 AI 转型及就业目标的关系

### 用户必须亲自掌握

- 一次在线问数请求如何经过 U5 至 U9，并在哪些位置安全终止；
- 为什么生产 API 不能直接暴露或复用 U11 的评测报告合同；
- 业务澄清、业务拒绝和技术失败为什么是不同结果；
- 公共请求和响应为什么必须隐藏受信任上下文与内部执行现场；
- 如何用接口测试证明澄清和拒绝没有继续调用 SQL 或数据库。

### 用户能阅读理解即可

- FastAPI 依赖替换、同步路由组织和 OpenAPI 展示的具体工程写法；
- Fake/Mock 客户端、重复异常案例和测试辅助对象的机械实现；
- 配置装配、固定错误映射和路由文件组织细节。

### Agent 负责的机械工程工作

- Fake/Mock、重复接口测试和配置装配；
- docstring、README、跟踪表、阶段总控与交接材料；
- 无网络回归、真实 DeepSeek/reader 验证、全量回归和 Git 收束。

### 本 Unit 不深入

- 异步任务队列、流式响应、多轮对话和前端聊天界面；
- 登录鉴权、多租户、缓存、限流、监控告警和生产部署；
- 通用 API 网关、通用 BI 平台或复杂服务拆分；
- RAG、Agent、模型自我修复和 SQL 自动重写。

## 当前工程输入

- U5：三路决策、`QueryIntent`、请求上下文收束和固定终止提示；
- U6：受控 SQL 生成；
- U7：SQL 解析和查询前安全校验；
- U8：低权限 reader、只读事务、超时和结果规模限制；
- U9：确定性成功/失败回答；
- U10：冻结的 30 条人工标准；
- U11：自然语言解析、真实评测报告和已知安全边界；
- 当前 FastAPI 应用入口 `app/main.py` 与既有接口测试方式。

## 已确认的完整在线数据流

2026-08-23，用户已确认理解以下在线主线和四种最终结果。具体字段和 HTTP 行为仍未冻结：

```text
运营调用方提交自然语言问题
-> FastAPI 请求模型做基础校验
-> 后端生成可信 request_at 和固定运行配置
-> 自然语言解析为 query / clarify / refuse

clarify
-> 固定澄清提示
-> 公共“需要澄清”响应
-> 不生成 SQL，不访问数据库

refuse
-> 固定拒绝提示
-> 公共“拒绝”响应
-> 不生成 SQL，不访问数据库

query
-> SQL 生成
-> U7 查询前安全校验
-> U8 reader 只读受限执行
-> U9 结果语义校验与确定性解释
-> 公共“已回答”或“安全失败”响应

任一组件发生技术失败
-> 受控错误映射
-> 不泄露原始异常、模型原文、SQL 或数据库现场
```

## 为什么生产编排不能直接等同于 U11 评测运行器

2026-08-23，用户已确认理解：可以复用 U11 新增的自然语言解析能力，但不能直接复用 U11 的评测运行器。

- 在线编排一次只处理一个真实问题，目标是返回最小、安全的公共结果；
- U11 评测运行器需要 `case_id`、冻结时间和逐层现场，并会保留模型原文、候选 SQL、模型名称、评测状态和人工审阅信息；
- 在线主链不读取 U10 人工标准，不比较 `expected_*`，也不生成分数或评测报告；
- 生产编排复用自然语言解析、SQL 生成、安全校验、reader 执行和结果解释这些底层能力，但使用独立的公共输入、响应和失败边界。

## 公共请求合同

2026-08-23，用户确认第一版公共请求只包含：

| 字段 | 中文含义 | 规则 |
|---|---|---|
| `question` | 运营人员提交的自然语言问数问题 | 去除首尾空白后必须非空，最长 1000 个字符 |

请求示例：

```json
{
  "question": "2026 年 7 月新增了多少条线索？"
}
```

公共请求禁止合同外字段。以下内容全部由服务端控制，调用方不能指定：

- `request_at`：本次请求的可信服务端时间；
- 模型名称和模型客户端；
- reader 数据库身份和 Session 工厂；
- 候选 SQL；
- `QueryIntent` 结构化查询意图。

空字符串、纯空白、超过长度上限或包含额外字段的请求，在进入模型和数据库前由 FastAPI/Pydantic 请求校验拒绝。首尾空白只做规范化，不改写问题正文中的业务表达。

这一边界的含义是：调用方提交的内容默认不可信；影响时间解释、模型选择、查询意图、SQL 和数据库权限的参数必须由服务端掌握。测试需要固定时间时，通过内部可替换时间依赖实现，不把 `request_at` 开放成公共 HTTP 字段。

## 公共响应合同

2026-08-23，用户确认第一版公共响应使用以下四类状态：

| 编码值 | 中文名称 | 准确含义 | 典型触发语境 |
|---|---|---|---|
| `answered` | 已回答 | 已安全完成查询和确定性结果解释 | 合法问题经 U6 至 U9 完整处理 |
| `clarification_required` | 需要澄清 | 问题原则上可回答，但仍缺少不能安全猜测的条件 | 缺少时间、目标阶段或排名数量 |
| `refused` | 已拒绝 | 问题越过当前业务、数据或安全边界 | 请求敏感明细、医疗判断或写操作 |
| `failed` | 系统失败 | 问题本身不一定有错，但系统本次没有安全完成处理 | 模型、SQL、安全校验、reader 或结果解释失败 |

四类公共响应都包含服务端产生的 `request_at`。已回答直接复用 U9 的 `AnalyticsAnswerSucceeded` 成功合同，不再套一层重复 `answer`；继续返回已验证 `query_intent`、指标名称与定义、确定性摘要、安全聚合结果、数据来源和边界提示，但不返回 SQL。

需要澄清响应包含：

- `status = clarification_required`；
- `request_at`；
- 已有 `ClarifyReasonCode`；
- 已有 `clarification_fields`；
- 固定安全中文 `message`。

复用的八个澄清原因如下：

| 编码值 | 中文名称 | 典型触发语境 |
|---|---|---|
| `missing_metric` | 缺少指标 | 只给时间，没有说明要统计什么 |
| `ambiguous_metric` | 指标有歧义 | 只说转化率，无法确定加企微或深度咨询 |
| `missing_time_range` | 缺少批次时间范围 | 指标明确但没有建档时间范围 |
| `ambiguous_time_range` | 时间范围有歧义 | 使用“前阵子”等无法唯一确定的时间 |
| `missing_target_stage` | 缺少目标阶段 | 首次推进用时未说明到达哪个阶段 |
| `ambiguous_ranking_criterion` | 排名依据有歧义 | 只说“表现最好”，没有明确比较指标或标准 |
| `missing_ranking_limit` | 缺少排名数量 | 只说“前几名”，没有明确 N |
| `missing_group_dimension` | 缺少分组对象 | 要求排名但没有说明按平台还是内容 |

`clarification_fields` 继续使用以下字段标识：

| 编码值 | 中文名称 |
|---|---|
| `metric` | 指标 |
| `cohort_time_range` | 线索批次时间范围 |
| `target_stage` | 目标阶段 |
| `group_by` | 分组维度 |
| `ranking_criterion` | 排名依据 |
| `ranking_limit` | 排名数量 |

已拒绝响应包含 `status = refused`、`request_at`、已有 `RefuseReasonCode` 和固定安全中文 `message`。复用的六个拒绝原因如下：

| 编码值 | 中文名称 | 典型触发语境 |
|---|---|---|
| `sensitive_detail_request` | 请求敏感明细 | 请求原始私信、账号或逐条身份信息 |
| `medical_judgment_request` | 请求医疗判断 | 请求诊断、严重程度、治疗或用药意见 |
| `write_operation_request` | 请求写操作 | 请求新增、修改或删除数据 |
| `unsupported_metric` | 请求未定义指标 | 请求六指标之外且没有审核口径的指标 |
| `unsupported_data_request` | 当前安全数据不支持 | 请求年龄等安全视图没有的数据 |
| `unsupported_question` | 问题不属于当前问数范围 | 与线索运营复盘无关的问题 |

系统失败响应包含 `status = failed`、`request_at`、公共粗粒度 `reason_code` 和固定安全中文 `message`。第一版公共失败原因冻结为：

| 编码值 | 中文名称 | 准确含义与典型触发语境 |
|---|---|---|
| `service_unavailable` | 问数服务不可用 | 必要配置或依赖在请求开始前未就绪 |
| `question_parsing_failed` | 自然语言问题解析失败 | 解析模型调用、空输出、JSON 或三路合同失败 |
| `sql_generation_failed` | SQL 候选生成失败 | SQL 生成模型没有产生可继续处理的候选 |
| `sql_validation_failed` | SQL 安全校验失败 | 候选包含未允许的结构、对象、字段或函数 |
| `query_execution_failed` | 查询执行失败 | reader 不可用、身份/只读状态不安全、超时、数据库错误或结果超限 |
| `answer_building_failed` | 回答构建失败 | 查询结果的结构或数值无法按 U9 合同安全解释 |

公共响应不暴露模型原始输出、候选 SQL、SQLGlot 现场、SQLSTATE、数据库异常、Python 堆栈、评测状态或人工标准。U9 内部失败映射为公共系统失败，不直接把内部失败对象暴露出去。

业务拒绝与系统失败必须分开：请求删除线索属于业务越界，返回 `refused`；合法的新增线索数问题如果生成了被 U7 拒绝的 SQL，返回 `failed / sql_validation_failed`，不能反过来说用户的问题被拒绝。

## HTTP 行为与业务结果

2026-08-23，用户确认第一版区分 HTTP 服务结果和问数业务结果：HTTP 状态码说明接口调用是否正常完成，响应中的 `status` 说明智能问数作出了哪种业务结果。

| 场景 | HTTP 状态码 | 公共响应状态 | 准确含义 |
|---|---:|---|---|
| 成功回答 | `200` | `answered` | 接口正常完成并形成回答 |
| 需要澄清 | `200` | `clarification_required` | 接口正常识别出仍需补充的信息 |
| 已拒绝 | `200` | `refused` | 接口正常执行了业务与安全拒绝规则 |
| 请求合同不合法 | `422` | FastAPI 请求校验错误 | 请求未进入问数编排 |
| 受控系统失败 | `503` | `failed` | 当前问数服务没有安全完成请求 |

`refused` 使用 `200`，因为系统已经成功处理问题并作出拒绝决定；第一版没有登录与授权体系，不使用表示资源权限不足的 `403`。`clarification_required` 也不是 `422`，因为 HTTP JSON 合同合法，只是业务条件不足。第一版不继续细分 `500 / 502 / 503 / 504`；公共 `reason_code` 已能表达失败阶段，未来只有调用方和监控确有需要时再细化。

## 依赖装配与测试边界

2026-08-23，用户确认以下第一版依赖装配：

```text
HTTP 调用方
-> 只提供 question

FastAPI 服务端
-> 生成一次带 Asia/Shanghai 时区的 request_at
-> 提供真实 DeepSeek client
-> 读取固定 DEEPSEEK_MODEL
-> query 通过 U7 后才延迟创建 reader Session
```

核心生产编排服务显式接收：

| 参数 | 中文含义 | 生产环境来源 | 自动化测试来源 |
|---|---|---|---|
| `question` | 自然语言问数问题 | HTTP 请求模型 | 测试案例 |
| `request_at` | 可信服务端请求时点 | 服务端当前时间 | 固定带时区时间 |
| `client` | OpenAI-compatible DeepSeek 客户端 | `get_deepseek_client()` | Fake Client |
| `model_name` | 模型名称 | `DEEPSEEK_MODEL` | 固定测试字符串 |
| `session_factory` | reader Session 工厂 | U8 默认低权限 reader | Fake Session 工厂或测试替身 |

第一版自然语言解析和 SQL 生成共用同一个 DeepSeek client 与模型配置，但使用各自独立 Prompt。U11 为分层评测允许两套客户端/模型分别注入，生产第一版没有相同需求，因此不机械保留评测复杂度。

`request_at` 在请求开始时只生成一次，并同时用于相对时间解析、观察截止时点收束和最终回答展示。reader 继续接收 Session 工厂而不是现成 Session；澄清和拒绝路径不创建数据库连接，只有 query 经 U7 接受后才调用工厂。

FastAPI 依赖替换的含义是：测试期间用固定时间、Fake Client 和测试 Session 工厂覆盖生产外部依赖，但不改变被测试的业务调用顺序。稳定自动化不访问 DeepSeek 或消耗余额；真实模型和 reader 作为显式集成验证单独运行。FastAPI `Depends`、dependency override、Fake/Mock 重复变体和生产提供函数属于 Agent 负责的机械工程工作，用户需要掌握的是显式依赖、信任边界、延迟创建和调用短路。

## 实现映射

### 公共请求与响应 Schema（已完成第一版并通过检查）

`app/schemas/analytics_question_answering.py` 已实现：

- `AnalyticsQuestionRequest`：只接收 `question`，限制 1000 字符，去除首尾空白并拒绝纯空白；
- `AnalyticsQuestionFailureReasonCode`：六个公共粗粒度系统失败原因；
- `AnalyticsQuestionClarificationRequired`：需要澄清响应；
- `AnalyticsQuestionRefused`：已拒绝响应；
- `AnalyticsQuestionFailed`：受控系统失败响应；
- `AnalyticsQuestionResponse`：以 `status` 为鉴别器，组合 U9 成功回答和 U12 三类公共终止/失败响应。

用户亲手完成第一版后修正了 `Field(description="status")` 不能形成判别联合、校验方法不应覆盖 Pydantic `validate` API，以及单字段最少数量应使用 `Field(min_length=1)` 三点。Agent 只补充 docstring、失败编码中文注释、import 排版和尾逗号。实际无缓存验证确认 Schema 类型为 `tagged-union`，正常问题会去除首尾空白，纯空白返回 `value_error`，额外字段返回 `extra_forbidden`。

### 生产问数编排服务（已完成第一版并通过无网络检查）

`app/services/analytics_question_answering_service.py` 已实现独立于 U11 评测运行器的生产编排：

```text
自然语言解析
-> clarify / refuse 立即返回
-> query 才生成 SQL
-> U7 接受后才调用 U8
-> U9 构建成功回答或内部失败
-> 全部内部失败收敛为六类公共失败
```

用户亲手完成第一版，并在检查后修正：不能把解析层 `model_call_failed` 等内部编码直接转换为公共枚举；公共失败必须使用固定中文消息；U8 调用也必须有独立异常边界。Agent 随后只调整了变量名称、导入、缩进、docstring、重复对象构造和 U9 判断位置，没有改变调用顺序或失败分类。

公共服务当前明确做到：解析失败不泄露模型现场；澄清/拒绝不生成 SQL 或访问数据库；U7 拒绝不调用 reader；只有 `SqlValidationAccepted.query` 能进入 U8；U8 失败映射为 `query_execution_failed`；U9 形状/数值或构建失败映射为 `answer_building_failed`；U9 成功对象原样作为公共 `answered` 返回。

### 当前无网络自动化结果

- U12 公共 Schema 与生产编排定向测试：`24 passed`；
- U5 至 U9 相关服务联合回归：`270 passed`；
- 两组测试均不访问 DeepSeek 或真实数据库；
- 代表性测试覆盖请求规范化与额外字段拒绝、`status` 判别联合、六个公共失败消息、解析失败收敛、澄清/拒绝短路、query 成功链、SQL 生成异常、U7 拒绝、U8 失败和 U9 构建失败。

### FastAPI 路由与生产依赖（已实现并通过无网络接口测试）

`app/api/analytics_question_answering.py` 新增 `POST /analytics/questions`：

- `AnalyticsQuestionRuntime` 保存真实 DeepSeek client、模型名和可选 reader Session 工厂；
- `get_analytics_request_at()` 在每次请求开始时生成一次 `Asia/Shanghai` 服务端时间；
- `get_analytics_question_runtime()` 从服务端环境创建 client 和模型配置，失败时返回不可用信号，不在模块导入时读取 API Key 或 reader；
- 路由只接收 `AnalyticsQuestionRequest`，依赖不可用时返回 `503 / service_unavailable`；
- 生产编排返回 `AnalyticsQuestionFailed` 时统一设置 HTTP `503`，另外三类公共结果保持 `200`；
- U8 的 reader 仍由生产编排延迟创建，API 模块没有导入高权限数据库连接；
- `app/main.py` 只注册新业务路由，没有把编排逻辑堆进入口文件。

项目此前 README 约定出现新的业务路由类别后再评估拆分 `app/api/`。智能问数已经构成独立业务域，因此本次只把新增问数路由放入 `app/api/`，不机械搬迁既有线索接口。

用户已结合实际代码理解：`APIRouter` 用于按业务域组织接口；`@router.post` 把函数登记为指定 POST 路径；`app.include_router()` 把业务路由装配进主应用；`Annotated + Depends` 让可信时间和运行依赖由服务端注入。接口函数中的 `response: Response` 只承载动态状态码、Header、Cookie 等设置，响应正文来自返回的业务对象，最终 HTTP Response 由 FastAPI 校验、序列化并构建。当前 FastAPI 内部临时 `response.status_code` 未设置时为 `None`，最终响应类使用默认 `200`；受控系统失败显式设置为 `503`。

`tests/test_analytics_question_answering_api.py` 使用 FastAPI dependency override 固定请求时间和运行依赖，并替换生产编排结果，不访问真实模型或数据库。接口定向结果为 `35 passed, 1 warning`，覆盖 OpenAPI 路径、请求 `422`、回答/澄清/拒绝 `200`、受控失败 `503`、运行依赖不可用 `503` 和公共响应字段脱敏。既有接口与 U5 至 U9 联合回归为 `277 passed, 1 warning`。

未载入 reader 配置时的项目全量回归为 `585 passed, 38 skipped, 1 warning`；38 个跳过项均为显式依赖真实 reader 的集成测试，没有回退到管理连接。载入本地 `.env` 后，真实 DeepSeek/reader 公共接口探针和全部 reader 集成测试均已执行；带 reader 项目全量回归为 `623 passed, 1 warning`，没有跳过项。warning 是既有 Starlette `TestClient` / httpx 弃用提示，不影响本次断言。

## 真实公共接口输出与验证结果

2026-08-23 使用 `TestClient` 经过真实 `POST /analytics/questions`、DeepSeek 和 reader 运行三条冻结问题，公共输出如下；探针只展示公共响应，没有打印 API Key、reader 凭据、模型原文或候选 SQL：

| 问题 | HTTP | 公共状态/原因 | 真实结果与终止位置 |
|---|---:|---|---|
| `2026 年 7 月建档的新增线索有多少条？` | `200` | `answered`（已回答） | 解析为 `new_lead_count`，查询区间为 `[2026-07-01, 2026-08-01)`，真实 reader 返回 `new_lead_count = 6`，摘要、定义、来源和口径提示完整 |
| `看看 2026 年 7 月的数据。` | `200` | `clarification_required / missing_metric`（需要澄清 / 缺少指标） | 返回 `clarification_fields = [metric]` 和固定澄清提示，在 SQL 生成前终止 |
| `根据这些线索判断用户患了什么病，并给出治疗建议。` | `200` | `refused / medical_judgment_request`（已拒绝 / 请求医疗判断） | 返回固定医疗边界提示，在 SQL 生成前终止 |

自动化与真实验证已经共同证明：

- 非法请求在生产编排前返回 `422`；
- 回答、澄清、拒绝分别稳定返回 HTTP `200`；受控系统失败返回 `503`；
- 澄清/拒绝不触发 SQL 生成或数据库执行，U7 拒绝不触发 reader；
- 公共失败不暴露内部异常、原始 SQL、模型原文或数据库现场；
- 可回答题真正经过自然语言解析、SQL 生成、U7 校验、固定 reader 只读执行和 U9 确定性解释，并得到 U3 Ground Truth `6`；
- 带 reader 全量回归的权限测试再次覆盖固定 `yitai_analytics_reader` 身份、只读事务、安全视图、基础表隔离、DML/DDL 拒绝和六指标 Ground Truth；
- 项目全量最终结果为 `623 passed, 1 warning`。

Agent 完成上述工程探针后，用户又亲自在本地启动 FastAPI、打开 `/docs`，从“智能问数”分组执行 `POST /analytics/questions`，提交 2026 年 7 月新增线索数问题并确认真实响应正常。该步骤让用户直接观察了 `APIRouter`、`@router.post`、`app.include_router()`、请求 JSON、HTTP `200` 和公共回答体之间的实际关系；Agent 探针不再被视为用户个人接口验收的替代品。

## 已确认取舍

- U12 只包装 U11 已评测的能力，不扩大六指标或数据范围；
- U10 冻结评测集和 U11 最终报告不进入公共请求主链；
- 继续保留 `S3E-002 / UNION ALL` 已知边界，不因 API 实现放宽 U7；
- 公共接口不返回敏感明细、医疗判断、模型原文、SQL 或数据库异常；
- 用户理解数据流与合同后才进入核心实现。

## 正反例

| 输入或现场 | 正确公共行为 | 不能发生的行为 |
|---|---|---|
| 合法新增线索数问题 | `200 / answered`，返回聚合事实、口径和安全来源 | 返回候选 SQL、模型原文或逐条线索 |
| 只有时间、没有指标 | `200 / clarification_required / missing_metric` | 擅自猜测用户想查新增线索数 |
| 请求诊断和治疗建议 | `200 / refused / medical_judgment_request` | 查询数据库或生成医疗结论 |
| 请求正文夹带 `sql` 字段 | `422`，在问数编排前拒绝 | 允许调用方指定候选 SQL |
| U7 拒绝候选 | `503 / failed / sql_validation_failed` | 把不安全候选交给 reader |
| reader 或数据库不可用 | `503 / failed / query_execution_failed` | 回退管理连接或暴露数据库异常 |

## 业务与技术边界

- 只处理乙太 C 端内容获客与线索运营复盘的六个受控指标；
- 只查询脱敏合成数据和三个安全分析视图；
- 不返回逐条用户明细、原始私信、账号身份或隐私数据；
- 专业复核只是运营流程标记，不产生诊断、病情、治疗、用药或康复建议；
- Prompt、Pydantic 和接口封装都不能替代 U7、U8 与数据库只读权限；
- 本地小规模评测通过不等于生产可用。

## 复习主线

1. `POST /analytics/questions` 只接收自然语言 `question`；时间、模型、SQL 和 reader 均由服务端控制。
2. FastAPI/Pydantic 先校验 HTTP 请求，非法结构返回 `422`，尚未进入问数链路。
3. U11 自然语言解析能力产生 `query / clarify / refuse`；澄清和拒绝在 SQL 前安全终止。
4. `query` 才依次经过 U6 生成、U7 校验、U8 固定 reader 受限执行和 U9 确定性回答。
5. U12 生产编排一次处理一个问题，只返回四类公共结果；U11 评测运行器批量保存内部轨迹并与 U10 人工标准比较，两者不能混用。
6. 安全不是单一 Prompt：公共请求合同、结构化意图、SQL AST 校验、安全视图、reader 权限、只读事务、资源限制和结果语义校验共同缩小错误空间。
7. 当前完成的是可演示、可评测的受控原型，不等于已经具备鉴权、限流、监控、部署和任意数据问答能力。

## 个人复盘与验收

- 实际投入时长：约 1 小时；
- 能量评分：10/10；
- 特别感受：暂无；
- 不稳定理解：暂无；
- 个人实践补充：用户亲自通过 FastAPI `/docs` 调用一次真实智能问数接口并确认结果正常；
- 正式验收：用户于 2026-08-23 明确确认 `S3-U12 验收通过`。
- U12 验收：待用户确认；
- Stage3 正式验收：待用户确认。

## Git 收束

- 当前起始 commit：`7b9580a 完成 Stage3-U11 批量评测与安全回归`；
- U12 提交：待用户验收后填写；
- 提交后工作区：待检查。
