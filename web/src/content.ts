/** Every word on the sidebar: the account, the menu, the rolls, the lab queue and the call to action */

export type NavId =
  | "daily" | "search" | "favorites" | "ov" | "ch" | "insights"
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
 * The app's own menu (2026-12-15): 今日要闻 and the content boards, then 搜索 and the tools.
 * The scripted demo (?demo) keeps NAV above, so the two lists are separate.
 */
export const APP_NAV: NavRow[] = [
  { id: "daily", label: "今日", tip: "今日要闻与日报", yOpen: 160, yRail: 184 },
  { id: "models", label: "模型", tip: "最新模型与社区热度", yOpen: 200, yRail: 222 },
  { id: "ranks", label: "榜单", tip: "AA 综合榜与独立基准", yOpen: 240, yRail: 260 },
  { id: "timeline", label: "时间线", tip: "模型发布与新模型", yOpen: 280, yRail: 298 },
  { id: "tech", label: "技术", tip: "论文与技术文章", yOpen: 320, yRail: 336 },
  { id: "products", label: "产品", tip: "AI 软件与硬件热榜", yOpen: 360, yRail: 374 },
  { id: "arena", label: "训练场", tip: "模型对战与在线试用", yOpen: 400, yRail: 412 },
  { id: "search", label: "搜索", tip: "全站搜索资讯", yOpen: 440, yRail: 450 },
  { id: "favorites", label: "收藏", tip: "本机收藏的条目", yOpen: 480, yRail: 488 },
  { id: "src", label: "订阅", tip: "订阅的频道与信号源", yOpen: 534, yRail: 526 },
  { id: "push", label: "推送 & 接口", tip: "推送到外部渠道", yOpen: 574, yRail: 564 },
  { id: "settings", label: "设置", tip: "模型与偏好", yOpen: 614, yRail: 602 },
];

export type BoardPage = "models" | "ranks" | "timeline" | "products";

/** rows the insights list pushes down between the menu and 订阅 */
export const INSIGHTS_GAP = 136;


/** The two pipeline stages in the sidebar: name, note, seconds (demo only), phase, ring colour and progress */
export const QUEUE = [
  { name: "采集 · 信号入库", stock: "信源 → 信号", secs: 0, phase: "已入库", ring: "#f2542d", done: 0.62 },
  { name: "聚合 · 快照更新", stock: "信号 → 看板", secs: 0, phase: "已更新", ring: "#111111", done: 0.28 },
];

export const TEXT = {
  initials: "发",
  greeting: "晚上好",
  name: "发现者",
  menu: "菜单 · ",
  menuCount: "4",
  queue: "管线状态 · ",
  queueCount: "2",
  queueNote: "最新快照",
  cta: "加载新一期",
  ctaOr: "或 ",
  ctaLink: "查看往期",
  scene:
    "大模型资讯平台侧栏演示：浅灰色背景上的白色 AI 资讯工作台侧栏。光标把选中行从日报移到频道，侧栏收起为图标栏，管线状态变成两个进度环并显示提示，然后再次展开，标签从模糊中淡入。10 秒循环。",
};
