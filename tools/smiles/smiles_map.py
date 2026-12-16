"""SMILES da aba components a partir de resultados_final.txt, com correções.
(nome no txt, código, SMILES usado, observação). SMILES None no txt = 'Nao Encontrado'."""
import csv
TXT = {r[0].strip(): (r[1].strip(), r[2].strip()) for r in csv.reader(open(__import__("os").environ.get("SMILES_TXT", "resultados_final.txt"), encoding="utf-8", errors="replace"), delimiter="\t") if r and r[0] != "Nome"}

# código -> (nome no txt, SMILES final, observação ou None)
FIX = {
 "0003": ("Acetic Acid", None, None),
 "0004": ("Ag (I)", "[Ag+]", "txt: [Ag]I (iodeto de prata, Wikipedia 'Silver iodide')"),
 "0005": ("Al(III)", "[Al+3]", "não encontrado no txt"),
 "0006": ("Alanine", None, None),
 "0007": ("aminophenol (para-)", None, None),
 "0008": ("ammonium", "N", "não encontrado no txt (componente = NH3)"),
 "0009": ("aniline", None, None),
 "0010": ("arginine", None, None),
 "0011": ("asparagine", None, None),
 "0012": ("aspartic acid", None, None),
 "0013": ("Ba(2+)", "[Ba+2]", "não encontrado no txt"),
 "0014": ("benzoic acid", None, None),
 "0015": ("bipiridina - 2,e", "c1ccc(nc1)-c1ccccn1", "não encontrado no txt (2,2'-bipiridina)"),
 "0016": ("boric acid", None, None),
 "0017": ("Ca(2+)", "[Ca+2]", "não encontrado no txt"),
 "0018": ("carbonic acid", None, None),
 "0019": ("Cd(II)", "[Cd+2]", "não encontrado no txt"),
 "0020": ("chlorous acid", "OCl=O", "txt: O[Cl+][OH] (carga +1 indevida; HClO2 é HO–Cl=O)"),
 "0021": (None, "O[Cr](=O)(=O)O", "não está no txt (ácido crômico)"),
 "0022": ("citric acid", None, None),
 "0023": (None, "[Co+2]", "não está no txt"),
 "0024": ("Cr(3+)", "[Cr+3]", "não encontrado no txt"),
 "0025": ("Cu (2+)", "[Cu+2]", "não encontrado no txt"),
 "0026": ("cystein", None, None),
 "0027": ("diethylammonium", "CCNCC", "txt: SMILES do diclofenaco (Wikipedia 'Diclofenac')"),
 "0028": ("dimethylammonium", "CNC", "txt: C[NH2+]C (forma protonada; demais aminas estão neutras)"),
 "0029": ("EDTA", None, None),
 "0030": ("ethanolamine", "NCCO", "txt: [NH3+]CC[OH] (forma protonada, sem fonte)"),
 "0031": ("ethylammine", "CCN", "txt: CC[NH3+] (fonte: nitrato de etilamônio)"),
 "0032": ("ethylenodiamine", "NCCN", "txt: [NH3+]CC[NH3+] (forma diprotonada, sem fonte)"),
 "0033": ("Fe (2+)", "[Fe+2]", "não encontrado no txt"),
 "0034": ("Fe (3+)", "[Fe+3]", "não encontrado no txt"),
 "0044": ("fluoride", None, None),
 "0035": (None, "OC=O", "não está no txt (ácido fórmico)"),
 "0036": ("fumaric acid", None, None),
 "0037": ("glutamic", None, None),
 "0038": ("glicine", "NCC(=O)O", "não encontrado no txt"),
 "0039": ("glicolic acid", "OCC(=O)O", "não encontrado no txt"),
 "0040": ("glyphosate", None, None),
 "0041": ("guanidine", None, None),
 "0042": ("hemimellitic acid", None, None),
 "0043": ("HEPES", "OCCN1CCN(CCS(=O)(=O)O)CC1", "txt: forma zwitteriônica; usada a neutra"),
 "0045": ("hidroquinone", "Oc1ccc(O)cc1", "não encontrado no txt"),
 "0046": ("hidroxilamÃ´nie", "NO", "não encontrado no txt (hidroxilamina)"),
 "0047": ("hypochloride", "OCl", "txt marca 'Nao Encontrado' mas traz OCl (HOCl), correto"),
 "0048": ("histidine", None, None),
 "0049": ("imidoacetic acid", "OC(=O)CNCC(=O)O", "não encontrado no txt (ácido iminodiacético)"),
 "0050": ("isoleucine", None, None),
 "0092": (None, "[K+]", "planilha tinha '1'"),
 "0051": (None, "CC(O)C(=O)O", "não está no txt (ácido lático)"),
 "0052": ("leucine", None, None),
 "0093": (None, "[Li+]", "planilha tinha '1'"),
 "0053": ("lysine", "NCCCC[C@H](N)C(=O)O", "não encontrado no txt"),
 "0055": (None, "OC(CC(=O)O)C(=O)O", "não está no txt (ácido málico)"),
 "0054": ("maleic acid", None, None),
 "0056": ("methionine", None, None),
 "0057": ("methylammonium", "CN", "não encontrado no txt (metilamina)"),
 "0058": ("Methylorange", None, None),
 "0060": ("Mg (2+)", None, None),
 "0059": (None, "[Mn+2]", "não está no txt"),
 "0091": (None, "[Na+]", "planilha tinha '1'"),
 "0061": ("Ni(2+)", None, None),
 "0062": (None, "CN1CCC[C@H]1c1cccnc1", "não está no txt (nicotina)"),
 "0094": (None, "O[N+](=O)[O-]", "planilha tinha '-1' (HNO3)"),
 "0063": ("nitrite", None, None),
 "0064": (None, "Oc1ccc(cc1)[N+](=O)[O-]", "não está no txt (4-nitrofenol)"),
 "0065": ("oxalate", None, None),
 "0066": ("Pb(2+)", None, "SMILES certo, mas a fonte indicada é 'LK-99'"),
 "0067": ("phenatroline-1,10", "c1cnc2c(c1)ccc1cccnc12", "não encontrado no txt (1,10-fenantrolina)"),
 "0068": ("phenol", None, None),
 "0069": ("phenylalanine", None, None),
 "0070": ("phosphate", None, None),
 "0071": ("ftalic acid", "OC(=O)c1ccccc1C(=O)O", "não encontrado no txt (ácido ftálico)"),
 "0072": ("piperazine", None, None),
 "0073": ("piperidine", None, None),
 "0074": ("pyridine", "c1ccncc1", "não encontrado no txt"),
 "0075": ("proline", None, None),
 "0076": ("pyrophosphate", "OP(=O)(O)OP(=O)(O)O", "não encontrado no txt (H4P2O7)"),
 "0077": ("serine", None, None),
 "0078": ("sulphate", "OS(=O)(=O)O", "txt: S(=O)(=O)([OH])[OH], equivalente; normalizado"),
 "0079": ("sulphide", "S", "txt: [S] (enxofre atômico, sem H); componente → H2S"),
 "0080": ("sulphite", "OS(=O)O", "txt: [OH]S(=O)[OH], equivalente; normalizado"),
 "0081": ("tartarate", None, None),
 "0083": ("theonine", "C[C@@H](O)[C@H](N)C(=O)O", "não encontrado no txt (treonina)"),
 "0084": ("triethanolamine", None, None),
 "0085": ("triethylammonium", None, None),
 "0086": ("TRIS", None, None),
 "0087": ("tryptophan", "N[C@@H](Cc1c[nH]c2ccccc12)C(=O)O", "não encontrado no txt"),
 "0088": ("tyrosine", None, None),
 "0089": ("valine", None, None),
 "0090": ("Zn(II)", None, "SMILES certo, mas a fonte indicada é 'Zinc oxide'"),
 "0095": (None, "[Cl-]", "planilha tinha 'Cl(-)' (não é SMILES)"),
 "0096": (None, "[Br-]", "planilha tinha 'Br(-)' (não é SMILES)"),
 "0002": (None, "[H+]", None),
 "0001": (None, "O", None),
}

# forma neutra para moléculas (convenção da coluna); íons monoatômicos ficam como íons
NEUTRAL = {"0065": ("OC(=O)C(=O)O", "txt: oxalato (2−); usada a forma neutra"),
           "0070": ("OP(=O)(O)O", "txt: fosfato (3−); usada a forma neutra"),
           "0081": ("OC(C(O)C(=O)O)C(=O)O", "txt: tartarato (2−); usada a forma neutra"),
           "0063": ("ON=O", "txt: nitrito (−); usada a forma neutra"),
           "0058": ("CN(C)c1ccc(cc1)/N=N/c1ccc(cc1)S(=O)(=O)O", "txt: ânion; usada a forma neutra (ácido sulfônico)")}
MONO = __import__("re").compile(r"^([A-Z][a-z]?)\((\d*)([+-])\)$")

NOT_COMPONENTS = ["methanol", "ethanol", "1-propanol", "1-butanol", "aminophenol (metha-)", "aminophenol (ortho-)"]

def resolve():
    out = {}
    used = set()
    for code, (tn, smi, note) in FIX.items():
        src = None
        if tn is not None:
            used.add(tn)
            ts, src = TXT[tn]
            if smi is None:
                smi = ts
        if code in NEUTRAL:
            smi, note = NEUTRAL[code]
        out[code] = (smi, note, src)
    unused = [n for n in TXT if n not in used]
    return out, unused
