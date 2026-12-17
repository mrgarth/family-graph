/** Wording and detection for a materialize that ran out of its time budget. */

export type MaterializeTimeoutBody = {
  materialize: "timeout";
  rounds: number;
  seconds: number;
  budget?: number;
  prompt?: string;
  stats?: unknown;
};

export function isMaterializeTimeout(body: unknown): body is MaterializeTimeoutBody {
  if (!body || typeof body !== "object") return false;
  const row = body as Record<string, unknown>;
  return row.materialize === "timeout" && typeof row.rounds === "number";
}

export function materializeTimeoutMessage(rounds: number, budget = 10): string {
  const seconds = Number.isInteger(budget) ? String(budget) : String(budget);
  const unit = rounds === 1 ? "round" : "rounds";
  return `Materialization is still running after ${seconds} s (${rounds} ${unit}).`;
}

export const MATERIALIZE_STALE =
  "Inferred relationships are out of date until the next successful run.";
