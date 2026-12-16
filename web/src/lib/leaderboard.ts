/** Pure helpers shared by the leaderboard views. */

const DOMESTIC_CREATORS = new Set([
  "alibaba",
  "alibaba cloud",
  "ant group",
  "baichuan",
  "baidu",
  "bytedance",
  "bytedance seed",
  "china mobile",
  "deepseek",
  "doubao",
  "hunyuan",
  "iflytek",
  "inclusionai",
  "internlm",
  "kimi",
  "meituan",
  "minimax",
  "minimax ai",
  "modelbest",
  "moonshot",
  "moonshot ai",
  "openbmb",
  "qwen",
  "sensetime",
  "shanghai ai laboratory",
  "shanghai innovation institute",
  "stepfun",
  "tencent",
  "xiaohongshu",
  "xiaomi",
  "z ai",
  "z.ai",
  "zai",
  "zhipu",
  "zhipu ai",
]);

/** Whether a vendor name belongs to a Chinese model maker. */
export function isDomesticCreator(creator?: string | null): boolean {
  const key = (creator || "")
    .trim()
    .toLowerCase()
    .replace(/[_]+/g, " ")
    .replace(/\s+/g, " ");
  return Boolean(key) && DOMESTIC_CREATORS.has(key);
}

/** Two-digit rank label used by the leaderboard tables. */
export function formatRank(rank?: number | null): string {
  if (rank == null) return "—";
  const value = Number(rank);
  if (!Number.isFinite(value)) return "—";
  return String(Math.max(0, Math.round(value))).padStart(2, "0");
}
