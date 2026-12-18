"""Text of the Allegato nodes from the attachment elements, read like the body."""

import re
import xml.etree.ElementTree as ET

from ricerca_normattiva import config_allegati as CFG

NS = "{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}"
BLOCCHI = {
    "p",
    "num",
    "heading",
    "subheading",
    "intro",
    "point",
    "paragraph",
    "content",
    "block",
    "tr",
    "td",
    "th",
    "li",
    "list",
    "blockList",
    "item",
    "wrapUp",
    "br",
    "eol",
}
LEGGIBILI = ("tabella", "articolato", "elenco", "testo")
PRIORITA_NON = ("breve", "rinvio_gu_omissis", "avviso_redazionale", "solo_segnaposto", "solo_immagine", "vuoto")
MOTIVO = {
    "solo_segnaposto": "abrogato",
    "solo_immagine": "solo_immagine",
    "avviso_redazionale": "avviso_redazionale",
    "rinvio_gu_omissis": "rinvio",
    "vuoto": "vuoto",
    "non_trovato": "non_trovato",
}

RX_GRAFICO = re.compile(r"\(*\s*parte\s+di\s+provvedimento\s+in\s+formato\s+grafico\s*\)*", re.I)
RX_RINVIO = re.compile(
    r"\b(?:allegat[oaie]|test[oi]|tabell[ae]|part[ei]|tariff[ae]|elench?[oi])\b[^.]{0,120}?\bpubblicat[oaie]\s+"
    r"(?:nel|nella|nei|nelle|sul|sulla|in)\b|\(\s*omissis\s*\)|\bomissis\b|\bsi\s+omette\b|\bnon\s+si\s+riporta\b|"
    r"\bnon\s+riportat[oaie]\b",
    re.I,
)
RX_AVVISO = re.compile(r"\bDECRETO\s+DECADUTO\b|\bNON\s+CONVERTITO\b|\bEFFETTI\s+SONO\s+STATI\s+FATTI\s+SALVI\b")
RX_ELENCO_RIGA = re.compile(r"^\s*(?:\d{1,3}\s*[.)°]|[a-z]{1,2}\s*\)|[-–•*]\s|[IVXLC]{1,6}\s*[.)]\s)")
RX_ART_RIGA = re.compile(
    r"^\s*art(?:icolo)?\.?\s*\d+[a-z]?(?:[\s\-]+(?:bis|ter|quater|quinquies|sexies|septies|octies|novies|decies))?"
    r"\s*(?:$|[.\-–(])",
    re.I,
)
RX_APPARATO = re.compile(r"^AGGIORNAMENTO\b")
RX_TRATTINI = re.compile(r"^-{6,}")


def righe(el):
    pezzi = []

    def rec(e):
        t = e.tag.split("}")[-1]
        if t == "authorialNote":
            return
        if t in BLOCCHI:
            pezzi.append("\n")
        pezzi.append(e.text or "")
        for f in e:
            rec(f)
            pezzi.append(f.tail or "")
        if t in BLOCCHI:
            pezzi.append("\n")

    if el is not None:
        rec(el)
    out = [re.sub(r"[ \t ]+", " ", r).strip() for r in "".join(pezzi).split("\n")]
    return [r for r in out if r]


def tronca_apparato(rr):
    for i, r in enumerate(rr):
        if RX_APPARATO.match(r) or (RX_TRATTINI.match(r) and i + 1 < len(rr) and RX_APPARATO.match(rr[i + 1])):
            return rr[:i], 1
    return rr, 0


def parole(testo, cfg=None):
    n = (cfg or CFG.carica())["allegati_testo"]["parola_minimo_lettere"]
    return re.findall(r"[^\W\d_]{%d,}" % n, testo or "")


def analizza_attachment(doc, nome, cfg=None):
    from parser import vigenza as V

    cfg = cfg or CFG.carica()
    a = cfg["allegati_testo"]
    leggibile, rinvio_soglia = a["soglia_leggibile_parole"], a["soglia_rinvio_parole"]
    corpo = doc.find(NS + "mainBody") if doc is not None else None
    if corpo is None:
        corpo = doc
    out = {"classe": "vuoto", "tipo": "", "parole": 0, "testo": "", "righe": 0, "tabelle": 0, "img": 0, "segnaposto": 0}
    if corpo is None:
        return out
    tag = lambda e: e.tag.split("}")[-1]
    out["img"] = sum(1 for e in corpo.iter() if tag(e) in ("img", "imageRef", "object"))
    out["tabelle"] = sum(1 for e in corpo.iter(NS + "table"))
    elementi_elenco = sum(1 for e in corpo.iter() if tag(e) in ("point", "item", "li"))
    rr, _ = tronca_apparato(righe(corpo))
    sporco = V.RX_RUMORE_IN_TESTA.sub("", " ".join(rr))
    resto = sporco[V.fine_intestazione_annesso(nome, sporco, None) :]
    grafico = len(RX_GRAFICO.findall(resto))
    resto = RX_GRAFICO.sub(" ", resto)
    resto = V.RX_RICHIAMO_NOTA.sub(" ", resto)
    segnaposto = 0

    def _blocco(m):
        nonlocal segnaposto
        if V.RX_ABROGAZIONE_NEL_BLOCCO.search(m.group(0)) or V.RX_CONFERMA_ABROGAZIONE.search(m.group(0)):
            segnaposto += 1
            return " "
        return m.group(0)

    resto = V.RX_BLOCCO_SEGNAPOSTO.sub(_blocco, resto)
    p = len(parole(resto, cfg))
    rinvio = bool(RX_RINVIO.search(resto))
    avviso = bool(RX_AVVISO.search(resto))
    celle = []
    for t in corpo.iter(NS + "table"):
        celle.extend(righe(t))
    parole_tabella = len(parole(" ".join(celle), cfg))
    righe_elenco = sum(1 for r in rr if RX_ELENCO_RIGA.match(r))
    righe_art = sum(1 for r in rr if RX_ART_RIGA.match(r))
    out.update(parole=p, testo=" ".join(resto.split()), righe=len(rr), segnaposto=segnaposto)
    if p >= leggibile and not (rinvio and p < rinvio_soglia):
        if out["tabelle"] and parole_tabella * 2 >= p:
            tipo = "tabella"
        elif righe_art >= 2:
            tipo = "articolato"
        elif (righe_elenco >= 3 and righe_elenco * 2 >= max(1, len(rr) - 1)) or (
            elementi_elenco >= 3 and righe_elenco >= 3
        ):
            tipo = "elenco"
        else:
            tipo = "testo"
        out.update(classe=tipo, tipo=tipo)
    elif rinvio and p < rinvio_soglia:
        out["classe"] = "rinvio_gu_omissis"
    elif (out["img"] or grafico) and p < leggibile:
        out["classe"] = "solo_immagine"
    elif segnaposto and p < leggibile:
        out["classe"] = "solo_segnaposto"
    elif avviso and p < leggibile:
        out["classe"] = "avviso_redazionale"
    elif p == 0:
        out["classe"] = "vuoto"
    else:
        out["classe"] = "breve"
    return out


def classe_nodo(atts):
    testo = " ".join(x["testo"] for x in atts if x["testo"])
    n_leg = [x for x in atts if x["classe"] in LEGGIBILI]
    if n_leg:
        classe, tipo = "leggibile", max(n_leg, key=lambda x: x["parole"])["tipo"]
    else:
        classe = next((c for c in PRIORITA_NON if any(x["classe"] == c for x in atts)), "non_trovato")
        tipo = ""
    con = classe in ("leggibile", "breve")
    return {
        "classe": classe,
        "tipo": tipo,
        "parole": sum(x["parole"] for x in atts),
        "testo": testo if con else "",
        "n_attachment": len(atts),
        "n_leggibili": len(n_leg),
        "con_testo": con,
        "motivo_senza_testo": "" if con else MOTIVO.get(classe, classe),
    }


def testi_nodi(xml_bytes, id_di, cfg=None):
    cfg = cfg or CFG.carica()
    root = ET.fromstring(xml_bytes)
    per_nodo = {}
    for att in root.iter(NS + "attachment"):
        d = att.find(NS + "doc")
        nome = (d.get("name") if d is not None else "") or ""
        per_nodo.setdefault(id_di(nome), []).append(analizza_attachment(d, nome, cfg))
    return {k: classe_nodo(v) for k, v in per_nodo.items()}
