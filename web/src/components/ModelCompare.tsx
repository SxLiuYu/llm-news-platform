import { useMemo, useState } from "react";
import { formatRank, isDomesticCreator } from "../lib/leaderboard";
import styles from "./ModelCompare.module.css";

export type AaModel = {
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
  price?: number | null;
  speed?: number | null;
  latency?: number | null;
  context?: string | number | null;
  params?: number | null;
};

export type AaBoard = {
  key?: string;
  label?: string;
  note?: string;
  source?: string;
  sourceUrl?: string;
  updatedAt?: string;
  error?: string;
  models: AaModel[];
  buckets?: AaBoard[];
};

type SortKey =
  | "intelligence"
  | "coding"
  | "price"
  | "speed"
  | "latency"
  | "context"
  | "params";
type SortDir = "asc" | "desc";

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

/** One stable hue per vendor, matching the bar colours used by the rest of the page. */
function barColor(entity?: string) {
  const key = (entity || "").trim().toLowerCase();
  if (BAR_COLORS[key]) return BAR_COLORS[key];
  let hash = 5381;
  for (const char of key) hash = ((hash << 5) + hash + char.charCodeAt(0)) >>> 0;
  return FALLBACK_BAR_COLORS[hash % FALLBACK_BAR_COLORS.length];
}

const numText = (value: number | string | null | undefined, digits = 1) => {
  const n = Number(value);
  return Number.isFinite(n)
    ? n.toLocaleString("zh-CN", { maximumFractionDigits: digits })
    : "—";
};

const numeric = (value: number | string | null | undefined): number | null => {
  if (value == null || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
};

/** Reads AA's context strings ("1M", "256k", "984k") into token counts. */
const contextTokens = (value?: string | number | null): number | null => {
  if (value == null || value === "") return null;
  if (typeof value === "number") return Number.isFinite(value) ? value : null;
  const match = /^\s*([\d.]+)\s*([kKmM])?/.exec(String(value));
  if (!match) return null;
  const n = Number(match[1]);
  if (!Number.isFinite(n)) return null;
  const unit = (match[2] || "").toLowerCase();
  if (unit === "m") return n * 1_000_000;
  if (unit === "k") return n * 1_000;
  return n;
};

const contextText = (value?: string | number | null) =>
  value == null || value === "" ? "—" : String(value);

const keyOf = (model: AaModel) => model.slug || model.url || model.name;

const SORT_LABELS: Record<SortKey, string> = {
  intelligence: "智能指数",
  coding: "编码",
  price: "价格",
  speed: "速度",
  latency: "首响",
  context: "上下文",
  params: "参数",
};

const OVERALL_METRICS: { key: SortKey; label: string }[] = [
  { key: "intelligence", label: "智能指数" },
  { key: "coding", label: "编码" },
  { key: "price", label: "价格" },
  { key: "speed", label: "速度" },
  { key: "latency", label: "首响" },
];

const BUCKET_METRICS: { key: SortKey; label: string }[] = [
  { key: "intelligence", label: "智能指数" },
  { key: "coding", label: "编码" },
  { key: "params", label: "参数" },
];

const defaultDir = (key: SortKey): SortDir =>
  key === "price" || key === "latency" ? "asc" : "desc";

const sortValue = (model: AaModel, key: SortKey): number | string | null => {
  if (key === "context") return contextTokens(model.context);
  if (key === "intelligence") return numeric(model.intelligence);
  if (key === "coding") return numeric(model.coding);
  if (key === "price") return numeric(model.price);
  if (key === "speed") return numeric(model.speed);
  if (key === "latency") return numeric(model.latency);
  return numeric(model.params);
};

const cellText = (model: AaModel, key: SortKey): string => {
  if (key === "context") return contextText(model.context);
  if (key === "intelligence") {
    const v = numeric(model.intelligence);
    return v == null ? "—" : numText(v, 1);
  }
  if (key === "coding") {
    const v = numeric(model.coding);
    return v == null ? "—" : `${numText(v, 1)}%`;
  }
  if (key === "price") {
    const v = numeric(model.price);
    return v == null ? "—" : `$${numText(v, 2)}`;
  }
  if (key === "speed") {
    const v = numeric(model.speed);
    return v == null ? "—" : `${numText(v, 1)} t/s`;
  }
  if (key === "latency") {
    const v = numeric(model.latency);
    return v == null ? "—" : `${numText(v, 1)} s`;
  }
  const v = numeric(model.params);
  return v == null ? "—" : `${numText(v, 1)}B`;
};

type CompareRow = {
  key: string;
  label: string;
  value: (model: AaModel) => number | null;
  display: (model: AaModel) => string;
  better: "high" | "low";
};

const numberRow = (
  key: string,
  label: string,
  get: (model: AaModel) => number | null,
  format: (value: number) => string,
  better: "high" | "low",
): CompareRow => ({
  key,
  label,
  value: get,
  display: (model) => {
    const value = get(model);
    return value == null ? "—" : format(value);
  },
  better,
});

const OVERALL_COMPARE_ROWS: CompareRow[] = [
  numberRow(
    "intelligence",
    "智能指数（分）",
    (m) => numeric(m.intelligence),
    (v) => numText(v, 1),
    "high",
  ),
  numberRow(
    "coding",
    "编码（%）",
    (m) => numeric(m.coding),
    (v) => `${numText(v, 1)}%`,
    "high",
  ),
  numberRow(
    "price",
    "价格（$）",
    (m) => numeric(m.price),
    (v) => `$${numText(v, 2)}`,
    "low",
  ),
  numberRow(
    "speed",
    "速度（t/s）",
    (m) => numeric(m.speed),
    (v) => `${numText(v, 1)} t/s`,
    "high",
  ),
  numberRow(
    "latency",
    "首响（s）",
    (m) => numeric(m.latency),
    (v) => `${numText(v, 1)} s`,
    "low",
  ),
];

const CONTEXT_COMPARE_ROW: CompareRow = {
  key: "context",
  label: "上下文",
  value: (m) => contextTokens(m.context),
  display: (m) => contextText(m.context),
  better: "high",
};

const BUCKET_COMPARE_ROWS: CompareRow[] = [
  numberRow(
    "intelligence",
    "智能指数（分）",
    (m) => numeric(m.intelligence),
    (v) => numText(v, 1),
    "high",
  ),
  numberRow(
    "coding",
    "编码（%）",
    (m) => numeric(m.coding),
    (v) => `${numText(v, 1)}%`,
    "high",
  ),
  numberRow(
    "params",
    "参数（B）",
    (m) => numeric(m.params),
    (v) => `${numText(v, 1)}B`,
    "high",
  ),
];

function ModelLogo({ src, name }: { src?: string; name: string }) {
  const [failedSrc, setFailedSrc] = useState<string | undefined>(undefined);
  const failed = Boolean(src) && failedSrc === src;
  return (
    <span className={styles.logo}>
      {src && !failed ? (
        <img src={src} alt="" loading="lazy" onError={() => setFailedSrc(src)} />
      ) : (
        <span className={styles.logoFallback}>{name.slice(0, 2).toUpperCase()}</span>
      )}
    </span>
  );
}

const SCATTER_W = 640;
const SCATTER_H = 280;
const SCATTER_PAD = { top: 18, right: 18, bottom: 36, left: 46 };
const SCATTER_PLOT_W = SCATTER_W - SCATTER_PAD.left - SCATTER_PAD.right;
const SCATTER_PLOT_H = SCATTER_H - SCATTER_PAD.top - SCATTER_PAD.bottom;
const PRICE_FLOOR = 0.03;
const PRICE_TICKS = [0, 0.1, 0.5, 1, 5, 25, 100];

type ScatterPoint = { model: AaModel; price: number; intelligence: number };

function ScatterPlot({
  models,
  selected,
  onToggle,
}: {
  models: AaModel[];
  selected: string[];
  onToggle: (key: string) => void;
}) {
  const [hovered, setHovered] = useState("");
  const points = useMemo<ScatterPoint[]>(
    () =>
      models.flatMap((model) => {
        const price = numeric(model.price);
        const intelligence = numeric(model.intelligence);
        if (price == null || intelligence == null) return [];
        return [{ model, price, intelligence }];
      }),
    [models],
  );

  const scales = useMemo(() => {
    if (!points.length) {
      return {
        xOf: () => 0,
        yOf: () => 0,
        xTicks: [] as { value: number; label: string }[],
        yTicks: [] as number[],
      };
    }
    const prices = points.map((point) => point.price);
    const intels = points.map((point) => point.intelligence);
    const positive = prices.filter((price) => price > 0);
    const scaleMin = positive.length
      ? Math.min(PRICE_FLOOR, ...positive)
      : PRICE_FLOOR;
    const scaleMax = Math.max(...prices, scaleMin * 2);
    const minLog = Math.log10(scaleMin);
    let maxLog = Math.log10(scaleMax);
    if (maxLog - minLog < 0.5) maxLog = minLog + 0.5;
    const hasZero = prices.some((price) => price <= 0);
    const xOf = (price: number) => {
      const log = Math.log10(Math.max(price, scaleMin));
      const fraction = (log - minLog) / (maxLog - minLog);
      return SCATTER_PAD.left + 8 + fraction * (SCATTER_PLOT_W - 16);
    };

    const dataMin = Math.min(...intels);
    const dataMax = Math.max(...intels);
    let yMin = Math.floor(dataMin - 2);
    let yMax = Math.ceil(dataMax + 2);
    if (yMax - yMin < 4) yMax = yMin + 4;
    const rawStep = (yMax - yMin) / 4;
    const magnitude = Math.pow(10, Math.floor(Math.log10(rawStep)));
    const normalized = rawStep / magnitude;
    const step =
      (normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10) *
      magnitude;
    const yTicks: number[] = [];
    for (
      let tick = Math.ceil(yMin / step) * step;
      tick <= yMax + 1e-6;
      tick += step
    ) {
      yTicks.push(Math.round(tick * 100) / 100);
    }
    const yOf = (value: number) =>
      SCATTER_PAD.top +
      (1 - (value - yMin) / (yMax - yMin)) * SCATTER_PLOT_H;

    const xTicks = PRICE_TICKS.filter((value) =>
      value === 0
        ? hasZero
        : value >= scaleMin * 0.999 && value <= scaleMax * 1.001,
    ).map((value) => ({
      value,
      label: value === 0 ? "$0" : `$${value}`,
    }));

    return { xOf, yOf, xTicks, yTicks };
  }, [points]);

  const hoveredPoint = points.find(
    (point) => keyOf(point.model) === hovered,
  );

  return (
    <div className={styles.scatterSection}>
      <div className={styles.subHead}>
        <strong>价格–智能分布</strong>
        <span>
          横轴对数刻度 · 当前筛选下可绘制 {points.length} 个模型 · 点击散点加入对比
        </span>
      </div>
      {!points.length ? (
        <div className={styles.empty}>
          当前筛选下没有可绘制的模型（需要同时具备价格与智能指数）。
        </div>
      ) : (
        <div className={styles.scatterScroll}>
          <div className={styles.scatterInner}>
            <svg
              className={styles.scatterSvg}
              viewBox={`0 0 ${SCATTER_W} ${SCATTER_H}`}
              role="group"
              aria-label="价格与智能指数散点图"
            >
              {scales.yTicks.map((tick) => (
                <g key={`y-${tick}`}>
                  <line
                    className={styles.gridLine}
                    x1={SCATTER_PAD.left}
                    x2={SCATTER_W - SCATTER_PAD.right}
                    y1={scales.yOf(tick)}
                    y2={scales.yOf(tick)}
                  />
                  <text
                    className={styles.axisText}
                    x={SCATTER_PAD.left - 8}
                    y={scales.yOf(tick) + 4}
                    textAnchor="end"
                  >
                    {tick}
                  </text>
                </g>
              ))}
              {scales.xTicks.map((tick) => (
                <g key={`x-${tick.value}`}>
                  <line
                    className={styles.gridLine}
                    x1={scales.xOf(tick.value)}
                    x2={scales.xOf(tick.value)}
                    y1={SCATTER_PAD.top}
                    y2={SCATTER_H - SCATTER_PAD.bottom}
                  />
                  <text
                    className={styles.axisText}
                    x={scales.xOf(tick.value)}
                    y={SCATTER_H - SCATTER_PAD.bottom + 17}
                    textAnchor="middle"
                  >
                    {tick.label}
                  </text>
                </g>
              ))}
              <line
                className={styles.axisLine}
                x1={SCATTER_PAD.left}
                x2={SCATTER_W - SCATTER_PAD.right}
                y1={SCATTER_H - SCATTER_PAD.bottom}
                y2={SCATTER_H - SCATTER_PAD.bottom}
              />
              <line
                className={styles.axisLine}
                x1={SCATTER_PAD.left}
                x2={SCATTER_PAD.left}
                y1={SCATTER_PAD.top}
                y2={SCATTER_H - SCATTER_PAD.bottom}
              />
              <text
                className={styles.axisTitle}
                x={SCATTER_PAD.left}
                y={12}
                textAnchor="start"
              >
                智能指数
              </text>
              <text
                className={styles.axisTitle}
                x={SCATTER_W - SCATTER_PAD.right}
                y={SCATTER_H - 6}
                textAnchor="end"
              >
                价格（$，对数刻度）
              </text>
              {points.map((point) => {
                const key = keyOf(point.model);
                const isSelected = selected.includes(key);
                const isHovered = hovered === key;
                const title = point.model.label || point.model.name;
                return (
                  <g
                    key={key}
                    className={styles.point}
                    tabIndex={0}
                    role="button"
                    aria-label={`${title}：价格 $${numText(point.price, 2)}，智能指数 ${numText(point.intelligence, 1)}`}
                    aria-pressed={isSelected}
                    onMouseEnter={() => setHovered(key)}
                    onMouseLeave={() =>
                      setHovered((current) => (current === key ? "" : current))
                    }
                    onFocus={() => setHovered(key)}
                    onBlur={() =>
                      setHovered((current) => (current === key ? "" : current))
                    }
                    onClick={() => {
                      setHovered(key);
                      onToggle(key);
                    }}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        onToggle(key);
                      }
                    }}
                  >
                    <circle
                      className={`${styles.dot} ${isSelected ? styles.dotSelected : ""}`}
                      cx={scales.xOf(point.price)}
                      cy={scales.yOf(point.intelligence)}
                      r={isSelected ? 6.5 : isHovered ? 7 : 4.8}
                      fill={barColor(point.model.creator || point.model.name)}
                    />
                  </g>
                );
              })}
            </svg>
            {hoveredPoint && (
              <div
                className={styles.tooltip}
                style={{
                  left: `${Math.min(
                    80,
                    Math.max(
                      20,
                      (scales.xOf(hoveredPoint.price) / SCATTER_W) * 100,
                    ),
                  )}%`,
                  top: `${Math.min(
                    94,
                    Math.max(
                      24,
                      (scales.yOf(hoveredPoint.intelligence) / SCATTER_H) * 100,
                    ),
                  )}%`,
                }}
              >
                <strong>
                  {hoveredPoint.model.label || hoveredPoint.model.name}
                </strong>
                <span>{hoveredPoint.model.creator || "厂商未知"}</span>
                <span>
                  价格 ${numText(hoveredPoint.price, 2)} · 智能{" "}
                  {numText(hoveredPoint.intelligence, 1)}
                </span>
                <span className={styles.tooltipHint}>
                  {selected.includes(keyOf(hoveredPoint.model))
                    ? "已加入对比（点击取消）"
                    : "点击加入对比"}
                </span>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export function ModelCompare({ board }: { board?: AaBoard }) {
  const [scope, setScope] = useState("overall");
  const [sort, setSort] = useState<{ key: SortKey; dir: SortDir }>({
    key: "intelligence",
    dir: "desc",
  });
  const [query, setQuery] = useState("");
  const [creator, setCreator] = useState("all");
  const [contextFilter, setContextFilter] = useState("all");
  const [priceFilter, setPriceFilter] = useState("all");
  const [domesticOnly, setDomesticOnly] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);

  const activeBoard = useMemo(
    () =>
      scope === "overall"
        ? board
        : board?.buckets?.find((item) => item.key === scope),
    [board, scope],
  );
  const baseModels = useMemo(
    () => activeBoard?.models ?? [],
    [activeBoard],
  );
  const isOverall = scope === "overall";

  const creators = useMemo(
    () =>
      Array.from(
        new Set(
          baseModels
            .map((model) => (model.creator || "").trim())
            .filter(Boolean),
        ),
      ).sort((a, b) => a.localeCompare(b, "en")),
    [baseModels],
  );

  const hasContextData = useMemo(
    () => baseModels.some((model) => contextTokens(model.context) != null),
    [baseModels],
  );
  const hasPriceData = useMemo(
    () => baseModels.some((model) => numeric(model.price) != null),
    [baseModels],
  );
  const domesticCount = useMemo(
    () => baseModels.filter((model) => isDomesticCreator(model.creator)).length,
    [baseModels],
  );

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const minContext =
      contextFilter === "all" ? null : Number(contextFilter);
    return baseModels.filter((model) => {
      if (q) {
        const haystack = [
          model.name,
          model.label,
          model.variant,
          model.creator,
          model.tag,
          model.slug,
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      if (creator !== "all" && (model.creator || "").trim() !== creator)
        return false;
      if (domesticOnly && !isDomesticCreator(model.creator)) return false;
      if (minContext != null) {
        const tokens = contextTokens(model.context);
        if (tokens == null || tokens < minContext) return false;
      }
      if (priceFilter !== "all") {
        const price = numeric(model.price);
        if (price == null) return false;
        if (priceFilter === "free") {
          if (price > 0) return false;
        } else if (price > Number(priceFilter)) {
          return false;
        }
      }
      return true;
    });
  }, [baseModels, query, creator, contextFilter, priceFilter, domesticOnly]);

  const sorted = useMemo(() => {
    const list = [...filtered];
    const sign = sort.dir === "asc" ? 1 : -1;
    list.sort((a, b) => {
      const av = sortValue(a, sort.key);
      const bv = sortValue(b, sort.key);
      if (av == null && bv == null) return 0;
      if (av == null) return 1;
      if (bv == null) return -1;
      if (typeof av === "string" || typeof bv === "string") {
        return String(av).localeCompare(String(bv), "zh-CN") * sign;
      }
      return (av - bv) * sign;
    });
    return list;
  }, [filtered, sort]);

  const selectedModels = useMemo(() => {
    const map = new Map(baseModels.map((model) => [keyOf(model), model]));
    return selected
      .map((key) => map.get(key))
      .filter((model): model is AaModel => Boolean(model));
  }, [baseModels, selected]);

  const columns = useMemo(() => {
    if (isOverall) {
      return [
        { key: "intelligence" as SortKey, label: "智能指数" },
        { key: "coding" as SortKey, label: "编码（%）" },
        { key: "price" as SortKey, label: "价格（$）" },
        { key: "speed" as SortKey, label: "速度（t/s）" },
        { key: "latency" as SortKey, label: "首响（s）" },
        { key: "context" as SortKey, label: "上下文" },
      ];
    }
    const list = [
      { key: "intelligence" as SortKey, label: "智能指数" },
      { key: "coding" as SortKey, label: "编码（%）" },
    ];
    if (baseModels.some((model) => numeric(model.params) != null)) {
      list.push({ key: "params" as SortKey, label: "参数（B）" });
    }
    return list;
  }, [isOverall, baseModels]);

  const compareRows = useMemo(() => {
    if (!isOverall) return BUCKET_COMPARE_ROWS;
    const rows = [...OVERALL_COMPARE_ROWS];
    if (selectedModels.some((model) => contextTokens(model.context) != null)) {
      rows.push(CONTEXT_COMPARE_ROW);
    }
    return rows;
  }, [isOverall, selectedModels]);

  const hasFilter =
    query.trim() !== "" ||
    creator !== "all" ||
    contextFilter !== "all" ||
    priceFilter !== "all" ||
    domesticOnly;

  const resetFilters = () => {
    setQuery("");
    setCreator("all");
    setContextFilter("all");
    setPriceFilter("all");
    setDomesticOnly(false);
  };

  const changeScope = (next: string) => {
    setScope(next);
    setSort({ key: "intelligence", dir: "desc" });
    setSelected([]);
    setCreator("all");
    setContextFilter("all");
    setPriceFilter("all");
    setDomesticOnly(false);
  };

  const sortBy = (key: SortKey) => {
    setSort((previous) =>
      previous.key === key
        ? { key, dir: previous.dir === "asc" ? "desc" : "asc" }
        : { key, dir: defaultDir(key) },
    );
  };

  const toggleCompare = (key: string) => {
    setSelected((previous) =>
      previous.includes(key)
        ? previous.filter((item) => item !== key)
        : previous.length >= 4
          ? previous
          : [...previous, key],
    );
  };

  const metricOptions = isOverall ? OVERALL_METRICS : BUCKET_METRICS;
  const metricSelectOptions = metricOptions.some(
    (option) => option.key === sort.key,
  )
    ? metricOptions
    : [
        ...metricOptions,
        { key: sort.key, label: SORT_LABELS[sort.key] },
      ];

  if (!baseModels.length) {
    return (
      <div className={styles.empty}>
        {board?.error
          ? `AA 榜单暂不可用：${board.error}`
          : "AA 榜单尚未采集，等待下一次定时刷新"}
      </div>
    );
  }

  return (
    <>
      <div className={styles.quickFilters} role="group" aria-label="快捷筛选">
        <button
          type="button"
          className={`${styles.filterPill} ${domesticOnly ? styles.filterPillOn : ""}`}
          aria-pressed={domesticOnly}
          onClick={() => setDomesticOnly((value) => !value)}
        >
          国产模型
        </button>
        <span className={styles.filterNote}>
          {domesticOnly
            ? `国产模型 ${sorted.length} / ${baseModels.length} 个`
            : `全部 ${baseModels.length} 个模型 · 国产 ${domesticCount} 个`}
        </span>
      </div>
      <div className="industry-control is-compact">
        <label className="industry-compact-field">
          <span>范围</span>
          <select
            value={scope}
            onChange={(event) => changeScope(event.target.value)}
            aria-label="榜单范围"
          >
            <option value="overall">综合</option>
            {(board?.buckets ?? [])
              .filter(
                (bucket) => (bucket.models ?? []).length > 0,
              )
              .map((bucket) => (
                <option value={bucket.key} key={bucket.key}>
                  {bucket.label}
                  {bucket.note ? ` ${bucket.note}` : ""}
                </option>
              ))}
          </select>
        </label>
        <label className="industry-compact-field">
          <span>指标</span>
          <select
            value={sort.key}
            onChange={(event) =>
              setSort({
                key: event.target.value as SortKey,
                dir: defaultDir(event.target.value as SortKey),
              })
            }
            aria-label="排序指标"
          >
            {metricSelectOptions.map((option) => (
              <option value={option.key} key={option.key}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        {creators.length > 1 && (
          <label className="industry-compact-field">
            <span>厂商</span>
            <select
              value={creator}
              onChange={(event) => setCreator(event.target.value)}
              aria-label="厂商筛选"
            >
              <option value="all">全部厂商</option>
              {creators.map((name) => (
                <option value={name} key={name}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        )}
        {isOverall && hasContextData && (
          <label className="industry-compact-field">
            <span>上下文</span>
            <select
              value={contextFilter}
              onChange={(event) => setContextFilter(event.target.value)}
              aria-label="上下文筛选"
            >
              <option value="all">不限</option>
              <option value="128000">≥128K</option>
              <option value="256000">≥256K</option>
              <option value="512000">≥512K</option>
              <option value="1000000">≥1M</option>
            </select>
          </label>
        )}
        {isOverall && hasPriceData && (
          <label className="industry-compact-field">
            <span>价格</span>
            <select
              value={priceFilter}
              onChange={(event) => setPriceFilter(event.target.value)}
              aria-label="价格筛选"
            >
              <option value="all">不限</option>
              <option value="free">免费（$0）</option>
              <option value="1">≤ $1</option>
              <option value="5">≤ $5</option>
              <option value="10">≤ $10</option>
              <option value="25">≤ $25</option>
            </select>
          </label>
        )}
        <input
          className={styles.search}
          type="search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="搜索模型或厂商"
          aria-label="搜索模型或厂商"
        />
        {hasFilter && (
          <button
            type="button"
            className={styles.resetButton}
            onClick={resetFilters}
          >
            重置筛选
          </button>
        )}
      </div>

      <div className={styles.summary}>
        <span>
          显示 {sorted.length} / {baseModels.length} 个模型
        </span>
        <span className={styles.scrollHint}>表格可左右滑动</span>
        <span className={styles.summaryHint}>
          {selected.length >= 4
            ? "最多对比 4 个模型"
            : `勾选模型并排对比（已选 ${selected.length} / 4）`}
        </span>
      </div>

      {selectedModels.length > 0 && (
        <div className={styles.compare}>
          <div className={styles.compareHead}>
            <strong className={styles.compareTitle}>模型对比</strong>
            <span className={styles.compareHint}>
              已选 {selectedModels.length} / 4
              {selectedModels.length < 2 ? " · 再勾选 1 个即可并排对比" : ""}
              {selectedModels.length >= 4 ? " · 已达上限" : ""}
            </span>
            <button
              type="button"
              className={styles.resetButton}
              onClick={() => setSelected([])}
            >
              清空对比
            </button>
          </div>
          <div className={styles.compareScroll}>
            <table className={styles.compareTable}>
              <thead>
                <tr>
                  <th scope="col">指标</th>
                  {selectedModels.map((model) => {
                    const key = keyOf(model);
                    return (
                      <th scope="col" key={key}>
                        <div className={styles.compareModel}>
                          <ModelLogo
                            src={model.logoSrc}
                            name={model.creator || model.name}
                          />
                          <div className={styles.compareModelText}>
                            <a href={model.url} target="_blank" rel="noreferrer">
                              {model.label || model.name}
                            </a>
                            <span>{model.creator || "厂商未知"}</span>
                          </div>
                          <button
                            type="button"
                            className={styles.compareRemove}
                            onClick={() => toggleCompare(key)}
                            aria-label={`取消对比 ${model.label || model.name}`}
                            title="取消对比"
                          >
                            ×
                          </button>
                        </div>
                      </th>
                    );
                  })}
                </tr>
              </thead>
              <tbody>
                {compareRows.map((row) => {
                  const values = selectedModels.map(row.value);
                  const numericValues = values.filter(
                    (value): value is number => value != null,
                  );
                  const spread =
                    numericValues.length >= 2
                      ? Math.max(...numericValues) - Math.min(...numericValues)
                      : 0;
                  const best =
                    spread > 1e-9
                      ? row.better === "high"
                        ? Math.max(...numericValues)
                        : Math.min(...numericValues)
                      : null;
                  return (
                    <tr key={row.key}>
                      <th scope="row">{row.label}</th>
                      {selectedModels.map((model, index) => {
                        const value = values[index];
                        const isBest =
                          best != null &&
                          value != null &&
                          Math.abs(value - best) < 1e-9;
                        return (
                          <td
                            key={keyOf(model)}
                            className={isBest ? styles.bestCell : ""}
                          >
                            {row.display(model)}
                            {isBest && (
                              <span className={styles.bestTag}>最优</span>
                            )}
                          </td>
                        );
                      })}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {sorted.length ? (
        <div className={styles.tableScroll}>
          <table
            className={`${styles.table} ${isOverall ? "" : styles.tableCompact}`}
          >
            <thead>
              <tr>
                <th scope="col" className={styles.checkHead}>
                  <span className={styles.srOnly}>对比选择</span>
                </th>
                <th scope="col" className={styles.rankHead}>
                  排名
                </th>
                <th scope="col">模型 / 厂商</th>
                {columns.map((column) => (
                  <th
                    key={column.key}
                    scope="col"
                    className={styles.numHead}
                    aria-sort={
                      sort.key === column.key
                        ? sort.dir === "asc"
                          ? "ascending"
                          : "descending"
                        : "none"
                    }
                  >
                    <button
                      type="button"
                      className={styles.sortButton}
                      onClick={() => sortBy(column.key)}
                      title={`按${SORT_LABELS[column.key]}排序`}
                    >
                      {column.label}
                      <span className={styles.sortMark} aria-hidden>
                        {sort.key === column.key
                          ? sort.dir === "asc"
                            ? "↑"
                            : "↓"
                          : "↕"}
                      </span>
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {sorted.map((model, index) => {
                const key = keyOf(model);
                const isSelected = selected.includes(key);
                const atLimit = !isSelected && selected.length >= 4;
                return (
                  <tr
                    key={key}
                    className={isSelected ? styles.rowSelected : ""}
                  >
                    <td className={styles.checkCell}>
                      <input
                        type="checkbox"
                        checked={isSelected}
                        disabled={atLimit}
                        onChange={() => toggleCompare(key)}
                        aria-label={`对比 ${model.label || model.name}`}
                        title={atLimit ? "最多对比 4 个模型" : undefined}
                      />
                    </td>
                    <td className={styles.rankCell} title="原始榜名次">
                      {formatRank(model.rank ?? index + 1)}
                    </td>
                    <td className={styles.modelCell}>
                      <div className={styles.modelWrap}>
                        <ModelLogo
                          src={model.logoSrc}
                          name={model.creator || model.name}
                        />
                        <div className={styles.modelText}>
                          <a href={model.url} target="_blank" rel="noreferrer">
                            {model.label || model.name}
                          </a>
                          <span>
                            {model.creator || "厂商未知"}
                            {model.tag ? ` · ${model.tag}` : ""}
                          </span>
                        </div>
                      </div>
                    </td>
                    {columns.map((column) => (
                      <td key={column.key} className={styles.numCell}>
                        {cellText(model, column.key)}
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <div className={styles.empty}>
          当前筛选下没有匹配的模型。
          {hasFilter && (
            <button
              type="button"
              className={styles.resetButton}
              onClick={resetFilters}
            >
              重置筛选
            </button>
          )}
        </div>
      )}

      <ScatterPlot
        models={sorted}
        selected={selected}
        onToggle={toggleCompare}
      />

      <details className={styles.notes}>
        <summary>口径与价格说明</summary>
        <ul>
          <li>智能指数为 AA 综合分；编码指数取 FrontierCode-AA 2.0 与 Terminal-Bench 4.1 的平均值，缺失值显示 —。</li>
          <li>价格单位为美元 / 百万 token，价格不参与排名；缺失价格的模型仍保留原始名次。</li>
          <li>筛选和排序不会改变模型的原始榜名次；“国产模型”按厂商归属筛选。</li>
          <li>小模型、微型子榜来自烘焙快照；同一厂商共用一种颜色。</li>
        </ul>
      </details>
    </>
  );
}
