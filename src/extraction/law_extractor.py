"""Extracts references to legal acts and their partitions from Italian text and normalises them to act ids."""

import json
import re
from collections import defaultdict
from pathlib import Path

MESI = {
    "gennaio": 1,
    "febbraio": 2,
    "marzo": 3,
    "aprile": 4,
    "maggio": 5,
    "giugno": 6,
    "luglio": 7,
    "agosto": 8,
    "settembre": 9,
    "ottobre": 10,
    "novembre": 11,
    "dicembre": 12,
}
MESE_RX = "|".join(MESI)

CONTEXT_CHARS = 80


ANNO_MASSIMO_A_DUE_CIFRE = 2027


def _anno(y: str) -> int:
    y = int(y)
    if y < 100:
        a = 2000 + y
        return a if a <= ANNO_MASSIMO_A_DUE_CIFRE else 1900 + y
    return y


_G = r"(?<![\d/.])"
_GA = r"(?!\s*[/\d])"

_TR = r"(?:\s*/\s*(?:TR|TS|PAS)\b)?"
_NT_CIFRE = r"(?:[\d\-–:.]|(?<=[-–])[ \t]*\n[ \t]*)*"
_NT_CORPO = (
    r"(?:(?:UNI\s+)?(?:CEI\s+)?(?:EN\s+)?(?:ISO|IEC)" + _TR + r"\s+\d" + _NT_CIFRE + r"\d"
    r"|UNI\s+EN\s+\d" + _NT_CIFRE + r"\d|UNI" + _TR + r"\s+\d" + _NT_CIFRE + r"\d"
    r"|(?:CEN|EN)" + _TR + r"\s+\d" + _NT_CIFRE + r"\d|CEI" + _TR + r"\s+\d" + _NT_CIFRE + r"\d)"
)
_NT_ANNO_STACCATO = r"(?:\s*:\s*(?:19|20)\d{2}(?!\d))"
_NT_EMENDAMENTO = r"(?:\s*[+/]\s*A(?:C|\d{1,2})(?![A-Za-z\d])(?:\s*:\s*(?:19|20)\d{2}(?!\d))?)"


def _rx_norma_tecnica(anno_staccato: bool = True, emendamenti: bool = True):
    coda = (_NT_ANNO_STACCATO + "?" if anno_staccato else "") + (_NT_EMENDAMENTO + "*" if emendamenti else "")
    return re.compile(r"\b(" + _NT_CORPO + coda + r")\b")


PATTERNS = [
    (
        "dlgs",
        re.compile(rf"\bd\.?\s*lgs\.?\s*(?:n\.?\s*)?{_G}(\d{{1,4}})\s*/\s*(\d{{2,4}}){_GA}", re.I),
        lambda m: {"numero": int(m.group(1)), "anno": _anno(m.group(2))},
    ),
    (
        "dlgs",
        re.compile(
            rf"\b(?:d\.?\s*lgs\.?|decreto\s+legislativo)\s+(?:del\s+)?\d{{1,2}}°?\s+(?:{MESE_RX})\s+(\d{{4}})\s*,?\s*n\.?\s*(\d+)",
            re.I,
        ),
        lambda m: {"numero": int(m.group(2)), "anno": int(m.group(1))},
    ),
    (
        "dlgs",
        re.compile(
            rf"\b(?:d\.?\s*lgs\.?|decreto\s+legislativo)\s+n\.?\s*(\d+)\s+del\s+\d{{1,2}}°?\s+(?:{MESE_RX})\s+(\d{{4}})",
            re.I,
        ),
        lambda m: {"numero": int(m.group(1)), "anno": int(m.group(2))},
    ),
    (
        "dl",
        re.compile(rf"\bd\.\s*l\.(?!\s*gs)\s*(?:n\.?\s*)?{_G}(\d{{1,4}})\s*/\s*(\d{{2,4}}){_GA}", re.I),
        lambda m: {"numero": int(m.group(1)), "anno": _anno(m.group(2))},
    ),
    (
        "dl",
        re.compile(
            rf"\b(?:d\.\s*l\.(?!\s*gs)|decreto[-\s]legge)\s+(?:del\s+)?\d{{1,2}}°?\s+(?:{MESE_RX})\s+(\d{{4}})\s*,?\s*n\.?\s*(\d+)",
            re.I,
        ),
        lambda m: {"numero": int(m.group(2)), "anno": int(m.group(1))},
    ),
    (
        "legge",
        re.compile(rf"\blegge\s+(?:n\.?\s*)?{_G}(\d{{1,4}})\s*/\s*(\d{{2,4}}){_GA}", re.I),
        lambda m: {"numero": int(m.group(1)), "anno": _anno(m.group(2))},
    ),
    (
        "legge",
        re.compile(rf"(?<![\w.])l\.\s*(?:n\.?\s*)?{_G}(\d{{1,4}})\s*/\s*(\d{{2,4}}){_GA}", re.I),
        lambda m: {"numero": int(m.group(1)), "anno": _anno(m.group(2))},
    ),
    (
        "legge",
        re.compile(rf"\blegge\s+(?:del\s+)?\d{{1,2}}°?\s+(?:{MESE_RX})\s+(\d{{4}})\s*,?\s*n\.?\s*(\d+)", re.I),
        lambda m: {"numero": int(m.group(2)), "anno": int(m.group(1))},
    ),
    (
        "dpr",
        re.compile(rf"\bd\.?\s*p\.?\s*r\.?\s*(?:n\.?\s*)?{_G}(\d{{1,4}})\s*/\s*(\d{{2,4}}){_GA}", re.I),
        lambda m: {"numero": int(m.group(1)), "anno": _anno(m.group(2))},
    ),
    (
        "dpr",
        re.compile(
            rf"\bdecreto\s+del\s+presidente\s+della\s+repubblica\s+(?:del\s+)?\d{{1,2}}°?\s+(?:{MESE_RX})\s+(\d{{4}})\s*,?\s*n\.?\s*(\d+)",
            re.I,
        ),
        lambda m: {"numero": int(m.group(2)), "anno": int(m.group(1))},
    ),
    (
        "dpcm",
        re.compile(rf"\bd\.?\s*p\.?\s*c\.?\s*m\.?\s*(?:n\.?\s*)?{_G}(\d{{1,4}})\s*/\s*(\d{{2,4}}){_GA}", re.I),
        lambda m: {"numero": int(m.group(1)), "anno": _anno(m.group(2))},
    ),
    (
        "dm",
        re.compile(r"\bd\.?\s*m\.?\s+(?:del\s+)?(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", re.I),
        lambda m: {"giorno": int(m.group(1)), "mese": int(m.group(2)), "anno": _anno(m.group(3))},
    ),
    (
        "dm",
        re.compile(rf"\bdecreto\s+(?:inter)?ministeriale\s+(?:del\s+)?(\d{{1,2}})°?\s+({MESE_RX})\s+(\d{{4}})", re.I),
        lambda m: {"giorno": int(m.group(1)), "mese": MESI[m.group(2).lower()], "anno": int(m.group(3))},
    ),
    (
        "direttiva",
        re.compile(
            r"\b(?:direttiva|directive)\s+(?:\(?\s*(?:UE|CE|CEE|EU|EC|EEC)\s*\)?\s+)?(?:n\.?\s*|No\.?\s*)?(\d{2,4})\s*/\s"
            r"*(\d{1,4})(?:\s*/\s*(CEE?|UE|EEC|EC|EU))?",
            re.I,
        ),
        lambda m: _direttiva(m),
    ),
    (
        "reg_ue",
        re.compile(
            r"\b(?:regolamento|regulation)\s+\(?\s*(?:UE|CE|EU|EC)\s*\)?\s*(?:n\.?\s*|No\.?\s*)?(\d{1,4})\s*/\s*(\d{2,4}"
            r")",
            re.I,
        ),
        lambda m: _regolamento(m),
    ),
    (
        "asr",
        re.compile(rf"\baccordo\s+stato[-\s]regioni\s+(?:del\s+)?(\d{{1,2}})°?\s+({MESE_RX})\s+(\d{{4}})", re.I),
        lambda m: {"giorno": int(m.group(1)), "mese": MESI[m.group(2).lower()], "anno": int(m.group(3))},
    ),
    (
        "asr",
        re.compile(r"\baccordo\s+stato[-\s]regioni\s+(?:del\s+)?(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", re.I),
        lambda m: {"giorno": int(m.group(1)), "mese": int(m.group(2)), "anno": _anno(m.group(3))},
    ),
    (
        "norma_tecnica",
        _rx_norma_tecnica(),
        lambda m: {"codice": re.sub(r"\s+", " ", re.sub(r"([-–])\s*\n\s*", r"\1", m.group(1))).strip()},
    ),
    (
        "dlgs",
        re.compile(
            r"\btesto\s+unico\s+(?:sulla|in\s+materia\s+di|della)\s+(?:salute\s+e\s+)?sicurezza(?:\s+sul\s+lavoro)?|\bTU"
            r"SL\b",
            re.I,
        ),
        lambda m: {"numero": 81, "anno": 2008, "alias": True},
    ),
]

_G2 = r"(?<![\d/])(?<!\d\.)"
_NUM = r"(?:n\.?|n°|nr\.?)\s*"
_DATA_T = rf"\d{{1,2}}°?\s+(?:{MESE_RX})\s+(\d{{4}})"
_DATA_N = r"\d{1,2}\s*[/\-.]\s*\d{1,2}\s*[/\-.]\s*(\d{2,4})(?!\d)"
_TIPI_ESTESI = {
    "dlgs": r"(?:d\.?\s*l\.?\s*gs\.?l?\.?|d\.?\s*l\.?\s*vo\.?|decreto\s+legislativo)",
    "dl": r"(?:d\.\s*l\.(?!\s*(?:gs|vo))|decreto\s*[-–]?\s*legge)",
    "legge": r"(?:legge|(?<![\w.])l\.)",
    "dpr": r"(?:d\.?\s*p\.?\s*r\.?|decreto\s+del\s+presidente\s+della\s+repubblica)",
    "dpcm": r"(?:d\.?\s*p\.?\s*c\.?\s*m\.?|decreto\s+del\s+presidente\s+del\s+consiglio(?:\s+dei\s+ministri)?)",
    "rdl": r"(?:r\.\s*d\.\s*l\.|regio\s+decreto\s*[-–]?\s*legge)",
    "rd": r"(?:r\.\s*d\.(?!\s*l\.)|regio\s+decreto(?!\s*[-–]?\s*legge))",
}


def _na(g_num: int, g_anno: int, tipo: str = ""):
    def costruisci(m):
        num, a = int(m.group(g_num)), m.group(g_anno)
        if tipo in ("rd", "rdl"):
            anno = 1900 + int(a) if len(a) <= 2 else int(a)
            if anno > 1946:
                raise ValueError("regio decreto dopo il 1946")
        else:
            anno = _anno(a)
        if tipo in ("dm", "dpcm") and len(a) <= 2 and num <= 31 and int(a) <= 12:
            raise ValueError("ambiguo con giorno/mese")
        return {"numero": num, "anno": anno}

    return costruisci


PATTERNS_ESTESI = []
for _t, _nome in _TIPI_ESTESI.items():
    PATTERNS_ESTESI += [
        (_t, re.compile(rf"\b{_nome}\s*(?:{_NUM})?{_G2}(\d{{1,4}})\s*/\s*(\d{{2,4}}){_GA}", re.I), _na(1, 2, _t)),
        (_t, re.compile(rf"\b{_nome}\s*(?:del\s+)?{_DATA_T}\s*,?\s*{_NUM}(\d{{1,4}})(?!\d)", re.I), _na(2, 1, _t)),
        (_t, re.compile(rf"\b{_nome}\s*(?:del\s+)?{_DATA_N}\s*,?\s*{_NUM}(\d{{1,4}})(?!\d)", re.I), _na(2, 1, _t)),
        (
            _t,
            re.compile(rf"\b{_nome}\s*(?:{_NUM})?(\d{{1,4}})\s*,?\s+del(?:l['’]\s*|\s+){_DATA_T}", re.I),
            _na(1, 2, _t),
        ),
        (
            _t,
            re.compile(rf"\b{_nome}\s*(?:{_NUM})?(\d{{1,4}})\s*,?\s+del(?:l['’]\s*|\s+){_DATA_N}", re.I),
            _na(1, 2, _t),
        ),
        (
            _t,
            re.compile(
                rf"\b{_nome}\s*(?:{_NUM})?(\d{{1,4}})\s*,?\s+del\s+(\d{{4}})\b(?!\s*[/\-]\s*\d)(?!\s*\.\d)", re.I
            ),
            _na(1, 2, _t),
        ),
    ]

_MINISTERO = (
    r"(?:\s*(?:salute|sanit[àa]|lavoro|interno|interni|ambiente|industria|trasporti)\b"
    r"|\s*(?:sal|l\.?\s*p\.?\s*s)\.|(?:a|i)\.)?"
)
_DM_ABBR = rf"d\.?\s*m\.?{_MINISTERO}"
_DM_EST = r"(?:decreto\s+(?:inter)?ministeriale|d\.\s*i(?:nterm)?\.)"
PATTERNS_ESTESI += [
    ("dm", re.compile(rf"\b{_DM_ABBR}\s*(?:{_NUM})?{_G2}(\d{{1,4}})\s*/\s*(\d{{2,4}}){_GA}", re.I), _na(1, 2, "dm")),
    (
        "dm",
        re.compile(rf"\b(?:{_DM_ABBR}|{_DM_EST})\s*(?:del\s+)?(\d{{1,2}})°?\s+({MESE_RX})\s+(\d{{4}})", re.I),
        lambda m: {"giorno": int(m.group(1)), "mese": MESI[m.group(2).lower()], "anno": int(m.group(3))},
    ),
    (
        "dm",
        re.compile(
            rf"\b(?:{_DM_ABBR}|{_DM_EST})\s*(?:del\s+)?(\d{{1,2}})\s*[/\-.]\s*(\d{{1,2}})\s*[/\-.]\s*(\d{{2,4}})(?!\d)",
            re.I,
        ),
        lambda m: {"giorno": int(m.group(1)), "mese": int(m.group(2)), "anno": _anno(m.group(3))},
    ),
    (
        "dpcm",
        re.compile(rf"\b{_TIPI_ESTESI['dpcm']}\s*(?:del\s+)?(\d{{1,2}})°?\s+({MESE_RX})\s+(\d{{4}})", re.I),
        lambda m: {"giorno": int(m.group(1)), "mese": MESI[m.group(2).lower()], "anno": int(m.group(3))},
    ),
    (
        "dpcm",
        re.compile(
            rf"\b{_TIPI_ESTESI['dpcm']}\s*(?:del\s+)?(\d{{1,2}})\s*[/\-.]\s*(\d{{1,2}})\s*[/\-.]\s*(\d{{2,4}})(?!\d)",
            re.I,
        ),
        lambda m: {"giorno": int(m.group(1)), "mese": int(m.group(2)), "anno": _anno(m.group(3))},
    ),
    (
        "dpr",
        re.compile(rf"\b{_TIPI_ESTESI['dpr']}\s*(?:del\s+)?(\d{{1,2}})°?\s+({MESE_RX})\s+(\d{{4}})", re.I),
        lambda m: {"giorno": int(m.group(1)), "mese": MESI[m.group(2).lower()], "anno": int(m.group(3))},
    ),
    (
        "dpr",
        re.compile(
            rf"\b{_TIPI_ESTESI['dpr']}\s*(?:del\s+)?(\d{{1,2}})\s*[/\-.]\s*(\d{{1,2}})\s*[/\-.]\s*(\d{{2,4}})(?!\d)",
            re.I,
        ),
        lambda m: {"giorno": int(m.group(1)), "mese": int(m.group(2)), "anno": _anno(m.group(3))},
    ),
    (
        "dlgs",
        re.compile(rf"(?<!royal )\blegislative\s+decree\s+(?:no\.?\s*)?{_G2}(\d{{1,4}})\s*/\s*(\d{{2,4}}){_GA}", re.I),
        _na(1, 2),
    ),
    (
        "dlgs",
        re.compile(
            r"(?<!royal )\blegislative\s+decree\s+(?:no\.?\s*)?(\d{1,4})\s+of\s+(?:\d{1,2}\s+[A-Za-z]+\s+)?(\d{4})\b",
            re.I,
        ),
        _na(1, 2),
    ),
]
PATTERNS += PATTERNS_ESTESI

ART_RX = re.compile(r"\bartt?\.?\s*(\d+(?:\s*[-‐]?\s*(?:bis|ter|quater|quinquies|sexies))?)", re.I)
ART_EST_RX = re.compile(r"\barticol[oi]\s+(\d+(?:\s*[-‐]?\s*(?:bis|ter|quater|quinquies|sexies))?)", re.I)
COMMA_RX = re.compile(r"\bcomma\s+(\d+(?:\s*[-‐]?\s*(?:bis|ter))?)", re.I)
COMMA_INV_RX = re.compile(r"\b(\d{1,2})[°ºo]\s+comma\b", re.I)
NUMERI_IN_LETTERE = {
    p: i
    for i, p in enumerate(
        (
            "primo",
            "secondo",
            "terzo",
            "quarto",
            "quinto",
            "sesto",
            "settimo",
            "ottavo",
            "nono",
            "decimo",
            "undicesimo",
            "dodicesimo",
            "tredicesimo",
            "quattordicesimo",
            "quindicesimo",
            "sedicesimo",
            "diciassettesimo",
            "diciottesimo",
            "diciannovesimo",
            "ventesimo",
        ),
        start=1,
    )
}
_CARDINALI = {
    p: i
    for i, p in enumerate(("uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove", "dieci"), start=1)
}
NUMERI_IN_LETTERE.update(_CARDINALI)
_ORDINALI_RX = "|".join(sorted((p for p in NUMERI_IN_LETTERE if p not in _CARDINALI), key=len, reverse=True))
_CARDINALI_RX = "|".join(sorted(_CARDINALI, key=len, reverse=True))
_CHIUDE_SPEC = (
    r"(?=\s*(?:[,;:.)\]–\-]|$|dell['’]|lett\.|n\.|(?:e|ed|del|dello|della|dei|degli|delle|di|"
    r"lettera|numero|punto|periodo|capoverso)(?![^\W\d_])))"
)
COMMA_ORD_RX = re.compile(r"\bcomma\s+(" + _ORDINALI_RX + "|" + _CARDINALI_RX + r")\b" + _CHIUDE_SPEC, re.I)
COMMA_INV_ORD_RX = re.compile(r"\b(" + _ORDINALI_RX + r")\s+comma\b(?!\s*\d)", re.I)
ALLEGATO_RX = re.compile(r"\ballegat[oi]\s+([IVXLC]+\b|\d+)", re.I)
LETTERA_RX = re.compile(r"\blett(?:era|\.)\s*([a-z](?:-?(?:bis|ter|quater))?)\s*\)?", re.I)
PUNTI_RX = re.compile(r"\bpunt[oi]\s+(\d{1,2})\b", re.I)

_FUNZIONI = (
    (
        "conversione",
        re.compile(
            r"\bconvertit[oa](?:,?\s+con\s+modificazioni,?)?(?:\s+(?:dalla|con|in|nella)\s+(?:legge\s+)?)?\s*(?:del\s*)?"
            r"$",
            re.I,
        ),
    ),
    (
        "atto_abrogato",
        re.compile(
            r"\babrogat[oaie]\s+(?:con|dal|dall['’]|da)\s+l['’]?\s*art\S*\s*\d+\S*\s*(?:,\s*)?(?:il|la|l['’]|i|le|gli)\s"
            r"*$",
            re.I,
        ),
    ),
    ("atto_abrogante", re.compile(r"\babrogat[oaie]\s+(?:dal|dall['’]|da|con)\s*$", re.I)),
    (
        "atto_modificante",
        re.compile(r"\b(?:modificat|integrat|novellat|sostituit|aggiornat)[oaie]\s+(?:dal|dall['’]|da|con)\s*$", re.I),
    ),
    (
        "atto_abrogato",
        re.compile(r"\babrog(?:a|ato|ando|azione)\s+(?:il|la|l['’]|del|dello|della|dell['’]|le|i|gli)?\s*$", re.I),
    ),
    (
        "atto_modificato",
        re.compile(
            r"\b(?:modific(?:a|ando|azion[ei]|ato)|integra(?:zione)?|novella(?:to)?)\s+(?:al|del|dello|della|dell['’]|il"
            r"|la|l['’]|le|i|gli)?\s*$",
            re.I,
        ),
    ),
    ("derogato", re.compile(r"\bin\s+deroga(?:\s+(?:a|al|alla|all['’]|allo))?\s*$", re.I)),
    ("attuazione", re.compile(r"\bin\s+attuazione\s+(?:del|dello|della|dell['’]|di)\s*$", re.I)),
    (
        "applicazione",
        re.compile(
            r"\b(?:ai\s+sensi|a\s+norma|in\s+conformit[aà]|nel\s+rispetto|in\s+applicazione|in\s+ottemperanza|secondo\s+"
            r"quanto\s+(?:previsto|disposto|stabilito))\s+(?:del|dello|della|dell['’]|di|dal|dalla|dall['’]|a|al|alla|al"
            r"l['’])\s*$",
            re.I,
        ),
    ),
    (
        "applicazione",
        re.compile(
            r"\b(?:previst[oaie]|disciplinat[oaie]|stabilit[oaie]|disposto|introdott[oaie]|di\s+cui)\s+(?:dal|dalla|dall"
            r"['’]|al|alla|all['’]|a|nel|nella|nell['’])\s*$",
            re.I,
        ),
    ),
)


def _funzione_estesa_da_config() -> bool:
    import os
    from pathlib import Path as _P

    try:
        import yaml

        cfg = _P(
            os.environ.get("KG_ESTRAZIONE_CONFIG") or _P(__file__).resolve().parents[2] / "configs" / "estrazione.yaml"
        )
        c = (yaml.safe_load(cfg.read_text(encoding="utf-8")) or {}).get("riferimenti") or {}
        return bool(c.get("funzione_estesa", False))
    except Exception:
        return False


FUNZIONE_ESTESA = _funzione_estesa_da_config()

_RX_NEGAZIONE = re.compile(r"\bnon\s+(?:\w+\s+){0,2}$", re.I)
_RX_MODALE = re.compile(
    r"\b(?:pu[oò]|puo'|possono|potrebbe|potrebbero|deve|devono|dovr[aà]|"
    r"andr[aà]|va|vanno|se)\s+(?:\w+\s+){0,3}$",
    re.I,
)

_FUNZIONI_DOPO_ESTESE = (
    ("atto_convertito", re.compile(r"^\s*[,(]?\s*(?:e\s+)?convertit[oa]\b", re.I)),
    ("atto_abrogante", re.compile(r"^[^.;:]{0,45}?(?:che\s+)?(?:ha|hanno)\s+abrogat[oi]\b", re.I)),
    (
        "atto_modificante",
        re.compile(
            r"^[^.;:]{0,45}?(?:che\s+)?(?:ha|hanno)\s+"
            r"(?:modificat|integrat|novellat|sostituit)[oi]\b",
            re.I,
        ),
    ),
)

_RX_SMI = re.compile(r"^\s*(?:,?\s*e\s+)?(?:s\.?\s*m\.?\s*i\.?|e\s+successive\s+modific|come\s+modificat)", re.I)
_FUNZIONI_DOPO = (
    ("atto_abrogato", re.compile(r"^\s*(?:,|\(|e|ed)?\s*(?:e'|è|stato|ora|oggi|poi)?\s*abrogat[oaie]\b", re.I)),
    (
        "atto_modificato",
        re.compile(
            r"^\s*(?:,|\(|e|ed)?\s*(?:come|cosi'|così)?\s*(?:e'|è|stato)?\s*(?:modificat|integrat|novellat|sostituit)[oa"
            r"ie]\s+(?:dal|dall['’]|da|con)\b",
            re.I,
        ),
    ),
)
_RX_SPEC_CODA = re.compile(
    r"(?:\s*(?:art(?:icol[oi]|t?\.)\s*\d+(?:-?\w+)?|comm[ai]\s+\d+(?:-?\w+)?|\d{1,2}[°ºo]\s+comma|lett(?:era|\.)\s*[a-z]"
    r"\)?|punt[oi]\s+\d+|,|del|dello|della|dell['’]|dal|dalla|dall['’]|di|e|al|alla|all['’]))*\s*$",
    re.I,
)
_SPEC_PAROLE = (
    r"art(?:icol[oi]|t?\.)\s*\d+(?:-?\w+)?",
    r"comm[ai]\s+\d+(?:-?\w+)?",
    r"\d{1,2}[°ºo]\s+comma",
    r"lett(?:era|\.)\s*[a-z]\)?",
    r"punt[oi]\s+\d+",
    r"in\s+parte",
    r"in\s+toto",
    r"da\s+ultimo",
    r"ora",
    r"oggi",
    r"poi",
    r"gia'",
    r"gi\u00e0",
    r"successivamente",
    r"espressamente",
    r"integralmente",
    r"parzialmente",
    r"tacitamente",
    r"implicitamente",
    r"quanto",
    r"previsto",
    r"disposto",
    r"stabilito",
    r"indicato",
    r"prescritto",
    r"norme",
    r"disposizioni",
    r"principio",
    r"generale",
    r"sancito",
    r"contenute",
    r"seguenti",
    r"cui",
    r"primo",
    r"secondo",
    r"periodo",
    r"comma",
    r"il",
    r"lo",
    r"la",
    r"i",
    r"le",
    r"gli",
    r"un",
    r"una",
    r"del",
    r"dello",
    r"della",
    r"dai",
    r"dagli",
    r"dalle",
    r"dal",
    r"dalla",
    r"di",
    r"e",
    r"ed",
    r"a",
    r"ai",
    r"agli",
    r"alle",
    r"al",
    r"alla",
    r"con",
    r"nel",
    r"nella",
)
_SPEC_ELISIONI = (r"l", r"dell", r"dall", r"all", r"nell", r"sull", r"nel", r"del")
_RX_SPEC_CODA_LARGA = re.compile(
    r"(?:\s*(?:[,\-\u2013]"
    r"|(?<![^\W\d_])(?:" + "|".join(_SPEC_ELISIONI) + r")['\u2019]"
    r"|(?<![^\W\d_])(?:" + "|".join(_SPEC_PAROLE) + r")(?![^\W\d_])))*\s*$",
    re.I,
)


def funzione_citazione(text: str, start: int, end: int) -> dict:
    prima = text[max(0, start - 90) : start]
    prima = re.split(r"[\n;]|(?<=[.!?])\s+(?=[A-Z])", prima)[-1]
    prima = re.sub(r"\s+", " ", prima)
    dopo = text[end : end + 40].split("\n")[0]
    funz = "menzione"
    candidati = [prima, _RX_SPEC_CODA.sub("", prima) + " del"]
    negato = False
    if FUNZIONE_ESTESA:
        largo = _RX_SPEC_CODA_LARGA.sub("", prima)
        candidati += [largo, largo + " del"]
        negato = bool(_RX_NEGAZIONE.search(largo) or _RX_MODALE.search(largo))
    for nome, rx in _FUNZIONI:
        if any(rx.search(p) for p in candidati):
            funz = nome
            break
    if funz == "menzione":
        for nome, rx in _FUNZIONI_DOPO:
            if rx.search(dopo):
                funz = nome
                break
    if funz == "menzione" and FUNZIONE_ESTESA:
        dopo_largo = re.sub(r"\s+", " ", text[end : end + 60].split("\n")[0])
        for nome, rx in _FUNZIONI_DOPO_ESTESE:
            if rx.search(dopo_largo):
                funz = nome
                break
    if negato and funz != "menzione":
        return {"funzione": "menzione", "con_modifiche": bool(_RX_SMI.search(dopo)), "marcatore_negato": funz}
    return {"funzione": funz, "con_modifiche": bool(_RX_SMI.search(dopo))}


def _direttiva(m):
    a, b, suff = m.group(1), m.group(2), (m.group(3) or "").upper()
    a, b = int(a), int(b)
    if len(m.group(1)) == 4 and a >= 1900:
        return {"anno": a, "numero": b}
    if len(m.group(2)) == 4 and b >= 1900:
        return {"anno": b, "numero": a}
    if suff in ("CEE", "CE", "EEC", "EC", "EU") or a < 100:
        anno = _anno(str(a))
        return {"anno": anno if anno >= 1957 else a, "numero": b}
    return {"anno": a, "numero": b}


def _regolamento(m):
    a, b = int(m.group(1)), int(m.group(2))
    if len(m.group(2)) == 4 and b >= 1900:
        return {"anno": b, "numero": a}
    if len(m.group(2)) <= 2:
        if len(m.group(1)) == 4 and 1957 <= a <= ANNO_MASSIMO_A_DUE_CIFRE:
            return {"anno": a, "numero": b}
        return {"anno": _anno(m.group(2)), "numero": a}
    return {"anno": a, "numero": b}


def _ref_id(tipo: str, info: dict):
    if tipo == "norma_tecnica":
        return "nt-" + re.sub(r"[^a-z0-9]+", "-", info["codice"].lower()).strip("-")
    if tipo in ("dm", "asr", "dpcm", "dpr") and all(k in info for k in ("anno", "mese", "giorno")):
        return f"{tipo}-{info['anno']:04d}-{info['mese']:02d}-{info['giorno']:02d}"
    if tipo in ("dm", "asr"):
        if tipo == "dm" and "numero" in info and "anno" in info:
            return f"dm-{info['anno']}-{info['numero']}"
        return None
    if tipo == "direttiva":
        return f"dir-{info['anno']}-{info['numero']}"
    if tipo == "reg_ue":
        return f"reg-ue-{info['anno']}-{info['numero']}"
    if "numero" in info and "anno" in info:
        return f"{tipo}-{info['anno']}-{info['numero']}"
    return None


def _plausibile(tipo: str, info: dict) -> bool:
    anno = info.get("anno")
    if anno is not None and not (1861 <= anno <= 2030):
        return False
    if tipo in ("dm", "asr", "dpcm", "dpr") and "numero" not in info:
        return 1 <= info.get("giorno", 0) <= 31 and 1 <= info.get("mese", 0) <= 12
    return True


FINESTRA_CHARS = 60
_ATTRIBUTI = (
    ("articolo", (ART_RX, ART_EST_RX)),
    ("comma", (COMMA_RX, COMMA_INV_RX, COMMA_ORD_RX, COMMA_INV_ORD_RX)),
    ("allegato", (ALLEGATO_RX,)),
    ("lettera", (LETTERA_RX,)),
    ("punto", (PUNTI_RX,)),
)
_PREP = (
    r"(?:(?:del|dello|della|dei|degli|delle|di|al|allo|alla|ai|agli|alle|dal|dallo|dalla|dai|dagli|dalle|"
    r"nel|nello|nella|nei|negli|nelle)(?![^\W\d_])|(?:dell|all|dall|nell)['’])"
)
_AGG = (
    r"(?:\s*(?:(?:su|sopra)?\s*citat[oaie]|suddett[oaie]|predett[oaie]|richiamat[oaie]|medesim[oaie]|"
    r"stess[oaie]|menzionat[oaie]|vigente|nuov[oaie])(?![^\W\d_]))?"
)
_RX_LEGAME_PREP = re.compile(r"^[\s,()]*" + _PREP + _AGG + r"\s*$", re.I)
_RX_LEGAME_LARGO = re.compile(r"^[\s,()]*(?:" + _PREP + _AGG + r")?\s*$", re.I)
_RX_SUBITO_DOPO = re.compile(r"^[\s,]*$")
_RX_LEGAME_INTERNO = re.compile(r"^[\s,()]*(?:" + _PREP + r")?[\s()]*$", re.I)
_NUM_SPEC = r"\d+(?:\.\d+)*(?:\s*[-‐]?\s*(?:bis|ter|quater|quinquies|sexies|septies|octies)\b)?"
_ELENCO = (
    r"(?:\s*(?:,|e|ed|o|÷|[-–])\s*" + _NUM_SPEC + r"(?![\w]))*"
    r"(?:\s*,?\s*e\s+(?:ss|segg)\.?)?"
)
_LETT_SPEC = r"[a-z](?:-?(?:bis|ter|quater))?(?![^\W\d_])\s*\)?"
_RX_PEZZI_SPEC = re.compile(
    r"\bart(?:icol[oi]|t?\.?)\s*"
    + _NUM_SPEC
    + _ELENCO
    + r"|\bcomm[ai]\s+(?:"
    + _NUM_SPEC
    + "|"
    + "|".join(NUMERI_IN_LETTERE)
    + r")\b\.?"
    + _ELENCO
    + r"|\b(?:\d{1,2}[°ºo]|"
    + "|".join(NUMERI_IN_LETTERE)
    + r")\s+comma\b"
    + r"|\bc(?:o)?\.\s*"
    + _NUM_SPEC
    + _ELENCO
    + r"|\ballegat[oi]\s+(?:[IVXLC]+\b|\d+)(?:\s*(?:,|e|ed)\s*(?:[IVXLC]+\b|\d+))*"
    + r"|\blett(?:er[ae]|\.)\s*"
    + _LETT_SPEC
    + r"(?:\s*(?:,|e|ed)\s*[a-z](?:-?(?:bis|ter|quater))?\s*\))*"
    + r"|\bpunt[oi]\s+\d+(?:\.\d+)*|\bn(?:\.|umero)\s*\d+\b|\b(?:parte|titolo|capo|sezione)\s+[IVXLC]+\b|\bparagrafo\s+\d+",
    re.I,
)


def _confine_fra_citazioni(gap: str) -> int:
    fusi = []
    for m in _RX_PEZZI_SPEC.finditer(gap):
        if fusi and m.start() < fusi[-1][1]:
            fusi[-1] = (fusi[-1][0], max(fusi[-1][1], m.end()))
        else:
            fusi.append((m.start(), m.end()))
    if not fusi or not _RX_LEGAME_LARGO.match(gap[fusi[-1][1] :]):
        return len(gap)
    inizio = fusi[-1][0]
    for s, e in reversed(fusi[:-1]):
        if not _RX_LEGAME_INTERNO.match(gap[e:inizio]):
            break
        inizio = s
    if _RX_SUBITO_DOPO.match(gap[:inizio]) and not _RX_LEGAME_PREP.match(gap[fusi[-1][1] :]):
        return len(gap)
    return inizio


def _valore(chiave: str, grezzo: str) -> str:
    v = re.sub(r"\s+", "", grezzo)
    if chiave == "comma" and v.lower() in NUMERI_IN_LETTERE:
        return str(NUMERI_IN_LETTERE[v.lower()])
    return v


def _finestra_attributi(text: str, start: int, end: int, da: int | None = None, a: int | None = None) -> dict:
    out = {}
    prima = text[max(0, start - FINESTRA_CHARS, da or 0) : start].rsplit(";", 1)[-1]
    dopo = text[end : min(end + FINESTRA_CHARS, a if a is not None else len(text))].split(";", 1)[0]
    for chiave, rxs in _ATTRIBUTI:
        for i, zona in enumerate((prima, dopo)):
            for rx in rxs:
                mm = list(rx.finditer(zona))
                if mm:
                    out[chiave] = _valore(chiave, mm[-1 if i == 0 else 0].group(1))
                    break
            if chiave in out:
                break
    return out


def estrai_riferimenti(text: str) -> list:
    grezzi = []
    for tipo, rx, builder in PATTERNS:
        for m in rx.finditer(text):
            try:
                info = builder(m)
            except (ValueError, KeyError):
                continue
            if not _plausibile(tipo, info):
                continue
            rid = _ref_id(tipo, info)
            if not rid:
                continue
            grezzi.append(
                {
                    "ref_id": rid,
                    "tipo": tipo,
                    "forma_testuale": re.sub(r"\s+", " ", m.group(0)).strip(),
                    "char_span": [m.start(), m.end()],
                    "_len": m.end() - m.start(),
                    "info": info,
                }
            )

    grezzi.sort(key=lambda r: (r["char_span"][0], -r["_len"]))
    scelti, occupato_fino = [], -1
    for r in grezzi:
        if r["char_span"][0] >= occupato_fino:
            scelti.append(r)
            occupato_fino = r["char_span"][1]

    confini = []
    for prec, succ in zip(scelti, scelti[1:]):
        e0, s1 = prec["char_span"][1], succ["char_span"][0]
        confini.append(e0 + _confine_fra_citazioni(text[e0:s1]) if s1 - e0 < FINESTRA_CHARS else None)
    out = []
    for i, r in enumerate(scelti):
        s, e = r["char_span"]
        rif = {
            "ref_id": r["ref_id"],
            "tipo": r["tipo"],
            "forma_testuale": r["forma_testuale"],
            "char_span": [s, e],
            "contesto": re.sub(r"\s+", " ", text[max(0, s - CONTEXT_CHARS) : e + CONTEXT_CHARS]).strip(),
        }
        da = confini[i - 1] if i > 0 else None
        a = confini[i] if i < len(confini) else None
        rif.update(_finestra_attributi(text, s, e, da, a))
        if "lettera" in rif and "comma" not in rif and "articolo" not in rif:
            del rif["lettera"]
        if "punto" in rif and "articolo" not in rif and "allegato" not in rif:
            del rif["punto"]
        rif.update(funzione_citazione(text, s, e))
        out.append(rif)
    return out


TIPO_TO_DENOMINAZIONE = {
    "dlgs": "DECRETO LEGISLATIVO",
    "dl": "DECRETO-LEGGE",
    "legge": "LEGGE",
    "dpr": "DECRETO DEL PRESIDENTE DELLA REPUBBLICA",
    "dpcm": "DECRETO DEL PRESIDENTE DEL CONSIGLIO DEI MINISTRI",
    "dm": "DECRETO",
    "rd": "REGIO DECRETO",
}


def _norm_key(s: str) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def indice_normattiva(normattiva_dir: Path) -> dict:
    idx = {}
    if not normattiva_dir.exists():
        return idx
    for jf in normattiva_dir.glob("nrm_*.json"):
        try:
            d = json.loads(jf.read_text(encoding="utf-8"))
            if d.get("needs_review"):
                continue
            m = d.get("mapped") or {}
            if m.get("codice_redazionale"):
                idx[(_norm_key(m.get("denominazione_atto")), str(m.get("numero")), str(m.get("anno")))] = m[
                    "codice_redazionale"
                ]
        except (json.JSONDecodeError, OSError):
            continue
    return idx


def num_anno_da_ref(tipo: str, ref_id: str):
    parti = (ref_id or "").split("-")
    try:
        if tipo in ("dlgs", "dl", "legge", "dpr", "dpcm", "direttiva", "dm", "rd", "rdl") and len(parti) == 3:
            return int(parti[2]), int(parti[1])
        if tipo == "reg_ue" and len(parti) == 4:
            return int(parti[3]), int(parti[2])
        if tipo == "circolare" and len(parti) == 3:
            return int(parti[2]), (None if parti[1] == "x" else int(parti[1]))
        if tipo in ("dm", "asr", "dpcm", "dpr") and len(parti) == 4:
            return None, int(parti[1])
    except (ValueError, IndexError):
        return None, None
    return None, None


def costruisci_registro(chunks: list, normattiva_dir: Path) -> list:
    idx = indice_normattiva(normattiva_dir)
    agg = {}
    for chunk in chunks:
        for rif in chunk.get("riferimenti_normativi", []):
            rid = rif["ref_id"]
            voce = agg.setdefault(
                rid,
                {
                    "ref_id": rid,
                    "tipo": rif["tipo"],
                    "forme_viste": [],
                    "n_occorrenze": 0,
                    "chunk_ids": [],
                    "normattiva_id": None,
                },
            )
            voce["n_occorrenze"] += 1
            if rif["forma_testuale"] not in voce["forme_viste"]:
                voce["forme_viste"].append(rif["forma_testuale"])
            if chunk["chunk_id"] not in voce["chunk_ids"]:
                voce["chunk_ids"].append(chunk["chunk_id"])

    for rid, voce in agg.items():
        numero, anno = num_anno_da_ref(voce["tipo"], rid)
        if anno is not None:
            voce["anno"] = anno
        if numero is not None:
            voce["numero"] = numero
        den = TIPO_TO_DENOMINAZIONE.get(voce["tipo"])
        if den and numero is not None and anno is not None:
            voce["normattiva_id"] = idx.get((_norm_key(den), str(numero), str(anno)))
    return sorted(agg.values(), key=lambda v: -v["n_occorrenze"])
