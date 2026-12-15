/**
 * The app's sidebar, driven by the pointer: click the toggle to collapse it into the rail; hover rows and the rail's
 * rings for tooltips; click any row to move the pill; the timers count down and the rings fill in real time. The card
 * stretches to the window's height, so the queue and the call to action are anchored to its bottom.
 *
 * The menu is a flat list (APP_NAV): every row opens one board, and the tools sit under the content boards. The
 * scripted demo (?demo) has its own engine and its own NAV with folds; nothing here serves it.
 */
import { APP_NAV, QUEUE, type NavRow } from "../content";
import { clamp, eIO, eQ, lerp, mmss } from "./math";
import { PAL } from "./palette";
import { W_OPEN_APP, W_RAIL } from "./timeline";

type El = HTMLElement | SVGElement;

/** place a node at (x, y) in its parent, optionally sizing it */
const P = (e: El, x: number, y: number, w?: number | null, h?: number | null) => {
  e.style.left = x + "px";
  e.style.top = y + "px";
  if (w != null) e.style.width = w + "px";
  if (h != null) e.style.height = h + "px";
};

/** fade a label in from a blur (o 0 → 1) */
const fade = (e: El, o: number) => {
  e.style.opacity = o.toFixed(3);
  e.style.filter = o < 0.99 ? `blur(${((1 - o) * 5).toFixed(1)}px)` : "none";
  e.style.visibility = o < 0.01 ? "hidden" : "visible";
};

type Rect = { x: number; y: number; w: number; h: number };

export function createInteractive(
  stage: HTMLElement,
  opts: { reduced: boolean; rows?: NavRow[] },
) {
  const nav = opts.rows ?? APP_NAV;
  const q = <T extends El = HTMLElement>(part: string, root: Element = stage) =>
    root.querySelector<T>(`[data-part="${part}"]`)!;
  const qa = <T extends El = HTMLElement>(part: string) => [...stage.querySelectorAll<T>(`[data-part="${part}"]`)];

  const side = q("side");
  const lights = qa("light");
  const avatar = q("avatar");
  const hello = q("hello");
  const toggle = q("toggle");
  const chev = q<SVGPathElement>("chev");
  const toggleHint = stage.querySelector<HTMLElement>('[data-part="toggleHint"]');
  const perfs = qa("perf");
  const menuHead = q("menuHead");
  const queueHead = q("queueHead");
  const queueNote = q("queueNote");
  const pill = q("pill");
  const bar = q("bar");
  const rows = nav.map((r) => {
    const e = q(`row-${r.id}`);
    return {
      e,
      hover: q("hover", e),
      icon: q<SVGElement>("icon", e),
      label: q("label", e),
      right: q("right", e),
    };
  });
  const card = q("card");
  const queue = QUEUE.map((_, i) => {
    const ring = q<SVGElement>(`ring-${i}`);
    const e = q(`job-${i}`);
    return { ring, arc: q<SVGCircleElement>("arc", ring), e, time: q("time", e) };
  });
  const cta = q("cta");
  const plus = q("plus");
  const tip = q("tip");
  const tipName = q("tipName");
  const tipNote = q("tipNote");

  const nowS = () => performance.now() / 1000;
  const t0 = nowS();
  const D_COL = opts.reduced ? 0.0001 : 0.7;
  const D_PILL = opts.reduced ? 0.0001 : 0.45;

  // narrow screens (<= 900px): the sidebar is a drawer, always in its open layout at a viewport-fit width;
  // the collapse toggle closes the drawer instead of folding the card into the rail
  const narrowMq = matchMedia("(max-width: 900px)");
  const narrowWidth = () => Math.max(220, Math.min(W_OPEN_APP, window.innerWidth - 44));
  const openWidth = () => (narrowMq.matches ? narrowWidth() : W_OPEN_APP);

  /** each row carries its own y for the open sidebar and for the rail */
  const navOpen = (i: number) => nav[i].appY?.open ?? nav[i].yOpen;
  const navRail = (i: number) => nav[i].appY?.rail ?? nav[i].yRail;

  // the sidebar keeps its original width and opens expanded; only the toggle collapses it
  let c = 0;
  let cTarget: 0 | 1 = 0;
  let cSeg = { from: c, to: c, start: nowS() };
  let labelDir: 0 | 1 | -1 = 0;
  let labelStart = 0;

  let active = 0;
  const openPill: Rect = { x: 12, y: navOpen(0), w: openWidth() - 24, h: 40 };
  let pillSeg = {
    fx: openPill.x,
    fy: openPill.y,
    fw: openPill.w,
    fh: openPill.h,
    tx: openPill.x,
    ty: openPill.y,
    tw: openPill.w,
    th: openPill.h,
    start: nowS(),
  };

  let hoverRow: number | null = null;
  let hoverRing: number | null = null;
  let hoverToggle = false;
  let plusHover = 0;
  let plusHoverOn = false;
  let plusPress = 0;
  let pressUntil = 0;

  let sideH = side.clientHeight;
  const ro = new ResizeObserver(() => {
    sideH = side.clientHeight;
  });
  ro.observe(side);

  /** select a row: the pill eases from where it is to the new spot, and the page follows */
  const pick = (i: number) => {
    active = i;
    pillSeg = {
      fx: openPill.x,
      fy: openPill.y,
      fw: openPill.w,
      fh: openPill.h,
      tx: 12,
      ty: navOpen(i),
      tw: openWidth() - 24,
      th: 40,
      start: nowS(),
    };
    window.dispatchEvent(new CustomEvent("discovery-one-nav", { detail: { id: nav[i].id } }));
  };

  /** collapse / expand: the width eases over 0.7 s, the labels fade (in one after another when expanding) */
  const collapseTo = (to: 0 | 1) => {
    if (narrowMq.matches) return;
    const now = nowS();
    cSeg = { from: c, to, start: now };
    cTarget = to;
    labelDir = to === 1 ? 1 : -1;
    labelStart = now;
    toggle.setAttribute("aria-expanded", String(to === 0));
    toggle.setAttribute("aria-label", to === 1 ? "展开侧栏" : "收起侧栏");
    // the article column reacts: when the sidebar folds away, it settles at a wider default
    window.dispatchEvent(new CustomEvent("discovery-one-workbench", { detail: { collapsed: to === 1 } }));
  };
  const toggleSidebar = () => {
    if (narrowMq.matches) {
      // on a phone the toggle is the drawer's close button
      window.dispatchEvent(new CustomEvent("discovery-one-drawer", { detail: { open: false } }));
      return;
    }
    collapseTo(cTarget ? 0 : 1);
  };

  /** clicking the article column narrows the sidebar to its rail (ArticleList fires this event) */
  const onCollapse = () => {
    if (narrowMq.matches) return;
    if (cTarget !== 1) collapseTo(1);
  };
  addEventListener("discovery-one-collapse", onCollapse);
  /** coming back from a board-owned reader opens the sidebar again */
  const onExpand = () => {
    if (narrowMq.matches) return;
    if (cTarget !== 0) collapseTo(0);
  };
  addEventListener("discovery-one-expand", onExpand);

  /** crossing the breakpoint resets the collapse state so the two layouts never fight */
  const onNarrowChange = () => {
    const now = nowS();
    c = 0;
    cTarget = 0;
    labelDir = 0;
    cSeg = { from: 0, to: 0, start: now };
    openPill.x = 12;
    openPill.y = navOpen(active);
    openPill.w = openWidth() - 24;
    openPill.h = 40;
    pillSeg = {
      fx: 12,
      fy: navOpen(active),
      fw: openPill.w,
      fh: 40,
      tx: 12,
      ty: navOpen(active),
      tw: openPill.w,
      th: 40,
      start: now,
    };
    side.style.transform = "";
  };
  narrowMq.addEventListener("change", onNarrowChange);

  // pointer and keyboard wiring
  const offs: Array<() => void> = [];
  const listen = (el: EventTarget, type: string, fn: EventListener) => {
    el.addEventListener(type, fn);
    offs.push(() => el.removeEventListener(type, fn));
  };
  const keyActivate = (el: Element, fn: () => void) => {
    listen(el, "keydown", ((e: KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fn();
      }
    }) as EventListener);
  };
  rows.forEach((o, i) => {
    listen(o.e, "pointerenter", () => (hoverRow = i));
    listen(o.e, "pointerleave", () => {
      if (hoverRow === i) hoverRow = null;
    });
    listen(o.e, "click", () => pick(i));
    keyActivate(o.e, () => pick(i));
    o.e.setAttribute("role", "button");
    o.e.setAttribute("tabindex", "0");
    o.e.setAttribute("aria-label", nav[i].label);
    o.e.style.cursor = "pointer";
  });
  /** on the rail, any blank spot of the card brings the sidebar back; the icons and rows keep their own jobs */
  listen(side, "click", ((e: MouseEvent) => {
    if (cTarget !== 1) return;
    const t = e.target as Element | null;
    if (!t) return;
    const own = t.closest(
      '[data-part="toggle"], [data-part="light"], [data-part="avatar"], [data-part^="row-"], [data-part="plus"], [data-part="cta"], [data-part="ring-0"], [data-part="ring-1"], [data-part="sub"]',
    );
    if (own) return;
    collapseTo(0);
  }) as EventListener);
  queue.forEach((o, i) => {
    listen(o.ring, "pointerenter", () => (hoverRing = i));
    listen(o.ring, "pointerleave", () => {
      if (hoverRing === i) hoverRing = null;
    });
  });
  listen(toggle, "click", toggleSidebar);
  keyActivate(toggle, toggleSidebar);
  listen(toggle, "pointerenter", () => (hoverToggle = true));
  listen(toggle, "pointerleave", () => (hoverToggle = false));
  /** the avatar is the second door into 设置 */
  const settingsIdx = nav.findIndex((n) => n.id === "settings");
  if (settingsIdx >= 0) {
    listen(avatar, "click", () => pick(settingsIdx));
    keyActivate(avatar, () => pick(settingsIdx));
    avatar.setAttribute("role", "button");
    avatar.setAttribute("tabindex", "0");
    avatar.setAttribute("aria-label", "设置");
    avatar.style.cursor = "pointer";
  }
  toggle.setAttribute("role", "button");
  toggle.setAttribute("tabindex", "0");
  toggle.setAttribute("aria-label", "收起侧栏");
  toggle.setAttribute("aria-expanded", "true");
  if (plus) {
    listen(plus, "pointerenter", () => (plusHoverOn = true));
    listen(plus, "pointerleave", () => (plusHoverOn = false));
    listen(plus, "click", () => {
      pressUntil = nowS() + 0.16;
      plusPress = 1;
    });
    plus.setAttribute("role", "button");
    plus.setAttribute("tabindex", "0");
    plus.setAttribute("aria-label", "分享当前页面");
    plus.style.cursor = "pointer";
  }

  /** put the tooltip 12 px right of the sidebar, level with the hovered node */
  const placeTip = (label: string, note: string, r: DOMRect) => {
    const sr = stage.getBoundingClientRect();
    const sr2 = side.getBoundingClientRect();
    tipName.textContent = label;
    tipNote.textContent = note;
    tip.style.opacity = "1";
    tip.style.left = (sr2.right - sr.left + 12).toFixed(1) + "px";
    tip.style.top = (r.top - sr.top + 4).toFixed(1) + "px";
  };

  const layout = (now: number, dt: number) => {
    const narrowNow = narrowMq.matches;
    if (narrowNow) {
      cTarget = 0;
      labelDir = 0;
    }
    const kc = eIO((now - cSeg.start) / D_COL);
    c = narrowNow ? 0 : lerp(cSeg.from, cSeg.to, kc);
    if (!narrowNow && labelDir !== 0 && now - labelStart > 1.6) labelDir = 0;

    const kp = eQ((now - pillSeg.start) / D_PILL);
    openPill.x = lerp(pillSeg.fx, pillSeg.tx, kp);
    openPill.y = lerp(pillSeg.fy, pillSeg.ty, kp);
    openPill.w = lerp(pillSeg.fw, pillSeg.tw, kp);
    openPill.h = lerp(pillSeg.fh, pillSeg.th, kp);

    plusHover += ((plusHoverOn ? 1 : 0) - plusHover) * clamp(dt * 10);
    plusPress = now < pressUntil ? 1 : Math.max(0, plusPress - dt * 8);

    const H = sideH || side.clientHeight || 880;
    const elapsed = now - t0;
    const W = narrowNow ? narrowWidth() : Math.round(lerp(W_OPEN_APP, W_RAIL, c));
    side.style.width = W + "px";
    if (narrowNow) {
      openPill.x = 12;
      openPill.w = W - 24;
      openPill.h = 40;
    }
    if (narrowNow) {
      if (toggle.getAttribute("aria-label") !== "关闭菜单") {
        toggle.setAttribute("aria-label", "关闭菜单");
        toggle.setAttribute("aria-expanded", "true");
      }
    } else if (toggle.getAttribute("aria-label") === "关闭菜单") {
      toggle.setAttribute("aria-label", cTarget === 1 ? "展开侧栏" : "收起侧栏");
      toggle.setAttribute("aria-expanded", String(cTarget === 0));
    }

    // the "+" and the call to action keep to the card's bottom; on shorter windows the queue slides up to meet them
    const openPlus = Math.max(H - 124, 596);
    const openCta = openPlus + 60;
    const lastRowEnd = Math.max(...nav.map((_, i) => navOpen(i))) + 40;
    const openCard = Math.max(lastRowEnd + 16, Math.min(560, openPlus - 12 - 132));
    const openHead2 = openCard - 16;
    const openPerf2 = Math.max(openCard - 40, 512);
    // the perforation strip between the menu and the queue only shows when it fits there
    const perfA = clamp((openCard - lastRowEnd - 18) / 12);
    // a short window has no room for the lab queue under the menu: it fades out rather than overlap
    const qOn = clamp((openPlus - 12 - openCard - 96) / 24);
    const railPlus = Math.max(H - 68, 628);

    const lab = (i: number) => {
      if (labelDir === 1) return 1 - clamp((now - labelStart) / 0.22);
      if (labelDir === -1) return clamp((now - labelStart - 0.28 - 0.045 * i) / 0.3);
      return cTarget === 1 ? 0 : 1;
    };

    // the top: window lights, avatar and greeting, the collapse toggle, two perforation strips, section heads
    lights.forEach((e, i) => (e.style.left = (narrowNow ? 12 + i * 40 : lerp(22 + i * 24, 15 + i * 18, c)) + "px"));
    P(avatar, lerp(20, 22, c), 56);
    fade(hello, lab(0));
    hello.style.left = "76px";
    P(toggle, lerp(W - 48, 30, c), lerp(64, 116, c));
    chev.setAttribute("transform", c > 0.5 ? "rotate(180 7 7)" : "");
    toggle.style.background = hoverToggle ? "var(--hover)" : "var(--key)";
    if (toggleHint) {
      // a word beside the toggle while the sidebar is open: the bare chevron
      // did not read as "collapse"
      toggleHint.style.right = "56px";
      toggleHint.style.top = "71px";
      fade(toggleHint, lab(1));
    }
    P(perfs[0], 20, lerp(120, 164, c), W - 40);
    P(perfs[1], 20, lerp(openPerf2, 488, c), W - 40);
    // the lower strip fades out when a short window pushes it into the menu
    perfs[1].style.opacity = String(Math.min(1, perfA + c * 2));
    P(menuHead, 20, 136);
    fade(menuHead, lab(1));
    P(queueHead, 20, lerp(openHead2, 500, c));
    fade(queueHead, lab(7) * (c > 0.5 ? 1 : qOn));
    queueNote.style.left = W - 54 - queueNote.offsetWidth + "px";

    // the menu: rows, icons, labels; hovering lights a row, the active one keeps the ink label
    const iw = W - 24;
    const icL = lerp(14, (W_RAIL - 24) / 2 - 10, c);
    nav.forEach((_, i) => {
      const o = rows[i];
      const on = active === i;
      P(o.e, 12, lerp(navOpen(i), navRail(i), c), iw);
      o.icon.style.left = icL + "px";
      o.label.style.left = "46px";
      o.label.style.color = on ? "var(--ink-hi)" : "var(--ink-row)";
      fade(o.label, lab(2 + i * 0.6));
      o.right.style.right = "12px";
      fade(o.right, lab(2.3 + i * 0.6));
      o.hover.style.opacity = hoverRow === i && !on ? "1" : "0";
    });

    // the active pill: where the selection sits, folding onto the rail
    const py = lerp(openPill.y, navRail(active), c);
    const ph = lerp(openPill.h, 40, c);
    P(pill, lerp(openPill.x, 20, c), py, lerp(openPill.w, 48, c), ph);
    P(bar, 0, py + ph / 2 - 10);

    // the lab queue: the card fades, each roll becomes a progress ring on the rail; the timers count down
    P(card, 12, lerp(openCard, 432, c), iw, Math.max(0, lerp(openPlus - 12 - openCard, 88, c)));
    card.style.opacity = String((1 - clamp(c / 0.6)) * (c > 0.5 ? 1 : qOn));
    QUEUE.forEach((job, i) => {
      const o = queue[i];
      const sz = lerp(36, 40, c);
      P(o.ring, 24, lerp(openCard + 14 + i * 58, 544 + i * 44, c), sz, sz);
      const done = Math.min(1, job.done + elapsed * 0.004);
      o.arc.setAttribute("stroke-dasharray", `${(100.5 * done).toFixed(1)} 100.5`);
      P(o.e, 72, lerp(openCard + 14 + i * 58, 544 + i * 44, c), W - 96);
      fade(o.e, lab(8 + i * 0.6) * (c > 0.5 ? 1 : qOn));
      o.ring.style.opacity = String(c > 0.5 ? 1 : qOn);
      if (o.time.dataset.static === undefined) {
        const txt = mmss(job.secs - elapsed);
        if (o.time.textContent !== txt) o.time.textContent = txt;
      }
    });

    // the call to action is gone from the app: keep the frame harmless when it is not there
    if (plus && cta) {
      P(plus, lerp(W / 2 - 24, 20, c), lerp(openPlus, railPlus, c));
      plus.style.boxShadow = PAL.ctaShadow((0.14 + 0.1 * plusHover).toFixed(3), (20 * plusHover).toFixed(0), (0.12 * plusHover).toFixed(3));
      plus.style.background = PAL.ctaFill((0.1 + 0.06 * plusHover).toFixed(3));
      plus.style.transform = `scale(${(1 - 0.06 * plusPress).toFixed(3)})`;
      P(cta, 12, lerp(openCta, 816, c), iw);
      fade(cta, lab(10));
    }

    // on the rail, a tooltip beside whatever the pointer is on
    if (c > 0.95) {
      if (hoverRow != null) {
        placeTip(nav[hoverRow].label, nav[hoverRow].tip, rows[hoverRow].e.getBoundingClientRect());
      } else if (hoverRing != null) {
        const job = QUEUE[hoverRing];
        placeTip(job.name, job.phase + " · " + mmss(job.secs - elapsed), queue[hoverRing].ring.getBoundingClientRect());
      } else tip.style.opacity = "0";
    } else tip.style.opacity = "0";
  };

  let last = nowS();
  layout(last, 0);
  let raf = 0;
  const loop = () => {
    const now = nowS();
    const dt = Math.min(0.1, now - last);
    last = now;
    layout(now, dt);
    raf = requestAnimationFrame(loop);
  };
  raf = requestAnimationFrame(loop);

  return {
    dispose() {
      cancelAnimationFrame(raf);
      ro.disconnect();
      narrowMq.removeEventListener("change", onNarrowChange);
      removeEventListener("discovery-one-collapse", onCollapse);
      removeEventListener("discovery-one-expand", onExpand);
      offs.forEach((f) => f());
    },
  };
}
