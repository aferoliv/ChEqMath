"""Incorpora a base do Visual MINTEQ (thermo.vdb, type6.vdb, comp_2008.vdb, gases.vdb, analyt09.vdb)
à planilha componentes_e_especies_ChEq_Math.xlsx (v2).

- Preserva a planilha do usuário (fórmulas da aba Species, abas pKa e Relações), só acrescenta colunas
  e linhas, e corrige as cargas máximas indicadas em FIX_QMAX.
- Componentes MINTEQ equivalentes a componentes existentes são mapeados (MAP). Quando a forma
  MINTEQ não é a forma totalmente desprotonada usada na planilha (NH4+, H3BO3, HS-, Cr(OH)2+),
  as espécies são reescritas na base da planilha (ver transform()).
- Espécies aquosas -> aba 'Species MINTEQ' (tipos ABB/complex); sólidos -> tipo 'Ks' (log Ks de
  dissolução). Espécies com e-, componentes de sorção/DOM ou carga inconsistente -> aba
  'MINTEQ rejeitadas'.

Uso: python build_sheet.py PLANILHA_ENTRADA PLANILHA_SAIDA PASTA_VDB
     (PASTA_VDB com thermo.vdb, type6.vdb, comp_2008.vdb, gases.vdb, analyt09.vdb)
Depois, recalcule a planilha (openpyxl grava as fórmulas sem valores em cache, e o importador lê
valores): abrir e salvar no Excel, ou
     soffice --headless --calc --convert-to xlsx --outdir SAIDA_DIR PLANILHA_SAIDA
Rode sobre a planilha SEM as abas MINTEQ (ex.: a cópia em data/antigos), senão as colunas/linhas
novas são acrescentadas de novo.
"""
import math
import re
import sys
from collections import Counter, OrderedDict

import openpyxl
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill

from parse_vdb import analytic, components, records3

sys.path.insert(0, __import__("os").path.dirname(__file__))

R_GAS = 8.314462618e-3  # kJ mol-1 K-1
T0 = 298.15
LN10 = math.log(10)
WATER, PROTON = "0001", "0002"

# componente da planilha -> ID MINTEQ
MAP = {"0001": 2, "0002": 330, "0003": 992, "0004": 20, "0005": 30, "0008": 490, "0013": 100,
       "0014": 917, "0016": 90, "0096": 130, "0017": 150, "0018": 140, "0019": 160, "0095": 180,
       "0021": 212, "0022": 967, "0023": 200, "0024": 211, "0025": 231, "0027": 955, "0028": 959,
       "0029": 969, "0032": 963, "0033": 280, "0034": 281, "0044": 270, "0035": 983, "0037": 996,
       "0038": 994, "0047": 182, "0092": 410, "0051": 986, "0093": 440, "0055": 975, "0057": 958,
       "0060": 460, "0059": 470, "0091": 500, "0061": 540, "0094": 492, "0063": 491, "0065": 991,
       "0066": 600, "0068": 988, "0070": 580, "0071": 997, "0078": 732, "0079": 730, "0080": 734,
       "0081": 993, "0086": 812, "0090": 950}
# componentes MINTEQ cuja forma não é a da planilha: nome da espécie MINTEQ que É o componente da planilha
# (também para componentes novos escritos como hidroxocomplexos: passam ao aquoíon/forma mais protonada)
TRANSFORM = {490: "NH3 (aq)", 90: "H2BO3-", 730: "S-2", 211: "Cr+3",
             361: "Hg+2", 790: "Sn+2", 791: "Sn+4", 871: "Tl+3", 740: "Sb(OH)2+", 741: "Sb(OH)5 (aq)",
             803: "Ti(OH)3+", 903: "VO2+"}
# ácidos fortes cuja forma protonada não está na base: pKa na aba pKa (conta para n_H; não gera espécie)
STRONG_PKA = {  # código ou ID MINTEQ -> ([pKa...], fonte)
    "0095": ([-6.2], "Lange's 1999, Tab. 8.7 (HCl)"),
    "0096": ([-8.72], "Lange's 1999, Tab. 8.7 (HBr)"),
    "0094": ([-1.37], "Lange's 1999, Tab. 8.7 (HNO3)"),
    380: ([-8.56], "Lange's 1999, Tab. 8.7 (HI)"),        # I-
    181: ([-1.6], "Lange's 1999, Tab. 8.7; CRC (Perrin 1982) (HClO4)"),
    762: ([-3, 1.66], "pKa1 ≈ −3 aproximado (ácido forte, não consta das fontes); pKa2 Lange's 1999, Tab. 8.7"),
    813: ([-3], "≈ −3 aproximado (ácido sulfônico forte; não consta das fontes)"),   # PFOS
}
# correções de carga máxima (coluna B da aba components)
FIX_QMAX = {"0066": (2, "Pb(2+): carga máxima estava 0"),
            "0094": (0, "nitrato: carga máxima = carga de HNO3 (0); n_H = 1 pela aba pKa"),
            "0037": (1, "glutamato: carga máxima 0 → 1 (H3Glu+, como na aba pKa)"),
            **{c: (q, f"{n}: carga máxima = carga da forma totalmente protonada (SMILES), igual à aba pKa")
               for c, q, n in [("0010", 2, "arginina"), ("0026", 1, "cisteína"), ("0040", 1, "glifosato"),
                               ("0041", 1, "guanidina"), ("0043", 2, "HEPES"), ("0048", 2, "histidina"),
                               ("0049", 1, "iminodiacetato"), ("0050", 1, "isoleucina"), ("0052", 1, "leucina"),
                               ("0056", 1, "metionina"), ("0062", 2, "nicotina"), ("0069", 1, "fenilalanina"),
                               ("0073", 1, "piperidina"), ("0075", 1, "prolina"), ("0077", 1, "serina"),
                               ("0083", 1, "treonina"), ("0087", 1, "triptofano"), ("0088", 1, "tirosina"),
                               ("0089", 1, "valina")]},
            "0053": (2, "lisina: H3Lys2+ (dois grupos amino); a aba pKa diz 1"),
            "0072": (2, "piperazina: H2Pip2+ (dois N); a aba pKa diz 1"),
            "0046": (1, "hidroxilamina: NH3OH+ (carga max 1, como na aba pKa)")}
SKIP_COMP = {1, 127, 144, 145, 146, 904, 998, 999}   # e-, BLsite, DOM1-3, Xtest, H+1D, OH-D
SKIP_COMP_FROM = 1090                                # SOC%, Clay%, sítios de sorção, DOC ...
ORGANIC_FROM = 812

REFS_FIXED = [
    ("Martell & Smith", "Martell, A. E.; Smith, R. M. Critical Stability Constants, vols. 1–6. Plenum Press, "
                        "New York, 1974–1989."),
    ("Lange's", "Dean, J. A. (ed.) Lange's Handbook of Chemistry, 15th ed. McGraw-Hill, New York, 1999."),
    ("CRC", "Rumble, J. R. (ed.) CRC Handbook of Chemistry and Physics. CRC Press, Boca Raton (edição mais recente)."),
    ("Visual MINTEQ", "Gustafsson, J. P. Visual MINTEQ (base de dados thermo.vdb, type6.vdb, comp_2008.vdb, "
                      "gases.vdb, analyt09.vdb). KTH Royal Institute of Technology, Estocolmo."),
]
KNOWN = {
    "NIST": "Smith, R. M.; Martell, A. E.; Motekaitis, R. J. NIST Critically Selected Stability Constants of "
            "Metal Complexes Database, NIST Standard Reference Database 46 (versão indicada no código). NIST, "
            "Gaithersburg.",
    "MTQ3.11": "Allison, J. D.; Brown, D. S.; Novo-Gradac, K. J. MINTEQA2/PRODEFA2, a geochemical assessment model "
               "for environmental systems: version 3.0 user's manual. EPA/600/3-91/021, US EPA, 1991 "
               "(base de dados v3.11).",
    "PlumBus82": "Plummer, L. N.; Busenberg, E. Geochim. Cosmochim. Acta 1982, 46, 1011–1040.",
    "NEA_2001": "Lemire, R. J. et al. Chemical Thermodynamics of Neptunium and Plutonium. NEA/OECD, Elsevier, 2001.",
    "NEA_2003": "Guillaumont, R. et al. Update on the Chemical Thermodynamics of Uranium, Neptunium, Plutonium, "
                "Americium and Technetium. NEA/OECD, Elsevier, 2003.",
    "Rand09": "Rand, M. et al. Chemical Thermodynamics of Thorium. NEA/OECD, 2009.",
    "NEA_2009": "Rand, M. et al. Chemical Thermodynamics of Thorium. NEA/OECD, 2009.",
    "CODATA89": "Cox, J. D.; Wagman, D. D.; Medvedev, V. A. CODATA Key Values for Thermodynamics. Hemisphere, New "
                "York, 1989.",
    "Nord90": "Nordstrom, D. K. et al. Revised chemical equilibrium data for major water–mineral reactions and "
              "their limitations. In: Chemical Modeling of Aqueous Systems II, ACS Symp. Ser. 416, 1990, 398–413.",
    "Bard85": "Bard, A. J.; Parsons, R.; Jordan, J. Standard Potentials in Aqueous Solution. Marcel Dekker, New "
              "York, 1985.",
    "BallNord98": "Ball, J. W.; Nordstrom, D. K. J. Chem. Eng. Data 1998, 43, 895–918.",
    "LiuMill99": "Liu, X.; Millero, F. J. Geochim. Cosmochim. Acta 1999, 63, 3487–3497.",
    "PHREEQC": "Base phreeqc.dat: Parkhurst, D. L.; Appelo, C. A. J. User's guide to PHREEQC (Version 2). USGS "
               "WRIR 99-4259, 1999.",
    "ParkApp99": "Parkhurst, D. L.; Appelo, C. A. J. User's guide to PHREEQC (Version 2). USGS WRIR 99-4259, 1999.",
    "SCD": "IUPAC Stability Constants Database (SC-Database), Academic Software (versão indicada no código).",
}
UNKNOWN_REF = "Código da base Visual MINTEQ; citação completa a confirmar na documentação do Visual MINTEQ."


def known_ref(code):
    if code.replace(" ", "").startswith("NIST46"):
        return KNOWN["NIST"]
    if code.startswith("SCD"):
        return KNOWN["SCD"]
    return KNOWN.get(code, UNKNOWN_REF)


def sheet_name(name):
    """'Ca+2' -> 'Ca(2+)'; 'HCO3-' -> 'HCO3(-)'; 'CaCO3 (aq)' e nomes terminados em ')' ficam."""
    if name.endswith(")"):
        return name
    m = re.match(r"^(.*?[^\s+\-])([+-])(\d*)$", name)
    if not m:
        return name
    base, sign, n = m.groups()
    n = "" if n in ("", "1") else n
    return f"{base}({n}{sign})"


def main(src, dst, vdb):
    th, _, _ = records3(f"{vdb}/thermo.vdb")
    t6, _, _ = records3(f"{vdb}/type6.vdb")
    gases, _, _ = records3(f"{vdb}/gases.vdb")
    comps_m = {c["id"]: c for c in components(f"{vdb}/comp_2008.vdb")}
    an = analytic(f"{vdb}/analyt09.vdb")

    wb = openpyxl.load_workbook(src)                    # fórmulas preservadas
    wbv = openpyxl.load_workbook(src, data_only=True)   # valores (cache do Excel)
    wsc = wb["components"]
    log = []
    m2code = {}            # id MINTEQ -> código da planilha
    trans = {}             # id MINTEQ -> (h, w, logK_E, nome E)
    by_name = {r["name"]: r for r in th}

    # ---------- componentes existentes ----------
    existing = OrderedDict()
    for r in range(2, wsc.max_row + 1):
        code = wsc.cell(r, 4).value
        if not code:
            continue
        existing[str(code).strip()] = r
    for code, (q, why) in FIX_QMAX.items():
        r = existing[code]
        old = wsc.cell(r, 2).value
        wsc.cell(r, 2).value = q
        wsc.cell(r, 2).comment = Comment(f"v2: {why} (era {old})", "ChEqMath v2")
        log.append(f"carga máxima corrigida: {wsc.cell(r, 1).value} {old} → {q} ({why})")

    # novas colunas H.. da aba components
    hdr = ["å (Å)", "b (Truesdell–Jones)", "MM (g/mol)", "MINTEQ ID", "MINTEQ nome",
           "transformação MINTEQ → componente", "observação"]
    for k, h in enumerate(hdr):
        c = wsc.cell(1, 12 + k, h)   # a partir de L: H–K têm anotações do usuário
        c.font = Font(bold=True)
    wsc.cell(1, 2).comment = Comment("Carga da espécie totalmente protonada do sistema (metais: o aquoíon). "
                                     "z do componente = carga máxima − n_H, n_H = maior entre o nº de pKa da aba "
                                     "pKa e o maior k das espécies HkX das abas Species.", "ChEqMath v2")
    C_A, C_B, C_MW, C_ID, C_NM, C_TR, C_OBS = range(12, 19)

    def transform_of(mid):
        e = by_name[TRANSFORM[mid]]
        nu = {i: v for i, v in e["stoich"]}
        assert nu.pop(mid) == 1
        h, w = nu.pop(330, 0.0), nu.pop(2, 0.0)
        assert not nu, (e["name"], nu)
        trans[mid] = (h, w, e["nums"][1], e["name"])
        hp = f"{'−' if h > 0 else '+'} {abs(h):g} H+" if h else ""
        wp = f" {'−' if w > 0 else '+'} {abs(w):g} H2O" if w else ""
        return e, (f"{comps_m[mid]['name']} = componente {hp}{wp}  (log K = {-e['nums'][1]:+.3f}; "
                   f"espécie MINTEQ '{e['name']}')")

    for code, mid in MAP.items():
        m2code[mid] = code
        r = existing[code]
        c = comps_m[mid]
        if mid in TRANSFORM:
            e, desc = transform_of(mid)
            wsc.cell(r, C_TR, desc)
            a, b = e["nums"][5], e["nums"][6]
        else:
            a, b = c["a"], c["b"]
        if a:
            wsc.cell(r, C_A, a)
        if b:
            wsc.cell(r, C_B, b)
        wsc.cell(r, C_MW, c["mw"])
        wsc.cell(r, C_ID, mid)
        wsc.cell(r, C_NM, c["name"])
    wsc.cell(existing["0086"], C_OBS, "MINTEQ lista Tris com z = −1 e H-Tris com z = 0; aqui vale a carga da "
                                       "planilha (TRIS neutro, HTRIS+).")

    # novos componentes
    used = {int(c) for c in existing}
    nxt = max(used) + 1
    new_rows = []
    for mid, c in sorted(comps_m.items()):
        if mid in m2code or mid in SKIP_COMP or mid >= SKIP_COMP_FROM:
            continue
        code = f"{nxt:04d}"
        nxt += 1
        m2code[mid] = code
        z, a, b, desc = c["z"], c["a"], c["b"], None
        nm = sheet_name(c["name"])
        if mid in TRANSFORM:
            e, desc = transform_of(mid)
            z, a, b = e["nums"][4], e["nums"][5], e["nums"][6]
            nm = sheet_name(e["name"])
        if mid in (989, 987):
            nm = {989: "glyphosate (MINTEQ, GlyPhos(2-))", 987: "HEPES (MINTEQ, HEPES(-))"}[mid]
        cat1 = "ligand" if mid >= ORGANIC_FROM else ("metal" if z > 0 else "general")
        new_rows.append({"row": [nm, None, None, code, cat1, "minteq", None, None, None, None, None,
                                 a or None, b or None, c["mw"], mid, c["name"], desc,
                                 "componente da base Visual MINTEQ" + (
                                     "; não unificado com o da planilha (cargas/protonações diferentes)"
                                     if mid in (989, 987) else "")], "z": z, "mid": mid, "code": code})

    # ---------- referências ----------
    ref_no = OrderedDict()
    for k, (code, _) in enumerate(REFS_FIXED, start=1):
        ref_no[code] = k

    def ref(code):
        code = (code or "").strip()
        if not code or code == "n.a.":
            return None
        if code not in ref_no:
            ref_no[code] = len(ref_no) + 1
        return f"Ref {ref_no[code]}"

    # ---------- conversão de estequiometria ----------
    def convert(rec):
        """-> (nu {código: coef}, logK formação) na base da planilha, ou (None, motivo)."""
        nu, lk = {}, rec["nums"][1]
        for mid, v in rec["stoich"]:
            if mid == 1:
                return None, "envolve elétron (redox)"
            if mid in SKIP_COMP or mid >= SKIP_COMP_FROM:
                return None, f"componente de sorção/DOM/teste ({mid})"
            if mid not in comps_m:
                return None, f"componente {mid} ausente em comp_2008.vdb"
            if mid in trans:
                h, w, lkE, _ = trans[mid]
                tgt = [(m2code[mid], v), (PROTON, -h * v), (WATER, -w * v)]
                lk -= v * lkE
            else:
                tgt = [(m2code[mid], v)]
            for code, x in tgt:
                nu[code] = nu.get(code, 0.0) + x
        nu = {k: (int(round(v)) if abs(v - round(v)) < 1e-9 else round(v, 6)) for k, v in nu.items()
              if abs(v) > 1e-9}
        return nu, lk

    zc = {}
    for mid, code in m2code.items():
        zc[code] = comps_m[mid]["z"]
    for mid, (h, w, lkE, en) in trans.items():
        zc[m2code[mid]] = by_name[en]["nums"][4]
    zc["0086"] = 0
    def zcalc(nu):
        return sum(v * zc[k] for k, v in nu.items() if k != WATER)

    def key(nu):
        return tuple(sorted(nu.items()))

    # ---------- espécies curadas (aba Species do usuário) ----------
    wss, wssv = wb["Species"], wbv["Species"]
    curated = {}
    cur_rows = []
    for r in range(3, wss.max_row + 1):
        name, kind = wssv.cell(r, 1).value, wssv.cell(r, 2).value
        if not name or not kind:
            continue
        nu = {}
        for k in range(3):
            comp, coef = wssv.cell(r, 3 + k).value, wssv.cell(r, 7 + k).value
            if comp and coef:
                nu[str(comp).strip()] = int(coef)
        kd = str(kind).strip()
        lk = wssv.cell(r, 12).value
        cur_rows.append((r, name, kd, nu, lk))
        if kd != "S0":
            curated[key(nu)] = r

    # ---------- espécies aquosas MINTEQ ----------
    rejected, aq_rows, seen = [], [], {}
    for mid, (h, w, lkE, en) in trans.items():   # o próprio componente MINTEQ vira espécie
        c = comps_m[mid]
        nu = {m2code[mid]: 1, PROTON: -h}
        if w:
            nu[WATER] = -w
        fake = {"id": mid, "name": c["name"], "nums": [-by_name[en]["nums"][0], 0, 0, 0, c["z"], c["a"], c["b"], 0],
                "stoich": [], "mw": c["mw"], "ref_k": by_name[en]["ref_k"], "ref_h": by_name[en]["ref_h"]}
        aq_rows.append((fake, nu, -lkE))
    for rec in th:
        nu, lk = convert(rec)
        if nu is None:
            rejected.append(("aquosa", rec["id"], rec["name"], lk))
            continue
        if abs(zcalc(nu) - rec["nums"][4]) > 1e-6 and not any(k == "0086" for k in nu):
            rejected.append(("aquosa", rec["id"], rec["name"],
                             f"carga inconsistente: Σνz = {zcalc(nu):g}, MINTEQ z = {rec['nums'][4]:g}"))
            continue
        if list(nu.items()) in ([(next(iter(nu)), 1)],) and abs(lk) < 1e-9:
            continue   # é o próprio componente (ex.: NH3 (aq) na base NH3)
        aq_rows.append((rec, nu, lk))

    out_aq, dup_n = [], 0
    comparisons = {}
    for rec, nu, lk in aq_rows:
        k = key(nu)
        if len(nu) == 1 and list(nu.values())[0] == 1:
            continue
        if k in curated:
            comparisons.setdefault(curated[k], []).append((rec, lk))
            dup_n += 1
            continue
        if k in seen:
            rejected.append(("aquosa", rec["id"], rec["name"],
                             f"mesma estequiometria de '{seen[k]}' (mantida a 1ª)"))
            continue
        seen[k] = rec["name"]
        out_aq.append((rec, nu, lk))
    # carga máxima (coluna B) dos componentes novos: B = z + n_H (n_H: espécies HkX e aba pKa)
    n_h = Counter()
    for _, nu, _ in out_aq:
        if len(nu) == 2 and nu.get(PROTON, 0) > 0:
            (x,) = set(nu) - {PROTON}
            if nu[x] == 1 and float(nu[PROTON]).is_integer():
                n_h[x] = max(n_h[x], int(nu[PROTON]))
    pka_add = {}
    for key_, (vals, src) in STRONG_PKA.items():
        code_ = key_ if isinstance(key_, str) else m2code[key_]
        pka_add[code_] = (vals, src)
        n_h[code_] = max(n_h[code_], len(vals))
    for nr in new_rows:
        q = nr["z"] + n_h[nr["code"]]
        nr["row"][1] = int(q) if float(q).is_integer() else q
        wsc.append(nr["row"])
    log.append(f"{len(new_rows)} componentes novos (MINTEQ), códigos {new_rows[0]['code']}–{new_rows[-1]['code']}")
    # aba pKa: ácidos fortes
    wsp = wb["pKa"]
    # 2,2'-bipiridina: pKa1 = −0,5 (H2bipy2+), antes só pKa2 = 4,35
    for r in range(2, wsp.max_row + 1):
        if str(wsp.cell(r, 1).value or "").strip().lower().startswith("bipyridine"):
            old_v = [wsp.cell(r, k).value for k in range(2, 8)]
            if wsp.cell(r, 3).value == 4.35 and wsp.cell(r, 4).value is None:
                wsp.cell(r, 2, 2)
                wsp.cell(r, 3, -0.5)
                wsp.cell(r, 4, 4.35)
                wsp.cell(r, 8, "v2: pKa1 = −0,5 incluído (informado pelo usuário); carga max 1 → 2")
                log.append(f"aba pKa: bipiridina {old_v[:3]} → [2, −0,5, 4,35]")
    names_c = {wsc.cell(r, 4).value: wsc.cell(r, 1).value for r in range(2, wsc.max_row + 1)}
    # carga z dos componentes pela regra (B − n_H, n_H = nº de pKa da aba pKa), para nomear as espécies
    zc_sheet = {}
    _np = {}
    for r in range(2, wsp.max_row + 1):
        if wsp.cell(r, 1).value:
            _np[" ".join(str(wsp.cell(r, 1).value).split()).lower()] = sum(
                1 for k in range(3, 8) if isinstance(wsp.cell(r, k).value, (int, float)))
    for r in range(2, wsc.max_row + 1):
        cd, nm, qb = wsc.cell(r, 4).value, wsc.cell(r, 1).value, wsc.cell(r, 2).value
        if cd and nm is not None and isinstance(qb, (int, float)):
            k_ = " ".join(str(nm).split()).lower()
            k_ = {"hydroxilammina": "hydroxilammona"}.get(k_, k_)
            zc_sheet[cd] = qb - _np.get(k_, 0)
    qmax = {wsc.cell(r, 4).value: wsc.cell(r, 2).value for r in range(2, wsc.max_row + 1)}
    wsp.cell(1, 8, "fonte (v2)").font = Font(bold=True)
    for code_, (vals, src) in pka_add.items():
        nm_ = str(names_c[code_]).strip()
        row = [nm_, qmax[code_] if qmax[code_] is not None else 0] + vals + [None] * (5 - len(vals)) + [src]
        wsp.append(row)
        log.append(f"aba pKa: {nm_} {vals} ({src})")

    # ---------- espécies de protonação a partir da aba pKa (v2) ----------
    # Para cada componente (não metálico) com pKa na aba pKa e sem nenhuma espécie HkX nas abas
    # Species/MINTEQ: HkX com log β_k = soma dos k maiores pKa (pKa ≥ −1; ácidos fortes ficam só
    # na contagem de n_H). Coluna L = fórmula com as células da aba pKa (atualiza com a aba).
    import re as _re
    metal_re = _re.compile(r"\((I{1,3}|\d\+)\)")
    has_hk = set()
    for nu_ in [nu for _, _, kd, nu, _ in cur_rows if kd != "S0"] + [nu for _, nu, _ in out_aq]:
        if len(nu_) == 2 and nu_.get(PROTON, 0) > 0:
            (x_,) = set(nu_) - {PROTON}
            if nu_[x_] == 1:
                has_hk.add(x_)
    by_norm = {" ".join(str(v).split()).lower(): k for k, v in names_c.items() if v}
    aliases = {"acetic acid": "acetate", "hydroxilammona": "hydroxilammina"}
    n_new = 0
    for r in range(2, wsp.max_row + 1):
        nm_ = wsp.cell(r, 1).value
        if not nm_ or metal_re.search(str(nm_)):
            continue
        key_ = " ".join(str(nm_).split()).lower()
        code_ = by_norm.get(aliases.get(key_, key_))
        if code_ is None or code_ in has_hk or key_ in ("acid - strong", "base - strong", "test"):
            continue
        cells = [(wsp.cell(r, k).value, wsp.cell(r, k).coordinate) for k in range(3, 8)]
        cells = [(float(v), co) for v, co in cells if isinstance(v, (int, float)) and v >= -1]
        if not cells:
            continue
        cells.sort(key=lambda t: -t[0])              # maior pKa primeiro (1ª protonação)
        z_x = zc_sheet.get(code_)
        cname = str(names_c[code_]).strip()
        for k in range(1, len(cells) + 1):
            top = cells[:k]
            q = (z_x + k) if z_x is not None else None
            qtxt = "" if q is None else ("(0)" if q == 0 else f"({abs(int(q)) if abs(q) != 1 else ''}{'+' if q > 0 else '-'})")
            row_ = [f"H{k if k > 1 else ''}({cname}){qtxt}", "ABB", PROTON, code_, None, None, k, 1, None, None,
                    top[-1][0], "=" + "+".join(f"pKa!{co}" for _, co in top)]
            wss.append(row_)
            rr = wss.max_row
            wss.cell(rr, 26, f"v2: gerada da aba pKa (log β_{k} = soma dos {k} maiores pKa); K = pKa da etapa")
            n_new += 1
    log.append(f"espécies HkX geradas da aba pKa: {n_new}")

    # ---------- complexos de Lange's (Tab. 8.13) para ligantes sem complexos na base ----------
    from lange_complexes import DATA as L_DATA, LIGANDS as L_LIG, METALS as L_MET, PAGE as L_PAGE
    n_l = 0
    for lig, met, betas, note in L_DATA:
        lcode, labbr = L_LIG[lig]
        mref, zm = L_MET[met]
        mcode = mref if isinstance(mref, str) else m2code[mref]
        mname = met.split("(")[0]
        for n, lb in sorted(betas.items()):
            q = "" if zm == 1 else str(zm)
            name_ = f"{mname}({labbr}){n if n > 1 else ''}({q}+)"
            wss.append([name_, "complex", mcode, lcode, None, None, 1, n, None, None, lb, lb])
            rr = wss.max_row
            wss.cell(rr, 14, ref("Lange's"))
            obs = f"v2: Lange's 1999, Tab. 8.13, p. {L_PAGE[lig]} (log β{n}, 25 °C, I → 0)"
            if note:
                obs += f"; {note}"
            wss.cell(rr, 26, obs)
            n_l += 1
    log.append(f"complexos de Lange's (Tab. 8.13): {n_l}")

    log.append(f"aquosas MINTEQ: {len(out_aq)} novas, {dup_n} já na aba Species (comparação), "
               f"{sum(1 for x in rejected if x[0] == 'aquosa')} rejeitadas")

    # ---------- sólidos MINTEQ (Ks) ----------
    out_s, seen_s = [], {}
    s0_keys = {key({k: v for k, v in nu.items() if k != WATER}): (r, name) for r, name, kd, nu, lk in cur_rows
               if kd == "S0"}
    s0_comp = {}
    for rec in t6:
        nu, lk = convert(rec)
        if nu is None:
            rejected.append(("sólido", rec["id"], rec["name"], lk))
            continue
        if abs(zcalc(nu)) > 1e-6:
            rejected.append(("sólido", rec["id"], rec["name"], f"sólido com carga Σνz = {zcalc(nu):g}"))
            continue
        if rec["name"] in seen_s:
            rejected.append(("sólido", rec["id"], rec["name"], "nome repetido (mantido o 1º)"))
            continue
        seen_s[rec["name"]] = 1
        kd = key({k: v for k, v in nu.items() if k != WATER})
        if kd in s0_keys:
            s0_comp.setdefault(s0_keys[kd][0], []).append((rec["name"], -lk))
        out_s.append((rec, nu, lk))
    log.append(f"sólidos MINTEQ: {len(out_s)} (tipo Ks), "
               f"{sum(1 for x in rejected if x[0] == 'sólido')} rejeitados")

    # ---------- aba Species: colunas novas ----------
    sp_hdr = ["Ref log K", "Ref ΔH", "å (Å)", "ΔrH° (kJ/mol)", "ΔrG° (kJ/mol)", "ΔrS° (J/(mol·K))",
              "Pitzer β(0)", "Pitzer β(1)", "Pitzer β(2)", "Pitzer Cφ",
              "log K MINTEQ (a_w = 1)", "MINTEQ ID", "observação"]
    for k, h in enumerate(sp_hdr):
        wss.cell(1, 14 + k, h).font = Font(bold=True)
    wss.cell(1, 24).comment = Comment("Valor da base Visual MINTEQ para a mesma estequiometria (convenção "
                                      "a_água = 1). Compare com o log K efetivo da linha: para espécies com "
                                      "água, log K ef. = log K + ν_água·log 55,6.", "ChEqMath v2")
    for r, name, kd, nu, lk in cur_rows:
        notes = []
        if kd != "S0" and r in comparisons:
            rec, lkm = comparisons[r][0]
            wss.cell(r, 24, round(lkm, 4))
            wss.cell(r, 25, rec["id"] if rec["stoich"] else None)
            if rec["nums"][0]:
                notes.append(f"ΔrH° MINTEQ = {rec['nums'][0]:g} kJ/mol ({rec['ref_h']})")
            nw = nu.get(WATER, 0)
            if nw and isinstance(lk, (int, float)):
                notes.append(f"log K ef. desta linha = {lk + nw * math.log10(55.6):.3f}")
            notes.append(f"MINTEQ: '{rec['name']}' ({rec['ref_k']})")
        if kd == "S0" and r in s0_comp:
            notes.append("MINTEQ (log Ks): " + "; ".join(f"{n} {v:+.3f}" for n, v in s0_comp[r]))
        jv = wssv.cell(r, 10).value
        if jv is not None:
            notes.append(f"col. J: {jv}")
        if notes:
            wss.cell(r, 26, "; ".join(notes))

    # ---------- aba Species MINTEQ ----------
    ws = wb.create_sheet("Species MINTEQ", index=2)
    head = (["espécie", "tipo"] + [f"componente {i}" for i in range(1, 7)] + [f"ν {i}" for i in range(1, 7)]
            + ["log K", "água (convenção)", "z", "å (Å)", "b (Truesdell–Jones)", "ΔrH° (kJ/mol)",
               "ΔrG° (kJ/mol)", "ΔrS° (J/(mol·K))", "Pitzer β(0)", "Pitzer β(1)", "Pitzer β(2)", "Pitzer Cφ",
               "Ref log K", "Ref ΔH", "MINTEQ ID", "MM (g/mol)", "observação"])
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws["O1"].comment = Comment(
        "ABB/complex: log K de formação a partir dos componentes (a_i = K·Π a_j^ν). "
        "Ks: log Ks de DISSOLUÇÃO (sólido → componentes), isto é, −log K de formação do sólido; ΔrH°, ΔrG° e "
        "ΔrS° dessas linhas também são de dissolução.", "ChEqMath v2")
    ws["P1"].comment = Comment("1: constante na convenção a_água = 1 (MINTEQ). 55,6: constante referida à água "
                               "a 55,6 mol/L (convertida pelo importador).", "ChEqMath v2")
    ws["U1"].comment = Comment("Calculado: ΔrG° = −RT ln K (298,15 K).", "ChEqMath v2")
    ws["V1"].comment = Comment("Calculado: ΔrS° = (ΔrH° − ΔrG°)/T, só quando a base traz ΔrH° (≠ 0).",
                               "ChEqMath v2")
    ws["W1"].comment = Comment("A base Visual MINTEQ enviada não traz parâmetros de Pitzer (arquivo próprio "
                               "do Visual MINTEQ); colunas reservadas.", "ChEqMath v2")

    def put(rec, nu, lk_form, kind):
        sign = -1 if kind == "Ks" else 1
        lk = sign * lk_form
        dh = rec["nums"][0]
        dh = sign * dh if dh else None
        dg = -R_GAS * T0 * LN10 * lk
        ds = (dh - dg) / T0 * 1000 if dh is not None else None
        items = [(k, v) for k, v in nu.items()]
        if len(items) > 6:
            raise ValueError(rec["name"])
        comps_ = [k for k, _ in items] + [None] * (6 - len(items))
        coefs = [v for _, v in items] + [None] * (6 - len(items))
        z = rec["nums"][4] if kind != "Ks" else 0
        if any(k == "0086" for k in nu):
            z = zcalc(nu)
        obs = []
        if kind == "Ks" and (rec["nums"][2] or rec["nums"][3]):
            obs.append("valores alternativos de log K (formação) na base: "
                       + ", ".join(f"{x:g}" for x in rec["nums"][2:4] if x))
        if rec["id"] in an:
            obs.append("há expressão analítica log K(T) (aba 'T analítica MINTEQ')")
        ws.append([sheet_name(rec["name"]), kind, *comps_, *coefs, round(lk, 4), 1,
                   (None if kind == "Ks" else (int(z) if z == int(z) else z)),
                   rec["nums"][5] or None, rec["nums"][6] or None,
                   round(dh, 3) if dh is not None else None, round(dg, 3),
                   round(ds, 2) if ds is not None else None, None, None, None, None,
                   ref(rec["ref_k"]), ref(rec["ref_h"]) if dh is not None else None,
                   rec["id"], rec["mw"], "; ".join(obs) or None])

    for rec, nu, lk in out_aq:
        others = [k for k in nu if k not in (WATER, PROTON)]
        put(rec, nu, lk, "ABB" if len(others) <= 1 else "complex")
    for rec, nu, lk in out_s:
        put(rec, nu, lk, "Ks")
    ws.freeze_panes = "C2"
    for col, wdt in (("A", 26), ("B", 8)):
        ws.column_dimensions[col].width = wdt

    # ---------- referências ----------
    wr = wb.create_sheet("Referências")
    wr.append(["Ref", "código (base)", "referência"])
    for c in wr[1]:
        c.font = Font(bold=True)
    for code, n in ref_no.items():
        full = dict(REFS_FIXED).get(code) or known_ref(code)
        wr.append([f"Ref {n}", code, full])
    wr.column_dimensions["B"].width = 22
    wr.column_dimensions["C"].width = 120

    # ---------- gases, T analítica, rejeitadas ----------
    wg = wb.create_sheet("Gases MINTEQ")
    wg.append(["gás", "log K (formação a partir dos componentes MINTEQ; p em atm)", "ΔrH° (kJ/mol)",
               "estequiometria (coef, ID MINTEQ)", "Ref", "observação"])
    for c in wg[1]:
        c.font = Font(bold=True)
    for g in gases:
        wg.append([g["name"], g["nums"][1], g["nums"][0] or None,
                   "; ".join(f"{v:g}·{i}" for i, v in g["stoich"]), ref(g["ref_k"]),
                   "não usado no cálculo (sem fase gasosa nesta versão)"])
    wt = wb.create_sheet("T analítica MINTEQ")
    wt.append(["MINTEQ ID", "nome", "A", "B", "C", "D", "E", "F", "G", "Ref"])
    wt.append([None, "log K = A + B·T + C/T + D·log10 T + E·T² + F/T² + G·T^0,5 (T em K); "
                     "não usado nesta versão (cálculos a 25 °C)"])
    for c in wt[1]:
        c.font = Font(bold=True)
    for mid, a in an.items():
        wt.append([mid, a["name"], *a["coef"], ref(a["ref"])])
    wj = wb.create_sheet("MINTEQ rejeitadas")
    wj.append(["tipo", "MINTEQ ID", "nome", "motivo"])
    for c in wj[1]:
        c.font = Font(bold=True)
    for row in rejected:
        wj.append(list(row))

    # referências: completa aba (refs usadas depois da criação)
    wr.delete_rows(2, wr.max_row)
    for code, n in ref_no.items():
        wr.append([f"Ref {n}", code, dict(REFS_FIXED).get(code) or known_ref(code)])

    wb.save(dst)
    for line in log:
        print(line)
    print("referências:", len(ref_no))
    print(Counter(r[3].split(":")[0].split("(")[0].strip() for r in rejected).most_common())


if __name__ == "__main__":
    main(*sys.argv[1:4])
