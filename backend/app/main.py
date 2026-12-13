"""API de especiação. O front-end (frontend/) consome estes endpoints via /api/ (nginx)."""
from __future__ import annotations

from typing import Literal

import json
import math
import sqlite3

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import engine
from .db import all_species, component_charges, connect, db_path, list_categories, list_components
from .importer import import_status_path
from .engine import DAVIES_B, DH_ION_SIZE, PROTON, SOLVENT, ActivityModel

APP_VERSION = "2.0.0-dev"   # mesma versão do pacote zip e de FRONT_VERSION em frontend/app.js
app = FastAPI(title="Especiação API", version=APP_VERSION)

VALID_KINDS = {"ABB", "complex", "S0"}
DEFAULT_KINDS = ["ABB", "complex", "S0"]


class ActivityOptions(BaseModel):
    """Opções de atividade, comuns a todos os cálculos."""
    activity: Literal["ideal", "dh_ext", "davies"] = "ideal"  # dh_ext = Debye–Hückel estendida
    ion_size: float = Field(DH_ION_SIZE, gt=0, le=20)  # å padrão (Å)
    ion_sizes: dict[str, float] | None = None          # å por código de componente/espécie
    ionic_strength: float | None = Field(None, ge=0)   # I fixa (meio iônico); None = calculada
    exclude: list[str] | None = None                    # códigos de espécies excluídas do cálculo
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


def _select(totals: dict[str, float], kinds: list[str], codes: list[str] | None = None,
            exclude: list[str] | None = None):
    """Espécies do cálculo. `exclude`: espécies que o usuário retirou (c_i = 0). Um S0 cuja
    espécie aquosa alvo foi excluída também sai, pois não há mais o que limitar."""
    allowed = set(totals) | {PROTON}
    sp = engine.select_species(all_species(), allowed, kinds=kinds, codes=codes)
    if exclude:
        ex = set(exclude)
        sp = [s for s in sp if s.code not in ex and (s.cap_of is None or s.cap_of not in ex)]
    return sp


def _activity(req: ActivityOptions) -> ActivityModel:
    if req.activity == "ideal":
        # γ = 1; as cargas servem só para informar I = ½ Σ c z²
        return ActivityModel(charges=component_charges())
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


def _log_activities(r) -> dict:
    """log10 a_j dos componentes livres (água: a = 1)."""
    out = {SOLVENT: 0.0}
    for j, x in r.free.items():
        if x > 0:
            out[j] = math.log10(x) + r.log_gamma.get(j, 0.0)
    return out


def _saturation(sp, r, r_noprec=None) -> list[dict]:
    """Saturação dos sólidos possíveis (todos os S0 do sistema), pela solubilidade intrínseca.

    Para o sólido s, cuja espécie dissolvida pouco solúvel (alvo) tem solubilidade intrínseca S0:
        IAP = a(alvo) / S0          →  log IAP = log a(alvo) − log S0
    IAP < 1 subsaturado; IAP = 1 saturado (sólido presente); IAP > 1 supersaturado.
    a(alvo) = γ_alvo·c_alvo; com a(alvo) = β_ef·Π a_j^ν, equivale a Π a_j^ν / (S0/β_ef).
    `r_noprec`: mesma condição sem nenhum sólido (solução hipotética antes de precipitar).
    """
    by_code = {s.code: s for s in sp}
    def log_a(res, code):
        if res is None:
            return None
        c = res.species.get(code)
        if not c or c <= 0:
            return None
        return math.log10(c) + res.log_gamma.get(code, 0.0)
    out = []
    for s in sp:
        if s.kind != "S0" or s.cap_of not in by_code:
            continue
        tgt = by_code[s.cap_of]
        la = log_a(r, tgt.code)
        la0 = log_a(r_noprec, tgt.code) if r_noprec else la
        out.append({
            "code": s.code, "name": s.name, "target": tgt.name,
            "nu": [list(p) for p in s.nu],
            "log_S0": s.log_beta,
            "log_a_target": la,
            "log_IAP": None if la is None else la - s.log_beta,
            "log_a_target_noprec": la0,
            "log_IAP_noprec": None if la0 is None else la0 - s.log_beta,
            "m": r.solids.get(s.code, 0.0),
        })
    return out


@app.post("/api/speciate")
def api_speciate(req: SpeciateRequest):
    _check_kinds(req.kinds)
    totals = _totals(req.totals)
    if not totals and req.fixed_ph is None:
        raise HTTPException(422, "informe ao menos um total ou um pH fixo")
    sp = _select(totals, req.kinds, req.species_codes, req.exclude)
    fixed = {PROTON: 10.0 ** (-req.fixed_ph)} if req.fixed_ph is not None else None
    act = _activity(req)
    r = _run(lambda: engine.solve(sp, totals, fixed=fixed, activity=act))
    r0 = None
    if r.solids:   # mesma condição sem sólidos: quanto a solução estaria supersaturada
        sp0 = [s for s in sp if s.kind != "S0"]
        try:
            r0 = engine.solve(sp0, totals, fixed=fixed, activity=act)
        except (ValueError, RuntimeError):
            r0 = None
    return {
        "saturation": _saturation(sp, r, r0),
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


def _components_all() -> list[dict]:
    conn = connect()
    try:
        return list_components(conn, None)
    finally:
        conn.close()


@app.post("/api/matrices")
def api_matrices(req: SpeciateRequest):
    """Matrizes de entrada do cálculo para a condição informada (mesmo corpo de /api/speciate).
    Lista todas as espécies possíveis, marcando as excluídas (`excluded`), para que a página
    de matrizes permita selecioná-las."""
    _check_kinds(req.kinds)
    totals = _totals(req.totals)
    sp = _select(totals, req.kinds, req.species_codes)
    ex = set(req.exclude or [])
    charges = component_charges()
    comp_names = {c["code"]: c["name"] for c in _components_all()}
    comps = sorted({j for s in sp for j, _ in s.nu} | set(totals) | {PROTON},
                   key=lambda j: (j == SOLVENT, j))
    fixed = {PROTON} if req.fixed_ph is not None else set()

    def z_of(s):
        return sum(nu * charges.get(j, 0) for j, nu in s.nu if j != SOLVENT)

    aq = [s for s in sp if s.kind != "S0"]
    caps = [s for s in sp if s.kind == "S0"]
    by_code = {s.code: s for s in sp}
    return {
        "components": [{
            "code": j, "name": comp_names.get(j, j), "z": charges.get(j),
            "total": None if j == SOLVENT else (None if j in fixed else totals.get(j, 0.0)),
            "role": "solvente (a = 1)" if j == SOLVENT else ("fixo (pH)" if j in fixed else "incógnita"),
        } for j in comps],
        "species": [{
            "code": s.code, "name": s.name, "kind": s.kind, "z": z_of(s),
            "log_beta": s.log_beta, "water_ref": bool(s.water_ref),
            "log_beta_ef": engine.effective_log_beta(s), "nu": dict(s.nu),
            "excluded": s.code in ex,
        } for s in aq],
        "solids": [{
            "code": s.code, "name": s.name, "target": by_code[s.cap_of].name if s.cap_of in by_code else None,
            "log_S0": s.log_beta, "nu": dict(s.nu), "cap_of": s.cap_of,
            "excluded": s.code in ex, "target_excluded": s.cap_of in ex,
        } for s in caps],
        "excluded": [{"code": c, "name": (by_code.get(c).name if c in by_code else c)} for c in (req.exclude or [])],
        "kinds": req.kinds,
        "activity_model": req.activity,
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
    sp = _select(totals, req.kinds, exclude=req.exclude)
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
    sp = _select(totals, req.kinds, exclude=req.exclude)
    fixed = {PROTON: 10.0 ** (-req.fixed_ph)} if req.fixed_ph is not None else None
    act = _activity(req)
    res = _run(lambda: engine.monte_carlo(sp, totals, fixed=fixed, sd=req.sd, n=req.n, seed=req.seed,
                                          activity=act))
    res["activity_model"] = act.model
    res["names"] = _names(sp)
    return res
