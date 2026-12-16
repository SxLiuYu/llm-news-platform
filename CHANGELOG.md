# Changelog

All notable changes are documented here. Format follows
[Keep a Changelog](https://keepachangelog.com/), versioning follows SemVer.

## [Unreleased]

### Added

- 模型页新增「模型发布年表」：最上方是今天，向下回溯历史，每天一个节点并沿
  一条竖轴串起来；每条是译文标题、两行摘要、来源与收藏按钮。数据复用
  `/api/insights/timeline`，不另建数据源，筛选、去重与翻译规则与其他列表一致。
  HF 条目会从模型卡 README 取第一段介绍作为摘要（按仓库缓存，跳过 front matter、
  徽章、HTML 与标题）。
- MCP 文档与入口补齐：OpenAPI 中列出的 `POST /mcp/tools/{tool}` 现在是真实端点
  （与 `/mcp` 同一套只读 JSON-RPC，路径补全 `params.name`）；`mcp_typescript()`
  从同一份工具定义生成 `web/src/lib/mcpTools.generated.ts`，由
  `scripts/gen-mcp-types.py` 更新，漂移会挂测试。
- The robots.txt cache reports its own health: `robots.cache_stats()` returns
  hits, misses, evictions, entries, the bound and the hit rate since process
  start, and `GET /api/health` carries it under `robots_cache`. A worker whose
  hit rate stays low now shows that its TTL or `CACHE_MAX` is too small for
  the number of hosts it visits, without adding a metrics stack. Counters are
  per process, so each API and worker instance reports its own.
- 数据看板改为四个子页：模型能力、开源生态、融资数据、产品榜单。模型能力读
  Artificial Analysis 综合榜与 SWE-bench/HLE 独立基准；开源生态读 GitHub Trending
  与 Hugging Face 新发布；融资数据读 AI 企业融资事件；产品榜单读 AI
  软件/硬件热榜。后端新增 `/api/boards/{dashboard,industry}`、`/api/products`、
  `/api/hardware` 与同源图片缓存 `/api/assets/*`，默认提供随包真实快照，配置
  `BOARD_API_BASE` 时逐块合并上游并在失败时回退；静态站点从
  `data/boards/*.json` 读取同一批快照。
- 数据看板的视觉并入工作台的黑白主题：卡片、导航、榜单条与产品页改用主题变量，
  浅色与深色自动适配。品牌 Logo 随包内置在 `app/board_logos/`，GitHub 头像与
  产品图缓存在 `app/board_media/`，集群没有外网时也能显示真实图片；去掉了卡片
  内部的竖向滚动条，统一由页面滚动。
- 榜单细节补齐：模型能力页的“编码”标签改用 Artificial Analysis 的编码指数
  （FrontierCode-AA 2.0 与 Terminal-Bench 4.1 的平均值），没有编码评测的模型
  不再以空条占位；分数条按厂商固定配色，并加了玻璃高光、内阴影与投影，同一家的
  模型共用一种颜色。Hugging Face 徽标换成官方黄色表情标；融资事件从
  recentfunding 公司档案抓取真实公司 Logo（`board_funding_logos.json` + 本地缓存），
  档案中没有 Logo 的主体仍以首字母兜底。
- 数据看板的四个分类移入左侧导航，作为“数据看板”下的常驻子项，页面顶部不再占用
  一行；模型范围、指标、基准与参数筛选收成单行下拉。分数条改为更克制的半透明
  玻璃质感：低对比高光、细描边与柔和投影，替代原来的塑料感渐变。
- 静态镜像的首屏再瘦身：快照只带日报榜单引用到的条目，八个平台各自的文章改由
  `data/articles/<cat>.json` 在首屏绘制后并行加载并合并，首屏快照从 1.07MB
  （gzip 415KB）降到 139KB（gzip 42KB）；Reader 与各二级看板改为按需加载的
  独立 chunk，React 入口从 242KB（gzip）降到 132KB（gzip），KaTeX 只在打开
  阅读视图时下载。
- GitHub Pages 的 dev 镜像补齐静态数据：镜像工作流以 `?static=1` 拉取快照（含榜单
  引用但不在三天窗口内的记录与三大市场行情），并把每条条目的阅读视图拆成
  `data/live-views/<id>.json`，打开某条时才加载。首屏不再下发所有正文，静态站的
  正文、走势图与来源图标仍与 dev 一致。
- 日报「今日完整评分榜」每行只保留一行弱化的解析文字（完整解读留在 Reader 里），
  来源徽标改用真实站点头像：Logo 取自 `seeds/sources.full.json` 的来源配置，并为
  Nairametrics、Stack Overflow、NVIDIA AI Podcast 补上头像；未收录的来源仍用首字母
  色块兜底。
- 美股 AI 概念股的走势图改用新浪的分钟行情（东方财富作备用源）：腾讯的美股分时
  只回一个点、日 K 只回首尾两根，评分榜里的迷你走势图此前只能画成一条直线。
  行情请求固定走 IPv4，主机优先返回 AAAA 时不会在没有 IPv6 的网络里每次等满超时。
- 日报的「今日完整评分榜」和精选卡片改为打开站内阅读视图：采集库的条目按需请求
  `/data/live-view/<record_id>`，用 `AI深度解读`、`中文正文/原文` 与 `阅读看点`
  组成正文（中英段落能对上时逐段对照），快照本身不因此变大。
- 修正上一项的边界：评分榜条目即使不在快照的最近三天窗口内（榜单来自当天简报，
  常引用更早的记录）也直接打开 Reader，点击时先把该条登记进库再按 record_id
  取正文；行情面板改为优先读 `/api/stocks`，只有静态构建（无后端）才回退到浏览器
  直连腾讯行情，美股走势因此真正用上新浪分钟线。
- dev 工作台的两块实时看板改为直接读采集库：`/app/data/discovery-one.json`
  在烘焙快照上合并最近三天的 `条目表` 记录（平台聚合不再停在镜像构建日），
  日报的评分榜先取当天 `每日简报` 的要点，再按 `质量分` 与
  `影响分/新颖度/可行动性` 的统一评分补齐候选；此前只读 `质量分` 会把当天
  新闻全部过滤掉，页面只剩论文。行业数据看板改走 `/api/industry-board`，
  不再与日报的 `/api/board` 抢同一路径。
- 小红书 notes show their real images: the snapshot build downloads each
  note's images once, bakes them as 1080px WebP under `site/app/media/xhs/`
  and rewrites the view to local paths, so dev and GitHub Pages serve them
  instead of expiring signed CDN links. Cached files are reused, media for
  notes no longer on the board is pruned, and the set is capped at 300 MB.
  The note view also renders image URLs (previously an invalid CSS
  `background` value).
- Video items play in YouTube's official embed: the collector now keeps the
  video id, thumbnail and duration (one `videos.list` call per 50 uploads), the
  reader view carries them, and the poster mounts `youtube-nocookie` when
  playback starts, with a 在 YouTube 打开 fallback for networks where the
  embed cannot load. Views cached before this change derive the id from the
  article URL, so existing videos play without a re-collect.
- The 系统配置 page now lists only the dependencies; the model API lives
  solely in 模型与链路 (its duplicate server-model card in 系统配置 is gone).
  When the page is served without the API, the panel still shows the full
  field checklist read-only with a 未连接本地 API hint and a retry button, so
  Jina / X / YouTube / 行情 are visible before the server is running.
- The settings page is split into three tabs — 系统配置 / 模型与链路 /
  用量与偏好 — instead of one long scroll. 系统配置 lists every dependency the
  pipeline needs: Jina base + key, X API base + bearer token, YouTube API key,
  the 行情 API base/key for AI 概念股, and the server model API (base URL,
  model, key, save + test). Values save to `data/dependencies.json` (0600)
  and overlay `.env` immediately; secrets are masked and an empty save keeps
  the stored one. `GET/POST /api/settings/dependencies` back it.
- A general reading-view navigation rule: every reading view with sections
  shows a collapsible 全文导航 at the top-left of the reading column — a small
  "目录" pill that expands into a floating panel of chapters (numbers + labels,
  active chapter highlighted), jumping on click and collapsing afterwards; the
  open state is remembered for the session. Driven by each view's `toc`
  payload, so papers (now with anchor ids on their headings), essays and any
  future kind share it; views without sections show nothing.
- The reader's 原文 jump lives on the source itself: the source mark and name
  in the reading bar, and the essay byline's avatar + author, open the original
  page in a new tab; the separate 原文 button is gone.
- Paper abstracts are bilingual now: the Chinese summary (translated at
  tagging time, arXiv announce prefixes stripped in both languages) leads the
  ABSTRACT section with the English original muted underneath. LaTeXML's
  duplicated list items (li + p copies) are dropped at view build, so bullets
  no longer repeat.
- Figures and tables sit at their document position in the paper body, and
  images are size-capped and centred: min(100%, 560px) × min(420px, 48vh) in
  papers (essays min(100%, 640px) × min(480px, 52vh)), so they scale down with
  the viewport and never dwarf the text.
- Equations are typeset with KaTeX: `eq` blocks render as display math (a cell
  that LaTeXML joined from several equations is split into lines), inline
  `$…$` math in paper paragraphs and table cells renders in place, and a
  segment that cannot be typeset falls back to its raw LaTeX. Verified on
  RoBlock: 10 display equations and 94 inline formulas typeset in the reader.
- Papers now read arXiv's LaTeXML HTML first (arxiv.org/html/<id>): sections
  keep their heading levels, display math becomes `eq` blocks carrying the
  original LaTeX (from the MathML `<annotation>`), tables come through as
  structured grids, and figures are the paper's own PNGs with captions. The
  block pass caps each kind (headings 24 / paragraphs 40 / equations 14 /
  tables 8 / images 12) and keeps document order, so equations can no longer
  starve the prose. The PDF route stays as the fallback (pdfplumber +
  pypdfium2 vector-figure crops); the abs page is the last resort. Every
  arXiv paper was rebuilt from HTML: RoBlock carries 24 headings, 40
  paragraphs, 14 LaTeX equations, 8 tables and 11 figures.
- Formula typesetting is still literal LaTeX text; a heavy backend (Docling
  MIT, MinerU Apache-based, Marker GPL) is the documented upgrade path, and
  the platform rules module keeps that swap local.
- Papers read their own PDFs: arXiv abs links are rewritten to the PDF
  (app/reader/pdf.py, 40 MB budget), sections come from heading detection, and
  repeated page headers plus digit-heavy figure dumps are dropped (≤40 blocks).
  Paper bodies are no longer just the abstract and stay in English (paper
  views skip body translation); the abstract itself stays as the cleaned feed
  text. Backfilled every arXiv paper and rebuilt the paper views.
- List-row rule written down and enforced structurally: `web/README.md` records
  that a row's meta line is two tracks (source left, time far right) and that
  new rows must reuse `ArticleList`'s `.meta`; the class now uses a
  `minmax(0,1fr) auto` grid with the time track auto-sized, so the offset the
  user kept seeing cannot come back.
- Per-platform text rules live in one place (`app/reader/platforms.py`) and
  run on the path every new item takes: feed chrome is stripped from summaries
  (arXiv `arXiv:… Announce Type: … Abstract:` prefixes, HTML, "The post …
  appeared first on …", read-more tails, 作者/编辑 bylines), and platform
  policies decide the body — a paper body that merely repeats its abstract is
  dropped, paper authors are no longer a fixed placeholder, and paper views
  only show an AI-summary box for real AI points. Papers (arXiv feeds) also
  carry a relevance prior (≥0.9) so English AI research is never gated out.
  Rebuilt the views and the snapshot: 317 articles, papers back to 120,
  RoBlock's abstract clean and its 18-section body kept.
- Papers get their own inclusion rules instead of a blanket "arXiv ⇒ AI"
  prior: `app/papers.py` scores each paper from the arXiv API (primary
  category, acceptance comment, journal reference) plus optional OpenAlex (citation
  count, venue, retraction — historical papers only; fresh preprints are not
  indexed yet), with the AI lexicon as a small bonus; retracted
  works drop to zero. Relevance becomes `0.3 + 0.7 × quality`, and papers
  pass the snapshot only at ≥0.55 (76 of 120 in the first run, venue-accepted
  and vocabulary-matching papers kept). the generic relevance recompute skips arXiv rows so the score
  is not flattened, and the worker runs the qualification daily
  (`app.cli papers qualify`). Paper views show the acceptance venue and
  citation count under the authors.
- An AIHOT-style relevance gate decides what reaches the board: a lexicon +
  taxonomy pass (title hits weigh double, entities boost) auto-keeps obvious
  AI stories and auto-drops obvious general news, and only the ambiguous
  middle (0.15–0.6) goes to the model for a 0–1 verdict — written to
  `signals.relevance`. The snapshot keeps items at or above 0.35, so mixed
  feeds like 钛媒体's general business stories stop appearing; demo seeds are
  floored at 0.5. `app.cli relevance [--no-llm] [--days N]` recomputes it.
- The essay reader stops repeating itself: the deck uses the Chinese summary
  (`analysis.summary_zh`, backfilled for every stored signal), a subtitle is
  only shown when the translation actually differs from the title, and the AI
  summary box appears only when real AI points exist — so a summary-only page
  no longer shows the same text twice. Pages that only expose a feed summary
  (e.g. Cloudflare-protected MarkTechPost) carry a small note saying the body
  is the summary and the original link has the rest.
- Switching a platform tab or a channel clears the reader instead of opening
  the first item (and no longer falls back to the demo essay).
- Article bodies keep their content images: the extractor emits `img` blocks
  (figure images with captions, lazy `data-src` images, standalone pictures;
  icons, tracking pixels and data URIs are skipped, up to 12 per article) and
  the essay reader renders them lazily with `referrerPolicy="no-referrer"` on
  rounded figures. Ads and QR codes are filtered without any vision model:
  src/alt patterns (`qrcode`, `扫码关注`, `广告`…), wide-short banner strips,
  matches inside boilerplate containers, and uncaptioned images that trail the
  article's last real paragraph. No vision model is involved — images cost
  bandwidth only; this follows Folo's approach (its `packages/readability` for
  extraction and a ProxiedImage/referer handler for hotlink-protected hosts,
  plus blurhash placeholders), while this build keeps direct hotlinks with no
  proxy.
- The article row's timestamp is pinned to the far right (`margin-left: auto`
  as a safety net beside the existing space-between).
- Extraction no longer swallows page furniture: containers whose class/id mark
  them as related/recommend/sidebar/footer modules, link-dense blocks and
  copyright or CTA lines are dropped, and the 文章/公众号 bodies were
  re-extracted with the new rules (the 雷峰网 piece now ends with its own
  conclusion instead of a list of unrelated headlines).
- Fallback views stop inventing content: an item without an extracted body
  shows only its real deck/abstract — no synthetic 背景/判断 sections, made-up
  analysis timestamps, transcripts, comment picks, like counts or filler AI
  bullets; an empty AI summary hides itself. Summary points are capped at 90
  characters and prefer the Chinese summary when one exists.
- Every stored signal now has a body: a full pass filled 562 missing ones
  (article kinds fetched with an 8-way pool and the slow Jina fallback capped;
  video/podcast/thread items take their own summary as the body), translated
  the lot (488 bodies gained translations) and rebuilt 575 views — the
  snapshot carries 420 real views across all five kinds, each with its source
  logo. The pipeline itself no longer page-fetches non-article kinds and
  extracts up to 120 bodies a day instead of 40.
- The daily word cloud auto-scales: the layout re-runs at larger sizes while
  every word still fits, so short translated terms fill the panel instead of
  collapsing into a small cluster in the middle.
- The reading column stays blank until a real story is clicked; the demo
  "Slow light" essay is no longer used as a default selection (board and
  platform switches no longer auto-open the first item).
- Bodies are translated at extraction time, not on click: the extractor asks the
  model for each foreign paragraph (candidates tried in order, Chinese
  paragraphs skipped) and stores `text_zh` with the block, so the reader opens
  already translated. A 对照 / 译文 / 原文 toggle in the reader bar switches
  between the bilingual default (Chinese paragraph with the original under it),
  Chinese only, and the original; the choice is remembered per browser. Google
  Translate's unofficial endpoints and browser extensions are runtime-only and
  were not used. The cloud's topic terms get Chinese labels the same way, with
  a `data/keyword_zh.json` cache so each term is translated once.
- Every reader surface now carries the source's real logo: the essay byline,
  the thread and video author marks, the reading-bar tile, and the settings
  page's provider marks (Anthropic/OpenAI/Gemini/DeepSeek) all render the logo
  on a white rounded-square plate instead of the letter tile.
- The daily board is event-level now: top stories merge duplicates from
  different outlets (same URL, title similarity ≥0.55, a shared model/number
  token with a shared long word for cross-language pairs such as
  "Meet MiniMax M4 …" / "MiniMax M4模型上架百度词元所", then a model pass that
  groups the remaining candidates with strict coverage validation and falls
  back to the cheap clusters on any failure). 热点 keeps the top five events.
- Titles are bilingual: tagging asks the model for `title_zh` (with per-model
  fallbacks), every collected title was translated (Chinese titles kept as
  they are), and cached reader views overlay the current translation — lists
  show Chinese, the reader shows the Chinese title with the original English
  underneath.
- Logo tiles are a uniform white rounded-square plate (source list, article
  rows, reader bar, daily pills) so dark and black artwork reads in both
  themes, with the letter tile as the fallback.
- Real collection across six platforms (网页, 公众号, 论文, 视频, 播客, X;
  Hacker News and 小红书 have no subscribed sources yet): 895 signals fetched
  through RSS and the YouTube/X APIs (those two via the local forward proxy
  with the deployment's credentials), tagged and double-scored with the
  configured model, channels recomputed, and the daily brief rebuilt from real
  items — the 20 synthetic demo signals were removed. Reader payloads now
  carry each platform's own text: essays the extracted body, papers their
  sections, threads the post text, and the video/podcast views gained
  简介 / 节目简介 from the description or show notes, rendered in a notes
  block before the AI summary.
- High-resolution source logos and rounded-square marks everywhere: site icon
  links, JSON-LD `logo` and header brand art refetched for the small batch
  (93/125 logos now vector or ≥128px), the daily score pills lost their
  circular crop, the reader's top bar shows the article's own source as a
  22px tile, and the AI 概念股 logos are relative again so they load under
  `/app/` (they had been 404ing and the onError handler hid them).
- Every source in the 平台信号源 list now opens its reader-facing site in a new
  tab (the row's name and avatar are a link; 接入/断开 stays a separate button).
  The snapshot carries `website` per source: an explicit `config.website` wins,
  feed endpoints are reduced to the site root (`rss.arxiv.org/rss/cs.AI` →
  `arxiv.org/list/cs.AI`), and profile/channel URLs are kept as they are; a
  handful of coarse roots (Sequoia, TechCrunch category, DeepMind blog, …) are
  pinned in the seeds.
- Source avatars throughout the workbench: every source's icon (exported from
  the AI-Signal production image store, favicon or channel picture fetched for
  the ones it lacked) ships under `web/public/logos/sources/` and is recorded
  as `sources.config.logo`; 125 of 129 seeded sources have one (four sites —
  legalreader, rdi.berkeley.edu, ict.go.ke, alignmentforum — expose no
  fetchable icon and keep the letter tile). The snapshot carries it on source
  rows, articles and daily source pills. The 推送 page's
  Feishu/DingTalk/WeCom logos now use relative paths (they were absolute
  `/logos/…`, which 404s when the workbench is served from `/app/`).
- The 25 platform pins from the workbench review are baked into
  `seeds/sources.full.json` (11 公众号, 9 播客, 5 论文), so a fresh full seed
  reproduces the classification exactly (verified against the live database,
  113/113 match). The workbench's 手动分类 table was removed once the review
  was done; `POST /api/sources/{id}/platform` and `app.cli sources platform`
  remain for future corrections.
- A demo install reached over the loopback interface skips the admin token for
  writes: the auto-generated token now only guards docker, LAN and real
  deployments, so the local workbench's switches and 手动分类 buttons save on
  the first click. An explicitly configured `ADMIN_TOKEN` is still enforced
  everywhere, and remote clients keep the bearer-token flow.
- Manual platform classification for sources: `POST /api/sources/{id}/platform`
  pins a source to one of the eight platform groups (or clears the pin back to
  the URL/type guess) via `sources.config.platform`, which the snapshot already
  honours everywhere; `GET /api/sources` now carries `platform`,
  `platform_auto` and `platform_override`. `app.cli sources platform` lists
  every source by group and pins/releases with `--set ID=PLATFORM` /
  `--clear ID`. The workbench's 订阅 board gains a 手动分类 table: one row per
  source with 自动 / 平台 buttons that save on click and re-group the flow view;
  a refused write (missing admin token) opens an inline token field and retries
  the same classification once it is saved.
- The workbench's frontend source is vendored in `web/` (React 19 + Vite, with
  the package lock): `make web-app` builds it from there and runs `npm ci`
  first when `node_modules` is missing, so a clone can rebuild `site/app`
  without an external project. `npm run dev` proxies `/api` to :8080 and
  `/data` to :8000.
- Subscription switches behind the workbench, persisted server-side: sources use
  `sources.enabled` (individually or a whole platform at once) and channels use
  `channels.status`, so pausing a channel keeps its memberships. `GET /api/subscriptions`
  reads them; the write endpoints require `ADMIN_TOKEN`.
- A delivery panel: per-channel config in `delivery_config`, one row per send in
  `delivery_logs`, masked secrets that survive an empty resubmit, test sends, a manual
  push and a send log (`GET /api/delivery`, `/api/delivery/logs`,
  `POST /api/delivery/{channel}/config|test`, `POST /api/delivery/push`).
- Channel configs now take effect from the panel: Feishu reads App ID / Secret / chat_id,
  DingTalk signs its webhook when a secret is set, and the generic webhook sends a Bearer
  token.
- The snapshot's `delivery` block reads the database (secrets masked) and carries each
  channel's last send, so the workbench shows the persisted state offline.
- The API app mounts the generated site on the same origin when it exists, so the
  workbench at `/app/` can write to `/api` without a proxy.
- A left sidebar on every generated page (`app/site.py`, `app/frontend/sidebar.js` / `.css`):
  the menu (Signals, Sources, Channels, Briefs, API / MCP) with counts from the database,
  Rolls (the channels), the lab queue (the two most recently updated sources, with progress
  rings), and the "Load a new roll" call to action.
- The rail collapses to an 88 px icon column (remembered per browser), narrows below 1180 px,
  and becomes a drawer on phones and portrait tablets. Tooltips name a collapsed row's
  destination; `N` toggles the rail, `S` the drawer, `Esc` closes it.
- The pages' content moves into a `.shell` grid so the main column reflows with the rail
  instead of sitting under it; a page's text box keeps its width either way.
- `tests/test_sidebar.py`: the rail is on every page, carries the counts and the queue, and
  marks the current page.

### Changed

- The top bar keeps only the brand (and, on phones, the menu button): navigation lives in
  the sidebar, and the tab row would otherwise duplicate it.

### Fixed

- Replayed scoring writes no longer crash: `Database.insert(..., ignore_duplicate=True)`
  treats a primary-key collision as a no-op (SQLite `IntegrityError` / MySQL 1062),
  and both score writers use it. `signal_scores.score_id` was already the primary
  key, so a demo run replayed with the same `run_id` used to raise
  `UNIQUE constraint failed: signal_scores.score_id` on SQLite (and would fail
  under strict constraints elsewhere); it now reuses the existing row. The default
  stays strict, so genuine duplicate-key bugs still surface.
- Duplicate detection no longer swallows other constraint failures. SQLite
  raises `IntegrityError` for NOT NULL, CHECK and foreign-key violations too,
  so treating the whole type as "already inserted" silently dropped those rows
  with no error and no log line. `_is_duplicate_error` now requires a SQLite
  message of the form `UNIQUE constraint failed: …` / `PRIMARY KEY`, and keeps
  MySQL error 1062; every other `IntegrityError` is re-raised.
- The robots cache counters are scoped to the cached path. Onboarding *probe*
  intentionally reads robots.txt fresh (it decides whether a source may be
  added at all, and sharing the 24h cache would collapse it into the save-time
  check in `agent.save_candidate`), so its fetches were never counted. The
  behaviour is unchanged; `cache_stats()` now returns `scope: "collection"`,
  `probe.py` records why it bypasses the cache, and a test locks it in.
- Container timezone coverage: the Docker image runs with `TZ=UTC`, so
  `tests/test_timezone_utc.py` re-runs the scheduling, day-key and snapshot-date
  paths in a child process with `TZ=UTC` and asserts the configured zone still
  decides. The snapshot test freezes the clock at 17:00 UTC (01:00 the next day
  in Shanghai) so a system-timezone fallback cannot pass. Also fixed
  `test_sqlite_url_relative_and_absolute`, which compared a path suffix against
  `/` and so always failed on Windows.
- `prompt_version()` now hashes the user-message template too. It already used a
  content hash of the system prompt, so editing the rubric re-scored as intended,
  but the user message was an f-string inside `build_messages`: renaming a field,
  reordering them or changing the 6000-char body cap changed what the model saw
  without changing the version, leaving old scores in place. The template and cap
  are now named constants folded into the hash; the rendered message is
  byte-identical to before.
- `/api/daily` has a latency budget now: `scripts/bench-daily.py` times the
  endpoint in-process against a real database and exits non-zero when P95
  misses 500ms (audit target). A regression test pins the query count instead
  of wall-clock time, so a return to per-item queries fails in CI; measured
  14.2ms P50 / 18.0ms P95 on a seeded SQLite database.
- The OpenAPI document now lists every MCP tool. `mcp_openapi()` builds one
  `POST /mcp/tools/<name>` path per entry of `tool_definitions()`, carrying the
  tool's `inputSchema` as the JSON-RPC `arguments` body, and `create_app`
  installs it into FastAPI's generated schema, so `/docs` and `/openapi.json`
  show the same tools the server serves. Generated from the tool list, so a new
  tool cannot be left out of the spec.
- Schema migrations are recorded instead of re-tried blindly. `init_schema` used
  to run every `ALTER TABLE` on every start and swallow "duplicate column", so
  there was no record of what had been applied and no way to tell a skipped
  migration from a broken one. `apply_migrations()` now skips entries already
  marked in `schema_meta` as `migration:<table>.<column>`, adopts an existing
  column (a database older than the bookkeeping) without error, and lets any
  other failure abort startup. `SCHEMA_VERSION` is unchanged.

- 播客音频恢复：dev 的阅读视图此前完全没有 `audio` 字段，前端只能回落请求
  `/api/audio`，而且该接口把直链音频当 HTML 解析。现在视图直接取采集记录
  `媒体资源.audio` 里的 enclosure 与时长（记录里的 JSON 多包了一层也能正确
  解析），喜马拉雅 `jt=` 跳转地址会还原成真实 CDN 文件；`/api/audio` 对直链
  音频和 `audio/*` 响应直接返回地址。Pages 镜像在烘焙阅读视图时会对仍缺音频
  的播客调用一次该接口补齐，静态站因此可以直接播放（`<audio>` 不经过 `/api`）。
- AI 热点不再把抓取时间当成发布时间：Anthropic 的列表卡读取真实的
  `<time>`，Cohere 这类把日期写在标题尾部的卡片会解析标题日期，缺日期
  的卡片会被丢弃，重复入库时也会用源站日期修正旧记录；
  热点簇增加 36 小时时效门槛，前端再过滤一次以免陈旧条目占据榜单。
- 标题翻译保护 Claude / GPT / Gemini / Qwen 等模型与公司原名，并拒绝把
  `Claude Haiku` 显示成“克劳德俳句”这类丢失专名的译文。
- GitHub Pages 的 AI 概念股直接读取腾讯财经公开行情与分时接口，静态站不再
  依赖不存在的 `/api/stocks`；自托管实例仍保留 API 回退。
- 美股走势改用东方财富公开分钟线补齐（腾讯行情仍提供报价），拿不到真实
  序列时显示“暂无走势”，不再用昨收和现价画出误导性的直线；侧栏底部的
  GitHub Star 入口恢复，并在窄栏模式下自动收起文字。
- 新增 `date_policy` / `title_exclude_regex`：信源可选择 `strict`，让无真实日期
  的条目按 30 天前处理，避免旧文章冒充新内容；RSS 采集支持按标题正则剔除误收
  或过期条目。
  RSS 采集支持按标题正则剔除误收或过期条目。
- The article body is located before page furniture is pruned: the container with the most
  prose among `article` / `main` / `.post-content` / `.entry-content` wins, and a layout
  wrapper whose class merely mentions "sidebar" (WordPress' `div.main.right-sidebar`) is no
  longer deleted along with the story. Cookie/consent dialogs, off-canvas menus, newsletter
  boxes and US `.gov` site banners are dropped; a container holding most of the page's text
  is never removed on a class-name match alone.
- Dateline/byline/photo-credit lines no longer open every body of an outlet with the same
  paragraph; paragraphs wrapped in `<div>` (React/Tailwind sites) are read as paragraphs;
  inline spans join without an injected space, so a drop-cap `B</span>y` stays one word.
- Sources can pin the body with `content_selector` / `content_remove` in their seed config,
  falling back to the generic rules when a selector goes stale; `signals.extract_rev`
  re-fetches bodies built by older extraction rules on the next run.
- 19 web sources that only collected through Jina (unreachable from the Pages runner) now
  collect from their static list pages via `html_list` or an RSS/Atom feed. `html_list`
  gains regex `link_path_include` / `link_path_exclude` (a bare string is one pattern),
  anchor-card tiles, `title_exclude_regex`, date/decorative-punctuation cleanup in titles,
  duplicate-URL dropping, and a short-title guard. `scripts/audit-bodies.py` audits every
  web source's extracted body (length, noise share, duplicate openings, fetch retries).

## [0.1.0] - 2026-11-24

Initial pre-release skeleton.

### Added

- Offline demo mode: synthetic signals, three example channels, daily brief and static site.
- Portable SQLite / MySQL storage layer with a single schema file.
- SSRF-safe fetcher: scheme/port allow-list, public-IP validation, pinned connections,
  per-hop redirect validation, size/time/redirect caps.
- Collectors: RSS/Atom, public JSON lists, CSS-described HTML lists, sitemaps.
- URL/guid/title dedupe with unique keys and idempotent writes.
- Rule-based taxonomy: topics, entities, regions, evidence, relevance; optional OpenAI-compatible
  LLM enrichment that degrades gracefully.
- Channel engine: dedicated sources, OR-ed include rules, AND-ed conditions, exclusions, region
  gates, `requireInclude` gates, explainable `matchedVia`.
- Daily/weekly briefs (Markdown + HTML), static site, RSS feed.
- REST API with structured filters, stats and briefs; OpenAPI docs.
- Read-only MCP server (stdio + `POST /mcp`) with 10 tools.
- Source onboarding agent: robots.txt, probing, trial runs, license confirmation, disabled-by-default
  saves.
- robots.txt enforced for probing, saving and every collection run (no override).
- Example sources re-curated to 20 public feeds on 2026-11-25; all checked against robots.txt.
  DeepMind, Microsoft and NIST point at working official topic feeds.
- Configurable `SOURCES_FILE` / `CHANNELS_FILE` / `DATA_FILE` for private source profiles kept out of git.
- Optional Feishu card delivery (self-built app required).
- `doctor` self-check and `job_runs` records.
- Channel evaluation script with precision/recall/noise reporting.
- Jina Reader collector for JS/anti-bot list pages, with optional `JINA_API_KEY` (BYO key; anonymous is rate-limited).
- Direct HTML site parser for Zhipu research; Qwen uses its official blog RSS as an alternate URL.
- Official X API v2 and YouTube Data API v3 collectors (metadata, titles and links only; BYO credentials).
- Optional Playwright browser collector for JS list pages, with raw-HTML fallback and a request-level SSRF guard.
- Per-source RSS fetch limits (`config.max_bytes` / `config.timeout`) for large podcast feeds and slow hosts.
- Local-first source workbench at `sources.html`: browser-only draft editing, bulk enable/disable, import/export,
  original-website links (with `config.website` for podcast platform feeds), and dependency guidance
  (X / YouTube / Jina / Playwright) with key-free alternatives where available.
- Source seeding now honors `enabled: false` for newly inserted sources.
- `sources apply` with dry-run/prune/keep-enabled, OPML import, and source health reporting.
- Local-first Channel Studio at `channels.html`: channel/rule editing, sample-signal rule test, and seed export.
- Generic Webhook and SMTP email delivery alongside optional Feishu; `deliver` CLI and worker wiring.
- 113-source full example profile (`seeds/*.full.json`) with `make demo-full`.
- Bounded worker retries and a Docker demo smoke job in CI.
- 102 offline tests covering SSRF, robots, channels, pipeline, API, MCP, onboarding, site output, workbenches, delivery, Jina, platform APIs and browser rendering.
- Documentation: install, sources, channels, onboarding agent, Feishu, architecture, legal gate.

### Known limitations

- No schema migrations in 0.1.x.
- No remote admin UI; onboarding is CLI/API, plus a local-only browser draft workbench (`sources.html`).
- MCP remote/hosted provider is not implemented.
- Example source URLs must be reviewed per deployment.
- HTML onboarding cannot handle JS-rendered pages, logins, captchas or anti-bot pages.
