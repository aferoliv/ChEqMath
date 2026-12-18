"""Importa componentes_e_especies_ChEq_Math.xlsx para SQLite (executar uma vez por versão da planilha).

Regras, de acordo com Teoria.docx:
- aba 'components': nome (A) e código (C). 0001 = água (solvente).
- aba 'Species': espécies explícitas. Colunas: nome (A), tipo (B), componentes (C:E),
  coeficientes ν (G:I), log K original (K), log K (L). Usa-se a coluna 'log K' (L).
- aba 'pKa': NÃO é usada. Serve apenas de apoio ao usuário; todas as espécies vêm da aba Species.
- Espécies com mesmos componentes e coeficientes são deduplicadas (prevalece a explícita).
- Consistência de sinal: casos inconsistentes são apenas registrados como alerta.
- Carga dos componentes (z_j, para Debye–Hückel). A coluna de carga da aba components
  (cabeçalho 'Maximum Electrical Charge', ou contendo 'charge'/'carga') traz a
  CARGA MÁXIMA DO SISTEMA associado ao componente, isto é, a carga da espécie totalmente
  protonada (Cd(II): '2+'; glicina: '+', de H2Gly+; acetato: '0', de HAc). Aceita '2+',
  '+', '-', '3-', '+2', '-1', '0' ou número. Como o componente é a forma totalmente
  desprotonada:
      z_j = q_max,j − n_H,j
  com n_H,j = número de prótons ácidos do sistema = maior valor entre (a) o nº de pKa da aba
  pKa (usada só para isso) e (b) o maior k das espécies de protonação pura HₖX
  (ν = {X: 1, H+: k}) da aba Species. Metais: n_H = 0 (hidrólise envolve água), z = q_max.
  Água: 0; H+: +1.
  As colunas da aba components são localizadas pelo cabeçalho ('code', 'category …').
  Célula de carga vazia: metal pelo nome ('(II)', '(2+)') com alerta; sem isso, carga desconhecida
  (NULL) e alerta — o cálculo com Debye–Hückel recusa esse componente.

v3 — temperatura:
- espécie da aba Species sem ΔrH° herda o ΔrH° da duplicata descartada da aba Species MINTEQ;
- aba 'T analítica MINTEQ' → tabela species_analytic (ver _read_analytic).

v2 — base Visual MINTEQ:
- aba 'Species MINTEQ' (cabeçalho na linha 1; até 6 componentes): espécies aquosas (ABB/complex) e
  sólidos por produto de solubilidade (tipo 'Ks', coluna log K = log Ks de DISSOLUÇÃO; no banco
  log_beta = −log Ks, constante de formação do sólido). Coluna 'água (convenção)': 1 = a_água = 1
  (padrão MINTEQ, sem conversão); 55,6 = referida à água molar (como a aba Species).
- A aba Species (curada) prevalece: espécie da aba MINTEQ com a mesma estequiometria de uma espécie
  já lida é descartada (registro 'info').
- Coeficientes podem ser fracionários (ex.: hidratos com 2,5 H2O).
- aba components: colunas opcionais por cabeçalho 'å (Å)' (tamanho iônico para Debye–Hückel) e
  'MINTEQ ID'. A carga continua só pela regra z = q_max − n_H (coluna 'Maximum Electrical Charge').
  Componentes MINTEQ escritos como hidroxocomplexo foram passados ao aquoíon (ex.: Hg(OH)2 → Hg2+);
  ácidos fortes sem forma protonada na base (HCl, HBr, HI, HNO3, HClO4…) têm o pKa na aba pKa,
  que só conta para n_H.

Uso:
    python -m app.importer [--xlsx CAMINHO] [--db CAMINHO]
"""
from __future__ import annotations

import argparse
import os
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

from .engine import PROTON, SOLVENT

# Regra: toda constante de espécie que contém água (ν_água ≠ 0) está referida à água em 55,6 mol L⁻¹
# (ver engine.effective_log_beta). Constantes sem água não são alteradas.

METAL_RE = re.compile(r"\((I{1,3}|\d\+)\)")
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6}
CHARGE_ROMAN_RE = re.compile(r"\(\s*(VI|IV|V|I{1,3})\s*\)")
CHARGE_PLUS_RE = re.compile(r"\(\s*(\d)\s*\+\s*\)")
CHARGE_TXT_RE = re.compile(r"^([+-]?)(\d*)([+-]?)$")
SKIP_SYSTEMS = {"acid - strong", "base - strong", "test"}
ALIASES = {"acetic acid": "acetate", "hydroxilammona": "hydroxilammina"}  # nome na aba pKa -> componente
SCHEMA = Path(__file__).with_name("schema.sql")
REPO = Path(__file__).resolve().parents[2]
DEFAULT_XLSX = REPO / "data" / "componentes_e_especies_ChEq_Math.xlsx"
DEFAULT_DB = REPO / "data" / "speciation.sqlite"


def _norm(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().lower()


def _num(value):
    """Converte número da planilha; aceita vírgula decimal ('-6,7')."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _sheet(wb, prefix: str):
    for ws in wb.worksheets:
        if ws.title.strip().lower().startswith(prefix):
            return ws
    raise KeyError(f"aba cujo nome começa com '{prefix}' não encontrada na planilha "
                   f"(abas existentes: {', '.join(w.title for w in wb.worksheets)})")


def _sign_ok(nu: dict, log_beta: float) -> bool:
    """Verificação de sinal (só gera alerta).

    - hidrólise / desprotonação com água (ν_H < 0, ν_H2O > 0): log β < 0;
    - protonação pura HₖX (ν_H > 0, sem água): log β = Σ pKa > 0 — um valor negativo
      transforma o ácido em ácido forte; só é correto para ácidos muito fortes (pKa < 0).
    """
    h = nu.get(PROTON, 0)
    if h == 0:
        return True
    if nu.get(SOLVENT, 0) == 0:
        return not (h > 0 and log_beta < 0)
    return (log_beta < 0) == (h < 0)


@dataclass
class Built:
    components: list = field(default_factory=list)  # dicts: code, name, is_solvent, charge_max, charge, categories
    species: list = field(default_factory=list)     # dicts: code, name, kind, log_beta, log_beta_raw, nu, cap_of, source, note
    log: list = field(default_factory=list)         # (nível, mensagem)
    analytic: list = field(default_factory=list)    # v3: (species_code, A..G, sign, minteq_id)
    n_dh_inherited: int = 0                          # v3: curadas que herdaram ΔrH° da MINTEQ
    transformed: set = field(default_factory=set)   # v3: componentes MINTEQ reescritos (coluna 'transformação')


def _parse_charge(value):
    """'2+' → 2, '+' → 1, '-' → −1, '3-' → −3, '+2' → 2, '-1' → −1, '0' → 0, 2.0 → 2.

    Vazio → None. Texto inválido → ValueError.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if float(value) != int(value):
            raise ValueError(f"carga não inteira: {value!r}")
        return int(value)
    text = str(value).strip().replace("−", "-").replace(" ", "")
    if not text:
        return None
    m = CHARGE_TXT_RE.match(text)
    if not m or (m.group(1) and m.group(3)):
        raise ValueError(f"carga inválida: {value!r}")
    pre, digits, post = m.groups()
    sign = pre or post
    if not digits:
        if not sign:
            raise ValueError(f"carga inválida: {value!r}")
        return 1 if sign == "+" else -1
    n = int(digits)
    return -n if sign == "-" else n


def _component_columns(header: list) -> dict:
    """Localiza as colunas da aba components pelo cabeçalho (linha 1).

    nome: coluna A; carga: cabeçalho com 'charge' ou 'carga'; código: 'code'/'código';
    categorias: cabeçalhos que começam com 'categor'. Sem cabeçalho reconhecível, usa o
    leiaute antigo (A nome, B carga, C código, D:F categorias).
    """
    h = [_norm(x) for x in header]
    def find(pred):
        return next((k for k, x in enumerate(h) if x and pred(x)), None)
    code = find(lambda x: x in ("code", "código", "codigo"))
    charge = find(lambda x: "charge" in x or "carga" in x)
    cats = [k for k, x in enumerate(h) if x.startswith("categor")]
    extra = {"size": find(lambda x: x.startswith("å")), "minteq": find(lambda x: x == "minteq id"),
             "smiles": find(lambda x: x == "smiles"), "smiles_form": find(lambda x: x == "smiles (componente)")}
    if code is None:
        return {"name": 0, "charge": 1, "code": 2, "cats": [3, 4, 5], "size": None, "minteq": None,
                "smiles": None, "smiles_form": None}
    return {"name": 0, "charge": charge, "code": code, "cats": cats, **extra}


def _read_components(ws, b: "Built") -> list:
    """Aba components: nome, carga máxima do sistema, código e categorias (por cabeçalho)."""
    header = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
    col = _component_columns(list(header))
    if col["charge"] is None:
        b.log.append(("alerta", "aba components sem coluna de carga máxima ('Maximum Electrical "
                                "Charge'/'carga'): cargas só por reserva"))
    get = lambda row, k: row[k] if k is not None and k < len(row) else None
    out = []
    for r_i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        name, qcell, code = get(row, col["name"]), get(row, col["charge"]), get(row, col["code"])
        if not name or not code:
            continue
        code = str(code).strip()
        try:
            qmax = _parse_charge(qcell)
        except ValueError as exc:
            b.log.append(("erro", f"components linha {r_i} ({str(name).strip()}): {exc}; ignorada"))
            qmax = None
        cats = []
        for k in col["cats"]:
            cell = get(row, k)
            if cell is None or str(cell).strip() == "":
                continue
            cat = str(cell).strip().lower()
            if cat not in cats:
                cats.append(cat)
        size = _num(get(row, col.get("size")))
        mid = _num(get(row, col.get("minteq")))
        smiles = get(row, col.get("smiles"))
        smiles = str(smiles).strip() if smiles not in (None, "") else None
        smiles_form = get(row, col.get("smiles_form"))
        smiles_form = str(smiles_form).strip() if smiles_form not in (None, "") else None
        out.append({
            "code": code,
            "name": str(name).strip(),
            "is_solvent": int(code == SOLVENT),
            "charge_max": qmax,
            "charge": None,
            "charge_src": None,
            "ion_size": size if size and size > 0 else None,
            "minteq_id": int(mid) if mid is not None else None,
            "smiles": smiles,
            "smiles_form": smiles_form,
            "categories": cats,
        })
    return out


def _count_pka(ws, b: "Built") -> dict:
    """{código do componente: nº de pKa} pela aba pKa (metais e sistemas fictícios ignorados)."""
    by_name = {}
    for c in b.components:
        by_name.setdefault(_norm(c["name"]), c["code"])
    out = {}
    if ws is None:
        return out
    for row in ws.iter_rows(min_row=2, values_only=True):
        name = row[0]
        if not name:
            continue
        key = _norm(name)
        if key in SKIP_SYSTEMS or METAL_RE.search(str(name)):
            continue
        code = by_name.get(ALIASES.get(key, key))
        if code is None:
            continue
        out[code] = sum(1 for x in row[2:] if _num(x) is not None)
    return out


def _assign_charges(b: "Built", aq_recs: list, n_pka: dict | None = None) -> None:
    """z_j = q_max − n_H (ver docstring do módulo)."""
    n_h: dict = dict(n_pka or {})
    for r in aq_recs:
        d = dict(r["nu"])
        if len(d) == 2 and d.get(PROTON, 0) > 0:
            (x,) = set(d) - {PROTON}
            if d[x] == 1 and float(d[PROTON]).is_integer():
                n_h[x] = max(n_h.get(x, 0), int(d[PROTON]))
    for c in b.components:
        code, name, q = c["code"], c["name"], c["charge_max"]
        if code == SOLVENT:
            c["charge"], c["charge_src"] = 0, "solvente"
            continue
        if code == PROTON:
            c["charge"], c["charge_src"] = 1, "H+"
            if q is not None and q != 1:
                b.log.append(("alerta", f"H+ ({PROTON}): carga máxima = {q:+d}; usado +1"))
            continue
        nh = 0 if (METAL_RE.search(name) or CHARGE_PLUS_RE.search(name)) else n_h.get(code, 0)
        if q is not None:
            c["charge"], c["charge_src"] = q - nh, f"components: q_max {q:+d} − n_H {nh}"
            continue
        mr, mp = CHARGE_ROMAN_RE.search(name), CHARGE_PLUS_RE.search(name)
        if mr or mp:
            c["charge"] = ROMAN[mr.group(1)] if mr else int(mp.group(1))
            c["charge_src"] = "reserva: nome (metal)"
            b.log.append(("alerta", f"componente '{name}' ({code}): carga máxima vazia; carga deduzida "
                                    f"do nome, z = {c['charge']:+d}"))
        else:
            b.log.append(("alerta", f"componente '{name}' ({code}): carga desconhecida; preencha a "
                                    f"coluna de carga máxima da aba components (necessária p/ Debye–Hückel)"))
    for c in b.components:
        if c["charge"] is not None:
            b.log.append(("info", f"carga {c['name']} ({c['code']}): z = {c['charge']:+d} [{c['charge_src']}]"))


def _expand_categories(b: "Built") -> None:
    """'all' significa presente em todas as categorias do banco. Sem categoria: alerta."""
    real = {cat for c in b.components for cat in c["categories"] if cat != "all"}
    for c in b.components:
        cats = set(c["categories"])
        if "all" in cats:
            cats = (cats - {"all"}) | real
        if not cats:
            b.log.append(("alerta", f"componente {c['code']} ({c['name']}) sem categoria: aparece só em 'Todas'"))
        c["categories"] = sorted(cats)


KIND_ALIASES = {"abb": "ABB", "complex": "complex", "complexo": "complex",
                "s0": "S0", "so": "S0", "s₀": "S0", "ks": "Ks", "kps": "Ks", "ksp": "Ks"}


def _norm_kind(kind):
    """Tipo da coluna B da aba Species → 'ABB' | 'complex' | 'S0' | 'Ks' (sem distinguir maiúsculas;
    'So' com letra O é aceito como 'S0'). Tipo desconhecido → None."""
    return KIND_ALIASES.get(str(kind).strip().lower())


def _header_index(ws) -> dict:
    """{cabeçalho normalizado: índice da coluna} da linha 1."""
    head = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
    return {_norm(h): k for k, h in enumerate(head) if h is not None and str(h).strip()}


def _opt(row, idx):
    return row[idx] if idx is not None and idx < len(row) else None


def _find_col(hidx: dict, *starts):
    return next((k for h, k in hidx.items() if any(h.startswith(s) for s in starts)), None)


def _extra_fields(row, hidx) -> dict:
    """Colunas opcionais (por cabeçalho): å, b, ΔrH°, referências, ID MINTEQ."""
    size = _num(_opt(row, _find_col(hidx, "å")))
    dh = _num(_opt(row, _find_col(hidx, "δrh", "Δrh".lower())))
    mid = _num(_opt(row, _find_col(hidx, "minteq id")))
    ref = _opt(row, _find_col(hidx, "ref log k"))
    smi = _opt(row, hidx.get("smiles"))
    return {"smiles": str(smi).strip() if smi not in (None, "") else None,
            "ion_size": size if size and size > 0 else None,
            "delta_h": dh,
            "ref_logk": str(ref).strip() if ref else None,
            "minteq_id": int(mid) if mid is not None else None}


def _read_explicit_species(ws, b: Built) -> list:
    recs = []
    hidx = _header_index(ws)
    for r_i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        name, kind = row[0], row[1]
        if not name or not kind:
            continue  # cabeçalho ou linha de rótulo 'species'
        nu, ok = [], True
        for comp, coef in zip(row[2:5], row[6:9]):
            if comp is None or str(comp).strip() == "":
                continue
            value = _num(coef)
            if value is None:
                b.log.append(("erro", f"Species linha {r_i}: coeficiente ausente para {comp}"))
                ok = False
                break
            if int(value) == 0:
                # ν = 0: o componente não participa da espécie (contribuição nula em Nq).
                # Não é gravado, para não restringir a seleção da espécie a esse componente.
                b.log.append(("info", f"Species linha {r_i} ({str(name).strip()}): componente "
                                      f"{str(comp).strip()} com coeficiente 0, não participa da espécie"))
                continue
            if value != int(value):
                b.log.append(("erro", f"Species linha {r_i} ({str(name).strip()}): coeficiente não inteiro "
                                      f"({value}) para {str(comp).strip()}"))
                ok = False
                break
            nu.append((str(comp).strip(), int(value)))
        raw = _num(row[11])
        if not ok:
            continue
        if raw is None:
            b.log.append(("erro", f"Species linha {r_i}: log K inválido ({row[11]!r})"))
            continue
        str_kind = _norm_kind(kind)
        name = str(name).strip()
        if str_kind is None:
            b.log.append(("erro", f"Species linha {r_i} ({name}): tipo {str(kind).strip()!r} desconhecido "
                                  f"(use ABB, complex, S0 ou Ks); linha ignorada"))
            continue
        if str(kind).strip() != str_kind:
            b.log.append(("alerta", f"Species linha {r_i} ({name}): tipo {str(kind).strip()!r} lido como "
                                    f"{str_kind!r}; corrigir na planilha"))
        nu_t = tuple(nu)
        # Constantes são usadas como estão na coluna log K. Erros são corrigidos na planilha.
        if not _sign_ok(dict(nu_t), raw):
            b.log.append(("alerta", f"{name} (linha {r_i}): log K = {raw:+.2f} com sinal inconsistente "
                                    f"com a estequiometria; verificar na planilha"))
        recs.append({"name": name, "kind": str_kind, "nu": nu_t,
                     "log_beta": -raw if str_kind == "Ks" else raw,
                     "log_beta_raw": raw, "source": "planilha:Species", "note": None, "row": r_i,
                     "water_ref": 1 if SOLVENT in dict(nu_t) else 0, "sheet": "Species",
                     "obs": _opt(row, hidx.get("observação")),
                     **_extra_fields(row, hidx)})
    return recs


def _read_minteq_species(ws, b: Built) -> list:
    """Aba 'Species MINTEQ' (cabeçalho na linha 1): espécie, tipo, componente 1..6, ν 1..6, log K,
    água (convenção) e colunas opcionais. Tipo Ks: log K = log Ks de dissolução."""
    hidx = _header_index(ws)
    comp_cols = [hidx.get(f"componente {i}") for i in range(1, 7)]
    nu_cols = [hidx.get(f"ν {i}") for i in range(1, 7)]
    k_col = hidx.get("log k")
    w_col = _find_col(hidx, "água")
    if k_col is None or comp_cols[0] is None or nu_cols[0] is None:
        b.log.append(("erro", f"aba {ws.title}: cabeçalho sem 'componente 1', 'ν 1' ou 'log K'; aba ignorada"))
        return []
    recs = []
    for r_i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        name, kind = _opt(row, 0), _opt(row, 1)
        if not name or not kind:
            continue
        name = str(name).strip()
        str_kind = _norm_kind(kind)
        if str_kind is None:
            b.log.append(("erro", f"{ws.title} linha {r_i} ({name}): tipo {str(kind).strip()!r} desconhecido; "
                                  f"linha ignorada"))
            continue
        nu, ok = {}, True
        for cc, nc in zip(comp_cols, nu_cols):
            comp = _opt(row, cc)
            if comp is None or str(comp).strip() == "":
                continue
            value = _num(_opt(row, nc))
            if value is None:
                b.log.append(("erro", f"{ws.title} linha {r_i} ({name}): coeficiente ausente para {comp}"))
                ok = False
                break
            if value == 0:
                continue
            key = str(comp).strip()
            nu[key] = nu.get(key, 0) + (int(value) if float(value).is_integer() else value)
        raw = _num(_opt(row, k_col))
        if not ok:
            continue
        if raw is None:
            b.log.append(("erro", f"{ws.title} linha {r_i} ({name}): log K inválido"))
            continue
        wconv = _num(_opt(row, w_col))
        water_ref = 1 if (wconv is not None and abs(wconv - 55.6) < 0.1 and SOLVENT in nu) else 0
        recs.append({"name": name, "kind": str_kind, "nu": tuple(nu.items()),
                     "log_beta": -raw if str_kind == "Ks" else raw, "log_beta_raw": raw,
                     "source": f"planilha:{ws.title}", "note": None, "row": r_i, "water_ref": water_ref,
                     "sheet": ws.title, **_extra_fields(row, hidx)})
    return recs


def _dedupe_species(recs: list, b: Built) -> list:
    """Mesma estequiometria e mesmo tipo de fase: fica a 1ª (a aba Species vem antes da MINTEQ).
    Sólidos Ks com o mesmo nome também são únicos; S0 não entram (ligados a uma espécie aquosa)."""
    seen, out = {}, []
    for r in recs:
        if r["kind"] in ("ABB", "complex"):
            key = ("aq", tuple(sorted(dict(r["nu"]).items())))
        elif r["kind"] == "Ks":
            key = ("Ks", r["name"].lower())
        else:
            out.append(r)
            continue
        if key in seen:
            first = seen[key]
            if first["sheet"] != r["sheet"]:
                # v3: a espécie curada sem ΔrH° herda o da duplicata MINTEQ (mesma reação)
                if first.get("delta_h") is None and r.get("delta_h") is not None:
                    first["delta_h"] = r["delta_h"]
                    first["delta_h_src"] = (f"{r['sheet']} linha {r['row']} ({r['name']}"
                                            + (f", ID {r['minteq_id']}" if r.get("minteq_id") else "") + ")")
                    b.n_dh_inherited += 1
                if first.get("minteq_id") is None and r.get("minteq_id") is not None:
                    first["minteq_alias"] = r["minteq_id"]
                b.log.append(("info", f"{r['sheet']} linha {r['row']} ({r['name']}): mesma estequiometria de "
                                      f"'{first['name']}' ({first['sheet']}); mantida a de {first['sheet']}"))
            else:
                b.log.append(("alerta", f"{r['sheet']} linha {r['row']} ({r['name']}): repetida "
                                        f"('{first['name']}', linha {first['row']}); mantida a 1ª"))
            continue
        seen[key] = r
        out.append(r)
    return out


def _hydrolysis_series_alert(recs: list, b: Built) -> None:
    """Alerta (sem alterar valores) quando uma série M(OH)n parece trazer pK sucessivos
    (stepwise) em vez de constantes cumulativas.

    Com constantes cumulativas, log *β_n = Σ log *K_k (k = 1..n) e cada passo é negativo
    (*K_k < 1 na hidrólise), de modo que log β_n decresce estritamente com n. Valores que não
    decrescem (ex.: −10,1; −10,3; −11,0 lidos como stepwise) indicam constantes por etapa.
    Série consistente com cumulativas não gera mensagem.
    """
    groups: dict = {}
    for r in recs:
        if r["kind"] != "ABB":
            continue
        d = dict(r["nu"])
        metals = [c for c, v in d.items() if c not in (SOLVENT, PROTON) and v > 0]
        n = -d.get(PROTON, 0)
        if len(metals) == 1 and n >= 1 and d.get(SOLVENT, 0) == n and d.get(metals[0]) == 1:
            groups.setdefault(metals[0], []).append((n, r["name"], r["log_beta"]))
    for metal, items in groups.items():
        if len(items) < 2:
            continue
        items.sort()
        steps = [(n2, lb2 - lb1) for (n1, _, lb1), (n2, _, lb2) in zip(items, items[1:]) if n2 == n1 + 1]
        bad = [(n, d) for n, d in steps if d >= 0]
        if bad:
            names = ", ".join(f"{nm} (n={n}, log K = {lb:+.2f})" for n, nm, lb in items)
            b.log.append(("alerta", f"série de hidrólise {names}: log K não decresce com n "
                                    f"(passo n={bad[0][0]}: {bad[0][1]:+.2f}); se forem constantes "
                                    f"por etapa, converta para cumulativas (log β_n = Σ log K_k)"))


def _dedupe_components(b: "Built") -> None:
    """Código de componente repetido: mantém a 1ª ocorrência e registra erro."""
    seen, out = {}, []
    for c in b.components:
        if c["code"] in seen:
            b.log.append(("erro", f"components: código {c['code']} repetido ('{seen[c['code']]}' e "
                                  f"'{c['name']}'); mantida a 1ª ocorrência"))
            continue
        seen[c["code"]] = c["name"]
        out.append(c)
    b.components = out


def _check_species_components(explicit: list, b: "Built") -> list:
    """Remove espécies que citam componente inexistente na aba components."""
    known = {c["code"] for c in b.components}
    out = []
    for r in explicit:
        missing = [j for j, _ in r["nu"] if j not in known]
        if missing:
            b.log.append(("erro", f"Species linha {r['row']} ({r['name']}): componente(s) {missing} "
                                  f"não existe(m) na aba components; linha ignorada"))
            continue
        if not r["nu"]:
            b.log.append(("erro", f"Species linha {r['row']} ({r['name']}): sem componentes; linha ignorada"))
            continue
        out.append(r)
    return out


def build(xlsx_path: Path = DEFAULT_XLSX) -> Built:
    b = Built()
    wb = openpyxl.load_workbook(xlsx_path, data_only=True)
    b.components = _read_components(_sheet(wb, "components"), b)
    _dedupe_components(b)
    _expand_categories(b)

    b.transformed = _transformed_components(_sheet(wb, "components"))
    explicit = _read_explicit_species(_sheet_exact(wb, "species"), b)
    _hydrolysis_series_alert(explicit, b)
    ws_m = next((w for w in wb.worksheets if _norm(w.title) == "species minteq"), None)
    if ws_m is not None:
        explicit += _read_minteq_species(ws_m, b)
    explicit = _dedupe_species(_check_species_components(explicit, b), b)
    _delta_h_rules(explicit, b)
    aq_recs = [r for r in explicit if r["kind"] in ("ABB", "complex")]
    cap_recs = [r for r in explicit if r["kind"] == "S0"]
    ks_recs = [r for r in explicit if r["kind"] == "Ks"]
    try:
        ws_pka = _sheet(wb, "pka")
    except Exception:
        ws_pka = None
    _assign_charges(b, aq_recs, _count_pka(ws_pka, b))

    for i, r in enumerate(aq_recs, start=1):
        r["code"] = f"SP{i:04d}"
        r["cap_of"] = None
        b.species.append(r)

    next_i = len(aq_recs) + 1
    for r in cap_recs:
        # espécie aquosa alvo: mesma estequiometria; havendo mais de uma, prefere a de mesmo
        # nome (ignorando o sufixo "(s)", ex.: 'AgCl(0)(s)' → 'AgCl(0)')
        same_nu = [a for a in aq_recs if dict(a["nu"]) == dict(r["nu"])]
        base = _norm(re.sub(r"\(s\)\s*$", "", str(r["name"]).strip(), flags=re.I))
        target = next((a for a in same_nu if _norm(a["name"]) == base), same_nu[0] if same_nu else None)
        if target is None:
            b.log.append(("erro", f"S0 '{r['name']}' sem espécie aquosa de mesma estequiometria "
                                  f"(a espécie neutra dissolvida, ex. AgCl(0)): ignorado"))
            continue
        if r["log_beta"] > 0:
            b.log.append(("alerta", f"S0 '{r['name']}': log S0 = {r['log_beta']:+.2f} > 0 (S0 > 1 mol/L); "
                                    f"a solubilidade intrínseca costuma ser log S0 = log K_s + log β "
                                    f"(ex. AgCl: −9,74 + 3,04 = −6,70)"))
        r["code"] = f"SP{next_i:04d}"
        next_i += 1
        r["cap_of"] = target["code"]
        r["log_beta"] = r["log_beta"]  # log So
        r["water_ref"] = 0
        b.species.append(r)

    for r in ks_recs:
        r["code"] = f"SP{next_i:04d}"
        next_i += 1
        r["cap_of"] = None
        b.species.append(r)

    if b.n_dh_inherited:
        b.log.append(("info", f"{b.n_dh_inherited} espécie(s) da aba Species sem ΔrH° receberam o ΔrH° da "
                              f"duplicata na aba Species MINTEQ (mesma estequiometria)"))
    ws_t = next((w for w in wb.worksheets if _norm(w.title) == "t analítica minteq"), None)
    if ws_t is not None:
        _read_analytic(ws_t, b)
    return b


DH_NOTE_RE = re.compile(r"ΔrH° MINTEQ = ([-+\d.eE]+) kJ/mol(?: \(([^)]*)\))?")


def _transformed_components(ws) -> set:
    """Códigos dos componentes cuja forma MINTEQ foi reescrita (coluna 'transformação MINTEQ →
    componente' preenchida: NH4+ → NH3, H3BO3, HS−, Cr(OH)2+, Hg(OH)2 → Hg2+ …)."""
    head = [_norm(x) for x in next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())]
    col = _component_columns(head)
    tcol = next((k for k, x in enumerate(head) if x and x.startswith("transformação")), None)
    if tcol is None:
        return set()
    out = set()
    for row in ws.iter_rows(min_row=2, values_only=True):
        code, tr = _opt(row, col["code"]), _opt(row, tcol)
        if code and tr and str(tr).strip():
            out.add(str(code).strip())
    return out


def _delta_h_rules(recs: list, b: Built) -> None:
    """v3 — ΔrH° usado na correção de temperatura.

    1) Espécie da aba MINTEQ com componente reescrito (b.transformed): a planilha da v2 somou
       −ν·log K_E ao log K, mas não somou −ν·ΔrH°_E ao ΔrH° (build_sheet.py, v2). O ΔrH° dessas linhas
       não é o da reação da planilha: é descartado (fica a 25 °C, com aviso) até a correção.
    2) Espécie da aba Species sem ΔrH°: usa o 'ΔrH° MINTEQ = x kJ/mol' anotado na observação, se a
       espécie não tem componente reescrito (mesma reação na base MINTEQ e na planilha).
    """
    n_bad, n_note = 0, 0
    for r in recs:
        comps = {c for c, _ in r["nu"]}
        bad = bool(comps & b.transformed)
        if r["sheet"] != "Species" and bad and r.get("delta_h") is not None:
            r["note"] = ((r["note"] + "; ") if r["note"] else "") + (
                f"ΔrH° da planilha ({r['delta_h']:g} kJ/mol) na base MINTEQ do componente reescrito; não usado")
            r["delta_h"] = None
            n_bad += 1
        elif r["sheet"] == "Species" and r.get("delta_h") is None and not bad and r.get("obs"):
            m = DH_NOTE_RE.search(str(r["obs"]))
            if m:
                r["delta_h"] = float(m.group(1))
                r["delta_h_src"] = "observação: ΔrH° MINTEQ" + (f" ({m.group(2)})" if m.group(2) else "")
                n_note += 1
    if n_bad:
        b.log.append(("alerta", f"{n_bad} espécie(s) MINTEQ com componente reescrito ({', '.join(sorted(b.transformed))}): "
                                f"ΔrH° não usado (falta somar −ν·ΔrH° da transformação; build_sheet.py da v2)"))
    if n_note:
        b.log.append(("info", f"{n_note} espécie(s) da aba Species com ΔrH° tirado da observação (ΔrH° MINTEQ)"))


def _read_analytic(ws, b: Built) -> None:
    """Aba 'T analítica MINTEQ': MINTEQ ID, nome, A..G (log K = A + B T + C/T + D log T + E T² +
    F/T² + G √T, T em K). Liga-se à espécie do banco pelo ID MINTEQ (da própria linha ou da
    duplicata MINTEQ de uma espécie curada). O sentido da reação é conferido em 25 °C: f(T₀) deve
    ser ≈ +log_beta ou ≈ −log_beta (|diferença| ≤ 0,5); senão a expressão não é usada."""
    from .thermo import T0, analytic_f
    by_id = {}
    for sp in b.species:
        for key in ("minteq_id", "minteq_alias"):
            if sp.get(key) is not None:
                by_id.setdefault(int(sp[key]), sp)
    used = 0
    for r_i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        mid = _num(_opt(row, 0))
        if mid is None:
            continue
        coef = tuple(_num(_opt(row, k)) for k in range(2, 9))
        if all(c in (None, 0) for c in coef):
            continue
        sp = by_id.get(int(mid))
        name = _opt(row, 1)
        if sp is None:
            b.log.append(("info", f"{ws.title} linha {r_i} ({name}, ID {int(mid)}): espécie fora do banco; ignorada"))
            continue
        f0 = analytic_f(coef, T0)
        lb = sp["log_beta"]
        sign = 1 if abs(f0 - lb) <= abs(f0 + lb) else -1
        if abs(f0 - sign * lb) > 0.5:
            b.log.append(("alerta", f"{ws.title} linha {r_i} ({name}): f(25 °C) = {f0:.3f} não confere com "
                                    f"log β = {lb:.3f} de '{sp['name']}' (reação diferente); usa-se ΔrH°"))
            continue
        b.analytic.append((sp["code"], *coef, sign, int(mid)))
        used += 1
    b.log.append(("info", f"{used} expressão(ões) analítica(s) de log K(T) associada(s) a espécies do banco"))


def _sheet_exact(wb, name: str):
    """Aba com o nome exato (sem distinguir maiúsculas nem espaços nas pontas)."""
    for ws in wb.worksheets:
        if _norm(ws.title) == name:
            return ws
    raise KeyError(f"aba '{name}' não encontrada na planilha "
                   f"(abas existentes: {', '.join(w.title for w in wb.worksheets)})")


def write_db(b: Built, db_path: Path) -> None:
    """Grava num arquivo temporário e só então substitui o banco: se algo falhar, o banco
    anterior (se houver) continua intacto."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = db_path.with_suffix(".tmp.sqlite")
    if tmp.exists():
        tmp.unlink()
    _write_db_file(b, tmp)
    os.replace(tmp, db_path)


def _write_db_file(b: Built, db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA.read_text(encoding="utf-8"))
        conn.executemany(
            "INSERT INTO components(code, name, is_solvent, charge_max, charge, ion_size, minteq_id, smiles, "
            "smiles_form) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(c["code"], c["name"], c["is_solvent"], c.get("charge_max"), c.get("charge"),
              c.get("ion_size"), c.get("minteq_id"), c.get("smiles"), c.get("smiles_form"))
             for c in b.components],
        )
        conn.executemany(
            "INSERT INTO component_categories(comp_code, category) VALUES (?, ?)",
            [(c["code"], cat) for c in b.components for cat in c["categories"]],
        )
        conn.executemany(
            "INSERT INTO species(code, name, kind, log_beta, log_beta_raw, cap_of, water_ref, source, note, "
            "ion_size, delta_h, delta_h_src, ref_logk, minteq_id, smiles) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(s["code"], s["name"], s["kind"], s["log_beta"], s["log_beta_raw"],
              s["cap_of"], s.get("water_ref", 0), s["source"], s["note"], s.get("ion_size"),
              s.get("delta_h"), s.get("delta_h_src"), s.get("ref_logk"), s.get("minteq_id"), s.get("smiles"))
             for s in b.species],
        )
        conn.executemany(
            "INSERT INTO species_analytic(species_code, a, b, c, d, e, f, g, sign, minteq_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", b.analytic)
        conn.executemany(
            "INSERT INTO stoich(species_code, comp_code, nu) VALUES (?, ?, ?)",
            [(s["code"], j, nu) for s in b.species for j, nu in s["nu"]],
        )
        conn.executemany("INSERT INTO import_log(level, message) VALUES (?, ?)", b.log)
        conn.commit()
    finally:
        conn.close()


def friendly_error(exc: BaseException, xlsx: Path) -> tuple[str, str]:
    """(mensagem, o que fazer) em português para falhas fatais da importação."""
    import zipfile
    from openpyxl.utils.exceptions import InvalidFileException
    name = xlsx.name
    if isinstance(exc, FileNotFoundError):
        return (f"planilha não encontrada: {xlsx}",
                "confira o nome do arquivo em data/ e reconstrua a imagem (atualizar_docker.bat, opção [1])")
    if isinstance(exc, PermissionError):
        return (f"sem permissão para ler {name}",
                "feche a planilha no Excel e rode a importação de novo")
    if isinstance(exc, (zipfile.BadZipFile, InvalidFileException)):
        return (f"{name} não é um .xlsx válido ({exc})",
                "abra e salve de novo a planilha no Excel como .xlsx; não use o arquivo temporário '~$…'")
    if isinstance(exc, KeyError):
        return (str(exc).strip("'\""), "confira os nomes das abas: components, Species e pKa")
    if isinstance(exc, sqlite3.IntegrityError):
        return (f"dado inconsistente ao gravar o banco: {exc}",
                "veja os erros da planilha listados abaixo (códigos repetidos, tipos ou valores inválidos)")
    return (f"{type(exc).__name__}: {exc}", "veja os erros da planilha listados abaixo")


def import_status_path(db_path: Path) -> Path:
    return db_path.with_name("import_status.json")


def main(argv=None) -> int:
    """Importa a planilha. Nunca derruba a subida da API: em caso de falha grava o motivo em
    import_status.json (lido pela API em /api/import-status e mostrado na página)."""
    import json
    import time
    p = argparse.ArgumentParser(description="Importa a planilha ChEq para SQLite")
    p.add_argument("--xlsx", default=os.environ.get("XLSX_PATH", str(DEFAULT_XLSX)))
    p.add_argument("--db", default=os.environ.get("DB_PATH", str(DEFAULT_DB)))
    p.add_argument("--strict", action="store_true", help="sai com código 1 se a importação falhar")
    args = p.parse_args(argv)
    xlsx, db = Path(args.xlsx), Path(args.db)
    status = {"ok": True, "fatal": None, "hint": None, "xlsx": xlsx.name,
              "time": time.strftime("%Y-%m-%d %H:%M:%S"), "errors": [], "n_alerts": 0,
              "n_components": 0, "n_species": 0}
    b = None
    try:
        b = build(xlsx)
        write_db(b, db)
    except Exception as exc:  # noqa: BLE001 — qualquer falha vira mensagem para o usuário
        msg, hint = friendly_error(exc, xlsx)
        status.update(ok=False, fatal=msg, hint=hint)
    if b is not None:
        status["errors"] = [m for lvl, m in b.log if lvl == "erro"]
        status["n_alerts"] = sum(1 for lvl, _ in b.log if lvl == "alerta")
        status["n_components"], status["n_species"] = len(b.components), len(b.species)
    try:
        db.parent.mkdir(parents=True, exist_ok=True)
        import_status_path(db).write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    if not status["ok"]:
        print(f"[ERRO FATAL] importação da planilha falhou: {status['fatal']}")
        print(f"[o que fazer] {status['hint']}")
    else:
        print(f"componentes: {status['n_components']} | espécies: {status['n_species']} | "
              f"erros: {len(status['errors'])} | alertas: {status['n_alerts']}")
    for level, msg in (b.log if b else []):
        print(f"[{level}] {msg}")
    return 1 if (args.strict and not status["ok"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
