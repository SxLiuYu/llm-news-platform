import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { CATS, type CatId } from "../articles";
import { matchSource, matchText, sourceInitial, type SourceGroup } from "../sources";
import { SourceLogo } from "./SourceLogo";
import s from "./SourceFlow.module.css";

type Anchor = { x: number; y: number };
type Geo = { w: number; h: number; chips: Anchor[]; sinks: Anchor[] };

type Props = {
  groups: SourceGroup[];
  today: number;
  subs: number;
  /** the names of the subscribed channels, shown on the 频道 card */
  channelLabels: string[];
  /** a live search from the section head: matching platforms glow, and the drawer opens on the first match */
  query: string;
  onToggle: (cat: CatId, id: string) => void;
  onToggleGroup: (cat: CatId) => void;
};

/** a bundle is eight thin strands, so a lane reads as a fibre cable rather than a single line */
const STRANDS = [-7, -5, -3, -1, 1, 3, 5, 7];

/** 平台信号源 as a map: the platforms on the left, strands flowing into the two summary cards on the right */
export function SourceFlow({ groups, today, subs, channelLabels, query, onToggle, onToggleGroup }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const chipEls = useRef<(HTMLButtonElement | null)[]>([]);
  const sinkEls = useRef<(HTMLElement | null)[]>([]);
  const listRef = useRef<HTMLDivElement>(null);
  const [geo, setGeo] = useState<Geo | null>(null);
  // 订阅 opens with 网页's feeds already out; the drawer stays mounted and slides its column open and shut
  const [sideCat, setSideCat] = useState<CatId>("article");
  const [open, setOpen] = useState(true);
  const [hot, setHot] = useState<CatId | null>(null);
  const reduced = useMemo(() => matchMedia("(prefers-reduced-motion: reduce)").matches, []);

  // the wires are drawn between measured nodes: re-measure when the board, a card or the drawer changes size
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => {
      const b = el.getBoundingClientRect();
      if (!b.width) return;
      const chips = chipEls.current.map((e) => {
        if (!e) return { x: 0, y: 0 };
        const r = e.getBoundingClientRect();
        return { x: r.right - b.left, y: r.top - b.top + r.height / 2 };
      });
      // the platform column's height bounds the drawer, so a long list scrolls inside the map instead of growing it
      const tops = chipEls.current.filter((e): e is HTMLButtonElement => !!e).map((e) => e.getBoundingClientRect());
      if (tops.length) {
        const mapH = Math.max(...tops.map((r) => r.bottom)) - Math.min(...tops.map((r) => r.top));
        el.style.setProperty("--map-h", `${Math.round(mapH)}px`);
      }
      const sinks = sinkEls.current.map((e) => {
        if (!e) return { x: 0, y: 0 };
        const r = e.getBoundingClientRect();
        return { x: r.left - b.left, y: r.top - b.top + r.height / 2 };
      });
      setGeo({ w: b.width, h: b.height, chips, sinks });
    };
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    [...chipEls.current, ...sinkEls.current].forEach((e) => e && ro.observe(e));
    return () => ro.disconnect();
  }, [groups, open, sideCat]);

  const lanes =
    geo &&
    groups.map((g, i) => {
      const on = g.items.filter((x) => x.on).length;
      const ratio = g.items.length ? on / g.items.length : 0;
      const a = geo.chips[i];
      const paths = geo.sinks.map((k) => {
        const dx = Math.max(30, (k.x - a.x) * 0.52);
        const d = (o: number) =>
          `M${a.x.toFixed(1)},${(a.y + o).toFixed(1)} C${(a.x + dx).toFixed(1)},${(a.y + o).toFixed(1)} ` +
          `${(k.x - dx).toFixed(1)},${(k.y + o).toFixed(1)} ${k.x.toFixed(1)},${(k.y + o).toFixed(1)}`;
        return { center: d(0), strands: STRANDS.map(d) };
      });
      return { g, i, on, ratio, paths };
    });

  const q = query.trim().toLowerCase();
  // a platform answers on its own name too (so "X" finds X, never arXiv)
  const groupMatch = (g: SourceGroup) => {
    if (!q) return false;
    const label = CATS.find((c) => c.id === g.cat)?.label ?? "";
    return matchText(label, q) || g.items.some((x) => matchSource(x, q));
  };
  const hasHit = groupMatch;
  // a live search opens the first platform with a match (or keeps the open one when that matches too); derived on
  // the fly so typing never fights the stored drawer state
  const matchedCat = q ? groups.find(groupMatch)?.cat : undefined;
  const nearMatch = !!q && groups.some((g) => g.cat === sideCat && groupMatch(g));
  const effCat = q && matchedCat ? (nearMatch ? sideCat : matchedCat) : sideCat;
  const effOpen = q && matchedCat ? true : open;

  const sel = groups.find((g) => g.cat === effCat) ?? null;
  const selCat = sel ? CATS.find((c) => c.id === sel.cat) : undefined;
  const selOn = sel ? sel.items.filter((x) => x.on).length : 0;
  const selIdx = groups.findIndex((g) => g.cat === effCat);
  const connected = groups.reduce((n, g) => n + g.items.filter((x) => x.on).length, 0);
  const activePlatforms = groups.filter((g) => g.items.some((x) => x.on)).length;

  // the drawer scrolls its list so the first match sits in the middle
  useLayoutEffect(() => {
    if (!q || !effOpen) return;
    const list = listRef.current;
    if (!list) return;
    const hit = list.querySelector<HTMLElement>('[data-hit="true"]');
    if (!hit) return;
    const lr = list.getBoundingClientRect();
    const hr = hit.getBoundingClientRect();
    list.scrollTop += hr.top - lr.top - (list.clientHeight - hr.height) / 2;
  }, [q, effCat, effOpen]);
  const toggleChip = (id: CatId) => {
    if (open && sideCat === id) setOpen(false);
    else {
      setSideCat(id);
      setOpen(true);
    }
  };

  return (
    <div className={s.flow} ref={box} data-open={effOpen ? "true" : "false"}>
      <svg
        className={s.wires}
        width={geo?.w ?? 0}
        height={geo?.h ?? 0}
        viewBox={`0 0 ${geo?.w ?? 1} ${geo?.h ?? 1}`}
        aria-hidden
      >
        {lanes &&
          lanes.map(({ g, i, on, ratio, paths }) => (
            <g
              key={g.cat}
              className={s.bundle}
              data-hot={hot === g.cat || undefined}
              style={{ opacity: hot && hot !== g.cat ? 0.14 : 1 }}
            >
              {paths.map((p, t) => (
                <g key={t}>
                  {p.strands.map((d, j) => (
                    <path
                      key={j}
                      d={d}
                      className={s.wire}
                      style={{ strokeOpacity: 0.10 + ratio * 0.55 }}
                      strokeDasharray={on ? undefined : "1.5 5"}
                    />
                  ))}
                  {!reduced && on > 0 && (
                    <circle r={1.7} className={s.dot}>
                      <animateMotion
                        dur={`${(3.4 + i * 0.13).toFixed(2)}s`}
                        begin={`${(i * 0.21 + t * 0.9).toFixed(2)}s`}
                        repeatCount="indefinite"
                        path={p.center}
                      />
                    </circle>
                  )}
                </g>
              ))}
            </g>
          ))}
      </svg>

      {/* the platform's feeds: a vertical nav on the left, opened and shut by a column that eases its width */}
      {sel && selCat && (
        <aside
          className={s.side}
          role="region"
          aria-label={`${selCat.label} 的信号源`}
          aria-hidden={!open}
          inert={!open || undefined}
        >
          <div className={s.dSwap} key={sideCat}>
            <header className={s.dHead}>
              <div className={s.headTop}>
                <SourceLogo id={sel.cat} size={20} />
                <h3>{selCat.label}</h3>
                <button type="button" className={s.close} aria-label="收起" onClick={() => setOpen(false)}>
                  <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" width="12" height="12">
                    <path d="M2.5 2.5l7 7M9.5 2.5l-7 7" />
                  </svg>
                </button>
              </div>
              <div className={s.headMeta}>
                <span className={s.dCount}>
                  {selOn}
                  <i>/{sel.items.length}</i> 已接入
                </span>
                <button type="button" className={s.pAll} onClick={() => onToggleGroup(sel.cat)}>
                  {sel.items.every((x) => x.on) ? "全部关闭" : "全部接入"}
                </button>
              </div>
            </header>
            <div className={s.dList} ref={listRef}>
              {sel.items.map((src, i) => (
                <div
                  key={src.id}
                  data-hit={q && matchSource(src, q) ? "true" : undefined}
                  className={[s.sRow, !src.on && s.srcOff, q && matchSource(src, q) && s.sHit]
                    .filter(Boolean)
                    .join(" ")}
                  style={{ animationDelay: `${i * 30}ms` }}
                >
                  <a
                    className={s.sLink}
                    href={src.website || undefined}
                    target="_blank"
                    rel="noreferrer noopener"
                    aria-label={src.website ? `打开 ${src.name} 的网站` : undefined}
                    title={src.website ? `打开 ${src.name} 的网站` : undefined}
                    onClick={(e) => {
                      if (!src.website) e.preventDefault();
                    }}
                  >
                    <span
                      className={src.logo ? `${s.sMark} ${s.sMarkImg}` : s.sMark}
                      style={src.logo ? undefined : { background: selCat.color }}
                    >
                      {src.logo ? <img src={src.logo} alt="" /> : sourceInitial(src)}
                    </span>
                    <span className={s.sBody}>
                      <span className={s.sName} title={src.name}>
                        {src.name}
                        {src.on && <i className={s.live} />}
                      </span>
                      <span className={s.sMeta} title={`${src.count} 条 · ${src.fresh}`}>
                        <b>{src.count}</b> 条 · {src.fresh}
                      </span>
                    </span>
                  </a>
                  <button
                    type="button"
                    className={src.on ? `${s.act} ${s.actOff}` : `${s.act} ${s.actAdd}`}
                    aria-pressed={src.on}
                    aria-label={`${src.on ? "断开" : "接入"} ${src.name}`}
                    onClick={() => onToggle(sel.cat, src.id)}
                  >
                    {src.on ? "断开" : "接入"}
                  </button>
                </div>
              ))}
            </div>
          </div>
        </aside>
      )}

      <div className={s.chips}>
        <span className={s.sel} style={{ transform: `translateY(${selIdx * 49}px)` }} aria-hidden />
        {groups.map((g, i) => {
          const cat = CATS.find((c) => c.id === g.cat);
          if (!cat) return null;
          const on = g.items.filter((x) => x.on).length;
          const isOpen = effOpen && effCat === g.cat;
          return (
            <button
              key={g.cat}
              type="button"
              ref={(el) => {
                chipEls.current[i] = el;
              }}
              className={[s.chip, isOpen && s.chipOn, on === 0 && s.chipOff, hasHit(g) && s.chipHit]
                .filter(Boolean)
                .join(" ")}
              aria-expanded={isOpen}
              title={cat.label}
              onClick={() => toggleChip(g.cat)}
              onPointerEnter={() => setHot(g.cat)}
              onPointerLeave={() => setHot(null)}
              onFocus={() => setHot(g.cat)}
              onBlur={() => setHot(null)}
            >
              <SourceLogo id={g.cat} size={24} />
              <span className={s.chipName}>{cat.label}</span>
              <span className={s.chipCount}>
                <b>{on}</b> 接入
              </span>
            </button>
          );
        })}
      </div>

      <div className={s.sinks}>
        <div
          className={s.sink}
          ref={(el) => {
            sinkEls.current[0] = el;
          }}
        >
          <span className={s.sinkTop}>
            <span className={s.sinkKicker}>汇总 · 近 7 天条目</span>
            <span className={s.sinkValue}>
              {today}
              <i>条</i>
            </span>
          </span>
          <span className={s.sinkRows}>
            <span>
              <i>已接入来源</i>
              <b>{connected}</b>
            </span>
            <span>
              <i>启用平台</i>
              <b>{activePlatforms}</b>
            </span>
            <span>
              <i>已订阅频道</i>
              <b>{subs}</b>
            </span>
          </span>
          <span className={s.sinkNote}>按已接入信源统计</span>
        </div>
        <div
          className={s.sink}
          ref={(el) => {
            sinkEls.current[1] = el;
          }}
        >
          <span className={s.sinkTop}>
            <span className={s.sinkKicker}>汇总 · 频道</span>
            <span className={s.sinkValue}>
              {subs}
              <i>个</i>
            </span>
          </span>
          <span className={s.sinkChips}>
            {channelLabels.slice(0, 3).map((l) => (
              <em key={l}>{l}</em>
            ))}
            {channelLabels.length > 3 && <em>+{channelLabels.length - 3}</em>}
            {channelLabels.length === 0 && <em>暂无订阅</em>}
          </span>
          <span className={s.sinkNote}>已订阅的频道设为启用</span>
        </div>
      </div>
    </div>
  );
}
