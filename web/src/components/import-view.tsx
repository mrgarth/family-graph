"use client";

import { useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { api, ApiError } from "@/lib/api";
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

export function ImportView({ stats, onImported }: { stats: Stats | null; onImported: (stats: Stats) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [clearEdits, setClearEdits] = useState(false);
  const [busy, setBusy] = useState<"import" | "sample" | null>(null);
  const [done, setDone] = useState<ImportResult | null>(null);
  const [error, setError] = useState<{ message: string; violations: Violation[] } | null>(null);

  async function run(kind: "import" | "sample") {
    setBusy(kind);
    setDone(null);
    setError(null);
    try {
      const result =
        kind === "sample"
          ? await api<ImportResult>("/api/load-sample", { body: { clearEdits } })
          : await api<ImportResult>("/api/import", {
              body: { filename: file!.name, content: await file!.text(), clearEdits },
            });
      setDone(result);
      onImported(result.stats);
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

  const hasData = stats && !stats.empty;

  return (
    <div className="mx-auto w-full max-w-3xl space-y-6 overflow-y-auto p-4 sm:p-6">
      <section className="space-y-2">
        <h2 className="font-serif text-2xl">Import your family</h2>
        <p className="text-sm text-muted-foreground">
          Choose a GEDCOM file exported from Ancestry (<code>.ged</code>), or a Turtle file (<code>.ttl</code>) that uses
          this app&apos;s family-relations ontology. An import <strong>replaces</strong> the current family tree. The current
          data is backed up first, and your hand edits from the Edit tab are kept.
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
