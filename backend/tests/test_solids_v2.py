"""v2: sólidos por produto de solubilidade (Ks), escolha S0/Ks, base MINTEQ e å da base."""
import math
import os
from pathlib import Path

import pytest

from app import engine
from app.engine import PROTON, SOLVENT, Species, apply_solid_mode, solve

AG, CL = "AG", "CL"
LOG_B1 = 3.04        # AgCl(aq)
LOG_KS = -9.74       # AgCl(s) ⇌ Ag+ + Cl−
LOG_S0 = LOG_KS + LOG_B1


def _ag_species(kind):
    aq = Species("A1", "AgCl(aq)", "complex", LOG_B1, ((AG, 1), (CL, 1)))
    if kind == "S0":
        sol = Species("S1", "AgCl(s)", "S0", LOG_S0, ((AG, 1), (CL, 1)), cap_of="A1")
    else:
        sol = Species("K1", "AgCl(s)", "Ks", -LOG_KS, ((AG, 1), (CL, 1)))
    return [aq, sol]


def test_ks_precipitation_solubility_product():
    r = solve(_ag_species("Ks"), {AG: 1e-3, CL: 1e-3})
    assert r.converged
    assert math.log10(r.free[AG] * r.free[CL]) == pytest.approx(LOG_KS, abs=1e-9)
    m = r.solids["K1"]
    assert r.free[AG] + r.species["A1"] + m == pytest.approx(1e-3, rel=1e-10)


def test_s0_and_ks_are_equivalent():
    """log S0 = log Ks + log β1 → a mesma solução pelas duas formas."""
    a = solve(_ag_species("S0"), {AG: 1e-3, CL: 2e-3})
    b = solve(_ag_species("Ks"), {AG: 1e-3, CL: 2e-3})
    assert a.free[AG] == pytest.approx(b.free[AG], rel=1e-8)
    assert a.solids["S1"] == pytest.approx(b.solids["K1"], rel=1e-8)


def test_undersaturated_ks_does_not_precipitate():
    r = solve(_ag_species("Ks"), {AG: 1e-6, CL: 1e-6})
    assert r.solids == {}


def test_polymorphs_only_least_soluble_precipitates():
    """Calcita/aragonita (mesma estequiometria): só a menos solúvel fica ativa."""
    ca, co3 = "CA", "CO3"
    sp = [Species("K1", "calcita", "Ks", 8.48, ((ca, 1), (co3, 1))),
          Species("K2", "aragonita", "Ks", 8.336, ((ca, 1), (co3, 1)))]
    r = solve(sp, {ca: 1e-3, co3: 1e-3})
    assert set(r.solids) == {"K1"}
    assert math.log10(r.free[ca] * r.free[co3]) == pytest.approx(-8.48, abs=1e-9)


def test_ks_with_proton_and_water():
    """Portlandita: Ca2+ + 2 H2O − 2 H+ ⇌ Ca(OH)2(s), log K_f = −22,8 (a_água = 1), pH fixo."""
    ca = "CA"
    sp = [Species("K1", "Ca(OH)2(s)", "Ks", -22.8, ((ca, 1), (SOLVENT, 2), (PROTON, -2)))]
    r = solve(sp, {ca: 0.1}, fixed={PROTON: 10 ** -13})
    # saturado: log a_Ca = log Ks − 2·pH... (Ca(OH)2 + 2H+ ⇌ Ca2+ + 2H2O, log K = 22,8)
    assert math.log10(r.free[ca]) == pytest.approx(22.8 - 26.0, abs=1e-9)
    assert r.solids["K1"] > 0


def test_apply_solid_mode():
    sp = _ag_species("S0") + [Species("K1", "AgCl(s)", "Ks", -LOG_KS, ((AG, 1), (CL, 1))),
                              Species("K9", "outro", "Ks", 5.0, ((AG, 2), (CL, 1)))]
    s0 = {s.code for s in apply_solid_mode(sp, "S0")}
    ks = {s.code for s in apply_solid_mode(sp, "Ks")}
    assert s0 == {"A1", "S1", "K9"}
    assert ks == {"A1", "K1", "K9"}
    with pytest.raises(ValueError):
        apply_solid_mode(sp, "xx")


# ---- base MINTEQ (planilha e API) -------------------------------------------------------------

XLSX = Path(__file__).resolve().parents[2] / "data" / "componentes_e_especies_ChEq_Math.xlsx"


@pytest.fixture(scope="module")
def built():
    from app.importer import build
    return build(XLSX)


def test_minteq_sheet_imported(built):
    kinds = {s["kind"] for s in built.species}
    assert {"ABB", "complex", "S0", "Ks"} <= kinds
    calcite = next(s for s in built.species if s["name"] == "Calcite")
    assert calcite["kind"] == "Ks"
    assert calcite["log_beta_raw"] == pytest.approx(-8.48)     # log Ks na planilha
    assert calcite["log_beta"] == pytest.approx(8.48)          # formação no banco
    assert calcite["water_ref"] == 0


def test_curated_sheet_has_priority(built):
    oh = [s for s in built.species if dict(s["nu"]) == {SOLVENT: 1, PROTON: -1}]
    assert len(oh) == 1 and oh[0]["source"] == "planilha:Species"


def test_fractional_coefficients_allowed(built):
    assert any(not float(v).is_integer() for s in built.species for _, v in s["nu"])


def test_minteq_species_charges_consistent(built):
    """Σ ν z dos componentes = carga da espécie (z da aba MINTEQ) para as espécies aquosas MINTEQ."""
    import openpyxl
    z = {c["code"]: c["charge"] for c in built.components}
    wb = openpyxl.load_workbook(XLSX, data_only=True, read_only=True)
    zs = {}
    for row in wb["Species MINTEQ"].iter_rows(min_row=2, values_only=True):
        zs.setdefault(row[0], set()).add(row[16])
    bad = []
    for s in built.species:
        if s["source"] != "planilha:Species MINTEQ" or s["kind"] not in ("ABB", "complex"):
            continue
        zz = sum(v * z[j] for j, v in s["nu"] if j != SOLVENT)
        if not any(x is not None and abs(zz - x) < 1e-9 for x in zs.get(s["name"], {None})):
            bad.append(s["name"])
    assert len(bad) <= 12, bad[:20]   # nomes repetidos na base com estequiometrias diferentes


@pytest.fixture(scope="module")
def client():
    if not os.environ.get("DB_PATH"):
        pytest.skip("DB_PATH não definido")
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def _code(client, name):
    return next(c["code"] for c in client.get("/api/components").json()["items"] if c["name"].strip() == name)


def test_api_calcite_precipitates(client):
    ca, co3 = _code(client, "Ca(2+)"), _code(client, "carbonate")
    r = client.post("/api/speciate", json={"totals": {ca: 1e-2, co3: 1e-2}, "activity": "davies"})
    assert r.status_code == 200
    j = r.json()
    sat = {s["name"]: s for s in j["saturation"]}
    assert sat["CaCO3 — Calcite"]["SI"] == pytest.approx(0, abs=1e-8)
    assert sat["CaCO3 — Calcite"]["m"] > 0 and sat["CaCO3 — Aragonite"]["SI"] < 0
    assert sat["CaCO3 — Aragonite"]["m"] == 0


def test_api_solid_mode(client):
    ag, cl = _code(client, "Ag (I)"), _code(client, "chloride")
    body = {"totals": {ag: 1e-3, cl: 1e-3}}
    s0 = client.post("/api/speciate", json=body).json()
    ks = client.post("/api/speciate", json={**body, "solid_mode": "Ks"}).json()
    assert {s["kind"] for s in s0["saturation"] if s["m"] > 0} == {"S0"}
    assert {s["kind"] for s in ks["saturation"] if s["m"] > 0} == {"Ks"}
    assert math.log10(s0["free"][ag]) == pytest.approx(math.log10(ks["free"][ag]), abs=0.02)


def test_api_db_ion_sizes_change_dh(client):
    ca, cl = _code(client, "Ca(2+)"), _code(client, "chloride")
    body = {"totals": {ca: 0.01, cl: 0.02}, "activity": "dh_ext"}
    a = client.post("/api/speciate", json=body).json()
    b = client.post("/api/speciate", json={**body, "db_ion_sizes": False}).json()
    assert a["log_gamma"][ca] != pytest.approx(b["log_gamma"][ca], abs=1e-6)
    # å(Ca2+) = 6 Å na base: log γ = −A·4·√I/(1 + B·6·√I)
    I = a["ionic_strength"]
    ref = -engine.DH_A * 4 * math.sqrt(I) / (1 + engine.DH_B * 6 * math.sqrt(I))
    assert a["log_gamma"][ca] == pytest.approx(ref, abs=1e-9)
