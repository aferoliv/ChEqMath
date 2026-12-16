-- Esquema do banco de especiação (gerado por app/importer.py a partir da planilha ChEq).
-- Modelo de Teoria.docx: componentes j, espécies i, estequiometria ν_ij.

CREATE TABLE components (
    code       TEXT PRIMARY KEY,           -- '0002'
    name       TEXT NOT NULL,
    is_solvent INTEGER NOT NULL DEFAULT 0, -- 1 para a água (a = 1)
    charge_max INTEGER,                    -- coluna B: carga da espécie totalmente protonada do sistema
    charge     REAL,                       -- z_j = q_max − n_H (forma totalmente desprotonada) ou z explícita; NULL = desconhecida
    ion_size   REAL,                       -- å (Å) da base (Debye–Hückel); NULL = usar o padrão
    minteq_id  INTEGER,                    -- ID do componente na base Visual MINTEQ
    smiles     TEXT,                       -- estrutura de referência (coluna SMILES: molécula neutra)
    smiles_form TEXT                       -- estrutura na forma do componente (carga z), para o desenho 2D
);

-- Categorias de componentes (um componente pode estar em várias; 'all' é expandido pelo importador)
CREATE TABLE component_categories (
    comp_code TEXT NOT NULL REFERENCES components(code),
    category  TEXT NOT NULL,
    PRIMARY KEY (comp_code, category)
);

CREATE TABLE species (
    code         TEXT PRIMARY KEY,         -- 'SP0001' (ID próprio; nomes podem repetir)
    name         TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('ABB', 'complex', 'S0', 'Ks')),
    log_beta     REAL NOT NULL,            -- valor usado no cálculo (log K; log So para S0; −log Ks para Ks)
    log_beta_raw REAL,                     -- valor original da planilha
    cap_of       TEXT REFERENCES species(code),  -- S0: espécie aquosa limitada
    water_ref    INTEGER NOT NULL DEFAULT 0 CHECK (water_ref IN (0, 1)),  -- 1: constante referida a água 55,6 mol/L
    source       TEXT NOT NULL,            -- 'planilha:Species' | 'gerada:pKa'
    note         TEXT,                     -- correções e observações
    ion_size     REAL,                     -- å (Å) da base; NULL = padrão
    delta_h      REAL,                     -- ΔrH° (kJ/mol), informativo
    ref_logk     TEXT,                     -- 'Ref n' (aba Referências)
    minteq_id    INTEGER,                  -- ID na base Visual MINTEQ
    smiles       TEXT                      -- estrutura (coluna SMILES das abas de espécies)
);

CREATE TABLE stoich (
    species_code TEXT NOT NULL REFERENCES species(code),
    comp_code    TEXT NOT NULL REFERENCES components(code),
    nu           REAL NOT NULL CHECK (nu <> 0),     -- pode ser fracionário (hidratos)
    PRIMARY KEY (species_code, comp_code)
);

CREATE TABLE import_log (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    level   TEXT NOT NULL,                 -- info | correção | alerta | erro
    message TEXT NOT NULL
);
