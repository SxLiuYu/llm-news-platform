import {
  useEffect,
  useMemo,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { motion } from "motion/react";
import type { BoardPage } from "../content";
import { buildTimelineDays, dayStamp } from "../lib/modelTimeline";
import { isDomesticCreator } from "../lib/leaderboard";
import { BookmarkButton } from "./BookmarkButton";
import { ModelCompare } from "./ModelCompare";
import "./ProductionBoard.css";
import "./Timeline.css";
import s from "./InsightsBoard.module.css";

type PageKey = BoardPage;
type Source = {
  source?: string;
  sourceUrl?: string;
  updatedAt?: string;
  generatedAt?: string;
  error?: string;
};
type Model = {
  id?: string;
  rank?: number;
  slug?: string;
  name: string;
  label?: string;
  variant?: string;
  tag?: string;
  creator?: string;
  logoDomain?: string;
  logoSrc?: string;
  url: string;
  intelligence: number | null;
  coding?: number | null;
  math?: number | null;
  speed?: number | null;
  price?: number | null;
  latency?: number | null;
  context?: string | number | null;
  params?: number | null;
};
type ModelBoard = Source & {
  key?: string;
  label?: string;
  note?: string;
  models: Model[];
  buckets?: ModelBoard[];
};
type HFItem = {
  repo: string;
  name: string;
  owner: string;
  url: string;
  trending?: number;
  likes?: number;
  downloads?: number;
  task?: string;
  task_zh?: string;
  createdAt?: string;
  avatarSrc?: string;
  logoSrc?: string;
  emoji?: string;
  live?: boolean;
};
type HFSection = Source & { key: string; label: string; items: HFItem[] };
type Dashboard = Source & {
  leaderboard?: ModelBoard;
  hfTrending?: Source & { sections: HFSection[] };
};
type BenchmarkRow = {
  rank?: number | string;
  name: string;
  modelId?: string;
  value: number | string;
  paramsB?: number | null;
  url: string;
  logoSrc?: string;
};
type Benchmark = Source & {
  key: string;
  name: string;
  metric: string;
  rows: BenchmarkRow[];
};
type Repo = {
  name: string;
  url: string;
  description: string;
  descriptionCn?: string;
  language?: string;
  stars: number;
  forks: number;
  periodStars: number;
  avatarUrl?: string;
  avatarSrc?: string;
  logoSrc?: string;
  contributors?: string[];
};
type HfPeriod = Source & {
  key: string;
  name: string;
  items: HFItem[];
  period?: string;
};
type Funding = {
  company: string;
  date: string;
  round: string;
  amountUsd: number | null;
  amountDisplay?: string;
  investors?: string[];
  sector?: string;
  industry?: string;
  description?: string;
  descriptionCn?: string;
  url: string;
  logoUrl?: string;
  logoSrc?: string;
  website?: string;
  hq?: string;
};
type HistoryPoint = { date: string; close: number; volume?: number };
type History = {
  series?: Record<string, HistoryPoint[]>;
  intraday?: Record<
    string,
    { date: string; points: { time: string; price: number }[] }
  >;
};
type LiveBenchSuite = {
  key: string;
  label: string;
  name: string;
  weight?: number | null;
  tasks?: number;
  parts?: { name?: string; gloss?: string; tasks?: number }[];
};
type LiveBenchRow = {
  rank: number;
  name: string;
  modelId?: string;
  value: number;
  scores: Record<string, string | number | null>;
  url?: string;
};
type LiveBench = Source & {
  key?: string;
  name?: string;
  metric?: string;
  release?: string;
  releases?: string[];
  suites?: LiveBenchSuite[];
  rows: LiveBenchRow[];
};
type Industry = Source & {
  benchmarks?: Benchmark[];
  livebench?: LiveBench;
  github?: Source & {
    periods: (Source & { key: string; name: string; rows: Repo[] })[];
  };
  funding?: Source & { provider?: string; items: Funding[] };
  hfNew?: Source & {
    periods: { key: string; label: string; periods: HfPeriod[] }[];
  };
  marketHistory?: History;
  hfAvatars?: Record<string, string>;
};
type Product = {
  id: string;
  group?: string;
  name: string;
  company: string;
  category: string;
  summary: string;
  summary_zh?: string;
  url: string;
  tags?: string[];
  status?: string;
  priceLabel?: string;
  availability?: string;
  verifiedAt?: string;
  image?: string;
  imageSrc?: string;
  sources?: {
    name?: string;
    url?: string;
    verificationStatus?: string;
    typeLabel?: string;
    note?: string;
  }[];
};
type Products = Source & {
  sourceWeek?: string;
  primarySource?: { week?: number; label?: string; capturedAt?: string };
  products?: Product[];
  methodology?: { ordering?: string; ranking?: string };
};
type TimelineTopic = { id: string; label?: string; label_zh?: string };
type TimelineEntry = {
  date: string;
  title: string;
  title_zh?: string;
  summary?: string;
  summary_zh?: string;
  url: string;
  source: string;
  kind: "news" | "hf";
  detail?: string;
  content_type?: string;
  content_type_label?: string;
  topics?: TimelineTopic[];
};
type Timeline = {
  items: TimelineEntry[];
  count: number;
  days: number;
  limit?: number;
  generated_at?: string;
};
type ModelsBoard = {
  fresh: HFItem[];
  trending: HFItem[];
  days: number;
  source_url?: string;
  generated_at?: string;
};

const EXT = { target: "_blank", rel: "noreferrer" };
const compact = new Intl.NumberFormat("zh-CN", {
  notation: "compact",
  maximumFractionDigits: 1,
});
const dateText = (value?: string) => (value ? value.slice(0, 10) : "—");
const numText = (value: number | string | null | undefined, digits = 1) => {
  const n = Number(value);
  return Number.isFinite(n)
    ? n.toLocaleString("zh-CN", { maximumFractionDigits: digits })
    : "—";
};

/** The four board payloads the API serves, and their baked files for a static host. */
const STATIC_BOARDS: Record<string, string> = {
  "/api/boards/dashboard": "dashboard",
  "/api/boards/industry": "industry",
  "/api/products": "products",
  "/api/hardware": "hardware",
};
const BOARD_LOGOS = {
  aa: "assets/board-logos/artificialanalysis.ai.png",
  github: "assets/board-logos/github.com.svg",
  huggingFace: "assets/board-logos/huggingface.co.svg",
};

async function loadBoard<T>(url: string, signal: AbortSignal): Promise<T> {
  try {
    const response = await fetch(url, { signal, cache: "no-store" });
    if (response.ok) return (await response.json()) as T;
  } catch (error) {
    if (signal.aborted) throw error;
  }
  const name = STATIC_BOARDS[url];
  if (name) {
    for (const path of [
      `./data/boards/${name}.json`,
      `../data/boards/${name}.json`,
    ]) {
      const response = await fetch(path, { signal, cache: "no-store" });
      if (response.ok) return (await response.json()) as T;
    }
  }
  throw new Error("数据暂不可用");
}

function useApi<T>(url: string) {
  const [state, setState] = useState<{
    data: T | null;
    loading: boolean;
    error: string;
  }>({ data: null, loading: true, error: "" });
  useEffect(() => {
    // an empty url means this page does not need the payload: nothing to fetch
    if (!url) {
      setState({ data: null, loading: false, error: "" });
      return;
    }
    const controller = new AbortController();
    loadBoard<T>(url, controller.signal)
      .then((data) => setState({ data, loading: false, error: "" }))
      .catch(
        (error) =>
          !controller.signal.aborted &&
          setState({
            data: null,
            loading: false,
            error: String(error?.message || error),
          }),
      );
    return () => controller.abort();
  }, [url]);
  return state;
}

function Mark({
  src,
  label,
  className = "",
  fallbackSrc,
}: {
  src?: string;
  label: string;
  className?: string;
  fallbackSrc?: string;
}) {
  const [current, setCurrent] = useState(src);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setCurrent(src);
    setFailed(false);
  }, [src]);
  const onError = () => {
    if (fallbackSrc && current !== fallbackSrc) setCurrent(fallbackSrc);
    else setFailed(true);
  };
  return (
    <span className={`industry-mini-logo ${className}`.trim()}>
      {current && !failed ? (
        <img
          src={current}
          alt={`${label} 标志`}
          loading="lazy"
          onError={onError}
        />
      ) : (
        <span className="industry-logo-fallback">
          {label.slice(0, 2).toUpperCase()}
        </span>
      )}
    </span>
  );
}
/** A card-head logo that falls back to its initials where the icon proxy has no egress. */
function HeadLogo({ src, label }: { src: string; label: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <span>{label}</span>;
  return (
    <img
      src={src}
      alt={`${label} 标志`}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
}
function CardHead({
  brand,
  title,
  note,
  href,
  logo,
  children,
}: {
  brand: string;
  title: string;
  note: string;
  href?: string;
  logo?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="industry-card-head">
      <div className="industry-head-brand">
        <span
          className={`industry-head-logo ${typeof logo === "string" ? "emoji" : ""}`}
        >
          {logo ?? brand.slice(0, 1)}
        </span>
        <div>
          <h2>
            {href ? (
              <a href={href} {...EXT}>
                {title}
              </a>
            ) : (
              title
            )}
          </h2>
          <p>{note}</p>
        </div>
      </div>
      {children && <div className="industry-head-side">{children}</div>}
    </div>
  );
}
function Tabs<T extends string>({
  items,
  value,
  onChange,
  label,
  className = "industry-tabs",
}: {
  items: [T, string][];
  value: T;
  onChange: (v: T) => void;
  label?: string;
  className?: string;
}) {
  return (
    <div className={className} role="tablist" aria-label={label}>
      {items.map(([key, text]) => (
        <button
          type="button"
          role="tab"
          aria-selected={value === key}
          className={value === key ? "on" : ""}
          onClick={() => onChange(key)}
          key={key}
        >
          {text}
        </button>
      ))}
    </div>
  );
}
function RankRow({
  rank,
  href,
  logo,
  title,
  value,
  ratio,
  color,
  meta,
}: {
  rank: number;
  href: string;
  logo?: ReactNode;
  title: string;
  value: ReactNode;
  ratio: number;
  color?: string;
  meta?: string;
}) {
  return (
    <motion.a
      whileHover={{ x: 3 }}
      transition={{ type: "spring", stiffness: 380, damping: 30 }}
      className="industry-rank-row"
      href={href}
      {...EXT}
    >
      <span className="industry-rank-number">
        {String(rank).padStart(2, "0")}
      </span>
      <span className="industry-rank-model">
        {logo}
        <span className="industry-rank-model-name">{title}</span>
      </span>
      <span className="industry-rank-track">
        <motion.span
          className="industry-rank-fill"
          initial={{ clipPath: "inset(0 100% 0 0)" }}
          animate={{ clipPath: "inset(0 0 0 0)" }}
          transition={{ duration: 0.62, ease: [0.22, 1, 0.36, 1] }}
          style={
            {
              width: `${Math.max(2, Math.min(100, ratio * 100))}%`,
              "--bar": color,
            } as CSSProperties
          }
          title={meta}
        >
          {value}
        </motion.span>
      </span>
    </motion.a>
  );
}
const BAR_COLORS: Record<string, string> = {
  anthropic: "#cc785c",
  openai: "#10a37f",
  google: "#4285f4",
  meta: "#0866ff",
  "meta-models": "#0866ff",
  facebook: "#0866ff",
  nvidia: "#76b900",
  microsoft: "#0f83c9",
  deepseek: "#4d6bfe",
  "deepseek-ai": "#4d6bfe",
  qwen: "#615ced",
  alibaba: "#ff6a00",
  moonshotai: "#7c5cff",
  minimaxai: "#e8553f",
  "zai-org": "#1a6dff",
  mistralai: "#fa520f",
  tencent: "#0a84ff",
  xiaomi: "#ff6900",
  openbmb: "#0e7490",
  internlm: "#0e7490",
  allenai: "#0e7490",
};
const FALLBACK_BAR_COLORS = [
  "#8b5cf6",
  "#e5484d",
  "#f59e0b",
  "#0e93b8",
  "#c026d3",
  "#65a30d",
  "#475569",
  "#d97706",
  "#0891b2",
  "#be185d",
];
/** One stable hue per vendor: the same family keeps its color on every tab. */
function barColor(entity?: string) {
  const key = (entity || "").trim().toLowerCase();
  if (BAR_COLORS[key]) return BAR_COLORS[key];
  let hash = 5381;
  for (const char of key) hash = ((hash << 5) + hash + char.charCodeAt(0)) >>> 0;
  return FALLBACK_BAR_COLORS[hash % FALLBACK_BAR_COLORS.length];
}

/**
 * LiveBench 2.0: the board's main ranking. Every release is a new set of
 * questions, so the card leads with when the questions last changed and lets
 * the reader switch between the overall score and each suite.
 */
function LiveBenchCard({ board }: { board?: LiveBench }) {
  const [suite, setSuite] = useState("overall");
  const [domesticOnly, setDomesticOnly] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const suites = board?.suites ?? [];
  const current = suites.find((item) => item.key === suite);
  const creator = (name: string) =>
    name.startsWith("claude") ? "Anthropic"
    : name.startsWith("gpt") || name.startsWith("o") ? "OpenAI"
    : name.startsWith("gemini") ? "Google"
    : name.startsWith("deepseek") ? "DeepSeek"
    : name.startsWith("qwen") ? "Alibaba"
    : name.startsWith("kimi") || name.startsWith("moonshot") ? "Moonshot"
    : name.startsWith("glm") ? "Z.ai"
    : name.startsWith("minimax") ? "MiniMax"
    : name.split("-")[0];
  const allRows = (board?.rows ?? [])
    .filter((row) => {
      const value = suite === "overall" ? row.value : row.scores?.[suite];
      return value != null && value !== "" && Number.isFinite(Number(value));
    })
    .sort((a, b) => Number(suite === "overall" ? b.value : b.scores?.[suite]) - Number(suite === "overall" ? a.value : a.scores?.[suite]));
  const domesticCount = allRows.filter((row) => isDomesticCreator(creator(row.name))).length;
  const rows = domesticOnly
    ? allRows.filter((row) => isDomesticCreator(creator(row.name)))
    : allRows;
  const visibleRows = showAll ? rows : rows.slice(0, 20);
  const max = Math.max(...rows.map((row) => Number(suite === "overall" ? row.value : row.scores?.[suite])), 1);
  const totalTasks = suites.reduce((sum, item) => sum + (item.tasks ?? 0), 0);
  if (!board?.rows?.length) {
    return (
      <section id="lb" className="industry-card" data-brand="livebench" style={{ gridColumn: "span 12" }}>
        <CardHead brand="LB" title="LiveBench 2.0" note="题目定期更换的模型榜单" />
        <div className="industry-rank-empty">
          {board?.error ? `LiveBench 暂不可用：${board.error}` : "LiveBench 尚未采集，等待下一次定时刷新"}
        </div>
      </section>
    );
  }
  return (
    <section id="lb" className="industry-card" data-brand="livebench" style={{ gridColumn: "span 12" }}>
      <CardHead
        brand="LB"
        title="LiveBench 2.0"
        note={`题目更新于 ${board.release ?? "—"} · ${suites.length} 个类别 · 共 ${totalTasks} 道题 · ${allRows.length} 个模型`}
        href={board.sourceUrl}
      >
        <Tabs
          label="LiveBench 类别"
          value={suite}
          onChange={setSuite}
          items={[
            ["overall", "综合"],
            ...suites.map((item) => [item.key, item.label] as [string, string]),
          ]}
        />
      </CardHead>
      <div className="industry-livebench-meta">
        <span>
          综合分按官方权重计算：
          {suites
            .filter((item) => item.weight)
            .map((item) => `${item.label} ×${item.weight}`)
            .join("、")}
        </span>
        {current && (
          <span>
            {current.label}：{current.tasks ?? "—"} 道题
            {current.parts?.length ? `，含 ${current.parts.map((part) => part.name).join("、")}` : ""}
          </span>
        )}
        {board.releases?.length ? (
          <span>历次题目发布：{board.releases.join("、")}</span>
        ) : null}
        {board.error ? <span className="is-error">{board.error}</span> : null}
      </div>
      <div className={s.rankQuick}>
        <button
          type="button"
          className={`${s.rankPill} ${domesticOnly ? s.rankPillOn : ""}`}
          aria-pressed={domesticOnly}
          onClick={() => setDomesticOnly((value) => !value)}
        >
          国产模型
        </button>
        <span className={s.rankNote}>
          {domesticOnly
            ? `国产模型 ${rows.length} / ${allRows.length} 个`
            : `全部 ${allRows.length} 个模型 · 国产 ${domesticCount} 个`}
        </span>
        {rows.length > 20 && (
          <button
            type="button"
            className={s.rankMore}
            onClick={() => setShowAll((value) => !value)}
          >
            {showAll ? "收起" : `显示全部 ${rows.length} 个`}
          </button>
        )}
      </div>
      <div className="industry-aa-plot">
        <div className="industry-aa-plot-inner">
          {visibleRows.map((row, index) => {
            const org = creator(row.name);
            const value = suite === "overall" ? row.value : row.scores?.[suite];
            return (
              <RankRow
                key={`${suite}-${row.modelId || row.name}`}
                rank={row.rank ?? index + 1}
                href={row.url || board.sourceUrl || ""}
                logo={<Mark label={org} />}
                title={row.name}
                value={`${numText(value)}%`}
                ratio={Number(value) / max}
                color={barColor(org)}
                meta={`${org} · ${current?.label ?? "综合"} ${numText(value)}%`}
              />
            );
          })}
          {!rows.length && <div className="industry-rank-empty">该类别暂无成绩</div>}
        </div>
      </div>
      <div className="industry-card-foot">
        来源：LiveBench（livebench.ai）。每次发布换一套新题，成绩是单次运行的平均任务得分（0–100），未测出的任务记
        0 分。综合分只计入官方给了权重的类别；推理、浏览器、数据分析、研究四类只单独列分。
      </div>
    </section>
  );
}

function RanksPage({
  dashboard,
  industry,
}: {
  dashboard: Dashboard;
  industry: Industry;
}) {
  const [benchmarkKey, setBenchmarkKey] = useState("swe");
  const [size, setSize] = useState("all");
  const root = dashboard.leaderboard;
  const benchmark =
    industry.benchmarks?.find((item) => item.key === benchmarkKey) ??
    industry.benchmarks?.[0];
  const benchRows = (benchmark?.rows ?? []).filter(
    (row) =>
      size === "all" ||
      (Number(row.paramsB) >= 0 && Number(row.paramsB) < Number(size)),
  );
  const updated = dateText(
    root?.updatedAt || industry.livebench?.updatedAt || benchmark?.updatedAt || industry.generatedAt,
  );
  return (
    <div className="industry-grid is-models">
      <section
        className={`industry-card ${s.rankHero}`}
        data-brand="ranks-head"
        style={{ gridColumn: "span 12" }}
      >
        <div className={s.rankHeroTop}>
          <div>
            <span className={s.rankKicker}>模型榜</span>
            <h1 className={s.rankTitle}>大模型排行榜</h1>
            <p className={s.rankLead}>
              只采信第三方实测与公开榜单：LiveBench 2.0 换题榜、Artificial Analysis 固定题库、SWE-bench / HLE 参考基准。价格不参与排名。
            </p>
          </div>
          <div className={s.rankHeroMeta}>
            <span>3 个榜单</span>
            <span>LiveBench {industry.livebench?.rows?.length ?? 0} 个模型</span>
            <span>AA {root?.models?.length ?? 0} 个模型</span>
            {updated && <span>更新 {updated}</span>}
          </div>
        </div>
        <nav className={s.rankJumps} aria-label="榜单跳转">
          <a href="#lb">LiveBench 2.0</a>
          <a href="#aa">AA 综合榜</a>
          <a href="#bench">固定基准</a>
        </nav>
      </section>
      <LiveBenchCard board={industry.livebench} />
      <section
        id="aa"
        className="industry-card"
        data-brand="aa"
        style={{ gridColumn: "span 12" }}
      >
        <CardHead
          brand="AA"
          title="Artificial Analysis（固定题库）"
          note={`厂商跑分聚合，题目不轮换 · ${root?.models?.length ?? 0} 个模型 · 数据更新 ${dateText(root?.updatedAt)}`}
          href={root?.sourceUrl}
          logo={<HeadLogo src={BOARD_LOGOS.aa} label="AA" />}
        />
        <ModelCompare board={root} />
        <div className="industry-card-foot">
          来源：Artificial
          Analysis。智能指数为综合分（分），编码指数取 FrontierCode-AA 2.0 与 Terminal-Bench 4.1
          的平均值；仅有智能指数的模型在编码列显示 —。价格为美元（$），速度为 tokens/s，首响为秒（s），上下文为 token
          数；缺失值均显示 —。小模型、微型子榜来自烘焙快照。同一厂商共用一种颜色。
        </div>
      </section>
      <section
        id="bench"
        className="industry-card"
        data-brand="benchmark"
        style={{ gridColumn: "span 12" }}
      >
        <CardHead
          brand="HF"
          title="固定基准（参考）"
          note={`SWE-bench 与 HLE，题库固定 · 数据更新 ${dateText(benchmark?.updatedAt)}`}
          href={benchmark?.sourceUrl}
          logo={
            <HeadLogo src={BOARD_LOGOS.huggingFace} label="HF" />
          }
        />
        <div className="industry-control is-compact">
          <label className="industry-compact-field">
            <span>基准</span>
            <select
              value={benchmarkKey}
              onChange={(e) => setBenchmarkKey(e.target.value)}
            >
              {(industry.benchmarks ?? []).map((item) => (
                <option value={item.key} key={item.key}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <label className="industry-compact-field">
            <span>参数</span>
            <select value={size} onChange={(e) => setSize(e.target.value)}>
              <option value="all">全部</option>
              <option value="1">&lt;1B</option>
              <option value="3">&lt;3B</option>
              <option value="6">&lt;6B</option>
              <option value="12">&lt;12B</option>
              <option value="32">&lt;32B</option>
              <option value="128">&lt;128B</option>
              <option value="500">&lt;500B</option>
            </select>
          </label>
          <span className="industry-compact-hint">{benchmark?.metric}</span>
        </div>
        <div className="industry-aa-plot">
          <div className="industry-aa-plot-inner">
            {benchRows.slice(0, 12).map((row, index) => {
              const org = row.modelId?.split("/")[0] || row.name;
              return (
                <RankRow
                  key={`${row.name}-${index}`}
                  rank={index + 1}
                  href={row.url}
                  logo={<Mark src={row.logoSrc} label={org} />}
                  title={row.name}
                  value={`${numText(row.value)}%`}
                  ratio={Number(row.value) / 100}
                  color={barColor(org)}
                  meta={`${benchmark?.metric || ""} ${row.value}%`}
                />
              );
            })}
            {!benchRows.length && (
              <div className="industry-rank-empty">该参数范围内暂无评测数据</div>
            )}
          </div>
        </div>
        <div className="industry-card-foot">
          分数保留发布方原始口径；参数未知的模型仅在“全部”筛选中展示。
        </div>
      </section>
      <section
        className="industry-card"
        data-brand="ranks-guide"
        style={{ gridColumn: "span 12" }}
      >
        <CardHead brand="读" title="如何看这张榜" note="口径与使用说明" />
        <div className={s.guideGrid}>
          <div className={s.guideItem}>
            <strong>LiveBench 2.0</strong>
            <p>每次发布换一套新题，适合看模型在当前新题上的能力；综合分按官方权重计算，未测项记 0 分。</p>
          </div>
          <div className={s.guideItem}>
            <strong>AA 固定题库</strong>
            <p>题目固定、厂商跑分聚合，适合横向看能力与价格；小模型、微型子榜来自烘焙快照。</p>
          </div>
          <div className={s.guideItem}>
            <strong>SWE-bench / HLE</strong>
            <p>固定参考基准，分数保留发布方原始口径；参数未知的模型只在“全部”筛选中出现。</p>
          </div>
          <div className={s.guideItem}>
            <strong>怎么读</strong>
            <p>分差约 3 分内，换一组评测可能换位；价格不参与排序；筛选和排序不改变原始名次。</p>
          </div>
        </div>
      </section>
    </div>
  );
}

/** 时间线: when each model came out, on its own board. */
function TimelinePage() {
  const [limit, setLimit] = useState(60);
  const timeline = useApi<Timeline>(`/api/insights/timeline?limit=${limit}`);
  const [kind, setKind] = useState<"all" | "news" | "hf">("all");
  const loaded = timeline.data?.items ?? [];
  const items = loaded.filter(
    (item) => kind === "all" || item.kind === kind,
  );
  const total = timeline.data?.count ?? 0;
  const hasMore = loaded.length < total && limit < 200;
  return (
    <div className="industry-grid is-models">
      <section
        className="industry-card"
        data-brand="timeline"
        style={{ gridColumn: "span 12" }}
      >
        <CardHead
          brand="新"
          title="模型发布时间线"
          note={`近 ${timeline.data?.days ?? 60} 天 · 发布报道与 Hugging Face 新模型 · 共 ${total} 条${loaded.length < total ? `，已加载 ${loaded.length} 条` : ""}`}
        >
          <Tabs
            label="时间线来源"
            value={kind}
            onChange={setKind}
            items={[
              ["all", "全部"],
              ["news", "发布报道"],
              ["hf", "HF 新模型"],
            ]}
          />
        </CardHead>
        <div className="industry-timeline">
          {items.map((item, index) => {
            const summary = item.summary_zh || item.summary || "";
            const originalSummary =
              item.summary && item.summary !== summary ? item.summary : undefined;
            return (
              <div
                className="industry-timeline-row"
                key={`${item.kind}-${item.date}-${item.url}-${index}`}
              >
                <time className="industry-timeline-date">{item.date}</time>
                <span className="industry-timeline-dot" aria-hidden>
                  <i className={item.kind === "hf" ? "is-hf" : ""} />
                </span>
                <div className="industry-timeline-body">
                  <a
                    href={item.url}
                    {...EXT}
                    title={item.title_zh && item.title_zh !== item.title ? item.title : undefined}
                  >
                    {item.title_zh || item.title}
                  </a>
                  {summary && (
                    <p className="industry-timeline-summary" title={originalSummary}>
                      {summary}
                    </p>
                  )}
                  <div className="industry-timeline-meta">
                    <span
                      className={`industry-timeline-tag ${item.kind === "hf" ? "is-hf" : ""}`}
                    >
                      {item.kind === "hf" ? "HF 新模型" : "发布报道"}
                    </span>
                    {(item.topics ?? []).map((topic) => (
                      <span className="industry-timeline-topic" key={topic.id}>
                        {topic.label_zh || topic.label || topic.id}
                      </span>
                    ))}
                    {item.source && <span>{item.source}</span>}
                    {item.detail && <span>{item.detail}</span>}
                    <BookmarkButton
                      item={{
                        id: item.url || `timeline:${item.title}`,
                        title: item.title,
                        title_zh: item.title_zh,
                        url: item.url,
                        source: item.source,
                        date: item.date,
                        kind: item.kind === "hf" ? "model" : "timeline",
                      }}
                    />
                  </div>
                </div>
              </div>
            );
          })}
          {hasMore && (
            <div className="industry-timeline-more">
              <button
                type="button"
                onClick={() => setLimit((value) => Math.min(200, value + 60))}
              >
                加载更多
              </button>
            </div>
          )}
          {timeline.loading && (
            <div className="industry-rank-empty">时间线加载中…</div>
          )}
          {!timeline.loading && !items.length && (
            <div className="industry-rank-empty">
              {timeline.error
                ? `时间线暂不可用：${timeline.error}`
                : "该时间窗内没有识别到发布事件"}
            </div>
          )}
        </div>
        <div className="industry-card-foot">
          新闻按标题里的「发布 / 推出 / 开源 / 上线」等动词叠加模型关键词筛选并去重，链接指向原文；HF
          新模型按仓库创建日期排序。时间线只呈现“什么时候出了什么”，评分见「榜单」。英文报道标题与摘要为机器翻译，原文在悬停提示里；HF
          模型名保留原文。点 ☆ 可把条目存到本机收藏。
        </div>
      </section>
    </div>
  );
}

/** Vertical model timeline for the 模型 page: today at the top, older below.
 *  The 时间线 board shows one flat list; this groups the same feed by day and
 *  draws a continuous rail, so "what shipped when" reads top-down. */
function ModelTimelineCard({ days = 60 }: { days?: number }) {
  const timeline = useApi<Timeline>(`/api/insights/timeline?days=${days}&limit=60`);
  const items = timeline.data?.items ?? [];
  const today = useMemo(() => dayStamp(new Date()), []);
  const groups = useMemo(() => buildTimelineDays(items, today), [items, today]);
  return (
    <section
      className="industry-card"
      data-brand="timeline"
      style={{ gridColumn: "span 12" }}
    >
      <CardHead
        brand="轴"
        title="模型发布年表"
        note={`今天在最上方，向下回溯近 ${timeline.data?.days ?? days} 天 · 共 ${timeline.data?.count ?? 0} 条`}
      />
      <ol className="model-axis">
        {groups.map(({ date, entries, isToday }) => {
          return (
            <li className="model-axis-day" key={date}>
              <div className="model-axis-day-head">
                <time dateTime={date}>{date}</time>
                {isToday && <span className="model-axis-now">今天</span>}
                <span className="model-axis-count">{entries.length} 条</span>
              </div>
              <ul className="model-axis-items">
                {entries.map((item, entryIndex) => {
                  const summary = item.summary_zh || item.summary || "";
                  const originalSummary =
                    item.summary && item.summary !== summary
                      ? item.summary
                      : undefined;
                  return (
                    <li
                      className="model-axis-item"
                      key={`${item.kind}-${item.url}-${entryIndex}`}
                    >
                      <span
                        className={`model-axis-dot ${item.kind === "hf" ? "is-hf" : ""}`}
                        aria-hidden
                      />
                      <div className="model-axis-body">
                        <a
                          href={item.url}
                          {...EXT}
                          title={
                            item.title_zh && item.title_zh !== item.title
                              ? item.title
                              : undefined
                          }
                        >
                          {item.title_zh || item.title}
                        </a>
                        {summary && (
                          <p className="model-axis-summary" title={originalSummary}>
                            {summary}
                          </p>
                        )}
                        <div className="model-axis-meta">
                          <span
                            className={`model-axis-tag ${item.kind === "hf" ? "is-hf" : ""}`}
                          >
                            {item.kind === "hf" ? "HF 新模型" : "发布报道"}
                          </span>
                          {item.source && <span>{item.source}</span>}
                          {item.detail && <span>{item.detail}</span>}
                          <BookmarkButton
                            item={{
                              id: item.url || `model-axis:${item.title}`,
                              title: item.title,
                              title_zh: item.title_zh,
                              url: item.url,
                              source: item.source,
                              date: item.date,
                              kind: item.kind === "hf" ? "model" : "timeline",
                            }}
                          />
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </li>
          );
        })}
        {timeline.loading && (
          <li className="industry-rank-empty">年表加载中…</li>
        )}
        {!timeline.loading && !groups.length && (
          <li className="industry-rank-empty">
            {timeline.error
              ? `年表暂不可用：${timeline.error}`
              : "该时间窗内没有识别到发布事件"}
          </li>
        )}
      </ol>
      <div className="industry-card-foot">
        与「时间线」板块同一份数据：按标题里的发布动词叠加模型关键词筛选并去重，同一型号 7 天内只保留最早的一条。这里按日期分组、今天在最上方；模型名保留原文，英文标题为机器翻译。
      </div>
    </section>
  );
}

/** 模型: Hugging Face's newest releases and its hottest models. */
function ModelsBoardPage() {
  const board = useApi<ModelsBoard>("/api/insights/hf-models");
  const [tab, setTab] = useState<"fresh" | "trending">("fresh");
  const [query, setQuery] = useState("");
  const [task, setTask] = useState("all");
  const [sort, setSort] = useState<
    "default" | "likes" | "downloads" | "created"
  >("default");
  const items = useMemo(
    () =>
      tab === "fresh"
        ? (board.data?.fresh ?? [])
        : (board.data?.trending ?? []),
    [board.data, tab],
  );
  const taskOptions = useMemo(() => {
    const map = new Map<string, string>();
    for (const item of items) {
      const key = item.task || "other";
      if (!map.has(key)) map.set(key, item.task_zh || item.task || "其他");
    }
    return Array.from(map.entries()).sort((a, b) =>
      a[1].localeCompare(b[1], "zh-CN"),
    );
  }, [items]);
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const activeTask =
      task !== "all" && taskOptions.some(([key]) => key === task)
        ? task
        : "all";
    const list = items.filter((item) => {
      if (activeTask !== "all" && (item.task || "other") !== activeTask)
        return false;
      if (!q) return true;
      return [item.repo, item.name, item.owner, item.task, item.task_zh]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(q);
    });
    if (sort === "default") return list;
    return [...list].sort((a, b) => {
      if (sort === "created")
        return (b.createdAt || "").localeCompare(a.createdAt || "");
      if (sort === "likes") return (b.likes ?? 0) - (a.likes ?? 0);
      return (b.downloads ?? 0) - (a.downloads ?? 0);
    });
  }, [items, query, task, taskOptions, sort]);
  const hasFilter = query.trim() !== "" || task !== "all" || sort !== "default";
  const resetFilters = () => {
    setQuery("");
    setTask("all");
    setSort("default");
  };
  return (
    <div className="industry-grid is-ecosystem">
      <section
        className="industry-card"
        data-brand="hf"
        style={{ gridColumn: "span 12" }}
      >
        <CardHead
          brand="HF"
          title="Hugging Face 模型"
          note={`最新发布与社区热度 · 数据更新 ${dateText(board.data?.generated_at)}`}
          href={board.data?.source_url}
          logo={<HeadLogo src={BOARD_LOGOS.huggingFace} label="HF" />}
        />
        <div className="industry-control">
          <Tabs
            label="模型列表"
            value={tab}
            onChange={(next) => {
              setTab(next);
              setTask("all");
            }}
            items={[
              ["fresh", "最新发布"],
              ["trending", "社区热度"],
            ]}
          />
        </div>
        <div className="industry-control is-compact">
          <label className="industry-compact-field">
            <span>任务</span>
            <select
              value={task}
              onChange={(event) => setTask(event.target.value)}
              aria-label="按任务类型筛选"
            >
              <option value="all">全部任务</option>
              {taskOptions.map(([key, label]) => (
                <option value={key} key={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="industry-compact-field">
            <span>排序</span>
            <select
              value={sort}
              onChange={(event) =>
                setSort(event.target.value as typeof sort)
              }
              aria-label="模型排序"
            >
              <option value="default">默认顺序</option>
              <option value="likes">点赞最多</option>
              <option value="downloads">下载最多</option>
              <option value="created">最新创建</option>
            </select>
          </label>
          <input
            className={s.hfSearch}
            type="search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="搜索模型名或组织"
            aria-label="搜索模型名或组织"
          />
          {hasFilter && (
            <button
              type="button"
              className={s.hfReset}
              onClick={resetFilters}
            >
              重置
            </button>
          )}
          <span className="industry-compact-hint">
            显示 {filtered.length} / {items.length} 个
          </span>
        </div>
        <div className="industry-platform-list">
          {filtered.map((item) => (
            <article className="industry-platform-row" key={item.repo}>
              <div className="industry-platform-top">
                <Mark
                  src={BOARD_LOGOS.huggingFace}
                  fallbackSrc={BOARD_LOGOS.huggingFace}
                  label={item.owner}
                />
                <a href={item.url} {...EXT}>
                  {item.repo}
                </a>
              </div>
              <p className="industry-platform-desc">{item.task_zh || item.task || item.name}</p>
              <div className="industry-platform-meta">
                <span>♡ {compact.format(item.likes ?? 0)}</span>
                <span>↓ {compact.format(item.downloads ?? 0)}</span>
                {tab === "fresh" ? (
                  <span>创建 {item.createdAt || "—"}</span>
                ) : (
                  <span>热度 {compact.format(item.trending ?? 0)}</span>
                )}
              </div>
            </article>
          ))}
          {board.loading && (
            <div className="industry-rank-empty">模型列表加载中…</div>
          )}
          {!board.loading && !filtered.length && (
            <div className="industry-rank-empty">
              {board.error
                ? `模型列表暂不可用：${board.error}`
                : items.length
                  ? "当前筛选下没有匹配的模型"
                  : "暂无模型"}
            </div>
          )}
        </div>
        <div className="industry-card-foot">
          来源：Hugging Face models?sort=trending。最新发布取其中近{" "}
          {board.data?.days ?? 60} 天创建、且不是量化或合并衍生仓库的模型；社区热度按
          trendingScore 排序。
        </div>
      </section>
      <ModelTimelineCard days={board.data?.days ?? 60} />
    </div>
  );
}

const GROUP_LABELS: Record<string, string> = {
  launches: "最新发布",
  projects: "热门项目",
  spaces: "在线试用",
};

function HardwareProductsPage() {
  const software = useApi<Products>("/api/products");
  const hardware = useApi<Products>("/api/hardware");
  const [mode, setMode] = useState<"software" | "hardware">("hardware");
  const [category, setCategory] = useState("全部");
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [sourceIndex, setSourceIndex] = useState(0);
  const resource = mode === "software" ? software : hardware;
  const data = resource.data;
  const all = data?.products ?? [];
  const categories = [
    "全部",
    ...Array.from(new Set(all.map((item) => item.category))),
  ];
  const items = all.filter(
    (item) =>
      (category === "全部" || item.category === category) &&
      `${item.name} ${item.summary_zh || ""} ${item.summary} ${item.company}`
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const selected = items.find((item) => item.id === selectedId) ?? items[0];
  const source = selected?.sources?.[sourceIndex] ?? selected?.sources?.[0];
  if (!data && resource.error) {
    return (
      <main className="emerging-main pd-products-page">
        <div className="pd-empty-detail">
          产品榜单暂不可用：{resource.error}
        </div>
      </main>
    );
  }
  return (
    <main className="emerging-main pd-products-page">
      <section className="emerging-header pd-product-toolbar">
        <div className="pd-toolbar-left">
          <Tabs
            className="product-board-tabs pd-mode-tabs"
            value={mode}
            onChange={(value) => {
              setMode(value);
              setCategory("全部");
              setSelectedId("");
            }}
            items={[
              ["software", "AI 软件"],
              ["hardware", "AI 硬件"],
            ]}
          />
          <span>{items.length} 个</span>
          {mode === "software" && (
            <>
              <span className="pd-source-badge red">Product Hunt</span>
              <span className="pd-source-badge gray">GitHub</span>
              <span className="pd-source-badge blue">Hugging Face</span>
            </>
          )}
          <span className="pd-update-note">
            {mode === "hardware"
              ? `AI 硬件没有公开的自动数据来源，以下为 2026-12-07 核验的名单 · ${all.length} 个`
              : `每 4 小时随采集任务刷新 · 数据更新 ${dateText(data?.generatedAt)}`}
          </span>
        </div>
        <input
          className="product-search pd-search"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setSelectedId("");
          }}
          placeholder="筛选产品或场景"
        />
      </section>
      <section className="emerging-board pd-product-board">
        <aside className="emerging-categories pd-category-rail">
          <div className="pd-rail-kicker">分类</div>
          {categories.map((item) => (
            <button
              key={item}
              className={category === item ? "on" : ""}
              onClick={() => {
                setCategory(item);
                setSelectedId("");
              }}
            >
              <span>{item}</span>
              <span>
                {item === "全部"
                  ? all.length
                  : all.filter((product) => product.category === item).length}
              </span>
            </button>
          ))}
          <small>
            仅展示近期发布或仍处在扩展早期的
            {mode === "software" ? "软件产品" : "AI 硬件"}。
          </small>
        </aside>
        <section className="emerging-list pd-product-list">
          <div className="pd-list-head">
            <strong>产品</strong>
            <span>{items.length} 个结果</span>
          </div>
          {items.map((item) => (
            <button
              key={item.id}
              className={`emerging-product-row pd-product-row ${selected?.id === item.id ? "on" : ""}`}
              onClick={() => {
                setSelectedId(item.id);
                setSourceIndex(0);
              }}
            >
              <Mark src={item.imageSrc || item.image} label={item.name} />
              <div>
                <div className="pd-product-title">
                  <strong>{item.name}</strong>
                  {mode === "software" && item.group && (
                    <span>{GROUP_LABELS[item.group] ?? "软件"}</span>
                  )}
                </div>
                <p
                  title={
                    item.summary_zh && item.summary_zh !== item.summary
                      ? item.summary
                      : undefined
                  }
                >
                  {item.summary_zh || item.summary}
                </p>
                <small>{(item.tags ?? []).slice(0, 4).join(" · ")}</small>
              </div>
            </button>
          ))}
        </section>
        <aside className="emerging-evidence pd-product-detail">
          {selected ? (
            <motion.div
              key={selected.id}
              initial={{ opacity: 0.55, x: 8 }}
              animate={{ opacity: 1, x: 0 }}
              transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            >
              <header className="pd-detail-head">
                <Mark
                  src={selected.imageSrc || selected.image}
                  label={selected.name}
                />
                <div>
                  <h3>{selected.name}</h3>
                  <p>
                    {selected.category} · {selected.company}
                  </p>
                </div>
                <a href={selected.url} {...EXT}>
                  访问官网 ↗
                </a>
              </header>
              <div className="pd-source-tabs">
                {(selected.sources ?? []).map((item, index) => (
                  <button
                    className={sourceIndex === index ? "on" : ""}
                    onClick={() => setSourceIndex(index)}
                    key={`${item.name}-${index}`}
                  >
                    {item.name || `来源 ${index + 1}`}
                  </button>
                ))}
              </div>
              <section className="pd-evidence">
                <div className="pd-evidence-brand">
                  <strong>{source?.name || "来源"}</strong>
                  <span>{source?.typeLabel || "产品发布/榜单"}</span>
                </div>
                <div className="pd-evidence-hero">
                  <Mark
                    src={selected.imageSrc || selected.image}
                    label={selected.name}
                  />
                  <div>
                    <h2>{selected.name}</h2>
                    <p>
                      {selected.company} ·{" "}
                      {mode === "hardware"
                        ? selected.priceLabel || "价格待核实"
                        : source?.name || "来源"}
                    </p>
                  </div>
                </div>
                <p
                  className="pd-evidence-summary"
                  title={
                    selected.summary_zh && selected.summary_zh !== selected.summary
                      ? selected.summary
                      : undefined
                  }
                >
                  {selected.summary_zh || selected.summary}
                </p>
                <div className="pd-evidence-facts">
                  {mode === "hardware" ? (
                    <>
                      <span>
                        <b>购买状态</b>
                        {selected.availability || "待核实"}
                      </span>
                      <span>
                        <b>最近核验</b>
                        {dateText(selected.verifiedAt)}
                      </span>
                    </>
                  ) : (
                    <>
                      <span>
                        <b>收录状态</b>
                        {selected.status || "本期收录"}
                      </span>
                      <span>
                        <b>来源数量</b>
                        {selected.sources?.length ?? 0}
                      </span>
                    </>
                  )}
                </div>
                <div className="pd-detail-tags">
                  {(selected.tags ?? []).map((tag) => (
                    <span key={tag}>{tag}</span>
                  ))}
                </div>
                {source?.url && (
                  <a className="pd-source-link" href={source.url} {...EXT}>
                    查看原始来源 ↗
                  </a>
                )}
              </section>
            </motion.div>
          ) : (
            <div className="pd-empty-detail">
              选择一个产品查看详情。
            </div>
          )}
        </aside>
      </section>
      <footer className="pd-product-footer">
        <span>
          {mode === "hardware"
            ? `固定名单 · 核验于 ${dateText(data?.generatedAt)}`
            : `数据更新 ${dateText(data?.generatedAt)} · 每 4 小时随采集任务刷新`}
        </span>
        <p>
          {data?.methodology?.ordering ||
            data?.methodology?.ranking ||
            "保留来源编排顺序。"}
        </p>
      </footer>
    </main>
  );
}

export function InsightsBoard({ page = "models" }: { page?: PageKey }) {
  // only 榜单 reads the baked leaderboards; the other pages fetch their own data
  const dashboard = useApi<Dashboard>(page === "ranks" ? "/api/boards/dashboard" : "");
  const industry = useApi<Industry>(page === "ranks" ? "/api/boards/industry" : "");
  return (
    <div className={`production-board ${s.shell}`}>
      <motion.div
        key={page}
        className="industry-page pd-native-page"
        initial={{ opacity: 0.55, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
      >
        {page === "models" && <ModelsBoardPage />}
        {page === "timeline" && <TimelinePage />}
        {page === "ranks" &&
          (dashboard.data && industry.data ? (
            <RanksPage dashboard={dashboard.data} industry={industry.data} />
          ) : (
            <BoardStatus dashboard={dashboard} industry={industry} />
          ))}
        {page === "products" && <HardwareProductsPage />}
      </motion.div>
    </div>
  );
}
function BoardStatus({
  dashboard,
  industry,
}: {
  dashboard: { loading: boolean; error: string };
  industry: { loading: boolean; error: string };
}) {
  const error = dashboard.error || industry.error;
  if (error && !dashboard.loading && !industry.loading) {
    return <div className="pd-empty-detail">榜单暂不可用：{error}</div>;
  }
  return <BoardLoading />;
}
function BoardLoading() {
  return (
    <div className="pd-board-loading">
      <span />
      <span />
      <span />
    </div>
  );
}
