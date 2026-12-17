"use client";

import { Button } from "@/components/ui/button";
import { materializeTimeoutMessage } from "@/lib/materialize-timeout";

export function MaterializeTimeoutDialog({
  rounds,
  budget = 10,
  busy,
  onContinue,
  onStop,
}: {
  rounds: number;
  budget?: number;
  busy?: boolean;
  onContinue: () => void;
  onStop: () => void;
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" role="dialog" aria-modal="true" aria-labelledby="materialize-timeout-title">
      <div className="w-full max-w-md space-y-4 rounded-xl bg-background p-5 shadow-lg ring-1 ring-foreground/10">
        <h2 id="materialize-timeout-title" className="font-serif text-xl">
          {materializeTimeoutMessage(rounds, budget)}
        </h2>
        <p className="text-sm text-muted-foreground">
          Your imported facts and hand edits are saved. Continue to keep recomputing kinship, or stop and leave the previous inferred relationships in place.
        </p>
        <div className="flex justify-end gap-2">
          <Button variant="outline" disabled={busy} onClick={onStop}>
            Stop
          </Button>
          <Button disabled={busy} onClick={onContinue}>
            {busy ? "Continuing…" : "Continue"}
          </Button>
        </div>
      </div>
    </div>
  );
}
