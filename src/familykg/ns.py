"""Namespaces for the family graph."""

from rdflib import Namespace

BASE = "https://w3id.org/family-graph/"
FHKB = Namespace(BASE + "fhkb/")
PERSON = Namespace(BASE + "id/")
APP = Namespace(BASE + "app/")
EDIT = Namespace(BASE + "edit/")
VOCAB = Namespace(BASE + "vocab/")
SCHEMA = Namespace("https://schema.org/")

PREFIXES = f"""\
PREFIX fhkb: <{FHKB}>
PREFIX person: <{PERSON}>
PREFIX app: <{APP}>
PREFIX schema: <{SCHEMA}>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
PREFIX owl: <http://www.w3.org/2002/07/owl#>
"""
