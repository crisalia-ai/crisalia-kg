"""Tests for `parser.vigenza`, `parser.config`, `parser.lettori` and other modules."""

import json
import re
import xml.etree.ElementTree as ET

from parser import vigenza as V
from parser.config import carica
from parser.lettori import akn


def test_d15_nel_corpo_nessuna_risalita_e_fermo_dichiarato():
    prov = {"dlgs-1997-490": {"eId": "x"}, "dlgs-1997-490/somm-1": {"nome": "Sommario"}}
    nid = "dlgs-1997-490/somm-1/par-2"
    k = V._nodo_con_provenienza(prov, nid)
    assert k == nid and k not in prov
    interno = {}
    V.blocco_d15(interno, nid, "20000101")
    assert interno["fermi_dichiarati"] == [
        {"regola": "D15", "dove": nid, "versione_giorno_prima": "20000101", "motivo": V.MOTIVO_D15}
    ]
    assert "versione rossa" in V.MOTIVO_D15


def test_d15_applica_non_indicizza_piu_la_provenienza_senza_controllo():
    import inspect

    sorg = inspect.getsource(V.applica)
    assert "prov_dp[_nodo_con_provenienza(" not in sorg
    assert "if k_prov not in prov_dp:" in sorg and "blocco_d15(" in sorg


def test_fermo_dichiarato_e_l_errore_della_versione_nel_pilota(tmp_path):
    from ricerca_normattiva.reading import esito_versione

    out = tmp_path / "o0"
    (tmp_path / "o0_interno").mkdir()
    (tmp_path / "o0_interno" / "esiti.json").write_text(
        json.dumps({"x-1": {"fermo_dichiarato": ["D15 x-1/somm-1/par-2: " + V.MOTIVO_D15], "controlli": []}}),
        encoding="utf-8",
    )
    e = esito_versione(str(out), "x-1", 1, 1.0)
    assert e["verde"] is False
    assert e["errore"].startswith("rosso dichiarato: D15 x-1/somm-1/par-2")
    assert e["rossi_dichiarati"] == 1


def test_segnaposto_della_presente_lettera():
    rx = carica()["abrogazione"]["segnaposto_partizione"]
    assert re.fullmatch(rx, "A L. 27 DICEMBRE 2019, N. 160 HA CONFERMATO L'ABROGAZIONE DELLA PRESENTE LETTERA.")
    assert re.fullmatch(rx, "LA L. 27 DICEMBRE 2006, N. 296 HA CONFERMATO L’ABROGAZIONE DELLA PRESENTE LETTERA")
    assert re.fullmatch(rx, "IL D.LGS. 9 APRILE 2008, N. 81 HA CONFERMATO L'ABROGAZIONE DEL PRESENTE ARTICOLO")
    assert not re.fullmatch(
        rx, "Ai fini della presente legge si intende per lavoratore la persona che svolge un'attivita'."
    )


def test_frammento_della_presente_parola():
    rx = re.compile(carica()["abrogazione"]["frammento"])
    t = (
        "Le somme sono versate all'entrata. IL D.LGS. 24 MARZO 2025, N. 33 HA CONFERMATO L'ABROGAZIONE DELLA PRESENTE "
        "PAROLA."
    )
    m = rx.search(t)
    assert (
        m
        and m.group(0).strip().startswith("IL D.LGS. 24 MARZO 2025, N. 33 HA CONFERMATO")
        and m.group(0).rstrip().endswith("PAROLA.")
    )
    t2 = "Testo. IL D.LGS. 24 MARZO 2025, N. 33 HA CONFERMATO L'ABROGAZIONE DEL PRESENTE PERIODO."
    assert rx.search(t2)


X = akn.NS[1:-1]


def _corpo():
    xml = (
        "<mainBody xmlns='%s'><paragraph><content><p>Tabella F</p></content></paragraph>"
        "<paragraph><content><p>-------------</p><p>AGGIORNAMENTO (7)</p>"
        "<p>Il D.L. 2 luglio 2007, n. 81, convertito con modificazioni dalla L. 3 agosto 2007, n. 127, ha disposto "
        "(con "
        "l'art. 6, commi 1 e 2) che: \"1. All'accantonamento ... e' apportata la seguente variazione in aumento:</p>"
        "<table><tr><th><p/></th><th><p>2007    - </p></th><th><p>2008 - </p></th><th><p>2009 - </p></th></tr>"
        "<tr><td><p/></td><td><p>(migliaia di euro) </p></td><td><p/></td><td><p/></td></tr>"
        "<tr><td><p>Ministero dell'economia e delle finanze.... </p></td><td><p> 68.300  - </p></td></tr></table>"
        "<p>2. L'autorizzazione di spesa ... e' integrata di 69 milioni di euro per l'anno 2007.\"</p>"
        "</content></paragraph></mainBody>"
    ) % X
    return ET.fromstring(xml)


def test_tabella_dentro_la_nota_dell_allegato_va_nell_apparato():
    voci = akn._voci_allegato(_corpo(), [], False)
    righe_ = [v for k, v in voci if k == "riga"]
    _, app, _ = akn.stacca_apparato(righe_)
    k_app = next(k for k, (tipo, v) in enumerate(voci) if tipo == "riga" and v == app[0])
    assert any(t == "tabella" for t, _ in voci[k_app:])
    app2 = akn._apparato_con_tabelle(voci[k_app:])
    for cella in (
        "2007 -",
        "2008 -",
        "2009 -",
        "(migliaia di euro)",
        "Ministero dell'economia e delle finanze....",
        "68.300 -",
    ):
        assert cella in app2, cella
    assert app2.index("2007 -") > app2.index(app[2]) and app2[-1].startswith("2. L'autorizzazione")
    assert [r for r in app2 if r in app] == app
    assert [v for t, v in voci[:k_app]] == ["Tabella F"]


def test_apparato_senza_tabelle_non_cambia():
    voci = [("riga", "-------------"), ("riga", "AGGIORNAMENTO (1)"), ("riga", "Il D.L. ... ha disposto che ...")]
    assert akn._apparato_con_tabelle(voci) == [v for _, v in voci]
