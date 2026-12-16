/**
 * The lair as a picture, worked out once for everyone: the console's page, the site's room view and the site's solo editor all paint
 * what this returns, so the map can never be drawn differently in two places. Pure: no DOM, no framework.
 *
 * The lair is always 2 - 4 - 4 - 1 paths (ROW_SIZES), drawn bottom to top. A crossroads is ONE point several fights' lines meet at,
 * which then splits to the next row; an encounter sits on the line it was read on.
 */
import { ROW_SIZES } from './types';

export interface LairEvent { kind: string; f: number; k?: number; ks?: number[]; j: number | null; cross?: number | null }
export interface LairInput {
  /** the type of each path, per row (row 3, the boss, is ignored) */
  types: (string | null | undefined)[][];
  /** links[f][k] = the paths of row f + 1 that path k of row f leads to (f 0-2); null until read */
  links: number[][][] | null;
  cross: { sources: [number, number][]; /** kept on the returned crossroads so an editor knows which one was tapped */ id?: number }[];
  events: LairEvent[];
  /** the advised path in each row, and the path taken in each row */
  best?: number[] | null;
  chosen?: (number | null)[];
  /** the row being chosen now (lines before it are not lit) */
  cur?: number;
}
export interface LairOptions {
  W: number; H?: number;
  /** room left of the first path for row labels */
  pad?: number;
  /** also return an (empty) mark on every connection, for an editor to tap */
  slots?: boolean;
}
export interface LairNode { f: number; k: number; x: number; y: number; type: string | null; best: boolean; taken: boolean; gone: boolean }
export interface LairSegment { x1: number; y1: number; x2: number; y2: number; lit: boolean; walked: boolean }
export interface LairCross { x: number; y: number; f: number; ks: number[]; to: number[]; id: number }
/** `edge` says which connection a mark belongs to: from path k of row f to path j of the next row; j null = from the fight up into its crossroads */
export interface LairMark { x: number; y: number; kind: string | null; edge: { f: number; k: number; j: number | null } }
export interface LairLayout { W: number; H: number; ys: number[]; nodes: LairNode[]; segments: LairSegment[]; crosses: LairCross[]; marks: LairMark[] }

const YS = [500, 350, 200, 55];   // the console's rows at H = 560

export function layoutLair(inp: LairInput, o: LairOptions): LairLayout {
  const W = o.W, H = o.H ?? 560, pad = o.pad ?? 96;
  const ys = YS.map((y) => (y * H) / 560);
  const sizes = ROW_SIZES;
  const pos = (f: number, k: number) => ({ x: pad + (W - pad - 10) * (k + 0.5) / sizes[f], y: ys[f] });
  const best = inp.best ?? null, chosen = inp.chosen ?? [], cur = inp.cur ?? 0;
  const links = inp.links ?? null;

  const X = (inp.cross ?? []).map((c) => {
    const f = c.sources[0][0], ks = c.sources.map((s) => s[1]);
    const to = [...new Set(ks.flatMap((k) => (links?.[f]?.[k]) ?? []))].sort((a, b) => a - b);
    const pts = ks.map((k) => pos(f, k).x).concat(to.map((t) => pos(f + 1, f === 2 ? 0 : t).x));
    return { f, ks, to, id: c.id ?? 0, p: { x: pts.reduce((a, b) => a + b, 0) / pts.length, y: (ys[f] + ys[f + 1]) / 2 } };
  });
  const crossOf = (f: number, k: number) => X.findIndex((c) => c.f === f && c.ks.includes(k));

  const seg = new Map<string, LairSegment>();   // one line per pair of points, lit / walked if any route through it is
  const addSeg = (a: { x: number; y: number }, b: { x: number; y: number }, lit: boolean, walked: boolean) => {
    const key = [a.x, a.y, b.x, b.y].join();
    const s = seg.get(key) ?? { x1: a.x, y1: a.y, x2: b.x, y2: b.y, lit: false, walked: false };
    s.lit = s.lit || lit; s.walked = s.walked || walked; seg.set(key, s);
  };
  if (links) for (let f = 0; f < 3; f++) (links[f] ?? []).forEach((to, k) => to.forEach((j) => {
    const a = pos(f, k), b = pos(f + 1, f === 2 ? 0 : j);
    const lit = !!best && best[f] === k && (f === 2 || best[f + 1] === j) && f >= cur - 1;
    const walked = chosen[f] === k && (f === 2 || chosen[f + 1] === j);
    const ci = crossOf(f, k), c = ci >= 0 && X[ci].to.includes(j) ? X[ci] : null;
    if (!c) { addSeg(a, b, lit, walked); return; }
    addSeg(a, c.p, !!best && best[f] === k && c.to.includes(best[f + 1]) && f >= cur - 1, chosen[f] === k && c.to.includes(chosen[f + 1] as number));
    addSeg(c.p, b, !!best && c.ks.includes(best[f]) && best[f + 1] === j && f >= cur - 1, c.ks.includes(chosen[f] as number) && chosen[f + 1] === j);
  }));
  // a crossroads whose way on is not known yet still shows the line into it from every fight that feeds it
  for (const c of X) for (const k of c.ks) {
    const a = pos(c.f, k);
    if (![...seg.values()].some((g) => g.x1 === a.x && g.y1 === a.y && g.x2 === c.p.x && g.y2 === c.p.y)) addSeg(a, c.p, false, false);
  }
  const segments = [...seg.values()].sort((u, v) => Number(u.lit || u.walked) - Number(v.lit || v.walked));

  // encounters: before a crossroads, after it, or between two fights
  const marks: LairMark[] = [], placed = new Set<string>();
  const place = (kind: string | null, m: { x: number; y: number }, edge: LairMark['edge']) => {
    const key = (kind ?? '-') + Math.round(m.x) + ',' + Math.round(m.y);
    if (placed.has(key)) return;
    placed.add(key); marks.push({ x: m.x, y: m.y, kind, edge });
  };
  const mid = (a: { x: number; y: number }, b: { x: number; y: number }) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
  for (const e of inp.events ?? []) {
    const k = e.k ?? e.ks?.[0]; if (k == null) continue;
    const a = pos(e.f, k), ci = e.cross != null ? e.cross : crossOf(e.f, k), c = X[ci];
    if (e.j == null) { if (!c) continue; place(e.kind, mid(a, c.p), { f: e.f, k, j: null }); continue; }
    const b = pos(e.f + 1, e.f === 2 ? 0 : e.j), via = e.cross != null || (c && c.to.includes(e.j)) ? c : null;
    place(e.kind, via ? mid(via.p, b) : mid(a, b), { f: e.f, k, j: e.j });
  }
  if (o.slots && links) {
    // an empty mark on every connection that has none yet, at the same spot an encounter would be drawn
    for (let f = 0; f < 3; f++) (links[f] ?? []).forEach((to, k) => {
      const a = pos(f, k), ci = crossOf(f, k), c = ci >= 0 ? X[ci] : null;
      if (c && !marks.some((m) => m.edge.f === f && m.edge.k === k && m.edge.j === null)) place(null, mid(a, c.p), { f, k, j: null });
      to.forEach((j) => {
        const b = pos(f + 1, f === 2 ? 0 : j), via = c && c.to.includes(j) ? c : null;
        if (!marks.some((m) => m.edge.f === f && m.edge.k === k && m.edge.j === (f === 2 ? 0 : j))) place(null, via ? mid(via.p, b) : mid(a, b), { f, k, j: f === 2 ? 0 : j });
      });
    });
  }

  const nodes: LairNode[] = [];
  for (let f = 0; f < 4; f++) for (let k = 0; k < sizes[f]; k++) {
    const p = pos(f, k), t = f === 3 ? null : inp.types?.[f]?.[k] ?? null;
    const taken = chosen[f] === k;
    nodes.push({ f, k, x: p.x, y: p.y, type: t || null, best: !!best && best[f] === k && f >= cur - 1, taken, gone: f < cur && chosen[f] != null && !taken });
  }
  return { W, H, ys, nodes, segments, crosses: X.map((c, i) => ({ x: c.p.x, y: c.p.y, f: c.f, ks: c.ks, to: c.to, id: inp.cross[i].id ?? i })), marks };
}
