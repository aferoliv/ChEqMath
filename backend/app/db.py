"""Acesso de leitura ao banco de especiação (SQLite; gerado por app/importer.py).

Este módulo não lê a planilha: só consulta o banco e devolve objetos Species para o motor.
"""
from __future__ import annotations

import os
import sqlite3
from functools import lru_cache
from pathlib import Path

from .engine import Species

REPO = Path(__file__).resolve().parents[2]


def db_path() -> Path:
    return Path(os.environ.get("DB_PATH", str(REPO / "data" / "speciation.sqlite")))


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = path or db_path()
    if not p.exists():
        raise FileNotFoundError(f"banco não encontrado: {p}. Rode: python -m app.importer")
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    return conn


def list_categories(conn: sqlite3.Connection) -> list[str]:
    rows = conn.execute("SELECT DISTINCT category FROM component_categories ORDER BY category").fetchall()
    return [r["category"] for r in rows]


def list_components(conn: sqlite3.Connection, categories: list[str] | None = None) -> list[dict]:
    """Componentes em ordem alfabética, sem repetição.

    categories=None ou vazio: todos. Caso contrário: união das categorias escolhidas
    (um componente com várias categorias aparece uma única vez).
    """
    if not categories:
        rows = conn.execute(
            "SELECT code, name, is_solvent, charge_max, charge, smiles, smiles_form FROM components ORDER BY name COLLATE NOCASE"
        ).fetchall()
    else:
        marks = ",".join("?" for _ in categories)
        rows = conn.execute(
            f"SELECT DISTINCT c.code, c.name, c.is_solvent, c.charge_max, c.charge, c.smiles, c.smiles_form FROM components c "
            f"JOIN component_categories cc ON cc.comp_code = c.code "
            f"WHERE cc.category IN ({marks}) ORDER BY c.name COLLATE NOCASE",
            categories,
        ).fetchall()
    return [dict(r) for r in rows]


def load_species(conn: sqlite3.Connection) -> list[Species]:
    stoich: dict[str, list] = {}
    for r in conn.execute("SELECT species_code, comp_code, nu FROM stoich"):
        nu = float(r["nu"])
        stoich.setdefault(r["species_code"], []).append((r["comp_code"], int(nu) if nu.is_integer() else nu))
    # sólidos com nome de mineral (base MINTEQ) ganham a fórmula na frente: "PbS — Galena"
    from .formula import component_groups, display_name, solid_formula
    groups = component_groups([dict(c) for c in conn.execute("SELECT code, smiles, charge FROM components")])
    out = []
    for r in conn.execute("SELECT code, name, kind, log_beta, cap_of, water_ref FROM species ORDER BY code"):
        name = r["name"]
        if r["kind"] in ("Ks", "S0"):
            name = display_name(name, solid_formula(stoich.get(r["code"], []), groups))
        out.append(
            Species(
                code=r["code"],
                name=name,
                kind=r["kind"],
                log_beta=float(r["log_beta"]),
                nu=tuple(stoich.get(r["code"], [])),
                cap_of=r["cap_of"],
                water_ref=bool(r["water_ref"]),
            )
        )
    return out


@lru_cache(maxsize=1)
def all_species() -> tuple:
    conn = connect()
    try:
        return tuple(load_species(conn))
    finally:
        conn.close()


@lru_cache(maxsize=1)
def component_charges() -> dict:
    """{código do componente: z} (só componentes com carga conhecida)."""
    conn = connect()
    try:
        rows = conn.execute("SELECT code, charge FROM components WHERE charge IS NOT NULL").fetchall()
        return {r["code"]: (int(r["charge"]) if float(r["charge"]).is_integer() else float(r["charge"]))
                for r in rows}
    finally:
        conn.close()


@lru_cache(maxsize=1)
def db_ion_sizes() -> dict:
    """{código de componente ou espécie: å (Å)} da base (só valores > 0)."""
    conn = connect()
    try:
        out = {r["code"]: float(r["ion_size"]) for r in
               conn.execute("SELECT code, ion_size FROM components WHERE ion_size > 0")}
        out.update({r["code"]: float(r["ion_size"]) for r in
                    conn.execute("SELECT code, ion_size FROM species WHERE ion_size > 0")})
        return out
    finally:
        conn.close()


@lru_cache(maxsize=1)
def species_meta() -> dict:
    """{código da espécie: {ion_size, delta_h, ref_logk, minteq_id, source, log_beta_raw}} (informativo)."""
    conn = connect()
    try:
        return {r["code"]: dict(r) for r in conn.execute(
            "SELECT code, ion_size, delta_h, ref_logk, minteq_id, source, log_beta_raw, smiles FROM species")}
    finally:
        conn.close()


@lru_cache(maxsize=1)
def species_thermo() -> dict:
    """v3 — {código: {'delta_h': ΔrH° no sentido de log_beta (kJ/mol), 'analytic': (A..G), 'analytic_sign'}}.

    O banco guarda ΔrH° no sentido da coluna log K da planilha; para Ks essa coluna é a dissolução e
    log_beta = −log Ks (formação do sólido), então o ΔrH° de formação é −ΔrH°(dissolução)."""
    conn = connect()
    try:
        out = {}
        for r in conn.execute("SELECT code, kind, delta_h FROM species WHERE delta_h IS NOT NULL"):
            out[r["code"]] = {"delta_h": -float(r["delta_h"]) if r["kind"] == "Ks" else float(r["delta_h"])}
        try:
            rows = conn.execute("SELECT * FROM species_analytic").fetchall()
        except sqlite3.OperationalError:   # banco gerado antes da v3
            rows = []
        for r in rows:
            d = out.setdefault(r["species_code"], {})
            d["analytic"] = (r["a"], r["b"], r["c"], r["d"], r["e"], r["f"], r["g"])
            d["analytic_sign"] = int(r["sign"])
        return out
    finally:
        conn.close()
