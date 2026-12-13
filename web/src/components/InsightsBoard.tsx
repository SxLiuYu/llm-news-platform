import {
  useEffect,
  useMemo,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { motion } from "motion/react";
import type { InsightsPage } from "../content";
import "./ProductionBoard.css";
import s from "./InsightsBoard.module.css";

type PageKey = InsightsPage;
type Source = {
  source?: string;
  sourceUrl?: string;
  updatedAt?: string;
  generatedAt?: string;
  error?: string;
};
type Model = {
  id?: string;
  name: string;
  label?: string;
  variant?: string;
  creator?: string;
  logoDomain?: string;
  logoSrc?: string;
  url: string;
  intelligence: number | null;
  coding?: number | null;
  speed?: number | null;
  price?: number | null;
  latency?: number | null;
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
type Industry = Source & {
  benchmarks?: Benchmark[];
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
  name: string;
  company: string;
  category: string;
  summary: string;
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

const EXT = { target: "_blank", rel: "noreferrer" };
const compact = new Intl.NumberFormat("en", {
  notation: "compact",
  maximumFractionDigits: 1,
});
const dateText = (value?: string) => (value ? value.slice(0, 10) : "—");
const numText = (value: number | string | null | undefined, digits = 1) => {
  const n = Number(value);
  return Number.isFinite(n)
    ? n.toLocaleString("en", { maximumFractionDigits: digits })
    : "—";
};
const money = (value: number | null | undefined) =>
  value == null ? "未披露" : `$${compact.format(value)}`;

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
          alt={`${label} Logo`}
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
      alt={`${label} Logo`}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
}
function FundingIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="24"
      height="24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <rect x="3" y="6" width="18" height="12" rx="2.5" />
      <circle cx="12" cy="12" r="2.4" />
      <path d="M6.5 9.5h.01M17.5 14.5h.01" />
    </svg>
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

function ModelsPage({
  dashboard,
  industry,
}: {
  dashboard: Dashboard;
  industry: Industry;
}) {
  const [scope, setScope] = useState("overall");
  const [metric, setMetric] = useState<
    "intelligence" | "coding" | "speed" | "price" | "latency"
  >("intelligence");
  const [benchmarkKey, setBenchmarkKey] = useState("swe");
  const [size, setSize] = useState("all");
  const root = dashboard.leaderboard;
  const board =
    scope === "overall"
      ? root
      : root?.buckets?.find((item) => item.key === scope);
  const models = useMemo(() => {
    const list = [...(board?.models ?? [])].filter((item) => {
      const value = item[metric];
      return value != null && Number.isFinite(Number(value));
    });
    if (scope === "overall")
      list.sort((a, b) => {
        const av = Number(a[metric]),
          bv = Number(b[metric]);
        if (!Number.isFinite(av)) return 1;
        if (!Number.isFinite(bv)) return -1;
        return (
          (metric === "price" || metric === "latency" ? 1 : -1) * (av - bv)
        );
      });
    return list;
  }, [board, metric, scope]);
  const max = Math.max(...models.map((item) => Number(item[metric]) || 0), 1);
  const benchmark =
    industry.benchmarks?.find((item) => item.key === benchmarkKey) ??
    industry.benchmarks?.[0];
  const benchRows = (benchmark?.rows ?? []).filter(
    (row) =>
      size === "all" ||
      (Number(row.paramsB) >= 0 && Number(row.paramsB) < Number(size)),
  );
  const metricLabel = (
    {
      intelligence: "智能指数",
      coding: "编码",
      speed: "速度",
      price: "价格",
      latency: "首响",
    } as const
  )[metric];
  return (
    <div className="industry-grid is-models">
      <section className="industry-card" data-brand="aa">
        <CardHead
          brand="AA"
          title="Artificial Analysis"
          note={`模型能力与成本综合榜 · 数据更新 ${dateText(root?.updatedAt)}`}
          href={root?.sourceUrl}
          logo={
            <HeadLogo
              src={BOARD_LOGOS.aa}
              label="AA"
            />
          }
        />
        <div className="industry-control is-compact">
          <label className="industry-compact-field">
            <span>范围</span>
            <select
              value={scope}
              onChange={(e) => {
                const v = e.target.value;
                setScope(v);
                if (v !== "overall") setMetric("intelligence");
              }}
            >
              <option value="overall">综合</option>
              {(root?.buckets ?? []).map((item) => (
                <option value={item.key} key={item.key}>
                  {item.label} {item.note}
                </option>
              ))}
            </select>
          </label>
          {scope === "overall" && (
            <label className="industry-compact-field">
              <span>指标</span>
              <select
                value={metric}
                onChange={(e) => setMetric(e.target.value as typeof metric)}
              >
                <option value="intelligence">智能指数</option>
                <option value="coding">编码</option>
                <option value="speed">速度</option>
                <option value="price">价格</option>
                <option value="latency">首响</option>
              </select>
            </label>
          )}
          <span className="industry-compact-hint">按{metricLabel}排序</span>
        </div>
        <div className="industry-aa-plot">
          <div className="industry-aa-plot-inner">
            {models.slice(0, 12).map((model, index) => (
              <RankRow
                key={`${model.url}-${model.label || model.name}`}
                rank={index + 1}
                href={model.url}
                logo={<Mark src={model.logoSrc} label={model.creator || "M"} />}
                title={model.label || model.name}
                value={
                  <>
                    {metric === "price" && model[metric] != null ? "$" : ""}
                    {numText(model[metric])}
                    {metric === "speed"
                      ? " t/s"
                      : metric === "latency"
                        ? " s"
                        : metric === "coding"
                          ? "%"
                          : ""}
                  </>
                }
                ratio={(Number(model[metric]) || 0) / max}
                color={barColor(model.creator || model.name)}
                meta={`${model.creator || ""} · ${metricLabel}`}
              />
            ))}
            {!models.length && (
              <div className="industry-rank-empty">该指标暂无评测数据</div>
            )}
          </div>
        </div>
        <div className="industry-card-foot">
          来源：Artificial
          Analysis。编码指数取 FrontierCode-AA 2.0 与 Terminal-Bench 4.1
          的平均值；仅有智能指数的模型不参与编码排序。同一厂商共用一种颜色。
        </div>
      </section>
      <section className="industry-card" data-brand="benchmark">
        <CardHead
          brand="HF"
          title="独立基准"
          note={`SWE-bench 与 HLE 模型评测 · 数据更新 ${dateText(benchmark?.updatedAt)}`}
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
    </div>
  );
}

function EcosystemPage({
  dashboard,
  industry,
}: {
  dashboard: Dashboard;
  industry: Industry;
}) {
  const [period, setPeriod] = useState("daily");
  const [hfTab, setHfTab] = useState("models");
  const [hfPeriod, setHfPeriod] = useState("daily");
  const github = industry.github?.periods.find((item) => item.key === period);
  const weekly = dashboard.hfTrending?.sections ?? [];
  const fresh = industry.hfNew?.periods ?? [];
  const items =
    hfPeriod === "weekly"
      ? (weekly.find((section) => section.key === hfTab)?.items ?? [])
      : (fresh
          .find((section) => section.key === hfTab)
          ?.periods.find((item) => item.key === hfPeriod)?.items ?? []);
  return (
    <div className="industry-grid is-ecosystem">
      <section className="industry-card" data-brand="github">
        <CardHead
          brand="GH"
          title="GitHub Trending"
          note={`开源仓库热度榜 · 数据更新 ${dateText(industry.github?.updatedAt)}`}
          href="https://github.com/trending"
          logo={
            <HeadLogo src={BOARD_LOGOS.github} label="GH" />
          }
        />
        <div className="industry-control">
          <div className="industry-time">
            <span>GitHub 时间范围</span>
            <Tabs
              className="industry-time-buttons"
              value={period}
              onChange={setPeriod}
              items={[
                ["daily", "今日"],
                ["weekly", "本周"],
                ["monthly", "本月"],
              ]}
            />
          </div>
        </div>
        <div className="industry-platform-list">
          {(github?.rows ?? []).map((repo) => (
            <article className="industry-platform-row" key={repo.name}>
              <div className="industry-platform-top">
                <Mark
                  src={
                    repo.avatarSrc ||
                    repo.logoSrc ||
                    BOARD_LOGOS.github
                  }
                  fallbackSrc={BOARD_LOGOS.github}
                  label={repo.name.split("/")[0]}
                />
                <a href={repo.url} {...EXT}>
                  {repo.name}
                </a>
              </div>
              <p className="industry-platform-desc">
                {repo.descriptionCn || repo.description}
              </p>
              <div className="industry-platform-meta">
                <span>
                  <i className="industry-lang-dot" />
                  {repo.language || "—"}
                </span>
                <span>☆ {compact.format(repo.stars)} Stars</span>
                <span>⑂ {compact.format(repo.forks)} Forks</span>
                <span>☆ {compact.format(repo.periodStars)} 本期新增</span>
              </div>
            </article>
          ))}
        </div>
        <div className="industry-card-foot">
          来源：GitHub Trending。保留官方榜单顺序与时间窗口。
        </div>
      </section>
      <section className="industry-card" data-brand="hf">
        <CardHead
          brand="HF"
          title="Hugging Face"
          note={`模型、空间与数据集热榜 · 数据更新 ${dateText(industry.hfNew?.updatedAt)}`}
          href="https://huggingface.co/"
          logo={
            <HeadLogo src={BOARD_LOGOS.huggingFace} label="HF" />
          }
        />
        <div className="industry-control">
          <Tabs
            label="HF 资源"
            value={hfTab}
            onChange={setHfTab}
            items={[
              ["models", "Models"],
              ["spaces", "Spaces"],
              ["datasets", "Datasets"],
            ]}
          />
          <div className="industry-time">
            <span>时间范围</span>
            <Tabs
              className="industry-time-buttons"
              value={hfPeriod}
              onChange={setHfPeriod}
              items={[
                ["daily", "今日"],
                ["weekly", "本周"],
                ["monthly", "本月"],
              ]}
            />
          </div>
        </div>
        <div className="industry-platform-list">
          {items.map((item) => (
            <article className="industry-platform-row" key={item.repo}>
              <div className="industry-platform-top">
                <Mark
                  src={
                    item.logoSrc ||
                    item.avatarSrc ||
                    BOARD_LOGOS.huggingFace
                  }
                  fallbackSrc={BOARD_LOGOS.huggingFace}
                  label={item.emoji || item.owner}
                />
                <a href={item.url} {...EXT}>
                  {item.repo}
                </a>
              </div>
              <p className="industry-platform-desc">{item.task || item.name}</p>
              <div className="industry-platform-meta">
                <span>↓ {compact.format(item.downloads ?? 0)}</span>
                <span>♡ {compact.format(item.likes ?? 0)}</span>
                <span>热度 {compact.format(item.trending ?? 0)}</span>
                <span>{item.createdAt || "—"}</span>
              </div>
            </article>
          ))}
        </div>
        <div className="industry-card-foot">
          来源：Hugging Face。本周热度沿用官网短名单，今日与本月按创建时间筛选。
        </div>
      </section>
    </div>
  );
}

function CapitalPage({ industry }: { industry: Industry }) {
  const [days, setDays] = useState("90");
  const [round, setRound] = useState("all");
  const [investors, setInvestors] = useState("all");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const allFunding = industry.funding?.items ?? [];
  const referenceTime = new Date(
    `${dateText(industry.funding?.updatedAt)}T23:59:59Z`,
  ).getTime();
  const filtered = allFunding.filter((item) => {
    const age = (referenceTime - new Date(item.date).getTime()) / 86400000;
    const text =
      `${item.company} ${item.descriptionCn || ""} ${(item.investors || []).join(" ")}`.toLowerCase();
    return (
      age <= Number(days) + 2 &&
      (round === "all" || item.round === round) &&
      (investors === "all" ||
        (investors === "known" && item.investors?.length) ||
        (investors === "unknown" && !item.investors?.length)) &&
      text.includes(query.toLowerCase())
    );
  });
  const pageCount = Math.max(1, Math.ceil(filtered.length / 20));
  const current = Math.min(page, pageCount);
  return (
    <div className="industry-grid is-funding">
      <section className="industry-card" data-brand="funding">
        <CardHead
          brand="F"
          title="融资数据"
          note={`AI 企业融资事件与公司档案 · 数据更新 ${dateText(industry.funding?.updatedAt)}`}
          href={industry.funding?.sourceUrl}
          logo={<FundingIcon />}
        />
        <div className="industry-control pd-filter-row">
          <select
            value={days}
            onChange={(e) => {
              setDays(e.target.value);
              setPage(1);
            }}
          >
            <option value="30">近 30 天</option>
            <option value="60">近 60 天</option>
            <option value="90">近 90 天</option>
          </select>
          <select
            value={round}
            onChange={(e) => {
              setRound(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部轮次</option>
            {[...new Set(allFunding.map((item) => item.round))].map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
          <select
            value={investors}
            onChange={(e) => {
              setInvestors(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部投资方</option>
            <option value="known">已列出投资方</option>
            <option value="unknown">未列出投资方</option>
          </select>
          <input
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
            placeholder="搜索公司、投资方…"
          />
        </div>
        <div className="pd-funding-table">
          <div className="pd-funding-head">
            <span>公司 / 业务</span>
            <span>轮次</span>
            <span>金额</span>
            <span>投资方</span>
            <span>日期</span>
          </div>
          {filtered.slice((current - 1) * 20, current * 20).map((item) => (
            <a
              className="pd-funding-row"
              href={item.url}
              {...EXT}
              key={`${item.company}-${item.date}`}
            >
              <div className="industry-funding-company">
                <Mark src={item.logoSrc} label={item.company} />
                <div>
                  <strong>{item.company}</strong>
                  <small>
                    {item.descriptionCn ||
                      item.description ||
                      item.sector ||
                      item.industry ||
                      "业务简介未披露"}
                  </small>
                </div>
              </div>
              <span>{item.round || "未披露"}</span>
              <b>{item.amountDisplay || money(item.amountUsd)}</b>
              <span>{(item.investors ?? []).join("、") || "未披露"}</span>
              <time>{item.date}</time>
            </a>
          ))}
        </div>
        <div className="industry-funding-pager">
          <button disabled={current <= 1} onClick={() => setPage(current - 1)}>
            上一页
          </button>
          <span>
            {current} / {pageCount} · 共 {filtered.length} 条
          </span>
          <button
            disabled={current >= pageCount}
            onClick={() => setPage(current + 1)}
          >
            下一页
          </button>
        </div>
        <div className="industry-card-foot">
          仅纳入供应商标记为 AI / AI Agents
          的明确融资事件；金额和投资方保留原始披露口径。
        </div>
      </section>
    </div>
  );
}

function ProductsPage() {
  const software = useApi<Products>("/api/products");
  const hardware = useApi<Products>("/api/hardware");
  const [mode, setMode] = useState<"software" | "hardware">("software");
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
      `${item.name} ${item.summary} ${item.company}`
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
              ["software", "AI 软件热榜"],
              ["hardware", "AI 硬件热榜"],
            ]}
          />
          <span>{items.length} 个</span>
          {mode === "software" && (
            <>
              <span className="pd-source-badge red">
                Product Hunt W{data?.primarySource?.week || "—"}
              </span>
              <span className="pd-source-badge gray">GitHub</span>
              <span className="pd-source-badge orange">Hacker News</span>
              <span className="pd-source-badge blue">App Store</span>
            </>
          )}
          <span className="pd-update-note">
            每周更新 · {dateText(data?.generatedAt)}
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
                  {mode === "software" && <span>PH Weekly</span>}
                </div>
                <p>{item.summary}</p>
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
                  <strong>{source?.name || "Product Hunt"}</strong>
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
                        : "Product Hunt"}
                    </p>
                  </div>
                </div>
                <p className="pd-evidence-summary">{selected.summary}</p>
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
              选择一个产品查看购买与活跃度证据。
            </div>
          )}
        </aside>
      </section>
      <footer className="pd-product-footer">
        <span>
          {data?.sourceWeek || ""} ·{" "}
          {data?.sourceWeek || dateText(data?.generatedAt)}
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
  const dashboard = useApi<Dashboard>("/api/boards/dashboard");
  const industry = useApi<Industry>("/api/boards/industry");
  return (
    <div className={`production-board ${s.shell}`}>
      <motion.div
        key={page}
        className="industry-page pd-native-page"
        initial={{ opacity: 0.55, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
      >
        {page === "models" &&
          (dashboard.data && industry.data ? (
            <ModelsPage dashboard={dashboard.data} industry={industry.data} />
          ) : (
            <BoardStatus dashboard={dashboard} industry={industry} />
          ))}
        {page === "ecosystem" &&
          (dashboard.data && industry.data ? (
            <EcosystemPage
              dashboard={dashboard.data}
              industry={industry.data}
            />
          ) : (
            <BoardStatus dashboard={dashboard} industry={industry} />
          ))}
        {page === "capital" &&
          (dashboard.data && industry.data ? (
            <CapitalPage industry={industry.data} />
          ) : (
            <BoardStatus dashboard={dashboard} industry={industry} />
          ))}
        {page === "products" && <ProductsPage />}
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
    return <div className="pd-empty-detail">数据看板暂不可用：{error}</div>;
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
