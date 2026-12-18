"""Reader of the Normattiva multi-version AKN 3.0: articles, paragraphs, annexes, notes, amendments, citations."""

from __future__ import annotations

import hashlib
import re
import sys
import xml.etree.ElementTree as ET
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path

from parser import struttura, tabelle_caratteri
from parser.config import RADICE, carica, percorso, stesso_atto
from parser.normattiva import DatoMancante, Fonte
from parser.schema import norm_num
from parser.testo import normalizza_accenti

sys.path.insert(0, str(RADICE / "src"))
from akn_markers.akn_articoli import RX_AGG, togli_marcatori

RX_AGG_NOTA = re.compile(r"AGGIORNAMENTO\s*\((\d{1,3}[a-z]?)\)")

NS = "{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}"
CONTENITORI_XML = ("book", "part", "title", "chapter", "section", "subsection", "hcontainer")
RX_STACCO = re.compile(r"^-{3,}\s*$|^-{3,}\s*AGGIORNAMENTO")


def _loc(tag) -> str:
    return tag.replace(NS, "") if isinstance(tag, str) else ""


def _iso(aaaammgg: str | None) -> str | None:
    if not aaaammgg:
        return None
    return datetime.strptime(aaaammgg, "%Y%m%d").strftime("%Y-%m-%d")


BLOCCHI_RIGHE = frozenset(
    {"p", "num", "heading", "intro", "content", "point", "paragraph", "list", "wrapUp", "tr", "td", "th"}
)


def righe(el, salta=("authorialNote",), grezze=False) -> list[str]:
    pezzi = []
    blocchi = BLOCCHI_RIGHE

    def rec(e):
        t = _loc(e.tag)
        if t in salta:
            return
        if t in blocchi:
            pezzi.append("\n")
        pezzi.append(e.text or "")
        for f in e:
            rec(f)
            pezzi.append(f.tail or "")
        if t in blocchi:
            pezzi.append("\n")

    rec(el)
    if grezze:
        return [r.expandtabs(8).replace(" ", " ").rstrip() for r in "".join(pezzi).split("\n") if r.strip()]
    out = [re.sub(r"[ \t ]+", " ", r).strip() for r in "".join(pezzi).split("\n")]
    return [r for r in out if r]


def citazione(testo: str) -> str | None:
    m = re.search(carica()["testo_da_atto_modificante_citazione"], testo)
    return m.group("testo").strip() if m else None


def stacca_apparato(rr: list[str]) -> tuple[list[str], list[str], set]:
    teste = [re.compile(p) for p in carica()["normattiva"]["apparato_dopo_trattini"]]
    for i, r in enumerate(rr):
        dopo = next((x for x in rr[i + 1 :] if x.strip()), "")
        if (
            RX_STACCO.match(r) and (re.search(r"AGGIORNAMENTO", r) or any(p.match(dopo.strip()) for p in teste))
        ) or RX_AGG_NOTA.match(r):
            app = rr[i:]
            note = {m.group(1) for x in app for m in RX_AGG_NOTA.finditer(x)}
            return rr[:i], app, note
    return rr, [], set()


SOPPRESSIONE = "((...))"


def pulisci(r: str, note: set, tolti: list | None = None, cella: bool = False) -> str:
    rx = re.compile(carica()["abrogazione"]["soppressione"])
    pezzi = rx.split(_richiami_doppi(r, note, tolti, cella))
    puliti = [_togli_marcatori(x, note, tolti) for x in pezzi]
    return _c1((" %s " % SOPPRESSIONE).join(puliti).strip())


TOLTO = "\x00"


def _togli_marcatori(s: str, note: set, tolti: list | None = None) -> str:
    c = carica()["normattiva"]
    s = re.sub(c["marcatori"], TOLTO, s)

    def richiamo(m):
        if m.group(1) in note:
            if tolti is not None:
                tolti.append(m.group(0).strip())
            return TOLTO
        return m.group(0)

    s = re.sub(c["richiamo_nota"], richiamo, s)
    s = re.sub(r"\s*%s[\s%s]*(?=%s)" % (TOLTO, TOLTO, c["punteggiatura_dopo_marcatore"]), "", s)
    return re.sub(r"\s+", " ", s.replace(TOLTO, " ")).strip()


_NOTE_ATTO: ContextVar[frozenset] = ContextVar("note_atto", default=frozenset())


def _richiami_doppi(s: str, note: set, tolti: list | None = None, cella: bool = False) -> str:
    rx = re.compile(carica()["normattiva"]["richiamo_doppio"])
    if not cella and rx.fullmatch(s.strip()):
        if tolti is not None:
            tolti.append(s.strip())
        return ""
    atto = _NOTE_ATTO.get()

    def via(m):
        n = m.group(1)
        if n in note or (n in atto and re.search(r"[.;:)]\s*$", s[: m.start()])):
            if tolti is not None:
                tolti.append(m.group(0))
            return TOLTO
        return m.group(0)

    return rx.sub(via, s)


def _c1(s: str) -> str:
    for k, v in (carica()["abrogazione"].get("caratteri_c1") or {}).items():
        s = s.replace(k, v)
    return s


class Versione:
    def __init__(self, xml: bytes):
        self.xml = xml
        self.root = ET.fromstring(xml)
        self.sha256 = hashlib.sha256(xml).hexdigest()

        def data(percorso):
            e = self.root.find(percorso)
            return e.get("date") if e is not None else None

        self.data_espressione = data(".//%sFRBRExpression/%sFRBRdate" % (NS, NS))
        self.data_opera = data(".//%sFRBRWork/%sFRBRdate" % (NS, NS))
        self.articoli = {}
        for art in self.root.iter(NS + "article"):
            n = art.find(NS + "num")
            try:
                self.articoli.setdefault(norm_num("articolo", "".join(n.itertext()) if n is not None else ""), art)
            except ValueError:
                pass

    def inseriti(self) -> list[tuple[str, str]]:
        if getattr(self, "_inseriti", None) is not None:
            return self._inseriti
        body = self.root.find(".//" + NS + "body")
        ids = {e.get("eId") for e in body.iter() if e.get("eId")} if body is not None else set()
        out = []
        for tm in self.root.iter(NS + "textualMod"):
            if tm.get("type") != "insertion":
                continue
            d = tm.find(NS + "destination")
            if d is not None and (d.get("href") or "").lstrip("#") in ids:
                continue
            testo = "".join(
                x.text or "" for x in tm.iter() if isinstance(x.tag, str) and x.tag.rsplit("}", 1)[-1] == "text"
            )
            if testo.strip():
                out.append((tm.get("eId"), testo))
        self._inseriti = out
        return out

    def titolo(self) -> str:
        t = self.root.find(".//%spreface//%sdocTitle" % (NS, NS))
        return re.sub(r"\s+", " ", "".join(t.itertext())).strip() if t is not None else ""


def _testo_el(el, note) -> str:
    return " ".join(pulisci(r, note) for r in righe(el)).strip()


def _abrogato_da(testo: str) -> str | None:
    sys.path.insert(0, str(RADICE / "src" / "extraction"))
    from law_extractor import estrai_riferimenti

    rif = estrai_riferimenti(testo)
    return rif[0]["ref_id"] if rif else None


MOTIVO_RUBRICA_DAL_CONTENITORE = (
    "rubrica scritta nell'intestazione del contenitore, prima dell'etichetta dell'articolo: "
    "nell'uscita è la rubrica dell'articolo"
)
DETTAGLIO_RUBRICA_DAL_CONTENITORE = (
    "rubrica sostituita da quella tra parentesi nel corpo; il testo sostituito sta nell'intestazione del contenitore"
)


def edizione_da_scartare(voce: dict, allegato: dict | None) -> list[tuple]:
    spazi = lambda s: " ".join((s or "").split()).casefold()
    intestazione = [spazi(allegato[k]) for k in ("etichetta", "rubrica") if allegato is not None and allegato.get(k)]
    intestazione += [spazi(voce["rubrica"])] if voce.get("rubrica") else []
    intestazione = list(dict.fromkeys(intestazione))
    intestazione += [
        spazi(e["didascalia"])
        for e in voce["elementi"]
        if e["tipo"] == "figura" and e.get("didascalia") and str(e["pagina"]) == str(voce["pagine"][0])
    ]
    out = []
    for t in voce["edizione_tolta"]:
        for r in t["righe"]:
            if t["pagina"] == voce["pagine"][0] and spazi(r) in intestazione:
                intestazione.remove(spazi(r))
                continue
            out.append((t["pagina"], r))
    return out


def dichiara_aree_pdf(doc: dict) -> None:
    import hashlib

    interno = doc["_interno"]
    voci, sha = {}, {}
    for nid, p in interno["provenienza"].items():
        for a in p.get("aree", ()):
            f = Path(p["pdf"]) if Path(p["pdf"]).is_absolute() else percorso("source_raw") / p["pdf"]
            if f not in sha:
                sha[f] = hashlib.sha256(f.read_bytes()).hexdigest()
            k = (f.name, a["pagina"], tuple(a["riquadro"]), a["tipo"])
            voci.setdefault(
                k,
                {
                    "dove": [],
                    "file": f.name,
                    "sha256": sha[f],
                    "pagina": a["pagina"],
                    "riquadro": list(a["riquadro"]),
                    "tipo": a["tipo"],
                },
            )["dove"].append(nid)
    if voci:
        interno["aree_pdf"] = list(voci.values())


def dichiara_formex(doc: dict) -> None:
    interno = doc["_interno"]
    tf = [
        {"dove": [nid], "file": p["file"], "sha256": p["sha256_fonte"], "tbl": p["tbl_formex"]}
        for nid, p in interno["provenienza"].items()
        if "tbl_formex" in p
    ]
    if tf:
        interno["tabelle_formex"] = tf
    ti = [
        dict({"dove": [nid], "file": p["file"], "sha256": p["sha256_fonte"]}, **p["immagine_formex"])
        for nid, p in interno["provenienza"].items()
        if "immagine_formex" in p
    ]
    if ti:
        interno["tabelle_da_immagine"] = ti
    ff = [
        {
            "dove": [nid],
            "file": p["file"],
            "sha256": p["sha256_fonte"],
            "allegato": p["formule_formex"]["allegato"],
            "formula": k,
        }
        for nid, p in interno["provenienza"].items()
        if "formule_formex" in p
        for k in p["formule_formex"]["formule"]
    ]
    if ff:
        interno["formule_formex"] = ff


def _catene_di_eid(art_el, r: str) -> list[list[str]]:
    genitore = {f: e for e in art_el.iter() for f in e}
    dentro = lambda el: r.strip() in [x.strip() for x in righe(el)]
    catene = []
    for el in art_el.iter():
        if (
            el is art_el
            or _loc(el.tag) not in BLOCCHI_RIGHE
            or not dentro(el)
            or any(f is not el and _loc(f.tag) in BLOCCHI_RIGHE and dentro(f) for f in el.iter())
        ):
            continue
        c, e = [], el
        while e is not art_el:
            if e.get("eId"):
                c.append(e.get("eId"))
            e = genitore[e]
        catene.append(c)
    return catene


class AllegatoSenzaNumeroAccantoANumerati(ValueError):
    pass


class LettoreAKN:
    _rubrica_da_saltare = None

    def __init__(self, atto: dict, fonte: Fonte | None = None, vigenza: str | None = None, grezzo: bool = False):
        self.atto = atto
        self.grezzo = grezzo
        self.vigenza_richiesta = vigenza
        self.fonte = fonte or Fonte(rete=False)
        self.versioni = {}
        self.b = struttura.Costruttore(atto["id"])
        self.b.struttura_allegati = not grezzo
        self.sorgente = []
        self.sorgente_scartata = []
        self._richiami_da_precisare = []
        self._richiami_profilo = []
        self._num_art = None

    def versione(self, vigenza=None) -> Versione:
        xml, vig = self.fonte.akn(self.atto["id"], vigenza)
        if vig not in self.versioni:
            self.versioni[vig] = Versione(xml)
        return self.versioni[vig]

    def _vigenza_articolo(self, num: str, art_corr) -> tuple[object, dict]:
        return art_corr, {"stato": "vigente", "data_testo": self.corrente.data_espressione, "abrogato_da": None}

    def _scarta(self, dove, testo, motivo, dettaglio):
        self.sorgente_scartata.append(testo)
        self.b.scarta(dove, testo, motivo, dettaglio)

    def _apparato(self, dove, righe_app):
        self.b.interno["apparato"].setdefault(struttura._dove_completo(self.atto["id"], dove), []).extend(righe_app)

    def _pulita(self, r, note, dove, art_el=None):
        tolti = []
        t = pulisci(r, note, tolti)
        catene = _catene_di_eid(art_el, r) if art_el is not None and tolti else None
        if catene is not None and len(catene) > 1:
            occ = self.__dict__.setdefault("_letture_della_riga", {})
            k = occ.get((id(art_el), r.strip()), 0)
            occ[(id(art_el), r.strip())] = k + 1
            if k < len(catene):
                catene = [catene[k]]
        for x in tolti:
            n = len(self.b.interno.setdefault("scartato", []))
            self.b.scarta(dove, x, "apparato_normattiva", "richiamo alle note AGGIORNAMENTO di Normattiva")
            if catene is not None and len(self.b.interno["scartato"]) == n + 1:
                self._richiami_da_precisare.append((self.b.interno["scartato"][-1], catene, t))
        return t

    @staticmethod
    def _nodo_della_riga(doc, art: str, riga: str) -> str | None:
        sp = lambda x: re.sub(r"\s+", " ", x or "").strip()
        t = sp(normalizza_accenti(riga or "")[0])
        if len(t) < 10:
            return None
        trovati = []

        def rec(nodi, dentro):
            for n in nodi:
                d = dentro or n.get("id") == art
                if d and n.get("tipo") in ("comma", "lettera", "numero", "paragrafo") and sp(n.get("testo")) == t:
                    trovati.append(n["id"])
                rec(n.get("figli") or [], d)

        rec(doc.get("partizioni") or [], False)
        return trovati[0] if len(trovati) == 1 else None

    def _precisa_richiami(self, doc):
        per_eid = {}
        for nid, p in doc["_interno"]["provenienza"].items():
            if "eId" in p:
                per_eid.setdefault(p["eId"], []).append(nid)
        self._precisa_richiami_profilo(doc)
        restano = 0
        for voce, catene, riga in self._richiami_da_precisare:
            if not any(x is voce for x in doc["_interno"]["scartato"]):
                raise ValueError("voce di scartato persa prima di precisarne il dove: %r" % voce)
            if catene and all(not c for c in catene):
                art = "/".join(voce["dove"].split("/")[:2])
                if art in doc["_interno"]["provenienza"] and voce["dove"] != art:
                    voce["dove"] = art
                nodo = self._nodo_della_riga(doc, art, riga)
                if nodo is not None:
                    voce["dove"] = nodo
                else:
                    restano += 1
                continue
            scelti = {next((e for e in c if e in per_eid), None) for c in catene} - {None}
            nodi = sorted(per_eid[scelti.pop()], key=lambda n: (n.count("/"), n)) if len(scelti) == 1 else []
            unico = nodi and (len(nodi) == 1 or nodi[0].count("/") < nodi[1].count("/"))
            if unico and nodi[0].startswith(voce["dove"] + "/"):
                voce["dove"] = nodi[0]
            else:
                restano += 1
        if restano:
            doc["_interno"]["richiami_sull_articolo"] = restano

    def _precisa_richiami_profilo(self, doc):
        sp = lambda x: re.sub(r"\s+", " ", x or "").strip()
        for voce, riga in self.__dict__.get("_richiami_profilo", []):
            trovati = []
            forme = {sp(riga), sp(normalizza_accenti(riga)[0])}

            def rec(nodi, dentro):
                for n in nodi:
                    d = dentro or n.get("id") == voce["dove"]
                    if d and n.get("tipo") == "paragrafo" and sp(n.get("testo")) in forme:
                        trovati.append(n["id"])
                    rec(n.get("figli") or [], d)

            rec((doc.get("partizioni") or []) + (doc.get("allegati") or []), False)
            if len(trovati) == 1:
                voce["dove"] = trovati[0]

    def _articolo(self, art, rubrica_pendente, da=None):
        num_el, head = art.find(NS + "num"), art.find(NS + "heading")
        etichetta = re.sub(r"\s+", " ", "".join(num_el.itertext())).strip() if num_el is not None else None
        num = norm_num("articolo", etichetta)
        self._num_art = num
        if self.scelti is not None and num not in self.scelti:
            return
        sorgente_art, vig = self._vigenza_articolo(num, art)
        h = sorgente_art.find(NS + "heading") if sorgente_art is not None else head
        propria = _testo_el(h, set()) if h is not None else ""
        self._rubrica_da_saltare = None
        if sorgente_art is not None and not propria.strip():
            propria = self._rubrica_nel_primo_capoverso(sorgente_art, num) or ""
        rubrica = propria.strip() or rubrica_pendente or None
        if rubrica_pendente and not propria.strip():
            self.b.sposta("art-%s" % num, rubrica_pendente, MOTIVO_RUBRICA_DAL_CONTENITORE)
            if da is not None:
                self.b.interno.setdefault("rubriche_dal_contenitore", {})["%s/art-%s" % (self.b.atto_id, num)] = {
                    "eId": da
                }
        if rubrica_pendente and propria and self.b.pila and not self.b.pila[-1].get("rubrica"):
            self.b.aggiungi_rubrica_contenitore(rubrica_pendente)
            self.b.dubbio(
                "art-%s" % num,
                "rubrica nell'intestazione del contenitore («%s») data al contenitore: "
                "l'articolo ha la sua" % rubrica_pendente[:60],
            )
        elif rubrica_pendente and propria:
            self.b.interno.setdefault("rubriche_alternative", {})["art-%s" % num] = rubrica_pendente
            self._scarta(
                "art-%s" % num,
                rubrica_pendente,
                "rubrica_alternativa",
                "rubrica nell'intestazione del contenitore, diversa da quella dell'articolo",
            )
            self.b.dubbio(
                "art-%s" % num,
                "rubrica nell'intestazione del contenitore («%s») diversa da quella "
                "dell'articolo: tenuta quella dell'articolo" % rubrica_pendente[:60],
            )
        self.b.apri_articolo(num, etichetta, rubrica, vigenza=vig, prov={"eId": art.get("eId")})
        if sorgente_art is None:
            self.sorgente.append(etichetta or "")
            if h is not None and _testo_el(h, set()):
                self.sorgente.append(_testo_el(h, set()))
            return
        tutte, _, note_art = stacca_apparato(righe(sorgente_art))
        paragrafi = sorgente_art.findall(NS + "paragraph")
        if self._rubrica_da_saltare is not None and self._rubrica_da_saltare[2]:
            paragrafi = [p for p in paragrafi if p is not self._rubrica_da_saltare[1]]
        dai_metadati = self._testo_dai_metadati(paragrafi, note_art)
        if dai_metadati is not None:
            eid_tm, righe_tm = dai_metadati
            for p in paragrafi:
                self.b.scarta(
                    "art-%s" % num,
                    " ".join(r.strip() for r in righe(p) if r.strip()),
                    "sostituito_da_altra_fonte",
                    "capoverso del corpo dell'AKN sostituito dal testo dei metadati (textualMod) che lo contiene",
                )
            testa = [
                self._pulita(r, note_art, "art-%s" % num)
                for el in (sorgente_art.find(NS + "num"), h)
                if el is not None
                for r in righe(el)
            ]
            self.sorgente += testa + righe_tm
            self.b.interno.setdefault("testo_dai_metadati", {})["art-%s" % num] = {
                "textualMod": eid_tm,
                "versione": self.corrente.data_espressione,
                "righe": len(righe_tm),
            }
            self.b.dubbio(
                "art-%s" % num,
                "capoversi vuoti nel corpo dell'AKN: testo dell'articolo dai metadati "
                "della stessa versione (textualMod %s)" % eid_tm,
            )
            self._da_righe(righe_tm, {"eId": art.get("eId"), "textualMod": eid_tm})
            self._lettere_precedenti(num)
            self._testo_da_atto_modificante(num)
            self._lacune_da_atto_modificante(num)
            return
        self.sorgente += [self._pulita(r, note_art, "art-%s" % num, sorgente_art) for r in tutte]
        numerati = [
            p for p in paragrafi if p.find(NS + "num") is not None and "".join(p.find(NS + "num").itertext()).strip()
        ]
        if numerati and not _inizio_credibile(numerati[0]):
            self.b.dubbio(
                "art-%s" % num,
                "numero di comma «%s» nella marcatura AKN non credibile: letto a righe"
                % "".join(numerati[0].find(NS + "num").itertext()).strip(),
            )
            numerati = []
        if numerati:
            for p in paragrafi:
                self._paragrafo_numerato(p, num, note_art)
        elif (
            rubrica
            and self.b.art is not None
            and not any(_testo_el(p, note_art) for p in paragrafi if not stacca_apparato(righe(p))[1])
        ):
            m = re.match(r"^(.*?[^\d\s])\s+(1\.\s+(?=[A-ZÀ-Ý]).*)$", rubrica)
            if m:
                self.b.art["rubrica"] = m.group(1).strip()
                self.b.dubbio(
                    "art-%s" % num, "testo dell'articolo nell'intestazione della fonte: separato dalla rubrica"
                )
                primo, altri = struttura.commi_seguenti(m.group(2)[2:].strip(), "1")
                self.b.comma_("1", "1.", primo, prov={"eId": art.get("eId")})
                for et, n_c, r_c in altri:
                    self.b.comma_(n_c, et, r_c, prov={"eId": art.get("eId")})
            rr = [r for p in paragrafi for r in righe(p)]
            testo, app, note = stacca_apparato(rr)
            if app:
                self._apparato("art-%s" % num, app)
            if testo:
                self._da_righe([pulisci(r, note) for r in testo], {"eId": art.get("eId")})
        else:
            rr = [r for p in paragrafi for r in righe(p)]
            testo, app, note = stacca_apparato(rr)
            if app:
                self._apparato("art-%s" % num, app)
            self._da_righe(self._senza_rubrica([pulisci(r, note) for r in testo]), {"eId": art.get("eId")})
        self._lettere_precedenti(num)
        self._testo_da_atto_modificante(num)
        self._lacune_da_atto_modificante(num)

    def _rubrica_nel_primo_capoverso(self, art, num) -> str | None:
        paragrafi = art.findall(NS + "paragraph")
        if not paragrafi:
            return None
        primo = paragrafi[0]
        n_el = primo.find(NS + "num")
        if n_el is not None and "".join(n_el.itertext()).strip():
            return None
        note = stacca_apparato(righe(art))[2]
        rr = [x for x in (pulisci(r, note) for r in stacca_apparato(righe(primo))[0]) if x.strip()]
        if not rr:
            return None
        k = next((i for i, x in enumerate(rr) if struttura.classifica(x.strip())[0] != "testo"), len(rr))
        if k == 0:
            return None
        cand = re.sub(r"\s+", " ", " ".join(rr[:k])).strip()
        if (
            re.search(r"[;:]\s*$", cand)
            or len(cand) > carica()["normattiva"]["rubrica_nel_corpo_max"]
            or re.match(carica()["normattiva"]["rubrica_nel_corpo"], cand)
        ):
            return None
        if k < len(rr):
            dopo = rr[k]
        elif len(paragrafi) > 1:
            n2 = paragrafi[1].find(NS + "num")
            dopo = ("".join(n2.itertext()).strip() + " ") if n2 is not None else ""
            dopo += next((r for r in righe(paragrafi[1], salta=("authorialNote", "num")) if r.strip()), "")
        else:
            return None
        if struttura.classifica(dopo.strip())[:2] != ("comma", "1"):
            return None
        self._rubrica_da_saltare = (rr[:k], primo, k == len(rr))
        self.b.dubbio(
            "art-%s" % num, "rubrica nel primo capoverso senza numero (<heading/> vuoto nell'AKN): «%s»" % cand[:80]
        )
        return cand

    def _senza_rubrica(self, testo: list[str]) -> list[str]:
        if self._rubrica_da_saltare is None or self._rubrica_da_saltare[2]:
            return testo
        rub = self._rubrica_da_saltare[0]
        chiave = lambda s: re.sub(r"\W+", "", s.lower())
        piene = [i for i, x in enumerate(testo) if x.strip()][: len(rub)]
        if len(piene) < len(rub) or [chiave(testo[i]) for i in piene] != [chiave(x) for x in rub]:
            raise ValueError("rubrica nel primo capoverso «%s» non è all'inizio del testo letto" % " ".join(rub)[:60])
        self._rubrica_da_saltare = None
        return [x for i, x in enumerate(testo) if i not in piene]

    def _testo_dai_metadati(self, paragrafi, note_art):
        if not any(not "".join(p.itertext()).strip() for p in paragrafi):
            return None
        vuoto = carica()["testo_vuoto"]
        chiave = lambda s: re.sub(r"[^0-9a-zà-ù]+", "", s.lower())
        corpo = [chiave(pulisci(r, note_art)) for p in paragrafi for r in stacca_apparato(righe(p))[0]]
        corpo = [c for c in corpo if c]
        if not corpo:
            return None
        scelto = None
        for eid, testo in self.corrente.inseriti():
            rr = [pulisci(r, note_art) for r in testo.split("\n")]
            rr = [r for r in rr if not re.match(vuoto, r)]
            tk, pos = chiave(" ".join(rr)), 0
            for c in corpo:
                pos = tk.find(c, pos)
                if pos < 0:
                    break
                pos += len(c)
            if pos >= 0 and len(tk) > sum(map(len, corpo)) and (scelto is None or len(tk) < scelto[2]):
                scelto = (eid, rr, len(tk))
        return scelto[:2] if scelto else None

    def _testo_da_atto_modificante(self, num):
        import hashlib

        for voce in carica()["testo_da_atto_modificante"]:
            if voce["atto"] != self.atto["id"] or voce["articolo"] != num or self.b.art is None:
                continue
            if any(f["tipo"] == "comma" and f["num"] == voce["comma"] for f in self.b.art["figli"]):
                self.b.dubbio(
                    "art-%s" % num,
                    "testo_da_atto_modificante non applicato: il comma %s c'è nel corpo letto" % voce["comma"],
                )
                continue
            al = voce["alinea"]
            f = percorso("akn_cache") / al["file"]
            if hashlib.sha256(f.read_bytes()).hexdigest() != al["sha256"]:
                raise ValueError("%s: il file dell'atto modificante non ha lo sha256 della configurazione" % f)
            el = next((x for x in ET.fromstring(f.read_bytes()).iter() if x.get("eId") == al["eId"]), None)
            if el is None:
                raise ValueError("%s: eId %s non trovato" % (f, al["eId"]))
            testo_mod = " ".join(r.strip() for r in righe(el, salta=("authorialNote", "num")) if r.strip())
            alinea = citazione(testo_mod)
            if alinea is None:
                raise ValueError(
                    "%s %s: nessun testo fra virgolette in «%s»" % (al["file"], al["eId"], testo_mod[:120])
                )
            intero = " ".join(r.strip() for r in righe(el, salta=("authorialNote",)) if r.strip())
            k_al = intero.find(alinea)
            if k_al < 0:
                raise ValueError("%s %s: la citazione non sta nel capoverso" % (al["file"], al["eId"]))
            for fuori in (intero[:k_al], intero[k_al + len(alinea) :]):
                self.b.scarta(
                    "art-%s/co-%s" % (num, norm_num("comma", voce["comma"])),
                    fuori,
                    "fuori_citazione",
                    "testo dell'atto modificante fuori dalla citazione",
                )
            t, n, etich, resto = struttura.classifica(alinea)
            if (t, n) != ("comma", voce["comma"]):
                raise ValueError(
                    "%s: il testo citato non comincia con il comma %s: «%s»" % (al["file"], voce["comma"], alinea[:80])
                )
            comma = self.b.comma_(n, etich, resto, prov={"file": al["file"], "eId": al["eId"]})
            self.sorgente += [etich, resto]
            vecchia = self.versione(voce["lettere"]["versione"]).articoli[num]
            par = next(
                p
                for p in vecchia.iter(NS + "paragraph")
                if p.find(NS + "num") is not None
                and norm_num("comma", "".join(p.find(NS + "num").itertext())) == voce["comma"]
            )
            lette = []
            for pt in par.iter(NS + "point"):
                etl = "".join(pt.find(NS + "num").itertext()).strip()
                tl = " ".join(self._pulita(r, set(), "art-%s" % num) for r in righe(pt.find(NS + "content"))).strip()
                self.b.lettera_(
                    norm_num("lettera", etl),
                    etl,
                    tl,
                    prov={"eId": pt.get("eId"), "versione": voce["lettere"]["versione"]},
                )
                self.sorgente += [etl, tl]
                lette.append(norm_num("lettera", etl))
            figli = self.b.art["figli"]
            figli.remove(comma)
            numero = lambda x: int(re.match(r"\d+", x).group())
            k = next(
                (
                    i
                    for i, f in enumerate(figli)
                    if f["tipo"] == "comma" and re.match(r"\d", f["num"]) and numero(f["num"]) > numero(voce["comma"])
                ),
                len(figli),
            )
            figli.insert(k, comma)
            if lette != list(voce["lettere"]["lettere"]):
                raise ValueError(
                    "%s art. %s: lettere %s nella versione %s, attese %s"
                    % (self.atto["id"], num, lette, voce["lettere"]["versione"], voce["lettere"]["lettere"])
                )
            chiave = lambda s: re.sub(r"[^0-9a-zà-ù]+", "", normalizza_accenti(s)[0].lower())
            from difflib import SequenceMatcher

            ka = chiave(alinea)
            dai_metadati = [
                x
                for _, x in self.corrente.inseriti()
                if SequenceMatcher(None, ka, chiave(x)[: len(ka) + 20], autojunk=False).ratio()
                >= carica()["testo_da_atto_modificante_somiglianza"]
            ]
            self.b.interno.setdefault("testo_da_atto_modificante", {})["art-%s" % num] = {
                "comma": voce["comma"],
                "alinea": alinea,
                "fonte": {"file": al["file"], "eId": al["eId"]},
                "lettere": lette,
                "versione_lettere": voce["lettere"]["versione"],
                "prova": voce["prova"],
                "metadati_normattiva": [x for x in dai_metadati if chiave(x) != chiave(alinea)],
            }
            self.b.dubbio(
                "art-%s" % num,
                "comma %s ricostruito: alinea dall'atto modificante (%s, %s), lettere %s dalla "
                "versione del %s; %s"
                % (voce["comma"], al["file"], al["eId"], ", ".join(lette), voce["lettere"]["versione"], voce["prova"]),
            )
            return comma
        return None

    def _lacune_da_atto_modificante(self, num):
        import hashlib

        import pypdfium2 as pdfium

        from parser import lacune as L

        c = carica()["lacune_da_atto_modificante"]
        for voce in c["casi"]:
            if voce["atto"] != self.atto["id"] or voce["articolo"] != num or self.b.art is None:
                continue
            dove = "art-%s/co-%s" % (num, voce["comma"])
            figli = self.b.art["figli"]
            nodo = next((f for f in figli if f["tipo"] == "comma" and f["num"] == voce["comma"]), None)
            if nodo is None:
                continue
            akn = nodo["testo"]
            ps = carica()["paragrafi_spezzati"]
            segnale = (
                "rinvio senza numero (F2)"
                if re.search(ps["rinvio_troncato"], akn)
                else "senza punteggiatura finale (F3)"
                if not re.search(ps["chiude"], normalizza_accenti(akn)[0])
                else None
            )
            if segnale is None:
                self.b.dubbio(dove, "lacuna non recuperata: il comma letto finisce, nessun segnale di forma")
                continue
            pr, sf = voce["prescrizione"], voce["seconda_fonte"]
            f = percorso("akn_cache") / pr["file"]
            if hashlib.sha256(f.read_bytes()).hexdigest() != pr["sha256"]:
                raise ValueError("%s: il file dell'atto modificante non ha lo sha256 della configurazione" % f)
            el = next((x for x in ET.fromstring(f.read_bytes()).iter() if x.get("eId") == pr["eId"]), None)
            if el is None:
                raise ValueError("%s: eId %s non trovato" % (f, pr["eId"]))
            testo_mod = "\n".join(righe(el, salta=("authorialNote",)))
            if pr["tipo"] == "testo":
                prime = [k for k, _, _ in L.parole(akn)][: c["parole_inizio"]]
                prescritto = L.segmento_comma(testo_mod, voce["comma"], prime, c["parole_rinvio"])
            elif pr["tipo"] == "sostituzione_parole":
                vecchia = self.versione(pr["versione_precedente"]).articoli[num]
                par = [
                    p
                    for p in vecchia.iter(NS + "paragraph")
                    if p.find(NS + "num") is not None
                    and norm_num("comma", "".join(p.find(NS + "num").itertext())) == voce["comma"]
                ]
                if len(par) != 1:
                    raise ValueError(
                        "%s: %d commi %s nella versione %s" % (dove, len(par), voce["comma"], pr["versione_precedente"])
                    )
                vecchio = " ".join(r.strip() for r in righe(par[0].find(NS + "content")) if r.strip())
                prescritto = L.sostituisci_parole(vecchio, " ".join(testo_mod.split()), c["sostituzione_parole"])
            else:
                raise ValueError("%s: prescrizione «%s» non prevista" % (dove, pr["tipo"]))
            aggiunta, k = L.coda(akn, prescritto, c["soglia"], c["parole_dopo"])
            if not L.chiave(aggiunta):
                self.b.dubbio(dove, "lacuna non recuperata: l'atto modificante non prescrive testo oltre quello letto")
                continue
            pdf = percorso(sf["radice"]) / sf["file"]
            if hashlib.sha256(pdf.read_bytes()).hexdigest() != sf["sha256"]:
                raise ValueError("%s: la seconda fonte non ha lo sha256 della configurazione" % pdf)
            doc_pdf = pdfium.PdfDocument(str(pdf))
            if sf["lettura"] == "testo":
                pagine = " ".join(doc_pdf[p - 1].get_textpage().get_text_range() for p in sf["pagine"])
            elif sf["lettura"] == "ocr":
                pagine = " ".join(self._ocr_pagina(pdf, doc_pdf, p) for p in sf["pagine"])
            else:
                raise ValueError("%s: lettura «%s» della seconda fonte non prevista" % (dove, sf["lettura"]))
            if not L.nella_seconda_fonte(prescritto, k, pagine, c["parole_prima"]):
                self.b.dubbio(
                    dove,
                    "lacuna non recuperata: %s, pp. %s, non ha una volta sola il testo prescritto da %s"
                    % (sf["descrizione"], sf["pagine"], voce["atto_modificante"]),
                )
                continue
            assorbiti, resto = [], aggiunta
            i = figli.index(nodo)
            while i + 1 < len(figli):
                s = figli[i + 1]
                ks = L.chiave((s.get("etichetta") or "") + " " + (s.get("testo") or ""))
                if s["tipo"] != "comma" or s["figli"] or not ks or not L.chiave(resto).startswith(ks):
                    break
                fino = next(e for _, _, e in L.parole(resto) if len(L.chiave(resto[:e])) >= len(ks))
                assorbiti.append({"etichetta": s.get("etichetta"), "testo": s.get("testo")})
                resto = resto[fino:]
                figli.pop(i + 1)
            if not L.chiave(resto):
                resto = ""
            alinea, lettere = L.dividi_lettere(resto)
            ripetuti = [
                x
                for x in nodo["figli"]
                if x["tipo"] == "paragrafo"
                and not x["figli"]
                and L.chiave(x.get("testo"))
                and L.chiave(x["testo"]) in L.chiave(akn)
            ]
            if len(ripetuti) != len(nodo["figli"]):
                raise ValueError("%s: il comma ha figli che non ripetono il suo testo" % dove)
            for x in ripetuti:
                nodo["figli"].remove(x)
                self.b.scarta(
                    dove,
                    x["testo"],
                    "sostituito_da_altra_fonte",
                    "paragrafo che ripete parole del comma (marcatura di Normattiva): il comma è completato "
                    "dall'atto modificante (%s)" % voce["atto_modificante"],
                )
            pezzi = [akn.rstrip()] + ["%s %s" % (a["etichetta"], a["testo"]) for a in assorbiti]
            nodo["testo"] = re.sub(r"\s+", " ", " ".join(pezzi) + alinea.rstrip()).strip()
            if alinea.strip():
                self.sorgente.append(alinea.strip())
            for lt, tl in lettere:
                nodo["figli"].append(self.b._nodo("lettera", lt, lt + ")", testo=tl, prov=nodo["_prov"]))
                self.sorgente += [lt + ")", tl]
            self.b.interno.setdefault("lacune_recuperate", {})[dove] = {
                "segnale": segnale,
                "testo_akn": akn,
                "testo_prescritto": prescritto,
                "testo_aggiunto": alinea.strip(),
                "lettere": [{"lettera": lt, "testo": tl} for lt, tl in lettere],
                "commi_riuniti": assorbiti,
                "paragrafi_ripetuti": [x["testo"] for x in ripetuti],
                "atto_modificante": dict(pr, descrizione=voce["atto_modificante"]),
                "seconda_fonte": dict(sf),
            }
            self.b.dubbio(
                dove,
                "lacuna dell'AKN (%s) completata da %s: %s%s%s; stesso testo in %s, pp. %s"
                % (
                    segnale,
                    voce["atto_modificante"],
                    "«%s»" % alinea.strip()[:80] if alinea.strip() else "nessun testo aggiunto",
                    " e lettere %s" % ", ".join(lt for lt, _ in lettere) if lettere else "",
                    "; comma %s riunito" % ", ".join(a["etichetta"] for a in assorbiti) if assorbiti else "",
                    sf["descrizione"],
                    sf["pagine"],
                ),
            )

    _OCR = {}

    @classmethod
    def _ocr_pagina(cls, pdf, doc_pdf, p) -> str:
        import tempfile

        from parser.lettori import allegati_ocr as ao

        if (str(pdf), p) not in cls._OCR:
            with tempfile.TemporaryDirectory() as tmp:
                f = Path(tmp) / "pagina.png"
                doc_pdf[p - 1].render(scale=300 / 72).to_pil().convert("L").save(f)
                cls._OCR[(str(pdf), p)] = ao._tesseract(["-l", ao._ocr_cfg()["tesseract"]["lingua"], "--psm", "3"], f)
        return cls._OCR[(str(pdf), p)]

    def _dichiara_annessi_solo_segnaposto(self, doc):
        ss = getattr(self, "_annessi_ss", {})
        if not ss:
            return
        nodi = getattr(self, "_annessi_ss_nodi", {})
        trovati = {n["id"]: ss[id(n)] for n, _, _ in _itera_nodi(doc) if id(n) in ss and nodi.get(id(n)) is n}
        if trovati:
            doc["_interno"]["annessi_solo_segnaposto"] = trovati

    def _dichiara_altre_fonti(self, doc, codice, vig):
        gruppi = {}
        for nid, p in doc["_interno"]["provenienza"].items():
            if "textualMod" in p:
                k = (self.fonte.file_akn(codice, vig), "eId", p["textualMod"], "metadati_stessa_versione")
            elif "versione" in p:
                k = (self.fonte.file_akn(codice, p["versione"]), "eId", p["eId"], "lettere_da_versione_precedente")
            elif "file" in p and "eId" in p:
                k = (percorso("akn_cache") / p["file"], "eId", p["eId"], "atto_modificante")
            elif any(c in p for c in ("eId", "elemento", "nome", "pdf", "fonte")):
                continue
            else:
                raise ValueError("%s: provenienza non riconosciuta: %s" % (nid, p))
            gruppi.setdefault(k, []).append(nid)
        interno = doc["_interno"]
        for (f, chiave, valore, motivo), ids in gruppi.items():
            ids_pieni = [i if i.startswith(doc["id"] + "/") else "%s/%s" % (doc["id"], i) for i in ids]
            sotto = lambda k: any(k == i or k.startswith(i + "/") for i in ids_pieni)
            reg = struttura.registri_vuoti()
            reg["testo_fonte"] = {k: v for k, v in interno["testo_fonte"].items() if sotto(k)}
            for r in ("scartato", "spostato"):
                reg[r] = [x for x in interno.get(r, []) if sotto(x["dove"])]
                if r in interno:
                    interno[r] = [x for x in interno[r] if not sotto(x["dove"])]
            struttura.registra_altra_fonte(interno, doc["id"], ids, f, {chiave: valore}, motivo, reg)

    def _lettere_precedenti(self, num):
        for voce in carica()["lettere_da_versione_precedente"]:
            if voce["atto"] != self.atto["id"] or voce["articolo"] != num or self.b.art is None:
                continue
            comma = next((f for f in self.b.art["figli"] if f["tipo"] == "comma" and f["num"] == voce["comma"]), None)
            lettere = [f["num"] for f in comma["figli"] if f["tipo"] == "lettera"] if comma is not None else []
            if not lettere or any(x in voce["lettere"] for x in lettere):
                continue
            vecchia = self.versione(voce["versione"]).articoli[num]
            par = next(
                p
                for p in vecchia.iter(NS + "paragraph")
                if p.find(NS + "num") is not None
                and norm_num("comma", "".join(p.find(NS + "num").itertext())) == voce["comma"]
            )
            nuove = []
            for pt in par.iter(NS + "point"):
                etich = "".join(pt.find(NS + "num").itertext()).strip()
                n = norm_num("lettera", etich)
                if n not in voce["lettere"]:
                    continue
                testo = " ".join(self._pulita(r, set(), "art-%s" % num) for r in righe(pt.find(NS + "content"))).strip()
                nodo = self.b._nodo(
                    "lettera", n, etich, testo=testo, prov={"eId": pt.get("eId"), "versione": voce["versione"]}
                )
                self.sorgente += [etich, testo]
                nuove.append(nodo)
            if [x["num"] for x in nuove] != list(voce["lettere"]):
                raise ValueError(
                    "%s art. %s: lettere %s non trovate nella versione %s"
                    % (self.atto["id"], num, voce["lettere"], voce["versione"])
                )
            k = next((i for i, f in enumerate(comma["figli"]) if f["tipo"] == "lettera"), len(comma["figli"]))
            comma["figli"][k:k] = nuove
            self.b.interno.setdefault("lettere_da_versione_precedente", {})["art-%s" % num] = {
                "comma": voce["comma"],
                "lettere": list(voce["lettere"]),
                "versione": voce["versione"],
                "prova": voce["prova"],
            }
            self.b.dubbio(
                "art-%s" % num,
                "lettere %s del comma %s dalla versione del %s: %s"
                % (", ".join(voce["lettere"]), voce["comma"], voce["versione"], voce["prova"]),
            )

    def _da_righe(self, rr, prov):
        classi = [struttura.classifica(r) if r else ("testo", None, None, "") for r in rr]
        ultimo = None
        numero_aperto = None
        for i, r in enumerate(rr):
            if not r:
                continue
            tipo, n, etich, resto = classi[i]
            m_num = re.fullmatch(r"(\d+)\.", r.strip())
            commi = [f["num"] for f in (self.b.art or {}).get("figli", []) if f["tipo"] == "comma"]
            if (
                m_num
                and i + 1 < len(rr)
                and rr[i + 1]
                and commi
                and struttura.successivo("comma", commi[-1], m_num.group(1))
            ):
                rr[i + 1] = r.strip() + " " + rr[i + 1]
                classi[i + 1] = struttura.classifica(rr[i + 1])
                self.b.dubbio(
                    str(prov), "etichetta di comma «%s» su una riga a sé: unita al testo che segue" % r.strip()
                )
                continue
            if ultimo is not None and tipo == "testo" and re.fullmatch(r"\d[\d.,]*", r.strip()):
                ultimo["testo"] = ((ultimo.get("testo") or "") + " " + r).strip()
                self.b.dubbio(str(prov), "riga fatta solo di un numero unita alla precedente: «%s»" % r)
                continue
            if (
                ultimo is not None
                and i > 0
                and rr[i - 1]
                and not re.search(r"[.;:!?»”)]\s*$", rr[i - 1])
                and (tipo == "testo" or (tipo == "comma" and not struttura.comma_o_testo(self.b, n, etich, prov)))
            ):
                ultimo["testo"] = ((ultimo.get("testo") or "") + " " + r).strip()
                self.b.dubbio(str(prov), "riga unita alla precedente (a capo a metà frase): «%s»" % r[:60])
                continue
            if tipo == "testo" and self.b.lettera is not None:
                prossima = next((c for c in classi[i + 1 :] if c[0] != "testo"), None)
                if (
                    prossima
                    and prossima[0] == "lettera"
                    and struttura.lettera_successiva(self.b.lettera["num"], prossima[1])
                ):
                    ultimo = self.b.paragrafo(r, prov=prov, padre=self.b.lettera)
                    continue
            if tipo == "comma" and not struttura.comma_o_testo(self.b, n, etich, prov):
                tipo = "testo"
            if tipo == "comma":
                ultimo = self.b.comma_(n, etich, resto, prov=prov)
                numero_aperto = None
            elif tipo == "lettera" and numero_aperto is not None and self.b.lettera is None:
                ultimo = self.b.paragrafo(r, prov=prov, padre=numero_aperto)
                self.b.dubbio(
                    str(prov),
                    "lettera «%s» dentro la voce numerata «%s»: paragrafo della voce" % (etich, numero_aperto["num"]),
                )
            elif tipo == "lettera" and (self.b.comma is not None or self.b.art is not None):
                ultimo = self.b.lettera_(n, etich, resto, prov=prov)
                numero_aperto = None
            elif tipo == "numero" and (self.b.lettera is not None or self.b.comma is not None):
                ultimo = self.b.numero_(n, etich, resto, prov=prov)
                numero_aperto = (
                    ultimo if self.b.lettera is None and ultimo is not None and ultimo["tipo"] == "numero" else None
                )
            elif self.b.comma is not None and "etichetta" in self.b.comma:
                dopo = next((classi[j] for j in range(i + 1, len(rr)) if rr[j] and classi[j][0] != "testo"), None)
                if numero_aperto is not None and dopo is not None and dopo[0] == "numero":
                    padre = numero_aperto
                elif self.b.lettera is not None and dopo is not None and dopo[0] == "lettera":
                    padre = self.b.lettera
                else:
                    padre = self.b.comma
                ultimo = self.b.paragrafo(r, prov=prov, padre=padre)
            else:
                ultimo = self.b.comma_(None, None, r, prov=prov)
                numero_aperto = None

    def _paragrafo_numerato(self, p, num_art, note_art=frozenset()):
        num_el = p.find(NS + "num")
        etich = re.sub(r"\s+", " ", "".join(num_el.itertext())).strip() if num_el is not None else ""
        if etich:
            self.b.confine(p.get("eId") or num_art)
        rr_tutte = righe(p, salta=("authorialNote", "num"))
        _, app, note = stacca_apparato(rr_tutte)
        note = set(note) | set(note_art)
        if not etich:
            if app:
                self._apparato("art-%s" % num_art, app)
            testo = [pulisci(r, note) for r in stacca_apparato(rr_tutte)[0]]
            if self._rubrica_da_saltare is not None and self._rubrica_da_saltare[1] is p:
                testo = self._senza_rubrica(testo)
            for r in testo:
                t2, n2, et2, r2 = struttura.classifica(r)
                commi = [f["num"] for f in (self.b.art or {}).get("figli", []) if f["tipo"] == "comma"]
                if t2 == "comma" and commi and struttura.successivo("comma", commi[-1], n2):
                    self.b.dubbio(p.get("eId") or num_art, "comma «%s» in un capoverso senza numero: aperto" % et2)
                    self.b.comma_(n2, et2, r2 or None, prov={"eId": p.get("eId")})
                elif t2 == "lettera" and self.b.comma is not None and self._lettera_che_segue(n2):
                    self.b.dubbio(
                        p.get("eId") or "art-%s" % num_art, "lettera «%s» in un capoverso senza numero: aperta" % et2
                    )
                    self.b.lettera_(n2, et2, r2 or None, prov={"eId": p.get("eId")})
                elif t2 == "lettera" and self.b.comma is not None:
                    self.b.dubbio(
                        p.get("eId") or "art-%s" % num_art,
                        "lettera «%s» fuori serie in un capoverso senza numero: lasciata paragrafo" % et2,
                    )
                    self.b.paragrafo(r, prov={"eId": p.get("eId")})
                else:
                    self.b.paragrafo(r, prov={"eId": p.get("eId")})
            return
        lista = p.find(NS + "list")
        resto_righe = []
        if lista is not None:
            intro = lista.find(NS + "intro")
            testo_comma = _testo_el(intro, note) if intro is not None else ""
            unito = self._rimando_spezzato(lista, testo_comma, note)
            if unito is not None:
                self.b.dubbio(
                    p.get("eId") or num_art,
                    "elenco di una sola voce dopo un rimando («%s»): riunito al comma" % testo_comma[-30:],
                )
                testo_comma, lista = unito, None
        else:
            cont = p.find(NS + "content")
            rr, app2, note2 = stacca_apparato(righe(cont) if cont is not None else [])
            app, note = app + app2, note | note2
            rr = [pulisci(r, note) for r in rr]
            i_lett = next((k for k, r in enumerate(rr) if k > 0 and struttura.classifica(r)[0] == "lettera"), None)
            if i_lett is not None:
                testo_comma = " ".join(rr[:i_lett]).strip()
                resto_righe = rr[i_lett:]
            else:
                testo_comma = " ".join(rr).strip()
                resto_righe = []
        if app:
            self._apparato("art-%s" % num_art, app)
        num_comma = norm_num("comma", etich)
        seguenti, numeri, lettere = [], [], []
        testo_comma, seguenti = struttura.commi_seguenti(testo_comma, num_comma)
        if not seguenti:
            testo_comma, seguenti = struttura.commi_decimali(testo_comma, num_comma)
        if lista is None:
            if not resto_righe:
                testo_comma, lettere = self._numeri_in_linea(testo_comma, p, "lettera")
                if not lettere:
                    testo_comma, numeri = self._numeri_in_linea(testo_comma, p)
        self.b.comma_(num_comma, etich, testo_comma or None, prov={"eId": p.get("eId")}, da_num=True)
        for et_n, n_n, r_n in lettere if lista is None and not resto_righe else []:
            self.b.lettera_(n_n, et_n, r_n or None, prov={"eId": p.get("eId")})
        for et_n, n_n, r_n in numeri:
            self.b.numero_(n_n, et_n, r_n or None, prov={"eId": p.get("eId")})
        for et_c, n_c, r_c in seguenti:
            self.b.dubbio(p.get("eId") or num_art, "comma «%s» nello stesso capoverso del precedente: separato" % et_c)
            self.b.comma_(n_c, et_c, r_c or None, prov={"eId": p.get("eId")})
        ultimo_comma = seguenti[-1][1] if seguenti else num_comma
        for r in resto_righe if lista is None else []:
            t2, n2, et2, r2 = struttura.classifica(r)
            if t2 == "comma" and struttura.successivo("comma", ultimo_comma, n2):
                self.b.dubbio(
                    p.get("eId") or num_art, "comma «%s» dopo le lettere, nello stesso capoverso: separato" % et2
                )
                self.b.comma_(n2, et2, r2 or None, prov={"eId": p.get("eId")})
                ultimo_comma = n2
            elif t2 == "lettera":
                self.b.lettera_(n2, et2, r2 or None, prov={"eId": p.get("eId")})
            elif t2 == "numero" and (self.b.lettera is not None or self.b.comma is not None):
                self.b.numero_(n2, et2, r2 or None, prov={"eId": p.get("eId")})
            else:
                self.b.paragrafo(r, prov={"eId": p.get("eId")}, padre=self.b.lettera or self.b.comma)
        if lista is not None:
            dopo = self._punti(lista, note, livello=0, comma=num_comma)
            wrap = lista.find(NS + "wrapUp")
            if wrap is not None:
                testo_w, dopo_w = struttura.commi_seguenti(_testo_el(wrap, note), dopo[-1][1] if dopo else num_comma)
                self.b.paragrafo(testo_w, prov={"eId": p.get("eId")})
                dopo += dopo_w
            for et_c, n_c, r_c in dopo:
                self.b.dubbio(p.get("eId") or num_art, "comma «%s» dentro l'ultima voce dell'elenco: separato" % et_c)
                self.b.comma_(n_c, et_c, r_c or None, prov={"eId": p.get("eId")})

    def _lettera_che_segue(self, n: str) -> bool:
        lettere = [f["num"] for f in self.b.comma["figli"] if f["tipo"] == "lettera"]
        return n == "a" if not lettere else struttura.lettera_successiva(lettere[-1], n)

    def _rimando_spezzato(self, lista, intro: str, note) -> str | None:
        punti = lista.findall(NS + "point")
        if (
            len(punti) != 1
            or punti[0].find(NS + "list") is not None
            or lista.find(NS + "wrapUp") is not None
            or not re.search(carica()["normattiva"]["rimando_spezzato"], intro or "")
        ):
            return None
        pt = punti[0]
        n_el, cont = pt.find(NS + "num"), pt.find(NS + "content")
        etich = re.sub(r"\s+", " ", "".join(n_el.itertext())).strip() if n_el is not None else ""
        rr, _, note2 = stacca_apparato(righe(cont) if cont is not None else [])
        testo = " ".join(pulisci(r, note | note2) for r in rr).strip()
        return " ".join(x for x in [intro.strip(), etich, testo] if x)

    def _numeri_in_linea(self, testo, el, tipo="numero", punto=False):
        intro, numeri = struttura.numeri_in_linea(testo or "", tipo, punto=punto)
        if numeri:
            self.b.dubbio(
                el.get("eId") or "",
                "%s %s nello stesso capoverso: separati"
                % ("lettere" if tipo == "lettera" else "numeri", ", ".join(e for e, _, _ in numeri)),
            )
            return intro, numeri
        return testo, []

    def _punti(self, lista, note, livello, comma=None):
        dopo = []
        punti = lista.findall(NS + "point")
        for i_pt, pt in enumerate(punti):
            n_el = pt.find(NS + "num")
            etich = re.sub(r"\s+", " ", "".join(n_el.itertext())).strip() if n_el is not None else ""
            sotto = pt.find(NS + "list")
            if sotto is not None:
                intro = sotto.find(NS + "intro")
                testo = _testo_el(intro, note) if intro is not None else ""
            else:
                cont = pt.find(NS + "content")
                rr, app, note2 = stacca_apparato(righe(cont) if cont is not None else [])
                if app:
                    if self._num_art is None:
                        raise ValueError("nota d'apparato dentro una lettera fuori da un articolo: %r" % app[:1])
                    self._apparato("art-%s" % self._num_art, app)
                testo = " ".join(pulisci(r, note | note2) for r in rr).strip()
            tipo = "lettera" if re.match(r"^[a-z]", etich) else "numero"
            try:
                num = norm_num(tipo, etich)
            except ValueError:
                self.b.paragrafo((etich + " " + testo).strip(), prov={"eId": pt.get("eId")})
                continue
            numeri = []
            if livello == 0 and comma and sotto is None and i_pt == len(punti) - 1:
                testo, dopo = struttura.commi_seguenti(testo, comma)
                if not dopo:
                    testo, dopo = struttura.commi_decimali(testo, comma)
            if tipo == "lettera" and sotto is None:
                testo, numeri = self._numeri_in_linea(testo, pt, punto=True)
            if tipo == "lettera":
                self.b.lettera_(num, etich, testo or None, prov={"eId": pt.get("eId")})
                for et_n, n_n, r_n in numeri:
                    self.b.numero_(n_n, et_n, r_n or None, prov={"eId": pt.get("eId")})
            else:
                self.b.numero_(num, etich, testo or None, prov={"eId": pt.get("eId")})
            if sotto is not None:
                self._punti(sotto, note, livello + 1)
        return dopo

    def _contenitore(self, el):
        n, h = el.find(NS + "num"), el.find(NS + "heading")
        testo = " ".join(
            x for x in [_testo_el(n, set()) if n is not None else "", _testo_el(h, set()) if h is not None else ""] if x
        )
        prima, trovati = struttura.contenitori(testo)
        voce_sorgente = {"testo": testo, "nodi": []}
        self.sorgente.append(voce_sorgente)
        pendente = prima or None
        self._solo_rubrica = not trovati
        for i, c in enumerate(trovati):
            rub = c["rubrica"]
            if i == len(trovati) - 1 and rub and not self.rubriche_negli_articoli:
                rub, resto = struttura.separa_maiuscolo(rub)
                pendente = (pendente + " " + resto).strip() if pendente and resto else (resto or pendente)
                rub = rub or None
            nodo = self.b.apri_contenitore(c["tipo"], c["num"], c["etichetta"], rub, prov={"eId": el.get("eId")})
            if nodo is not None:
                voce_sorgente["nodi"].append((nodo, " ".join(x for x in (c["etichetta"], rub) if x)))
        if not trovati and pendente and self.rubriche_negli_articoli:
            self.b.aggiungi_rubrica_contenitore(pendente)
            pendente = None
        return pendente

    def _titoletto_di_gruppo(self, el, titoletto):
        nums = []
        for a in el:
            if _loc(a.tag) != "article":
                continue
            h = a.find(NS + "heading")
            if nums and h is not None and "".join(h.itertext()).strip():
                break
            n_el = a.find(NS + "num")
            num = (
                norm_num("articolo", re.sub(r"\s+", " ", "".join(n_el.itertext())).strip())
                if n_el is not None
                else None
            )
            if num is not None and (self.scelti is None or num in self.scelti):
                nums.append(num)
        if len(nums) > 1:
            self.b.interno.setdefault("titoletti_di_gruppo", {})["%s/art-%s" % (self.atto["id"], nums[0])] = {
                "titoletto": titoletto,
                "articoli_seguenti": ["%s/art-%s" % (self.atto["id"], n) for n in nums[1:]],
            }

    def _conferma_titoletti(self, doc):
        interno = doc["_interno"]
        if "titoletti_di_gruppo" not in interno:
            return
        from parser.testo import normalizza_accenti

        forma = lambda s: " ".join(normalizza_accenti(s or "")[0].split()).casefold()
        uguale = lambda a, b: forma(a) == forma(b)
        nodi = {}

        def visita(ns):
            for n in ns:
                nodi[n["id"]] = n
                visita(n["figli"])

        visita(doc["partizioni"])
        sostituite = interno["rubriche_sostituite"] if "rubriche_sostituite" in interno else {}
        tenuti = {
            k: v
            for k, v in interno["titoletti_di_gruppo"].items()
            if k in nodi
            and (
                uguale(nodi[k].get("rubrica"), v["titoletto"])
                or (k in sostituite and uguale(sostituite[k]["heading"], v["titoletto"]))
            )
        }
        if tenuti:
            interno["titoletti_di_gruppo"] = tenuti
        else:
            del interno["titoletti_di_gruppo"]

    def _visita(self, el, pendente=None, da=None):
        for f in el:
            t = _loc(f.tag)
            if t in CONTENITORI_XML:
                p = self._contenitore(f)
                solo = p is not None and self._solo_rubrica
                self._visita(f, p, f.get("eId") if solo else None)
                if p is not None:
                    self._titoletto_di_gruppo(f, p)
            elif t == "article":
                self._articolo(f, pendente, da)
                pendente, da = None, None
                self._num_art = None
            elif t in ("num", "heading"):
                continue
            elif "".join(f.itertext()).strip():
                self.b.dubbio(f.get("eId") or t, "elemento <%s> del corpo non letto" % t)

    def leggi(self) -> dict:
        self.fonte.risolvi(self.atto)
        self.corrente = self.versione(self.vigenza_richiesta)
        testo = " ".join(self.corrente.root.itertext())
        gettone = _NOTE_ATTO.set(frozenset(RX_AGG_NOTA.findall(testo)))
        try:
            return self._leggi()
        finally:
            _NOTE_ATTO.reset(gettone)

    def _leggi(self) -> dict:
        voce = self.fonte.risolvi(self.atto)
        self.corrente = self.versione(self.vigenza_richiesta)
        per = self.atto.get("perimetro") or {"tipo": "completo"}
        self.scelti = None
        if per["tipo"] == "estratto" and "articoli_scelti" in self.atto:
            self.scelti = set(self.atto["articoli_scelti"])
        elif per["tipo"] == "estratto":
            from parser.lettori.docx import articoli_del_word

            self.scelti = set(articoli_del_word(percorso("source_raw") / self.atto["file_selezione"]))
        arts = list(self.corrente.root.iter(NS + "article"))
        con_rubrica = sum(
            1 for a in arts if a.find(NS + "heading") is not None and "".join(a.find(NS + "heading").itertext()).strip()
        )
        self.rubriche_negli_articoli = con_rubrica * 2 >= len(arts)
        root = self.corrente.root
        pf = root.find(".//" + NS + "preface")
        if pf is not None:
            spazi = lambda s: re.sub(r"\s+", " ", s).strip()
            titolo_xml = spazi(self.corrente.titolo())
            pezzi_pf, unite, pos = [], [], 0
            for r in righe(pf):
                s = spazi(r)
                if s:
                    pezzi_pf.append((pos, pos + len(s)))
                    unite.append(s)
                    pos += len(s) + 1
            unite = " ".join(unite)
            k = unite.find(titolo_xml) if titolo_xml else -1
            if titolo_xml and k < 0:
                raise ValueError("docTitle non trovato nel preface: %r" % titolo_xml[:80])
            fine = k + len(titolo_xml)
            for a, b in pezzi_pf:
                fuori = [unite[a:b]] if k < 0 or b <= k or a >= fine else [unite[a:k], unite[fine:b]]
                for x in fuori:
                    if x.strip():
                        self.b.scarta(
                            "preface",
                            x.strip(),
                            "intestazione_atto",
                            "intestazione dell'atto nell'AKN (preface): tipo, data e numero stanno negli estremi",
                        )
            t = self.corrente.titolo()
            for rx in carica()["normattiva"]["titolo_da_togliere"]:
                for m in re.finditer(rx, t):
                    self.b.scarta(
                        "preface",
                        m.group(0),
                        "intestazione_atto",
                        "markup di Normattiva o codice "
                        "redazionale tolto dal titolo (configs normattiva.titolo_da_togliere)",
                    )
                t = re.sub(rx, "", t).strip()
        pre = root.find(".//" + NS + "preamble")
        if pre is not None:
            self.b.apri_preambolo(prov={"elemento": "preamble"})
            for r in righe(pre):
                t = self._pulita(r, set(), "pre-1")
                self.b.paragrafo(t)
                self.sorgente.append(t)
            self.b.chiudi_preambolo()
        body = root.find(".//" + NS + "body")
        self._visita(body)
        concl = root.find(".//" + NS + "conclusions")
        self.b.chiudi_fuori_articoli()
        if concl is not None:
            for r in righe(concl):
                t = self._pulita(r, set(), "conclusioni")
                self.b.paragrafo(t, prov={"elemento": "conclusions"})
                self.sorgente.append(t)
        if self.scelti is None:
            self._allegati(root)
        e = dict(self.atto["estremi"])
        e["data"] = e.get("data") or self.corrente.data_opera
        e["titolo"] = self._titolo(e.get("titolo") or "")
        sorgente = {
            "scelta": "akn",
            "codice_redazionale": voce["codice"],
            "vigenza_richiesta": _iso(self.vigenza_richiesta or voce["corrente"]),
            "data_espressione": self.corrente.data_espressione,
            "sha256": self.corrente.sha256,
            "controlli": [{"tipo": "file_selezione", "file": self.atto.get("file_selezione")}],
        }
        self._rubriche_sostituite(self.b.radice)
        doc = self.b.documento(e, sorgente, per, pota_vuoti=self.scelti is not None)
        self._togli_avvisi(doc)
        self._richiami_orfani(doc)
        c1 = {
            "%#x" % ord(k): self.corrente.xml.decode("utf-8", "replace").count(k)
            for k in (carica()["abrogazione"].get("caratteri_c1") or {})
        }
        c1 = {k: v for k, v in c1.items() if v}
        if c1:
            doc["_interno"]["caratteri_c1"] = c1
            self.b.dubbio("testo", "caratteri di controllo dell'XML sostituiti: %s" % c1)
        doc["_interno"]["versioni_usate"] = sorted(self.versioni)
        self._precisa_richiami(doc)
        self._dichiara_altre_fonti(doc, voce["codice"], self.vigenza_richiesta or voce["corrente"])
        dichiara_aree_pdf(doc)
        dichiara_formex(doc)
        vivi = {id(n) for n, _, _ in _itera_nodi(doc)}
        self._dichiara_annessi_solo_segnaposto(doc)
        righe_src = []
        for s in self.sorgente:
            if isinstance(s, dict):
                if all(id(n) in vivi for n, _ in s["nodi"]):
                    righe_src.append(s["testo"])
                else:
                    righe_src += [pz for n, pz in s["nodi"] if id(n) in vivi]
            else:
                righe_src.append(s)
        doc["_interno"]["testo_sorgente"] = _togli(righe_src, self.sorgente_scartata)
        if self.scelti is not None:
            chiave = "articoli_scelti" if "articoli_scelti" in self.atto else "articoli_scelti_dal_word"
            doc["_interno"][chiave] = sorted(self.scelti, key=_ord_art)
        if self.atto.get("profilo_ricerca"):
            doc["_interno"]["profilo_ricerca"] = self.atto["profilo_ricerca"]
        if not self.grezzo:
            from parser import vigenza

            if (
                self.atto.get("profilo_ricerca") == "attachment_articolo"
                and not vigenza._file(self.fonte, self.atto["id"]).exists()
            ):
                doc["_interno"]["dubbi"].append(
                    {"dove": doc["id"], "cosa": "profilo ricerca: date di abrogazione non risolte"}
                )
            else:
                doc = vigenza.applica(doc, self.fonte, self)
            stato = vigenza.stato_atto(doc, self.fonte)
            if stato:
                doc["vigenza"] = stato
            vigenza.articoli_annesso_abrogati(doc)
            vigenza.espressione_del_giorno_prima(doc, self.fonte, self)
            vigenza.preambolo_alla_data(doc, self.fonte, self)
            self._conferma_titoletti(doc)
            mancano = [
                v
                for v in carica()["lacune_da_atto_modificante"]["casi"]
                if stesso_atto(v["atto"], self.atto["id"])
                and "art-%s/co-%s" % (v["articolo"], v["comma"]) not in doc["_interno"].get("lacune_recuperate", {})
            ]
            if mancano:
                raise ValueError(
                    "%s: lacune in configurazione non recuperate: %s (vedi i dubbi)"
                    % (self.atto["id"], ", ".join("art-%s/co-%s" % (v["articolo"], v["comma"]) for v in mancano))
                )
            note = self.atto.get("note_vigenza") or []
            if note:
                doc["_interno"]["note_vigenza"] = [dict(n, id="%s/%s" % (doc["id"], n["partizione"])) for n in note]
            note = self.atto.get("note_fonte") or []
            if note:
                from parser.schema import itera

                ids = {n["id"] for n, _, _ in itera(doc)}
                manca = [n["partizione"] for n in note if "%s/%s" % (doc["id"], n["partizione"]) not in ids]
                if manca:
                    raise ValueError("%s: note_fonte su partizioni assenti %s" % (doc["id"], manca))
                doc["_interno"]["note_fonte"] = [dict(n, id="%s/%s" % (doc["id"], n["partizione"])) for n in note]
            self._punteggiatura_finale(doc)
        return doc

    def _punteggiatura_finale(self, doc):
        voci = self.atto["punteggiatura_finale"] if "punteggiatura_finale" in self.atto else []
        if not voci:
            return
        from parser.schema import itera

        nodi = {n["id"]: n for n, _, _ in itera(doc)}
        fatti = []
        for v in voci:
            nid = "%s/%s" % (doc["id"], v["partizione"])
            if nid not in nodi or not nodi[nid].get("testo"):
                raise ValueError("%s: punteggiatura_finale su una partizione assente o senza testo" % nid)
            t = nodi[nid]["testo"].rstrip()
            if re.search(r"[.;:,!?]$", t):
                raise ValueError("%s: punteggiatura_finale, ma il testo finisce già con «%s»" % (nid, t[-1]))
            nodi[nid]["testo"] = t + v["segno"]
            fatti.append(dict(v, id=nid))
        doc["_interno"]["punteggiatura_fine_aggiunta"] = fatti

    def _allegato_dalla_gazzetta(self, num, gz):
        from parser.lettori.allegati_gazzetta import figure

        cart = percorso("lavoro_aggiunti") / self.atto["id"] / "figure_gazzetta"
        figure_lette = figure(self.atto["id"], num, gz, percorso("fonti_aggiunte") / gz["file"], cart)
        for el in figure_lette:
            self.b.figura(
                None,
                prov={
                    "pdf": gz["file"],
                    "pagina": el["pagina"],
                    "fonte": "gazzetta_ufficiale",
                    "immagine": el["immagine"],
                    "sha256": el["sha256"],
                    "gruppo": None,
                    "verso": el["verso"],
                },
            )
            self.b.dubbio(
                "all-%s" % num,
                "figura dal PDF della Gazzetta (%s, pagina %d): Normattiva dà l'allegato in "
                "formato grafico; immagine incorporata, bitmap originale non ricampionata%s, %dx%d pixel, "
                "sha256 %s"
                % (
                    gz["file"],
                    el["pagina"],
                    (", " + " e ".join(el["verso"]) + " come nella pagina") if el["verso"] else "",
                    el["dimensioni"][0],
                    el["dimensioni"][1],
                    el["sha256"][:12],
                ),
            )
        self.b.interno.setdefault("allegati_dalla_gazzetta", []).append(num)
        self._testo_ocr_gazzetta(num, gz, figure_lette)
        return True

    def _testo_ocr_gazzetta(self, num, gz, figure_lette):
        gc = carica()["aggiungi"]["gazzetta"]
        voci = [
            v
            for v in gc.get("ocr_allegati") or []
            if stesso_atto(v["atto"], self.atto["id"]) and norm_num("allegato", str(v["allegato"])) == num
        ]
        if not voci:
            return
        if len(voci) > 1 or not figure_lette:
            raise ValueError(
                "%s allegato %s: %d voci di ocr_allegati, %d figure"
                % (self.atto["id"], num, len(voci), len(figure_lette))
            )
        voce = voci[0]
        from parser.lettori import allegati_ocr as ao

        vers = ao.versioni_rapidocr()
        righe = []
        for el in figure_lette:
            righe += [(el, t) for t in ao.righe_rapidocr(Path(el["immagine"]))]
        if not righe:
            raise ValueError("%s allegato %s: RapidOCR non ha letto niente" % (self.atto["id"], num))
        for el, t in righe:
            self.b.paragrafo(
                t,
                prov={
                    "pdf": gz["file"],
                    "pagina": el["pagina"],
                    "fonte": "gazzetta_ufficiale",
                    "metodo": "ocr_rapidocr",
                    "immagine": el["sha256"],
                },
            )
            self.sorgente.append(t)
        el0 = figure_lette[0]
        misura = dict(
            voce["misura"], tipo="parole esatte contro la trascrizione di riferimento", riferimento=voce["riferimento"]
        )
        self.b.allegato["lettura"] = {
            "metodo": "ocr_rapidocr",
            "motore": {
                "programma": "RapidOCR",
                "versione": vers["rapidocr"],
                "inferenza": "torch " + vers["torch"],
                "modelli": list(gc["ocr_modelli"]),
            },
            "misura": misura,
            "immagine": {"sha256": el0["sha256"], "pagina": el0["pagina"], "fonte": "gazzetta_ufficiale"},
        }
        self.b.dubbio(
            "all-%s" % num,
            "testo OCR (ocr_rapidocr, RapidOCR %s, torch %s) delle %d righe lette dall'immagine "
            "della Gazzetta (%s, pagina %d): parole esatte %.2f %% contro la trascrizione di riferimento (%s)"
            % (
                vers["rapidocr"],
                vers["torch"],
                len(righe),
                gz["file"],
                el0["pagina"],
                voce["misura"]["parole_esatte_percento"],
                voce["riferimento"],
            ),
        )

    def _allegato_grafico(self, num_allegato):
        if "allegati_gazzetta" in self.atto:
            try:
                num = norm_num("allegato", num_allegato)
            except ValueError:
                num = None
            if num in self.atto["allegati_gazzetta"]["allegati"]:
                return self._allegato_dalla_gazzetta(num, self.atto["allegati_gazzetta"])
        cfg = carica()["allegati_grafici"]
        ac = cfg["atti"].get(self.atto["id"])
        if ac is None:
            return False
        if ac["versione"] != (self.vigenza_richiesta if self.vigenza_richiesta is not None else "corrente"):
            return False
        try:
            num = norm_num("allegato", num_allegato)
        except ValueError:
            return False
        spec = {str(k): v for k, v in ac["allegati"].items()}.get(num)
        if spec is None:
            return False
        import json

        from parser.lettori.pdf_allegati import cartella

        f = cartella() / "pacchetto.json"
        if not f.exists():
            raise DatoMancante("pacchetto.json assente: python -m parser.lettori.pdf_allegati --pacchetto")
        per_atto = json.loads(f.read_text(encoding="utf-8")).get(self.atto["id"])
        if per_atto is None or num not in per_atto:
            raise DatoMancante(
                "pacchetto.json senza %s allegato %s: rigenerarlo con python -m parser.lettori.pdf_allegati "
                "--pacchetto" % (self.atto["id"], num)
            )
        voce = per_atto[num]
        if not voce["entra"]:
            self.b.dubbio(
                "all-%s" % num, "allegato in formato grafico: contenuto dal PDF non inserito (%s)" % voce["motivo"]
            )
            return False
        if "pagine_ordine_geometrico" in voce and voce["pagine_ordine_geometrico"]:
            import hashlib

            f = Path(ac["pdf"]) if Path(ac["pdf"]).is_absolute() else percorso("source_raw") / ac["pdf"]
            sha = hashlib.sha256(f.read_bytes()).hexdigest()
            for p in voce["pagine_ordine_geometrico"]:
                self.b.dubbio(
                    "all-%s" % num,
                    "pagina %d del PDF (%s): righe spezzate nel flusso, la completezza la legge "
                    "in ordine geometrico" % (p, f.name),
                )
                self.b.interno.setdefault("pagine_geometriche", []).append(
                    {
                        "dove": "%s/all-%s" % (self.atto["id"], norm_num("allegato", num)),
                        "file": f.name,
                        "sha256": sha,
                        "pagina": p,
                    }
                )
        for pagina, r in edizione_da_scartare(voce, self.b.allegato):
            self.b.scarta(
                "all-%s/pagina-%s" % (num, pagina),
                r,
                "materiale_edizione",
                "materiale dell'edizione del PDF (testatina, piè di pagina, nota dell'editore)",
            )
        self.b.interno.setdefault("allegati_dal_pdf", []).append(num)
        if voce.get("rubrica") and self.b.allegato is not None and not self.b.allegato.get("rubrica"):
            self.b.allegato["rubrica"] = voce["rubrica"]
            self.b.sorgente_consumata.append(voce["rubrica"])
            self.sorgente.append(voce["rubrica"])
        elementi = list(voce["elementi"])
        elementi = self._rubrica_nel_pdf(num, elementi)
        prec = None
        note_tra = []
        contate = [0]
        intestazioni = []

        def provenienza(el):
            if spec["tipo"] == "formex":
                return {"fonte": voce["fonte"], "file": voce["file"], "sha256_fonte": voce["sha256"]}
            p = {"pdf": ac["pdf"], "pagina": el["pagina"]}
            if "fonte" in ac:
                p["fonte"] = ac["fonte"]
            return p

        def paragrafo(el):
            prov_p = provenienza(el)
            if el.get("formex_formule"):
                prov_p["formule_formex"] = {"allegato": el["formex_allegato"], "formule": el["formex_formule"]}
            self.b.paragrafo(el["testo"], prov=prov_p)
            self.sorgente.append(el["testo"])
            if el.get("titolo_formex"):
                resta = el["testo"].lower().split()
                via = [w for w in el["titolo_formex"].split() if w.lower() not in resta]
                self.b.scarta(
                    "all-%s" % num,
                    " ".join(via),
                    "sostituito_da_altra_fonte",
                    "titolo dell'allegato della direttiva nel Formex («%s»), scritto come nel TU" % el["titolo_formex"],
                    file=prov_p["file"],
                    sha256=prov_p["sha256_fonte"],
                )
            if el.get("nota_di_tabella"):
                self.b.sposta(
                    "all-%s" % num,
                    el["testo"],
                    "nota della tabella: nel Formex prima delle righe, nel TU e nell'uscita dopo la tabella",
                )
            if el.get("testo_pdf"):
                self.b.interno.setdefault("allegati_apici", {}).setdefault("all-%s" % num, []).append(
                    {"pagina": el["pagina"], "testo_pdf": el["testo_pdf"], "testo": el["testo"]}
                )

        def svuota():
            for x in note_tra:
                paragrafo(x)
            note_tra.clear()
            contate[0] = 0

        for el in elementi:
            prov = provenienza(el)
            if el["tipo"] == "figura":
                prov["immagine"] = str(cartella() / cfg["figure"] / el["file"])
                prov["sha256"] = el["sha256"]
                prov["gruppo"] = el["gruppo"]
                prov["verso"] = el["verso"]
                didascalia, da = el["didascalia"], "PDF"
                if didascalia is None and spec["tipo"] == "figura":
                    didascalia, da = (self.b.allegato or {}).get("rubrica"), "rubrica dell'AKN"
                svuota()
                prec = None
                if el.get("riquadro_didascalia") and da == "PDF":
                    prov["aree"] = [{"pagina": el["pagina"], "riquadro": el["riquadro_didascalia"], "tipo": "figure"}]
                self.b.figura(didascalia, prov=prov)
                if didascalia and da == "PDF":
                    self.sorgente.append(didascalia)
                    self.b.sorgente_consumata.append(didascalia)
                if spec["tipo"] == "formex":
                    self.b.dubbio(
                        "all-%s" % num,
                        "figura dal testo ufficiale (%s, file %s): immagine convertita in "
                        "PNG senza ricampionarla, %dx%d pixel, sha256 %s; didascalia: %s"
                        % (
                            voce["fonte"],
                            el["originale"],
                            el["dimensioni"][0],
                            el["dimensioni"][1],
                            el["sha256"][:12],
                            ("«%s»" % didascalia) if didascalia else "nessuna",
                        ),
                    )
                    continue
                self.b.dubbio(
                    "all-%s" % num,
                    "figura dal PDF della fonte (pagina %s): immagine incorporata, bitmap "
                    "originale non ricampionata%s, %dx%d pixel, sha256 %s; didascalia: %s"
                    % (
                        el["pagina"],
                        (", " + " e ".join(el["verso"]) + " come nella pagina") if el["verso"] else "",
                        el["dimensioni"][0],
                        el["dimensioni"][1],
                        el["sha256"][:12],
                        ("«%s» (%s)" % (didascalia, da)) if didascalia else "nessuna",
                    ),
                )
                continue
            if el["tipo"] == "tabella":
                self.sorgente += [c for riga in el["celle"] for c in riga if c]
                k = self._continuazione(prec, el, intestazioni)
                if k is not None:
                    nodo = prec[0]
                    if "riquadro" in el:
                        nodo["_prov"].setdefault("aree", []).append(
                            {"pagina": el["pagina"], "riquadro": el["riquadro"], "tipo": "tabella"}
                        )
                    nuove = el["celle"][k:]
                    if nuove and nodo["celle"] and _cella_che_continua(nodo["celle"][-1], nuove[0]):
                        self.b.interno.setdefault("celle_continuate", {}).setdefault("all-%s" % num, []).append(
                            {"pagine": [prec[1], el["pagina"]], "riga": nuove[0]}
                        )
                        self.b.dubbio(
                            "all-%s" % num,
                            "cella che continua dalla pagina %s alla %s: unita alla riga prima "
                            "(«%s»)" % (prec[1], el["pagina"], " | ".join(c for c in nuove[0] if c)[:80]),
                        )
                        for c in nuove[0]:
                            if c:
                                self.b.sposta(
                                    "all-%s/pagina-%s" % (num, el["pagina"]),
                                    c,
                                    "coda di una cella spezzata a fine pagina, unita alla riga prima",
                                )
                        nodo["celle"][-1] = [
                            (a + " " + b).strip() if b else a for a, b in zip(nodo["celle"][-1], nuove[0])
                        ]
                        nodo["celle"] += nuove[1:]
                    else:
                        nodo["celle"] += nuove
                    self.b.sorgente_consumata += [c for riga in nuove for c in riga if c]
                    for c in (c for riga in el["celle"][:k] for c in riga if c):
                        self._scarta(
                            "all-%s" % num,
                            c,
                            "intestazione_ripetuta",
                            "intestazione ripetuta della tabella che continua nella pagina dopo",
                        )
                    self.b.interno.setdefault("tabelle_unite", {}).setdefault("all-%s" % num, []).append(
                        {
                            "pagine": [prec[1], el["pagina"]],
                            "righe_intestazione_tolte": k,
                            "righe_aggiunte": len(nuove),
                            "note_spostate_in_coda": len(note_tra) - contate[0],
                        }
                    )
                    contate[0] = len(note_tra)
                    prec = (nodo, el["pagina"])
                else:
                    svuota()
                    if "riquadro" in el:
                        prov["aree"] = [{"pagina": el["pagina"], "riquadro": el["riquadro"], "tipo": "tabella"}]
                    if el.get("formex_tbl"):
                        prov["tbl_formex"] = el["formex_tbl"]
                    if el.get("immagine_formex"):
                        prov["immagine_formex"] = {
                            "fileref": el["immagine_formex"],
                            "ricostruzione": el["ricostruzione"],
                            "discordi": el["discordi_immagine"],
                            "celle_unite": el["celle_unite"],
                            "colonne_senza_intestazione": el["colonne_senza_intestazione"],
                        }
                        es = el["esiti_immagine"]
                        self.b.dubbio(
                            "all-%s" % num,
                            "tabella che il testo ufficiale dà come immagine (%s, file %s), "
                            "ricostruita: griglia dalle linee della tabella nella pagina del TU, testo delle "
                            "celle dalla trascrizione dell'immagine nel Formex; tre letture per cella "
                            "(Formex, Tesseract, RapidOCR): concordi %d, discordi solo negli esponenti o nei "
                            "richiami di nota %d, discordi %d%s, vuote %d; celle che coprono più righe o "
                            "colonne, scritte nella prima posizione: %d; colonne con la prima riga vuota: %s"
                            % (
                                voce["fonte"],
                                el["immagine_formex"],
                                es["concorde"],
                                es["esponenti"],
                                es["discorde"],
                                (
                                    " ("
                                    + "; ".join(
                                        "riga %d colonna %d «%s»" % (d["riga"] + 1, d["colonna"] + 1, d["formex"])
                                        for d in el["discordi_immagine"]
                                    )
                                    + ")"
                                )
                                if el["discordi_immagine"]
                                else "",
                                es["vuota"],
                                len(el["celle_unite"]),
                                ", ".join(str(j + 1) for j in el["colonne_senza_intestazione"]) or "nessuna",
                            ),
                        )
                    prec = (self.b.tabella(el["celle"], prov=prov), el["pagina"])
                    if el["celle"]:
                        intestazioni.append(el["celle"][0])
                for c in el.get("celle_pdf") or []:
                    self.b.interno.setdefault("allegati_apici", {}).setdefault("all-%s" % num, []).append(
                        {
                            "pagina": el["pagina"],
                            "tabella": el.get("numero"),
                            "riga": c["riga"],
                            "colonna": c["colonna"],
                            "testo_pdf": c["testo_pdf"],
                            "testo": el["celle"][c["riga"]][c["colonna"]],
                        }
                    )
            elif prec is not None and el["pagina"] is not None and el["pagina"] == prec[1]:
                note_tra.append(el)
            else:
                svuota()
                prec = None
                paragrafo(el)
        svuota()
        for r in voce["richiami_dubbi"]:
            self.b.dubbio(
                "all-%s" % num,
                "pagina %s, «%s»: richiamo di nota %s %s" % (r["pagina"], r["riga"], r["richiamo"], r["motivo"]),
            )
        if spec["tipo"] in ("testo", "testo_e_figure"):
            self.b.dubbio(
                "all-%s" % num,
                "contenuto %s (%s, pagine del file %s-%s): tabelle lette da pdfminer "
                "e da PDFium nella griglia disegnata, concordi; testo fuori dalle tabelle concorde%s"
                % (
                    "da " + ac["fonte"] if "fonte" in ac else "dal PDF della fonte",
                    ac["pdf"],
                    voce["pagine"][0],
                    voce["pagine"][1],
                    "; immagini con la didascalia lette due volte" if spec["tipo"] == "testo_e_figure" else "",
                ),
            )
        if spec["tipo"] == "formex":
            sl = voce["seconda_lettura"]
            self.b.interno.setdefault("allegati_seconda_lettura", {})["all-%s" % num] = sl
            tu = voce["tu_sul_formex"]
            elementi = {e["ordine"]: e for e in voce["elementi"]}
            for d in tu["celle_decise"]:
                e = elementi[d["posizione"][0]]
                d["tabella_intestazione"] = (
                    [" ".join(str(x).split()) for x in e["celle"][0]] if e["tipo"] == "tabella" else None
                )
            self.b.interno.setdefault("allegati_tu_sul_formex", {})["all-%s" % num] = tu
            for d in tu["celle_decise"]:
                self.b.scarta(
                    "all-%s" % num,
                    d["tolto"],
                    "escluso_per_decisione",
                    "cella del Formex «%s» resa come nel TU «%s» (%s)" % (d["formex"], d["tu"], d["decisione"]),
                    file=voce["file"],
                    sha256=voce["sha256"],
                )
            self.b.dubbio(
                "all-%s" % num,
                "contenuto dal testo ufficiale: %s (file %s, sha256 %s"
                "). Seconda lettura, OCR delle pagine %s-%s del PDF della fonte (%s; %s): %d righe "
                "su %d stanno nel testo ufficiale (più %d che concordano solo leggendo le lettere greche come "
                "latine e %d ricomposte a pezzi dentro la stessa riga di tabella), %d discordi in attesa di "
                "revisione, %d troppo corte per un "
                "confronto; %d pezzi del testo ufficiale su %d non stanno in nessuna delle due letture (di cui %d "
                "dei %d che vengono dal testo delle immagini, che non entra nel pacchetto). Il TU prevale sul "
                "Formex. Sostituzioni di punteggiatura, con la variante nelle due "
                "letture e nelle pagine della cella: %d (%s). Parole del Formex assenti dalle due letture, "
                "con parole simili nel TU, lasciate come nel Formex: la cella del TU va riletta per "
                "intero: %d (%s). Prove e ritagli in _interno.allegati_tu_sul_formex"
                % (
                    voce["fonte"],
                    voce["file"],
                    voce["sha256"][:12],
                    voce["pagine"][0],
                    voce["pagine"][1],
                    sl["letture"]["A"],
                    sl["letture"]["B"],
                    sl["concordi"],
                    sl["righe"],
                    len(sl["concordi_greche"]),
                    len(sl["concordi_a_pezzi"]),
                    len(sl["discordi"]),
                    len(sl["corte"]),
                    len(sl["pezzi_non_trovati"]),
                    sl["pezzi"],
                    sl["pezzi_non_trovati_da_immagini"],
                    sl["pezzi_da_immagini"],
                    len(tu["sostituzioni"]),
                    ", ".join("«%s» → «%s»" % (s["formex"], s["tu"]) for s in tu["sostituzioni"]) or "nessuna",
                    len(tu["parole_da_rivedere"]),
                    ", ".join(
                        "«%s», simili nel TU: %s" % (p["formex"], ", ".join("«%s»" % w for w in p["simili_nel_tu"]))
                        for p in tu["parole_da_rivedere"]
                    )
                    or "nessuna",
                ),
            )
        if not spec["controllo_cas"]:
            return True
        ci = voce.get("controllo_indipendente")
        if ci is None or "righe_in_attesa" not in ci:
            raise DatoMancante(
                "pacchetto.json senza controllo_indipendente aggiornato per l'allegato %s: "
                "rigenerarlo con python -m parser.lettori.pdf_allegati --pacchetto" % num
            )
        da, a = voce["pagine"]
        decise = sorted(
            (c["pagina"], c["valore"])
            for c in cfg["controllo_indipendente"].get("correzioni") or []
            if da <= c["pagina"] <= a
        )
        if decise != sorted((c["pagina"], c["valore_pdf"]) for c in ci["correzioni"]):
            raise DatoMancante(
                "allegato %s: correzioni decise %s, nel pacchetto.json %s: rigenerarlo con "
                "python -m parser.lettori.pdf_allegati --pacchetto" % (num, decise, ci["correzioni"])
            )
        self.b.interno.setdefault("allegati_controllo", {})["all-%s" % num] = ci
        for c in ci["correzioni"]:
            self.b.dubbio(
                "all-%s" % num,
                "correzione decisa (pagina %s, riga %s, cella «%s»): «%s» del PDF → «%s»; %s"
                % (c["pagina"], c["riga"], c["cella"], c["valore_pdf"], c["corretto"], "; ".join(c["prova"])),
            )
        for r in ci["righe_in_attesa"]:
            self.b.dubbio(
                "all-%s" % num,
                "riga in attesa di revisione (pagina %s, tabella %s, riga %s, cella «%s»: "
                "«%s»): %s" % (r["pagina"], r["tabella"], r["riga"], r["cella"], r["valore"], r["motivo"]),
            )
        for m in ci["cas_mancanti"]:
            self.b.dubbio("all-%s" % num, "pagina %s: %s %s" % (m["pagina"], m["valore"], m["motivo"]))
        return True

    def _rubrica_nel_pdf(self, num, elementi):
        confr = lambda s: re.sub(r"\W+", "", (s or "").lower())
        rub = self.b.allegato.get("rubrica") if self.b.allegato is not None else None
        testo = [k for k, e in enumerate(elementi) if e["tipo"] == "testo"]
        via = []
        if rub:
            acc = ""
            for k in testo:
                if len(acc) >= len(confr(rub)):
                    break
                acc += confr(elementi[k]["testo"])
                via.append(k)
            if acc != confr(rub):
                via = []
        else:
            inizio = re.compile(carica()["allegati_grafici"]["paragrafi"]["inizio"])
            k = 0
            while (
                k < len(elementi)
                and elementi[k]["tipo"] == "testo"
                and not inizio.match(elementi[k]["testo"])
                and len(via) < 2
            ):
                via.append(k)
                k += 1
            seguito = k < len(elementi) and (elementi[k]["tipo"] != "testo" or inizio.match(elementi[k]["testo"]))
            if via and seguito and sum(len(elementi[x]["testo"]) for x in via) <= 200:
                rub = " ".join(elementi[x]["testo"] for x in via)
                self.b.allegato["rubrica"] = rub
                self.b.sorgente_consumata.append(rub)
                self.sorgente.append(rub)
                self.b.dubbio("all-%s" % num, "rubrica presa dal testo del PDF (l'AKN non la scrive): «%s»" % rub)
            else:
                via = []
        if not via:
            return elementi
        self.b.interno.setdefault("allegati_rubrica_nel_pdf", {})["all-%s" % num] = [elementi[x]["testo"] for x in via]
        return [e for k, e in enumerate(elementi) if k not in via]

    def _sostituisci_akn(self, num_allegato, pulite):
        num = norm_num("allegato", num_allegato)
        cfg = carica()["allegati_grafici"]
        spec = {str(k): v for k, v in cfg["atti"][self.atto["id"]]["allegati"].items()}[num]
        if not spec.get("sostituisce_akn"):
            raise ValueError(
                "allegato %s: l'AKN ha del testo e anche il PDF; dire in configurazione se il PDF lo "
                "sostituisce (allegati_grafici.atti.%s.allegati.%s.sostituisce_akn)" % (num, self.atto["id"], num)
            )
        testi = []
        for tipo, v in pulite:
            testi += [c for riga in v for c in riga if c] if tipo == "tabella" else [v]
        import json
        import unicodedata

        from parser.lettori.pdf_allegati import cartella

        voce = json.loads((cartella() / "pacchetto.json").read_text(encoding="utf-8"))[self.atto["id"]][num]

        def conf(s):
            s = unicodedata.normalize("NFKD", (s or "").lower())
            return re.sub(r"\W+", "", "".join(c for c in s if not unicodedata.combining(c)))

        nel_pdf = conf(
            " ".join(e.get("testo") or " ".join(c for r in e.get("celle") or [] for c in r) for e in voce["elementi"])
        )
        mancano, confronto = _mancano_nel_pdf(pulite, voce["elementi"], nel_pdf, conf)
        for k, c in enumerate(confronto, 1):
            if c != "riga per riga":
                self.b.dubbio(
                    "all-%s" % num,
                    "tabella %d dell'AKN confrontata cella per cella con tutto il PDF, non riga "
                    "per riga con la sua tabella (%s): una cella che il PDF ha solo altrove non si vede" % (k, c),
                )
        inizi = [conf(e["testo"]) for e in voce["elementi"] if e["tipo"] == "testo"]
        nel_testo = "".join(inizi)
        paragrafi_akn = [v for tipo, v in pulite if tipo != "tabella" and len(conf(v)) >= 20 and conf(v) in nel_testo]
        a_meta = [s for s in paragrafi_akn if not any(i.startswith(conf(s)[:40]) for i in inizi)]
        self.b.interno.setdefault("allegati_sostituiti", {})["all-%s" % num] = {
            "testo_akn": testi,
            "non_trovati_nel_pdf": mancano,
            "paragrafi_akn_a_meta": a_meta,
            "confronto_tabelle": confronto,
        }
        dich = spec.get("differenza_akn")
        if isinstance(dich, list):
            prob = verifica_differenza_akn(dich, mancano, testi, nel_pdf, conf)
            if any(prob.values()):
                raise ValueError(
                    "allegato %s: differenza_akn riga per riga non coincide: %s"
                    % (num, "; ".join("%d %s (%s)" % (len(v), k, v[:1]) for k, v in prob.items() if v))
                )
            self.b.interno["allegati_sostituiti"]["all-%s" % num]["differenze_dichiarate"] = dich
        if mancano and not dich:
            raise ValueError(
                "allegato %s: %d righe o celle dell'AKN non sono nel PDF (%s …): dire in configurazione "
                "perché (allegati_grafici.atti.%s.allegati.%s.differenza_akn)"
                % (num, len(mancano), mancano[0][:80], self.atto["id"], num)
            )
        for s in testi:
            self._scarta(
                "all-%s" % num, s, "sostituito_da_altra_fonte", "testo dell'AKN sostituito dal PDF della fonte"
            )
        self.b.dubbio(
            "all-%s" % num,
            "testo dell'AKN (%d righe o celle) sostituito dal PDF della fonte; %d non "
            "trovate nel PDF (in _interno.allegati_sostituiti)%s"
            % (
                len(testi),
                len(mancano),
                (
                    ""
                    if not mancano
                    else ": %d differenze dichiarate riga per riga" % len(dich)
                    if isinstance(dich, list)
                    else ": " + dich
                ),
            ),
        )
        for s in a_meta:
            self.b.dubbio(
                "all-%s" % num, "nel PDF il paragrafo dell'AKN «%s…» comincia a metà di un paragrafo" % s[:80]
            )

    def _rubriche_sostituite(self, nodi):
        rx = re.compile(carica()["normattiva"]["rubrica_nel_corpo"])
        segnaposto = re.compile(carica()["abrogazione"]["segnaposto_partizione"])
        for art in nodi:
            self._rubriche_sostituite(art.get("figli") or [])
            if art["tipo"] != "articolo" or not art.get("figli"):
                continue
            primo = art["figli"][0]
            t = (primo.get("testo") or "").strip()
            if (
                primo["tipo"] not in ("comma", "paragrafo")
                or primo.get("etichetta")
                or primo.get("figli")
                or not rx.match(t)
                or segnaposto.fullmatch(t.strip("(). "))
            ):
                continue
            chiave = "%s/art-%s" % (self.atto["id"], art["num"])
            impliciti = [c for c in art["figli"][1:] if c["tipo"] == "comma" and not c.get("etichetta")]
            espliciti = {c["num"] for c in art["figli"] if c["tipo"] == "comma" and c.get("etichetta")}
            if primo["tipo"] == "comma" and espliciti & {str(k) for k in range(1, len(impliciti) + 1)}:
                self.b.dubbio(
                    chiave,
                    "rubrica tra parentesi nel corpo («%s») non spostata: rinumerando i commi "
                    "senza etichetta ci sarebbero numeri doppi" % t[:50],
                )
                continue
            vecchia = art.get("rubrica")
            self.b.interno.setdefault("rubriche_sostituite", {})[chiave] = {"heading": vecchia, "rubrica": t}
            if vecchia:
                dal_contenitore = "spostato" in self.b.interno and any(
                    s["dove"] == chiave
                    and s["motivo"] == MOTIVO_RUBRICA_DAL_CONTENITORE
                    and struttura.chiave_o_testo(s["testo"]) == struttura.chiave_o_testo(vecchia)
                    for s in self.b.interno["spostato"]
                )
                self._scarta(
                    chiave,
                    vecchia,
                    "rubrica_sostituita",
                    DETTAGLIO_RUBRICA_DAL_CONTENITORE
                    if dal_contenitore
                    else "rubrica sostituita da quella tra parentesi nel corpo",
                )
                if "spostato" in self.b.interno:
                    self.b.interno["spostato"] = [
                        s
                        for s in self.b.interno["spostato"]
                        if not (
                            s["dove"] == chiave
                            and struttura.chiave_o_testo(s["testo"]) == struttura.chiave_o_testo(vecchia)
                        )
                    ]
            art["rubrica"] = t
            art["figli"].pop(0)
            if primo["tipo"] == "comma":
                for k, c in enumerate(impliciti, 1):
                    c["num"] = str(k)
            self.b.dubbio(
                chiave,
                "rubrica tra parentesi nel corpo («%s»): è la rubrica; quella dell'intestazione "
                "(«%s») in _interno" % (t[:50], (vecchia or "")[:50]),
            )

    @staticmethod
    def _continuazione(prec, el, intestazioni) -> int | None:
        if prec is None or el["pagina"] is None or prec[1] is None or el["pagina"] != prec[1] + 1 or not el["celle"]:
            return None
        a, b = prec[0]["celle"], el["celle"]
        if len(a[0]) != len(b[0]):
            return None
        for i in range(min(len(a), carica()["tabelle_unite"]["righe_prima_dell_intestazione"] + 1)):
            k = 0
            while k < min(len(a) - i, len(b) - 1) and a[i + k] == b[k]:
                k += 1
            if k and any(c.strip() for c in b[0]):
                return k
        if b[0] in intestazioni:
            return None
        return 0

    def _richiami_orfani(self, doc):
        rx = re.compile(carica()["normattiva"]["richiamo_orfano"])
        atto = _NOTE_ATTO.get()
        fonte = doc["_interno"]["testo_fonte"]
        for n, _, _ in _itera_nodi(doc):
            m = rx.search(n.get("testo") or "")
            if not m or m.group(1) in atto:
                continue
            n["testo"] = n["testo"][: m.start()].rstrip()
            if n["id"] in fonte and "testo" in fonte[n["id"]]:
                fonte[n["id"]]["testo"] = rx.sub("", fonte[n["id"]]["testo"]).rstrip()
            self._scarta(
                n["id"], m.group(0).strip(), "apparato_normattiva", "richiamo di nota senza la nota AGGIORNAMENTO"
            )
            self.b.dubbio(
                n["id"].split("/", 1)[1],
                "richiamo di nota «%s» senza la nota AGGIORNAMENTO nella fonte: tolto" % m.group(0).strip(),
            )

    def _togli_avvisi(self, doc):
        from parser.schema import itera

        avvisi = [re.compile(x) for x in carica()["abrogazione"].get("avvisi_contenuto_assente") or []]

        def pulito(s, dove):
            for rx in avvisi:
                for mm in rx.finditer(s or ""):
                    if mm.group(0).strip():
                        self.b.dubbio(dove, "contenuto non riprodotto nell'AKN: «%s»" % mm.group(0).strip())
                        self._scarta(
                            dove,
                            mm.group(0),
                            "segnaposto_formato_grafico",
                            "segnaposto di Normattiva: contenuto in formato grafico",
                        )
                s = rx.sub(" ", s or "")
            return re.sub(r"\s+", " ", s).strip()

        fonte = self.b.interno["testo_fonte"]
        non_riprodotto = self.b.interno.setdefault("contenuto_non_riprodotto", [])
        for n, _, _ in itera(doc):
            for campo in ("testo", "rubrica"):
                if n.get(campo) and any(rx.search(n[campo]) for rx in avvisi):
                    non_riprodotto.append(n["id"])
                    n[campo] = pulito(n[campo], n["id"]) or None
                    orig = fonte.get(n["id"]) or {}
                    if orig.get(campo):
                        for rx in avvisi:
                            orig[campo] = rx.sub(" ", orig[campo])
                        orig[campo] = re.sub(r"\s+", " ", orig[campo]).strip()
            if n.get("celle") and any(rx.search(c) for rx in avvisi for r in n["celle"] for c in r):
                non_riprodotto.append(n["id"])
                n["celle"] = [[pulito(c, n["id"]) for c in r] for r in n["celle"]]

    def _titolo(self, registro: str) -> str:
        akn = self.corrente.titolo()
        for rx in carica()["normattiva"].get("titolo_da_togliere") or []:
            akn = re.sub(rx, "", akn).strip()
        self.b.interno["titolo"] = {"registro": registro, "doc_title": self.corrente.titolo()}
        if akn:
            return akn
        self.b.dubbio("titolo", "docTitle assente nell'AKN: titolo dal registro")
        return registro

    @staticmethod
    def _nome_trattino(nome):
        return re.sub(r"(?i)^(\s*allegato)\s*-\s*(?=(?:[IVXLC]+|\d+[A-Za-z]?)(?:\s*$|\s*-|\s))", r"\1 ", nome or "")

    @staticmethod
    def _nome_con_numero(att) -> bool:
        d = att.find(NS + "doc")
        nome = (d.get("name") if d is not None else "") or ""
        if re.findall(
            r"allegato\s+([\w]+(?:[\s-]+(?:%s))?)" % "|".join(carica()["suffissi_latini"]),
            LettoreAKN._nome_trattino(nome),
            re.I,
        ):
            return True
        if d is not None:
            mn = re.match(r"(?i)\s*allegat\w*\s+([IVXLC]+|\d+[A-Za-z]?)\s*$", nome)
            mt = re.match(r"(?i)\s*allegato\s+([IVXLC]+|\d+[A-Za-z]?)\b", " ".join(" ".join(d.itertext()).split()))
            if mn and mt and mn.group(1).upper() == mt.group(1).upper():
                return True
        mm = re.match(carica()["normattiva"]["allegato_altro_nome"], nome)
        return bool(mm and mm.group(1))

    def _attachment_come_sommario(self, d, nome):
        corpo = d.find(NS + "mainBody") if d is not None else None
        voci = _voci_allegato(corpo, [], False) if corpo is not None else []
        righe_ = [v for k, v in voci if k == "riga"]
        _, app, note = stacca_apparato(righe_)
        if app:
            k_app = next(k for k, (tipo, v) in enumerate(voci) if tipo == "riga" and v == app[0])
            app = _apparato_con_tabelle(voci[k_app:])
            voci = voci[:k_app]
        n = 1 + sum(1 for x in self.b.radice if x["tipo"] == "sommario")
        punto = "somm-%d" % n
        nodo = self.b.apri_sommario(n, prov={"nome": nome})
        for tipo, v in voci:
            if tipo == "tabella":
                self.sorgente += [c for riga in v for c in riga if c]
                self.b.tabella(v, padre=nodo)
                continue
            r = self._pulita(v, note, punto)
            self.sorgente.append(r)
            r = re.sub(r"\s+", " ", r).strip()
            if r:
                self.b.paragrafo(r, padre=nodo)
        if app:
            self._apparato(punto, app)
        self.b.dubbio(
            punto, "attachment «%s»: indice degli allegati, non un allegato; partizione sommario (regola D4 d)" % nome
        )

    @staticmethod
    def _id_da_etichette(atts) -> dict:
        from collections import Counter

        rx = re.compile(carica()["normattiva"]["etichetta_propria"])
        altro = carica()["normattiva"]["allegato_altro_nome"]
        suff = "|".join(carica()["suffissi_latini"])
        rx_all = r"allegato\s+([\w]+(?:[\s-]+(?:%s))?)" % suff
        nomi = []
        for a in atts:
            d = a.find(NS + "doc")
            nomi.append((d.get("name") if d is not None else "") or "")
        numerati, cand = set(), {}
        for n in nomi:
            for g in re.findall(rx_all, n, re.I):
                try:
                    numerati.add(norm_num("allegato", g))
                except ValueError:
                    pass
            mm = re.match(altro, n)
            if mm and mm.group(1):
                try:
                    numerati.add(norm_num("allegato", mm.group(1)))
                except ValueError:
                    pass
        for k, n in enumerate(nomi):
            if re.findall(rx_all, n, re.I) or re.match(altro, n):
                continue
            m = rx.match(n)
            if not m:
                continue
            try:
                cand[k] = (
                    "appendice-%s" % m.group("n").lower()
                    if m.group("tipo").lower() == "appendice"
                    else norm_num("allegato", m.group("n"))
                )
            except ValueError:
                continue
        conta = Counter(cand.values())
        return {k: i for k, i in cand.items() if conta[i] == 1 and i not in numerati}

    def _allegati(self, root):
        rx = carica()["normattiva"]["allegato_senza_numero"]
        rx_altro = carica()["normattiva"]["allegato_altro_nome"]
        nomi = [
            ((a.find(NS + "doc").get("name") if a.find(NS + "doc") is not None else "") or "")
            for a in root.iter(NS + "attachment")
        ]
        if not any(re.match(rx, n) or (re.match(rx_altro, n) and re.match(rx_altro, n).group(1) is None) for n in nomi):
            return self._allegati_una_volta(root)
        import copy

        n_da_precisare = len(getattr(self, "_richiami_da_precisare", []))
        stato = copy.deepcopy(
            {
                "b": self.b,
                "sorgente": self.sorgente,
                "sorgente_scartata": self.sorgente_scartata,
                "richiami_profilo": getattr(self, "_richiami_profilo", None),
                "da_precisare": list(getattr(self, "_richiami_da_precisare", [])),
            }
        )
        try:
            return self._allegati_una_volta(root)
        except AllegatoSenzaNumeroAccantoANumerati:
            self.b, self.sorgente, self.sorgente_scartata = stato["b"], stato["sorgente"], stato["sorgente_scartata"]
            if stato["richiami_profilo"] is not None:
                self._richiami_profilo = stato["richiami_profilo"]
            if hasattr(self, "_richiami_da_precisare"):
                self._richiami_da_precisare[:] = stato["da_precisare"][:n_da_precisare]
            self.b.dubbio(
                "allegati",
                "attachment «Allegato» senza numero accanto ad altri allegati: riletti gli allegati "
                "con la regola di numerazione «senza-numero-N» (N1, correzione 5)",
            )
            return self._allegati_una_volta(root, forza_numerati=True)

    def _allegati_una_volta(self, root, forza_numerati=False):
        avvisi = [re.compile(p) for p in carica()["abrogazione"].get("avvisi_contenuto_assente") or []]
        parte_di = None
        primo_attachment = {}
        unico = False
        con_numerati = forza_numerati or any(self._nome_con_numero(a) for a in root.iter(NS + "attachment"))
        senza_numero_n = 0
        sez_ricerca = [None, 0, set(), 0, 0]
        etichette = self._id_da_etichette(list(root.iter(NS + "attachment")))
        for k_att, att in enumerate(root.iter(NS + "attachment")):
            d = att.find(NS + "doc")
            nome = (d.get("name") if d is not None else "") or ""
            if re.search(carica()["normattiva"]["attachment_indice"], nome):
                self._attachment_come_sommario(d, nome)
                continue
            m = re.findall(
                r"allegato\s+([\w]+(?:[\s-]+(?:%s))?)" % "|".join(carica()["suffissi_latini"]),
                self._nome_trattino(nome),
                re.I,
            )
            if m and self._nome_trattino(nome) != nome:
                self.b.dubbio(
                    nome,
                    "attachment «%s»: nome con il trattino, letto come «Allegato %s» (v2, correzione 7)" % (nome, m[0]),
                )
            if not m and d is not None:
                mn = re.match(r"(?i)\s*allegat\w*\s+([IVXLC]+|\d+[A-Za-z]?)\s*$", nome)
                mt = re.match(r"(?i)\s*allegato\s+([IVXLC]+|\d+[A-Za-z]?)\b", " ".join(" ".join(d.itertext()).split()))
                if mn and mt and mn.group(1).upper() == mt.group(1).upper() and nome.lower().split()[0] != "allegato":
                    m = [mn.group(1)]
                    self.b.dubbio(
                        nome,
                        "attachment «%s»: il nome ha un errore di battitura, letto come «Allegato %s» "
                        "dall'intestazione del testo" % (nome, mn.group(1)),
                    )
            senza_numero = not m and parte_di is not None
            questo_unico = False
            intestazione_altro = None
            if senza_numero:
                self.b.dubbio(
                    nome,
                    "attachment senza numero d'allegato dopo le parti dell'allegato %s: letto come "
                    "sua parte" % parte_di,
                )
                m = [parte_di]
            if not m and con_numerati and re.match(carica()["normattiva"]["allegato_senza_numero"], nome):
                senza_numero_n += 1
                m = ["senza-numero-%d" % senza_numero_n]
                questo_unico = True
                self.b.dubbio(
                    "all-%s" % m[0],
                    "attachment «%s» senza numero accanto ad allegati numerati: id «all-%s», "
                    "il %dº senza numero nell'ordine del testo (regola D4)" % (nome, m[0], senza_numero_n),
                )
            elif not m and not unico and re.match(carica()["normattiva"]["allegato_senza_numero"], nome):
                m = [carica()["normattiva"]["numero_allegato_unico"]]
                unico = questo_unico = True
                self.b.dubbio(
                    "all-%s" % m[0],
                    "attachment «%s» senza numero: è l'allegato dell'atto, con l'id «all-%s» "
                    "e l'etichetta della fonte" % (nome, m[0]),
                )
            mm = re.match(carica()["normattiva"]["allegato_altro_nome"], nome) if not m else None
            if mm:
                if mm.group(1) is None and con_numerati:
                    senza_numero_n += 1
                    m = ["senza-numero-%d" % senza_numero_n]
                    self.b.dubbio(
                        "all-%s" % m[0],
                        "attachment «%s» senza numero accanto ad allegati numerati: id «all-%s», "
                        "il %dº senza numero nell'ordine del testo (regola D4)" % (nome, m[0], senza_numero_n),
                    )
                else:
                    if mm.group(1) is None and unico:
                        raise ValueError("%s: due allegati senza numero (attachment «%s»)" % (self.atto["id"], nome))
                    m = [mm.group(1) or carica()["normattiva"]["numero_allegato_unico"]]
                    unico = unico or mm.group(1) is None
                    self.b.dubbio(
                        "all-%s" % norm_num("allegato", m[0]),
                        "attachment «%s»: letto come allegato, con l'id «all-%s»" % (nome, norm_num("allegato", m[0])),
                    )
                intestazione_altro = carica()["normattiva"]["intestazione_altro_nome"]
            if not m and con_numerati and k_att in etichette:
                m = [etichette[k_att]]
                questo_unico = False
                intestazione_altro = carica()["normattiva"]["intestazione_altro_nome"]
                self.b.dubbio(
                    "all-%s" % m[0],
                    "attachment «%s»: l'id viene dall'etichetta propria del nome, «all-%s» "
                    "(regola D4 e)" % (nome, m[0]),
                )
            if not m and con_numerati:
                senza_numero_n += 1
                m = ["senza-numero-%d" % senza_numero_n]
                questo_unico = False
                intestazione_altro = carica()["normattiva"]["intestazione_altro_nome"]
                self.b.dubbio(
                    "all-%s" % m[0],
                    "attachment «%s» senza numero accanto ad allegati numerati: id «all-%s», "
                    "il %dº senza numero nell'ordine del testo (regola D4)" % (nome, m[0], senza_numero_n),
                )
            if not m and self.atto.get("profilo_ricerca") == "attachment_articolo":
                mm = re.match(r"^(?P<sez>.*)-art\.\s*(?P<num>\S+(?:\s+\S+)?)\s*$", nome)
                if mm and d is not None:
                    etic_r = None
                    try:
                        num_r = norm_num("articolo", mm.group("num"))
                    except ValueError:
                        sez_ricerca[4] += 1
                        k_, lett_ = sez_ricerca[4], ""
                        while k_:
                            k_, r2_ = divmod(k_ - 1, 26)
                            lett_ = chr(97 + r2_) + lett_
                        num_r = "ext" + lett_
                        etic_r = "Art. " + mm.group("num")
                        self.b.dubbio(
                            nome,
                            "numero di articolo non riconosciuto dallo schema: id art-%s, etichetta «%s»"
                            % (num_r, etic_r),
                        )
                    if self.b.allegato is None or num_r in sez_ricerca[2]:
                        sez_ricerca[3] += 1
                        sez_ricerca[2] = set()
                        sez_ricerca[0] = None
                        self.b.apri_allegato(
                            str(sez_ricerca[3]), prov={"nome": "profilo ricerca: attachment per articolo"}
                        )
                    sez_ricerca[2].add(num_r)
                    art_n = self.b.apri_articolo(num_r, etichetta=etic_r, prov={"nome": nome})
                    righe_grezze = []
                    for ref_ in d.iter(NS + "ref"):
                        if ref_.text and "\n" in ref_.text:
                            ref_.text = re.sub(r"\s*\n\s*", " ", ref_.text)
                    for r_ in righe(d.find(NS + "mainBody")):
                        righe_grezze.append(r_)
                        n_sc = len(self.b.interno.get("scartato", []))
                        t_ = self._pulita(r_, set(), "all-%s/art-%s" % (sez_ricerca[3], num_r))
                        t_ = re.sub(r"\s+", " ", t_).strip()
                        if t_:
                            self.b.paragrafo(t_)
                            self.sorgente.append(t_)
                            self.__dict__.setdefault("_richiami_profilo", []).extend(
                                (v_, t_)
                                for v_ in self.b.interno.get("scartato", [])[n_sc:]
                                if v_["motivo"] == "apparato_normattiva"
                            )
                    self.b.chiudi_articolo()
                    from parser import vigenza as _vig

                    ss_ = _vig.segnaposto_solo_articolo_annesso(righe_grezze, nome, mm.group("num"))
                    if ss_ is not None and isinstance(art_n, dict) and art_n.get("tipo") == "articolo":
                        self.__dict__.setdefault("_annessi_ss", {})[id(art_n)] = ss_
                        self.__dict__.setdefault("_annessi_ss_nodi", {})[id(art_n)] = art_n
                    continue
            if not m and d is not None:
                forma = forma_ricerca(nome)
                if forma:
                    if k_att in etichette:
                        m = [etichette[k_att]]
                    else:
                        senza_numero_n += 1
                        m = ["senza-numero-%d" % senza_numero_n]
                    questo_unico = False
                    intestazione_altro = carica()["normattiva"]["intestazione_altro_nome"]
                    self.b.dubbio(
                        "all-%s" % m[0],
                        "attachment «%s»: forma «%s» (normattiva.allegato_forme_ricerca), letto "
                        "come allegato con l'id «all-%s»" % (nome, forma, m[0]),
                    )
            if not m:
                self.b.dubbio(
                    nome, "attachment che non si chiama «Allegato N»: non letto, il testo è in _interno.scartato"
                )
                self.b.scarta(
                    "attachment «%s»" % nome,
                    " ".join(" ".join(d.itertext()).split()) if d is not None else "",
                    "attachment_non_letto",
                    "attachment che non si chiama «Allegato N» (nome «%s»): non letto" % nome,
                )
                continue
            if not senza_numero:
                parte_di = m[0] if re.match(carica()["normattiva"]["parte_di_allegato"], nome) else None
            dentro = len(m) > 1 and not norm_num("allegato", m[-1]).startswith(norm_num("allegato", m[0]))
            if dentro:
                tipo_dentro = carica()["normattiva"]["allegato_dentro_allegato"]
                rif = "all-%s/%s-%s" % (norm_num("allegato", m[0]), tipo_dentro, norm_num(tipo_dentro, m[-1]))
            else:
                rif = "all-" + m[-1]
            corpo = d.find(NS + "mainBody")
            tabelle_car = []
            una_cella = self.atto["id"] not in carica()["tabelle_caratteri"]["una_cella"]["escluse"]
            voci = _voci_allegato(corpo, tabelle_car, una_cella) if corpo is not None else []
            righe_ = [v for k, v in voci if k == "riga"]
            _, app, note = stacca_apparato(righe_)
            if app:
                k_app = next(k for k, (tipo, v) in enumerate(voci) if tipo == "riga" and v == app[0])
                app = _apparato_con_tabelle(voci[k_app:])
                voci = voci[:k_app]
            dove_t = rif if dentro else "all-" + norm_num("allegato", m[-1])
            proprio = primo_attachment.setdefault(dove_t, nome) == nome
            punto_t = dove_t if proprio else "attachment «%s»" % nome
            punto_r = rif if proprio else "attachment «%s»" % nome
            tabelle_car = [x for x in tabelle_car if x["indice"] < len(voci)]
            for x in tabelle_car:
                if "celle" in x:
                    x["celle"] = [[self._pulita(c, note, punto_t) if c else c for c in riga] for riga in x["celle"]]
                    voci[x["indice"]] = ("tabella", x["celle"])
            self._tabelle_caratteri(dove_t, tabelle_car)
            pulite = []
            avviso = False
            for tipo, v in voci:
                if tipo == "tabella":
                    pulite.append((tipo, v))
                    self.sorgente += [c for riga in v for c in riga if c]
                    continue
                r = self._pulita(v, note, punto_r)
                self.sorgente.append(r)
                for rx in avvisi:
                    for mm in rx.finditer(r):
                        if mm.group(0).strip():
                            avviso = True
                            self.b.dubbio(rif, "contenuto non riprodotto nell'AKN: «%s»" % mm.group(0).strip())
                            self._scarta(
                                punto_r,
                                mm.group(0),
                                "segnaposto_formato_grafico",
                                "segnaposto di Normattiva: contenuto in formato grafico",
                            )
                    r = rx.sub(" ", r)
                r = re.sub(r"\s+", " ", r).strip()
                if r:
                    pulite.append(("riga", r))
            etichetta, rubrica, pulite = self._rubrica_allegato(
                pulite,
                intestazione_altro or (carica()["normattiva"]["allegato_senza_numero"] if questo_unico else None),
            )
            exp = d.find(".//%sFRBRExpression/%sFRBRdate" % (NS, NS))
            vig = {"stato": "vigente", "data_testo": exp.get("date") if exp is not None else None, "abrogato_da": None}
            if dentro:
                self._sottoallegato(m[0], m[-1], etichetta, rubrica, vig, nome)
            else:
                self.b.apri_allegato(m[-1], etichetta=etichetta, rubrica=rubrica, vigenza=vig, prov={"nome": nome})
            if avviso:
                self.b.interno.setdefault("contenuto_non_riprodotto", []).append(
                    "%s/%s" % (self.atto["id"], rif if dentro else "all-%s" % norm_num("allegato", m[-1]))
                )
            if app:
                self._apparato(punto_r, app)
            sostituito = False
            if not dentro and self._allegato_grafico(m[-1]):
                sostituito = True
                if pulite:
                    self._sostituisci_akn(m[-1], pulite)
                pulite = []
            for tipo, v in pulite:
                if tipo == "tabella":
                    self.b.tabella(v)
                else:
                    self.b.paragrafo(v)
            if (
                avviso
                and not sostituito
                and not dentro
                and self.b.allegato is not None
                and (m[-1].startswith("senza-numero-") or etichette.get(k_att) == m[-1])
            ):
                resto = sum(len(v) for t, v in pulite if t == "riga") + len(etichetta or "") + len(rubrica or "")
                if (
                    not any(t == "tabella" for t, _ in pulite)
                    and resto <= carica()["normattiva"]["contenuto_grafico_massimo"]
                ):
                    self.b.allegato["contenuto_grafico"] = True
                    self.b.dubbio(
                        "all-%s" % norm_num("allegato", m[-1]),
                        "allegato a contenuto grafico: la fonte ha solo il "
                        "titolo e il segnaposto del formato grafico (contenuto_grafico = true)",
                    )
        self.b.chiudi_fuori_articoli()
        if unico and len(self.b.allegati) > 1:
            raise AllegatoSenzaNumeroAccantoANumerati(
                "%s: un attachment «Allegato» senza numero accanto ad allegati numerati: %s"
                % (self.atto["id"], [a["num"] for a in self.b.allegati])
            )

    def _tabelle_caratteri(self, dove, tabelle):
        for t in tabelle:
            if t["forma"] == "non ricostruita":
                self.b.dubbio(
                    dove, "tabella disegnata a caratteri non ricostruita (%s): resta come righe di testo" % t["motivo"]
                )
                continue
            for b in t["bordi"]:
                self.b.scarta(dove, b, "bordo_tabella", "bordo di una tabella disegnata a caratteri")
            if t["forma"] == "riquadro":
                self.b.dubbio(dove, "riquadro disegnato a caratteri con una sola cella: resta una riga di testo")
                continue
            sl = t["seconda_lettura"] = tabelle_caratteri.seconda_lettura(
                self.atto["id"], dove, t["celle"], t["forma"], t["intestazione"]
            )
            forma = "%s, %d righe per %d colonne" % (t["forma"], len(t["celle"]), max(len(x) for x in t["celle"]))
            if sl["pdf"] is None:
                self.b.dubbio(
                    dove,
                    "tabella disegnata a caratteri ricostruita (%s): senza seconda lettura (%s)"
                    % (forma, sl["motivo"]),
                )
            else:
                self.b.dubbio(
                    dove,
                    "tabella disegnata a caratteri ricostruita (%s); seconda lettura sul PDF %s, pp. "
                    "%d-%d: %s ritrovate %d, troppo corte per un confronto %d, non ritrovate %d (in "
                    "_interno.tabelle_caratteri)%s"
                    % (
                        forma,
                        sl["pdf"],
                        sl["pagine"][0],
                        sl["pagine"][1],
                        sl["unita"],
                        sl["ritrovate"],
                        sl["corte"],
                        len(sl["non_ritrovate"]),
                        "; %s" % sl["nota"] if sl["nota"] else "",
                    ),
                )
        if tabelle:
            self.b.interno.setdefault("tabelle_caratteri", {}).setdefault(dove, []).extend(
                {k: v for k, v in t.items() if k not in ("indice", "celle")} for t in tabelle
            )

    def _sottoallegato(self, num_padre, num, etichetta, rubrica, vig, nome):
        padre = next(
            (a for a in self.b.allegati if norm_num("allegato", a["num"]) == norm_num("allegato", num_padre)), None
        )
        if padre is None:
            raise ValueError("%s: allegato %s dentro l'allegato %s, che non c'è" % (nome, num, num_padre))
        tipo = carica()["normattiva"]["allegato_dentro_allegato"]
        if not self.b._libero(padre, tipo, norm_num(tipo, num)):
            self.b._come_paragrafo(tipo, num, etichetta, rubrica, None, {"nome": nome}, padre=padre)
            return
        self.b.chiudi_articolo()
        self.b.pila = []
        n = self.b._nodo(tipo, num, etichetta, rubrica, prov={"nome": nome})
        padre["figli"].append(n)
        self.b.allegato = n
        self.b.dubbio(
            nome,
            "allegato %s dentro l'allegato %s: contenitore «%s» dell'allegato (lo schema non ammette "
            "un allegato dentro un allegato)" % (num, num_padre, tipo),
        )

    def _rubrica_allegato(self, voci, intestazione=None):
        cfg = carica()["normattiva"]
        if (
            not voci
            or voci[0][0] != "riga"
            or not re.match(intestazione or cfg["intestazione_allegato"], voci[0][1], re.I)
        ):
            return None, None, voci
        etichetta, resto = voci[0][1], voci[1:]
        segnaposto = re.compile(carica()["abrogazione"]["segnaposto_partizione"])

        def titolo(k):
            tipo, v = resto[k]
            dopo = resto[k + 1] if k + 1 < len(resto) else None
            return (
                tipo == "riga"
                and struttura.classifica(v)[0] == "testo"
                and len(v) <= cfg["rubrica_allegato_max"]
                and not struttura.articolo(v)
                and not v.rstrip().endswith(":")
                and not re.match(cfg["sezione_allegato"], v)
                and not segnaposto.fullmatch(v.strip("(). "))
                and "((" not in v
                and re.match(r"[\w(«\"“]", v)
                and v.count("(") <= v.count(")")
                and (not v.startswith("(") or v.rstrip(" .").endswith(")"))
                and not (dopo and dopo[0] == "riga" and dopo[1][:1].islower())
            )

        rub = []
        if resto and resto[0][0] == "riga" and re.fullmatch(r"\(.*\)\.?", resto[0][1].strip()) and titolo(0):
            rub.append(resto[0][1])
        if len(resto) > len(rub) and titolo(len(rub)):
            rub.append(resto[len(rub)][1])
            continua = {p.lower() for p in cfg["parole_che_continuano"]}

            def maiuscolo(s):
                return bool(re.search(r"[A-ZÀ-Ý]", s)) and not re.search(r"[a-zà-ÿ]", s)

            while (
                len(resto) > len(rub)
                and resto[len(rub)][0] == "riga"
                and (
                    rub[-1].split()[-1].lower().strip(",'’") in continua
                    or (
                        maiuscolo(resto[len(rub)][1])
                        and (
                            resto[len(rub)][1].split()[0].lower().strip(",'’") in continua
                            or (maiuscolo(rub[-1]) and not resto[len(rub)][1].rstrip().endswith("."))
                        )
                    )
                )
                and not re.match(cfg["sezione_allegato"], resto[len(rub)][1])
                and not rub[-1].rstrip().endswith(".")
                and struttura.classifica(resto[len(rub)][1])[0] == "testo"
                and len(" ".join(rub + [resto[len(rub)][1]])) <= cfg["rubrica_allegato_max"]
            ):
                rub.append(resto[len(rub)][1])
        if not rub:
            return etichetta, None, resto
        return etichetta, " ".join(rub), resto[len(rub) :]


def forma_ricerca(nome: str) -> str | None:
    forme = carica()["normattiva"]["allegato_forme_ricerca"]
    tutte = "|".join("(?:%s)" % v for v in forme.values())
    rx = re.compile(
        r"(?i)^(?P<prima>%s)(?:\s*-\s*(?:%s|allegat[oi]|tabella|annesso))?"
        r"(?:\s+(?:n\.\s*)?(?:[A-Z]|\d+[A-Za-z]?|[IVXLC]+))?\s*\.?$" % (tutte, tutte)
    )
    n = " ".join((nome or "").split())
    mm = rx.match(n)
    if not mm:
        return None
    return next(k for k, v in forme.items() if re.fullmatch("(?i)(?:%s)" % v, mm.group("prima")))


def _apparato_con_tabelle(voci_app: list) -> list[str]:
    out = []
    for tipo, v in voci_app:
        if tipo == "tabella":
            out += [c for riga in v for c in riga if c]
        else:
            out.append(v)
    return out


def _voci_allegato(corpo, tabelle: list | None = None, una_cella: bool = False) -> list[tuple[str, object]]:
    grezze = []
    _voci_grezze(corpo, grezze, una_cella)
    out, righe_ = [], []

    def scarica():
        for v in tabelle_caratteri.voci(righe_):
            if v[0] == "tabella":
                if tabelle is not None:
                    tabelle.append(dict(v[2], indice=len(out), celle=v[1]))
                out.append(("tabella", v[1]))
            elif v[0] == "non_tabella":
                if tabelle is not None:
                    tabelle.append(
                        {"forma": "non ricostruita", "motivo": v[1], "righe": v[2], "indice": len(out) - len(v[2])}
                    )
            elif v[0] == "riquadro":
                if tabelle is not None:
                    tabelle.append(dict(v[1], indice=len(out) - 1))
            else:
                out.append(v)
        righe_.clear()

    for tipo, v in grezze:
        if tipo == "riga":
            righe_.append(v)
        else:
            scarica()
            out.append((tipo, v))
    scarica()
    return out


def _cella_che_continua(prima: list, riga: list) -> bool:
    piene = [j for j, c in enumerate(riga) if c]
    return (
        len(riga) == len(prima)
        and bool(piene)
        and not riga[0]
        and len(piene) * 2 <= len(riga)
        and all(re.match(r"[a-zà-ÿ]", riga[j]) and prima[j] and not re.search(r"[.;:]\s*$", prima[j]) for j in piene)
    )


def _righe_pdf(gruppo: list) -> list:
    prime = [list(r) for r in gruppo[0]["celle"]]
    k = 0
    if len(gruppo) > 1:
        dopo = [list(r) for r in gruppo[1]["celle"]]
        while k < min(len(prime), len(dopo)) and prime[k] == dopo[k]:
            k += 1
    out, testa = [], prime[:k]
    for k, e in enumerate(gruppo):
        rr = [list(r) for r in e["celle"]]
        if k:
            while rr and rr[0] in testa:
                rr.pop(0)
            if rr and out and _cella_che_continua(out[-1], rr[0]):
                out[-1] = [(a + " " + b).strip() if b else a for a, b in zip(out[-1], rr.pop(0))]
        out += rr
    return out


def _mancano_nel_pdf(pulite: list, elementi: list, nel_pdf: str, conf) -> tuple[list, list]:
    gruppi, ultimo = [], None
    for k, e in enumerate(elementi):
        if e["tipo"] == "tabella":
            if ultimo == k - 1:
                gruppi[-1].append(e)
            else:
                gruppi.append([e])
            ultimo = k
    tab_akn = [v for tipo, v in pulite if tipo == "tabella"]
    abbina = 0 < len(gruppi) == len(tab_akn)
    mancano, confronto, i = [], [], 0
    for tipo, v in pulite:
        if tipo != "tabella":
            if conf(v) and conf(v) not in nel_pdf:
                mancano.append(v)
            continue
        pr = [[conf(c) for c in r] for r in _righe_pdf(gruppi[i])] if abbina else []
        i += 1
        motivo = (
            "%d tabelle nell'AKN, %d nel PDF" % (len(tab_akn), len(gruppi))
            if not abbina
            else "tabella del PDF vuota"
            if not pr
            else "colonne diverse fra AKN e PDF"
            if any(len(r) != len(pr[0]) for r in pr + [list(x) for x in v])
            else None
        )
        confronto.append(motivo or "riga per riga")
        if motivo:
            mancano += [c for r in v for c in r if c and conf(c) and conf(c) not in nel_pdf]
            continue
        for r in v:
            cc = [conf(c) for c in r]
            if not any(cc):
                continue
            meglio = max(pr, key=lambda p: sum(1 for j, c in enumerate(cc) if c and c in p[j]))
            mancano += [r[j] for j, c in enumerate(cc) if c and c not in meglio[j]]
    return mancano, confronto


def verifica_differenza_akn(dich: list, mancano: list, testi: list, nel_pdf: str, conf) -> dict:
    from collections import Counter

    dichiarate, mancanti = Counter(d["akn"] for d in dich), Counter(mancano)
    uguali = Counter((d["akn"], d["pdf"]) for d in dich)

    def lettere(s):
        return Counter(conf(s.replace("×", "x")))

    pos, fuori_ordine = 0, []
    for d in sorted(dich, key=lambda d: testi.index(d["akn"]) if d["akn"] in testi else -1):
        q = nel_pdf.find(conf(d["pdf"]), pos)
        if q < 0:
            q = nel_pdf.find(conf(d["pdf"]))
            if q < pos:
                fuori_ordine.append(d["akn"])
        pos = max(pos, q)
    return {
        "righe non dichiarate": list((mancanti - dichiarate).elements()),
        "dichiarate ma non mancanti": list((dichiarate - mancanti).elements()),
        "stringhe del PDF assenti": [d["pdf"] for d in dich if conf(d["pdf"]) not in nel_pdf],
        "stringhe del PDF presenti meno volte delle dichiarazioni uguali": [
            p for (a, p), k in uguali.items() if 0 < nel_pdf.count(conf(p)) < k
        ],
        "righe dell'AKN con lettere o cifre che la stringa del PDF non ha": [
            d["akn"] for d in dich if not ("nota" in d and d["nota"].strip()) and lettere(d["akn"]) - lettere(d["pdf"])
        ],
        "stringhe del PDF fuori dall'ordine dell'AKN": fuori_ordine,
    }


def _voci_grezze(corpo, out: list, una_cella: bool = False):

    def tabella(tab):
        celle = _celle(tab)
        if una_cella and len(celle) == 1 and len(celle[0]) == 1:
            for r in righe(tab, salta=("authorialNote",), grezze=True):
                out.append(("riga", r))
        else:
            out.append(("tabella", celle))

    def rec(el):
        loc = _loc(el.tag)
        if loc == "authorialNote":
            return
        if loc == "table":
            tabella(el)
            return
        if loc == "p":
            for r in righe(el, salta=("authorialNote", "table"), grezze=True):
                out.append(("riga", r))
            for tab in el.iter(NS + "table"):
                tabella(tab)
            return
        for f in el:
            rec(f)

    rec(corpo)


def _itera_nodi(doc):
    from parser.schema import itera

    return itera(doc)


def _inizio_credibile(paragrafo) -> bool:
    t = "".join(paragrafo.find(NS + "num").itertext()).strip()
    try:
        base = norm_num("comma", t).partition("-")[0]
    except ValueError:
        return False
    return base.isdigit() and int(base) in (0, 1)


def _togli(righe_: list[str], scartate: list[str]) -> str:
    from collections import Counter

    if not scartate:
        return "\n".join(righe_)
    resto = Counter(c for r in righe_ for c in r if not c.isspace()) - Counter(
        c for s in scartate for c in s if not c.isspace()
    )
    return "".join(resto.elements())


def _celle(tab) -> list[list[str]]:
    out = []
    for tr in tab.iter(NS + "tr"):
        riga = []
        for c in tr:
            if _loc(c.tag) in ("td", "th"):
                testo = pulisci(re.sub(r"\s+", " ", "".join(c.itertext())).strip(), set(), cella=True)
                span = int(c.get("colspan", "1") or 1)
                riga += [testo] + [""] * (span - 1)
        out.append(riga)
    return out


def _ord_art(n):
    b, _, s = n.partition("-")
    return (int(b) if b.isdigit() else 10**6, s)


def leggi(atto: dict, caso: dict | None = None) -> dict:
    return LettoreAKN(atto, vigenza=(caso or {}).get("vigenza")).leggi()
