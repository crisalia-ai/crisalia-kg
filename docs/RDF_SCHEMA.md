# RDF schema of the graph and mapping to the ontologies

Output: compressed N-Triples (`grafo.nt.gz`), written by `rdf/converti.py` with `rdf/rdf.yaml` from the CSV files of
`neo4j-admin import`.

## Namespaces

| prefix | IRI | status |
|---|---|---|
| (data) | `https://w3id.org/crisalia-kg/id/` | set in `rdf.yaml` |
| `v:` | `https://w3id.org/crisalia-kg/vocab#` | vocabulary of the graph |
| `eli:` | `http://data.europa.eu/eli/ontology#` | ELI 1.5, `ontologie/eli_cellar.owl` (sha256 `35bba63a…`), from `http://publications.europa.eu/resource/distribution/eli/owl/owl/eli.owl` |
| `time:` | `http://www.w3.org/2006/time#` | OWL-Time Recommendation of 2017-10-19 (versionIRI `time#2016`, dct:modified 2017-04-06), `ontologie/time.ttl` (sha256 `251bd697…`), from `https://www.w3.org/2006/time` |

IRI of a node = data namespace + `id` of the node, encoded with `quote(id, safe="/-_.~!$&'()*+,;=:@")` (`#` becomes
`%23`). Every node has `rdf:type v:<Label>`, `v:id` and every non-empty property of the CSV as `v:<name>` (lists: one
value per triple).

## Nodes

| label (Neo4j) | RDF classes | ELI / OWL-Time properties added |
|---|---|---|
| Atto | `v:Atto`, `eli:LegalResource` | `eli:id_local` (id); `eli:in_force` → `eli:InForce-inForce` (in force) / `eli:InForce-notInForce` (repealed); `eli:date_no_longer_in_force` |
| Partizione | `v:Partizione`, `eli:LegalResourceSubdivision` | `eli:id_local`; `v:di_atto` → act |
| Allegato | `v:Allegato`, `eli:LegalResource` | `v:di_atto` → act |
| Intervallo | `v:Intervallo`, `eli:LegalExpression`, `time:Interval` | `eli:realizes` → partition; `time:hasBeginning` → `<iri/dal>`, `time:hasEnd` → `<iri/al>`; each a `time:Instant` with `time:inXSDDate` |
| Evento, Ambiguo | `v:Evento`, `v:Ambiguo` | `v:` only |

## Relationships

| type (Neo4j) | RDF form | predicate |
|---|---|---|
| CONTIENE | direct triple | `eli:has_part` |
| HA_INTERVALLO | direct triple | `eli:is_realized_by` |
| SEGUE | direct triple (interval → next interval) | `time:before` |
| HA_ALLEGATO | direct triple | `eli:has_annex` |
| EVENTO | direct triple | `v:evento` |
| CAUSATO_DA | direct triple | `v:causato_da` |
| NOVELLA | reified resource `v:Novella` + direct triple | `eli:amends` |
| MODIFICA | reified resource `v:Modifica` + direct triple | `eli:amends` |
| ABROGATO_DA | reified resource `v:Abrogazione` + direct triple | `eli:repealed_by` |
| CITA | reified resource `v:Citazione` + direct triple | `eli:cites` |
| CITA_AMBIGUA | reified resource `v:CitazioneAmbigua` + direct triple | `v:cita_ambigua` |

Reified resource: `<data>_arco/<file>/<row>` with `v:tipo_arco`, `v:sorgente`, `v:destinazione` and the properties of
the relationship (`ricavato`, `flag`, `regole_v31`, dates, classes, ...) as `v:<name>`, so that no property of a
relationship is lost.

## Check of the terms against the official files (`termini_rdf.py`)

All 21 terms used exist in the downloaded files, with this type:

| term | type in the official file |
|---|---|
| eli:LegalResource, eli:LegalExpression | class (rdf:Description with rdf:type owl:Class) |
| eli:LegalResourceSubdivision | owl:Class |
| eli:id_local, eli:date_no_longer_in_force | owl:DatatypeProperty |
| eli:in_force, eli:realizes, eli:is_realized_by, eli:has_part, eli:has_annex, eli:amends, eli:repealed_by, eli:cites | owl:ObjectProperty |
| eli:InForce-inForce, eli:InForce-notInForce | owl:NamedIndividual |
| time:Interval, time:Instant | owl:Class |
| time:hasBeginning, time:hasEnd, time:before | owl:ObjectProperty (before is also a TransitiveProperty) |
| time:inXSDDate | owl:DatatypeProperty |

## Limitations

- The data IRIs and the vocabulary use the w3id namespace `https://w3id.org/crisalia-kg/`; the w3id redirect is
  not active yet.
- `eli:has_part`, `eli:amends`, `eli:repealed_by` and `eli:cites` are also used between partitions (subdivisions), not
  only between acts. ELI 1.5 declares them on `eli:LegalResource`, of which `eli:LegalResourceSubdivision` is a
  subclass, so the use is consistent.
- `time:before` is transitive: an OWL reasoner derives its closure; the explicit triples link consecutive intervals only.
- Intervals without an end (`al` empty) have no `time:hasEnd`.

