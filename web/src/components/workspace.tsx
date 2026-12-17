"use client";

import { useCallback, useEffect, useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { AskView } from "@/components/ask-view";
import { EditorView } from "@/components/editor";
import { ExploreView } from "@/components/explore";
import { ImportView } from "@/components/import-view";
import { MaterializeTimeoutDialog } from "@/components/materialize-timeout-dialog";
import { StatusView } from "@/components/status-view";
import { api } from "@/lib/api";
import { MATERIALIZE_STALE, isMaterializeTimeout } from "@/lib/materialize-timeout";
import type { Stats } from "@/lib/results";

type Mode = "tree" | "ask" | "edit" | "import" | "status";

const TABS: { id: Mode; label: string }[] = [
  { id: "tree", label: "Family tree" },
  { id: "ask", label: "Ask" },
  { id: "edit", label: "Edit" },
  { id: "import", label: "Data" },
  { id: "status", label: "System status" },
];

export function Workspace() {
  const [stats, setStats] = useState<Stats | null>(null);
  const [offline, setOffline] = useState(false);
  const [mode, setMode] = useState<Mode>("tree");
  const [editId, setEditId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [timeoutAsk, setTimeoutAsk] = useState<{ rounds: number; budget: number } | null>(null);
  const [staleNote, setStaleNote] = useState<string | null>(null);
  const [continuing, setContinuing] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setStats(await api<Stats>("/api/health"));
      setOffline(false);
    } catch {
      setOffline(true);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function loadSample() {
    setLoading(true);
    setError(null);
    try {
      const body = await api<{ stats: Stats; materialize?: string; rounds?: number; budget?: number }>("/api/load-sample", { body: {} });
      if (isMaterializeTimeout(body)) {
        setStats(body.stats as Stats);
        setTimeoutAsk({ rounds: body.rounds, budget: body.budget ?? 10 });
        return;
      }
      setStats(body.stats);
      setStaleNote(null);
      // Pick up the model status too.
      void refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Could not load the test data.");
    } finally {
      setLoading(false);
    }
  }

  async function continueMaterialize() {
    setContinuing(true);
    try {
      const stats = await api<Stats>("/api/materialize/continue", { method: "POST" });
      setStats(stats);
      setTimeoutAsk(null);
      setStaleNote(null);
      void refresh();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Could not finish recomputing kinship.");
    } finally {
      setContinuing(false);
    }
  }

  function updated(next: Stats) {
    setStats((current) => ({ ...next, model: current?.model, provider: current?.provider }));
  }

  function kinshipFresh(next: Stats) {
    updated(next);
    setStaleNote(null);
  }

  return (
    <div className="flex min-h-dvh flex-col bg-background text-foreground lg:h-dvh">
      <header className="flex shrink-0 flex-col gap-3 border-b border-border px-4 py-3 sm:flex-row sm:items-end sm:justify-between sm:px-6">
        <div>
          <p className="font-serif text-xl tracking-tight text-primary">Family graph</p>
          <p className="text-sm text-muted-foreground">Your family tree as a knowledge graph: explore it, edit it, and ask it questions.</p>
        </div>
        <nav className="flex flex-wrap items-center gap-2" aria-label="Sections">
          {TABS.map((tab) => (
            <Button key={tab.id} size="sm" variant={mode === tab.id ? "default" : "outline"} onClick={() => setMode(tab.id)}>
              {tab.label}
            </Button>
          ))}
          <Badge variant="outline">{offline ? "API offline" : stats ? `${stats.people} people` : "Loading"}</Badge>
        </nav>
      </header>

      {timeoutAsk ? (
        <MaterializeTimeoutDialog
          rounds={timeoutAsk.rounds}
          budget={timeoutAsk.budget}
          busy={continuing}
          onContinue={() => void continueMaterialize()}
          onStop={() => {
            setTimeoutAsk(null);
            setStaleNote(MATERIALIZE_STALE);
            void refresh();
          }}
        />
      ) : null}

      {staleNote ? (
        <p className="border-b border-border bg-amber-50 px-4 py-2 text-sm text-amber-950 sm:px-6" role="status">
          {staleNote}
        </p>
      ) : null}

      {offline ? (
        <p className="border-b border-border bg-destructive/10 px-4 py-2 text-sm text-destructive sm:px-6" role="alert">
          The family graph API is not running. Start the app with <code>./start.sh</code>, then reload this page.
        </p>
      ) : null}

      {mode === "tree" ? (
        stats?.empty ? (
          <EmptyState loading={loading} error={error} onLoad={() => void loadSample()} onImport={() => setMode("import")} />
        ) : (
          <ExploreView
            version={stats?.triples}
            onOpenPerson={(id) => {
              setEditId(id);
              setMode("edit");
            }}
          />
        )
      ) : null}
      {mode === "ask" ? <AskView key={stats?.triples} stats={stats} onOpenStatus={() => setMode("status")} /> : null}
      {mode === "edit" ? (
        <EditorView
          version={stats?.triples}
          personId={editId}
          onPick={setEditId}
          onSaved={updated}
          onKinshipFresh={kinshipFresh}
          onKinshipStale={() => setStaleNote(MATERIALIZE_STALE)}
        />
      ) : null}
      {mode === "import" ? (
        <ImportView stats={stats} onImported={updated} onKinshipFresh={kinshipFresh} onKinshipStale={() => setStaleNote(MATERIALIZE_STALE)} />
      ) : null}
      {mode === "status" ? (
        <StatusView
          stats={stats}
          onStats={updated}
          onKinshipFresh={kinshipFresh}
          onKinshipStale={() => setStaleNote(MATERIALIZE_STALE)}
          onSettingsSaved={() => void refresh()}
        />
      ) : null}
    </div>
  );
}

function EmptyState({
  loading,
  error,
  onLoad,
  onImport,
}: {
  loading: boolean;
  error: string | null;
  onLoad: () => void;
  onImport: () => void;
}) {
  return (
    <div className="flex flex-1 items-center justify-center p-6">
      <div className="max-w-lg space-y-4 rounded-xl p-6 text-center ring-1 ring-foreground/10">
        <h2 className="font-serif text-2xl">No family data yet</h2>
        <p className="text-sm text-muted-foreground">
          Load the test family to try everything out, or import your own tree from an Ancestry GEDCOM file. Your data
          stays on this computer.
        </p>
        <div className="flex flex-wrap justify-center gap-2">
          <Button disabled={loading} onClick={onLoad}>
            {loading ? "Loading…" : "Load test data"}
          </Button>
          <Button variant="outline" onClick={onImport}>
            Import a file
          </Button>
        </div>
        {error ? (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        ) : null}
      </div>
    </div>
  );
}
