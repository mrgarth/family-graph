# Family graph

Your family tree, kept on your own computer as a knowledge graph. Import the tree you already have on Ancestry, explore it as an interactive chart, fix or add people, and ask questions in plain English such as *"How is Robert related to Brian?"* or *"Which of Thomas's grandchildren were born in Fernhollow?"*. Each answer shows exactly how it was found.

**Status: a working personal project.** It runs end to end on a fictional sample family, so you can try everything before you load your own. It is built to learn and show how a small ontology, OWL reasoning and "GraphRAG" fit together, more than to be a polished genealogy product.

## What you need

1. **A Mac or a Linux computer.** Windows works too; see [Windows](#windows).
2. **Python 3.11 or newer** ([python.org/downloads](https://www.python.org/downloads/)). Python 3.12 is the best tested.
3. **Node.js 20 or newer** ([nodejs.org](https://nodejs.org/)), for the web page.
4. **An API key for a language model**, only for the Ask tab. The default is Anthropic Claude: create a key at [console.anthropic.com](https://console.anthropic.com/). Any OpenAI-compatible service works too. Everything else works without a key.

## Getting started

Download this repository (green **Code** button, then **Download ZIP**, or `git clone`), open a terminal in its folder, and run:

```bash
./start.sh
```

The first run takes a few minutes: it creates a Python environment in `.venv`, installs the Python packages and the web packages, and makes a settings file `.env`. Then it starts the app and opens <http://127.0.0.1:8642> in your browser. Next time, `./start.sh` starts in seconds. Press **Ctrl+C** in the terminal to stop.

The app only listens on your own computer (`127.0.0.1`). Your family data stays in the `user-data/` folder and is never sent anywhere, except what Ask sends to the language model you choose (see [Privacy](#privacy)).

### 1. Add your API key (for Ask)

Open **System status**, paste your key under **Language model for Ask**, and click **Save model settings**. The key is written to `.env` in this folder and is only ever shown again masked, like `sk-ant-…4f2a`. The default model is `claude-sonnet-5-5`; you can type another. To use an OpenAI-compatible service instead, choose **OpenAI-compatible API** and fill in its base URL, key and model.

You can also edit `.env` directly; `.env.example` lists the settings.

### 2. Load test data, or import your Ancestry tree

On a fresh install the **Family tree** tab says there is no data yet and offers two buttons:

- **Load test data** loads the Quillfeathers: 40 invented people over five generations, with remarriages, half-siblings and cousins of several degrees. Nobody in it is real.
- **Import a file** opens the **Data** tab.

On the **Data** tab you can import:

- GEDCOM files exported from Ancestry (`.ged`)
- Turtle files (`.ttl`) that use this app's family-relations ontology (exported by this app)

An import replaces the current family tree. The current data is backed up first (in `user-data/backups/`), and your hand edits from the Edit tab are kept. Turtle imports are checked against the rules in `ontology/shapes.ttl` first: if, say, someone has two fathers or is born before their parent, the file is refused and each problem is listed.

To get a GEDCOM out of Ancestry:

1. Sign in to Ancestry and open your tree.
2. Open the tree-name menu at the top left and choose **Tree settings**.
3. Under **Manage your tree**, choose **Export tree**. When Ancestry has prepared it, click **Download your GEDCOM file**.
4. In the app, open **Data**, choose that `.ged` file and click **Import**.

### 3. Explore

The **Family tree** tab draws everyone as a chart. Couples sit side by side and children hang from the small dot below them. Drag to move, scroll to zoom, and use the small chips on each card to show or hide that person's parents or all their ancestors (dots above the card), children or all descendants (dots below), or siblings. **Double-click** a person to edit them. The **Controls** box in the corner lists every control; click its heading to hide it.

**Layout** switches between **generations** (one row per generation, counted back from people born 2010-2030) and **absolute** (each card's height is its birth year; a year guessed from relatives is marked *estimated*).

### 4. Edit

The **Edit** tab changes a person's names, nickname, sex, dates, places, parents and spouses, or adds a new person (**+ New person**). Each save is checked against the same rules as an import, written to `user-data/edits.ttl`, and the family relationships are recomputed straight away, so a new child immediately has siblings, cousins and so on. Imports never overwrite your edits.

### 5. Ask questions

Type a question on the **Ask** tab. If a name matches more than one person, the app asks which one you mean. Next to each answer you can see how it was found: the people it recognised, the database query (SPARQL) the model wrote, any retries, and the rows the answer was written from. You can also write SPARQL yourself under **Write SPARQL yourself**.

## Your data

| Folder or file | What it holds |
| --- | --- |
| `user-data/base.ttl` | Your imported tree. Every import replaces it. |
| `user-data/edits.ttl` | Your changes from the Edit tab. Imports never touch it. |
| `user-data/derived.ttl` | Relationships worked out from the two above. Rebuilt automatically. |
| `user-data/backups/` | Copies taken before each import or edit. |
| `user-data/ask-log.jsonl` | Every question, the queries tried, and the outcome. |
| `.env` | Your model settings and API key. |

`user-data/` and `.env` are ignored by git, so they are never committed. To keep your data somewhere else, set `FAMILYKG_DATA_DIR=/path/to/folder` in `.env` or before `./start.sh`.

## Share your tree

On the **Data** tab, click **Export** to download the current family as one Turtle file (`family-tree-YYYY-MM-DD.ttl`). The file holds your imported facts plus hand edits, with no derived relationships. The other person opens this app, goes to **Data**, chooses that `.ttl` file and clicks **Import**. From the command line: `familykg export` (or `familykg export --out path.ttl`), then `familykg import path.ttl` on their machine.

## Privacy

Nothing leaves your computer except when you use **Ask**: then the question, the app's ontology (the description of the data model), and the query results for that question are sent to the model provider you configured. If the query fails, a small part of the graph around the people named in the question is sent instead; if no one is named, nothing more is sent. Your API key is sent only to that provider.

## Windows

`start.sh` is for macOS and Linux. On Windows, either use WSL (Windows Subsystem for Linux) and run `./start.sh` there, or start the two parts by hand in two PowerShell windows from this folder:

```powershell
# Window 1: the API
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e .
copy .env.example .env
.venv\Scripts\python -m familykg serve
```

```powershell
# Window 2: the web page
cd web
npm install
npm run dev
```

Then open <http://127.0.0.1:8642>.

## GoJS licence

The family chart is drawn with [GoJS](https://gojs.net) by Northwoods Software. **GoJS is a separately licensed commercial library, not part of this repository and not covered by its licence.** It is listed as a dependency in `web/package.json` and downloaded from npm when you install; no GoJS code is included here. Without a licence key GoJS runs as an evaluation build and shows a watermark in the top-left corner of the chart. Northwoods currently offers GoJS free to individuals for non-commercial use (such as learning and hobby projects); use by or for an organisation needs a purchased licence. **You are responsible for using GoJS under a licence that fits your use**: read `web/node_modules/gojs/README.md` and [gojs.net/latest/license.html](https://gojs.net/latest/license.html).

## How it works (technical)

**The model.** People, parentage, marriages, names, dates and places are RDF. Where [schema.org](https://schema.org) already has the term, the data uses it: `schema:Person`, given and family names, birth and death places, exact birth and death dates, `schema:parent`, `schema:children`, `schema:sibling` and `schema:spouse`. Everything else is this project's own small OWL vocabulary, `ontology/kin.ttl` ("Family Graph kinship terms", namespace `https://w3id.org/family-graph/kin/`, prefix `kin:`): father and mother, ancestors, full and half siblings, the property chains, sex, the marriage node, GEDCOM bookkeeping, dates as recorded (`kin:birthDatePhrase`) and the years read from them (`kin:birthYear`). `ontology/align.ttl` holds the few axioms this project states about the schema.org terms (for example that `schema:children` is the inverse of `schema:parent` and that `kin:hasFather` is a kind of `schema:parent`) and `skos:closeMatch` links to GA4GH KIN, Wikidata, FOAF and BIO; [why these choices](docs/design/base-ontology.md). The kinship vocabulary is inspired by the Family History Knowledge Base (FHKB) of Robert Stevens, Margaret Stevens, Nicolas Matentzoglu and Simon Jupp ([tutorial](https://oboacademy.github.io/obook/tutorial/fhkb/); [Stevens and Stevens, OWLED 2008](https://ceur-ws.org/Vol-432/owled2008eu_submission_29.pdf)), and reuses its pattern (assert parentage and sex, infer the rest) and many of its property names, but not its file or IRIs; it is not the published FHKB. It differs where the published FHKB, which is OWL 2 DL with symmetric and transitive siblinghood, would make people their own siblings: it stays inside OWL 2 RL so that [reasonable](https://github.com/gtfierro/reasonable) can materialize it: inverses, sub-properties, transitive ancestors, symmetric spouses and siblings. It also declares property chains (grandparent, aunt and uncle, first, second and third cousin, first and second cousin once removed, in-laws); reasonable 0.4 does not apply `owl:propertyChainAxiom`, so the app's materializer applies them. The reasoner loop repeats until a pass adds nothing. If it is still running after 10 seconds, the command line asks whether to continue, and the web app shows the same question with Continue and Stop; Stop leaves the previous inferred relationships in place. Full and half siblings come from the guarded rule in `ontology/rules/siblings.rq`: two different people, the same two recorded parents for a full sibling, exactly one shared parent for a half sibling, and brother or sister from the sibling's recorded sex, so that no one becomes their own sibling. `ontology/vocabulary.ttl` holds the kinship words as SKOS concepts, and `ontology/shapes.ttl` holds the SHACL rules that imports and edits must pass ([pySHACL](https://github.com/RDFLib/pySHACL)).

**Edits** are a patch on the imported facts: `edits.ttl` holds added triples plus `app:Retraction` statements (standard RDF reification) naming imported triples that no longer apply. The graph you see is `(base − retractions) ∪ additions`, plus what the reasoner derives.

**Questions (GraphRAG).** `src/familykg/rag/` answers in stages, each shown in the UI and logged:

1. **Entity resolution.** People named in the question are found in an alias index built from the graph (names, nicknames, name variants such as Bill for William), with fuzzy matching for misspellings and a nearby birth year to tell two people apart. If several people match, you choose.
2. **Ontology-grounded text-to-SPARQL.** The model receives a summary of the ontology read from the graph (labels, comments, domains and ranges, inverses, property chains), the kinship vocabulary, the resolved people as `VALUES` bindings, and a few example queries (`src/familykg/rag/examples/`). It writes one SELECT, ASK or CONSTRUCT query. Two SPARQL extension functions, `app:kinship(?a, ?b)` and `app:isKin(?a, ?b, "third cousin once removed")`, name relationships that no property chain covers. [Why functions, and what else was considered](docs/design/kinship-functions.md).
3. **Guardrails.** The query is parsed with rdflib; anything but SELECT, CONSTRUCT, ASK or DESCRIBE is refused, as are `SERVICE` and `FROM`; a `LIMIT` is enforced on the query algebra; it runs read-only, and a query still running after 20 seconds is stopped. A parse error, refusal or empty result goes back to the model, at most twice.
4. **Subgraph fallback.** If no query works, a two-step neighbourhood of the people named is serialised as Turtle and the model answers from that, saying so. If the question names no one, there is no fallback: the app says it could not answer rather than send the whole tree.
5. **Answer.** The model writes a short answer from the result rows only.

`familykg eval` runs 35 questions over the sample family (`tests/eval/questions.json`) and prints a score. The ask log shows which questions needed retries or the fallback, which usually means an axiom is missing from the ontology.

**Code layout.**

| Path | What it is |
| --- | --- |
| `src/familykg/` | The Python package: importers, materializer, editor, SHACL checks, the API (`api.py`, FastAPI) and the question pipeline (`rag/`) |
| `ontology/` | Ontology, vocabulary, application profile and shapes (CC BY 4.0) |
| `web/` | The web app (Next.js, React, GoJS from npm) |
| `sample-data/` | The fictional sample family as an Ancestry-style GEDCOM and as Turtle (made by `scripts/make_sample_data.py`; a test checks both give the same graph) |
| `tests/` | `pytest` tests; those marked `llm` call the model and are skipped when no key is set |

**Command line** (inside `.venv`): `familykg load-sample`, `familykg import family.ged`, `familykg export`, `familykg materialize`, `familykg backup`, `familykg eval`, `familykg serve`. Run the tests with `.venv/bin/python -m pip install -e ".[dev]"` and then `.venv/bin/python -m pytest`; the web unit tests run with `npm test` in `web/` (Node.js 22.18 or newer).

## Licence

The code is licensed under the [Apache License 2.0](LICENSE). The ontology files in `ontology/` are licensed under [CC BY 4.0](ontology/LICENSE). Dependencies keep their own licences; see [GoJS licence](#gojs-licence) above.
