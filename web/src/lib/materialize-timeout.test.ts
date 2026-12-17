import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  MATERIALIZE_STALE,
  isMaterializeTimeout,
  materializeTimeoutMessage,
} from "./materialize-timeout.ts";

describe("materialize timeout dialog", () => {
  it("uses the same wording as the CLI prompt, without Continue?", () => {
    assert.equal(
      materializeTimeoutMessage(3, 10),
      "Materialization is still running after 10 s (3 rounds).",
    );
    assert.equal(
      materializeTimeoutMessage(1, 10),
      "Materialization is still running after 10 s (1 round).",
    );
  });

  it("detects the API timeout state", () => {
    assert.equal(isMaterializeTimeout({ materialize: "timeout", rounds: 2, seconds: 10.1 }), true);
    assert.equal(isMaterializeTimeout({ ok: true, people: 40 }), false);
    assert.equal(isMaterializeTimeout(null), false);
  });

  it("tells the user inferred relationships are stale after Stop", () => {
    assert.match(MATERIALIZE_STALE, /out of date/);
  });
});
