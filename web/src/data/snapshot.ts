/** The workbench's live data: one JSON document written by the pipeline each run.
 *
 * Resolution order: an inlined `window.__DISCOVERY_ONE_DATA__` (single-file build),
 * then `./data/discovery-one.json` (served next to the app), then the demo modules.
 */
import type { Article, CatId } from "../articles";
import type { Channel } from "../channels";
import type { MarketId } from "../daily";
import type { McpToolName } from "../lib/mcpTools.generated";
import type { TencentMarket } from "../lib/tencent";
import type { ChannelIntro, Source, SourceGroup } from "../sources";
import { readableTitle } from "../lib/title";

export type SnapshotArticle = {
  id: string;
  cat: CatId;
  source: string;
  mark: string;
  tone: string;
  /** the source avatar path under public/logos/sources */
  logo?: string | null;
  age: number;
  title: string;
  title_zh?: string;
  summary: string;
  unread: boolean;
  url: string;
  published_at: string;
  content_type: string;
  view_type: string;
  /** the story's cover image, resolved by the pipeline from the page or the reader payload */
  image?: string | null;
  score?: number | null;
  ai_points?: string[];
  /** reader payload the pipeline built for this story */
  view?: unknown;
  /** channel ids this source is dedicated to; those stories stay off the platform feeds */
  dedicated?: string[] | null;
};

export type SnapshotChannel = {
  id: string;
  label: string;
  tone: string;
  blurb: string;
  weekly: number;
  subs: number;
  on: boolean;
  items: string[];
};

export type SnapshotSource = {
  id: string;
  name: string;
  handle: string;
  note: string;
  cadence: string;
  fresh: string;
  count: number;
  on: boolean;
  logo?: string | null;
  website?: string;
};

export type Snapshot = {
  schema: "discovery-one.snapshot";
  version: number;
  generated_at: string;
  snapshot_date: string;
  counts: { signals: number; sources: number; channels: number };
  articles: SnapshotArticle[];
  channels: SnapshotChannel[];
  sources: { groups: { cat: CatId; label: string; items: SnapshotSource[] }[] };
  daily: {
    date: string;
    hot: { id: string; heat: number }[];
    keywords: { term: string; term_zh?: string; heat: number; delta: number }[];
    top: { id: string; score: number; why: string; sources: { name: string; mark: string; tone: string; logo?: string | null }[] }[];
    stocks: { name: string; code: string; price: number; pct: number; market?: string; logo?: string }[];
    today_count?: number;
  };
  delivery: {
    channels: {
      id: string;
      name: string;
      enabled: boolean;
      config?: Record<string, string>;
      last?: { kind: string | null; status: string | null; detail: string | null; created_at: number | null } | null;
    }[];
  };
  mcp: { endpoint: string; tools: { name: McpToolName; desc: string }[] };
  skill: { name: string; version: string; endpoint: string; scopes: string[]; manifest: string };
  /** quotes and minute series baked for the static mirror, when the API is absent */
  stocks?: Partial<Record<MarketId, TencentMarket>>;
  /** the static mirror carries only the board's stories here; the channel
   * feeds arrive from data/articles/<cat>.json after first paint */
  partial?: boolean;
};

export type SnapshotMeta = Omit<Snapshot, "articles"> & {
  articles?: SnapshotArticle[];
};

declare global {
  interface Window {
    __DISCOVERY_ONE_DATA__?: unknown;
  }
}

export const isSnapshot = (value: unknown): value is Snapshot =>
  !!value &&
  typeof value === "object" &&
  (value as { schema?: string }).schema === "discovery-one.snapshot";

export async function loadSnapshot(): Promise<Snapshot | null> {
  if (typeof window !== "undefined" && isSnapshot(window.__DISCOVERY_ONE_DATA__)) {
    return window.__DISCOVERY_ONE_DATA__;
  }
    const tried: string[] = [];
  try {
    // Try current dir first (for /app/index.html), then parent (for /index.html)
    for (const path of ["./data/discovery-one.json", "../data/discovery-one.json"]) {
      tried.push(path);
      // the API sends Cache-Control: public, max-age=120, so a reload inside
      // that window is served from the browser instead of re-downloading the
      // whole snapshot (megabytes over a slow link)
      const res = await fetch(path);
      if (!res.ok) continue;
      const json: unknown = await res.json();
      if (isSnapshot(json)) return json;
    }
  } catch {
    // file:// or a server without the snapshot: the demo data stays in place
  }
  console.warn(`[Discovery One] snapshot not found (tried ${tried.join(", ")}); showing demo content`);
  return null;
}

/**
 * The snapshot without its stories: the app's boards read sources, channels,
 * delivery and counts, and the story list (megabytes) has no reader any more.
 * The API serves it with an ETag, so a reload that finds nothing new gets 304.
 */
export async function loadSnapshotMeta(): Promise<SnapshotMeta | null> {
  try {
    const res = await fetch("/api/snapshot-meta");
    if (res.ok) {
      const json: unknown = await res.json();
      if (isSnapshot(json)) return json as SnapshotMeta;
    }
  } catch {
    // no API on this host
  }
  // a static mirror only has the full file
  return (await loadSnapshot()) as SnapshotMeta | null;
}

export function toArticle(a: SnapshotArticle): Article {
  return {
    id: a.id,
    cat: a.cat,
    source: a.source,
    mark: a.mark,
    tone: a.tone,
    logo: a.logo,
    age: a.age,
    title: readableTitle(a.title, a.title_zh),
    originalTitle: a.title,
    summary: a.summary || a.ai_points?.[0] || "",
    unread: a.unread,
    url: a.url,
    image: a.image ?? null,
    dedicated: a.dedicated ?? null,
  };
}

export function toArticles(s: Snapshot): Article[] {
  return s.articles.map(toArticle);
}

/** one channel feed from the static mirror; the full list is too large for first paint */
export async function loadCatArticles(cat: CatId): Promise<SnapshotArticle[]> {
  for (const path of [`./data/articles/${cat}.json`, `../data/articles/${cat}.json`]) {
    try {
      const res = await fetch(path, { cache: "no-store" });
      if (!res.ok) continue;
      const json: unknown = await res.json();
      if (Array.isArray(json)) return json as SnapshotArticle[];
    } catch {
      // no split files on this host: the full snapshot already carried every story
    }
  }
  return [];
}

export function toChannels(s: SnapshotMeta): Channel[] {
  return s.channels.map((c) => ({ id: c.id, label: c.label, tone: c.tone, items: c.items }));
}

export function toIntros(s: SnapshotMeta): ChannelIntro[] {
  return s.channels.map((c) => ({
    id: c.id,
    label: c.label,
    tone: c.tone,
    blurb: c.blurb,
    weekly: c.weekly,
    subs: c.subs,
    on: c.on,
  }));
}

export function toGroups(s: SnapshotMeta): SourceGroup[] {
  return s.sources.groups.map((g) => ({
    cat: g.cat,
    items: g.items.map(
      (item): Source => ({
        id: item.id,
        name: item.name,
        handle: item.handle,
        note: item.note,
        cadence: item.cadence,
        fresh: item.fresh,
        count: item.count,
        on: item.on,
        logo: item.logo,
        website: item.website,
      }),
    ),
  }));
}
