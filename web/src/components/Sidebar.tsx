import { CHANNELS, type Channel } from "../channels";
import { APP_NAV, INSIGHTS_PAGES, NAV, TEXT } from "../content";
import { ChannelIcon } from "./ChannelIcon";
import { Nav } from "./Nav";
import { Queue, type PipelineStats } from "./Queue";
import { Top } from "./Top";
import s from "./Sidebar.module.css";

/** A strip of 30 film perforations */
function Perforations() {
  return (
    <div>
      <div className={s.perf} data-part="perf">
        {Array.from({ length: 30 }, (_, i) => (
          <i key={i} style={{ left: i * 10 + "px" }} />
        ))}
      </div>
    </div>
  );
}

/** The glass sidebar (its width and x set by the frame) and everything in it, in paint order */
export function Sidebar({
  demo = false,
  channels = CHANNELS,
  pipeline,
  drawerOpen = false,
}: {
  demo?: boolean;
  /** the subscribed channels only: the fold lists what the boards will actually show */
  channels?: Channel[];
  /** live snapshot figures for the pipeline card */
  pipeline?: PipelineStats | null;
  /** narrow screens: whether the sidebar drawer is slid into view */
  drawerOpen?: boolean;
}) {
  // the app boards are kept out of the scripted demo, and the app has its own menu
  const rows = demo ? NAV.filter((r) => !r.appOnly) : APP_NAV;
  // the demo's two fold lists hang off 频道 and 数据看板; the app's menu has no folds
  const folds = rows.some((r) => r.id === "ch");
  return (
    <div className={s.side} data-part="side" data-drawer={drawerOpen ? "open" : "closed"}>
      <div className={s.clip}>
        <div className={s.rim} />
        <Top />
        <Perforations />
        <Perforations />
        {/* the menu head's words are gone; the node stays so the layout engine keeps its anchors */}
        <div className={s.head} data-part="menuHead" aria-hidden />
        <div className={s.head} data-part="queueHead">
          {TEXT.queue}
          <b>{TEXT.queueCount}</b>
          <span className={s.note} data-part="queueNote">
            {TEXT.queueNote}
          </span>
        </div>
        <Nav
          rows={rows}
          afterRow={
            folds
              ? (id) =>
                  id === "insights" ? (
                    <>
                      {/* 数据看板's four sub-pages sit right under its row */}
                      <div className={s.insTree} data-part="instree" />
                      {INSIGHTS_PAGES.map((p) => (
                        <div
                          className={s.insRow}
                          data-part="ins-sub"
                          data-key={p.key}
                          data-label={p.label}
                          key={p.key}
                        >
                          <div className={s.insLabel}>{p.label}</div>
                        </div>
                      ))}
                    </>
                  ) : null
              : undefined
          }
        />
        {/* 频道's themes: the branch line and the rows (the engine places and fades them) */}
        {folds && (
          <>
            <div className={s.subTree} data-part="chtree" />
            {channels.map((c) => (
              <div className={s.subRow} data-part="chsub" data-id={c.id} data-label={c.label} key={c.id}>
                <ChannelIcon id={c.id} className={s.subIcon} />
                <div className={s.subLabel}>{c.label}</div>
                <div className={s.subCount}>{c.items.length}</div>
              </div>
            ))}
          </>
        )}
        <Queue stats={pipeline} />
        <div className={s.ghStar} title="大模型资讯平台 · 自托管部署">
          <img className={s.ghMark} src="logo.png" alt="" />
          <span className={s.ghLabel}>大模型资讯平台</span>
        </div>
        <div className={s.bar} data-part="bar" />
      </div>
    </div>
  );
}
