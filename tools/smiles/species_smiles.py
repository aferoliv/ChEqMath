"""Coluna SMILES das espécies (abas Species e Species MINTEQ).

Preenche automaticamente as espécies de protonação pura, ν = {X: 1, H+: k} (k de qualquer sinal),
a partir do SMILES do componente X (aba components, forma neutra). Método:
  1. sítios ácidos (O–H, S–H) e básicos (N de amina, piridina, imidazol, guanidina) por SMARTS,
     cada um com um pKa típico (tabela SITES);
  2. forma de referência F: todos os sítios ácidos desprotonados e os básicos neutros (carga q_F);
  3. a espécie de carga z = z_X + k recebe p = z − q_F prótons, nos sítios de maior pKa primeiro.
A carga do SMILES gerado é conferida com a carga da espécie; se não bate, a célula fica vazia.
Obtém-se a microespécie dominante segundo pKa típicos de grupo (não a distribuição de tautômeros).
Também: OH− ('[OH-]'). Complexos metálicos e hidroxocomplexos ficam para preenchimento manual.
Células já preenchidas não são alteradas.

Uso: python species_smiles.py ENTRADA.xlsx SAIDA.xlsx
"""
import sys

import openpyxl
from rdkit import Chem, RDLogger

RDLogger.DisableLog("rdApp.*")
WATER, PROTON = "0001", "0002"

# (SMARTS do átomo que perde/ganha H, tipo, pKa típico do grupo)
SITES = [
    ("[NX2;+0]=C([NX3])[NX3]", "base", 13.0),                     # guanidina (protona o N imínico)
    ("[SX4](=O)(=O)[OX2H1]", "acid", -1.0),                       # sulfônico
    ("[NX3;H3,H2,H1,H0;+0;!$(N-[a]);!$(N-C=[O,S,N]);!$(N-[S,P]=O);!$(N=*);!$(N#*);!$(N-N=*);!$(N-O)]", "base", 10.0),
    ("[NX3;H2,H1,H0;+0;$(N-[a]);!$(N-C=O)]", "base", 4.6),        # anilina
    ("[nX2;r5]", "base", 6.5),                                     # imidazol (N tipo piridina)
    ("[nX2;r6]", "base", 5.0),                                     # piridina
    ("[NX3;H2;+0;$(N-O)]", "base", 6.0),                           # hidroxilamina
    ("[CX3](=O)[OX2H1]", "acid", 4.0),                             # carboxílico
    ("c[OX2H1]", "acid", 10.0),                                    # fenol
    ("[SX2H1]", "acid", 9.0),                                      # tiol
    ("[PX4][OX2H1]", "acid_P", None),                              # P–OH: 2, 7, 12 por P
    ("[BX3][OX2H1]", "acid", 9.2),
    ("[#6X3](=O)([OX2H1])[OX2H1]", "acid_c", None),                # ácido carbônico: 6,4 e 10,3
    ("[!#6;!#1;!P;!B;!S;$(*=O)][OX2H1]", "acid", 3.0),             # oxoácidos (N, Cl, Cr, Se, As…)
    ("[Cl,Br,I][OX2H1]", "acid", 7.5),                             # hipo-halosos
    ("[As,Si,Sb][OX2H1]", "acid", 9.5),                            # arsenioso, silícico
    ("[SX3,SX4;!$(S(=O)(=O)O)][OX2H1]", "acid", 2.0),              # sulfuroso etc.
    ("[SX2H2]", "acid_h2s", None),                                 # H2S: 7, 13
]
PATTERNS = [(Chem.MolFromSmarts(s), kind, pka) for s, kind, pka in SITES]


def sites(mol):
    """[(índice do átomo, tipo 'acid'|'base', pKa)] — um sítio por próton removível/adicionável."""
    found, seen = [], set()
    for patt, kind, pka in PATTERNS:
        for match in mol.GetSubstructMatches(patt):
            if kind == "acid_P":
                p, o = match
                if o in seen:
                    continue
                seen.add(o)
                found.append((o, "acid", ("P", p)))
                continue
            if kind == "acid_h2s":
                s = match[0]
                if s not in seen:
                    seen.add(s)
                    found += [(s, "acid", 7.0), (s, "acid", 13.0)]
                continue
            if kind == "acid_c":                          # carbônico: dois OH
                for o, v in zip(match[2:], (6.4, 10.3)):
                    if o not in seen:
                        seen.add(o)
                        found.append((o, "acid", v))
                continue
            idx = match[-1] if kind.startswith("acid") and len(match) > 1 else match[0]
            if idx in seen:
                continue
            seen.add(idx)
            found.append((idx, "acid" if kind.startswith("acid") else "base", pka))
    # P–OH: pKa crescente por átomo de P (2, 7, 12)
    by_p = {}
    out = []
    for idx, kind, pka in found:
        if isinstance(pka, tuple):
            by_p.setdefault(pka[1], []).append(idx)
        else:
            out.append((idx, kind, pka))
    for p, oxs in by_p.items():
        for o, v in zip(sorted(oxs), (2.0, 7.0, 12.0, 12.5)):
            out.append((o, "acid", v))
    return out


def species_smiles(comp_smiles: str, target_charge: float):
    """SMILES da microespécie de carga target_charge, ou None."""
    mol = Chem.MolFromSmiles(comp_smiles)
    if mol is None or not float(target_charge).is_integer():
        return None
    st = sites(mol)
    if not st:
        return Chem.MolToSmiles(mol) if Chem.GetFormalCharge(mol) == target_charge else None
    # forma F: ácidos desprotonados, bases neutras; cada sítio ácido vale −1
    q_f = Chem.GetFormalCharge(mol) - sum(1 for _, k, _ in st if k == "acid")
    p = int(target_charge - q_f)
    if p < 0 or p > len(st):
        return None
    order = sorted(range(len(st)), key=lambda i: -st[i][2])
    protonated = set(order[:p])
    rw = Chem.RWMol(mol)
    for i, (idx, kind, _) in enumerate(st):
        atom = rw.GetAtomWithIdx(idx)
        if kind == "acid" and i not in protonated:          # perde H
            atom.SetFormalCharge(atom.GetFormalCharge() - 1)
            atom.SetNumExplicitHs(max(atom.GetTotalNumHs() - 1, 0))
            atom.SetNoImplicit(True)
        elif kind == "base" and i in protonated:            # ganha H
            atom.SetFormalCharge(atom.GetFormalCharge() + 1)
            atom.SetNumExplicitHs(atom.GetTotalNumHs() + 1)
            atom.SetNoImplicit(True)
    try:
        m2 = rw.GetMol()
        Chem.SanitizeMol(m2)
    except Exception:  # noqa: BLE001
        return None
    if Chem.GetFormalCharge(m2) != target_charge:
        return None
    return Chem.MolToSmiles(m2)


def main(src, dst):
    wb = openpyxl.load_workbook(src)
    wsc = wb["components"]
    hc = [c.value for c in wsc[1]]
    ic_smi, ic_code = hc.index("SMILES"), hc.index("code")
    comp_smi = {}
    for row in wsc.iter_rows(min_row=2, values_only=True):
        if row[ic_code] and row[ic_smi]:
            comp_smi[str(row[ic_code]).strip()] = str(row[ic_smi]).strip()

    import sqlite3
    db = sqlite3.connect(sys.argv[3]) if len(sys.argv) > 3 else None
    zc = {r[0]: r[1] for r in db.execute("SELECT code, charge FROM components")} if db else {}

    # forma do componente no modelo (carga z): coluna 'SMILES (componente)' da aba components
    head_c = [c.value for c in wsc[1]]
    if "SMILES (componente)" in head_c:
        cf = head_c.index("SMILES (componente)") + 1
    else:
        cf = wsc.max_column + 1
        wsc.cell(1, cf, "SMILES (componente)").font = openpyxl.styles.Font(bold=True)
    n_c = 0
    for r in range(2, wsc.max_row + 1):
        code = wsc.cell(r, ic_code + 1).value
        code = str(code).strip() if code else None
        if code in comp_smi and zc.get(code) is not None and not wsc.cell(r, cf).value:
            f = species_smiles(comp_smi[code], zc[code])
            if f:
                wsc.cell(r, cf, f)
                n_c += 1
    print("SMILES na forma do componente:", n_c, "de", len(comp_smi))

    stats = {}
    for sheet in ("Species", "Species MINTEQ"):
        ws = wb[sheet]
        head = [c.value for c in ws[1]]
        if "SMILES" in head:
            col = head.index("SMILES") + 1
        else:
            col = len([h for h in head if h is not None]) + 1
            col = max(col, ws.max_column + 1)
            ws.cell(1, col, "SMILES").font = openpyxl.styles.Font(bold=True)
        if sheet == "Species":
            comps_cols, nu_cols, first = range(3, 6), range(7, 10), 3
        else:
            comps_cols = [head.index(f"componente {i}") + 1 for i in range(1, 7)]
            nu_cols = [head.index(f"ν {i}") + 1 for i in range(1, 7)]
            first = 2
        n_ok = n_try = 0
        for r in range(first, ws.max_row + 1):
            kind = ws.cell(r, 2).value
            if kind not in ("ABB", "complex") or ws.cell(r, col).value:
                continue
            nu = {}
            for cc, nc in zip(comps_cols, nu_cols):
                comp, v = ws.cell(r, cc).value, ws.cell(r, nc).value
                if comp and v not in (None, 0, ""):
                    nu[str(comp).strip()] = float(v)
            if nu == {WATER: 1.0, PROTON: -1.0}:
                ws.cell(r, col, "[OH-]")
                n_ok += 1
                continue
            others = [k for k in nu if k != PROTON]
            if len(others) != 1 or nu[others[0]] != 1 or others[0] == WATER or others[0] not in comp_smi:
                continue
            x = others[0]
            if x not in zc or zc[x] is None:
                continue
            n_try += 1
            z = zc[x] + nu.get(PROTON, 0.0)
            smi = species_smiles(comp_smi[x], z)
            if smi:
                ws.cell(r, col, smi)
                n_ok += 1
        stats[sheet] = (n_ok, n_try)
    wb.save(dst)
    print("SMILES de espécies (preenchidas, tentativas de protonação):", stats)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
