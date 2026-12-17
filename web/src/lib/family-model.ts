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
 *
 * Generation bands and estimated birth years come from `tree-layout.ts`.
 */

import { estimateBirthYears, generationBands, type LineagePerson } from "./tree-layout.ts";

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
  | "parents"
  | "ancestors"
  | "siblings"
  | "isolate"
  | "children"
  | "descendants";

export interface PersonItemData {
  key: string;
  name: string;
  sex: Sex | "unknown";
  lifespan: string;
  /** Generation band: 0 is born 2010-2030, -1 their parents, and so on. */
  generation: number;
  /** Recorded birth year, or an estimate from relatives (see `estimated`). */
  birthYear: number;
  estimated: boolean;
  /** Absolute layout only: "b. c. 1934 (estimated)", else "". */
  estimateNote: string;
  /** Absolute layout only: pixels this card sits below the couple's oldest member. */
  yOffset: number;
  hasParents: boolean;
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
  const lineage: LineagePerson[] = raw.map((person) => ({
    id: person.id,
    year: person.year,
    parents: parentsOf.get(person.id) ?? [],
    spouses: spousesOf.get(person.id) ?? [],
  }));
  const generations = generationBands(lineage);
  const birthYears = estimateBirthYears(lineage, generations);

  const persons = new Map<string, PersonItemData>();
  for (const person of raw) {
    persons.set(person.id, {
      key: person.id,
      name: person.label.replace(YEAR_SUFFIX, ""),
      sex: person.sex ?? "unknown",
      lifespan: lifespan(person.year, person.deathYear),
      generation: generations.get(person.id) ?? 0,
      birthYear: birthYears.get(person.id)?.year ?? 0,
      estimated: birthYears.get(person.id)?.estimated ?? true,
      estimateNote: "",
      yOffset: 0,
      hasParents: parentsOf.has(person.id),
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

/** Mother and father only. */
export function parentsWalk(index: FamilyIndex, id: string): Set<string> {
  return new Set(index.parentsOf.get(id) ?? []);
}

/**
 * Every direct ancestor up every line: parents, grandparents, and so on.
 * No siblings, no other spouses of an ancestor, no other relatives.
 */
export function ancestorsWalk(index: FamilyIndex, id: string): Set<string> {
  return reach(id, index.parentsOf);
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
  if (action === "parents") return parentsWalk(index, person);
  if (action === "ancestors") return ancestorsWalk(index, person);
  if (action === "siblings") return new Set(index.siblingsOf.get(person) ?? []);
  if (action === "children") return childrenWalk(index, person);
  return descendantsWalk(index, person);
}

function hopsFor(index: FamilyIndex, person: string, action: Exclude<CardAction, "isolate">): string[] {
  if (action === "parents" || action === "ancestors") return index.parentsOf.get(person) ?? [];
  if (action === "siblings") return index.siblingsOf.get(person) ?? [];
  return index.childrenOf.get(person) ?? [];
}

/**
 * One-shot add or remove. If the next hop is hidden (siblings: any sibling
 * hidden; children/descendants: any immediate child hidden; parents/ancestors:
 * either parent hidden), union the walk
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
