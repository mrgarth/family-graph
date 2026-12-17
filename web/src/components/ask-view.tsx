"use client";

import { useEffect, useRef, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { availableViews, preferredView, ResultBody, type View } from "@/components/result-view";
import { api } from "@/lib/api";
import type { LineMode, PersonLink } from "@/lib/line-filter";
import { toGraph, type AskResponse, type Candidate, type SparqlResult, type Stats } from "@/lib/results";

const EXAMPLES = [
  "Who are Ada Quillfeather's second cousins?",
  "How is Robert Hazelgrove related to Brian Crumbleholme?",
  "Which of Thomas Quillfeather (1841)'s grandchildren were born in Fernhollow?",
  "Did anyone marry twice?",
  "Who is the oldest living descendant of Thomas Quillfeather born 1841?",
];

const STARTER = `PREFIX schema: <https://schema.org/>
PREFIX kin: <https://w3id.org/family-graph/kin/>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>

SELECT ?person ?label ?birthYear WHERE {
  ?person a schema:Person ;
          rdfs:label ?label .
  OPTIONAL { ?person kin:birthYear ?birthYear }
}
ORDER BY ?birthYear
LIMIT 50
`;

type Message = {
  id: number;
  role: "user" | "assistant";
  text: string;
  path?: AskResponse["path"];
  clarify?: { question: string; mention: string; candidates: Candidate[]; choices: Record<string, string> };
  examples?: string[];
  noModel?: boolean;
};

export function AskView({ stats, onOpenStatus }: { stats: Stats | null; onOpenStatus: () => void }) {
  const [messages, setMessages] = useState<Message[]>([
    {
      id: 0,
      role: "assistant",
      text: "Ask about the family in ordinary language. Each answer shows how it was found: the people recognised, the SPARQL the model wrote, every retry, and the rows it read.",
      examples: stats && !stats.empty ? EXAMPLES : undefined,
    },
  ]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState<"ask" | "query" | null>(null);
  const [trace, setTrace] = useState<AskResponse | null>(null);
  const [result, setResult] = useState<SparqlResult | null>(null);
  const [view, setView] = useState<View>("table");
  const [sparql, setSparql] = useState(STARTER);
  const [sparqlOpen, setSparqlOpen] = useState(false);
  const [links, setLinks] = useState<PersonLink[]>([]);
  const [lineMode, setLineMode] = useState<LineMode>("all");
  const [showSiblings, setShowSiblings] = useState(true);
  const bottom = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [messages, busy]);

  function push(message: Omit<Message, "id">) {
    setMessages((current) => [...current, { ...message, id: current.length + 1 }]);
  }

  function show(next: SparqlResult | null) {
    setResult(next);
    if (next) setView(preferredView(next));
  }

  async function ask(question: string, choices: Record<string, string> = {}, echo = true) {
    const text = question.trim();
    if (!text) return;
    setDraft("");
    if (echo) push({ role: "user", text });
    setBusy("ask");
    try {
      const body = await api<AskResponse>("/api/ask", { body: { question: text, choices } });
      setTrace(body);
      if (body.links) setLinks(body.links as PersonLink[]);
      if (body.status === "ambiguous" && body.clarify) {
        push({
          role: "assistant",
          text: body.clarify.message,
          clarify: { question: text, mention: body.clarify.mention, candidates: body.clarify.candidates, choices },
        });
        return;
      }
      if (body.status === "no_model") {
        push({ role: "assistant", text: body.error ?? "No model is configured.", noModel: true });
        return;
      }
      if (body.status === "error") {
        push({ role: "assistant", text: `The model call failed: ${body.error}` });
        return;
      }
      push({ role: "assistant", text: body.answer ?? "No answer.", path: body.path });
      if (body.sparql) setSparql(body.sparql);
      show(body.result ?? null);
    } catch (exc) {
      push({ role: "assistant", text: exc instanceof Error ? exc.message : "The question failed." });
    } finally {
      setBusy(null);
    }
  }

  async function runSparql() {
    setBusy("query");
    try {
      const body = await api<SparqlResult>("/api/sparql", { body: { query: sparql } });
      show(body);
    } catch (exc) {
      show({ kind: "error", error: exc instanceof Error ? exc.message : "The query failed." });
    } finally {
      setBusy(null);
    }
  }

  const graph = result ? toGraph(result) : null;
  const views = result ? availableViews(result, graph !== null) : [];

  return (
    <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-5">
      <section className="flex min-h-[28rem] flex-col border-b border-border lg:col-span-2 lg:min-h-0 lg:border-r lg:border-b-0">
        <div className="flex items-baseline justify-between px-4 pt-4 sm:px-5">
          <h2 className="font-serif text-lg">Ask</h2>
          <span className="text-xs text-muted-foreground">{stats?.model ?? "No model configured"}</span>
        </div>
        <div className="flex-1 space-y-3 overflow-y-auto px-4 py-3 sm:px-5">
          {messages.map((message) => (
            <article
              key={message.id}
              className={
                message.role === "user"
                  ? "ml-8 rounded-lg bg-primary px-3 py-2 text-sm text-primary-foreground"
                  : "mr-4 rounded-lg bg-card px-3 py-2 text-sm ring-1 ring-foreground/10"
              }
            >
              <p className="whitespace-pre-wrap">{message.text}</p>
              {message.role === "assistant" && message.path && message.path !== "none" ? (
                <Badge variant="outline" className="mt-2">
                  {message.path === "sparql" ? "answered by a SPARQL query" : "answered from the subgraph (fallback)"}
                </Badge>
              ) : null}
              {message.role === "assistant" && message.clarify ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {message.clarify.candidates.map((candidate) => (
                    <Button
                      key={candidate.id}
                      size="sm"
                      variant="outline"
                      onClick={() =>
                        void ask(
                          message.clarify!.question,
                          { ...message.clarify!.choices, [message.clarify!.mention]: candidate.id },
                          false,
                        )
                      }
                    >
                      {candidate.label}
                    </Button>
                  ))}
                </div>
              ) : null}
              {message.role === "assistant" && message.noModel ? (
                <Button size="sm" variant="outline" className="mt-2" onClick={onOpenStatus}>
                  Add an API key
                </Button>
              ) : null}
              {message.role === "assistant" && message.examples ? (
                <div className="mt-2 flex flex-col items-start gap-1.5">
                  {message.examples.map((example) => (
                    <button
                      key={example}
                      type="button"
                      className="text-left text-sm text-primary underline-offset-4 hover:underline"
                      onClick={() => void ask(example)}
                    >
                      {example}
                    </button>
                  ))}
                </div>
              ) : null}
            </article>
          ))}
          {busy === "ask" ? <p className="text-sm text-muted-foreground">Finding the people, writing a query, reading the results…</p> : null}
          <div ref={bottom} />
        </div>
        <form
          className="flex gap-2 border-t border-border p-3 sm:p-4"
          onSubmit={(event) => {
            event.preventDefault();
            void ask(draft);
          }}
        >
          <Textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void ask(draft);
              }
            }}
            placeholder="How is one person related to another?"
            aria-label="Question"
            rows={2}
            className="min-h-16 flex-1 resize-none field-sizing-fixed"
          />
          <Button type="submit" disabled={busy !== null || !draft.trim()}>
            Ask
          </Button>
        </form>
      </section>

      <section className="flex min-h-[36rem] flex-col overflow-y-auto lg:col-span-3 lg:min-h-0">
        {trace ? <Trace trace={trace} /> : null}
        <div className="flex min-h-[18rem] flex-1 flex-col">
          <div className="flex items-center justify-between gap-3 px-4 pt-4 sm:px-5">
            <h2 className="font-serif text-lg">Result</h2>
            {result && views.length > 1 ? (
              <Tabs value={view} onValueChange={(value) => setView(value as View)}>
                <TabsList>
                  {views.map((item) => (
                    <TabsTrigger key={item} value={item}>
                      {item === "text" ? "Text" : item === "table" ? "Table" : "Graph"}
                    </TabsTrigger>
                  ))}
                </TabsList>
              </Tabs>
            ) : null}
          </div>
          <div className={view === "graph" ? "min-h-[20rem] flex-1 overflow-hidden p-3 sm:p-4" : "min-h-0 flex-1 overflow-auto p-3 sm:p-4"}>
            <ResultBody
              result={result}
              view={view}
              graph={graph}
              links={links}
              anchors={trace?.resolution.people ?? []}
              lineMode={lineMode}
              onLineMode={setLineMode}
              showSiblings={showSiblings}
              onShowSiblings={setShowSiblings}
              onSelect={(label) => void ask(`Who is ${label}?`)}
            />
          </div>
        </div>
        <div className="shrink-0 border-t border-border">
          <div className="flex items-center justify-between gap-3 px-4 py-3 sm:px-5">
            <h2 className="font-serif text-lg">Write SPARQL yourself</h2>
            <div className="flex gap-2">
              <Button size="sm" variant="outline" onClick={() => setSparqlOpen((open) => !open)}>
                {sparqlOpen ? "Hide" : "Show"}
              </Button>
              <Button size="sm" disabled={busy !== null || !sparql.trim()} onClick={() => void runSparql()}>
                {busy === "query" ? "Running…" : "Run"}
              </Button>
            </div>
          </div>
          {sparqlOpen ? (
            <div className="p-3 pt-0 sm:p-4 sm:pt-0">
              <Textarea
                value={sparql}
                onChange={(event) => setSparql(event.target.value)}
                aria-label="SPARQL query"
                spellCheck={false}
                className="h-48 resize-y field-sizing-fixed font-mono text-xs leading-relaxed"
              />
              <p className="mt-1 text-xs text-muted-foreground">Read-only: SELECT, ASK, CONSTRUCT or DESCRIBE, with a LIMIT added when missing.</p>
            </div>
          ) : null}
        </div>
      </section>
    </div>
  );
}

function Trace({ trace }: { trace: AskResponse }) {
  const mentions = trace.resolution.mentions;
  return (
    <div className="space-y-3 border-b border-border px-4 py-4 text-sm sm:px-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-serif text-lg">How this was answered</h2>
        {trace.path ? (
          <Badge>
            {trace.path === "sparql" ? "Path: SPARQL" : trace.path === "subgraph" ? "Path: subgraph fallback" : "Not answered"}
          </Badge>
        ) : null}
        <Badge variant="outline">{trace.status}</Badge>
        {trace.model ? <span className="text-xs text-muted-foreground">{trace.model}</span> : null}
        {trace.seconds !== undefined ? <span className="text-xs text-muted-foreground">{trace.seconds}s</span> : null}
      </div>

      <Step n={1} title="People recognised (entity resolution)">
        {mentions.length === 0 ? (
          <p className="text-muted-foreground">No person named.</p>
        ) : (
          <ul className="space-y-1">
            {mentions.map((mention, index) => (
              <li key={index}>
                “{mention.text}” →{" "}
                {mention.kind === "surname"
                  ? `family name shared by ${mention.candidates.length} people`
                  : mention.resolved
                    ? mention.candidates.find((c) => c.id === mention.resolved)?.label
                    : `${mention.candidates.length} people match`}{" "}
                <span className="text-xs text-muted-foreground">
                  ({mention.method}
                  {mention.method === "fuzzy" ? ` ${Math.round(mention.score * 100)}%` : ""})
                </span>
              </li>
            ))}
          </ul>
        )}
      </Step>

      {trace.prompt ? (
        <Step n={2} title="Prompt: ontology, vocabulary, VALUES bindings, examples">
          <details>
            <summary className="cursor-pointer text-muted-foreground">Show the prompt sent to the model</summary>
            <pre className="mt-2 max-h-64 overflow-auto rounded bg-muted p-2 text-xs whitespace-pre-wrap">{trace.prompt.user}</pre>
            <pre className="mt-2 max-h-64 overflow-auto rounded bg-muted p-2 text-xs whitespace-pre-wrap">{trace.prompt.system}</pre>
          </details>
        </Step>
      ) : null}

      {trace.attempts.length ? (
        <Step n={3} title={`Generated SPARQL, checked by the guardrails (${trace.attempts.length} ${trace.attempts.length === 1 ? "attempt" : "attempts"})`}>
          <ol className="space-y-2">
            {trace.attempts.map((attempt, index) => (
              <li key={index} className="rounded-md p-2 ring-1 ring-foreground/10">
                <div className="mb-1 flex flex-wrap items-center gap-2 text-xs">
                  <span className="font-medium">Attempt {index + 1}</span>
                  {attempt.error ? (
                    <span className="text-destructive">{attempt.error}</span>
                  ) : (
                    <span className="text-emerald-700">{attempt.rows} {attempt.rows === 1 ? "row" : "rows"}</span>
                  )}
                  {attempt.notes.map((note) => (
                    <span key={note} className="text-muted-foreground">
                      {note}
                    </span>
                  ))}
                </div>
                {attempt.why ? <p className="mb-1 text-xs text-muted-foreground">{attempt.why}</p> : null}
                <pre className="max-h-56 overflow-auto rounded bg-muted p-2 font-mono text-xs">{attempt.sparql}</pre>
              </li>
            ))}
          </ol>
        </Step>
      ) : null}

      {trace.subgraph ? (
        <Step n={4} title={`Subgraph fallback: ${trace.subgraph.triples} triples around the people named`}>
          <details>
            <summary className="cursor-pointer text-muted-foreground">Show the Turtle the model read</summary>
            <pre className="mt-2 max-h-64 overflow-auto rounded bg-muted p-2 text-xs">{trace.subgraph.turtle}</pre>
          </details>
        </Step>
      ) : null}

      {trace.answer ? (
        <Step n={trace.subgraph ? 5 : 4} title="Answer, written from the results only">
          <p className="whitespace-pre-wrap">{trace.answer}</p>
        </Step>
      ) : null}
    </div>
  );
}

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        {n}. {title}
      </p>
      {children}
    </div>
  );
}
