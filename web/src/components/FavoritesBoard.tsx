/** 我的收藏：只读本机浏览器 localStorage 里的收藏列表。
 *
 * 条目是保存时的快照（标题/链接/来源/日期），可打开原文、取消单条或清空；
 * 同页其他收藏按钮与其他标签页的改动会实时同步。不新增后端接口或账号。
 */
import { useState } from "react";
import { motion } from "motion/react";
import { useReading, type SavedItem } from "../lib/reading";
import { readableTitle } from "../lib/title";
import "./ProductionBoard.css";
import "./Timeline.css";
import layout from "./InsightsBoard.module.css";
import s from "./FavoritesBoard.module.css";

const EXT = { target: "_blank", rel: "noreferrer" };

const KIND_LABELS: Record<string, string> = {
  signal: "资讯",
  article: "文章",
  paper: "论文",
  podcast: "播客",
  policy: "政策",
  news: "资讯",
  social: "社交",
  video: "视频",
  product: "产品",
  timeline: "时间线",
  brief: "要闻",
  model: "模型",
  repo: "开源项目",
};

const kindLabel = (kind?: string) => KIND_LABELS[kind || ""] || kind || "资讯";

const safeUrl = (url?: string) => (url && /^https?:\/\//i.test(url) ? url : "");

const savedAtText = (ms: number) => {
  const date = new Date(ms);
  if (Number.isNaN(date.getTime()) || ms <= 0) return "";
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
};

function SavedRow({ item, onRemove }: { item: SavedItem; onRemove: (id: string) => void }) {
  const originalTitle = item.title || "";
  const title =
    readableTitle(originalTitle, item.title_zh) || item.title_zh || originalTitle || item.url || item.id;
  const showOriginal = Boolean(originalTitle && title !== originalTitle);
  const href = safeUrl(item.url);
  const savedAt = savedAtText(item.savedAt);
  return (
    <article className={s.row}>
      <div className={s.rowTop}>
        <span className={s.kindTag} data-kind={item.kind || "signal"}>
          {kindLabel(item.kind)}
        </span>
        {item.source && <span className={s.source}>{item.source}</span>}
        {item.date && <time className={s.date}>{item.date}</time>}
        {savedAt && <span className={s.savedAt}>收藏于 {savedAt}</span>}
      </div>
      {href ? (
        <a className={s.rowTitle} href={href} {...EXT}>
          {title}
        </a>
      ) : (
        <span className={s.rowTitle}>{title}</span>
      )}
      {showOriginal && (
        <div className={s.origTitle} title="原文标题">
          {originalTitle}
        </div>
      )}
      <div className={s.rowMeta}>
        {href && (
          <a className={s.extLink} href={href} {...EXT}>
            打开原文 ↗
          </a>
        )}
        <button
          type="button"
          className={s.rowAction}
          onClick={() => onRemove(item.id)}
          aria-label={`取消收藏：${title}`}
        >
          取消收藏
        </button>
      </div>
    </article>
  );
}

export function FavoritesBoard() {
  const { saved, removeSaved, clearSaved } = useReading();
  const [confirmingClear, setConfirmingClear] = useState(false);
  const count = saved.length;

  return (
    <div className={`production-board ${layout.shell}`}>
      <motion.div
        className="industry-page pd-native-page"
        initial={{ opacity: 0.55, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
      >
        <section className={`industry-card ${s.card}`} data-brand="favorites">
          <div className="industry-card-head">
            <div className="industry-head-brand">
              <span className="industry-head-logo">藏</span>
              <div>
                <h2>我的收藏</h2>
                <p>
                  {count
                    ? `共 ${count} 条 · 收藏保存在本机浏览器`
                    : "收藏保存在本机浏览器，不上传服务器"}
                </p>
              </div>
            </div>
            {count > 0 && (
              <div className={s.headActions}>
                {confirmingClear ? (
                  <>
                    <span className={s.confirmText}>确定清空全部收藏？</span>
                    <button
                      type="button"
                      className={s.dangerBtn}
                      onClick={() => {
                        clearSaved();
                        setConfirmingClear(false);
                      }}
                    >
                      确认清空
                    </button>
                    <button
                      type="button"
                      className={s.plainBtn}
                      onClick={() => setConfirmingClear(false)}
                    >
                      取消
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className={s.plainBtn}
                    onClick={() => setConfirmingClear(true)}
                  >
                    清空
                  </button>
                )}
              </div>
            )}
          </div>

          <div className={s.body}>
            {count ? (
              <div className={s.list}>
                {saved.map((item) => (
                  <SavedRow key={item.id} item={item} onRemove={removeSaved} />
                ))}
              </div>
            ) : (
              <div className={s.state}>
                <div className={s.stateTitle}>还没有收藏</div>
                <p>
                  在搜索、今日要闻、技术、时间线或产品等列表里点击「收藏」，条目就会出现在这里。
                  收藏保存在本机浏览器，刷新或重新打开页面后仍在。
                </p>
                <p className={s.stateNote}>没有账号、不上传服务器，也不跨设备同步。</p>
              </div>
            )}
          </div>

          <div className="industry-card-foot">
            收藏保存在本机浏览器（localStorage），不新增账号、不上传服务器；清除浏览器数据或换设备后不会保留。
          </div>
        </section>
      </motion.div>
    </div>
  );
}
