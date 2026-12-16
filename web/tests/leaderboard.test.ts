import assert from "node:assert/strict";
import { test } from "node:test";
import { formatRank, isDomesticCreator } from "../src/lib/leaderboard.ts";

test("recognizes Chinese vendors across case and common aliases", () => {
  for (const name of [
    "DeepSeek",
    "Alibaba",
    "Kimi",
    "Z AI",
    "Z.ai",
    "MiniMax",
    "Tencent",
    "OpenBMB",
    "China Mobile",
    "Shanghai Innovation Institute",
  ]) {
    assert.equal(isDomesticCreator(name), true, name);
  }
  for (const name of ["OpenAI", "Anthropic", "Google", "Meta", "Mistral AI", ""]) {
    assert.equal(isDomesticCreator(name), false, name);
  }
});

test("formatRank pads single-digit ranks and tolerates missing values", () => {
  assert.equal(formatRank(1), "01");
  assert.equal(formatRank(12), "12");
  assert.equal(formatRank(100), "100");
  assert.equal(formatRank(null), "—");
});
