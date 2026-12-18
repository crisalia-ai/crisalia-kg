"""Temporal model as pure functions on one history: intervals, amendment windows, derived repeal state."""

import os
import re
from datetime import date, timedelta

import yaml

_RADICE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_CHIAVI = {
    "zero_vera": ("modo", "stato"),
    "date_prima_dell_abrogante": ("soglia_giorni", "regola"),
    "novelle_tipo_posizione": ("modo",),
    "novelle_finestra": ("giorni",),
    "data_fonte_non_plausibile": (
        "scarto_anni",
        "regola_evento",
        "regola_intervallo",
        "flag_intervallo",
        "data_minima",
        "valore",
        "limite_inferiore",
    ),
    "abrogante_regio": ("coppie", "regola"),
    "conferma_abrogazione": ("flag", "flag_ricompare", "flag_per_figli", "flag_atto", "max_caratteri"),
    "stato_ricavato": ("regola", "stato", "regola_dopo_correzione", "data_dopo_correzione"),
    "abrogante_omonimo": ("modo", "regola"),
    "abrogante_omonimo_dubbio": ("valore", "motivo", "motivo_tutti"),
    "novelle_senza_cambiamento": ("modo", "flag"),
}
MODI_ZERO = ("stato", "togli", "invariato")
LIMITI_INFERIORI = ("data_atto_catalogo", "nessuno")
MODI_OMONIMO = ("href_evento", "fonte")
VALORI_DUBBIO = ("non_corretti", "tutti")
MODI_NOVELLE = ("flag", "nessuno")


def percorso():
    return os.environ.get("KG_TEMPO_CONFIG") or os.path.join(_RADICE, "configs", "time_config.yaml")


def carica(path=None):
    with open(path or percorso(), encoding="utf-8") as f:
        c = yaml.safe_load(f)
    for sez, chiavi in _CHIAVI.items():
        for k in chiavi:
            if sez not in c or k not in c[sez]:
                raise KeyError("time_config.yaml: manca %s.%s" % (sez, k))
    if c["zero_vera"]["modo"] not in MODI_ZERO:
        raise ValueError("zero_vera.modo deve essere uno di %s" % (MODI_ZERO,))
    if c["novelle_tipo_posizione"]["modo"] != "dichiarato":
        raise ValueError(
            "novelle_tipo_posizione.modo: la fonte non da' ne' il tipo ne' la posizione, solo «dichiarato» e' ammesso"
        )
    if c["data_fonte_non_plausibile"]["valore"] != "anno_atto":
        raise ValueError("data_fonte_non_plausibile.valore: solo anno_atto (nessuna data inventata)")
    if c["data_fonte_non_plausibile"]["limite_inferiore"] not in LIMITI_INFERIORI:
        raise ValueError("data_fonte_non_plausibile.limite_inferiore deve essere uno di %s" % (LIMITI_INFERIORI,))
    if c["abrogante_omonimo"]["modo"] not in MODI_OMONIMO:
        raise ValueError("abrogante_omonimo.modo deve essere uno di %s" % (MODI_OMONIMO,))
    if c["abrogante_omonimo_dubbio"]["valore"] not in VALORI_DUBBIO:
        raise ValueError("abrogante_omonimo_dubbio.valore deve essere uno di %s" % (VALORI_DUBBIO,))
    if c["novelle_senza_cambiamento"]["modo"] not in MODI_NOVELLE:
        raise ValueError("novelle_senza_cambiamento.modo deve essere uno di %s" % (MODI_NOVELLE,))
    return c


def _d(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def giorni_fra(a, b):
    x, y = _d(a), _d(b)
    return (y - x).days if x and y else None


def giorno_dopo(s):
    x = _d(s)
    return (x + timedelta(days=1)).isoformat() if x else None


def anno_atto(atto):
    m = re.match(r"^[a-z0-9]+-(\d{4})-", atto or "")
    return int(m.group(1)) if m else None


RX_ANNESSO = re.compile(r"/(?:all|annesso)-")


def e_annesso(pid):
    return bool(RX_ANNESSO.search(pid or ""))


def _luogo(pid):
    return "annesso" if e_annesso(pid) else "corpo"


RX_CONFERMA = re.compile(r"CONFERMATO\s+L.ABROGAZIONE", re.I)
RX_SEGNAPOSTO = re.compile(r"^\s*\(\(.*\)\)\s*$", re.S)
RX_ABROGAZIONE = re.compile(r"ABROGAT|SOPPRESS", re.I)


def testo_intervallo(iv):
    t = iv.get("testo") or [None, None, None]
    corpo = " ".join(str(x) for x in (t[1], " | ".join(" | ".join(r) for r in (t[2] or []))) if x)
    return ((t[0] or "") + " " + corpo).strip()


def classe_testo(t, massimo=400):
    t = (t or "").strip()
    if len(t) > massimo:
        return "testo"
    if RX_CONFERMA.search(t):
        return "conferma_abrogazione"
    if RX_SEGNAPOSTO.match(t):
        return "segnaposto_abrogazione" if RX_ABROGAZIONE.search(t) else "segnaposto_altro"
    return "vuoto" if not t else "testo"


def _flag(iv, f):
    if f not in iv["flag"]:
        iv["flag"] = list(iv["flag"]) + [f]


def _stato_alla_data(P, d):
    ultimo = None
    for iv in P["intervalli"]:
        if iv["dal"] and iv["dal"] <= d and (iv["al"] is None or iv["al"] >= d):
            return iv["stato"]
        if iv["al"] is not None and iv["al"] < d:
            ultimo = iv
    return "abrogato" if ultimo is not None and ultimo["stato"] == "abrogato" else None


def data_effettiva(v, r, con_part):
    if not con_part or (v or {}).get("stato") != "abrogato":
        return None
    return (v or {}).get("data_abrogazione") or (r or {}).get("data_abrogazione_ricavata") or None


def correggi_partizioni(s, data_eff, cfg, n):
    parti = s["partizioni"]
    figli = {}
    for pid, P in parti.items():
        figli.setdefault(P.get("padre"), []).append(pid)
    zc, cc = cfg["zero_vera"], cfg["conferma_abrogazione"]
    dnp = cfg["data_fonte_non_plausibile"]
    for pid in reversed(list(parti)):
        P = parti[pid]
        ivs = P["intervalli"]
        lu = _luogo(pid)
        a_ = pid.split("/")[0]
        orig = [x["stato"] for x in ivs]
        for i, iv in enumerate(ivs):
            fl = iv["flag"]
            if (
                "solo_in_versione_sostituita_stesso_giorno" in fl
                and iv["stato"] == "vigente"
                and zc["modo"] != "invariato"
            ):
                if zc["modo"] == "togli" and len(ivs) > 1:
                    iv["_togli"] = True
                else:
                    iv["stato"] = zc["stato"]
                n["Z1_%s_%s" % (zc["stato"], lu)] += 1
            elif iv["al"] is not None and iv["al"] == iv["dal"] and iv["stato"] in ("vigente", "abrogato"):
                n["Z2_un_giorno_vero_%s" % lu] += 1
            if iv["stato"] != "vigente":
                continue
            prec_abr = i > 0 and ivs[i - 1]["stato"] == "abrogato"
            prec_abr_v2 = i > 0 and orig[i - 1] == "abrogato"
            cl = classe_testo(testo_intervallo(iv), cc["max_caratteri"])
            if cl in ("conferma_abrogazione", "segnaposto_abrogazione"):
                iv["stato"] = "abrogato"
                _flag(iv, cc["flag"])
                n["T2_conferma_%s_%s" % ("dopo_abrogato" if prec_abr else "senza_abrogato_prima", lu)] += 1
                n["T2_conferma_%s_%s" % ("dopo_abrogato_fonte" if prec_abr_v2 else "altra_posizione", lu)] += 1
            elif prec_abr:
                if cl == "testo":
                    _flag(iv, cc["flag_ricompare"])
                    n["T2_ricompare_dopo_abrogazione_%s" % lu] += 1
                elif cl == "vuoto":
                    fg = figli.get(pid) or []
                    if fg and iv["dal"] and all(_stato_alla_data(parti[c], iv["dal"]) == "abrogato" for c in fg):
                        iv["stato"] = "abrogato"
                        _flag(iv, cc["flag_per_figli"])
                        n["T2_vuoto_abrogato_per_figli_%s" % lu] += 1
                    else:
                        n["T2_vuoto_vigente_dopo_abrogato_%s" % lu] += 1
                else:
                    n["T2_segnaposto_altro_dopo_abrogato_%s" % lu] += 1
            if (
                iv["stato"] == "vigente"
                and data_eff
                and iv["dal"]
                and iv["dal"] >= data_eff
                and "futuro" not in iv["flag"]
            ):
                iv["stato"] = "abrogato"
                _flag(iv, "abrogato_con_l_atto_D3")
                n["T1_vigente_dopo_abrogazione_atto_%s" % lu] += 1
        if any(iv.get("_togli") for iv in ivs):
            P["intervalli"] = ivs = [iv for iv in ivs if not iv.get("_togli")]
            n["Z1_tolti_%s" % lu] += 1
        for i, iv in enumerate(ivs):
            iv.setdefault("motivo_fine", "")
            iv.setdefault("dal_ricavato", "")
            iv.setdefault("regola_dal_ricavato", "")
            iv.setdefault("anno_atto", "")
            iv.setdefault("regola_anno_atto", "")
            if iv["al"] is not None:
                nxt = ivs[i + 1] if i + 1 < len(ivs) else None
                if nxt is not None and nxt["dal"] == giorno_dopo(iv["al"]):
                    pass
                else:
                    if iv["stato"] == "non_letto" or (nxt is not None and nxt["stato"] == "non_letto"):
                        m = "seguito_da_non_letto"
                    elif "sparita" in (iv.get("flag_fine") or []):
                        m = "fine_sparita"
                    else:
                        m = "fine_non_dichiarata"
                    iv["motivo_fine"] = m
                    n["C5b_chiuso_senza_successore_contiguo_%s_%s" % (m, lu)] += 1
            if iv["dal"] and iv["dal"] < dnp["data_minima"]:
                an = anno_atto(a_)
                y = int(iv["dal"][:4])
                if an is not None and y + dnp["scarto_anni"] == an:
                    iv["anno_atto"] = an
                    iv["regola_anno_atto"] = dnp["regola_intervallo"]
                    _flag(iv, dnp["flag_intervallo"])
                    n["D5b_anno_atto_%s" % lu] += 1
                else:
                    n["D5b_dal_non_ricavabile_%s" % lu] += 1
    return n


def effetto_prima_dell_abrogante(r, data_di, cfg):
    c = cfg["date_prima_dell_abrogante"]
    if (
        not r
        or r.get("regola_data_ricavata") != "non_ricavabile_data_prima_dell_abrogante"
        or not r.get("data_abrogazione_ricavata_fonte")
        or c["soglia_giorni"] <= 0
    ):
        return r
    ab = r.get("abrogato_da_ricavato") or ""
    rif = data_di.get(ab)
    if not rif:
        p = ab.split("-")
        if len(p) < 2 or not p[1].isdigit():
            return r
        rif = "%s-01-01" % p[1]
    g = giorni_fra(r["data_abrogazione_ricavata_fonte"], rif)
    if g is None or g > c["soglia_giorni"]:
        return r
    r = dict(r)
    r["data_abrogazione_ricavata"] = r["data_abrogazione_ricavata_fonte"]
    r["regola_data_ricavata"] = c["regola"]
    r["ricavato_data"] = True
    return r


def abrogante_corretto(ab, causanti, cfg):
    if not ab or ab in causanti:
        return None
    m = re.match(r"^([a-z]+)-(\d{4}-[^~]+)$", ab)
    if not m:
        return None
    r_tipo = cfg["abrogante_regio"]["coppie"].get(m.group(1))
    cand = "%s-%s" % (r_tipo, m.group(2)) if r_tipo else None
    return cand if cand in causanti else None


def anno_atto_evento(e, atto, cfg):
    c = cfg["data_fonte_non_plausibile"]
    df = e.get("data_fonte")
    if e.get("data") or not df or "data_fonte_non_plausibile" not in (e.get("flag") or []):
        return None
    an = anno_atto(atto)
    if an is None or not df[:4].isdigit() or int(df[:4]) + c["scarto_anni"] != an:
        return None
    return an


def non_prima_del(data_atto, cfg):
    if cfg["data_fonte_non_plausibile"]["limite_inferiore"] != "data_atto_catalogo":
        return ""
    d = (data_atto or "").strip()
    if len(d) == 8 and d.isdigit():
        d = "%s-%s-%s" % (d[:4], d[4:6], d[6:8])
    return d if _d(d) else ""


_RX_ID = re.compile(r"^([a-z0-9]+)-(\d{4}-[^~]+)(?:~.*)?$")


def indice_per_numero(letti):
    ix = {}
    for x in letti:
        m = _RX_ID.match(x)
        if m:
            ix.setdefault(m.group(2), set()).add(x)
    return ix


def omonimo_letto(ab, per_numero):
    m = _RX_ID.match(ab or "")
    if not m:
        return False
    return any(x != ab and _RX_ID.match(x).group(1) != m.group(1) for x in per_numero.get(m.group(2), ()))


def abrogante_effettivo(ab, causanti, letti, per_numero, cfg):
    c = abrogante_corretto(ab, causanti, cfg)
    if c:
        return c, cfg["abrogante_regio"]["regola"], "regio"
    if not ab or ab in letti or ab in causanti or not omonimo_letto(ab, per_numero):
        return None, "", "non_applicabile"
    if cfg["abrogante_omonimo"]["modo"] == "fonte":
        return None, "", "spento"
    m = _RX_ID.match(ab)
    cand = [
        x
        for x in causanti
        if _RX_ID.match(x or "") and _RX_ID.match(x).group(2) == m.group(2) and _RX_ID.match(x).group(1) != m.group(1)
    ]
    if len(cand) == 1:
        return cand[0], cfg["abrogante_omonimo"]["regola"], "href"
    return None, "", "senza_href"


def abrogante_dubbio(omonimo, corretto, cfg):
    c = cfg["abrogante_omonimo_dubbio"]
    if not omonimo:
        return False, ""
    if c["valore"] == "tutti":
        return True, c["motivo_tutti"] if corretto else c["motivo"]
    return (False, "") if corretto else (True, c["motivo"])


def cambi_per_data(s):
    parti = s["partizioni"]
    out = {}
    for pid, P in parti.items():
        for iv in P["intervalli"]:
            d = iv["dal"]
            if not d:
                continue
            ins = out.setdefault(d, set())
            x = pid
            while x in parti and x not in ins:
                ins.add(x)
                x = parti[x].get("padre")
            if x and x not in parti:
                ins.add(x)
    return out


def novella_cambia(partizione, dal, cambi, s):
    if partizione not in s["partizioni"] and partizione != s["atto"]:
        return None
    return partizione in cambi.get(dal, ())


def flag_novella(ricavata, cambia, cfg):
    c = cfg["novelle_senza_cambiamento"]
    return [c["flag"]] if (c["modo"] == "flag" and ricavata and cambia is False) else []


def finestra_novella(metodo, dal, cfg):
    pre = "evento_precedente_"
    if not metodo or not metodo.startswith(pre):
        return False, ""
    g = giorni_fra(metodo[len(pre) :], dal)
    if g is None:
        return True, "data_non_valida"
    lim = cfg["novelle_finestra"]["giorni"]
    return True, ("entro_%d_giorni" % lim) if g <= lim else ("oltre_%d_giorni" % lim)


def stato_ricavato_atto(s, v, con_part, cfg, dopo_correzione=False):
    if not con_part or (v or {}).get("stato") == "abrogato":
        return None
    n_art, abr = 0, []
    for P in s["partizioni"].values():
        if P.get("tipo") != "articolo" or not P["intervalli"]:
            continue
        n_art += 1
        u = P["intervalli"][-1]
        if u["al"] is None:
            if u["stato"] != "abrogato":
                return None
            abr.append(u["dal"] or "")
        elif u["stato"] == "abrogato":
            abr.append(u["dal"] or "")
    if not n_art or not abr:
        return None
    c = cfg["stato_ricavato"]
    return c["stato"], max(abr) or "", (c["regola_dopo_correzione"] if dopo_correzione else c["regola"])


def data_stato_e_conferma(st, cfg):
    if not st:
        return "", ""
    c = cfg["stato_ricavato"]
    if st[2] == c["regola_dopo_correzione"]:
        if c["data_dopo_correzione"] == "data_conferma_abrogazione":
            return "", st[1]
        if c["data_dopo_correzione"] != "data_stato_ricavato":
            raise ValueError("stato_ricavato.data_dopo_correzione: data_conferma_abrogazione o data_stato_ricavato")
    return st[1], ""
