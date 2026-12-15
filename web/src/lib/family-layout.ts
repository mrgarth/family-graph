/** Pixel size of a person node. Width is fixed so names stay readable at zoom 1. */
export function nodeBox(label: string): { w: number; h: number } {
  const w = 176;
  // Conservative for 12px Source Serif: fewer characters per line than a typical measure,
  // so the box is tall enough when Cytoscape wraps the label.
  const lines = Math.min(3, Math.max(1, Math.ceil(label.length / 18)));
  return { w, h: 16 + lines * 18 };
}

export type FamilyPosition = { x: number; y: number };

const GAP_X = 28;
const YEAR_PX = 4;
const UNDATED_GAP = 25;

type LayoutNode = { id: string; label: string; year?: number };
type LayoutEdge = { source: string; target: string; label?: string };

/** Parent-to-child edges. Sibling and spouse links do not choose a row. */
function isParentToChild(label: string | undefined): boolean {
  if (!label) return false;
  const name = label.trim().toLowerCase();
  return (
    name === "parent" ||
    name === "parent of" ||
    name === "father" ||
    name === "father of" ||
    name === "mother" ||
    name === "mother of"
  );
}

/**
 * A birth year for every person. A missing year is 25 years before the
 * earliest dated child, or 25 years after the latest dated parent. Someone
 * with neither sits on the earliest dated line.
 */
function yearsFor(nodes: LayoutNode[], edges: LayoutEdge[]): Map<string, number> {
  const year = new Map<string, number | undefined>();
  for (const node of nodes) year.set(node.id, node.year);

  const kidsOf = new Map<string, string[]>();
  const parentsOf = new Map<string, string[]>();
  for (const node of nodes) {
    kidsOf.set(node.id, []);
    parentsOf.set(node.id, []);
  }
  for (const edge of edges) {
    if (!isParentToChild(edge.label)) continue;
    if (!kidsOf.has(edge.source) || !parentsOf.has(edge.target)) continue;
    kidsOf.get(edge.source)!.push(edge.target);
    parentsOf.get(edge.target)!.push(edge.source);
  }

  let guard = nodes.length + 2;
  let progressed = true;
  while (progressed && guard > 0) {
    progressed = false;
    guard -= 1;
    for (const node of nodes) {
      if (year.get(node.id) !== undefined) continue;
      const childYears = (kidsOf.get(node.id) ?? []).flatMap((id) => {
        const value = year.get(id);
        return value === undefined ? [] : [value];
      });
      const parentYears = (parentsOf.get(node.id) ?? []).flatMap((id) => {
        const value = year.get(id);
        return value === undefined ? [] : [value];
      });
      let next: number | undefined;
      if (childYears.length > 0) next = Math.min(...childYears) - UNDATED_GAP;
      else if (parentYears.length > 0) next = Math.max(...parentYears) + UNDATED_GAP;
      if (next === undefined) continue;
      year.set(node.id, next);
      progressed = true;
    }
  }

  const dated = [...year.values()].filter((value): value is number => value !== undefined);
  const earliest = dated.length > 0 ? Math.min(...dated) : 0;
  const placed = new Map<string, number>();
  for (const node of nodes) placed.set(node.id, year.get(node.id) ?? earliest);
  return placed;
}

/**
 * Layered layout. Y is the birth year, so empty decades stay empty.
 * A parent is centered over their children. People whose boxes would
 * overlap vertically are moved sideways.
 */
export function layoutFamily(nodes: LayoutNode[], edges: LayoutEdge[]): Map<string, FamilyPosition> {
  const boxes = new Map(nodes.map((node) => [node.id, nodeBox(node.label)]));
  const labels = new Map(nodes.map((node) => [node.id, node.label]));
  const years = yearsFor(nodes, edges);
  const earliest = nodes.reduce((min, node) => Math.min(min, years.get(node.id) ?? min), Number.POSITIVE_INFINITY);
  const origin = Number.isFinite(earliest) ? earliest : 0;
  const yOf = (id: string) => ((years.get(id) ?? origin) - origin) * YEAR_PX;

  const children = new Map<string, string[]>();
  for (const node of nodes) children.set(node.id, []);
  for (const edge of edges) {
    if (!isParentToChild(edge.label)) continue;
    if (!children.has(edge.source) || !children.has(edge.target)) continue;
    const list = children.get(edge.source)!;
    if (!list.includes(edge.target)) list.push(edge.target);
  }

  const positions = new Map<string, FamilyPosition>();
  const byYear = new Map<number, string[]>();
  for (const node of nodes) {
    const year = years.get(node.id) ?? origin;
    const list = byYear.get(year) ?? [];
    list.push(node.id);
    byYear.set(year, list);
  }

  const place = (ids: string[], ideal: Map<string, number>) => {
    const sorted = [...ids].sort((a, b) => {
      const delta = (ideal.get(a) ?? 0) - (ideal.get(b) ?? 0);
      if (delta !== 0) return delta;
      const yearDelta = (years.get(a) ?? 0) - (years.get(b) ?? 0);
      if (yearDelta !== 0) return yearDelta;
      return (labels.get(a) ?? "").localeCompare(labels.get(b) ?? "");
    });
    const xs: number[] = [];
    let previousRight = Number.NEGATIVE_INFINITY;
    for (const id of sorted) {
      const width = boxes.get(id)?.w ?? 0;
      const wanted = ideal.get(id) ?? 0;
      const minCenter = Number.isFinite(previousRight) ? previousRight + GAP_X + width / 2 : wanted;
      const x = Math.max(wanted, minCenter);
      xs.push(x);
      previousRight = x + width / 2;
    }
    if (sorted.length > 0) {
      const idealMean = sorted.reduce((sum, id) => sum + (ideal.get(id) ?? 0), 0) / sorted.length;
      const placedMean = xs.reduce((sum, x) => sum + x, 0) / xs.length;
      const shift = idealMean - placedMean;
      for (let index = 0; index < sorted.length; index += 1) xs[index] += shift;
    }
    return { sorted, xs };
  };

  const yearsDescending = [...byYear.keys()].sort((left, right) => right - left);
  for (const year of yearsDescending) {
    const ids = byYear.get(year) ?? [];
    const ideal = new Map<string, number>();
    for (const id of ids) {
      const kidXs = (children.get(id) ?? [])
        .map((kid) => positions.get(kid)?.x)
        .filter((x): x is number => x !== undefined);
      const mean = kidXs.length === 0 ? 0 : kidXs.reduce((sum, x) => sum + x, 0) / kidXs.length;
      ideal.set(id, mean);
    }
    const row = place(ids, ideal);
    row.sorted.forEach((id, index) => {
      positions.set(id, { x: row.xs[index], y: yOf(id) });
    });
  }

  separateOverlaps(positions, boxes);
  recenterParents(positions, children, years);
  separateOverlaps(positions, boxes);
  return positions;
}

function recenterParents(
  positions: Map<string, FamilyPosition>,
  children: Map<string, string[]>,
  years: Map<string, number>,
) {
  const ids = [...positions.keys()].sort((left, right) => (years.get(right) ?? 0) - (years.get(left) ?? 0));
  for (const id of ids) {
    const kidXs = (children.get(id) ?? [])
      .map((kid) => positions.get(kid)?.x)
      .filter((x): x is number => x !== undefined);
    if (kidXs.length === 0) continue;
    const mean = kidXs.reduce((sum, x) => sum + x, 0) / kidXs.length;
    const pos = positions.get(id);
    if (!pos) continue;
    positions.set(id, { x: mean, y: pos.y });
  }
}

function separateOverlaps(
  positions: Map<string, FamilyPosition>,
  boxes: Map<string, { w: number; h: number }>,
) {
  const top = (id: string) => {
    const pos = positions.get(id)!;
    return pos.y - (boxes.get(id)?.h ?? 0) / 2;
  };
  const bottom = (id: string) => {
    const pos = positions.get(id)!;
    return pos.y + (boxes.get(id)?.h ?? 0) / 2;
  };
  const left = (id: string) => {
    const pos = positions.get(id)!;
    return pos.x - (boxes.get(id)?.w ?? 0) / 2;
  };
  const right = (id: string) => {
    const pos = positions.get(id)!;
    return pos.x + (boxes.get(id)?.w ?? 0) / 2;
  };
  const overlapsVertically = (a: string, b: string) => top(b) < bottom(a) + 8 && top(a) < bottom(b) + 8;

  const ids = [...positions.keys()].sort((a, b) => {
    const dy = positions.get(a)!.y - positions.get(b)!.y;
    if (Math.abs(dy) > 0.5) return dy;
    return positions.get(a)!.x - positions.get(b)!.x;
  });
  for (let index = 0; index < ids.length; index += 1) {
    const id = ids[index];
    let guard = ids.length + 1;
    let moved = true;
    while (moved && guard > 0) {
      moved = false;
      guard -= 1;
      for (let earlier = 0; earlier < index; earlier += 1) {
        const other = ids[earlier];
        if (!overlapsVertically(other, id)) continue;
        const needed = right(other) + GAP_X;
        if (left(id) >= needed) continue;
        const pos = positions.get(id)!;
        positions.set(id, { x: pos.x + (needed - left(id)), y: pos.y });
        moved = true;
      }
    }
  }
}
