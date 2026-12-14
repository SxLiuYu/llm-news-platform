import { CHANNELS, type Channel } from "../channels";
import { APP_NAV, INSIGHTS_PAGES, NAV, TEXT } from "../content";
import { ChannelIcon } from "./ChannelIcon";
import { Nav } from "./Nav";
import { Queue, type PipelineStats } from "./Queue";
import { Top } from "./Top";
import s from "./Sidebar.module.css";

const REPO_URL = "https://github.com/bruceyan1028/discovery-one";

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
}: {
  demo?: boolean;
  /** the subscribed channels only: the fold lists what the boards will actually show */
  channels?: Channel[];
  /** live snapshot figures for the pipeline card */
  pipeline?: PipelineStats | null;
}) {
  // the app boards are kept out of the scripted demo, and the app has its own menu
  const rows = demo ? NAV.filter((r) => !r.appOnly) : APP_NAV;
  // the demo's two fold lists hang off 频道 and 数据看板; the app's menu has no folds
  const folds = rows.some((r) => r.id === "ch");
  return (
    <div className={s.side} data-part="side">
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
        <a
          className={s.ghStar}
          href={REPO_URL}
          target="_blank"
          rel="noopener noreferrer"
          aria-label="在 GitHub 上给 Discovery One 点一个 Star"
        >
          <svg className={s.ghMark} viewBox="0 0 16 16" fill="currentColor" aria-hidden>
            <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.42 7.42 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z" />
          </svg>
          <span className={s.ghLabel}>在 GitHub 点亮 Star</span>
          <svg className={s.ghStarIcon} viewBox="0 0 20 20" fill="currentColor" aria-hidden>
            <path d="M10 2.6l2.22 4.5 4.97.72-3.6 3.5.85 4.95L10 13.93l-4.44 2.34.85-4.95-3.6-3.5 4.97-.72z" />
          </svg>
        </a>
        <div className={s.bar} data-part="bar" />
      </div>
    </div>
  );
}
