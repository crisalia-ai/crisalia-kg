"""Output schema: one tree of partitions per act, ids from the source numbering, number normalisation."""

from __future__ import annotations

import copy
import re

import jsonschema

from parser.config import carica

VERSIONE = "crisalia-atto/1"

SEGMENTO = {
    "libro": "lib",
    "parte": "parte",
    "titolo": "tit",
    "capo": "capo",
    "sezione": "sez",
    "articolo": "art",
    "comma": "co",
    "lettera": "lett",
    "numero": "num",
    "punto": "pt",
    "allegato": "all",
    "preambolo": "pre",
    "sommario": "somm",
    "paragrafo": "par",
    "tabella": "tab",
    "figura": "fig",
    "novella": "nov",
    "quadro_normativo": "qn",
    "trattino": "trat",
}
RANGO = {
    "libro": 1,
    "parte": 2,
    "titolo": 3,
    "capo": 4,
    "sezione": 5,
    "articolo": 6,
    "comma": 7,
    "lettera": 8,
    "numero": 9,
    "punto": 10,
    "trattino": 11,
}
CONTENITORI = ("libro", "parte", "titolo", "capo", "sezione")
FOGLIE = ("paragrafo", "tabella", "figura", "novella")
IN_TESTA = ("preambolo", "sommario", "quadro_normativo")
CON_VIGENZA = ("articolo", "allegato")

RX_DATA = r"^\d{4}-\d{2}-\d{2}$"
AMMESSI_NEGLI_ALLEGATI = {
    "parte": ("capo", "sezione", "punto", "numero", "lettera", "trattino"),
    "capo": ("sezione", "punto", "numero", "lettera", "trattino"),
    "sezione": ("punto", "numero", "lettera", "trattino"),
    "punto": ("punto", "numero", "lettera", "trattino"),
    "numero": ("lettera", "trattino"),
    "lettera": ("numero", "trattino"),
    "trattino": (),
}
_ROMANI = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}

_VIGENZA = {
    "type": "object",
    "required": ["stato", "data_testo", "abrogato_da"],
    "additionalProperties": False,
    "if": {"properties": {"stato": {"const": "non_verificata"}}},
    "then": {"required": ["fonte"], "properties": {"fonte": {"type": "string", "minLength": 1}}},
    "properties": {
        "stato": {"enum": ["vigente", "abrogato", "non_verificata"]},
        "fonte": {"type": ["string", "null"]},
        "data_testo": {"type": ["string", "null"], "pattern": RX_DATA},
        "abrogato_da": {"type": ["string", "null"]},
        "data_abrogazione": {"type": ["string", "null"], "pattern": RX_DATA},
        "data_abrogazione_parziale": {"type": ["string", "null"], "pattern": RX_DATA},
        "abrogato_parzialmente_da": {"type": ["string", "null"]},
        "articolo_abrogante": {"type": ["string", "null"]},
        "modifiche": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["tipo", "data", "abrogato_da"],
                "additionalProperties": False,
                "properties": {
                    "tipo": {"type": "string"},
                    "data": {"type": ["string", "null"], "pattern": RX_DATA},
                    "abrogato_da": {"type": ["string", "null"]},
                },
            },
        },
    },
}

_PARTIZIONE = {
    "type": "object",
    "required": ["id", "tipo", "num", "figli"],
    "additionalProperties": False,
    "properties": {
        "id": {"type": "string", "minLength": 3},
        "tipo": {"enum": sorted(SEGMENTO)},
        "num": {"type": ["string", "null"]},
        "etichetta": {"type": ["string", "null"]},
        "etichetta_generata": {"type": ["string", "null"]},
        "rubrica": {"type": ["string", "null"]},
        "testo": {
            "type": ["string", "null"],
            "pattern": r"\S",
            "not": {"type": "string", "pattern": r"^\s*(?:\(\(|\)\))\s*$"},
        },
        "celle": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
        "didascalia": {"type": ["string", "null"]},
        "file": {"type": ["string", "null"]},
        "implicito": {"const": True},
        "contenuto_grafico": {"const": True},
        "vigenza": _VIGENZA,
        "lettura": {
            "type": "object",
            "additionalProperties": False,
            "required": ["metodo", "motore", "misura", "immagine"],
            "properties": {
                "metodo": {"enum": ["ocr_rapidocr"]},
                "motore": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["programma", "versione", "inferenza", "modelli"],
                    "properties": {
                        "programma": {"type": "string"},
                        "versione": {"type": "string"},
                        "inferenza": {"type": "string"},
                        "modelli": {"type": "array", "items": {"type": "string"}, "minItems": 1},
                    },
                },
                "misura": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": [
                        "tipo",
                        "riferimento",
                        "parole_riferimento",
                        "parole_esatte",
                        "parole_esatte_percento",
                        "caratteri_giusti_percento",
                    ],
                    "properties": {
                        "tipo": {"type": "string"},
                        "riferimento": {"type": "string"},
                        "parole_riferimento": {"type": "integer"},
                        "parole_esatte": {"type": "integer"},
                        "parole_esatte_percento": {"type": "number"},
                        "caratteri_giusti_percento": {"type": "number"},
                        "parole_sbagliate_vicine": {"type": "integer"},
                        "parole_mancanti": {"type": "integer"},
                        "parole_in_piu": {"type": "integer"},
                    },
                },
                "immagine": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["sha256", "pagina", "fonte"],
                    "properties": {
                        "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                        "pagina": {"type": "integer"},
                        "fonte": {"type": "string"},
                    },
                },
            },
        },
        "figli": {"type": "array", "items": {"$ref": "#/$defs/partizione"}},
    },
    "allOf": [
        {"if": {"properties": {"tipo": {"enum": list(CON_VIGENZA)}}}, "then": {"required": ["vigenza"]}},
        {"if": {"properties": {"tipo": {"const": "tabella"}}}, "then": {"required": ["celle"]}},
    ],
}


def _chiuso(obbligatori: dict, facoltativi: dict | None = None) -> dict:
    return {
        "type": "object",
        "required": sorted(obbligatori),
        "additionalProperties": False,
        "properties": dict(obbligatori, **(facoltativi or {})),
    }


_S, _I, _F, _B = {"type": "string"}, {"type": "integer"}, {"type": "number"}, {"type": "boolean"}
_I0 = {"type": "integer", "minimum": 0}
_SN, _IN = {"type": ["string", "null"]}, {"type": ["integer", "null"]}
_LS = {"type": "array", "items": _S}
_SHA = {"type": "string", "pattern": r"^[0-9a-f]{64}$"}
_SPAN = {"type": "array", "items": _I, "minItems": 2, "maxItems": 2}
_CAT_CHUNK = _chiuso({"categoria": _S, "score": _F, "hits": _I})
_CAT_DOC = _chiuso(
    {
        "categoria": _S,
        "score": _F,
        "hits": _I,
        "chunk_con_match": _I,
        "cov": _F,
        "match_titolo": _B,
        "score_ordinamento": _F,
    }
)
_BLOCCO = _chiuso(
    {
        "chunk_id": _S,
        "tipo_ramo_a": {"enum": ["text", "table", "figure", "toc"]},
        "pagine": {"type": "array", "items": _I},
        "n_tokens": _I,
        "content_hash": _S,
        "indicizzabile": _B,
        "language": _S,
        "content_type": _S,
        "riferimenti_normativi": {
            "type": "array",
            "items": dict(
                _chiuso(
                    {"ref_id": _S, "tipo": _S, "char_span": _SPAN, "forma_testuale": _S, "contesto": _S},
                    {
                        "articolo": _S,
                        "comma": _S,
                        "allegato": _S,
                        "collocazione": {"enum": ["corpo", "tabella", "figura", "bibliografia", "nota"]},
                        "funzione": _S,
                        "con_modifiche": _B,
                        "lettera": _S,
                        "punto": _S,
                        "marcatore_negato": _S,
                    },
                ),
                dependentRequired={
                    "funzione": ["con_modifiche"],
                    "con_modifiche": ["funzione"],
                    "marcatore_negato": ["funzione"],
                },
            ),
        },
        "riferimenti_interni": {
            "type": "array",
            "items": _chiuso(
                {
                    "aggancio": _S,
                    "atto": _SN,
                    "char_span": _SPAN,
                    "contesto_normativo": _B,
                    "forma": _S,
                    "forma_testuale": _S,
                    "valore": _S,
                },
                {"senza_parentesi": _B},
            ),
        },
    },
    {
        "section_title": _S,
        "risk_category": {"type": "array", "items": _CAT_CHUNK},
        "categorie": {"type": "array", "items": _CAT_CHUNK},
        "entita": _chiuso({}, {"enti": _LS, "ruoli": _LS}),
        "qualita_testo": _S,
        "qualita_run_ratio": _F,
        "n_tokens_veri": _I0,
        "riclassificato_indice_fix_g": _B,
        "riclassificato_questionario": _B,
        "percorso": _LS,
        "nota": _chiuso(
            {
                "marcatore": _SN,
                "pagina": _IN,
                "provenienza": {
                    "enum": ["docling_footnote", "docling_testo_riclassificato", "lettura_pdf", "residuo_copertura"]
                },
                "richiamo": dict(_chiuso({"chunk_id": _S, "char_span": _SPAN, "metodo": _S}), type=["object", "null"]),
            }
        ),
        "rimandi_a_blocchi": {
            "type": "array",
            "items": _chiuso(
                {"tipo": _S, "numero": _I, "forma": _S, "chunk_id": _SN}, {"ambiguo": _B, "candidati": _LS}
            ),
        },
    },
)
_TABELLA_RAMO_A = _chiuso(
    {"n_rows": _I, "n_cols": _I, "cells_troncate": _B, "is_sommario": _B},
    {"caption_recuperata": _S, "header_incerto": _B, "motivo_sommario": _S},
)
_IMMAGINE = _chiuso(
    {
        "sha256": _SHA,
        "page": _I,
        "area_ratio": _F,
        "scartata": _B,
        "motivo_scarto": _SN,
        "vlm": {
            "anyOf": [
                {"type": "null"},
                _chiuso(
                    {"accettata": _B, "decorativa": _B, "descrizione": _S, "modello": _S, "score": _F},
                    {"riusata_pre_f41": _B, "vincolata": _B},
                ),
            ]
        },
    },
    {"caption_recuperata": _S, "descrizione_pre_h2": _S, "descrizione_pre_h2b": _S},
)
_SEZIONE_RAMO_A = _chiuso({"section_id": _S, "level": _I, "page_start": _IN})

_PARTIZIONE_PUBBLICAZIONE = copy.deepcopy(_PARTIZIONE)
_PARTIZIONE_PUBBLICAZIONE["properties"].update(
    {
        "figli": {"type": "array", "items": {"$ref": "#/$defs/partizione_pubblicazione"}},
        "sezione_ramo_a": _SEZIONE_RAMO_A,
        "blocco": _BLOCCO,
        "tabella_ramo_a": _TABELLA_RAMO_A,
        "immagine": _IMMAGINE,
    }
)
_PARTIZIONE_PUBBLICAZIONE["allOf"] = _PARTIZIONE_PUBBLICAZIONE["allOf"] + [
    {"if": {"properties": {"tipo": {"const": "sezione"}}}, "then": {"required": ["sezione_ramo_a"]}},
    {
        "if": {"properties": {"tipo": {"enum": ["paragrafo", "tabella", "figura"]}}},
        "then": {"required": ["blocco", "testo"]},
    },
    {"if": {"properties": {"tipo": {"const": "tabella"}}}, "then": {"required": ["tabella_ramo_a", "didascalia"]}},
    {"if": {"properties": {"tipo": {"const": "figura"}}}, "then": {"required": ["immagine", "file", "didascalia"]}},
    {"properties": {"tipo": {"enum": ["sezione", "paragrafo", "tabella", "figura"]}}},
]

_SCRAPING_CONTENUTO = _chiuso(
    {
        "id": _S,
        "source": _S,
        "title": _S,
        "abstract": _S,
        "data_pubblicazione": _S,
        "detail_url": _S,
        "pdf_url": _S,
        "pdf_file": _S,
        "pdf_size_bytes": _I,
        "index_page": _I,
        "scraped_at": _S,
    },
    {
        "aria_label": _S,
        "estratto_lista": _S,
        "data_lista": _S,
        "tipo": _S,
        "pagine": _S,
        "keywords": _LS,
        "downloads": {"type": "array", "items": _chiuso({"lang": _S, "href": _S})},
        "lingua_pdf_salvato": _S,
        "pdf_status": _S,
        "pdf_motivo": _S,
    },
)

_OPZIONI = _chiuso({"blocchi": _chiuso({"correzioni_22_09": _B}, {"note_indicizzabili": _B})})
_NUMERI = {"type": "object", "additionalProperties": {"type": "number"}}
_LETTORE_TESTO = _chiuso(
    {
        "principale": _chiuso({"lettore": _S, "versione": _S}),
        "riserva": {
            "anyOf": [
                {"type": "null"},
                _chiuso(
                    {
                        "lettore": _S,
                        "versione": _S,
                        "modo": {"enum": ["nessuna", "pypdfium2", "solo_ocr"]},
                        "parametri": _NUMERI,
                    }
                ),
            ]
        },
        "ocr": {"type": ["object", "null"]},
        "celle_con_codici": _IN,
        "celle_sostituite_riserva": _I0,
        "parole_sostituite_riserva": _I0,
        "pagine_sostituite_riserva": {"type": "array", "items": _I},
        "celle_ocr": _I0,
        "celle_non_risolte": {
            "type": "array",
            "items": _chiuso(
                {
                    "pagina": _I,
                    "riquadro": {"type": "array", "items": _F, "minItems": 4, "maxItems": 4},
                    "motivo": _S,
                    "n_codici": _I0,
                    "testo": _S,
                }
            ),
        },
        "pagine_da_ocr": {"type": "array", "items": _I},
        "pagine_bloccate": {"type": "array", "items": _chiuso({"pagina": _I, "motivo": _S})},
    }
)
_SALTATE = {"type": "array", "items": _chiuso({"chunk_id": _SN, "fase": _S, "motivo": _S})}
_OCR_BLOCCO = _chiuso(
    {
        "tipo": {"const": "paragrafo"},
        "text": _S,
        "origine": {"const": "ocr"},
        "id": _S,
        "atto": _S,
        "provenienza": _chiuso(
            {"file": _S, "sha256": _SHA, "pagine": {"type": "array", "items": _I, "minItems": 1}, "motivo_null": _SN}
        ),
        "lettore": _chiuso(
            {
                "ref": {"const": "lettore"},
                "sha256_png": _SHA,
                "dpi": _I,
                "lingua": _S,
                "orientamento_applicato": _I,
                "confidenza_media": _F,
            }
        ),
    }
)
_OCR = _chiuso(
    {
        "schema": {"const": "crisalia-ocr/1"},
        "pdf": _chiuso({"file": _S, "sha256": _SHA}),
        "lettore": {"type": "object"},
        "pagine": {"type": "array", "items": {"type": "object"}},
        "blocchi": {"type": "array", "items": _OCR_BLOCCO},
        "bloccate": {"type": "array", "items": {"type": "object"}},
        "riepilogo": {"type": "object"},
    }
)
_METADATI = _chiuso(
    {"id_ramo_a": _S},
    {
        "scraping": _chiuso(
            {
                "ref": _SN,
                "contenuto": {"anyOf": [{"type": "null"}, _SCRAPING_CONTENUTO]},
                "pdf_sha256": {"anyOf": [{"type": "null"}, _SHA]},
            }
        ),
        "pipeline": _chiuso(
            {"profile": _S, "docling_version": _S, "vlm": _SN, "stage_a_ok": _B, "processed_at": _S},
            {
                "postproc_f42": _B,
                "docling_device": _S,
                "docling_ocr": _B,
                "figure_escluse_motivo": _S,
                "correzioni_20260921": _chiuso(
                    {},
                    {
                        k: _B
                        for k in (
                            "content_type",
                            "normattiva_ricollegato",
                            "parole_chiave",
                            "registro_anno_numero",
                            "registro_normativo",
                            "riestratto_dal_pacchetto",
                            "riferimenti_interni",
                            "riferimenti_normativi",
                        )
                    },
                ),
                "opzioni": _OPZIONI,
                "lettore_testo": _LETTORE_TESTO,
                "vlm_parametri": {"type": "object"},
                "relink_normattiva": _S,
                "n_tokens_veri": _chiuso({"tokenizer": _S, "special_tokens": _B, "chunk_oltre_2048": _I0}),
                "caption_saltate": _SALTATE,
                "ricaption_saltate": _SALTATE,
                "figure_non_descritte": {"type": "array", "items": _chiuso({"chunk_id": _SN, "motivo": _S})},
            },
        ),
        "n_pagine": _IN,
        "statistiche": _chiuso(
            {k: _I for k in ("tabelle", "tabelle_sommario", "figure", "figure_scartate", "paragrafi", "headings")},
            {"caption_orfane": _I},
        ),
        "figure_escluse": {
            "anyOf": [
                {"type": "null"},
                {"type": "array", "items": _chiuso({"figure_index": _I, "page": _I, "area_ratio": _F, "motivo": _S})},
            ]
        },
        "semantica": _chiuso(
            {
                "categoria_principale": _S,
                "categorie": {"type": "array", "items": _CAT_DOC},
                "categorie_professionali": {
                    "type": "array",
                    "items": _chiuso(
                        {"asse": _S, "metodo": _S, "professione": _S, "score": {"type": ["number", "null"]}},
                        {"chunk_id": _S},
                    ),
                },
                "chunks_hash": _S,
                "ex_aequo": _B,
                "metodo": _chiuso(
                    {"classificazione": _S, "embedding": _SN, "embedding_professioni": _SN, "sintesi": _S},
                    {"caption_device": _S, "sintesi_device": _S},
                ),
                "parole_chiave": _LS,
                "parole_chiave_meta": _chiuso(
                    {
                        "config_hash": _S,
                        "eleggibile": _B,
                        "generato": _S,
                        "k": _I,
                        "motivo_vuoto": _SN,
                        "sorgente": _S,
                        "dettaglio": {
                            "type": "array",
                            "items": _chiuso(
                                {
                                    "canale": _S,
                                    "chiave_canonica": _S,
                                    "df_corpus": _I,
                                    "forma_esposta": _S,
                                    "n_token": _I,
                                    "punteggio": _F,
                                }
                            ),
                        },
                    },
                    {"maiuscole_normalizzate": _B},
                ),
                "risk_categories": {"type": "array", "items": _CAT_DOC},
                "sintesi": _S,
                "tag_tematici": _LS,
            },
            {"descrittori_fonte": _LS},
        ),
        "ocr": _OCR,
        "registro_normativo": {
            "type": "array",
            "items": _chiuso(
                {
                    "ref_id": _S,
                    "tipo": _S,
                    "chunk_ids": _LS,
                    "forme_viste": _LS,
                    "n_occorrenze": _I,
                    "normattiva_id": _SN,
                },
                {
                    "anno": _I,
                    "numero": _I,
                    "gruppo_norma": _S,
                    "needs_review": _S,
                    "ref_id_canonico": _S,
                    "ref_id_corretto": _S,
                    "tipo_corretto_da_normattiva": _S,
                },
            ),
        },
    },
)
_METADATI["allOf"] = [
    {
        "if": {"required": ["pipeline"], "properties": {"pipeline": {"required": ["relink_normattiva"]}}},
        "then": {"required": ["semantica"], "properties": {"semantica": {"required": ["descrittori_fonte"]}}},
    }
]

SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["id", "schema", "tipo_documento", "estremi", "sorgente", "perimetro", "partizioni", "allegati"],
    "additionalProperties": False,
    "$defs": {"partizione": _PARTIZIONE, "partizione_pubblicazione": _PARTIZIONE_PUBBLICAZIONE},
    "allOf": [
        {
            "if": {"required": ["tipo_documento"], "properties": {"tipo_documento": {"const": "pubblicazione"}}},
            "then": {
                "required": ["metadati"],
                "properties": {
                    "partizioni": {"items": {"$ref": "#/$defs/partizione_pubblicazione"}},
                    "allegati": {"maxItems": 0},
                    "sorgente": {"properties": {"scelta": {"const": "json_ramo_a"}}},
                },
            },
            "else": {
                "not": {"required": ["metadati"]},
                "properties": {"partizioni": {"items": {"$ref": "#/$defs/partizione"}}},
            },
        }
    ],
    "properties": {
        "id": {"type": "string", "pattern": r"^[a-z0-9]+(-[a-z0-9]+)*$"},
        "schema": {"const": VERSIONE},
        "tipo_documento": {"enum": ["atto_normativo", "pubblicazione", "circolare"]},
        "estremi": {
            "type": "object",
            "required": ["tipo", "numero", "anno", "data", "titolo"],
            "additionalProperties": False,
            "properties": {
                "tipo": {"type": "string"},
                "numero": {"type": ["string", "integer", "null"]},
                "anno": {"type": ["integer", "null"]},
                "data": {"type": ["string", "null"], "pattern": RX_DATA},
                "titolo": {"type": "string"},
                "emittente": {"type": "string"},
                "organo": {"type": ["string", "null"]},
                "direzioni": {"type": "array", "items": {"type": "string"}},
                "destinatari": {"type": "array", "items": {"type": "string"}},
                "oggetto": {"type": ["string", "null"]},
                "firmatario": {"type": ["string", "null"]},
                "congiunta_con": {"type": ["object", "null"]},
                "tipo_atto": {"type": ["string", "null"]},
            },
        },
        "sorgente": {
            "type": "object",
            "required": ["scelta"],
            "additionalProperties": False,
            "properties": {
                "scelta": {"enum": ["akn", "docx", "pdf_nativo", "pdf_ocr", "html", "json_ramo_a"]},
                "codice_redazionale": {"type": ["string", "null"]},
                "file": {"type": ["string", "null"]},
                "sha256": {"type": ["string", "null"]},
                "vigenza_richiesta": {"type": ["string", "null"], "pattern": RX_DATA},
                "data_espressione": {"type": ["string", "null"], "pattern": RX_DATA},
                "controlli": {"type": "array", "items": {"type": "object"}},
            },
        },
        "perimetro": {
            "type": "object",
            "required": ["tipo"],
            "additionalProperties": False,
            "properties": {"tipo": {"enum": ["completo", "estratto"]}, "criterio": {"type": ["string", "null"]}},
        },
        "partizioni": {"type": "array"},
        "allegati": {"type": "array", "items": {"$ref": "#/$defs/partizione"}},
        "metadati": _METADATI,
        "vigenza": _VIGENZA,
        "_interno": {"type": "object"},
    },
}


def _romano(s: str) -> int | None:
    s = s.lower()
    if not s or any(c not in _ROMANI for c in s):
        return None
    tot = 0
    for i, c in enumerate(s):
        v = _ROMANI[c]
        tot += -v if i + 1 < len(s) and _ROMANI[s[i + 1]] > v else v
    return tot


_VARIANTI_GRAFICHE = (
    (r"sex[\s-]*decies", "sexiesdecies"),
    (r"vic(?:i)?es[\s-]*semel", "viciessemel"),
    (r"vicies[\s-]*ter", "viciester"),
    (r"quiqnuies", "quinquies"),
)
_SUFFISSI_AGGIUNTI = ("viciester",)
_UNITA_LATINE = r"(?:semel|bis|ter|quater|quinquies|sexies|septies|octies|novies)"
_ORDINALE_LATINO = re.compile(
    r"(?:un|duo|ter|quater|quinquies|sexies|septies|octies|novies|duode|unde)?(?:vicies|tricies)%s?" % _UNITA_LATINE
)
_VARIANTI_ORDINALI = (
    (r"vices(?=%s)" % _UNITA_LATINE, "vicies"),
    (r"(vicies|tricies)[\s-]+(%s)" % _UNITA_LATINE[3:-1], r"\1\2"),
    (r"(?<![a-z])bis[\s-]+decies", "bisdecies"),
)
_SUFFISSI_ORDINALI = ("bisdecies",)
_DICITURE_SENZA_NUMERO = {"disposizioni transitorie": "disposizioni-transitorie"}


def _numero_composto(tipo: str, s: str) -> str | None:
    t = re.sub(r"^art(?:icolo)?\.?[\s.-]*", "", s.strip())
    t = t.strip(" .-)(:;")
    if tipo == "articolo":
        d = re.sub(r"[\s-]+", " ", t)
        if d in _DICITURE_SENZA_NUMERO:
            return _DICITURE_SENZA_NUMERO[d]
        if t in _DICITURE_SENZA_NUMERO.values():
            return t
    for rx, canon in _VARIANTI_GRAFICHE + _VARIANTI_ORDINALI:
        t = re.sub(rx, canon, t)
    for var, canon in (carica().get("sinonimi_suffissi") or {}).items():
        t = re.sub(r"(?<![a-z])%s(?![a-z])" % var, canon, t)
    pezzi = [x for x in re.split(r"[\s.\-]+", t) if x]
    if not pezzi or not re.fullmatch(r"\d+[a-z]?", pezzi[0]):
        return None
    suffissi = set(carica()["suffissi_latini"]) | set(_SUFFISSI_AGGIUNTI) | set(_SUFFISSI_ORDINALI)
    out = [pezzi[0]]
    for x in pezzi[1:]:
        if re.fullmatch(r"[a-z]", x) and re.fullmatch(r"\d+", out[-1]):
            out[-1] += x
        elif re.fullmatch(r"\d+[a-z]?", x) or x in suffissi or _ORDINALE_LATINO.fullmatch(x):
            out.append(x)
        else:
            return None
    if len(out) == 1 and out[0] == s:
        return None
    return "-".join(out)


def norm_num(tipo: str, num: str | None) -> str:
    if num is None:
        raise ValueError("partizione %s senza num" % tipo)
    s = str(num).strip().lower()
    if tipo == "articolo":
        if s in (carica().get("articoli_senza_numero") or {}).values():
            return s
        if re.fullmatch(
            r"\d+[a-z]?-(?:%s)(?:-\d+)+" % "|".join(sorted(carica()["suffissi_latini"], key=len, reverse=True)), s
        ):
            return s
    s = re.sub(r"^(art(icolo)?|allegato|all|capo|titolo|sezione|libro|parte|comma)\.?\s*", "", s)
    s = s.strip(" .)(:;")
    md = re.fullmatch(r"(.+?)\s*~(\d+)", s)
    if md:
        return "%s-dup%s" % (norm_num(tipo, md.group(1)), md.group(2))
    md = re.fullmatch(r"(.+?)-dup(\d+)", s)
    if md:
        return "%s-dup%s" % (norm_num(tipo, md.group(1)), md.group(2))
    if tipo == "allegato" and re.fullmatch(r"senza-numero-[1-9]\d*", s):
        return s
    if tipo == "allegato" and re.fullmatch(r"appendice-[1-9]\d*[a-z]?", s):
        return s
    if tipo == "comma" and re.fullmatch(r"\d+(?:-[a-z]+)?(?:\.\d+)+", s):
        return s.replace(".", "-")
    if tipo == "paragrafo" and re.fullmatch(r"\d+(?:\.\d+)+", s):
        return s.replace(".", "-")
    if tipo == "punto" and re.fullmatch(r"\d+(?:-[a-z]+)?(?:\.\d+)*", s):
        return s.replace(".", "-")
    if tipo == "articolo":
        dic = carica().get("articoli_senza_numero") or {}
        sd = re.sub(r"[\s-]+", " ", s)
        if sd in dic:
            return dic[sd]
        mp = re.fullmatch(r"(.+?)((?:\.\d+)+)", s)
        if mp:
            try:
                base_ = norm_num(tipo, mp.group(1))
            except ValueError:
                base_ = ""
            if "-" in base_:
                return base_ + mp.group(2).replace(".", "-")
    s = re.sub(r"(bis|ter|quater|quinquies|sexies|septies|octies|novies)[\s-]+(decies)", r"\1\2", s)
    for var, canon in (carica().get("sinonimi_suffissi") or {}).items():
        s = re.sub(r"(?<![a-z])%s$" % var, canon, s)
    suffissi = carica()["suffissi_latini"]
    m = re.match(r"^([0-9]+[a-z]?|[a-z]+?)[\s.\-]*(%s)?$" % "|".join(sorted(suffissi, key=len, reverse=True)), s)
    if not m:
        t = _numero_composto(tipo, s) if tipo in ("articolo", "comma") else None
        if t is not None:
            return t
        raise ValueError("numero di %s non riconosciuto: %r" % (tipo, num))
    base, suff = m.group(1), m.group(2)
    if tipo in CONTENITORI + ("allegato",):
        r = _romano(base)
        if r is not None and r <= carica()["numeri_romani_massimo"]:
            base = str(r)
    return base + ("-" + suff if suff else "")


def segmento(tipo: str, num: str | None) -> str:
    return "%s-%s" % (SEGMENTO[tipo], norm_num(tipo, num))


def costruisci_id(atto_id: str, percorso: list[tuple[str, str | None]]) -> str:
    tipi = [t for t, _ in percorso]
    segs = [segmento(t, n) for t, n in percorso]
    tenuti = []
    for i, t in enumerate(tipi):
        if t == "allegato":
            tenuti = [segs[i]]
            base = i + 1
            break
    else:
        base = 0
    ultimo_art = max((i for i, t in enumerate(tipi) if t == "articolo" and i >= base), default=None)
    da = ultimo_art if ultimo_art is not None else base
    resto = [
        s
        for k, s in enumerate(segs[da:], da)
        if not (tipi[k] == "punto" and k + 1 < len(tipi) and tipi[k + 1] == "punto")
    ]
    return "/".join([atto_id] + tenuti + resto)


def itera(doc: dict):
    def rec(nodo, percorso, padre):
        p = percorso + [(nodo["tipo"], nodo.get("num"))]
        yield nodo, p, padre
        for f in nodo.get("figli") or []:
            yield from rec(f, p, nodo)

    for radice in ("partizioni", "allegati"):
        for n in doc.get(radice) or []:
            yield from rec(n, [], None)


def _figlio_ammesso(padre: dict | None, figlio: dict, radice: str) -> bool:
    t = figlio["tipo"]
    if padre is None:
        if radice == "allegati":
            return t == "allegato"
        return t != "allegato"
    tp = padre["tipo"]
    if tp == "novella":
        return t == "paragrafo"
    if tp in FOGLIE:
        return False
    if t in ("allegato",) + IN_TESTA:
        return False
    if t in FOGLIE:
        return True
    if radice == "allegati" and tp in AMMESSI_NEGLI_ALLEGATI:
        return t in AMMESSI_NEGLI_ALLEGATI[tp]
    if tp in IN_TESTA:
        return False
    if tp == "allegato":
        return True
    return RANGO[t] > RANGO[tp]


_TIPI = jsonschema.Draft202012Validator.TYPE_CHECKER.redefine(
    "integer", lambda _c, x: isinstance(x, int) and not isinstance(x, bool)
)
_VALIDATORE = jsonschema.validators.extend(jsonschema.Draft202012Validator, type_checker=_TIPI)


def valida(doc: dict) -> list[str]:
    errori = [
        "schema: %s @ %s" % (e.message, "/".join(map(str, e.absolute_path)))
        for e in _VALIDATORE(SCHEMA).iter_errors(doc)
    ]
    if errori:
        return errori
    visti = {}
    for radice in ("partizioni", "allegati"):

        def rec(nodo, percorso, padre, radice=radice):
            p = percorso + [(nodo["tipo"], nodo.get("num"))]
            if not _figlio_ammesso(padre, nodo, radice):
                errori.append(
                    "annidamento: %s dentro %s (%s)" % (nodo["tipo"], padre["tipo"] if padre else radice, nodo["id"])
                )
            try:
                atteso = costruisci_id(doc["id"], p)
                if nodo["id"] != atteso:
                    errori.append("id non ricostruibile: %s (dal percorso: %s)" % (nodo["id"], atteso))
            except ValueError as e:
                errori.append("id: %s (%s)" % (e, nodo["id"]))
            if nodo["id"] in visti:
                errori.append("id duplicato: %s" % nodo["id"])
            if nodo["tipo"] == "novella":
                if bool(nodo.get("testo")) == bool(nodo["figli"]):
                    errori.append(
                        "novella %s: %s"
                        % (
                            nodo["id"],
                            "testo e capoversi insieme" if nodo["figli"] else "senza testo e senza capoversi",
                        )
                    )
                for riga in (nodo.get("testo") or "").split("\n"):
                    if riga.strip() and re.fullmatch(r"\s*(?:\(\(|\)\))\s*", riga):
                        errori.append("novella %s: riga fatta solo di «((» o «))»" % nodo["id"])
            visti[nodo["id"]] = True
            for f in nodo["figli"]:
                rec(f, p, nodo)

        for n in doc[radice]:
            rec(n, [], None)
    return errori


def pacchetto(doc: dict) -> dict:
    d = copy.deepcopy(doc)
    d.pop("_interno", None)
    for radice in ("partizioni", "allegati"):
        st = list(d[radice])
        while st:
            n = st.pop()
            st += n["figli"]
            if n["tipo"] == "novella" and n.get("testo"):
                if n["figli"]:
                    raise ValueError("%s: novella con figli nel documento interno" % n["id"])
                righe = [r for r in n["testo"].split("\n") if r.strip()]
                n["figli"] = [
                    {"tipo": "paragrafo", "num": str(k), "figli": [], "testo": r, "id": "%s/par-%d" % (n["id"], k)}
                    for k, r in enumerate(righe, 1)
                ]
                n["testo"] = None
    errori = valida(d)
    if errori:
        raise ValueError("%s: pacchetto non valido: %s" % (d["id"], errori[:5]))
    return d
