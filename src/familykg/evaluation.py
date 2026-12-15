"""Run the question-answering evaluation against the sample family.

    familykg eval            # needs an API key (.env or environment)

Loads sample-data/family.ttl into a temporary data folder, asks every
question in tests/eval/questions.json through the full pipeline, scores each
answer against its expectations, and prints a table and a score. With --out,
the full traces are written as JSON.
"""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

from familykg.importing import load_sample
from familykg.paths import repo_root
from familykg.rag.pipeline import answer_question
from familykg.settings import load_settings
from familykg.store import Store


def questions_path(root: Path | None = None) -> Path:
    return (root or repo_root()) / "tests" / "eval" / "questions.json"


def load_questions(root: Path | None = None) -> list[dict]:
    return json.loads(questions_path(root).read_text(encoding="utf-8"))["questions"]


def score(answer: str | None, expect: dict) -> tuple[bool, list[str]]:
    """True when the answer meets every expectation; the list names what was missing."""
    def norm(value: str) -> str:
        # Case, hyphens and plurals do not matter: "first cousins once removed"
        # meets "first cousin once removed".
        words = value.casefold().replace("-", " ").split()
        return " ".join(re.sub(r"(?<=[a-z]{3})s\b", "", w) for w in words)

    text = norm(answer or "")
    missing: list[str] = []
    for item in expect.get("all", []):
        if norm(item) not in text:
            missing.append(item)
    anys = expect.get("any", [])
    if anys and not any(re.search(rf"\b{re.escape(item.casefold())}\b", text) for item in anys):
        missing.append(" or ".join(anys))
    if "yes" in expect:
        word = "yes" if expect["yes"] else "no"
        if not re.search(rf"\b{word}\b", text):
            missing.append(word)
    return not missing, missing


def run_eval(only: list[str] | None = None, out: Path | None = None) -> int:
    settings = load_settings()
    if not settings.ready:
        print("No API key is configured: set FAMILYKG_LLM_API_KEY (or ANTHROPIC_API_KEY) in .env.")
        return 2
    items = [q for q in load_questions() if not only or q["id"] in only]
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp)
        load_sample(data)
        store = Store(data=data)
        results = []
        passed = 0
        for item in items:
            trace = answer_question(store.graph, item["question"], data=data)
            ok, missing = score(trace.get("answer"), item["expect"])
            passed += ok
            retries = max(0, len(trace.get("attempts", [])) - 1)
            print(f"{'PASS' if ok else 'FAIL'}  {item['id']:<26} path={trace.get('path') or trace.get('status')!s:<9} retries={retries}  {'' if ok else 'missing: ' + ', '.join(missing)}")
            results.append({**item, "pass": ok, "missing": missing, "trace": trace})
        log = (data / "ask-log.jsonl").read_text(encoding="utf-8") if (data / "ask-log.jsonl").exists() else ""
    total = len(items)
    paths = {}
    for r in results:
        key = r["trace"].get("path") or r["trace"].get("status")
        paths[key] = paths.get(key, 0) + 1
    print(f"\nScore: {passed}/{total} ({100 * passed / max(total, 1):.0f}%) with {settings.provider}:{settings.model}. Paths: {paths}")
    if out:
        out.write_text(
            json.dumps({"model": settings.model, "provider": settings.provider, "passed": passed, "total": total, "paths": paths, "results": results, "log": log}, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"Report: {out}")
    return 0
