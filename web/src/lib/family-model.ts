/**
 * Family-tree model for the Explore view.
 *
 * This file has no GoJS import, so it is safe to load during Next.js SSR and
 * can be tested in isolation. It does three things:
 *
 *  1. Types for the raw API payload and for the GoJS node and link data.
 *  2. `toGraphLinksModel` turns people into GraphLinksModel arrays, using one
 *     small "union" node per couple so a child hangs off both parents.
 *  3. `applyBranch` adds or removes one walk from a visible-person set.
 *     `computeVisibility` then marks which couples, unions, and links are shown.
 */

// ---------------------------------------------------------------------------
// Raw data (one row per person from GET /api/links)
// ---------------------------------------------------------------------------

export type Sex = "male" | "female";

export interface RawPerson {
  id: string;
  label: string;
  sex?: Sex | null;
  year?: number | null;
  deathYear?: number | null;
  father?: string | null;
  mother?: string | null;
  spouses?: string[];
  siblings?: string[];
}

export type RawFamilyData = RawPerson[];

// ---------------------------------------------------------------------------
// GoJS node and link data
// ---------------------------------------------------------------------------

/**
 * One person. These are the `itemArray` entries of a couple node, so each card
 * is its own GoJS port (`portId` is the person key) inside the couple.
 */
export type CardAction =
  | "patrilineal"
  | "matrilineal"
  | "siblings"
  | "isolate"
  | "children"
  | "descendants";

export interface PersonItemData {
  key: string;
  name: string;
  sex: Sex | "unknown";
  lifespan: string;
  generation: number;
  hasFather: boolean;
  hasMother: boolean;
  hasSiblings: boolean;
  hasChildren: boolean;
  shown: boolean;
}

/**
 * A couple, or a person on their own, drawn as one node so spouses are always
 * side by side. Someone married twice shares one node with both spouses.
 */
export interface CoupleNodeData {
  key: string;
  category: "couple";
  generation: number;
  members: PersonItemData[];
  shown: boolean;
}

/** The small dot below a couple. Children link out of it. */
export interface UnionNodeData {
  key: string;
  category: "union";
  generation: number;
  shown: boolean;
}

export type FamilyNodeData = CoupleNodeData | UnionNodeData;

/**
 * `spouse`: a person's card (fromPort) to a union dot.
 * `child`: a union dot to a child's card (toPort).
 * `person` is the person the link touches, used for visibility.
 */
export interface FamilyLinkData {
  from: string;
  to: string;
  fromPort: string;
  toPort: string;
  category: "spouse" | "child";
  person: string;
  union: string;
  shown: boolean;
}

/** Plain-object view of the family, used by visibility and by the diagram. */
export interface FamilyIndex {
  persons: Map<string, PersonItemData>;
  couples: CoupleNodeData[];
  coupleOf: Map<string, CoupleNodeData>;
  unions: { key: string; partners: string[]; children: string[] }[];
  parentsOf: Map<string, string[]>;
  childrenOf: Map<string, string[]>;
  spousesOf: Map<string, string[]>;
  fatherOf: Map<string, string>;
  motherOf: Map<string, string>;
  siblingsOf: Map<string, string[]>;
}

export interface FamilyModelData {
  nodeDataArray: FamilyNodeData[];
  linkDataArray: FamilyLinkData[];
  index: FamilyIndex;
}

// ---------------------------------------------------------------------------
// Raw data -> GraphLinksModel arrays
// ---------------------------------------------------------------------------

const YEAR_SUFFIX = /\s*\(\d{4}\)\s*$/;

function lifespan(birth?: number | null, death?: number | null): string {
  if (birth && death) return `${birth} – ${death}`;
  if (birth) return `b. ${birth}`;
  if (death) return `d. ${death}`;
  return "dates unknown";
}

function push<K, V>(map: Map<K, V[]>, key: K, value: V): void {
  const list = map.get(key);
  if (!list) map.set(key, [value]);
  else if (!list.includes(value)) list.push(value);
}

/** Spouse groups: people joined by a two-partner union, ordered so spouses touch. */
function groupSpouses(
  ids: string[],
  unions: { partners: string[] }[],
  sexOf: (id: string) => string,
): string[][] {
  const next = new Map<string, string[]>();
  for (const union of unions) {
    if (union.partners.length !== 2) continue;
    push(next, union.partners[0], union.partners[1]);
    push(next, union.partners[1], union.partners[0]);
  }
  const seen = new Set<string>();
  const groups: string[][] = [];
  for (const id of ids) {
    if (seen.has(id)) continue;
    const members: string[] = [];
    const stack = [id];
    while (stack.length > 0) {
      const current = stack.pop()!;
      if (seen.has(current)) continue;
      seen.add(current);
      members.push(current);
      stack.push(...(next.get(current) ?? []));
    }
    // Walk from an end so a chain (B - A - C) stays in order.
    const start = members.find((m) => (next.get(m)?.length ?? 0) <= 1) ?? members[0];
    const ordered: string[] = [];
    const visit = new Set<string>();
    const walk = [start];
    while (walk.length > 0) {
      const current = walk.pop()!;
      if (visit.has(current)) continue;
      visit.add(current);
      ordered.push(current);
      walk.push(...[...(next.get(current) ?? [])].reverse());
    }
    if (ordered.length === 2 && sexOf(ordered[0]) === "female" && sexOf(ordered[1]) === "male") ordered.reverse();
    groups.push(ordered);
  }
  return groups;
}

export function toGraphLinksModel(raw: RawFamilyData): FamilyModelData {
  const known = new Set(raw.map((person) => person.id));
  const parentsOf = new Map<string, string[]>();
  const childrenOf = new Map<string, string[]>();
  const spousesOf = new Map<string, string[]>();
  const fatherOf = new Map<string, string>();
  const motherOf = new Map<string, string>();
  const unionMap = new Map<string, { partners: string[]; children: string[] }>();

  const unionFor = (partners: string[]): { partners: string[]; children: string[] } => {
    const sorted = [...partners].sort();
    const key = `u:${sorted.join("|")}`;
    let union = unionMap.get(key);
    if (!union) {
      union = { partners: sorted, children: [] };
      unionMap.set(key, union);
    }
    return union;
  };

  for (const person of raw) {
    // Spouse pairs (recorded one way or both).
    for (const other of person.spouses ?? []) {
      if (other === person.id || !known.has(other)) continue;
      push(spousesOf, person.id, other);
      push(spousesOf, other, person.id);
      unionFor([person.id, other]);
    }
    // Parents: one union per distinct parent set.
    const father = person.father && known.has(person.father) && person.father !== person.id ? person.father : undefined;
    const mother = person.mother && known.has(person.mother) && person.mother !== person.id ? person.mother : undefined;
    if (father) fatherOf.set(person.id, father);
    if (mother) motherOf.set(person.id, mother);
    const parents = [father, mother].filter((id): id is string => !!id);
    if (parents.length > 0) {
      const union = unionFor(parents);
      if (!union.children.includes(person.id)) union.children.push(person.id);
      for (const parent of parents) {
        push(parentsOf, person.id, parent);
        push(childrenOf, parent, person.id);
      }
      if (parents.length === 2) {
        push(spousesOf, parents[0], parents[1]);
        push(spousesOf, parents[1], parents[0]);
      }
    }
  }

  const siblingsOf = siblingsFromParents(known, fatherOf, motherOf, childrenOf);

  const unions = [...unionMap.entries()].map(([key, union]) => ({ key, ...union }));
  const generations = assignGenerations(
    raw.map((person) => person.id),
    unions,
    parentsOf,
  );

  const persons = new Map<string, PersonItemData>();
  for (const person of raw) {
    persons.set(person.id, {
      key: person.id,
      name: person.label.replace(YEAR_SUFFIX, ""),
      sex: person.sex ?? "unknown",
      lifespan: lifespan(person.year, person.deathYear),
      generation: generations.get(person.id) ?? 0,
      hasFather: fatherOf.has(person.id),
      hasMother: motherOf.has(person.id),
      hasSiblings: (siblingsOf.get(person.id)?.length ?? 0) > 0,
      hasChildren: childrenOf.has(person.id),
      shown: true,
    });
  }

  const couples: CoupleNodeData[] = [];
  const coupleOf = new Map<string, CoupleNodeData>();
  const sexOf = (id: string) => persons.get(id)?.sex ?? "unknown";
  for (const group of groupSpouses(raw.map((p) => p.id), unions, sexOf)) {
    const couple: CoupleNodeData = {
      key: `c:${group.join("|")}`,
      category: "couple",
      generation: Math.max(...group.map((id) => generations.get(id) ?? 0)),
      members: group.map((id) => persons.get(id)!),
      shown: true,
    };
    couples.push(couple);
    for (const id of group) coupleOf.set(id, couple);
  }

  // A single-person union with no children carries no information.
  const kept = unions.filter((u) => u.partners.length > 1 || u.children.length > 0);
  const unionNodes: UnionNodeData[] = kept.map((union) => ({
    key: union.key,
    category: "union",
    generation: Math.max(...union.partners.map((id) => generations.get(id) ?? 0)),
    shown: true,
  }));

  const linkDataArray: FamilyLinkData[] = [];
  for (const union of kept) {
    for (const partner of union.partners) {
      linkDataArray.push({
        from: coupleOf.get(partner)!.key,
        to: union.key,
        fromPort: partner,
        toPort: "",
        category: "spouse",
        person: partner,
        union: union.key,
        shown: true,
      });
    }
    for (const child of union.children) {
      linkDataArray.push({
        from: union.key,
        to: coupleOf.get(child)!.key,
        fromPort: "",
        toPort: child,
        category: "child",
        person: child,
        union: union.key,
        shown: true,
      });
    }
  }

  return {
    nodeDataArray: [...couples, ...unionNodes],
    linkDataArray,
    index: {
      persons,
      couples,
      coupleOf,
      unions: kept,
      parentsOf,
      childrenOf,
      spousesOf,
      fatherOf,
      motherOf,
      siblingsOf,
    },
  };
}

/**
 * A generation number per person, so every generation sits on one row.
 * Forward pass: partners share the deeper generation, children sit one below.
 * Backward pass: a couple with no recorded parents moves down next to their
 * earliest child, so a short line does not float far above a long one.
 */
function assignGenerations(
  ids: string[],
  unions: { partners: string[]; children: string[] }[],
  parentsOf: Map<string, string[]>,
): Map<string, number> {
  const gen = new Map<string, number>(ids.map((id) => [id, 0]));
  const get = (id: string) => gen.get(id) ?? 0;
  const unionCount = new Map<string, number>();
  for (const union of unions) for (const p of union.partners) unionCount.set(p, (unionCount.get(p) ?? 0) + 1);

  const limit = ids.length * 4 + 8; // guards against cycles in bad data
  for (let pass = 0; pass < limit; pass += 1) {
    let changed = false;
    for (const union of unions) {
      const g = Math.max(...union.partners.map(get));
      for (const p of union.partners) {
        if (get(p) < g) {
          gen.set(p, g);
          changed = true;
        }
      }
      for (const c of union.children) {
        if (get(c) < g + 1) {
          gen.set(c, g + 1);
          changed = true;
        }
      }
    }
    for (const union of unions) {
      if (union.children.length === 0) continue;
      const free = union.partners.every((p) => !parentsOf.has(p) && unionCount.get(p) === 1);
      if (!free) continue;
      const target = Math.min(...union.children.map(get)) - 1;
      if (target > Math.max(...union.partners.map(get))) {
        for (const p of union.partners) gen.set(p, target);
        changed = true;
      }
    }
    if (!changed) break;
  }
  return gen;
}

function siblingsFromParents(
  known: ReadonlySet<string>,
  fatherOf: ReadonlyMap<string, string>,
  motherOf: ReadonlyMap<string, string>,
  childrenOf: ReadonlyMap<string, string[]>,
): Map<string, string[]> {
  const siblingsOf = new Map<string, string[]>();
  for (const id of known) {
    const parents = [fatherOf.get(id), motherOf.get(id)].filter((parent): parent is string => !!parent);
    const found: string[] = [];
    for (const parent of parents) {
      for (const child of childrenOf.get(parent) ?? []) {
        if (child !== id && !found.includes(child)) found.push(child);
      }
    }
    if (found.length > 0) siblingsOf.set(id, found);
  }
  return siblingsOf;
}

// ---------------------------------------------------------------------------
// Visibility: a set of people, plus one-shot add/remove walks
// ---------------------------------------------------------------------------

export interface Visibility {
  persons: Set<string>;
  unions: Set<string>;
  /** Couple nodes with at least one visible member. */
  couples: Set<string>;
}

function reach(start: string, next: Map<string, string[]>): Set<string> {
  const seen = new Set<string>();
  const stack = [...(next.get(start) ?? [])];
  while (stack.length > 0) {
    const id = stack.pop()!;
    if (seen.has(id) || id === start) continue;
    seen.add(id);
    stack.push(...(next.get(id) ?? []));
  }
  return seen;
}

/** Father, father's father, and so on. No spouses and no siblings. */
export function patrilineAncestors(index: FamilyIndex, id: string): Set<string> {
  return walkAncestors(id, (person) => index.fatherOf.get(person));
}

/** Mother, mother's mother, and so on. No spouses and no siblings. */
export function matrilineAncestors(index: FamilyIndex, id: string): Set<string> {
  return walkAncestors(id, (person) => index.motherOf.get(person));
}

/** Direct male ancestors of `id`, plus each man's spouses. No siblings. */
export function patrilineOf(index: FamilyIndex, id: string): Set<string> {
  return withSpouses(patrilineAncestors(index, id), index.spousesOf);
}

/** Direct female ancestors of `id`, plus each woman's spouses. No siblings. */
export function matrilineOf(index: FamilyIndex, id: string): Set<string> {
  return withSpouses(matrilineAncestors(index, id), index.spousesOf);
}

/** Immediate children plus this person's spouses. Not the children's spouses. */
export function childrenWalk(index: FamilyIndex, id: string): Set<string> {
  const walk = new Set<string>(index.childrenOf.get(id) ?? []);
  for (const spouse of index.spousesOf.get(id) ?? []) walk.add(spouse);
  walk.delete(id);
  return walk;
}

/** This person's spouses, all blood descendants, and spouses of those descendants. */
export function descendantsWalk(index: FamilyIndex, id: string): Set<string> {
  const walk = descendantCone(index, id);
  for (const spouse of index.spousesOf.get(id) ?? []) walk.add(spouse);
  walk.delete(id);
  return walk;
}

export function everyoneOf(index: FamilyIndex): Set<string> {
  return new Set(index.persons.keys());
}

function walkAncestors(start: string, next: (id: string) => string | undefined): Set<string> {
  const seen = new Set<string>();
  let current = next(start);
  while (current && !seen.has(current)) {
    seen.add(current);
    current = next(current);
  }
  return seen;
}

function withSpouses(people: ReadonlySet<string>, spousesOf: ReadonlyMap<string, string[]>): Set<string> {
  const seen = new Set(people);
  for (const id of people) {
    for (const spouse of spousesOf.get(id) ?? []) seen.add(spouse);
  }
  return seen;
}

/** Blood descendants plus the spouses of those descendants. */
export function descendantCone(index: FamilyIndex, id: string): Set<string> {
  const blood = reach(id, index.childrenOf);
  const cone = new Set(blood);
  for (const member of blood) {
    for (const spouse of index.spousesOf.get(member) ?? []) cone.add(spouse);
  }
  return cone;
}

function hopHidden(visible: ReadonlySet<string>, hops: readonly string[]): boolean {
  return hops.some((id) => !visible.has(id));
}

function walkFor(index: FamilyIndex, person: string, action: Exclude<CardAction, "isolate">): Set<string> {
  if (action === "patrilineal") return patrilineOf(index, person);
  if (action === "matrilineal") return matrilineOf(index, person);
  if (action === "siblings") return new Set(index.siblingsOf.get(person) ?? []);
  if (action === "children") return childrenWalk(index, person);
  return descendantsWalk(index, person);
}

function hopsFor(index: FamilyIndex, person: string, action: Exclude<CardAction, "isolate">): string[] {
  if (action === "patrilineal") return [index.fatherOf.get(person)].filter((id): id is string => !!id);
  if (action === "matrilineal") return [index.motherOf.get(person)].filter((id): id is string => !!id);
  if (action === "siblings") return index.siblingsOf.get(person) ?? [];
  return index.childrenOf.get(person) ?? [];
}

/**
 * One-shot add or remove. If the next hop is hidden (siblings: any sibling
 * hidden; children/descendants: any immediate child hidden), union the walk
 * into `visible`. Otherwise subtract it. The clicked person is never added
 * or removed. Isolate replaces the set with that person only.
 */
export function applyBranch(visible: Set<string>, index: FamilyIndex, person: string, action: CardAction): void {
  if (action === "isolate") {
    visible.clear();
    visible.add(person);
    return;
  }
  const hops = hopsFor(index, person, action);
  if (hops.length === 0) return;
  const walk = walkFor(index, person, action);
  walk.delete(person);
  if (hopHidden(visible, hops)) {
    for (const id of walk) visible.add(id);
  } else {
    for (const id of walk) visible.delete(id);
  }
}

/** Couples and unions shown for this set of visible people. */
export function computeVisibility(index: FamilyIndex, visible: ReadonlySet<string>): Visibility {
  const persons = new Set([...visible].filter((id) => index.persons.has(id)));
  const unions = new Set(
    index.unions.filter((union) => union.partners.every((id) => persons.has(id))).map((union) => union.key),
  );
  const couples = new Set(
    index.couples.filter((couple) => couple.members.some((member) => persons.has(member.key))).map((couple) => couple.key),
  );
  return { persons, unions, couples };
}
