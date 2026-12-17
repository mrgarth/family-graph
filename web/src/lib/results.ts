export type Cell = {
  type: "uri" | "literal" | "bnode";
  value: string;
  label: string;
  datatype?: string;
  lang?: string;
};

export type SparqlResult =
  | { kind: "select"; variables: string[]; rows: Record<string, Cell>[] }
  | { kind: "ask"; boolean: boolean }
  | { kind: "construct"; triples: { s: Cell; p: Cell; o: Cell }[] }
  | { kind: "error"; error: string };

export type Candidate = { id: string; label: string; birthYear: number | null };

export type Mention = {
  text: string;
  kind: "person" | "surname";
  method: "exact" | "nickname" | "fuzzy" | "chosen";
  score: number;
  year: number | null;
  candidates: Candidate[];
  resolved: string | null;
  ambiguous: boolean;
};

export type Attempt = { sparql: string; why: string; error: string | null; rows: number | null; notes: string[] };

export type AskResponse = {
  status: "answered" | "unanswered" | "ambiguous" | "no_model" | "error";
  question: string;
  resolution: { mentions: Mention[]; people: string[]; surnames: string[]; ambiguous: boolean };
  attempts: Attempt[];
  path: "sparql" | "subgraph" | "none" | null;
  sparql: string | null;
  result: (SparqlResult & { notes?: string[]; limit?: number | null }) | null;
  subgraph: { triples: number; hops: number | null; turtle: string } | null;
  answer: string | null;
  model: string | null;
  prompt: { system: string; user: string } | null;
  clarify?: { mention: string; message: string; candidates: Candidate[] };
  error?: string;
  seconds?: number;
  links?: PersonLinkLite[];
};

export type PersonLinkLite = {
  id: string;
  label: string;
  sex?: "male" | "female" | null;
  year?: number | null;
  deathYear?: number | null;
  father?: string | null;
  mother?: string | null;
  spouses?: string[];
  siblings?: string[];
};

export type Stats = {
  people: number;
  marriages: number;
  baseTriples: number;
  editTriples: number;
  retractions: number;
  derivedTriples: number;
  triples: number;
  empty: boolean;
  hasBase: boolean;
  dataDir: string;
  model?: string | null;
  provider?: string;
};

export type Violation = { focus: string; focusLabel: string; path: string | null; value: string | null; message: string; text: string };

export type ModelSettings = {
  provider: "anthropic" | "openai";
  model: string;
  baseUrl: string;
  keySet: boolean;
  keyMasked: string;
  ready: boolean;
};

export type GraphNode = { id: string; label: string; year?: number };
export type GraphEdge = { id: string; source: string; target: string; label: string };

const HEADERS: Record<string, string> = {
  personLabel: "Person",
  relativeLabel: "Relative",
  relationLabel: "Relation",
  childLabel: "Child",
  parentLabel: "Parent",
  label: "Name",
  sex: "Sex",
  birthDate: "Born",
  birthDatePhrase: "Born",
  birthPlace: "Birth place",
  birthYear: "Birth year",
  deathDate: "Died",
  deathDatePhrase: "Died",
  deathPlace: "Death place",
  deathYear: "Death year",
  father: "Father",
  mother: "Mother",
  spouse: "Spouse",
  place: "Place",
  year: "Year",
  relation: "Relation",
};

export function columnHeader(name: string): string {
  if (HEADERS[name]) return HEADERS[name];
  const stripped = name.replace(/Label$/, "");
  return stripped.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/^./, (c) => c.toUpperCase());
}

export function visibleVariables(variables: string[]): string[] {
  return variables.filter((name) => !variables.includes(`${name}Label`));
}

export function toGraph(result: SparqlResult): { nodes: GraphNode[]; edges: GraphEdge[] } | null {
  if (result.kind === "error" || result.kind === "ask") return null;
  if (result.kind === "construct") {
    return build(
      result.triples
        .filter((triple) => triple.s.type === "uri" && triple.o.type === "uri")
        .map((triple) => ({
          source: triple.s,
          target: triple.o,
          label: triple.p.label || "link",
        })),
    );
  }
  if (result.rows.length === 0) return null;
  const variables = result.variables;
  if (variables.includes("parent") && variables.includes("child")) {
    return build(
      result.rows
        .filter((row) => row.parent?.type === "uri" && row.child?.type === "uri")
        .map((row) => ({
          source: row.parent,
          target: row.child,
          label: row.linkLabel?.label || row.link?.label || "parent",
          sourceYear: yearOf(row.parentBirthYear, row.parent.label),
          targetYear: yearOf(row.childBirthYear, row.child.label),
        })),
    );
  }
  if (variables.includes("person") && variables.includes("relative")) {
    return build(
      result.rows
        .filter((row) => row.person?.type === "uri" && row.relative?.type === "uri")
        .map((row) => ({
          source: row.person,
          target: row.relative,
          label: row.relationLabel?.label || row.relation?.label || "related",
        })),
    );
  }
  if (variables.includes("person") && !variables.includes("parent") && !variables.includes("child")) {
    const nodes = new Map<string, GraphNode>();
    for (const row of result.rows) {
      const person = row.person;
      if (person?.type !== "uri") continue;
      remember(nodes, person, yearOf(row.personBirthYear, person.label));
    }
    if (nodes.size === 0) return null;
    return { nodes: [...nodes.values()], edges: [] };
  }
  const uriVars = variables.filter((name) =>
    result.rows.some((row) => row[name]?.type === "uri" && row[name].value.includes("/id/")),
  );
  if (uriVars.length >= 2) {
    const [source, target] = uriVars;
    return build(
      result.rows
        .filter((row) => row[source]?.type === "uri" && row[target]?.type === "uri")
        .map((row) => ({
          source: row[source],
          target: row[target],
          label: row.relationLabel?.label || row.relation?.label || "",
        })),
    );
  }
  return null;
}

const YEAR_IN_LABEL = /\((\d{4})\)\s*$/;

function yearFromLabel(label: string): number | undefined {
  const match = YEAR_IN_LABEL.exec(label);
  if (!match) return undefined;
  return Number(match[1]);
}

function yearOf(cell: Cell | undefined, label: string): number | undefined {
  if (cell?.type === "literal" && /^-?\d+$/.test(cell.value)) {
    const year = Number(cell.value);
    if (year >= 1000 && year <= 2100) return year;
  }
  return yearFromLabel(label);
}

function remember(nodes: Map<string, GraphNode>, cell: Cell, year: number | undefined) {
  const resolved = year ?? yearFromLabel(cell.label);
  const existing = nodes.get(cell.value);
  if (!existing) {
    const node: GraphNode = { id: cell.value, label: cell.label };
    if (resolved !== undefined) node.year = resolved;
    nodes.set(cell.value, node);
    return;
  }
  if (existing.year === undefined && resolved !== undefined) existing.year = resolved;
}

function build(
  pairs: { source: Cell; target: Cell; label: string; sourceYear?: number; targetYear?: number }[],
): { nodes: GraphNode[]; edges: GraphEdge[] } | null {
  const nodes = new Map<string, GraphNode>();
  const edges: GraphEdge[] = [];
  const seen = new Set<string>();
  for (const pair of pairs) {
    remember(nodes, pair.source, pair.sourceYear);
    remember(nodes, pair.target, pair.targetYear);
    const id = `${pair.source.value}->${pair.target.value}:${pair.label}`;
    if (seen.has(id)) continue;
    seen.add(id);
    edges.push({ id, source: pair.source.value, target: pair.target.value, label: pair.label });
  }
  if (edges.length === 0) return null;
  return { nodes: [...nodes.values()], edges };
}

export function prefersText(result: SparqlResult): boolean {
  if (result.kind === "ask") return true;
  if (result.kind !== "select") return false;
  if (result.rows.length === 1 && result.variables.length === 1) {
    const cell = result.rows[0][result.variables[0]];
    return cell?.type === "literal";
  }
  if (result.rows.length === 1 && result.variables.includes("label") && (result.variables.includes("birthDate") || result.variables.includes("birthDatePhrase"))) {
    return true;
  }
  if (
    result.rows.length <= 1 &&
    result.variables.some((name) => ["birthDate", "birthDatePhrase", "deathDate", "deathDatePhrase", "father", "sex"].includes(name))
  ) {
    return true;
  }
  return false;
}
