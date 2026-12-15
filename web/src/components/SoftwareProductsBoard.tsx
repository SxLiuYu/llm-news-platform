/** 产品: new AI software from three public lists, shown side by side.
 *
 * The three lists are different kinds of thing (launches, open-source
 * projects, hosted apps), so each gets its own column and its own ordering.
 * They are never merged into one ranking. */
import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { BookmarkButton } from "./BookmarkButton";
import "./ProductionBoard.css";
import "./Timeline.css";
import s from "./InsightsBoard.module.css";

type LiveProduct = {
  id: string;
  group: string;
  name: string;
  url: string;
  summary: string;
  summary_zh?: string;
  company?: string;
  category?: string;
  tags?: string[];
  publishedAt?: string;
  status?: string;
  stars?: number;
  likes?: number;
  language?: string;
  sources?: { name?: string; url?: string; typeLabel?: string; note?: string }[];
};
type Products = {
  generatedAt?: string;
  updatedAt?: string;
  products?: LiveProduct[];
  groups?: { key: string; label: string; provider: string; updatedAt?: string; error?: string; count?: number }[];
  error?: string;
  methodology?: { ordering?: string; discoveryRule?: string };
};

const EXT = { target: "_blank", rel: "noreferrer" };
const GROUPS = [
  { key: "launches", label: "最新发布", source: "Product Hunt", note: "按发布时间" },
  { key: "projects", label: "热门项目", source: "GitHub", note: "按星标数" },
  { key: "spaces", label: "在线试用", source: "Hugging Face", note: "按点赞数" },
] as const;

function useProducts() {
  const [state, setState] = useState<{ data: Products | null; loading: boolean; error: string }>({
    data: null,
    loading: true,
    error: "",
  });
  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/products", { signal: controller.signal })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<Products>;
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

const countText = (value?: number) =>
  value == null ? "" : value >= 1000 ? `${(value / 1000).toFixed(1)}k` : String(value);

const dateText = (iso?: string) => {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

const timeText = (iso?: string) => {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(11, 16);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
};

function GroupColumn({
  group,
  items,
  error,
  updatedAt,
}: {
  group: (typeof GROUPS)[number];
  items: LiveProduct[];
  error?: string;
  updatedAt?: string;
}) {
  return (
    <section className="industry-card" data-brand={`product-${group.key}`}>
      <div className="industry-card-head">
        <div className="industry-head-brand">
          <span className="industry-head-logo">{group.label.slice(0, 1)}</span>
          <div>
            <h2>{group.label}</h2>
            <p>
              {group.source} · {items.length} 个 · {group.note}
              {updatedAt ? ` · 更新于 ${timeText(updatedAt)}` : ""}
            </p>
          </div>
        </div>
      </div>
      <div className="product-live-list">
        {items.map((item) => (
          <div className="product-live-row" key={item.id}>
            <a className="product-live-link" href={item.url} {...EXT}>
              <div className="product-live-title">
                <strong>{item.name}</strong>
                {group.key === "projects" && item.stars != null && <span>★ {countText(item.stars)}</span>}
                {group.key === "spaces" && item.likes != null && <span>♥ {countText(item.likes)}</span>}
              </div>
              <p
                className="product-live-summary"
                title={
                  item.summary_zh && item.summary_zh !== item.summary
                    ? item.summary
                    : undefined
                }
              >
                {item.summary_zh || item.summary || "（没有简介）"}
              </p>
            </a>
            <div className="product-live-meta">
              {item.company && <span>{item.company}</span>}
              {item.publishedAt && <span>{item.publishedAt}</span>}
              {item.language && <span>{item.language}</span>}
              {(item.tags ?? []).slice(0, 3).map((tag) => (
                <span key={tag}>{tag}</span>
              ))}
              <BookmarkButton
                item={{
                  id: item.url || `product:${item.id}`,
                  title: item.name,
                  title_zh: item.name,
                  url: item.url,
                  source: group.source,
                  date: item.publishedAt,
                  kind: "product",
                }}
              />
            </div>
          </div>
        ))}
        {!items.length && (
          <div className="industry-rank-empty">
            {error ? `这一栏暂时取不到数据：${error}` : "这一栏暂时没有内容"}
          </div>
        )}
      </div>
    </section>
  );
}

export function SoftwareProductsBoard() {
  const { data, loading, error } = useProducts();
  const products = data?.products ?? [];
  const updated = dateText(data?.generatedAt);
  return (
    <div className={`production-board ${s.shell}`}>
      <motion.div
        className="industry-page pd-native-page"
        initial={{ opacity: 0.55, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
      >
        {loading ? (
          <div className="pd-board-loading">
            <span />
            <span />
          </div>
        ) : error ? (
          <div className="pd-empty-detail">产品板块暂不可用：{error}</div>
        ) : (
          <>
            <div className="industry-livebench-meta product-live-intro">
              <span>
                共 {products.length} 个 · 数据日期 {updated || "—"} · 每 4 小时随采集任务刷新
              </span>
              <span>三栏来源不同，各自排序，互不比较。</span>
              {data?.error ? <span className="is-error">{data.error}</span> : null}
            </div>
            <div className="product-live-grid">
              {GROUPS.map((group) => (
                <GroupColumn
                  key={group.key}
                  group={group}
                  items={products.filter((item) => item.group === group.key)}
                  error={data?.groups?.find((item) => item.key === group.key)?.error}
                  updatedAt={data?.groups?.find((item) => item.key === group.key)?.updatedAt}
                />
              ))}
            </div>
            <div className="product-live-foot">
              来自公开来源的自动采集，没有经过人工筛选：Product Hunt 的 AI
              分类、GitHub 上最近一周新建并带 ai 主题的仓库、Hugging Face 最近创建的热门在线应用。产品名称保留原文，简介为机器翻译，原文在悬停提示里。
            </div>
          </>
        )}
      </motion.div>
    </div>
  );
}
