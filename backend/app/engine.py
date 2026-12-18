"""Motor de especiação (modelo componentes–espécies, Teoria.docx).

Modelo
    a_i = 10**log_beta_i · Π_j a_j**nu_ij          (I = 0: atividade ≈ concentração)
    T_j = [C_j] + Σ_i nu_ij · c_i + Σ_s nu_sj · m_s   (balanço de massa do componente j)

Sólidos (espécies S0)
    Limite de solubilidade da espécie aquosa alvo: c_alvo = So, com So = 10**log_beta_S0.
    Se a espécie aquosa supera So, o excesso precipita (m_s ≥ 0).
Sólidos (espécies Ks, v2)
    Produto de solubilidade: log_beta = log K_f = −log Ks (formação do sólido a partir dos componentes).
    Saturação: SI = log IAP − log Ks = Σ_j ν_sj log a_j + log K_f (água: a = 1). Precipita quando SI > 0;
    com sólido presente, SI = 0 e m_s ≥ 0. As duas formas (S0 e Ks) são equivalentes quando
    log Ks = log S0 − log β(espécie alvo); diferem só na origem dos dados.
    Conjunto ativo: entra um sólido por vez (o mais supersaturado), como no MINTEQ, para que
    polimorfos (calcita/aragonita) não fiquem ativos juntos (jacobiano singular).

Convenções
    - nu_ij: unidades do componente j na espécie i (negativo quando a espécie "consome" j).
    - Água (0001) é o solvente e fica fora do sistema de incógnitas. Suas constantes
      são convertidas por f(água) = 1/55,6 (ver activity_coefficient); demais f = 1.
    - H+ (0002) é o componente de referência do pH. Seu total T_H+ pode ser negativo
      (adição de base) e, no modo de pH fixo, é calculado a partir da solução.

Atividade (opcional, ver ActivityModel)
    a_i = γ_i · c_i, com γ_i por um dos modelos:
      Debye–Hückel estendida:  log10 γ_i = −A · z_i² · √I / (1 + B · å_i · √I)
      Davies (1938, 1962):     log10 γ_i = −A · z_i² · [√I / (1 + √I) − b · I],  b = 0,3
        I = ½ Σ c_k z_k²  (componentes livres + espécies aquosas; sólidos e água excluídos)
    As constantes β são termodinâmicas (I = 0). Com γ fixo, a lei de ação das massas em
    concentração fica
        ln c_i = ln β_i + Σ_j ν_ij (ln [C_j] + ln γ_j) − ln γ_i
    e o Newton (em ln [C_j]) é o mesmo do caso ideal, com ln β_i corrigido. A força iônica é
    resolvida por iteração externa de ponto fixo (I → γ → solução → I), ou fixada pelo
    usuário (meio iônico).

Unidades: concentrações em mol L⁻¹; pH = −log10(a_H+). Valores em `fixed` são atividades.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Optional

import numpy as np

LN10 = math.log(10.0)
SOLVENT = "0001"  # água
SOLID_KINDS = ("S0", "Ks")
PROTON = "0002"   # H+: referência do pH
SCALE_FLOOR = 1e-6  # piso para normalizar resíduos de balanço (mol L⁻¹)
# Debye–Hückel, água a 25 °C (Truesdell & Jones, 1974; Helgeson, 1969)
DH_A = 0.5091      # kg^½ mol^-½  (≈ L^½ mol^-½ em solução diluída)
DH_B = 0.3283      # kg^½ mol^-½ Å⁻¹
DH_ION_SIZE = 4.5  # Å, å padrão quando não há valor específico
DH_I_LIMIT = 0.1   # mol L⁻¹, limite usual de validade da DH estendida
DAVIES_B = 0.3     # termo linear de Davies (1962); 0,2 na versão original (1938)
DAVIES_I_LIMIT = 0.5  # mol L⁻¹, limite usual de validade de Davies
I_LIMITS = {"dh_ext": DH_I_LIMIT, "davies": DAVIES_I_LIMIT}
MODEL_NAMES = {"ideal": "ideal", "dh_ext": "Debye-Huckel Extendida", "davies": "Davies"}
WATER_CONC = 55.6  # mol L⁻¹, concentração molar da água usada nas constantes da planilha


def activity_coefficient(code: str) -> float:
    """Coeficiente de atividade f_j (provisório).

    f(água) = 1/55,6 e f = 1 para as demais espécies. As constantes da planilha
    referem-se à água em concentração molar (55,6 mol L⁻¹); f(água) converte-as
    para a convenção a_água = 1. Funções de atividade (Debye–Hückel etc.) entrarão aqui.
    """
    return 1.0 / WATER_CONC if code == SOLVENT else 1.0


def effective_log_beta(s) -> float:
    """log β convertido para a convenção a_água = 1.

    Só para espécies com water_ref=True (constante já referida a 55,6 mol L⁻¹):
        log β_ef = log β − ν_água · log10 f(água)
    Hidróxido: ν_água = +1 → log β_ef = −15,75 + 1,745 = −14,00 (K_w).
    Demais espécies (inclusive as de Cd, em convenção a_água = 1) não são alteradas.
    """
    if not s.water_ref:
        return s.log_beta
    nu_w = dict(s.nu).get(SOLVENT, 0)
    return s.log_beta - nu_w * math.log10(activity_coefficient(SOLVENT))


@dataclass(frozen=True)
class Species:
    code: str
    name: str
    kind: str                     # 'ABB' | 'complex' | 'S0' | 'Ks'
    log_beta: float               # a_i = 10**log_beta · Π a_j**nu_ij
    nu: tuple                     # ((codigo_componente, nu), ...)
    cap_of: Optional[str] = None  # S0: código da espécie aquosa limitada pela solubilidade
    water_ref: bool = False       # constante referida a água 55,6 mol/L (converter para a_água = 1)

    def nu_map(self) -> dict:
        return dict(self.nu)

    def components(self) -> set:
        return {c for c, _ in self.nu if c != SOLVENT}


@dataclass(frozen=True)
class ActivityModel:
    """Modelo de coeficientes de atividade.

    model         : 'ideal' (γ = 1), 'dh_ext' (Debye–Hückel estendida) ou 'davies'.
    charges       : {código do componente: z}. A carga de cada espécie é Σ ν_ij z_j.
    ion_size      : å padrão (Å) — só Debye–Hückel estendida.
    ion_sizes     : {código de componente ou espécie: å (Å)}, sobrepõe o padrão.
    ionic_strength: I fixa (mol L⁻¹, meio iônico). None = calculada da solução.
    """
    model: str = "ideal"
    charges: dict = field(default_factory=dict)
    ion_size: float = DH_ION_SIZE
    ion_sizes: dict = field(default_factory=dict)
    ionic_strength: Optional[float] = None
    A: float = DH_A
    B: float = DH_B
    davies_b: float = DAVIES_B

    def __post_init__(self):
        if self.model not in MODEL_NAMES:
            raise ValueError(f"modelo de atividade desconhecido: {self.model!r}")

    @property
    def active(self) -> bool:
        return self.model != "ideal"

    def log10_gamma(self, z: np.ndarray, size: np.ndarray, I: float) -> np.ndarray:
        if not self.active or I <= 0.0:
            return np.zeros_like(z, dtype=float)
        sI = math.sqrt(I)
        if self.model == "davies":
            return -self.A * z * z * (sI / (1.0 + sI) - self.davies_b * I)
        return -self.A * z * z * sI / (1.0 + self.B * size * sI)


IDEAL = ActivityModel()


def debye_huckel_log_gamma(z: float, I: float, size: float = DH_ION_SIZE,
                           A: float = DH_A, B: float = DH_B) -> float:
    """log10 γ pela Debye–Hückel estendida (função escalar, útil para conferência)."""
    sI = math.sqrt(max(I, 0.0))
    return -A * z * z * sI / (1.0 + B * size * sI)


def davies_log_gamma(z: float, I: float, b: float = DAVIES_B, A: float = DH_A) -> float:
    """log10 γ pela equação de Davies (função escalar, útil para conferência)."""
    sI = math.sqrt(max(I, 0.0))
    return -A * z * z * (sI / (1.0 + sI) - b * max(I, 0.0))


@dataclass
class Result:
    ph: Optional[float]
    free: dict            # [C_j] mol L⁻¹ (componentes fixos incluídos)
    species: dict         # c_i mol L⁻¹ (espécies aquosas)
    solids: dict          # m_s mol L⁻¹ (sólido precipitado), por código S0
    implied_totals: dict  # T_j recalculado a partir da solução
    fractions: dict       # comp -> {código -> fração de T_j} (espécies e sólidos)
    residual: float       # máx |balanço|/escala e |saturação| no ponto final
    iterations: int
    active_caps: list = field(default_factory=list)
    converged: bool = True
    message: str = ""
    dissolved: dict = field(default_factory=dict)  # total dissolvido por componente (sem sólido)
    ionic_strength: float = 0.0        # I (mol L⁻¹), calculada ou fixada
    log_gamma: dict = field(default_factory=dict)  # log10 γ por componente e espécie aquosa
    activity_model: str = "ideal"
    I_iterations: int = 0
    warnings: list = field(default_factory=list)


def select_species(species, allowed, kinds=None, codes=None):
    """Mantém as espécies cujos componentes estão em `allowed` (a água é sempre permitida).

    Um S0 só é mantido se a espécie aquosa que ele limita também estiver selecionada.
    """
    allowed = set(allowed) | {SOLVENT}
    kinds = set(kinds) if kinds is not None else None
    codes = set(codes) if codes is not None else None
    out = []
    for s in species:
        if kinds is not None and s.kind not in kinds:
            continue
        if codes is not None and s.code not in codes:
            continue
        if s.components() <= allowed:
            out.append(s)
    aq_codes = {s.code for s in out if s.kind not in SOLID_KINDS}
    return [s for s in out if s.kind != "S0" or s.cap_of in aq_codes]


def solid_key(s) -> tuple:
    """Estequiometria do sólido sem a água (pareia S0 e Ks do mesmo sólido; hidratos juntos)."""
    return tuple(sorted((j, float(v)) for j, v in s.nu if j != SOLVENT))


def apply_solid_mode(species, mode: str = "S0"):
    """Escolhe a representação dos sólidos que têm as duas formas na seleção.

    mode='S0' (padrão): sólido com S0 usa S0; os Ks de mesma estequiometria saem.
    mode='Ks': sólido com Ks usa Ks; o S0 de mesma estequiometria sai.
    Sólidos com uma só forma ficam como estão."""
    if mode not in ("S0", "Ks"):
        raise ValueError(f"modo de sólidos desconhecido: {mode!r}")
    other = "Ks" if mode == "S0" else "S0"
    keys = {solid_key(s) for s in species if s.kind == mode}
    return [s for s in species if not (s.kind == other and solid_key(s) in keys)]


class _Singular(Exception):
    """Jacobiano singular (sólidos ativos linearmente dependentes)."""


def _maxabs(a: np.ndarray) -> float:
    return float(np.max(np.abs(a))) if a.size else 0.0


def solve(species, totals, fixed=None, tol=1e-11, maxit=200, max_outer=30,
          activity: Optional[ActivityModel] = None, I_tol=1e-10, max_I_iter=100) -> Result:
    """Resolve o equilíbrio (ver _solve_once). Se o Newton parar num ponto que não é solução
    (resíduo alto), tenta de novo a partir de outros chutes de pH (2, 7 e 12)."""
    kw = dict(tol=tol, maxit=maxit, max_outer=max_outer, activity=activity, I_tol=I_tol, max_I_iter=max_I_iter)
    r = _solve_once(species, totals, fixed, **kw)
    if r.converged or PROTON in (fixed or {}):
        return r
    for ph0 in (2.0, 7.0, 12.0):
        try:
            r2 = _solve_once(species, totals, fixed, h_guess=10.0 ** -ph0, **kw)
        except (RuntimeError, ValueError, np.linalg.LinAlgError):
            continue
        if r2.converged:
            return r2
    return r


def _solve_once(species, totals, fixed=None, tol=1e-11, maxit=200, max_outer=30,
                activity: Optional[ActivityModel] = None, I_tol=1e-10, max_I_iter=100,
                h_guess: Optional[float] = None) -> Result:
    """Resolve o equilíbrio para os totais dados.

    totals  : {código: T_j} em mol L⁻¹ (H+ pode ser negativo).
    fixed   : {código: atividade} para componentes com a dimensão fixada (ex.: H+ por pH).
    activity: modelo de atividade (padrão: ideal, γ = 1).
    Lança ValueError (entrada inválida) ou RuntimeError (não convergiu).
    """
    activity = activity or IDEAL
    fixed = {j: float(v) for j, v in (fixed or {}).items()}
    if any(v <= 0 for v in fixed.values()):
        raise ValueError("valores fixos (atividades) devem ser > 0")

    aq = [s for s in species if s.kind not in SOLID_KINDS]
    caps = [s for s in species if s.kind in SOLID_KINDS]
    aq_idx = {s.code: i for i, s in enumerate(aq)}
    for c in caps:
        if c.kind == "S0" and c.cap_of not in aq_idx:
            raise ValueError(f"S0 {c.code} aponta para espécie aquosa ausente ({c.cap_of})")

    comps = sorted({j for s in species for j in s.components()} | set(totals) | set(fixed))
    comps = [j for j in comps if j != SOLVENT]
    cidx = {j: k for k, j in enumerate(comps)}
    unk = [j for j in comps if j not in fixed]
    for j in unk:
        if j not in totals and j != PROTON:
            raise ValueError(f"componente {j} sem total informado")
    Tu = np.array([float(totals.get(j, 0.0)) for j in unk], dtype=float)
    scale = np.maximum(np.abs(Tu), SCALE_FLOOR)
    uidx = np.array([cidx[j] for j in unk], dtype=int)
    fidx = np.array([cidx[j] for j in fixed], dtype=int)
    lnfix = np.log(np.array([fixed[j] for j in fixed], dtype=float))

    Nq = np.zeros((len(aq), len(comps)))
    for i, s in enumerate(aq):
        for j, nu in s.nu:
            if j in cidx:
                Nq[i, cidx[j]] = nu
    lnB = np.array([effective_log_beta(s) * LN10 for s in aq], dtype=float)

    Nc = np.zeros((len(caps), len(comps)))
    for k, s in enumerate(caps):
        for j, nu in s.nu:
            if j in cidx:
                Nc[k, cidx[j]] = nu
    is_s0 = np.array([c.kind == "S0" for c in caps], dtype=bool)
    tgt = np.array([aq_idx[c.cap_of] if c.kind == "S0" else 0 for c in caps], dtype=int)
    # S0: ln So; Ks: ln K_f (formação do sólido, convertida para a_água = 1 se water_ref)
    lnSo = np.array([(c.log_beta if c.kind == "S0" else effective_log_beta(c)) * LN10 for c in caps],
                    dtype=float)
    # linha do jacobiano da condição de saturação: S0 → ν da espécie alvo; Ks → ν do sólido
    Gq = np.array([Nq[tgt[k]] if is_s0[k] else Nc[k] for k in range(len(caps))]).reshape(len(caps), len(comps))

    # --- atividade: cargas e tamanhos iônicos -------------------------------------
    lnB0, lnfix0, lnSo0 = lnB.copy(), lnfix.copy(), lnSo.copy()
    fc_now = np.zeros(len(comps))
    use_act = activity.active
    if use_act:
        missing = [j for j in comps if j not in activity.charges]
        if missing:
            raise ValueError(f"{MODEL_NAMES[activity.model]}: carga desconhecida para o(s) componente(s) {missing}")
        if activity.ionic_strength is not None and activity.ionic_strength < 0:
            raise ValueError("força iônica fixa deve ser ≥ 0")
    zc = np.array([float(activity.charges.get(j, 0)) for j in comps])
    zq = Nq @ zc
    sz = activity.ion_sizes
    ac = np.array([float(sz.get(j, activity.ion_size)) for j in comps])
    aq_size = np.array([float(sz.get(s.code, activity.ion_size)) for s in aq])
    lnfc = np.zeros(len(comps))
    lnfq = np.zeros(len(aq))

    def apply_gamma(I):
        """Atualiza ln β, ln[C]_fixo e ln So para γ(I); devolve (lnfc, lnfq)."""
        nonlocal lnB, lnfix, lnSo, fc_now
        fc = activity.log10_gamma(zc, ac, I) * LN10
        fq = activity.log10_gamma(zq, aq_size, I) * LN10
        lnB = lnB0 + Nq @ fc - fq
        lnfix = lnfix0 - fc[fidx] if fidx.size else lnfix0
        lnSo = np.where(is_s0, lnSo0 - fq[tgt], lnSo0) if tgt.size else lnSo0
        fc_now = fc
        return fc, fq

    def saturation(lnx, lnc):
        """Condição de saturação de todos os sólidos (0 = saturado; > 0 supersaturado), em ln.
        S0: ln c_alvo − ln So(γ); Ks: Σ ν (ln x + ln γ) + ln K_f."""
        if not len(caps):
            return np.zeros(0)
        g_s0 = (lnc[tgt] if len(aq) else np.zeros(len(caps))) - lnSo
        g_ks = Nc @ (lnx + fc_now) + lnSo
        return np.where(is_s0, g_s0, g_ks)

    def ionic_strength(x, c):
        return 0.5 * (float(np.sum(x * zc * zc)) + float(np.sum(c * zq * zq)))

    def lnx_full(u):
        lnx = np.zeros(len(comps))
        lnx[uidx] = u
        lnx[fidx] = lnfix
        return lnx

    state: dict = {}

    def evaluate(u, m, act):
        # passos de teste do Newton podem estourar exp(); o line search os rejeita (resíduo inf/NaN)
        with np.errstate(over="ignore", invalid="ignore"):
            return _evaluate(u, m, act)

    def _evaluate(u, m, act):
        lnx = lnx_full(u)
        lnc = lnB + Nq @ lnx
        c = np.exp(lnc)
        x = np.exp(lnx)
        F = x[uidx] + (Nq.T @ c)[uidx] - Tu
        # magnitude dos termos do balanço: o resíduo é relativo a ela (e a |T_j|), e não só a
        # |T_j| — com T_H+ ≈ 0 e espécies protonadas ~10⁻² mol/L, |T_j| sozinho mal escala F_H.
        mag = x[uidx] + (np.abs(Nq).T @ c)[uidx]
        if act:
            A = np.array(act, dtype=int)
            F = F + (Nc[A].T @ m)[uidx]
            mag = mag + (np.abs(Nc[A]).T @ np.abs(m))[uidx]
            G = saturation(lnx, lnc)[A]
        else:
            G = np.zeros(0)
        state["mag"] = mag
        return F, G, c, x, lnc

    def scaled(F, G):
        with np.errstate(over="ignore", invalid="ignore"):
            return _scaled(F, G)

    def _scaled(F, G):
        parts = []
        if F.size:
            parts.append(F / np.maximum(scale, state.get("mag", scale)))
        if G.size:
            parts.append(G)
        return np.concatenate(parts) if parts else np.zeros(0)

    def jacobian(c, x, act):
        nu_, na = len(unk), len(act)
        J = np.zeros((nu_ + na, nu_ + na))
        if nu_:
            M = Nq.T @ (Nq * c[:, None])
            J[:nu_, :nu_] = M[np.ix_(uidx, uidx)] + np.diag(x[uidx])
        if na:
            A = np.array(act, dtype=int)
            J[:nu_, nu_:] = Nc[A][:, uidx].T
            J[nu_:, :nu_] = Gq[A][:, uidx]
        return J

    def newton(u, m, act):
        u, m = u.copy(), m.copy()
        n_var = len(unk) + len(act)
        if n_var == 0:
            return u, m, 0.0, 0
        F, G, c, x, _ = evaluate(u, m, act)
        res = _maxabs(scaled(F, G))
        for it in range(maxit):
            if res < tol:
                return u, m, res, it
            J = jacobian(c, x, act)
            try:
                dw = -np.linalg.solve(J, np.concatenate([F, G]))
            except np.linalg.LinAlgError:
                raise _Singular()
            du, dm = dw[: len(unk)], dw[len(unk):]
            lam = 1.0
            if du.size:
                big = float(np.max(np.abs(du)))
                if big > 2.0:
                    lam = 2.0 / big
            while True:
                un, mn = u + lam * du, m + lam * dm
                Fn, Gn, cn, xn, _ = evaluate(un, mn, act)
                resn = _maxabs(scaled(Fn, Gn))
                if resn < res or lam < 1e-8:
                    break
                lam *= 0.5
            u, m, F, G, c, x, res = un, mn, Fn, Gn, cn, xn, resn
        flags["ok"] = False  # devolve o último iterado; o chamador decide o que fazer
        return u, m, res, maxit

    def active_set(u, m, act):
        """Conjunto ativo: retira sólidos com m < 0 (o mais negativo por vez) e acrescenta um
        sólido por vez, o mais supersaturado. Um sólido que torna o jacobiano singular (regra das
        fases: dependente dos já ativos) é bloqueado nesta resolução."""
        its = 0
        blocked: set = set()
        for _ in range(max_outer + 2 * len(caps)):
            flags["ok"] = True
            try:
                u_new, m_new, _, its = newton(u, m, act)
            except _Singular:
                if not act:
                    raise RuntimeError("jacobiano singular (sistema sem solução única)")
                k_bad = act[-1]
                blocked.add(k_bad)
                act, m = act[:-1], m[:-1]
                continue
            u, m = u_new, m_new
            if m.size and float(np.min(m)) < -1e-15:
                drop = int(np.argmin(m))
                act = act[:drop] + act[drop + 1:]
                m = np.delete(m, drop)
                continue
            lnx = lnx_full(u)
            g = saturation(lnx, lnB + Nq @ lnx)
            cand = [(g[k], k) for k in range(len(caps)) if k not in act and k not in blocked and g[k] > 1e-9]
            if not cand:
                break
            act = act + [max(cand)[1]]
            m = np.append(m, 0.0)
        else:
            raise RuntimeError("conjunto de sólidos ativos não estabilizou")
        return u, m, act, its

    def _prescale(u):
        """Chute inicial coerente: baixa ln[C_j] enquanto as espécies que contêm j somam muito mais
        que T_j (evita estouro com espécies polinucleares, ex.: Cu3(OH)4 em pH alto)."""
        u = u.copy()
        absN = np.abs(Nq)
        for _ in range(60):
            lnx = lnx_full(u)
            lnc = lnB + Nq @ lnx
            changed = False
            for k, j in enumerate(unk):
                if j == PROTON or Tu[k] <= 0:
                    continue
                cj = cidx[j]
                rows = absN[:, cj] > 0
                terms = [lnx[cj]]
                if rows.any():
                    terms += list(np.log(absN[rows, cj]) + lnc[rows])
                lnS = float(np.logaddexp.reduce(np.array(terms)))
                excess = lnS - math.log(Tu[k])
                if excess > math.log(10.0):
                    nmax = float(absN[rows, cj].max()) if rows.any() else 1.0
                    u[k] -= min(excess / max(nmax, 1.0), 30.0)
                    changed = True
            if not changed:
                break
        return u

    # Conjunto ativo de sólidos: começa vazio; adiciona S0 supersaturados e
    # remove os que ficam com m < 0. Com Debye–Hückel, laço externo em I.
    act: list = []
    flags = {"ok": True}
    m = np.zeros(0)
    u = np.log(np.maximum(np.abs(Tu), SCALE_FLOOR)) if Tu.size else np.zeros(0)
    if PROTON in unk:
        # chute para H+: T_H < 0 (excesso de base) → [H+] ≈ Kw/|T_H|; T_H ≥ 0 → [H+] ≈ max(T_H, 1e-7)
        kH = unk.index(PROTON)
        tH = float(Tu[kH])
        u[kH] = math.log(1e-14 / max(-tH, 1e-7)) if tH < 0 else math.log(max(tH, 1e-7))
        if h_guess is not None:
            u[kH] = math.log(h_guess)
    u = _prescale(u)
    I = 0.0
    I_its = 0
    if use_act and activity.ionic_strength is not None:
        I = float(activity.ionic_strength)
        lnfc, lnfq = apply_gamma(I)
        u, m, act, its = active_set(u, m, act)
        I_its = 1
    elif use_act:
        u, m, act, its = active_set(u, m, act)          # 1ª passada: γ = 1
        for I_its in range(1, max_I_iter + 1):
            lnx = lnx_full(u)
            I_new = ionic_strength(np.exp(lnx), np.exp(lnB + Nq @ lnx))
            if abs(I_new - I) <= I_tol + 1e-8 * I_new:
                I = I_new
                break
            I = I_new
            lnfc, lnfq = apply_gamma(I)
            u, m, act, its = active_set(u, m, act)
        else:
            raise RuntimeError(f"força iônica não convergiu em {max_I_iter} iterações (I = {I:.4g} mol/L)")
    else:
        u, m, act, its = active_set(u, m, act)

    F, G, c, x, _ = evaluate(u, m, act)
    res = _maxabs(scaled(F, G))
    implied = x + Nq.T @ c
    if act:
        implied = implied + Nc[np.array(act, dtype=int)].T @ m

    free = {j: float(x[cidx[j]]) for j in comps}
    species_c = {s.code: float(c[i]) for i, s in enumerate(aq)}
    solids = {caps[k].code: float(mv) for k, mv in zip(act, m)}
    impl = {j: float(implied[cidx[j]]) for j in comps}
    ph = None
    if PROTON in free:
        ph = -(math.log10(free[PROTON]) + lnfc[cidx[PROTON]] / LN10)   # pH = −log a_H+
    if not use_act:
        I = ionic_strength(x, c)  # informativa (γ = 1)
    log_gamma = {j: float(lnfc[cidx[j]] / LN10) for j in comps}
    log_gamma.update({s.code: float(lnfq[i] / LN10) for i, s in enumerate(aq)})
    warnings = []
    lim = I_LIMITS.get(activity.model)
    if use_act and lim is not None and I > lim:
        warnings.append(f"I = {I:.3g} mol/L > {lim} mol/L: {MODEL_NAMES[activity.model]} "
                        f"fora da faixa usual de validade")

    # Distribuição só com espécies dissolvidas: denominador = total dissolvido de cada componente
    # (componente livre + espécies aquosas), sem o sólido precipitado.
    dissolved = {j: float(x[cidx[j]] + np.dot(Nq[:, cidx[j]], c)) for j in comps}
    fractions = {}
    for j in comps:
        if j in fixed or float(totals.get(j, 0.0)) == 0.0:
            continue
        Td = dissolved[j]
        if Td <= 0.0:
            continue
        cj = cidx[j]
        fractions[j] = {s.code: float(Nq[i, cj] * c[i] / Td)
                        for i, s in enumerate(aq) if Nq[i, cj] != 0}

    return Result(
        ph=ph,
        free=free,
        species=species_c,
        solids=solids,
        implied_totals=impl,
        fractions=fractions,
        dissolved=dissolved,
        residual=res,
        iterations=its,
        active_caps=[caps[k].code for k in act],
        converged=flags["ok"],
        message="" if flags["ok"] else f"não convergiu em {maxit} iterações (resíduo {res:.3e})",
        ionic_strength=float(I),
        log_gamma=log_gamma,
        activity_model=activity.model,
        I_iterations=I_its,
        warnings=warnings,
    )


def ph_curve(species, totals, ph_values, ref=None, activity: Optional[ActivityModel] = None):
    """Varre o pH com a_H+ fixa. `totals` são os ligantes/metais (sem H+).

    Retorna concentrações, frações relativas ao componente `ref` e o total de H+
    implícito (prótons adicionados, mol L⁻¹, negativo para base) em cada pH.
    """
    if not totals:
        raise ValueError("informe ao menos um total")
    ref = ref or next(iter(totals))
    aq_codes = [s.code for s in species if s.kind not in SOLID_KINDS]
    cap_codes = [s.code for s in species if s.kind in SOLID_KINDS]
    out = {
        "ph": [float(p) for p in ph_values],
        "ref": ref,
        "species": {c: [] for c in aq_codes},
        "fractions": {c: [] for c in aq_codes},
        "free": [],  # fração do componente livre (ref) em relação ao total
        "solids": {c: [] for c in cap_codes},
        "H_total": [],
        "residual": [],
        "ionic_strength": [],
    }
    for ph in ph_values:
        r = solve(species, totals, fixed={PROTON: 10.0 ** (-float(ph))}, activity=activity)
        if not r.converged:
            raise RuntimeError(r.message)
        for c in aq_codes:
            out["species"][c].append(r.species.get(c, 0.0))
            out["fractions"][c].append(r.fractions.get(ref, {}).get(c, 0.0))
        td = r.dissolved.get(ref, 0.0)
        out["free"].append(r.free.get(ref, 0.0) / td if td > 0 else 0.0)
        for c in cap_codes:
            out["solids"][c].append(r.solids.get(c, 0.0))
        out["H_total"].append(r.implied_totals.get(PROTON, float("nan")))
        out["residual"].append(r.residual)
        out["ionic_strength"].append(r.ionic_strength)
    return out


def monte_carlo(species, totals, fixed=None, sd=0.05, n=300, seed=0,
                activity: Optional[ActivityModel] = None):
    """Propagação de incerteza: log β ~ N(log β, sd) em cada espécie (sd em unidades de log10).

    O sd não vem da planilha; é um parâmetro do usuário (padrão 0,05).
    """
    rng = np.random.default_rng(seed)
    ph_vals, sp_vals, fails = [], {}, 0
    for _ in range(n):
        pert = [
            replace(s, log_beta=s.log_beta + float(rng.normal(0.0, sd)))
            for s in species
        ]
        try:
            r = solve(pert, totals, fixed, activity=activity)
            if not r.converged:
                raise RuntimeError(r.message)
        except (RuntimeError, ValueError, FloatingPointError, OverflowError):
            fails += 1
            continue
        if r.ph is not None:
            ph_vals.append(r.ph)
        for code, val in r.species.items():
            sp_vals.setdefault(code, []).append(val)

    def stats(v):
        arr = np.asarray(v, dtype=float)
        return {
            "mean": float(arr.mean()),
            "std": float(arr.std(ddof=1)) if arr.size > 1 else 0.0,
            "n": int(arr.size),
        }

    return {
        "n_ok": n - fails,
        "n_fail": fails,
        "sd_logbeta": sd,
        "pH": stats(ph_vals) if ph_vals else None,
        "species": {c: stats(v) for c, v in sp_vals.items()},
    }
