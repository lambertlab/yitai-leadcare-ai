# Yitai LeadCare AI

乙太医学 C端线索承接与复盘助手。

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
小红书内容触达 -> 用户评论或私信 -> 引导进入企微 -> 收集症状关键词 -> 提示是否需要转专业人员 -> 更新线索记录 -> 阶段复盘
```

## 当前阶段

当前已建立基础项目结构、命令行文本统计脚本、FastAPI 后端服务和 PostgreSQL 线索记录表。

当前不包含：

- RAG 知识库
- Agent 工作流
- 大模型 API 调用
- 自动化线索分析能力
- 任何医疗诊断或专业结论生成能力

## 当前能运行什么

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

当前数据库连接示例见 `.env.example`：

```text
DATABASE_URL=postgresql+psycopg://yitai:yitai_dev@localhost:5432/yitai_leadcare
```

可以用下面命令确认数据库中已有线索数量：

```bash
docker exec yitai-postgres psql -U yitai -d yitai_leadcare -c "select count(*) from lead_records;"
```

当前可以启动 FastAPI 服务：

```bash
python -m uvicorn app.main:app --reload
```

启动后可以访问：

```text
http://127.0.0.1:8000/health
http://127.0.0.1:8000/docs
```

当前已有接口：

```text
GET  /health
POST /lead-text/stats
POST /lead-text/stats/file
POST /lead-records
GET  /lead-records
GET  /lead-records/summary
```

`GET /health` 用于确认服务是否正常，预期返回：

```json
{"status": "ok"}
```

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

当前也可以运行线索样例文本统计脚本，用于读取脱敏样例文本并输出字符数、行数、样例数量、命中关键词、是否建议转专业人员承接和非空行数。

```bash
python -m app.lead_text_stats
python -m app.lead_text_stats data/samples/sample-lead-message.txt
python -m app.lead_text_stats data/samples/empty-lead-message.txt
```

如果命令行脚本传入不存在的文件路径，脚本会输出错误日志并退出，不会直接打印 Python traceback。

## 目录结构

```text
app/main.py                       FastAPI 应用入口和当前 API
app/services/lead_text_service.py 线索文本统计逻辑
app/core/config.py                样例路径和关键词配置
app/core/database.py              数据库连接配置
app/core/logging_config.py        日志配置
app/models/lead_record.py         线索记录数据模型
app/db/init_db.py                 数据库建表初始化脚本
data/samples/                     脱敏样例数据
docs/                             学习决策和业务背景文档
tests/                            测试代码
requirements.txt                  Python 依赖记录
.env.example                      环境变量示例
```

当前接口数量很少，暂不拆分 `app/api/` 目录。后续当接口数量增加，或出现多类业务路由时，再考虑把路由拆到独立模块。

## 后续目标

短期目标是先把 Python 工程、文件处理和基础 API 能力补起来。

后续可逐步探索：

- 从脱敏私信文本中提取来源笔记、症状关键词和当前进展
- 根据既定业务规则提示是否需要转专业人员承接
- 辅助生成合规、克制、可审核的承接话术
- 汇总线索来源、症状词和内容方向，支持阶段复盘
- 将内容框架、合规边界、承接规则沉淀为后续 RAG 知识来源

## 边界说明

本项目只做线索承接、信息整理、话术辅助和复盘支持，不做医疗诊断，不生成治疗结论，不替代医生、专家或乙太内部专业人员的判断。
