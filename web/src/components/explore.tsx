"use client";

import dynamic from "next/dynamic";
import { useEffect, useState } from "react";
import type { RawFamilyData } from "@/lib/family-model";

// GoJS needs the DOM. `ssr: false` keeps it out of the server render entirely.
const FamilyDiagram = dynamic(() => import("@/components/family-diagram").then((mod) => mod.FamilyDiagram), {
  ssr: false,
  loading: () => <p className="p-4 text-sm text-muted-foreground">Loading the tree…</p>,
});

type State = { status: "loading" } | { status: "offline" } | { status: "ready"; people: RawFamilyData };

/** `version` changes when the graph is reloaded or rematerialized, which re-fetches the people. */
export function ExploreView({ version, onOpenPerson }: { version?: number; onOpenPerson?: (id: string) => void }) {
  const [state, setState] = useState<State>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    fetch("/api/links")
      .then((response) => {
        if (!response.ok) throw new Error(response.statusText);
        return response.json() as Promise<{ links: RawFamilyData }>;
      })
      .then((body) => {
        if (!cancelled) setState({ status: "ready", people: body.links });
      })
      .catch(() => {
        if (!cancelled) setState({ status: "offline" });
      });
    return () => {
      cancelled = true;
    };
  }, [version]);

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2 p-3 sm:p-4">
      <p className="shrink-0 text-xs text-muted-foreground">
        The whole graph. Drag to pan, scroll to zoom. On a card, the chips add
        or hide a branch from that person: ♂ / ♀ male or female line, ↔ siblings,
        dots children or descendants. − isolates that person. Expand all shows
        everyone. Double-click a person to edit them.
      </p>
      <div className="relative min-h-[24rem] flex-1">
        {state.status === "loading" ? <p className="text-sm text-muted-foreground">Loading…</p> : null}
        {state.status === "offline" ? (
          <p className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive" role="alert">
            The knowledge base API is not running. Start it with `familykg serve`.
          </p>
        ) : null}
        {state.status === "ready" ? <FamilyDiagram data={state.people} onOpenPerson={onOpenPerson} /> : null}
      </div>
    </div>
  );
}
