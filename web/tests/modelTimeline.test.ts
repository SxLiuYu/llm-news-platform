import assert from "node:assert/strict";
import { test } from "node:test";
import { buildTimelineDays, dayStamp, groupEntriesByDay } from "../src/lib/modelTimeline.ts";

type Entry = { date: string; title: string; kind: "news" | "hf" };

test("groups entries by day without reordering days or entries", () => {
  const items: Entry[] = [
    { date: "2026-12-15", title: "GPT-6.3 Astra", kind: "news" },
    { date: "2026-12-15", title: "org/FakeModel-1", kind: "hf" },
    { date: "2026-12-14", title: "GLM-5.4", kind: "news" },
  ];
  const groups = groupEntriesByDay(items);
  assert.deepEqual(
    groups.map(([date]) => date),
    ["2026-12-15", "2026-12-14"],
  );
  assert.deepEqual(
    groups[0][1].map((entry) => entry.title),
    ["GPT-6.3 Astra", "org/FakeModel-1"],
  );
  assert.equal(groups[1][1][0].title, "GLM-5.4");
});

test("an empty feed produces no day groups", () => {
  assert.deepEqual(groupEntriesByDay([]), []);
});

test("dayStamp pads month and day in local time", () => {
  assert.equal(dayStamp(new Date(2026, 0, 5, 23, 59)), "2026-01-05");
  assert.equal(dayStamp(new Date(2026, 11, 16, 0, 0)), "2026-12-16");
});

test("buildTimelineDays badges only the matching day as 今天", () => {
  const items: Entry[] = [
    { date: "2026-12-16", title: "A", kind: "news" },
    { date: "2026-12-15", title: "B", kind: "hf" },
  ];
  const days = buildTimelineDays(items, "2026-12-16");
  assert.deepEqual(
    days.map((day) => [day.date, day.isToday]),
    [
      ["2026-12-16", true],
      ["2026-12-15", false],
    ],
  );
  assert.equal(days[0].entries[0].title, "A");
  assert.ok(buildTimelineDays(items, "2026-12-17").every((day) => !day.isToday));
});
