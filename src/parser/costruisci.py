"""One command from the register of acts to the published package (read, check, render), without manual steps."""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path

if __package__ in (None, ""):
    sys.path[0] = str(Path(__file__).resolve().parents[1])

from parser import controlli
from parser.config import carica, percorso
from parser.gate_voce import scansiona
from parser.lettori import leggi_atto
from parser.rendi import in_markdown
from parser.schema import pacchetto, valida
from parser.struttura import per_completezza


def cartelle_protette() -> set:
    return {x for x in os.environ.get("PROTECTED_OUTPUT_DIRS", "deliverable").split(":") if x}


def _vietata(out: Path) -> bool:
    parti = set(out.resolve().parts)
    return bool(cartelle_protette() & parti) or ("processed" in parti and "poc" in parti)


def cartella_allegati() -> Path:
    from parser.lettori.pdf_allegati import cartella

    return cartella()


def fonti_completezza(akn_cache=None, pdf_gu=None) -> dict:
    ag = carica()["allegati_grafici"]["atti"]
    formex = [s["formex"]["zip"] for a in ag.values() for s in a["allegati"].values() if s["tipo"] == "formex"]
    if len(formex) > 1:
        raise ValueError(
            "completezza grezza: il controllo conosce un solo allegato dal Formex, la configurazione "
            "ne ha %d" % len(formex)
        )
    return {
        "source_raw": str(percorso("source_raw")),
        "akn_cache": akn_cache or [str(percorso("akn_cache"))],
        "allegati_da_pdf": {
            a: {
                "pdf": v["pdf"],
                "allegati": {str(n): {"pagine": s["pagine"], "tipo": s["tipo"]} for n, s in v["allegati"].items()},
            }
            for a, v in ag.items()
        },
        "formex_xxxvii": formex[0] if formex else None,
        "pdf_gu": (pdf_gu or []) + [str(percorso("gazzetta_pdf")), str(percorso("fonti_aggiunte"))],
        "fonti_aggiunte": str(percorso("fonti_aggiunte")),
        "allegati_grafici": str(cartella_allegati()),
        "motivi_scarto": list(carica()["completezza_grezza"]["motivi_scarto"]),
    }


COMPLETEZZA_GREZZA = "completezza contro la fonte grezza"


def completezza_grezza(doc: dict, fonti: dict) -> controlli.Esito:
    from parser import completezza_grezza as cg
    from parser.schema import pacchetto

    i = doc["_interno"]
    scelti = [k for k in ("articoli_scelti", "articoli_scelti_dal_word") if k in i and i[k]]
    if doc["perimetro"]["tipo"] == "estratto" and not scelti:
        return controlli.Esito(
            COMPLETEZZA_GREZZA,
            False,
            ["non eseguito: perimetro estratto senza l'elenco degli articoli scelti in _interno"],
            {},
        )
    try:
        c = cg.cancello(pacchetto(doc), i, fonti)
        es = c["completezza"]
    except (FileNotFoundError, ValueError, KeyError) as e:
        import traceback

        return controlli.Esito(
            COMPLETEZZA_GREZZA,
            False,
            ["non eseguito: %s: %s" % (type(e).__name__, e)],
            {"traccia": traceback.format_exc()[-2000:]},
        )
    n = carica()["completezza_grezza"]["perdite_nel_rapporto"]
    conti = {k: es[k] for k in ("corpo", "uscita", "apparato", "scartato", "spostato", "persi")}
    riassunto = (
        "%d caratteri persi in %d tratti%s; corpo %d = uscita %d + apparato %d + scartato %d + spostato %d "
        "+ persi %d; grezzo: %s%s"
        % (
            es["persi"],
            len(es["perdite"]),
            " (i primi %d sotto)" % n if len(es["perdite"]) > n else "",
            conti["corpo"],
            conti["uscita"],
            conti["apparato"],
            conti["scartato"],
            conti["spostato"],
            conti["persi"],
            Path(es["grezzo"]).name,
            " + %d caratteri da %d altri file (%d confronti)"
            % (es["corpo_altre_fonti"], es["altre_fonti_file"], es["altre_fonti_confronti"])
            if es["altre_fonti_file"]
            else "",
        )
    )
    altri = [b for b in c["bloccanti"] if b["tipo"] != "persi"]
    if altri:
        riassunto += "; bloccanti: %s" % "; ".join(json.dumps(b, ensure_ascii=False)[:200] for b in altri)
    return controlli.Esito(
        COMPLETEZZA_GREZZA,
        c["ok"],
        [
            "%s: «%s» (%d caratteri)"
            % (
                p["posizione"]
                if p["posizione"].lower().startswith(p["zona"].lower())
                else "%s, %s" % (p["zona"], p["posizione"]),
                p["estratto"],
                p["lunghezza"],
            )
            for p in es["perdite"][:n]
        ]
        + ["bloccante: %s" % json.dumps(b, ensure_ascii=False)[:300] for b in altri],
        dict(
            conti,
            riassunto=riassunto,
            grezzo=Path(es["grezzo"]).name,
            perdite=len(es["perdite"]),
            perdite_per_zona=es["perdite_per_zona"],
            corpo_principale=es["corpo_principale"],
            corpo_altre_fonti=es["corpo_altre_fonti"],
            altre_fonti_file=es["altre_fonti_file"],
            scartato_per_motivo=es["scartato_per_motivo"],
            voci_senza_riscontro=len(es["voci_senza_riscontro"]),
            voci_senza_riscontro_per_tipo=es["voci_senza_riscontro_per_tipo"],
            uscita_in_piu=es["uscita_in_piu"],
            forma=dict(c["forma_conteggi"]),
            avvisi=c["avvisi"],
            **({"ocr": es["ocr"]} if "ocr" in es else {}),
        ),
    )


PUNTI_IN_SEQUENZA = "punti degli allegati in sequenza (avviso)"


def esegui_controlli(doc: dict, fonti: dict | None = None) -> list:
    esiti = controlli.esegui(doc)
    pa = (doc.get("_interno") or {}).get("punti_allegati")
    if pa is not None:
        esiti.append(
            controlli.Esito(
                PUNTI_IN_SEQUENZA,
                not pa["salti"],
                [
                    "allegato %s: dopo %s viene %s (%s)"
                    % (s["allegato"], s["dopo"], s["viene"], s["unita"] or s["etichetta"])
                    for s in pa["salti"]
                ],
                {"salti": len(pa["salti"])},
            )
        )
    ts = (doc.get("_interno") or {}).get("testo_sorgente")
    if ts is not None:
        esiti.append(controlli.completezza(ts, per_completezza(doc)))
    from parser.schema import valida

    if fonti is not None:
        esiti.append(
            completezza_grezza(doc, fonti)
            if not valida(doc)
            else controlli.Esito(COMPLETEZZA_GREZZA, False, ["non eseguito: schema non valido"], {})
        )
    return esiti


def partizioni_senza_contenuto(doc: dict):
    from parser.rendi import _Resa, vuota

    resa = _Resa(doc)
    out = []
    st = [(n, False) for n in list(doc["partizioni"]) + list(doc["allegati"])]
    while st:
        n, sotto = st.pop()
        ab = sotto or resa.abrogata(n)
        st += [(f, ab) for f in n["figli"]]
        foglia_vuota = (
            n["tipo"] in ("comma", "lettera", "numero", "punto", "paragrafo") and not n["figli"] and not n.get("testo")
        )
        if (vuota(n) or foglia_vuota) and not ab:
            suff = n["id"].split("/", 1)[1]
            modifiche = (n.get("vigenza") or {}).get("modifiche") or []
            out.append(
                {
                    "id": n["id"],
                    "tipo": n["tipo"],
                    "etichetta": n.get("etichetta"),
                    "rubrica": n.get("rubrica"),
                    "stato": (n.get("vigenza") or {}).get("stato"),
                    "motivi": [
                        d["cosa"]
                        for d in doc["_interno"]["dubbi"]
                        if d["dove"].lower() in (suff.lower(), n["id"].lower())
                    ]
                    + [
                        "%s (%s)" % (m["tipo"], "data %s" % m["data"] if m["data"] else "data non trovata")
                        for m in modifiche
                    ],
                }
            )
    doc["_interno"]["partizioni_senza_contenuto"] = sorted(out, key=lambda x: x["id"])


def allegati_dal_pdf_usati(doc: dict):
    import json

    from parser.lettori.pdf_allegati import cartella

    ac = carica()["allegati_grafici"]["atti"].get(doc["id"])
    if ac is None:
        return
    pac = json.loads((cartella() / "pacchetto.json").read_text(encoding="utf-8"))[doc["id"]]
    previsti = {str(k) for k, v in pac.items() if v["entra"]}
    usati = set(doc["_interno"].get("allegati_dal_pdf", []))
    if previsti - usati:
        raise ValueError(
            "%s: allegati dal PDF configurati e pronti ma non inseriti: %s" % (doc["id"], sorted(previsti - usati))
        )


def figure(doc: dict, out: Path, usati: set | None = None):
    import hashlib
    import os
    import shutil

    usati = set() if usati is None else usati
    cart = carica()["allegati_grafici"]["figure"]
    prov = doc["_interno"]["provenienza"]
    st = list(doc["partizioni"]) + list(doc["allegati"])
    while st:
        n = st.pop()
        st += n["figli"]
        if n["tipo"] != "figura":
            continue
        pr = prov[n["id"]]
        rel = "%s/%s.png" % (cart, n["id"].replace("/", "_"))
        if rel in usati:
            raise ValueError("figura %s: il file %s è già di un'altra figura" % (n["id"], rel))
        usati.add(rel)
        (out / cart).mkdir(parents=True, exist_ok=True)
        tmp = out / (rel + ".tmp")
        shutil.copyfile(pr["immagine"], tmp)
        if hashlib.sha256(tmp.read_bytes()).hexdigest() != pr["sha256"]:
            tmp.unlink()
            raise ValueError("figura %s: sha256 del file copiato diverso da quello letto" % n["id"])
        os.replace(tmp, out / rel)
        n["file"] = rel


def costruisci(out: Path, ids=None) -> int:
    if _vietata(out):
        print("RIFIUTATO: cartella di uscita non ammessa: %s" % out, file=sys.stderr)
        return 2
    interno = out.parent / (out.name + "_interno")
    out.mkdir(parents=True, exist_ok=True)
    interno.mkdir(parents=True, exist_ok=True)
    esiti, peggiore, figure_usate = {}, 0, set()
    fonti_grezze = fonti_completezza()
    for atto in carica()["atti"]:
        if ids and atto["id"] not in ids:
            continue
        r = {"sorgente": atto["sorgente"]}
        try:
            doc = leggi_atto({"id": atto["id"]})
            errori = valida(doc)
            r["schema"] = errori[:20]
            r["controlli"] = [
                {
                    "nome": e.nome,
                    "ok": e.ok,
                    "problemi": e.problemi[: max(20, carica()["completezza_grezza"]["perdite_nel_rapporto"])],
                    "dettagli": e.dettagli,
                }
                for e in esegui_controlli(doc, fonti_grezze)
            ]
            fallito = [c for c in r["controlli"] if c["nome"] == COMPLETEZZA_GREZZA and not c["ok"]]
            if fallito:
                d = fallito[0]["dettagli"]
                r["bloccato"] = d["riassunto"] if "riassunto" in d else fallito[0]["problemi"][0]
                peggiore = 1
            r["dubbi"] = len(doc["_interno"].get("dubbi", []))
            if doc["_interno"].get("fermi_dichiarati"):
                r["fermo_dichiarato"] = [
                    "%s %s: %s" % (x["regola"], x["dove"], x["motivo"]) for x in doc["_interno"]["fermi_dichiarati"]
                ][:20]
                peggiore = 1
            partizioni_senza_contenuto(doc)
            allegati_dal_pdf_usati(doc)
            if not errori:
                figure(doc, out, figure_usate)
            (interno / (doc["id"] + ".json")).write_text(
                json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8"
            )
            if errori:
                peggiore = 1
            else:
                p = pacchetto(doc)
                (out / (doc["id"] + ".json")).write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding="utf-8")
                (out / (doc["id"] + ".md")).write_text(in_markdown(p), encoding="utf-8")
        except Exception as e:
            r["errore"] = "%s: %s" % (type(e).__name__, e)
            r["traccia"] = traceback.format_exc()[-2000:]
            peggiore = 1
        esiti[atto["id"]] = r
        print(
            atto["id"],
            "errore" if "errore" in r else "ok",
            sum(1 for c in r.get("controlli", []) if not c["ok"]),
            "controlli rossi",
            flush=True,
        )
        if "bloccato" in r:
            print(atto["id"], "BLOCCATO: %s: %s" % (COMPLETEZZA_GREZZA, r["bloccato"]), flush=True)
    viol = scansiona(out)
    with open(interno / "gate.tsv", "w", encoding="utf-8") as f:
        for v in viol:
            f.write("%s\t%s\t%s\t%s\n" % (v.file, v.dove, v.criterio, v.estratto.replace("\n", " ")[:120]))
    (interno / "esiti.json").write_text(json.dumps(esiti, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("gate di voce: %d violazioni" % len(viol))
    return 1 if (viol or peggiore) else 0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="One command from the register of acts to the published "
        "package (read, check, render), without manual steps."
    )
    ap.add_argument("--out", required=True)
    ap.add_argument("--atto", nargs="*")
    a = ap.parse_args(argv)
    return costruisci(Path(a.out), a.atto)


if __name__ == "__main__":
    sys.exit(main())
