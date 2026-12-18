# CRISALIA-KG: construction pipeline

CRISALIA-KG is a temporal knowledge graph of Italian legislation. This repository builds it from the multi-version
Akoma Ntoso (AKN) packages of Normattiva Open Data (https://dati.normattiva.it). Every act is read version by version.
The graph records the partitions of each act (articles, paragraphs, letters, annexes), the validity interval of each
partition, the events in the life of the act, the amendments between acts and the citations.

A build produces CSV files for `neo4j-admin database import`, a Neo4j dump, a Cypher creation script and an
N-Triples export with ELI and OWL-Time terms. [docs/CODE_GUIDE.md](docs/CODE_GUIDE.md) describes the phases and the
code; [docs/RDF_SCHEMA.md](docs/RDF_SCHEMA.md) describes the RDF mapping.

## Install

Python 3.12 is required.

```
python3.12 -m venv .venv
. .venv/bin/activate
pip install -e ".[test]"
```

Optional extras: `neo4j` (scripts that query a running database), `pdf` (Docling and RapidOCR, for annexes printed as
images), `rdf` (pyoxigraph and rdflib, for the RDF checks).

## Reproduce

1. Clone the repository and enter it:

   ```
   git clone https://github.com/OWNER/REPO crisalia-kg && cd crisalia-kg
   ```

2. Install as above, then run the unit tests with `make test`.

3. Build the graph of the six acts in `samples/`:

   ```
   make sample
   ```

   The output is in `build/sample`: one history per act in `lettura/storico/`, the CSV files and `MANIFEST.json` in
   `grafo/csv/`, the Cypher script in `cypher/`. No network and no database are needed.

4. Build the whole graph on a Slurm cluster. The build needs Neo4j 5.26 Community, a JDK 21, the AKN packages of
   Normattiva Open Data (one zip per act type and year) and the catalogue of the acts. Copy `configs/build.yaml`, fill
   in its `<path-to-...>` placeholders and the Slurm partition (section `slurm`), then run from a clean checkout:

   ```
   cp configs/build.yaml ../my_build.yaml
   make build OUT=/path/to/output CONFIG=../my_build.yaml
   ```

   With `scarica: 1` and `catalogo: 1` in section `fasi` of the configuration, the build downloads the packages and
   writes the catalogue itself. The download takes several days, because the portal limits the request rate. The
   reference build took 8.7 hours of wall-clock time and 342 CPU hours with the default resources.

5. Check the sample against its stored fingerprint:

   ```
   make fingerprint
   ```

   It runs the sample and compares the SHA-256 of its histories and act records with `samples/FINGERPRINT`.

`make build` runs `hpc/costruisci/costruisci.sh`. The script freezes the code of `HEAD` into `OUT/codice`, submits one
job per phase and returns. `--set section.key=value` overrides a value of the configuration, `--prova` prints the jobs
without submitting them, `--riprendi` resumes an interrupted build.

The Official Gazette PDF files are not distributed. Three optional checks read them; without them each check is skipped
with one log line and the output is the same (see "Text check" in `docs/CODE_GUIDE.md`).

## Outputs of a build

| path in `OUT` | content |
|---|---|
| `grafo/csv/` | CSV files for `neo4j-admin database import` and `MANIFEST.json` |
| `cypher/` | Cypher creation script and import command |
| `dump/neo4j.dump` | dump of the database |
| `ESITO_RIPRODUZIONE.json` | counts and graph fingerprint before the dump (A) and after loading it into a new instance (B) |
| `controlli/CONTROLLI.json` | the integrity checks K01-K30 |
| `MARCA_ATTI.tsv` | per-act outcome of the checks, also written on the `Atto` nodes |
| `log/` | environment, times, CPU hours and peak memory of every phase |
| `SHA256SUMS` | checksums of the outputs |

The RDF export runs on the CSV files: `sbatch -p PARTITION rdf/job_converti.sh CSV_DIR OUT_DIR`, then
`rdf/job_verifica.sh`.

Graph labels, property names, configuration keys and identifiers are in Italian, as in the published graph.

## License

Code: Apache License 2.0 (`LICENSE`, `NOTICE`). The sample acts in `samples/` are Normattiva Open Data, CC BY 4.0
(see `samples/README.md`).

## Citation

Cite the archived release, DOI 10.5281/zenodo.25373610 (metadata in `CITATION.cff`).
