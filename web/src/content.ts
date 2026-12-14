/** Every word on the sidebar: the account, the menu, the rolls, the lab queue and the call to action */

export type NavId =
  | "daily" | "ov" | "ch" | "insights"
  | "models" | "ranks" | "timeline" | "tech" | "products"
  | "arena" | "src" | "push" | "settings";

export type NavRow = {
  id: NavId;
  label: string;
  /** what the rail's tooltip says next to the name */
  tip: string;
  /** y in the open sidebar, then on the rail (the scripted demo's layout) */
  yOpen: number;
  yRail: number;
  /** a board the app has and the scripted demo doesn't: kept out of ?demo */
  appOnly?: boolean;
  /** the app's own y, when the extra rows move it (the demo keeps the original dots layout) */
  appY?: { open: number; rail: number };
};

export const NAV: NavRow[] = [
  { id: "daily", label: "日报", tip: "今日 AI 日报", yOpen: 160, yRail: 184 },
  { id: "ov", label: "平台聚合", tip: "今日更新", yOpen: 200, yRail: 228 },
  { id: "ch", label: "频道", tip: "主题频道", yOpen: 240, yRail: 272 },
  { id: "insights", label: "数据看板", tip: "模型、开源、资本与产品", yOpen: 280, yRail: 316 },
  { id: "arena", label: "对战试用", tip: "模型对战与在线试用", yOpen: 456, yRail: 360, appOnly: true, appY: { open: 456, rail: 360 } },
  { id: "src", label: "订阅", tip: "订阅的频道与信号源", yOpen: 496, yRail: 404, appOnly: true, appY: { open: 496, rail: 404 } },
  { id: "push", label: "推送 & 接口", tip: "推送到外部渠道", yOpen: 536, yRail: 448, appOnly: true, appY: { open: 536, rail: 448 } },
  { id: "settings", label: "设置", tip: "模型与偏好", yOpen: 576, yRail: 492, appOnly: true, appY: { open: 576, rail: 492 } },
];

/** 数据看板's four sub-pages, listed under its row in the sidebar */
export const INSIGHTS_PAGES = [
  { key: "models", label: "模型能力", tip: "AA 综合榜与独立基准" },
  { key: "ecosystem", label: "开源生态", tip: "GitHub 与 Hugging Face" },
  { key: "capital", label: "融资数据", tip: "AI 企业融资事件" },
  { key: "products", label: "产品榜单", tip: "AI 软件与硬件热榜" },
] as const;

export type InsightsPage = (typeof INSIGHTS_PAGES)[number]["key"];

/**
 * The app's own menu (2026-12-14): six content boards, then the three tools.
 * The scripted demo (?demo) keeps NAV above, so the two lists are separate.
 */
export const APP_NAV: NavRow[] = [
  { id: "models", label: "模型", tip: "最新模型与社区热度", yOpen: 160, yRail: 184 },
  { id: "ranks", label: "榜单", tip: "AA 综合榜与独立基准", yOpen: 200, yRail: 222 },
  { id: "timeline", label: "时间线", tip: "模型发布与新模型", yOpen: 240, yRail: 260 },
  { id: "tech", label: "技术", tip: "论文与技术文章", yOpen: 280, yRail: 298 },
  { id: "products", label: "产品", tip: "AI 软件与硬件热榜", yOpen: 320, yRail: 336 },
  { id: "arena", label: "训练场", tip: "模型对战与在线试用", yOpen: 360, yRail: 374 },
  { id: "src", label: "订阅", tip: "订阅的频道与信号源", yOpen: 414, yRail: 412 },
  { id: "push", label: "推送 & 接口", tip: "推送到外部渠道", yOpen: 454, yRail: 450 },
  { id: "settings", label: "设置", tip: "模型与偏好", yOpen: 494, yRail: 488 },
];

export type BoardPage = "models" | "ranks" | "timeline" | "products";

/** rows the insights list pushes down between the menu and 订阅 */
export const INSIGHTS_GAP = 136;


/** The two pipeline stages in the sidebar: name, note, seconds (demo only), phase, ring colour and progress */
export const QUEUE = [
  { name: "采集 · 信号入库", stock: "sources → signals", secs: 0, phase: "已入库", ring: "#f2542d", done: 0.62 },
  { name: "分析 · 日报评分", stock: "signals → 候选榜", secs: 0, phase: "已评分", ring: "#111111", done: 0.28 },
];

export const TEXT = {
  initials: "发",
  greeting: "Good evening",
  name: "发现者",
  menu: "Menu · ",
  menuCount: "4",
  queue: "管线状态 · ",
  queueCount: "2",
  queueNote: "最新快照",
  cta: "Load a new roll",
  ctaOr: "or ",
  ctaLink: "scan the canister",
  scene:
    "Discovery One sidebar: a flat white sidebar for an AI news desk, on a pale grey ground. A cursor moves the active row from 日报 to 频道, collapses the sidebar to an icon rail where the lab queue becomes two progress rings with tooltips, then expands it again as the labels fade in from a blur. A 10-second loop.",
};
