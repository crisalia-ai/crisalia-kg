"""Splits an AKN act into articles; marker removal and reference handling shared with the AKN reader."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

NS_URI = "http://docs.oasis-open.org/legaldocml/ns/akn/3.0"
NS = "{" + NS_URI + "}"

HREF_TIPO = {
    "legge": "legge",
    "decreto.legge": "dl",
    "decreto.legislativo": "dlgs",
    "decreto.del.presidente.della.repubblica": "dpr",
    "decreto.del.presidente.del.consiglio.dei.ministri": "dpcm",
    "regio.decreto": "rd",
}
RE_HREF_AKN = re.compile(r"/akn/it/act/([^/]+)/[^/]+/(\d{4})-(\d{2})-(\d{2})/([^/!#\"]+)")
RE_HREF_URN = re.compile(r"urn:nir:stato:([a-z.]+):(\d{4})-\d{2}-\d{2};(\d+)(?:#(\S+))?", re.I)
MOD_TYPE = {
    "repeal": "ABROGA",
    "abrogation": "ABROGA",
    "substitution": "MODIFICA",
    "insertion": "MODIFICA",
    "replacement": "MODIFICA",
}


def href_to_ref(href: str):
    href = href or ""
    m = RE_HREF_URN.search(href)
    if m:
        tipo_raw, anno, num, frammento = m.groups()
        tipo = HREF_TIPO.get(tipo_raw.lower())
        if tipo:
            art = frammento.split()[0] if frammento and frammento[0].isdigit() else None
            return f"{tipo}-{int(anno)}-{int(num)}", art
        return None, None
    m = RE_HREF_AKN.search(href)
    if m:
        tipo_raw, anno, _, _, num = m.groups()
        tipo = HREF_TIPO.get(tipo_raw)
        if tipo and num.isdigit():
            return f"{tipo}-{int(anno)}-{int(num)}", None
    return None, None


def relazioni_da_analysis(ref_id: str, root) -> tuple[list, Counter]:
    out, scarti = [], Counter()
    for mod in root.iter():
        if mod.tag != f"{NS}textualMod":
            continue
        tipo = MOD_TYPE.get(mod.get("type", ""))
        if not tipo:
            scarti["tipo_non_mappato"] += 1
            continue
        eid = mod.get("eId", "")
        src_el = mod.find(f"{NS}source")
        dst_el = mod.find(f"{NS}destination")
        src_ref, _ = href_to_ref(src_el.get("href") if src_el is not None else "")
        dst_ref, dst_art = href_to_ref(dst_el.get("href") if dst_el is not None else "")
        if eid.startswith("amod"):
            source, target = ref_id, dst_ref
            evidenza = (dst_el.get("href") or "")[:150] if dst_el is not None else ""
        elif eid.startswith("pmod"):
            source, target = src_ref, ref_id
            evidenza = (src_el.get("href") or "")[:150] if src_el is not None else ""
            dst_art = None
        else:
            scarti["eid_non_amod_pmod"] += 1
            continue
        if source and target and source != target:
            out.append(
                {
                    "source": source,
                    "target": target,
                    "type": tipo,
                    "method": f"akn-analysis-{eid.split('_')[0]}",
                    "evidence": evidenza,
                    "target_articolo": dst_art,
                }
            )
        else:
            scarti[f"{eid.split('_')[0]}_estremi_non_risolti"] += 1
    return out, scarti


HREF_TIPO_ESTESO = {
    **HREF_TIPO,
    "decretolegislativo": "dlgs",
    "decretolegge": "dl",
    "decretodelpresidentedellarepubblica": "dpr",
    "decretodelpresidentedelconsigliodeiministri": "dpcm",
    "regiodecreto": "rd",
    "direttivaue": "direttiva",
    "decreto.legislativo.luogotenenziale": "dlgslgt",
}
RE_HREF_AKN_ESTESO = re.compile(r"/akn/it/act/([^/]+)/[^/]+/(\d{4})(?:-\d{2}-\d{2})?/([^/!#\"]+)(?:/!main)?(?:#(\S+))?")
RE_FRAMMENTO_ART = re.compile(r"art_(\d+(?:-?[a-z]+)?)", re.I)


def href_to_ref_esteso(href: str):
    href = href or ""
    r, art = href_to_ref(href)
    m = RE_HREF_AKN_ESTESO.search(href)
    fram = m.group(4) if m else None
    if r is None and m:
        tipo = HREF_TIPO_ESTESO.get(m.group(1).lower().replace("_", "")) or HREF_TIPO_ESTESO.get(m.group(1).lower())
        if tipo and m.group(3).isdigit():
            r = f"{tipo}-{int(m.group(2))}-{int(m.group(3))}"
    if art is None and fram:
        fa = RE_FRAMMENTO_ART.match(fram)
        if fa:
            art = norm_numero(fa.group(1))
    return r, art, fram


RX_TIPO_TESTO = [
    ("ABROGA", re.compile(r"abrogazion|abrogat", re.I)),
    ("MODIFICA", re.compile(r"modific|sostitu|inseri|aggiun|introdott", re.I)),
]


def tipo_da_testo(testo: str) -> str | None:
    for tipo, rx in RX_TIPO_TESTO:
        if rx.search(testo or ""):
            return tipo
    return None


ORDINALI = (
    "bis|ter|quater|quinquies|sexies|septies|octies|novies|nonies|decies|"
    "undecies|duodecies|terdecies|quaterdecies|quinquiesdecies|sexiesdecies|"
    "septiesdecies|octiesdecies"
)
RX_NUM_ART = re.compile(rf"(\d+)\s*[-\s.]?\s*({ORDINALI})?\b", re.I)


def norm_numero(s: str) -> str | None:
    m = RX_NUM_ART.search(str(s or "").replace("art_", " "))
    if not m:
        return None
    return m.group(1) + (f"-{m.group(2).lower()}" if m.group(2) else "")


def pulisci(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(s or "")).strip()


RX_DOPPIE = re.compile(r"\(\(|\)\)")


def togli_marcatori(s: str, note_numeri: set) -> tuple[str, int]:
    n_note = 0

    def _nota(m):
        nonlocal n_note
        if m.group(1) in note_numeri:
            n_note += 1
            return " "
        return m.group(0)

    s = RX_DOPPIE.sub(" ", s)
    s = re.sub(r"(?<![\w,])\((\d{1,3})\)(?![\w])", _nota, s)
    return re.sub(r"\s+", " ", s).strip(), n_note


def testo_el(el, salta=("authorialNote",)) -> str:
    parti = []

    def rec(e):
        if e.tag.replace(NS, "") in salta:
            if e.tail:
                parti.append(e.tail)
            return
        if e.text:
            parti.append(e.text)
        for c in e:
            rec(c)
        if e.tail and e is not el:
            parti.append(e.tail)

    rec(el)
    return pulisci("".join(parti))


def locale(tag: str) -> str:
    return tag.replace(NS, "") if isinstance(tag, str) else str(tag)


RX_AGG = re.compile(r"AGGIORNAMENTO\s*\((\d{1,3})\)")
RX_ABROGATO = re.compile(r"^\W*(?:comma|articolo|capo|allegato)?\s*abrogat", re.I)


RX_STACCO = re.compile(r"\s*-{5,}\s*(?=AGGIORNAMENTO\b)")


def stacca_aggiornamenti(s: str) -> tuple[str, str | None]:
    m = RX_STACCO.search(s or "")
    if not m:
        return s, None
    return s[: m.start()].rstrip(), s[m.end() :].strip()


def _raccogli_staccati(punti) -> list:
    out = []
    for p in punti:
        if p.get("apparato_staccato"):
            out.append(p["apparato_staccato"])
        out += _raccogli_staccati(p["punti"])
    return out


def _punti(lista, note_numeri) -> tuple[list, str]:
    intro_el = lista.find(f"{NS}intro")
    intro = testo_el(intro_el) if intro_el is not None else ""
    punti = []
    for p in lista.findall(f"{NS}point"):
        num_el = p.find(f"{NS}num")
        sotto = p.find(f"{NS}list")
        if sotto is not None:
            figli, intro_s = _punti(sotto, note_numeri)
        else:
            figli, intro_s = [], ""
        grezzo = testo_el(p.find(f"{NS}content")) if p.find(f"{NS}content") is not None else intro_s
        grezzo, staccato = stacca_aggiornamenti(grezzo)
        punti.append(
            {
                "num": pulisci(num_el.text if num_el is not None else ""),
                "eId": p.get("eId"),
                "apparato_staccato": staccato,
                "testo": togli_marcatori(grezzo, note_numeri)[0],
                "testo_con_marcatori": grezzo,
                "punti": figli,
            }
        )
    return punti, intro


def cnum_prov(par) -> str:
    n = par.find(f"{NS}num")
    return pulisci("".join(n.itertext())).rstrip(".") if n is not None else ""


def _testo_punti(punti, livello=0) -> list:
    righe = []
    for p in punti:
        righe.append(f"{p['num']} {p['testo']}".strip())
        righe += _testo_punti(p["punti"], livello + 1)
    return righe


def parse_articolo(art, note_numeri: set, atto_ref: str, partizione: dict) -> dict:
    eid = art.get("eId") or ""
    num_el, head_el = art.find(f"{NS}num"), art.find(f"{NS}heading")
    num_txt = pulisci("".join(num_el.itertext())) if num_el is not None else ""
    numero = norm_numero(num_txt) or norm_numero(eid)
    rubrica_grezza = pulisci("".join(head_el.itertext())) if head_el is not None else ""
    rubrica = re.sub(r"^\(\s*(.*?)\s*\)\.?$", r"\1", togli_marcatori(rubrica_grezza, set())[0]).strip()

    commi, apparato, righe, righe_marc = (
        [],
        {"aggiornamenti": [], "note_autoriali": [], "paragrafi_senza_numero": []},
        [],
        [],
    )
    for figlio in art:
        t = locale(figlio.tag)
        if t in ("num", "heading"):
            continue
        if t == "paragraph":
            pnum = figlio.find(f"{NS}num")
            grezzo_tutto = testo_el(figlio)
            if pnum is None:
                if RX_AGG.search(grezzo_tutto) or grezzo_tutto.startswith("---"):
                    for blocco in re.split(r"-{5,}", grezzo_tutto):
                        b = blocco.strip()
                        if b:
                            m = RX_AGG.search(b)
                            apparato["aggiornamenti"].append({"nota": m.group(1) if m else None, "testo": b})
                elif grezzo_tutto:
                    grezzo_tutto, st = stacca_aggiornamenti(grezzo_tutto)
                    if st:
                        apparato["aggiornamenti"].append({"nota": None, "testo": st, "staccato_da_comma": ""})
                    pulito_ns, _ = togli_marcatori(grezzo_tutto, note_numeri)
                    commi.append(
                        {
                            "num": "",
                            "eId": figlio.get("eId"),
                            "testo": pulito_ns,
                            "lettere": [],
                            "abrogato": bool(RX_ABROGATO.match(pulito_ns)),
                            "non_strutturato": True,
                        }
                    )
                    righe.append(pulito_ns)
                    righe_marc.append(grezzo_tutto)
                continue
            lista = figlio.find(f"{NS}list")
            if lista is not None:
                punti, intro = _punti(lista, note_numeri)
            else:
                punti, intro = [], ""
            cont = figlio.find(f"{NS}content")
            corpo = testo_el(cont) if cont is not None else intro
            corpo, st = stacca_aggiornamenti(corpo)
            for blocco in ([st] if st else []) + _raccogli_staccati(punti):
                for b in re.split(r"-{5,}", blocco):
                    if b.strip():
                        m = RX_AGG.search(b)
                        apparato["aggiornamenti"].append(
                            {
                                "nota": m.group(1) if m else None,
                                "testo": b.strip(),
                                "staccato_da_comma": cnum_prov(figlio),
                            }
                        )
            parti_marc = [corpo] + [f"{p['num']} {p['testo_con_marcatori']}" for p in punti]
            grezzo = " ".join(x for x in parti_marc if x)
            pulito, _ = togli_marcatori(grezzo, note_numeri)
            cnum = pulisci("".join(pnum.itertext()))
            abrogato = bool(RX_ABROGATO.match(pulito))
            commi.append(
                {
                    "num": cnum.rstrip("."),
                    "eId": figlio.get("eId"),
                    "testo": togli_marcatori(corpo, note_numeri)[0],
                    "lettere": punti,
                    "abrogato": abrogato,
                    "non_strutturato": False,
                }
            )
            righe.append(f"{cnum} " + " ".join([togli_marcatori(corpo, note_numeri)[0]] + _testo_punti(punti)).strip())
            righe_marc.append(f"{cnum} {grezzo}".strip())
        elif t == "section":
            for n in figlio.iter(f"{NS}authorialNote"):
                apparato["note_autoriali"].append(pulisci("".join(n.itertext())))
            resto = testo_el(figlio)
            if resto:
                apparato["paragrafi_senza_numero"].append(resto)
        else:
            apparato["paragrafi_senza_numero"].append(testo_el(figlio))
    for n in art.iter(f"{NS}authorialNote"):
        tx = pulisci("".join(n.itertext()))
        if tx not in apparato["note_autoriali"]:
            apparato["note_autoriali"].append(tx)

    testo = "\n".join(re.sub(r"\s+", " ", r).strip() for r in righe)
    testo_marc = "\n".join(righe_marc)
    corpo_txt = testo_marc
    ins = [i.get("eId") for i in art.iter(f"{NS}ins")]
    dels = [d.get("eId") for d in art.iter(f"{NS}del")]
    note_rich = Counter()
    for m in re.finditer(r"(?<![\w,])\((\d{1,3})\)(?![\w])", corpo_txt):
        if m.group(1) in note_numeri:
            note_rich[m.group(1)] += 1
    multiv = {
        "n_ins": len(ins),
        "ins_eids": ins,
        "n_del": len(dels),
        "n_apre_doppia": corpo_txt.count("(("),
        "n_chiude_doppia": corpo_txt.count("))"),
        "rimandi_nota": dict(note_rich),
        "n_aggiornamenti_apparato": len(apparato["aggiornamenti"]),
        "rubrica_con_marcatori": "((" in rubrica_grezza,
    }
    rimandi = []
    for r in art.iter(f"{NS}ref"):
        href = r.get("href") or ""
        rid_o, art_o = href_to_ref(href)
        rid_e, art_e, fram = href_to_ref_esteso(href)
        if href.startswith("#"):
            classe = "interno"
        elif rid_e and rid_e == atto_ref:
            classe = "interno"
        elif rid_e:
            classe = "esterno"
        else:
            classe = "non_risolto"
        rimandi.append(
            {
                "href": href,
                "testo": pulisci("".join(r.itertext())),
                "classe": classe,
                "ref_id": rid_e,
                "articolo": art_e,
                "frammento": fram,
                "ref_id_logica_originale": rid_o,
                "articolo_logica_originale": art_o,
                "in_apparato": False,
            }
        )
    app_txt = " ".join(a["testo"] for a in apparato["aggiornamenti"]) + " ".join(apparato["note_autoriali"])
    for rr in rimandi:
        if rr["testo"] and rr["testo"] in app_txt and rr["testo"] not in testo_marc:
            rr["in_apparato"] = True

    abrogato = len(commi) == 1 and bool(re.match(r"^\W*articolo\s+abrogat", commi[0]["testo"], re.I))
    tipo_atto, anno_atto, num_atto = (atto_ref.split("-") + [None, None, None])[:3]
    return {
        "article_id": f"Articolo_{numero}",
        "ref_id": f"{(tipo_atto or '').upper()}-{num_atto}-{anno_atto}-ART-{(numero or '').upper()}",
        "atto_ref_id": atto_ref,
        "tipo_nodo": "articolo",
        "eId": eid,
        "numero": numero,
        "num_grezzo": num_txt,
        "titolo": rubrica,
        "titolo_grezzo": rubrica_grezza,
        "partizione": partizione,
        "testo": (f"Articolo {numero} - {rubrica}.\n" if rubrica else f"Articolo {numero}.\n") + testo,
        "testo_corpo": testo,
        "testo_con_marcatori": testo_marc,
        "commi": commi,
        "n_commi": len(commi),
        "n_commi_abrogati": sum(c["abrogato"] for c in commi),
        "n_lettere": sum(len(c["lettere"]) for c in commi),
        "n_commi_non_strutturati": sum(c["non_strutturato"] for c in commi),
        "abrogato": abrogato,
        "rinvii_testuali_articolo": len(re.findall(r"\barticol[oi]\s+\d+", testo, re.I)),
        "apparato": apparato,
        "multivigenza": multiv,
        "rimandi": rimandi,
        "n_char": len(testo),
        "n_word": len(testo.split()),
        "fonte": {
            "origine": "normattiva_akn_caricaAKN",
            "nota": "testo multivigente; marcatori ((…)) e rimandi a nota tolti da 'testo', "
            "conservati in 'testo_con_marcatori'; apparato fuori dal testo",
        },
    }


def parse_allegati(root, note_numeri) -> list:
    out = []
    atts = root.find(f"./*/{NS}attachments")
    if atts is None:
        return out
    for i, a in enumerate(atts.findall(f"{NS}attachment"), 1):
        doc = a.find(f"{NS}doc")
        nome = doc.get("name") if doc is not None else None
        mb = doc.find(f"{NS}mainBody") if doc is not None else None
        testo = testo_el(mb) if mb is not None else ""
        n_tab = sum(1 for _ in mb.iter(f"{NS}table")) if mb is not None else 0
        n_graf = testo.lower().count("parte di provvedimento in formato grafico")
        n_art_citati = len(re.findall(r"«\s*Art\.\s*\d", testo))
        pulito = togli_marcatori(testo, note_numeri)[0]
        solo_abrog = bool(re.fullmatch(r"[\W\w]{0,80}abrogat\w*[\s\)\.]*", pulito, re.I)) and len(pulito) < 120
        if not pulito:
            esito = "assente"
        elif solo_abrog:
            esito = "abrogato"
        elif n_graf and len(pulito) < 300:
            esito = "solo_grafico"
        else:
            esito = "testo" + ("+tabelle" if n_tab else "") + ("+grafico" if n_graf else "")
        out.append(
            {
                "indice": i,
                "nome": nome,
                "esito": esito,
                "n_char": len(pulito),
                "n_tabelle": n_tab,
                "n_parti_grafiche": n_graf,
                "n_articoli_citati_tra_virgolette": n_art_citati,
                "n_ins": sum(1 for _ in a.iter(f"{NS}ins")),
                "inizio": pulito[:160],
            }
        )
    return out


def ref_id_da_frbr(root) -> str | None:
    for al in root.iter(f"{NS}FRBRalias"):
        if al.get("name") == "urn:nir":
            r, _ = href_to_ref(al.get("value"))
            return r
    return None


def data_espressione(root) -> str | None:
    ex = root.find(f"./*/{NS}meta/{NS}identification/{NS}FRBRExpression/{NS}FRBRdate")
    return ex.get("date") if ex is not None else None


def eli_alias(root) -> str | None:
    for al in root.iter(f"{NS}FRBRalias"):
        if al.get("name") == "eli":
            return al.get("value")
    return None


def split_atto(xml_bytes: bytes, ref_id: str | None = None) -> dict:
    root = ET.fromstring(xml_bytes)
    atto_ref = ref_id or ref_id_da_frbr(root) or "atto-sconosciuto"
    body = root.find(f"./*/{NS}body")
    tutto = "".join(root.itertext())
    note_numeri = set(RX_AGG.findall(tutto))
    articoli, visti = [], Counter()
    if body is not None:

        def visita(el, part):
            for c in el:
                t = locale(c.tag)
                if t == "article":
                    a = parse_articolo(c, note_numeri, atto_ref, part)
                    visti[a["numero"]] += 1
                    articoli.append(a)
                elif t in ("chapter", "section", "part", "title", "book", "subsection", "hcontainer"):
                    n = c.find(f"{NS}num")
                    h = c.find(f"{NS}heading")
                    p2 = {
                        "eId": c.get("eId"),
                        "tipo": t,
                        "num": pulisci("".join(n.itertext())) if n is not None else None,
                        "rubrica": pulisci("".join(h.itertext())) if h is not None else None,
                    }
                    visita(c, p2)

        visita(body, {})
    allegati = parse_allegati(root, note_numeri)
    rel_orig, scarti = relazioni_da_analysis(atto_ref, root)
    ins_art = {}
    for a in articoli:
        for e in a["multivigenza"]["ins_eids"]:
            ins_art[e] = a["numero"]
    rel_est, pmod_art = [], Counter()
    for mod in root.iter(f"{NS}textualMod"):
        eid = mod.get("eId", "")
        src_el, dst_el = mod.find(f"{NS}source"), mod.find(f"{NS}destination")
        testo_new = pulisci("".join(mod.itertext()))
        tipo_t = tipo_da_testo(testo_new) or MOD_TYPE.get(mod.get("type", ""))
        if eid.startswith("amod"):
            dst, dart, _ = href_to_ref_esteso(dst_el.get("href") if dst_el is not None else "")
            srca = RE_HREF_URN.search((src_el.get("href") if src_el is not None else "") or "")
            rel_est.append(
                {
                    "source": atto_ref,
                    "target": dst,
                    "type": tipo_t,
                    "type_dichiarato": mod.get("type"),
                    "method": "akn-analysis-amod-esteso",
                    "source_articolo": (srca.group(4) if srca else None),
                    "target_articolo": dart,
                    "evidence": testo_new[:200],
                }
            )
        elif eid.startswith("pmod"):
            dh = (dst_el.get("href") if dst_el is not None else "") or ""
            art_n = ins_art.get(dh.lstrip("#"))
            pmod_art[art_n or "fuori_articoli"] += 1
            rel_est.append(
                {
                    "source": None,
                    "target": atto_ref,
                    "type": tipo_t,
                    "type_dichiarato": mod.get("type"),
                    "method": "akn-analysis-pmod-esteso",
                    "source_href": (src_el.get("href") if src_el is not None else None),
                    "target_ins": dh,
                    "target_articolo": art_n,
                    "evidence": testo_new[:200],
                }
            )
    for a in articoli:
        a["multivigenza"]["n_pmod_analysis"] = pmod_art.get(a["numero"], 0)
    pr = {p.get("eId"): p.get("href") for p in root.iter(f"{NS}passiveRef")}
    lc = root.find(f"./*/{NS}meta/{NS}lifecycle")
    eventi = [
        {"data": e.get("date"), "href": pr.get((e.get("source") or "").lstrip("#"))}
        for e in (lc if lc is not None else [])
        if locale(e.tag) == "eventRef"
    ]

    rim = [r for a in articoli for r in a["rimandi"]]
    sintesi = {
        "atto_ref_id": atto_ref,
        "eli": eli_alias(root),
        "data_espressione": data_espressione(root),
        "sha256_xml": hashlib.sha256(xml_bytes).hexdigest(),
        "byte_xml": len(xml_bytes),
        "n_article_xml": sum(1 for _ in root.iter(f"{NS}article")),
        "n_article_body": len(articoli),
        "numeri_duplicati": {k: v for k, v in visti.items() if v > 1},
        "numeri_non_riconosciuti": sum(1 for a in articoli if not a["numero"]),
        "n_commi": sum(a["n_commi"] for a in articoli),
        "n_commi_abrogati": sum(a["n_commi_abrogati"] for a in articoli),
        "n_lettere": sum(a["n_lettere"] for a in articoli),
        "n_articoli_abrogati": sum(a["abrogato"] for a in articoli),
        "n_articoli_con_commi_non_strutturati": sum(1 for a in articoli if a["n_commi_non_strutturati"]),
        "n_articoli_testo_vuoto": sum(1 for a in articoli if not a["testo_corpo"].strip()),
        "rinvii_testuali_articolo": sum(a["rinvii_testuali_articolo"] for a in articoli),
        "n_articoli_senza_rubrica": sum(1 for a in articoli if not a["titolo"]),
        "n_articoli_con_marcatori": sum(
            1 for a in articoli if a["multivigenza"]["n_apre_doppia"] or a["multivigenza"]["n_ins"]
        ),
        "n_ins_body": sum(a["multivigenza"]["n_ins"] for a in articoli),
        "n_del_body": sum(a["multivigenza"]["n_del"] for a in articoli),
        "n_aggiornamenti_apparato": sum(len(a["apparato"]["aggiornamenti"]) for a in articoli),
        "n_note_autoriali_articoli": sum(len(a["apparato"]["note_autoriali"]) for a in articoli),
        "rimandi": {
            "totale": len(rim),
            **Counter(r["classe"] for r in rim),
            "in_apparato": sum(r["in_apparato"] for r in rim),
            "risolti_logica_originale": sum(1 for r in rim if r["ref_id_logica_originale"]),
            "risolti_logica_estesa": sum(1 for r in rim if r["ref_id"]),
            "con_articolo_logica_originale": sum(1 for r in rim if r["articolo_logica_originale"]),
            "con_articolo_logica_estesa": sum(1 for r in rim if r["articolo"]),
        },
        "relazioni_logica_originale": {
            "n": len(rel_orig),
            "per_tipo": dict(Counter(r["type"] for r in rel_orig)),
            "per_metodo": dict(Counter(r["method"] for r in rel_orig)),
            "scarti": dict(scarti),
        },
        "relazioni_logica_estesa": {
            "n": len(rel_est),
            "per_tipo": dict(Counter(f"{r['method']}:{r['type']}" for r in rel_est)),
            "type_dichiarato": dict(Counter(r["type_dichiarato"] for r in rel_est)),
            "amod_target_risolto": sum(1 for r in rel_est if r["method"].endswith("amod-esteso") and r["target"]),
            "pmod_collegate_ad_articolo": sum(
                1 for r in rel_est if r["method"].endswith("pmod-esteso") and r["target_articolo"]
            ),
            "pmod_con_source_risolto": sum(1 for r in rel_est if r["method"].endswith("pmod-esteso") and r["source"]),
        },
        "allegati": {"n": len(allegati), "per_esito": dict(Counter(a["esito"] for a in allegati))},
        "eventi_lifecycle": len(eventi),
        "ultimi_eventi": eventi[-8:],
    }
    return {
        "articoli": articoli,
        "allegati": allegati,
        "relazioni": [dict(r, logica="originale") for r in rel_orig] + [dict(r, logica="estesa") for r in rel_est],
        "sintesi": sintesi,
    }


def scrivi(risultato: dict, out: Path):
    out = Path(out)
    (out / "articoli").mkdir(parents=True, exist_ok=True)
    for a in risultato["articoli"]:
        (out / "articoli" / f"{a['article_id']}.json").write_text(
            json.dumps(a, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    (out / "allegati.json").write_text(
        json.dumps(risultato["allegati"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with open(out / "relazioni.jsonl", "w", encoding="utf-8") as f:
        for r in risultato["relazioni"]:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (out / "sintesi.json").write_text(json.dumps(risultato["sintesi"], ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Split AKN -> articoli (sperimentale)")
    ap.add_argument("--xml", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ref-id", default=None, help="es. dlgs-2008-81 (default: da FRBR urn:nir)")
    a = ap.parse_args(argv)
    protette = {x for x in os.environ.get("PROTECTED_OUTPUT_DIRS", "deliverable").split(":") if x}
    if protette & set(Path(a.out).resolve().as_posix().split("/")):
        print("RIFIUTATO: out sotto una cartella protetta (PROTECTED_OUTPUT_DIRS)", file=sys.stderr)
        return 2
    xml = Path(a.xml).read_bytes()
    try:
        r = split_atto(xml, a.ref_id)
    except ET.ParseError as e:
        print(f"ERRORE: XML non parsabile: {e}", file=sys.stderr)
        return 1
    scrivi(r, Path(a.out))
    print(json.dumps(r["sintesi"], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
