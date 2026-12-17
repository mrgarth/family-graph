"use client";

import dynamic from "next/dynamic";
import { Button } from "@/components/ui/button";
import { filterLine, type LineMode, type PersonLink } from "@/lib/line-filter";
import { columnHeader, prefersText, toGraph, visibleVariables, type Cell, type SparqlResult } from "@/lib/results";

const GraphView = dynamic(() => import("@/components/graph-view").then((mod) => mod.GraphView), {
  ssr: false,
});

export type View = "text" | "table" | "graph";

const FACT_FIELDS: [string, string][] = [
  ["label", "Name"],
  ["sex", "Sex"],
  ["birthDate", "Born"],
  ["birthDatePhrase", "Born"],
  ["birthPlace", "Birth place"],
  ["birthYear", "Birth year"],
  ["deathDate", "Died"],
  ["deathDatePhrase", "Died"],
  ["deathPlace", "Death place"],
  ["deathYear", "Death year"],
  ["father", "Father"],
  ["mother", "Mother"],
  ["spouse", "Spouse"],
];

export function preferredView(result: SparqlResult): View {
  if (result.kind === "error" || result.kind === "ask") return "text";
  const graph = toGraph(result);
  if (graph && result.kind === "construct") return "graph";
  if (prefersText(result)) return "text";
  return "table";
}

export function availableViews(result: SparqlResult, graphable: boolean): View[] {
  if (result.kind === "error" || result.kind === "ask") return ["text"];
  const views: View[] = [];
  if (prefersText(result)) views.push("text");
  if (result.kind === "select" || result.kind === "construct") views.push("table");
  if (graphable) views.push("graph");
  return views.length ? views : ["table"];
}

const LINE_MODES: { id: LineMode; label: string }[] = [
  { id: "all", label: "No filter" },
  { id: "patrilineal", label: "Patrilineal" },
  { id: "matrilineal", label: "Matrilineal" },
];

export function ResultBody({
  result,
  view,
  graph,
  links,
  anchors,
  lineMode,
  onLineMode,
  showSiblings,
  onShowSiblings,
  onSelect,
}: {
  result: SparqlResult | null;
  view: View;
  graph: ReturnType<typeof toGraph>;
  links: PersonLink[];
  anchors: string[];
  lineMode: LineMode;
  onLineMode: (mode: LineMode) => void;
  showSiblings: boolean;
  onShowSiblings: (show: boolean) => void;
  onSelect: (label: string) => void;
}) {
  if (!result) {
    return (
      <p className="text-sm text-muted-foreground">
        Ask a question on the left, or write SPARQL below and run it.
      </p>
    );
  }
  if (result.kind === "error") {
    return (
      <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive" role="alert">
        {result.error}
      </p>
    );
  }
  if (result.kind === "ask") {
    return <p className="font-serif text-4xl">{result.boolean ? "Yes" : "No"}</p>;
  }
  if (view === "graph") {
    if (!graph) {
      return <p className="text-sm text-muted-foreground">This result has no person-to-person links to draw.</p>;
    }
    const drawn = filterLine(graph.nodes, graph.edges, links, lineMode, anchors, showSiblings);
    return (
      <div className="flex h-full min-h-[18rem] flex-col overflow-hidden">
        <p className="mb-2 shrink-0 text-xs text-muted-foreground">Drag to pan. Scroll to zoom. Click a person to ask who they are.</p>
        <div className="relative min-h-[16rem] flex-1 overflow-hidden rounded-lg ring-1 ring-foreground/10">
          <div className="absolute left-2 top-2 z-10 flex flex-col items-start gap-1">
            <div className="flex flex-wrap gap-1 rounded-lg bg-background/95 p-1 ring-1 ring-foreground/15" role="group" aria-label="Line filter">
              {LINE_MODES.map((mode) => (
                <Button
                  key={mode.id}
                  size="xs"
                  variant={lineMode === mode.id ? "default" : "ghost"}
                  aria-pressed={lineMode === mode.id}
                  onClick={() => onLineMode(mode.id)}
                >
                  {mode.label}
                </Button>
              ))}
            </div>
            <div className="rounded-lg bg-background/95 p-1 ring-1 ring-foreground/15">
              <Button
                size="xs"
                variant={showSiblings ? "default" : "ghost"}
                aria-pressed={showSiblings}
                aria-label="Show siblings"
                title="Show siblings of ancestors"
                onClick={() => onShowSiblings(!showSiblings)}
              >
                Siblings
              </Button>
            </div>
          </div>
          <div className="absolute inset-0">
            <GraphView nodes={drawn.nodes} edges={drawn.edges} onSelect={onSelect} />
          </div>
        </div>
      </div>
    );
  }
  if (view === "text" && result.kind === "select") {
    if (result.rows.length === 0) return <EmptyRows />;
    if (result.rows.length === 1) return <FactList row={result.rows[0]} variables={result.variables} />;
  }
  if (result.kind === "construct") {
    return (
      <TripleTable
        rows={result.triples.map((triple) => ({
          subject: triple.s,
          predicate: triple.p,
          object: triple.o,
        }))}
      />
    );
  }
  if (result.kind === "select") {
    if (result.rows.length === 0) return <EmptyRows />;
    return <SelectTable variables={visibleVariables(result.variables)} rows={result.rows} />;
  }
  return null;
}

function EmptyRows() {
  return <p className="text-sm text-muted-foreground">No rows matched this query.</p>;
}

function FactList({ row, variables }: { row: Record<string, Cell>; variables: string[] }) {
  const known = FACT_FIELDS.filter(([key]) => variables.includes(key) && row[key]);
  const rest = variables.filter((name) => !FACT_FIELDS.some(([key]) => key === name) && row[name]);
  if (known.length === 0 && variables.length === 1) {
    const only = row[variables[0]];
    return <p className="font-serif text-2xl">{only ? display(only) : "No value"}</p>;
  }
  return (
    <dl className="grid max-w-xl grid-cols-[8rem_1fr] gap-x-4 gap-y-2 text-sm">
      {known.map(([key, label]) => (
        <Fact key={key} label={label} cell={row[key]} />
      ))}
      {rest.map((name) => (
        <Fact key={name} label={columnHeader(name)} cell={row[name]} />
      ))}
    </dl>
  );
}

function Fact({ label, cell }: { label: string; cell?: Cell }) {
  if (!cell) return null;
  return (
    <>
      <dt className="text-muted-foreground">{label}</dt>
      <dd>{display(cell)}</dd>
    </>
  );
}

function SelectTable({ variables, rows }: { variables: string[]; rows: Record<string, Cell>[] }) {
  return (
    <div className="overflow-auto rounded-lg ring-1 ring-foreground/10">
      <table className="w-full border-collapse text-left text-sm">
        <thead className="bg-muted/70">
          <tr>
            {variables.map((name) => (
              <th key={name} className="px-3 py-2 font-medium">
                {columnHeader(name)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className="border-t border-border">
              {variables.map((name) => (
                <td key={name} className="px-3 py-2 align-top">
                  {row[name] ? display(row[name]) : <span className="text-muted-foreground">—</span>}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="border-t border-border px-3 py-2 text-xs text-muted-foreground">
        {rows.length} {rows.length === 1 ? "row" : "rows"}
      </p>
    </div>
  );
}

function TripleTable({ rows }: { rows: { subject: Cell; predicate: Cell; object: Cell }[] }) {
  if (rows.length === 0) return <EmptyRows />;
  return (
    <div className="overflow-auto rounded-lg ring-1 ring-foreground/10">
      <table className="w-full border-collapse text-left text-sm">
        <thead className="bg-muted/70">
          <tr>
            <th className="px-3 py-2 font-medium">Subject</th>
            <th className="px-3 py-2 font-medium">Predicate</th>
            <th className="px-3 py-2 font-medium">Object</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={index} className="border-t border-border">
              <td className="px-3 py-2">{display(row.subject)}</td>
              <td className="px-3 py-2">{display(row.predicate)}</td>
              <td className="px-3 py-2">{display(row.object)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function display(cell: Cell) {
  return (
    <span title={cell.type === "uri" ? cell.value : undefined} className="break-words">
      {cell.label || cell.value}
    </span>
  );
}
