# QWork · AI 出海团队的远程办公工作区

从[今日工作](http://127.0.0.1:18780/#home)提交每日清单，交给私人秘书排程。可在虚拟公司安排真人任务，在人才市场招募智能体并进行同题赛马。默认逐项审批。参见[秘书、人才与多人协作指南](COMPANY_GUIDE.md)。

面向 1–7 人团队的本地可运行 MVP，以日常办公为中心，连接研发、增长、运营和 AI 执行。`../Quote` 继续负责多 Agent 编排、持久化执行、人工审批与产物；QWork 负责面向成员的协作界面和业务数据。

## 启动正式工作区

macOS 用户可在根目录双击 [启动 QWork.command](../启动%20QWork.command)，保持终端窗口打开。脚本优先选择 Python 3.11 及以上版本。也可以在根目录运行下面的命令。

```bash
python3 QWork/server.py
```

打开 **http://127.0.0.1:18780**。首次访问设置负责人姓名、邮箱和密码，然后在「团队空间」添加其他成员。密码至少 10 位；工作区最多 7 个账户。初次创建的负责人账号拥有管理权限。

服务端版保留同级的 `QWork` 和 `Quote/engine` 目录。普通办公与单模型只使用 Python 3.9+ 标准库。推荐 Python 3.11+ 以启用三智能体，无需 Docker。所有界面资源随项目提供，无外部字体或脚本依赖。

正式数据保存在 `QWork/.data/workspace.db`，已通过 `.gitignore` 排除。可使用 `--db /absolute/path/workspace.db` 指定位置。持久化目录应放在服务器本地磁盘。

## 体验独立演示环境

```bash
python3 QWork/server.py --port 18781 --db /tmp/qwork-demo.db --demo
```

打开 **http://127.0.0.1:18781**：

- 邮箱：`demo@qwork.local`
- 密码：`Qwork-demo-2026`

演示库会禁用真实模型与 Quote 审批服务，可使用本地模板、手工交接和留言。演示包含 6 位真人、2 名企业智能体、4 项待确认计划、内部研发/增长/运营项目、任务、会议、白板、文档和指标示例。示例资源链接需要替换为真实团队资源。其余演示成员的密码随机生成，不能作为正式账号使用。

`--demo` 仅允许初始化空数据库。后续重启请去掉 `--demo`，保留相同 `--db`，以免误把示例数据导入现有工作区。

## 当前可用功能

### 智能体调度

进入「AI 工作室 → 智能体调度」，选择或新建私有、团队会话。默认本地模拟。切换「真实执行」后，可用既有文本模型按角色派单。服务进程负责排队、等待前序验收、复查权限、执行和持久化。单文件演示不包含后台队列。

[方案、上手流程和实测](AGENT_PLATFORM.md) · [离线查看两种模式的原始结果](../QWork-实战评测.html)

### 单文件离线演示

仓库根目录的 `QWork-Demo.html` 内嵌 CSS、JavaScript 和 6 人合成示例数据，可以复制给他人，用现代浏览器直接打开，无需启动 Python、数据库或网络服务。

- 默认进入演示负责人工作台，无需密码。
- 「演示设置」可切换身份、导出数据快照、恢复初始示例。
- 项目、任务、会议、文档、业务台账和白板可交互，修改保存在浏览器本地；浏览器禁止本地保存时回退为内存模式并显示提示。
- 可演示多模型分工、团队与私有会话、交接回填、视频状态、摘录分享和审批。身份随时可切换，私有可见性只有界面效果，导出的快照含该身份私有会话。请勿填写真实敏感信息。
- 不包含真实账户、密码、服务端配置或现有工作区数据。浏览器内的演示修改不会同步到正式工作区或其他设备。
- 访问外部会议、仓库和工具链接仍需要网络；演示本身的页面和数据流程无需网络。

重新打包：

```bash
python3 QWork/scripts/build_standalone.py
```

离线构建和交互检查（需要现代 Node.js）：

```bash
node QWork/tests/test_standalone.mjs
```

| 模块 | 能力 |
| --- | --- |
| 工作台 | 我的待办、团队会议、项目进展、日报与团队当地时间 |
| 任务看板 | 负责人、优先级、日期、项目关联；拖动或表单更新状态 |
| 团队项目 | 研发、增长、运营等项目；目标、预算、负责人、任务完成度 |
| 远程会议 | 时间安排、议程、会议链接、纪要和 ICS 日历导出 |
| 共享白板 | 画笔、矩形、文字；共享持久化；每 3 秒同步；撤销自己的最后一笔；SVG 导出 |
| 开发协作 | 本地 Quote 分支/变更数/最近提交；GitHub/GitLab 仓库链接与任务入口 |
| AIGC 工具 | 统一维护工具目录、分类、用途和项目关联 |
| AI 工作室 | 团队与私有会话、可用模型、Claude 交互终端、Quote 三智能体协作、文生视频、手工交接、审批任务与状态同步 |
| 异步日报 | 进展、下一步、阻塞；按北京时间归档；仅作者可编辑 |
| 知识库 | 团队规范、项目文档；正文编辑、Markdown 文件导出 |
| 业务数据 | 指标、数值、单位、周期、来源和口径；CSV 导出 |
| 审批中心 | 预算/发布等申请、通过或退回、审批意见与活动留痕 |
| 团队空间 | 添加成员、角色、职能和 IANA 时区 |

工作区数据每 15 秒刷新。编辑中的表单不自动刷新。带版本的编辑检测到其他成员已更新时会返回冲突，防止覆盖；白板以追加笔画合并多人编辑，不整板覆盖。

## 角色

| 操作 | 负责人 / 管理员 | 成员 | 只读成员 |
| --- | --- | --- | --- |
| 查看团队共享内容 | ✓ | ✓ | ✓ |
| 查看其他成员的私有会话 | — | — | — |
| 在会话留言、按通道授权发起调用 | ✓ | ✓ | — |
| 配置通道开关与授权范围 | ✓ | — | — |
| 创建/编辑项目、任务、文档、会议、工具与指标 | ✓ | ✓ | — |
| 绘图、提交日报与审批申请 | ✓ | ✓ | — |
| 发起 Quote 执行 | ✓ | ✓ | — |
| 审批业务申请与 Quote 执行 | ✓ | — | — |
| 添加成员 | ✓ | — | — |

权限由服务端校验。登录使用 PBKDF2 密码哈希和 8 小时 HttpOnly / SameSite 会话，不向前端返回密码或引擎凭据。正式版与演示版使用独立的会话 Cookie 名称。公司之间的业务记录分库保存，同一公司内所有成员可查看全部项目，没有项目级隔离。[一人公司使用指南](COMPANY_GUIDE.md#从空白公司开始)说明了登录账号池、如何按需增加真人和 AI，以及主工作区负责人的专用 DeepSeek 授权。

## AI 工作室

从 [AI 工作室](http://127.0.0.1:18780/#ai) 新建会话，默认仅自己可见。可将团队知识库文档引入私有会话，筛选结论后再发布为独立文档。团队会话支持不同成员逐轮选模型，三智能体模式允许为研究员、撰写人、统筹分别选择模型。

[模型接入与协作指南](MODELS.md) 列出 DeepSeek、百炼按量 API、Seedance、本机 Codex、SSH Claude Code 和百炼 Token Plan 的凭据位置、手工交接与授权要求。工作室不读取个人聊天历史。后台管理显示的用量仅涵盖自己可见的会话。数据库和备份含明文内容，请限制对主机及文件的访问。

## 连接 Quote 真实执行

以下配置用于「Quote 审批任务」，与新会话的模型配置独立。审批任务及产物对全员可见。请勿把私有内容直接粘贴到该入口。

1. 按 [Quote 文档](../Quote/README.md) 准备 **Python 3.11+、PostgreSQL、Redis**，执行 `Quote/init.sql`，安装 `Quote/engine`。
2. 在 `Quote/.env` 中配置真实 `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`、`POSTGRES_DSN` 与 `REDIS_URL`。已有 `.env` 不会被 QWork 改写。
3. 启动 QWork 时启用适配器：

```bash
QWORK_ENABLE_QUOTE=1 \
QWORK_QUOTE_PYTHON=/absolute/path/to/quote/.venv/bin/python \
QWORK_QUOTE_TENANT=default \
python3 QWork/server.py
```

QWork 使用参数数组调用 `Quote/engine/main.py team run`，不执行用户提供的 shell。默认 `--team-planner llm --agent-executor process --require-approval --max-tokens 50000 --max-tasks 8`；同一进程最多同时运行 2 个任务。

未启用或环境不完整时，返回明确错误，不会模拟 AI 结果。页面「已启用」只表示适配器开关已打开，并不代表依赖健康检查通过。

首次执行返回的 `team_id`、任务与产物摘要会保存到协作数据库。Quote 进入 `AWAITING_APPROVAL` 后，由负责人或管理员在工作室详情里批准/拒绝，继续调用 Quote 原有恢复流程。

要读取更完整的产物预览、费用或重启后的恢复状态，可再配置：

```bash
export QWORK_QUOTE_API=http://127.0.0.1:18081
export QWORK_QUOTE_TENANT=default
# 在服务端安全地设置 QWORK_QUOTE_TOKEN 为该租户的有效令牌。
```

启动 Quote 的 Team API 后，在执行详情点击「同步 / 关联 Quote」。接口会核对租户、`team_id` 和 `thread_id`。如果 Quote 设置了 `INTERNAL_API_TOKEN`，还需在 QWork 中设置相同的 `QWORK_QUOTE_INTERNAL_TOKEN`。两种令牌仅由 QWork 服务端读取。QWork 的审批任务不进入飞书发件箱。原生 Quote 的其他任务允许成员审批，建议仅向指定人员开放原生控制台和 CLI。

进程重启时，QWork 将本地仍为运行中的记录标记为「需要检查与恢复」，不会自动重放可能有副作用的任务。请先按 `thread_id` 在 Quote 数据库/控制台定位任务，使用 Quote 的恢复命令或 scheduler 继续，再关联 `team_id` 同步。超过 30 分钟的执行也会停止等待并提示检查；它不等于底层工具已回滚。

## 同一服务器上的远程团队使用

本地版本可以运行在一台共用主机上：

```bash
python3 QWork/server.py --host 0.0.0.0 --port 18780 --db /srv/qwork/workspace.db
```

先在本机完成负责人初始化。供异地团队使用时，通过自己的 HTTPS 反向代理或私有网络访问该主机；TLS 代理后设置 `QWORK_SECURE_COOKIE=1`。此版本使用标准库 HTTP 服务，未附带生产反向代理或公网部署。

以下命令只备份主库。启用多公司后还需备份同目录的 `workspace.db.companies/`，请参阅[多公司备份说明](COMPANY_GUIDE.md)。

```bash
python3 -c 'import sqlite3; src=sqlite3.connect("QWork/.data/workspace.db"); dst=sqlite3.connect("/tmp/qwork-backup.db"); src.backup(dst); dst.close(); src.close()'
```

## 验证

```bash
python3 -m unittest discover -s QWork/tests -v
```

测试覆盖认证、成员上限、角色权限、持久化、版本冲突、审批、URL/数据校验、白板并发与 HTTP 请求流程。Quote 引擎的原测试需要 Python 3.11+：

```bash
cd Quote/engine
python -m unittest discover -s tests -q
```

### 可选的持久化集成测试

在 macOS 或 Linux 的普通用户环境中，从 QuoteWork 根目录运行。建议使用独立的 Python 3.11+ 虚拟环境。测试脚本创建一次性 PostgreSQL 和回环地址上的 Redis、模型模拟服务，验证从 QWork 发起任务到 Quote 子进程执行、暂停审批、恢复、计费与 API 同步。它不会读取现有工作区数据库或 Quote 的 .env。

```bash
python3 -m pip install pgserver asyncpg 'redis>=5,<9' 'fakeredis>=2.28,<3'
python3 QWork/scripts/verify_quote.py
```

## 当前能力边界

- 音视频由会议链接对应的服务提供，未实现自有 WebRTC 音视频或屏幕共享。
- 白板提供基础共享绘图，以轮询同步；没有实时光标、无限画布或离线编辑队列。
- 开发协作与 AIGC 目录用于管理资源入口，不读 GitHub PR 或执行推送。模型与视频调用集中在 AI 工作室。
- 业务数据是带来源与口径的手工台账，未接 CRM、广告平台、支付或 BI 数据源。
- 文档以纯文本/Markdown 原文保存和展示；没有富文本共同编辑。
- 暂未提供成员移除、密码重置、文件附件、全文历史版本或系统消息推送。
- 正式环境的 SSH、模型、数据库和 Redis 仍需按实际授权与部署情况联调。

这些扩展可以在团队选定会议、仓库、AIGC 和业务系统后，沿现有模块逐步接入。
