/** 技术: the paper stream and the technical articles, side by side. */
import { useEffect, useState } from "react";
import { motion } from "motion/react";
import "./ProductionBoard.css";
import "./Timeline.css";
import s from "./InsightsBoard.module.css";

type TechEntry = { date: string; title: string; title_zh?: string; url: string; source: string };
type Tech = { papers: TechEntry[]; articles: TechEntry[]; generated_at?: string };

const EXT = { target: "_blank", rel: "noreferrer" };

function useTech() {
  const [state, setState] = useState<{
    data: Tech | null;
    loading: boolean;
    error: string;
  }>({ data: null, loading: true, error: "" });
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/insights/tech", { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<Tech>;
      })
      .then((data) => setState({ data, loading: false, error: "" }))
      .catch(
        (error) =>
          !controller.signal.aborted &&
          setState({ data: null, loading: false, error: String(error?.message || error) }),
      );
    return () => controller.abort();
  }, []);
  return state;
}

function List({
  mark,
  title,
  note,
  items,
  empty,
}: {
  mark: string;
  title: string;
  note: string;
  items: TechEntry[];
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
        {items.slice(0, 40).map((item, index) => (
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
              <div className="industry-timeline-meta">
                {item.source && <span>{item.source}</span>}
              </div>
            </div>
          </div>
        ))}
        {!items.length && <div className="industry-rank-empty">{empty}</div>}
      </div>
      <div className="industry-card-foot">
        点击标题打开原文；按发布时间倒序，最多显示 40 条。英文标题为机器翻译，下方保留原文。
      </div>
    </section>
  );
}

export function TechBoard() {
  const tech = useTech();
  const papers = tech.data?.papers ?? [];
  const articles = tech.data?.articles ?? [];
  const updated = tech.data?.generated_at ? tech.data.generated_at.slice(0, 10) : "—";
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
              note={`arXiv、HF Papers 等 · 共 ${papers.length} 条，显示前 ${Math.min(papers.length, 40)} 条 · 数据更新 ${updated}`}
              items={papers}
              empty="暂无论文"
            />
            <List
              mark="文"
              title="技术文章"
              note={`标题含技术关键词的报道 · 共 ${articles.length} 条，显示前 ${Math.min(articles.length, 40)} 条 · 数据更新 ${updated}`}
              items={articles}
              empty="暂无技术文章"
            />
          </div>
        )}
      </motion.div>
    </div>
  );
}
