"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { MaterializeTimeoutDialog } from "@/components/materialize-timeout-dialog";
import { api, ApiError } from "@/lib/api";
import { MATERIALIZE_STALE, isMaterializeTimeout } from "@/lib/materialize-timeout";
import type { PersonLinkLite, Stats, Violation } from "@/lib/results";

type PersonRecord = {
  id: string | null;
  label: string;
  givenName: string;
  familyName: string;
  sex: "male" | "female" | null;
  birthDate: string;
  birthPlace: string;
  deathDate: string;
  deathPlace: string;
  father: string | null;
  mother: string | null;
  spouses: string[];
  alsoKnownAs: string[];
};

const EMPTY: PersonRecord = {
  id: null,
  label: "",
  givenName: "",
  familyName: "",
  sex: null,
  birthDate: "",
  birthPlace: "",
  deathDate: "",
  deathPlace: "",
  father: null,
  mother: null,
  spouses: [],
  alsoKnownAs: [],
};

export function EditorView({
  version,
  personId,
  onPick,
  onSaved,
  onKinshipFresh,
  onKinshipStale,
}: {
  version?: number;
  personId: string | null;
  onPick: (id: string | null) => void;
  onSaved: (stats: Stats) => void;
  onKinshipFresh?: (stats: Stats) => void;
  onKinshipStale?: () => void;
}) {
  const [people, setPeople] = useState<PersonLinkLite[]>([]);
  const [filter, setFilter] = useState("");
  const [form, setForm] = useState<PersonRecord>(EMPTY);
  const [aliases, setAliases] = useState("");
  const [spouseToAdd, setSpouseToAdd] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<{ message: string; violations: Violation[] } | null>(null);
  const [timeoutAsk, setTimeoutAsk] = useState<{ rounds: number; budget: number } | null>(null);
  const [continuing, setContinuing] = useState(false);
  const [staleNote, setStaleNote] = useState<string | null>(null);

  useEffect(() => {
    void api<{ links: PersonLinkLite[] }>("/api/links")
      .then((body) => setPeople(body.links))
      .catch(() => setPeople([]));
  }, [version]);

  const load = useCallback(async (id: string | null) => {
    setError(null);
    setMessage(null);
    if (!id) {
      setForm(EMPTY);
      setAliases("");
      return;
    }
    try {
      const record = await api<PersonRecord>(`/api/person?id=${encodeURIComponent(id)}`);
      setForm(record);
      setAliases(record.alsoKnownAs.join(", "));
    } catch (exc) {
      setError({ message: exc instanceof Error ? exc.message : "Could not load that person.", violations: [] });
    }
  }, []);

  useEffect(() => {
    void load(personId);
  }, [personId, load]);

  const byId = useMemo(() => new Map(people.map((p) => [p.id, p])), [people]);
  const visible = people.filter((p) => p.label.toLowerCase().includes(filter.trim().toLowerCase()));
  const others = people.filter((p) => p.id !== form.id);
  const men = others.filter((p) => p.sex !== "female");
  const women = others.filter((p) => p.sex !== "male");

  function set<K extends keyof PersonRecord>(key: K, value: PersonRecord[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function save() {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const body = await api<{ person: PersonRecord; stats: Stats; added: number; removed: number }>("/api/person", {
        body: { ...form, alsoKnownAs: aliases.split(",").map((a) => a.trim()).filter(Boolean) },
      });
      setForm(body.person);
      setAliases(body.person.alsoKnownAs.join(", "));
      if (isMaterializeTimeout(body)) {
        setTimeoutAsk({ rounds: body.rounds, budget: body.budget ?? 10 });
        setMessage(`Saved ${body.person.label} to your hand edits.`);
        onSaved(body.stats);
        if (!form.id && body.person.id) onPick(body.person.id);
        return;
      }
      setStaleNote(null);
      setMessage(`Saved ${body.person.label} to your hand edits. Kinship was recomputed.`);
      onSaved(body.stats);
      onKinshipFresh?.(body.stats);
      if (!form.id && body.person.id) onPick(body.person.id);
    } catch (exc) {
      const data = exc instanceof ApiError ? exc.body : null;
      setError({
        message: exc instanceof Error ? exc.message : "The save failed.",
        violations: (data?.violations as Violation[] | undefined) ?? [],
      });
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (!form.id || !window.confirm(`Remove ${form.label} and their links from the tree? This is recorded in your hand edits.`)) return;
    setBusy(true);
    try {
      const body = await api<{ stats: Stats; materialize?: string; rounds?: number; budget?: number }>(`/api/person?id=${encodeURIComponent(form.id)}`, { method: "DELETE" });
      onSaved(body.stats);
      onPick(null);
      if (isMaterializeTimeout(body)) {
        setTimeoutAsk({ rounds: body.rounds, budget: body.budget ?? 10 });
        setMessage("Removed. Kinship was not recomputed yet.");
        return;
      }
      setStaleNote(null);
      setMessage("Removed.");
      onKinshipFresh?.(body.stats);
    } catch (exc) {
      setError({ message: exc instanceof Error ? exc.message : "The delete failed.", violations: [] });
    } finally {
      setBusy(false);
    }
  }

  async function continueMaterialize() {
    setContinuing(true);
    try {
      const stats = await api<Stats>("/api/materialize/continue", { method: "POST" });
      setTimeoutAsk(null);
      setStaleNote(null);
      setMessage("Kinship was recomputed.");
      onSaved(stats);
      onKinshipFresh?.(stats);
    } catch (exc) {
      setError({ message: exc instanceof Error ? exc.message : "Could not finish recomputing kinship.", violations: [] });
    } finally {
      setContinuing(false);
    }
  }

  return (
    <div className="grid min-h-0 flex-1 grid-cols-1 lg:grid-cols-[18rem_1fr]">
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
      <aside className="flex min-h-[16rem] flex-col border-b border-border lg:min-h-0 lg:border-r lg:border-b-0">
        <div className="space-y-2 p-3">
          <Button className="w-full" variant="outline" onClick={() => onPick(null)}>
            + New person
          </Button>
          <Input placeholder="Find a person" value={filter} onChange={(event) => setFilter(event.target.value)} aria-label="Find a person" />
        </div>
        <ul className="min-h-0 flex-1 overflow-y-auto px-2 pb-3 text-sm" aria-label="People">
          {visible.map((person) => (
            <li key={person.id}>
              <button
                type="button"
                onClick={() => onPick(person.id)}
                className={`w-full rounded-md px-2 py-1 text-left hover:bg-muted ${person.id === form.id ? "bg-muted font-medium" : ""}`}
              >
                {person.label}
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="min-h-0 overflow-y-auto p-4 sm:p-6">
        <div className="mx-auto max-w-2xl space-y-5">
          <div>
            <h2 className="font-serif text-2xl">{form.id ? form.label || "Person" : "New person"}</h2>
            <p className="text-sm text-muted-foreground">
              Changes go to your hand-edits file, which imports never overwrite, and the family graph is recomputed after
              each save. Each save is checked against the ontology&apos;s shapes.
            </p>
          </div>

          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Given names">
              <Input value={form.givenName} onChange={(e) => set("givenName", e.target.value)} />
            </Field>
            <Field label="Family name">
              <Input value={form.familyName} onChange={(e) => set("familyName", e.target.value)} />
            </Field>
            <Field label="Display name (blank: built from the names and birth year)">
              <Input value={form.label} onChange={(e) => set("label", e.target.value)} />
            </Field>
            <Field label="Also known as (comma-separated)">
              <Input value={aliases} onChange={(e) => setAliases(e.target.value)} />
            </Field>
            <Field label="Sex">
              <select
                className="h-9 w-full rounded-md border border-input bg-transparent px-2 text-sm"
                value={form.sex ?? ""}
                onChange={(e) => set("sex", (e.target.value || null) as PersonRecord["sex"])}
              >
                <option value="">Not recorded</option>
                <option value="female">Female</option>
                <option value="male">Male</option>
              </select>
            </Field>
            <div />
            <Field label="Born (as recorded, e.g. 12 Mar 1841)">
              <Input value={form.birthDate} onChange={(e) => set("birthDate", e.target.value)} />
            </Field>
            <Field label="Birth place">
              <Input value={form.birthPlace} onChange={(e) => set("birthPlace", e.target.value)} />
            </Field>
            <Field label="Died">
              <Input value={form.deathDate} onChange={(e) => set("deathDate", e.target.value)} />
            </Field>
            <Field label="Death place">
              <Input value={form.deathPlace} onChange={(e) => set("deathPlace", e.target.value)} />
            </Field>
            <Field label="Father">
              <PersonSelect people={men} value={form.father} onChange={(id) => set("father", id)} />
            </Field>
            <Field label="Mother">
              <PersonSelect people={women} value={form.mother} onChange={(id) => set("mother", id)} />
            </Field>
          </div>

          <div className="space-y-2">
            <p className="text-sm font-medium">Spouses</p>
            <ul className="flex flex-wrap gap-2">
              {form.spouses.map((id) => (
                <li key={id} className="flex items-center gap-1 rounded-full bg-muted px-3 py-1 text-sm">
                  {byId.get(id)?.label ?? id}
                  <button
                    type="button"
                    aria-label={`Remove spouse ${byId.get(id)?.label ?? id}`}
                    className="ml-1 text-muted-foreground hover:text-destructive"
                    onClick={() => set("spouses", form.spouses.filter((s) => s !== id))}
                  >
                    ×
                  </button>
                </li>
              ))}
              {form.spouses.length === 0 ? <li className="text-sm text-muted-foreground">None recorded</li> : null}
            </ul>
            <div className="flex gap-2">
              <PersonSelect
                people={others.filter((p) => !form.spouses.includes(p.id))}
                value={spouseToAdd || null}
                onChange={(id) => setSpouseToAdd(id ?? "")}
                placeholder="Add a spouse…"
              />
              <Button
                variant="outline"
                disabled={!spouseToAdd}
                onClick={() => {
                  set("spouses", [...form.spouses, spouseToAdd]);
                  setSpouseToAdd("");
                }}
              >
                Add
              </Button>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <Button disabled={busy} onClick={() => void save()}>
              {busy ? "Saving…" : form.id ? "Save" : "Add person"}
            </Button>
            {form.id ? (
              <Button variant="outline" disabled={busy} onClick={() => void load(form.id)}>
                Undo changes
              </Button>
            ) : null}
            {form.id ? (
              <Button variant="ghost" className="text-destructive" disabled={busy} onClick={() => void remove()}>
                Remove person
              </Button>
            ) : null}
          </div>

          {staleNote ? (
            <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-950" role="status">
              {staleNote}
            </p>
          ) : null}
          {message ? (
            <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-900 ring-1 ring-emerald-200" role="status">
              {message}
            </p>
          ) : null}
          {error ? (
            <div className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive" role="alert">
              <p className="font-medium">{error.message}</p>
              {error.violations.length ? (
                <ul className="mt-1 list-disc pl-5">
                  {error.violations.map((violation, index) => (
                    <li key={index}>{violation.text}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          ) : null}
        </div>
      </section>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span className="text-muted-foreground">{label}</span>
      {children}
    </label>
  );
}

function PersonSelect({
  people,
  value,
  onChange,
  placeholder = "Not recorded",
}: {
  people: PersonLinkLite[];
  value: string | null;
  onChange: (id: string | null) => void;
  placeholder?: string;
}) {
  return (
    <select
      className="h-9 w-full rounded-md border border-input bg-transparent px-2 text-sm"
      value={value ?? ""}
      onChange={(event) => onChange(event.target.value || null)}
    >
      <option value="">{placeholder}</option>
      {people.map((person) => (
        <option key={person.id} value={person.id}>
          {person.label}
        </option>
      ))}
    </select>
  );
}
