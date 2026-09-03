# Stage4-U3 Compose 编排、初始化与烟雾验证记录

学习日期：2026-08-25 起

Unit 状态：已验收；三服务 Compose、隔离首次启动、数据卷持久化、初始化失败边界、三路公共问数和全量回归已通过，用户于 2026-08-26 确认 S4-U3 通过

学习范围：把 S4-U1 的配置、资源和健康合同以及 S4-U2 的 FastAPI runtime 镜像，与隔离 PostgreSQL、一次性初始化任务、容器网络和数据卷组合成可重复启动、可判断失败位置、可安全清理的本地交付单元

关联文档：

- [Stage4-U1 生产配置合同与健康语义记录](Stage4-U1-生产配置合同与健康语义记录.md)
- [Stage4-U2 FastAPI 应用容器化记录](Stage4-U2-FastAPI应用容器化记录.md)
- [Stage3-U3 合成数据与人工标准答案记录](Stage3-U3-合成数据与人工标准答案记录.md)
- [Stage3-U4 安全分析视图与数据库只读身份记录](Stage3-U4-安全分析视图与数据库只读身份记录.md)
- [S4-U1 至 U3 执行跟踪表](../../../职业发展·AI领域/执行跟踪表/S4-U1至U3执行跟踪表.md)
- [Stage4 执行总控](../../../职业发展·AI领域/执行跟踪表/Stage4执行总控.md)

## 这份学习记录解决什么问题

U1 已定义服务需要什么配置、运行资源何时创建和释放、存活与就绪分别代表什么；U2 已把正式 FastAPI 入口、runtime 依赖、非 root 身份和默认命令封装成应用镜像。U3 需要回答：

> 怎样在不依赖历史 `yitai-postgres`、本机手工命令和个人记忆的情况下，让隔离 PostgreSQL、表与合成数据、安全视图与只读角色、FastAPI 应用按明确条件组成一个可重复验证的本地系统？

第一组关系：

```text
U1：定义进程运行合同
-> U2：形成可重复构建的应用镜像
-> U3：组合数据库、初始化、网络、状态和应用，形成可重复启动闭环
```

## 与 AI 转型和就业目标的关系

AI 应用后端岗位通常不只要求提交能在个人虚拟环境运行的业务代码，还需要说明数据库、模型配置、初始化、应用进程和健康判定如何形成可交付系统。U3 的就业价值是补齐用户过去“纯开发”经历中较少覆盖的部署实施链：能阅读和维护最小 Compose，能从失败现象定位配置、镜像、网络、数据持久化、初始化或应用就绪层，而不是成为 DevOps 或 PostgreSQL 运维专家。

## 掌握深度与分工

### 用户必须亲自掌握

- Compose 服务与容器实例的区别；
- 应用容器为什么不能用 `localhost` 访问数据库容器；
- 默认容器网络、服务名和端口的关系；
- 数据卷与容器文件系统的区别；
- PostgreSQL 健康、初始化任务成功和 API 就绪为什么是三个不同条件；
- 一次性初始化任务为什么不应混入每个 API 请求或每次健康检查；
- 面对数据库不健康、初始化失败、API 存活但未就绪时，能判断故障层次；
- 隔离项目名、隔离数据卷与历史开发数据库的安全边界。

### 用户能阅读理解即可

- Compose YAML 的完整语法和全部字段；
- `pg_isready`、健康检查间隔和重试次数的机械参数；
- Shell 引号、环境变量插值和重复命令细节；
- PostgreSQL 镜像内部目录、entrypoint 脚本和系统用户细节；
- Docker Desktop 的底层虚拟机、iptables/DNS 实现。

### Agent 负责的机械工程工作

- 重复 Compose YAML、健康检查和环境变量映射；
- 隔离项目名、临时数据卷和清理命令；
- 初始化顺序、重复执行与失败变体的自动验证；
- 统一烟雾命令、日志收集、文档和 Git 收束；
- 不承载核心取舍的 Shell 转义与格式整理。

### 本 Unit 明确不深入

- PostgreSQL 高可用、主从、备份平台和容量调优；
- Kubernetes、Helm、云数据库、镜像仓库和公网发布；
- TLS、域名、认证、多租户和 RLS；
- Redis、队列、后台任务平台和分布式锁；
- 生产 Secret Manager；
- 把本地 Compose 描述为生产高可用部署。

## 从 U1/U2 继承的已验收基线

- `AppSettings` 从运行环境读取两个数据库 URL 和 DeepSeek Key，结构非法时启动失败；
- lifespan 创建进程级 Settings、Engine、sessionmaker 和 DeepSeek Client，并在 shutdown 释放；
- `/health/live` 不访问外部依赖；
- `/health/ready` 检查主库表、固定 reader 身份、只读事务和三个安全视图，不调用 DeepSeek；
- 应用镜像 `yitai-leadcare-ai:s4-u2-runtime` 使用 Python 3.12 slim、精确 runtime 依赖、`app_user` 和 exec-form Uvicorn CMD；
- 镜像不包含 `.env`、本机虚拟环境、测试、文档或数据；
- 无数据库时容器 `live=200`、`ready=503`，且停止时 lifespan shutdown 完整执行；
- U2 项目提交为 `9b1ced1`，提交后工作区干净。

## 前置审计（已完成）

2026-08-25 只读审计结论：

```text
Docker Compose：v5.3.1

历史数据库容器：yitai-postgres
镜像：pgvector/pgvector:0.8.5-pg16-trixie
架构：linux/arm64
状态：running
宿主机端口：0.0.0.0:5432 -> 5432
数据卷：yitai_pgdata -> /var/lib/postgresql/data
网络：默认 bridge
重启策略：no
```

历史镜像与 Stage2 已验收的 PostgreSQL 16、pgvector server extension 0.8.5、Trixie/glibc 环境一致，可作为 U3 新数据库服务的镜像候选；U3 不挂载历史 `yitai_pgdata`，也不使用宿主机 5432。

现有初始化入口：

| 入口 | 当前职责 | 幂等/失败边界 |
|---|---|---|
| `app.db.init_db` | 创建 `analytics` Schema 和全部已注册 ORM 表 | `CREATE SCHEMA IF NOT EXISTS` 与 `create_all` 可重复；要求目标数据库已启用 vector 扩展 |
| `app.db.seed_analytics` | 调用建表后写入固定 `3/8/21` 合成数据 | 使用固定 ID 和 `merge`；发现集合外 ID 时拒绝覆盖并失败 |
| `app.db.init_analytics_security` | 创建/校准 reader、三个安全视图和最小权限 | 角色、视图、撤权和授权可重复；reader 配置或成员关系异常时失败 |

当前缺少统一初始化入口，且 `init_db` 没有执行 `CREATE EXTENSION vector`。pgvector 镜像只提供扩展文件，不会自动在每个新数据库启用扩展；全新数据卷必须先显式执行 `CREATE EXTENSION IF NOT EXISTS vector`，否则创建 `knowledge_chunks.embedding vector(512)` 会失败。

现有初始化脚本仍通过旧 `app.core.database` 读取 `DATABASE_URL`；U3 一次性服务必须显式注入容器内数据库 URL，不允许落回 `localhost` 开发默认值。`safe_views.sql` 位于 `app/` 内，已进入 U2 runtime 镜像；同一镜像可以通过覆盖 CMD 执行一次性 Python 初始化。

U3 不导入 13 条 Stage2 embedding 知识数据。全新库会创建空的 `knowledge_chunks` 表，但 Stage3 主演示只初始化固定 `3/8/21` 分析数据。这样保留 U2 的在线/离线依赖边界，不把 Sentence Transformers、PyTorch 或本地模型重新塞回 API 镜像。

## 五个核心对象的完整关系（已确认）

第一版使用三个 Compose 服务。服务标识与中文含义：

| 服务标识 | 中文名称 | 持续时间 | 唯一职责 |
|---|---|---|---|
| `db` | PostgreSQL 数据库服务 | 长期运行 | 保存数据、提供 PostgreSQL 16 与 pgvector server 能力 |
| `db-init` | 数据库一次性初始化服务 | 成功后退出 | 启用 vector、建表、写入 `3/8/21`、建立 reader 与安全视图 |
| `api` | FastAPI 应用服务 | 长期运行 | 启动 U2 镜像，对外提供 HTTP 接口与 live/ready |

完整关系：

```text
Compose 项目：yitai-leadcare-ai-u3（隔离命名空间）
│
├── db：pgvector PostgreSQL 镜像
│   ├── 容器内监听 5432
│   ├── 数据写入项目专属 postgres_data 卷
│   └── pg_isready 成功 -> service_healthy
│
├── db-init：复用 FastAPI runtime 镜像，覆盖默认 CMD
│   ├── depends_on db: service_healthy
│   ├── 通过 Compose 网络访问 db:5432
│   ├── CREATE EXTENSION IF NOT EXISTS vector
│   ├── create schema/tables
│   ├── seed fixed 3/8/21
│   ├── create/calibrate reader + safe views
│   └── 全部成功 exit 0；任一步失败 exit non-zero
│
└── api：FastAPI runtime 镜像
    ├── depends_on db-init: service_completed_successfully
    ├── DATABASE_URL / reader URL 都使用 db:5432
    ├── 容器内监听 8000，Mac 默认映射 18000
    ├── live 只判断进程
    └── ready 检查已初始化数据库和 reader
```

五个对象在图中的位置：

1. **服务**：Compose 中的运行角色定义；一次 `up` 会按服务定义创建容器实例，服务不是某一个固定容器；
2. **网络**：Compose 为同一项目创建默认网络和 DNS，`api`/`db-init` 通过服务名 `db` 访问数据库；容器中的 `localhost` 只指向容器自己；
3. **数据卷**：`postgres_data` 保存 PostgreSQL 状态，删除/重建 `db` 容器不等于删除卷；卷名由 Compose 项目名前缀隔离，不使用 `yitai_pgdata`；
4. **健康依赖**：`db` 接受连接只表示基础设施健康，不表示表、数据和权限已建立；
5. **一次性任务**：`db-init` 把可重复初始化变成显式成功/失败关卡，API 只在它 exit 0 后启动。

Compose `depends_on` 条件的中英文映射：

| 条件值 | 中文名称 | 准确含义 | 本项目触发语境 |
|---|---|---|---|
| `service_started` | 依赖服务已启动 | 依赖容器进程已经启动，不保证内部能力可用 | 本项目不把它用于数据库或初始化关键关卡 |
| `service_healthy` | 依赖服务已健康 | 依赖服务定义的 healthcheck 已成功 | `db-init` 等待 `db` 能接受目标数据库连接 |
| `service_completed_successfully` | 依赖任务已成功完成 | 一次性依赖容器已以退出码 0 结束 | `api` 等待 `db-init` 完成扩展、表、数据和权限初始化 |

`depends_on` 只管理启动阶段的依赖条件。初始化后数据库再次故障时，Compose 不会因为这两行条件自动停止或修复 API；运行期真实状态继续由 U1 readiness 表达。

## 第一版合同与取舍（2026-08-26 已确认）

### 服务与镜像

- `db` 固定使用已验证的 `pgvector/pgvector:0.8.5-pg16-trixie`；
- `db-init` 与 `api` 复用同一 U2 Dockerfile/runtime 依赖，Compose 负责构建本地应用镜像；
- 不设置固定 `container_name`，让 Compose 项目名隔离容器、网络和卷。

### 配置与密钥

- 新增未提交的 `.env.compose` 和可提交的 `.env.compose.example`；
- `.env.compose` 保存本地 Compose 所需的 PostgreSQL 用户/密码/数据库、reader 密码、DeepSeek Key、模型配置和宿主机端口；
- Compose 在容器环境中构造使用 `db:5432` 的两个数据库 URL；现有 `.env` 继续服务从 Mac 启动的本地开发，不混用 `localhost` URL；
- 真实密钥不进入 Compose YAML、镜像、Git 或日志；本地环境变量仍可被具有 Docker 管理权限的人通过 inspect 查看，不冒充生产 Secret Manager。

### 端口、网络和数据卷

- API 默认绑定 Mac `127.0.0.1:18000 -> api:8000`；
- PostgreSQL 如需支持宿主机集成测试，只绑定 `127.0.0.1:15432 -> db:5432`，不占用历史 5432，也不暴露到全部主机接口；
- 使用 Compose 默认网络，不创建额外网络层；
- 使用项目专属命名卷 `postgres_data`，普通 `down` 保留数据，只有精确项目下的显式 `down --volumes` 才删除。

### 初始化顺序与重复启动

统一 Python bootstrap 顺序：

```text
enable vector extension
-> create schema/tables
-> seed fixed 3/8/21
-> calibrate reader/safe views
-> exit 0
```

上述动作全部设计为可重复；再次 `up` 可以重新校准而不增加固定数据。若发现非标准合成 ID，不删除未知数据，初始化失败并阻止 API 启动。U3 不引入 Alembic；`create_all` 只覆盖当前学习项目的首次建表，生产 Schema 版本迁移仍是明确差距。

### 五条失败边界

1. Compose 必填配置缺失：在配置展开或容器启动前失败，不使用隐式默认密码；
2. `db` 不健康：`db-init` 不运行，`api` 不启动；
3. `db` 健康但初始化任一步失败：`db-init` 非零退出，`api` 不启动；
4. 初始化成功后数据库运行期故障：API 进程可继续 live 200，但 ready 503；Compose `depends_on` 不冒充运行期自动恢复；
5. DeepSeek Key 形式合法但失效或供应商不可达：启动和 ready 不调用模型，真实智能问数请求按既有受控失败合同响应。

补充数据保护边界：若持久卷中出现标准集合外 ID，seed 主动失败，不删除未知数据；测试清理只针对精确 U3 项目名生成的容器、网络和卷，绝不删除 `yitai-postgres` 或 `yitai_pgdata`。

### 用户与 Agent 分工提案

- 用户亲手完成统一 bootstrap 的核心顺序第一版，以及 Compose 三服务/两段 `depends_on` 的代表性第一版；
- Agent 补环境变量展开、healthcheck、端口、卷、Shell 引号、重复 YAML、测试和烟雾机械内容；
- 用户亲自参与一次全新卷启动，判断数据库不健康、初始化失败和 API ready 503 的故障层次，并验收三路公共问数；
- Agent 负责隔离项目执行、日志/数据/权限核对、失败变体、清理、文档与 Git 收束。

## 实现映射（已完成）

计划使用的新增标识与中文含义：

| 标识 | 中文名称 | 职责 | 当前状态 |
|---|---|---|---|
| `app.db.bootstrap` | 数据库总初始化入口模块 | 只负责编排已有初始化能力，不复制建表、合成数据或权限业务逻辑 | 用户第一版已完成 |
| `bootstrap_database()` | 执行数据库完整初始化 | 按依赖顺序触发 vector、表、固定数据和安全边界初始化；任一步异常直接向外传播，使一次性容器非零退出 | 用户第一版已完成，假函数测试已通过 |
| `compose.yaml` | Compose 运行说明书 | 逐个登记 `db`、`db-init` 和 `api` 的镜像、配置、网络、卷与启动门禁 | 三个 service 已完成静态校验和隔离真实启动 |
| `postgres_data` | Compose 数据库命名卷 | 独立于 DB 容器保存 PostgreSQL 数据，不复用历史 `yitai_pgdata` | 已创建项目专属卷；`down` 保留、容器重建后数据仍在 |
| `scripts/compose-local` | 本地 Compose 统一入口 | 固定项目名、Compose 文件和配置文件，清除调用进程的同名变量遮蔽 | 真实 `config`、`ps` 已通过 |
| `scripts/smoke-compose` | Compose 烟雾验证入口 | 不打印密钥，真实校验 live、ready 与回答/澄清/拒绝三路公共结果 | 五项检查全部通过 |

`bootstrap_database()` 成功摘要的字段映射：

| 字段 | 中文名称 | 准确含义 |
|---|---|---|
| `analytics_data` | 分析演示数据初始化摘要 | 固定合成发布内容、线索和阶段事件的初始化数量摘要 |
| `analytics_security` | 分析安全边界初始化摘要 | 目标数据库、只读角色和安全 Schema 的校准结果摘要 |
| `contents` | 发布内容数量 | 固定合成发布内容的数量，当前应为 3 |
| `leads` | 线索数量 | 固定合成线索的数量，当前应为 8 |
| `stage_events` | 阶段事件数量 | 固定合成阶段事件的数量，当前应为 21 |
| `database` | 目标数据库 | 管理连接与 reader 配置共同指向的数据库名称 |
| `reader_role` | 只读角色 | 智能问数只能使用的固定 PostgreSQL reader 角色 |
| `safe_schema` | 安全 Schema | reader 获准读取三个安全视图所在的 Schema |

总入口采用 fail-fast（失败立即终止）语义：不捕获并吞掉下层异常。任一步失败时，Python 模块以非零状态退出，使 `service_completed_successfully` 不成立并阻止 API 启动；成功摘要只在全部步骤完成后输出。

`db` service 第一组 Compose 字段与变量映射：

| 标识 | 中文名称 | 准确含义 |
|---|---|---|
| `services` | 服务定义集合 | 当前 Compose 项目中全部运行角色的说明书集合 |
| `db` | PostgreSQL 数据库 service | 数据库运行角色名称，同时作为 Compose 网络中的访问名称 |
| `image` | 容器镜像 | 创建当前 service 容器时使用的程序和文件系统模板；`db` 固定使用 `pgvector/pgvector:0.8.5-pg16-trixie` |
| `environment` | 容器环境变量映射 | 把 Compose 从外部取得的配置值注入目标容器 |
| `POSTGRES_USER` | 初始化管理角色 | PostgreSQL 镜像在空数据卷首次启动时创建的管理角色 |
| `POSTGRES_PASSWORD` | 初始化管理密码 | 空数据卷首次启动时为管理角色设置的必填密码，属于密钥 |
| `POSTGRES_DB` | 初始数据库名称 | 空数据卷首次启动时创建的目标业务数据库 |
| `POSTGRES_HOST_PORT` | PostgreSQL 宿主机端口 | Mac 访问 U3 数据库时使用的普通配置，缺失或为空时默认 15432 |
| `${VAR:?message}` | Compose 必填变量插值 | `VAR` 缺失或为空时在创建容器前失败并显示 `message`，否则使用其值 |
| `${VAR:-default}` | Compose 默认变量插值 | `VAR` 缺失或为空时使用安全普通默认值，否则使用显式值 |
| `ports` | 宿主机端口映射 | `127.0.0.1:15432 -> db:5432` 只供 Mac 本机访问；容器间不经过该端口 |
| `postgres_data` | PostgreSQL 命名卷 | 在当前 Compose 项目内声明并挂载到 `/var/lib/postgresql/data`，保存独立数据库状态 |
| `healthcheck` | 容器健康检查 | 定义 Docker 怎样周期判断 DB 容器内的 PostgreSQL 是否接受连接 |
| `test` | 健康检查命令 | Docker 每次检查时在目标容器内执行的命令；本项目使用单字符串形式 |
| `CMD-SHELL` | Shell 形式健康命令 | Docker 提供的固定执行形式；Compose 规范规定字符串 `test` 自动等价于 `CMD-SHELL` 加该字符串，因此 YAML 中无需显式写出 |
| `pg_isready` | PostgreSQL 连接状态检查工具 | 由 PostgreSQL/pgvector 镜像提供，不是 Docker 命令；成功只说明 PostgreSQL 接受连接 |
| `$$` | 延迟到容器内展开的美元符号 | Compose 把 `$$` 保留成一个字面量 `$`，随后由容器 Shell 展开容器环境变量 |
| `interval` | 健康检查间隔 | 两次常规检查之间等待 5 秒 |
| `timeout` | 单次检查超时 | 单次 `pg_isready` 最多等待 5 秒 |
| `retries` | 连续失败容忍次数 | 连续失败 10 次后将容器判为不健康 |
| `start_period` | 启动宽限期 | PostgreSQL 启动初期 10 秒内的失败不计入常规重试门槛 |
| `build.context` | 镜像构建上下文 | Compose 构建应用镜像时发送给 Docker Builder 的目录；`.` 表示当前项目目录 |
| `yitai-leadcare-ai:s4-u3-runtime` | U3 应用运行镜像标签 | U3 从当前 Dockerfile 构建并供 `db-init`、`api` 使用的镜像名称和阶段标签 |
| `command` | Service 运行命令 | 覆盖应用镜像默认 Uvicorn CMD；`db-init` 改为运行 `python -m app.db.bootstrap` |
| `DATABASE_URL` | 数据库管理连接 URL | `db-init` 用于启用扩展、建表、写入固定数据、创建角色和授权的管理连接 |
| `ANALYTICS_READER_DATABASE_URL` | 智能问数只读连接 URL | 提供固定 reader 角色、密码和目标数据库信息，后续也供 API 创建只读连接 |
| `ANALYTICS_READER_PASSWORD` | 智能问数 reader 密码 | Compose 本地环境必须显式提供的 reader 密钥，用于构造只读连接 URL |
| `api` | FastAPI 应用 service | 复用 U3 应用镜像且不覆盖默认 CMD，持续运行 Uvicorn/FastAPI |
| `API_HOST_PORT` | API 宿主机端口 | Mac 访问 U3 API 时使用的普通配置，缺失或为空时默认 18000 |
| `DEEPSEEK_API_KEY` | DeepSeek API 密钥 | API 启动时必填；不进入 `db` 或 `db-init`，不写入 Compose、镜像、日志或 Git |
| `.env.compose.example` | Compose 配置模板 | 可提交，只记录变量名、安全普通示例和空白密钥字段；直接使用会因密钥为空而失败 |
| `.env.compose` | Compose 本机配置 | 由用户从模板复制并在本机填写，不提交 Git、不粘贴到对话、不进入镜像 |

`environment` 映射左侧是容器内变量名，右侧 `${...}` 是 Compose 从 Shell 或显式 `--env-file` 读取的配置输入。三个 `POSTGRES_*` 初始化值只对空数据卷生效；已有数据卷保存的是数据库真实状态，修改环境变量不会自动修改已有角色、密码或数据库。

2026-08-26 静态展开验证：项目名 `yitai-leadcare-ai-u3` 生成默认网络 `yitai-leadcare-ai-u3_default` 和命名卷 `yitai-leadcare-ai-u3_postgres_data`；数据库端口展开为本机 `127.0.0.1:15432` 到容器 `5432`。未创建实际网络、卷或容器，且没有引用历史 `yitai_pgdata`。

`db` 健康边界：Docker 按 `healthcheck` 在 DB 容器内执行镜像自带的 `pg_isready`；健康只表示 PostgreSQL 接受连接，不验证账号密码、vector、表、固定数据、reader 或安全视图。`db-init` 仍必须等待该基础设施条件成立后执行完整初始化，API readiness 继续承担更深业务依赖检查。

IDE 兼容取舍：`healthcheck.test` 的列表形式和单字符串形式均符合 Compose 官方规范，且列表第一项可以是 `CMD-SHELL`。当前 IDE 对列表形式误报“应为单值”，因此改用官方定义的等价字符串形式；真实 `docker compose config` 在修改前后均通过。

`db-init` 配置关系：同一 Compose 项目中的 service 不会自动共享容器环境变量。Compose 在创建容器前从同一外部配置源取得 `POSTGRES_USER`、`POSTGRES_PASSWORD`、`POSTGRES_DB` 和 `ANALYTICS_READER_PASSWORD`，分别为 `db` 注入三个初始化变量，并为 `db-init` 构造两个使用 `db:5432` 的完整 URL。`db-init` 容器最终只收到两个 URL，不会因为同属一个项目而自动收到 `db` 的三个 `POSTGRES_*` 容器变量。

镜像默认命令归属：项目根目录 Dockerfile 不是 Compose 全局默认。`db` 没有 `build`，只使用 pgvector 镜像自身的 `ENTRYPOINT ["docker-entrypoint.sh"]` 与 `CMD ["postgres"]`；`db-init` 和 `api` 声明 `build.context: .`，才使用项目 Dockerfile 构建的应用镜像。`db-init.command` 只覆盖自己的应用镜像默认 CMD，`api` 不写 `command` 因而继续使用 Dockerfile 的 Uvicorn CMD，各 service 互不继承命令。

API 只显式注入两个数据库 URL 和必填 DeepSeek Key。`DEEPSEEK_BASE_URL` 与 `DEEPSEEK_MODEL` 继续由 U1 `AppSettings` 的集中默认值管理，避免 Compose 再复制一份默认值产生漂移；未来确需环境覆盖时再显式增加，不属于 U3 必需范围。

Compose 配置文件边界：命令通过 `--env-file .env.compose` 显式选择本机配置；Compose 先用它完成 `${...}` 插值，再把每个 service 明确声明的 `environment` 注入对应容器。但若调用 `docker compose` 的进程已有同名环境变量，进程变量会先于 `--env-file` 参与插值；所以“显式写了 env file”不等于“文件一定覆盖调用者环境”。`scripts/compose-local` 在调用 Compose 前只清除本项目约定的七个同名变量，使 `.env.compose` 成为它们的唯一插值来源，不清空整个 Shell 环境。`.env.compose.example` 的 `POSTGRES_PASSWORD`、`ANALYTICS_READER_PASSWORD` 和 `DEEPSEEK_API_KEY` 故意留空，直接使用模板应在资源创建前失败；`.gitignore` 明确排除 `.env.compose`。

真实配置遮蔽故障：用户在 `.env.compose` 中更新合法 Key 后，用户本机直读该文件调用官方余额接口和 `deepseek-v4-flash` 均成功，但由 Agent 重建的 API 容器仍返回 401。不输出 Key 的 SHA-256 前 12 位指纹证明：

```text
.env.compose 新 Key：a86a7b0fe2fa -> 宿主机余额接口 200
Codex 进程旧 Key：70cd4355a19b
API 容器实际 Key：70cd4355a19b -> 容器余额接口 401
```

这证明故障不在 DeepSeek、Clash 或 Docker 联网，而在 Compose 插值前已存在的旧进程环境。用户确认理解后，Agent 只对重建命令执行 `env -u DEEPSEEK_API_KEY`；新容器指纹变为 `a86a7b0fe2fa`，容器内余额接口返回 200。这个现场同时排除了 Settings 缓存问题：容器已被重建，新进程的 Settings 会重新初始化；关键是容器创建时到底被注入了哪个值。

连接 URL 结构：

```text
postgresql+psycopg://用户名:密码@主机:端口/数据库名
```

其中 `@` 后、下一个 `:` 前的 `db` 是 Compose 数据库 service 名称；它由 Compose 默认网络 DNS 解析，不写成 `${db}`。U3 为避免把 URL 编码变成额外学习范围，本地 `POSTGRES_PASSWORD` 和 `ANALYTICS_READER_PASSWORD` 限定使用字母、数字、下划线或连字符，不使用 `@`、`:`、`/`、`#` 等 URL 分隔字符。生产系统应使用正确的 URL 编码或 Secret 管理/配置构造能力，本 Unit 不把这一简化冒充生产密钥方案。

实施时先核对现有函数的真实包含关系：`seed_analytics_data()` 当前内部已经调用 `init_db()`，总入口不应为了让顺序“看起来完整”而无意义地重复建表。2026-08-26 已确认由 `init_db()` 在 `create_all()` 前执行 `CREATE EXTENSION IF NOT EXISTS vector`，让所有建表调用路径都具备相同前置保证；用户已完成第一版，Agent 已补假 Engine 顺序测试并得到 `1 passed`。

当前已完成 `init_db()` 的 vector 前置保证、统一初始化模块、三服务 Compose、配置样例、统一 Compose/烟雾入口、三路真实模型问数和全量回归；用户已确认正式验收通过。

## 验证矩阵（已完成）

已完成：

- `init_db()` 先启用 vector、再创建 Schema 和表：假 Engine 顺序测试 `1 passed`；
- 总入口先数据后安全、成功组合摘要、两类失败不被吞掉：假函数测试 `3 passed`；
- `db` 必填变量缺失：`docker compose config` 在创建资源前失败；
- `db` 注入临时假值：Compose 静态校验通过，解析为本机 15432、容器 5432、项目默认网络和独立命名卷；
- `db` healthcheck：`pg_isready`、参数和 `$$` 延迟展开通过静态校验；
- `db-init`：应用镜像构建标签、bootstrap CMD 覆盖、`db: service_healthy` 门禁和两个容器内数据库 URL 通过静默静态校验；
- 隔离项目 `yitai-leadcare-ai-u3` 首次启动成功，实际创建专属默认网络、`postgres_data` 卷和三个容器；
- `db` 进入 `healthy`，`db-init` 在完成 vector、表、`3/8/21`、reader 和三个安全视图后以退出码 0 结束，`api` 随后启动；
- `GET /health/live` 返回 200/alive，`GET /health/ready` 返回 200，主库和 reader 均为 ready；
- PostgreSQL 内已启用 vector，合成数据数量为 `3/8/21`，`analytics_safe` 下三个安全视图存在；
- 执行精确项目的普通 `down` 后，三个容器均被重建为新实例，原命名卷保留，数据仍为 `3/8/21`，初始化重跑仍以 0 结束；
- 使用独立临时项目与错误数据库用户验证初始化失败：`db` 健康、`db-init` 退出 1、`api` 只创建但未启动、宿主机 API 端口不可访问；
- 临时失败项目及其卷已精确清理；正式 U3 项目与历史 `yitai-postgres`/`yitai_pgdata` 均未受影响。

- 修正配置遮蔽后，三路公共问数均返回 HTTP 200：回答路为 `answered / new_lead_count = 6`，澄清路为 `clarification_required / missing_metric`，医疗越界路为 `refused / medical_judgment_request`；
- `scripts/smoke-compose` 将 live、ready 和上述三路固定为五项不泄密烟雾，首次真实运行全部 `[PASS]`；
- 本机 pytest 通过宿主机 `127.0.0.1:15432` 明确连接 U3 隔离主库与 reader，最终全量回归为 `657 passed, 1 warning in 9.04s`；warning 是既有 Starlette/httpx 弃用提示；
- 全量回归后重新核对真实 ORM 表名，`analytics.published_contents / leads / lead_stage_events` 数量仍为 `3/8/21`。

收束结论：工程验证和用户学习验收均已完成，本文件随 U3 中文提交完成 Git 收束。

执行环境注记：首次构建在 Codex 受限环境中因 Docker buildx 活动记录文件权限失败，获得已授权的 Docker 执行权限后原命令成功；这是 Agent 执行环境权限，不是 Compose 或应用错误。

## 当前学习记录

- 日期：2026-08-25 起；
- 投入时长：约 2–3 小时（用户原话为“2-3 小时 i guess”）；
- 能量：7/10；
- 用户基线：有 Java 后端和大数据纯开发经历，但缺少完整部署实施经验；U1/U2 局部内容能理解并通过真实验证，整体仍因 Docker 陌生而不稳定；
- 教学调整：第一版合同一次展示过多，用户在“service 与容器不是同一个概念”处明确反馈跳跃过快；随后撤回一次性确认要求，改按 service/容器、容器通信、数据卷、健康依赖、完整总图五步推进；
- 当前稳定理解：用户能解释 service 是可重建容器的运行说明书；API 容器使用 `db:5432`、Mac 使用 `127.0.0.1:15432`；容器与命名卷生命周期独立；三个 `depends_on.condition` 名称由 Compose 固定、具体检查和任务由项目定义；能够完整复述从 `compose up` 到 API 可访问的启动链；
- 当前措辞校准：退出码 0 使 `service_completed_successfully` 条件成立，而不是把退出码映射成自定义状态；容器内运行的是 PostgreSQL、Uvicorn/FastAPI 等进程，避免把 Compose service 与进程混称；
- 当前实现：用户增加 vector 前置保证、完成 bootstrap 和三个 Compose service 的代表性第一版；Agent 补四个纯单元测试、健康检查、环境模板、URL/格式加固、配置源防遮蔽入口、统一烟雾和隔离真实正反向验证；
- 当前状态：数据库总初始化入口、三服务 Compose、首次启动、持久化重建、初始化失败边界、三路公共问数与 `657 passed` 全量回归全部成立；
- 当前新增理解：用户已根据实际指纹证据确认，调用进程中的旧同名变量可以遮蔽 `--env-file` 中的新值；本机直读文件与容器运行时因此可能观测到不同结果；
- U6 后回归校正：用户能准确解释两个 Compose 项目各自在独立网络中使用 `db:5432` 不冲突、同一宿主机发布端口会冲突，且修改宿主机端口不会改变容器间连接地址；最后一问一度把 Mac 客户端地址说成 `db:25432`。准确边界是 `db` 只由 Compose 网络 DNS 解析，Mac 不在该网络中，应通过端口映射连接 `127.0.0.1:25432` 或 `localhost:25432`。
- 用户真实感受：Docker Compose 已经逐渐上道，但当前主要是在 Agent 引导下懂得阅读、判断和完成代表性片段，尚不能假定用户可以独立从零写出完整 Compose；
- 验收判断：这个依赖引导的熟练度缺口不推翻 U3 已成立的对象关系理解、亲手核心实现和真实故障定位；后续在 Compose 重复使用、U8 演示和 Stage4 总复习定点加固，不整单重学；
- 正式结论：用户于 2026-08-26 确认 S4-U3 验收通过。
