# Who Sponsors? 一周分工计划书

> 时间：Day 1 = 12/5（周六）… Day 7 = 12/11（周五）提交。如果实际截止日不同，整体平移即可。
> 原则：**先打通一条最小的端到端链路，再加数据量和功能。** 第 5 天晚上必须能从原始数据一路跑到 App 上看到结果。

---

## 1. 分工（每人负责一个 pipeline stage，最后也各自讲这一段）

| 成员 | GitHub | Stage | 负责的东西 | 交付物 |
|---|---|---|---|---|
| **Hao Kang** | `haokang-uchicago` | ① 采集 & 流处理 + 项目统筹 | GCP 项目/GCS bucket；DOL/USCIS/OFLC 文件下载并转 parquet 进 GCS；跑 `check_coverage.py` 定出要轮询的公司名单；Greenhouse/Lever 每 15 分钟轮询器；Spark Structured Streaming 生成 OPENED/CLOSED/CHANGED 事件；管 repo、合并 PR、每日站会 | `ingestion/`、`databricks/streaming_*`、`ref/target_employers.csv` |
| **Xinyao Huang** | `xh8866-art` | ② 业务库 & 批处理 | Cloud SQL (MySQL) 建库建表；Databricks PySpark 批处理清洗 LCA/USCIS/工资数据（年薪统一、wage level、SOC、地点标准化）；**雇主名匹配 crosswalk**（项目最难的部分）；写入 Cloud SQL | `databricks/batch_*`、`sql/cloudsql/`、`ref/employer_crosswalk.csv` |
| **Junyisun Cai** | `Joey-Suncai` | ③ 数仓 & 数据质量 | Snowflake 建库、STAGING→MART 星型模型（3 张事实表 + 5 张维度表）；从 GCS/Databricks 装载；数据质量检查（空值、重复、行数、和 DOL Selected Statistics 对账）；三个对外 serving view | `snowflake/`、`MART.V_*` 视图、DQ 报告 |
| **Tingting Wang** | `TeresaWww` | ④ 分析 & 展示 | Streamlit App（雇主查询、在招职位 + 历史担保记录、工资档位/抽签权重计算）；MCP server（给 Claude 用的 3–4 个 tool）；数据洞察图表；**最终 slides 和报告的主笔与汇总** | `app/`、`mcp_server/`、slides、报告 |

> GitHub 用户名和人的对应是按名字推断的，如有不对请直接改这张表。
> 统筹不等于多干活：Hao 的采集部分在 Day 3 之后会变轻，届时帮最落后的那一段。

### 为什么这样分
- 每一段之间只通过 [`data_contracts.md`](data_contracts.md) 里约定的**表结构/文件路径**交接。下游不用等上游：**Day 1–3 先用假数据/样例数据开发**，Day 4 换成真数据。
- 雇主名匹配最难、最容易拖，单独交给批处理那一段，并且 Day 2 就开始。

---

## 2. MVP vs 加分项（时间不够先砍加分项）

| | MVP（必须做完） | 加分项（有时间再做） |
|---|---|---|
| DOL LCA | FY2024–FY2026 Q3 | 扩到 proposal 写的 FY2020–FY2026（7 年） |
| USCIS | FY2024–FY2026 | 更早年份 |
| 轮询公司 | coverage check 选出的 Top 50–100 家（Greenhouse + Lever） | 更多公司、手动补 slug |
| 雇主匹配 | normalize 自动匹配 + 前 100 家人工核对 | fuzzy matching |
| 流处理 | Structured Streaming（`trigger(availableNow=True)` 定时跑也算） | 连续 trigger |
| App | 3 个页面：雇主画像 / 在招职位 + 担保历史 / 数据质量 | 抽签权重计算器、地图 |
| MCP | 3 个 tool：查雇主、查在招职位、查某职位某城市的担保情况 | 更多 tool |

---

## 3. 每日安排

### Day 1（12/5 周六）启动 & 定接口　🎯 今晚结束前：账号全通、接口冻结
| 谁 | 做什么 |
|---|---|
| 全员 | 30 分钟启动会：过一遍本计划和 `data_contracts.md`，有异议当场改；接受 GitHub 邀请；clone repo，装 `requirements.txt` |
| Hao | 建 GCP 项目 + bucket，给三人加权限；开始下载 DOL LCA FY2024–26（文件大，先下） |
| Xinyao | 开 Cloud SQL 实例；Databricks workspace 确认能读 GCS |
| Junyisun | 开 Snowflake 账号/仓库，建 `WHO_SPONSORS` 库和 `STAGING`/`MART` schema，把连接信息发群里（私聊，不进 git） |
| Tingting | Streamlit 骨架（3 个空页面）+ 用假数据画出页面布局；想好要讲的 3 个核心问题 |

### Day 2（12/6 周日）原始数据落地　🎯 M1：所有原始数据在 GCS 上
| 谁 | 做什么 |
|---|---|
| Hao | 三类历史文件全部上 GCS `raw/`，转 parquet 到 `bronze/`；跑 `check_coverage.py` 产出 `ref/target_employers.csv` |
| Xinyao | Cloud SQL DDL；从 bronze 读一小份样例数据开始写清洗逻辑；**开始雇主名 crosswalk** |
| Junyisun | 星型模型 DDL（全部表 + 3 个 view 的空壳）；造一份小样例数据装进去，让 Tingting 能连 |
| Tingting | App 连上 Junyisun 的样例 view；MCP server 骨架跑通一个 hello-world tool |

### Day 3（12/7 周一）各段跑通　
| 谁 | 做什么 |
|---|---|
| Hao | 轮询器每 15 分钟写 `raw/jobs/`（Cloud Scheduler / Databricks Job / 一台 VM 的 cron 任选其一）；开始写 Structured Streaming 事件逻辑 |
| Xinyao | 批处理清洗完整跑完 FY2024–26；crosswalk v1，前 100 家人工核对 |
| Junyisun | 从 GCS/Databricks 装载 STAGING；写 DQ 检查 SQL（行数、空值、主键重复、年份分布） |
| Tingting | 三个页面按 view 结构写完查询逻辑；MCP 三个 tool 接到样例 view |

### Day 4（12/8 周二）换成真数据　🎯 M2：每一段都在真数据上独立跑通
| 谁 | 做什么 |
|---|---|
| Hao | Streaming 产出 `job_posting_event`，写到 Snowflake / Cloud SQL `job_posting` |
| Xinyao | 清洗结果 + crosswalk 写入 Cloud SQL；把清洗后的数据交给 Junyisun（parquet 在 GCS） |
| Junyisun | MART 星型模型全量装载；三个 serving view 出真数；对账 DOL Selected Statistics |
| Tingting | 切到真 view，发现数据问题第一时间在群里 @对应负责人 |

### Day 5（12/9 周三）端到端集成日　🎯 M3：完整 demo 能跑
| 谁 | 做什么 |
|---|---|
| 全员 | 下午集中联调：挑 3 家公司（例如 Stripe、Databricks、一家大咨询公司），从 raw 一路追到 App，每一步数字对得上 |
| Hao | 写一键运行说明（README runbook），整理 Databricks job 调度 |
| Xinyao / Junyisun | 修联调中发现的匹配和数据质量问题 |
| Tingting | MCP 接 Claude Desktop 实测；开始搭 slides 框架 |

### Day 6（12/10 周四）分析 & 文档
| 谁 | 做什么 |
|---|---|
| 每人 | 写自己那段的 slides（2–3 页：做了什么、难点、怎么解决、数据量）和报告对应章节 |
| Junyisun | DQ 结果整理成一页（对账表 + 发现的问题） |
| Tingting | 3 个核心洞察图表（例如：Top 担保雇主的 wage level 分布、在招职位中有担保历史的比例、各城市对比）；汇总报告 |
| Hao | code review、清理 repo、确认所有 secret 没进 git |

### Day 7（12/11 周五）彩排 & 提交
| 谁 | 做什么 |
|---|---|
| 全员 | 上午完整彩排一次并计时；录一段 demo 视频作为现场演示失败时的备份 |
| 全员 | 12:00 代码冻结 → 打 tag `v1.0` → 提交 |

---

## 4. 协作规则
- **每日站会** 15 分钟（建议每晚 10 点，线上）：昨天做完什么 / 今天做什么 / 卡在哪。
- **分支**：`<名字>/<任务>`，例如 `xinyao/crosswalk`；PR 合进 `main`，至少一人 review（Hao 兜底）。
- **数据和密钥绝不进 git**：数据在 GCS，密钥放 `.env`（模板见 `.env.example`）。
- **改接口先说**：改 `data_contracts.md` 里的任何东西，先在群里说，再在同一个 PR 里改文件。
- **卡住超过 2 小时就喊**，不要自己闷着。

## 5. 主要风险 & 预案
| 风险 | 预案 |
|---|---|
| LCA Excel 太大、读得慢 | Hao 只读一次，转 parquet 放 GCS，其他人都读 parquet |
| 雇主名匹配做不准 | MVP 只保证前 100 家人工核对正确，其余标 `match_method` 如实说明 |
| 很多大雇主不用 Greenhouse/Lever | Day 2 跑 coverage check 拿到真实覆盖率，在报告里如实写成发现，而不是缺陷 |
| 云服务额度 / 权限问题 | Day 1 当天把所有账号打通；每个服务都留一份本地小样例能跑 demo |
| Databricks 免费版不支持长时间流任务 | 用 `trigger(availableNow=True)` + 定时 job，每 15 分钟一个 micro-batch，仍是 Structured Streaming |
| 有人临时有事 | 每段都有人能接手：Hao↔Xinyao（Spark），Junyisun↔Tingting（SQL/展示） |
