"""Checks that every ELI and OWL-Time term used exists in local copies of the ontologies."""

import re
import sys

O = (sys.argv[1] if len(sys.argv) > 1 else "ontologie") + "/"
eli = open(O + "eli_cellar.owl", encoding="utf-8").read()
tim = open(O + "time.ttl", encoding="utf-8").read()
E = [
    "LegalResource",
    "LegalResourceSubdivision",
    "LegalExpression",
    "id_local",
    "in_force",
    "date_no_longer_in_force",
    "realizes",
    "is_realized_by",
    "has_part",
    "has_annex",
    "amends",
    "repealed_by",
    "cites",
    "InForce-inForce",
    "InForce-notInForce",
]
T = ["Interval", "Instant", "hasBeginning", "hasEnd", "inXSDDate", "before"]
for t in E:
    m = re.search(r'rdf:about="[^"]*[#/]' + re.escape(t) + r'"', eli)
    kind = ""
    if m:
        seg = eli[m.start() - 200 : m.start()]
        k = re.findall(r"<(owl:\w+|rdf:Description|skos:Concept|[\w:]+)\b", seg)
        kind = k[-1] if k else ""
        about = m.group(0)
    print("eli", t, bool(m), kind, about if m else "")
for t in T:
    m = re.search(r"^:" + re.escape(t) + r"\b", tim, re.M) or re.search(
        r"time:" + re.escape(t) + r"\s*\n?\s*(a|rdf:type)", tim
    )
    line = tim[m.start() : m.start() + 80].replace("\n", " ") if m else ""
    print("time", t, bool(m), line)
