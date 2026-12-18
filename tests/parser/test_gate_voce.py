"""Tests for `parser.gate_voce`, `parser.config`, `parser.rendi`."""

import json

import pytest

from parser import gate_voce
from parser.config import percorso


def _scrivi(tmp_path, nome, contenuto):
    p = tmp_path / nome
    p.write_text(
        contenuto if isinstance(contenuto, str) else json.dumps(contenuto, ensure_ascii=False), encoding="utf-8"
    )
    return tmp_path


def test_pacchetto_pulito(tmp_path):
    _scrivi(tmp_path, "a.md", "# Art. 1\n\nLe norme si applicano all'attività. Un po' di tempo.\n")
    _scrivi(tmp_path, "a.json", {"id": "dpr-1955-547", "partizioni": [{"testo": "È vietato."}]})
    _scrivi(tmp_path, "immagine.png", "⚠ non è testo")
    assert gate_voce.scansiona(tmp_path) == []


@pytest.mark.parametrize(
    "contenuto,criterio",
    [
        ("> ⚠️ **Testo ricavato da riconoscimento ottico.**", "carattere vietato"),
        ("Il senso del testo e' corretto", "frase valutativa"),
        ("Commento personale: modificato", "stringa vietata"),
        ("stato: needs_review", "stringa vietata"),
        ("le attivita' soggette", "accenti con apostrofo"),
        ("E' vietato", "accenti con apostrofo"),
        ("2. COMMA ABROGATO DALLA L. 24 DICEMBRE 2007, N. 244 .", "carattere vietato"),
        ("a) LETTERA SOPPRESSA DAL D.L. 10 AGOSTO 2023, N. 104 ;", "carattere vietato"),
        ("territoriale. PERIODO SOPPRESSO D.LGS. 3 AGOSTO 2009", "carattere vietato"),
        ("((Euro 3.000))", "carattere vietato"),
        ("🙂 fatto", "carattere vietato"),
    ],
)
def test_bloccato_md(tmp_path, contenuto, criterio):
    _scrivi(tmp_path, "a.md", contenuto + "\n")
    v = gate_voce.scansiona(tmp_path)
    assert any(x.criterio.startswith(criterio) for x in v), [x.criterio for x in v]


def test_bloccato_json_interno_e_chiavi(tmp_path):
    _scrivi(tmp_path, "a.json", {"id": "x", "_interno": {"metodo": "akn"}, "nota_fonte": "x"})
    crit = [x.criterio for x in gate_voce.scansiona(tmp_path)]
    assert any("'_interno'" in c for c in crit) and any("nota_fonte" in c for c in crit)


def test_json_con_escape_unicode(tmp_path):
    (tmp_path / "a.json").write_text('{"t": "\\u26a0 attenzione"}', encoding="utf-8")
    assert gate_voce.scansiona(tmp_path)


def test_jsonl_letto_riga_per_riga(tmp_path):
    (tmp_path / "grafo.jsonl").write_text(
        '{"da": "art-1", "a": "art-2"}\n{"nota": "Commento personale: modificato"}\n', encoding="utf-8"
    )
    v = gate_voce.scansiona(tmp_path)
    assert [(x.file, x.dove.split(" $")[0]) for x in v] == [("grafo.jsonl", "riga 2")]


def test_codice_nel_pacchetto(tmp_path):
    _scrivi(tmp_path, "render.py", 'AVVISO = "> ⚠️ **Testo ricavato da riconoscimento ottico.**"\n')
    assert gate_voce.scansiona(tmp_path)


def test_xlsx_stringhe_condivise(tmp_path):
    import zipfile

    ss = (
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<si><t>D.Lgs. 81/2008</t></si><si><t>Il senso del testo e' corretto</t></si></sst>"
    )
    with zipfile.ZipFile(tmp_path / "foglio.xlsx", "w") as z:
        z.writestr("xl/sharedStrings.xml", ss)
    crit = [x.criterio for x in gate_voce.scansiona(tmp_path)]
    assert any(c.startswith("frase valutativa") for c in crit)


def test_parentesi_annidate_ammesse(tmp_path):
    _scrivi(tmp_path, "a.md", "LCpicco > 137 dB(C)), limitandosi a determinare (LAeq in dB(A)) il livello" + chr(10))
    assert gate_voce.scansiona(tmp_path) == []


def test_simboli_di_modulo_ammessi(tmp_path):
    _scrivi(tmp_path, "a.md", "☐ sì ☐ no ✓\n")
    assert gate_voce.scansiona(tmp_path) == []


def test_cli_exit_code(tmp_path):
    _scrivi(tmp_path, "a.md", "testo pulito\n")
    assert gate_voce.main([str(tmp_path)]) == 0
    _scrivi(tmp_path, "b.md", "⚠\n")
    assert gate_voce.main([str(tmp_path)]) == 1


def test_il_pacchetto_consegnato_il_30_07_sarebbe_bloccato():
    cartella = percorso("deliverable_consegnato") / "atti"
    if not cartella.exists():
        pytest.skip("pacchetto consegnato non presente su questa macchina")
    crit = {x.criterio.split(" ")[0] for x in gate_voce.scansiona(cartella)}
    assert crit


from parser.rendi import in_markdown

DOC_ABROGATO = {
    "id": "x",
    "estremi": {"tipo": "dpr", "numero": 1, "anno": 1955, "data": "1955-04-27", "titolo": "T"},
    "allegati": [],
    "partizioni": [
        {
            "id": "x/art-1",
            "tipo": "articolo",
            "num": "1",
            "etichetta": "Art. 1.",
            "figli": [],
            "vigenza": {
                "stato": "abrogato",
                "data_testo": None,
                "abrogato_da": "dlgs-2008-81",
                "data_abrogazione": "2008-05-15",
            },
        },
        {
            "id": "x/art-2",
            "tipo": "articolo",
            "num": "2",
            "etichetta": "Art. 2.",
            "figli": [
                {"id": "x/art-2/co-1", "tipo": "comma", "num": "1", "etichetta": "1.", "testo": "Vige.", "figli": []}
            ],
        },
    ],
}


def test_forme_di_stato_della_resa_ammesse(tmp_path):
    _scrivi(tmp_path, "x.json", DOC_ABROGATO)
    _scrivi(tmp_path, "x.md", in_markdown(DOC_ABROGATO))
    assert "#### Art. 1. (abrogato)" in in_markdown(DOC_ABROGATO)
    assert gate_voce.scansiona(tmp_path) == []


@pytest.mark.parametrize(
    "cambia",
    [
        lambda md: md.replace("1. Vige.", "1. (abrogato)"),
        lambda md: md + "\nUn capoverso aggiunto.\n",
    ],
)
def test_forme_di_stato_fuori_dalla_resa(tmp_path, cambia):
    _scrivi(tmp_path, "x.json", DOC_ABROGATO)
    _scrivi(tmp_path, "x.md", cambia(in_markdown(DOC_ABROGATO)))
    v = gate_voce.scansiona(tmp_path)
    assert v and all(x.criterio == gate_voce.FORMA_DI_STATO for x in v), [(x.dove, x.criterio) for x in v]


@pytest.mark.parametrize(
    "nome,contenuto",
    [
        ("x.md", "#### Art. 1. (abrogato)\n"),
        ("x.md", "Abrogato dal 15/05/2008 (D.Lgs. 81/2008, art. 304)\n"),
        ("x.json", {"testo": "2. (abrogato)"}),
    ],
)
def test_forme_di_stato_vietate_altrove(tmp_path, nome, contenuto):
    _scrivi(tmp_path, nome, contenuto)
    assert [x.criterio for x in gate_voce.scansiona(tmp_path)] == [gate_voce.FORMA_DI_STATO]


@pytest.mark.parametrize(
    "riga",
    ["#### Art. 1. (Abrogato)", "#### Art. 2. (ABROGATO)", "3. [abrogato]", "abrogato dal 15/05/2008", "Abrogato"],
)
def test_forme_di_stato_varianti(tmp_path, riga):
    _scrivi(tmp_path, "x.md", riga + "\n")
    assert gate_voce.FORMA_DI_STATO in [x.criterio for x in gate_voce.scansiona(tmp_path)]


def test_forma_di_stato_con_fine_riga_diversi(tmp_path):
    _scrivi(tmp_path, "x.json", DOC_ABROGATO)
    (tmp_path / "x.md").write_bytes(in_markdown(DOC_ABROGATO).replace("\n", "\r\n").encode("utf-8"))
    assert gate_voce.FORMA_DI_STATO in [x.criterio for x in gate_voce.scansiona(tmp_path)]


def test_dicitura_confermato_l_abrogazione(tmp_path):
    _scrivi(tmp_path, "a.md", "IL D.LGS. 9 APRILE 2008, N. 81 HA CONFERMATO L'ABROGAZIONE DEL PRESENTE ARTICOLO\n")
    assert any(x.criterio.startswith("carattere vietato") for x in gate_voce.scansiona(tmp_path))
