"""Complexos metálicos de ligantes orgânicos sem complexos na base, transcritos de
Lange's Handbook of Chemistry, 15ª ed. (Dean, 1999), Tabela 8.13 "Cumulative Formation Constants
for Metal Complexes with Organic Ligands" (pp. 8.88–8.103).

Valores = log β_n (cumulativos) de M + n L ⇌ MLn, 25 °C e I → 0, salvo nota da tabela
(d: 1,0 mol/L de sal 1:1). Ligante na forma neutra (componente da planilha: z = 0).
Cada entrada: (ligante, metal, {n: log β_n}, nota).
Metal: código da planilha (str) ou ID MINTEQ (int) para componentes vindos da base MINTEQ.
"""

LIGANDS = {  # código do componente, abreviação usada no nome da espécie
    "bipy": ("0015", "bipy"),
    "en_ol": ("0030", "etanolamina"),
    "phen": ("0067", "phen"),
    "pip": ("0073", "piperidina"),
    "py": ("0074", "py"),
    "tea": ("0084", "TEA"),
}
# metal: (código ou ID MINTEQ, carga, nome curto)
METALS = {
    "Ag": ("0004", 1), "Ca": ("0017", 2), "Cd": ("0019", 2), "Co(II)": ("0023", 2), "Cr(II)": (210, 2),
    "Cu(I)": (230, 1), "Cu(II)": ("0025", 2), "Fe(II)": ("0033", 2), "Fe(III)": ("0034", 3),
    "Hg(II)": (361, 2), "Mg": ("0060", 2), "Mn(II)": ("0059", 2), "Ni": ("0061", 2), "Pb": ("0066", 2),
    "V(II)": (900, 2), "VO(II)": (902, 2), "Zn": ("0090", 2),
}
PAGE = {"bipy": "8.92", "en_ol": "8.93", "phen": "8.98", "pip": "8.99", "py": "8.99", "tea": "8.103"}

DATA = [
    # 2,2'-dipiridil (p. 8.92)
    ("bipy", "Ag", {1: 3.65, 2: 7.15}, None),
    ("bipy", "Cd", {1: 4.26, 2: 7.81, 3: 10.47}, None),
    ("bipy", "Co(II)", {1: 5.73, 2: 11.57, 3: 17.59}, None),
    ("bipy", "Cr(II)", {1: 4.5, 2: 10.5, 3: 14.0}, None),
    ("bipy", "Cu(I)", {2: 14.2}, None),
    ("bipy", "Cu(II)", {1: 8.0, 2: 13.60, 3: 17.08}, None),
    ("bipy", "Fe(II)", {1: 4.36, 2: 8.0, 3: 17.45}, None),
    ("bipy", "Hg(II)", {1: 9.64, 2: 16.74, 3: 19.54}, None),
    ("bipy", "Mg", {1: 0.5}, None),
    ("bipy", "Mn(II)", {1: 4.06, 2: 7.84, 3: 11.47}, "d: 1,0 mol/L de sal 1:1"),
    ("bipy", "Ni", {1: 6.80, 2: 13.26, 3: 18.46}, None),
    ("bipy", "Pb", {1: 3.0}, None),
    ("bipy", "V(II)", {1: 4.9, 2: 9.6, 3: 13.1}, None),
    ("bipy", "Zn", {1: 5.30, 2: 9.83, 3: 13.63}, None),
    # etanolamina (p. 8.93)
    ("en_ol", "Ag", {1: 3.29, 2: 6.92}, None),
    ("en_ol", "Cu(II)", {2: 6.68, 4: 16.48}, None),
    ("en_ol", "Hg(II)", {1: 8.51, 2: 17.32}, None),
    # 1,10-fenantrolina (p. 8.98)
    ("phen", "Ag", {1: 5.02, 2: 12.07}, None),
    ("phen", "Ca", {1: 0.7}, None),
    ("phen", "Cd", {1: 5.93, 2: 10.53, 3: 14.31}, None),
    ("phen", "Co(II)", {1: 7.25, 2: 13.95, 3: 19.90}, None),
    ("phen", "Cu(II)", {1: 9.08, 2: 15.76, 3: 20.94}, None),
    ("phen", "Fe(II)", {1: 5.85, 2: 11.45, 3: 21.3}, None),
    ("phen", "Fe(III)", {1: 6.5, 2: 11.4, 3: 23.5}, None),
    ("phen", "Hg(II)", {2: 19.65, 3: 23.35}, None),
    ("phen", "Mg", {1: 1.2}, None),
    ("phen", "Mn(II)", {1: 3.88, 2: 7.04, 3: 10.11}, None),
    ("phen", "Ni", {1: 8.80, 2: 17.10, 3: 24.80}, None),
    ("phen", "Pb", {1: 4.65, 2: 7.5, 3: 9}, None),
    ("phen", "VO(II)", {1: 5.47, 2: 9.69}, None),
    ("phen", "Zn", {1: 6.55, 2: 12.35, 3: 17.55}, None),
    # piperidina (p. 8.99)
    ("pip", "Ag", {1: 3.30, 2: 6.48}, None),
    ("pip", "Hg(II)", {1: 8.70, 2: 17.44}, None),
    # piridina (p. 8.99); Cu(I) e Cu(II) também trazem log β5/β6 (não incluídos)
    ("py", "Ag", {1: 1.97, 2: 4.35}, None),
    ("py", "Cd", {1: 1.40, 2: 1.95, 3: 2.27, 4: 2.50}, None),
    ("py", "Co(II)", {1: 1.14, 2: 1.54}, None),
    ("py", "Cu(I)", {2: 3.34, 3: 4.51, 4: 5.44}, None),
    ("py", "Cu(II)", {1: 2.59, 2: 4.33, 3: 5.93, 4: 6.54}, None),
    ("py", "Fe(II)", {1: 0.71}, None),
    ("py", "Hg(II)", {1: 5.1, 2: 10.0, 3: 10.4}, None),
    ("py", "Mn(II)", {1: 1.92, 2: 2.77, 3: 3.37, 4: 3.50}, None),
    ("py", "Zn", {1: 1.41, 2: 1.11, 3: 1.61, 4: 1.93}, "log β2 < log β1 na tabela; conferir"),
    # trietanolamina (p. 8.103)
    ("tea", "Ag", {1: 2.30, 2: 3.64}, None),
    ("tea", "Co(II)", {1: 1.73}, None),
    ("tea", "Cu(II)", {1: 4.30}, None),
    ("tea", "Hg(II)", {1: 6.90, 2: 13.08}, None),
    ("tea", "Ni", {1: 2.7}, None),
    ("tea", "Zn", {1: 2.00}, None),
]
# Omitidos: VO(II)–piridina (log β1 = −1,70), Ti(III)–bipy (sem componente), Pt(II)–piperidina.
