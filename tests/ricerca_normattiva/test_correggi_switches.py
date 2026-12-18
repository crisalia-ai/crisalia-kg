"""Tests for `ricerca_normattiva.correggi`."""

import hashlib
import json
import os
import shutil
import subprocess

import pytest

from ricerca_normattiva import correggi as C

RADICE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FILE = {
    "nodi_atto.csv": "id:ID,:LABEL\na,Atto\n",
    "archi_segue.csv": ":START_ID,:END_ID,:TYPE\n",
    "nodi_intervallo.csv": "id:ID\nx@1#0\n",
}


def _sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def _ingresso(d):
    os.makedirs(d)
    for n, t in FILE.items():
        open(os.path.join(d, n), "w", encoding="utf-8", newline="").write(t)
    json.dump(
        {"csv": {n: _sha(os.path.join(d, n)) for n in FILE}, "conteggi": {"Atto": 1}},
        open(os.path.join(d, "MANIFEST.json"), "w"),
    )


def _config(p, **r):
    v = dict(r1=0, r2=0, r3=0, r4=0, r5=0, r6=0)
    v.update(r)
    open(p, "w", encoding="utf-8").write("regole:\n  espressioni: \n" + "".join("  %s: %s\n" % kv for kv in v.items()))


def test_regole_spente_uscita_identica(tmp_path):
    _ingresso(str(tmp_path / "in"))
    _config(str(tmp_path / "c.yaml"))
    m = C.esegui(str(tmp_path / "in"), str(tmp_path / "out"), str(tmp_path / "c.yaml"), commit="abc", ambiente={})
    for n in FILE:
        assert _sha(str(tmp_path / "in" / n)) == _sha(str(tmp_path / "out" / n))
    assert m["conteggi"] == {"Atto": 1} and m["csv"] == json.load(open(tmp_path / "in" / "MANIFEST.json"))["csv"]
    assert m["correggi"]["commit"] == "abc" and m["correggi"]["regole"]["r4"] == 0
    assert sorted(os.listdir(tmp_path / "out")) == sorted(list(FILE) + ["MANIFEST.json"])


def test_doppia_applicazione_rifiutata(tmp_path):
    _ingresso(str(tmp_path / "in"))
    _config(str(tmp_path / "c.yaml"))
    C.esegui(str(tmp_path / "in"), str(tmp_path / "out"), str(tmp_path / "c.yaml"), ambiente={})
    with pytest.raises(SystemExit, match="doppia applicazione"):
        C.esegui(str(tmp_path / "out"), str(tmp_path / "out2"), str(tmp_path / "c.yaml"), ambiente={})


def test_sha_diverso_dal_manifest_e_file_in_piu(tmp_path):
    _ingresso(str(tmp_path / "in"))
    _config(str(tmp_path / "c.yaml"))
    open(tmp_path / "in" / "nodi_atto.csv", "a").write("b,Atto\n")
    with pytest.raises(SystemExit, match="sha256 diverso"):
        C.esegui(str(tmp_path / "in"), str(tmp_path / "o1"), str(tmp_path / "c.yaml"), ambiente={})
    open(tmp_path / "in" / "altro.csv", "w").write("x")
    with pytest.raises(SystemExit, match="non sono quelli del manifest"):
        C.esegui(str(tmp_path / "in"), str(tmp_path / "o2"), str(tmp_path / "c.yaml"), ambiente={})


def test_regola_accesa_senza_espressioni_e_errore_e_chiavi_mancanti(tmp_path):
    _ingresso(str(tmp_path / "in"))
    _config(str(tmp_path / "c.yaml"), r4=1)
    with pytest.raises(SystemExit, match="espressioni non indicato"):
        C.esegui(str(tmp_path / "in"), str(tmp_path / "o"), str(tmp_path / "c.yaml"), ambiente={})
    _config(str(tmp_path / "c.yaml"))
    with pytest.raises(SystemExit, match="deve essere 0 o 1"):
        C.leggi_regole(str(tmp_path / "c.yaml"), {"CFG_REGOLE_R2": "si"})
    open(tmp_path / "d.yaml", "w").write("regole:\n  r1: 0\n")
    with pytest.raises(SystemExit, match="mancante"):
        C.leggi_regole(str(tmp_path / "d.yaml"), {})


def test_build_config_all_rules_on():
    from ricerca_normattiva import correggi

    r, esp = correggi.leggi_regole(os.path.join(RADICE, "configs", "build.yaml"), {})
    assert all(r.values()) and os.path.exists(os.path.join(RADICE, esp))
    spec = __import__("importlib.util").util.spec_from_file_location(
        "lc", os.path.join(RADICE, "hpc", "costruisci", "leggi_config.py")
    )
    lc = __import__("importlib.util").util.module_from_spec(spec)
    spec.loader.exec_module(lc)
    cfg = lc.leggi(open(os.path.join(RADICE, "configs", "build.yaml"), encoding="utf-8").read())
    assert cfg["fasi"]["correggi"] == "1" and cfg["fasi"]["lettura"] == "0" and cfg["regole"]["r1"] == "1"


@pytest.mark.skipif(shutil.which("bash") is None or shutil.which("git") is None, reason="serve bash e git")
def test_catena_prova_con_e_senza_correggi(tmp_path):
    def con_file_finti(cfg):
        import re

        testo = open(os.path.join(RADICE, "configs", cfg), encoding="utf-8").read()
        finti = tmp_path / "segnaposto"
        finti.mkdir(exist_ok=True)
        for nome in set(re.findall(r"<path-to-([^>]*)>", testo)):
            (finti / nome).touch()
        testo = re.sub(r"<path-to-([^>]*)>", lambda m: str(finti / m.group(1)), testo)
        copia = tmp_path / ("cfg_" + cfg)
        copia.write_text(testo, encoding="utf-8")
        return str(copia)

    def prova(cfg, n, *extra):
        out = tmp_path / n
        un = tmp_path / ("unione_" + n)
        un.mkdir()
        r = subprocess.run(
            [
                "bash",
                os.path.join(RADICE, "hpc", "costruisci", "costruisci.sh"),
                "--out",
                str(out),
                "--config",
                con_file_finti(cfg),
                "--unione",
                str(un),
                "--albero",
                "--prova",
                *extra,
            ],
            capture_output=True,
            text=True,
            cwd=RADICE,
        )
        return r

    r0 = prova("build.yaml", "a", "--set", "fasi.correggi=0")
    assert r0.returncode == 0, r0.stderr[-800:]
    assert "gn_correggi" not in r0.stderr and "correggi" not in r0.stdout
    r1 = prova("build.yaml", "b")
    assert r1.returncode == 0, r1.stderr[-800:]
    righe = {x.split("-J ")[1].split()[0]: x for x in r1.stderr.splitlines() if x.startswith("sbatch") and "-J " in x}
    assert "gn_correggi" in righe and "--dependency=afterok:0" in righe["gn_correggi"]
    assert "correggi" in r1.stdout
    assert set(righe) - {"gn_correggi"} == {
        x.split("-J ")[1].split()[0] for x in r0.stderr.splitlines() if x.startswith("sbatch") and "-J " in x
    }
