"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { MaterializeTimeoutDialog } from "@/components/materialize-timeout-dialog";
import { api, ApiError } from "@/lib/api";
import { MATERIALIZE_STALE, isMaterializeTimeout } from "@/lib/materialize-timeout";
import type { Stats, Violation } from "@/lib/results";

type ImportResult = {
  format: string;
  people: number;
  marriages: number;
  derivedTriples: number;
  warnings: Violation[];
  backups: string[];
  editsCleared: boolean;
  stats: Stats;
};

export function ImportView({
  stats,
  onImported,
  onKinshipFresh,
  onKinshipStale,
}: {
  stats: Stats | null;
  onImported: (stats: Stats) => void;
  onKinshipFresh?: (stats: Stats) => void;
  onKinshipStale?: () => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [clearEdits, setClearEdits] = useState(false);
  const [busy, setBusy] = useState<"import" | "sample" | "export" | null>(null);
  const [done, setDone] = useState<ImportResult | null>(null);
  const [exportNote, setExportNote] = useState<string | null>(null);
  const [error, setError] = useState<{ message: string; violations: Violation[] } | null>(null);
  const [timeoutAsk, setTimeoutAsk] = useState<{ rounds: number; budget: number; stats: Stats } | null>(null);
  const [continuing, setContinuing] = useState(false);
  const [staleNote, setStaleNote] = useState<string | null>(null);

  async function run(kind: "import" | "sample") {
    setBusy(kind);
    setDone(null);
    setExportNote(null);
    setError(null);
    try {
      const result =
        kind === "sample"
          ? await api<ImportResult>("/api/load-sample", { body: { clearEdits } })
          : await api<ImportResult>("/api/import", {
              body: { filename: file!.name, content: await file!.text(), clearEdits },
            });
      if (isMaterializeTimeout(result)) {
        setTimeoutAsk({ rounds: result.rounds, budget: result.budget ?? 10, stats: result.stats as Stats });
        onImported(result.stats as Stats);
        return;
      }
      setStaleNote(null);
      setDone(result);
      onImported(result.stats);
      onKinshipFresh?.(result.stats);
    } catch (exc) {
      const body = exc instanceof ApiError ? exc.body : null;
      setError({
        message: exc instanceof Error ? exc.message : "The import failed.",
        violations: (body?.violations as Violation[] | undefined) ?? [],
      });
    } finally {
      setBusy(null);
    }
  }

  async function exportTree() {
    setBusy("export");
    setDone(null);
    setExportNote(null);
    setError(null);
    try {
      const response = await fetch("/api/export");
      if (!response.ok) {
        let body: Record<string, unknown> | null = null;
        try {
          body = (await response.json()) as Record<string, unknown>;
        } catch {
          body = null;
        }
        throw new ApiError(
          (body && typeof body.error === "string" && body.error) || `The API answered ${response.status}.`,
          response.status,
          body,
        );
      }
      const blob = await response.blob();
      const header = response.headers.get("Content-Disposition") || "";
      const match = /filename="([^"]+)"/.exec(header);
      const filename = match?.[1] ?? `family-tree-${new Date().toISOString().slice(0, 10)}.ttl`;
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
      setExportNote(`Downloaded ${filename}. Someone else can import that file on this tab.`);
    } catch (exc) {
      const body = exc instanceof ApiError ? exc.body : null;
      setError({
        message: exc instanceof Error ? exc.message : "The export failed.",
        violations: (body?.violations as Violation[] | undefined) ?? [],
      });
    } finally {
      setBusy(null);
    }
  }

  async function continueMaterialize() {
    setContinuing(true);
    try {
      const stats = await api<Stats>("/api/materialize/continue", { method: "POST" });
      setTimeoutAsk(null);
      setStaleNote(null);
      onImported(stats);
      onKinshipFresh?.(stats);
      setDone({
        format: "ttl",
        people: stats.people,
        marriages: stats.marriages,
        derivedTriples: stats.derivedTriples,
        warnings: [],
        backups: [],
        editsCleared: false,
        stats,
      });
    } catch (exc) {
      setError({ message: exc instanceof Error ? exc.message : "Could not finish recomputing kinship.", violations: [] });
    } finally {
      setContinuing(false);
    }
  }

  const hasData = stats && !stats.empty;

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6 overflow-y-auto p-4 sm:p-6">
      {timeoutAsk ? (
        <MaterializeTimeoutDialog
          rounds={timeoutAsk.rounds}
          budget={timeoutAsk.budget}
          busy={continuing}
          onContinue={() => void continueMaterialize()}
          onStop={() => {
            setTimeoutAsk(null);
            setStaleNote(MATERIALIZE_STALE);
            onKinshipStale?.();
          }}
        />
      ) : null}
      {staleNote ? (
        <p className="rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-950" role="status">
          {staleNote}
        </p>
      ) : null}
      <section className="space-y-2">
        <h2 className="font-serif text-2xl">Import your family</h2>
        <p className="text-sm text-muted-foreground">You can import:</p>
        <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
          <li>
            GEDCOM files exported from Ancestry (<code>.ged</code>)
          </li>
          <li>
            Turtle files (<code>.ttl</code>) that use this app&apos;s family-relations ontology (exported by this app)
          </li>
        </ul>
        <p className="text-sm text-muted-foreground">
          An import replaces the current family tree. The current data is backed up first, and your hand edits from the Edit
          tab are kept.
        </p>
      </section>

      <section className="space-y-3 rounded-lg p-4 ring-1 ring-foreground/10">
        <div className="flex flex-wrap items-center gap-3">
          <input
            ref={input}
            type="file"
            accept=".ged,.gedcom,.ttl,.turtle"
            aria-label="Family file"
            className="text-sm file:mr-3 file:rounded-md file:border-0 file:bg-muted file:px-3 file:py-1.5 file:text-sm"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
          <Button disabled={!file || busy !== null} onClick={() => void run("import")}>
            {busy === "import" ? "Importing…" : "Import"}
          </Button>
        </div>
        <label className="flex items-center gap-2 text-sm text-muted-foreground">
          <input type="checkbox" checked={clearEdits} onChange={(event) => setClearEdits(event.target.checked)} />
          Also clear my hand edits (a backup is kept)
        </label>
        {hasData ? (
          <p className="text-xs text-muted-foreground">
            Currently loaded: {stats.people} people, {stats.marriages} marriages
            {stats.editTriples || stats.retractions ? `, plus ${stats.editTriples + stats.retractions} hand-edit statements` : ""}.
          </p>
        ) : null}
      </section>

      <section className="space-y-2 rounded-lg p-4 ring-1 ring-foreground/10">
        <h3 className="font-serif text-lg">No file yet?</h3>
        <p className="text-sm text-muted-foreground">
          Load the test family: 40 invented people over five generations, with remarriages, half-siblings and cousins of
          several degrees.
        </p>
        <Button variant="outline" disabled={busy !== null} onClick={() => void run("sample")}>
          {busy === "sample" ? "Loading…" : "Load test data"}
        </Button>
      </section>

      {hasData ? (
        <section className="space-y-2 rounded-lg p-4 ring-1 ring-foreground/10">
          <h3 className="font-serif text-lg">Share your tree</h3>
          <p className="text-sm text-muted-foreground">
            Download the current family as one Turtle file: your imported facts plus hand edits, with no derived
            relationships. Someone else can import that file here.
          </p>
          <Button variant="outline" disabled={busy !== null} onClick={() => void exportTree()}>
            {busy === "export" ? "Exporting…" : "Export"}
          </Button>
        </section>
      ) : null}

      {exportNote ? (
        <div className="rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-900 ring-1 ring-emerald-200" role="status">
          {exportNote}
        </div>
      ) : null}

      {done ? (
        <div className="rounded-lg bg-emerald-50 px-4 py-3 text-sm text-emerald-900 ring-1 ring-emerald-200" role="status">
          Imported {done.people} people and {done.marriages} marriages ({done.format}). Kinship was recomputed:{" "}
          {done.derivedTriples.toLocaleString()} derived triples.
          {done.backups.length ? ` The previous data was backed up.` : ""}
          {done.warnings.length ? (
            <details className="mt-2">
              <summary>{done.warnings.length} things to check in this file</summary>
              <ul className="mt-1 list-disc pl-5">
                {done.warnings.map((warning, index) => (
                  <li key={index}>{warning.text}</li>
                ))}
              </ul>
            </details>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <div className="rounded-lg bg-destructive/10 px-4 py-3 text-sm text-destructive" role="alert">
          <p className="font-medium">{error.message}</p>
          {error.violations.length ? (
            <ul className="mt-2 list-disc space-y-1 pl-5">
              {error.violations.slice(0, 50).map((violation, index) => (
                <li key={index}>{violation.text}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      <section className="space-y-2 text-sm text-muted-foreground">
        <h3 className="font-serif text-lg text-foreground">Getting a GEDCOM file from Ancestry</h3>
        <ol className="list-decimal space-y-1 pl-5">
          <li>Sign in to Ancestry and open your family tree.</li>
          <li>Open the tree name menu at the top left and choose <strong>Tree settings</strong>.</li>
          <li>
            Under <strong>Manage your tree</strong>, choose <strong>Export tree</strong>, wait while Ancestry prepares
            it, then <strong>Download your GEDCOM file</strong>.
          </li>
          <li>Choose that .ged file above and click Import.</li>
        </ol>
      </section>
    </div>
  );
}
