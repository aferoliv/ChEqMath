"""Grava a coluna SMILES (C) da aba components e anota a origem na coluna 'observação'."""
import sys, openpyxl
from rdkit import Chem
from smiles_map import resolve, MONO
src, dst = sys.argv[1:3]
wb = openpyxl.load_workbook(src)
ws = wb["components"]
head = [c.value for c in ws[1]]
c_smi = head.index("SMILES") + 1
c_obs = head.index("observação") + 1
out, unused = resolve()
n_fix = n_auto = 0
for r in range(2, ws.max_row + 1):
    code = ws.cell(r, 4).value
    name = str(ws.cell(r, 1).value or "").strip()
    if code in out:
        smi, note, fonte = out[code]
        assert Chem.MolFromSmiles(smi), (code, smi)
        ws.cell(r, c_smi, smi)
        txt = "SMILES: " + (note or (f"resultados_final.txt ({fonte})" if fonte else "conferido"))
        n_fix += 1
    else:
        m = MONO.match(name)
        if not m:
            continue
        el, n, sg = m.groups()
        smi = f"[{el}{sg}{n if n not in ('', '1') else ''}]"
        if not Chem.MolFromSmiles(smi):
            continue
        ws.cell(r, c_smi, smi)
        txt = "SMILES: gerado do nome (íon monoatômico)"
        n_auto += 1
    old = ws.cell(r, c_obs).value
    ws.cell(r, c_obs, f"{old}; {txt}" if old else txt)
wb.save(dst)
print("planilha:", n_fix, "| íons monoatômicos MINTEQ:", n_auto, "| txt sem componente:", unused)
