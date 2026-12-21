"""Fórmula química de sólidos a partir da estequiometria (componentes da planilha).

Uso: os sólidos da base Visual MINTEQ vêm com nome de mineral ("Galena", "Quartz"); a página
mostra "PbS — Galena". Sólidos cujo nome já é uma fórmula (tem dígitos ou começa pela fórmula)
ficam como estão.

Regras
- Cada componente tem um grupo (fórmula sem carga) e pode carregar OH e H próprios:
  H₄SiO₄ = Si + 4 OH; Sb(OH)₅ = Sb + 5 OH; HSe⁻ = Se + 1 H; borato B(OH)₄⁻ = B + 4 OH.
- Água (ν_w) e H⁺ (ν_H) entram num "reservatório" de O e H junto com os OH/H carregados:
      O = ν_w + Σ OH ;  H = 2 ν_w + Σ OH + Σ H + ν_H
  e viram, nesta ordem de preferência: H₂O de hidratação, OH, óxido; H em excesso fica como H do
  sal ácido (CaHPO₄). Com NH₃ e H em excesso, forma-se NH₄.
      H ≥ 2O     → O H₂O  + (H − 2O) H
      O ≤ H < 2O → (2O − H) OH + (H − O) H₂O
      H < O      → H OH + (O − H) O (óxido)
- Ordem: cátions (e núcleos oxo-hidroxo, como Si e Sb), H ácido, NH₄, ânions, O, (OH), ·nH₂O.
- Componente sem grupo conhecido → None (o nome fica como está).
"""
from __future__ import annotations

import re
from fractions import Fraction

SOLVENT, PROTON, AMMONIA = "0001", "0002", "0008"

# código → (grupo, OH carregados, H carregados, é cátion/núcleo?)
_SPECIAL = {
    "0003": ("CH3COO", 0, 0, False),
    "0008": ("NH3", 0, 0, False),
    "0016": ("B", 4, 0, True),
    "0018": ("CO3", 0, 0, False),
    "0021": ("CrO4", 0, 0, False),
    "0044": ("F", 0, 0, False),
    "0063": ("NO2", 0, 0, False),
    "0065": ("C2O4", 0, 0, False),
    "0070": ("PO4", 0, 0, False),
    "0078": ("SO4", 0, 0, False),
    "0079": ("S", 0, 0, False),
    "0080": ("SO3", 0, 0, False),
    "0094": ("NO3", 0, 0, False),
    "0095": ("Cl", 0, 0, False),
    "0096": ("Br", 0, 0, False),
    "0098": ("As", 3, 0, True),       # H3AsO3 = As(OH)3
    "0099": ("AsO4", 0, 0, False),
    "0106": ("CN", 0, 0, False),
    "0120": ("Hg2", 0, 0, True),
    "0123": ("I", 0, 0, False),
    "0128": ("MoO4", 0, 0, False),
    "0129": ("N3", 0, 0, False),
    "0132": ("NpO2", 0, 0, True),
    "0135": ("NpO2", 0, 0, True),
    "0137": ("OCN", 0, 0, False),
    "0138": ("SCN", 0, 0, False),
    "0143": ("PuO2", 0, 0, True),
    "0144": ("PuO2", 0, 0, True),
    "0148": ("S2O3", 0, 0, False),
    "0149": ("Sb", 2, 0, True),       # Sb(OH)2+
    "0150": ("Sb", 5, 0, True),       # Sb(OH)5
    "0152": ("Se", 0, 1, False),      # HSe-
    "0153": ("SeO3", 0, 1, False),    # HSeO3-
    "0154": ("SeO4", 0, 0, False),
    "0155": ("Si", 4, 0, True),       # H4SiO4 = Si(OH)4
    "0162": ("Ti", 3, 0, True),       # Ti(OH)3+
    "0163": ("WO4", 0, 0, False),
    "0171": ("UO2", 0, 0, True),
    "0174": ("VO", 0, 0, True),
    "0175": ("VO2", 0, 0, True),
}
_ION = re.compile(r"^\[([A-Z][a-z]?)[+-]\d*\]$")


def component_groups(components) -> dict:
    """{código: (grupo, OH, H, cátion?)} a partir de _SPECIAL e do SMILES de íons simples ([Ca+2])."""
    out = dict(_SPECIAL)
    for c in components:
        code, smiles, z = c["code"], c.get("smiles"), c.get("charge")
        if code in out or code in (SOLVENT, PROTON) or not smiles:
            continue
        m = _ION.match(smiles.strip())
        if m:
            out[code] = (m.group(1), 0, 0, (z or 0) > 0)
    return out


def _n(x) -> str:
    return "" if x == 1 else str(x)


def _multi(g: str) -> bool:
    return len(re.findall(r"[A-Z]", g)) > 1 or bool(re.search(r"\d", g))


def _grp(g: str, n, paren: bool = False) -> str:
    multi = _multi(g)
    if n == 1:
        return f"({g})" if (paren and multi) else g
    return f"({g}){_n(n)}" if multi else f"{g}{_n(n)}"


def _num(x):
    f = Fraction(x).limit_denominator(12)
    return int(f) if f.denominator == 1 else float(x)


def solid_formula(nu, groups: dict) -> str | None:
    cats, ans = [], []
    O = H = 0
    nw = nh = 0
    nh3 = 0
    for code, v in nu:
        if code == SOLVENT:
            nw += v
            continue
        if code == PROTON:
            nh += v
            continue
        g = groups.get(code)
        if g is None or v <= 0:
            return None
        grp, oh, hh, cat = g
        O += oh * v
        H += (oh + hh) * v
        if code == AMMONIA:
            nh3 += v
            continue
        (cats if cat else ans).append((grp, v))
    O += nw
    H += 2 * nw + nh
    if O < 0 or H < 0:
        return None
    acid_h = water = oh = ox = 0
    if H >= 2 * O:
        water, acid_h = O, H - 2 * O
    elif H >= O:
        oh, water = 2 * O - H, H - O
    else:
        oh, ox = H, O - H
    # coeficientes fracionários → multiplica a fórmula inteira pelo menor inteiro que os torna inteiros
    vals = [v for _, v in cats + ans] + [acid_h, water, oh, ox, nh3]
    k = 1
    for v in vals:
        k = k * Fraction(v).limit_denominator(12).denominator // __import__("math").gcd(
            k, Fraction(v).limit_denominator(12).denominator)
    if k > 1:
        cats = [(g, v * k) for g, v in cats]
        ans = [(g, v * k) for g, v in ans]
        acid_h, water, oh, ox, nh3 = (x * k for x in (acid_h, water, oh, ox, nh3))
    nh4 = min(nh3, acid_h)
    acid_h -= nh4
    nh3 -= nh4
    # parênteses em grupos poliatômicos quando há mais de um grupo poliatômico, O ou OH
    npoly = sum(1 for g, _ in cats + ans if _multi(g))
    paren = npoly > 1 or (npoly >= 1 and bool(oh or ox))
    parts = [_grp(g, _num(v), paren) for g, v in cats]
    if acid_h:
        parts.append("H" + _n(_num(acid_h)))
    if nh4:
        parts.append(_grp("NH4", _num(nh4)))
    if nh3:
        parts.append(_grp("NH3", _num(nh3)))
    parts += [_grp(g, _num(v), paren) for g, v in ans]
    if ox:
        parts.append("O" + _n(_num(ox)))
    if oh:
        parts.append("(OH)" + _n(_num(oh)) if oh != 1 or parts else "OH")
    f = "".join(parts)
    if not f:
        return None
    if water:
        f += f"·{_n(_num(water))}H2O"
    return f


def display_name(name: str, formula: str | None) -> str:
    """'PbS — Galena' para nome de mineral; o nome como está se já for fórmula."""
    if not formula or re.search(r"\d", name):
        return name
    norm = lambda s: re.sub(r"[\s·:()]", "", s).lower()
    if norm(name).startswith(norm(formula.split("·")[0])):
        return name
    return f"{formula} — {name}"
