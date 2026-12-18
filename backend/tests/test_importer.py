"""Testes do importador: a planilha vira componentes, espécies e estequiometria consistentes."""
from pathlib import Path

import pytest

from app.engine import PROTON, SOLVENT
from app.importer import build, write_db

XLSX = Path(__file__).resolve().parents[2] / "data" / "componentes_e_especies_ChEq_Math.xlsx"


@pytest.fixture(scope="module")
def built():
    return build(XLSX)


def test_counts(built):
    assert len(built.components) >= 93   # cresce conforme a planilha
    assert sum(1 for c in built.components if c["is_solvent"]) == 1
    assert len({c["code"] for c in built.components}) == len(built.components)


def test_species_ids_unique(built):
    codes = [s["code"] for s in built.species]
    assert len(codes) == len(set(codes))


def test_hydroxide_value_loaded_as_in_sheet(built):
    # Constante usada como está na planilha (coluna log K). Erro é corrigido na planilha.
    oh = next(s for s in built.species if dict(s["nu"]) == {"0001": 1, "0002": -1})   # OH⁻
    assert oh["log_beta"] == pytest.approx(oh["log_beta_raw"])
    assert oh["log_beta"] == pytest.approx(-15.75, abs=0.01)


def test_cadmium_series_loaded_as_in_sheet(built):
    # Coluna log K da planilha (com água incorporada): Cd(OH)2 = -23,84 (a_água = 1 → -20,35)
    rec = next(s for s in built.species if s["name"] == "Cd(OH)2(0)" and s["kind"] == "ABB")
    assert rec["log_beta"] == pytest.approx(-23.84, abs=0.01)
    # série cumulativa (log β_n decresce com n): sem alerta de hidrólise
    assert not any("série de hidrólise" in msg for _, msg in built.log)


def test_comma_decimal_parsed(built):
    s0 = next(s for s in built.species if s["kind"] == "S0")
    assert s0["log_beta"] == pytest.approx(-6.7)


def test_s0_links_to_neutral_aqueous_species(built):
    s0 = next(s for s in built.species if s["kind"] == "S0")
    target = next(s for s in built.species if s["code"] == s0["cap_of"])
    assert target["kind"] != "S0"
    assert target["name"] == "Cd(OH)2(0)"
    assert dict(target["nu"]) == dict(s0["nu"])


def test_acetic_acid_not_duplicated(built):
    hits = [s for s in built.species if dict(s["nu"]) == {"0003": 1, PROTON: 1}]
    assert len(hits) == 1
    assert hits[0]["source"] == "planilha:Species"


def test_pka_sheet_not_used(built):
    # A aba pKa é apenas de apoio: nenhuma espécie é gerada a partir dela.
    assert all(s["source"] in ("planilha:Species", "planilha:Species MINTEQ") for s in built.species)


def test_all_stoich_codes_exist(built):
    comp_codes = {c["code"] for c in built.components}
    for s in built.species:
        for j, _ in s["nu"]:
            assert j in comp_codes, f"{s['name']} usa componente desconhecido {j}"


def test_water_has_no_species_row_of_its_own(built):
    assert all(s["code"] != SOLVENT for s in built.species)


def test_write_db_roundtrip(built, tmp_path):
    db = tmp_path / "t.sqlite"
    write_db(built, db)
    import sqlite3

    conn = sqlite3.connect(db)
    n_sp = conn.execute("SELECT COUNT(*) FROM species").fetchone()[0]
    n_st = conn.execute("SELECT COUNT(*) FROM stoich").fetchone()[0]
    conn.close()
    assert n_sp == len(built.species)
    assert n_st == sum(len(s["nu"]) for s in built.species)


# --- carga dos componentes: coluna B = carga máxima do sistema ----------------------

@pytest.mark.parametrize("txt, z", [
    ("2+", 2), ("+", 1), ("-", -1), ("3-", -3), ("+2", 2), ("-1", -1), ("0", 0),
    ("−", -1), (" 2 + ", 2), (2.0, 2), (-1, -1), (None, None), ("", None),
])
def test_parse_charge(txt, z):
    from app.importer import _parse_charge
    assert _parse_charge(txt) == z


@pytest.mark.parametrize("bad", ["2+-", "+-", "abc", "1.5", 1.5])
def test_parse_charge_invalid(bad):
    from app.importer import _parse_charge
    with pytest.raises(ValueError):
        _parse_charge(bad)


def test_charge_from_charge_column(tmp_path):
    """Coluna de carga máxima (achada pelo cabeçalho) = carga da espécie totalmente protonada;
    z = q_max − n_H."""
    import openpyxl
    from app.importer import _component_columns
    wb = openpyxl.load_workbook(XLSX)
    ws = next(w for w in wb.worksheets if w.title.lower().startswith("components"))
    col = _component_columns([c.value for c in ws[1]])
    assert col["charge"] is not None
    qcol = {"0019": "2+", "0038": "+", "0003": "0", "0030": "+", "0044": "0", "0029": "2+",
            "0002": "+", "0001": "0"}
    for row in ws.iter_rows(min_row=2):
        code = row[col["code"]].value
        if code is not None and str(code).strip() in qcol:
            row[col["charge"]].value = qcol[str(code).strip()]
    path = tmp_path / "plan.xlsx"
    wb.save(path)
    b = build(path)
    z = {c["code"]: c["charge"] for c in b.components}
    assert z["0019"] == 2      # Cd(II): metal → z = q_max
    assert z["0038"] == -1     # glicina: +1 − 2 pKa
    assert z["0003"] == -1     # acetato: 0 − 1
    assert z["0030"] == 0      # etanolamina: +1 − 1
    assert z["0044"] == -1     # fluoreto: HF (aq) da base MINTEQ → 0 − 1
    assert z["0029"] == -4     # EDTA: +2 − 6
    assert z[PROTON] == 1 and z[SOLVENT] == 0


def test_component_columns_by_header():
    from app.importer import _component_columns
    new = ["Components", "Maximum Electrical Charge", "SMILES", "code", "category 1", "category 2", "category 3"]
    none = {"size": None, "minteq": None, "smiles": None, "smiles_form": None}
    assert _component_columns(new) == {"name": 0, "charge": 1, "code": 3, "cats": [4, 5, 6], **{**none, "smiles": 2}}
    old = ["Components", "SMILES", "code", "category 1", "category 2", "category 3"]
    assert _component_columns(old) == {"name": 0, "charge": None, "code": 2, "cats": [3, 4, 5], **{**none, "smiles": 1}}
    v2 = new + ["å (Å)", "b (Truesdell–Jones)", "MM (g/mol)", "MINTEQ ID"]
    assert _component_columns(v2) == {"name": 0, "charge": 1, "code": 3, "cats": [4, 5, 6],
                                      "size": 7, "minteq": 10, "smiles": 2, "smiles_form": None}


@pytest.mark.parametrize("txt, kind", [("ABB", "ABB"), ("abb", "ABB"), ("complex", "complex"),
                                       ("Complexo", "complex"), ("S0", "S0"), ("So", "S0"),
                                       ("s0 ", "S0"), ("xyz", None)])
def test_norm_kind(txt, kind):
    from app.importer import _norm_kind
    assert _norm_kind(txt) == kind


# --- mensagens de erro da importação ------------------------------------------------

def _status(db):
    import json
    from app.importer import import_status_path
    return json.loads(import_status_path(db).read_text(encoding="utf-8"))


def test_main_missing_file_does_not_crash(tmp_path):
    from app.importer import main
    db = tmp_path / "speciation.sqlite"
    assert main(["--xlsx", str(tmp_path / "nao_existe.xlsx"), "--db", str(db)]) == 0
    st = _status(db)
    assert st["ok"] is False and "não encontrada" in st["fatal"]
    assert main(["--xlsx", str(tmp_path / "nao_existe.xlsx"), "--db", str(db), "--strict"]) == 1


def test_main_missing_sheet_lists_sheets(tmp_path):
    import openpyxl
    from app.importer import main
    wb = openpyxl.load_workbook(XLSX)
    ws = next(w for w in wb.worksheets if w.title.lower() == "species")
    ws.title = "Especies"
    path = tmp_path / "plan.xlsx"
    wb.save(path)
    db = tmp_path / "speciation.sqlite"
    main(["--xlsx", str(path), "--db", str(db)])
    st = _status(db)
    assert st["ok"] is False
    assert "species" in st["fatal"] and "Especies" in st["fatal"]   # mostra as abas existentes


def test_main_not_xlsx(tmp_path):
    from app.importer import main
    path = tmp_path / "plan.xlsx"
    path.write_text("não sou uma planilha")
    db = tmp_path / "speciation.sqlite"
    main(["--xlsx", str(path), "--db", str(db)])
    assert "não é um .xlsx válido" in _status(db)["fatal"]


def test_failed_import_keeps_previous_db(tmp_path):
    from app.importer import main
    db = tmp_path / "speciation.sqlite"
    main(["--xlsx", str(XLSX), "--db", str(db)])
    assert db.exists() and _status(db)["ok"] is True
    size = db.stat().st_size
    main(["--xlsx", str(tmp_path / "nao_existe.xlsx"), "--db", str(db)])
    assert db.exists() and db.stat().st_size == size


def test_unknown_component_in_species_is_reported(tmp_path):
    import openpyxl
    wb = openpyxl.load_workbook(XLSX, data_only=True)  # mantém os valores das fórmulas
    ws = next(w for w in wb.worksheets if w.title.lower().startswith("species"))
    # 1ª linha cujo 1º componente tem coeficiente ≠ 0 (ν = 0 é descartado antes da checagem)
    row = next(r for r in ws.iter_rows(min_row=3) if r[0].value and r[2].value and r[6].value)
    row[2].value = "9999"
    path = tmp_path / "plan.xlsx"
    wb.save(path)
    b = build(path)
    assert any(lvl == "erro" and "9999" in msg and "não existe" in msg for lvl, msg in b.log)
    assert all("9999" not in dict(s["nu"]) for s in b.species)


def test_zero_coefficient_is_dropped(tmp_path):
    """ν = 0 (ex.: água com coeficiente 0 no amônio) não derruba a importação."""
    import openpyxl
    wb = openpyxl.load_workbook(XLSX, data_only=True)
    ws = next(w for w in wb.worksheets if w.title.lower().startswith("species"))
    row = next(r for r in ws.iter_rows(min_row=3) if r[0].value and r[2].value and r[4].value is None)
    row[4].value, row[8].value = "0001", 0          # 3º componente: água com ν = 0
    path = tmp_path / "plan.xlsx"
    wb.save(path)
    b = build(path)
    assert any(lvl == "info" and "coeficiente 0" in msg for lvl, msg in b.log)
    assert all(nu != 0 for s in b.species for _, nu in s["nu"])
    from app.importer import write_db
    write_db(b, tmp_path / "s.sqlite")                 # não viola o CHECK nu <> 0


def test_hydrolysis_alert_only_when_not_cumulative():
    from app.importer import Built, _hydrolysis_series_alert
    W, H, M = "0001", "0002", "0019"
    def recs(vals):
        return [dict(kind="ABB", name=f"M(OH){n}", nu=((M, 1), (H, -n), (W, n)), log_beta=v)
                for n, v in vals]
    b = Built()
    _hydrolysis_series_alert(recs([(1, -11.8), (2, -23.8), (3, -38.5), (4, -54.3)]), b)
    assert not b.log                                    # cumulativas: sem mensagem
    _hydrolysis_series_alert(recs([(1, -10.1), (2, -10.3), (3, -9.9)]), b)
    assert b.log and "não decresce" in b.log[0][1]      # parece stepwise


def test_s0_linked_by_stoichiometry_with_s_suffix(tmp_path):
    """'AgCl(0)(s)' liga-se a 'AgCl(0)' pela estequiometria (sufixo '(s)' ignorado)."""
    from app.importer import Built
    b = build(XLSX)
    names = {s["name"]: s for s in b.species}
    for s in b.species:
        if s["kind"] == "S0":
            tgt = next(a for a in b.species if a["code"] == s["cap_of"])
            assert dict(tgt["nu"]) == dict(s["nu"]) and tgt["kind"] != "S0"


def test_smiles_imported(built):
    c = {x["code"]: x for x in built.components}
    assert c["0038"]["smiles"] == "NCC(=O)O"      # glicina
    assert c["0017"]["smiles"] == "[Ca+2]"
    assert c["0038"]["smiles_form"] == "NCC(=O)[O-]"   # glicinato (z = −1)


def test_species_smiles_imported(built):
    sp = {s["name"]: s for s in built.species}
    assert sp["ammonium"]["smiles"] == "[NH4+]"
    assert sp["H2PO4(-)"]["smiles"] == "O=P([O-])(O)O"
