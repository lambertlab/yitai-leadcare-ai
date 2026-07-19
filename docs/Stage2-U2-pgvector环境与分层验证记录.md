# Stage2-U2 pgvector 环境与分层验证记录

验证日期：2026-07-17
学习范围：让现有 PostgreSQL 具备向量能力，并验证 Python 可以使用该能力
本 Unit 边界：不创建 RAG 知识表，不选择 embedding 模型，不实现知识入库和检索

关联文档：

- [Stage2-U1 RAG 架构决策](Stage2-U1-RAG架构决策.md)
- [Stage2-U1 RAG 核心概念复习](Stage2-U1-RAG核心概念复习.md)

## 这次解决了什么问题

乙太项目原来使用的是普通 PostgreSQL 16。它认识文本、整数等常规类型，但不认识 `vector` 类型，也没有向量距离操作符和向量索引能力。

本次工作的目标可以用一句大白话概括：

> 保留原来的 PostgreSQL 数据，给数据库服务端加上 pgvector 这个“向量 buff”，再让项目的 Python 环境也具备连接和使用这个 buff 的能力。

完成后，我只证明了环境已经准备好。项目还没有 RAG 知识表、文档向量或查询接口。

## 最容易混淆的三个层次

### 1. PostgreSQL 服务端扩展文件

运行 PostgreSQL 的环境必须先包含 pgvector 的服务端文件。普通 `postgres:16` 镜像没有这些文件，因此数据库即使正常运行，也不会凭空认识向量。

这一步相当于把 pgvector 能力安装到了 PostgreSQL 所在的运行环境中。

### 2. 数据库中的 `CREATE EXTENSION vector`

服务端已经包含扩展文件，只代表“这个能力可用”。具体哪个数据库要使用向量能力，还需要在那个数据库中执行：

```sql
CREATE EXTENSION vector;
```

本次执行前，`yitai_leadcare` 可以看到 pgvector 0.8.5，但已安装版本为空；执行后，数据库中的已安装版本变为 0.8.5。

这说明：

```text
镜像含扩展文件 = PostgreSQL 环境有这个能力
CREATE EXTENSION = 在指定数据库中启用这个能力
```

### 3. Python 的 `pgvector` package

项目 `.venv` 中安装的 `pgvector==0.5.0` 是 Python 包。它帮助 psycopg 和 SQLAlchemy 在 Python 与 PostgreSQL 之间传递向量值、声明向量类型。

它不会给 PostgreSQL 服务端安装扩展，也不会代替 `CREATE EXTENSION vector`。

```text
server extension 给 PostgreSQL 加 buff
CREATE EXTENSION 在指定数据库启动 buff
Python package 给 Python 加使用这个 buff 的能力
```

服务端扩展是 0.8.5、Python 包是 0.5.0，并不矛盾。它们是两个独立发布、职责不同的软件组件，不能只看版本号大小判断是否安装错误。

## 迁移前的数据保护

本次没有把现有数据卷当成备份。数据卷解决的是“更换容器后继续挂载同一份数据”，而备份解决的是“原数据本身损坏或迁移失败后仍有另一份副本”。

迁移前完成了以下确认：

| 检查项 | 结果 |
| --- | --- |
| 原数据库 | `yitai_leadcare` |
| 原 PostgreSQL | 16.14 |
| 原容器镜像 | `postgres:16` |
| 数据卷 | `yitai_pgdata` |
| `lead_records` 记录数 | 1 |
| 逻辑备份 | `/tmp/yitai_leadcare_before_pgvector_20260717.dump` |
| 备份大小 | 3.6 KB |
| SHA-256 | `2d3086235ffb2477535738e52a98d2154bdc7b51f7b642a6636727a47a2d0c85` |

原容器也被保留为已停止的回退载体，没有删除。

## 中途问题：镜像基础系统必须兼容原数据

第一次换用 pgvector 的 PostgreSQL 16 Bookworm 镜像时，数据库虽然能启动，但日志出现 collation version mismatch：原数据由 glibc 2.41 环境创建，新镜像只提供 glibc 2.36。

这不是业务表丢失，也不是 pgvector SQL 问题，而是承载同一数据目录的基础系统版本不匹配。此时如果直接刷新 collation 版本，只会改掉数据库记录的版本标记，并不能自动重建所有依赖排序规则的对象。

因此我没有在这个异常环境中启用 vector，而是先回滚到原容器，确认 1 条原记录仍在，再换用与原环境一致的 Trixie 镜像：

```text
pgvector/pgvector:0.8.5-pg16-trixie
PostgreSQL 16.14
glibc 2.41
Linux arm64
```

这次经历需要记住的不是具体容器命令，而是一个数据迁移原则：

> 同一个 PostgreSQL 数据目录换运行载体时，除了数据库大版本，还要检查基础系统和排序规则兼容性；出现警告时先停下验证，不用“刷新版本”掩盖问题。

## 最终验证结果

### 数据库服务端

| 验证项 | 结果 |
| --- | --- |
| PostgreSQL | 16.14 (Debian 16.14-1.pgdg13+1) |
| pgvector server extension | 0.8.5 |
| 当前数据库 | `yitai_leadcare` |
| `lead_records` 迁移前 / 迁移后 | 1 / 1 |
| collation mismatch | 最终日志未出现 |

SQL 距离探针结果：

```text
cosine_distance([1,0,0], [1,0,0]) = 0
cosine_distance([1,0,0], [0,1,0]) = 1
```

这里的测试向量只是为了证明数据库能够保存并计算向量，不是 embedding，也不代表任何业务语义。

### Python 端

项目虚拟环境新增：

```text
pgvector==0.5.0
```

验证结果：

```text
psycopg 读回向量：Vector([1.0, 2.0, 3.0])
vector_dims 返回：3
SQLAlchemy 读回向量：[1.0, 2.0, 3.0]
SQLAlchemy 计算同向量余弦距离：0.0
pip check：No broken requirements found
```

这证明 Python package 不只是能够 import，而是已经通过 psycopg 和 SQLAlchemy 使用了真实数据库中的 vector 能力。

### 原有项目回归

最终运行原有测试：

```text
18 passed, 2 warnings
```

两个 warning 都不是本次 pgvector 功能失败：一个是现有 Starlette TestClient 的弃用提醒，另一个是 Agent 沙箱不能在仓库中写入 `.pytest_cache`。原有接口和服务测试没有回归失败。

## 当前环境边界

U2 完成后，当前状态是：

```text
PostgreSQL 16 + pgvector server extension
                ^
                | psycopg / SQLAlchemy
                v
项目 .venv + pgvector Python package
```

当前已经具备：

- 在 `yitai_leadcare` 中声明 vector 列的环境能力。
- 使用 SQL 计算向量距离的环境能力。
- 使用 psycopg 和 SQLAlchemy 传递向量的 Python 能力。
- 保留原数据、逻辑备份和原容器回退点。

当前仍不具备：

- embedding 模型和真实文本向量。
- RAG 知识表。
- 文档切片、入库或 top-k 检索。
- 把检索资料交给 DeepSeek 的生成链路。

这些能力应按 S2-U3 至 U6 逐步完成，不能因为数据库已经认识 vector，就把 U2 误认为 RAG 已经实现。

## 本次理解校准

我已经能区分服务端扩展版本和 Python package 版本：0.8.5 描述 PostgreSQL 中的 pgvector 扩展，0.5.0 描述 Python `pgvector` package。两个版本号属于独立发布的组件，不需要相同。

我最初把它概括成“两个组件压根没关系，只要使用同一种语言沟通”。更准确的说法是：

> 两个组件独立发布、职责不同，但并非完全无关；Python package 必须能够按兼容的数据表示和通信方式读写 PostgreSQL 的 vector 类型。

这里也不是指它们使用相同的编程语言，而是指双方对 vector 类型的传递方式能够兼容。

我也已经理解手工距离探针的边界：`[1,0,0]` 与自身距离为 0，只能证明数据库已经具备向量类型和距离计算能力。这组数字不是 embedding 模型根据文本生成的，因此不能证明 embedding 已经实现。

我使用的类比是：

> 手底下有兵，只代表已经具备战斗力量，不代表战斗已经开始。

同理，U2 只是准备好向量基础设施；U3 才会首次让 embedding 模型把中文文本转换为向量，而完整 RAG 还需要后续的切片、入库、查询向量和 top-k 检索。

## 我的复习自检

复习时，我应该能用自己的话回答：

1. 为什么只安装 Python 的 `pgvector` 包，数据库仍然可能不认识 vector？
2. 为什么镜像已有 pgvector 后，还要在 `yitai_leadcare` 中执行 `CREATE EXTENSION vector`？
3. pgvector 服务端 0.8.5 和 Python 包 0.5.0 为什么不是版本冲突？
4. 独立数据卷和逻辑备份分别防范什么问题？
5. 为什么本次距离探针成功，也不能说明 embedding 和 RAG 检索已经完成？
