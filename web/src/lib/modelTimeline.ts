/** Pure helpers behind the 模型 page's vertical release timeline (ModelTimelineCard). */

/** Group entries by day, keeping the API's newest-first order for days and entries. */
export function groupEntriesByDay<T extends { date: string }>(
  entries: readonly T[],
): [string, T[]][] {
  const byDate = new Map<string, T[]>();
  for (const entry of entries) {
    const list = byDate.get(entry.date) ?? [];
    list.push(entry);
    byDate.set(entry.date, list);
  }
  return Array.from(byDate.entries());
}

/** Local calendar day as YYYY-MM-DD: the value the timeline badges as 今天. */
export function dayStamp(now: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export type TimelineDay<T extends { date: string }> = {
  date: string;
  entries: T[];
  isToday: boolean;
};

/** Day groups plus the 今天 flag the ModelTimelineCard renders on the newest day. */
export function buildTimelineDays<T extends { date: string }>(
  entries: readonly T[],
  today: string,
): TimelineDay<T>[] {
  return groupEntriesByDay(entries).map(([date, dayEntries]) => ({
    date,
    entries: dayEntries,
    isToday: date === today,
  }));
}
