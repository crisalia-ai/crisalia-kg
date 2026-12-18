"""Source-independent checks on the produced JSON: article sequence, numbering, empty partitions, text."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from parser import schema
from parser.config import carica


@dataclass
class Esito:
    nome: str
    ok: bool
    problemi: list = field(default_factory=list)
    dettagli: dict = field(default_factory=dict)


def _scomponi(tipo: str, num: str) -> tuple[str, int, tuple]:
    n = schema.norm_num(tipo, num)
    suffissi = carica()["suffissi_latini"]
    base, *resto = n.split("-")
    suff = 0
    if resto and not resto[0].isdigit():
        suff = suffissi.index(resto.pop(0)) + 1
    if not all(x.isdigit() for x in resto):
        raise ValueError("%s %r: numero non leggibile" % (tipo, num))
    return base, suff, tuple(int(x) for x in resto)


def _ordinale(tipo_elenco: str, base: str) -> int | None:
    if tipo_elenco == "lettera":
        alfabeto = carica()["alfabeto_giuridico"]
        if len(base) == 1 and base in alfabeto:
            return alfabeto.index(base) + 1
        if len(base) == 2 and base[0] == base[1] and base[0] in alfabeto:
            return len(alfabeto) + alfabeto.index(base[0]) + 1
        return None
    return int(base) if base.isdigit() else None


def sequenza(tipo_elenco: str, nums: list, completa: bool = True, dove: str = "") -> list[str]:
    problemi = []
    prec = None
    visti = set()
    for i, num in enumerate(nums):
        try:
            base, suff, dec = _scomponi(tipo_elenco, num)
        except ValueError as e:
            problemi.append("%s: %s" % (dove, e))
            prec = None
            continue
        o = _ordinale(tipo_elenco, base)
        if o is None:
            problemi.append("%s: %s %r fuori dalla numerazione ammessa" % (dove, tipo_elenco, num))
            prec = None
            continue
        chiave = (o, suff, dec)
        if chiave in visti:
            problemi.append("%s: %s %r duplicato" % (dove, tipo_elenco, num))
        visti.add(chiave)
        if prec is None:
            if completa and i == 0 and chiave != (1, 0, ()):
                problemi.append("%s: la sequenza di %s inizia da %r" % (dove, tipo_elenco, num))
        else:
            po, ps, pd = prec
            if dec:
                seguenti = {pd + (1,)} | ({pd[:-1] + (pd[-1] + 1,)} if pd else set())
                if pd:
                    seguenti |= {pd[:k] + (pd[k] + 1,) for k in range(len(pd) - 1)}
                if not (o == po and suff == ps and (dec in seguenti if completa else dec > pd)):
                    problemi.append("%s: %s %r non segue il comma precedente" % (dove, tipo_elenco, num))
            elif suff:
                if not (o == po and suff == ps + 1):
                    problemi.append("%s: %s %r non segue il suffisso precedente" % (dove, tipo_elenco, num))
            elif completa and o != po + 1:
                problemi.append(
                    "%s: dopo %s %s viene %r (salto o inversione)"
                    % (dove, tipo_elenco, _etichetta(tipo_elenco, po), num)
                )
            elif not completa and o <= po:
                problemi.append("%s: %s %r fuori ordine" % (dove, tipo_elenco, num))
        prec = chiave
    return problemi


def _etichetta(tipo_elenco: str, o: int) -> str:
    if tipo_elenco == "lettera":
        alfabeto = carica()["alfabeto_giuridico"]
        return alfabeto[o - 1] if o <= len(alfabeto) else alfabeto[o - len(alfabeto) - 1] * 2
    return str(o)


def articoli_del_corpo(doc: dict) -> list[str]:
    out = []
    for nodo, percorso, _ in schema.itera(doc):
        if nodo["tipo"] == "articolo" and not any(t == "allegato" for t, _ in percorso):
            out.append(nodo["num"])
    return out


def controlla_articoli(doc: dict) -> Esito:
    completa = doc["perimetro"]["tipo"] == "completo"
    nums = articoli_del_corpo(doc)
    problemi = sequenza("articolo", nums, completa=completa, dove=doc["id"])
    return Esito(
        "articoli in sequenza", not problemi, problemi, {"articoli": len(nums), "perimetro": doc["perimetro"]["tipo"]}
    )


def controlla_elenchi(doc: dict) -> Esito:
    problemi, contati = [], Counter()
    pa = (doc.get("_interno") or {}).get("punti_allegati")
    a_punti = set(pa["allegati"]) if pa is not None else set()
    for nodo, percorso, _ in schema.itera(doc):
        if any(t == "allegato" and str(n) in a_punti for t, n in percorso + [(nodo["tipo"], nodo.get("num"))]):
            continue
        for tipo in ("comma", "lettera", "numero"):
            nums = [f["num"] for f in nodo["figli"] if f["tipo"] == tipo]
            if nums:
                contati[tipo] += len(nums)
                problemi += sequenza(tipo, nums, completa=True, dove=nodo["id"])
    return Esito("commi, lettere e numeri consecutivi", not problemi, problemi, dict(contati))


def controlla_id(doc: dict) -> Esito:
    problemi = [e for e in schema.valida(doc) if e.startswith(("id", "schema"))]
    return Esito("identificatori unici e ricostruibili", not problemi, problemi)


def confronta_sommario(sommario: list, corpo: list) -> Esito:
    norm = lambda xs: {schema.norm_num("articolo", x) for x in xs}
    s, c = norm(sommario), norm(corpo)
    solo_s, solo_c = sorted(s - c, key=_chiave_ord), sorted(c - s, key=_chiave_ord)
    problemi = ["nel sommario ma non nel corpo: %s" % ", ".join(solo_s)] if solo_s else []
    problemi += ["nel corpo ma non nel sommario: %s" % ", ".join(solo_c)] if solo_c else []
    return Esito(
        "sommario contro corpo",
        not problemi,
        problemi,
        {"solo_sommario": solo_s, "solo_corpo": solo_c, "comuni": len(s & c)},
    )


def _chiave_ord(n: str):
    b, _, s = n.partition("-")
    return (int(b) if b.isdigit() else 10**9, b, s)


def _testi_partizione(nodo: dict, fonte: dict) -> list[str]:
    orig = fonte.get(nodo["id"]) or {}
    out = [nodo.get("etichetta") or ""]
    out.append(orig.get("rubrica", nodo.get("rubrica")) or "")
    out.append(orig.get("testo", nodo.get("testo")) or "")
    out += [c for riga in nodo.get("celle") or [] for c in riga]
    out.append(nodo.get("didascalia") or "")
    return out


def completezza(testo_sorgente: str, doc: dict) -> Esito:
    fonte = (doc.get("_interno") or {}).get("testo_fonte") or {}
    lato_doc = Counter()
    for nodo, _, _ in schema.itera(doc):
        for t in _testi_partizione(nodo, fonte):
            lato_doc.update(ch for ch in t if not ch.isspace())
    lato_src = Counter(ch for ch in testo_sorgente if not ch.isspace())
    mancanti, eccesso = lato_src - lato_doc, lato_doc - lato_src
    problemi = []
    if mancanti:
        problemi.append("caratteri della sorgente assenti dalle partizioni: %d" % sum(mancanti.values()))
    if eccesso:
        problemi.append("caratteri nelle partizioni assenti dalla sorgente: %d" % sum(eccesso.values()))
    return Esito(
        "completezza",
        not problemi,
        problemi,
        {
            "sorgente": sum(lato_src.values()),
            "partizioni": sum(lato_doc.values()),
            "mancanti": dict(mancanti.most_common(20)),
            "eccesso": dict(eccesso.most_common(20)),
        },
    )


def esegui(doc: dict, testo_sorgente: str | None = None, sommario: list | None = None) -> list[Esito]:
    esiti = [controlla_id(doc), controlla_articoli(doc), controlla_elenchi(doc)]
    if sommario is not None:
        esiti.append(confronta_sommario(sommario, articoli_del_corpo(doc)))
    if testo_sorgente is not None:
        esiti.append(completezza(testo_sorgente, doc))
    return esiti
