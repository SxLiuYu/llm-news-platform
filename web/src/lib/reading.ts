/** 本地收藏与已读：只存在这台浏览器里，没有账号，也不发给后端。
 *
 * 数据放在 localStorage 的两个 key 下（JSON 数组）：
 * - llmnews.saved.v1：收藏条目（新的在前，含保存时的标题/链接/来源/日期）
 * - llmnews.read.v1：已读条目的 id（新的在前，最多保留 500 条）
 *
 * 写入后派发 window 事件 "llmnews-reading"，React 组件通过 useReading() 订阅；
 * 其他标签页靠原生 storage 事件同步。解析失败按空数据容错，无 localStorage
 * 的环境（SSR/隐私模式/配额满）退回内存，不抛错。
 */
import { useMemo, useSyncExternalStore } from "react";

export const SAVED_KEY = "llmnews.saved.v1";
export const READ_KEY = "llmnews.read.v1";
export const READING_EVENT = "llmnews-reading";
const MAX_READ = 500;

export type SavedItem = {
  id: string;
  title: string;
  title_zh?: string;
  url?: string;
  source?: string;
  date?: string;
  kind?: string;
  savedAt: number;
};

/** 调用方传入的收藏项：savedAt 可省略，由 toggleSaved 补当前时间 */
export type SavedItemInput = Omit<SavedItem, "savedAt"> & { savedAt?: number };

// ---- storage（localStorage 不可用时退回内存） ----

let memory: Record<string, string> = {};
let degraded = false;

const storage = (): Storage | null => {
  try {
    if (typeof window === "undefined" || !window.localStorage) return null;
    return window.localStorage;
  } catch {
    return null;
  }
};

const readRaw = (key: string): string | null => {
  if (!degraded) {
    const store = storage();
    if (store) {
      try {
        return store.getItem(key);
      } catch {
        degraded = true;
      }
    } else {
      degraded = true;
    }
  }
  return Object.prototype.hasOwnProperty.call(memory, key) ? memory[key] : null;
};

const writeRaw = (key: string, value: string): void => {
  memory = { ...memory, [key]: value };
  if (degraded) return;
  const store = storage();
  if (!store) {
    degraded = true;
    return;
  }
  try {
    store.setItem(key, value);
  } catch {
    // quota / privacy mode: keep the session copy in memory
    degraded = true;
  }
};

// ---- parse ----

const text = (value: unknown): string => (typeof value === "string" ? value : "");

const normalizeSaved = (raw: unknown, fallbackSavedAt: number): SavedItem | null => {
  if (!raw || typeof raw !== "object") return null;
  const record = raw as Record<string, unknown>;
  const id = text(record.id).trim();
  if (!id) return null;
  const savedAt =
    typeof record.savedAt === "number" && Number.isFinite(record.savedAt)
      ? record.savedAt
      : fallbackSavedAt;
  const item: SavedItem = { id, title: text(record.title), savedAt };
  const titleZh = text(record.title_zh);
  if (titleZh) item.title_zh = titleZh;
  const url = text(record.url);
  if (url) item.url = url;
  const source = text(record.source);
  if (source) item.source = source;
  const date = text(record.date);
  if (date) item.date = date;
  const kind = text(record.kind);
  if (kind) item.kind = kind;
  return item;
};

const parseSaved = (raw: string | null): SavedItem[] => {
  if (!raw) return [];
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(data)) return [];
  const seen = new Set<string>();
  const items: SavedItem[] = [];
  for (const entry of data) {
    const item = normalizeSaved(entry, 0);
    if (!item || seen.has(item.id)) continue;
    seen.add(item.id);
    items.push(item);
  }
  return items.sort((a, b) => b.savedAt - a.savedAt);
};

const parseRead = (raw: string | null): string[] => {
  if (!raw) return [];
  let data: unknown;
  try {
    data = JSON.parse(raw);
  } catch {
    return [];
  }
  if (!Array.isArray(data)) return [];
  const seen = new Set<string>();
  const ids: string[] = [];
  for (const entry of data) {
    const id = typeof entry === "string" ? entry.trim() : "";
    if (!id || seen.has(id)) continue;
    seen.add(id);
    ids.push(id);
  }
  return ids.slice(0, MAX_READ);
};

// ---- snapshots + subscriptions ----

const EMPTY_SAVED: SavedItem[] = [];
const EMPTY_READ: ReadonlySet<string> = new Set();

let savedCache: SavedItem[] | null = null;
let readCache: ReadonlySet<string> | null = null;
const listeners = new Set<() => void>();
let bound = false;

const getSavedSnapshot = (): SavedItem[] => {
  if (savedCache === null) savedCache = parseSaved(readRaw(SAVED_KEY));
  return savedCache;
};

const getReadSnapshot = (): ReadonlySet<string> => {
  if (readCache === null) readCache = new Set(parseRead(readRaw(READ_KEY)));
  return readCache;
};

const getServerSaved = (): SavedItem[] => EMPTY_SAVED;
const getServerRead = (): ReadonlySet<string> => EMPTY_READ;

const invalidate = (): void => {
  savedCache = null;
  readCache = null;
};

const notify = (): void => {
  invalidate();
  for (const listener of [...listeners]) listener();
};

const onStorage = (event: StorageEvent): void => {
  if (event.key === null || event.key === SAVED_KEY || event.key === READ_KEY) notify();
};

const bind = (): void => {
  if (bound || typeof window === "undefined") return;
  bound = true;
  window.addEventListener("storage", onStorage);
  window.addEventListener(READING_EVENT, notify);
};

const subscribe = (listener: () => void): (() => void) => {
  bind();
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};

const broadcast = (): void => {
  invalidate();
  if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
    window.dispatchEvent(new Event(READING_EVENT));
  } else {
    for (const listener of [...listeners]) listener();
  }
};

const commit = (key: string, value: string): void => {
  writeRaw(key, value);
  broadcast();
};

// ---- 收藏（纯函数，React 外也能调用） ----

export const listSaved = (): SavedItem[] => parseSaved(readRaw(SAVED_KEY));

export const isSaved = (id: string): boolean => {
  const key = id.trim();
  return Boolean(key) && listSaved().some((item) => item.id === key);
};

/** 切换收藏状态；返回切换后是否已收藏（id 为空时返回 false）。 */
export const toggleSaved = (item: SavedItemInput): boolean => {
  const normalized = normalizeSaved(item, 0);
  if (!normalized) return false;
  const current = listSaved();
  const exists = current.some((entry) => entry.id === normalized.id);
  const next = exists
    ? current.filter((entry) => entry.id !== normalized.id)
    : [
        { ...normalized, savedAt: normalized.savedAt || Date.now() },
        ...current.filter((entry) => entry.id !== normalized.id),
      ];
  commit(SAVED_KEY, JSON.stringify(next));
  return !exists;
};

export const removeSaved = (id: string): void => {
  const key = id.trim();
  if (!key) return;
  const current = listSaved();
  const next = current.filter((entry) => entry.id !== key);
  if (next.length !== current.length) commit(SAVED_KEY, JSON.stringify(next));
};

export const clearSaved = (): void => {
  if (!listSaved().length) return;
  commit(SAVED_KEY, "[]");
};

// ---- 已读 ----

export const listRead = (): string[] => parseRead(readRaw(READ_KEY));

export const isRead = (id: string): boolean => {
  const key = id.trim();
  return Boolean(key) && listRead().includes(key);
};

export const markRead = (id: string): void => {
  const key = id.trim();
  if (!key) return;
  const current = listRead();
  if (current.includes(key)) return;
  commit(READ_KEY, JSON.stringify([key, ...current].slice(0, MAX_READ)));
};

export const markUnread = (id: string): void => {
  const key = id.trim();
  if (!key) return;
  const current = listRead();
  const next = current.filter((entry) => entry !== key);
  if (next.length !== current.length) commit(READ_KEY, JSON.stringify(next));
};

export const clearRead = (): void => {
  if (!listRead().length) return;
  commit(READ_KEY, "[]");
};

// ---- React hook ----

export function useReading() {
  const saved = useSyncExternalStore(subscribe, getSavedSnapshot, getServerSaved);
  const readIds = useSyncExternalStore(subscribe, getReadSnapshot, getServerRead);
  return useMemo(
    () => ({
      saved,
      readIds,
      isSaved: (id: string) => saved.some((item) => item.id === id),
      isRead: (id: string) => readIds.has(id),
      toggleSaved,
      removeSaved,
      clearSaved,
      markRead,
      markUnread,
      clearRead,
    }),
    [saved, readIds],
  );
}
