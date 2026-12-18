"""Tests for `parser.vigenza`, `parser.normattiva`, `ricerca_normattiva.storicizza`."""

import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from parser import vigenza
from parser.normattiva import DatoMancante
from ricerca_normattiva import storicizza as S

AVV = " ABROGATO DAL D.L. 22 DICEMBRE 2008, N. 200, CONVERTITO CON MODIFICAZIONI DALLA L. 18 FEBBRAIO 2009, N. 9))"


def _art(testo, num="1"):
    return {"id": "x/art-%s" % num, "tipo": "articolo", "num": num, "figli": [], "testo": testo}


def test_refusi_di_provvedimento_sono_segnaposto():
    for w in (
        "PROVVEIDMENTO",
        "PPROVVEDIMENTO",
        "PROVVIDEMENTO",
        "PROVVEIMENTO",
        "PROVVEDIMNTO",
        "PROVVEDIMANTO",
        "PROVVEDIEMENTO",
        "POROVVEDIMENTO",
    ):
        assert vigenza.intero(_art("((" + w + AVV)), w
    assert vigenza.intero(_art("((PROVVEDIMENTO" + AVV))
    assert not vigenza.intero(_art("((PROVVEDIMENTI VARI" + AVV))


def _ab(data, da):
    return {"stato": "abrogato", "data_testo": None, "abrogato_da": da, "data_abrogazione": data}


class _Fonte:
    def akn(self, atto_id, vig=None):
        raise DatoMancante(atto_id)


def _doc(allegato):
    art = dict(
        _art("((PROVVEDIMENTO ABROGATO DAL REGIO DECRETO 14 MAGGIO 1905, N. 227))"), vigenza=_ab(None, "rd-1905-227")
    )
    return {
        "id": "x",
        "estremi": {"tipo": "rd", "numero": 507, "anno": 1901, "data": "1901-05-05", "titolo": "T"},
        "partizioni": [art],
        "allegati": [allegato],
        "_interno": {"dubbi": []},
    }


def _all(*figli):
    return {
        "id": "x/all-senza-numero-1",
        "tipo": "allegato",
        "num": "senza-numero-1",
        "figli": list(figli),
        "vigenza": {"stato": "vigente", "data_testo": "1905-06-21", "abrogato_da": None},
    }


def _par(n, testo, vig=None):
    d = {"id": "x/all-senza-numero-1/par-%d" % n, "tipo": "paragrafo", "num": str(n), "figli": [], "testo": testo}
    if vig:
        d["vigenza"] = vig
    return d


def test_allegato_con_la_sola_intestazione_e_parti_abrogate():
    v = vigenza.stato_atto(
        _doc(_all(_par(1, "Modelli"), _par(2, "MODELLO B", _ab("1905-06-21", "rd-1905-227")))), _Fonte()
    )
    assert v["stato"] == "abrogato" and v["data_abrogazione"] == "1905-06-21" and v["abrogato_da"] == "rd-1905-227"
    for h in ("Tabella A", "Allegato B", "Convenzione."):
        assert vigenza.stato_atto(_doc(_all(_par(1, h), _par(2, "t", _ab("1905-06-21", "rd-1905-227")))), _Fonte())


def test_allegato_con_testo_vero_resta_vigente():
    ab = _ab("1905-06-21", "rd-1905-227")
    assert (
        vigenza.stato_atto(
            _doc(_all(_par(1, "Il presente modello si compila in duplice copia"), _par(2, "t", ab))), _Fonte()
        )
        is None
    )
    assert vigenza.stato_atto(_doc(_all(_par(1, "Modelli"), _par(2, "t", ab), _par(3, "MODELLO C"))), _Fonte()) is None
    assert vigenza.stato_atto(_doc(_all(_par(1, "Modelli"))), _Fonte()) is None


def _scrivi(tmp_path, versioni, grezzo_v0=None):
    L = tmp_path / "lavoro" / "PRD_1923_023U0701"
    (L / "stor").mkdir(parents=True)
    (L / "akn").mkdir()
    (L / "registro.yaml").write_text(
        json.dumps({"atti": [{"estremi": {"tipo": "rd", "data": "1923-03-01", "numero": "701"}}]})
    )
    ver = []
    for j, (ini, R, vig, manca) in enumerate(versioni):
        ver.append({"V": j, "inizio": ini, "R": R})
        (L / "akn" / ("023U0701_%s.xml" % R)).write_bytes(
            (grezzo_v0 if j == 0 and grezzo_v0 else "<akomaNtoso/>").encode("utf-8")
        )
        if manca:
            S.raccogli_versione(
                {"L": str(L), "id": "rd-1923-701", "codice": "023U0701", "ver": ver}, j, str(L / ("o%d" % j))
            )
            continue
        rec = {
            "j": j,
            "V": j,
            "inizio": S.iso(ini),
            "R": S.iso(R),
            "data_espressione": "1923-04-29",
            "partizioni": {"rd-1923-701/art-1": ["articolo", "1", "Art. 1", None, "avviso", None, vig, "rd-1923-701"]},
            "vigenza_atto": vig,
            "ref": [],
            "ins": {},
        }
        with gzip.open(L / "stor" / ("V%d.json.gz" % j), "wt", encoding="utf-8") as f:
            json.dump(rec, f)
    return {"L": str(L), "D": str(tmp_path), "id": "rd-1923-701", "codice": "023U0701", "ver": ver}


XML_V0 = (
    '<akomaNtoso xmlns="http://docs.oasis-open.org/legaldocml/ns/akn/3.0"><act><meta><identification>'
    '<FRBRExpression><FRBRdate date="1923-04-29" name=""/></FRBRExpression></identification></meta><body><article>'
    "<num>Art. unico.</num><paragraph><content><p>Sono abrogate le tariffe %s.</p></content></paragraph></article>"
    "</body></act></akomaNtoso>"
)


def test_versione_prima_non_letta_senza_avvisi(tmp_path):
    ab = {"stato": "abrogato", "data_abrogazione": None, "abrogato_da": "dlgs-2010-212"}
    ctx = _scrivi(
        tmp_path, [(None, "20101215", None, True), ("20101216", "20261031", ab, False)], XML_V0 % "precedenti"
    )
    st = S.storicizza_atto({}, ctx)
    r = st["vigenza_ricavata"]
    assert r["data_abrogazione_ricavata"] == "2010-12-16" and r["abrogato_da_ricavato"] == "dlgs-2010-212"
    assert r["regola_data_ricavata"] == "inizio_prima_versione_con_avviso_dopo_non_letta_senza_avvisi"
    assert st["vigenza_atto"]["data_abrogazione"] is None


def test_versione_prima_non_letta_con_un_avviso_nessuna_data(tmp_path):
    ab = {"stato": "abrogato", "data_abrogazione": None, "abrogato_da": "dlgs-2010-212"}
    ctx = _scrivi(
        tmp_path,
        [(None, "20101215", None, True), ("20101216", "20261031", ab, False)],
        XML_V0 % "((ARTICOLO ABROGATO DAL R.D. 1 GENNAIO 1930, N. 1))",
    )
    r = S.storicizza_atto({}, ctx)["vigenza_ricavata"]
    assert (
        r["data_abrogazione_ricavata"] is None and r["regola_data_ricavata"] == "non_ricavabile_dopo_versione_non_letta"
    )


def test_avvisi_grezzo_fuori_dai_tag():
    assert S.avvisi_grezzo(b"<p>Sono abrogate le norme <ref href='/ABROGATO'>x</ref></p>") == 0
    assert S.avvisi_grezzo("<p>((PROVVEDIMENTO ABROGATO DAL D.L. 200/2008))</p>") == 1
