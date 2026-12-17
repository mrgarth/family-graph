/**
 * Vertical placement for the family tree, in plain functions (no GoJS), so it
 * can be tested on its own.
 *
 *  - `generationBands`: one generation number per person, anchored at the
 *    present. Band 0 is the generation born 2010-2030; parents are one band
 *    up (-1), children one band down (+1), spouses share a band.
 *  - `estimateBirthYears`: a birth year for everyone, marking guesses.
 *  - `yForYear`: the fixed year-to-pixel scale of the Absolute layout.
 *  - `resolveOverlaps`: nudges boxes sideways so none overlap.
 */

/** The anchor band: people born in these years are generation 0. */
export const PRESENT_FIRST_YEAR = 2010;
export const PRESENT_LAST_YEAR = 2030;
/** Years per generation, for year-only fallbacks and estimated birth years. */
export const GENERATION_YEARS = 28;
/** Absolute layout scale. Constant, so a year is always at the same height. */
export const PIXELS_PER_YEAR = 6;
/** The year drawn at y = 0 in the Absolute layout. */
export const YEAR_ORIGIN = 2000;

const PRESENT_MIDDLE = (PRESENT_FIRST_YEAR + PRESENT_LAST_YEAR) / 2;

export interface LineagePerson {
  id: string;
  year?: number | null;
  parents: readonly string[];
  spouses: readonly string[];
}

export type LayoutMode = "generations" | "absolute";

/** Year-only band: 2006-2033 is 0, 1978-2005 is -1, and so on. */
export function bandForYear(year: number): number {
  return Math.round((year - PRESENT_MIDDLE) / GENERATION_YEARS) || 0;
}

function isPresent(year: number | null | undefined): year is number {
  return typeof year === "number" && year >= PRESENT_FIRST_YEAR && year <= PRESENT_LAST_YEAR;
}

interface Links {
  ids: string[];
  parents: Map<string, string[]>;
  children: Map<string, string[]>;
  spouses: Map<string, string[]>;
  year: Map<string, number | undefined>;
}

function linksOf(people: readonly LineagePerson[]): Links {
  const ids = people.map((person) => person.id);
  const known = new Set(ids);
  const parents = new Map<string, string[]>(ids.map((id) => [id, []]));
  const children = new Map<string, string[]>(ids.map((id) => [id, []]));
  const spouses = new Map<string, string[]>(ids.map((id) => [id, []]));
  const year = new Map<string, number | undefined>();
  const add = (map: Map<string, string[]>, key: string, value: string) => {
    const list = map.get(key)!;
    if (!list.includes(value)) list.push(value);
  };
  for (const person of people) {
    year.set(person.id, typeof person.year === "number" ? person.year : undefined);
    for (const parent of person.parents) {
      if (!known.has(parent) || parent === person.id) continue;
      add(parents, person.id, parent);
      add(children, parent, person.id);
    }
    for (const spouse of person.spouses) {
      if (!known.has(spouse) || spouse === person.id) continue;
      add(spouses, person.id, spouse);
      add(spouses, spouse, person.id);
    }
  }
  return { ids, parents, children, spouses, year };
}

/**
 * Breadth-first from `start`: parents one band up, children one down,
 * spouses level. The first band a person receives is kept.
 */
function propagate(links: Links, band: Map<string, number>, start: string[]): string[] {
  const reached = [...start];
  const queue = [...start];
  for (let head = 0; head < queue.length; head += 1) {
    const id = queue[head];
    const here = band.get(id)!;
    const visit = (other: string, value: number) => {
      if (band.has(other)) return;
      band.set(other, value);
      queue.push(other);
      reached.push(other);
    };
    for (const parent of links.parents.get(id) ?? []) visit(parent, here - 1);
    for (const spouse of links.spouses.get(id) ?? []) visit(spouse, here);
    for (const child of links.children.get(id) ?? []) visit(child, here + 1);
  }
  return reached;
}

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  return sorted.length % 2 === 1 ? sorted[middle] : Math.round((sorted[middle - 1] + sorted[middle]) / 2);
}

/**
 * A generation band per person, counted from the present.
 *
 * 1. Everyone born 2010-2030 is band 0. From them, bands spread through the
 *    family: a parent is their child's band minus one, a spouse shares the
 *    band, a child is their parent's band plus one.
 * 2. A family group with nobody born 2010-2030 is counted the same way from
 *    one of its members, then shifted so its dated people sit as close as
 *    possible to the band their birth year suggests.
 * 3. Someone with no relatives at all uses their birth year (or band 0).
 * 4. Clean-up so the chart can draw: married people share the youngest of
 *    their bands, and every child is at least one band below each parent.
 */
export function generationBands(people: readonly LineagePerson[]): Map<string, number> {
  const links = linksOf(people);
  const band = new Map<string, number>();

  const seeds = links.ids.filter((id) => isPresent(links.year.get(id)));
  for (const id of seeds) band.set(id, 0);
  propagate(links, band, seeds);

  // Family groups not connected to anyone born 2010-2030.
  const byLatestBirth = [...links.ids].sort(
    (a, b) => (links.year.get(b) ?? Number.NEGATIVE_INFINITY) - (links.year.get(a) ?? Number.NEGATIVE_INFINITY),
  );
  for (const root of byLatestBirth) {
    if (band.has(root)) continue;
    const relative = new Map<string, number>([[root, 0]]);
    const group = propagate(links, relative, [root]);
    const shifts = group.flatMap((id) => {
      const year = links.year.get(id);
      return year === undefined ? [] : [bandForYear(year) - relative.get(id)!];
    });
    const shift = shifts.length > 0 ? median(shifts) : 0;
    for (const id of group) band.set(id, relative.get(id)! + shift);
  }

  repair(links, band);
  return band;
}

function repair(links: Links, band: Map<string, number>): void {
  // Spouse groups (a remarriage chain is one group, as it is one couple node).
  const groupOf = new Map<string, string[]>();
  for (const id of links.ids) {
    if (groupOf.has(id)) continue;
    const group: string[] = [];
    const stack = [id];
    while (stack.length > 0) {
      const current = stack.pop()!;
      if (groupOf.has(current)) continue;
      groupOf.set(current, group);
      group.push(current);
      stack.push(...(links.spouses.get(current) ?? []));
    }
  }
  const groups = [...new Set(groupOf.values())];
  const limit = links.ids.length + 4; // bad data (someone their own ancestor) cannot loop forever
  for (let pass = 0; pass < limit; pass += 1) {
    let changed = false;
    for (const group of groups) {
      const youngest = Math.max(...group.map((id) => band.get(id)!));
      for (const id of group) {
        if (band.get(id)! !== youngest) {
          band.set(id, youngest);
          changed = true;
        }
      }
    }
    for (const id of links.ids) {
      for (const parent of links.parents.get(id) ?? []) {
        if (band.get(id)! <= band.get(parent)!) {
          band.set(id, band.get(parent)! + 1);
          changed = true;
        }
      }
    }
    if (!changed) break;
  }
}

export interface BirthYear {
  year: number;
  estimated: boolean;
}

/**
 * A birth year for everyone. Recorded years are kept. A missing year is
 * estimated, repeating until nothing changes: GENERATION_YEARS before the
 * earliest child, else after the latest parent, else a spouse's year. Anyone
 * still without one gets the middle year of their generation band.
 */
export function estimateBirthYears(
  people: readonly LineagePerson[],
  bands: ReadonlyMap<string, number> = generationBands(people),
): Map<string, BirthYear> {
  const links = linksOf(people);
  const result = new Map<string, BirthYear>();
  for (const id of links.ids) {
    const year = links.year.get(id);
    if (year !== undefined) result.set(id, { year, estimated: false });
  }
  const yearsOf = (ids: readonly string[]) => ids.flatMap((id) => (result.has(id) ? [result.get(id)!.year] : []));

  for (let pass = 0; pass < links.ids.length + 1; pass += 1) {
    const found = new Map<string, number>();
    for (const id of links.ids) {
      if (result.has(id)) continue;
      const children = yearsOf(links.children.get(id) ?? []);
      const parents = yearsOf(links.parents.get(id) ?? []);
      const spouses = yearsOf(links.spouses.get(id) ?? []);
      if (children.length > 0) found.set(id, Math.min(...children) - GENERATION_YEARS);
      else if (parents.length > 0) found.set(id, Math.max(...parents) + GENERATION_YEARS);
      else if (spouses.length > 0) found.set(id, Math.round(spouses.reduce((a, b) => a + b, 0) / spouses.length));
    }
    if (found.size === 0) break;
    // One step per pass, so an estimate is always made from the nearest relative.
    for (const [id, year] of found) result.set(id, { year, estimated: true });
  }

  for (const id of links.ids) {
    if (result.has(id)) continue;
    result.set(id, { year: Math.round(PRESENT_MIDDLE + GENERATION_YEARS * (bands.get(id) ?? 0)), estimated: true });
  }
  return result;
}

/** The Absolute layout's y coordinate for a birth year. Older is higher (smaller y). */
export function yForYear(year: number): number {
  return (year - YEAR_ORIGIN) * PIXELS_PER_YEAR;
}

/** "c. 1934 (estimated)" style label for a guessed birth year. */
export function estimatedLabel(year: number): string {
  return `b. c. ${year} (estimated)`;
}

export interface Box {
  key: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

/**
 * Moves boxes right until no two overlap (`gapX` apart sideways, `gapY`
 * apart vertically). Boxes are
 * taken top to bottom, then left to right; each one moves only past boxes
 * already placed, so higher (older) boxes keep their place. Returns new x
 * values; y never changes.
 */
export function resolveOverlaps(boxes: readonly Box[], gapX = 24, gapY = 8): Map<string, number> {
  const order = [...boxes].sort((a, b) => a.y - b.y || a.x - b.x);
  const placed: Box[] = [];
  const xs = new Map<string, number>();
  for (const box of order) {
    const current = { ...box };
    let moved = true;
    let guard = order.length + 1;
    while (moved && guard > 0) {
      moved = false;
      guard -= 1;
      for (const other of placed) {
        const vertical = current.y < other.y + other.h + gapY && other.y < current.y + current.h + gapY;
        const horizontal = current.x < other.x + other.w + gapX && other.x < current.x + current.w + gapX;
        if (!vertical || !horizontal) continue;
        current.x = other.x + other.w + gapX;
        moved = true;
      }
    }
    placed.push(current);
    xs.set(box.key, current.x);
  }
  return xs;
}

/**
 * Space between a couple's cards and the union dot below them: more than the
 * two link end segments (18 px each), so a spouse link never doubles back.
 */
export const UNION_DROP = 40;

export interface Point {
  x: number;
  y: number;
}

/** A parent's card inside a couple node, relative to that node's top-left corner. */
export interface PortOffset {
  couple: string;
  union: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

/**
 * Union dot centres for the Absolute layout: centred under the parents' cards
 * and `UNION_DROP` below the lowest of them. Computed only from where each
 * couple is going (`corners`) and where each card sits inside its couple, so
 * nothing depends on where a couple was before the move. A family with one
 * recorded parent gets its dot straight under that parent.
 */
export function unionDotPositions(
  corners: ReadonlyMap<string, Point>,
  ports: readonly PortOffset[],
  drop = UNION_DROP,
): Map<string, Point> {
  const byUnion = new Map<string, { centers: number[]; bottom: number }>();
  for (const port of ports) {
    const corner = corners.get(port.couple);
    if (!corner) continue;
    const entry = byUnion.get(port.union) ?? { centers: [], bottom: Number.NEGATIVE_INFINITY };
    entry.centers.push(corner.x + port.x + port.w / 2);
    entry.bottom = Math.max(entry.bottom, corner.y + port.y + port.h);
    byUnion.set(port.union, entry);
  }
  const dots = new Map<string, Point>();
  for (const [union, { centers, bottom }] of byUnion) {
    dots.set(union, { x: centers.reduce((a, b) => a + b, 0) / centers.length, y: bottom + drop });
  }
  return dots;
}
