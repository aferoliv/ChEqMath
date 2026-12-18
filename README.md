# ChEqMath - Chemical Equilibria Mathematics

Especiação em solução aquosa.

Motor de equilíbrio químico baseado no modelo **componentes–espécies** do `Teoria.docx`,
com banco gerado a partir da planilha `componentes_e_especies_ChEq_Math.xlsx`.

## Estrutura

```
compose.yaml              orquestra api + web
data/                     planilha de entrada e speciation.sqlite (gerado)
tools/minteq/             build_sheet.py: incorpora a base MINTEQ à planilha (ver v2 abaixo)
backend/
  app/
    engine.py             motor: solver de Newton, sólidos S0, curva de pH, Monte Carlo
    importer.py           planilha → SQLite (regras e correções registradas em import_log)
    schema.sql            esquema do banco
    db.py                 leitura do banco → objetos Species
    main.py               API FastAPI (/api/*)
  tests/                  motor, importador e API
frontend/                 HTML/JS + Plotly; nginx faz proxy de /api/
```

## Rodar com Docker

```bash
docker compose up --build
# abra http://localhost:8092
```

## Desenvolvimento local

```bash
cd backend
pip install -r requirements-dev.txt
python -m app.importer --xlsx ../data/componentes_e_especies_ChEq_Math.xlsx --db ../data/speciation.sqlite
pytest -q
uvicorn app.main:app --reload --port 8000
```

## Convenções

- `a_i = 10^log_β · Π a_j^ν_ij`, com constantes termodinâmicas (I = 0) a 25 °C.
- Atividade: `a_i = γ_i c_i`. Padrão `ideal` (γ = 1). Opção `davies`:
  `log γ_i = −A z_i² [√I/(1+√I) − 0,3 I]` (Davies, 1962; sem å; aviso se I > 0,5 mol L⁻¹).
  Opção `dh_ext` (Debye–Hückel estendida):
  `log γ_i = −A z_i² √I / (1 + B å_i √I)`, A = 0,5091 e B = 0,3283 Å⁻¹ (25 °C), å padrão 4,5 Å
  (ajustável; `ion_sizes` por código). `I = ½ Σ c_k z_k²` é resolvida por ponto fixo externo ao
  Newton, ou fixada pelo usuário (`ionic_strength`, meio iônico). Aviso quando I > 0,1 mol L⁻¹.
- `z_i = Σ ν_ij z_j`. **Coluna 'Maximum Electrical Charge' da aba components** (achada pelo
  cabeçalho; as colunas 'code' e 'category …' também) = carga da espécie totalmente protonada:
  Cd(II) `2+`, glicina `+`, acetato `0`. Como o componente é a forma totalmente desprotonada,
  `z_j = q_max − n_H`, com `n_H` = maior entre o nº de pKa da aba pKa e o maior k das espécies
  HₖX da aba Species (metais: `n_H = 0`). Célula vazia: metal pelo nome, com alerta; demais
  ficam sem carga e o cálculo com Debye–Hückel os recusa.
- Íons espectadores (Na⁺, Cl⁻ etc.) só entram em I se forem componentes do sistema; caso
  contrário, use I fixa.
- pH = −log a_H+; pH fixo (curva) fixa a **atividade** de H⁺.
- Balanço de massa: `T_j = [C_j] + Σ ν_ij c_i + Σ ν_sj m_s`.
- O componente de um ligante é a **forma totalmente desprotonada** (ex.: `0003` = acetato).
- `0001` é a água (a = 1); `0002` é H⁺, cujo total pode ser negativo (adição de base).
- Sólidos S0 limitam a espécie aquosa a `So = 10^log_β(S0)`; o excesso precipita.
- Incerteza: Monte Carlo sobre log β com σ escolhido pelo usuário (padrão 0,05). Esse σ não vem da planilha.

## v2 — base Visual MINTEQ, sólidos por Ks, condições salvas

- **Planilha.** A aba `Species` (curada) continua igual e **prevalece**. Novas abas:
  `Species MINTEQ` (3483 espécies aquosas e 688 sólidos da base Visual MINTEQ, com até 6
  componentes, z, å, b de Truesdell–Jones, ΔrH°, ΔrG° = −RT ln K, ΔrS° = (ΔrH° − ΔrG°)/T, colunas
  de Pitzer reservadas, Ref log K, Ref ΔH, ID MINTEQ), `Referências` (Ref 1 Martell & Smith, Ref 2
  Lange's, Ref 3 CRC, Ref 4 Visual MINTEQ, depois os códigos da base), `Gases MINTEQ` e
  `T analítica MINTEQ` (guardadas para versões futuras) e `MINTEQ rejeitadas` (espécies com
  elétron/redox, sítios de sorção/DOM ou carga inconsistente). A aba `Species` ganhou colunas à
  direita (Ref, å, ΔrH°…, `log K MINTEQ` para comparação). A aba `components` ganhou, a partir da
  coluna L, `å (Å)`, `b`, `MM`, `MINTEQ ID`, `MINTEQ nome`, `transformação` e 108 componentes novos
  (códigos 0097–0204, categoria `minteq`).
- **Carga dos componentes**: só pela regra `z = q_max − n_H` (coluna B = carga da espécie totalmente
  protonada; metais: o aquoíon). Para isso:
  - componentes MINTEQ escritos como hidroxocomplexo passaram ao aquoíon ou à forma mais protonada
    da base: Hg(OH)2 → Hg2+, Sn(OH)2 → Sn2+, Sn(OH)6 2− → Sn4+, Tl(OH)3 → Tl3+, Sb(OH)3 → Sb(OH)2+,
    Sb(OH)6− → Sb(OH)5, Ti(OH)4 → Ti(OH)3+, HVO4 2− → VO2+;
  - ácidos fortes sem forma protonada na base têm o pKa na aba pKa (só conta para n_H; não gera
    espécie): HCl −6,2; HBr −8,72; HI −8,56; HNO3 −1,37; HClO4 −1,6 (Lange's 1999, Tab. 8.7);
    H2SeO4 pKa1 ≈ −3 e PFOS ≈ −3 (aproximados).
- **Mapeamento de componentes.** Componentes MINTEQ equivalentes aos da planilha usam o código
  da planilha. Quando a forma MINTEQ não é a da planilha (NH4+, H3BO3, HS−, Cr(OH)2+ e os
  hidroxocomplexos acima), as espécies foram reescritas na base da planilha (ex.: NH4+ = NH3 + H+,
  log K = 9,244). Constantes MINTEQ estão na convenção a_água = 1 (coluna `água (convenção)` = 1).
- **Tipo Ks.** Sólido por produto de solubilidade: coluna log K = log Ks de **dissolução**; no banco,
  `log_beta = −log Ks`. Saturação: `SI = Σ ν_j log a_j − log Ks`. Coeficientes fracionários são
  aceitos (hidratos, apatitas).
- **Escolha S0/Ks** (`solid_mode`, padrão `S0`): sólido com as duas formas (mesma estequiometria,
  sem contar a água) usa a escolhida; sem S0, usa Ks. As duas são equivalentes quando
  `log Ks = log S0 − log β(espécie alvo)`.
- **Conjunto ativo**: um sólido por vez, o mais supersaturado (polimorfos não ficam ativos juntos);
  sólido que torna o jacobiano singular é bloqueado.
- **å da base** (`db_ion_sizes`, padrão ligado): Debye–Hückel estendida usa o å de cada componente
  ou espécie quando a base traz (ex.: H+ 9 Å, Ca2+ 6 Å); os demais usam o å padrão.
- **Página principal**: caixa “Sólidos considerados” (marcar/desmarcar, S0 ou Ks) e botões
  “Salvar condições” / “Importar condições” (arquivo .json com componentes, totais, categorias,
  modelo de atividade, tipos, modo dos sólidos, espécies e sólidos excluídos e opções dos gráficos).
- **Estrutura 2D**: caixa ao lado dos componentes desenha o SMILES (coluna `SMILES` da aba
  components) com RDKit no servidor (`/api/depict`, SVG; zoom pela roda/botões, arrastar move, botão para baixar SVG).
  Convenção da coluna: molécula neutra para ligantes; íons monoatômicos como íons.
  `tools/smiles/` grava a coluna a partir de `resultados_final.txt`, com as correções anotadas.
  Colunas `SMILES (componente)` (forma do componente, carga z) e `SMILES` nas abas de espécies:
  `tools/smiles/species_smiles.py` (RDKit, só para gerar a planilha) preenche as espécies de
  protonação pura HₖX pela ordem de pKa típicos de grupo; complexos ficam para preenchimento manual.
  A caixa lista componentes e espécies do sistema com SMILES; clicar numa linha da tabela de
  resultados mostra a estrutura.
- **Espécies HₖX da aba pKa**: para componentes não metálicos com pKa e sem nenhuma espécie de
  protonação na base, `build_sheet.py` acrescenta à aba Species as espécies HₖX com
  log β_k = soma dos k maiores pKa (coluna L = fórmula com as células da aba pKa; pKa < −1 de ácidos
  fortes não geram espécie).
- **Complexos de Lange's** (Tab. 8.13, `tools/minteq/lange_complexes.py`): 115 espécies (log β
  cumulativos) para 2,2'-bipiridina, etanolamina, 1,10-fenantrolina, piperidina, piridina e
  trietanolamina, ligantes sem complexos na base MINTEQ; Ref 2, página anotada na observação.
- **Gráficos**: dois por linha; com "escala log" os eixos mostram log10 do valor (log c, log α).
- **Solver**: chute inicial ajustado (H+ por T_H; ln[C_j] reduzido quando espécies polinucleares
  estouram T_j) e nova tentativa com pH inicial 2, 7 e 12 se o Newton parar fora da solução.
- **Regenerar as abas MINTEQ**: `python tools/minteq/build_sheet.py ENTRADA.xlsx SAIDA.xlsx "Material e Teoria/bases de dados terceiros"`
  e depois recalcular no Excel ou no LibreOffice (as fórmulas da aba Species precisam de valores em
  cache: `soffice --headless --convert-to xlsx`).

## v3 (em desenvolvimento, 3.0.0-dev) — temperatura, gases, alta força iônica

Branch `v3`, projeto Docker `cheqmath-v3`, porta 8092 (v1: 8090; v2: 8091). Escopo:

- **Temperatura** (feito; `backend/app/thermo.py`, opção `temperature` em °C, 0–60): log K(T) pela
  expressão analítica da aba `T analítica MINTEQ` (usada como f(T) − f(25 °C), quando f(25 °C) confere
  com o log β do banco), Kw de Bandura & Lvov (2006) para OH⁻ = H₂O − H⁺, ou van 't Hoff com ΔrH°
  constante. Ks: o ΔrH° da planilha é o de dissolução (sentido do log Ks); no cálculo, o de formação
  é −ΔrH°. Espécie sem ΔrH° fica com o log K de 25 °C e é listada no aviso. A(T) e B(T) de
  Debye–Hückel/Davies por ρ (Kell, 1975) e ε_r (Malmberg & Maryott, 1956), escalados para 0,5091 e
  0,3283 a 25 °C. Espécie da aba Species sem ΔrH° herda o 'ΔrH° MINTEQ' anotado na observação.
  **Pendência:** a planilha da v2 somou −ν·log K_E ao log K das espécies MINTEQ com componente
  reescrito (NH4+ → NH3, H3BO3, HS−, Cr(OH)2+, Hg(OH)2, Sb, Sn, Ti, Tl, V), mas não −ν·ΔrH°_E ao ΔrH°
  (nem ao ΔrS°); o importador descarta o ΔrH° dessas 188 espécies até `build_sheet.py` ser corrigido
  com os ΔrH°_E dos arquivos .vdb.
- **Gases / sistema aberto**: aba `Gases MINTEQ`; pressão parcial fixa (ex.: CO₂ atmosférico) e
  sistema fechado com fase gasosa (volume de gás informado).
- **Alta força iônica**: modelo de Pitzer e/ou SIT para I > 0,5 mol kg⁻¹.

## Correções aplicadas à planilha (ver `import_log`)

| Espécie | Planilha | Usado | Motivo |
|---|---|---|---|
| hidróxido (OH⁻) | +15,75 | −14,00 | Sinal inconsistente com a estequiometria; −pKw a 25 °C |
| Cd(OH)ₙ, n = 1–4 | −10,08; −10,27; −12,95; −14,05 (stepwise) | −10,08; −20,35; −33,30; −47,35 (cumulativo) | O Teoria define K como constante de formação a partir dos componentes |

Confirme as correções de cádmio antes de usar os resultados.
