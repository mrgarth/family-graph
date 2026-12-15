"""Command line: import a file, load the sample, materialize, back up, evaluate, or serve."""

from __future__ import annotations

import argparse
from pathlib import Path

from familykg.backup import backup_data
from familykg.importing import ImportRefused, import_file, load_sample
from familykg.materialize import materialize
from familykg.paths import data_dir


def main() -> None:
    parser = argparse.ArgumentParser(prog="familykg", description="A local family history graph")
    sub = parser.add_subparsers(dest="cmd", required=True)
    imp = sub.add_parser("import", help="Replace the base facts with a GEDCOM (.ged) or Turtle (.ttl) file")
    imp.add_argument("file", type=Path)
    imp.add_argument("--clear-edits", action="store_true", help="Also clear hand edits (a backup is kept)")
    sample = sub.add_parser("load-sample", help="Replace the base facts with the fictional sample family")
    sample.add_argument("--clear-edits", action="store_true")
    sub.add_parser("materialize", help="Rebuild derived.ttl in the data folder")
    sub.add_parser("backup", help="Copy base.ttl and edits.ttl into the data folder's backups/")
    ev = sub.add_parser("eval", help="Run the question-answering evaluation (needs an API key)")
    ev.add_argument("--only", help="Run only the question ids given, comma-separated")
    ev.add_argument("--out", type=Path, help="Write the JSON report here")
    serve = sub.add_parser("serve", help="Serve the API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8641)
    args = parser.parse_args()

    if args.cmd in {"import", "load-sample"}:
        try:
            result = (
                import_file(args.file, clear_edits=args.clear_edits)
                if args.cmd == "import"
                else load_sample(clear_edits=args.clear_edits)
            )
        except ImportRefused as exc:
            print(str(exc))
            for violation in exc.violations:
                print(f"  - {violation.text}")
            raise SystemExit(1) from exc
        print(f"Imported {result.people} people and {result.marriages} marriages into {data_dir()}.")
        print(f"Materialized {result.derived} derived triples.")
        for warning in result.warnings:
            print(f"  warning: {warning.text}")
        return
    if args.cmd == "materialize":
        derived = materialize()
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
