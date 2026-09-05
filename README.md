# Yitai LeadCare AI

乙太医学 C端线索承接与复盘助手。

> 第一次使用或所有服务都未启动时，直接查看：[从零启动完整服务](#从零启动完整服务)。

## 项目定位

本项目来自乙太医学 C端获客验证场景，当前处于 FastAPI 最小后端服务阶段。

它不是医疗诊断系统，也不替代医生或专家做专业判断。当前项目定位是：围绕小红书内容触达、私信/企微承接、线索记录和阶段复盘，探索一个轻量的 AI 辅助工具。

## 为什么做

乙太医学当前正在验证是否值得建立面向个人用户的第二增长入口。第一阶段的重点不是承诺涨粉、爆量或成交，而是验证：

- 小红书内容是否能带来有效咨询线索
- 哪类内容更容易触发评论、私信或留资
- 线索进入后是否能被及时记录和跟进
- 是否能形成后续复盘的数据依据

这个项目的价值不在于一开始就做复杂系统，而在于把真实业务链路拆成可记录、可辅助、可复盘的最小工具。

## 当前业务链路

当前业务链路可以简化为：

```text
小红书内容触达
-> 用户评论或私信
-> 用户发出第一条私信时立即建立一级线索记录
-> 引导进入企微
-> 收集症状关键词
-> 提示是否需要转专业人员
-> 随承接进展持续更新同一条线索记录
-> 阶段复盘
```

## 当前阶段

当前已建立基础项目结构、命令行文本统计脚本、FastAPI 后端服务、PostgreSQL 线索记录表、DeepSeek 大模型 API 最小接入、独立 RAG 实验闭环和受控智能数据问答闭环。Stage1 至 Stage3 均已正式验收，Stage4 正在补齐从代码到可部署交付之间的工程化能力。Stage4-U1 已建立集中配置、显式应用生命周期、进程级资源容器，以及存活/就绪健康语义；Stage4-U2 已完成 FastAPI 应用镜像、非 root 运行身份、在线/离线依赖边界、镜像内容排除和单容器正反向烟雾验证；Stage4-U3 已建立 PostgreSQL、一次性初始化任务与 API 的三服务 Compose 交付，并通过隔离首次启动、数据卷持久化、初始化失败门禁、配置源排障、三路公共问数和全量回归，已于 2026-08-26 通过用户验收。Stage4-U4 已实现请求 ID、单行 JSON 完成日志、智能问数业务结果映射和安全异常日志，并通过真实 Compose 回答/422 日志、敏感信息扫描、U1 至 U3 延迟复习和 `641 passed, 38 skipped` 全量回归，已于 2026-08-28 通过用户验收。Stage4-U5 已完成三个生产模型调用点的调用级观测、请求级 Token/成本汇总、版本化人民币价格快照和安全日志接线；自动化与真实 Compose 已验证一次调用、两次调用、线索草稿、人工加总和日志安全边界，已于 2026-08-30 通过用户验收。Stage4-U6 已关闭 SDK 黑盒重试，建立四类显式 timeout、失败分类、Retry-After/退避预算、最多两次应用尝试和逐 attempt 安全日志，并通过正常、恢复、立即停止、尝试耗尽、公共 502/503、全量回归和第二组主动复盘，已于 2026-09-03 通过用户验收。

当前线索文本 AI 能力定位为“线索整理草稿”：输入脱敏线索文本，返回候选症状关键词、上下文关键词、是否建议转专业人员复核、线索摘要、内部复核提醒和业务阶段建议。AI 草稿只返回给调用方，不直接写入数据库。智能问数作为独立能力，只在固定六指标和安全视图范围内返回聚合运营结果，不读取原始私信或敏感明细。

Stage2 第一组 U1 至 U6 已完成：明确 RAG 检索链路边界；为 PostgreSQL 启用 pgvector；使用 `BAAI/bge-small-zh-v1.5` 在本机 CPU 完成 embedding 最小探针；将已审核资料稳定解析为 13 个带来源元数据的语义 chunk；把正文、来源元数据和 512 维 embedding 可重复同步到 `knowledge_chunks`；并建立按审核状态和模型过滤、按余弦距离排序、返回正文与来源的 top-k 检索 service。当前 v0 检索基线暂定 `top_k=2`，尚未设置距离阈值；第一组停止在 retrieval，没有把检索结果交给 DeepSeek。

Stage2-U7 已完成独立的检索上下文组装层：把 Top2 候选转换为带请求内编号、来源标题、章节路径和正文的 `retrieved_context`，与脱敏 `lead_input` 一起组装为完整 system/user messages。当前可以人工预览完整 Prompt，但仍未调用 DeepSeek，也未修改现有 AI 草稿接口。

Stage2-U8 已完成独立 RAG 生成 probe：使用真实 Top2 和 U7 messages 调用 DeepSeek，保留模型原始输出、调用信息和检索来源，再复用现有 Pydantic 解析。首次草稿业务可接受，但固定 Prompt 已覆盖主要规则，当前样例尚未证明 RAG 带来增量价值。

Stage2-U9 已完成草稿级结构化引用和后端校验：模型只声明本次使用的 K1/K2，后端根据同一次检索结果拒绝额外字段、重复编号和越界引用，合法编号可以映射回真实来源与正文，`used_rag` 由后端推导。首次真实调用引用 K1 并通过人工语义验收，但引用合法仍不等于 RAG 已证明增量价值。

Stage2-U10 已完成首次固定 Prompt / 带引用 RAG 同样例对比：规则重叠样例中 RAG 没有增量；强购买意向样例中，RAG 使用已审核资料补充了固定 Prompt 未覆盖的专业复核规则；范围外天气样例中，强制 Top2 导致模型引用无关资料，说明编号合法不等于引用语义正确。当前三条探索样例不足以确定正式距离阈值，也不足以支持把 RAG 直接接入稳定 AI 草稿接口。

Stage2-U11 已建立第一版人工检索评估基准：27 条脱敏线索式输入覆盖直接正例、改写正例、场景正例、组合正例、完全无关负例和困难负例，并由人工预先标注 primary、supporting 和已知干扰 chunk。评估集覆盖当前 13 个正式知识 chunk，并通过独立契约测试校验编号、类型、正负例规则和来源身份。U11 只建立“试卷和标准答案”，尚未运行批量检索，也没有证明当前 Top2 效果良好。

Stage2-U12 已使用同一 embedding 模型、审核/模型过滤和 `top_k=2` 批量运行全部 27 条评估案例。无资料不足门槛基线为：正例 Hit@2 `89.47%`、Primary Hit@2 `78.95%`、平均 Precision@2 `73.68%`、平均 Recall@2 `55.70%`；8 条负例全部被错误放行。错误分类证明直接正例表现最好，场景正例综合表现最弱，组合正例更容易混入噪音；相关与无关候选距离已重叠，因此 U13 需要评估折中门槛，而不是寻找完美分界。

Stage2-U13 已使用 U12 的同一批 Top2 结果比较无门槛、`0.50`、`0.45`、`0.40` 和 `0.35` 四档最大余弦距离。当前独立 RAG 实验选择 `0.40`：总体放行候选纯度从 `51.85%` 提高到 `73.53%`，负例正确拒绝从 `0/8` 提高到 `6/8`，代价是 Hit@2 降至 `84.21%`、Primary Hit@2 降至 `73.68%`、平均 Recall@2 降至 `49.12%`。天气负例已变成空检索和空引用；平台配置困难负例仍误召回两条低距离资料，但 DeepSeek 在本次观察中未引用它们。`0.40` 只是小样本下的实验门槛，不是通用相关性判断或稳定接口的生产配置。

Stage2 已于 2026-08-04 正式验收完成。U1 至 U13 建立了知识准备、在线 RAG 和离线评测三条链路；约 3 小时的阶段总复习重新串联了 U11 的人工标准、U12 的无门槛批量评测和 U13 的门槛实验。当前结论是“已完成可检索、可追溯、可生成、可引用、可评测并能表达部分资料不足的独立 RAG 实验闭环”，不表示已经达到生产可用，也不表示 `0.40` 是通用生产门槛。

Stage3 第一组业务语义与安全数据底座已完成。S3-U1 已完成乙太 C 端内容获客与线索运营复盘语境、六个核心指标、回答/澄清/拒绝契约和完整智能问数数据流；S3-U2 已完成 `analytics` Schema 下内容、线索、阶段事件三个最小 ORM 模型及真实数据库约束验证；S3-U3 已使用固定的 3 条内容、8 条线索和 21 条阶段事件建立可人工核算的合成 Ground Truth，并完成六指标人工标准 SQL、数据库拒绝与业务语义异常矩阵；S3-U4 已建立 `analytics_safe` 三个显式列视图、独立 `yitai_analytics_reader`、专用 Session 工厂和最小权限初始化，并通过真实 reader 的允许/拒绝回归。S3-U1 至 U4 均已验收通过。S3-U5 已建立三路问题决策、受控结构化查询意图、跨字段合同、请求时间解析和固定澄清/拒绝提示，并通过 57 个独立回归案例，已于 2026-08-14 验收通过。S3-U6 已完成六指标语义上下文、三个安全视图 Schema 上下文、分层 SQL 生成 Prompt、原始候选合同和独立 probe；`deepseek-v4-flash` 的七条基础候选及一条过滤/内容分组/Top3 组合候选均通过人工逻辑对照，并已于 2026-08-15 正式验收通过。S3-U7 已使用固定版本 SQLGlot 完成单语句、只读结构、查询形状、安全对象、字段作用域、通配投影和函数白名单校验；76 个 U7 自动化案例覆盖九项拒绝原因、固定原因优先级和 U6 八条真实候选原文保持，已于 2026-08-17 正式验收通过。S3-U8 已由用户亲手完成严格结果 Schema 和受限执行服务第一版；37 个无数据库回归及 11 个真实 reader 集成案例覆盖固定身份、只读事务、事务内超时、流式 `max_rows + 1` 限量取数、结构化结果、失败分类、超时后恢复和 U6 八候选对 U3 Ground Truth。载入 reader 配置后的项目全量为 `339 passed, 1 warning`，用户已于 2026-08-19 正式验收通过。S3-U9 已完成确定性结果解释、指标口径、数据来源、适用性和失败合同；定向联合回归 `175 passed`，U6 至 U9 八条真实 reader 链路 `8 passed`，带 reader 项目全量 `495 passed, 2 warnings`，用户已于 2026-08-20 正式验收通过。S3-U10 已冻结 30 条人工评测基准：`16 query + 8 clarify + 6 refuse`，八个澄清原因和六个拒绝原因均各覆盖一次，结构、配额和事实回归为 `37 passed`，项目全量回归为 `494 passed, 38 skipped, 1 warning`；用户已于 2026-08-21 正式验收通过。S3-U11 已实现最小自然语言解析、双轨批量运行、八层端到端比较、五层人工意图诊断、错误分类和独立草稿报告。修复后真实 `deepseek-v4-flash` / reader 草稿已运行 30 条端到端与 16 条分层诊断；代表性输出与 138 项 SQL 语义要求均已审阅。最终汇总为端到端 `30/30`、安全终止 `14/14`、人工意图分层诊断 `15/16`；唯一分层失败源于模型生成未审核的 `UNION ALL` 结构并被 U7 拒绝。用户认可汇总结论后，最终报告已写入 `finalized=true`：端到端 `30/30`、安全终止 `14/14`、人工意图分层诊断 `15/16`；唯一分层失败仍为被 U7 拒绝的 `S3E-002 / UNION ALL`。用户已于 2026-08-23 正式确认 S3-U11 验收通过，本次提交完成 Git 收束。S3-U12 已实现 `POST /analytics/questions` 公共接口、四类响应合同、服务端依赖装配和生产问数编排；真实 DeepSeek/reader 已分别展示回答、澄清和拒绝结果，用户又亲自通过 `/docs` 调用并确认公共回答正常，带 reader 全量回归为 `623 passed, 1 warning`。用户已于 2026-08-23 正式确认 S3-U12 验收通过，本次改动完成 Git 收束。

Stage3 已于 2026-08-24 正式验收完成。约 3 小时的阶段总复习重新连接了长期业务与安全底座、在线智能问数和离线双轨评测，并通过新场景复查批次时间、阶段推进用时、AST 安全与业务正确性、线上无答案本、HTTP 状态、评测时序、生产边界和多租户隔离。当前结论是“已完成面向固定六指标、三个安全视图和 PostgreSQL 的受控智能问数原型”，不表示已经构建通用智能 BI，也不表示任意线上问题的 SQL 业务语义都能被自动证明。

当前不包含：

- 将独立 RAG 生成路径接入现有 AI 草稿接口
- 自动引用语义一致性判断
- 面向稳定接口的生产门槛、配置管理和持续监控
- 低距离困难负例的自动语义拒绝、混合检索或 rerank
- 对“这不是一条适用线索”的整单业务适用性拒绝
- Agent 工作流
- 自动入库的 AI 线索分析
- 自动替代专业人员回复用户
- 任何医疗诊断或专业结论生成能力
- 面向任意数据库 Schema、任意指标和任意 SQL 方言的通用问数
- 对每个线上新问题自动持有 Ground Truth 并证明完整 SQL 业务语义正确
- 真实生产环境的身份认证、多租户行级隔离、审计、监控告警、高可用和长期并发验证

## 从零启动完整服务

本节适用于 Docker 容器当前全部未启动的情况。无论项目命名数据卷已经存在，还是第一次运行尚未创建数据卷，入口命令都相同；不需要分别手工启动 PostgreSQL、`db-init` 或 Uvicorn。

### 0. 准备条件和本地配置

确认 Docker Desktop 已经启动，并在终端进入项目仓库：

```bash
cd /Users/lambertlab/Documents/Projects/YiTaiMedic/yitai-leadcare-ai
docker compose version
```

首次使用且 `.env.compose` 尚不存在时，复制本地模板：

```bash
cp .env.compose.example .env.compose
```

如果 `.env.compose` 已经存在，不要再次复制覆盖；直接检查其中三个密钥字段已经填写：

```text
POSTGRES_PASSWORD
ANALYTICS_READER_PASSWORD
DEEPSEEK_API_KEY
```

本地 PostgreSQL 管理密码和 reader 密码只使用字母、数字、下划线或连字符，避免在第一版连接 URL 中产生编码歧义。不要把 `.env.compose` 、真实 Key 或密码提交到 Git。

### 1. 一条命令启动整个系统

构建最新应用镜像，并启动隔离的 PostgreSQL、一次性初始化任务和 FastAPI：

```bash
scripts/compose-local up --build -d
```

这一个入口会按 `compose.yaml` 自动完成：

```text
读取 .env.compose
-> 构建应用镜像
-> 创建 Compose 项目网络
-> 不存在时创建 postgres_data 数据卷
-> 启动 db 并等待 healthy
-> 运行一次 db-init 并等待 exit 0
-> 启动 api
```

不需要另开终端手工执行数据库初始化或 `python -m uvicorn`。

### 2. 判断是否启动成功

查看包括一次性任务在内的全部容器状态：

```bash
scripts/compose-local ps -a
```

`scripts/compose-local` 是很薄的 Compose 入口：它固定使用项目名 `yitai-leadcare-ai-u3`、`compose.yaml` 和 `.env.compose`，并先移除调用进程中的同名环境变量，防止旧值在 Compose 插值时遮蔽显式配置文件。它不隐藏 Compose 概念；后续的 `up`、`ps`、`logs` 和 `down` 仍是原生 Compose 子命令。

首次启动的预期顺序是：

```text
db healthy
-> db-init 完成 vector、建表、3/8/21 合成数据、reader/安全视图后 exit 0
-> api started
```

最终状态应满足：

```text
db        Up / healthy
db-init   Exited (0)
api       Up
```

`db-init` 成功退出不是故障；它是完成初始化后应当结束的一次性任务。若它不是退出码 0，API 不应启动，应先查看 `scripts/compose-local logs db-init`。

### 3. 运行烟雾验证

运行不打印密钥、但会真实调用 DeepSeek 三次的烟雾验证：

```bash
scripts/smoke-compose
```

它会校验 live、ready，以及三类公共业务结果：

- `answered`（已回答）：2026 年 7 月新增线索为 6 条；
- `clarification_required / missing_metric`（需要澄清 / 缺少指标）：只给时间不猜指标；
- `refused / medical_judgment_request`（已拒绝 / 请求医疗判断）：不生成诊断或治疗建议。

### 4. 访问服务和查看日志

默认本机入口：

```text
API:        http://127.0.0.1:18000
OpenAPI:    http://127.0.0.1:18000/docs
PostgreSQL: 127.0.0.1:15432
```

持续查看 U4/U5 API 结构化日志：

```bash
scripts/compose-local logs -f --tail=20 api
```

按 `Ctrl+C` 只会退出日志跟随，不会停止容器。查看所有服务的已有日志可以使用：

```bash
scripts/compose-local logs --tail=100
```

需要把一次请求的模型调用和最终结果拼回同一条链时，可以显式传入合法请求 ID，再按该值筛选容器日志：

```bash
curl -X POST http://127.0.0.1:18000/analytics/questions \
  -H 'Content-Type: application/json' \
  -H 'X-Request-ID: demo-query-001' \
  -d '{"question":"2026 年 7 月建档的新增线索有多少条？"}'

scripts/compose-local logs --tail=100 api | rg 'demo-query-001'
```

query 路径预期出现两条 `model_call_completed` 和一条 `request_completed`。调用级日志记录阶段、耗时、实际 Token、缓存拆分和带版本的成本估算；请求级日志记录调用次数、Token/成本合计及完整性。Prompt、问题原文、模型原文、SQL、Key、连接串和供应商异常原文不进入日志。估算成本不等于供应商最终账单。

### 5. 停止完整系统

停止并删除容器与默认网络，但保留 PostgreSQL 命名卷：

```bash
scripts/compose-local down
```

只有确定要清空该隔离环境的 PostgreSQL 数据时，才使用 `scripts/compose-local down --volumes`。普通容器重建不会删除命名卷，也不会操作历史 `yitai-postgres` 或 `yitai_pgdata`。

## 其他运行方式

### 本机虚拟环境开发方式

先激活虚拟环境，并安装依赖：

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

当前使用本地 Docker 容器运行 PostgreSQL。启动数据库容器：

```bash
docker start yitai-postgres
```

如果是第一次初始化本地数据库，先创建表：

```bash
python -m app.db.init_db
```

初始化或恢复 Stage3 固定合成分析数据：

```bash
python -m app.db.seed_analytics
```

该命令只维护 `analytics` Schema 中固定的 3 条内容、8 条线索和 21 条阶段事件。它可以重复执行；如果发现标准集合之外的 ID 会主动停止，不会删除未知数据。所有数据均为学习用合成事实，不代表乙太真实业务规模或效果。

首次建立或重新校准智能问数安全视图和 reader 权限前，先在不会提交的 `.env` 中配置 `ANALYTICS_READER_DATABASE_URL`，再把环境变量载入当前终端并运行初始化：

```bash
set -a
source .env
set +a
python -m app.db.init_analytics_security
```

该命令使用受信任的 `DATABASE_URL` 管理连接创建或校准固定 reader，并执行 `analytics_safe` 三视图及最小授权；可以重复运行。模型生成 SQL 以后只能使用 `ANALYTICS_READER_DATABASE_URL` 对应的专用连接，reader 配置缺失时不会回退到管理连接。

当前数据库连接示例见 `.env.example`：

```text
DATABASE_URL=postgresql+psycopg://yitai:your_primary_password_here@localhost:5432/yitai_leadcare
ANALYTICS_READER_DATABASE_URL=postgresql+psycopg://yitai_analytics_reader:your_reader_password_here@localhost:5432/yitai_leadcare
DEEPSEEK_API_KEY=your_deepseek_api_key_here
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-v4-flash
```

两个数据库密码和真实 API Key 应通过进程环境变量或未提交的 `.env` 配置，不应写入代码、镜像、日志或提交到 Git。正式 API 启动时要求三个密钥字段存在且结构合法；进程环境变量优先于仓库根目录的 `.env`，修改配置后需要重启进程。

完成数据库、分析数据、安全视图和本地 `.env` 配置后，从仓库根目录启动 FastAPI：

```bash
uvicorn app.main:app --reload
```

应用启动时会读取并校验集中配置，创建两个惰性 SQLAlchemy Engine、两个 sessionmaker 和一个共享 DeepSeek Client；此时不连接 PostgreSQL，也不调用 DeepSeek。外部依赖是否具备接流量条件由 `/health/ready` 单独判断。

智能问数公共入口为 `POST /analytics/questions`，调用方只提交自然语言问题：

```bash
curl -X POST http://127.0.0.1:8000/analytics/questions \
  -H 'Content-Type: application/json' \
  -d '{"question":"2026 年 7 月建档的新增线索有多少条？"}'
```

正常回答、需要澄清和业务拒绝返回 HTTP `200`；请求结构不合法返回 `422`；模型、SQL、安全校验、reader 或回答构建未能安全完成时返回受控 `503`。公共响应不会返回模型原文、候选 SQL、数据库异常或评测内部字段。

预览一条真实 SQL 生成候选时，可以显式选择 probe 案例：

```bash
set -a
source .env
set +a
python -m app.analytics_sql_generation_probe --case-id new_lead_count
```

可运行的八个案例及中英文含义见 `python -m app.analytics_sql_generation_probe --help` 和 U6 学习笔记。该 probe 只打印原始 SQL 候选，不连接分析数据库、不执行 SQL，也不表示候选已经通过后续安全校验。

### 本地 PostgreSQL 连接与查询速查

当前本地开发环境的连接结构：

| 项目 | 当前值或来源 | 含义 |
| --- | --- | --- |
| Docker 容器 | `yitai-postgres` | 乙太项目的本地 PostgreSQL 容器 |
| PostgreSQL 用户 | `yitai` | 本地开发数据库 role |
| PostgreSQL 数据库 | `yitai_leadcare` | 乙太线索承接项目数据库 |
| 主机 | `localhost` | Python 应用从 Mac 访问映射端口时使用 |
| 端口 | `5432` | PostgreSQL 默认端口 |
| 本地开发密码 | 未提交的 `.env` | 不能写入 README、代码或镜像 |

项目名称使用 `yitai` 而不是 `taiyi`，是因为「乙太」的字符顺序是「乙（yi）+太（tai）」。`yitai_leadcare` 表示乙太项目中的线索承接数据库。

`DATABASE_URL` 结构示例见 `.env.example`：

```text
postgresql+psycopg://yitai:your_primary_password_here@localhost:5432/yitai_leadcare
                       ^              ^                   ^       ^          ^
                       用户           假密码占位值         主机    端口       数据库
```

正式 FastAPI 应用通过 `AppSettings` 读取必填 `DATABASE_URL`，不使用 `app/core/database.py` 中的历史开发默认值。后者暂时只为尚未迁移的初始化脚本、实验 Probe 和既有集成测试保留，U3 编排初始化任务时再收束其运行配置。

直接在容器内执行一条 SQL：

```bash
docker exec yitai-postgres \
  psql -U yitai -d yitai_leadcare \
  -c "select current_user, current_database();"
```

这种方式在容器内使用 Unix socket，当前本地 PostgreSQL 配置为 `local all all trust`，因此不提示输入密码。Python/SQLAlchemy 从 Mac 通过 `localhost:5432` 使用 TCP 连接时，则使用 `DATABASE_URL` 中的用户名和密码。

进入交互式 `psql`：

```bash
docker exec -it yitai-postgres \
  psql -U yitai -d yitai_leadcare
```

交互模式中常用：

```text
\dt                         查看当前数据库中的表
\d knowledge_chunks         查看知识表结构
\q                          退出 psql
```

确认线索和知识记录数量：

```bash
docker exec yitai-postgres psql -U yitai -d yitai_leadcare -c "select count(*) from lead_records;"
docker exec yitai-postgres psql -U yitai -d yitai_leadcare -c "select count(*) from knowledge_chunks;"
```

查看知识记录的可读元数据：

```bash
docker exec yitai-postgres \
  psql -U yitai -d yitai_leadcare \
  -c "select id, source_file, section_path, knowledge_type, chunk_index, approval_status, embedding_model from knowledge_chunks order by chunk_index;"
```

不建议默认使用 `select * from knowledge_chunks`，因为 `embedding` 字段包含 512 个浮点数，会使终端输出难以阅读。`psql` 执行单条 SQL 使用小写 `-c`，不是大写 `-C`。

当前可以启动 FastAPI 服务：

```bash
python -m uvicorn app.main:app --reload
```

Stage4-U2 已可以构建正式 API runtime 镜像：

```bash
docker build --progress=plain \
  -t yitai-leadcare-ai:s4-u2-runtime \
  .
```

镜像使用 `requirements-runtime.txt`，只承载当前 `app.main:app` 正式 HTTP 服务所需依赖；`requirements.txt` 继续服务本地开发、全量测试、Stage2 embedding 和离线评测。镜像默认以 `app_user` 启动 Uvicorn，不包含 `.env`、`.venv`、`.git`、测试、文档或离线数据。

U2 已使用明确假配置验证单应用容器：`/health/live` 返回 200，数据库不可达时 `/health/ready` 安全返回 503，无外部依赖的 `/lead-text/stats` 返回 200，停止容器时 lifespan 完成 shutdown。U3 已在该镜像基础上补齐 PostgreSQL、一次性初始化任务、Compose 默认网络和项目专属数据卷；U4 在真实 Compose 中为每次请求返回 `X-Request-ID` 并输出一条安全 JSON 完成日志；U5/U6 继续在同一请求链上加入模型调用、Token、成本、timeout、attempt 和 retry 证据。详细构建和镜像边界见 [Stage4-U2 学习记录](docs/Stage4-U2-FastAPI应用容器化记录.md)，完整编排与验证证据见 [Stage4-U3 学习记录](docs/Stage4-U3-Compose编排、初始化与烟雾验证记录.md)，请求链与日志合同见 [Stage4-U4 学习记录](docs/Stage4-U4-请求关联与结构化日志记录.md)，成本观测见 [Stage4-U5 学习记录](docs/Stage4-U5-模型调用观测、Token与成本估算记录.md)，显式可靠性合同见 [Stage4-U6 学习记录](docs/Stage4-U6-显式超时、有限重试与失败回归记录.md)。

启动后可以访问：

```text
http://127.0.0.1:8000/health
http://127.0.0.1:8000/health/live
http://127.0.0.1:8000/health/ready
http://127.0.0.1:8000/docs
```

当前已有接口：

```text
GET  /health
GET  /health/live
GET  /health/ready
POST /lead-text/stats
POST /lead-text/stats/file
POST /lead-records
GET  /lead-records
GET  /lead-records/summary
POST /lead-records/ai-draft
POST /analytics/questions
```

`GET /health` 是存活兼容入口，与 `GET /health/live` 一样只确认进程仍能处理基本 HTTP 请求，不访问 PostgreSQL、不调用 DeepSeek：

```json
{"status": "alive"}
```

`GET /health/ready` 会分别检查主数据库能否访问 `public.lead_records`，以及固定 reader 身份、只读事务和三个 `analytics_safe` 视图。全部通过时返回 HTTP `200`；任一失败时返回不含底层异常的 HTTP `503`：

```json
{
  "status": "not_ready",
  "components": {
    "primary_database": "ready",
    "analytics_reader": "not_ready"
  }
}
```

健康检查不真实调用 DeepSeek，因此 `ready` 不承诺模型供应商此刻一定可用。模型 Key 失效、账户问题或供应商故障仍由真实请求按受控失败合同表达。详细配置、生命周期和健康边界见 [Stage4-U1 学习记录](docs/Stage4-U1-生产配置合同与健康语义记录.md)。

`POST /lead-text/stats` 用于统计线索文本。请求示例：

```json
{
  "text": "最近总是脖子酸，偶尔手麻，想了解一下。"
}
```

响应会包含字符数、行数、样例数量、命中关键词、是否建议转专业人员承接和非空行数。空字符串和纯空格会被视为无效输入，由请求模型校验拦截。

`POST /lead-text/stats/file` 用于上传线索文本文件并返回统计结果。当前第一版只支持 `.txt` 文件，且不会保存上传文件。

可以在 Swagger 中测试：

```text
http://127.0.0.1:8000/docs
```

找到 `POST /lead-text/stats/file`，点击 `Try it out`，选择本地 `.txt` 文件后执行。可以使用项目内已有样例：

```text
data/samples/sample-lead-message.txt
data/samples/sample-lead-note-gbk.txt
```

接口会读取上传文件内容，并复用线索文本统计逻辑返回字符数、行数、样例数量、命中关键词、是否建议转专业人员承接和非空行数。

当前文件上传接口的边界：

- 支持 UTF-8 和 GBK 编码的 `.txt` 文件
- 空文件或纯空白文本会返回错误
- `.md`、`.pdf` 等非 `.txt` 后缀文件会返回错误
- 上传文件只用于本次统计，不会长期保存
- 当前不解析 PDF、Word、Excel、CSV，也不做 RAG 或大模型分析

`POST /lead-records` 用于创建线索记录，并保存到 PostgreSQL。请求示例：

```json
{
  "source_platform": "小红书",
  "source_note": "久坐后脖子酸的科普笔记",
  "raw_text": "用户说最近久坐后脖子酸，偶尔头晕，想了解是否需要进一步咨询。",
  "symptom_keywords": ["脖子酸", "头晕", "久坐"],
  "current_stage": "小红书私信中",
  "remark": "测试创建线索记录"
}
```

接口会复用文本统计逻辑，自动保存命中关键词、是否建议专业人员跟进、字符数、行数和非空行数。

`GET /lead-records` 用于查询已保存的线索记录。可以通过查询参数筛选是否建议专业人员跟进：

```text
GET /lead-records
GET /lead-records?need_professional_follow_up=true
GET /lead-records?need_professional_follow_up=false
```

`GET /lead-records/summary` 用于返回最小复盘统计：

```json
{
  "total_count": 1,
  "need_professional_follow_up_count": 1
}
```

`POST /lead-records/ai-draft` 用于生成 AI 线索整理草稿。它只返回草稿，不写入 PostgreSQL，也不创建正式线索记录。

请求示例：

```json
{
  "text": "你好，我妈妈今年50多岁，最近说有时候脖子不舒服，还偶尔手麻、头晕。之前好像拍过片，但报告现在不在我身边。想问下这种情况是不是再找医生看看？",
  "source_platform": "小红书",
  "source_note": "肩颈不适科普笔记"
}
```

响应示例会包含：

```json
{
  "draft_symptom_keywords": ["脖子不舒服", "手麻", "头晕"],
  "draft_context_keywords": ["50多岁", "母亲", "既往拍过片", "报告不在身边"],
  "draft_need_professional_follow_up": true,
  "draft_summary": "用户咨询其母亲出现脖子不舒服、手麻、头晕等情况，曾拍片但报告不在身边，询问是否需要再找医生看。",
  "risk_notes": ["用户提到手麻、头晕、既往检查资料，建议转专业人员复核"],
  "current_stage_suggestion": "小红书私信中"
}
```

当前 AI 草稿接口的边界：

- 只处理脱敏线索文本
- 只返回草稿字段，不写入数据库
- `source_platform` 和 `source_note` 为必填字段，并会进入 Prompt，作为线索来源上下文
- `current_stage_suggestion` 只能是既定业务阶段
- `draft_summary` 只复述用户表达，不输出行动建议
- `risk_notes` 只作为内部运营复核提醒
- 不生成诊断结论、病情判断、治疗建议、用药建议或科室建议
- 空字符串和纯空格会被请求模型校验拦截

## 当前测试

当前项目已补充 pytest 自动化测试，用于固定核心逻辑和接口边界。

测试可能写入或清理数据，只能连接隔离的合成数据测试库，不应对个人或业务数据直接执行。运行包含 reader 权限集成测试的全部测试前，先确认本地 `.env` 中两条数据库连接都指向已初始化的测试库，再载入当前终端：

```bash
set -a
source .env
set +a
python -m pytest
```

截至 S4-U6，显式指向 Compose PostgreSQL 和真实 reader 的项目全量结果为 `736 passed, 3 warnings in 8.39s`。一项 warning 是既有 Starlette/httpx 弃用提示；两项来自受限 Agent 环境不能更新 `.pytest_cache`，均不影响测试通过。未载入 reader 配置时，相关集成测试会明确跳过，不会回退到高权限连接。

### U7 统一质量入口（实施中）

已建立 `scripts/quality`，按顺序检查 Shell 语法、Compose 静态配置、Python 编译和全量 pytest。它是“检查已经准备好的测试环境”，不是从零启动环境。以下是当前学习机器的手动操作路径。2026-09-04 用户首次执行发现一条配置测试的环境隔离问题；修复后，Agent 在同一专用测试库完整重跑通过。2026-09-05 又在只安装 `requirements-ci.txt`、不含三项重型模型包的临时 Python 3.12 环境重新初始化并完整通过；真实 GitHub Actions 仍待验证。

#### 第一次运行：准备专用数据库

前置：Docker Desktop 已启动；日常手动操作使用已有的 Python 3.12 开发虚拟环境。所有命令在同一个终端中逐段执行；某步报错时先停止，不继续执行下一步。精简依赖的临时环境验证已经由 U7 单独完成，不要求每次本地检查都重建虚拟环境。

1. 进入项目并激活虚拟环境：

   ```bash
   cd /Users/lambertlab/Documents/Projects/YiTaiMedic/yitai-leadcare-ai
   source .venv/bin/activate
   python --version
   ```

   应为 Python 3.12.x；本机当前只读核查为 3.12.13。激活后，quality 中的 python 使用这个虚拟环境，不会自动安装依赖。

2. 首次创建专用测试数据库容器和独立命名卷：

   ```bash
   docker run -d \
     --name yitai-u7-quality-db \
     --publish 127.0.0.1:35432:5432 \
     --mount type=volume,src=yitai-u7-quality-data,dst=/var/lib/postgresql/data \
     --env POSTGRES_USER=yitai \
     --env POSTGRES_PASSWORD=ci_test_password \
     --env POSTGRES_DB=yitai_leadcare_ci \
     --health-cmd "pg_isready -h 127.0.0.1 -p 5432 -U yitai -d yitai_leadcare_ci" \
     --health-interval 5s \
     --health-timeout 5s \
     --health-retries 10 \
     --health-start-period 10s \
     pgvector/pgvector:0.8.5-pg16-trixie
   ```

   - 这是一个完整命令，反斜杠用于续行；-d 表示后台运行。只运行数据库，不构建或启动 API。
   - --env 给数据库镜像的启动初始化逻辑传参，与前面学过的 services.db.env 作用相同。
   - Mac 上的 Python 通过 127.0.0.1:35432 访问容器内 5432；端口只绑定本机。
   - --mount 把专用命名卷 yitai-u7-quality-data 挂到 PostgreSQL 数据目录，不使用已有业务卷。
   - 这些是公开测试凭据，不是真实密码。2026-09-04 只读预检未发现该容器/卷，也未发现 35432 监听，所需镜像已在本机；这是当时快照，不保证未来一直空闲。若提示同名容器或端口冲突，先停止并核查，不删旧资源、不直接改数据库密码。

3. 查看数据库状态：

   ```bash
   docker ps -a --filter name=yitai-u7-quality-db
   ```

   等 STATUS 出现 `(healthy)` 再继续；`health: starting` 表示还在启动，可稍后重查。`unhealthy` 或 `Exited` 时不要继续初始化，先查看：

   ```bash
   docker logs --tail=60 yitai-u7-quality-db
   ```

#### 提供配置、初始化、运行检查

4. 在刚才同一个终端中，显式提供测试配置，不 source 个人 .env：

   ```bash
   export DATABASE_URL='postgresql+psycopg://yitai:ci_test_password@127.0.0.1:35432/yitai_leadcare_ci'
   export ANALYTICS_READER_DATABASE_URL='postgresql+psycopg://yitai_analytics_reader:ci_reader_password@127.0.0.1:35432/yitai_leadcare_ci'
   export DEEPSEEK_API_KEY='ci-not-a-real-key'
   export DEEPSEEK_BASE_URL='http://127.0.0.1:1'
   export DEEPSEEK_MODEL='deepseek-v4-flash'
   ```

   export 使随后启动的 Python/quality 子进程读到这些值；不会把它们写进 .env。两条数据库 URL 都使用 Mac 的映射端口 35432，不是容器内端口 5432。关闭终端后，下次需重新设置。模型响应仍来自测试替身，不来自假 Key。

5. 初始化专用测试库：

   ```bash
   python -m app.db.bootstrap
   ```

   预期输出包含 database bootstrap completed，以及内容/线索/事件 3/8/21、安全 reader 与 Schema 摘要。它在 Mac 上执行 Python，通过 35432 连接专用数据库；会创建表、合成数据和 reader，不是只读命令。报错就停下排查，不能把初始化失败跳过去。

6. 运行质量入口；命令结束后紧接着查看退出码：

   ```bash
   scripts/quality
   echo $?
   ```

   直接执行脚本，不要 source scripts/quality，也不要用 python 执行这个 Shell 文件。应依次看到 [1/4] Shell、[2/4] Compose、[3/4] Python、[4/4] pytest；出现阶段标题不等于该阶段已经通过。成功时最后应为测试通过摘要且退出码 0，非零表示失败。echo $? 必须紧接质量命令，否则可能读到其他命令的退出码。

   当前全量基线为 761 条，实际数量随测试改动更新。出现 failed、errors 或 skips 时先保留摘要；尤其不能把 reader 被跳过当作完整通过。失败时优先提供最后出现的阶段标题、第一处具体错误和末尾摘要，不粘贴真实密钥或个人配置。

quality 内部为 Compose config 提供的 15432 等值只用于静态解析，不会监听端口，也不是 pytest 的数据库地址；pytest 使用上面导出的 35432 URL。脚本不启动/初始化数据库、不接受筛选参数；它只检查必需变量非空，不能自动判断是否误连业务库。

#### 用完与下次复用

用完只停止专用测试容器，保留数据；不删除容器或数据卷：

```bash
docker stop yitai-u7-quality-db
```

下次若此容器仍存在，使用 `docker start yitai-u7-quality-db`，不要重复 docker run；随后确认 healthy，重新激活虚拟环境并 export 五个变量，再执行 bootstrap 和 quality。如果已经在运行则不必再次启动；若容器不存在则先核查数据卷状态，不盲目重建或复用不明数据。

截至 2026-09-05，已有开发环境的完整 scripts/quality 为 `761 passed, 1 warning in 22.15s`；随后只安装 `requirements-ci.txt` 的临时 Python 3.12 环境重新 bootstrap 并得到 `761 passed, 1 warning in 20.14s`。两次退出码均为 0、无跳过、未真实调用模型；临时环境确认不含 Sentence Transformers、Torch 或 Transformers，验证后已删除。用户首次结果为 757 passed、1 failed；原因是默认值测试误读外部模型地址，修复仅局限配置测试并新增 3 条回归。不要为通过测试而取消假模型地址、修改个人 .env 或重建容器。既有 Starlette/httpx 弃用警告仍在；真实 GitHub Actions 仍待验证。代码职责、失败修复和证据边界见 [U7 学习笔记](docs/Stage4-U7-本地质量入口与GitHubCI记录.md#618-统一质量入口同一合同本地与-ci-共用)。

当前测试覆盖：

- `lead_text_service` 文本统计逻辑
- `POST /lead-text/stats` JSON 文本统计接口
- `POST /lead-text/stats/file` 文件上传统计接口
- AI 草稿 service 的 Prompt 组装、messages 结构、JSON 解析和非法业务阶段校验
- 已审核 RAG v0 资料的语义切片、元数据、正文规范化和异常边界
- 知识片段新增、正文更新、审核撤销、重复同步、恢复审核和 512 维向量持久化
- top-k 检索的输入校验、审核/模型过滤、pgvector 余弦距离排序、数量限制和来源结果映射
- RAG 检索上下文的空/非空格式、字段边界、固定规则复用和完整 messages 结构
- RAG 草稿引用结构、空引用、额外字段、重复编号、越界编号和引用 messages
- 固定 Prompt / 带引用 RAG 对比探针的公平参数、上下文边界和引用失败现场保留
- RAG 检索评估集的编号、类型、正负例规则、相关性等级和正式 chunk 身份覆盖
- RAG 批量检索评测的单题指标、总体汇总和八类案例结果分支
- 余弦距离门槛的范围校验、0 至 K 条检索、离线门槛重评分和空资料 RAG 引用语义
- Stage3 三个最小分析 ORM 模型的 Schema、字段、主外键和检查约束
- 固定合成数据的身份、来源、事件历史、回退重入和重复初始化一致性
- 数据库主键、外键、非空和受控值拒绝，以及五类数据库可写但业务语义异常的数据契约
- SQLAlchemy Session 的主键对象、单值、一列多行和多列行结构查询
- 安全视图字段白名单、`3/8/21` 规模、7 月人工标准指标、reader 身份和有效权限，以及基础表读取、DML、DDL 和角色创建的越权拒绝
- 请求 ID 校验与传播、规范化路由、业务状态优先级、单行 JSON 日志和敏感字段白名单
- 三个生产模型调用阶段的 usage 提取、Token/成本汇总、缓存计价依据和观测失败隔离
- 显式 timeout 配置、失败分类、Retry-After/退避预算、有限 attempt、重试计数、成本完整性和安全公共 502/503

自动化测试不真实调用 DeepSeek API，只覆盖本项目可控的 Prompt、合同、编排、比较和解析校验逻辑，避免测试结果受网络、余额、模型版本和输出波动影响。显式运行真实 probe 或 U11 批量评测时才会读取本地模型配置并调用 DeepSeek，真实输出单独保存且不冒充稳定单元测试。

Stage2-U11 检索评估集位于：

```text
data/Stage2-RAG检索评估集-v0.json
```

这份数据是后续离线检索评测的“试卷和标准答案”，不属于正式知识，不能同步到 `knowledge_chunks`。标准相关 chunk 使用 `source_file + section_path` 标识；正例用于比较实际 TopK 与标准相关集合，负例的标准相关集合为空，后续单独检查是否错误放行资料。

当前也可以运行线索样例文本统计脚本，用于读取脱敏样例文本并输出字符数、行数、样例数量、命中关键词、是否建议转专业人员承接和非空行数。

```bash
python -m app.lead_text_stats
python -m app.lead_text_stats data/samples/sample-lead-message.txt
python -m app.lead_text_stats data/samples/empty-lead-message.txt
```

如果命令行脚本传入不存在的文件路径，脚本会输出错误日志并退出，不会直接打印 Python traceback。

当前也可以运行大模型最小探针和 AI 草稿探针：

```bash
python -m app.deepseek_probe
python -m app.lead_ai_draft_probe
```

这两个脚本需要本地已配置 DeepSeek 相关环境变量。`deepseek_probe` 用于验证模型 API 连通性，`lead_ai_draft_probe` 用于验证脱敏线索文本能否生成结构化 AI 草稿。

当前还可以独立运行 embedding 最小探针：

```bash
python -m app.embedding_probe
```

这个探针不连接 PostgreSQL，也不调用 DeepSeek。它使用本地 BGE small 模型观察 tokenizer、512 维单位向量、余弦相似度矩阵和业务冲突困难负例。首次运行会从 Hugging Face 下载公开模型文件。

当前还可以运行知识切片可读预览：

```bash
python -m app.knowledge_chunk_service_probe
```

它只读取显式列入白名单的已审核资料，输出 13 个 chunk 的来源、章节路径、业务类别、顺序、准入状态、正文指纹和完整正文，便于人工验收。该预览不生成 embedding，不连接 PostgreSQL，也不调用 DeepSeek。

当前还可以运行真实知识检索探针：

```bash
python -m app.knowledge_retrieval_service_probe
```

该探针使用本地 BGE small 将四个脱敏测试问题转换成查询向量，从 PostgreSQL/pgvector 的 13 条已审核知识中返回 Top2 正文、来源章节、知识类型和余弦距离。它只验证 retrieval，不调用 DeepSeek；Top2 是当前小样本人工验收基线，不代表已经建立稳定的相关性阈值。

当前还可以运行 RAG messages 可读预览：

```bash
python -m app.rag_context_service_probe
```

该探针使用一条脱敏线索完成真实 Top2 检索，再把结果交给独立的上下文组装 service。输出先显示仅供后端调试的排名、距离和来源，再显示不含距离的完整 system/user messages。它不调用 DeepSeek，也不写入数据库。

当前还可以运行独立 RAG 生成探针：

```bash
python -m app.rag_lead_ai_draft_probe
```

该探针使用相同脱敏线索完成真实 Top2 检索和 RAG messages 组装，再独立调用 DeepSeek。它会保留并打印实际检索来源、完整 messages、模型原始输出、模型与 token 信息，以及 Pydantic 解析结果。该探针需要本地配置 DeepSeek 环境变量，不写数据库，也不修改现有 AI 草稿接口。

当前还可以运行带后端引用校验的 RAG 探针：

```bash
python -m app.rag_citation_probe
```

该探针要求 DeepSeek 返回整份草稿级 `cited_knowledge_ids`，后端使用同一次 Top2 拒绝重复或不存在的编号，并将合法引用映射回来源标题、章节和知识正文。`used_rag` 由后端根据合法引用是否为空推导。该探针需要 DeepSeek 环境变量，不写数据库，也不修改现有 AI 草稿接口。

当前还可以运行固定 Prompt / 带引用 RAG 对比探针：

```bash
python -m app.rag_comparison_probe
```

该探针使用规则重叠正例、可能存在 RAG 增量的正例、明显范围外负例和低距离困难负例四类脱敏输入。每个样例分别运行固定 Prompt 和带 `0.40` 资料不足门槛的引用 RAG，保持 DeepSeek 模型及生成参数一致，并打印实际 0 至 2 条候选、原始输出、后端解析、引用映射、token、耗时和人工评估项。一次完整运行会真实调用 DeepSeek 8 次；结果用于探索性业务评估，不构成统计稳定性结论。

## 目录结构

```text
app/main.py                             FastAPI 应用入口和当前 API
Dockerfile                              Stage4-U2 FastAPI runtime 镜像构建合同
.dockerignore                           Stage4-U2 构建上下文、密钥和本机环境排除边界
app/api/analytics_question_answering.py Stage3-U12 智能问数公共路由与生产依赖装配
app/services/lead_text_service.py       线索文本统计逻辑
app/services/lead_ai_draft_service.py   AI 线索整理草稿逻辑
app/deepseek_probe.py                   DeepSeek 最小调用探针
app/lead_ai_draft_probe.py              AI 草稿生成探针
app/embedding_probe.py                  Stage2-U3 embedding 最小探针
app/knowledge_chunk_service_probe.py    Stage2-U4 知识切片可读预览
app/knowledge_retrieval_service_probe.py Stage2-U6 真实知识检索探针
app/rag_context_service_probe.py        Stage2-U7 RAG messages 可读预览
app/rag_lead_ai_draft_probe.py          Stage2-U8 独立 RAG 生成探针
app/rag_citation_probe.py               Stage2-U9 带引用校验的 RAG 探针
app/rag_comparison_probe.py             Stage2-U10/U13 固定 Prompt / 带门槛 RAG 对比探针
app/rag_retrieval_evaluation_probe.py   Stage2-U12/U13 批量检索与门槛对比探针
app/analytics_sql_generation_probe.py   Stage3-U6 八案例 SQL 候选生成探针，不执行 SQL
app/analytics_evaluation_probe.py       Stage3-U11 真实双轨批量评测草稿入口
app/services/knowledge_chunk_service.py Stage2-U4 已审核知识解析逻辑
app/services/knowledge_import_service.py Stage2-U5 知识向量化与可重复同步
app/services/knowledge_retrieval_service.py Stage2-U6/U13 top-k 语义检索与可选资料不足门槛
app/services/rag_context_service.py     Stage2-U7 检索上下文与 messages 组装
app/services/rag_citation_service.py    Stage2-U9 引用 Prompt、模型与动态校验
app/services/rag_retrieval_evaluation_service.py Stage2-U12/U13 检索评测、错误分类与离线门槛重评分
app/services/analytics_query_context_service.py Stage3-U5 请求时间解析与固定终止提示
app/services/analytics_metric_catalog.py Stage3-U6/U9 共享指标展示名称与核心定义
app/services/analytics_sql_generation_service.py Stage3-U6 六指标上下文、Prompt 与原始 SQL 候选合同
app/services/analytics_answer_service.py Stage3-U9 结果形状、数值、适用性与确定性解释逻辑
app/services/analytics_question_answering_service.py Stage3-U12 单问题生产编排与公共失败收敛
app/core/config.py                      样例路径和关键词配置
app/core/database.py                    数据库连接配置
app/core/analytics_database.py          智能问数专用 reader 连接与 Session 工厂
app/core/deepseek.py                    通用 OpenAI-compatible DeepSeek 客户端工厂
app/core/logging_config.py              日志配置
app/models/lead_record.py               线索记录数据模型
app/models/knowledge_chunk.py           Stage2-U5 知识片段 ORM 模型
app/models/analytics/                   Stage3 内容、线索和阶段事件 ORM 模型
app/schemas/analytics_query.py          Stage3-U5 三路决策与结构化查询意图合同
app/schemas/analytics_evaluation.py     Stage3-U10 评测集外层结构与三类人工标准案例合同
app/schemas/analytics_question_parsing.py Stage3-U11 自然语言解析候选与成功/失败合同
app/schemas/analytics_evaluation_result.py Stage3-U11 实际轨迹、逐层判定、分层诊断与运行报告合同
app/schemas/analytics_question_answering.py Stage3-U12 公共请求和四类响应合同
app/services/analytics_question_parsing_service.py Stage3-U11 自然语言三路解析 Prompt、模型调用与后端收束服务
app/services/analytics_evaluation_comparison_service.py Stage3-U11 逐层比较、错误定位和汇总逻辑
app/services/analytics_evaluation_run_service.py Stage3-U11 端到端与人工意图分层诊断编排
app/db/init_db.py                       数据库建表初始化脚本
app/db/seed_analytics.py                Stage3 固定合成分析数据初始化
app/db/init_analytics_security.py       Stage3 安全视图、reader 和最小权限初始化
app/sql/analytics/ground_truth_metrics.sql Stage3 六个核心指标人工标准 SQL
app/sql/analytics/safe_views.sql        Stage3 三个显式列安全分析视图
data/samples/                           脱敏样例数据
data/evaluation_runs/                   与冻结人工标准分离的 U11 真实草稿和修复证据
data/Stage2-RAG检索评估集-v0.json       Stage2-U11 人工检索评估基准
data/Stage3-智能问数评测集-v0.json      Stage3-U10 已冻结数据问答人工评测基准
docs/                                   学习决策和业务背景文档
docs/学习决策记录.md                     当前学习技术决策
docs/业务背景与边界.md                   乙太业务背景与能力边界
docs/AI草稿测试清单.md                   AI 草稿接口测试清单
docs/Stage1-U28-AI草稿稳定性测试.md      AI 草稿真实样例稳定性记录
docs/Stage1-U29-AI草稿来源上下文测试.md  来源上下文测试记录
docs/RAG-v0已审核知识资料包.md            RAG v0 准入知识原文
docs/Stage2-U1-RAG架构决策.md            第一组 RAG 范围与架构决策
docs/Stage2-U1-RAG核心概念复习.md        RAG 核心概念学习记录
docs/Stage2-U2-pgvector环境与分层验证记录.md  pgvector 环境验证
docs/Stage2-U3-embedding最小探针与模型选型记录.md  embedding 实验记录
docs/Stage2-U4-知识资料语义切片与元数据记录.md  知识切片学习与决策记录
docs/Stage2-U5-知识片段向量化与可重复入库记录.md  知识入库学习与验证记录
docs/Stage2-U6-top-k语义检索与来源追溯记录.md  检索基线与人工验收记录
docs/Stage2-U7-检索上下文组装与Prompt预览记录.md  RAG messages 设计与验收记录
docs/Stage2-U8-独立RAG生成Probe记录.md    独立 RAG 生成与增量观察记录
docs/Stage2-U9-来源引用与后端校验记录.md  草稿级引用与后端校验记录
docs/Stage2-U10-无RAG与带引用RAG对比评测记录.md  首次 RAG 增量、噪音和成本对比记录
docs/Stage2-U11-检索评估集与人工标准答案记录.md  检索评估基准设计与验收记录
docs/Stage2-U12-批量检索评测与错误分类记录.md  无门槛 Top2 基线、错误分类与 U13 交接
docs/Stage2-U13-资料不足门槛与RAG回归记录.md  门槛取舍、空资料链路、困难负例与阶段交接
docs/Stage3-U1-智能问数业务语义与核心概念记录.md  六指标口径、数据流和安全分层学习记录
docs/Stage3-U2-最小分析数据模型与Schema隔离记录.md  三对象粒度、ORM、约束和 Schema 隔离学习记录
docs/Stage3-U3-合成数据与人工标准答案记录.md  固定 Ground Truth、标准答案、异常矩阵和验收记录
docs/Stage3-U4-安全分析视图与数据库只读身份记录.md 安全视图、角色、权限和只读链路学习与验收记录
docs/Stage3-U5-问题路由与结构化查询意图记录.md 三路路由和 SQL 生成前的结构化意图合同（已验收）
docs/Stage3-U6-指标与安全Schema上下文驱动的SQL生成记录.md SQL 生成上下文和受控候选链路（已验收）
docs/Stage3-U7-SQL解析与查询前安全校验记录.md SQL 解析、AST、作用域与执行前安全规则（已验收）
docs/Stage3-U8-受限执行与结构化结果记录.md reader 受限执行、超时、结果规模、结构化输出和真实集成结果（已验收）
docs/Stage3-U9-结果解释、指标口径与数据来源记录.md 结果解释方案、输出合同、来源与失败边界（已验收）
docs/Stage3-U10-数据问答评测集与人工标准答案记录.md 评测目标、人工标准、案例合同、核心案例与冻结边界（已验收）
docs/Stage3-U11-批量评测、错误分类与安全回归记录.md 批量评测、错误定位、真实报告和安全回归记录（已验收）
docs/Stage3-U12-FastAPI接口、全量回归与阶段验收记录.md 公共接口、生产编排、真实输出与阶段验收记录（已验收）
docs/Stage4-U1-生产配置合同与健康语义记录.md 集中配置、资源生命周期和存活/就绪边界（已验收）
docs/Stage4-U2-FastAPI应用容器化记录.md Dockerfile、依赖拆分、镜像和容器验证记录（已验收）
docs/Stage4-U3-Compose编排、初始化与烟雾验证记录.md 三服务编排、隔离数据卷、初始化门禁和烟雾验证（已验收）
docs/Stage4-U4-请求关联与结构化日志记录.md 请求 ID、ASGI 请求链、业务状态、安全日志和真实 Compose 证据（已验收）
docs/Stage4-U5-模型调用观测、Token与成本估算记录.md 调用级观测、请求汇总、价格快照和真实 Compose 证据（已验收）
docs/Stage4-U6-显式超时、有限重试与失败回归记录.md 显式 timeout、失败分类、应用重试、attempt 日志和公共失败回归（已验收）
docs/Stage4-U7-本地质量入口与GitHubCI记录.md 质量入口、依赖边界与七步 Workflow（本机开发/干净环境通过，远程待验证）
scripts/compose-local                  固定项目名与配置源的本地 Compose 入口
scripts/smoke-compose                  live、ready 和三路公共问数烟雾验证
scripts/quality                        统一静态检查与全量 pytest，调用者先准备测试库
tests/                                  测试代码
requirements.txt                        Python 依赖记录
requirements-runtime.txt                FastAPI 正式应用镜像运行依赖
requirements-ci.txt                     复用 runtime 的 CI 测试依赖，不含真实模型栈
.env.example                            环境变量示例
```

智能问数已经构成独立业务路由，因此 U12 新建 `app/api/` 并只迁入新增的问数接口；既有 Stage1 接口暂留 `app/main.py`，本 Unit 不做无关的全量路由重构。

## 后续目标

Stage3 的十二个 Unit、总复习和阶段级正式验收均已完成。验收基线包含 `POST /analytics/questions`、30 条冻结人工标准、最终双轨评测报告和带 reader 全量回归 `623 passed, 1 warning`；U10 `v0` 继续保持只读人工基准，不进入生产请求主链。

Stage4-U1 至 U6 已正式验收并完成 Git 收束。第一组“可部署与可重复启动”和第二组“可观测与可靠性”的学习、工程验证与主动复盘均已完成；U7 已建立 CI 依赖清单、调整三处模型导入边界、实现统一质量入口和七步 Workflow，处于[分步实施与验证](docs/Stage4-U7-本地质量入口与GitHubCI记录.md)中。本机专用测试库上的开发环境与精简干净环境完整质量检查均已通过（761 条），本地生产镜像也已构建；真实 GitHub Actions 运行尚待完成。后续为 U8 演示交付与阶段总复习。Redis、队列、SSE、应用限流、Kubernetes 和公网发布不属于当前 Stage4 实现范围。

Stage3 不默认扩展 Stage2 RAG。只有后续出现结构化指标配置难以承载的业务知识，并且评测证明检索带来增量时，才重新评估 RAG 接入。

## 边界说明

本项目只做线索承接、信息整理、话术辅助和复盘支持，不做医疗诊断，不判断病情严重程度，不生成治疗结论或用药建议，不替代医生、专家或乙太内部专业人员的判断。

当前 AI 输出均为草稿，必须经过后端解析和校验，也需要由人工理解和确认后才能进入正式业务流程。当前 `POST /lead-records/ai-draft` 不直接写入数据库。
