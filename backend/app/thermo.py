"""Dependência com a temperatura (v3): constantes de equilíbrio e parâmetros de Debye–Hückel.

Constantes de equilíbrio
    Referência: T₀ = 298,15 K (25 °C), onde estão os log K da planilha.
    1) Expressão analítica (aba 'T analítica MINTEQ'), quando a reação é a mesma do banco:
           log K(T) = log K(T₀) + [f(T) − f(T₀)],
           f(T) = A + B·T + C/T + D·log10 T + E·T² + F/T² + G·√T   (T em K)
       Usa-se só a diferença f(T) − f(T₀), para manter o log K(25 °C) da planilha.
    2) van 't Hoff integrada com ΔrH° constante (ΔrCp° = 0):
           log K(T) = log K(T₀) − ΔrH°/(R ln 10) · (1/T − 1/T₀)
       Desprezar ΔrCp° gera erro ≈ ΔrCp°/(R ln 10)·[T₀/T − 1 + ln(T/T₀)]; para
       ΔrCp° = 200 J mol⁻¹ K⁻¹ e 50 °C, ≈ 0,03 em log K.
    3) Ionização da água (espécie OH⁻ = H₂O − H⁺): Bandura & Lvov (2006), J. Phys. Chem. Ref. Data
       35, 15–30, ao longo da curva de saturação (ρ da água líquida pura); também só a diferença
       pKw(T) − pKw(T₀), para manter o log K da planilha (−14,00).
    Espécie sem ΔrH° nem expressão analítica: mantém o log K de 25 °C (aviso no resultado).

Debye–Hückel / Davies
    A = 1,82483·10⁶ · ρ^½ · (ε_r T)^−3/2   (kg^½ mol^−½)
    B = 50,2916 · ρ^½ · (ε_r T)^−1/2       (kg^½ mol^−½ Å⁻¹)
    ρ(t): Kell (1975), J. Chem. Eng. Data 20, 97 (g cm⁻³); ε_r(t): Malmberg & Maryott (1956),
    J. Res. NBS 56, 1. As fórmulas dão A = 0,5108 e B = 0,3287 a 25 °C; o programa usa 0,5091 e
    0,3283 (Truesdell & Jones, 1974), por isso A(T) e B(T) são escalados pela razão ao valor de 25 °C,
    o que mantém os resultados da v2 a 25 °C.

Faixa: 0–60 °C (validade das aproximações acima; fora dela, recusar).
"""
from __future__ import annotations

import math
from dataclasses import replace

R = 8.314462618       # J mol⁻¹ K⁻¹
LN10 = math.log(10.0)
T0 = 298.15           # K
T_MIN_C = 0.0
T_MAX_C = 60.0
SOLVENT = "0001"
PROTON = "0002"


def kelvin(t_c: float) -> float:
    return t_c + 273.15


def check_range(t_c: float) -> None:
    if not (T_MIN_C <= t_c <= T_MAX_C):
        raise ValueError(f"temperatura {t_c} °C fora da faixa {T_MIN_C:g}–{T_MAX_C:g} °C")


# ---- propriedades da água -------------------------------------------------------------------
def water_density(t_c: float) -> float:
    """ρ da água (g cm⁻³) a 1 atm, Kell (1975), 0–150 °C."""
    t = t_c
    num = (999.83952 + 16.945176 * t - 7.9870401e-3 * t**2 - 46.170461e-6 * t**3
           + 105.56302e-9 * t**4 - 280.54253e-12 * t**5)
    return num / (1.0 + 16.879850e-3 * t) / 1000.0


def water_permittivity(t_c: float) -> float:
    """ε_r da água, Malmberg & Maryott (1956), 0–100 °C."""
    t = t_c
    return 87.740 - 0.40008 * t + 9.398e-4 * t**2 - 1.410e-6 * t**3


def _dh_raw(t_c: float) -> tuple[float, float]:
    rho, eps, T = water_density(t_c), water_permittivity(t_c), kelvin(t_c)
    return 1.82483e6 * math.sqrt(rho) / (eps * T) ** 1.5, 50.2916 * math.sqrt(rho) / math.sqrt(eps * T)


def dh_parameters(t_c: float, A25: float, B25: float) -> tuple[float, float]:
    """(A, B) de Debye–Hückel na temperatura t_c, escalados para valerem A25 e B25 a 25 °C."""
    a, b = _dh_raw(t_c)
    a0, b0 = _dh_raw(25.0)
    return A25 * a / a0, B25 * b / b0


def pkw(t_c: float) -> float:
    """pKw (escala molal) de Bandura & Lvov (2006), com ρ da água líquida (Kell)."""
    T = kelvin(t_c)
    rho = water_density(t_c)  # g cm⁻³
    n, a0, a1, a2 = 6, -0.864671, 8659.19, -22786.2
    b0, b1, b2 = 0.642044, -56.8534, -0.375754
    mw = 18.015268e-3          # kg mol⁻¹
    pkg = 0.61415 + 48251.33 / T - 67707.93 / T**2 + 10102100.0 / T**3
    Z = rho * math.exp(a0 + a1 / T + a2 / T**2 * rho ** (2.0 / 3.0))
    return (-2 * n * (math.log10(1 + Z) - Z / (Z + 1) * rho * (b0 + b1 / T + b2 * rho))
            + pkg + 2 * math.log10(mw))


# ---- constantes de equilíbrio ---------------------------------------------------------------
def analytic_f(coef, T: float) -> float:
    A, B, C, D, E, F, G = (c or 0.0 for c in coef)
    return A + B * T + C / T + D * math.log10(T) + E * T * T + F / (T * T) + G * math.sqrt(T)


def is_water_ionization(s) -> bool:
    return dict(s.nu) == {SOLVENT: 1, PROTON: -1}


def log_beta_shift(s, t_c: float, thermo: dict) -> tuple[float, str | None]:
    """(Δlog β = log β(T) − log β(25 °C), método) para a espécie s.

    thermo[code] = {'delta_h': ΔrH° de FORMAÇÃO (kJ/mol, no sentido de log_beta), 'analytic': (A..G)
    ou None, 'analytic_sign': +1/−1}. Método None: sem dado de temperatura (Δ = 0)."""
    if abs(t_c - 25.0) < 1e-9:
        return 0.0, "25 °C"
    T = kelvin(t_c)
    if is_water_ionization(s):
        return -(pkw(t_c) - pkw(25.0)), "Kw (Bandura & Lvov, 2006)"
    th = thermo.get(s.code) or {}
    coef = th.get("analytic")
    if coef:
        return th.get("analytic_sign", 1) * (analytic_f(coef, T) - analytic_f(coef, T0)), "expressão analítica"
    dh = th.get("delta_h")
    if dh is not None:
        return -dh * 1000.0 / (R * LN10) * (1.0 / T - 1.0 / T0), "van 't Hoff"
    return 0.0, None


def at_temperature(species: list, t_c: float, thermo: dict) -> tuple[list, list]:
    """Espécies com log β corrigido para t_c e lista das que ficaram sem correção (sem ΔrH°)."""
    if abs(t_c - 25.0) < 1e-9:
        return list(species), []
    out, missing = [], []
    for s in species:
        d, how = log_beta_shift(s, t_c, thermo)
        if how is None:
            missing.append(s)
            out.append(s)
        else:
            out.append(replace(s, log_beta=s.log_beta + d))
    return out, missing
