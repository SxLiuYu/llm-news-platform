/** 今日要闻: the rule-generated daily brief plus the day's hot keywords and clusters.
 *
 * Reads /api/briefs/latest (structured sections when the API provides them,
 * otherwise a safe Markdown renderer) and /api/daily (keywords + clusters).
 * Everything is rendered as React nodes: no raw HTML and no LLM call. */
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { motion } from "motion/react";
import { BookmarkButton } from "./BookmarkButton";
import "./ProductionBoard.css";
import "./Timeline.css";
import s from "./InsightsBoard.module.css";
import b from "./DailyBriefBoard.module.css";

const EXT = { target: "_blank", rel: "noreferrer" };

type BriefItem = {
  title: string;
  title_zh?: string;
  url?: string;
  source?: string;
  source_tier?: string;
  published_at?: string;
  summary?: string;
  summary_zh?: string;
  gist_zh?: string;
  points_zh?: string[];
};
type BriefSource = {
  title: string;
  title_zh?: string;
  url?: string;
  source?: string;
  tier?: string;
  published_at?: string;
  snippet?: string;
};
type BriefCard = {
  id?: string;
  title: string;
  title_zh?: string;
  url?: string;
  source?: string;
  published_at?: string;
  whats_new?: string;
  points?: string[];
  sources?: BriefSource[];
  source_count?: number;
  article_count?: number;
  entities?: string[];
  topics?: string[];
};
type BriefSection = { name: string; items: BriefItem[]; cards?: BriefCard[] };
type Brief = {
  brief_id?: string;
  kind?: string;
  day?: string;
  title?: string;
  subtitle?: string;
  markdown?: string;
  created_at?: number;
  sections?: BriefSection[];
};
type DailyKeyword = { term: string; term_zh?: string; heat: number; delta: number; count?: number; prev?: number };
type DailyHot = {
  id: string;
  heat: number;
  badge?: string;
  participants?: number;
  cluster_id?: string;
  title?: string;
  title_zh?: string;
  url?: string;
  source?: string;
};
type Daily = { date?: string; hot?: DailyHot[]; keywords?: DailyKeyword[] };

type Loaded<T> = { status: number; data: T | null };
type BriefState =
  | { status: "loading"; daily: Daily | null }
  | { status: "ok"; brief: Brief; daily: Daily | null }
  | { status: "empty"; daily: Daily | null }
  | { status: "error"; message: string; daily: Daily | null };

/** Leftover translation placeholders that must never be shown as a label */
const TERM_RESIDUE = /(?:D1TERM|D1术语|ZXQ)\d+(?:QXZ|QZX)/;

/** Chinese labels for the rule taxonomy's English terms; used when term_zh is empty */
const KEYWORD_ZH: Record<string, string> = {
  "AI Agents": "AI 智能体",
  "Foundation Models": "基础模型",
  "AI Infrastructure": "AI 基础设施",
  "AI Governance": "AI 治理",
  "Embodied AI": "具身智能",
  "Funding & M&A": "融资与并购",
  "Generative Media": "生成式媒体",
  "AI in Health": "AI 医疗健康",
  "European Union": "欧盟",
  Google: "谷歌",
  Microsoft: "微软",
  NVIDIA: "英伟达",
};

async function getJson<T>(path: string, signal: AbortSignal): Promise<Loaded<T>> {
  let res: Response;
  try {
    res = await fetch(path, { signal, cache: "no-store" });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new Error("无法连接本地 API");
  }
  if (res.status === 404) return { status: 404, data: null };
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return { status: res.status, data: (await res.json()) as T };
}

type HotInfo = { title?: string; title_zh?: string; url?: string; source?: string };
const SIGNAL_CACHE = new Map<string, HotInfo>();

/** Older /api/daily payloads only carry hot ids; resolve their titles via /api/signals/{id} */
async function enrichHot(daily: Daily, signal: AbortSignal): Promise<Daily> {
  const hot = Array.isArray(daily.hot) ? daily.hot : [];
  const missing = hot.filter((entry) => entry?.id && !entry.title).slice(0, 5);
  if (!missing.length) return daily;
  const details = await Promise.all(
    missing.map(async (entry): Promise<readonly [string, HotInfo] | null> => {
      const cached = SIGNAL_CACHE.get(entry.id);
      if (cached) return [entry.id, cached] as const;
      try {
        const res = await getJson<{
          title?: string;
          url?: string;
          source?: { name?: string };
          analysis?: { title_zh?: string };
        }>(`/api/signals/${encodeURIComponent(entry.id)}`, signal);
        if (!res.data) return null;
        const info: HotInfo = {
          title: res.data.title,
          title_zh: res.data.analysis?.title_zh || undefined,
          url: res.data.url,
          source: res.data.source?.name,
        };
        SIGNAL_CACHE.set(entry.id, info);
        return [entry.id, info] as const;
      } catch {
        return null;
      }
    }),
  );
  const byId = new Map(details.filter((item): item is readonly [string, HotInfo] => item !== null));
  return {
    ...daily,
    hot: hot.map((entry) => {
      const info = byId.get(entry.id);
      if (!info) return entry;
      return { ...entry, ...info };
    }),
  };
}

function useDailyBrief() {
  const [state, setState] = useState<BriefState>({ status: "loading", daily: null });
  const [busy, setBusy] = useState(true);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    let alive = true;
    void (async () => {
      const [briefRes, dailyRes] = await Promise.allSettled([
        getJson<Brief>("/api/briefs/latest", controller.signal),
        getJson<Daily>("/api/daily", controller.signal),
      ]);
      if (!alive) return;
      let daily = dailyRes.status === "fulfilled" ? dailyRes.value.data : null;
      if (daily) daily = await enrichHot(daily, controller.signal);
      if (!alive) return;
      if (briefRes.status === "rejected") {
        const reason = briefRes.reason;
        const message = reason instanceof Error ? reason.message : String(reason);
        setState({ status: "error", message, daily });
      } else if (briefRes.value.status === 404 || !briefRes.value.data) {
        setState({ status: "empty", daily });
      } else {
        setState({ status: "ok", brief: briefRes.value.data, daily });
      }
      setBusy(false);
    })().catch((error) => {
      if (!alive) return;
      setState({
        status: "error",
        message: error instanceof Error ? error.message : String(error),
        daily: null,
      });
      setBusy(false);
    });
    return () => {
      alive = false;
      controller.abort();
    };
  }, [nonce]);

  const reload = useCallback(() => {
    setBusy(true);
    setNonce((value) => value + 1);
  }, []);
  return { state, busy, reload };
}

/** Inline Markdown: **bold**, [label](url), and plain text. Unsafe schemes stay text. */
function renderInline(text: string, keyBase: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let cursor = 0;
  let n = 0;
  while (cursor < text.length) {
    const rest = text.slice(cursor);
    const bold = /^\*\*([^*]+)\*\*/.exec(rest);
    if (bold) {
      const id = `${keyBase}-b${n++}`;
      nodes.push(<strong key={id}>{renderInline(bold[1], id)}</strong>);
      cursor += bold[0].length;
      continue;
    }
    if (rest.startsWith("[")) {
      const close = rest.indexOf("](");
      if (close > 0) {
        let depth = 1;
        let j = close + 2;
        while (j < rest.length && depth > 0) {
          if (rest[j] === "(") depth += 1;
          else if (rest[j] === ")") depth -= 1;
          j += 1;
        }
        if (depth === 0) {
          const label = rest.slice(1, close);
          const url = rest.slice(close + 2, j - 1).trim();
          if (/^(https?:\/\/|mailto:)/i.test(url)) {
            const id = `${keyBase}-a${n++}`;
            nodes.push(
              <a key={id} href={url} {...EXT}>
                {renderInline(label, id)}
              </a>,
            );
          } else {
            nodes.push(...renderInline(label, `${keyBase}-t${n++}`));
          }
          cursor += j;
          continue;
        }
      }
    }
    const nextBold = rest.indexOf("**", 1);
    const nextLink = rest.indexOf("[", 1);
    let end = rest.length;
    if (nextBold > 0) end = Math.min(end, nextBold);
    if (nextLink > 0) end = Math.min(end, nextLink);
    nodes.push(rest.slice(0, end));
    cursor += end;
  }
  return nodes;
}

/** Safe block Markdown for the fallback path: headings, quotes, lists, paragraphs, rules. */
function buildMarkdownBlocks(text: string): ReactNode[] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  let key = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i += 1;
      continue;
    }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line);
    if (heading) {
      const id = key++;
      const content = renderInline(heading[2], `h${id}`);
      if (heading[1].length === 1) blocks.push(<h3 key={id}>{content}</h3>);
      else if (heading[1].length === 2) blocks.push(<h4 key={id}>{content}</h4>);
      else blocks.push(<h5 key={id}>{content}</h5>);
      i += 1;
      continue;
    }
    if (/^---+\s*$/.test(line)) {
      blocks.push(<hr key={key++} />);
      i += 1;
      continue;
    }
    if (line.startsWith(">")) {
      const quote: string[] = [];
      while (i < lines.length && lines[i].startsWith(">")) {
        quote.push(lines[i].replace(/^>\s?/, ""));
        i += 1;
      }
      blocks.push(<blockquote key={key++}>{renderInline(quote.join(" "), `q${key}`)}</blockquote>);
      continue;
    }
    if (/^\s*[-*]\s+/.test(line)) {
      const items: { head: string; notes: string[] }[] = [];
      while (i < lines.length) {
        const match = /^\s*[-*]\s+(.*)$/.exec(lines[i]);
        if (!match) break;
        const notes: string[] = [];
        i += 1;
        while (i < lines.length && /^\s{2,}\S/.test(lines[i]) && !/^\s*[-*]\s+/.test(lines[i])) {
          notes.push(lines[i].trim());
          i += 1;
        }
        items.push({ head: match[1], notes });
      }
      const id = key++;
      blocks.push(
        <ul key={id} className={b.mdList}>
          {items.map((entry, idx) => (
            <li key={idx}>
              <span>{renderInline(entry.head, `l${id}-${idx}`)}</span>
              {entry.notes.map((note, noteIndex) => (
                <p key={noteIndex}>{renderInline(note, `ln${id}-${idx}-${noteIndex}`)}</p>
              ))}
            </li>
          ))}
        </ul>,
      );
      continue;
    }
    const para: string[] = [line.trim()];
    i += 1;
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^(#{1,4}\s|>|---+\s*$|\s*[-*]\s+)/.test(lines[i])
    ) {
      para.push(lines[i].trim());
      i += 1;
    }
    const joined = para.join(" ").replace(/^_(.+)_$/, "$1");
    blocks.push(<p key={key++}>{renderInline(joined, `p${key}`)}</p>);
  }
  return blocks;
}

function Markdown({ text }: { text: string }) {
  const blocks = useMemo(() => buildMarkdownBlocks(text), [text]);
  return <div className={b.md}>{blocks}</div>;
}

type MarkdownBrief = {
  title: string;
  subtitle: string;
  intro: string;
  sections: { name: string; body: string }[];
  foot: string;
};

/** Fallback parser for /api/briefs/latest when the API returns only markdown */
function splitMarkdownBrief(markdown: string): MarkdownBrief {
  const lines = markdown.replace(/\r\n?/g, "\n").split("\n");
  let title = "";
  let subtitle = "";
  const intro: string[] = [];
  const foot: string[] = [];
  const sections: { name: string; body: string[] }[] = [];
  let current: { name: string; body: string[] } | null = null;
  let inFoot = false;
  for (const line of lines) {
    if (!title && line.startsWith("# ")) {
      title = line.slice(2).trim();
      continue;
    }
    if (!subtitle && line.startsWith("> ")) {
      subtitle = line.slice(2).trim();
      continue;
    }
    if (/^---+\s*$/.test(line)) {
      inFoot = true;
      current = null;
      continue;
    }
    if (inFoot) {
      foot.push(line);
      continue;
    }
    if (line.startsWith("## ")) {
      current = { name: line.slice(3).trim(), body: [] };
      sections.push(current);
      continue;
    }
    if (current) current.body.push(line);
    else intro.push(line);
  }
  return {
    title,
    subtitle,
    intro: intro.join("\n").trim(),
    sections: sections.map((section) => ({
      name: section.name,
      body: section.body.join("\n").trim(),
    })),
    foot: foot.join("\n").trim(),
  };
}

function markdownItemCount(body: string): number {
  return (body.match(/^\s*[-*]\s+/gm) ?? []).length;
}

function BriefRow({ item }: { item: BriefItem }) {
  const title = item.title_zh || item.title;
  const original = item.title_zh && item.title_zh !== item.title ? item.title : "";
  return (
    <li className={b.item}>
      <div className={b.itemHead}>
        {item.url ? (
          <a className={b.itemTitle} href={item.url} {...EXT} title={original || undefined}>
            {title}
          </a>
        ) : (
          <span className={b.itemTitle}>{title}</span>
        )}
        {(item.source || item.published_at) && (
          <span className={b.itemMeta}>
            {item.source && <span>{item.source}</span>}
            {item.published_at && <time>{item.published_at}</time>}
          </span>
        )}
        <BookmarkButton
          item={{
            id: item.url || `brief:${item.title}`,
            title: item.title,
            title_zh: item.title_zh,
            url: item.url,
            source: item.source,
            date: item.published_at,
            kind: "brief",
          }}
        />
      </div>
      {original && <div className={b.itemOrig}>{original}</div>}
      {item.summary && <p className={b.itemSummary}>{item.summary}</p>}
    </li>
  );
}

function NewsCard({ card, index }: { card: BriefCard; index: number }) {
  const [conclusionOpen, setConclusionOpen] = useState(false);
  const [conclusionClamped, setConclusionClamped] = useState(false);
  const [referencesOpen, setReferencesOpen] = useState(false);
  const conclusionRef = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    const element = conclusionRef.current;
    if (!element || conclusionOpen) return;
    const measure = () => setConclusionClamped(element.scrollHeight > element.clientHeight + 1);
    measure();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", measure);
      return () => window.removeEventListener("resize", measure);
    }
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [card.whats_new, conclusionOpen]);

  const title = card.title_zh || card.title;
  const original = card.title_zh && card.title_zh !== card.title ? card.title : "";
  const sources = card.sources ?? [];
  const entities = (card.entities ?? []).slice(0, 2);
  const topics = (card.topics ?? []).slice(0, 2);
  const articleCount = card.article_count ?? sources.length;
  const sourceNames = Array.from(
    new Set(
      sources
        .map((source) => source.source?.trim())
        .filter((name): name is string => Boolean(name)),
    ),
  );
  if (sourceNames.length === 0 && card.source) sourceNames.push(card.source);
  const sourceSummary = `${sourceNames.slice(0, 2).join("、")}${sourceNames.length > 2 ? "…" : ""}`;
  return (
    <li className={b.card}>
      <div className={b.cardTop}>
        <span className={b.cardRank}>{String(index + 1).padStart(2, "0")}</span>
        <div className={b.cardHead}>
          {card.url ? (
            <a className={b.cardTitle} href={card.url} {...EXT} title={original || undefined}>
              {title}
            </a>
          ) : (
            <span className={b.cardTitle} title={original || undefined}>
              {title}
            </span>
          )}
        </div>
        <BookmarkButton
          item={{
            id: card.url || `brief-card:${card.id || card.title}`,
            title: card.title,
            title_zh: card.title_zh,
            url: card.url,
            source: card.source,
            date: card.published_at,
            kind: "brief",
          }}
        />
      </div>
      <div className={b.cardNew}>
        {card.whats_new && (
          <>
            <p
              ref={conclusionRef}
              className={`${b.cardNewText}${conclusionOpen ? ` ${b.cardNewTextOpen}` : ""}`}
            >
              {card.whats_new}
            </p>
            {(conclusionClamped || conclusionOpen) && (
              <button
                type="button"
                className={b.textToggle}
                aria-expanded={conclusionOpen}
                onClick={() => setConclusionOpen((value) => !value)}
              >
                {conclusionOpen ? "收起" : "展开"}
              </button>
            )}
          </>
        )}
        {(entities.length > 0 || topics.length > 0) && (
          <div className={b.cardTags}>
            {topics.map((topic) => (
              <span className={b.cardTopic} key={`topic-${topic}`}>
                {topic}
              </span>
            ))}
            {entities.map((entity) => (
              <span className={b.cardEntity} key={`entity-${entity}`}>
                {entity}
              </span>
            ))}
          </div>
        )}
      </div>
      <div className={b.cardSupport}>
        <div className={b.cardSupportHead}>
          <span>
            资讯支撑 · {articleCount} 篇{sourceSummary ? ` · ${sourceSummary}` : ""}
          </span>
          {sources.length > 0 && (
            <button
              type="button"
              className={b.referenceToggle}
              aria-expanded={referencesOpen}
              onClick={() => setReferencesOpen((value) => !value)}
            >
              {referencesOpen ? "收起参考" : "查看参考"}
            </button>
          )}
        </div>
        {referencesOpen && (
          <ul className={b.supportList}>
            {sources.map((source, sourceIndex) => {
              const sourceTitle = source.title_zh || source.title;
              const sourceOriginal =
                source.title_zh && source.title_zh !== source.title ? source.title : "";
              return (
                <li className={b.supportItem} key={`${source.url || sourceTitle}-${sourceIndex}`}>
                  <div className={b.supportHead}>
                    {source.url ? (
                      <a
                        className={b.supportTitle}
                        href={source.url}
                        {...EXT}
                        title={sourceOriginal || undefined}
                      >
                        {sourceTitle}
                      </a>
                    ) : (
                      <span className={b.supportTitle} title={sourceOriginal || undefined}>
                        {sourceTitle}
                      </span>
                    )}
                    <span className={b.supportMeta}>
                      {source.source && <span>{source.source}</span>}
                      {source.published_at && <time>{source.published_at}</time>}
                    </span>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </li>
  );
}

function KeywordCard({ keywords, date }: { keywords: DailyKeyword[]; date?: string }) {
  const maxHeat = Math.max(1, ...keywords.map((item) => Math.abs(Number(item.heat) || 0)));
  return (
    <section className="industry-card">
      <div className="industry-card-head">
        <div className="industry-head-brand">
          <span className="industry-head-logo">词</span>
          <div>
            <h2>今日热词</h2>
            <p>
              按今日资讯的主题与实体标签统计{date ? ` · ${date}` : ""} · {keywords.length} 个
            </p>
          </div>
        </div>
      </div>
      <div className={b.asideBody}>
        {keywords.length ? (
          <ul className={b.kwList}>
            {keywords.map((item) => {
              const zh = item.term_zh && !TERM_RESIDUE.test(item.term_zh) ? item.term_zh : "";
              const label = zh || KEYWORD_ZH[item.term] || item.term;
              const heat = Math.max(0, Math.min(100, Number(item.heat) || 0));
              const delta = Number(item.delta) || 0;
              const counts =
                item.count != null
                  ? `今日 ${item.count} 条${item.prev != null ? `，昨日 ${item.prev} 条` : ""}`
                  : "";
              return (
                <li
                  className={b.kwRow}
                  key={item.term}
                  title={[label !== item.term ? item.term : "", counts, `热度 ${Math.round(heat)}`].filter(Boolean).join(" · ")}
                >
                  <span className={b.kwTerm}>{label}</span>
                  <span className={b.kwBar} aria-hidden>
                    <i style={{ width: `${Math.max(4, (heat / maxHeat) * 100)}%` }} />
                  </span>
                  <span className={b.kwHeat}>
                    {item.count != null ? `${item.count}条` : Math.round(heat)}
                  </span>
                  <span className={delta >= 0 ? b.kwUp : b.kwDown}>
                    {delta > 0 ? `+${delta}` : delta}
                  </span>
                </li>
              );
            })}
          </ul>
        ) : (
          <div className="industry-rank-empty">暂无热词数据</div>
        )}
        {keywords.length > 0 && (
          <div className={b.kwNote}>
            来自今日资讯已有的主题/实体标签，不是编造词表：右侧数字是今日出现条数，进度条为今日条数按最高值归一，+/- 为较昨日增量（同一归一尺度）。
          </div>
        )}
      </div>
    </section>
  );
}

function HotCard({ hot, date }: { hot: DailyHot[]; date?: string }) {
  return (
    <section className="industry-card">
      <div className="industry-card-head">
        <div className="industry-head-brand">
          <span className="industry-head-logo">热</span>
          <div>
            <h2>每日聚类热度</h2>
            <p>
              跨来源报道聚类{date ? ` · ${date}` : ""} · {hot.length} 组
            </p>
          </div>
        </div>
      </div>
      <div className={b.asideBody}>
        {hot.length ? (
          <ol className={b.hotList}>
            {hot.map((entry, index) => {
              const label = entry.title_zh || entry.title || `聚类热点 ${index + 1}`;
              const original =
                entry.title_zh && entry.title && entry.title_zh !== entry.title ? entry.title : "";
              const body = (
                <>
                  <span className={b.hotRank}>{index + 1}</span>
                  <span className={b.hotText}>
                    <strong title={original || undefined}>{label}</strong>
                    <span className={b.hotMeta}>
                      <span>热度 {entry.heat}</span>
                      {entry.participants != null && <span>{entry.participants} 个来源</span>}
                      {entry.source && <span>{entry.source}</span>}
                      {entry.badge && <span>{entry.badge}</span>}
                    </span>
                  </span>
                </>
              );
              return (
                <li className={b.hotRow} key={`${entry.id}-${index}`}>
                  {entry.url ? (
                    <a href={entry.url} {...EXT}>
                      {body}
                    </a>
                  ) : (
                    <div className={b.hotStatic}>{body}</div>
                  )}
                </li>
              );
            })}
          </ol>
        ) : (
          <div className="industry-rank-empty">暂无聚类热度数据</div>
        )}
      </div>
    </section>
  );
}

export function DailyBriefBoard() {
  const { state, busy, reload } = useDailyBrief();
  const brief = state.status === "ok" ? state.brief : null;
  const daily = state.daily;
  const markdown = brief?.markdown;
  const md = useMemo(() => (markdown ? splitMarkdownBrief(markdown) : null), [markdown]);
  const sections = brief?.sections?.length ? brief.sections : [];
  const title = brief?.title || md?.title || "今日要闻";
  const subtitle = brief?.subtitle || md?.subtitle || "";
  const day = brief?.day || daily?.date || "";
  const itemCount = sections.length
    ? sections.reduce((total, section) => total + section.items.length, 0)
    : (md?.sections.reduce((total, section) => total + markdownItemCount(section.body), 0) ?? 0);
  const keywords = daily?.keywords ?? [];
  const hot = daily?.hot ?? [];
  const hasAside = keywords.length > 0 || hot.length > 0;

  const header =
    state.status === "loading" ? null : (
      <header className={b.hero}>
        <div className={b.heroMain}>
          <span className={b.kicker}>
            今日要闻 · {brief?.kind === "weekly" ? "周报" : "日报"}
          </span>
          <h1 className={b.heroTitle}>
            {state.status === "empty"
              ? "今天还没有日报"
              : state.status === "error"
                ? "今日要闻"
                : title}
          </h1>
          <p className={b.heroSub}>
            {state.status === "empty"
              ? "日报由采集任务按时间窗自动生成，生成后会在这里显示日期、板块要点与原文链接。"
              : state.status === "error"
                ? `日报加载失败：${state.message}`
                : subtitle || "规则生成的今日要闻，按板块分组。"}
          </p>
          {state.status === "ok" && (
            <div className={b.stats}>
              {day && <span>日期 {day}</span>}
              {sections.length > 0 && <span>{sections.length} 个板块</span>}
              {itemCount > 0 && <span>{itemCount} 篇资讯</span>}
              {daily?.date && <span>热词与聚类 {daily.date}</span>}
            </div>
          )}
        </div>
        <div className={b.heroActions}>
          <button type="button" className={b.refresh} onClick={reload} disabled={busy}>
            {busy ? "刷新中…" : "刷新"}
          </button>
        </div>
      </header>
    );

  const body = (
    <div className={hasAside ? b.layout : b.layoutSingle}>
      <main className={b.main}>
        {state.status === "ok" &&
          sections.map((section) => (
            <section className="industry-card" key={section.name}>
              <div className="industry-card-head">
                <div className="industry-head-brand">
                  <span className="industry-head-logo">{section.name.slice(0, 1)}</span>
                  <div>
                    <h2>{section.name}</h2>
                    <p>
                      {section.cards?.length
                        ? `${section.cards.length} 个新进展 · 综合 ${section.items.length} 篇资讯`
                        : `${section.items.length} 条要闻 · 点击标题打开原文`}
                    </p>
                  </div>
                </div>
              </div>
              <div className={b.sectionBody}>
                {section.cards?.length ? (
                  <ol className={b.cards}>
                    {section.cards.map((card, index) => (
                      <NewsCard
                        card={card}
                        index={index}
                        key={`${card.id || card.url || card.title}-${index}`}
                      />
                    ))}
                  </ol>
                ) : section.items.length ? (
                  <ol className={b.items}>
                    {section.items.map((item, index) => (
                      <BriefRow item={item} key={`${item.url || item.title}-${index}`} />
                    ))}
                  </ol>
                ) : (
                  <div className="industry-rank-empty">这个板块暂无条目</div>
                )}
              </div>
            </section>
          ))}
        {state.status === "ok" &&
          sections.length === 0 &&
          md?.sections.map((section) => (
            <section className="industry-card" key={section.name}>
              <div className="industry-card-head">
                <div className="industry-head-brand">
                  <span className="industry-head-logo">{section.name.slice(0, 1)}</span>
                  <div>
                    <h2>{section.name}</h2>
                    <p>{markdownItemCount(section.body)} 条要闻 · 点击标题打开原文</p>
                  </div>
                </div>
              </div>
              <div className={b.sectionBody}>
                {section.body ? (
                  <Markdown text={section.body} />
                ) : (
                  <div className="industry-rank-empty">这个板块暂无条目</div>
                )}
              </div>
            </section>
          ))}
        {state.status === "ok" && sections.length === 0 && (!md || md.sections.length === 0) && (
          <section className="industry-card">
            <div className="industry-card-head">
              <div className="industry-head-brand">
                <span className="industry-head-logo">要</span>
                <div>
                  <h2>今日要闻</h2>
                  <p>{md?.subtitle || "日报正文"}</p>
                </div>
              </div>
            </div>
            <div className={b.sectionBody}>
              {md?.intro ? (
                <Markdown text={md.intro} />
              ) : brief?.markdown ? (
                <Markdown text={brief.markdown} />
              ) : (
                <div className="industry-rank-empty">暂无日报内容</div>
              )}
            </div>
          </section>
        )}
        {state.status === "empty" && (
          <section className="industry-card">
            <div className={b.sectionBody}>
              <div className="industry-rank-empty">
                暂无日报数据：后端还没有生成 daily 日报。稍后点击右上角「刷新」再试。
              </div>
            </div>
          </section>
        )}
        {state.status === "error" && (
          <section className="industry-card">
            <div className={b.sectionBody}>
              <div className={b.stateBox}>
                <p>
                  今日要闻暂不可用：{state.message}
                  {daily ? "（今日热词与聚类数据仍可用）" : ""}
                </p>
                <button type="button" className={b.retry} onClick={reload}>
                  重试
                </button>
              </div>
            </div>
          </section>
        )}
        {state.status === "ok" && (
          <div className={b.foot}>
            <p>
              数据窗口：{subtitle || "最近 24 小时"}。卡片结论由同一事件的多篇资讯归并，点击「查看参考」可展开原文列表并逐条打开来源。
            </p>
            {md?.foot && <p>{md.foot.replace(/\s+/g, " ").trim()}</p>}
          </div>
        )}
      </main>
      {hasAside && (
        <aside className={b.aside}>
          <KeywordCard keywords={keywords} date={daily?.date} />
          <HotCard hot={hot} date={daily?.date} />
        </aside>
      )}
    </div>
  );

  return (
    <div className={`production-board ${s.shell}`}>
      <motion.div
        className={`industry-page pd-native-page ${b.page}`}
        initial={{ opacity: 0.55, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
      >
        {state.status === "loading" ? (
          <div className="pd-board-loading">
            <span />
            <span />
          </div>
        ) : (
          <>
            {header}
            {body}
          </>
        )}
      </motion.div>
    </div>
  );
}
