# Stage3-U4 安全分析视图与数据库只读身份记录

## 当前状态

- Unit：S3-U4；
- 状态：已完成，用户于 2026-08-12 正式验收通过；
- 启动日期：2026-08-12；
- 核心实现：用户已完成安全视图 SQL 和独立 reader Session 工厂；Agent 已完成角色与最小权限初始化程序第一版；
- Git 收束：按 Unit 纪律在验收后完成，commit 哈希记录在学习工作区执行跟踪表；
- 下一步边界：进入 U5 前先创建第二组 Unit 跟踪文件和 U5 独立学习笔记，不直接开始核心实现。

## 概念与方案确认

用户已于 2026-08-12 确认理解四层职责，并认可第一版方案：在后续 NL2SQL 之前，先从数据可见范围、连接身份和数据库权限方面建立硬边界。当前对 `analytics_safe` 三视图、隐藏阶段事件 `event_id`、独立 `yitai_analytics_reader`、最小授权、拒绝基础表/写操作/DDL、处理 `PUBLIC TEMPORARY` 以及 U4 不实现 NL2SQL 均无异议。

## 任务目的

建立未来智能问数只能看到最小安全数据、只能读取允许对象、无法读取基础表或修改数据库的最终数据库边界。

## 为什么现在做

S3-U3 已经提供固定合成数据和人工标准答案。进入自然语言转 SQL 前，必须先限制大模型上下文所描述的数据对象和执行 SQL 使用的数据库身份，避免把 Prompt 或应用校验误当成最终权限边界。

## 当前输入

- `analytics.published_contents`；
- `analytics.leads`；
- `analytics.lead_stage_events`；
- S3-U1 已确认的六个核心指标、聚合优先原则和拒绝范围；
- S3-U3 固定的 `3/8/21` 合成 Ground Truth；
- 当前本地 PostgreSQL 的 Schema、角色和对象权限现场。

## 本 Unit 需要理解的四个核心概念

### 安全分析视图

视图是由一条查询定义的虚拟数据对象。普通视图不复制基础表数据，每次查询视图时，PostgreSQL 都会执行视图定义中的查询。

在当前项目中，安全视图解决的是“未来问数 SQL 最多能看到什么数据形状”：

- 只显式选择计算指标所需的列，不使用 `SELECT *`；
- 不暴露 `public.lead_records`、原始文本、症状关键词、运营备注或 Stage2 知识库；
- 视图放入独立安全 Schema，使后续大模型上下文只描述这一组对象；
- 基础表仍保留在 `analytics`，由拥有者负责维护，reader 不直接访问。

PostgreSQL 16 默认按视图拥有者的权限检查底层基础关系，因此可以让 reader 只有视图权限而没有基础表权限。这里不采用 `security_invoker=true`，因为该选项会改为检查调用者对底层关系的权限，破坏“只读视图可见、基础表不可见”的隔离目标。

必须注意：简单视图可能自动支持 `INSERT`、`UPDATE` 和 `DELETE`。所以“它是视图”本身不构成只读保证；真正的写入边界是 reader 只获得 `SELECT`，没有视图或基础表的 DML 权限。

### 数据库角色与登录身份

PostgreSQL 使用统一的 role 模型：role 可以拥有对象和权限；带 `LOGIN` 属性的 role 才能作为客户端建立连接，通常可理解为数据库用户。不带 `LOGIN` 的 role 常用作权限集合。

当前应用连接身份 `yitai` 同时具有 `SUPERUSER`、`CREATEROLE`、`CREATEDB` 和 `LOGIN`，并拥有三张分析基础表。超级用户可以绕过数据库访问限制，因此不能用于未来 NL2SQL 查询执行。

U4 第一版建议单独创建一个只用于问数执行的登录 role，例如 `yitai_analytics_reader`：

- `LOGIN`；
- `NOSUPERUSER`；
- `NOCREATEDB`；
- `NOCREATEROLE`；
- `NOREPLICATION`；
- `NOBYPASSRLS`；
- 不拥有任何 Schema、表或视图；
- 不加入任何高权限角色。

第一版使用一个独立登录 role 已足够展示最小权限。把“NOLOGIN 权限角色”和“LOGIN 服务账号”再拆成两层适合多应用、多账号共享权限的企业场景，当前没有必要为了形式增加复杂度。

### Schema 与对象权限

权限不是一句“这个用户只读”，而是分别作用于数据库、Schema 和对象：

| 层级 | 第一版需要 | 含义 |
|---|---|---|
| 数据库 | `CONNECT` | 允许 reader 连接 `yitai_leadcare` |
| 安全 Schema | `USAGE` | 允许按名称找到安全 Schema 中的对象 |
| 安全视图 | `SELECT` | 允许读取视图返回的数据 |
| 基础 Schema/表 | 不授予 | reader 不能直接读取 `analytics` 三表或 `public` 业务表 |
| 写入权限 | 不授予 | 没有 `INSERT`、`UPDATE`、`DELETE`、`TRUNCATE` |
| 创建权限 | 不授予 | 不能在数据库或 Schema 中创建对象 |
| 对象所有权 | 不授予 | reader 不能依靠所有者身份修改、删除或重新授权对象 |

一个 role 的有效权限是以下来源的并集，而不是只看直接 `GRANT`：

```text
直接授予
+ 所属角色继承
+ PUBLIC 权限
+ 对象所有权带来的隐含能力
+ SUPERUSER 绕过能力
```

当前 `yitai_leadcare` 的数据库 ACL 为空，PostgreSQL 因而使用内建默认权限：`PUBLIC` 拥有 `CONNECT` 和 `TEMPORARY`。即使不给 reader `CREATE`，它仍可能通过 `PUBLIC TEMPORARY` 创建临时表。若验收要求“任何 DDL 都失败”，实现时必须显式处理这一默认权限，并验证实际有效权限，而不能只检查生成过哪些 `REVOKE` 语句。

当前 `public` Schema 对 `PUBLIC` 只有 `USAGE`，没有 `CREATE`；`yitai` 之所以可以创建，是因为它是数据库拥有者和超级用户。`public` 中现有自定义函数来自 pgvector，现场没有 `SECURITY DEFINER` 函数。

### 只读查询链路

大模型本身不登录数据库。它只接收允许的 Schema 上下文并产生 SQL 字符串；真正连接 PostgreSQL 的是应用后端，而后端使用哪个数据库凭据，决定数据库最终把它当作谁。

U4 建立的是未来链路中的最后一道硬边界：

```text
运营人员问题
-> 结构化查询意图（U5）
-> 只包含安全视图的 Schema 上下文（U6）
-> 大模型生成 SQL 字符串（U6）
-> SQL 解析、SELECT 与对象白名单校验（U7）
-> 后端使用专用 reader 连接（U4/U8）
-> PostgreSQL 检查 CONNECT
-> PostgreSQL 检查安全 Schema 的 USAGE
-> PostgreSQL 检查安全视图的 SELECT
-> 视图拥有者读取 analytics 基础表
-> 返回受限结果并解释（U8/U9）
```

未来应用会同时存在两类连接职责：

- 现有业务连接负责当前 API 和数据维护，不能拿来执行模型生成 SQL；
- 专用问数 reader 只负责执行已经通过校验的查询，即使应用层误放行写操作或基础表访问，数据库仍应拒绝。

`ALTER ROLE ... SET default_transaction_read_only = on` 可以作为默认护栏，但不能代替对象权限。U4 的验收依据必须是 reader 的真实允许/拒绝结果，而不是配置名称看上去像“readonly”。

## 完整数据流或作用关系

四层职责不能互换：

| 层 | 回答的问题 | 不能替代什么 |
|---|---|---|
| 安全视图 | 数据对象最多露出哪些列和行 | 不能证明连接身份只读 |
| 数据库 role | PostgreSQL 把当前连接当作谁 | 不能单独决定该身份拥有哪些对象权限 |
| `GRANT` / `REVOKE` | 该身份能对哪些对象做什么 | 不能判断 SQL 的业务口径是否正确 |
| 应用校验 | 本次 SQL 是否只含允许语法、对象和规模 | 不能代替数据库在漏检后的最终拒绝 |

因此正常路径需要四层都通过；越权路径只要数据库权限层拒绝，就不会因为 Prompt 或校验器遗漏而写入或读取不允许的数据。

## 当前三表的字段暴露判断

以下第一版字段范围已经用户确认：

| 安全视图 | 已确认暴露字段 | 为什么需要 | 已确认隐藏字段 |
|---|---|---|---|
| 发布内容 | `content_id`、`content_name`、`platform`、`published_at` | 内容身份、展示、来源归因和发布时间过滤 | 当前基础表无其他字段 |
| 线索当前快照 | `lead_id`、`established_at`、`source_platform`、`source_content_id`、`current_stage`、`need_professional_follow_up` | 六指标的批次、去重、来源、当前阶段和专业复核计算 | 当前基础表无原始账号或文本；未来即使基础表新增敏感列，视图也不自动暴露 |
| 阶段事件 | `lead_id`、`stage`、`occurred_at` | 阶段转化、首次到达和推进用时 | 建议隐藏 `event_id`，六个指标不依赖它，事件幂等和重复事实核查属于上游数据质量职责 |

`lead_id` 虽然属于逐行技术标识，但六指标需要用它做去重和跨视图关联；当前全部是合成 ID，不表达自然人身份。第一版“聚合优先”不等于视图只能保存预聚合结果：行级脱敏事实用于计算，后续 U5/U7/U8 再限制问题类型、SQL 形状和返回规模。

安全 Schema 确认为 `analytics_safe`，三个视图沿用清晰业务名：

- `analytics_safe.published_contents`；
- `analytics_safe.leads`；
- `analytics_safe.lead_stage_events`。

这样后续大模型上下文只描述 `analytics_safe`，不会同时看到同名的 `analytics` 基础表。

## 允许与拒绝矩阵

以下预期已经用户确认，后续必须使用 reader 真实连接验证：

| 操作 | 预期 |
|---|---|
| `SELECT` 三个安全视图 | 成功 |
| 通过安全视图计算 U3 人工标准指标 | 成功且结果不变 |
| `SELECT analytics.*` 三张基础表 | 权限拒绝 |
| `SELECT public.lead_records` | 权限拒绝 |
| `SELECT public.knowledge_chunks` | 权限拒绝，Stage2 RAG 数据不进入问数边界 |
| 对安全视图或基础表执行 `INSERT`、`UPDATE`、`DELETE`、`TRUNCATE` | 权限拒绝 |
| 在安全、基础或 `public` Schema 执行 `CREATE`、`ALTER`、`DROP` | 权限拒绝 |
| `CREATE TEMP TABLE` | 权限拒绝，需处理数据库默认 `PUBLIC TEMPORARY` |
| 创建角色、数据库或绕过 RLS | 角色属性拒绝 |
| 依靠角色继承或 `PUBLIC` 获得额外写权限 | 权限审计应证明不存在 |

## 实现映射

经概念确认和项目结构检查，第一版工程落点为：

| 产物 | 职责 | 分工与状态 |
|---|---|---|
| `app/sql/analytics/safe_views.sql` | 声明 `analytics_safe` Schema 和三个显式列安全视图 | 用户已亲手完成并修正 Schema 限定，已连续两次随初始化程序执行成功 |
| `app/core/analytics_database.py` | 提供模型 SQL 专用 reader engine 和 Session 工厂 | 用户已亲手完成，配置缺失时直接失败，不回退高权限连接 |
| `app/db/init_analytics_security.py` | 校验 reader URL、创建/校准固定角色、执行安全视图并设置最小权限 | Agent 已完成并连续两次真实执行成功 |
| `.env.example` | 记录 reader 连接 URL 的占位配置 | 已加入占位值；真实凭据只进入本地未提交环境 |
| `tests/test_analytics_security.py` | 使用专用 reader 真实验证允许读取和越权拒绝 | 已建立 19 个真实 reader 测试案例并纳入全量回归 |
| README 与本笔记 | 记录初始化命令、允许/拒绝矩阵和真实结果 | 随实现更新 |

视图不加入 SQLAlchemy `Base.metadata.create_all()`：SQLAlchemy 当前 ORM 元数据负责表结构，普通视图与数据库 role/GRANT 属于独立数据库安全对象，应由专用初始化入口管理。角色密码不直接写入版本化 SQL，避免把凭据提交到 Git。

运行时保留两条连接：现有 `DATABASE_URL` 只承担建表、种数据和安全初始化等受信任管理职责；`ANALYTICS_READER_DATABASE_URL` 只承担未来通过校验的模型 SQL 查询。reader 配置缺失时必须直接失败，不能回退到 `DATABASE_URL`。

初始化程序在一个管理事务中依次校验 reader URL 与目标数据库、创建或校准固定 reader、拒绝额外角色成员关系、执行已审核视图 SQL、撤销潜在公共或历史权限、只授予三视图读取权限并设置默认只读事务。任一步失败则整笔回滚。密码只从未提交环境变量读取，不打印、不写入版本化 SQL。

## 验证结果

### 2026-08-12 实现前只读现场

- PostgreSQL：`16.14`；
- 数据库：`yitai_leadcare`；
- 当前连接身份：`yitai`；
- 当前身份属性：`SUPERUSER`、`CREATEROLE`、`CREATEDB`、`LOGIN`；
- 当前 Session 时区：`Etc/UTC`；
- `analytics` 拥有者：`yitai`，当前身份具有 `USAGE` 和 `CREATE`；
- 三张分析基础表拥有者：`yitai`；
- `analytics_safe`：不存在；
- 分析安全视图：不存在；
- reader/readonly 候选角色：不存在；
- 数据库 ACL：空，使用内建默认 `PUBLIC CONNECT + TEMPORARY`；
- `public` Schema：`PUBLIC` 有 `USAGE`、无 `CREATE`；
- 非系统自定义函数：来自 pgvector，未发现 `SECURITY DEFINER`。

这组结果只描述实现前基线，不表示只读边界已经建立。

### 2026-08-12 初始化前代码验证

- `safe_views.sql` 已通过静态审查，三个目标均明确位于 `analytics_safe`；
- reader Session 工厂在缺少配置时按预期抛出 `RuntimeError`，合法占位 URL 可以创建独立 engine 和 Session 工厂，验证过程未建立数据库连接；
- 初始化程序的环境变量缺失、错误角色和合法配置三条分支符合预期；
- 两个 Python 模块已通过纯内存语法编译，`git diff --check` 通过；
- 常规 `py_compile` 因当前沙箱不允许向项目 `__pycache__` 写文件而未采用，这不表示代码错误；
- 本地 `.env` 尚未配置 `ANALYTICS_READER_DATABASE_URL`，因此尚未创建 Schema、视图或 reader，权限矩阵也尚未验证。

以上最后一项是初始化前现场；用户随后已在受 Git 忽略的本地 `.env` 中配置 reader URL，未向 Agent 输出密码，也未把凭据写入版本化文件。

### 2026-08-12 真实初始化与权限回归

- 安全初始化连续执行两次成功，证明当前 Schema、视图、角色和授权流程可重复运行；
- reader 实际身份为 `yitai_analytics_reader`，可登录，但不是超级用户，不能建库、建角色、继承角色权限、复制或绕过 RLS；
- reader 没有任何额外角色成员关系；
- 三个安全视图均位于 `analytics_safe`，拥有者为管理角色 `yitai`；
- reader 有数据库 `CONNECT`、安全 Schema `USAGE` 和三个视图 `SELECT`；
- reader 没有数据库 `TEMPORARY`、安全 Schema `CREATE`、基础 Schema `USAGE`，也不能读取三张分析基础表、`public.lead_records` 或 `public.knowledge_chunks`；
- reader 会话的 `default_transaction_read_only` 和当前 `transaction_read_only` 均为 `on`，`search_path` 为 `pg_catalog, analytics_safe`；
- 安全视图实际返回固定的 `3/8/21`，并保持 U3 已确认的 7 月新增、阶段分布、专业复核、两项转化和两项首次推进用时人工标准；
- 即使测试显式把当前事务切换成读写，reader 对安全视图 DML、基础表 `TRUNCATE`、Schema/public/临时对象创建、视图 `ALTER`/`DROP` 和角色创建仍返回 `42501` 权限拒绝；
- 首轮目标测试因两处测试假设错误得到 `18 passed, 2 failed`：无基础 Schema `USAGE` 时不能用限定字符串解析基础表权限；PostgreSQL 对视图 `DELETE` 先检查对象权限而不是保证先返回只读事务错误。改为系统目录 OID 审计并移除错误的错误顺序假设后，目标测试为 `19 passed`；
- 带真实 reader 的全量回归为 `137 passed, 1 warning`；warning 仍是第三方 Starlette/httpx 弃用提示；
- 未载入 reader 环境变量时，全量回归为 `118 passed, 19 skipped, 1 warning`，19 个权限集成案例明确跳过，未回退到管理连接；
- 回归后基础数据仍为 `3/8/21`，三个安全视图完整存在，`reader_probe` 表、改名视图和角色均无残留；
- `git diff --check` 通过。

## 官方语义依据

- [PostgreSQL 16 CREATE VIEW](https://www.postgresql.org/docs/16/sql-createview.html)：普通视图不物化、默认按视图拥有者检查底层关系权限、`security_invoker` 语义，以及简单视图可能自动可更新；
- [PostgreSQL 16 CREATE ROLE](https://www.postgresql.org/docs/16/sql-createrole.html)：role、`LOGIN`、`NOSUPERUSER`、`NOCREATEDB`、`NOCREATEROLE` 等属性；
- [PostgreSQL 16 GRANT](https://www.postgresql.org/docs/16/sql-grant.html)：数据库、Schema、表/视图和角色成员关系的授权语法；
- [PostgreSQL 16 Privileges](https://www.postgresql.org/docs/16/ddl-priv.html)：`CONNECT`、`TEMPORARY`、`USAGE`、`CREATE`、DML 权限和 `PUBLIC` 默认权限。

## 明确边界

- 不暴露原始私信、症状明细、身份信息或运营备注；
- 不开放对业务数据的新增、修改或删除；
- 不把“只生成 SELECT”的 Prompt 当作数据库只读权限；
- 不在 U4 实现自然语言转 SQL、SQL 解析校验或问数 API；
- 不为展示复杂度建设完整企业权限中心；
- 不改动现有 Stage1 AI 草稿和 Stage2 RAG 的稳定边界。

## 复习主线

1. 视图决定未来查询可见的数据形状，不等于数据库登录身份。
2. 角色表示谁在连接数据库，权限决定该身份可以对哪些对象执行什么操作。
3. Prompt、应用校验和数据库权限必须分层，不能互相替代。
4. U4 的完成证据必须同时包含允许访问成功和越权访问失败。

## 尚未完成

本 Unit 无尚未完成事项。下一组的结构化查询意图、NL2SQL 和 SQL 解析校验不属于 U4。

## 用户执行元数据与验收

- 实际投入时长：约 30 分钟；
- 能量评分：9/10；
- 个人感受：无特别感受；
- 当前不稳定理解：无；
- 验收结论：用户于 2026-08-12 接受 S3-U4 验收；
- 学习边界：已经掌握 AI 应用工程所需的视图、角色、权限来源、双连接隔离和真实权限验证主线，不继续扩展为资深 DBA 专题。
