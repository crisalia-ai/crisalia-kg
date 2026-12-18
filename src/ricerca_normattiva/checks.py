"""Integrity checks K01-K30 on the running instance and comparison by class with the previous release."""

import argparse
import collections
import csv
import hashlib
import json
import os
import sys

csv.field_size_limit(1 << 30)
B, A, M, T = "BLOCCA", "AVVISO", "MISURA", "TEST"
K = [
    (
        "K01",
        B,
        0,
        "MATCH (a:Atto {letto:true, stato_vigenza:'abrogato'}) WHERE coalesce(a.data_abrogazione,'')='' AND "
        "coalesce(a.data_abrogazione_ricavata,'')='' AND coalesce(a.regola_data_ricavata,'')='' RETURN count(a) AS c",
        "v2: la data ricavata o la regola non_ricavabile_* dichiarata (correzione 1) valgono come data o motivo",
    ),
    ("K02", T, None, "tests/ricerca_normattiva/test_derived_repeal_date.py", "nel codice"),
    (
        "K03",
        B,
        0,
        "MATCH (a:Atto) WHERE coalesce(a.data_abrogazione_ricavata,'')<>'' AND coalesce(a.abrogato_da_ricavato,'')<>'' "
        "AND size(split(a.abrogato_da_ricavato,'-'))>1 AND toInteger(left(a.data_abrogazione_ricavata,4)) < "
        "toInteger(split(a.abrogato_da_ricavato,'-')[1]) AND NOT coalesce(a.abrogante_da_conversione,false) "
        "AND coalesce(a.regola_data_ricavata,'')<>'effetto_prima_dell_abrogante' RETURN count(a) AS c",
        "On the derived pair, without the acts with abrogante_da_conversione = true (converted decree-law not "
        "identified in the catalogue: the repealing act is the conversion law, which can come after the repeal) "
        "and without the acts with regola_data_ricavata = effetto_prima_dell_abrogante (rule D1 of "
        "configs/time_config.yaml, point 2: the source date precedes the date of the repealing act by at most "
        "soglia_giorni and is kept as the date of the effect)",
    ),
    (
        "K04",
        M,
        None,
        "MATCH (a:Atto) WHERE coalesce(a.abrogato_da,'')<>'' CALL (a) { OPTIONAL MATCH (a)-[:EVENTO]->(e:Evento)"
        "-[:CAUSATO_DA]->(x:Atto) WITH e, x WHERE x.id = a.abrogato_da RETURN count(e) AS n_ev } WITH a, n_ev "
        "WHERE n_ev = 0 "
        "RETURN count(a) AS c",
        "misura (soglia da decidere)",
    ),
    ("K05", T, None, "tests/ricerca_normattiva/test_derived_repeal_date.py", "nel codice"),
    ("K06", B, 0, "MATCH (a:Atto {letto:true}) WHERE NOT (a)-[:CONTIENE]->() RETURN count(a) AS c", "correzione 6"),
    (
        "K07",
        B,
        0,
        "MATCH (a:Atto) WHERE coalesce(a.stato_vigenza,'')<>'' AND NOT (a)-[:CONTIENE]->() RETURN count(a) AS c",
        "correzione 6",
    ),
    (
        "K08",
        B,
        0,
        "MATCH (:Atto)-[r:CITA|CITA_AMBIGUA]->() WHERE coalesce(r.motivo_da_atto,'')='' RETURN count(r) AS c",
        "v2 (K08_v2, correzione 13): le CITA che restano sull'atto hanno il motivo",
    ),
    (
        "K09",
        A,
        None,
        "MATCH ()-[r:NOVELLA]->(:Atto) RETURN count(r) AS c",
        "v2 (correzione 8): le novelle che restano verso l'Atto si contano, col motivo nei LIMITI",
    ),
    (
        "K10",
        A,
        0,
        "MATCH (x:Allegato) WHERE any(n IN x.attachment WHERE n =~ 'Allegato-[IVXLCDM]+') RETURN count(x) AS c",
        "v2 (correzione 7): nessun nodo Allegato con un nome «Allegato-<romano>»",
    ),
    (
        "K11",
        B,
        0,
        "MATCH (e:Evento) WHERE e.data < date('1861-01-01') RETURN count(e) AS c",
        "v2 (correzione 2): la data non plausibile e' vuota, il dato della fonte in data_fonte",
    ),
    (
        "K12",
        B,
        0,
        "MATCH (i:Intervallo) WHERE i.dal < date('1861-01-01') AND NOT 'data_fonte_non_plausibile' IN coalesce(i.flag,["
        "]) "
        "RETURN count(i) AS c",
        "v2 (correzione 3): i residui sono marcati",
    ),
    ("K13", B, 0, "MATCH (i:Intervallo) WHERE i.al IS NOT NULL AND i.al < i.dal RETURN count(i) AS c", ""),
    ("K14", T, None, "tests/ricerca_normattiva/test_implausible_interval_dates.py", "nel codice"),
    (
        "K15",
        B,
        0,
        "MATCH (p:Partizione)-[:HA_INTERVALLO]->(i) MATCH (a:Atto {id:p.atto}) WHERE i.dal > date(a.osservato_fino_al) "
        "AND NOT 'futuro' IN coalesce(i.flag,[]) RETURN count(i) AS c",
        "",
    ),
    ("K16", B, 0, "MATCH ()-[r:CITA]->() WHERE coalesce(r.origine,'')='' RETURN count(r) AS c", "correzione 10"),
    (
        "K17",
        A,
        10,
        "MATCH ()-[r:CITA {origine:'testo'}]->(d) WHERE d.id = 'dlgs-2010-212' OR d.id STARTS WITH 'dlgs-2010-212/' "
        "RETURN count(r) AS c",
        "dopo K16; lo stesso per dpr-2010-248 in K17b",
    ),
    (
        "K17b",
        A,
        10,
        "MATCH ()-[r:CITA {origine:'testo'}]->(d) WHERE d.id = 'dpr-2010-248' OR d.id STARTS WITH 'dpr-2010-248/' "
        "RETURN count(r) AS c",
        "",
    ),
    (
        "K18",
        M,
        None,
        "campione di 100 citazioni con l'origine decisa a mano",
        "NON eseguito nella catena: serve il giudizio a mano",
    ),
    ("K19", T, None, "tests/ricerca_normattiva/test_annex_dash.py", "nel codice (Costituzione)"),
    (
        "K20",
        M,
        None,
        "MATCH (i:Intervallo {stato:'vigente'}) WHERE 'dopo_non_letto' IN coalesce(i.flag,[]) RETURN count(i) AS c",
        "misura (il confronto con la versione precedente va nel CONFRONTO)",
    ),
    (
        "K21",
        B,
        0,
        "MATCH (a:Intervallo)-[:SEGUE]->(b) WHERE a.al IS NOT NULL AND b.dal <= a.al RETURN count(*) AS c",
        "correzione 4",
    ),
    (
        "K22",
        M,
        None,
        "MATCH (i:Intervallo) WHERE i.al IS NOT NULL AND i.al = i.dal AND NOT (i)-[:SEGUE]->() AND NOT "
        "'solo_in_versione_sostituita_stesso_giorno' IN coalesce(i.flag,[]) RETURN count(i) AS c",
        "misura: ultimi intervalli al = dal non marcati (comprende i casi legittimi, 132 nella v1: NON VERIFICATO "
        "che sia K22_v2)",
    ),
    ("K23", T, None, "tests/ricerca_normattiva/test_partition_gone_same_day.py", "nel codice"),
    (
        "K24",
        M,
        None,
        "MATCH (a:Atto)-[:CONTIENE]->(p:Partizione)-[r:CITA {origine:'preambolo'}]->() RETURN count(DISTINCT a) AS c",
        "misura nel grafo; il confronto con i <ref> del preambolo della fonte e' C11 di confronto_campione "
        "(sul campione)",
    ),
    (
        "K25",
        B,
        0,
        "MATCH ()-[r:CITA {stato:'risolta'}]->(a:Atto {lettura:'non_letto'}) WHERE coalesce(r.causa_non_risolta,'')<>'a"
        "tto_non_letto' "
        "RETURN count(r) AS c",
        "v2: the state stays risolta, but every CITA to an unread act carries the cause",
    ),
    (
        "K26",
        A,
        None,
        "MATCH ()-[r:CITA]->() WHERE coalesce(r.candidato_tipo_diverso,'')<>'' RETURN count(r) AS c",
        "v2 (correzione 9): candidati senza la prova della data, marcati",
    ),
    (
        "K27",
        B,
        0,
        "MATCH ()-[r:CITA {stato:'non_risolta'}]->() WHERE coalesce(r.causa_non_risolta,'')='' RETURN count(r) AS c",
        "v2 (correzione 12): nessuna non_risolta senza causa (la quota per atto rispetto alla versione precedente "
        "va nel CONFRONTO)",
    ),
    ("K28", M, None, "href non riconosciuti per prefisso (RIUNITO della lettura)", "NON eseguito nella catena"),
    ("K29", M, None, "regola di post_15.py sugli atti non letti", "NON eseguito nella catena"),
    (
        "K30",
        B,
        None,
        "grafo/verifica.json: conteggi per etichetta e tipo uguali al MANIFEST dell'esportazione",
        "v2: il confronto con NUMERI.md della v1 e' il confronto per classi (classi)",
    ),
]


ORIGINI_R6 = "['testo','preambolo','parte_non_letta']"
K_V31 = [
    (
        "K31",
        B,
        0,
        "MATCH (a:Intervallo)-[:SEGUE]->(b:Intervallo) WHERE a.impronta = b.impronta AND coalesce(a.rubrica,'') "
        "= coalesce(b.rubrica,'') "
        "AND a.stato = b.stato AND a.al IS NOT NULL AND date(a.al) + duration({days: 1}) = date(b.dal) RETURN "
        "count(*) AS c",
        "R4: nessuna coppia contigua identica (b.dal = a.al + 1 giorno; v3.0: 42.892; le 11.186 con buco restano)",
        "r4",
    ),
    (
        "K32",
        B,
        0,
        "MATCH ()-[r:CITA]->(t) WHERE (r.stato = 'risolta' OR r.stato STARTS WITH 'ripiego') AND r.origine IN "
        + ORIGINI_R6
        + " AND r.dal IS NOT NULL MATCH (a:Atto {id: split(t.id,'/')[0]}) WHERE (a.data_atto IS NOT NULL AND "
        "a.data_atto > r.dal) OR "
        "(a.data_atto IS NULL AND toInteger(split(a.id,'-')[1]) > r.dal.year) RETURN count(r) AS c",
        "R6: nessuna citazione risolta verso il futuro, per le sole origini coperte (testo, preambolo, parte_non_letta)"
        "; data_atto solo se coerente con l'anno dell'id, altrimenti l'anno",
        "r6",
    ),
    (
        "K33",
        B,
        0,
        "MATCH (x:Atto)-[n:NOVELLA]->(d) WHERE x.id = split(d.id,'/')[0] AND (NOT 'auto_modifica' IN coalesce(n.flag,[]"
        ") OR "
        "coalesce(n.motivo_auto_modifica,'') = '') RETURN count(n) AS c",
        "R2: ogni auto-novella ha il flag e il motivo",
        "r2",
    ),
    (
        "K34",
        B,
        0,
        "MATCH (a:Atto)-[r:MODIFICA]->(a) RETURN count(r) AS c",
        "R2: nessuna MODIFICA di un atto su se stesso",
        "r2",
    ),
    (
        "K35",
        B,
        0,
        "MATCH (i:Intervallo) WHERE ('decaduto_da_testo' IN coalesce(i.flag,[]) AND i.stato <> 'decaduto') OR "
        "(i.stato = 'decaduto' AND coalesce(i.stato_fonte,'') = '') RETURN count(i) AS c",
        "R1: coerenza di stato decaduto, flag e stato_fonte",
        "r1",
    ),
    (
        "K36",
        B,
        0,
        "MATCH ()-[n:NOVELLA]->() WHERE coalesce(n.tipo_ricavato,'') = '' RETURN count(n) AS c",
        "R3: ogni NOVELLA ha tipo_ricavato",
        "r3",
    ),
    (
        "K37",
        A,
        0,
        "MATCH ()-[n:NOVELLA {ricavato:true}]->() WHERE n.metodo_atti STARTS WITH 'evento_precedente_' AND "
        "coalesce(n.regola,'') = '' "
        "RETURN count(n) AS c",
        "R5: ogni NOVELLA ricavata dichiara il criterio (regola)",
        "r5",
    ),
    (
        "K_R0",
        B,
        0,
        "MATCH (p:Partizione)-[:HA_INTERVALLO]->(z:Intervallo {stato:'sostituito_stesso_giorno'}) "
        "WHERE 'solo_in_versione_sostituita_stesso_giorno' IN coalesce(z.flag,[]) "
        "AND (trim(coalesce(z.testo,'')) <> '' OR trim(coalesce(z.rubrica,'')) <> '') "
        "MATCH (q:Partizione {atto: p.atto})-[:HA_INTERVALLO]->(g:Intervallo) WHERE g.dal = z.dal AND g.impronta "
        "= z.impronta "
        "AND NOT 'solo_in_versione_sostituita_stesso_giorno' IN coalesce(g.flag,[]) RETURN count(DISTINCT z) AS c",
        "R0: nessuno Z1 con un gemello resta sostituito_stesso_giorno",
        "r0",
    ),
]


def controlli(a):
    from neo4j import GraphDatabase

    drv = GraphDatabase.driver("bolt://127.0.0.1:%d" % a.porta, auth=("neo4j", os.environ["NEO4J_PASSWORD"]))
    out, rossi = [], []
    with drv.session() as s:
        v31 = [x for x in (getattr(a, "regole", "") or "").split(",") if x]
        for kid, az, soglia, testo, ad in K + [k[:5] for k in K_V31 if k[5] in v31]:
            r = {
                "id": kid,
                "azione": az,
                "soglia": soglia,
                "testo": testo,
                "sha256": hashlib.sha256(testo.encode()).hexdigest(),
                "adattamento": ad,
            }
            if testo.startswith("MATCH"):
                r["valore"] = s.run(testo).single()["c"]
                if soglia is None:
                    r["esito"] = "MISURA"
                else:
                    r["esito"] = "PASSED" if r["valore"] <= soglia else ("FAILED" if az == B else "WARNING")
            elif kid == "K30":
                v = json.load(open(os.path.join(a.grafo, "verifica.json")))
                r["valore"] = v.get("diverse_dal_manifest")
                r["esito"] = "PASSED" if v.get("ok") else "FAILED"
            else:
                r["esito"] = "TEST" if az == T else "NON_ESEGUITO"
            if r["esito"] == "FAILED":
                rossi.append(kid)
            out.append(r)
    drv.close()
    man = json.load(open(os.path.join(a.grafo, "csv", "MANIFEST.json")))["conteggi"]
    numeri = {k: v for k, v in man.items() if "_" in k or k in ("Allegato", "HA_ALLEGATO", "ABROGATO_DA")}
    conta = os.path.join(a.grafo, "CONTA_ALLEGATI_SOLO_INTESTAZIONE.json")
    res = {
        "controlli": out,
        "rossi_bloccanti": rossi,
        "ok": not rossi,
        "numeri_correzioni_dal_manifest": numeri,
        "conta_allegati_solo_intestazione": json.load(open(conta)) if os.path.exists(conta) else None,
    }
    json.dump(res, open(a.out, "w"), indent=1, ensure_ascii=False)
    print("checks", "passed" if not rossi else "failed %s" % rossi)
    return 0 if not rossi else 1


def atto_di(x):
    return x.split("/")[0].split("#")[0].split("@")[0]


CLASSI = {
    "Partizione": ("nodi_partizione", "atto"),
    "Intervallo": ("nodi_intervallo", "partizione"),
    "Evento": ("nodi_evento", "atto"),
    "SEGUE": ("archi_segue", None),
    "CAUSATO_DA": ("archi_causato_da", None),
    "MODIFICA": ("archi_modifica", None),
    "NOVELLA_per_arrivo": ("archi_novella", ":END_ID"),
    "CITA": ("archi_cita", None),
    "CITA_AMBIGUA": ("archi_cita_ambigua", None),
    "ABROGATO_DA": ("archi_abrogato_da", None),
}
INVARIANTI = ("Evento", "CAUSATO_DA", "MODIFICA")


def codici(d):
    with open(os.path.join(d, "nodi_atto.csv"), encoding="utf-8") as fh:
        return {
            r["id:ID"]: (
                "%s|%s" % (r["codice"], r.get("id_canonico") or r["id:ID"].split("~")[0]),
                r["letto:boolean"] == "true",
                r.get("lettura", ""),
            )
            for r in csv.DictReader(fh)
            if r["codice"]
        }


def conta(d, cod, senza_auto_modifiche=False):
    res = {}
    for k, (f, col) in CLASSI.items():
        c = collections.Counter()
        p = os.path.join(d, f + ".csv")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                rd = csv.reader(fh)
                h = next(rd)
                i = h.index(col) if col else 0
                for r in rd:
                    if senza_auto_modifiche and k == "MODIFICA" and r[0] == r[1]:
                        continue
                    x = cod.get(atto_di(r[i]))
                    if x:
                        c[x[0]] += 1
        res[k] = c
    return res


def classi(a):
    m2, m1 = codici(a.v2), codici(a.v1)
    pacchetto = {v[0] for v in m2.values() if v[2] != "non_letto"}
    m1 = {k: v for k, v in m1.items() if v[0] in pacchetto}
    l2 = {v[0] for v in m2.values() if v[1]}
    l1 = {v[0] for v in m1.values() if v[1]}
    senza_auto = bool(getattr(a, "senza_auto_modifiche", False))
    c2, c1 = conta(a.v2, m2, senza_auto), conta(a.v1, m1, senza_auto)
    tot, per_atto, rossi = {}, {}, []
    for k in CLASSI:
        tot[k] = {"v1": sum(c1[k].values()), "v2": sum(c2[k][x] for x in pacchetto)}
        diff = {x: (c1[k][x], c2[k][x]) for x in pacchetto if c1[k][x] != c2[k][x]}
        per_atto[k] = {"atti_diversi": len(diff), "esempi": dict(sorted(diff.items())[:30])}
        if k in INVARIANTI:
            r_ = sorted(x for x in diff if x in l1 and x in l2)
            if r_:
                rossi.append({"classe": k, "codici": r_[:50], "n": len(r_)})
    id2 = {v[0]: k for k, v in m2.items()}
    res = {
        "chiave": "codice redazionale e id canonico",
        "pacchetto_v2": len(pacchetto),
        "letti_v2": len(l2),
        "letti_v1_nel_pacchetto": len(l1),
        "id_diversi_v1_v2": sorted(
            "%s: %s -> %s" % (v[0], k, id2.get(v[0])) for k, v in m1.items() if id2.get(v[0]) != k
        )[:50],
        "letti_v2_non_letti_v1": sorted(id2[x] for x in l2 - l1)[:50],
        "letti_v1_non_letti_v2": sorted(id2[x] for x in l1 - l2)[:50],
        "totali": tot,
        "per_atto": per_atto,
        "invarianti": INVARIANTI,
        "rossi_invarianti": rossi,
        "senza_auto_modifiche": senza_auto,
        "ok": not rossi,
    }
    json.dump(res, open(a.out, "w"), indent=1, ensure_ascii=False)
    print("classes", "passed" if not rossi else "failed %s" % [r["classe"] for r in rossi])
    return 0 if not rossi else 1


def main(argv=None):
    ap = argparse.ArgumentParser()
    s = ap.add_subparsers(dest="cmd", required=True)
    p = s.add_parser("controlli")
    p.add_argument("--porta", type=int, required=True)
    p.add_argument("--grafo", required=True)
    p.add_argument("--out", required=True)
    p.add_argument(
        "--regole",
        default="",
        help="regole di correzione accese (r1,r2,...): aggiunge i controlli K31-K37 delle regole accese",
    )
    p = s.add_parser("classi")
    p.add_argument("--v1", required=True)
    p.add_argument("--v2", required=True)
    p.add_argument("--out", required=True)
    p.add_argument(
        "--senza-auto-modifiche",
        action="store_true",
        help="con R2 accesa: le MODIFICA con START = END non si contano ne' nella v1 ne' nella v2",
    )
    a = ap.parse_args(argv)
    return {"controlli": controlli, "classi": classi}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
