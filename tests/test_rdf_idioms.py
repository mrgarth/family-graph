"""Guard against hand-rolled graph code where RDF tooling exists.

See .cursor/rules/rdf-first.mdc and .cursor/skills/rdf-first/SKILL.md.

Each check scans src/familykg with the ast module and counts offenders per file.
KNOWN lists the offenders that exist today. The test fails if a file gains an
offender, and also if a file loses one, so the list can only shrink. When you
fix one, lower its number here. When a check is right but your code is a real
exception, add it to KNOWN and give the reason in the decision log in the skill.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "familykg"

SPARQL_WORDS = re.compile(r"\b(SELECT|CONSTRUCT|ASK|INSERT|DELETE)\b")
INTERPOLATED_IRI = re.compile(r"<\{\}>")
QUERY_NAMES = {"query", "sparql", "sparql_text", "text_query"}


def _files() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def _name(path: Path) -> str:
    return path.relative_to(SRC).as_posix()


def _tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def fstring_sparql_with_iri(tree: ast.AST) -> int:
    """f-strings that write SPARQL and interpolate an IRI as <{value}>."""
    count = 0
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        shape = "".join(
            part.value if isinstance(part, ast.Constant) else "{}" for part in node.values
        )
        if SPARQL_WORDS.search(shape) and INTERPOLATED_IRI.search(shape):
            count += 1
    return count


def regex_over_query_text(tree: ast.AST) -> int:
    """re.<function>(..., query) where the subject looks like SPARQL text."""
    count = 0
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
            continue
        owner = node.func.value
        if not (isinstance(owner, ast.Name) and owner.id == "re"):
            continue
        if any(isinstance(arg, ast.Name) and arg.id in QUERY_NAMES for arg in node.args):
            count += 1
    return count


def queue_traversal(tree: ast.AST) -> int:
    """Importing deque is the usual sign of a breadth-first walk. Use a property path."""
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "collections":
            count += sum(1 for alias in node.names if alias.name == "deque")
    return count


def handwritten_shacl(tree: ast.AST) -> int:
    """Reading sh:minCount and friends by hand. Use pyshacl."""
    count = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "rdflib.namespace":
            count += sum(1 for alias in node.names if alias.name == "SH")
    return count


CHECKS = {
    "fstring_sparql_with_iri": fstring_sparql_with_iri,
    "regex_over_query_text": regex_over_query_text,
    "queue_traversal": queue_traversal,
    "handwritten_shacl": handwritten_shacl,
}

# Offenders that exist today. Lower a number when you fix one. Never raise it.
KNOWN: dict[str, dict[str, int]] = {
    "fstring_sparql_with_iri": {},
    "regex_over_query_text": {},  # the guard reads parseQuery and the algebra
    "queue_traversal": {"kinship.py": 1},  # see "Open question" in the decision log
    "handwritten_shacl": {"shapes.py": 1},  # pyshacl validates; shapes.py only reads sh: terms in pyshacl's report graph
}


def _counts(check: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for path in _files():
        n = CHECKS[check](_tree(path))
        if n:
            found[_name(path)] = n
    return found


@pytest.mark.parametrize("check", sorted(CHECKS))
def test_no_new_hand_rolled_rdf_code(check: str) -> None:
    found = _counts(check)
    known = KNOWN[check]
    worse = {f: (n, known.get(f, 0)) for f, n in found.items() if n > known.get(f, 0)}
    assert not worse, (
        f"{check}: new offenders (found, allowed) {worse}. "
        "Use the RDF-native route in .cursor/skills/rdf-first/reference.md."
    )
    better = {f: (found.get(f, 0), n) for f, n in known.items() if found.get(f, 0) < n}
    assert not better, (
        f"{check}: fixed (found, allowed) {better}. Lower the number in KNOWN."
    )
