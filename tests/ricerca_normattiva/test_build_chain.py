"""Tests for `ricerca_normattiva.export_cypher`, `ricerca_normattiva.grafo_esporta`, `ricerca_normattiva.checks`."""

import importlib.util
import os
import subprocess
import sys

import pytest

RADICE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
HPC = os.path.join(RADICE, "hpc", "costruisci")


def carica(nome):
    spec = importlib.util.spec_from_file_location(nome, os.path.join(HPC, nome + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_config_si_legge_e_ha_le_sezioni():
    lc = carica("leggi_config")
    cfg = lc.leggi(open(os.path.join(RADICE, "configs", "build.yaml"), encoding="utf-8").read())
    assert set(cfg) == {"ambiente", "slurm", "ingressi", "fasi", "regole", "controlli", "risorse", "atteso"}
    assert cfg["ambiente"]["jdk_maggiore"] == "21"
    assert cfg["atteso"]["impronta"] == ""


def test_config_riga_non_capita_e_errore():
    lc = carica("leggi_config")
    with pytest.raises(ValueError):
        lc.leggi("sezione:\n  chiave senza due punti\n")
    with pytest.raises(ValueError):
        lc.leggi("chiave: fuori da una sezione sbagliata\n")


def test_config_sostituzione_e_virgolette(tmp_path):
    lc = carica("leggi_config")
    f = tmp_path / "c.yaml"
    f.write_text('a:\n  x: "con spazi"  # commento\n  y: 3\n', encoding="utf-8")
    out = subprocess.run(
        [sys.executable, os.path.join(HPC, "leggi_config.py"), str(f), "--sostituisci", "a.y="],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "export CFG_A_X='con spazi'" in out and "export CFG_A_Y=''" in out
    assert lc.leggi(f.read_text(encoding="utf-8"))["a"]["x"] == "con spazi"


def test_nessun_percorso_assoluto_negli_script():
    for n in ("costruisci.sh", "fase.sh", "istanza.sbatch", "lib.sh", "controlli_k.sh", "finale.sh"):
        t = open(os.path.join(HPC, n), encoding="utf-8").read()
        assert not any("/%s/" % d in t for d in ("home", "projects", "scratch", "Users")), n


def test_export_cypher(tmp_path):
    sys.path.insert(0, os.path.join(RADICE, "src"))
    from ricerca_normattiva import export_cypher as e

    d = tmp_path / "csv"
    d.mkdir()
    (d / "nodi_atto.csv").write_text(
        "id:ID,:LABEL,codice,n_versioni:long,letto:boolean,altri:string[],dal:date\n"
        "a1,Atto,X1,3,true,u\x1fv,2020-01-02\n",
        encoding="utf-8",
    )
    (d / "archi_cita.csv").write_text(
        ":START_ID,:END_ID,:TYPE,livello,dal:date\na1,a1,CITA,atto,2020-01-02\n", encoding="utf-8"
    )
    r = e.genera(str(d), str(tmp_path / "out"))
    assert r["etichette"] == ["Atto"] and r["tipi"] == ["CITA"]
    nodi = (tmp_path / "out" / "10_nodi.cypher").read_text(encoding="utf-8")
    assert (
        "toInteger(r.`n_versioni:long`)" in nodi
        and "split(r.`altri:string[]`, char(31))" in nodi
        and "date(r.`dal:date`)" in nodi
    )
    assert "SET n.`id` = r.`id:ID`" in nodi
    archi = (tmp_path / "out" / "20_archi.cypher").read_text(encoding="utf-8")
    assert "CREATE (a)-[x:`CITA`]->(b)" in archi
    assert "--nodes=nodi_atto.csv --relationships=archi_cita.csv" in (tmp_path / "out" / "importa_admin.sh").read_text(
        encoding="utf-8"
    )


def test_export_cypher_tipo_int_e_buffer(tmp_path):
    sys.path.insert(0, os.path.join(RADICE, "src"))
    from ricerca_normattiva import export_cypher as e

    d = tmp_path / "csv"
    d.mkdir()
    (d / "nodi_evento.csv").write_text("id:ID,:LABEL,anno_atto:int\ne1,Evento,1850\n", encoding="utf-8")
    (d / "archi_cita.csv").write_text(":START_ID,:END_ID,:TYPE\ne1,e1,CITA\n", encoding="utf-8")
    e.genera(str(d), str(tmp_path / "out"))
    assert "toInteger(r.`anno_atto:int`)" in (tmp_path / "out" / "10_nodi.cypher").read_text(encoding="utf-8")
    assert "--read-buffer-size=64m" in (tmp_path / "out" / "importa_admin.sh").read_text(encoding="utf-8")
    assert (
        "--read-buffer-size=64m"
        in open(os.path.join(RADICE, "hpc", "costruisci", "istanza.sbatch"), encoding="utf-8").read()
    )


def test_riepilogo_tempi(tmp_path):
    rt = carica("riepilogo_tempi")
    (tmp_path / "log" / "tempi").mkdir(parents=True)
    riga = "sm\t1\t%d\tgn01\t2026-12-11T10:00:00+01:00\t2026-12-11T10:00:10+01:00\t10.0\t7200.0\t2.000\t512\t0\n"
    (tmp_path / "log" / "tempi" / "sm__1_0.tsv").write_text(riga % 0)
    (tmp_path / "log" / "tempi" / "sm__1_1.tsv").write_text(riga % 1)
    rt.main(str(tmp_path))
    r = open(tmp_path / "log" / "tempi_riepilogo.tsv").read().splitlines()
    assert r[1].startswith("sm\t2\t4.000\t10.0\t512")


def test_k_campione(tmp_path):
    kc = carica("k_campione")
    md = tmp_path / "k.md"
    md.write_text(
        "| K01 | vale | BLOCCA |\n| K25 | non vale | BLOCCA |\n| classi | vale | BLOCCA |\n", encoding="utf-8"
    )
    assert kc.non_decidono(str(md)) == ["K25"]
    import json

    j = tmp_path / "c.json"
    j.write_text(json.dumps({"controlli": [{"id": "K01", "esito": "PASSED"}, {"id": "K25", "esito": "FAILED"}]}))
    assert kc.decidi(str(j), ["K25"]) == ([], ["K25"])
    j.write_text(json.dumps({"controlli": [{"id": "K01", "esito": "FAILED"}]}))
    assert kc.decidi(str(j), ["K25"]) == (["K01"], [])


def test_lib_sh_con_set_u(tmp_path):
    cmd = (
        "set -euo pipefail; export OUT=%s; source %s/lib.sh; misura prova true; pico_processo picco $$; "
        "cat $OUT/log/tempi/*.tsv"
    ) % (tmp_path, HPC)
    out = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    righe = [r.split("\t") for r in out.stdout.strip().splitlines()]
    assert sorted(r[0] for r in righe) == ["picco", "prova"] and all(len(r) == 11 for r in righe)


def test_export_cypher_file_vuoti(tmp_path):
    sys.path.insert(0, os.path.join(RADICE, "src"))
    from ricerca_normattiva import export_cypher as e

    d = tmp_path / "csv"
    d.mkdir()
    (d / "nodi_ambiguo.csv").write_text("id:ID,:LABEL,candidati:string[]\n", encoding="utf-8")
    (d / "nodi_atto.csv").write_text("id:ID,:LABEL,codice\na1,Atto,X\n", encoding="utf-8")
    (d / "archi_cita_ambigua.csv").write_text(":START_ID,:END_ID,:TYPE,livello\n", encoding="utf-8")
    r = e.genera(str(d), str(tmp_path / "out"))
    assert r["etichette"] == ["Ambiguo", "Atto"] and r["tipi"] == ["CITA_AMBIGUA"]


def test_sums_si_ferma_se_cypher_vuoto(tmp_path):
    for d in ("dump", "grafo/csv", "log", "cypher"):
        (tmp_path / d).mkdir(parents=True)
    for f in (
        "dump/neo4j.dump.sha256",
        "grafo/csv/MANIFEST.json",
        "grafo/impronta_A.json",
        "grafo/impronta_B.json",
        "grafo/ESITO_IMPRONTE.json",
        "grafo/conteggi.json",
        "grafo/verifica.json",
        "COMMIT.txt",
        "MANIFEST_codice.sha256",
        "costruzione.yaml",
        "ESITO_RIPRODUZIONE.json",
        "log/ambiente.txt",
        "log/tempi.tsv",
        "log/tempi_riepilogo.tsv",
    ):
        (tmp_path / f).write_text("x neo4j.dump\n")
    r = subprocess.run(["bash", os.path.join(HPC, "sums.sh"), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode != 0 and "vuota" in r.stderr
    (tmp_path / "cypher" / "a.cypher").write_text("x")
    r = subprocess.run(["bash", os.path.join(HPC, "sums.sh"), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 0 and "cypher/a.cypher" in (tmp_path / "SHA256SUMS").read_text()


def test_verifica_manifest_conta_le_modifica_ricavate():
    from ricerca_normattiva import grafo_esporta as ge

    man = {"MODIFICA": 200920, "MODIFICA_ricavata": 35111, "CITA": 7, "Atto": 3}
    att = ge.previsti_dal_manifest(man)
    assert att["MODIFICA"] == 236031 and att["CITA"] == 7 and att["Atto"] == 3
    assert man["MODIFICA"] == 200920
    assert ge.previsti_dal_manifest({"MODIFICA": 10})["MODIFICA"] == 10
    assert ge.previsti_dal_manifest({})["MODIFICA"] == 0


def test_k03_excludes_only_effect_before_repealing_act():
    from ricerca_normattiva import checks as cv

    k03 = [k for k in cv.K if k[0] == "K03"][0]
    assert k03[2] == 0
    assert "coalesce(a.regola_data_ricavata,'')<>'effetto_prima_dell_abrogante'" in k03[3]
    assert "NOT coalesce(a.abrogante_da_conversione,false)" in k03[3]
    assert "effetto_prima_dell_abrogante" in k03[4] and "time_config.yaml" in k03[4]
