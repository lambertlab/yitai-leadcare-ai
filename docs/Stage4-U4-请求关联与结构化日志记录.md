# Stage4-U4 请求关联与结构化日志记录

> 状态：已于 2026-08-28 获用户正式验收。请求关联、结构化日志、智能问数业务结果接线、自动化、真实 Compose 请求、敏感信息扫描、U1 至 U3 延迟复习和全量回归均已完成；Git 由本次 Unit 提交收束。

## 1. 任务目的

为每次 HTTP 请求建立可关联的身份，并用机器可解析、对人可解释的稳定字段记录请求结果，让本地 Compose 环境能够回答：

- 这是哪一次请求；
- 请求何时进入和完成；
- 返回了什么 HTTP 状态与业务结果；
- 总共花了多久；
- 失败发生在哪个受控层次；
- 日志有没有泄露密钥、Prompt、SQL、模型原文或业务隐私。

U4 不新增 AI 业务能力。它为 U5 的模型调用观测和 U6 的超时、重试与失败回归提供统一请求骨架。

## 2. 与 AI 转型和就业目标的关系

AI 应用后端的模型调用通常比普通纯计算接口更慢、更贵，也更容易受到外部网络和供应商状态影响。只看到客户端收到 `503`，无法回答究竟是请求校验、模型解析、SQL 安全校验、reader 执行还是其他内部环节失败。

本 Unit 训练的是“能够交付和排障一个 AI 应用后端”的基础能力，不要求用户成为日志平台工程师或 SRE。

## 3. 掌握深度与分工

### 用户必须亲自掌握

- 普通文本日志、结构化日志和请求关联 ID 分别解决什么问题；
- 请求 ID 如何从请求入口传播到响应和同一次请求的日志；
- 哪些字段可以记录，哪些敏感内容禁止记录；
- HTTP 状态、业务结果和失败层不是同一个概念；
- 如何从一组容器日志定位一条真实请求。

### 用户能阅读理解即可

- JSON Formatter 的具体 API；
- FastAPI/Starlette 中间件模板；
- `ContextVar` 的底层机制和异步调度细节；
- pytest 日志捕获和并发测试夹具。

### Agent 负责的机械工程工作

- Formatter、中间件与上下文辅助的重复样板；
- 并发隔离、异常变体和敏感字段扫描测试；
- Compose 日志采集、文档整理和已确认范围的 Git 收束。

### 本次明确不深入

- ELK、OpenSearch、Loki 等集中日志平台；
- OpenTelemetry 与跨服务分布式 Trace；
- Prometheus/Grafana 指标平台；
- 日志长期存储、索引设计、告警和容量治理；
- Python `logging` 的全部扩展 API。

## 4. 启动审计事实

### 4.1 当前已有

- Uvicorn 默认访问日志：能看到客户端、HTTP 方法、路径、协议版本和状态码；
- `app/core/logging_config.py`：早期命令行脚本使用的简单 `logging.basicConfig`；
- 智能问数公共接口：已有 `answered`、`clarification_required`、`refused` 和 `failed` 等受控公共结果；
- FastAPI lifespan 与 Runtime：已经建立进程级资源所有权；
- Compose：API 日志可写到容器标准输出并通过 Compose 查看。

### 4.2 当前缺少

- API 启动时的统一应用日志配置；
- 每次请求的关联 ID；
- 请求 ID 响应头；
- 稳定的结构化字段合同；
- 请求入口、完成结果和内部业务日志之间的关联；
- 正常业务结果与 HTTP 状态之间的明确映射；
- 敏感字段禁止清单的自动化保护；
- 并发请求 ID 不串线的验证。

### 4.3 当前不应误判

- probe 脚本中的 `print` 是人工实验输出，不是生产 API 请求日志；
- Uvicorn access log 是 Web 服务器访问记录，不等于项目自己的业务可观测合同；
- HTTP 200 只说明请求按接口合同成功返回，不代表业务结果一定是 `answered`，也可能是需要澄清或拒绝；
- HTTP 503 能说明本次服务未能安全完成，但若没有内部受控字段，仍不能定位失败层。

## 5. 完整作用关系

以下对象顺序和第一版行为已经确认：

```text
客户端请求
  -> 请求入口取得或生成 request_id
  -> request_id 放入本次请求上下文
  -> 路由、依赖和业务服务在需要记录时读取同一个 request_id
  -> 请求完成后记录一条结构化完成日志
  -> 响应头把 request_id 返回给调用方
  -> 清理本次请求上下文，避免污染后续或并发请求
  -> Docker 收集标准输出，Compose 提供本地查看入口
```

U5 将把两次模型调用观测挂到这条链上，U6 将把超时、重试与最终失败挂到同一条链上。

### 5.1 为什么使用 `ContextVar`

request ID 必须能被路由、依赖、业务服务和深层日志读取。逐层传递 `request_id` 参数虽然正确，但会让与业务无关的观察字段污染每层函数签名；普通全局变量则会被并发请求互相覆盖。

`ContextVar` 可以理解为“名称全局可访问、取值属于当前执行链”的上下文槽位：请求 A 读取 `request-a`，请求 B 即使与 A 交错执行，也读取 `request-b`。它只承载请求关联等横切上下文，不用于隐藏传递普通业务数据。

`ContextVar.set()` 返回的 `Token` 不是鉴权令牌，而是本次修改的恢复凭证。它记住绑定前的真实状态：外层从 `None` 绑定 `request-a`，内层再绑定 `request-b`；先恢复内层 Token 会回到 `request-a`，再恢复外层 Token 才回到 `None`。因此不能在结束时一律粗暴写成 `None`。

绑定必须与 `try/finally` 配对：无论请求正常返回、受控失败还是抛出异常，`finally` 都会按 Token 恢复原状态，使上下文生命周期与一次请求对齐。

当前代码关系为：

```text
resolve_request_id()：决定复用还是生成请求 ID
-> bind_request_id()：写入当前 ContextVar 并返回 Token
-> get_request_id()：深层代码读取当前请求的 ID
-> reset_request_id(token)：在 finally 中恢复绑定前状态
```

### 5.2 ASGI 请求链心智模型

阅读请求链时必须区分三类来源：

- **项目真实代码**：仓库中可以直接找到，例如 `app.add_middleware(RequestLoggingMiddleware)`、`RequestLoggingMiddleware.__call__()` 和 `await self.app(scope, receive, send_with_request_id)`；
- **框架内部行为**：由 Uvicorn、FastAPI、Starlette 和 Pydantic 实现，项目不会重复写出，例如 Uvicorn 调用 ASGI 应用、Starlette 构建 Middleware 栈、FastAPI 匹配路由以及 Pydantic 校验请求体；
- **解释性伪代码**：只用来展开隐含调用关系，必须明确标记，不能误称为仓库中存在的代码。

四个核心对象的关系是：

```text
Uvicorn：监听网络并把 HTTP 请求转换为 ASGI 消息
  -> ASGI：约定应用通过 scope、receive、send 处理一次连接或请求
  -> Middleware：包裹下一层 ASGI 应用，在请求前后插入横切行为
  -> FastAPI：完成路由匹配、依赖解析、请求校验和业务函数调用
```

`scope` 保存请求元数据。`scope["path"]` 是客户端发来的具体路径；路由匹配成功后，Starlette 会在同一个 `scope` 中补入 Route，Middleware 才能在请求结束后读取 `scope["route"].path` 得到不含具体参数值的规范化路由模板。

`receive` 是读取入站 ASGI 消息的异步函数，请求体可能以多个 `http.request` 消息分块到达。U4 中间件不消费、不复制也不记录请求体，只把原函数继续交给 FastAPI。

`send` 是发送出站 ASGI 消息的异步函数。`http.response.start` 带状态码和响应头，后续 `http.response.body` 带响应体。U4 用 `send_with_request_id` 包装原始 `send`：在响应开始时捕获状态码、加入 `X-Request-ID`，再把消息原样转发。

项目真实代码 `await self.app(scope, receive, send_with_request_id)` 的意思不是调用某个普通业务函数并取得一个 Response 返回值，而是把控制权交给下一层 ASGI 应用，并让它使用当前 `scope`、原始 `receive` 和包装后的 `send` 完成整条内部链路；直到内层处理结束或异常向外逃出，这个 `await` 才结束。

正常与异常分叉如下：

```text
正常 200
  -> FastAPI 形成响应并经 send_with_request_id 发出
  -> self.app 正常结束
  -> Middleware finally 记录 INFO 完成日志并恢复 ContextVar

请求校验 422
  -> Pydantic/FastAPI 在框架内部形成合法 422 响应
  -> 异常不逃到 Middleware 的 except
  -> finally 映射 request_validation_failed，记录 INFO

受控业务失败 503
  -> 业务链返回 AnalyticsQuestionFailed，路由主动设置 503
  -> 异常不逃到 Middleware 的 except
  -> finally 记录 WARNING；具体业务失败原因需要由路由另行传回

未处理异常
  -> 异常逃出 self.app，进入 Middleware 的 except
  -> 若响应尚未开始，Middleware 生成安全 500 响应
  -> finally 映射 unhandled_exception，记录 ERROR 并恢复 ContextVar
  -> 若响应已经开始则不能再替换响应，只能重新抛出并仍执行清理
```

这条模型是 U4 个人复盘的必查材料。复盘重点不是背 ASGI 类型声明，而是能说明控制权如何进入和返回、响应为何通过 `send` 发出、路由为何只能在匹配后读取，以及 422、受控 503 和未处理 500 分别由哪一层形成。

### 5.3 为什么用 `request.state` 传递业务结果

智能问数路由能够直接看见 `answered`、`clarification_required`、`refused` 或 `failed`，但纯 ASGI Middleware 调用 `await self.app(...)` 时不会取得路由原始返回对象；FastAPI 已经把它转换成通过 `send` 发出的响应消息。反向缓存并解析响应体会耦合 JSON 结构、触碰业务正文并妨碍未来的分块或流式响应，因此不采用。

`request.state` 是只属于当前 HTTP 请求的临时状态容器。FastAPI 的 `Request` 对象和外层 Middleware 共享同一个 ASGI `scope`，路由写入 `request.state` 的值实际保存在本次请求的 `scope["state"]` 中；内层应用结束后，Middleware 可以从同一个 `scope` 读取。请求结束后该状态随请求释放，不用于跨请求共享或持久化。

项目中的状态对象不能混为一谈：

| 对象 | 生命周期 | 当前职责 |
|---|---|---|
| `app.state.runtime` | 应用启动到关闭，所有请求共享 | Engine、sessionmaker、DeepSeek Client 等进程级资源 |
| `request.state` | 单次 HTTP 请求 | 路由向外层 Middleware 临时交接业务结果 |
| `ContextVar` | 当前异步执行上下文 | 让深层日志和服务无须逐层传参即可取得 request ID |
| 数据库 | 跨请求、跨进程 | 持久化业务数据 |

选择边界是：需要沿深层调用链隐式传播的请求关联信息使用 `ContextVar`；只在本次 HTTP 请求的路由和 Middleware 之间交接的业务结果使用 `request.state`；所有请求共享的昂贵资源放在 `app.state.runtime`。

当前路由参数中的 `request: AnalyticsQuestionRequest` 是 Pydantic 请求体，不是 FastAPI HTTP `Request`。接线时将其改名为 `payload`，并新增 `http_request: Request`，避免把业务载荷与 HTTP 请求上下文混成一个对象。

第一版只写入已经确认的受控字段：所有四类结果写 `business_status`；只有 `AnalyticsQuestionFailed` 额外写公共 `failure_reason_code`。Middleware 先读取具体业务失败原因，再执行通用 422/503 回退映射，因此 `sql_validation_failed` 等具体原因不会被笼统覆盖成 `service_unavailable`。

路由写入的状态在响应成功形成前仍是候选结果。若 FastAPI 在后续响应模型校验、序列化或发送阶段抛出未处理异常，Middleware 不采纳此前的 `business_status`，只记录 `unhandled_exception` 和安全异常类型，避免产生 `HTTP 500 + answered` 的矛盾完成日志。具体失败原因的优先级依次为：Middleware 直接捕获的未处理异常、路由明确提供的业务失败原因、根据 HTTP 422/503 得出的通用回退原因。

## 6. 已确认的第一版合同

1. 请求关联头使用 `X-Request-ID`。调用方提供的值只有符合长度和字符限制时才复用；缺失或非法时由服务端生成 UUID。非法关联 ID 不阻断业务请求，不返回 400。
2. 响应始终带上最终使用的 `X-Request-ID`，调用方可以据此定位日志。
3. 每次请求产生一条 `request_completed` JSON 完成日志，写到标准输出，由 Docker 和 Compose 收集、展示。
4. 稳定字段包括时间、级别、日志器、事件、request ID、HTTP 方法、规范化路由、HTTP 状态和总耗时；智能问数按结果补业务状态和失败原因。
5. 不记录客户端 IP、查询字符串、完整请求体、原始问题、Prompt、SQL、模型原文、密钥、数据库 URL 或隐私正文。
6. 已匹配路由记录路由模板；未知路径不直接记录可能携带敏感内容的原始路径。
7. 正常与预期业务结果使用 `INFO`；受控 5xx 使用 `WARNING`；未处理异常使用 `ERROR`。
8. 第一版记录健康请求，便于学习完整请求链；高频探针降噪、采样和聚合不在 U4 深入。
9. 保留 Uvicorn 启动、关闭和进程错误日志；关闭重复的 Uvicorn access log，由项目结构化请求日志承担访问记录。
10. 未处理异常只记录安全的异常类型和受控编码，不直接记录异常消息、数据库详情或未经筛选的 traceback。

### 6.1 `X-Request-ID` 第一版格式

- 最长 64 个 ASCII 字符；
- 第一个字符必须是英文字母或数字；
- 后续字符只能是英文字母、数字、点号、下划线或连字符；
- 合法示例：`web-20260827-001`、`batch_job.17`；
- 非法示例：空字符串、超过 64 个字符、含空格、换行、斜杠或中文的值；
- 缺失或非法时生成 `uuid4().hex`，即 32 位小写十六进制字符串。

限制字符集和长度是为了避免日志换行注入、异常超长字段和不可控日志基数。请求 ID 只是关联编号，不是鉴权凭证，也不承载用户身份或业务正文。

### 6.2 结构化请求日志字段

| 字段 | 中文名称 | 准确含义 | 典型语境 |
|---|---|---|---|
| `timestamp` | 事件时间 | 应用输出该日志事件的 UTC 时间 | 所有请求完成日志 |
| `level` | 日志级别 | 本次事件的严重程度 | `INFO`、`WARNING`、`ERROR` |
| `logger` | 日志器名称 | 发出日志事件的代码边界 | 第一版使用 `app.request` |
| `event` | 事件编码 | 表示发生了哪一种稳定事件 | 第一版使用 `request_completed` |
| `request_id` | 请求关联 ID | 串联同一次请求的响应与内部日志 | 每次请求必须存在 |
| `http_method` | HTTP 方法 | 本次请求使用的方法 | `GET`、`POST` |
| `http_route` | 规范化路由 | 已匹配的路由模板，不含查询参数和业务正文 | `/analytics/questions` |
| `http_status` | HTTP 状态码 | 接口最终返回的传输层状态 | `200`、`422`、`503` |
| `duration_ms` | 总耗时毫秒 | 从请求进入中间件到响应形成的单调时钟耗时 | 用于判断请求是否变慢 |
| `business_status` | 业务结果状态 | 智能问数最终作出的公共业务决定 | 仅主演示接口填写 |
| `failure_reason_code` | 失败原因编码 | 本次请求未安全完成时的粗粒度失败层 | 受控失败、请求校验失败或未处理异常 |
| `exception_type` | 异常类型 | 未处理异常的 Python 类型名，不含异常消息 | 仅 `unhandled_exception` 时填写 |

### 6.3 日志级别受控值

| 编码 | 中文名称 | 准确含义 | 典型触发语境 |
|---|---|---|---|
| `INFO` | 信息 | 正常完成或按业务边界作出预期决定 | 回答、需澄清、拒绝、正常健康响应、请求校验失败 |
| `WARNING` | 警告 | 本次请求受控失败，但应用仍在运行并返回安全响应 | 智能问数返回受控 `503` |
| `ERROR` | 错误 | 异常逃出既有受控业务映射，需要开发者介入定位 | 中间件捕获未处理异常并返回安全 `500` |

HTTP 4xx 第一版不自动提升为系统告警：它通常表示请求不符合合同，不等同于应用自身故障。

### 6.4 事件受控值

| 编码 | 中文名称 | 准确含义 | 典型触发语境 |
|---|---|---|---|
| `request_completed` | 请求处理结束 | 一次 HTTP 请求已经形成最终响应或安全 500 响应 | 每次请求恰好记录一次 |

`request_completed` 不表示业务一定回答成功，必须结合 `http_status`、`business_status` 和 `failure_reason_code` 判断。

### 6.5 智能问数业务状态

| 编码 | 中文名称 | 准确含义 | 典型触发语境 |
|---|---|---|---|
| `answered` | 已回答 | 请求经过受控链路并形成确定性问数回答 | HTTP 200 |
| `clarification_required` | 需要澄清 | 当前信息不足，需要调用方补充条件 | HTTP 200，不是系统故障 |
| `refused` | 已拒绝 | 请求越过业务、安全或医疗边界，系统按合同拒绝 | HTTP 200，不是系统故障 |
| `failed` | 受控系统失败 | 系统未能安全完成问数处理 | HTTP 503，并带粗粒度失败原因 |

### 6.6 失败原因受控值

| 编码 | 中文名称 | 准确含义 | 典型触发语境 |
|---|---|---|---|
| `service_unavailable` | 服务不可用 | 正式问数所需运行资源不可取得 | Runtime 或必要依赖不可用 |
| `question_parsing_failed` | 问题解析失败 | 自然语言问题未能形成合法受控意图 | 第一阶段模型调用、解析或校验失败 |
| `sql_generation_failed` | SQL 生成失败 | 合法意图未能形成 SQL 候选 | 第二阶段模型调用、解析或候选构造失败 |
| `sql_validation_failed` | SQL 安全校验失败 | SQL 候选未通过执行前安全合同 | 越界对象、语句结构或其他校验失败 |
| `query_execution_failed` | 查询执行失败 | 已通过校验的查询未能在受限 reader 中安全完成 | 数据库超时、连接或结果合同失败 |
| `answer_building_failed` | 回答构建失败 | 查询结果未能形成合法确定性回答 | 结果结构或答案模型构建失败 |
| `request_validation_failed` | 请求校验失败 | 请求尚未进入主演示业务链就被接口合同拒绝 | FastAPI/Pydantic 返回 HTTP 422 |
| `unhandled_exception` | 未处理异常 | 异常逃出了现有受控失败映射 | 中间件形成安全 HTTP 500 |

## 7. 已确认的安全边界

### 允许记录

- 本文 6.2 节字段表中定义的稳定字段；
- `X-Request-ID` 通过格式校验后的值或服务端生成值；
- 不含问题正文的公共业务结果和粗粒度失败原因；
- 未处理异常的类型名，但不含异常消息、参数和 traceback。

### 禁止记录

- DeepSeek API Key、Authorization/Cookie 等认证头；
- 数据库 URL、用户名密码和 `.env` 内容；
- 原始自然语言问题、完整请求体和上传文本；
- Prompt、messages、候选 SQL、模型原始输出；
- 线索原文、姓名、手机号、微信号等隐私内容；
- 把完整异常对象不加筛选地序列化到公共响应。

## 8. 正反例

### 正例

正常回答可以记录：

```json
{"timestamp":"2026-08-27T01:00:00.000Z","level":"INFO","logger":"app.request","event":"request_completed","request_id":"web-20260827-001","http_method":"POST","http_route":"/analytics/questions","http_status":200,"duration_ms":1268.42,"business_status":"answered"}
```

受控失败可以记录：

```json
{"timestamp":"2026-08-27T01:01:00.000Z","level":"WARNING","logger":"app.request","event":"request_completed","request_id":"613db7506ef6473a89bc52aef2a4b012","http_method":"POST","http_route":"/analytics/questions","http_status":503,"duration_ms":631.17,"business_status":"failed","failure_reason_code":"sql_validation_failed"}
```

日志没有记录问题正文、SQL 或模型输出，但可以判断请求身份、耗时、结果和失败位置。

### 反例

以下做法违反合同：

```text
logger.info("question=%s sql=%s key=%s", question, raw_sql, api_key)
```

原因：把原始问题、候选 SQL 和密钥写入日志。即使只在本地 Compose 中运行，也不能建立这种默认行为。

以下入站请求 ID 不允许原样进入日志：

```text
X-Request-ID: fake-id\nERROR forged-log
```

原因：包含换行，可能伪造新的日志行；第一版应丢弃并生成服务端 UUID。

## 9. 实现映射（进行中）

- 日志配置：`app/core/logging_config.py` 已新增 `JsonFormatter` 和 `setup_application_logging()`；Formatter 只序列化已确认白名单字段，并从 `ContextVar` 自动补当前 request ID；应用 lifespan 已在创建运行资源前完成接入；
- 请求 ID 规则：`app/core/request_context.py` 中的 `resolve_request_id()` 复用完整匹配合同的入站值，否则生成 `uuid4().hex`；用户已完成代表性第一版，Agent 补 docstring；
- 请求上下文：同文件使用 `ContextVar` 保存当前请求 ID，并通过 `bind_request_id()`、`get_request_id()` 和 `reset_request_id()` 提供最小绑定、读取和恢复操作；
- FastAPI 请求入口：`app/api/request_logging.py` 已新增纯 ASGI `RequestLoggingMiddleware`，负责请求 ID 解析/生成、ContextVar 绑定、单调时钟计时、规范化路由、响应头、安全 500、完成日志和 `finally` 清理；`app/main.py` 已完成接入；
- 应用生命周期接线：`app/core/runtime.py` 在 lifespan 创建运行资源前配置应用 JSON 日志，并关闭重复的 Uvicorn access log；Uvicorn 启动、关闭和进程错误日志仍保留；
- 智能问数结果映射：`app/api/analytics_question_answering.py` 将 Pydantic 请求体参数明确命名为 `payload`，由 FastAPI 注入 `http_request: Request`；路由把四类受控业务状态写入 `request.state`，失败时再写具体公共失败原因；Middleware 在通用 422/503 回退前读取这些值；
- 自动化测试：已覆盖请求 ID 合法/非法/缺失、ContextVar 嵌套恢复与并发隔离、Formatter 白名单、规范化路由、422、未知路径、安全 500、四类问数业务结果和具体失败原因优先级；
- Compose 真实验证：已使用隔离的备用宿主机端口完成 latest-image 重建、`db -> db-init -> api` 启动、ready、真实回答和 422 校验失败日志验证；项目标准入口是既有 `scripts/compose-local`，本次为保留正在运行的 U3 基线而使用独立 Compose 项目和备用端口。

## 10. 验证结果（进行中）

- 请求 ID、上下文与 JSON Formatter 专项测试：`16 passed in 0.03s`；
- 并发隔离：两个交错执行的异步任务分别保留 `request-a` 与 `request-b`，测试通过；
- Formatter 字段白名单：测试证明放入日志 `extra` 的问题原文、候选 SQL 和示例 Key 不会被序列化；完整请求链敏感信息扫描仍未运行；
- 请求 Middleware 与真实问数日志专项验证：加固前 `16 passed`，补充响应校验异常丢弃候选业务状态后为 `17 passed, 1 warning in 1.12s`；回答、需澄清、拒绝都记录对应 `business_status`，受控失败记录 `failed` 和具体原因；
- U4 相关扩大回归：请求上下文、日志配置、Middleware、Runtime、依赖、健康和问数 API 合计 `53 passed, 1 warning in 2.01s`；warning 是既有 Starlette/httpx 弃用提醒；
- 具体失败原因优先级：测试证明 `sql_validation_failed` 不会被 HTTP 503 的通用回退覆盖为 `service_unavailable`；Runtime 不可用则正确记录 `failed / service_unavailable`；
- 响应阶段异常加固：测试路由先写入候选 `answered`，再触发 FastAPI `ResponseValidationError`；最终安全 500 日志只保留 `unhandled_exception` 和异常类型，不记录未交付的 `business_status`；
- Compose 真实请求日志：`GET /health/live` 和 `/health/ready` 均返回 HTTP 200 及同值响应头；真实 `POST /analytics/questions` 返回 `answered`、新增线索数 6，目标日志恰好一条并记录 `http_status=200`、`business_status=answered` 和约 6.2 秒总耗时；缺少 `question` 的真实请求返回 422，日志记录 `request_validation_failed` 且不虚构业务状态；
- 完整日志文本扫描：原始问题、`SELECT`、`raw_sql`、`sk-`、`postgresql`、`prompt` 和 `messages` 均未出现；目标 request ID、规范化路由和业务状态存在，重复 Uvicorn access log 不存在；
- Stage1 至 Stage3 全量回归：`641 passed, 38 skipped, 1 warning in 8.82s`；warning 是既有 Starlette/httpx 弃用提醒，测试未调用真实 DeepSeek。

## 11. U1 至 U3 延迟复习触发点

第一条真实 Compose 请求日志出现后、U4 正式验收前，沿以下链路进行主动提取：

```text
.env.compose
-> Compose 配置插值
-> 容器环境变量
-> AppSettings
-> lifespan / AppRuntime
-> Engine / sessionmaker
-> 请求级 Session
-> DeepSeek / analytics reader
-> live / ready
-> 公共响应
-> 容器日志
```

若 U4 过程中前置关系已经阻塞理解或实现，则提前进行对应片段复习。

### 11.1 2026-08-28 实际复习进度

- 第一条真实 Compose 健康请求日志已出现，延迟复习按原计划正式触发；
- U2/U3 主动提取：用户能够判断宿主机端口映射冲突、Compose 项目网络与 `db:5432`、代码变化需要重建镜像、依赖层缓存、Compose `command` 覆盖镜像 `CMD`、`service_healthy`、`service_completed_successfully` 和数据卷独立生命周期；已定点修正“运行过端口不等于当前占用”、“同项目服务共享网络”、“`COPY app ./app` 是复制源码而不只是授权”以及 `api` 依赖的是 `db-init`；
- U1/U3 配置链暴露隐藏缺口：用户起初无法说明 `.env.compose` 如何进入容器，也不稳定掌握容器环境、Settings 缓存和 Runtime 三层旧状态；
- 补强后用户已能判断：`.env.compose` 由 `--env-file` 在宿主机侧交给 Compose，容器取得的是 `service.environment` 注入值；只改 Key 不需重建镜像，但必须 recreate API 容器，普通 restart 会继续使用旧容器环境；
- 后续审计确认项目已有 `scripts/compose-local` 标准入口，它负责检查 `.env.compose`、清理继承变量并固定 `--env-file` 和项目名；Agent 已纠正此前遗漏该脚本的事实错误，底层 Compose 插值与容器注入模型不变；
- Runtime 与健康复查：用户能够区分进程存活和数据库就绪、说明 Engine 存在不代表数据库可达，并正确识别进程级复用与请求级 Session；已定点修正 sessionmaker 不建立连接、不因数据库离线消失，也不执行 `close()` 或 `dispose()`；
- DeepSeek 边界复查：用户能够判断形式合法但已撤销的 Key 不阻断启动、live 和数据库就绪；已定点修正 DeepSeek 是问数主链依赖但不进入高频主动 ready 探测，以及供应商鉴权错误必须收束为安全 `503 / failed / question_parsing_failed`，不能直接提示原始未授权错误；
- 用户反馈本轮整体能够跟上，但希望把所有“经过修正后通过”的点保留到下一轮复习；本轮 U1 至 U3 延迟复习完成，结论不是“全部稳定”，而是“主链可理解，精度缺口已识别并定点补强”。

### 11.2 U1 至 U4 完整链面试口条

> 这个项目在工程化上把代码、运行配置、容器编排、应用资源和请求日志分成了明确层次。部署时，`.env.compose` 不会进入镜像，而是由 `docker compose --env-file` 在宿主机侧读取，用来替换 `compose.yaml` 中的变量；Compose 再把拼装好的数据库 URL 和 DeepSeek Key 作为环境变量注入对应容器。镜像只固化 Python 运行时、生产依赖、低权限用户和应用代码，因此代码变化需要重建镜像，纯配置变化只需要重新创建受影响的容器。
>
> Compose 启动时会先创建项目网络和 PostgreSQL 数据卷，再启动 `db`。容器 started 只表示进程已启动，`db-init` 必须等待 `pg_isready` 定义的 healthcheck 通过；随后 `db-init` 使用同一个应用镜像，但通过 Compose `command` 覆盖镜像默认 CMD，执行数据库扩展、表、演示数据、reader 账号和安全视图初始化。只有它以退出码 0 完成，API 才会启动。API 和 DB 在 Compose 网络内部通过服务名 `db:5432` 通信，宿主机映射端口只供 Mac 外部访问；数据库数据保存在独立命名卷中，所以重建容器不会自动丢数据。
>
> API 进程启动后进入 FastAPI lifespan。第一次调用无参数 `get_settings()` 时，`BaseSettings` 从容器进程环境读取必填配置，补普通配置默认值并完成纯结构校验，成功对象由 `lru_cache` 作为进程级不可变快照复用。随后 `create_app_runtime()` 创建两个 SQLAlchemy Engine、两个 sessionmaker 和一个 DeepSeek Client，并封装进 `AppRuntime` 放到 `app.state.runtime`。创建这些入口对象时不会主动连接数据库或调用模型；Engine 和 Client 在进程内复用，请求级 Session 在真正需要数据库的请求中创建并在 `finally` 关闭。
>
> 健康语义上，`/health/live` 只证明 Uvicorn/FastAPI 进程还能响应，不依赖数据库，所以外部依赖故障时仍可返回 200；`/health/ready` 会实际检查主数据库和 analytics reader，失败时返回 503。DeepSeek Key 在启动时只校验存在性和形式，不通过高频 ready 发起收费且易抖动的真实模型调用；实际 Key 失效时，由真实问数请求收束成安全的受控 503，而不是暴露供应商原始错误。
>
> 请求进入后，纯 ASGI Middleware 解析或生成 `X-Request-ID`，用 `ContextVar` 让深层日志读取同一个请求 ID，并包装 `send` 捕获最终 HTTP 状态和回写响应头。智能问数路由把 `answered`、`clarification_required`、`refused` 或 `failed` 以及具体公共失败原因写入本次 `request.state`；Middleware 在内层处理结束后从同一个 ASGI scope 读取，按“未处理异常、明确业务原因、HTTP 状态回退”的优先级形成一条 JSON `request_completed` 日志。日志只记录白名单字段，不记录原始问题、Prompt、SQL、模型输出、Key、连接串或隐私正文，并写向标准输出交给 Docker 和 Compose 收集。
>
> 应用关闭时，请求级 Session 应当已经各自关闭；lifespan 再关闭 DeepSeek Client 的 HTTP 资源并对两个 Engine 执行 `dispose()` 释放连接池。sessionmaker 只是创建 Session 的配置工厂，不拥有连接池，因此不需要 `close()` 或 `dispose()`。这样形成了从配置输入、容器启动、资源创建、请求处理、健康判断、日志排障到资源释放的完整闭环。

这份口条用于建立表达主线，不要求逐字背诵。面试追问时再从配置注入、容器网络、镜像缓存、健康语义、资源所有权或日志安全中选择一层展开。

### 11.3 下一轮复习安排

主要回归时机安排在 **U6 完成实现后、U4 至 U6 分组复盘时**。原因是 U5 的模型观测和 U6 的超时、重试会再次实际依赖配置、共享 Client、请求上下文、失败映射和 Compose 日志，届时可以用新的故障场景检验迁移能力，避免立即复述造成短期熟练假象。若 U5/U6 实践提前因这些关系受阻，则立即定点复习；Stage4 总复习再进行最终完整链验收。

下一轮必须主动回归以下精度点：

1. 宿主机端口只有当前被占用才冲突；同一 Compose 项目服务共享项目网络，不同项目网络隔离；内部 `db:5432` 与宿主机映射端口职责不同；
2. 代码变化需要 rebuild 镜像并 recreate 容器；纯配置变化不 rebuild，但需要 recreate，普通 restart 不会重新读取 `.env.compose`；
3. Docker 缓存按指令、前序层和输入内容判断；`COPY --chown ... app ./app` 的核心是复制变化后的源码并设置所有权，不只是授权；
4. `api` 等待的是 `db-init: service_completed_successfully`，`Exited` 只有退出码 0 才算成功；
5. Engine、sessionmaker 和 Runtime 可在数据库离线时继续存在；sessionmaker 是无须释放的配置工厂，Session 用 `close()`，Engine 用 `dispose()`；
6. DeepSeek 是智能问数主链依赖，但当前不进入高频主动 ready 探测；实际鉴权失败必须返回受控公共失败，不能暴露供应商原始错误。

## 12. 复习主线

Unit 完成后应能脱离代码回答：

1. 为什么 Uvicorn access log 不能完全代替应用结构化日志？
2. request ID、日志事件和业务结果是什么关系？
3. 为什么两个并发请求不能共享一个可变全局 request ID？
4. 为什么 HTTP 200 不等于智能问数一定成功回答？
5. 哪些信息即使有助于排障，也不能直接写入日志？
6. 如何在 Compose 日志中从客户端拿到的 request ID 定位一次请求？
7. 如何区分项目真实代码、框架内部行为和解释性伪代码？
8. `app.state.runtime`、`request.state` 和 `ContextVar` 的生命周期与职责有什么不同？

## 13. 仍未完成

- 用户已确认对象关系、掌握边界和第一版实施合同；
- 请求 ID、字段、日志级别、业务结果与失败原因的中英文映射和正反例已固化；
- 用户已完成请求 ID 合法复用/非法重生成的代表性第一版，并修正 `match` 为完整字符串 `fullmatch`；
- Agent 已补齐 `ContextVar` 最小辅助、边界测试和并发隔离测试；
- Agent 已补齐 JSON Formatter、应用日志器配置、字段白名单测试、FastAPI lifespan 与通用请求 Middleware 接线；
- Agent 已完成 `request.state` 业务结果交接和相关自动化验证；
- Compose 真实日志、422 分支和完整敏感信息扫描已完成；
- Stage1 至 Stage3 全量回归已完成；
- U1 至 U3 延迟主动提取已完成；已形成下一轮精度回归清单；
- 用户正式验收和学习记录已完成；Git 由本次 Unit 提交收束。

## 14. 学习投入、个人感受与验收结论

### 14.1 时间记录口径

用户提供的原始协作时间段为：

- 2026-08-26 22:14 开始，当天约 1 小时；
- 2026-08-27 14:00 至 18:00，约 4 小时；
- 2026-08-27 21:30 开始，不到 1 小时；
- 2026-08-28 10:00 至 11:30，约 1.5 小时；
- 2026-08-28 13:25 至本次验收消息发出，截止时间未另行计时。

上述记录是协作窗口，其中包含 Agent 思考、生成内容、执行测试和 Docker 构建期间的等待，不能直接等同于用户有效主动学习时间。由于最后一段没有独立记录截止时刻，本 Unit 不制造机械合计，也不虚构折算比例，正式记录为：**原始协作时间窗口如上；有效主动学习时间未独立计时，无法准确回填。**

用户随后明确拒绝使用暂停/恢复计时器，因为主动关注计时会切碎专注节奏，形成“为了计时而学习”。后续不采用双时间口径：Unit 结束时由用户按整体感受提供大致投入时长；无法准确判断时如实记录“无法准确估算”，不要求用户在学习过程中额外操作计时器。

### 14.2 能量与个人感受

- 总体能量：8/10；
- 正向感受：吸收了大量 Docker、容器、service、部署、生命周期和请求观察知识，明显越过单纯写代码开发的边界；这种能力扩展带来兴奋感；
- 扣分原因：吸收尚未完全扎实，但用户不因此气馁，认可后续通过间隔复习继续加固；
- 关键学习过程：最初面对通用 Middleware 新增代码时，陌生概念推进过快；Agent 一度错误考虑以简化实现降低学习难度，用户明确要求继续对齐真实市场方案，并通过科学拆分心智模型而不是降低工程标准来控制难度；
- 最终状态：在拆解 Uvicorn、ASGI、Middleware、`scope/receive/send`、正常/异常分叉、`ContextVar`、`request.state` 和 Compose 配置链后，整体能够跟进并理解完整关系。

### 14.3 仍不稳定与后续安排

当前状态是“能够在引导下阅读、判断和解释，尚未稳定达到独立从零实现”：

- 独立编写纯 ASGI Middleware，以及不依赖提示完整解释控制权、响应发送和异常分叉；
- 独立从零编写 Dockerfile、Compose service、健康依赖和初始化门禁；
- `.env.compose -> compose-local -> Compose 插值 -> 容器环境 -> AppSettings 缓存 -> AppRuntime` 的配置跨层传递；
- 宿主机端口、容器端口、Compose 项目网络与 service DNS 的精确边界；
- Docker 构建缓存、源码 `COPY`、rebuild、recreate 和 restart 的区别；
- Engine、sessionmaker、Session 的资源所有权和释放动作；
- DeepSeek 作为问数主链依赖但不进入高频 ready 探测，以及供应商错误到公共安全失败的映射。

主要回归时机安排在 U6 完成后的 U4 至 U6 分组复盘；若 U5/U6 实践提前受阻，则立即定点复习；Stage4 总复习再完成最终全链验收。

### 14.4 正式验收

用户于 2026-08-28 明确确认 S4-U4 验收通过。该结论表示 U4 的学习、实现、真实观察、延迟复习和工程验证达到当前就业展示目标，不表示上述精度点已经完全熟练。
