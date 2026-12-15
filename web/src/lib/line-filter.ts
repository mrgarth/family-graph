import type { GraphEdge, GraphNode } from "./results";

export type PersonLink = {
  id: string;
  label: string;
  sex?: "male" | "female" | null;
  year?: number | null;
  father?: string | null;
  mother?: string | null;
  spouses?: string[];
  siblings?: string[];
};

export type LineMode = "all" | "patrilineal" | "matrilineal";

/**
 * Patrilineal keeps each man on the father walk, both of his parents, his
 * siblings, and his spouse. Matrilineal does the same along the mother walk.
 * The other spouse's parents stay out. No filter returns the query graph.
 * When siblings is false, collateral siblings are left out and only the
 * direct ancestors of the anchor remain.
 */
export function filterLine(
  nodes: GraphNode[],
  edges: GraphEdge[],
  links: PersonLink[],
  mode: LineMode,
  anchors: string[],
  siblings = true,
): { nodes: GraphNode[]; edges: GraphEdge[] } {
  if (mode === "all" || links.length === 0) {
    return siblings ? { nodes, edges } : ancestorsOnly(nodes, edges, anchors);
  }

  const byId = new Map(links.map((link) => [link.id, link]));
  const sex = mode === "patrilineal" ? "male" : "female";
  const chosenParent = (link: PersonLink) => (sex === "male" ? link.father : link.mother);
  const seeds = anchorIds(nodes, edges, byId, anchors);

  const line = new Set<string>();
  const seen = new Set<string>();
  const queue: { id: string; onLine: boolean }[] = seeds.map((id) => ({ id, onLine: false }));
  while (queue.length > 0) {
    const current = queue.pop();
    if (!current) continue;
    const link = byId.get(current.id);
    if (!link) continue;
    const include = current.onLine || link.sex === sex;
    if (seen.has(current.id)) {
      if (!include || line.has(current.id)) continue;
    } else {
      seen.add(current.id);
    }
    if (include) line.add(current.id);
    const next = chosenParent(link);
    if (next) queue.push({ id: next, onLine: true });
  }

  const keep = new Set<string>();
  const remember = (id: string | null | undefined) => {
    if (id && byId.has(id)) keep.add(id);
  };
  for (const id of seeds) remember(id);
  for (const id of line) {
    remember(id);
    const link = byId.get(id);
    if (!link) continue;
    remember(link.father);
    remember(link.mother);
    if (siblings) for (const sibling of link.siblings ?? []) remember(sibling);
    for (const spouse of link.spouses ?? []) remember(spouse);
  }

  const drawn: GraphEdge[] = [];
  const seenEdge = new Set<string>();
  const add = (source: string, target: string, label: string) => {
    if (!keep.has(source) || !keep.has(target) || source === target) return;
    const id = `${source}->${target}:${label}`;
    if (seenEdge.has(id)) return;
    seenEdge.add(id);
    drawn.push({ id, source, target, label });
  };
  const addEither = (left: string, right: string, label: string) => {
    const forward = `${left}->${right}:${label}`;
    const back = `${right}->${left}:${label}`;
    if (seenEdge.has(forward) || seenEdge.has(back)) return;
    add(left, right, label);
  };

  for (const id of line) {
    const link = byId.get(id);
    if (!link) continue;
    if (link.father) add(link.father, id, "father");
    if (link.mother) add(link.mother, id, "mother");
    if (siblings) {
      for (const sibling of link.siblings ?? []) {
        addEither(id, sibling, "sibling");
        if (link.father) add(link.father, sibling, "father");
        if (link.mother) add(link.mother, sibling, "mother");
      }
    }
    for (const spouse of link.spouses ?? []) addEither(id, spouse, "spouse");
  }
  for (const id of seeds) {
    if (line.has(id)) continue;
    const link = byId.get(id);
    const parent = link ? chosenParent(link) : undefined;
    if (link && parent) add(parent, id, sex === "male" ? "father" : "mother");
  }

  const original = new Map(nodes.map((node) => [node.id, node]));
  const nextNodes: GraphNode[] = [];
  for (const id of keep) {
    const link = byId.get(id);
    const existing = original.get(id);
    if (!link && !existing) continue;
    const node: GraphNode = { id, label: existing?.label || link?.label || id };
    const year = existing?.year ?? link?.year;
    if (typeof year === "number") node.year = year;
    nextNodes.push(node);
  }
  nextNodes.sort((left, right) => left.label.localeCompare(right.label));
  return { nodes: nextNodes, edges: drawn };
}

/** Keep the anchor and the parents above them. Collateral siblings drop out. */
function ancestorsOnly(
  nodes: GraphNode[],
  edges: GraphEdge[],
  anchors: string[],
): { nodes: GraphNode[]; edges: GraphEdge[] } {
  const named = anchors.filter((id) => nodes.some((node) => node.id === id));
  if (named.length === 0) {
    return { nodes, edges: edges.filter((edge) => !isSiblingLabel(edge.label)) };
  }
  const spine = new Set<string>();
  const seen = new Set<string>();
  const queue = [...named];
  while (queue.length > 0) {
    const id = queue.pop();
    if (!id || seen.has(id)) continue;
    seen.add(id);
    spine.add(id);
    for (const edge of edges) {
      if (edge.target === id && isParentLabel(edge.label)) queue.push(edge.source);
    }
  }
  return {
    nodes: nodes.filter((node) => spine.has(node.id)),
    edges: edges.filter(
      (edge) => spine.has(edge.source) && spine.has(edge.target) && !isSiblingLabel(edge.label),
    ),
  };
}

function isSiblingLabel(label: string | undefined): boolean {
  return (label ?? "").trim().toLowerCase() === "sibling";
}

function anchorIds(
  nodes: GraphNode[],
  edges: GraphEdge[],
  byId: Map<string, PersonLink>,
  anchors: string[],
): string[] {
  const named = anchors.filter((id) => byId.has(id));
  if (named.length > 0) return named;
  const parents = new Set(
    edges.filter((edge) => isParentLabel(edge.label)).map((edge) => edge.source),
  );
  const leaves = nodes.filter((node) => !parents.has(node.id)).map((node) => node.id);
  if (leaves.length > 0) return leaves;
  return nodes.map((node) => node.id);
}

function isParentLabel(label: string | undefined): boolean {
  if (!label) return false;
  const name = label.trim().toLowerCase();
  return name === "parent" || name === "father" || name === "mother" || name === "father of" || name === "mother of" || name === "parent of";
}
