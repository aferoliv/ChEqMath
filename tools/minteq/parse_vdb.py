"""Leitura dos arquivos .vdb do Visual MINTEQ (formato de 3 linhas por registro)."""
import csv, io

def records3(path):
    """thermo.vdb / type6.vdb / gases.vdb: linha 1 cabeçalho, linha 2 pares (coef, id), linha 3 MW, refs.
    Para no primeiro registro de ID 0."""
    lines = [l.rstrip("\r\n") for l in open(path, encoding="latin-1")]
    out, i = [], 0
    while i < len(lines):
        h = next(csv.reader([lines[i]]))
        if not h or h[0].strip() in ("", "0"):
            break
        st = next(csv.reader([lines[i+1]]))
        rf = next(csv.reader([lines[i+2]]))
        n = int(float(h[-1]))
        vals = [float(x) for x in st if x.strip() != ""]
        pairs = [(vals[2*k+1], vals[2*k]) for k in range(n)]  # (id, coef)
        out.append({"id": int(h[0]), "name": h[1].strip(), "nums": [float(x) for x in h[2:-1]],
                    "n": n, "stoich": [(int(i_), c) for i_, c in pairs],
                    "mw": float(rf[0]) if rf[0].strip() else None,
                    "ref_k": rf[1].strip() if len(rf) > 1 else "", "ref_h": rf[2].strip() if len(rf) > 2 else ""})
        i += 3
    return out, i, len(lines)

def components(path):
    out = []
    for row in csv.reader(open(path, encoding="latin-1")):
        if not row or row[0].strip() in ("", "0"):
            continue
        out.append({"id": int(row[0]), "name": row[1].strip(), "z": float(row[2]), "a": float(row[3]),
                    "b": float(row[4]), "mw": float(row[5])})
    return out

def analytic(path):
    out = {}
    rows = list(csv.reader(open(path, encoding="latin-1")))
    for row in rows[1:]:
        if not row or row[0].strip() in ("", "0"):
            continue
        out[int(row[0])] = {"name": row[1].strip(), "coef": [float(x) for x in row[2:9]], "ref": row[9].strip()}
    return out
