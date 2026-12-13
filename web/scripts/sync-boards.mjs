// Copy the packaged board snapshots into public/ so a static host (GitHub
// Pages) can serve them when the API is absent. The Python package stays the
// single source of truth.
import { copyFile, mkdir, readdir } from "node:fs/promises";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const source = join(root, "..", "app", "board_snapshots");
const target = join(root, "public", "data", "boards");
const logoSource = join(root, "..", "app", "board_logos");
const logoTarget = join(root, "public", "assets", "board-logos");
const files = {
  "dashboard-latest.json": "dashboard.json",
  "industry-board-latest.json": "industry.json",
  "ai-products-latest.json": "products.json",
  "ai-hardware-latest.json": "hardware.json",
};

await mkdir(target, { recursive: true });
for (const [from, to] of Object.entries(files)) {
  await copyFile(join(source, from), join(target, to));
}

// Keep the fixed board marks available to a static build. The dev snapshot
// workflow additionally mirrors the current API-decorated board media.
await mkdir(logoTarget, { recursive: true });
for (const name of await readdir(logoSource)) {
  await copyFile(join(logoSource, name), join(logoTarget, name));
}
