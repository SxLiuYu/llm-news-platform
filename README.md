# Discovery One · 多平台 AI 资讯聚合与行业情报工作台

**一个入口，聚合 X、GitHub、arXiv、Hacker News、科技媒体、技术博客、视频与播客。**

**用 AI 去重、筛选和评分，把分散的信息整理成可追踪、可推送、可查询的行业情报流。**

中文 | [English](README.en.md)

[![Discovery One](.github/assets/readme-cover-v10.png)](https://bruceyan1028.github.io/discovery-one/)

[![在线演示](https://img.shields.io/badge/%E5%9C%A8%E7%BA%BF%E6%BC%94%E7%A4%BA-Live_Demo-2EA44F?style=for-the-badge&logo=githubpages&logoColor=white)](https://bruceyan1028.github.io/discovery-one/)

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Self Hosted](https://img.shields.io/badge/Self--Hosted-Docker-2496ED?logo=docker&logoColor=white)](#quick-start)
[![MCP](https://img.shields.io/badge/Agent_Access-MCP_%2B_REST-111827)](#api-mcp)

每天获取 AI 行业动态，往往要在 X、GitHub、arXiv、Hacker News、科技媒体和技术博客之间来回切换：信息散落在不同平台，重复内容很多，真正重要的变化却容易错过。

Discovery One 将这些**公开信息源**汇聚到同一个工作台：统一采集、去重和归类，再按频道与实体组织内容，生成日报和周报，或通过**飞书、Webhook、邮件、MCP 与 REST API** 送进你已有的工作流。

**[体验静态演示](https://bruceyan1028.github.io/discovery-one/) · [快速开始](#quick-start) · [接入信源](#sources) · [连接 AI 助手](#api-mcp) · [文档](#documentation)**

> 演示站展示界面与示例内容；实时采集、后台任务和服务端配置需要自行部署。数据看板通过后端读取真实快照，并可用 `BOARD_API_BASE` 接入生产上游；上游失败时逐块回退到随包快照。

## 一个入口，聚合这些信息

| 信息类型 | 典型来源 | 聚合后 |
| --- | --- | --- |
| **行业资讯** | 科技媒体、公司博客、技术社区与新闻站点 | 在同一条时间线中浏览动态，保留来源和原文链接 |
| **学术研究** | arXiv、论文 feed 与研究机构更新 | 按主题、相关性和质量信号筛选论文 |
| **开源动态** | GitHub 项目、版本发布与技术社区 | 跟踪项目更新、技术方案和值得关注的实现 |
| **公开讨论** | X 公开账号、Hacker News 等社区来源 | 将观点、讨论和行业热点与正式资讯放在一起判断 |
| **视频与播客** | YouTube Data API、播客 RSS | 汇总标题、摘要和节目链接，作为资讯线索统一检索 |
| **自定义订阅** | RSS / Atom、JSON API、适配的公开列表页与 OPML | 接入已有订阅，按自己的关注方向扩展信源 |

> 聚合的是**可公开访问**的 feed、API 与页面。X、YouTube 使用平台官方 API；视频与播客当前以条目信息为主，不下载媒体或自动转写；公众号、小红书等封闭平台若没有合规的公开入口，不做登录绕过或风控规避。

## 从聚合到洞察

| 能力 | 你会得到什么 |
| --- | --- |
| **统一采集与去重** | 把不同平台、不同格式的内容整理成一条可检索的信息流，减少重复阅读和平台切换。 |
| **AI 筛选与评分** | 对内容做分类、相关性判断和重要性评分；模型服务可选，未配置时仍可使用本地规则流程。 |
| **频道与实体追踪** | 用专属信源、主题、地区和排除规则构建频道，并持续关注公司、机构、人物与技术方向。 |
| **日报与周报** | 按时间窗口自动整理关键动态，保留原文链接，方便从摘要继续深入阅读。 |
| **数据看板** | 提供模型、开源项目、融资与产品看板；后端托管真实快照与图片资产，支持生产上游和逐块回退。 |
| **推送与开放接口** | 通过飞书卡片、Webhook、SMTP 邮件接收简报，或用 MCP / REST API 接入 AI 助手与自动化流程。 |

适合需要持续跟进 AI 行业的人：研发用它跟踪论文和开源项目，产品、战略与投资团队用它观察模型、应用、公司与资本动向。

<p align="center">
  <a href="https://x.com/BY0110YB/status/2130727877230600438">
    <img src=".github/assets/readme-product-overview.jpg" alt="Discovery One 多平台 AI 资讯聚合工作台：日报、订阅、推送与 AI 助手" width="100%">
  </a>
</p>

<p align="center"><sub>一个入口，把分散在多个平台的公开信息变成可追踪、可推送的行业情报 · <a href="https://x.com/BY0110YB/status/2130727877230600438">查看原帖</a></sub></p>

## 从信息到简报

<p align="center">
  <a href="https://x.com/BY0110YB/status/2130727877230600438">
    <img src=".github/assets/readme-information-flow.jpg" alt="Discovery One 信息流：聚合 X、GitHub、arXiv、Hacker News、公众号、小红书、YouTube、播客与 RSS" width="100%">
  </a>
</p>

<p align="center"><sub>从多平台信源到行业资讯、论文、开源项目、视频播客与社交讨论 · <a href="https://x.com/BY0110YB/status/2130727877230600438">查看原帖</a></sub></p>

```mermaid
flowchart LR
    A[多平台公开信源] --> B[采集与去重]
    B --> C[分类、相关性与评分]
    C --> D[主题频道与实体检索]
    D --> E[日报与周报]
    E --> F[网页工作台]
    E --> G[飞书 / Webhook / 邮件]
    D --> H[MCP / REST API]
```

每条资讯保留来源与原文链接。频道还记录收录原因，方便调整规则，让后续简报更贴近你的关注方向。

<a id="sources"></a>
## 信源接入方式

平台覆盖范围取决于信源提供的公开接口、feed 和页面结构。当前采集器支持：

| 接入方式 | 典型内容 | 配置要求 |
| --- | --- | --- |
| RSS / Atom | 新闻、技术博客、论文更新、播客条目 | 可访问的 feed URL |
| JSON API | 开源项目、社区或其他结构化列表 | 接口地址与字段映射 |
| HTML 列表 / Sitemap | 网站新闻页、发布记录、文章列表 | 列表选择器或 URL 过滤规则 |
| X 官方 API | 账号公开动态 | `X_BEARER_TOKEN` |
| YouTube Data API | 频道视频标题、描述与链接 | `YOUTUBE_API_KEY` 与频道 ID |
| Jina Reader / Playwright（可选） | 需要渲染的公开列表页 | 相应服务或浏览器依赖 |

视频、播客接入以条目信息为主，当前不提供音视频下载或自动转写。具体站点是否可用，需要结合接口权限与试采结果确认。配置方法见 [信源文档](docs/sources.md) 和 [论文与 X 接入](docs/paper-and-x.md)。

<details>
<summary><strong>接入自己的信源与 RSS 订阅</strong></summary>

完成本地安装后，在仓库根目录探测一个 URL：

```bash
.venv/bin/python -m app.cli onboard https://example.com/news
```

将示例 URL 替换为目标网站。检查返回的候选结果，再试采选中的候选项，例如编号 `0`：

```bash
.venv/bin/python -m app.cli onboard https://example.com/news --trial 0
```

确认来源条款与试采结果后，保存并启用：

```bash
.venv/bin/python -m app.cli onboard https://example.com/news --save 0 --confirm-license --enable
```

也可以批量导入已有 OPML 订阅：

```bash
.venv/bin/python -m app.cli sources opml feeds.opml --out sources.opml.json
.venv/bin/python -m app.cli sources apply sources.opml.json --dry-run
.venv/bin/python -m app.cli sources apply sources.opml.json
```

详见 [信源接入](docs/onboarding-agent.md) 与 [频道规则](docs/channels.md)。

</details>

<a id="quick-start"></a>
## 快速开始

### Docker 部署

需要 Git、Docker Compose v2、Make，以及 **Node.js 22.12+ 和 npm**。当前 Docker 镜像使用预先构建的前端，因此需要先运行 `make web-app`。

```bash
git clone https://github.com/bruceyan1028/discovery-one.git
cd discovery-one
cp .env.example .env
make web-app
docker compose --profile demo up -d --build
```

启动后访问：

- [网页工作台](http://localhost:8080/app/)：浏览资讯、频道与简报。
- [API 文档](http://localhost:8080/docs)：查看和测试 REST API。
- [健康检查](http://localhost:8080/api/health)：查看运行模式与数据状态。

默认 `DEMO_MODE=1`，使用合成演示资讯，无需模型或飞书凭证。后台 worker 启动后生成首份简报，随后按计划更新；首次打开暂无数据时，可稍后刷新。

> Compose 的 `demo` / `full` profile 不会自动改变数据模式；是否采集真实内容由 `.env` 中的 `DEMO_MODE` 决定。MySQL 和应用数据通过 Docker volumes 持久化。

### 本地运行

需要 Python 3.11+、[uv](https://docs.astral.sh/uv/getting-started/installation/)、Make，以及 Node.js 22.12+ 和 npm。Makefile 默认选择 Python 3.13。

```bash
git clone https://github.com/bruceyan1028/discovery-one.git
cd discovery-one
cp .env.example .env
make dev
make web-app
make run
make api
```

打开 [http://localhost:8080/app/](http://localhost:8080/app/)。使用其他 Python 版本时，将 `make dev` 改为 `make dev PY=python3.11`。

`make run` 执行一轮处理并更新简报与网页数据。本地持续定时运行时，在另一个终端执行：

```bash
.venv/bin/python -m app.worker --loop
```

## 配置真实信源与 AI 分析

### 从演示切换到真实采集

演示数据不会因关闭演示模式而自动清除。本地试用后，建议使用新的数据库文件开始真实采集，在 `.env` 中设置：

```dotenv
DEMO_MODE=0
DB_URL=sqlite:///data/discovery-live.db
ADMIN_TOKEN=replace-with-a-long-random-token
SOURCES_FILE=seeds/sources.demo.json
CHANNELS_FILE=seeds/channels.demo.json
```

这里的信源文件包含真实来源配置；合成资讯由独立的数据文件提供。检查并调整信源配置后，加载信源和频道，跳过合成资讯：

```bash
.venv/bin/python -m app.cli seed --no-signals
make run
make api
```

切换配置前先停止旧的 API / worker，修改后重新启动。Docker 的 `DB_URL` 由 Compose 指向 MySQL，以上 SQLite 路径只适用于本地运行；Docker 真实采集应从独立、空的 MySQL 数据库开始，设置 `DEMO_MODE=0` 后部署。

### 可选配置

| 用途 | 环境变量 |
| --- | --- |
| 模型分析与评分 | `LLM_BASE_URL`、`LLM_API_KEY`、`LLM_MODEL` |
| 飞书群推送 | `FEISHU_APP_ID`、`FEISHU_APP_SECRET`、`FEISHU_CHAT_ID` |
| Webhook 推送 | `WEBHOOK_URL` |
| 邮件推送 | `SMTP_HOST`、`SMTP_PORT`、`SMTP_FROM`、`SMTP_TO`，以及服务所需的认证配置 |
| 调度时间 | `TZ`、`DAILY_CRON` |
| 对战试用场与LMRing 外链 | `ARENA_LMRING_URL` |

模型配置使用兼容 OpenAI 的接口，也可在工作台设置页保存。未配置模型时，系统使用本地规则与演示评分，可体验完整流程；这些分数不代表模型评估结果。

对战试用场的使用方式、接口与 LMRing 接入步骤见 [对战试用场文档](docs/arena.md)。

默认调度为 `Asia/Shanghai` 时区每天 `08:00`，周报在周一的管线运行中生成。也可以手动生成周报：

```bash
.venv/bin/python -m app.cli run --weekly
```

完整变量见 [.env.example](.env.example)，飞书配置见 [推送文档](docs/feishu.md)。执行 `make doctor` 可检查环境，`make health` 可查看采集异常。

<a id="api-mcp"></a>
## 连接 AI 助手与自动化工作流

### REST API

按主题、频道、地区、实体和时间筛选资讯，或直接获取最近的简报：

```bash
curl 'http://localhost:8080/api/signals?entity=openai&since=7d&limit=20'
curl 'http://localhost:8080/api/stats?group_by=region'
curl 'http://localhost:8080/api/briefs/latest?kind=daily'
```

完整参数与响应结构见运行实例的 [OpenAPI 文档](http://localhost:8080/docs)。

### MCP

支持 stdio 的 MCP 客户端可使用以下配置。将 `/absolute/path/to/discovery-one` 替换为本机仓库的绝对路径；先完成本地安装与数据初始化，并让 `DB_URL` 指向希望查询的数据库。

```json
{
  "mcpServers": {
    "discovery-one": {
      "command": "/absolute/path/to/discovery-one/.venv/bin/python",
      "args": ["-m", "app.mcp_server"],
      "env": {
        "DISCOVERY_ROOT": "/absolute/path/to/discovery-one",
        "DB_URL": "sqlite:////absolute/path/to/discovery-one/data/discovery.db"
      }
    }
  }
}
```

| 查询对象 | MCP 工具 |
| --- | --- |
| 资讯与统计 | `search_signals`、`get_signal`、`stats` |
| 频道与信源 | `list_channels`、`get_channel`、`list_sources` |
| 日报与周报 | `get_brief`、`list_briefs` |
| 实体动态 | `list_entities`、`get_tracked_entity` |

连接后，可以让 AI 助手“整理过去七天 OpenAI 的相关动态，并附上来源链接”或“读取最新周报，列出值得深入阅读的论文”。结果取决于实例已经采集的数据。

MCP 工具为只读，返回标题、短摘要、来源链接和元数据。仓库另有 `POST /mcp` 的单请求 JSON-RPC 入口；它与完整的 MCP Streamable HTTP 传输并不等同，客户端接入优先使用上述 stdio 配置。

## 当前版本说明

- **数据看板**：模型榜单、开源趋势、融资和产品数据由 `/api/boards/*` 等后端接口提供；可配置生产上游，接口异常时保留上一份可用快照。
- **平台支持**：支持公开 feed、接口与适配的列表页；不包含所有社交平台的开箱即用采集，也不提供登录内容或付费墙绕过。
- **工作台配置**：部分信源与频道编辑以浏览器本地草稿保存，需要导出并应用配置；静态演示不能执行后台采集或持久化服务端设置。
- **访问控制**：管理写接口使用 Bearer token。本地演示在自动 token 模式下对回环访问放行；外部部署应显式设置 `ADMIN_TOKEN`。读取 API 默认开放，私有部署应在入口增加访问控制，并替换 Compose 默认数据库密码。
- **使用范围**：公开版本以自托管工作台为核心，尚不提供完整的多用户账号、评论与协作系统。

<a id="documentation"></a>
## 文档与开发

| 文档 | 内容 |
| --- | --- |
| [信源配置](docs/sources.md) | 采集器类型、字段、权限与配置示例 |
| [信源接入](docs/onboarding-agent.md) | URL 探测、试采与保存 |
| [频道规则](docs/channels.md) | 专属源、共享池、地区与排除规则 |
| [论文与 X](docs/paper-and-x.md) | 论文筛选与 X API 接入 |
| [飞书推送](docs/feishu.md) | 应用配置与推送接入 |
| [系统架构](docs/architecture.md) | 后端模块、数据处理与存储 |
| [安全说明](SECURITY.md) | 安全问题报告方式 |

主要技术栈：Python / FastAPI、React / TypeScript / Vite、SQLite / MySQL、Docker Compose。

欢迎通过 [Issues](https://github.com/bruceyan1028/discovery-one/issues) 反馈问题与建议，或提交 Pull Request 改进采集器、界面与文档。修改后端代码后，可运行：

```bash
make test
make lint
```

代码采用 [MIT License](LICENSE)，项目名称、Logo 与品牌资产的使用说明见 [NOTICE](NOTICE)。第三方内容与信源遵循各自的许可和服务条款。
