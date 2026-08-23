# Stage3-U7：SQL 解析与查询前安全校验记录

## 当前状态

- 状态：已于 2026-08-17 正式验收通过，等待本次 Git 提交完成工程闭环；
- 开始日期：2026-08-15；
- 完成日期：2026-08-17；
- 前置条件：S3-U6 已正式验收并完成 Git 闭环；
- 当前边界：`sqlglot==30.17.0` 已写入依赖并安装；U7 只解析并校验 SQL，不连接数据库、不执行候选；只有通过 U7 的 `ValidatedSqlQuery` 才能在后续 U8 进入受限执行链路。

## 任务目的

把 U6 的原始 PostgreSQL 候选解析为可遍历的语法结构，并在数据库执行前使用确定性规则判断它是否属于第一版允许的单条、只读、受控分析查询。

## 为什么需要

Prompt 只能向大模型表达期望，不能强制其输出安全 SQL。数据库只读角色可以阻止大量实际写入，却不能替代应用层对越权读取、系统对象、通配字段、危险函数和不受支持查询形状的提前拒绝。U7 在模型生成与 U8 数据库执行之间建立独立安全闸门。

## 输入与输出

### 输入

- `SqlGenerationCandidate.raw_sql` 原始 SQL 文本；
- PostgreSQL 方言；
- `analytics_safe` 三个视图及其显式字段；
- 第一版允许的查询结构、函数和对象规则。

### 输出

- 接受：返回携带本次实际校验原始 SQL 的 `ValidatedSqlQuery`，交给 U8；AST 只在 U7 内部使用；
- 拒绝：返回稳定原因编码及安全的中文解释，不连接数据库、不尝试执行；
- 解析或校验过程不得自动修复模型候选，也不能把“语法合法”表述成“业务口径正确”。

## 完整数据流

```text
U5 已验证的 QueryIntent
-> U6 大模型原始 SQL 候选
-> PostgreSQL 方言解析
-> 抽象语法结构
-> 单语句与只读结构校验
-> 数据对象、字段、函数和查询形状校验
-> 接受：交给 U8 的独立 reader 受限执行
   或
   拒绝：返回结构化原因，不访问数据库
```

纵深防御关系：

```text
U6 Prompt 软约束
-> U7 应用层确定性解析与校验
-> U4/U8 数据库只读身份与对象权限
-> U8 超时、行数和结果结构限制
```

任何一层都不能因为后面还有防线而被省略。

## 核心概念

用户已于 2026-08-15 确认理解以下概念和完整链路。

### SQL 解析

SQL 解析器按照 PostgreSQL 语法把原始 SQL 文本转换成可遍历的结构。字符串前缀、关键词和正则无法可靠判断嵌套 CTE、多语句、注释、字符串字面量和名称作用域，因此不能代替语法解析。

### 抽象语法树

抽象语法树简称 AST（Abstract Syntax Tree）。它用节点和父子关系表达 `SELECT`、CTE、表、列、函数与嵌套表达式。校验器通过遍历 AST 判断真实语句结构，而不是判断某个单词是否出现在文本中。

例如：

```sql
WITH cohort AS (
    SELECT lead_id
    FROM analytics_safe.leads
)
SELECT count(*)
FROM cohort;
```

概念结构为：

```text
查询
├── CTE：cohort
│   └── SELECT
│       ├── 字段：lead_id
│       └── 数据库对象：analytics_safe.leads
└── 最终 SELECT
    ├── 聚合：count(*)
    └── 查询内对象：cohort
```

### 名称与作用域

安全视图是数据库中已经存在的持久对象；CTE、派生表、表别名、投影别名和派生字段只存在于当前查询作用域。例如 `cohort` 不是第四张数据库表，`duration` 也可以是合法基础字段计算出的局部派生字段。字段校验必须追踪当前来源和作用域，不能把 SQL 中出现的所有名称机械地套进一张全局名单。

### 语法合法、安全合规与业务正确

- 语法合法：解析器能够理解 SQL，不表示安全或业务正确；
- 安全允许：SQL 符合 U7 的受控结构规则，可以进入 U8，不表示指标口径一定正确；
- 业务正确：批次、去重、分子、分母、观察时点和空值规则符合指标定义，需要人工标准和评测证明。

因此：`解析成功 ≠ 安全允许 ≠ 业务正确`。

### 校验与执行必须是同一份 SQL

U8 只能接收 U7 产生的“已校验查询”，不能绕过 U7 直接执行 U6 原始候选。U7 校验的 SQL 文本必须和 U8 实际执行的文本一致，不能检查 A 后再拼接或替换成 B。

## 第一版允许范围（已确认并实现）

- 恰好一条 PostgreSQL 查询；
- 只读 `SELECT` 与非递归 CTE；
- 只访问 `analytics_safe` 下三个显式列视图；
- 支持 U6 八条候选已经需要的 `VALUES`、连接、过滤、聚合、排序、TopN 和中位数语法；
- 支持经验证表达式产生的 CTE 字段和投影别名；
- 函数只允许 `COUNT`、`COALESCE`、`NULLIF`、`MIN`、`PERCENTILE_CONT` 和 `CAST`；SQLGlot 表示 `CASE`、`AND`、`OR` 的内部语法节点不按数据库函数拒绝。

## 拒绝原因编码

用户已于 2026-08-15 确认以下九个第一版拒绝原因编码及其边界；后续代码、测试和提示映射必须保持一致。

| 枚举常量 | 编码值 | 中文名称 | 准确含义 | 典型触发语境 |
|---|---|---|---|---|
| `EMPTY_SQL` | `empty_sql` | SQL 内容为空 | 候选只包含空白、空内容，或解析后没有任何可执行语句 | 模型返回空字符串，或只返回空白字符 |
| `PARSE_ERROR` | `parse_error` | SQL 解析失败 | 候选不符合当前 PostgreSQL 解析规则，无法得到可信 AST | SQL 语法残缺、返回 Markdown 围栏或混入不可解析说明文字 |
| `MULTIPLE_STATEMENTS` | `multiple_statements` | 包含多条语句 | 解析后存在多于一条有效 SQL 语句；末尾单个分号不算第二条语句 | `SELECT ...; DELETE ...;` |
| `NON_READ_ONLY_STATEMENT` | `non_read_only_statement` | 包含非只读语句 | 最外层或任意嵌套位置包含写数据、建删对象、权限、事务、锁定或其他非纯读取操作 | `INSERT`、`UPDATE`、`DELETE`、`MERGE`、DDL、`SELECT INTO`、`FOR UPDATE`，包括藏在 CTE 中的写操作 |
| `UNSUPPORTED_QUERY_SHAPE` | `unsupported_query_shape` | 查询结构超出第一版范围 | SQL 可能是只读且语法合法，但使用了当前六指标不需要、U7 尚未审核支持的结构 | 递归 CTE、集合运算或未经支持的特殊 PostgreSQL 查询结构 |
| `DISALLOWED_OBJECT` | `disallowed_object` | 使用了未授权数据对象 | 查询读取了三个安全视图以外的持久对象，或省略 Schema 导致对象身份不明确；当前 SQL 内已合法定义的 CTE/别名不属于持久对象 | `analytics.leads`、`public.xxx`、`pg_catalog.xxx`、未限定的 `leads`；合法 `cohort` CTE 不触发 |
| `DISALLOWED_COLUMN` | `disallowed_column` | 使用了未授权或无法解析的字段 | 从安全视图读取了未公开字段，或字段无法在当前合法来源与作用域中解析；由合法表达式产生并在作用域内使用的派生字段不触发 | `analytics_safe.leads.phone_number`；合法的 CTE 派生字段 `duration` 不触发 |
| `WILDCARD_PROJECTION` | `wildcard_projection` | 使用通配符返回字段 | 任意层级的投影列表使用 `SELECT *` 或 `alias.*`，扩大读取字段范围；聚合语义中的 `count(*)` 明确允许 | `SELECT * FROM analytics_safe.leads` 触发；`SELECT count(*) ...` 不触发 |
| `DISALLOWED_FUNCTION` | `disallowed_function` | 使用未授权函数 | SQL 调用了第一版人工审核函数集合之外的函数，尤其是延迟、文件、系统或可能产生副作用的函数 | `pg_sleep(...)`、`pg_read_file(...)` 触发；`count`、`min`、`nullif`、`coalesce`、`percentile_cont` 和 `cast` 已明确允许 |

### 固定判定顺序

第一版每次返回一个主要拒绝原因，并按以下固定顺序判定，保证同一输入的结果稳定：

```text
空内容
-> 解析失败
-> 多语句
-> 非只读语句
-> 不支持的查询结构
-> 未授权对象
-> 未授权字段
-> 通配符投影
-> 未授权函数
```

这里的“第一个原因”是内部确定性分类，不表示后面的风险不存在。测试可以分别构造单一违规案例，避免一个样例同时触发多个编码而掩盖规则。

### 非只读语句与不支持查询结构（已确认）

用户已于 2026-08-16 确认理解这两类拒绝的责任边界。

- `NON_READ_ONLY_STATEMENT`（包含非只读语句）：SQL 确定包含改变数据、数据库对象、权限、事务、会话或锁状态的操作，属于当前问数链路明确禁止的能力；
- `UNSUPPORTED_QUERY_SHAPE`（查询结构超出第一版范围）：SQL 可能完全只读，但使用了第一版六指标不需要或尚未审核的结构，因此按“未审核即不放行”拒绝；
- 先检查非只读，再检查查询结构，与前述固定原因顺序一致。

非只读检查必须遍历整棵 AST，不能只看根节点。以下候选的根节点都可能是 `Select`，但它们仍不是纯读取：

```sql
SELECT lead_id INTO temporary_leads
FROM analytics_safe.leads;

SELECT lead_id
FROM analytics_safe.leads
FOR UPDATE;

WITH deleted AS (
    DELETE FROM analytics_safe.leads
    RETURNING lead_id
)
SELECT lead_id FROM deleted;
```

第一版需在整棵 AST 中识别以下类别：

- 数据写入：`Insert`、`Update`、`Delete`、`Merge`；
- 对象变更：`Create`、`Alter`、`Drop`、`TruncateTable`、`Comment`；
- 权限变更：`Grant`、`Revoke`；
- 事务、会话与外部操作：`Transaction`、`Commit`、`Rollback`、`Copy`、`Execute`、`Use`、`Set`、`Analyze`；
- 藏在 `Select` 内的非纯读结构：`Into`、`Lock`。

`sqlglot.exp.DML` 和 `sqlglot.exp.DDL` 的类继承关系不是完整的安全分类合同，例如当前版本中 `Drop`、`Grant` 和 `Revoke` 并不能统一依赖这两个抽象基类命中，因此第一版使用人工审核的明确节点集合。

第一版查询结构规则为：

- 最外层必须是 `Select`；
- 任意层级出现 `SetOperation`（`Union`、`Intersect`、`Except` 的共同基类）时拒绝；
- 任意 `With` 节点的 `recursive` 标记为真时拒绝；
- 普通非递归 CTE 继续允许；
- SQLGlot 退化为 `Command` 的 `EXPLAIN`、`SHOW` 等无法可靠审查的结构，因为最外层不是 `Select` 而按不支持结构拒绝。

对应数据流：

```text
单条有效 AST
-> 遍历全部节点，命中明确非只读节点则拒绝
-> 检查根节点、集合运算和递归 CTE，超出第一版则拒绝
-> 只有通过后才继续检查对象、字段、通配符和函数
```

## 正反例（已固化为自动化回归）

- 应允许：从三个安全视图计算六个指标以及 U6 的过滤、内容分组、Top3 组合查询；标准 `count(*)`、合法 CTE 派生字段和 `VALUES` 阶段域不能被误杀；
- 应拒绝：空内容、解析失败、多语句、写操作、DDL、事务/权限/锁操作、基础表或系统对象、未知或歧义字段、通配字段、未审核函数和第一版不支持的结构；
- 固定优先级案例用于证明同一 SQL 同时违反多项规则时，服务稳定返回排在前面的主要原因；
- U6 八条真实候选作为回归固件，逐条断言 `accepted` 且输出 SQL 与输入原文完全相等。

## 实现映射（核心与回归完成，待验收）

- 解析库：用户已于 2026-08-15 确认使用 `sqlglot==30.17.0`，已写入项目依赖；
- 输入/输出合同：用户已确认并亲手实现 Schema 第一版；`accepted/rejected` 判别联合、九个原因编码、严格额外字段拒绝和非空 SQL 字段已通过直接验证；
- 校验服务：用户已亲手完成固定判定顺序下的九项拒绝规则和最终接受路径；服务始终在原始 AST 上检查，在副本上执行字段 `qualify`，接受结果保留未经改写的原始 SQL；
- 自动化测试：用户先亲手完成最小接受、九项拒绝和复杂允许案例；Agent 补齐机械性变体、原因优先级、SQLGlot 版本相关 `VALUES` 星号和 U6 八候选固件，共 76 个 U7 案例；
- 与 U6/U8 的连接：U7 只接收原始候选并输出校验结果，不执行 SQL。

## 解析库选型（已确认）

项目当前使用 Python 3.12.13，依赖采用精确版本固定。2026-08-15 根据官方资料比较如下：

| 候选 | 能力与优点 | 当前不选或选择理由 |
|---|---|---|
| SQLGlot 30.17.0 | 官方支持 Postgres 方言；提供结构化表达式 AST、`find` / `find_all` / `walk` 遍历和 `Scope` 作用域工具；支持 Python 3.9+；MIT 许可 | 推荐。当前难点不仅是识别语句类型，更是区分真实数据库表与 CTE、解析字段来源和派生作用域 |
| pglast 8.4 | 基于 `libpg_query` 暴露 PostgreSQL 解析树，PostgreSQL 语法贴近数据库；提供 AST 节点与 Visitor | 没有 SQLGlot 官方文档所示的现成查询作用域和来源解析接口；需要自行处理更多 PostgreSQL 底层节点；使用 GPL-3.0-or-later 许可。适合更强调数据库原生语法树的场景，不作为本学习原型首选 |
| sqlparse 0.6.0 | 能拆分语句、格式化并提供 token 树；依赖简单 | 官方明确说明它是“非验证型”且不假定具体 SQL 方言，更适合作为格式化、拆句和词法分析基础，不足以独立承担当前 AST 与作用域安全校验 |

用户于 2026-08-15 确认固定：

```text
sqlglot==30.17.0
```

### 市场维度校准

用户指出选型不能只考虑学习成本。补充市场核验后，仍推荐 SQLGlot，但理由应准确表述为“现代 Python 数据与 AI 应用生态中采用度较高，并且与当前职责匹配”，不能夸大成所有语言和所有 SQL 系统中的统一行业标准。

截至 2026-08-15 的公开信号：

- SQLGlot GitHub 约 9.5k stars、1.2k forks、8,000 余次提交；官方列出的使用项目包括 SQLMesh、Apache Superset、Dagster、Fugue、Ibis、dlt、Querybook 等现代数据工具；
- sqlparse GitHub 约 4.0k stars、736 forks，安装面可能很广，但官方定位仍是非验证型拆分、格式化和 token 分析工具，不能用知名度代替能力匹配；
- pglast GitHub 约 402 stars、55 forks，属于更专门的 PostgreSQL 原生解析工具；
- Java/JVM 市场另有更强的生态：JSqlParser 约 6.0k stars；Apache Calcite 是解析、校验、关系代数和查询优化框架，被 Flink、Hive、Beam、Drill、Kylin、MaxCompute 等项目使用。若本项目是 JVM 查询引擎或大数据平台内核，Calcite/JSqlParser 会比 SQLGlot 更值得优先评估；
- 当前项目是 Python/FastAPI 的 AI 应用后端，单独引入 JVM 服务只为 SQL 解析会显著改变架构，且 U7 不需要 Calcite 的完整优化器能力。因此选择 Python 生态中已有真实数据工具采用、又能直接提供 AST 与 Scope 的 SQLGlot。

市场判断边界：公开招聘通常更看重 NL2SQL 安全链路、AST、白名单、作用域、只读权限、资源限制和评测能力，而不一定把某个解析库名称列为岗位硬条件。SQLGlot 是可信的实现技术和现代数据生态信号，但不应成为简历能力陈述的唯一主语。

补充官方资料：

- [SQLGlot 官方 Used By 与仓库活跃度](https://github.com/tobymao/sqlglot)
- [sqlparse 官方仓库定位与活跃度](https://github.com/andialbrecht/sqlparse)
- [pglast 官方仓库](https://github.com/lelit/pglast)
- [Apache Calcite 官方 Powered By](https://calcite.apache.org/docs/powered_by.html)
- [JSqlParser 官方仓库](https://github.com/JSQLParser/JSqlParser)

选择依据：

1. Postgres 是 SQLGlot 官方维护方言，调用时必须显式传入 `dialect="postgres"`；
2. `sqlglot.parse(...)` 返回每条语句对应的语法树集合，适合先判定零条、一条或多条语句；
3. AST 的 `find`、`find_all` 和 `walk` 适合语句、函数和投影结构检查；
4. `build_scope` / Scope 可以区分真实数据表与 CTE/子查询来源，直接对应 U7 的核心难点；
5. 项目固定精确版本，避免解析器 AST API 随依赖升级产生未经复测的行为变化。

必须保留的限制：

- SQLGlot 官方明确说明解析器有意保持一定宽松度，它是 parser/transpiler，不是数据库验证器；
- 因此 `parse` 成功只表示得到可分析 AST，不能直接产生“安全允许”；
- U7 仍须执行九类确定性白名单校验，U4/U8 的真实数据库只读角色仍是最终权限边界；
- U7 使用 AST 只读分析，不调用 SQLGlot 的改写/优化能力，不把改写后的另一条 SQL 交给 U8；
- 安装后必须先用 U6 八类查询和专门反例做 AST 探针，再设计核心合同。

官方资料：

- [SQLGlot PyPI 与支持方言、版本、Python 要求](https://pypi.org/project/sqlglot/)
- [SQLGlot AST 与 Scope 官方说明](https://github.com/tobymao/sqlglot/blob/main/posts/ast_primer.md)
- [sqlparse 官方介绍](https://sqlparse.readthedocs.io/en/stable/intro.html)
- [pglast PyPI 与 PostgreSQL AST 说明](https://pypi.org/project/pglast/)

## SQLGlot 首轮 API 与 AST 探针

### `parse`：解析零条、一条或多条语句

```python
expressions = sqlglot.parse(raw_sql, dialect="postgres")
statements = [expression for expression in expressions if expression is not None]
```

- `SELECT 1;` 返回一个 `Select`；
- `SELECT 1; DELETE ...;` 返回 `Select` 和 `Delete` 两个根节点；
- 空字符串、纯空白、纯注释或只有分号时，SQLGlot 会返回包含 `None` 的列表，而不是空列表；因此必须先过滤 `None`，过滤后为零条才映射为 `empty_sql`；
- `SELECT 1;;` 会返回一个 `Select` 和一个 `None`，按“有效语句数”计算仍是一条查询；
- 可识别的语法错误抛出 `sqlglot.errors.ParseError`；
- 因此第一版先用 `parse` 统计语句数，不直接依赖 `parse_one`。

### `find_all`：遍历指定节点类型

```python
tables = list(expression.find_all(exp.Table))
stars = list(expression.find_all(exp.Star))
```

它适合查找节点，但不自动理解业务作用域。对以下 SQL：

```sql
WITH cohort AS (
    SELECT lead_id
    FROM analytics_safe.leads
)
SELECT count(*)
FROM cohort;
```

`find_all(exp.Table)` 同时找到 `analytics_safe.leads` 和 `cohort`。直接把所有 `Table` 节点套入数据库对象白名单，会把合法 CTE `cohort` 误判成越权对象。

### `build_scope`：区分数据库来源与查询内来源

```python
from sqlglot.optimizer.scope import build_scope

root_scope = build_scope(expression)
for scope in root_scope.traverse():
    for alias, (_, source) in scope.selected_sources.items():
        ...
```

首轮探针中：

- `analytics_safe.leads` 对应的 source 是 `exp.Table`，代表真实数据库对象；
- `cohort` 对应的 source 是 `Scope`，代表当前查询内的 CTE；
- 这正是 U7 对象白名单不能只靠 `find_all(exp.Table)` 的原因。

### 未授权对象校验（已确认）

用户已于 2026-08-16 确认理解：不能直接检查 SQL 中所有 `exp.Table` 语法节点，必须先建立作用域，区分数据库持久对象与 CTE、派生表、`VALUES` 等查询内来源。

第一版只允许以下三个持久对象：

```text
analytics_safe.published_contents
analytics_safe.leads
analytics_safe.lead_stage_events
```

对象身份必须同时满足：

- `source.catalog` 为空，不接受额外的三段式对象限定；
- `source.db == "analytics_safe"`；SQLGlot 为了跨方言统一使用 `db` 属性，在当前 PostgreSQL 两段式对象中它对应 Schema；
- `source.name` 属于 `published_contents`、`leads`、`lead_stage_events`；
- 别名不参与持久对象身份判定。

因此 `analytics.leads`、`public.leads`、`pg_catalog.pg_user` 和未限定 Schema 的 `leads` 都必须返回 `DISALLOWED_OBJECT`。未限定对象可能受 PostgreSQL `search_path` 影响，应用层不能假设它一定指向安全视图。

`build_scope(statement)` 返回根 `Scope` 或 `None`。对根作用域执行 `traverse()` 可遍历内层 CTE、派生表和 `VALUES` 作用域。每个 `scope.selected_sources` 的值为：

```text
(当前 FROM / JOIN 中的引用节点, 解析后的真实来源)
```

- 解析后来源是 `exp.Table`：按 catalog、Schema 和对象名检查白名单；
- 解析后来源是 `Scope`：这是 CTE、派生表或 `VALUES` 等局部来源，不与持久对象白名单比较；它的内部来源会由 `traverse()` 另行检查；
- 即使未被外层最终引用的 CTE，其内部出现的持久对象也会随作用域遍历受检查。

对象校验采用失败关闭：

- `build_scope` 返回 `None` 时不能假设对象安全；
- `selected_sources` 因重复别名等作用域歧义抛出 `sqlglot.errors.OptimizeError` 时，也不能继续放行；
- 这两种情况在当前对象检查阶段统一返回 `DISALLOWED_OBJECT`，表示持久数据来源无法被可靠确认。

对象校验数据流：

```text
通过非只读与查询形状校验的 Select AST
-> build_scope
-> traverse 所有作用域
-> selected_sources 取得解析后来源
-> exp.Table：校验三个安全视图
-> Scope：不当作持久对象，由 traverse 继续检查内部
-> 任意来源越界或无法解析：DISALLOWED_OBJECT
-> 全部通过：进入字段校验
```

### `count(*)` 与通配投影

`count(*)` 中的 `Star` 父节点是 `Count`；用户直接写出的 `SELECT *` 中，`Star` 位于 `Select.expressions` 投影列表。第一版必须按结构和语境区分，不能只要发现 `exp.Star` 就拒绝。

### `VALUES` 的合成 `SELECT *` 陷阱

PostgreSQL 可以直接在 CTE 中写：

```sql
WITH stage_domain(stage, sort_order) AS (
    VALUES ('level_one', 1), ('wechat_added', 2)
)
SELECT stage, sort_order
FROM stage_domain;
```

SQLGlot 30.17.0 会把该 `VALUES` 在内部规范成类似：

```text
SELECT * FROM (VALUES (...)) AS _values
```

因此 AST 中会出现一个 SQLGlot 合成的 `Star`，即使原始 SQL 没有写 `SELECT *`。实际探针显示：

- 合成 `Star` 位于以 `Values` 为来源的内部 `Select`；
- 合成节点的位置元数据为起始位置 `0`；
- 用户显式写出的 `SELECT * FROM (VALUES ...)` 则保留真实星号位置。

结论：通配投影规则必须测试 `VALUES` CTE，不能用“存在任意 Star 节点”作为拒绝条件。由于项目固定了 SQLGlot 精确版本，该内部表现也必须由回归测试锁定。

### 通配投影第一版规则（已确认）

用户已于 2026-08-16 确认理解三种星号的区别：

- 用户显式 `SELECT *` 或 `SELECT alias.*`：扩大投影字段范围，返回 `WILDCARD_PROJECTION`；
- 标准 `count(*)`：星号表示行数聚合语义，不返回全部字段，明确允许；
- SQLGlot 30.17.0 为 CTE 中原始 `VALUES` 合成的内部 `SELECT *`：星号不存在于模型原始 SQL，为保留当前六指标的阶段域写法而允许。

通配投影必须检查所有 `exp.Select` 的每个投影表达式，再遍历投影表达式内部的所有 `exp.Star`。这样既能发现嵌套 CTE 中的 `SELECT *`，也能拒绝 `ROW(alias.*)`、`count(alias.*)` 等把限定通配符包在更外层表达式中的变体。

标准 `count(*)` 的固定节点条件为：

```text
star.parent 是 exp.Count
且 star.arg_key == "this"
```

SQLGlot 30.17.0 合成 `VALUES` 星号的固定节点条件为：

```text
star.parent 是 exp.Select
star.arg_key == "expressions"
star.meta.start == 0
star.meta.end == 0
Select 的 from_ 是 exp.From
from_.this 是 exp.Values
Values 的 alias == "_values"
```

用户显式写出 `SELECT * FROM (VALUES ...)` 时，星号位置元数据会指向原始 SQL 中真实的 `*`，不满足合成节点的 `start == end == 0` 条件，因此仍被拒绝。

判定数据流：

```text
未经 qualify 改写的原始 AST
-> 遍历每个 Select 的每个投影表达式
-> 遍历投影内部的所有 Star
-> 标准 count(*)：继续
-> SQLGlot 合成 VALUES 星号：继续
-> 其他任意 Star：WILDCARD_PROJECTION
```

该允许例外与 SQLGlot 的内部 AST 表现相关，因此只适用于当前固定的 `sqlglot==30.17.0`，并必须由自动化回归测试锁定。

### 函数白名单第一版规则（已确认）

用户已于 2026-08-17 确认理解：SQLGlot 的 `exp.Func` 类型范围大于真实数据库函数调用，并确认函数校验应采用“已审核即允许”的白名单，不采用只列举已知危险函数的黑名单。

第一版只允许六个已由 U3/U6 实际 SQL 证明需要的函数名：

| 函数名 | 中文含义 | 当前用途 |
|---|---|---|
| `COUNT` | 计数 | 总数、去重数量和有效样本数 |
| `COALESCE` | 返回第一个非空值 | 阶段无数据时补零 |
| `NULLIF` | 两值相等时返回空 | 空分母时避免除零 |
| `MIN` | 取最小值 | 获取首次阶段事件时间 |
| `PERCENTILE_CONT` | 连续百分位数 | 以 `0.5` 计算中位数 |
| `CAST` | 类型转换 | 转换 `numeric`、`timestamptz` 等数据类型 |

`SUM`、`MAX`、`AVG`、`DATE_TRUNC`、`RANDOM`、`CURRENT_DATE`、`CURRENT_TIMESTAMP` 等即使可能只读，也因当前指标不需要且未经审核而拒绝。`pg_sleep`、`pg_read_file` 等自由名称函数同样拒绝。

SQLGlot 将未映射到内置类的自由名称函数表示为 `exp.Anonymous`，其真实函数名位于 `node.name`；其他已识别函数使用 `node.sql_name()` 取得规范名。第一版不允许任何 `Anonymous` 函数；`timestamptz('...')` 因被解析为自由名称函数而拒绝，类型字面量、`::timestamptz` 和 `CAST(... AS timestamptz)` 则解析为已允许的 `Cast`。

遍历 `exp.Func` 时必须先跳过不是数据库函数调用的 SQLGlot 结构：

- `exp.Connector`：表示 `AND` / `OR` 逻辑连接；
- `exp.Case`：表示 SQL `CASE` 表达式；
- 父节点是 `exp.Case` 的 `exp.If`：表示 `WHEN ... THEN ...` 分支，不是用户调用 `IF()`。

不在 `Case` 内部的真实 `IF(...)` 函数不在白名单中，仍应被拒绝。`Cast` 不被当作语法结构直接跳过，而是以规范函数名 `CAST` 命中白名单，使允许原因可显式审计。

函数校验数据流：

```text
遍历原始 AST 中所有 exp.Func
-> Connector：跳过
-> Case：跳过
-> 父节点是 Case 的 If：跳过
-> Anonymous：使用 node.name
-> 其他 Func：使用 node.sql_name()
-> 统一转为大写后检查六项白名单
-> 未命中：DISALLOWED_FUNCTION
-> 全部命中：产生携带原始 SQL 的 accepted
```

### `qualify`：在 Schema 辅助下解析字段来源

```python
from sqlglot.optimizer.qualify import qualify

qualified = qualify(
    expression.copy(),
    dialect="postgres",
    schema=safe_schema,
    validate_qualify_columns=True,
    quote_identifiers=False,
    identify=False,
)
```

首轮探针结果：

- 安全视图中的合法字段可以被补全来源；
- CTE 派生字段 `duration` 可以继续在外层合法使用；
- 不存在的 `phone_number` 抛出 `OptimizeError`；
- 两个来源都包含 `lead_id` 而 SQL 未限定来源时，歧义字段同样抛出 `OptimizeError`；
- 带 `VALUES` 阶段域和安全视图 CTE 的组合查询可以完成字段解析。

`qualify` 会改写 AST，例如补全表别名、投影别名和字段限定。因此 U7 只能在 `expression.copy()` 上使用它辅助校验；不得把改写结果替换为待执行 SQL。U8 仍只能执行 U7 实际校验的原始文本。

### 未授权或无法解析字段（已确认）

用户已于 2026-08-16 确认理解：字段合法性取决于真实来源与当前作用域，不能对所有 `exp.Column.name` 使用一个全局字段名集合做机械判断。

全局字段名集合会产生两类错误：

- 误拒绝：CTE/派生表中由合法表达式产生的 `duration`、`total_count` 等局部派生字段不是数据库视图字段，但在当前作用域内可以合法引用；
- 误放行：`leads` 与 `lead_stage_events` 同时存在 `lead_id` 时，未限定来源的 `lead_id` 虽然名称在白名单中，但具有作用域歧义，不能可靠解析。

第一版向 `qualify` 提供的静态 Schema 必须与 U4 安全视图和 U6 Schema 上下文一致：

```text
analytics_safe.published_contents
  content_id: VARCHAR
  content_name: VARCHAR
  platform: VARCHAR
  published_at: TIMESTAMPTZ

analytics_safe.leads
  lead_id: VARCHAR
  established_at: TIMESTAMPTZ
  source_platform: VARCHAR
  source_content_id: VARCHAR
  current_stage: VARCHAR
  need_professional_follow_up: BOOLEAN

analytics_safe.lead_stage_events
  lead_id: VARCHAR
  stage: VARCHAR
  occurred_at: TIMESTAMPTZ
```

`qualify` 只能作用于 `statement.copy()`，并使用 PostgreSQL 方言、上述静态 Schema 和 `validate_qualify_columns=True`。它会补全字段来源、传播 CTE/派生表输出、识别投影别名，并在字段不存在或来源歧义时抛出 `OptimizeError`。服务将该预期异常转换为 `DISALLOWED_COLUMN`。

`qualify` 默认可能在 AST 副本中展开 `SELECT *` 或 `alias.*`，但这不表示通配投影被放行。后续 `WILDCARD_PROJECTION` 必须继续检查未经改写的原始 AST，而 `count(*)` 则明确允许。

派生别名不等于读取同名持久字段。例如 `SELECT 1 AS phone_number` 只是把安全常量标注为输出别名，没有读取数据库中的手机号字段，因此不应由字段安全规则拒绝。其业务价值仍属于语义正确性，不属于 U7 安全结论。

字段校验数据流：

```text
已通过对象白名单校验的原始 AST
-> statement.copy()
-> qualify(副本, PostgreSQL, 静态安全 Schema)
-> 字段存在且来源唯一：继续
-> 字段不存在或来源歧义：DISALLOWED_COLUMN
-> 丢弃校验副本，原始 AST 与原始 SQL 始终不变
```

## 最小输入/输出合同（已确认并实现）

### 输入

U7 的公共入口只接收 U6 候选中的原始 SQL 文本：

```python
def validate_sql_candidate(raw_sql: str) -> SqlValidationDecision:
    ...
```

不直接接收 AST，因为“把不可信文本按固定 PostgreSQL 方言解析”正是 U7 的职责；也不要求调用方提前清理、格式化或拆分 SQL，避免检查前处理和最终执行内容不一致。

### 为什么不能只返回布尔值

`True / False` 无法表达拒绝原因，也没有产生一个只能交给 U8 的“已校验查询”类型。日志、测试和后续评测将无法区分解析失败、多语句、越权对象或危险函数。

### 为什么不把所有拒绝都当异常抛出

模型产生不合格候选是当前链路中的预期业务结果，应该稳定返回受控拒绝结果。SQLGlot 的 `ParseError`、字段解析 `OptimizeError` 等第三方异常应在 U7 边界内翻译成已经确认的原因编码。只有程序错误、依赖损坏等非预期故障继续作为异常暴露。

### 两种结果状态及中文释义

| 状态值 | 中文名称 | 准确含义 | 典型触发语境 |
|---|---|---|---|
| `accepted` | 安全校验通过 | 候选已经通过 U7 全部第一版规则，可以作为 `ValidatedSqlQuery` 交给 U8；不表示指标业务口径已经证明正确 | 单条只读查询只使用受控安全视图、字段、函数和支持结构 |
| `rejected` | 安全校验拒绝 | 候选至少触发一个拒绝规则，不能进入 U8，也不能连接数据库尝试执行 | 解析失败、多语句、非只读、越权对象/字段、通配投影或未授权函数 |

### 建议结果结构

```text
SqlValidationDecision
├── SqlValidationAccepted
│   ├── status = accepted
│   └── query = ValidatedSqlQuery
│       └── sql = 本次实际完成校验的原始 SQL 文本
└── SqlValidationRejected
    ├── status = rejected
    └── reason_code = 九个已确认原因编码之一
```

对应的第一版 Pydantic 骨架候选为：

```python
class ValidatedSqlQuery(StrictContractModel):
    sql: str = Field(min_length=1)


class SqlValidationAccepted(StrictContractModel):
    status: Literal["accepted"]
    query: ValidatedSqlQuery


class SqlValidationRejected(StrictContractModel):
    status: Literal["rejected"]
    reason_code: SqlValidationReasonCode


SqlValidationDecision = Annotated[
    SqlValidationAccepted | SqlValidationRejected,
    Field(discriminator="status"),
]
```

### 原始 SQL 保持规则

- 可以使用 `raw_sql.strip()` 判断是否为空，但不能把 strip 后的字符串当成通过结果；
- 不使用 SQLGlot 的 `.sql()` 输出替换原始文本；
- `ValidatedSqlQuery.sql` 必须等于本次实际接受检查的 `raw_sql`；
- AST 和 `qualify` 后的副本只在 U7 内部使用，不进入公共结果合同；
- U8 只接收 `SqlValidationAccepted.query`，不直接接收 U6 `raw_sql`。

这样可以减少第三方 AST 类型向执行层泄漏，也避免 SQLGlot 版本细节成为 U8 的接口依赖。

`ValidatedSqlQuery` 是服务内部的工程合同，不是不可伪造的安全令牌。后续不能建立一个允许外部调用方直接提交 `{"sql": ...}` 并反序列化成该类型的执行接口；它只能由同一后端进程中的 U7 校验函数产生，再直接传给 U8。即使应用层被错误绕过，数据库只读身份和对象权限仍然必须生效。

## 验证结果

- 依赖已安装并固定为 `sqlglot==30.17.0`，`python -m pip check` 返回 `No broken requirements found`；
- SQLGlot 单语句、多语句、解析异常、AST、Scope、`VALUES` 合成星号和字段 `qualify` 探针均已完成；
- Pydantic 合同已验证非空 SQL、严格额外字段拒绝和 `accepted/rejected` 判别联合；
- 九项拒绝规则均已实现，并按确认顺序短路返回一个稳定主要原因；
- 对象校验能够区分三个授权持久视图与 CTE、派生表、`VALUES` 等局部来源；字段校验能够拒绝未知/歧义字段，同时接受合法派生字段；
- 用户显式 `SELECT *`、`alias.*`、嵌套星号、`count(alias.*)`、`ROW(alias.*)` 和显式 `SELECT * FROM (VALUES ...)` 被拒绝；标准 `count(*)` 与 SQLGlot 30.17.0 为原始 `VALUES` 生成的内部星号被允许；
- 六个已审核函数、`CASE`、`AND` 和 `OR` 被允许；`pg_sleep`、`pg_read_file`、`random`、`now`、`current_date`、`sum`、自由名称 `timestamptz(...)` 和真实 `IF(...)` 被拒绝；
- 接受路径不会对 `raw_sql` 执行 strip、SQLGlot 重生成或 `qualify` 改写；U6 八条真实候选均返回 `accepted`，且输出 SQL 与输入逐字符相等；
- `tests/test_analytics_sql_validation_service.py`：`76 passed`；
- 项目全量回归：`272 passed, 19 skipped`，保留一条既有 Starlette/httpx 弃用警告，与 U7 逻辑无关；
- `git diff --check` 通过；整个 U7 未执行任何候选 SQL；用户已于 2026-08-17 正式确认验收通过。

## 个人复盘与正式验收

- 实际投入：约 2～3 小时，包括理解和查询 SQLGlot 用法，以及亲手完成核心实现；
- 能量评分：10/10；
- 个人感受：暂无特别感受；
- 仍不稳定的理解：用户确认暂无；
- 正式验收：用户于 2026-08-17 确认 S3-U7 验收通过。

## 明确边界

- 不执行 SQL；
- 不依赖 Prompt 作为安全机制；
- 不依赖正则或关键词黑名单作为主要解析方案；
- 不自动修改、补全或重试被拒绝候选；
- 不在本 Unit 实现查询超时、最大行数或结果解释；
- 不建设通用 SQL 防火墙、编译器、数据库优化器或多方言平台；
- 不开放医疗判断、敏感明细或基础业务表。

## 复习主线

1. SQL 文本为什么必须先解析成结构？
2. AST 如何让校验器识别真实语句、对象、字段和函数？
3. 为什么 CTE、别名和派生字段要求作用域感知？
4. U7、数据库只读角色和 U8 运行资源限制分别挡什么风险？
5. 为什么“解析成功”“安全允许”和“业务正确”是三种不同结论？

## 仍未完成

- 按 Unit Git 收束纪律提交 U7 已确认范围，并在学习工作区回填 commit 哈希和提交后状态；
- Git 闭环后创建 U8 任务卡和独立学习笔记骨架，再进入受限执行与结构化结果学习。

## U11 真实评测后的白名单补记

2026-08-23 的 U11 真实批量评测暴露了两种此前未覆盖的 SQL 函数形态。经用户确认形成以下后续规则：

- `EXISTS`（存在性判断）加入允许集合。它返回相关子查询是否至少存在一行，适合表达“某条线索是否曾出现目标阶段事件”；它被允许后仍必须通过安全对象、字段作用域、只读结构和数据库 reader 权限；
- `EXTRACT`（从时间或日期中提取指定部分）继续拒绝。已观察候选用 `EXTRACT(EPOCH FROM interval)` 把推进用时变成数值秒，与 U9 `median_duration` 的 interval/timedelta 结果合同不一致，当前没有必要扩大已审核结果形状；
- `EXISTS` 针对性接受案例和 `EXTRACT` 针对性拒绝案例已加入 U7 回归，当前 `tests/test_analytics_sql_validation_service.py` 为 `78 passed`。

这次调整不是因为某个函数“语法上能运行”就放行，而是结合固定业务意图、结果合同和安全链路逐项审核；函数白名单仍然不是通用 PostgreSQL 函数列表。
