# Stage4-U2 FastAPI 应用容器化记录

学习日期：2026-08-25 起

Unit 状态：已完成；用户已于 2026-08-25 正式验收通过，工程、测试、文档和 Git 已形成闭环

学习范围：把已经通过 U1 验收的 FastAPI 正式应用包装成可重复构建和运行的应用镜像，明确代码、依赖、镜像、容器、运行配置、进程、端口和健康入口之间的关系

关联文档：

- [Stage4-U1 生产配置合同与健康语义记录](Stage4-U1-生产配置合同与健康语义记录.md)
- [Stage3-U12 FastAPI 接口、全量回归与阶段验收记录](Stage3-U12-FastAPI接口、全量回归与阶段验收记录.md)
- [S4-U1 至 U3 执行跟踪表](../../../职业发展·AI领域/执行跟踪表/S4-U1至U3执行跟踪表.md)
- [Stage4 执行总控](../../../职业发展·AI领域/执行跟踪表/Stage4执行总控.md)

## 这份学习记录解决什么问题

U1 已回答“服务进程需要什么配置、在什么时候创建运行资源、请求怎样取得资源、如何区分存活与就绪、退出时谁负责释放”。U2 不重新设计这些合同，而是回答：

> 怎样把同一份代码和依赖包装成一个不依赖当前 Mac 虚拟环境、可以按统一入口启动 FastAPI 进程的应用镜像？

U2 在第一组中的位置：

```text
U1：定义进程运行合同
-> U2：把代码、依赖和启动入口包装成应用镜像
-> U3：为镜像提供 PostgreSQL、运行配置、初始化顺序、网络和数据卷
```

用户在 U1 能理解局部对象，但缺少整体总纲。因此 U2 不从 Dockerfile 指令表开始，而先用“仓库内容如何变成运行进程”反复定位每个对象。

## 与 AI 转型和就业目标的关系

AI 应用后端岗位不仅要求能在个人虚拟环境运行代码，也需要把模型客户端、数据库驱动、Web 进程和运行配置包装成可复现交付物。U2 的就业价值不是背 Docker 命令，而是能解释：

- 构建时哪些内容进入镜像；
- 为什么真实密钥只在运行时提供；
- 镜像与容器、构建与运行分别是什么；
- 容器里真正运行哪个进程、监听哪个地址和端口；
- 为什么本机能运行不等于镜像能运行；
- 如何用存活接口证明应用镜像成立，同时不冒充完整数据库部署已经成立。

## 掌握深度与分工

### 用户必须亲自掌握

- 镜像与容器的区别；
- 构建阶段与运行阶段的区别；
- 构建上下文、镜像文件和运行时输入的边界；
- `WORKDIR`、依赖安装、代码复制、启动命令、监听地址和端口的作用关系；
- 为什么 `.env`、真实 Key、数据库密码和本机虚拟环境不能进入镜像；
- 为什么 U2 只验证应用镜像，不把连接历史数据库写成完整部署成功；
- 面对构建失败、进程退出、端口不可达和 readiness 503 时，能判断故障所在层次。

### 用户能阅读理解即可

- Dockerfile 每条指令的完整语法变体；
- layer cache 的全部失效规则；
- 基础镜像标签和 Debian 包管理细节；
- 非 root 用户创建、文件属主和健康命令的机械写法；
- 镜像历史、容器日志和元数据检查命令的参数细节。

### Agent 负责的机械工程工作

- `.dockerignore` 的重复排除规则；
- 构建上下文和镜像密钥扫描；
- 构建耗时、镜像体积和依赖体积测量；
- 假配置、容器启动/停止和 HTTP 烟雾命令；
- 重复 Dockerfile 变体、格式检查、测试和文档记录。

### 本 Unit 明确不深入

- Docker Compose、数据库容器、容器间网络和数据卷；
- Kubernetes、镜像仓库、云部署和多架构发布；
- 极致多阶段构建或手工裁剪系统动态库；
- 容器内模型推理和 GPU 镜像；
- 生产高可用、负载均衡和扩缩容；
- 完整供应链签名、SBOM 或漏洞平台。

## 当前事实基线（第一轮审计已完成）

- 仓库当前没有 Dockerfile 或 `.dockerignore`；
- 本地通过 `.venv` 和 Uvicorn 运行 FastAPI；
- 正式入口为 `app.main:app`，U1 已接入 lifespan；
- 应用启动需要两个数据库 URL 和 DeepSeek Key，但创建 Engine/Client 时不连接外部服务；
- `/health/live` 不访问 PostgreSQL 或 DeepSeek；
- `/health/ready` 需要真实数据库条件；
- `requirements.txt` 同时包含 FastAPI 正式服务依赖和 Stage2 embedding/评测所需的 PyTorch、Transformers、Sentence Transformers 等重量依赖；
- 项目虚拟环境在 Stage4 启动审计时约 1.1 GB，不能凭感觉决定镜像依赖拆分，应先测量实际构建结果和导入边界。

2026-08-25 只读审计结果：

```text
本机架构：arm64
Docker Client / Server：29.6.2 / 29.6.2
Docker daemon：Linux aarch64，可正常访问
Docker build cache：0 B

仓库目录：1.1 GB
本机 .venv：1.1 GB
app：1.0 MB
tests：1.5 MB
data：1.7 MB
docs：612 KB
排除 .git/.venv 后的仓库文件数：162

本机重量包目录：
torch：529 MB
transformers：105 MB
scipy：98 MB
sklearn：47 MB
numpy：34 MB
sentence_transformers：4.1 MB
```

仓库当前没有 Dockerfile、`.dockerignore` 或 Compose 文件。`app.main` 的隔离导入结果为：

```text
torch=False
transformers=False
sentence_transformers=False
scipy=False
sklearn=False
numpy=False
sqlglot=True
pgvector=True
```

这证明正式 API 导入链当前不加载 Stage2 embedding/离线评测的主要重量栈，但还不能仅凭本机包目录大小断言 Linux 镜像的最终体积。U2 仍按“先建立当前完整依赖镜像基线，再依据真实构建层和体积决定是否拆分”的顺序推进。

第一轮审计形成两个直接结论：

1. `.dockerignore` 是 P0 边界；否则 1.1 GB 本机虚拟环境会进入构建上下文，混淆本机开发环境与镜像交付物；
2. 依赖拆分具有明确怀疑对象，但必须保留测量证据和能力边界，不能直接删包或让正式镜像的能力说明失真。

## 第一版镜像合同（已确认）

用户已于 2026-08-25 确认以下目标：

1. 使用明确的 Python 3.12 基础镜像；
2. 固定容器工作目录；
3. 先安装依赖，再复制应用运行所需文件；
4. 镜像中不包含 `.env`、`.venv`、`.git`、缓存、真实密钥或本机临时文件；
5. 容器使用非 root 用户运行正式 API；
6. Uvicorn 不使用开发期 `--reload`，监听 `0.0.0.0:8000`；
7. 配置只在 `docker run` 时提供，不通过 `ARG`、`ENV` 或 `COPY` 烧进镜像层；
8. U2 使用结构合法的假配置启动容器，验证 `/health/live = 200/alive`；没有 U3 数据库时，`/health/ready = 503/not_ready` 是预期结果，不算镜像失败；
9. 不调用 DeepSeek，不连接或复用历史 `yitai-postgres` 来宣称完整部署成功；
10. 记录构建结果、镜像体积、运行用户、启动命令和代表性失败输出，再决定是否拆分正式 API 运行依赖。

## 镜像、容器、构建与运行的完整关系（已确认后进入实践）

### 1. Dockerfile 不是容器启动脚本

Dockerfile 主要描述“如何构建镜像”。Docker 按指令产生一层层不可变镜像内容；以后每次 `docker run` 都从同一个镜像模板创建新的容器实例。

```text
仓库中的构建输入
├── Dockerfile
├── requirements.txt
└── app/
        |
        | docker build
        v
应用镜像
├── Python 基础环境
├── 已安装依赖
├── app 代码
├── 非 root 运行用户
└── 默认启动命令
        |
        | docker run + 运行配置 + 端口映射
        v
容器实例
└── python -m uvicorn app.main:app
    └── FastAPI 进程进入 U1 lifespan
```

Dockerfile 中大多数指令在 `docker build` 时执行；`CMD` 只保存容器启动时的默认命令，不会在构建镜像时启动 Uvicorn。

### 2. 构建上下文与 `.dockerignore`

命令末尾的点：

```text
docker build ... .
                 ^
                 当前目录作为构建上下文
```

构建上下文是 Docker 允许 Dockerfile 读取的文件集合，不等于最终镜像一定包含全部文件。`.dockerignore` 先把 `.venv`、`.env`、`.git`、缓存和本机临时文件排除；Dockerfile 的 `COPY` 再从剩余上下文中选择真正进入镜像的文件。

本项目若没有 `.dockerignore`，1.1 GB 的本机 `.venv` 会被发送给构建器。即使 Dockerfile 没有复制它，也会浪费构建传输；如果机械使用 `COPY . .`，还可能把本机环境和密钥一起写入镜像层。

### 3. Dockerfile 每类指令在总图中的位置

| 指令 | 所属阶段 | 在本项目中的职责 | 不能误解成 |
|---|---|---|---|
| `FROM` | 构建 | 选择带 Python 3.12 的基础镜像 | 启动一个长期运行的容器 |
| `ENV` | 构建镜像元数据，运行时生效 | 只保存稳定且不敏感的 Python 行为，例如无缓冲日志 | 保存数据库密码或 DeepSeek Key |
| `WORKDIR` | 构建并影响运行默认目录 | 固定后续 `COPY`、`RUN` 和 Uvicorn 的工作目录 | Mac 仓库的真实路径 |
| `COPY requirements.txt ...` | 构建 | 先复制依赖清单，为依赖层缓存提供边界 | 安装依赖 |
| `RUN pip install ...` | 构建 | 在镜像文件系统中安装依赖 | 容器每次启动都重新安装 |
| `RUN addgroup/adduser ...` | 构建 | 创建容器内低权限运行身份 | 创建业务登录用户或数据库角色 |
| `COPY app ...` | 构建 | 把正式应用代码复制进镜像 | 自动复制 `.env`、测试和本机 `.venv` |
| `USER` | 构建镜像元数据，运行时生效 | 指定 Uvicorn 默认以非 root 用户运行 | Docker daemon 本身变成 rootless |
| `EXPOSE 8000` | 镜像元数据 | 声明应用预期监听容器内 8000 端口 | 自动把端口开放到 Mac |
| `CMD` | 容器运行 | 保存 Uvicorn 默认启动命令 | 在 `docker build` 时运行服务 |

本 Unit 不展开 `ENTRYPOINT`、多阶段构建和复杂 Shell 启动脚本。当前单进程 FastAPI 使用一个 exec-form `CMD` 足够；数组形式可以让 Uvicorn 直接接收终止信号，避免额外 Shell 层。

### 4. 容器内端口与 Mac 端口

Uvicorn 必须监听：

```text
0.0.0.0:8000
```

`0.0.0.0` 表示监听容器自己的所有网络接口；如果只监听容器内的 `127.0.0.1`，Mac 通过端口映射也无法访问。

Dockerfile 的 `EXPOSE 8000` 只是声明。真正运行时仍需要：

```text
docker run -p 8000:8000 ...
              ^    ^
              |    └── 容器内端口
              └─────── Mac 端口
```

U3 才会进入容器间网络和 Compose 服务名；U2 只验证 Mac 到单个应用容器的端口映射。

### 5. 构建时输入与运行时输入

第一版严格区分：

```text
构建时进入镜像
├── Python 基础环境
├── requirements.txt 对应依赖
├── app/ 正式代码
└── 不敏感的默认启动元数据

运行时提供给容器
├── DATABASE_URL
├── ANALYTICS_READER_DATABASE_URL
├── DEEPSEEK_API_KEY
├── 可覆盖的 DEEPSEEK_BASE_URL / MODEL
└── 端口映射
```

密钥不能通过 Dockerfile `ARG`、`ENV` 或 `COPY .env` 提供，因为构建参数、镜像历史和镜像层都可能留下痕迹。U2 验证只使用明确假值；真实 `.env` 不进入构建上下文。

### 6. U1 如何在容器中继续生效

容器启动 Uvicorn 后，仍然执行 U1 的同一条链：

```text
docker run 提供环境变量
-> Uvicorn 导入 app.main:app
-> FastAPI 进入 lifespan
-> AppSettings 读取容器进程环境
-> 创建惰性 Engine、sessionmaker 和 DeepSeek Client
-> /health/live 可响应
```

U2 不提供 PostgreSQL，因此第一版预期：

```text
/health/live  -> 200 alive
/health/ready -> 503 not_ready
```

这不是“容器部署失败”，而是精确证明应用镜像和进程已经成立、数据库运行条件尚未由 U3 提供。

## 第一版 Dockerfile 实践边界

用户负责完成代表性第一版，至少表达以下意图：

1. 以 `python:3.12-slim` 为基础；
2. 设置不生成 `.pyc`、日志不缓冲的普通 Python 环境配置；
3. 固定 `/app` 工作目录；
4. 先复制并安装 `requirements.txt`；
5. 创建非 root 的应用用户；
6. 只复制 `app/` 正式应用目录，并让应用用户可以读取；
7. 切换到非 root 用户；
8. 声明容器内 8000 端口；
9. 用 exec-form `CMD` 启动 `python -m uvicorn app.main:app --host 0.0.0.0 --port 8000`。

本轮用户只写 Dockerfile，不立即执行构建。Agent 审查对象关系后再补 `.dockerignore`，避免第一次构建把 1.1 GB `.venv` 发送给 Docker。

本轮不加入 `HEALTHCHECK`，U2 从 Mac 主动请求健康接口；U3 再根据 Compose 依赖关系决定容器健康命令放在哪里。

### Dockerfile 用户第一版与首次解析反馈

用户已从零开始亲手完成四段 Dockerfile，并为每条指令补充中文意图。前三段静态关系正确：基础环境、依赖安装、`app_group`/`app_user`、代码目标 `/app/app/` 和 `USER app_user` 前后一致。

第四段首次按 Agent 的错误指导，把 exec-form `CMD` JSON 数组直接拆成多行且没有 Dockerfile 续行符。Agent 使用空构建上下文执行只解析不构建的检查，得到真实错误：

```text
dockerfile parse error on line 47:
unknown instruction: "python",
```

错误原因是 Dockerfile 默认以换行结束一条指令；`CMD [` 后的下一行被当作新的 Dockerfile 指令，而不是自动延续的 JSON。该错误源自 Agent 错误说明，不记为用户理解或实现失败。第一版采用最简单且明确的单行 exec-form：

```dockerfile
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

用户修正后，Agent 再次使用空构建上下文执行真实 Dockerfile 解析检查：

```text
Check complete, no warnings found.
```

exec-form 数组不是“一整条命令字符串”，而是操作系统进程参数数组：

```text
argv[0] = python          -> 要执行的程序
argv[1] = -m
argv[2] = uvicorn
argv[3] = app.main:app
argv[4] = --host
argv[5] = 0.0.0.0
argv[6] = --port
argv[7] = 8000
```

如果写成 `CMD ["python -m uvicorn ..."]`，Docker 不会自动按空格拆分，而会尝试寻找一个完整名称为 `python -m uvicorn ...` 的可执行文件。一个元素只有在它本身就是可执行程序或脚本路径时才成立，例如 `CMD ["/app/start.sh"]`。

另一种 shell-form `CMD python -m uvicorn ...` 会隐式通过 `/bin/sh -c` 解析整段字符串。当前服务不需要变量展开、管道或命令串联，因此使用多元素 exec-form，让 Python/Uvicorn 直接成为容器主进程并直接接收停止信号，U1 lifespan 才能清晰执行 shutdown 清理。

### `.dockerignore` 第一版（Agent 机械实现）

Dockerfile 真实解析通过后，Agent 按已确认分工创建 `.dockerignore`，排除：

- `.git`、`.venv`、真实 `.env*`；
- Python、pytest、类型检查和覆盖率缓存；
- IDE 与 macOS 临时文件；
- U2 正式应用镜像不使用的 `tests/`、`docs/`、`data/`、README 和 Agent 指令。

Dockerfile 仍只显式复制 `requirements.txt` 和 `app/`。`.dockerignore` 是构建上下文第一道边界，`COPY` 是进入镜像内容的第二道边界；两者不能互相替代。

## 完整依赖基线与拆分决策（已确认）

当前 `requirements.txt` 同时服务正式 API 和 Stage2 实验/离线评测。U2 没有为了镜像数字好看直接删包，而是先执行真实基线构建：

```text
完整 requirements.txt 进入 pip 解析
-> 测得构建上下文 406.81 KB，证明 .dockerignore 生效
-> pytest、Sentence Transformers、PyTorch、CUDA/NVIDIA 等进入下载计划
-> 构建超过 4 分钟，下载到 34 MB scipy 时仍远未完成
-> 主动终止无效下载，退出码 130，不记为 Dockerfile 错误
-> 审计 app.main 实际递归导入链
-> 用户确认拆分正式 API runtime 依赖
```

基线日志证明单一清单会把以下不同用途混入在线镜像：

- `pytest` 等测试工具；
- Sentence Transformers、PyTorch、Transformers、NumPy、SciPy、scikit-learn 等本地 embedding/离线评测栈；
- PyTorch 在 Linux aarch64 环境解析出的 CUDA、cuDNN 和多组 NVIDIA 运行包；
- FastAPI、OpenAI、SQLAlchemy、psycopg、sqlglot 等在线 API 真正需要的依赖。

用户于 2026-08-25 确认以下边界：

```text
requirements.txt
└── 本地开发、全量测试、Stage2 embedding 与离线评测

requirements-runtime.txt
└── 当前 app.main:app 正式 FastAPI 镜像
```

`requirements-runtime.txt` 同时保留项目直接使用的运行依赖和它们在当前 Python 3.12 环境中的精确传递版本。`pgvector` 必须保留：导入 `app.models.lead_record` 前，Python 会先执行 `app/models/__init__.py`，后者间接导入 `KnowledgeChunk` 和 `pgvector`。真实隔离导入结果为 `pgvector_loaded=True`、`numpy_loaded=False`，因此不能只看 `app/main.py` 的直接 import，也无需为此带入 NumPy。

该拆分不删除 RAG 能力；它明确规定当前应用镜像只承载正式 API，离线 embedding/评测继续使用完整开发依赖。后续若把本地向量模型接入在线接口，应重新扩展并验证 runtime 清单。

### 怎样沿运行入口和导入链判断依赖归属

判断不能从“仓库里有哪些 Python 文件”开始，而要从容器真实启动入口开始：

```text
Docker CMD
-> python -m uvicorn app.main:app
-> Uvicorn 导入 app.main 模块
-> Python 执行 app/main.py 的模块顶层语句
-> 继续导入其引用的 app.* 内部模块
-> 每个内部模块再执行自己的顶层 import
-> 直到形成当前在线应用的递归导入链
```

沿链遇到的对象分为三类：

1. `datetime`、`pathlib` 等标准库：基础 Python 已提供，不写进 pip 依赖；
2. `app.*` 等项目内部模块：继续顺着它们的 import 往下检查；
3. `fastapi`、`openai`、`sqlalchemy` 等第三方包：记为项目在线运行直接依赖。

第三方包自己的依赖称为传递依赖。例如项目代码使用 FastAPI，FastAPI 又依赖 Starlette 和 Pydantic。项目不需要手工阅读所有第三方源码来继续画树，应交给包元数据和 pip 解析，再通过精确版本清单保持可复现：

```text
项目导入 FastAPI                  -> 项目直接运行依赖
FastAPI 依赖 Starlette / Pydantic -> 第三方传递依赖
```

本项目有三条代表性证据链：

```text
app.main
└── fastapi                                      -> 保留 fastapi

app.main
└── app.api.analytics_question_answering
    └── app.services.analytics_question_answering_service
        └── app.services.analytics_sql_validation_service
            └── sqlglot                          -> 保留 sqlglot

app.main
└── app.models.lead_record
    └── Python 先执行 app.models.__init__
        └── app.models.knowledge_chunk
            └── pgvector.sqlalchemy              -> 保留 pgvector
```

第三条容易漏掉：导入 `app.models.lead_record` 这样的包内子模块时，Python 会先执行该包的 `app/models/__init__.py`。因此不能只看 `lead_record.py` 本身有没有 `pgvector`。

反例是 `app/rag_retrieval_evaluation_probe.py`。它直接导入 `sentence_transformers`，但当前 `app.main` 及其递归在线导入链没有导入这个 probe，正式 HTTP 接口也不调用它，所以 Sentence Transformers 属于离线评测环境而不是当前在线镜像。

静态导入链只能形成候选清单，不能代替验证，原因包括：

- 某些 import 可能写在函数内部，只有调用对应接口或分支才执行；
- Python 包的 `__init__.py` 可能产生间接导入；
- 第三方包还存在源码中看不到的传递依赖；
- 环境标记可能让同一依赖在 macOS 和 Linux 上解析不同结果。

因此裁剪闭环必须是：

```text
从 app.main:app 画静态递归导入链
-> 得到直接运行依赖候选
-> 用包元数据得到传递依赖并固定版本
-> 在干净 Linux 镜像中重新安装
-> import app.main
-> 启动 Uvicorn 和 lifespan
-> 调用健康接口及代表性业务路径
-> 根据真实 ModuleNotFoundError 或接口失败补漏
```

如果遗漏顶层导入依赖，应用通常会在导入或启动时以 `ModuleNotFoundError` 失败；如果遗漏函数内部的延迟依赖，应用可能正常启动，但调用特定接口时才失败。这就是为什么“镜像能 build”不等于“应用依赖完整”，“live 返回 200”也不能代替代表性业务接口验证。

用户完成三项判断复查：

1. 能判断只被离线 probe 使用的包通常不进入 API 镜像，并主动注意 `__init__.py` 可能引入隐式导入；进一步校准为：只有入口实际导入到对应包时，该包的 `__init__.py` 才执行，若它继续导入 probe，probe 才进入在线链；
2. 能判断 `main.py -> 内部模块 -> sqlglot` 仍属于在线运行依赖；
3. 能判断函数内部延迟 import 遗漏后，应用可能正常启动而真实请求失败；进一步校准为缺包通常触发 `ModuleNotFoundError`，包存在但导入名称不存在更可能触发 `ImportError`。

结论：用户已理解如何从运行入口递归追踪项目模块、识别第三方直接依赖，并知道静态判断必须由干净镜像和代表性接口验证兜底；不要求手工展开全部第三方传递依赖树。

### Runtime 候选镜像首次构建现场

用户亲手将 Dockerfile 的依赖复制与安装切换为 `requirements-runtime.txt`，Agent 检查两行及中文注释一致，并机械补齐文件末尾换行。`git diff --check` 通过。

随后 Agent 侧候选镜像尚未进入项目依赖安装，Docker 在解析/拉取 `python:3.12-slim` 时连续三次收到 Docker Hub `EOF`：

```text
failed to fetch anonymous token ... auth.docker.io ... EOF
failed to do request ... registry-1.docker.io ... EOF
```

上一轮完整依赖基线取消后，BuildKit 保留了部分层缓存，但没有形成可直接使用的本地 `python:3.12-slim` 镜像标签。因此当时不能完全离线继续。该现场归类为外部镜像仓库网络失败，不是 Dockerfile 解析失败、runtime 依赖漏包或应用启动失败。

Agent 最初只报告外部阻塞，没有及时把代表性操作交还用户，用户指出后由用户亲自执行。用户在 Clash Verge“规则”模式下同样先得到一次 Docker Hub token `EOF`，切换为“全局”模式后成功拉取相同镜像摘要：

```text
python:3.12-slim
sha256:7a8b475003c4fe15a2cd4e55e5cfc2f3560bdc9333d624f24cdd6d4340fd7a17
```

用户随后亲自执行 runtime build，结果：

- `COPY requirements-runtime.txt` 命中正确清单；
- pip 安装步骤约 181 秒；
- 未出现 PyTorch、Transformers、Sentence Transformers、CUDA 或 NVIDIA；
- 镜像成功命名为 `yitai-leadcare-ai:s4-u2-runtime`；
- Linux aarch64 上 SQLAlchemy 额外解析出 `greenlet>=1` 并安装 `greenlet-3.5.5`。

本机 macOS ARM 环境没有安装 `greenlet`，说明平台条件会让同一依赖在 macOS 和 Linux 上产生不同传递闭包。用户理解并接受以目标 Linux 构建结果为准，授权 Agent 在传递依赖区补充 `greenlet==3.5.5` 并负责重建。加固重建结果：

```text
greenlet==3.5.5 明确读取、下载并安装
pip 安装步骤：154.7 秒
镜像导出：成功
最终镜像 ID：sha256:46ef32ab8b010b3e4d92fa634129d0298a62c4d108e97ba00d5ae6d00c57336b
Docker inspect size：69,237,834 bytes
架构/系统：linux/arm64
默认用户：app_user
工作目录：/app
端口：8000/tcp
CMD：python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

构建阶段 pip 以 root 安装依赖并出现 root warning 是当前 Dockerfile 顺序的预期行为；镜像随后通过 `USER app_user` 固定运行身份。真实镜像内静态烟雾为：

```text
uid=999 gid=999
greenlet=3.5.5
app_import=ok
.env=False
.git=False
.venv=False
tests=False
docs=False
data=False
pip check：No broken requirements found
```

`pip check` 诊断时提示 `/home/app_user/.cache/pip` 不可写，是 `--no-create-home` 用户运行 pip 诊断产生的缓存警告；正式 Uvicorn 不依赖该目录，不改变运行合同。

### 容器运行、健康与退出验证

Agent 使用结构合法的明确假值启动带 `--rm` 的专用容器，映射 `18000:8000`。数据库 URL 指向容器本机不可达端口 1，并配置 1 秒连接超时；未连接历史数据库、未调用 DeepSeek。第一次 Shell 命令遗漏 URL 引号，zsh 把 `?` 解释为通配符并在调用 Docker 前失败；Agent 修正引号后成功启动，不记为容器或应用错误。

运行结果：

```text
Uvicorn server process：容器 PID 1
实际命令：python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
实际用户/组：999/999

GET /health/live
-> 200 {"status":"alive"}

GET /health/ready
-> 503
-> {"status":"not_ready","components":{"primary_database":"not_ready","analytics_reader":"not_ready"}}
```

容器在数据库未就绪时保持运行，证明“存活”和“就绪”语义没有被容器化破坏。为验证请求期依赖，另调用不访问数据库和模型的代表性接口：

```text
POST /lead-text/stats
-> 200
-> Pydantic 请求解析、本地文本统计和响应模型正常
```

停止容器时，exec-form CMD 让 Uvicorn 直接接收终止信号，日志依次出现：

```text
Shutting down
Waiting for application shutdown
Application shutdown complete
Finished server process [1]
```

这证明 U2 容器进程与 U1 lifespan shutdown 已接通。两次专用临时容器均通过 `--rm` 自动删除，验证后无残留；未触碰历史 PostgreSQL 容器或数据卷。

### 项目回归

U2 未修改业务 Python 代码，但在工程验证完成后仍执行全量回归：

```text
615 passed, 38 skipped, 1 warning in 8.18s
```

结果与 U1 基线一致。唯一警告仍为既有 FastAPI TestClient 使用 httpx 的弃用提示，不是 U2 引入的回归。

## 第一版验收标准（已确认）

- 用户能解释镜像、容器、构建、运行、端口和配置的完整关系；
- Dockerfile 与 `.dockerignore` 不包含真实密钥和本机环境；
- 镜像可重复构建；
- 容器由非 root 用户运行 Uvicorn；
- 假配置下容器能启动，`/health/live` 返回 200；
- 没有数据库时 `/health/ready` 返回安全 503，且容器进程仍存活；
- 镜像内不存在 `.env`、`.git` 和本机 `.venv`；
- 构建耗时、镜像体积和依赖策略有真实记录；
- 不把 U2 描述成 PostgreSQL + API 的完整部署；
- 用户亲自完成代表性 Dockerfile 第一版、一次构建/运行和最终验收；
- 文档、测试和 Git 收束后才进入 U3。

## 当前学习记录

- 日期：2026-08-25；
- 投入时长：约 1 小时；
- 能量：5/10；
- 用户 Docker 基线：从未亲手写过 Dockerfile，不能直接要求用户独立拼装完整文件；
- 当前状态：用户已亲手完成四段 Dockerfile、修正 exec-form `CMD`、切换 runtime 清单，并亲自完成首次成功构建；Agent 已补 `.dockerignore`、精确依赖、Linux 平台 `greenlet` 固定和最终重建。镜像内导入/身份/内容/pip 检查、live 200、ready 503、无外部依赖业务接口 200、优雅退出和全量 `615 passed, 38 skipped, 1 warning` 均已通过；用户已正式验收 U2；
- 用户个人感受：基本同 U1；局部内容与判断能够跟随并通过真实验证，但因为此前对 Docker 陌生，Unit 完成后对整体仍缺少熟悉感；
- 当前仍不稳定：镜像、容器、运行配置、PID 1、端口和健康/退出虽然已经逐项理解并实测，尚未形成可快速提取的整体部署心智模型；
- 后续复查：不以重做 U2 阻塞推进；U3 将应用镜像接入 PostgreSQL、网络、初始化和数据卷时，重新从“仓库 -> 镜像 -> 容器 -> 进程 -> 依赖 -> 健康 -> 请求 -> 退出”总图定位；Stage4 总复习/U8 再进行面试化提取；
- 从 U1 继承的教学约束：用户对局部内容可理解，但整体运行合同不稳定；U2 每个概念必须回到“代码/配置如何变成进程”总图定位；
- 节奏调整：始终展示“基础环境 -> 安装依赖 -> 低权限身份与代码 -> 运行入口”四段总图，但每轮只让用户亲手写一段，Agent 检查并解释后再进入下一段；
- 下一步：S4-U3 尚未启动；启动前先确认 Compose、数据库初始化、容器网络和数据卷的学习边界。
