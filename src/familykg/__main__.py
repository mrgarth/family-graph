"""Command line: import a file, load the sample, export, materialize, back up, evaluate, or serve."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from familykg.backup import backup_data
from familykg.exporting import ExportError, default_export_name, export_to_path
from familykg.importing import ImportRefused, ImportResult, import_file, load_sample
from familykg.materialize import DEFAULT_TIME_LIMIT, MaterializeTimeout, materialize, timeout_prompt
from familykg.paths import data_dir


def _add_time_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--max-seconds",
        type=float,
        default=DEFAULT_TIME_LIMIT,
        help=f"Stop and ask (or fail) if materialize is still running after this many seconds (default {int(DEFAULT_TIME_LIMIT)})",
    )
    parser.add_argument(
        "--no-time-limit",
        action="store_true",
        help="Run materialize until it reaches a fixpoint, with no time budget",
    )


def _time_limit(args: argparse.Namespace) -> float | None:
    if args.no_time_limit:
        return None
    return args.max_seconds


def _continue_or_stop(exc: MaterializeTimeout) -> bool:
    """True when the user asked to continue with no time limit."""
    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            answer = input(timeout_prompt(exc) + " ")
        except EOFError:
            answer = ""
        if answer.strip().lower() == "y":
            return True
        print(
            "Stopped. Your imported facts and hand edits are saved. "
            "Inferred relationships are out of date until the next successful materialize."
        )
        return False
    print(
        f"{exc} Re-run with --no-time-limit, or answer the continue prompt on a terminal."
    )
    return False


def _finish_import(result: ImportResult) -> None:
    print(f"Imported {result.people} people and {result.marriages} marriages into {data_dir()}.")
    print(f"Materialized {result.derived} derived triples.")
    for warning in result.warnings:
        print(f"  warning: {warning.text}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="familykg", description="A local family history graph")
    sub = parser.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import", help="Replace the base facts with a GEDCOM (.ged) or Turtle (.ttl) file")
    imp.add_argument("file", type=Path)
    imp.add_argument("--clear-edits", action="store_true", help="Also clear hand edits (a backup is kept)")
    _add_time_flags(imp)
    sample = sub.add_parser("load-sample", help="Replace the base facts with the fictional sample family")
    sample.add_argument("--clear-edits", action="store_true")
    _add_time_flags(sample)
    exp = sub.add_parser(
        "export",
        help="Write the asserted facts (base minus retractions, plus edits) as one Turtle file",
    )
    exp.add_argument(
        "--out",
        type=Path,
        help=f"Output path (default: {default_export_name()} in the current folder)",
    )
    mat = sub.add_parser("materialize", help="Rebuild derived.ttl in the data folder")
    _add_time_flags(mat)
    sub.add_parser("backup", help="Copy base.ttl and edits.ttl into the data folder's backups/")
    ev = sub.add_parser("eval", help="Run the question-answering evaluation (needs an API key)")
    ev.add_argument("--only", help="Run only the question ids given, comma-separated")
    ev.add_argument("--out", type=Path, help="Write the JSON report here")
    serve = sub.add_parser("serve", help="Serve the API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8641)
    args = parser.parse_args()

    if args.cmd in {"import", "load-sample"}:
        limit = _time_limit(args)
        try:
            result = (
                import_file(args.file, clear_edits=args.clear_edits, time_limit=limit, limit_specified=True)
                if args.cmd == "import"
                else load_sample(clear_edits=args.clear_edits, time_limit=limit, limit_specified=True)
            )
        except ImportRefused as exc:
            print(str(exc))
            for violation in exc.violations:
                print(f"  - {violation.text}")
            raise SystemExit(1) from exc
        except MaterializeTimeout as exc:
            if not _continue_or_stop(exc):
                raise SystemExit(1) from exc
            derived = materialize(time_limit=None)
            print(f"Imported into {data_dir()}.")
            print(f"Materialized {derived['derivedTriples']} derived triples.")
            return
        _finish_import(result)
        return
    if args.cmd == "export":
        try:
            path = export_to_path(args.out)
        except ExportError as exc:
            print(str(exc))
            for violation in exc.violations:
                print(f"  - {violation.text}")
            raise SystemExit(1) from exc
        print(f"Wrote asserted facts from {data_dir()} to {path}.")
        return
    if args.cmd == "materialize":
        try:
            derived = materialize(time_limit=_time_limit(args))
        except MaterializeTimeout as exc:
            if not _continue_or_stop(exc):
                raise SystemExit(1) from exc
            derived = materialize(time_limit=None)
        print(f"Materialized {derived['derivedTriples']} derived triples in {derived['iterations']} passes.")
        return
    if args.cmd == "backup":
        made = backup_data()
        print("\n".join(str(path) for path in made) or "Nothing to back up.")
        return
    if args.cmd == "eval":
        from familykg.evaluation import run_eval

        raise SystemExit(run_eval(only=args.only.split(",") if args.only else None, out=args.out))
    import uvicorn

    uvicorn.run("familykg.api:app", host=args.host, port=args.port, reload=False)


if __name__ == "__main__":
    main()
