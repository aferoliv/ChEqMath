"""API de especiação. O front-end (frontend/) consome estes endpoints via /api/ (nginx)."""
from __future__ import annotations

from typing import Literal

import json
import sqlite3

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import engine
from .db import all_species, component_charges, connect, db_path, list_categories, list_components
from .importer import import_status_path
from .engine import DAVIES_B, DH_ION_SIZE, PROTON, SOLVENT, ActivityModel

APP_VERSION = "0.4.7"   # mesma versão do pacote zip e de FRONT_VERSION em frontend/app.js
app = FastAPI(title="Especiação API", version=APP_VERSION)

VALID_KINDS = {"ABB", "complex", "S0"}
DEFAULT_KINDS = ["ABB", "complex", "S0"]


class ActivityOptions(BaseModel):
    """Opções de atividade, comuns a todos os cálculos."""
    activity: Literal["ideal", "dh_ext", "davies"] = "ideal"  # dh_ext = Debye–Hückel estendida
    ion_size: float = Field(DH_ION_SIZE, gt=0, le=20)  # å padrão (Å)
    ion_sizes: dict[str, float] | None = None          # å por código de componente/espécie
    ionic_strength: float | None = Field(None, ge=0)   # I fixa (meio iônico); None = calculada
    davies_b: float = Field(DAVIES_B, ge=0, le=1)      # termo linear de Davies (0,3; 0,2 em 1938)


class SpeciateRequest(ActivityOptions):
    totals: dict[str, float]              # mol L⁻¹; H+ (0002) pode ser negativo
    kinds: list[str] = DEFAULT_KINDS
    species_codes: list[str] | None = None
    fixed_ph: float | None = None         # se informado, H+ é fixado pelo pH


class CurveRequest(ActivityOptions):
    totals: dict[str, float]              # ligantes/metais (sem H+)
    kinds: list[str] = DEFAULT_KINDS
    ph_min: float = 0.0
    ph_max: float = 14.0
    ph_points: int = Field(281, ge=2, le=2001)
    ref: str | None = None                # componente de referência para as frações


class MCRequest(ActivityOptions):
    totals: dict[str, float]
    kinds: list[str] = DEFAULT_KINDS
    fixed_ph: float | None = None
    sd: float = Field(0.05, ge=0.0)       # desvio-padrão de log β (unidades de log10)
    n: int = Field(300, ge=10, le=5000)
    seed: int = 0


def _check_kinds(kinds: list[str]) -> list[str]:
    bad = set(kinds) - VALID_KINDS
    if bad:
        raise HTTPException(422, f"tipos de equilíbrio inválidos: {sorted(bad)}")
    return kinds


def _totals(raw: dict[str, float]) -> dict[str, float]:
    """Descarta totais nulos e a água (solvente)."""
    return {k: float(v) for k, v in raw.items() if k != SOLVENT and float(v) != 0.0}


def _select(totals: dict[str, float], kinds: list[str], codes: list[str] | None = None):
    allowed = set(totals) | {PROTON}
    return engine.select_species(all_species(), allowed, kinds=kinds, codes=codes)


def _activity(req: ActivityOptions) -> ActivityModel:
    if req.activity == "ideal":
        return ActivityModel()
    return ActivityModel(
        model=req.activity,
        charges=component_charges(),
        davies_b=req.davies_b,
        ion_size=req.ion_size,
        ion_sizes=dict(req.ion_sizes or {}),
        ionic_strength=req.ionic_strength,
    )


def _names(species) -> dict[str, str]:
    return {s.code: s.name for s in species}


def _run(fn):
    try:
        return fn()
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(422, str(exc))


def _import_status() -> dict:
    p = import_status_path(db_path())
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"ok": None, "fatal": None, "errors": [], "n_alerts": 0}


@app.exception_handler(FileNotFoundError)
@app.exception_handler(sqlite3.Error)
async def _db_unavailable(request: Request, exc: Exception):
    """Banco ausente ou ilegível: devolve o motivo da importação, em vez de erro 500."""
    st = _import_status()
    if st.get("fatal"):
        msg = (f"a planilha de dados não pôde ser importada: {st['fatal']}. "
               f"O que fazer: {st.get('hint')}.")
    else:
        msg = f"banco de dados indisponível ({exc}). Reconstrua a imagem (atualizar_docker.bat, opção [1])."
    return JSONResponse(status_code=503, content={"detail": msg})


@app.get("/api/import-status")
def api_import_status():
    """Resultado da última importação da planilha (erros fatais, erros por linha, nº de alertas)."""
    return _import_status()


@app.get("/api/import-log")
def api_import_log(level: str | None = None):
    """Log completo da importação (tabela import_log), para o console do navegador.
    level: filtra por nível (erro, alerta, info)."""
    conn = connect()
    try:
        sql, args = "SELECT level, message FROM import_log", ()
        if level:
            sql, args = sql + " WHERE level = ?", (level,)
        rows = conn.execute(sql + " ORDER BY id", args).fetchall()
    finally:
        conn.close()
    return {"items": [{"level": r["level"], "message": r["message"]} for r in rows]}


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/version")
def api_version():
    return {"version": APP_VERSION}


@app.get("/api/categories")
def api_categories():
    conn = connect()
    try:
        return {"items": list_categories(conn)}
    finally:
        conn.close()


@app.get("/api/components")
def api_components(categories: list[str] = Query(default=[])):
    """Componentes filtrados pela união das categorias (sem parâmetro: todos).
    O valor '__all__' equivale a sem filtro."""
    cats = [c for c in categories if c and c != "__all__"]
    conn = connect()
    try:
        return {"items": list_components(conn, cats or None)}
    finally:
        conn.close()


@app.get("/api/species")
def api_species(kinds: str = ",".join(DEFAULT_KINDS)):
    ks = _check_kinds(kinds.split(","))
    items = [
        {"code": s.code, "name": s.name, "kind": s.kind, "log_beta": s.log_beta,
         "nu": [list(p) for p in s.nu], "cap_of": s.cap_of}
        for s in all_species() if s.kind in ks
    ]
    return {"items": items}


@app.post("/api/speciate")
def api_speciate(req: SpeciateRequest):
    _check_kinds(req.kinds)
    totals = _totals(req.totals)
    if not totals and req.fixed_ph is None:
        raise HTTPException(422, "informe ao menos um total ou um pH fixo")
    sp = _select(totals, req.kinds, req.species_codes)
    fixed = {PROTON: 10.0 ** (-req.fixed_ph)} if req.fixed_ph is not None else None
    act = _activity(req)
    r = _run(lambda: engine.solve(sp, totals, fixed=fixed, activity=act))
    return {
        "ph": r.ph,
        "free": r.free,
        "species": r.species,
        "solids": r.solids,
        "implied_totals": r.implied_totals,
        "fractions": r.fractions,
        "residual": r.residual,
        "iterations": r.iterations,
        "converged": r.converged,
        "message": r.message,
        "active_caps": r.active_caps,
        "activity_model": r.activity_model,
        "ionic_strength": r.ionic_strength,
        "log_gamma": r.log_gamma,
        "I_iterations": r.I_iterations,
        "warnings": r.warnings,
        "names": _names(sp),
    }


@app.post("/api/curve")
def api_curve(req: CurveRequest):
    _check_kinds(req.kinds)
    totals = {k: v for k, v in _totals(req.totals).items() if k != PROTON}
    if not totals:
        raise HTTPException(422, "informe ao menos um total de ligante ou metal")
    ref = req.ref or next(iter(totals))
    if ref not in totals:
        raise HTTPException(422, f"referência {ref} não está entre os totais informados")
    sp = _select(totals, req.kinds)
    ph_values = [req.ph_min + i * (req.ph_max - req.ph_min) / (req.ph_points - 1)
                 for i in range(req.ph_points)]
    act = _activity(req)
    data = _run(lambda: engine.ph_curve(sp, totals, ph_values, ref=ref, activity=act))
    data["activity_model"] = act.model
    data["names"] = _names(sp)
    return data


@app.post("/api/mc")
def api_mc(req: MCRequest):
    _check_kinds(req.kinds)
    totals = _totals(req.totals)
    if not totals and req.fixed_ph is None:
        raise HTTPException(422, "informe ao menos um total ou um pH fixo")
    sp = _select(totals, req.kinds)
    fixed = {PROTON: 10.0 ** (-req.fixed_ph)} if req.fixed_ph is not None else None
    act = _activity(req)
    res = _run(lambda: engine.monte_carlo(sp, totals, fixed=fixed, sd=req.sd, n=req.n, seed=req.seed,
                                          activity=act))
    res["activity_model"] = act.model
    res["names"] = _names(sp)
    return res
