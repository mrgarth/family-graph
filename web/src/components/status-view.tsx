"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MaterializeTimeoutDialog } from "@/components/materialize-timeout-dialog";
import { api } from "@/lib/api";
import { MATERIALIZE_STALE, isMaterializeTimeout } from "@/lib/materialize-timeout";
import type { ModelSettings, Stats } from "@/lib/results";

type LogEntry = {
  time: string;
  question: string;
  status: string;
  path: string | null;
  attempts: { sparql: string; error: string | null; rows: number | null }[];
  seconds: number;
};

export function StatusView({
  stats,
  onStats,
  onKinshipFresh,
  onKinshipStale,
  onSettingsSaved,
}: {
  stats: Stats | null;
  onStats: (stats: Stats) => void;
  onKinshipFresh?: (stats: Stats) => void;
  onKinshipStale?: () => void;
  onSettingsSaved?: () => void;
}) {
  const [settings, setSettings] = useState<ModelSettings | null>(null);
  const [provider, setProvider] = useState<"anthropic" | "openai">("anthropic");
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [key, setKey] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [log, setLog] = useState<LogEntry[]>([]);
  const [timeoutAsk, setTimeoutAsk] = useState<{ rounds: number; budget: number } | null>(null);
  const [continuing, setContinuing] = useState(false);

  useEffect(() => {
    void api<ModelSettings>("/api/settings").then((s) => {
      setSettings(s);
      setProvider(s.provider);
      setModel(s.model);
      setBaseUrl(s.baseUrl);
    });
    void api<{ entries: LogEntry[] }>("/api/ask-log?limit=20").then((body) => setLog(body.entries)).catch(() => setLog([]));
  }, []);

  async function saveSettings() {
    setBusy("settings");
    setNote(null);
    try {
      const saved = await api<ModelSettings>("/api/settings", {
        body: { provider, model, baseUrl, apiKey: key || null },
      });
      setSettings(saved);
      setKey("");
      onSettingsSaved?.();
      setNote(saved.ready ? "Saved to .env. Ask is ready." : "Saved to .env. Ask still needs a key" + (provider === "openai" ? " and a base URL." : "."));
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : "Could not save the settings.");
    } finally {
      setBusy(null);
    }
  }

  async function reload(kind: "reload" | "rematerialize") {
    setBusy(kind);
    try {
      const body = await api<Stats & { materialize?: string; rounds?: number; budget?: number }>(`/api/${kind}`, { method: "POST" });
      if (kind === "rematerialize" && isMaterializeTimeout(body)) {
        setTimeoutAsk({ rounds: body.rounds, budget: body.budget ?? 10 });
        if (body.stats) onStats(body.stats as Stats);
        return;
      }
      onStats(body);
      if (kind === "rematerialize") onKinshipFresh?.(body);
      setNote(kind === "reload" ? "Reloaded the Turtle files from disk." : "Kinship recomputed and reloaded.");
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : "The API did not answer.");
    } finally {
      setBusy(null);
    }
  }

  async function continueMaterialize() {
    setContinuing(true);
    try {
      const stats = await api<Stats>("/api/materialize/continue", { method: "POST" });
      onStats(stats);
      onKinshipFresh?.(stats);
      setTimeoutAsk(null);
      setNote("Kinship recomputed and reloaded.");
    } catch (exc) {
      setNote(exc instanceof Error ? exc.message : "The API did not answer.");
    } finally {
      setContinuing(false);
    }
  }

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
            setNote(MATERIALIZE_STALE);
            onKinshipStale?.();
          }}
        />
      ) : null}
      <section className="space-y-3">
        <h2 className="font-serif text-2xl">System status</h2>
        {stats ? (
          <dl className="grid grid-cols-[12rem_1fr] gap-x-4 gap-y-1 text-sm">
            <dt className="text-muted-foreground">People</dt>
            <dd>{stats.people}</dd>
            <dt className="text-muted-foreground">Marriages</dt>
            <dd>{stats.marriages}</dd>
            <dt className="text-muted-foreground">Imported base triples</dt>
            <dd>{stats.baseTriples.toLocaleString()}</dd>
            <dt className="text-muted-foreground">Hand edits</dt>
            <dd>
              {stats.editTriples} added, {stats.retractions} retracted
            </dd>
            <dt className="text-muted-foreground">Derived (materialized) triples</dt>
            <dd>{stats.derivedTriples.toLocaleString()}</dd>
            <dt className="text-muted-foreground">Data folder</dt>
            <dd className="break-all font-mono text-xs">{stats.dataDir}</dd>
          </dl>
        ) : (
          <p className="text-sm text-destructive">The API is not running.</p>
        )}
        <div className="flex gap-2">
          <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => void reload("reload")}>
            {busy === "reload" ? "Reloading…" : "Reload files"}
          </Button>
          <Button size="sm" variant="outline" disabled={busy !== null} onClick={() => void reload("rematerialize")}>
            {busy === "rematerialize" ? "Recomputing…" : "Recompute kinship"}
          </Button>
        </div>
      </section>

      <section className="space-y-3 rounded-lg p-4 ring-1 ring-foreground/10">
        <h3 className="font-serif text-lg">Language model for Ask</h3>
        <p className="text-sm text-muted-foreground">
          Ask sends your question, the ontology, and the query results to this model. The key is stored only in the
          <code> .env</code> file on this computer and is never shown again in full.
        </p>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground">Provider</span>
            <select
              className="h-9 rounded-md border border-input bg-transparent px-2 text-sm"
              value={provider}
              onChange={(event) => {
                const next = event.target.value as "anthropic" | "openai";
                setProvider(next);
                if (next === "anthropic" && !model) setModel("claude-sonnet-5-5");
              }}
            >
              <option value="anthropic">Anthropic Claude</option>
              <option value="openai">OpenAI-compatible API</option>
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            <span className="text-muted-foreground">Model</span>
            <Input value={model} onChange={(event) => setModel(event.target.value)} placeholder="claude-sonnet-5-5" />
          </label>
          {provider === "openai" ? (
            <label className="flex flex-col gap-1 text-sm sm:col-span-2">
              <span className="text-muted-foreground">Base URL</span>
              <Input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://api.openai.com/v1" />
            </label>
          ) : null}
          <label className="flex flex-col gap-1 text-sm sm:col-span-2">
            <span className="text-muted-foreground">
              API key {settings?.keySet ? <>(saved: <code>{settings.keyMasked}</code>; leave blank to keep it)</> : "(none saved)"}
            </span>
            <Input
              type="password"
              autoComplete="off"
              value={key}
              onChange={(event) => setKey(event.target.value)}
              placeholder={settings?.keySet ? "Paste a new key to replace it" : "Paste your API key"}
            />
          </label>
        </div>
        <Button disabled={busy !== null} onClick={() => void saveSettings()}>
          {busy === "settings" ? "Saving…" : "Save model settings"}
        </Button>
        {settings ? (
          <p className="text-xs text-muted-foreground">
            Status: {settings.ready ? `ready (${settings.provider}, ${settings.model})` : "Ask is off until a key is saved."}
          </p>
        ) : null}
      </section>
      {note ? (
        <p className="rounded-lg bg-muted px-3 py-2 text-sm" role="status">
          {note}
        </p>
      ) : null}

      <section className="space-y-2">
        <h3 className="font-serif text-lg">Recent questions</h3>
        <p className="text-sm text-muted-foreground">
          From <code>ask-log.jsonl</code> in the data folder. Questions that needed retries or the subgraph fallback point
          at axioms the ontology may be missing.
        </p>
        {log.length === 0 ? <p className="text-sm text-muted-foreground">No questions asked yet.</p> : null}
        <ul className="space-y-1 text-sm">
          {log.map((entry, index) => (
            <li key={index} className="rounded-md px-2 py-1 ring-1 ring-foreground/10">
              <span className="font-medium">{entry.question}</span>{" "}
              <span className="text-xs text-muted-foreground">
                {entry.status}
                {entry.path ? ` · ${entry.path}` : ""} · {entry.attempts.length} {entry.attempts.length === 1 ? "query" : "queries"} ·{" "}
                {entry.seconds}s
              </span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
