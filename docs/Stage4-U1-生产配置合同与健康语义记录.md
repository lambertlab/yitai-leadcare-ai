# Stage4-U1 生产配置合同与健康语义记录

学习日期：2026-08-25 起

Unit 状态：已于 2026-08-25 获用户正式验收；配置、生命周期、正式 API 接线、健康实现、自动化测试和真实接口验证均已完成

学习范围：明确代码、普通配置、密钥、运行时状态、启动校验、存活检查和就绪检查的职责与关系，为 U2 应用容器化和 U3 Compose 编排建立前置合同

关联文档：

- [业务背景与边界](业务背景与边界.md)
- [Stage3-U4 安全分析视图与数据库只读身份记录](Stage3-U4-安全分析视图与数据库只读身份记录.md)
- [Stage3-U8 受限执行与结构化结果记录](Stage3-U8-受限执行与结构化结果记录.md)
- [Stage3-U12 FastAPI 接口、全量回归与阶段验收记录](Stage3-U12-FastAPI接口、全量回归与阶段验收记录.md)
- [Stage4 执行总控](../../../职业发展·AI领域/执行跟踪表/Stage4执行总控.md)
- [S4-U1 至 U3 执行跟踪表](../../../职业发展·AI领域/执行跟踪表/S4-U1至U3执行跟踪表.md)

## 这份学习记录解决什么问题

当前项目能够在已有本地环境运行，但运行方式依赖用户记住多条命令和历史环境状态。配置又分散在多个模块中：

```text
DATABASE_URL
-> 普通业务表和管理初始化连接

ANALYTICS_READER_DATABASE_URL
-> 智能问数固定低权限 reader

DEEPSEEK_API_KEY / BASE_URL / MODEL
-> AI 草稿、自然语言解析和 SQL 候选生成

代码中的默认值和常量
-> 数据库地址、模型名、SQL 超时、结果上限等
```

在进入 Dockerfile 和 Compose 前，需要先回答：

- 哪些内容属于代码，哪些属于运行配置；
- 哪些配置是密钥，不能进入 Git、镜像、日志或公共响应；
- 配置由谁提供，什么时候读取，缺失或非法时在哪里失败；
- 进程启动成功是否表示数据库、reader 和问数能力已经可用；
- 健康检查应该验证什么，又明确不能做什么。

这份文档负责保存 U1 最终确认的概念、配置合同、健康语义、实现映射、正反例和验证结果。进行中的候选方案必须标记为“待确认”，不能提前写成已完成能力。

## U1 最小总纲（验收后定点补强）

U1 不是在学习一个孤立的配置库或健康接口，而是在回答“仓库代码如何变成一个有明确输入、资源所有权、可用判定和关闭责任的服务进程”。整条主线只有五个问题：

```text
1. 进程需要什么输入？
   -> 代码、普通配置、密钥

2. 输入在什么时候变成运行资源？
   -> startup 读取 Settings，创建 Engine、sessionmaker 和 Client

3. 请求如何安全使用资源？
   -> 复用进程级资源，单独创建并关闭请求级 Session/事务

4. 外部系统如何判断实例能否接流量？
   -> live 只看进程；ready 检查主演示必要的数据库条件

5. 进程退出时谁负责收尾？
   -> lifespan 逆序关闭 Client、dispose Engine，并移除失效 Runtime
```

它与后续 Unit 的关系是：

```text
U1 定义运行合同
-> U2 把代码、依赖和启动入口装进应用镜像
-> U3 为镜像提供数据库、配置、初始化顺序和健康依赖
```

用户本次能够理解各个局部对象，但缺少上述总纲，因此对“已经学过 U1”不自信。这个缺口不通过反复重学 U1 阻塞推进，而在三个明确时点回看：U2 镜像首次运行后复查代码/配置/进程边界；U3 Compose 全链启动后复查 startup/readiness/资源关系；Stage4 总复习和 U8 再训练完整面试表达。

## 与 AI 转型和就业目标的关系

用户过去的 Java 和大数据工作以纯开发为主，没有覆盖完整部署实施链路。Stage4 不把这种经历误写成“天然掌握部署”，而是补齐从代码到可运行服务之间的交付能力。

AI 应用相比普通后端又多了模型供应商、模型名、调用超时、Token 与成本等运行依赖。如果配置和健康边界不清楚，后续容器化只会把本机隐式状态搬进镜像，无法形成可解释、可复现的工程能力。

本 Unit 与就业目标的直接关系是：

- 能解释模型、数据库和服务配置如何进入 Python/FastAPI 应用；
- 能在部署前发现缺失或非法配置；
- 能区分进程活着与服务可接流量；
- 能避免密钥泄露和高权限连接误用；
- 为 Docker、Compose、日志、可靠性和 CI 提供统一前置合同。

## 掌握深度与分工

### 用户必须亲自掌握

- 代码、普通配置、密钥和运行时状态的区别；
- 配置提供者、读取边界、校验时机和失败行为；
- 管理数据库连接与只读 reader 连接的职责；
- 存活与就绪的区别；
- 健康检查为什么不能真实调用 DeepSeek；
- 缺 Key、错连接、未初始化和 reader 不安全的故障定位。

### 用户能阅读理解即可

- 最终选用配置库的具体 API；
- FastAPI 健康端点或生命周期钩子的机械写法；
- 缓存配置对象、测试依赖替换和重复异常变体。

### Agent 负责的机械工程工作

- 重复字段定义、异常测试和文档表格；
- 配置对象装配和 Fake 依赖辅助；
- 格式整理、回归运行和已确认范围 Git 收束。

### 本 Unit 明确不深入

- Vault、KMS、云 Secret Manager；
- 动态配置中心和运行时热更新；
- Kubernetes ConfigMap、Secret 和 Probe 语法；
- 多租户配置和灰度配置；
- 完整认证授权；
- Dockerfile 和 Compose 实现。

## 核心对象关系（已确认）

第一版拟使用以下关系作为讨论起点：

```text
代码仓库
├── 固定业务规则、结构和安全合同
└── 不包含真实密钥与环境专属地址

运行环境
├── 普通配置：环境名称、模型名、超时、结果上限等
├── 密钥：DeepSeek API Key、数据库密码和完整凭据
└── 外部依赖：PostgreSQL、DeepSeek API

应用启动
-> 读取配置
-> 类型与范围校验
-> 建立运行依赖
-> 启动进程

健康语义
├── 存活：应用进程和事件循环/请求处理能力仍存在
└── 就绪：主演示所需配置、数据库和初始化状态满足接流量条件
```

用户已于 2026-08-25 接受上述四类对象关系、存活/就绪划分和第一版五条失败边界。

用户已于 2026-08-25 进一步确认第一版字段级配置合同和就绪检查对象：

1. `DATABASE_URL`、`ANALYTICS_READER_DATABASE_URL` 和 `DEEPSEEK_API_KEY` 是启动必填密钥；
2. 三项必填密钥缺失或结构非法时启动失败，不用就绪状态长期掩盖确定性配置错误；
3. `DEEPSEEK_BASE_URL` 和 `DEEPSEEK_MODEL` 是带集中默认值的普通配置；
4. 就绪同时核对主数据库、固定 reader 身份、只读事务和三个安全视图；
5. 就绪不核对 `3/8/21` 合成数据条数，数据内容由 U3 烟雾测试验证；
6. DeepSeek 不进入主动健康探测，Key 失效或供应商不可用由真实请求受控暴露；
7. SQL 超时留到 U6 决策，最大行列数继续作为稳定安全边界留在代码中；
8. 公共健康响应只提供粗粒度组件状态，具体错误只进入后续安全日志。

## 当前配置盘点（事实基线）

| 配置或常量 | 当前来源 | 当前用途 | 当前问题 | U1 状态 |
|---|---|---|---|---|
| `DATABASE_URL` | 环境变量，代码有本地默认值 | 普通业务表、建表、造数和安全初始化管理连接 | 默认凭据与环境绑定，读取边界分散 | 已确认：密钥、启动必填、取消代码默认值 |
| `ANALYTICS_READER_DATABASE_URL` | 环境变量，无默认值 | 智能问数低权限执行 | 在 reader 模块导入时校验，失败时机与健康语义未统一 | 已确认：密钥、启动必填、固定 reader、不得回退 |
| `DEEPSEEK_API_KEY` | 环境变量，无默认值 | 创建模型客户端 | 请求运行依赖创建时才发现缺失 | 已确认：密钥、启动必填、拒绝空值和示例占位值 |
| `DEEPSEEK_BASE_URL` | 环境变量，有默认值 | DeepSeek OpenAI-compatible 地址 | 普通配置与客户端创建耦合 | 已确认：普通配置、集中默认、校验 URL 结构 |
| `DEEPSEEK_MODEL` | 环境变量，多处有相同默认值 | AI 草稿、问题解析和 SQL 生成 | 默认值重复，可能漂移 | 已确认：普通配置、集中默认、拒绝空值 |
| SQL 语句超时 | 代码常量 `3000ms` | 限制 reader 查询时间 | 已有可靠性边界，尚未纳入统一运行合同 | U1 只盘点，U6 决策 |
| 最大结果行/列 | 代码常量 `100/20` | 限制结果规模 | 已有业务安全边界，不应被容器化覆盖 | U1 只盘点 |
| OpenAI-compatible 超时/重试 | SDK 隐式默认 | 模型调用可靠性 | 当前读超时很长、重试策略不显式 | U1 只盘点，U6 实现 |

该表只记录当前事实，不表示已经决定所有字段都要环境变量化。稳定业务安全常量与部署可调运行配置必须在 U1 中区分，不能把所有常量都机械搬进 `.env`。

## 第一版字段级配置合同（已确认）

| 字段 | 中文名称 | 类别与敏感性 | 默认策略 | 启动校验 | 主要使用者 |
|---|---|---|---|---|---|
| `DATABASE_URL` | 主业务及受信任初始化数据库连接 | 密钥；完整 URL 含数据库密码 | 无默认值，运行环境必填 | PostgreSQL/psycopg URL 结构有效，包含用户名、密码和数据库名 | 普通业务表运行访问、建表、造数和安全初始化 |
| `ANALYTICS_READER_DATABASE_URL` | 智能问数专用只读连接 | 密钥；完整 URL 含 reader 密码 | 无默认值，运行环境必填 | URL 结构有效；用户名固定为 `yitai_analytics_reader`；包含密码和数据库名；目标数据库名与主连接一致 | 通过安全校验后的模型 SQL 受限执行 |
| `DEEPSEEK_API_KEY` | DeepSeek 访问凭据 | 密钥；可代表调用身份并产生费用 | 无默认值，运行环境必填 | 去除首尾空白后非空；不得等于示例占位值；不绑定易变化的供应商 Key 前缀 | AI 草稿、问题解析和 SQL 生成客户端 |
| `DEEPSEEK_BASE_URL` | DeepSeek 服务地址 | 普通配置 | 集中默认 `https://api.deepseek.com` | URL 结构有效 | OpenAI-compatible 客户端 |
| `DEEPSEEK_MODEL` | DeepSeek 模型名称 | 普通配置 | 集中默认 `deepseek-v4-flash` | 去除首尾空白后非空 | AI 草稿、问题解析和 SQL 生成调用 |

环境变量只是向进程提供配置的一种方式，不会自动把某个值变成密钥。是否敏感取决于值能否代表身份、授权访问或产生费用；因此包含密码的完整数据库 URL 也属于密钥。

确定性配置错误和运行时依赖错误的边界如下：

```text
缺少必填字段、空模型名、非法 URL、reader 用户名错误、两个 URL 的数据库名冲突
-> 配置合同不成立
-> 应用启动失败

配置结构合法，但数据库离线、密码被拒绝、角色未创建或安全视图不存在
-> 应用进程可以启动并保持存活
-> 就绪检查返回 HTTP 503
```

当前不进入配置合同的对象：

- SQL 语句超时 `3000ms`：U6 再判断是否允许部署调整；
- 最大结果 `100` 行、`20` 列：继续作为稳定安全边界保留在代码中；
- Stage2 RAG 的 `top_k` 和阈值：不属于 Stage4 主演示运行合同；
- Token 单价：U5 处理；
- 模型连接/读取超时和重试次数：U6 处理。

## 集中配置对象选型与生命周期（已确认）

### 为什么需要集中配置对象

集中配置对象是部署输入与数据库、模型客户端、FastAPI 运行依赖之间的边界：

```text
本地 .env / 进程环境变量 / 测试显式参数
-> 集中读取
-> 类型、必填、范围和跨字段校验
-> 缓存为本进程不可变配置
-> 数据库连接、reader 和 DeepSeek 客户端按需取值
```

它解决的是“运行输入如何可靠进入应用”，不是数据库健康、模型联网或动态配置中心。配置对象构造成功，只表示配置合同成立，不表示外部依赖可用。

### 两种方案对比

| 方案 | 做法 | 优点 | 主要问题 | 决策 |
|---|---|---|---|---|
| 手写读取 | `os.getenv()` 读取后手工转换，再交给 Pydantic `BaseModel` | 不增加依赖，底层过程直接 | 字段映射、来源优先级、空值和密钥防误打印都需重复维护；U5/U6 扩展后样板代码继续增加 | 不采用 |
| `pydantic-settings` | 使用 `BaseSettings` 从环境和 `.env` 构造带类型配置，并复用 Pydantic 校验 | 集中、可测试、可扩展；与现有 Pydantic 2 能力一致；支持 `SecretStr` 降低误打印风险 | 增加一个轻量依赖，需要明确来源优先级和对象创建时机 | 已确认采用 |

`SecretStr` 只会在常见字符串表示和序列化场景中遮蔽值，降低日志或调试输出意外泄露的概率。业务代码仍然可以显式取出原值，因此它不是 Vault、KMS 或权限隔离，不能替代“不记录密钥”的纪律。

### 第一版配置来源优先级

按从高到低记录为：

```text
测试或工厂显式传入的构造参数
> 进程环境变量
> 仓库根目录下未提交的 .env
> 字段中已审核的普通配置默认值
```

使用约束：

- 本地 `.env` 只提供开发便利，必须保持 Git 忽略；
- Docker 镜像不能复制 `.env`；U2/U3 通过容器运行环境提供配置；
- `.env.example` 只保存字段名、说明性默认值和假占位值；
- 测试通过构造参数提供假连接串和假 Key，不读取或打印真实密钥；
- 当前不启用 CLI 配置源、Secrets 目录或自定义远程来源。

### 读取、校验和缓存边界

```text
FastAPI 启动生命周期
-> 构造一次 AppSettings
-> 执行纯配置校验
-> 失败则启动失败
-> 成功则缓存为不可变对象
-> 运行依赖复用同一份配置
```

第一版遵守：

- 不在每个请求中重新读取环境变量；
- 不在任意模块导入时分散创建多份配置；
- 字段校验器和跨字段校验器不连接数据库、不调用 DeepSeek；
- 环境变量变化后重启进程，不实现热更新；
- FastAPI 启动生命周期钩子的具体 API 和缓存辅助代码属于用户阅读理解、Agent 可补机械变体的范围；
- 集中定义不代表所有进程获得全部密钥，U3 初始化任务只接收其职责所需的数据库配置，不接收 DeepSeek Key。

### 用户掌握边界

用户必须亲自掌握配置来源、优先级、启动校验、缓存和消费关系，并亲手完成代表性 `AppSettings` 第一版。`BaseSettings`、`SecretStr`、字段别名和缓存装饰器的重复语法只需能阅读说明意图，不要求背诵。

本 Unit 不深入自定义配置源、配置热更新、多环境继承、远程 Secret Manager、Pydantic Settings CLI 或高级嵌套模型。

## 核心概念（已确认）

### 1. 代码

随 Git 版本发布、在不同运行环境中保持一致的结构和逻辑，例如 Prompt、安全规则、SQL 校验、响应合同和稳定业务枚举。真实密钥和环境专属地址不能进入代码。

### 2. 普通配置

随运行环境变化、用于改变运行行为但通常不直接授予访问权限的输入，例如模型名、服务地址、超时和结果上限。普通配置仍需要类型、范围和默认值边界，不能因为不敏感就不校验。

### 3. 密钥

可以代表身份或授予外部资源访问权限的配置，例如 DeepSeek API Key、数据库密码以及包含密码的完整数据库 URL。真实密钥只由运行环境提供，不能进入 Git、镜像层、日志或公共响应。

### 4. 运行时状态

应用启动或运行后才能观察到的事实，例如数据库能否连接、安全视图是否存在、当前数据库身份是否为固定 reader。配置存在不等于依赖可用，依赖可连接也不等于业务初始化完成。

### 5. 启动校验

在应用对外服务前验证配置结构和范围。缺失必填项、空模型名、非法 URL 或负数限制等确定性错误应尽早暴露；数据库是否在线、视图是否存在等外部事实属于就绪判断，不能与纯配置校验混为一谈。

### 6. 存活检查

回答“FastAPI 进程是否仍能处理最基本的 HTTP 请求”。它不连接 PostgreSQL、不调用 DeepSeek，也不检查合成数据，避免外部依赖短暂故障造成无意义重启。

### 7. 就绪检查

回答“当前实例是否具备接收主演示请求的必要条件”。它需要核对必要配置和内部数据库条件；不真实调用 DeepSeek，但可以检查模型配置是否存在。就绪失败时返回 HTTP 503，阻止流量进入尚未准备好的实例。

## 第一版五条失败边界（已确认）

1. 配置结构非法时尽早失败，并只输出不含密钥的安全日志；
2. 配置结构合法但数据库不可达或尚未初始化时，进程可以存活，就绪返回 HTTP 503；
3. DeepSeek 已配置但供应商临时不可用时，不由健康检查主动探测，真实请求按既有合同受控失败；
4. reader 缺失或身份不正确时，就绪失败，真实问数绝不回退管理连接；
5. 公共健康响应只展示粗粒度组件状态，完整异常留在内部日志，不返回密码、连接串或堆栈。

## 存活与就绪接口合同（已确认）

推荐的正式入口是：

- `GET /health/live`：存活检查；
- `GET /health/ready`：就绪检查；
- 现有 `GET /health`：在 U1 实现时保留为存活兼容入口，避免与工程目标无关的接口破坏。

公共状态编码及中文释义：

| 编码 | 中文名称 | 准确含义 | 典型触发语境 |
|---|---|---|---|
| `alive` | 存活 | FastAPI 进程仍能处理最基本的 HTTP 请求 | `/health/live` 正常返回；不代表数据库或模型可用 |
| `ready` | 就绪 | 当前检查对象已经通过本项目定义的必要条件 | 主数据库可访问，或 reader 身份、只读状态和安全视图检查通过 |
| `not_ready` | 未就绪 | 当前检查对象或整体服务至少有一个必要条件未通过 | 数据库不可达、reader 身份不正确、安全视图缺失或无权限 |

公共组件编码及中文释义：

| 编码 | 中文名称 | 检查范围 |
|---|---|---|
| `primary_database` | 主业务及受信任管理数据库 | 能建立连接，并能访问 `public.lead_records`；只执行轻量只读探测 |
| `analytics_reader` | 智能问数只读执行环境 | 当前身份为 `yitai_analytics_reader`、事务只读，并能访问三个 `analytics_safe` 视图 |

就绪检查完整关系：

```text
应用能够启动
-> 已代表五项配置通过结构校验

GET /health/ready
├── primary_database
│   └── 连接 + public.lead_records 轻量访问
└── analytics_reader
    ├── 固定 current_user
    ├── transaction_read_only = on
    └── 三个安全视图可访问

全部通过 -> HTTP 200 + ready
任一失败 -> HTTP 503 + not_ready
```

检查安全视图时只验证对象和权限，不读取敏感明细，也不要求存在业务数据。固定 `3/8/21` 合成数据是演示内容，不是基础设施健康条件；其存在性和公共问数结果由 U3 的初始化与烟雾测试负责。

DeepSeek 只做启动期配置结构校验，不进入主动就绪探测。因此就绪成功的准确含义是“本地可验证的运行前提已满足”，不承诺模型供应商此刻一定可用；Key 失效、账户问题、网络超时或供应商故障由真实请求按受控失败合同表达。

公共未就绪响应只展示整体与组件状态，例如：

```json
{
  "status": "not_ready",
  "components": {
    "primary_database": "ready",
    "analytics_reader": "not_ready"
  }
}
```

密码、完整连接串、底层 SQL、驱动异常、授权细节和堆栈不能进入公共响应。

## 已确认取舍

- U1 先解释并确认配置与健康合同，不直接编写 Dockerfile 或 Compose；
- 不提交真实 `.env`、API Key、数据库密码或隐私数据；
- 不真实调用 DeepSeek 作为健康检查，避免费用、波动和启动依赖放大；
- 管理数据库连接和智能问数 reader 连接不能混用；
- 当前 SQL 只读事务、语句超时和结果限制属于既有安全能力，Stage4 不重新发明；
- 三项密钥类字段启动必填，两个普通配置使用集中默认值；
- 配置结构错误启动失败，外部数据库运行状态通过就绪表达；
- 就绪检查主数据库与 reader，但不检查合成数据条数；
- 配置集中化不能演变成无关的大规模架构重构；
- 本地容器交付不能描述成生产高可用部署；
- 当前服务没有认证和多租户隔离，Stage4 不进行公网发布。

## 正反例（合同与代表性输出已验证）

| 场景 | 预期行为 | 不能发生的行为 |
|---|---|---|
| 缺少 DeepSeek Key | 配置合同失败，应用启动失败并给出不含密钥的字段错误 | 使用占位 Key 冒充可用、把 Key 写进镜像 |
| reader URL 缺失 | 配置合同失败，应用启动失败 | 回退管理连接执行模型 SQL |
| PostgreSQL 进程未启动 | 应用保持存活；存活返回 200，就绪返回 503 | 固定返回全部正常，或因数据库短暂离线反复重启应用 |
| 数据库在线但安全视图未初始化 | 主数据库可能通过，但 reader 组件未就绪，整体就绪返回 503 | 把“能连接数据库”误写成问数已就绪 |
| 数据库和视图完整但合成数据为空 | 仍可就绪；U3 烟雾测试单独报告演示数据问题 | 把合法空数据与部署故障混成同一种健康失败 |
| DeepSeek API 暂时超时 | 运行请求受控失败；健康检查不主动产生模型调用 | 健康探针持续付费调用或引发容器重启风暴 |
| 日志记录配置 | 只记录字段是否就绪或脱敏摘要 | 打印 API Key、密码或完整连接串 |

## 实现映射

已完成实现前机械准备：

- 新增并锁定 `pydantic-settings==2.15.0`；
- 新增并锁定其 `.env` 解析依赖 `python-dotenv==1.2.3`；
- 已在项目虚拟环境完成两项依赖导入验证；
- 用户已亲手创建 `app/core/settings.py` 第一版，实现五字段结构、配置来源选项、两个数据库 URL 基础校验、Key/模型非空校验、数据库名跨字段校验和缓存入口；
- 用户已亲手创建 `app/core/runtime.py` 第一版，Agent 在不改变对象关系的前提下补齐部分创建失败回收、关闭异常隔离和失效 state 清理；
- 新增 `tests/test_settings.py` 和 `tests/test_runtime.py`，以完全虚假的配置和 Mock 固化配置与生命周期合同；
- 已接入 `/health`、`/health/live` 和 `/health/ready`；正式 API 已停止通过旧全局 Engine 和请求期新建 Client 取得运行资源；历史 Probe 和初始化脚本仍保留最小兼容入口。

第一轮审查确认用户已经正确完成：

- 使用 `SecretStr` 保存两个数据库 URL 和 DeepSeek Key；
- 使用 `make_url()` 解析两个数据库 URL；
- 校验驱动、用户名、密码和数据库名；
- 校验两个 URL 的数据库名一致；
- 清理并拒绝空模型名；
- 使用无参数 `get_settings()` 和 `lru_cache` 建立单一配置入口。

第一轮仍需补强：

- 为五个字段补齐大写环境变量 `validation_alias`，否则 `case_sensitive=True` 时现有大写 `.env` 字段无法匹配小写 Python 字段；
- 为 `deepseek_model` 补回已确认默认值 `deepseek-v4-flash`；
- 补 reader 用户名必须为 `yitai_analytics_reader`；
- 把仓库示例占位 Key `your_deepseek_api_key_here` 作为确定性配置错误拒绝；
- 把 `make_url()` 的解析异常转换为不含原始连接串的安全 `ValueError`；
- 将只包含空字符串的用户名、密码或数据库名也视为缺失。

用户修订后的第二轮审查发现：

- 五个大写环境变量别名、固定 reader 用户名、空用户名/密码/数据库名判断和模型默认值已经补入；
- `DEEPSEEK_BASE_URL` 改为 `Field(validation_alias=...)` 时遗漏已确认默认值，当前会变成必填；
- 占位 Key 校验误写成 `analytics_reader_database_url` 的字段校验器，并与后一个函数重名；类构造时前一个装饰器被覆盖，实际没有拒绝占位 Key；
- 两个数据库 URL 校验器返回 `SecretStr(str(url))`，而 SQLAlchemy 的 `str(URL)` 默认把密码渲染成 `***`，导致配置对象丢失真实密码，后续无法建立数据库连接；
- `make_url()` 的 `ArgumentError` 仍未转换成安全 `ValueError`，非法 URL 不会形成统一 Pydantic `ValidationError`。

第二轮使用完全虚假配置、禁用 `.env`、不连接网络的验证结果：

```text
valid construction: ok
primary password preserved: False
reader password preserved: False
placeholder rejected: no
base URL default available: no
malformed URL classified as ValidationError: no (ArgumentError escaped)
```

运行同时出现 Pydantic 警告：`deepseek_api_key_validator` 覆盖了已有的同名字段校验器。这是占位 Key 校验没有生效的直接证据。

用户完成第三轮修订后，上述问题均已关闭：

- 两个数据库 URL 校验器保留原始 `SecretStr`，真实密码不会被 SQLAlchemy 的脱敏字符串覆盖；
- 唯一的 DeepSeek Key 校验器同时处理去空白、空值和示例占位值；
- DeepSeek Base URL 和模型名均恢复集中默认值；
- 两个 `make_url()` 调用均把 `ArgumentError` 转换为不含原连接串的 `ValueError`；
- 无参数 `get_settings()` 保持为进程级缓存入口。

第三轮隔离验证结果：

```text
valid/default/secret preservation: passed
negative validation/error masking: passed
frozen settings: passed
uppercase env/cache identity: passed
```

本轮全部使用虚假 Key 和虚假连接串，直接构造测试显式禁用 `.env`；缓存测试用进程内假环境变量覆盖五个字段。没有连接 PostgreSQL，没有调用 DeepSeek，也没有输出真实配置。

## `AppSettings` 完整初始化过程

### 0. 定义阶段尚未读取配置

Python 导入 `app.core.settings` 时会执行类定义，Pydantic 收集五个字段、`model_config`、四个字段校验器和一个模型级校验器。此时只是建立配置规则；只要没有调用 `AppSettings()` 或 `get_settings()`，就不会真正解析运行配置。

`get_settings` 在类定义完成后被 `lru_cache` 包装。缓存包装本身也不会提前创建配置对象。

### 1. 调用无参数缓存入口

未来 FastAPI 启动阶段调用：

```text
get_settings()
```

第一次调用时缓存中没有结果，因此函数体执行 `AppSettings()`。`get_settings()` 不接收业务参数，因为它代表当前进程唯一的一份运行配置；配置输入来自构造参数、进程环境和 `.env`，不是来自 HTTP 请求。

### 2. 按优先级收集字段原始值

`BaseSettings` 按当前确认的主要来源优先级收集每个字段：

```text
AppSettings(...) 显式构造参数
> 进程环境变量
> 当前工作目录下的 .env
> 字段默认值
```

生产入口调用的是无参数 `AppSettings()`，所以通常由进程环境变量覆盖本地 `.env`。测试可以直接传入 Python 字段名，避免依赖真实运行配置。

`env_file=".env"` 是相对当前工作目录解析，不是天然相对源码文件。当前本地命令从仓库根目录启动，所以能找到仓库根目录 `.env`；U2 容器需要用固定 `WORKDIR` 保证工作目录明确，且镜像中不复制真实 `.env`。

五个 `validation_alias` 把大写运行字段映射到小写 Python 属性：

```text
DATABASE_URL -> database_url
ANALYTICS_READER_DATABASE_URL -> analytics_reader_database_url
DEEPSEEK_API_KEY -> deepseek_api_key
DEEPSEEK_BASE_URL -> deepseek_base_url
DEEPSEEK_MODEL -> deepseek_model
```

`case_sensitive=True` 表示环境变量必须与这些大写别名精确匹配；`populate_by_name=True` 允许测试使用 `database_url=...` 等 Python 属性名显式构造；`extra="ignore"` 表示 `.env` 中未来供 Compose 或其他进程使用的字段不会作为本对象的额外输入报错。

### 3. 使用默认值补齐普通配置

如果 `DEEPSEEK_BASE_URL` 和 `DEEPSEEK_MODEL` 在更高优先级来源中都不存在，则使用：

```text
https://api.deepseek.com
deepseek-v4-flash
```

三个密钥字段没有默认值，缺失时由 Pydantic 形成 `ValidationError`，配置对象不会构造成功。

### 4. 类型转换和字段级校验

Pydantic 先把原始输入转换为声明类型，再依次执行相应字段校验：

- 两个数据库 URL 和 DeepSeek Key 包装为 `SecretStr`；
- DeepSeek Base URL 转换为 `AnyHttpUrl`；
- 模型名保持字符串；
- 主数据库校验器用 `make_url()` 做纯语法解析，检查驱动、用户名、密码和数据库名；
- reader 校验器执行相同结构检查，并额外要求用户名固定为 `yitai_analytics_reader`；
- Key 校验器去除首尾空白，拒绝空值和仓库示例占位值；
- 模型名校验器去除首尾空白并拒绝空值。

`make_url()` 只解析字符串，不建立数据库连接。解析失败时，SQLAlchemy `ArgumentError` 被转换为不含原连接串的 `ValueError`，由 Pydantic 汇总为统一 `ValidationError`。

字段校验器只使用解析结果作判断，最终保留两个原始 `SecretStr`。不能把 `str(SQLAlchemy URL)` 存回配置，因为 SQLAlchemy 会把密码渲染为 `***`。

### 5. 执行跨字段校验

只有五个字段都完成转换和字段级校验后，`model_validator(mode="after")` 才获得完整 `AppSettings` 对象。

它再次纯解析两个数据库 URL，并比较目标数据库名：

```text
database_url.database
== analytics_reader_database_url.database
```

数据库名不同则配置整体失败。这里不要求主机和端口相同，也不检查数据库是否在线。

### 6. 产生成功对象或抛出配置错误

任一字段或跨字段校验失败：

```text
AppSettings() 抛出 ValidationError
-> get_settings() 没有成功返回值
-> 失败结果不会进入 lru_cache
-> 未来接入 FastAPI 启动阶段后，应用启动失败
```

`hide_input_in_errors=True` 和 `SecretStr` 降低错误、对象打印时暴露密钥的风险；校验器自身也不能把原始值拼入错误消息。

全部通过时生成 `frozen=True` 的不可变 `AppSettings`。不可变表示创建后不能在运行过程中修改字段，避免同一进程不同部分看到不同配置。

### 7. 缓存成功对象

`AppSettings()` 成功返回后，`lru_cache` 把对象保存到无参数调用对应的唯一缓存键中：

```text
第一次 get_settings() -> 创建并缓存 settings A
第二次 get_settings() -> 直接返回 settings A
```

因此同一进程中数据库工厂、reader 工厂、DeepSeek 客户端和健康检查会看到同一份配置。环境变量或 `.env` 在进程运行中发生变化也不会自动生效；正式行为是重启进程。测试如需重新读取假环境，可以显式调用 `get_settings.cache_clear()`。

### 8. 后续消费边界

当前 `settings.py` 只是已验证配置入口，尚未被现有模块调用。后续最小接入关系应为：

```text
FastAPI 启动
-> get_settings()
-> 配置失败则停止启动
-> 配置成功后创建数据库、reader 和 DeepSeek 运行依赖
-> 健康检查复用依赖和缓存配置
```

消费者只有在创建 SQLAlchemy engine 或 DeepSeek 客户端的明确边界，才调用 `SecretStr.get_secret_value()` 取出真实值；不能打印或返回该值。数据库连接和安全视图是否可用继续由就绪检查负责，不进入 `AppSettings` 初始化。

### 用户第一次主动复述与精度补强

用户已经主动复述出三条正确主线：

1. 无参数 `get_settings()` 通过构造 `AppSettings` 从外部配置源取得值，而不是接收 HTTP 或业务参数；
2. 后续通过 `get_settings()` 取得同一个缓存对象，修改 `.env` 不会自动影响已有进程；
3. 初始化只检查密码存在性和配置结构，不连接数据库验证密码真实性。

需要补强的精度是：

- `model_config` 保存的是“如何读取和校验”的元规则，`env_file=".env"` 只是启用一个较低优先级来源；真实字段值还可能来自显式构造参数、优先级更高的进程环境变量或字段默认值；
- `.env` 字段通过 `validation_alias` 映射到 Python 属性，不是按任意名称自动进入；
- 即使没有 `lru_cache`，已经创建出的 `AppSettings` 实例也不会自动刷新；缓存进一步保证后续 `get_settings()` 不再构造新实例；
- 当前对象 `frozen=True`，不能在原对象上“手动重新配置”。开发测试可以 `get_settings.cache_clear()` 后重新调用，正式运行采用重启进程；
- 密码错误、数据库离线、reader 角色未创建和视图缺失属于就绪检查，而不是配置初始化。

### U1 至 U3 延迟复习补强：配置如何进入 Compose 容器

2026-08-28 在 U4 第一条真实 Compose 请求日志出现后进行延迟主动提取，发现用户能够分别理解 `.env`、`AppSettings`、Docker 和 Compose，但尚未把宿主机配置进入容器和 Python 进程的关系连成完整链路。定点补强后的正式关系为：

```text
Mac 上的 .env.compose
-> docker compose --env-file 显式读取
-> 对 compose.yaml 中的 ${...} 做宿主机侧插值
-> service.environment 定义容器应获得的环境变量
-> 创建容器时注入环境变量
-> API 进程启动并进入 lifespan
-> 无参数 get_settings() 构造 AppSettings
-> BaseSettings 优先读取进程环境变量
-> create_app_runtime(settings) 创建 Engine、sessionmaker 和 DeepSeek Client
```

`.env.compose` 的文件名没有自动加载能力；它由 `--env-file .env.compose` 显式交给 Compose。该文件被 `.dockerignore` 排除，不进入镜像或容器；容器只取得 Compose 注入的最终环境变量。容器中的 `model_config.env_file=".env"` 也不会读取 Mac 上的 `.env.compose`。

宿主机已有同名环境变量时，其 Compose 插值优先级高于 `--env-file` 中的值。本项目曾因 Codex 进程保留旧 `DEEPSEEK_API_KEY` 而使 Compose 注入旧值；使用 `env -u DEEPSEEK_API_KEY` 只对当前命令移除旧来源，使 Compose 回退到 `.env.compose` 中的新值。

项目标准入口 `scripts/compose-local` 已在 U3 建立。它不是新的配置系统，而是 Shell 包装：先检查 `.env.compose` 存在，主动 `unset` 七个可能污染插值的宿主机变量，再用 `--env-file .env.compose`、固定项目名和 `compose.yaml` 调用 Docker Compose。用户只需理解它固定配置来源和项目身份的职责，不要求背 Shell 实现。2026-08-28 延迟复习中，Agent 一度遗漏该既有脚本并错误声称项目不存在 `compose-local`；审计 README 后已纠正。底层配置链结论不变，但标准操作应优先使用该入口。

修改 `.env.compose` 但不改代码时，不需要重建镜像，需要重新创建受影响的容器。`docker compose restart` 或在旧容器中 kill 进程只会让新进程继续继承该容器创建时保存的旧环境变量；recreate 才会让 Compose 重新解析配置并生成新的容器环境。重新创建 API 容器会同时清除三层旧状态：旧容器环境配置、旧 Python 进程中的 `get_settings()` 缓存、以及旧配置创建的 `AppRuntime` 资源。

复查结论：用户已经能够准确判断只修改 `.env.compose` 中的 DeepSeek Key 时应 recreate API 容器而不是 rebuild 镜像或 restart 旧容器，并能解释旧容器配置为何不会因重启自动变化。该隐藏缺口已完成定点补强，后续仍在 Stage4 总复习中沿完整启动链再次提取。

## 应用生命周期与运行资源接入方案（已确认）

用户已于 2026-08-25 确认以下七项接入决策：

1. 采用 FastAPI `lifespan`，不通过模块导入副作用建立正式 API 运行资源；
2. 使用轻量 `AppRuntime` 保存进程级运行资源；
3. `AppSettings`、SQLAlchemy `Engine`、`sessionmaker` 和 DeepSeek Client 在单个进程内共享；
4. SQLAlchemy `Session` 和事务按请求或单次查询创建并关闭，不能跨请求共享；
5. lifespan 只做配置校验和资源对象创建，不主动连接 PostgreSQL、不调用 DeepSeek；
6. 数据库和 reader 的真实运行状态由 `/health/ready` 检查；
7. U1 只集中接入正式 API，历史 Probe 和初始化任务按各自职责做最小迁移，不强迫它们获得整包 API 密钥。

### 与就业目标的关系

用户过去的工作重心是纯开发，没有完整覆盖配置、启动、运行资源、健康和关闭链路。本方案要求用户能够解释：代码被导入不等于应用已经启动；配置结构合法不等于数据库可用；连接池可以进程共享但事务对象不能；资源创建后还必须有明确释放责任。

这比背诵 `@asynccontextmanager` 语法更接近 AI 应用后端岗位需要的交付和故障定位能力。

### 当前问题与目标关系

当前主数据库在模块导入时读取 `os.getenv()` 并创建全局 Engine/Session 工厂，DeepSeek Client 则在请求期间重新读取环境变量并反复创建：

```text
当前
├── database.py 导入 -> 过早读取配置和创建 Engine
└── 每次模型请求 -> 重复读取配置和创建 Client

目标
模块导入 -> 只定义结构
FastAPI startup -> 创建一次进程级运行资源
请求 -> 复用 Engine/Client，单独创建 Session/事务
FastAPI shutdown -> 关闭 Client，dispose Engine
```

### 四个生命周期阶段

```text
1. 模块导入
   -> 定义 AppRuntime、工厂、lifespan、FastAPI 和路由
   -> 不读取真实配置，不创建运行资源

2. 应用启动
   -> lifespan 调用 get_settings()
   -> 构造主数据库 Engine/sessionmaker
   -> 构造 reader Engine/sessionmaker
   -> 构造 DeepSeek Client
   -> 保存到 app.state.runtime
   -> yield 后开始接收请求

3. 请求处理
   -> Depends 从 app.state.runtime 取得共享资源
   -> 主数据库请求创建独立 Session
   -> reader 单次问数创建独立 Session/事务
   -> 模型请求复用共享 Client
   -> 请求结束关闭 Session

4. 应用关闭
   -> lifespan 从 yield 后继续
   -> 关闭 DeepSeek Client
   -> dispose 两个 Engine
```

### 资源作用域

| 对象 | 作用域 | 原因 |
|---|---|---|
| `AppSettings` | 单进程共享 | 不可变配置快照 |
| 主数据库和 reader `Engine` | 单进程共享 | 管理连接池，不代表单次事务 |
| 两个 `sessionmaker` | 单进程共享 | 创建 Session 的工厂，本身不保存某次请求事务 |
| DeepSeek Client | 单进程共享 | 复用底层 HTTP 客户端，不在每次请求重复创建 |
| SQLAlchemy `Session` | 单次请求或查询 | 保存当前数据库会话与事务状态，不能跨请求共享 |
| 数据库事务 | 单次业务操作 | 成功提交或异常回滚后结束 |

`app.state.runtime` 只保存生命周期资源，不保存某个用户、某次请求或某个 Session。`AppRuntime` 只是明确资源所有权的轻量容器，不扩展成通用依赖注入框架或新的业务层。

### 启动与就绪失败边界

`create_engine()` 创建 Engine 和连接池配置时通常不会立即建立真实数据库连接；创建 OpenAI-compatible Client 也不产生模型请求。因此：

```text
缺少/非法配置
-> get_settings() 失败
-> lifespan startup 失败
-> 应用不接收请求

配置合法但 PostgreSQL 离线或密码错误
-> Engine 对象可以创建
-> lifespan startup 成功
-> /health/live = 200
-> /health/ready 轻量连接失败 = 503

模型 Key 结构存在但实际失效
-> Client 对象可以创建
-> 健康检查不调用模型
-> 真实模型请求按受控失败合同返回
```

### 测试与迁移边界

需要验证 lifespan 的测试必须使用 `with TestClient(app) as client:` 进入和退出生命周期；纯函数、Schema、路由 OpenAPI 或已完全覆盖运行依赖的测试不应被迫连接真实外部服务。

U1 正式接入范围是 `app.main`、两个数据库运行资源、DeepSeek Client、正式问数和 AI 草稿接口以及健康接口。历史 Probe、Stage2 实验路径和 U3 初始化任务只做维持职责所需的机械兼容；初始化任务不能因为复用 API 配置对象而被迫接收 DeepSeek Key。

### 掌握与不深入范围

用户必须掌握模块导入、startup、请求和 shutdown 的区别，以及 Engine/sessionmaker/Session、共享 Client 和就绪探测的作用域。`@asynccontextmanager`、`app.state`、资源关闭和测试上下文的机械语法只需阅读理解。

本 Unit 不深入 ASGI Lifespan 协议、通用依赖注入容器、连接池调优、多 Worker 资源共享、复杂应用工厂或请求级 Unit of Work 架构。

### `AppRuntime` 用户第一版与验证

用户已亲手完成 `app/core/runtime.py` 第一版：

- 冻结 `AppRuntime` 保存 Settings、两个 Engine、两个 sessionmaker 和 DeepSeek Client；
- `create_app_runtime(settings)` 只消费已验证配置，创建进程级资源，不建立数据库连接、不创建 Session、不调用模型；
- `close_app_runtime(runtime)` 关闭模型 Client 并 dispose 两个 Engine；
- `app_lifespan` 在 `yield` 前取得配置、创建 Runtime 并写入 `app.state.runtime`，在 `finally` 中释放资源；
- 第一版完成时尚未接线 `app.main`；在用户确认依赖注入关系后，已完成正式 API 最小接线。

Agent 使用完全虚假的 Settings 和 Mock 资源完成隔离验证：

```text
runtime creation/factory bindings: passed
runtime close calls: passed
lifespan state/cleanup boundary: passed
```

验证确认两个 Engine 和两个 sessionmaker 绑定正确、OpenAI Client 只创建一次、Runtime 使用原 Settings、关闭调用完整、lifespan 进入时写入 state 且退出时调用关闭。没有连接 PostgreSQL、没有访问 DeepSeek、没有输出密钥。

Agent 已在正式接线前完成三项机械加固：

- 如果创建 reader Engine 或 DeepSeek Client 中途失败，释放此前已经创建的资源；
- 如果某项 `close()`/`dispose()` 失败，仍继续尝试释放其他资源；
- lifespan 退出后移除 `app.state.runtime`，避免测试或误用方取得已经关闭的资源引用。

加固使用 Python 标准库 `ExitStack` 管理机械清理回调。资源创建成功一个就登记一个清理动作；如果后续创建失败，已登记动作按逆序执行。只有整个 `AppRuntime` 构造成功时才通过 `pop_all()` 解除临时失败回收责任，把资源所有权交给返回的 Runtime。正常关闭时同样按 `DeepSeek Client -> reader Engine -> primary Engine` 的逆序尝试清理，即使前一个动作抛出异常，后续清理动作仍会被尝试。

该工具属于 Agent 负责的机械工程实现。用户需要掌握的是“谁创建、谁持有、失败时谁回收、正常关闭时按什么层级释放”，不要求背诵 `ExitStack` API。

### 正式 API 依赖接线（已实现）

正式应用当前使用以下对象流：

```text
FastAPI lifespan
-> app.state.runtime
   ├── Settings
   ├── 主数据库 Engine/sessionmaker
   ├── reader Engine/sessionmaker
   └── DeepSeek Client

请求
-> Request.app.state.runtime
-> FastAPI Depends
   ├── 普通数据库接口：创建并最终关闭请求级 Session
   ├── AI 草稿：复用 Client 和集中模型名
   ├── 智能问数：复用 Client、模型名和 reader sessionmaker
   └── readiness：使用两个 Engine 做轻量数据库检查
```

`app/api/dependencies.py` 负责从 `Request` 取得 Runtime，并为主数据库接口提供请求级 Session。`app/api/analytics_question_answering.py` 不再读取 `os.environ` 或创建 Client；`lead_ai_draft_service.py` 改为显式接收 Client 和模型名。正式应用导入时不会加载 `app.core.database`、`app.core.analytics_database` 或 `app.core.deepseek` 三个历史运行模块。

由于所有 ORM 模型原来都从 `app.core.database` 导入 `Base`，只删除 `main.py` 的 `SessionLocal` 导入仍会间接创建旧 Engine。本轮把纯 ORM 元数据 `Base` 拆到 `app/core/database_base.py`，模型导入只定义表结构，不创建数据库运行资源；`app/core/database.py` 继续重导出同一个 Base，维持历史初始化脚本和测试兼容。

### 用户第二次主动复述与精度补强

用户已能主动串联 `Settings -> create_app_runtime -> app.state.runtime -> 请求消费 -> shutdown`，并正确理解配置合法但 PostgreSQL 不可达时应用仍可存活、就绪返回 503，以及 DeepSeek 不进入主动健康探测。

本次复述暴露出四个需要在 U1 验收前修正的精度点：

1. `app = FastAPI(lifespan=app_lifespan)` 只是构造应用对象并注册生命周期函数，不表示服务器已经启动；Uvicorn/TestClient 进入 lifespan 时才执行 `yield` 前的启动逻辑；
2. Settings 的主要来源优先级是显式构造参数、进程环境变量、当前工作目录 `.env`、字段默认值，不能把进程环境变量并入含义不清的“启动传参”；
3. Runtime 关闭不是先进先出，而是按资源创建责任的逆序尝试：DeepSeek Client、reader Engine、primary Engine；请求级 Session 更早在各自请求/查询结束时关闭；
4. `Request` 是 FastAPI 为单次 HTTP 请求提供的上下文，它持有 `request.app` 引用，但不属于 `AppRuntime` 资源包。依赖函数通过这条引用定位 `app.state.runtime`，再创建请求级 Session 或返回共享资源。

失效 DeepSeek Key 的边界也需要按公共接口区分：配置结构校验通过、数据库就绪不受影响；真实调用时上游鉴权失败被安全收束，主演示 `POST /analytics/questions` 返回受控 503，历史 AI 草稿接口当前把 `OpenAIError` 映射为 502。两者都不能返回原始 Key、供应商异常或堆栈。

用户确认上述精度补强已经看懂并可以理解，未来面试表达可以沿该逻辑组织；当前学习推进不再绑定为必须当场再次完整复述。U1 仍保留关键边界理解和代表性实测作为验收依据，面试化表达集中放到 Stage4 总复习和 U8 演示交付环节训练。

### 为什么 Engine 使用 `dispose()` 而不是 `close()`

SQLAlchemy 对象处于不同资源层级：

```text
Engine
└── Pool（连接池）
    ├── DBAPI connection A
    ├── DBAPI connection B
    └── ...

Session / Connection
└── 在一次业务操作中从 Pool 借用连接
```

`Engine` 不是一条数据库连接，而是数据库方言、连接配置、连接池和内部缓存的长期入口，因此没有与单连接相同语义的 `close()`。

| 操作 | 对象层级 | 准确含义 |
|---|---|---|
| `Session.close()` | ORM 会话 | 结束当前会话使用，释放其事务/连接资源回连接池 |
| `Connection.close()` | 一条借出的 SQLAlchemy Connection | 回滚未结束事务，并通常把底层 DBAPI 连接归还连接池；连接池可能继续保持真实连接 |
| `Engine.dispose()` | Engine 所拥有的连接池 | 丢弃旧连接池并关闭其中已归还、空闲的连接；适合应用不再使用该数据库时释放池资源 |

`dispose()` 不会强行关闭仍被其他代码借出的连接。因此正确关闭顺序依赖请求级 Session/Connection 已在请求结束时归还；FastAPI 停止接收并完成在途请求后，lifespan shutdown 再 dispose 进程级 Engine。

`Engine.dispose()` 后 Engine 对象理论上仍可在再次使用时建立新连接池，但本项目 shutdown 后不再保留或复用该 Runtime。这里的 `dispose` 语义是“释放这个应用生命周期持有的连接池”，而不是“关闭某一条连接”。

## 验证结果

配置、生命周期、正式 API 接线和健康实现已转为仓库内正式自动化测试。2026-08-25 当前验证结果：

```text
接线最终定向回归：46 passed, 1 warning
项目全量回归：615 passed, 38 skipped, 1 warning
git diff --check: passed
```

自动化案例覆盖配置默认值与密钥遮蔽、主要非法配置、不可变设置、环境变量读取与缓存刷新、运行资源绑定、部分创建失败回收、关闭异常隔离、lifespan state 发布/移除、正式应用导入无旧资源副作用、请求级 Session 关闭、共享 Client/模型/reader 工厂接线、存活无外部调用，以及就绪聚合和安全失败响应。自动化测试没有调用 DeepSeek。

全量回归中的 38 个跳过项是缺少其特定外部运行前提时主动跳过的既有集成案例；测试套件没有失败。1 条警告来自 FastAPI/Starlette TestClient 的上游弃用提示，不属于 U1 功能回归问题，留待 U7 统一测试入口和依赖治理时处理。

当前只读审计基线：

- 项目分支 `dev`；
- HEAD `5a5338e`；
- Stage4 U1 改动尚未提交，工作区非干净状态符合进行中预期；
- 本次全量回归 `615 passed, 38 skipped, 1 warning`；
- `/health` 与 `/health/live` 返回 `200 + alive`；`/health/ready` 按两个数据库组件返回 `200 + ready` 或 `503 + not_ready`；
- 当前应用没有 Dockerfile 或 Compose 文件。

真实生命周期与数据库烟雾验证：

```text
本地完整配置与已初始化数据库：
live  200 {"status": "alive"}
ready 200 {"status": "ready", "components": {"primary_database": "ready", "analytics_reader": "ready"}}

替换为不可达数据库 Engine：
live  200 {"status": "alive"}
ready 503 {"status": "not_ready", "components": {"primary_database": "not_ready", "analytics_reader": "not_ready"}}
```

两次验证都没有调用 DeepSeek，公共失败响应没有底层异常、连接串或 SQL。

用户于 2026-08-25 亲自在运行中的 Uvicorn 服务上执行：

```text
GET /health/live
-> HTTP 200
-> {"status":"alive"}

GET /health/ready
-> HTTP 200
-> {"status":"ready","components":{"primary_database":"ready","analytics_reader":"ready"}}
```

用户实际输出与 Agent 的自动化和真实数据库烟雾结果一致，代表性健康接口验收通过。

## 业务与技术边界

- 健康响应不能暴露凭据、完整数据库地址、模型原文、SQL 或底层异常；
- 就绪成功只表示当前已编码的检查通过，不表示系统具备高可用或所有外部依赖永远正常；
- 当前项目仍只处理脱敏线索草稿和固定六指标运营问数；
- 本 Unit 不增加医疗判断、敏感明细、写操作或通用数据库能力；
- 本 Unit 不处理认证、多租户、限流、监控平台或公网部署。

## 复习主线

完成 U1 后，用户应能脱离代码回答：

1. 代码、普通配置、密钥和运行时状态分别是什么？
2. 为什么 `.env.example` 可以提交，而真实 `.env` 不能提交？
3. 为什么配置字段存在不等于外部依赖可用？
4. 为什么进程存活不等于服务已经能接收问数请求？
5. 存活检查和就绪检查分别应该检查什么？
6. 为什么健康检查不应该真实调用 DeepSeek？
7. 为什么 reader 缺失时不能回退管理连接？
8. 数据库在线但表或安全视图未初始化时，服务应该怎样表达？
9. 配置或健康失败时，调用方、日志和运维人员分别应该看到什么粒度的信息？
10. U1 的配置合同如何成为 U2 Dockerfile 和 U3 Compose 的前置输入？

## 当前学习记录

- 日期：2026-08-25；
- 投入时长：约 3 小时；
- 能量：6/10；
- 用户背景补充：既往 Java/大数据工作以纯开发为主，没有覆盖完整部署实施流程；
- 用户真实感受：这是迄今所有 Stage 中学习得最懵的 Unit；推进中能够理解 Agent 划分的每一小块知识，但脑中缺少总纲性关系，因此完成后仍对“我学过了”很不自信；用户希望记录该缺口并在未来合适时机复习，同时不因单个 Unit 不稳长期阻塞推进、影响学习积极性；
- 当前稳定理解：Stage4 需要补齐从代码到可运行交付之间的能力，而不是继续堆 AI 功能；已接受四类对象、存活/就绪划分、五条失败边界、第一版字段合同和具体就绪检查对象；
- 当前稳定理解：用户已经能建立五字段配置对象、数据库 URL 字段校验、数据库名跨字段校验和缓存入口；
- 当前稳定理解：用户已经能建立并解释五字段配置对象、配置来源、字段/跨字段校验、不可变缓存和配置/运行状态边界；已确认 lifespan、AppRuntime、进程级/请求级资源和失败边界；
- 当前稳定理解：用户已经能建立并解释五字段配置对象和初始化过程，并亲手完成通过隔离验证的 `AppRuntime`、资源创建/释放与 lifespan 第一版；
- 当前稳定理解：Engine 是连接池和数据库访问入口，不是一条可直接 `close()` 的连接；请求级 Session/Connection 先归还资源，应用 shutdown 再 `dispose()` Engine 的连接池；
- 当前实现事实：正式 API 已通过 `Request -> app.state.runtime -> Depends` 取得进程级资源，主数据库 Session 由请求级依赖创建并在 `finally` 关闭；存活和就绪端点已实现并通过正反向烟雾验证；
- 当前理解状态：用户确认已看懂正式 API 依赖流、逆序资源释放、Request 与 Runtime 的关系，以及存活/就绪和失效 Key 的精确边界；不要求当场再次完整复述；
- 用户实测：`/health/live` 和 `/health/ready` 均返回与合同一致的 HTTP 200 及结构化状态；
- 当前不稳定理解：局部内容可以跟进理解，但“配置 -> startup -> 运行资源 -> 请求 -> 健康 -> shutdown”的总纲尚未形成稳定心智模型；
- 补强策略：不整单重学、不阻塞 U2；在 U2 首次镜像运行、U3 Compose 全链运行以及 Stage4 总复习/U8 三个时点定点回看；
- 验收结论：用户明确确认 `S4-U1 验收可以通过`；工程验证和代表性实测均通过，允许完成 Git 收束后进入 U2。

## U6 后定点复习校正

2026-09-02 回归 `.env.compose` 中模型 timeout 变化的生效链时，用户准确判断“仅改环境配置不需要 rebuild，应 recreate 容器”，但仍把 `docker restart` 不生效归因于进程内 Settings 缓存和 Runtime 资源继续存在。精确边界如下：

```text
restart 旧容器
-> 旧 Uvicorn 进程退出
-> 进程内 Settings 缓存、Runtime、Engine、sessionmaker 和 Client 随进程消失
-> 同一个容器按创建时已经固化的旧环境变量启动新进程
-> 新进程仍据此构造旧值对应的新 Settings 和资源

recreate API 容器
-> Compose 重新读取当前配置并创建带新环境变量的容器
-> 新进程据此构造新的 Settings、Client timeout、RetryPolicy 和 Runtime
```

因此阻止 `.env.compose` 新值通过 restart 生效的根本原因不是进程内对象跨重启存活，而是容器创建时确定的环境配置没有改变。只需 recreate API 容器；数据库容器、Compose 数据卷和未变化镜像不需要重建或删除。

同轮数据库中断场景中，用户能够确认 API 进程内 Runtime、Engine、sessionmaker 仍存在，且这些对象的存在不能证明数据库可达；对 `ready` 应返回 503 还是 500 及 Session 的惰性连接边界仍不稳定。精确口径为：数据库停止后 `live=200`，就绪检查把组件异常收束为受控 `ready=503`；`sessionmaker` 仍可构造请求级 `Session`，通常到第一次 `execute()`、flush 或其他需要数据库 I/O 的操作时，Session 才通过 Engine 连接池取得连接并暴露连接失败。请求依赖仍在 `finally` 中关闭 Session。
