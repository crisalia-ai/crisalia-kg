"""Tests for `parser.schema`, `parser.lettori`, `parser.struttura` and other modules."""

import copy
import xml.etree.ElementTree as ET

import pytest

from parser import schema
from parser.lettori import akn
from parser.struttura import Costruttore
from ricerca_normattiva import controllo_k

ESTREMI = {"tipo": "decreto-legge", "numero": 1, "anno": 2020, "data": "2020-01-01", "titolo": "Prova"}
INTRO = "All'articolo 1 della legge 27 dicembre 2019, n. 160, dopo il comma 1-bis, e' inserito il seguente: "


def _doc(b):
    return b.documento(ESTREMI, {"scelta": "akn"}, {"tipo": "completo"})


def _articolo_novella(atto_id, chiusa=False, seguenti=("2", "3", "4"), primo_seguente=None):
    b = Costruttore(atto_id)
    b.apri_articolo("98", "Art. 98.")
    b.comma_(
        "1",
        "1.",
        INTRO + "\"1-ter. Limitatamente all'anno 2020, il credito e' concesso." + ('"' if chiusa else ""),
        da_num=True,
    )
    for k in seguenti:
        b.comma_(k, k + ".", "Testo del comma %s che la fonte scrive come riga." % k)
    return b


def test_novella_non_chiusa_si_chiude_al_comma_seguente():
    doc = _doc(_articolo_novella("dl-2020-18"))
    art = doc["partizioni"][0]
    assert [n["id"] for n in art["figli"]] == [
        "dl-2020-18/art-98/co-1",
        "dl-2020-18/art-98/co-2",
        "dl-2020-18/art-98/co-3",
        "dl-2020-18/art-98/co-4",
    ]
    (nov,) = art["figli"][0]["figli"]
    assert nov["tipo"] == "novella" and nov["testo"].endswith("concesso.") and "Testo del comma" not in nov["testo"]
    assert art["figli"][1]["testo"] == "Testo del comma 2 che la fonte scrive come riga."


def test_la_chiusura_al_confine_e_registrata_come_dubbio():
    doc = _doc(_articolo_novella("dl-2020-18"))
    dubbi = [d["cosa"] for d in doc["_interno"]["dubbi"] if "N1, correzione 1" in d["cosa"]]
    assert len(dubbi) == 1 and "«2.»" in dubbi[0]
    assert doc["_interno"]["novelle_chiuse_al_confine"][0]["righe_dopo"] == 3


def test_il_testo_della_fonte_non_si_duplica():
    b = _articolo_novella("dl-2020-18")
    doc = _doc(b)
    righe = doc["_interno"]["testo_sorgente"].split("\n")
    assert righe.count("Testo del comma 2 che la fonte scrive come riga.") == 1


def test_novella_chiusa_dalle_virgolette_non_cambia():
    doc = _doc(_articolo_novella("dl-2020-18", chiusa=True))
    assert not [d for d in doc["_interno"]["dubbi"] if "N1, correzione 1" in d["cosa"]]
    assert "novelle_chiuse_al_confine" not in doc["_interno"]
    assert len(doc["partizioni"][0]["figli"]) == 4


def test_senza_il_comma_seguente_la_novella_resta_un_errore():
    b = _articolo_novella("dl-2020-18", seguenti=())
    b.paragrafo("Una riga di testo senza etichetta, che la novella si prende.")
    with pytest.raises(ValueError, match="novella non chiusa"):
        _doc(b)


def test_un_comma_fuori_numerazione_non_e_confine():
    with pytest.raises(ValueError, match="novella non chiusa"):
        _doc(_articolo_novella("dl-2020-18", seguenti=("7",)))


def test_confine_k_bis_e_k_piu_uno():
    b = Costruttore("dl-2008-112")
    b.apri_articolo("66", "Art. 66.")
    b.comma_(
        "7",
        "7.",
        "Il comma 7 e' sostituito dal seguente: \"Per gli anni 2010 e 2011, le amministrazioni non possono eccedere.",
        da_num=True,
    )
    b.comma_("7-bis", "7-bis.", "Un comma aggiunto.")
    b.comma_("8", "8.", "Un altro comma.")
    doc = _doc(b)
    assert [n["num"] for n in doc["partizioni"][0]["figli"]] == ["7", "7-bis", "8"]
    assert len(doc["_interno"]["novelle_chiuse_al_confine"]) == 1


def test_le_righe_dopo_il_confine_tornano_lettere_e_paragrafi():
    b = Costruttore("dl-2008-112")
    b.apri_articolo("66", "Art. 66.")
    b.comma_(
        "7",
        "7.",
        "Il comma 7 e' sostituito dal seguente: \"Per gli anni 2010 e 2011, le amministrazioni non possono eccedere.",
        da_num=True,
    )
    b.comma_("8", "8.", "Il comma 8 e' sostituito dai seguenti:")
    b.lettera_("a", "a)", "prima lettera;")
    b.paragrafo("un paragrafo dopo le lettere")
    doc = _doc(b)
    c8 = doc["partizioni"][0]["figli"][1]
    assert c8["num"] == "8" and [f["tipo"] for f in c8["figli"]] == ["lettera"]
    assert [f["tipo"] for f in c8["figli"][0]["figli"]] == ["paragrafo"]


def test_allegato_con_id_duplicati_resta_piatto_senza_correzione_dichiarata():
    from parser import punti_allegati as P

    figli = [
        {"tipo": "paragrafo", "testo": t}
        for t in ["TARIFFA", "5. Prima voce", "5. Seconda voce con lo stesso numero", "6. Altra voce"]
    ]
    al, interno = {"tipo": "allegato", "num": "1", "figli": figli}, {}
    assert P.applica(al, "dlgs-2010-212", interno) is False
    assert [f["tipo"] for f in al["figli"]] == ["paragrafo"] * 4
    (voce,) = interno["punti_allegati"]["piatti"]
    assert voce["allegato"] == "1" and "5" in voce["prova"] and "B7-2 estesa" in voce["motivo"]


def test_id_duplicati_dei_libri_prendono_un_suffisso():
    b = Costruttore("dlgs-2010-66")
    b.apri_contenitore("libro", "1", "LIBRO PRIMO")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "Testo.")
    b.apri_contenitore("libro", "I", "LIBRO I")
    b.apri_articolo("2", "Art. 2.")
    b.comma_("1", "1.", "Altro testo.")
    doc = _doc(b)
    assert [n["id"] for n in doc["partizioni"]] == ["dlgs-2010-66/lib-1", "dlgs-2010-66/lib-1-dup2"]
    assert doc["partizioni"][1]["figli"][0]["id"] == "dlgs-2010-66/art-2"
    assert schema.valida(doc) == []
    (reg,) = doc["_interno"]["id_resi_unici"]
    assert reg["id"] == "dlgs-2010-66/lib-1-dup2" and reg["num_fonte"] == "I"
    assert any("dup2" in d["cosa"] for d in doc["_interno"]["dubbi"])


def test_figli_di_una_partizione_con_suffisso_seguono_il_suo_id():
    b = Costruttore("x-1")
    b.apri_contenitore("libro", "1", "L")
    b.apri_contenitore("titolo", "I", "T")
    b.apri_contenitore("libro", "I", "L2")
    b.apri_contenitore("titolo", "I", "T2")
    doc = _doc(b)
    assert doc["partizioni"][1]["figli"][0]["id"] == "x-1/lib-1-dup2/tit-1"
    assert schema.valida(doc) == []


def test_testo_vuoto_scartato_e_registrato():
    b = Costruttore("rd-1932-1015")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("2", "2.", "Il decreto dispone:")
    b.lettera_("a", "a)", "")
    doc = _doc(b)
    assert schema.valida(doc) == []
    lett = doc["partizioni"][0]["figli"][0]["figli"][0]
    assert lett["tipo"] == "lettera" and lett["testo"] is None
    (v,) = doc["_interno"]["testi_vuoti_scartati"]
    assert v["tipo"] == "lettera" and v["partizione_scartata"] is False


def test_partizione_senza_niente_e_scartata():
    b = Costruttore("x-1")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "Testo.")
    b.paragrafo("   ")
    b.comma_("2", None, "Altro.")
    doc = _doc(b)
    assert schema.valida(doc) == []


def test_togli_testi_vuoti_scarta_la_partizione_senza_etichetta():
    b = Costruttore("x-1")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "Testo.")
    nodo = {"tipo": "paragrafo", "num": None, "figli": [], "testo": "", "_uid": 99}
    b.art["figli"][0]["figli"].append(nodo)
    doc = _doc(b)
    assert doc["partizioni"][0]["figli"][0]["figli"] == []
    assert doc["_interno"]["testi_vuoti_scartati"][0]["partizione_scartata"] is True
    assert schema.valida(doc) == []


@pytest.mark.parametrize(
    "etichetta,atteso",
    [
        ("Art. 2197-ter.1.", "2197-ter-1"),
        ("Art. 5-bis.1.", "5-bis-1"),
        ("Art. 12-quater.2.", "12-quater-2"),
        ("Art. Disposizione transitoria.", "disposizione-transitoria"),
        ("Art. Disposizione-transitoria.", "disposizione-transitoria"),
        ("Art. Articolo addizionale.", "articolo-addizionale"),
        ("Articolo addizionale", "articolo-addizionale"),
        ("Art. 7", "7"),
        ("Art. 7-bis", "7-bis"),
        ("Art. 7-ter.", "7-ter"),
    ],
)
def test_norm_num_articolo(etichetta, atteso):
    assert schema.norm_num("articolo", etichetta) == atteso


@pytest.mark.parametrize("etichetta", ["Art. Articolo transitorio", "Art. Disposizione finale", "Art. Articolo unico"])
def test_norm_num_articolo_fuori_perimetro_resta_un_errore(etichetta):
    with pytest.raises(ValueError, match="non riconosciuto"):
        schema.norm_num("articolo", etichetta)


def test_norm_num_del_suffisso_di_unicita():
    assert schema.norm_num("libro", "I~2") == "1-dup2"
    assert schema.norm_num("articolo", "5-bis~3") == "5-bis-dup3"


A = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"


class _Versione:
    data_espressione = "2026-12-10"

    def inseriti(self):
        return []


def _lettore():
    L = object.__new__(akn.LettoreAKN)
    L.atto = {"id": "x"}
    L.b = Costruttore("x")
    L.scelti = None
    L.sorgente, L.sorgente_scartata = [], []
    L.corrente = _Versione()
    L.vigenza_richiesta = None
    return L


def _allegati(coppie):
    att = "".join(
        '<attachment><doc name="%s"><mainBody><p>%s</p></mainBody></doc></attachment>' % (n, t) for n, t in coppie
    )
    return ET.fromstring('<akomaNtoso xmlns="%s"><act><attachments>%s</attachments></act></akomaNtoso>' % (A, att))


def test_allegato_senza_numero_accanto_a_un_allegato_con_etichetta_propria():
    L = _lettore()
    L._allegati(_allegati([("Allegato", "Allegato Elenco generale."), ("Tabelle-Tabella A", "TABELLA A Voci.")]))
    assert [a["num"] for a in L.b.allegati] == ["senza-numero-1", "a"]
    assert any("N1, correzione 5" in d["cosa"] for d in L.b.interno["dubbi"])


def test_allegato_unico_solo_resta_unico():
    L = _lettore()
    L._allegati(_allegati([("Allegato", "Allegato Solo.")]))
    assert [a["num"] for a in L.b.allegati] == ["unico"]
    assert not any("N1, correzione 5" in d["cosa"] for d in L.b.interno["dubbi"])


def test_tabella_senza_numero_accanto_a_un_altro_allegato():
    L = _lettore()
    L._allegati(_allegati([("Tabella", "TABELLA Voci."), ("Elenco n. 4", "ELENCO 4 Voci.")]))
    assert [a["num"] for a in L.b.allegati] == ["senza-numero-1", "4"]


def test_due_allegati_senza_numero_restano_un_errore():
    L = _lettore()
    with pytest.raises(ValueError, match="due allegati senza numero"):
        L._allegati(_allegati([("Tabella", "TABELLA Uno."), ("Tabella", "TABELLA Due.")]))


def test_la_rilettura_riparte_dallo_stato_di_prima():
    L = _lettore()
    L.b.interno["dubbi"].append({"dove": "x", "cosa": "dubbio di prima"})
    L.sorgente.append("riga di prima")
    L._allegati(_allegati([("Allegato", "Allegato Elenco generale."), ("Tabelle-Tabella A", "TABELLA A Voci.")]))
    assert L.sorgente[0] == "riga di prima" and L.sorgente.count("riga di prima") == 1
    assert [d["cosa"] for d in L.b.interno["dubbi"]].count("dubbio di prima") == 1


def _storico(atto, partizioni, articoli=None, codice="X"):
    s = {"atto": atto, "codice": codice, "partizioni": partizioni, "versioni": [{"V": 0}, {"V": 1}]}
    if articoli is not None:
        s["articoli_corpo_akn"] = articoli
    return s


def test_k_conta_gli_atti_con_articoli_e_zero_partizioni():
    st = [
        _storico("a-1", {"a-1/art-1": {}}),
        _storico("a-2", {}, {"0": 3, "1": 0}),
        _storico("a-3", {}, {"0": 0, "1": 0}),
        _storico("a-4", {}, None),
    ]
    k = controllo_k.atti_k(st)
    assert [(r[0], r[2]) for r in k] == [("a-2", 3)]


def test_k_fa_fallire_la_costruzione(tmp_path):
    with pytest.raises(SystemExit, match="controllo K fallito"):
        controllo_k.esegui([_storico("a-2", {}, {"0": 3})], str(tmp_path / "K.tsv"))
    assert "a-2" in (tmp_path / "K.tsv").read_text()


def test_k_non_fa_fallire_gli_atti_dichiarati(tmp_path):
    d = tmp_path / "dich.tsv"
    d.write_text("atto\tcausa\na-2\tDatoMancante (N6)\n", encoding="utf-8")
    k = controllo_k.esegui([_storico("a-2", {}, {"0": 3})], str(tmp_path / "K.tsv"), str(d))
    assert len(k) == 1
    assert "DatoMancante" in (tmp_path / "K.tsv").read_text()


def test_k_passa_se_tutti_gli_atti_hanno_partizioni(tmp_path):
    assert controllo_k.esegui([_storico("a-1", {"a-1/art-1": {}})], str(tmp_path / "K.tsv")) == []


def test_articoli_nel_corpo_esclude_le_novelle_e_gli_allegati():
    from ricerca_normattiva import storicizza

    x = (
        '<akomaNtoso xmlns="%s"><act><body><article><num>1</num><paragraph><content><p>testo</p>'
        "<quotedStructure><article><num>9</num></article></quotedStructure></content></paragraph></article>"
        "<article><num>2</num></article></body><attachments><attachment><doc><mainBody><article/></mainBody></doc>"
        "</attachment></attachments></act></akomaNtoso>" % A
    ).encode()
    assert storicizza.articoli_nel_corpo(x) == 2


def test_il_codice_congelato_ha_il_file_dei_dichiarati():
    from pathlib import Path

    p = Path(__file__).resolve().parents[2] / "configs" / "declared_unreadable_acts.tsv"
    d = controllo_k.leggi_dichiarati(str(p))
    assert p.exists() and len(d) == 759 and all(c.startswith("no partition read from the AKN body") for c in d.values())
    assert "dlgs-1994-626" not in d


@pytest.mark.parametrize(
    "gia_normalizzato", ["2197-ter-1", "2196-bis-1", "12-quater-2", "articolo-addizionale", "disposizione-transitoria"]
)
def test_norm_num_articolo_e_idempotente(gia_normalizzato):
    assert schema.norm_num("articolo", gia_normalizzato) == gia_normalizzato


def test_articoli_ter_1_e_addizionale_passano_dal_documento_e_dallo_schema():
    b = Costruttore("dlgs-2010-66")
    for num, et in (
        ("2197-ter.1", "Art. 2197-ter.1."),
        ("2196-bis.1", "Art. 2196-bis.1."),
        ("Articolo-addizionale", "Art. Articolo-addizionale."),
    ):
        b.apri_articolo(num, et)
        b.comma_("1", "1.", "Testo.")
    doc = _doc(b)
    assert [n["id"] for n in doc["partizioni"]] == [
        "dlgs-2010-66/art-2197-ter-1",
        "dlgs-2010-66/art-2196-bis-1",
        "dlgs-2010-66/art-articolo-addizionale",
    ]
    assert schema.valida(doc) == []


CASI_ARTICOLO_INTERO = [
    (
        "dec-1992-286",
        "Al predetto decreto 21 novembre 1987, n. 528, viene aggiunto il seguente articolo:",
        "\"Art. 34-ter (Servizio qualita' e sicurezza della sperimentazione animale). - 1. Attivita' pertinenti "
        "alla ottimizzazione "
        "della qualita' degli animali da laboratorio;",
        [
            "Presso il servizio e' istituito un comitato tecnico scientifico.",
            "Ripartizione dei posti stabiliti in organico:",
        ],
    ),
    (
        "dec-2021-119",
        "Dopo l'articolo 66 del decreto 8 dicembre 2020, e' inserito il seguente:",
        "\u00abArt. 66-bis (Iscrizione all'albo dei tirocinanti). - 1. La data d'iscrizione all'albo fa fede "
        "per l'inizio del tirocinio.",
        [
            "L'iscrizione avviene su domanda dell'interessato.",
            "Il Consiglio dell'Ordine adotta le iniziative piu' opportune.",
        ],
    ),
    (
        "legge-1988-362",
        "L'articolo 11 della legge 5 agosto 1978, n. 468, e' sostituito dal seguente:",
        "\"Art. 11. - (Legge finanziaria). - 1. La legge finanziaria non puo' contenere norme di delega.",
        ["Il disegno di legge finanziaria indica:", "Le entrate sono iscritte nel bilancio."],
    ),
    (
        "dlgs-2000-262",
        "L'articolo 6 del decreto legislativo 3 febbraio 1993, n. 29, e' sostituito dal seguente:",
        '"Art. 6. - 1. Le funzioni sono esercitate dal direttore.',
        ["Il direttore risponde al ministro.", "La nomina dura tre anni."],
    ),
    (
        "dlgs-2020-160",
        "Dopo l'articolo 49-sexies e' inserito il seguente:",
        "\u00abArt. 49-septies (Scuole nautiche). - 1. Le scuole nautiche sono autorizzate dalla provincia.",
        ["L'autorizzazione e' rilasciata a domanda.", "Le scuole comunicano i corsi."],
    ),
    (
        "dlgs-2025-169",
        "Dopo l'articolo 40 e' inserito il seguente:",
        "\u00abArt. 40-bis (Cittadini di Stati terzi). - 1. Ai cittadini di cui al comma 2 si applicano esclusivamente "
        "le disposizioni.",
        ["Ai cittadini degli Stati terzi si applicano le seguenti disposizioni:", "Restano ferme le altre norme."],
    ),
    (
        "dlgs-2000-196",
        "Dopo l'articolo 3 e' inserito il seguente:",
        "\"Art. 4 (Azioni in giudizio). - 1. Le consigliere di parita' possono agire in giudizio.",
        ["La sentenza e' comunicata alle parti.", "Le spese sono a carico dell'ente."],
    ),
    (
        "dpr-2002-157",
        "L'articolo 3 e' sostituito dal seguente:",
        "\"Art. 3 (Segretario generale). - 1. Il segretario generale e' nominato dal Presidente.",
        ["Il segretario generale dirige gli uffici.", "L'incarico dura quattro anni."],
    ),
]


def _atto_articolo_intero(atto, intro, novella, seguenti, da_num):
    b = Costruttore(atto)
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", intro + " " + novella, da_num=da_num)
    for k, t in enumerate(seguenti, 2):
        b.comma_(str(k), "%d." % k, t)
    return b


@pytest.mark.parametrize("da_num", [True, False])
@pytest.mark.parametrize("atto,intro,novella,seguenti", CASI_ARTICOLO_INTERO, ids=[c[0] for c in CASI_ARTICOLO_INTERO])
def test_una_novella_articolo_intero_non_si_chiude_ai_suoi_commi(atto, intro, novella, seguenti, da_num):
    b = _atto_articolo_intero(atto, intro, novella, seguenti, da_num)
    with pytest.raises(ValueError, match="novella non chiusa"):
        _doc(b)
    assert "novelle_chiuse_al_confine" not in b.interno


@pytest.mark.parametrize("atto,intro,novella,seguenti", CASI_ARTICOLO_INTERO, ids=[c[0] for c in CASI_ARTICOLO_INTERO])
def test_una_novella_articolo_intero_chiusa_dalle_virgolette_tiene_i_suoi_commi(atto, intro, novella, seguenti):
    b = Costruttore(atto)
    b.apri_articolo("1", "Art. 1.")
    chiusura = "\u00bb" if novella[0] == "\u00ab" else '"'
    b.comma_("1", "1.", intro + " " + novella, da_num=True)
    for k, t in enumerate(seguenti, 2):
        b.comma_(str(k), "%d." % k, t + (chiusura if k == len(seguenti) + 1 else ""))
    art = _doc(b)["partizioni"][0]
    assert [n["num"] for n in art["figli"]] == ["1"]
    (nov,) = art["figli"][0]["figli"]
    assert nov["tipo"] == "novella" and "\n2. " in nov["testo"] and "\n%d. " % (len(seguenti) + 1) in nov["testo"]


def test_il_comma_scritto_come_testo_non_fa_il_k():
    b2 = Costruttore("dl-2020-18")
    b2.apri_articolo("98", "Art. 98.")
    b2.comma_("1", "1.", INTRO + "\"1-ter. Limitatamente all'anno 2020, il credito e' concesso.")
    b2.comma_("2", "2.", "Testo del comma 2 che la fonte scrive come riga.")
    with pytest.raises(ValueError, match="novella non chiusa"):
        _doc(b2)


def _paragrafo_akn(num, *righe_p):
    n = "<num>%s</num>" % num if num else ""
    return ET.fromstring(
        '<paragraph xmlns="%s">%s<content>%s</content></paragraph>' % (A, n, "".join("<p>%s</p>" % r for r in righe_p))
    )


def _lettore_art(atto, num_art):
    L = object.__new__(akn.LettoreAKN)
    L.b = Costruttore(atto)
    L.b.apri_articolo(num_art, "Art. %s." % num_art)
    return L


def test_akn_paragraph_con_num_e_riga_k_piu_uno_chiude_la_novella():
    L = _lettore_art("dl-2020-18", "98")
    L._paragrafo_numerato(
        _paragrafo_akn(
            "1.",
            INTRO + "\"1-ter. Limitatamente all'anno 2020, il credito e' concesso.",
            "2. All'articolo 1, comma 806, della legge n. 160 sono apportate modifiche.",
        ),
        "98",
    )
    doc = _doc(L.b)
    assert [n["id"] for n in doc["partizioni"][0]["figli"]] == ["dl-2020-18/art-98/co-1", "dl-2020-18/art-98/co-2"]
    assert any("N1, correzione 1" in d["cosa"] for d in doc["_interno"]["dubbi"])


def test_akn_paragraph_senza_num_non_chiude_la_novella():
    L = _lettore_art("dl-2020-18", "98")
    L._da_righe(
        [
            ("1. " + INTRO + "\"1-ter. Limitatamente all'anno 2020, il credito e' concesso."),
            "2. All'articolo 1, comma 806, della legge n. 160 sono apportate modifiche.",
        ],
        {"eId": "art_98"},
    )
    with pytest.raises(ValueError, match="novella non chiusa"):
        _doc(L.b)


def test_akn_articolo_inserito_in_un_paragraph_con_num_non_si_spezza():
    atto, intro, novella, seguenti = CASI_ARTICOLO_INTERO[1]
    L = _lettore_art(atto, "48")
    L._paragrafo_numerato(_paragrafo_akn("1.", intro + " " + novella, "2. " + seguenti[0], "3. " + seguenti[1]), "48")
    with pytest.raises(ValueError, match="novella non chiusa"):
        _doc(L.b)


def test_la_novella_di_un_periodo_si_chiude_al_comma_seguente():
    b = Costruttore("dl-2011-201")
    b.apri_articolo("41", "Art. 41.")
    b.comma_(
        "3",
        "3.",
        "Al comma 4 e' aggiunto il seguente periodo: \"Per i contributi di cui al presente comma si applica "
        "la disciplina vigente.",
        da_num=True,
    )
    b.comma_("4", "4.", "Al fine di garantire la continuita' dei servizi, il Ministro provvede.")
    b.comma_("5", "5.", "Per le delibere del CIPE di cui al comma 4 si procede.")
    art = _doc(b)["partizioni"][0]
    assert [n["num"] for n in art["figli"]] == ["3", "4", "5"]
    assert art["figli"][0]["figli"][0]["tipo"] == "novella"
    assert "Al fine di garantire" not in art["figli"][0]["figli"][0]["testo"]


def test_la_lettera_seguente_sposta_la_chiusura_della_novella():
    b = Costruttore("dec-2001-375")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "L'allegato A del decreto legislativo n. 319 e' cosi' modificato:", da_num=True)
    b.lettera_(
        "a",
        "a)",
        'al punto I, dopo la sezione nei Paesi Bassi viene inserita la seguente sezione: "in Austria: '
        "formazione di base particolare per infermieri;",
    )
    b.lettera_("b", "b)", "il punto 5 e' sostituito da una nuova formulazione.")
    b.comma_("2", "2.", "All'allegato B del decreto legislativo n. 319 sono soppresse parole.")
    doc = _doc(b)
    art = doc["partizioni"][0]
    assert [n["num"] for n in art["figli"]] == ["1", "2"]
    co1 = art["figli"][0]
    assert [(f["tipo"], f["num"]) for f in co1["figli"]] == [("lettera", "a"), ("lettera", "b")]
    assert co1["figli"][0]["figli"][0]["tipo"] == "novella" and "b)" not in co1["figli"][0]["figli"][0]["testo"]
    assert co1["figli"][1]["testo"].startswith("il punto 5")
    assert any("lettera" in d["cosa"] and "N1, correzione 1" in d["cosa"] for d in doc["_interno"]["dubbi"])


def test_la_lettera_seguente_da_sola_non_chiude_la_novella():
    b = Costruttore("dec-2001-375")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "L'allegato A e' cosi' modificato:", da_num=True)
    b.lettera_(
        "a",
        "a)",
        'dopo la sezione nei Paesi Bassi viene inserita la seguente sezione: "in Austria: formazione di base;',
    )
    b.lettera_("b", "b)", "il punto 5 e' sostituito da una nuova formulazione.")
    with pytest.raises(ValueError, match="novella non chiusa"):
        _doc(b)


@pytest.mark.parametrize(
    "tipo,num",
    [
        ("allegato", "3-dup2"),
        ("allegato", "a-dup2"),
        ("allegato", "n-dup2"),
        ("allegato", "4-dup2"),
        ("allegato", "1-dup2"),
        ("allegato", "senza-numero-2-dup3"),
        ("libro", "1-dup2"),
        ("articolo", "5-bis-dup2"),
        ("articolo", "2197-ter-1-dup3"),
    ],
)
def test_norm_num_riconosce_le_uscite_con_suffisso_di_unicita(tipo, num):
    assert schema.norm_num(tipo, num) == num


@pytest.mark.parametrize(
    "tipo,num,atteso", [("allegato", "3~2", "3-dup2"), ("allegato", "A~2", "a-dup2"), ("allegato", "III~2", "3-dup2")]
)
def test_norm_num_allegato_con_il_suffisso_di_unicita_dal_costruttore(tipo, num, atteso):
    assert schema.norm_num(tipo, num) == atteso
    assert schema.norm_num(tipo, schema.norm_num(tipo, num)) == atteso


def test_allegati_con_lo_stesso_numero_prendono_il_suffisso_e_lo_schema_li_accetta():
    b = Costruttore("dlgs-2006-152")
    b.apri_articolo("1", "Art. 1.")
    b.comma_("1", "1.", "Testo.")
    for num in ("3", "III"):
        b.apri_allegato(num, "Allegato %s" % num)
        b.paragrafo("Testo dell'allegato.")
    doc = _doc(b)
    assert [a["id"] for a in doc["allegati"]] == ["dlgs-2006-152/all-3", "dlgs-2006-152/all-3-dup2"]
    assert schema.valida(doc) == []


def test_k_dichiara_gli_atti_non_misurabili(tmp_path, capsys):
    st = [
        _storico("a-1", {"a-1/art-1": {}}),
        _storico("a-2", {}, None),
        _storico("a-3", {}, {"0": 0}),
        _storico("a-4", {}, {"0": 2}),
    ]
    assert controllo_k.non_misurabili(st) == ["a-2"]
    out = tmp_path / "K.tsv"
    with pytest.raises(SystemExit, match="controllo K fallito"):
        controllo_k.esegui(st, str(out))
    assert "non misurabili): 1" in capsys.readouterr().out
    assert (tmp_path / "K.tsv.non_misurabili").read_text().split("\n")[:2] == ["atto", "a-2"]
    assert not list(tmp_path.glob("*.tmp"))
