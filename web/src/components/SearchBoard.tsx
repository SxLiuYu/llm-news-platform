/** 全站搜索: keyword search over /api/signals with type, time and topic filters. */
import { useEffect, useRef, useState, type FormEvent } from "react";
import { motion } from "motion/react";
import { readableTitle } from "../lib/title";
import { BookmarkButton } from "./BookmarkButton";
import "./ProductionBoard.css";
import "./Timeline.css";
import layout from "./InsightsBoard.module.css";
import s from "./SearchBoard.module.css";

type SignalTopic = { id?: string; label?: string; label_zh?: string };
type Signal = {
  signal_id: string;
  title: string;
  title_zh?: string;
  summary?: string;
  summary_zh?: string;
  gist_zh?: string;
  url?: string;
  source?: { id?: string; name?: string; tier?: string };
  content_type?: string;
  content_type_label?: string;
  published_at?: string;
  published_at_ms?: number;
  topics?: SignalTopic[];
  channels?: { channel_id?: string; name?: string }[];
};
type SignalsPayload = { total: number; limit: number; offset: number; signals?: Signal[] };
type StatsPayload = {
  items?: { key?: string; label?: string; label_zh?: string; n?: number }[];
};
type TaxonomyPayload = {
  topics?: { id?: string; label?: string; label_zh?: string }[];
};
type TypeOption = { key: string; label: string; n?: number };
type QueryState = { q: string; contentType: string; timeRange: string; topic: string };

const PAGE_SIZE = 20;
const TIME_RANGES = [
  { value: "", label: "全部时间" },
  { value: "7d", label: "近 7 天" },
  { value: "30d", label: "近 30 天" },
  { value: "90d", label: "近 90 天" },
];
const CONTENT_TYPE_LABELS: Record<string, string> = {
  article: "文章",
  paper: "论文",
  podcast: "播客",
  policy: "政策",
  news: "资讯",
  social: "社交",
  video: "视频",
  product: "产品",
};
const TOPIC_LABELS_ZH: Record<string, string> = {
  agents: "AI 智能体",
  models: "基础模型",
  infra: "AI 基础设施",
  regulation: "AI 治理与监管",
  embodied: "具身智能",
  funding: "融资与并购",
  media: "生成式媒体",
  health: "医疗健康 AI",
};
const FALLBACK_TYPES = ["article", "paper", "podcast", "policy"];
const EXAMPLES = ["DeepSeek", "智能体", "OpenAI", "Agent"];

const typeLabel = (signal: Signal) =>
  signal.content_type_label ||
  CONTENT_TYPE_LABELS[signal.content_type || ""] ||
  signal.content_type ||
  "其他";

const topicLabel = (topic: SignalTopic) =>
  topic.label_zh ||
  TOPIC_LABELS_ZH[topic.id || ""] ||
  topic.label ||
  topic.id ||
  "";

const dateText = (signal: Signal) => {
  if (signal.published_at) return signal.published_at.slice(0, 16);
  if (signal.published_at_ms) {
    const stamp =
      signal.published_at_ms > 10_000_000_000
        ? signal.published_at_ms
        : signal.published_at_ms * 1000;
    return new Date(stamp).toLocaleString("zh-CN", { hour12: false }).slice(0, 16);
  }
  return "";
};

const safeUrl = (url?: string) => (url && /^https?:\/\//i.test(url) ? url : "");

function ResultRow({ signal }: { signal: Signal }) {
  const originalTitle = signal.title || "";
  const titleZh = readableTitle(originalTitle, signal.title_zh);
  const summary = signal.summary || "";
  const summaryZh = signal.summary_zh || "";
  const gist = signal.gist_zh || "";
  const shownSummary = summaryZh || gist || summary;
  const href = safeUrl(signal.url);
  const topics = (signal.topics ?? []).map(topicLabel).filter(Boolean).slice(0, 3);
  const channels = (signal.channels ?? [])
    .map((item) => item.name)
    .filter(Boolean)
    .slice(0, 2);
  const date = dateText(signal);

  return (
    <article className={s.row}>
      <div className={s.rowTop}>
        <span className={s.typeTag} data-type={signal.content_type || "other"}>
          {typeLabel(signal)}
        </span>
        <span className={s.source}>{signal.source?.name || "未知来源"}</span>
        {date && <time className={s.date}>{date}</time>}
      </div>
      {href ? (
        <a className={s.rowTitle} href={href} target="_blank" rel="noreferrer">
          {titleZh}
        </a>
      ) : (
        <span className={s.rowTitle}>{titleZh}</span>
      )}
      {titleZh !== originalTitle && originalTitle && (
        <div className={s.origTitle} title="原文标题">
          {originalTitle}
        </div>
      )}
      {shownSummary && (
        <p className={s.summary} title={summaryZh && summaryZh !== summary ? summary : undefined}>
          {shownSummary}
        </p>
      )}
      <div className={s.rowMeta}>
        {topics.map((label, index) => (
          <span className={s.topicTag} key={`${label}-${index}`}>
            {label}
          </span>
        ))}
        {channels.map((name, index) => (
          <span className={s.channelTag} key={`${name}-${index}`}>
            {name}
          </span>
        ))}
        {href && (
          <a className={s.extLink} href={href} target="_blank" rel="noreferrer">
            查看原文 ↗
          </a>
        )}
        <BookmarkButton
          item={{
            id: signal.signal_id,
            title: originalTitle,
            title_zh: signal.title_zh,
            url: href || signal.url,
            source: signal.source?.name,
            date,
            kind: signal.content_type || "article",
          }}
        />
      </div>
    </article>
  );
}

export function SearchBoard() {
  const [input, setInput] = useState("");
  const [hint, setHint] = useState("");
  const [query, setQuery] = useState("");
  const [contentType, setContentType] = useState("");
  const [timeRange, setTimeRange] = useState("");
  const [topic, setTopic] = useState("");
  const [results, setResults] = useState<Signal[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [moreError, setMoreError] = useState("");
  const [searched, setSearched] = useState(false);
  const [typeOptions, setTypeOptions] = useState<TypeOption[]>(
    FALLBACK_TYPES.map((key) => ({ key, label: CONTENT_TYPE_LABELS[key] })),
  );
  const [topicOptions, setTopicOptions] = useState<{ id: string; label: string }[]>([]);
  const [signalCount, setSignalCount] = useState<number | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const controllerRef = useRef<AbortController | null>(null);
  const requestIdRef = useRef(0);

  // filter metadata: content types with counts and taxonomy topics with Chinese labels
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/stats?group_by=content_type", { signal: controller.signal })
      .then((res) => (res.ok ? (res.json() as Promise<StatsPayload>) : null))
      .then((data) => {
        const items = (data?.items ?? []).filter((item) => item.key);
        if (!items.length) return;
        const options = items.map((item) => ({
          key: String(item.key),
          label:
            item.label_zh ||
            item.label ||
            CONTENT_TYPE_LABELS[String(item.key)] ||
            String(item.key),
          n: typeof item.n === "number" ? item.n : undefined,
        }));
        setTypeOptions(options);
        setSignalCount(options.reduce((sum, item) => sum + (item.n ?? 0), 0));
      })
      .catch(() => {});
    fetch("/api/taxonomy", { signal: controller.signal })
      .then((res) => (res.ok ? (res.json() as Promise<TaxonomyPayload>) : null))
      .then((data) => {
        const items = (data?.topics ?? [])
          .filter((item) => item.id)
          .map((item) => ({
            id: String(item.id),
            label:
              item.label_zh ||
              TOPIC_LABELS_ZH[String(item.id)] ||
              item.label ||
              String(item.id),
          }));
        setTopicOptions(items);
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => () => controllerRef.current?.abort(), []);

  // `/` or Ctrl/Cmd+K focuses the search box, matching the global search shortcut
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      const typing =
        tag === "input" ||
        tag === "textarea" ||
        tag === "select" ||
        Boolean(target?.isContentEditable);
      const slash =
        event.key === "/" && !typing && !event.ctrlKey && !event.metaKey && !event.altKey;
      const cmdK = (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k";
      if (!slash && !cmdK) return;
      event.preventDefault();
      inputRef.current?.focus();
      inputRef.current?.select();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const runSearch = async (state: QueryState, offset: number, append: boolean) => {
    const trimmed = state.q.trim();
    if (!trimmed) return;
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    const requestId = ++requestIdRef.current;
    if (append) {
      setLoadingMore(true);
      setMoreError("");
    } else {
      setLoading(true);
      setLoadingMore(false);
      setError("");
      setMoreError("");
    }
    const params = new URLSearchParams({
      q: trimmed,
      limit: String(PAGE_SIZE),
      offset: String(offset),
      compact: "true",
    });
    if (state.contentType) params.set("content_type", state.contentType);
    if (state.timeRange) params.set("since", state.timeRange);
    if (state.topic) params.set("topic", state.topic);
    try {
      const res = await fetch(`/api/signals?${params.toString()}`, {
        cache: "no-store",
        signal: controller.signal,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const payload = (await res.json()) as SignalsPayload;
      if (requestId !== requestIdRef.current) return;
      const incoming = Array.isArray(payload.signals) ? payload.signals : [];
      setResults((prev) => (append ? [...prev, ...incoming] : incoming));
      setTotal(Number(payload.total) || 0);
      setError("");
      setMoreError("");
    } catch (err) {
      if (controller.signal.aborted || requestId !== requestIdRef.current) return;
      const message = err instanceof Error ? err.message : String(err);
      if (append) {
        setMoreError(message);
      } else {
        setError(message);
        setResults([]);
        setTotal(0);
      }
    } finally {
      if (requestId === requestIdRef.current) {
        setLoading(false);
        setLoadingMore(false);
      }
    }
  };

  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) {
      setHint("请输入关键词后再搜索");
      inputRef.current?.focus();
      return;
    }
    setHint("");
    setQuery(trimmed);
    setSearched(true);
    void runSearch({ q: trimmed, contentType, timeRange, topic }, 0, false);
  };

  const updateFilter = (
    patch: Partial<Pick<QueryState, "contentType" | "timeRange" | "topic">>,
  ) => {
    const next = {
      contentType: patch.contentType ?? contentType,
      timeRange: patch.timeRange ?? timeRange,
      topic: patch.topic ?? topic,
    };
    if (patch.contentType !== undefined) setContentType(patch.contentType);
    if (patch.timeRange !== undefined) setTimeRange(patch.timeRange);
    if (patch.topic !== undefined) setTopic(patch.topic);
    if (query) {
      setSearched(true);
      void runSearch({ q: query, ...next }, 0, false);
    }
  };

  const clearFilters = () => {
    setContentType("");
    setTimeRange("");
    setTopic("");
    if (query) {
      void runSearch({ q: query, contentType: "", timeRange: "", topic: "" }, 0, false);
    }
  };

  const retry = () => {
    if (query) void runSearch({ q: query, contentType, timeRange, topic }, 0, false);
  };

  const loadMore = () => {
    if (!query || loading || loadingMore) return;
    void runSearch({ q: query, contentType, timeRange, topic }, results.length, true);
  };

  const runExample = (text: string) => {
    setInput(text);
    setHint("");
    setQuery(text);
    setSearched(true);
    void runSearch({ q: text, contentType, timeRange, topic }, 0, false);
  };

  const hasFilters = Boolean(contentType || timeRange || topic);
  const typeTabs = [{ key: "", label: "全部" }, ...typeOptions];

  return (
    <div className={`production-board ${layout.shell}`}>
      <motion.div
        className="industry-page pd-native-page"
        initial={{ opacity: 0.55, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
      >
        <section className={`industry-card ${s.card}`} data-brand="search">
          <div className="industry-card-head">
            <div className="industry-head-brand">
              <span className="industry-head-logo">搜</span>
              <div>
                <h2>全站搜索</h2>
                <p>
                  {searched
                    ? `“${query}” · 共 ${total} 条结果${
                        results.length < total ? `，已显示 ${results.length} 条` : ""
                      }`
                    : `检索全站资讯的标题与摘要${
                        signalCount ? ` · 共 ${signalCount} 条信号` : ""
                      }`}
                </p>
              </div>
            </div>
          </div>

          <form className={s.searchForm} onSubmit={submit} role="search" aria-busy={loading}>
            <div className={s.searchBox}>
              <input
                ref={inputRef}
                className={s.input}
                type="search"
                value={input}
                onChange={(event) => {
                  setInput(event.target.value);
                  if (hint) setHint("");
                }}
                placeholder="搜索标题或摘要，例如 DeepSeek、智能体、OpenAI…"
                aria-label="搜索关键词"
                autoComplete="off"
                spellCheck={false}
              />
              <button className={s.submit} type="submit">
                {loading ? "搜索中…" : "搜索"}
              </button>
            </div>
            <div className={s.searchHintRow}>
              <span>
                按 <kbd>/</kbd> 或 <kbd>Ctrl</kbd>+<kbd>K</kbd> 聚焦搜索框
              </span>
              {hint && (
                <span className={s.hintError} role="alert">
                  {hint}
                </span>
              )}
            </div>
          </form>

          <div className={s.filterBar}>
            <div className={s.filterGroup}>
              <span className={s.filterLabel}>类型</span>
              <div className={s.tabs} role="tablist" aria-label="内容类型">
                {typeTabs.map((item) => (
                  <button
                    key={item.key || "all"}
                    type="button"
                    role="tab"
                    aria-selected={contentType === item.key}
                    className={`${s.tab} ${contentType === item.key ? s.tabOn : ""}`}
                    onClick={() => updateFilter({ contentType: item.key })}
                  >
                    {item.label}
                    {typeof item.n === "number" && (
                      <span className={s.tabCount}>{item.n}</span>
                    )}
                  </button>
                ))}
              </div>
            </div>
            <div className={s.filterGroup}>
              <label className={s.selectField}>
                <span>时间</span>
                <select
                  value={timeRange}
                  onChange={(event) => updateFilter({ timeRange: event.target.value })}
                >
                  {TIME_RANGES.map((range) => (
                    <option key={range.value} value={range.value}>
                      {range.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className={s.selectField}>
                <span>主题</span>
                <select
                  value={topic}
                  onChange={(event) => updateFilter({ topic: event.target.value })}
                >
                  <option value="">全部主题</option>
                  {topicOptions.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </label>
              {hasFilters && (
                <button type="button" className={s.clearBtn} onClick={clearFilters}>
                  清除筛选
                </button>
              )}
            </div>
          </div>

          <div className={s.body}>
            {!searched && !loading ? (
              <div className={s.state}>
                <div className={s.stateTitle}>搜索全站资讯</div>
                <p>
                  输入关键词，检索已入库信号的标题与摘要，可按内容类型、时间范围和主题筛选。试试：
                </p>
                <div className={s.examples}>
                  {EXAMPLES.map((example) => (
                    <button
                      key={example}
                      type="button"
                      className={s.example}
                      onClick={() => runExample(example)}
                    >
                      {example}
                    </button>
                  ))}
                </div>
              </div>
            ) : loading ? (
              <div className={s.loadingBox}>
                <div className="pd-board-loading">
                  <span />
                  <span />
                </div>
                <p>正在搜索“{query}”…</p>
              </div>
            ) : error ? (
              <div className={s.state} role="alert">
                <div className={s.stateTitle}>搜索失败</div>
                <p>接口请求失败：{error}</p>
                <button type="button" className={s.example} onClick={retry}>
                  重试
                </button>
              </div>
            ) : !results.length ? (
              <div className={s.state}>
                <div className={s.stateTitle}>没有找到相关结果</div>
                <p>没有与“{query}”匹配的内容，试试更换关键词或放宽筛选条件。</p>
                {hasFilters && (
                  <button type="button" className={s.example} onClick={clearFilters}>
                    清除筛选
                  </button>
                )}
              </div>
            ) : (
              <>
                <div className={s.list}>
                  {results.map((signal) => (
                    <ResultRow key={signal.signal_id} signal={signal} />
                  ))}
                </div>
                <div className={s.footer}>
                  {moreError ? (
                    <span className={s.hintError}>加载更多失败：{moreError}</span>
                  ) : results.length < total ? (
                    <span>
                      已显示 {results.length} / {total} 条
                    </span>
                  ) : (
                    <span>已显示全部 {total} 条结果</span>
                  )}
                  {results.length < total && (
                    <button
                      type="button"
                      className={s.moreBtn}
                      onClick={loadMore}
                      disabled={loadingMore}
                    >
                      {loadingMore
                        ? "加载中…"
                        : `加载更多（剩余 ${total - results.length} 条）`}
                    </button>
                  )}
                </div>
              </>
            )}
          </div>

          <div className="industry-card-foot">
            搜索范围为已入库信号的标题与摘要，按发布时间倒序；英文内容显示机器翻译，原文保留在标题下方。点击标题打开原文。
          </div>
        </section>
      </motion.div>
    </div>
  );
}
