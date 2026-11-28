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
    dh = client.post("/api/speciate", json={**body, "activity": "dh_ext"}).json()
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
