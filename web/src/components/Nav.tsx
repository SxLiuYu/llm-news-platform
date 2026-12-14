import { Fragment, type ReactNode } from "react";
import { NAV, type NavId, type NavRow } from "../content";
import { Icon } from "./Icon";
import s from "./Nav.module.css";

/** What sits at each row's right: the fold chevrons of the two rows that own a list */
const Chevron = ({ part }: { part: string }) => (
  <svg
    width="16"
    height="16"
    viewBox="0 0 16 16"
    fill="none"
    style={{ stroke: "var(--ink-chev)" }}
    strokeWidth="1.5"
    strokeLinecap="round"
    data-part={`chev-${part}-wrap`}
  >
    <path d="M4 6l4 4 4-4" data-part={`chev-${part}`} />
  </svg>
);

/** What sits at each row's right: only the scripted demo's fold rows carry a chevron */
const RIGHT: Partial<Record<NavId, ReactNode>> = {
  insights: <Chevron part="ins" />,
  ch: <Chevron part="ch" />,
};

/** The menu: the active pill and the rows (icon, label, right) */
export function Nav({
  rows = NAV,
  afterRow,
}: {
  rows?: NavRow[];
  /** extra rows that belong to a menu row, kept next to it in reading order */
  afterRow?: (id: NavId) => ReactNode;
}) {
  return (
    <>
      <div className={s.pill} data-part="pill" />
      {rows.map((r) => (
        <Fragment key={r.id}>
          <div className={s.row} data-part={`row-${r.id}`}>
            <div className={s.hover} data-part="hover" />
            <Icon glyph={r.id} className={s.icon} data-part="icon" />
            <div className={s.label} data-part="label">
              {r.label}
            </div>
            <div className={s.right} data-part="right">
              {RIGHT[r.id]}
            </div>
          </div>
          {afterRow?.(r.id)}
        </Fragment>
      ))}
    </>
  );
}
