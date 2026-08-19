# Stage3-U8：受限执行与结构化结果记录

## 当前状态

- Unit：S3-U8；
- 状态：核心实现、全部测试审阅、真实 reader 边界验证、U6 八候选 Ground Truth 对照和个人复盘均已完成；用户已于 2026-08-19 正式确认验收通过；
- 开始日期：2026-08-17；
- 前置条件：S3-U7 已正式验收并以 commit `2ab9e79` 完成 Git 闭环；
- 当前边界：只有 U7 返回的 `ValidatedSqlQuery` 可以进入 U8；U8 不重新生成、修复或改写 SQL。

## 任务目的

使用 U4 的独立低权限 reader，在一个边界清晰的数据库事务中执行 U7 已校验 SQL，同时限制执行时间和返回规模，把动态数据库结果转换成后续解释层可以稳定消费的结构化合同。

## 为什么现在做

U7 只能证明 SQL 符合第一版应用层安全规则，不能证明数据库一定可用、查询一定能在合理时间内完成、结果规模一定可控，也不能把 SQLAlchemy 的动态 `Result` 直接当作稳定业务输出。U8 负责把“允许执行”推进为“受限地执行并得到可交付结果”。

## 进入 U8 前已有的工程基线

- U4 已建立 `analytics_safe` 三个安全视图、`yitai_analytics_reader` 低权限身份和 `AnalyticsReaderSessionLocal`；
- reader 已验证默认只读、不能读取基础表、不能写数据、不能创建临时对象；
- U7 已建立 `ValidatedSqlQuery`，并保证接受结果中的 SQL 与实际校验原文一致；
- U6 八条真实候选均通过 U7，但截至 U8 启动时仍未执行；
- U3 已提供固定 `3/8/21` 合成数据和六指标人工标准答案，可用于执行结果核对。

## 完整数据流

```text
U5 已验证的 QueryIntent
-> U6 原始 SQL 候选
-> U7 解析与安全校验
-> SqlValidationAccepted.query: ValidatedSqlQuery
-> U8 创建独立 reader Session
-> 开启单次执行事务
-> 强制/核对只读执行上下文
-> 事务内设置 statement_timeout
-> 原样执行 ValidatedSqlQuery.sql
-> 流式读取 max_rows + 1 行
-> 检查行数、列名和单元格类型
-> 成功：结构化列、行和行数
   或
   失败：受控原因，不返回半截结果
-> 事务结束、结果游标关闭、Session 关闭
-> U9 才负责把结构化结果解释成运营人员可读回答
```

## U8 与前后 Unit 的职责边界

| 层 | 负责什么 | 不负责什么 |
|---|---|---|
| U7 | 判断候选 SQL 是否属于允许的语法、对象、字段、函数和查询形状 | 不连接数据库，不保证执行成功 |
| U8 | 用固定 reader 受限执行，控制时间/规模并形成结构化结果 | 不重新判断指标口径，不生成自然语言结论 |
| U9 | 结合 QueryIntent 和结构化结果生成可读解释 | 不直接接触数据库，不绕过 U7/U8 |

## 第一版核心概念（已确认理解）

用户已于 2026-08-17 确认理解以下两点：

- `yield_per` / server-side cursor 控制结果从 PostgreSQL 分批搬入 Python，不等于总行数限制；`max_rows + 1` 才用于判断结果是否超限；
- `rows` 表示“每一条数据库结果记录分别转换为一个以输出列名为 key 的字典”，`columns` 另行保留列顺序和零行结果的结构。

用户随后确认理解以下事务边界：

- `AnalyticsReaderSessionLocal` 是工厂，Session 是一次工作单元和事务协调器，底层 Connection 才真正向 PostgreSQL 发送 SQL；
- reader 身份核对、只读状态核对、`SET LOCAL`、候选 SQL 执行和流式取数必须处于同一个事务；
- 只读查询同样需要事务；成功结束只读事务不等于修改数据，数据库异常后必须回滚/结束失败事务再释放连接。

用户已确认第一版结果和值边界：

- Pydantic 内部保留 `Decimal`、带时区 `datetime` 和 `timedelta`，JSON 模式再执行稳定序列化；
- 默认限制为 3000 ms、100 行和 20 列，结果超限或结构异常时整体失败，不返回部分数据；
- 接受六项执行失败编码及其中英文含义：执行上下文不安全、查询超时、结果过大、结果结构无效、数据库不可用和其他数据库执行错误。

用户于 2026-08-18 复述并确认执行服务边界：

- `ValidatedSqlQuery` 的主要价值是形成清晰的内部合同和代码信号，表示执行入口只接收经过 U7 校验的 SQL；它本身不是不可伪造的安全令牌；
- 注入 Session 工厂用于让生产环境创建真实 reader Session、无数据库测试创建 fake Session；测试不是不使用工厂，而是不依赖真实 `AnalyticsReaderSessionLocal`；
- 默认 reader 延迟导入可避免缺少 reader 环境变量时，普通模块导入和无数据库测试在尚未执行服务前就失败；
- 数据库异常必须先穿过 `with session.begin()` 事务上下文，让上下文明确感知失败并完成回滚，再由外层把异常分类为受控失败结果；若事务内捕获后不重新抛出，上下文可能把代码块当作正常结束。

用户随后进一步确认：

- 同一 `Session` 不必然表示同一事务，一个 Session 可以先后经历多个事务；当前项目中在同一 `session.begin()` 和单一 bind 下使用 `session.execute()` 也能处于同一数据库事务；
- U8 取得 `Connection` 是为了显式使用当前真实连接，并通过 `exec_driver_sql()` 原样执行 U7 已验证 SQL，而不是因为 Session 无法执行 SQL；
- 已理解 `CursorResult -> columns -> MappingResult -> RowMapping -> dict` 的结果转换链路，以及 `yield_per` 控制批次、`max_rows + 1` 判定总量超限和 Result 上下文关闭服务端游标的职责区别。

### `SessionLocal`、Session、Connection 与事务

- `AnalyticsReaderSessionLocal` 是固定绑定 reader engine 的 Session 工厂，不是一次数据库连接本身；
- 调用工厂得到的 `Session` 管理一次工作单元，并在需要时从连接池取得底层 `Connection`；
- U8 每次执行只使用一个 Session 和一个事务，控制语句与候选 SQL 必须处于同一事务；
- SQL 查询发生数据库异常后，PostgreSQL 会把当前事务标记为失败；必须先回滚或结束该事务，连接才能安全回到连接池。

对 Java/JDBC 背景可作以下近似类比：

```text
sessionmaker / AnalyticsReaderSessionLocal ≈ 统一配置的数据源/会话工厂
Session                             ≈ 带事务管理的工作单元
Connection                          ≈ 当前实际 JDBC Connection
CursorResult / MappingResult        ≈ JDBC ResultSet 及其行映射
```

类比只用于建立直觉；SQLAlchemy Session 还会管理 ORM 状态，而 U8 主要把它作为事务和连接边界使用。

### `Callable`、Session 工厂与延迟导入

`Callable[[参数类型列表], 返回值类型]` 用来描述“可以像函数一样被调用的对象”。U8 的：

```python
SessionFactory = Callable[[], Session]
```

表示这个工厂调用时不接收参数，返回一个 `Session`。传入 `fake_session_factory` 是把工厂本身交给服务；传入 `fake_session_factory()` 则是先在调用方创建 Session，两者不等价。`Callable` 是类型合同，不会自动形成运行时安全边界。

`app.core.analytics_database` 在模块导入时会读取 reader 环境变量并创建 engine。如果在执行服务顶层直接导入，无数据库测试可能在还没有调用服务时就因缺少配置失败。把导入放进 `_create_default_reader_session()` 后，只有真正选择默认 reader 工厂时才会触发这些副作用；fake 工厂测试不需要它。这是针对当前配置边界的局部设计，不是所有 import 都应延迟。

### 执行限制参数和参数绑定

`statement_timeout_ms`、`max_rows` 和 `max_columns` 是由公共执行函数传入的运行限制，不是从 SQL 中解析出来的业务数据。`_validate_execution_limits()` 在任何数据库连接之前校验这些配置：合法时返回 `None`，不合法时抛出 `ValueError`，以区分调用方配置错误和数据库执行失败。

SQLAlchemy `text()` 把固定 SQL 包装为可执行对象，但不会自动使 f-string 成为参数绑定。绑定应把 SQL 结构与变动值分开：

```python
connection.execute(
    text("SELECT set_config('statement_timeout', :timeout_value, true)"),
    {"timeout_value": f"{timeout_ms}ms"},
)
```

`:timeout_value` 是占位符，字典中的实际值由驱动独立传给 PostgreSQL。这种方式用于变动的“值”，不能用来替换表名、列名或 SQL 关键字。

### 为什么还要核对 reader 身份和只读状态

只要环境变量被误配为高权限连接，代码名称叫 `AnalyticsReaderSessionLocal` 也不会自动把真实数据库身份变成 reader。第一版应在执行候选前使用受信任控制 SQL 核对：

- `current_user` 必须是固定 `yitai_analytics_reader`；
- 当前事务必须处于只读状态；
- 身份或只读状态不符合预期时立即失败，不执行候选。

这不是替代 U4 权限，而是防止运行时连接配置错误绕过 U4 设计。

### 事务内超时

PostgreSQL `statement_timeout` 会中止超过指定时长的语句。第一版使用事务级 `SET LOCAL` 或等价的 `set_config(..., true)`，使限制只在当前查询事务内生效，事务结束后自动恢复连接原配置，避免连接池复用时污染下一次请求。

第一版只设置 `statement_timeout`，暂不单独增加 `lock_timeout`：普通只读查询等待锁的时间同样计入总语句超时；当前最小闭环先保留一个容易解释和测试的总时限。

### 返回行限制与流式读取

只在 Python 中对 `result.all()` 之后的列表切片不能保护内存，因为 PostgreSQL 驱动默认可能已经把完整结果缓冲到客户端。第一版应使用 SQLAlchemy 的 `yield_per` / server-side cursor 能力分批取数，并只读取 `max_rows + 1` 行：

- 取得不超过 `max_rows` 行：正常返回；
- 取得第 `max_rows + 1` 行：证明结果超限，整体拒绝；
- 不静默截断，因为 U9 若把部分结果解释成全量结果，会产生业务误导。

`max_rows + 1` 与分页中判断“是否还有下一页”的哨兵行思路相同。

#### `yield_per` 和 server-side cursor 到底是什么

一条查询可能返回很多行。数据库执行完成后，结果从 PostgreSQL 搬到 Python 有两种典型方式。

默认的客户端缓冲方式近似为：

```text
PostgreSQL 产生全部结果
-> 数据库驱动先把全部结果搬进应用进程内存
-> Python 再逐行读取已经位于本地内存中的结果
```

即使 Python 最后只执行 `result.all()[:100]`，切片发生时完整结果也可能已经进入应用内存，因此它只能少返回，不能防止大量数据被传输和缓冲。

server-side cursor（服务端游标）近似为：

```text
PostgreSQL 保留尚未取完的结果和游标位置
-> Python 请求一批
-> PostgreSQL 返回一批
-> Python 消费后再决定是否继续请求下一批
```

`yield_per=100` 表示建议 SQLAlchemy/驱动以每批约 100 行的固定缓冲方式读取。它近似于 JDBC 的 `setFetchSize(100)`：控制每批搬多少，不表示总共最多返回 100 行，也不会自动给原 SQL 添加 `LIMIT 100`。

因此 U8 需要组合两个不同概念：

```text
yield_per             = 每批搬多少行，控制客户端缓冲
max_rows              = 本系统最多接受多少行，属于业务/安全限制
读取 max_rows + 1 行  = 判断真实结果是否已经超限
```

例如 `max_rows=100`：U8 最多尝试读取 101 行。只读到 80 行表示完整结果有 80 行，可以返回；读到第 101 行已经足以证明结果超过限制，立即关闭结果游标并返回“结果过大”，不需要继续把剩余行搬入 Python。

服务端游标不是数据库计算量的万能限制：数据库仍然需要执行查询并维护游标。`statement_timeout` 负责限制总执行时间，server-side cursor 与 `max_rows + 1` 负责限制应用实际接收和保存的结果规模，二者职责不同。

### DBAPI 异常包装与固定分类顺序

数据库执行错误会从 PostgreSQL 经 psycopg 到 SQLAlchemy 形成三层信息：PostgreSQL 返回 SQLSTATE，psycopg 构造驱动异常，SQLAlchemy 再将其包装成 `DBAPIError` 子类。SQLAlchemy 包装对象的 `orig` 保留驱动原始异常，因此 U8 通过：

```python
getattr(error.orig, "sqlstate", None)
```

安全读取驱动可能提供的 SQLSTATE。`57014` 在 PostgreSQL 中表示 `query_canceled`（查询被取消）；当前 U8 没有人工取消入口且主动设置 `statement_timeout`，因此第一版把它稳定映射为 `QUERY_TIMEOUT`（查询执行超时）。

`DBAPIError.connection_invalidated` 表示 SQLAlchemy 认为底层连接已失效，应映射为 `DATABASE_UNAVAILABLE`（分析数据库不可用）。`OperationalError` 是 `DBAPIError` 子类，常见于无法连接、意外断开或其他运行层失败；第一版也粗粒度映射为 `DATABASE_UNAVAILABLE`，不追求 DBA 级全量 SQLSTATE 分类。

固定顺序为：

```text
orig.sqlstate == 57014
-> QUERY_TIMEOUT（查询执行超时）

connection_invalidated == True
-> DATABASE_UNAVAILABLE（分析数据库不可用）

其他 OperationalError
-> DATABASE_UNAVAILABLE（分析数据库不可用）

其他 DBAPIError
-> DATABASE_EXECUTION_ERROR（数据库执行失败）
```

必须先判断 `57014`，因为查询超时异常本身也可能是 `OperationalError`；如果先命中较宽的类型，会把超时误报为数据库不可用。SQLAlchemy 自身的 `TimeoutError` 表示等待连接池超时，不是 PostgreSQL 语句超时，应映射为 `DATABASE_UNAVAILABLE`。

默认 reader 配置缺失也应映射为 `DATABASE_UNAVAILABLE`，但只在 Session 工厂创建的局部边界处理；不使用 `except Exception` 吞掉普通 Python 编程错误。数据库异常分类必须位于事务上下文之外，先让 `session.begin()` 感知异常并回滚，再形成受控结果。

### 为什么执行原始 SQL 建议使用 `exec_driver_sql`

U7 已经验证的是一份完整 PostgreSQL SQL 字符串。U8 不需要 SQLAlchemy 再次编译或重写它，可以通过 reader Session 取得底层 Connection，再使用 `exec_driver_sql` 把同一份字符串交给驱动执行。受信任的超时和身份核对语句由服务端固定代码产生，绝不能与模型 SQL 拼接。

### 结构化结果

数据库返回的是动态列名和 Python 值。第一版建议形成以下稳定结构：

```text
AnalyticsQueryResult
├── columns：按数据库返回顺序保存的唯一列名
├── rows：按列名组织的行字典
└── row_count：实际返回行数
```

第一版必须覆盖当前指标真实可能出现的值：

- `str`、`int`、`float`、`bool`、`None`；
- `Decimal`：比例或精确数值；
- 带时区 `datetime`：内容发布时间；
- `timedelta`：首次阶段推进用时。

Pydantic 内部可以保留这些 Python 类型；进入 JSON 模式时，`Decimal`、`datetime` 和 `timedelta` 再按稳定规则序列化。不能提前把比例强制转成二进制浮点数而丢失精度。

列名必须非空且唯一。若 SQL 返回两个同名别名，直接转成字典可能覆盖其中一个值，因此应在行映射前把它视为无效结果结构。

#### “rows 按列名组织的行字典”是什么意思

这里不是“所有结果共用一个字典”，而是“数据库返回的每一行分别变成一个字典”。

例如查询：

```sql
SELECT current_stage AS stage, count(*) AS lead_count
FROM analytics_safe.leads
GROUP BY current_stage;
```

数据库结果在位置关系上可以理解为：

```text
列名：stage            | lead_count
第1行：level_one       | 2
第2行：wechat_added    | 2
第3行：deep_consultation | 2
```

如果只保留位置元组，Python 看到的是：

```python
(
    ("level_one", 2),
    ("wechat_added", 2),
    ("deep_consultation", 2),
)
```

调用方必须记住下标 0 是阶段、下标 1 是数量。转换成按列名组织的行字典后是：

```python
rows = (
    {"stage": "level_one", "lead_count": 2},
    {"stage": "wechat_added", "lead_count": 2},
    {"stage": "deep_consultation", "lead_count": 2},
)
```

这近似于把 JDBC `ResultSet` 中的 `getString("stage")`、`getInt("lead_count")` 结果装进一个普通 Map。U9 不需要记忆列下标，可以直接凭业务列名理解数据。

`columns` 与 `rows` 看起来有重复，但 `columns` 仍有两项作用：

- 明确保留数据库输出列顺序，便于后续按表格展示；
- 查询返回零行时，`rows=()` 无法说明原本有哪些列，而 `columns` 仍能保留结果结构。

例如单行转化率查询可以表示为：

```python
AnalyticsQueryResult(
    columns=("total_count", "converted_count", "conversion_rate"),
    rows=(
        {
            "total_count": 6,
            "converted_count": 3,
            "conversion_rate": Decimal("0.5"),
        },
    ),
    row_count=1,
)
```

如果两个输出列都叫 `value`，一个 Python 字典不能同时无歧义地保存两个同名 key，因此 U8 应在转换前拒绝重复列名，而不是让其中一个值被覆盖。

## 第一版候选执行限制（已确认）

- 固定数据库身份：`yitai_analytics_reader`；
- 每次一个 Session、一个只读事务、一条 U7 已校验 SQL；
- 默认语句超时：3000 ms；
- 最大结果行数：100 行，使用 101 行作为超限哨兵；
- 最大结果列数：20 列；
- 结果超限时整体失败，不返回截断数据；
- 原始数据库错误详情不直接返回给运营人员；
- Session 工厂和限制参数允许依赖注入，支持无数据库单元测试和真实 reader 集成测试；
- reader 配置缺失或身份不符时失败关闭，绝不回退 `DATABASE_URL`。

## 第一版执行失败编码（已确认）

以下编码已由用户确认并进入代码与自动化测试；后续真实 reader 验证必须保持相同释义。

| 枚举常量 | 编码值 | 中文名称 | 准确含义 | 典型触发语境 |
|---|---|---|---|---|
| `UNSAFE_EXECUTION_CONTEXT` | `unsafe_execution_context` | 执行上下文不安全 | 实际数据库身份不是固定 reader，或事务并非只读，因此禁止执行候选 | reader URL 被误配为管理账号；只读设置未生效 |
| `QUERY_TIMEOUT` | `query_timeout` | 查询执行超时 | PostgreSQL 因 `statement_timeout` 取消当前语句 | 查询计划过重、锁等待或执行超过 3000 ms |
| `RESULT_TOO_LARGE` | `result_too_large` | 查询结果超出限制 | 返回行数超过 100，或列数超过 20；不返回截断结果 | 模型意外生成明细查询或过宽投影 |
| `INVALID_RESULT_SHAPE` | `invalid_result_shape` | 查询结果结构无效 | 列名为空/重复，或结果值类型不属于第一版可序列化集合 | 两个输出列使用同一别名；返回未经支持的数据库对象类型 |
| `DATABASE_UNAVAILABLE` | `database_unavailable` | 分析数据库不可用 | 无法取得 reader 连接，或连接在执行前/执行中失效 | 数据库未启动、网络中断、凭据失效 |
| `DATABASE_EXECUTION_ERROR` | `database_execution_error` | 数据库执行失败 | 已进入数据库，但发生不属于上述分类的数据库错误 | SQLGlot 接受但 PostgreSQL 因真实类型、对象状态等原因拒绝 |

这些是“执行失败原因”，不同于 U7 的“SQL 安全拒绝原因”。U7 拒绝意味着禁止进入数据库；U8 失败意味着 SQL 已通过 U7，但受限执行没有得到可交付结果。

## 实现映射（已验收）

| 产物 | 第一版职责 | 当前状态 |
|---|---|---|
| `app/schemas/analytics_query_execution.py` | 结构化成功/失败合同、结果行和执行失败编码 | 用户已亲手完成，严格合同自动化回归通过 |
| `app/services/analytics_query_execution_service.py` | reader 身份核对、事务超时、原样执行、限量取数、结果转换和异常归类 | 用户已亲手完成核心第一版，Agent 已补齐格式与 docstring |
| `tests/test_analytics_query_execution_schemas.py` | 结果类型、结构与 `status` 鉴别联合合同 | Agent 已完成无数据库回归 |
| `tests/test_analytics_query_execution_service.py` | fake Session/Connection/Result 的无数据库执行和资源边界测试 | Agent 已完成机械矩阵，用户已审阅并确认三个代表性案例 |
| `tests/analytics_sql_test_cases.py` | 集中保存 U6 已人工审核的八条冻结 SQL 候选 | Agent 已从 U7 测试中机械抽取，供 U7 与 U8 共用同一份固件 |
| `tests/test_analytics_query_execution_integration.py` | 真实 reader 的成功、超时、超限、回滚和 Ground Truth 回归 | 11 个真实集成案例通过；未配置 reader 时明确跳过 |

## 验收标准

- 用户能说明 U7 允许执行、U8 执行成功和 U9 业务解释三种职责的区别；
- 能说明 Session 工厂、Session、底层 Connection 和事务的关系；
- 能说明为什么超时必须作用于同一事务，以及 `SET LOCAL` 为什么适合连接池；
- 能说明为什么 `result.all()[:100]` 不是可靠的结果规模保护；
- 只有 `ValidatedSqlQuery` 能进入执行服务，实际执行 SQL 与 U7 校验原文一致；
- 真实执行使用固定 reader，身份不符、非只读或配置缺失时失败关闭；
- 超时、结果过大、结构无效和数据库异常均转换为逐项有中文释义的受控结果；
- U6 八条真实候选通过 U7 后可在 reader 下执行，并与 U3 人工标准逐项核对；
- 执行异常后事务已回滚/结束，连接可继续安全使用；
- 单元测试不依赖真实数据库，集成测试在 reader 配置存在时验证真实 PostgreSQL 行为；
- 用户完成个人复盘、正式验收和 Git 收束后才进入 U9。

## 用户必须亲自完成

- 理解并确认第一版执行链路、限制值、结构化结果和失败分类；
- 亲手完成核心结果 Schema 和受限执行服务第一版；
- 亲手分析至少一个查询超时和一个结果超限案例；
- 补充投入时长、能量、个人感受和不稳定理解；
- 正式验收 U8。

## Agent 可以协助

- 结合 Java/JDBC 背景解释 SQLAlchemy Session、Connection、事务和 Result；
- 检查事务边界、异常捕获、回滚、游标关闭和连接池复用风险；
- 补充机械性 fake、真实 reader 集成回归和 U6 八候选执行固件；
- 补齐受控编码中文释义、README、学习笔记、执行记录和 Git 收束。

## 本 Unit 明确不做

- 不允许 U8 接收任意原始 SQL 或绕过 U7；
- 不重新生成、修复、拼接或改写模型 SQL；
- 不把数据库错误原文直接暴露给运营人员；
- 不静默截断结果并伪装成完整答案；
- 不在 U8 生成自然语言解释、图表或问数 API；
- 不建设异步任务队列、分布式查询引擎、缓存、分页平台或完整可观测性系统；
- 不扩展 Stage2 RAG；
- 不执行医疗判断或敏感明细查询。

## 官方语义依据

- [PostgreSQL 16 SET](https://www.postgresql.org/docs/16/sql-set.html)：`SET LOCAL` 只持续到当前事务结束；
- [PostgreSQL 16 Client Connection Defaults](https://www.postgresql.org/docs/16/runtime-config-client.html)：`statement_timeout`、`lock_timeout` 和只读事务参数的准确语义；
- [SQLAlchemy 2.0 Session Basics](https://docs.sqlalchemy.org/en/20/orm/session_basics.html)：Session 工厂、事务上下文、提交/回滚和关闭；
- [SQLAlchemy 2.0 Server Side Cursors](https://docs.sqlalchemy.org/en/20/core/connections.html#using-server-side-cursors-a-k-a-stream-results)：`yield_per`、流式结果和避免 `all()` 全量缓冲；
- [SQLAlchemy 2.0 Driver SQL](https://docs.sqlalchemy.org/en/20/core/connections.html#invoking-sql-strings-directly-to-the-driver)：`exec_driver_sql` 直接执行驱动 SQL 字符串。
- [SQLAlchemy 2.0 Core Exceptions](https://docs.sqlalchemy.org/en/20/core/exceptions.html)：`DBAPIError`、`orig`、`OperationalError` 和连接失效信号；
- [psycopg Error API](https://www.psycopg.org/psycopg3/docs/api/errors.html)：驱动异常的 `sqlstate` 属性；
- [PostgreSQL 16 Error Codes](https://www.postgresql.org/docs/16/errcodes-appendix.html)：`57014` 表示 `query_canceled`。

## 验证结果

- U8 核心结果 Schema 和受限执行服务第一版已完成；
- 已核对当前固定版本：SQLAlchemy 2.0.51、psycopg 3.3.4、Pydantic 2.13.4；
- 已用最小 Pydantic 探针确认：JSON 模式下 `Decimal` 保留为字符串、带时区 `datetime` 使用 ISO 8601、`timedelta` 使用 ISO 8601 duration；
- 进一步探针发现，普通非严格联合会把 `date` 转为无时区 `datetime`、把 `bytes` 转为 `str`；因此 U8 结果 Schema 必须启用严格校验，并对时间使用带时区约束，不能只依赖看似完整的联合类型；
- 用户已亲手完成 `app/schemas/analytics_query_execution.py` 第一版；修正 `model_config` 赋值和 `status` 鉴别器后，直接合同探针确认：合法 `Decimal`/带时区 `datetime`/`timedelta` 保持 Python 类型并稳定转为 JSON，`bytes`、`date`、无时区时间、空白/重复列、行数或行 key 不一致和额外字段均被拒绝，成功/失败联合生成带 `status` 鉴别器的 `oneOf`；
- 用户已亲手完成 Session 工厂注入、执行限制校验、安全上下文核对、超时参数绑定、原样流式取数、结果转换、事务外异常分类和工厂失败关闭；
- Agent 已按确认分工完成机械性 fake/mock 矩阵，覆盖严格 Schema、原文执行、零行、行列超限、非法结构、四类 DBAPI 映射、工厂失败、安全上下文、资源退出顺序、连接池超时和普通 Python 错误透传；
- 用户已审阅并理解三项代表性无数据库测试：结果超限不得静默截断、数据库异常必须先穿过事务与 Session 退出边界再分类、普通 Python `TypeError` 不应被数据库异常分支吞掉；
- 真实 reader 运行边界验证为 `3 passed`：固定 reader 成功返回 8 条线索总数；`max_rows=2` 时明细查询整体返回 `RESULT_TOO_LARGE`；八表笛卡尔计数在 5 ms 超时后返回 `QUERY_TIMEOUT`，紧接着的正常查询仍成功，证明失败事务已结束且连接池可继续使用；
- U6 八条冻结候选均先经过 U7 并返回同一份 `ValidatedSqlQuery`，再由 U8 使用真实 reader 执行；结果逐项等于 U3 Ground Truth：新增线索数 6；当前阶段分布 2/0/2/2；专业复核 2/6；加企微转化 3/6；深度咨询转化 2/6；首次加企微有效样本 3、中位数 2 天；首次深度咨询有效样本 2、中位数 3.5 天；小红书内容 Top3 实际返回 `content_001=2`、`content_003=1`；
- U7 冻结候选与 U8 真实集成联合回归为 `87 passed`；U8、U4 reader 相关定向回归为 `67 passed`；载入本地 reader 配置后的项目全量回归为 `339 passed, 1 warning`，仅保留既有 Starlette/httpx 弃用警告；
- 显式移除 `ANALYTICS_READER_DATABASE_URL` 后，U8 无数据库回归仍为 `37 passed`，11 个真实集成案例明确跳过，证明普通测试不会回退到高权限数据库连接；
- 集成验证没有重新调用大模型，而是复用 U6 已真实生成、人工审核并在 U7 冻结的八条原始候选，避免把模型随机性混入执行层验收。

## 复习主线

1. 为什么 U7 校验通过仍不等于 U8 执行成功？
2. reader 身份、只读事务、语句超时和返回规模分别限制什么？
3. 为什么控制语句和候选 SQL 必须位于同一事务？
4. 为什么要流式读取 `max_rows + 1`，而不是 `all()` 后切片？
5. 为什么数据库 `Result` 还不能直接交给 U9？

## 个人复盘与验收评估

- 推进跨度：2026-08-17 周一约 15:00 至 2026-08-19 周三上午；学习过程跨日推进；
- 用户确认实际投入：约 2～3 小时；
- 用户确认能量：7/10，较前一 Unit 稍低；
- 个人感受与卡点：没有特别卡点；
- 仍不稳定的理解：用户在依次审阅 reader 配置与安全上下文、正常查询、结果超限、真实超时恢复、八候选 Ground Truth 和当前未证明边界后均确认理解，目前未报告仍不稳定内容；
- Agent 验收评估：用户已亲手完成学习型核心实现，已确认全部关键概念和真实验证证据，代码、测试、学习笔记与业务边界一致，U8 验收条件已经满足；用户于 2026-08-19 明确回复 `S3-U8 验收通过`。

## 仍未完成

- U8 范围内无未完成的学习、实现或验证任务；项目 Git 提交由本次验收收束流程完成，commit 信息回填至学习工作区执行跟踪表。
