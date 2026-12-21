"""v3 — temperatura: propriedades da água, log K(T) e API."""
import math

import pytest
from fastapi.testclient import TestClient

from app import thermo
from app.main import app

client = TestClient(app)


def test_pkw_bandura_lvov():
    # Bandura & Lvov (2006), Tab. 3, curva de saturação: 14,946 (0 °C); 13,995 (25 °C); 13,264 (50 °C)
    assert thermo.pkw(0) == pytest.approx(14.946, abs=0.005)
    assert thermo.pkw(25) == pytest.approx(13.995, abs=0.005)
    assert thermo.pkw(50) == pytest.approx(13.264, abs=0.01)


def test_water_density_and_dh():
    assert thermo.water_density(25) == pytest.approx(0.997047, abs=2e-5)    # Kell (1975)
    A, B = thermo.dh_parameters(25, 0.5091, 0.3283)
    assert (A, B) == (pytest.approx(0.5091), pytest.approx(0.3283))
    A0, _ = thermo.dh_parameters(0, 0.5091, 0.3283)
    A60, _ = thermo.dh_parameters(60, 0.5091, 0.3283)
    assert A0 == pytest.approx(0.4883, abs=0.003)    # Truesdell & Jones (1974): 0,4883; 0,5425
    assert A60 == pytest.approx(0.5425, abs=0.003)


def test_van_t_hoff():
    from app.engine import Species
    s = Species("X", "X", "complex", 2.0, (("0003", 1), ("0002", 1)))
    d, how = thermo.log_beta_shift(s, 50.0, {"X": {"delta_h": -50.0}})
    expected = 50e3 / (thermo.R * math.log(10)) * (1 / 323.15 - 1 / 298.15)
    assert how == "van 't Hoff" and d == pytest.approx(expected)
    assert d < 0   # formação exotérmica: K diminui com T


def _water(t, **kw):
    body = {"totals": {"0002": 1e-15}, "temperature": t, **kw}
    r = client.post("/api/speciate", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_neutral_water_ph():
    assert _water(25)["ph"] == pytest.approx(7.00, abs=0.01)
    # log K(OH⁻) da planilha −14,00 deslocado por pKw(50) − pKw(25): pH neutro = 13,269/2
    assert _water(50)["ph"] == pytest.approx((14.0 - (thermo.pkw(25) - thermo.pkw(50))) / 2, abs=0.01)


def test_25C_unchanged():
    body = {"totals": {"0003": 0.01, "0002": 0.005}}
    a = client.post("/api/speciate", json=body).json()
    b = client.post("/api/speciate", json={**body, "temperature": 25}).json()
    assert a["ph"] == b["ph"] and a["species"] == b["species"]


def test_temperature_range_and_warning():
    assert client.post("/api/speciate", json={"totals": {"0003": 0.01}, "temperature": 80}).status_code == 422
    r = client.post("/api/speciate", json={"totals": {"0019": 1e-3, "0003": 0.01}, "temperature": 40}).json()
    t = r["temperature"]
    assert t["t_C"] == 40 and t["pKw"] == pytest.approx(thermo.pkw(40))
    names = {m["name"] for m in t["no_dh"]}
    assert "acetic acid" not in names                      # ΔrH° vindo da observação
    if names:
        assert any("sem ΔrH°" in w for w in r["warnings"])


def test_calcite_analytic():
    # calcita: expressão analítica (Plummer & Busenberg, 1982) → log Ks(T) diminui com T
    from app.db import all_species, species_thermo
    cal = next(s for s in all_species() if s.name.endswith("Calcite"))
    th = species_thermo()[cal.code]
    assert "analytic" in th
    d10, how = thermo.log_beta_shift(cal, 10.0, species_thermo())
    d50, _ = thermo.log_beta_shift(cal, 50.0, species_thermo())
    assert how == "expressão analítica"
    # log_beta = −log Ks: Ks diminui com T ⇒ log_beta aumenta
    assert d10 < 0 < d50


def test_charge_balance_qxcx():
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    # Ag⁺ 0,1 + SCN⁻ 0,3 (sem contraíons): falta +0,2 mol/L de carga positiva; qxcx = +0,2
    r = c.post("/api/speciate", json={"totals": {"0004": 0.1, "0138": 0.3}}).json()
    cb = r["charge_balance"]
    assert cb["electrolyte_deficit"] == pytest.approx(0.2)
    assert cb["qxcx"] == pytest.approx(0.2, rel=1e-9)
    # pH fixo: qxcx − falta = −T_H⁺ implícito (ácido forte acrescentado)
    r = c.post("/api/speciate", json={"totals": {"0003": 0.1}, "fixed_ph": 4.0}).json()
    cb = r["charge_balance"]
    assert cb["electrolyte_deficit"] == pytest.approx(0.1)          # acetato⁻ 0,1
    assert cb["qxcx"] - cb["electrolyte_deficit"] == pytest.approx(-r["implied_totals"]["0002"], rel=1e-6)


def test_solid_formulas():
    from app.db import all_species
    names = {s.name for s in all_species()}
    for n in ("CaCO3 — Calcite", "CaSO4·2H2O — Gypsum", "PbS — Galena", "SiO2 — Quartz",
              "Fe2O3 — Hematite", "Cu2(CO3)(OH)2 — Malachite", "Ca5(PO4)3(OH) — Hydroxyapatite"):
        assert n in names, n
