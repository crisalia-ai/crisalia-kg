"""Tests for `ricerca_normattiva.download_packages`."""

import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from ricerca_normattiva import download_packages as C


def _zip(p, nomi):
    with zipfile.ZipFile(p, "w") as z:
        for n in nomi:
            z.writestr(n, "<akomaNtoso/>")


def test_conta_zip_atti_e_versioni(tmp_path):
    z = tmp_path / "a.zip"
    _zip(z, ["ATTO1/v1.xml", "ATTO1/v2.xml", "ATTO2/v1.xml"])
    c = C.conta_zip(str(z))
    assert c["atti"] == 2 and c["versioni"] == 3 and c["primo_file_corrotto"] is None


def test_carica_celle_ordinate(tmp_path):
    p = tmp_path / "s.json"
    p.write_text(json.dumps({"celle": {"PLE": {"1966": 299, "1950": 5}, "DCT": {"1939": 2}}}))
    assert C.carica_celle(str(p)) == [("DCT", "1939", 2), ("PLE", "1950", 5), ("PLE", "1966", 299)]
