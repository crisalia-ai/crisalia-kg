"""Tests for `ricerca_normattiva.storicizza`."""

import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ricerca_normattiva import storicizza as S

XML = b"""<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act><meta>
<lifecycle source=""><eventRef date="1701-01-01" eId="e0" source="ro1"/><eventRef date="1717-01-01" eId="e1" source="rp1"/>
<eventRef date="1990-05-02" eId="e2" source="rp2"/></lifecycle>
<references source=""><original eId="ro1" href="/akn/it/act/regioDecreto/stato/1861-04-28/1/!main"/>
<passiveRef eId="rp1" href="/akn/it/act/regioDecreto/stato/1877-12-20/4211/!main"/>
<passiveRef eId="rp2" href="/akn/it/act/legge/stato/1990-04-01/9/!main"/></references></meta></act></akomaNtoso>"""


def test_eventi_con_data_non_plausibile_vuota_e_dichiarata():
    ev, _ = S.metadati_akn(XML)
    assert [(e["data"], e.get("data_fonte"), e.get("flag")) for e in ev] == [
        (None, "1701-01-01", ["data_fonte_non_plausibile"]),
        (None, "1717-01-01", ["data_fonte_non_plausibile"]),
        ("1990-05-02", None, None),
    ]
