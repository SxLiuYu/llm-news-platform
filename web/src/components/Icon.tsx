/** The line icons (20 × 20, 1.5 stroke, round caps and joins), drawn in the given colour */
import type { ReactNode, SVGProps } from "react";

export type Glyph =
  | "daily" | "search" | "favorites" | "ov" | "arena" | "ch" | "src" | "push" | "settings" | "insights"
  | "models" | "ranks" | "timeline" | "tech" | "products"
  | "trophy" | "star" | "dollar" | "fire" | "download" | "trend-up" | "trend-down";

const GLYPHS: Record<Glyph, ReactNode> = {
  models: (
    <>
      <path d="M10 2.8 16.5 6.4v7.2L10 17.2 3.5 13.6V6.4z" />
      <path d="M3.5 6.4 10 10l6.5-3.6M10 10v7.2" />
    </>
  ),
  ranks: (
    <>
      <path d="M4.4 3.6h11.2M6 3.6v1.6a4 4 0 0 0 8 0V3.6M10 9.2v4.4M7.2 13.6h5.6" />
      <path d="M7.2 13.6a2.8 2.8 0 1 0 5.6 0M3.2 3.6H2a1.2 1.2 0 0 0 0 2.4h1.2a2 2 0 0 1 0-2.4zM16.8 3.6H18a1.2 1.2 0 0 1 0 2.4h-1.2a2 2 0 0 0 0-2.4z" />
    </>
  ),
  timeline: (
    <>
      <path d="M6 3.5v13" />
      <circle cx="6" cy="6" r="1.4" />
      <circle cx="6" cy="10" r="1.4" />
      <circle cx="6" cy="14" r="1.4" />
      <path d="M9.5 6h7M9.5 10h5M9.5 14h6" />
    </>
  ),
  tech: (
    <>
      <path d="M5 3.5h7l3 3v10H5z" />
      <path d="M12 3.5v3h3M8.4 10 6.9 11.8l1.5 1.8M11.6 10l1.5 1.8-1.5 1.8" />
    </>
  ),
  products: (
    <>
      <rect x="3.5" y="3.5" width="5.5" height="5.5" rx="1.2" />
      <rect x="11" y="3.5" width="5.5" height="5.5" rx="1.2" />
      <rect x="3.5" y="11" width="5.5" height="5.5" rx="1.2" />
      <rect x="11" y="11" width="5.5" height="5.5" rx="1.2" />
    </>
  ),
  daily: (
    <>
      <rect x="3.5" y="3.5" width="13" height="13" rx="2.5" />
      <path d="M3.5 7.5h13M7 3.5v4M7 11h6M7 13.8h3.5" />
    </>
  ),
  search: (
    <>
      <circle cx="8.6" cy="8.6" r="4.8" />
      <path d="M12.4 12.4 16.8 16.8" />
    </>
  ),
  favorites: (
    <>
      <path d="M5.2 3.2h9.6v13.6L10 13.4l-4.8 3.4z" />
    </>
  ),
  ch: (
    <>
      <path d="M8 3.5 6.2 16.5M13.8 3.5l-1.8 13M3.5 7.5h13M3 12.5h13" />
    </>
  ),
  src: (
    <>
      <circle cx="6" cy="14" r="1.4" />
      <path d="M4.8 9.2a6 6 0 0 1 6 6M4.8 5a10.2 10.2 0 0 1 10.2 10.2" />
    </>
  ),
  push: (
    <>
      <path d="M17.2 3.2 3.4 9.1l5.1 2.1 2 5.2 6.7-13.2z" />
      <path d="M8.5 11.2 13.8 6" />
    </>
  ),
  ov: (
    <>
      <path d="M3 10a7 7 0 0 1 14 0" />
      <path d="M10 10l3.5-3" />
      <circle cx="10" cy="10" r="1.2" />
      <path d="M3 14h14" />
    </>
  ),
  arena: (
    <>
      <path d="M3.2 4.4v11.2l6.2-5.6z" />
      <path d="M16.8 4.4v11.2l-6.2-5.6z" />
    </>
  ),
  settings: (
    <>
      <circle cx="10" cy="10" r="2.5" />
      <path d="M10 2.9v2.2M10 14.9v2.2M17.1 10h-2.2M5.1 10H2.9M15 5l-1.6 1.6M6.6 13.4 5 15M15 15l-1.6-1.6M6.6 6.6 5 5" />
      <circle cx="10" cy="10" r="6.2" opacity="0.45" />
    </>
  ),
  insights: (
    <>
      <rect x="3" y="12" width="3" height="5" rx="0.5" />
      <rect x="8.5" y="8" width="3" height="9" rx="0.5" />
      <rect x="14" y="4" width="3" height="13" rx="0.5" />
    </>
  ),
  trophy: (
    <>
      <path d="M4.4 3.6h11.2M6 3.6v1.6a4 4 0 0 0 8 0V3.6M10 9.2v4.4M7.2 13.6h5.6" />
      <path d="M7.2 13.6a2.8 2.8 0 1 0 5.6 0M3.2 3.6H2a1.2 1.2 0 0 0 0 2.4h1.2a2 2 0 0 1 0-2.4zM16.8 3.6H18a1.2 1.2 0 0 1 0 2.4h-1.2a2 2 0 0 0 0-2.4z" />
    </>
  ),
  star: (
    <>
      <path d="M10 2.8l2.2 4.4 4.8.7-3.5 3.4.8 4.9L10 13.8l-4.3 2.4.8-4.9L3 7.9l4.8-.7z" />
    </>
  ),
  dollar: (
    <>
      <path d="M10 2.8v14.4M13.2 5.2h-4a2 2 0 1 0 0 4h1.6a2 2 0 1 1 0 4h-4" />
    </>
  ),
  fire: (
    <>
      <path d="M10 2.8c.8 1.6 2.4 2.8 2.4 4.8 0 1.3-1.1 2.4-2.4 2.4s-2.4-1.1-2.4-2.4c0-2 1.6-3.2 2.4-4.8z" />
      <path d="M10 10c2.6 0 4.8 2.2 4.8 4.8 0 2.7-2.2 4.8-4.8 4.8s-4.8-2.1-4.8-4.8c0-2.6 2.2-4.8 4.8-4.8z" />
    </>
  ),
  download: (
    <>
      <path d="M3.2 13.2v2a1.6 1.6 0 0 0 1.6 1.6h10.4a1.6 1.6 0 0 0 1.6-1.6v-2M6.4 9.2L10 12.8l3.6-3.6M10 12.8V3.2" />
    </>
  ),
  "trend-up": (
    <>
      <path d="M3.2 13.6l3.6-3.6 2.4 2.4 4.4-5.6M16.8 6.8h-3.2v-3.2" />
    </>
  ),
  "trend-down": (
    <>
      <path d="M3.2 6.4l3.6 3.6 2.4-2.4 4.4 5.6M16.8 13.2h-3.2v3.2" />
    </>
  ),
};

type Props = Omit<SVGProps<SVGSVGElement>, "style"> & { glyph?: Glyph; id?: string; color?: string };

export function Icon({ glyph, id, color = "var(--ink-icon)", ...rest }: Props) {
  const key = glyph || id;
  if (!key || !(key in GLYPHS)) return null;
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      style={{ stroke: color }}
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      {...rest}
    >
      {GLYPHS[key as Glyph]}
    </svg>
  );
}
