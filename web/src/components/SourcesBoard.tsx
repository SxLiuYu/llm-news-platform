import { useState } from "react";
import { CATS, type CatId } from "../articles";
import { matchSource, matchText, type ChannelIntro, type SourceGroup } from "../sources";
import { ChannelIcon } from "./ChannelIcon";
import { SourceFlow } from "./SourceFlow";
import s from "./SourcesBoard.module.css";

/** 1 240 → 1.2k */
const fmt = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

type Props = {
  groups: SourceGroup[];
  intros: ChannelIntro[];
  onToggle: (cat: CatId, id: string) => void;
  onToggleGroup: (cat: CatId) => void;
  onSubscribe: (id: string) => void;
};

/** 订阅: the channels you can follow at the top, then each platform's feeds. The app owns what is on. */
export function SourcesBoard({ groups, intros, onToggle, onToggleGroup, onSubscribe }: Props) {
  const [query, setQuery] = useState("");
  const all = groups.flatMap((g) => g.items);
  const connected = all.filter((x) => x.on).length;
  const today = all.reduce((n, x) => n + (x.on ? x.count : 0), 0);
  const subs = intros.filter((c) => c.on).length;
  const q = query.trim().toLowerCase();
  const channelLabels = intros.filter((c) => c.on).map((c) => c.label);
  const hitCount = q
    ? groups.reduce((n, g) => {
        const sources = g.items.filter((x) => matchSource(x, q)).length;
        const label = CATS.find((c) => c.id === g.cat);
        const byLabel = label && matchText(label.label, q) ? 1 : 0;
        return n + Math.max(sources, byLabel);
      }, 0)
    : 0;

  return (
    <div className={s.board}>
      <header className={s.head}>
        <div className={s.headLeft}>
          <div className={s.headTitle}>订阅</div>
          <div className={s.dateRow}>
            <h1 className={s.h1}>订阅</h1>
            <span className={s.headNote}>接入哪些平台与频道，决定采集范围与每日要闻的分栏</span>
          </div>
        </div>
        <div className={s.stats}>
          <div className={s.stat}>
            <b>{connected}</b>
            <span>/ {all.length} 已接入</span>
          </div>
          <div className={s.statDiv} />
          <div className={s.stat}>
            <b>{today}</b>
            <span>近 7 天条目</span>
          </div>
          <div className={s.statDiv} />
          <div className={s.stat}>
            <b>{subs}</b>
            <span>频道订阅</span>
          </div>
        </div>
      </header>

      <div className={s.scroll}>
        <section className={s.section}>
          <div className={s.blockHead}>
            <i />
            频道
            <span className={s.hint}>订阅后频道设为启用，每日要闻按已订阅频道分栏</span>
          </div>
          <div className={s.chRow}>
            {intros.map((c) => (
              <article key={c.id} className={c.on ? `${s.chCard} ${s.chOn}` : s.chCard}>
                <div className={s.chTop}>
                  <ChannelIcon id={c.id} className={s.chIcon} style={{ color: c.tone }} />
                  <h3>{c.label}</h3>
                  <span className={s.chStats}>
                    <b>{c.weekly}</b> 条/周
                    {c.subs > 0 && (
                      <>
                        <i>·</i>
                        <b>{fmt(c.subs)}</b> 人订阅
                      </>
                    )}
                  </span>
                </div>
                <p className={s.chBlurb}>{c.blurb}</p>
                <button
                  type="button"
                  className={c.on ? `${s.subBtn} ${s.subOn}` : s.subBtn}
                  aria-pressed={c.on}
                  onClick={() => onSubscribe(c.id)}
                >
                  {c.on ? "已订阅" : "订阅频道"}
                </button>
              </article>
            ))}
          </div>
        </section>

        <section className={s.section}>
          <div className={s.blockHead}>
            <i />
            平台信号源
            <div className={s.search}>
              <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" width="13" height="13" aria-hidden>
                <circle cx="7" cy="7" r="4.5" />
                <path d="M10.4 10.4 14 14" />
              </svg>
              <input
                type="search"
                value={query}
                placeholder="搜索平台或信号源"
                aria-label="搜索信号源"
                onChange={(e) => setQuery(e.target.value)}
              />
              {query && (
                <button type="button" className={s.clear} aria-label="清空搜索" onClick={() => setQuery("")}>
                  <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" width="10" height="10" aria-hidden>
                    <path d="M2.5 2.5l7 7M9.5 2.5l-7 7" />
                  </svg>
                </button>
              )}
            </div>
            <span className={s.hint}>
              {q ? `命中 ${hitCount} 个信号源` : `近 7 天抓取 ${today} 条 · 点开平台接入具体来源`}
            </span>
          </div>
          <SourceFlow
            groups={groups}
            today={today}
            subs={subs}
            channelLabels={channelLabels}
            query={query}
            onToggle={onToggle}
            onToggleGroup={onToggleGroup}
          />
        </section>
      </div>
    </div>
  );
}
