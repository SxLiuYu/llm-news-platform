import { Suspense, lazy, useEffect, useRef, useState } from "react";
import { createInteractive } from "../lib/interactive";
import { apiPost } from "../lib/api";
import { loadSnapshotMeta, toGroups, toIntros, type SnapshotMeta } from "../data/snapshot";
import { CHANNEL_INTROS, SOURCE_GROUPS } from "../sources";
import { APP_NAV } from "../content";
import { Backdrop } from "./Backdrop";
import { Sidebar } from "./Sidebar";
import { Tip } from "./Tip";
import s from "./DiscoveryOneApp.module.css";

// the boards load on demand so their code stays off the critical path
const InsightsBoard = lazy(() => import("./InsightsBoard").then((m) => ({ default: m.InsightsBoard })));
const TechBoard = lazy(() => import("./TechBoard").then((m) => ({ default: m.TechBoard })));
const ArenaBoard = lazy(() => import("./ArenaBoard").then((m) => ({ default: m.ArenaBoard })));
const PushBoard = lazy(() => import("./PushBoard").then((m) => ({ default: m.PushBoard })));
const SettingsBoard = lazy(() => import("./SettingsBoard").then((m) => ({ default: m.SettingsBoard })));
const SoftwareProductsBoard = lazy(() =>
  import("./SoftwareProductsBoard").then((m) => ({ default: m.SoftwareProductsBoard })),
);
const SourcesBoard = lazy(() => import("./SourcesBoard").then((m) => ({ default: m.SourcesBoard })));
const DailyBriefBoard = lazy(() =>
  import("./DailyBriefBoard").then((m) => ({ default: m.DailyBriefBoard })),
);
const SearchBoard = lazy(() => import("./SearchBoard").then((m) => ({ default: m.SearchBoard })));
const FavoritesBoard = lazy(() =>
  import("./FavoritesBoard").then((m) => ({ default: m.FavoritesBoard })),
);

/**
 * The app: the sidebar on the left, one board on the right. The menu is flat:
 * 今日 / 模型 / 榜单 / 时间线 / 技术 / 产品 / 训练场 / 搜索, then the tools
 * 订阅 / 推送 & 接口 / 设置.
 */
export function DiscoveryOneApp() {
  const root = useRef<HTMLDivElement>(null);
  const [board, setBoard] = useState("daily");
  // narrow screens (<= 900px) turn the sidebar into a drawer behind a top bar
  const [drawerOpen, setDrawerOpen] = useState(false);
  // what the 订阅 board switches on lives here
  const [groups, setGroups] = useState(SOURCE_GROUPS);
  const [intros, setIntros] = useState(CHANNEL_INTROS);

  // the snapshot without its stories: sources, channels, delivery, counts
  const [data, setData] = useState<SnapshotMeta | null>(null);
  // dev serves the collection database over /api/pipeline/live; when present
  // the sidebar's pipeline card follows a running job without a rebuild
  const [live, setLive] = useState<{
    signals: number;
    signals_today: number;
    sources: number;
    last_write: string | null;
    running: boolean;
  } | null>(null);

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const res = await fetch("/api/pipeline/live", { cache: "no-store" });
        if (!res.ok) return;
        const payload = await res.json();
        if (alive && payload && payload.live) setLive(payload);
      } catch {
        // static deployments have no API: keep the snapshot figures
      }
    };
    void tick();
    const timer = setInterval(tick, 15000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    let alive = true;
    void loadSnapshotMeta().then((snap) => {
      if (!alive || !snap) return;
      setData(snap);
      setGroups(toGroups(snap));
      setIntros(toIntros(snap));
    });
    return () => {
      alive = false;
    };
  }, []);

  const toggleSource = (cat: string, id: string) => {
    const item = groups.flatMap((g) => g.items).find((x) => x.id === id);
    const next = !item?.on;
    setGroups((gs) =>
      gs.map((g) =>
        g.cat === cat ? { ...g, items: g.items.map((x) => (x.id === id ? { ...x, on: next } : x)) } : g,
      ),
    );
    // when the page is served with the API, the switch is persisted server-side;
    // a static build has no /api and keeps the local state
    void apiPost(`/api/sources/${encodeURIComponent(id)}/toggle`, { enabled: next }).catch(() => {});
  };
  const toggleGroup = (cat: string) => {
    const group = groups.find((g) => g.cat === cat);
    const on = !group?.items.every((x) => x.on);
    setGroups((gs) =>
      gs.map((g) =>
        g.cat === cat ? { ...g, items: g.items.map((x) => ({ ...x, on })) } : g,
      ),
    );
    void apiPost("/api/sources/bulk", { enabled: on, platform: cat }).catch(() => {});
  };
  const subscribe = (id: string) => {
    const intro = intros.find((c) => c.id === id);
    const next = !intro?.on;
    setIntros((cs) => cs.map((c) => (c.id === id ? { ...c, on: next } : c)));
    void apiPost(`/api/channels/${encodeURIComponent(id)}/subscribe`, { enabled: next }).catch(() => {});
  };

  useEffect(() => {
    if (!root.current) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const e = createInteractive(root.current, { reduced });
    return () => e.dispose();
  }, []);

  // the sidebar's rows pick the board
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ id: string }>).detail;
      if (d?.id) {
        setBoard(d.id);
        setDrawerOpen(false);
      }
    };
    const onDrawer = (e: Event) => {
      const d = (e as CustomEvent<{ open?: boolean }>).detail;
      setDrawerOpen(Boolean(d?.open));
    };
    addEventListener("discovery-one-nav", on);
    addEventListener("discovery-one-drawer", onDrawer);
    return () => {
      removeEventListener("discovery-one-nav", on);
      removeEventListener("discovery-one-drawer", onDrawer);
    };
  }, []);

  // a wider window leaves the drawer mode; Escape closes the drawer
  useEffect(() => {
    const mq = matchMedia("(max-width: 900px)");
    const onChange = () => {
      if (!mq.matches) setDrawerOpen(false);
    };
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);
  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [drawerOpen]);

  const boardLabel = APP_NAV.find((r) => r.id === board)?.label ?? "今日";

  const content =
    board === "daily" ? (
      <DailyBriefBoard />
    ) : board === "search" ? (
      <SearchBoard />
    ) : board === "favorites" ? (
      <FavoritesBoard />
    ) : board === "models" || board === "ranks" || board === "timeline" ? (
      <InsightsBoard page={board} />
    ) : board === "products" ? (
      <>
        <SoftwareProductsBoard />
        <InsightsBoard page="products" />
      </>
    ) : board === "tech" ? (
      <TechBoard />
    ) : board === "arena" ? (
      <ArenaBoard />
    ) : board === "src" ? (
      <SourcesBoard
        groups={groups}
        intros={intros}
        onToggle={toggleSource}
        onToggleGroup={toggleGroup}
        onSubscribe={subscribe}
      />
    ) : board === "push" ? (
      <PushBoard snap={data} />
    ) : board === "settings" ? (
      <SettingsBoard />
    ) : (
      <DailyBriefBoard />
    );

  return (
    <div className={s.app} ref={root}>
      <Backdrop />
      <header className={s.mobileBar}>
        <button
          type="button"
          className={s.menuBtn}
          aria-label="打开导航"
          aria-expanded={drawerOpen}
          onClick={() => setDrawerOpen(true)}
        >
          <svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden>
            <path d="M3 4.5h12M3 9h12M3 13.5h12" />
          </svg>
        </button>
        <div className={s.mobileTitle}>{boardLabel}</div>
      </header>
      {drawerOpen && <div className={s.mask} onClick={() => setDrawerOpen(false)} aria-hidden />}
      <Sidebar
        drawerOpen={drawerOpen}
        pipeline={
          data
            ? {
                signals: live?.signals ?? data.counts.signals,
                sources: live?.sources ?? data.counts.sources,
                channels: data.counts.channels,
                generatedAt: data.generated_at,
                today: live?.signals_today,
                running: live?.running,
                lastWrite: live?.last_write ?? null,
              }
            : null
        }
      />
      <div className={s.content}>
        <Suspense fallback={null}>{content}</Suspense>
      </div>
      <Tip />
    </div>
  );
}
