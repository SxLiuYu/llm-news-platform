/** 收藏按钮：可放在任意列表卡片上的小按钮，状态只写本机 localStorage。
 *
 * 点击时阻止默认跳转与冒泡，所以能直接放进整行是 <a> 的卡片里；
 * 传入的 item 是保存时快照（id/title/title_zh/url/source/date/kind）。
 */
import type { MouseEvent } from "react";
import { useReading, type SavedItemInput } from "../lib/reading";
import s from "./BookmarkButton.module.css";

export function BookmarkButton({
  item,
  className,
  showLabel = true,
}: {
  item: SavedItemInput;
  className?: string;
  showLabel?: boolean;
}) {
  const { isSaved, toggleSaved } = useReading();
  const saved = isSaved(item.id);
  const name = item.title_zh || item.title || item.url || item.id;
  const onClick = (event: MouseEvent<HTMLButtonElement>) => {
    event.preventDefault();
    event.stopPropagation();
    toggleSaved(item);
  };
  return (
    <button
      type="button"
      className={[s.bookmark, saved ? s.on : "", className ?? ""].filter(Boolean).join(" ")}
      aria-pressed={saved}
      aria-label={saved ? `取消收藏：${name}` : `收藏：${name}`}
      title={saved ? "已收藏，点击取消" : "收藏到本机浏览器"}
      onClick={onClick}
    >
      <svg
        className={s.icon}
        width="14"
        height="14"
        viewBox="0 0 16 16"
        aria-hidden="true"
        focusable="false"
      >
        <path d="M8 1.6l1.95 3.96 4.37.64-3.16 3.08.75 4.35L8 11.58l-3.91 2.05.75-4.35L1.68 6.2l4.37-.64L8 1.6z" />
      </svg>
      {showLabel && <span>{saved ? "已收藏" : "收藏"}</span>}
    </button>
  );
}
