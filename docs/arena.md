# 对战试用场（Arena）

## 1. 这是什么

侧栏「对战试用」是平台内置的对战试用场，用**平台已配置的 OpenAI 兼容端点**做多模型盲测、单模型试用和本机投票榜：

- **对战**：同一道题并行请求两个模型，返回前打乱顺序，只显示「模型 X / 模型 Y」；投票后才揭晓真实模型名。
- **试用**：直接和单个模型问答。
- **排行榜**：按本机投票统计每个模型的场次、胜、平、负与胜率。

投票写在平台自己的数据库（`arena_votes` 表），不上传、不汇总到外部。

LMRing（[llm-ring/lmring](https://github.com/llm-ring/lmring)）是**可选的外部完整对战平台**：它自带登录、对战、投票和榜单，比内置版完整，但作为独立服务运行。平台只负责在板块右上角提供入口链接，见第 4 节。

## 2. 快速上手

### 2.1 配置模型端点

两种方式，选一种：

1. 工作台「设置」→「模型与链路」，选一个端点卡片或自定义端点，填 Base URL、模型名和 API Key，点「保存到服务端」。保存后写入 `data/model.json`，流水线和对战试用场都优先使用它。
2. 在 `.env` 里填：

```dotenv
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=sk-xxx
LLM_MODEL=gpt-4o-mini,deepseek-chat
```

- `LLM_MODEL` 用逗号分隔多个模型，会出现在对战和试用页的模型下拉里。`LLM_FALLBACK_MODEL` 里的模型也会合并进这个列表（去重）。
- `LLM_BASE_URL` 填到 `/v1` 这一级，服务端会自己拼 `/chat/completions`。
- 设置页保存的值优先于 `.env`；`.env` 改动后要重启 API 进程才生效。
- 模型名是自由输入，不在下拉列表里的模型也能手填，是否可用取决于端点。

没配置端点时，对战页会提示「后端还没有启用对战端点」，给一个「去设置配置模型端点」的按钮。

### 2.2 打开侧栏「对战试用」

页面默认在「对战」分区。顶部提示说明投票前不泄露真实模型名。

### 2.3 开一局

1. 在「提问」里写题目（最长 8000 字）。
2. 在「模型 A」「模型 B」里选或填模型 id。
3. 点「开一局」。

两个模型并行请求，服务端单次超时 120 秒。只要一边失败，整局返回 502，错误信息里会点名失败的模型。

### 2.4 投票

答案出来后点「X 更好」「平局」或「Y 更好」。每局页面只允许投一次，投完在两张答案卡下方显示实际模型。投票记录的就是 X/Y 两边当时的模型名。

### 2.5 看排行榜

切到「排行榜」分区。列表按胜率降序，显示场次、胜、平、负、胜率。没有投票时会提示先去开一局。

## 3. API 一览

| 方法 | 路径 | 用途 | 是否需要 token |
| --- | --- | --- | --- |
| GET | `/api/arena/models` | 是否已启用、Base URL、可用模型列表、LMRing 外链 | 否 |
| POST | `/api/arena/chat` | 单模型问答，body：`model`、`prompt` | 是 |
| POST | `/api/arena/battle` | 两模型并行盲测，body：`prompt`、`model_a`、`model_b` | 是 |
| POST | `/api/arena/vote` | 记一票，body：`prompt`、`model_x`、`model_y`、`winner`（`x` / `y` / `tie`） | 是 |
| GET | `/api/arena/leaderboard` | 本地胜率榜与总票数 | 否 |

写接口的 token 规则：

- 本地 `DEMO_MODE=1`、`.env` 里 `ADMIN_TOKEN` 留空、请求从回环地址发出时，免 token。
- Docker、局域网部署，或显式设置了 `ADMIN_TOKEN` 时，要带 `Authorization: Bearer <ADMIN_TOKEN>`。
- `DEMO_MODE=0` 且 `ADMIN_TOKEN` 为空时，写接口直接返回 403。

## 4. 可选：接入 LMRing

LMRing 是独立仓库（示例路径 `../lmring`），下面按它的 `docker-compose.yml` 走。

### 4.1 准备配置

```bash
cd ../lmring
cp .env.example .env
```

在 `.env` 里至少填两项：

- `BETTER_AUTH_SECRET`：`openssl rand -base64 32` 生成，32 字符以上。
- `ENCRYPTION_KEY`：`openssl rand -hex 32` 生成，64 位十六进制。

数据库不用手填：Compose 会用 `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` 拼出容器内的 `DATABASE_URL`，`.env` 里那条 `DATABASE_URL` 在 Docker 方式下不生效（留给本机直接跑时用）。`DEPLOYMENT_MODE` 同理，Compose 固定为 `selfhost`。OAuth 可选，不填就关闭。

### 4.2 启动

```bash
docker compose up -d
docker compose exec app pnpm db:migrate
```

迁移命令来自 Compose 文件头部的说明，首次启动要单独跑。完成后打开 <http://localhost:3000>。LMRing 自带账号与登录，和平台账号不互通。

### 4.3 在平台里挂外链

在平台的 `.env` 里加：

```dotenv
ARENA_LMRING_URL=http://127.0.0.1:3000
```

重启 API 后，板块右上角出现「LMRing 完整对战平台 ↗」外链，新标签页打开。平台只读这个变量（`/api/arena/models` 的 `lmring_url` 字段），不做账号或数据对接。

### 4.4 可选：允许 iframe 内嵌

默认只做外链，不内嵌。LMRing 默认给所有响应发 `X-Frame-Options: DENY`，浏览器会拒绝把它放进 iframe。

如果要在自己的页面里嵌入，给 LMRing 设 `EMBED_FRAME_ANCESTORS`（逗号分隔的来源列表，要和访问平台时的协议、主机、端口完全一致）：

```dotenv
EMBED_FRAME_ANCESTORS=http://localhost:8080
```

然后让 LMRing 重新读取这个变量。本地 `dev` 模式重启进程即可；本地 build 后 `start` 则要在 build 时就有这个变量。设置后响应头改为 `Content-Security-Policy: frame-ancestors http://localhost:8080`，不再发 `X-Frame-Options`；不设置时行为不变，仍然发 `X-Frame-Options: DENY`。多个来源用逗号分隔，会转成空格分隔的 CSP 列表。

用 Docker 镜像时注意：Next 的自定义响应头在 `next build` 阶段写进 `routes-manifest.json`，运行时改容器环境变量不会改变已构建镜像的响应头。Compose 里透传的 `EMBED_FRAME_ANCESTORS` 只作为容器运行时环境变量，不会进入构建阶段；当前 Dockerfile 也没有把它声明为构建参数，所以只在 `.env` 里设置并 `docker compose up -d` 不会改变现有镜像的响应头。要在 Docker 里用，需把变量加进镜像构建环境后重新构建，或直接本地运行 LMRing。

注意：平台板块目前只渲染外链，并不自己套 iframe；这一步只在你另外嵌入时才有用。

## 5. 验证清单

以下命令在平台仓库根目录执行。

```bash
# 起 API（二选一）
make api
docker compose --profile demo up -d --build

# 1. 读取模型配置：enabled 应为 true，models 非空
curl -s http://127.0.0.1:8080/api/arena/models

# 2. 开一局（两个模型 id 换成第 1 步列出的真实模型）
curl -s -X POST http://127.0.0.1:8080/api/arena/battle \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"用一句话解释盲测","model_a":"gpt-4o-mini","model_b":"deepseek-chat"}'

# 3. 投票（model_x / model_y 用第 2 步响应里 X/Y 两边的 model 字段，winner 取 x、y 或 tie）
curl -s -X POST http://127.0.0.1:8080/api/arena/vote \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"用一句话解释盲测","model_x":"gpt-4o-mini","model_y":"deepseek-chat","winner":"x"}'

# 4. 排行榜：能看到第 3 步的模型和票数
curl -s http://127.0.0.1:8080/api/arena/leaderboard
```

Docker 或局域网访问时，第 2、3 步要加 `-H "Authorization: Bearer <ADMIN_TOKEN>"`。

LMRing 侧：

```bash
cd ../lmring
docker compose ps
curl -sI http://127.0.0.1:3000 | grep -iE 'x-frame-options|content-security-policy'
```

未设置 `EMBED_FRAME_ANCESTORS` 时应看到 `X-Frame-Options: DENY`；本地运行并设置后应看到 `Content-Security-Policy: frame-ancestors <来源>`，且没有 `X-Frame-Options`（Docker 镜像需按 4.4 节在构建期带上变量）。

## 6. 已知限制

- **不流式**：服务端等整段回答生成完再返回，页面一次性显示；回答很长时要等到结束，单次超时 120 秒。
- **只支持 OpenAI 兼容端点**：请求固定发到 `{LLM_BASE_URL}/chat/completions`，普通 `messages` 对话格式。Anthropic、Google 原生协议需要走各自的兼容层。
- **请求上限**：prompt 最长 8000 字；`max_tokens` 默认 1024，可传 16–4096。
- **排行榜只统计本机投票**：数据在本地 `arena_votes` 表，多实例、多台机器之间不会汇总；胜率按最近 500 票计算，接口里的 `total` 是全部票数。
- **投票不做校验**：`/api/arena/vote` 只按传入的模型名和胜负写一行，不核对这局是否真的跑过，也不去重；页面只是把当前局的按钮禁用了。
- **不阻止选同一个模型**：模型 A 和 B 填成同一个 id 也能开一局，但这样对比没有意义。
- **LMRing 是独立服务**：自带登录、数据库和对象存储，平台不共享账号、不导入它的投票数据；它的模型与密钥在 LMRing 自己的设置里配。
- **会消耗自己的模型额度**：每次对战发两次请求，试用发一次，都走平台配置的端点。
