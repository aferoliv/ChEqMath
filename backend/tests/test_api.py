import math
"""Testes da API (FastAPI TestClient). Usa o banco gerado pelo importador."""
import os
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
DB = REPO / "data" / "speciation.sqlite"


@pytest.fixture(scope="module")
def client():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    if not DB.exists():
        from app.importer import build, write_db
        write_db(build(REPO / "data" / "componentes_e_especies_ChEq_Math.xlsx"), DB)
    os.environ.setdefault("DB_PATH", str(DB))
    from app.main import app
    return TestClient(app)


def test_components(client):
    r = client.get("/api/components")
    assert r.status_code == 200
    assert len(r.json()["items"]) >= 93


def test_speciate_acetic_acid(client):
    r = client.post("/api/speciate", json={"totals": {"0002": 0.1, "0003": 0.1}, "kinds": ["ABB"]})
    assert r.status_code == 200
    assert r.json()["ph"] == pytest.approx(2.88, abs=5e-3)


def test_curve_returns_fractions(client):
    r = client.post("/api/curve", json={"totals": {"0006": 0.01}, "kinds": ["ABB"],
                                        "ph_min": 0, "ph_max": 14, "ph_points": 15})
    assert r.status_code == 200
    body = r.json()
    assert len(body["ph"]) == 15
    assert all(len(v) == 15 for v in body["fractions"].values())


def test_invalid_kind_rejected(client):
    r = client.post("/api/speciate", json={"totals": {"0002": 0.1}, "kinds": ["xyz"]})
    assert r.status_code == 422


def test_empty_totals_rejected(client):
    r = client.post("/api/speciate", json={"totals": {}})
    assert r.status_code == 422


def test_mc_endpoint(client):
    r = client.post("/api/mc", json={"totals": {"0002": 0.1, "0003": 0.1}, "kinds": ["ABB"],
                                     "sd": 0.02, "n": 30})
    assert r.status_code == 200
    assert r.json()["n_ok"] > 0


def test_speciate_debye_huckel(client):
    body = {"totals": {"0002": 0.1, "0003": 0.1}, "kinds": ["ABB"]}
    ideal = client.post("/api/speciate", json=body).json()
    dh = client.post("/api/speciate", json={**body, "activity": "dh_ext"}).json()
    assert ideal["activity_model"] == "ideal"
    assert dh["activity_model"] == "dh_ext"
    assert dh["ionic_strength"] > 0
    assert dh["log_gamma"]["0002"] < 0
    assert dh["free"]["0002"] > ideal["free"]["0002"]


def test_curve_debye_huckel_fixed_I(client):
    r = client.post("/api/curve", json={"totals": {"0003": 0.01}, "kinds": ["ABB"], "ph_points": 5,
                                        "activity": "dh_ext", "ionic_strength": 0.1})
    assert r.status_code == 200
    assert r.json()["ionic_strength"] == [0.1] * 5


def test_invalid_activity_rejected(client):
    r = client.post("/api/speciate", json={"totals": {"0002": 0.1}, "activity": "pitzer"})
    assert r.status_code == 422


def test_version(client):
    from app.main import APP_VERSION
    assert client.get("/api/version").json() == {"version": APP_VERSION}


def test_speciate_davies(client):
    body = {"totals": {"0002": 0.1, "0003": 0.1}, "kinds": ["ABB"]}
    dav = client.post("/api/speciate", json={**body, "activity": "davies"}).json()
    dh = client.post("/api/speciate", json={**body, "activity": "dh_ext", "db_ion_sizes": False}).json()
    assert dav["activity_model"] == "davies"
    assert dav["ionic_strength"] > 0
    # em I ~ 1e-3 os dois modelos coincidem em ~1e-4 em log γ
    assert dav["log_gamma"]["0002"] == pytest.approx(dh["log_gamma"]["0002"], abs=5e-4)


def test_db_missing_returns_clear_message(tmp_path, monkeypatch):
    """Sem banco (importação falhou): 503 com o motivo, não erro 500."""
    import json
    from fastapi.testclient import TestClient
    from app.main import app
    db = tmp_path / "speciation.sqlite"
    (tmp_path / "import_status.json").write_text(json.dumps(
        {"ok": False, "fatal": "aba 'species' não encontrada", "hint": "confira os nomes das abas",
         "errors": [], "n_alerts": 0}), encoding="utf-8")
    monkeypatch.setenv("DB_PATH", str(db))
    c = TestClient(app, raise_server_exceptions=False)
    r = c.get("/api/components")
    assert r.status_code == 503
    assert "planilha" in r.json()["detail"] and "species" in r.json()["detail"]
    st = c.get("/api/import-status").json()
    assert st["ok"] is False


def test_import_log(client):
    items = client.get("/api/import-log").json()["items"]
    assert items and all({"level", "message"} <= set(x) for x in items)
    only = client.get("/api/import-log", params={"level": "info"}).json()["items"]
    assert only and all(x["level"] == "info" for x in only)


def test_exclude_species(client):
    """Excluir os clorocomplexos de Cd: o Cl⁻ fica todo livre e o Cd não forma CdClₙ."""
    T = {"0019": 0.01, "0008": 0.05, "0095": 0.2}
    sp = client.get("/api/species").json()["items"]
    chloro = [s["code"] for s in sp if {c for c, _ in s["nu"]} >= {"0019", "0095"}]
    assert chloro
    full = client.post("/api/speciate", json={"totals": T}).json()
    cut = client.post("/api/speciate", json={"totals": T, "exclude": chloro}).json()
    assert full["converged"] and cut["converged"]
    assert any(c in full["species"] for c in chloro)
    assert not any(c in cut["species"] for c in chloro)
    assert cut["free"]["0095"] == pytest.approx(0.2, rel=1e-9)


def test_saturation_index(client):
    """Solubilidade intrínseca: IAP = a(alvo)/S0; com sólido presente IAP = 1 (log 0);
    sem precipitar, IAP > 1."""
    r = client.post("/api/speciate", json={"totals": {"0019": 0.1, "0008": 0.05}}).json()
    cd = {x["name"]: x for x in r["saturation"]}["Cd(OH)2(0)"]
    assert cd["m"] > 0 and cd["log_IAP"] == pytest.approx(0.0, abs=1e-8)
    assert cd["log_a_target"] == pytest.approx(cd["log_S0"], abs=1e-8)
    assert cd["log_IAP_noprec"] > 0
    tgt = next(k for k, v in r["names"].items() if v == "Cd(OH)2(0)" and k in r["species"])
    assert cd["log_a_target"] == pytest.approx(math.log10(r["species"][tgt]) + r["log_gamma"].get(tgt, 0), abs=1e-9)


def test_matrices(client):
    m = client.post("/api/matrices", json={"totals": {"0019": 0.1, "0008": 0.05},
                                            "exclude": []}).json()
    codes = [c["code"] for c in m["components"]]
    assert "0002" in codes and codes[-1] == "0001"          # água por último
    oh = next(s for s in m["species"] if s["nu"] == {"0001": 1, "0002": -1})
    assert oh["log_beta_ef"] == pytest.approx(-14.0, abs=0.01) and oh["z"] == -1
    assert m["solids"] and m["solids"][0]["log_S0"] is not None


def test_matrices_lists_excluded_species(client):
    """A página de matrizes recebe todas as espécies, com as excluídas marcadas."""
    full = client.post("/api/matrices", json={"totals": {"0019": 0.1, "0008": 0.05}}).json()
    code = full["species"][0]["code"]
    solid = full["solids"][0]["code"]
    m = client.post("/api/matrices", json={"totals": {"0019": 0.1, "0008": 0.05},
                                            "exclude": [code, solid]}).json()
    assert len(m["species"]) == len(full["species"])
    assert next(s for s in m["species"] if s["code"] == code)["excluded"] is True
    assert m["solids"][0]["excluded"] is True
    r = client.post("/api/speciate", json={"totals": {"0019": 0.1, "0008": 0.05},
                                            "exclude": [solid]}).json()
    assert not r["solids"] and not r["saturation"]


def test_depict_svg(client):
    r = client.get("/api/depict", params={"smiles": "NCC(=O)[O-]"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in r.text and "viewBox" in r.text
    assert client.get("/api/depict", params={"smiles": "C1CC"}).status_code == 422


def test_fixed_ph_ignores_proton_total(client):
    """pH fixo: H⁺ deixa de ser incógnita; o total de H⁺ informado é ignorado e T_H⁺ sai implícito."""
    base = {"totals": {"0002": 0.05, "0003": 0.01}, "fixed_ph": 5.0}
    r = client.post("/api/speciate", json=base).json()
    assert abs(r["ph"] - 5.0) < 1e-9
    r2 = client.post("/api/speciate", json={**base, "totals": {"0003": 0.01}}).json()
    assert abs(r["implied_totals"]["0002"] - r2["implied_totals"]["0002"]) < 1e-12
