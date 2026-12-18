# Code guide

This guide describes the phases of the build. For each phase it gives the input, the output and the code. Identifiers,
configuration keys and graph property names are in Italian, because they are the schema of the published graph.

Graph model: nodes `Atto` (act), `Partizione` (partition), `Allegato` (annex), `Intervallo` (validity interval of a
partition), `Evento` (event in the life of an act) and `Ambiguo` (citation target that cannot be resolved to one act);
relationships `CONTIENE`, `HA_INTERVALLO`, `SEGUE`, `HA_ALLEGATO`, `EVENTO`, `CAUSATO_DA`, `NOVELLA`, `MODIFICA`,
`ABROGATO_DA`, `CITA`, `CITA_AMBIGUA`.

The build runs as a chain of Slurm jobs. `hpc/costruisci/costruisci.sh` freezes the code of `HEAD` into `OUT/codice`,
reads the configuration (`hpc/costruisci/leggi_config.py`) and submits one job per phase (`hpc/costruisci/fase.sh`,
`hpc/costruisci/istanza.sbatch`). The sample run (`scripts/run_sample.sh`) calls the same modules on six acts.

## Source

| | |
|---|---|
| input | the Normattiva Open Data API. |
| output | one zip of multi-version AKN files per act type and year (cells split by month when too large), a download manifest, and the catalogue of the acts (TSV, one row per editorial code). |
| code | `ricerca_normattiva.portale` (API client, one request every `intervallo` seconds, lock file shared by processes), `ricerca_normattiva.download_packages` (download per cell, resumable through the manifest), `ricerca_normattiva.frame` (catalogue from the zip files, no network). Phases `scarica` and `catalogo`. |

## Reading

| | |
|---|---|
| input | the zip files, the catalogue and `configs/parser.yaml`. |
| output | for every act and version, a tree of partitions (articles, paragraphs, letters, annexes) with text and validity status, and one outcome record per act in `lettura/atti/`. |
| code | `src/parser`. `parser.lettori.akn` reads the AKN 3.0 multi-version text; `parser.schema` defines the output and builds the ids from the numbers in the source (`dlgs-2008-81/art-3/com-1`); `parser.struttura` recognises containers, articles, paragraphs and headings; `parser.vigenza` turns the placeholders of repealed parts into dates and flags; `parser.punti_allegati` and `parser.tabelle_caratteri` read annex points and tables drawn with characters. `ricerca_normattiva.reading` runs the parser on every act (`base`, `task`, `atto_d1`); `ricerca_normattiva.dividi_campione` splits the acts into class SM (one act per process) and class G (large acts, read version by version by `ricerca_normattiva.grandi`). Phases `base`, `sm`, `gp`, `gw`, `gr`. |

## Comparison

| | |
|---|---|
| input | the parser output of every version of an act. |
| output | one history per act in `lettura/storico/` (gzip JSON): validity intervals per partition, events, amendments (`NOVELLA`, `MODIFICA`) and citations with their origin. The union phase merges the histories of all processes. |
| code | `ricerca_normattiva.storicizza` compares consecutive versions partition by partition. `ricerca_normattiva.repeal_dates` dates every repeal placeholder from the version of the day before (rule D1). `ricerca_normattiva.manifest_lettura` merges the readings and checks them against the catalogue. Phase `unione`. |

## Resolution

| | |
|---|---|
| input | the merged histories and the catalogue. |
| output | CSV files for `neo4j-admin database import` and `MANIFEST.json` with counts and checksums. |
| code | `ricerca_normattiva.grafo_esporta` writes the CSV files and resolves each citation to an act or to an `Ambiguo` node; `src/grafo/citazioni.py` resolves citations against the structure of the cited act; `ricerca_normattiva.cita_ripetuti` chooses the target of a canonical id shared by several acts; `ricerca_normattiva.time_config` derives repeal states and dates (parameters in `configs/time_config.yaml`); `ricerca_normattiva.annessi_data` dates the articles of annexed texts (rule D5). `src/extraction/law_extractor.py` reads the repealing act from the text of a repeal placeholder. Phase `esporta`. |

## Rules

| | |
|---|---|
| input | the CSV files of the resolution phase and `configs/corrections.yaml`. |
| output | the corrected CSV files. Source values are kept. Every derived value is marked `ricavato` with the rules that produced it. |
| code | `ricerca_normattiva.correggi`. The switches are in the build configuration, section `regole`. Phase `correggi`. |

Rule labels are values in the data. `D1`-`D15` are rules of the reading on validity, dates and annexes. The correction
rules are:

| rule | effect |
|---|---|
| R0 | An interval that existed only in a version replaced on the same day, with a twin in the same act (same fingerprint, same start), is marked as a renumbering duplicate. |
| R1 | A partition whose text starts with the placeholder of a lapsed decree gets the state `decaduto`. |
| R1b | The lapsed-decree placeholder is also recognised on partitions that are not paragraphs. |
| R2 | A self-amendment gets a reason (Constitutional Court, lapse, original publication, missing link). |
| R3 | The editorial notes of `MODIFICA` relationships are classified (graphic format, lapse, Constitutional Court, repeal, replacement, amendment, insertion). |
| R3b | Annex and table titles are not editorial notes; the class `modifica` is kept only when the word is upper case in the source. |
| R4 | A derived `NOVELLA` whose start interval was merged away is flagged. |
| R5 | The amending act is taken from the number and date in the note, within a window of 15 days. |
| R6 | Citations of acts that did not exist yet are marked anachronistic; citations of the 1942 civil code in older texts point to the 1865 civil code. |
| R8 | The R4 check is also applied to the `NOVELLA` relationships of the source. |

Corrections of single acts are declared in `configs/parser.yaml`, each with its evidence.

## Loading

| | |
|---|---|
| input | the corrected CSV files. |
| output | the Cypher creation script, the Neo4j dump `dump/neo4j.dump`, and `ESITO_RIPRODUZIONE.json` with the counts and the graph fingerprint. |
| code | `ricerca_normattiva.export_cypher` writes the Cypher script. `hpc/costruisci/istanza.sbatch` imports the CSV files into instance A, builds the indexes, writes the per-act marks, computes fingerprint A and writes the dump; then it loads the dump into instance B and computes fingerprint B. `ricerca_normattiva.impronta` computes the fingerprint: SHA-256 over canonical JSON rows of every node and relationship, combined independently of order. A must equal B. |

## Checks

| | |
|---|---|
| input | the running instance B and the CSV files. |
| output | `controlli/CONTROLLI.json`, `MARCA_ATTI.tsv` and the outcome of the build. |
| code | `ricerca_normattiva.checks` runs the integrity checks K01-K30 and compares the graph by class with a previous release. Each check has an action: `BLOCCA` stops the build, `AVVISO` and `MISURA` are reported, `TEST` is covered by unit tests. `ricerca_normattiva.controllo_k` stops the export when an act has `<article>` elements in the AKN body and no partition, unless it is listed in `configs/declared_unreadable_acts.tsv`. `ricerca_normattiva.marca_atti` writes the per-act outcome. `hpc/costruisci/esito.py` writes the outcome of the build. |

Some data names are in Italian: `verde_storico` (Atto CSV and RDF) and `verde_controlli` (Atto node) mean the checks passed, `cause_rosso` lists why they failed, the record keys `verde` and `rossi` hold the outcome and the failed checks, and the `WP5_*` keys in `MANIFEST.json` count time-model cases. A later release will rename them.

## RDF

| | |
|---|---|
| input | the CSV files. |
| output | one N-Triples file with ELI and OWL-Time terms. |
| code | `rdf/converti.py` (mapping in `rdf/rdf.yaml`, described in `docs/RDF_SCHEMA.md`); `rdf/termini_rdf.py` checks that every ELI and OWL-Time term exists in local copies of the ontologies; `rdf/verifica_rdf.py` checks syntax and counts with pyoxigraph and rdflib; `rdf/sparql_sottoinsieme.py` runs the SPARQL form of two queries of `queries/` on a subset and compares the rows with the Cypher results. |

## Text check

| | |
|---|---|
| input | the raw AKN source of a version and the parser output. |
| output | the completeness report of the version. A version that loses text fails and its act is not marked as read. |
| code | `parser.completezza_grezza` checks that every piece of text of the source is found in the output or is discarded with a listed reason (`completezza_grezza.motivi_scarto` in `configs/parser.yaml`). It does not use the reader code. |

Three optional checks compare text with the Official Gazette PDF, which is not distributed (path `gazzetta_pdf`, or a
path with its sha256 in `configs/parser.yaml`). Without the PDF each check is skipped with one line on standard error
(`controllo sul PDF saltato, file assente: ...`) and no text changes.

| check | code | what it compares |
|---|---|---|
| second reading of tables drawn with characters | `tabelle_caratteri.pdf_seconda_lettura` | the cells of the rebuilt table with the words of the declared pages |
| corrections from the Gazette | `punti_allegati.dalla_gazzetta` | the corrected paragraph with the declared pages; the correction is applied in any case |
| completeness of the corrections | `completezza_grezza._correzioni_statiche` | the same pages, in the completeness report |

## Configuration files

| file | content |
|---|---|
| `build.yaml` | Build configuration, two levels, scalars only: environment, Slurm partition, inputs, phase switches, rule switches, resources, expected counts and fingerprint. Paths are placeholders `<path-to-...>`. |
| `parser.yaml` | Parser settings: numbering, placeholders, validity, the register of acts with reserved ids, the declared corrections and annex handling. Local paths are placeholders `<path-to-...>`; the graph build does not need them. |
| `corrections.yaml` | Expressions of the correction rules. |
| `time_config.yaml` | Parameters of the temporal model. |
| `annexes.yaml` | Parameters of annex dates and annex text. |
| `estrazione.yaml` | Settings of reference extraction (`law_extractor.py`). |
| `atti_aggiunti.yaml` | Register of acts added outside `parser.yaml` (empty). |
| `declared_unreadable_acts.tsv` | Acts with `<article>` elements in the AKN body and no readable partition. |

## Environment variables

| variable | used by | default |
|---|---|---|
| `KG_PARSER_CONFIG`, `KG_TEMPO_CONFIG`, `KG_ALLEGATI_CONFIG`, `KG_ESTRAZIONE_CONFIG` | replace `parser.yaml`, `time_config.yaml`, `annexes.yaml`, `estrazione.yaml` | the files in `configs/` |
| `TESSERACT_BIN`, `TESSDATA_DIR`, `OCR_CACHE_DIR` | OCR of annexes printed as images | `tesseract`, `tessdata`, `cache_ocr` |
| `PROTECTED_OUTPUT_DIRS` | `parser.costruisci`, `akn_markers.akn_articoli`: `:`-separated folder names where no output is written | `deliverable` |
| `NEO4J_PASSWORD` or `NEO4J_AUTH` | scripts that query a running instance | none |
| `GAZZETTA_PDF_DIR` | two tests that read an Official Gazette PDF file (skipped without it) | `gazzetta_pdf` |
| `RDF_CODE_DIR`, `RDF_PYTHON` | `rdf/job_*.sh` | submit directory, `python3` |

## Determinism

The history of each act depends only on its AKN versions and on the configuration, not on the number of processes or
on the order of execution. The graph fingerprint does not depend on row order.
