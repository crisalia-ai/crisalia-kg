"""Reader of Formex 4 XML of EU acts."""

from __future__ import annotations

import hashlib
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from parser.lettori.pdf_allegati import apice

APICI_OK = set("0123456789-+=()–−")


def _spazi(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


class Formex:
    def __init__(self, zip_path: Path, tabelle_da_immagine: dict | None = None):
        self.zip = zipfile.ZipFile(zip_path)
        self._tab_img = tabelle_da_immagine or {}
        principale = [n for n in self.zip.namelist() if n.endswith(".xml") and not n.endswith(".doc.xml")]
        if len(principale) != 1:
            raise ValueError("%s: atteso un solo XML principale, trovati %s" % (zip_path, principale))
        self.root = ET.fromstring(self.zip.read(principale[0]))
        self._tabelle_in_blocco = None

    def testo(self, el, formula=False) -> str:
        out = [el.text or ""]
        for f in el:
            out.append(self._figlio(f, formula))
            out.append(f.tail or "")
        return "".join(out)

    def _figlio(self, f, formula):
        t = f.tag
        if t == "HT":
            dentro = self.testo(f, formula)
            tipo = f.get("TYPE")
            if tipo == "SUP":
                dentro = dentro.strip().replace(" ", "") if set(dentro.replace(" ", "")) <= APICI_OK else dentro
                if dentro and set(dentro) <= APICI_OK:
                    return apice(dentro)
                return "(%s)" % dentro if dentro.isalpha() else "^{%s}" % dentro
            if tipo == "UC":
                return dentro.upper()
            if tipo in ("SUB", "ITALIC", "BOLD"):
                return dentro
            raise ValueError('Formex: <HT TYPE="%s"> non previsto' % tipo)
        if t == "FORMULA":
            return self.formula(f)
        if t in ("FT", "DATE", "P", "TXT", "IND", "FMT.VALUE", "NP", "NO.P"):
            if t == "P":
                return " " + self.testo(f, formula) + " "
            return self.testo(f, formula) + (" " if t == "NO.P" else "")
        if t == "EXPONENT":
            dentro = self.testo(f, formula)
            return apice(dentro.replace("–", "-")) if set(dentro) <= APICI_OK else "^{%s}" % dentro
        if t == "QUOT.START":
            return chr(int(f.get("CODE"), 16))
        if t == "QUOT.END":
            return chr(int(f.get("CODE"), 16))
        if t == "IE":
            return ""
        if t == "TBL":
            if self._tabelle_in_blocco is not None:
                self._tabelle_in_blocco.append(f)
                return " "
            return " ".join(_spazi(self.testo(c)) for c in f.iter("CELL"))
        if t == "NOTE":
            raise ValueError("nota a piè di pagina dentro un allegato: non prevista")
        if t in ("EXPR", "OP.CMP", "OP.MATH", "INTEGRAL", "SUM", "FRACTION"):
            return self._matematica(f)
        raise ValueError("Formex: elemento <%s> non previsto nel testo" % t)

    def formula(self, f) -> str:
        return _spazi(self.testo(f, formula=True))

    def _matematica(self, f) -> str:
        t = f.tag
        if t == "OP.CMP":
            return {"EQ": " = ", "LE": " ≤ ", "GE": " ≥ ", "LT": " < ", "GT": " > "}[f.get("TYPE")]
        if t == "OP.MATH":
            return {"MULT": " · ", "PLUS": " + ", "MINUS": " − ", "DIV": " / "}[f.get("TYPE")]
        if t == "EXPR":
            dentro = self.testo(f, True)
            tipo = f.get("TYPE")
            return {"BRACKET": "(%s)", "SQBRACKET": " [%s]", None: "%s"}[tipo] % dentro.strip()
        if t in ("INTEGRAL", "SUM"):
            sotto, sopra = f.find("UNDER"), f.find("OVER")
            segno = "∫" if t == "INTEGRAL" else "Σ"
            return " %s da %s a %s " % (segno, _spazi(self.testo(sotto, True)), _spazi(self.testo(sopra, True)))
        if t == "FRACTION":
            a, b = (_spazi(self.testo(f.find(x), True)) for x in ("DIVIDEND", "DIVISOR"))
            par = lambda s: "(%s)" % s if " " in s else s
            return "%s/%s" % (par(a), par(b))
        raise ValueError(t)

    def allegati(self) -> list:
        return list(self.root.iter("CONS.ANNEX")) or list(self.root.iter("ANNEX"))

    def elementi(self, n_allegato: int, titoli: dict, cartella_figure: Path, prefisso: str) -> list[dict]:
        ann = self.allegati()[n_allegato - 1]
        self._n_allegato = n_allegato
        self._formule = {id(f): k for k, f in enumerate(ann.iter("FORMULA"), 1)}
        out = []
        tit = ann.find("TITLE")
        ti = _spazi(self.testo(tit.find("TI")))
        sti = _spazi(self.testo(tit.find("STI"))) if tit.find("STI") is not None else ""
        if ti not in titoli:
            raise ValueError("Formex: titolo «%s» senza la forma da usare nell'atto (configs: formex.titoli)" % ti)
        out.append({"tipo": "testo", "testo": " - ".join(x for x in (titoli[ti], sti) if x), "titolo_formex": ti})
        self._blocchi(ann.find("CONTENTS"), out, cartella_figure, prefisso, None)
        for k, e in enumerate(out, 1):
            e.update(pagina=None, ordine=k)
        return out

    def _paragrafo(self, el, out):
        self._tabelle_in_blocco = []
        try:
            testo = _spazi(self.testo(el))
            tabelle = self._tabelle_in_blocco
        finally:
            self._tabelle_in_blocco = None
        if testo:
            out.append(dict({"tipo": "testo", "testo": testo}, **self._posizioni_formule(el)))
        for tb in tabelle:
            self._tabella_blocco(tb, out)

    def _posizioni_formule(self, el) -> dict:
        in_tab = {id(f) for tb in el.iter("TBL") for f in tb.iter("FORMULA")}
        ff = [self._formule[id(f)] for f in el.iter("FORMULA") if id(f) not in in_tab]
        return {"formex_allegato": self._n_allegato, "formex_formule": ff} if ff else {}

    def _tabella_blocco(self, f, out):
        tit = f.find("TITLE")
        if tit is not None:
            for x in tit:
                if x.tag in ("TI", "STI"):
                    out.append({"tipo": "testo", "testo": _spazi(self.testo(x))})
        out.append({"tipo": "tabella", "celle": self.tabella(f), "concorde": True, "formex_tbl": f.get("NO.SEQ")})
        for note in f.findall("GR.NOTES"):
            for p in note.iter("DLIST.ITEM"):
                out.append(
                    {
                        "tipo": "testo",
                        "testo": _spazi(self.testo(p.find("TERM")) + " " + self.testo(p.find("DEFINITION"))),
                        "nota_di_tabella": True,
                    }
                )

    def _blocchi(self, el, out, cartella_figure, prefisso, titolo_corrente):
        for f in el:
            t = f.tag
            if t in ("P", "NP"):
                self._paragrafo(f, out)
            elif t == "FORMULA":
                out.append(dict({"tipo": "testo", "testo": self.formula(f)}, **self._posizioni_formule(f)))
            elif t == "GR.SEQ":
                tit = f.find("TITLE")
                titolo = None
                if tit is not None:
                    titolo = " - ".join(_spazi(self.testo(x)) for x in tit if x.tag in ("TI", "STI"))
                    if not (len(f) == 2 and f[1].tag == "INCL.ELEMENT" and f[1].get("FILEREF") not in self._tab_img):
                        for x in tit:
                            if x.tag in ("TI", "STI"):
                                out.append({"tipo": "testo", "testo": _spazi(self.testo(x))})
                self._blocchi([x for x in f if x.tag != "TITLE"], out, cartella_figure, prefisso, titolo)
            elif t == "TBL":
                self._tabella_blocco(f, out)
            elif t == "DLIST":
                for it in f.findall("DLIST.ITEM"):
                    out.append(
                        {
                            "tipo": "testo",
                            "testo": _spazi(self.testo(it.find("TERM")) + " " + self.testo(it.find("DEFINITION"))),
                        }
                    )
            elif t == "LIST":
                for it in f.findall("ITEM"):
                    self._paragrafo(it, out)
            elif t == "INCL.ELEMENT" and f.get("FILEREF") in self._tab_img:
                self._tabella_da_immagine(f, out)
            elif t == "INCL.ELEMENT":
                out.append(self.figura(f, cartella_figure, prefisso, titolo_corrente))
            else:
                raise ValueError("Formex: blocco <%s> non previsto in un allegato" % t)

    def tabella(self, tbl) -> list[list[str]]:
        n_col = int(tbl.get("COLS"))
        righe, occupate = [], {}
        for i, row in enumerate(tbl.find("CORPUS").findall("ROW")):
            riga = [""] * n_col
            for j in range(n_col):
                if (i, j) in occupate:
                    riga[j] = ""
            for cell in row.findall("CELL"):
                j = int(cell.get("COL")) - 1
                riga[j] = _spazi(self.testo(cell))
                for di in range(int(cell.get("ROWSPAN", "1"))):
                    for dj in range(int(cell.get("COLSPAN", "1"))):
                        if di or dj:
                            occupate[(i + di, j + dj)] = True
            righe.append(riga)
        return righe

    def _tabella_da_immagine(self, inc, out):
        fileref = inc.get("FILEREF")
        r = self._tab_img[fileref]
        dati = self.zip.read(fileref)
        if hashlib.sha256(dati).hexdigest() != r["sha256_immagine"]:
            raise ValueError("Formex: l'immagine %s non è quella della ricostruzione (sha256)" % fileref)
        ps = [_spazi(self.testo(p)) for p in inc.find("IMG.CNT").iter("P")]
        usati = sorted([i for v in r["celle"] for i in v["paragrafi"]] + [n["paragrafo"] for n in r["note"]])
        if usati != list(range(len(ps))) or len(ps) != r["paragrafi_formex"]:
            raise ValueError(
                "Formex: %s, i %d paragrafi della trascrizione non stanno ciascuno in una cella o fra le "
                "note una volta sola" % (fileref, len(ps))
            )
        testo = {v["cella"]: _spazi(" ".join(ps[i] for i in v["paragrafi"])) for v in r["celle"]}
        celle = [["" if k is None else testo[k] for k in riga] for riga in r["griglia"]]
        unite = [
            {"riga": v["riga"], "colonna": v["colonna"], "righe": v["righe"], "colonne": v["colonne"]}
            for v in r["celle"]
            if v["righe"] > 1 or v["colonne"] > 1
        ]
        senza = [j for j, k in enumerate(r["griglia"][0]) if k is None]
        out.append(
            {
                "tipo": "tabella",
                "celle": celle,
                "concorde": True,
                "immagine_formex": fileref,
                "esiti_immagine": r["esiti"],
                "celle_unite": unite,
                "colonne_senza_intestazione": senza,
                "discordi_immagine": [
                    {
                        "riga": v["riga"],
                        "colonna": v["colonna"],
                        "formex": testo[v["cella"]],
                        "tesseract": v["A"],
                        "rapidocr": v["B"],
                    }
                    for v in r["celle"]
                    if v["esito"] == "discorde"
                ],
            }
        )
        for n in r["note"]:
            out.append({"tipo": "testo", "testo": ps[n["paragrafo"]]})

    def figura(self, inc, cartella_figure: Path, prefisso: str, didascalia) -> dict:
        from PIL import Image

        dati = self.zip.read(inc.get("FILEREF"))
        im = Image.open(io.BytesIO(dati))
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        png = buf.getvalue()
        nome = "%s_%s.png" % (prefisso, Path(inc.get("FILEREF")).stem)
        cartella_figure.mkdir(parents=True, exist_ok=True)
        (cartella_figure / nome).write_bytes(png)
        testo_immagine = [_spazi(self.testo(p)) for p in inc.iter("P")]
        return {
            "tipo": "figura",
            "file": nome,
            "sha256": hashlib.sha256(png).hexdigest(),
            "sha256_originale": hashlib.sha256(dati).hexdigest(),
            "originale": inc.get("FILEREF"),
            "dimensioni": list(im.size),
            "gruppo": None,
            "verso": [],
            "didascalia": didascalia,
            "testo_immagine": testo_immagine,
        }
