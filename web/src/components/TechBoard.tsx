/** 技术: the paper stream and the technical articles, side by side. */
import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { BookmarkButton } from "./BookmarkButton";
import "./ProductionBoard.css";
import "./Timeline.css";
import s from "./InsightsBoard.module.css";
import t from "./TechBoard.module.css";

type TechTopic = { id: string; label?: string; label_zh?: string };
type TechEntry = {
  date: string;
  title: string;
  title_zh?: string;
  summary?: string;
  summary_zh?: string;
  gist_zh?: string;
  url: string;
  source: string;
  content_type?: string;
  content_type_label?: string;
  topics?: TechTopic[];
};
type Tech = {
  papers: TechEntry[];
  articles: TechEntry[];
  totals?: { papers: number; articles: number };
  limit?: number;
  generated_at?: string;
};

const EXT = { target: "_blank", rel: "noreferrer" };
const LIMIT_START = 60;
const LIMIT_STEP = 60;
const LIMIT_MAX = 200;

function useTech(limit: number) {
  const [state, setState] = useState<{ data: Tech | null; error: string }>({
    data: null,
    error: "",
  });

  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/insights/tech?limit=${limit}`, { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<Tech>;
      })
      .then((data) => setState({ data, error: "" }))
      .catch(
        (error) =>
          !controller.signal.aborted &&
          setState({ data: null, error: String(error?.message || error) }),
      );
    return () => controller.abort();
  }, [limit]);

  const loading = state.data === null && !state.error;
  const refreshing =
    state.data !== null && typeof state.data.limit === "number" && state.data.limit !== limit;
  return { ...state, loading, refreshing };
}

function List({
  mark,
  title,
  note,
  kind,
  items,
  hasMore,
  loadingMore,
  onMore,
  empty,
}: {
  mark: string;
  title: string;
  note: string;
  kind: "paper" | "article";
  items: TechEntry[];
  hasMore: boolean;
  loadingMore: boolean;
  onMore: () => void;
  empty: string;
}) {
  return (
    <section className="industry-card" data-brand="tech">
      <div className="industry-card-head">
        <div className="industry-head-brand">
          <span className="industry-head-logo">{mark}</span>
          <div>
            <h2>{title}</h2>
            <p>{note}</p>
          </div>
        </div>
      </div>
      <div className="industry-timeline">
        {items.map((item, index) => {
          const summary = item.summary_zh || item.gist_zh || item.summary || "";
          const originalSummary =
            item.summary && item.summary !== summary ? item.summary : undefined;
          return (
            <div
              className="industry-timeline-row"
              key={`${item.date}-${item.url}-${index}`}
            >
              <time className="industry-timeline-date">{item.date}</time>
              <span className="industry-timeline-dot" aria-hidden>
                <i />
              </span>
              <div className="industry-timeline-body">
                <a
                  href={item.url}
                  {...EXT}
                  title={item.title_zh && item.title_zh !== item.title ? item.title : undefined}
                >
                  {item.title_zh || item.title}
                </a>
                {item.title_zh && item.title_zh !== item.title && (
                  <div className="industry-timeline-orig">{item.title}</div>
                )}
                {summary && (
                  <p className={t.summary} title={originalSummary}>
                    {summary}
                  </p>
                )}
                <div className="industry-timeline-meta">
                  {(item.topics ?? []).map((topic) => (
                    <span className="industry-timeline-tag" key={topic.id}>
                      {topic.label_zh || topic.label || topic.id}
                    </span>
                  ))}
                  {item.source && <span>{item.source}</span>}
                  <BookmarkButton
                    item={{
                      id: item.url || `tech:${item.title}`,
                      title: item.title,
                      title_zh: item.title_zh,
                      url: item.url,
                      source: item.source,
                      date: item.date,
                      kind,
                    }}
                  />
                </div>
              </div>
            </div>
          );
        })}
        {!items.length && <div className="industry-rank-empty">{empty}</div>}
      </div>
      {hasMore && (
        <div className={t.moreRow}>
          <button type="button" className={t.moreBtn} onClick={onMore} disabled={loadingMore}>
            {loadingMore ? "加载中…" : "加载更多"}
          </button>
        </div>
      )}
      <div className="industry-card-foot">
        点击标题打开原文；按发布时间倒序，每类最多显示 {LIMIT_MAX} 条。英文标题与摘要为机器翻译，标题下方保留原文，摘要悬停可看原文。
      </div>
    </section>
  );
}

export function TechBoard() {
  const [limit, setLimit] = useState(LIMIT_START);
  const tech = useTech(limit);
  const papers = tech.data?.papers ?? [];
  const articles = tech.data?.articles ?? [];
  const paperTotal = tech.data?.totals?.papers ?? papers.length;
  const articleTotal = tech.data?.totals?.articles ?? articles.length;
  const updated = tech.data?.generated_at ? tech.data.generated_at.slice(0, 10) : "—";
  const loadMore = () => setLimit((current) => Math.min(LIMIT_MAX, current + LIMIT_STEP));

  const noteFor = (total: number, shown: number) => {
    const cap =
      total > shown && shown >= LIMIT_MAX ? `（最多显示 ${LIMIT_MAX} 条）` : "";
    return `共 ${total} 条，已显示 ${shown} 条${cap} · 数据更新 ${updated}`;
  };

  return (
    <div className={`production-board ${s.shell}`}>
      <motion.div
        className="industry-page pd-native-page"
        initial={{ opacity: 0.55, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
      >
        {tech.loading ? (
          <div className="pd-board-loading">
            <span />
            <span />
          </div>
        ) : tech.error ? (
          <div className="pd-empty-detail">技术板块暂不可用：{tech.error}</div>
        ) : (
          <div className="industry-grid is-models">
            <List
              mark="论"
              title="论文"
              note={`arXiv、HF Papers 等 · ${noteFor(paperTotal, papers.length)}`}
              kind="paper"
              items={papers}
              hasMore={paperTotal > papers.length && limit < LIMIT_MAX}
              loadingMore={tech.refreshing}
              onMore={loadMore}
              empty="暂无论文"
            />
            <List
              mark="文"
              title="技术文章"
              note={`标题含技术关键词的报道 · ${noteFor(articleTotal, articles.length)}`}
              kind="article"
              items={articles}
              hasMore={articleTotal > articles.length && limit < LIMIT_MAX}
              loadingMore={tech.refreshing}
              onMore={loadMore}
              empty="暂无技术文章"
            />
          </div>
        )}
      </motion.div>
    </div>
  );
}
