"""Shared fixtures: the sample family in a temporary data folder.

Tests marked ``llm`` call the configured model. They are skipped, not failed,
when no API key is configured.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from rdflib import Literal, URIRef
from rdflib.namespace import RDFS

from familykg.importing import load_sample
from familykg.ns import PERSON
from familykg.settings import load_settings
from familykg.store import Store


def pytest_collection_modifyitems(config, items):
    if load_settings().ready:
        return
    skip = pytest.mark.skip(reason="no model API key configured (.env or ANTHROPIC_API_KEY)")
    for item in items:
        if "llm" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session")
def _sample_template(tmp_path_factory) -> Path:
    data = tmp_path_factory.mktemp("sample-data-folder")
    load_sample(data)
    return data


@pytest.fixture()
def sample_data(_sample_template, tmp_path) -> Path:
    """A writable data folder holding the imported, materialized sample family."""
    data = tmp_path / "data"
    shutil.copytree(_sample_template, data)
    return data


@pytest.fixture(scope="session")
def sample_store(_sample_template) -> Store:
    """A read-only store over the sample family. Do not write through it."""
    return Store(data=_sample_template)


# Record ids in sample-data/family.ged, in the order of scripts/make_sample_data.py.
SAMPLE_KEYS = (
    "thomas_sr hannah mary edmund sarah william eliza thomas_jr florence agnes henry george clara lucy "
    "arthur edith walter mabel frederick harold winifred ruth ernest albert doris ada leonard peter "
    "margaret stanley joan norman iris helen gladys robert susan catherine brian emily"
).split()
P = {key: PERSON[f"I{402100000100 + n}"] for n, key in enumerate(SAMPLE_KEYS, start=1)}


def label(graph, person: URIRef) -> str:
    return str(graph.value(person, RDFS.label))


def one(graph, text: str) -> URIRef:
    hits = [s for s in graph.subjects(RDFS.label, Literal(text)) if isinstance(s, URIRef)]
    assert len(hits) == 1, text
    return hits[0]
