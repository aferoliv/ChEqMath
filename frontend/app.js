const FRONT_VERSION = "2.0.0-dev"; // mesma versão de APP_VERSION em backend/app/main.py
const $ = (id) => document.getElementById(id);
const OPENED_AS_FILE = location.protocol === "file:";
const ALL = "__all__";
const PROTON = "0002";
const WATER = "0001";
const WATER_CONC = 55.6; // mol/L, água pura (usada só para exibição)
const nuOf = {}; // código da espécie → [[componente, ν], ...]
const speciesInfo = {}; // código da espécie → {name, kind, log_beta, cap_of}
const excluded = new Set(); // espécies retiradas do cálculo pelo usuário (janela de equilíbrios)
let names = {};

function status(msg, isError = false) {
  const el = $("status");
  el.textContent = msg;
  el.className = isError ? "error" : "";
}

const API_DOWN = "A API não está respondendo (o container da API não subiu ou caiu). Veja o motivo com: docker compose -p cheqmath-v2 logs api --tail 40";

// Faixa de aviso no topo da página (erros da planilha, API fora do ar).
function banner(level, title, lines = [], hint = "") {
  const el = $("banner");
  el.className = `banner ${level}`;
  el.textContent = "";
  const h = document.createElement("strong");
  h.textContent = title;
  el.append(h);
  if (hint) {
    const p = document.createElement("div");
    p.textContent = `O que fazer: ${hint}`;
    el.append(p);
  }
  if (lines.length) {
    const ul = document.createElement("ul");
    lines.slice(0, 15).forEach((t) => {
      const li = document.createElement("li");
      li.textContent = t;
      ul.append(li);
    });
    if (lines.length > 15) {
      const li = document.createElement("li");
      li.textContent = `… e mais ${lines.length - 15}. Lista completa: docker compose -p cheqmath-v2 logs api`;
      ul.append(li);
    }
    el.append(ul);
  }
  el.hidden = false;
}

// Falha fatal da importação: faixa vermelha (a página não funciona sem o banco).
// Erros por linha, alertas e informações: só no console do navegador (F12 → Console).
async function checkImport() {
  let st;
  try { st = await api("/api/import-status"); } catch (e) { return; }
  if (st.ok === false) {
    banner("error", `Erro na planilha de dados (${st.xlsx}): ${st.fatal}`, st.errors || [], st.hint);
    console.error(`[ChEqMath] importação da planilha falhou: ${st.fatal}\nO que fazer: ${st.hint}`);
    return;
  }
  let items = [];
  try { items = (await api("/api/import-log")).items; } catch (e) { return; }
  const count = (lvl) => items.filter((x) => x.level === lvl).length;
  const nErr = count("erro");
  const head = `[ChEqMath] importação de ${st.xlsx} (${st.time}): ${st.n_components} componentes, ` +
    `${st.n_species} espécies · ${nErr} erro(s), ${count("alerta")} alerta(s)`;
  if (nErr) console.group(head); else console.groupCollapsed(head);
  items.forEach(({ level, message }) => {
    const line = `[${level}] ${message}`;
    if (level === "erro") console.error(line);
    else if (level === "alerta") console.warn(line);
    else console.info(line);
  });
  console.groupEnd();
}

async function api(path, body) {
  const opts = body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : {};
  let r;
  try {
    r = await fetch(path, opts);
  } catch (e) {
    throw new Error(API_DOWN);
  }
  if ([502, 503, 504].includes(r.status) && r.headers.get("content-type")?.includes("text/html")) {
    throw new Error(API_DOWN);   // resposta do nginx: a API não está de pé
  }
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw new Error(typeof e.detail === "string" ? e.detail : r.statusText);
  }
  return r.json();
}

// Números nas tabelas: 4 algarismos significativos. |x| ≥ 0,001 em decimal; abaixo, em notação científica.
const SUP = { "-": "⁻", "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹" };

function fmt(x) {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  if (x === 0) return "0";
  if (Math.abs(x) >= 0.001) return x.toPrecision(4).replace(".", ",");
  const [m, e] = x.toExponential(3).split("e");
  const exp = [...String(parseInt(e, 10))].map((c) => SUP[c]).join("");
  return `${m.replace(".", ",")} × 10${exp}`;
}

const MODEL_LABEL = { dh_ext: "Debye-Huckel Extendida", davies: "Davies" };

function activityModel() {
  return $("act-model").value;
}

function activityOpts() {
  const model = activityModel();
  if (model === "ideal") return { activity: "ideal" };
  const o = { activity: model };
  if (model === "dh_ext") o.ion_size = parseFloat($("dh-a").value) || 4.5;
  const I = $("dh-I").value;
  if (I !== "") o.ionic_strength = parseFloat(I);
  return o;
}

// Opções comuns a ponto, curva e Monte Carlo: modelo de atividade + espécies excluídas.
// número com casas fixas e vírgula decimal (mesmo padrão de fmt)
function dec(x, n) {
  if (x === null || x === undefined || Number.isNaN(x)) return "—";
  if (Math.abs(x) < 0.5 * 10 ** -n) x = 0;   // evita "−0,000"
  return x.toFixed(n).replace(".", ",").replace("-", "−");
}

function calcOpts() {
  return { ...activityOpts(), exclude: [...excluded] };
}

// Os sólidos (S0) entram sempre na lista de tipos; a caixa "Solubilidade (S0)" funciona como
// atalho que exclui/inclui todos os sólidos (eles aparecem em "espécies excluídas").
function kinds() {
  const ks = [...document.querySelectorAll("input[name=kind]:checked")].map((x) => x.value);
  if (!ks.includes("S0")) ks.push("S0");
  return ks;
}

function solidCodes() {
  return Object.entries(speciesInfo).filter(([, i]) => i.kind === "S0").map(([c]) => c);
}

function syncS0Box() {
  const box = document.querySelector('input[name=kind][value="S0"]');
  const sc = solidCodes();
  if (box && sc.length) box.checked = !sc.every((c) => excluded.has(c));
}

// Hidroxila: a concentração informada entra como T_H⁺ negativo (OH⁻ = −H⁺ no balanço de prótons).
const OH = "__OH__";

function totals() {
  const out = {};
  document.querySelectorAll("#comp-list .row").forEach((row) => {
    const num = row.querySelector("input[type=number]");
    if (num.value === "") return;
    const v = parseFloat(num.value);
    if (row.dataset.code === OH) out[PROTON] = (out[PROTON] || 0) - v;
    else out[row.dataset.code] = (out[row.dataset.code] || 0) + v;
  });
  return out;
}

// ---------- categorias (lista suspensa com seleção múltipla) ----------

function selectedCategories() {
  const boxes = [...document.querySelectorAll("#cat-box input[type=checkbox]")];
  const all = boxes.find((b) => b.value === ALL);
  if (!boxes.some((b) => b.checked) || (all && all.checked)) return [];
  return boxes.filter((b) => b.checked && b.value !== ALL).map((b) => b.value);
}

function updateCategorySummary() {
  const sel = selectedCategories();
  $("cat-summary").textContent = sel.length ? sel.join(", ") : "Todas as categorias";
}

function buildCategoryBox(categories) {
  const box = $("cat-box");
  box.textContent = "";
  [ALL, ...categories].forEach((value) => {
    const label = document.createElement("label");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.value = value;
    cb.checked = value === ALL;
    label.append(cb, document.createTextNode(value === ALL ? " Todas as categorias" : " " + value));
    box.append(label);
    cb.addEventListener("change", () => onCategoryChange(cb));
  });
}

function onCategoryChange(changed) {
  const boxes = [...document.querySelectorAll("#cat-box input[type=checkbox]")];
  const all = boxes.find((b) => b.value === ALL);
  if (changed.value === ALL && changed.checked) {
    boxes.forEach((b) => { if (b !== all) b.checked = false; });
  } else if (changed.checked && all) {
    all.checked = false;
  }
  if (!boxes.some((b) => b.checked) && all) all.checked = true;
  updateCategorySummary();
  loadComponents().catch((e) => status(e.message, true));
}

// ---------- componentes (lista suspensa filtrada) ----------

async function loadComponents() {
  const params = selectedCategories().map((c) => `categories=${encodeURIComponent(c)}`).join("&");
  const items = (await api(`/api/components${params ? "?" + params : ""}`)).items;
  const sel = $("comp");
  sel.textContent = "";
  const ph = document.createElement("option");
  ph.value = "";
  ph.textContent = "— escolha um componente —";
  sel.append(ph);
  const add = (value, text) => {
    const o = document.createElement("option");
    o.value = value;
    o.textContent = text;
    sel.append(o);
  };
  items.forEach((c) => { names[c.code] = c.name; });
  // H⁺ e OH⁻ sempre no início; demais componentes em ordem alfabética (vinda da API)
  const proton = items.find((c) => c.code === PROTON);
  if (proton) add(PROTON, proton.name);
  add(OH, "Hidroxila (OH⁻)");
  items.filter((c) => !c.is_solvent && c.code !== PROTON).forEach((c) => add(c.code, c.name));
}

function addSelected() {
  const sel = $("comp");
  const code = sel.value;
  if (!code) return status("Escolha um componente na lista.", true);
  if (document.querySelector(`#comp-list .row[data-code="${code}"]`)) {
    return status("Este componente já está na lista de totais.", true);
  }
  const row = document.createElement("div");
  row.className = "row";
  row.dataset.code = code;
  const label = document.createElement("span");
  label.textContent = code === OH ? "Hidroxila (OH⁻)" : names[code] || code;
  const num = document.createElement("input");
  num.type = "number";
  num.step = "any";
  num.placeholder = "mol/L";
  num.addEventListener("input", refreshRefSelect);
  const rm = document.createElement("button");
  rm.type = "button";
  rm.className = "rm";
  rm.textContent = "✕";
  rm.title = "remover";
  rm.addEventListener("click", () => { row.remove(); refreshRefSelect(); });
  row.append(label, num, rm);
  $("comp-list").append(row);
  num.focus();
  sel.value = "";
  refreshRefSelect();
}

function refreshRefSelect() {
  const sel = $("ref");
  const keys = Object.keys(totals()).filter((k) => k !== "0002");
  const current = sel.value;
  sel.textContent = "";
  keys.forEach((k) => {
    const o = document.createElement("option");
    o.value = k;
    o.textContent = names[k] || k;
    sel.append(o);
  });
  if (keys.includes(current)) sel.value = current;
}

// ---------- cálculos ----------

let curveData = null; // último resultado de curva

function plotCurve() {
  if (!curveData) return;
  const d = curveData;
  const log = $("curve-log").checked;
  const series = [
    { name: `${chemHTML(names[d.ref] || d.ref)} livre`, y: d.free },
    ...Object.entries(d.fractions).map(([code, y]) => ({ name: chemHTML(names[code] || code), y })),
  ];
  const traces = series
    .filter((s) => s.y.some((v) => v > 1e-8))
    .map((s) => ({ x: d.ph, y: s.y, mode: "lines", name: s.name }));
  const yaxis = { title: "fração do total", type: log ? "log" : "linear" };
  if (!log) yaxis.range = [0, 1.02];
  const xaxis = { title: "pH" };
  const x0 = parseFloat($("curve-xmin").value), x1 = parseFloat($("curve-xmax").value);
  if (Number.isFinite(x0) && Number.isFinite(x1)) {
    if (x1 > x0) xaxis.range = [x0, x1];
    else return status("Intervalo de pH inválido: pH máx deve ser maior que pH mín.", true);
  }
  const y0 = parseFloat($("curve-ymin").value), y1 = parseFloat($("curve-ymax").value);
  if (Number.isFinite(y0) && Number.isFinite(y1)) {
    if (y1 > y0 && (!log || y0 > 0)) yaxis.range = log ? [Math.log10(y0), Math.log10(y1)] : [y0, y1];
    else return status("Intervalo de y inválido: y máx deve ser maior que y mín (e y mín > 0 no eixo log).", true);
  }
  Plotly.newPlot("plot-dist", traces, {
    title: `Fração de ${chemHTML(names[d.ref] || d.ref)} por espécie`,
    xaxis,
    yaxis,
    legend: { orientation: "h", y: -0.2 },   // legenda embaixo: a área do gráfico não é espremida
    margin: { t: 40, b: 90 },
  }, { responsive: true });
}

async function runCurve() {
  const t = totals();
  const ligands = Object.keys(t).filter((k) => k !== "0002");
  if (!ligands.length) return status("Adicione ao menos um componente (exceto H⁺) com total.", true);
  status("calculando curva…");
  const data = await api("/api/curve", {
    totals: t,
    kinds: kinds(),
    ph_min: parseFloat($("ph-min").value),
    ph_max: parseFloat($("ph-max").value),
    ph_points: parseInt($("ph-points").value, 10),
    ref: $("ref").value || ligands[0],
    ...calcOpts(),
  });
  Object.assign(names, data.names);
  curveData = data;
  plotCurve();
  Plotly.newPlot("plot-ht", [{ x: data.ph, y: data.H_total, mode: "lines", name: "T_H⁺ implícito" }], {
    title: "Prótons adicionados para manter o pH (negativo = base)",
    xaxis: { title: "pH" },
    yaxis: { title: "T_H⁺ (mol/L)" },
    margin: { t: 40 },
  }, { responsive: true });
  let msg = `curva pronta: ${data.ph.length} pontos.`;
  if (MODEL_LABEL[data.activity_model]) {
    const Is = data.ionic_strength;
    msg += ` ${MODEL_LABEL[data.activity_model]}: I de ${fmt(Math.min(...Is))} a ${fmt(Math.max(...Is))} mol/L.`;
  }
  status(msg);
}

const chem = (name) => ({ html: chemHTML(name) });   // célula de tabela com fórmula formatada

function table(headers, rows) {
  const t = document.createElement("table");
  const thead = t.createTHead().insertRow();
  // célula ou cabeçalho pode ser texto ou {html: "..."} (fórmulas com sub/superíndices)
  const put = (el, v) => { if (v && typeof v === "object" && "html" in v) el.innerHTML = v.html; else el.textContent = v; };
  headers.forEach((h) => { const th = document.createElement("th"); put(th, h); thead.append(th); });
  const tb = t.createTBody();
  rows.forEach((cells) => {
    const tr = tb.insertRow();
    cells.forEach((c) => { const td = tr.insertCell(); put(td, c); });
  });
  return t;
}

// Agrupamento na tabela e no gráfico: família = primeiro componente (exceto H⁺ e água);
// dentro da família, componente livre primeiro e depois espécies por número crescente de ligantes.
function familyOf(code) {
  const nu = nuOf[code];
  if (!nu) return code;
  const comps = nu.map(([j]) => j).filter((j) => j !== WATER && j !== PROTON).sort();
  return comps.length ? comps[0] : PROTON;
}

function orderKey(e) {
  if (e.free) return -1;
  const fam = familyOf(e.code);
  const key = (nuOf[e.code] || [])
    .filter(([j]) => j !== fam)
    .reduce((s, [, n]) => s + Math.abs(n), 0);
  return key + (e.solid ? 0.5 : 0);
}

let barData = null; // último resultado de ponto: {labels, values}
let lastPoint = null; // último resultado de ponto completo (para o gráfico por componente)

// Gráfico "espécies de um componente": contribuição ν_ij·c_i de cada espécie dissolvida que
// contém o componente j (ν > 0), mais a forma livre; % em relação ao total em solução.
function fillCompDist(r, tots) {
  const sel = $("comp-dist");
  const prev = sel.value;
  sel.textContent = "";
  pointComponents(tots).forEach((j) => {
    const o = document.createElement("option");
    o.value = j;
    o.textContent = names[j] || j;
    sel.append(o);
  });
  if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
}

function plotComp() {
  if (!lastPoint) return;
  const r = lastPoint;
  const j = $("comp-dist").value;
  if (!j) return;
  const items = [{ label: `${chemHTML(names[j] || j)} livre`, v: r.free[j] ?? 0 }];
  Object.entries(r.species).forEach(([code, c]) => {
    const nu = Object.fromEntries(nuOf[code] || [])[j] || 0;
    if (nu > 0 && c > 0) items.push({ label: chemHTML(names[code] || code), v: nu * c });
  });
  const tot = items.reduce((a, b) => a + b.v, 0);
  items.sort((a, b) => b.v - a.v);
  const log = $("comp-log").checked;
  Plotly.newPlot("plot-comp", [{
    x: items.map((i) => i.label), y: items.map((i) => i.v), type: "bar",
    text: items.map((i) => `${(100 * i.v / tot).toFixed(1).replace(".", ",")} %`), textposition: "outside",
    hovertemplate: "%{x}<br>%{y:.4g} mol/L<br>%{text}<extra></extra>",
  }], {
    title: `Espécies de ${chemHTML(names[j] || j)} em solução (total dissolvido ${fmt(tot)} mol/L)`,
    xaxis: { tickangle: -45, automargin: true },
    yaxis: { title: `ν·c (mol/L de ${names[j] || j})`, type: log ? "log" : "linear", exponentformat: "e" },
    margin: { t: 40, b: 120 },
  }, { responsive: true });
}

function plotBars() {
  if (!barData) return;
  const log = $("bar-log").checked;
  const lo = parseFloat($("bar-min").value);
  const hi = parseFloat($("bar-max").value);
  const yaxis = { title: "concentração (mol/L)", type: log ? "log" : "linear", exponentformat: "e" };
  if (Number.isFinite(lo) && Number.isFinite(hi)) {
    if (hi <= lo || (log && lo <= 0)) {
      status("Intervalo inválido: y máx deve ser maior que y mín (e y mín > 0 no eixo log).", true);
    } else {
      // no eixo log, o Plotly usa log10 dos limites
      yaxis.range = log ? [Math.log10(lo), Math.log10(hi)] : [lo, hi];
    }
  }
  Plotly.newPlot("plot-bar", [{ x: barData.labels, y: barData.values, type: "bar", name: "concentração" }], {
    title: "Concentrações no equilíbrio",
    xaxis: { tickangle: -45, automargin: true },
    yaxis,
    margin: { t: 40, b: 120 },
  }, { responsive: true });
}

// Componentes da condição calculada, na ordem da lista (+ H⁺ no fim, se não informado).
function pointComponents(tots) {
  const comps = [];
  document.querySelectorAll("#comp-list .row").forEach((row) => {
    const code = row.dataset.code === OH ? PROTON : row.dataset.code;
    if (code !== WATER && code in tots && !comps.includes(code)) comps.push(code);
  });
  if (!comps.includes(PROTON)) comps.push(PROTON);
  return comps;
}

// Concentrações analíticas: total informado = em solução + nos sólidos (por componente),
// e a lista de sólidos formados (m_s, mol/L de sistema).
function renderAnalytic(r, tots) {
  const comps = pointComponents(tots);
  const inSolids = {};
  Object.entries(r.solids || {}).forEach(([code, m]) => {
    (nuOf[code] || []).forEach(([j, nu]) => { inSolids[j] = (inSolids[j] || 0) + nu * m; });
  });
  const inSolution = (j) => {
    let s = r.free[j] ?? 0;
    Object.entries(r.species).forEach(([code, c]) => {
      const nu = Object.fromEntries(nuOf[code] || []);
      s += (nu[j] || 0) * c;
    });
    return s;
  };
  const rows = comps.map((j) => {
    let total = tots[j] ?? r.implied_totals?.[j] ?? inSolution(j) + (inSolids[j] || 0);
    if (!(j in tots) && Math.abs(total) < 1e-12) total = 0;   // T_H+ não informado = 0 (ruído numérico)
    return [chem(names[j] || j), fmt(total), fmt(inSolution(j)), fmt(inSolids[j] || 0)];
  });
  const box = $("analytic");
  box.textContent = "";
  box.append(table(["componente", "total", "em solução", "nos sólidos"], rows));
  renderSaturation(r);
}

// Sólidos possíveis (solubilidade intrínseca): IAP = a(espécie pouco solúvel)/S0, no equilíbrio
// e na solução hipotética sem precipitação (antes de o sólido se formar).
function renderSaturation(r) {
  const sbox = $("solids");
  sbox.textContent = "";
  const sat = r.saturation || [];
  if (!sat.length) {
    const p = document.createElement("p");
    p.className = "hint";
    p.textContent = "Nenhum sólido no cálculo com os componentes e equilíbrios atuais (sólidos desmarcados não entram).";
    sbox.append(p);
    return;
  }
  const L = (x) => (x === null || x === undefined ? "—" : dec(x, 3));
  const P = (x) => (x === null || x === undefined ? "—" : fmt(10 ** x));
  const state = (x) => {
    if (x.log_IAP === null) return "—";
    if (x.m > 1e-15) return "saturado (precipitado)";
    if (x.log_IAP > 0.005) return "supersaturado";
    return x.log_IAP > -0.005 ? "saturado" : "subsaturado";
  };
  // uma coluna por sólido (costumam ser poucos), uma linha por grandeza
  const t = table(["", ...sat.map((x) => chem(`${x.name.replace(/\s*\(s\)\s*$/i, "")}(s)`))], [
    ["espécie pouco solúvel", ...sat.map((x) => chem(x.target))],
    ["log a(espécie)", ...sat.map((x) => L(x.log_a_target))],
    ["log S₀", ...sat.map((x) => L(x.log_S0))],
    ["IAP = a/S₀", ...sat.map((x) => P(x.log_IAP))],
    ["log IAP", ...sat.map((x) => L(x.log_IAP))],
    ["IAP sem precipitação", ...sat.map((x) => P(x.log_IAP_noprec))],
    ["m (mol/L)", ...sat.map((x) => fmt(x.m))],
    ["estado", ...sat.map(state)],
  ]);
  t.classList.add("sat-table");
  const h = document.createElement("h3");
  h.textContent = "Sólidos possíveis";
  sbox.append(h, t);
  const p = document.createElement("p");
  p.className = "hint";
  p.innerHTML = "Solubilidade intrínseca: IAP = a(espécie pouco solúvel)/S<sub>0</sub>. " +
    "IAP &lt; 1: subsaturado; IAP = 1: saturado (sólido presente); IAP &gt; 1: supersaturado. " +
    "“IAP sem precipitação”: a mesma solução calculada sem nenhum sólido.";
  sbox.append(p);
}

// Abre a página de matrizes de entrada com a condição atual (mesmo corpo do cálculo do ponto).
function openMatrices() {
  const body = { totals: totals(), kinds: kinds(), ...calcOpts() };
  try { localStorage.setItem("cheqmath.matrices", JSON.stringify(body)); } catch (err) { /* sem storage */ }
  // aba com nome fixo: reaproveitada (e recarregada com a condição atual) em vez de abrir outra
  const w = window.open("matrizes.html", "cheqmath-matrizes");
  if (w) w.focus();
}

// Tabela de combinações: Σ[i] sobre as espécies dissolvidas que contêm os dois componentes
// (ν ≠ 0 em ambos; ex.: Cd(OH)⁺ entra em Cd–H⁺ com ν_H = −1). Sólidos não entram.
// Diagonal: concentração livre do componente. Triângulo inferior: "–" (a matriz é simétrica).
function renderCombos(r, tots) {
  const comps = pointComponents(tots);
  const sum = (j, k) => {
    let s = 0;
    Object.entries(r.species).forEach(([code, c]) => {
      const nu = Object.fromEntries(nuOf[code] || []);
      if ((nu[j] || 0) !== 0 && (nu[k] || 0) !== 0) s += c;
    });
    return s;
  };
  const t = document.createElement("table");
  const hr = t.createTHead().insertRow();
  const corner = document.createElement("th");
  corner.className = "sigma";
  corner.textContent = "Σ[i]";
  hr.append(corner);
  comps.forEach((k) => { const th = document.createElement("th"); th.innerHTML = chemHTML(names[k] || k); hr.append(th); });
  const tb = t.createTBody();
  comps.forEach((j, a) => {
    const tr = tb.insertRow();
    const th = document.createElement("th");
    th.className = "row-h";
    th.innerHTML = chemHTML(names[j] || j);
    tr.append(th);
    comps.forEach((k, b) => {
      const td = tr.insertCell();
      if (b < a) td.textContent = "–";
      else if (b === a) td.textContent = fmt(r.free[j] ?? 0);
      else td.textContent = fmt(sum(j, k));
    });
  });
  const box = $("combos");
  box.textContent = "";
  box.append(t);
}

function toggleGraphs() {
  const sec = $("graphs");
  const btn = $("btn-graphs");
  sec.hidden = !sec.hidden;
  btn.setAttribute("aria-expanded", String(!sec.hidden));
  if (!sec.hidden) {
    // gráficos desenhados com a seção oculta ficam sem largura: redesenha ao abrir
    plotBars();
    plotComp();
    if (curveData) plotCurve();
    ["plot-bar", "plot-comp", "plot-dist", "plot-ht"].forEach((id) => {
      const el = $(id);
      if (el && el.data) Plotly.Plots.resize(el);
    });
    sec.scrollIntoView({ behavior: "smooth", block: "start" });
  }
}

async function runPoint() {
  const body = { totals: totals(), kinds: kinds(), ...calcOpts() };
  status("calculando…");
  const r = await api("/api/speciate", body);
  Object.assign(names, r.names);
  const out = $("point-result");
  out.textContent = "";
  const lbl = MODEL_LABEL[r.activity_model];
  $("summary").textContent = `pH = ${fmt(r.ph)}   ·   I = ${fmt(r.ionic_strength)} mol/L`;
  const h = document.createElement("p");
  h.className = "hint";
  h.textContent = (lbl ? `${lbl} (${r.I_iterations} it. em I)` : "γ = 1 (sem correção de atividade)") +
    `   ·   resíduo máx. = ${fmt(r.residual)}   ·   iterações = ${r.iterations}`;
  out.append(h);
  (r.warnings || []).forEach((w) => {
    const p = document.createElement("p");
    p.className = "warn-msg";
    p.textContent = w;
    out.append(p);
  });
  const entries = [];
  Object.entries(r.free).forEach(([code, c]) => { if (c > 1e-15) entries.push({ code, c, free: true }); });
  Object.entries(r.species).forEach(([code, c]) => { if (c > 1e-15) entries.push({ code, c }); });
  Object.entries(r.solids).forEach(([code, m]) => { if (m > 1e-15) entries.push({ code, c: m, solid: true }); });
  entries.sort((a, b) => {
    const fa = familyOf(a.code), fb = familyOf(b.code);
    if (fa !== fb) return fa < fb ? -1 : 1;
    return orderKey(a) - orderKey(b);
  });
  const labelOf = (e) => (e.solid ? `${names[e.code] || e.code} (sólido)` : names[e.code] || e.code);
  // atividade a = γ·c (γ = 1 no modelo ideal); sólidos e totais analíticos não têm atividade
  // sólidos e concentrações analíticas ficam no quadro à esquerda
  const rows = entries.filter((e) => !e.solid).map((e) => {
    const lg = (r.log_gamma || {})[e.code] ?? 0;
    return [chem(labelOf(e)), fmt(e.c), dec(Math.log10(e.c), 3), dec(lg, 4), fmt(e.c * 10 ** lg)];
  });
  rows.push(["Água", fmt(WATER_CONC), dec(Math.log10(WATER_CONC), 3), "—", "1 (convenção)"]);
  const tbl = table(["espécie", "concentração (mol/L)", "log [ ]", "log γ", "atividade / (mol/L)"], rows);
  if (!r.converged) {
    // aviso no início da tabela; os valores do último iterado continuam exibidos
    const tr = tbl.tBodies[0].insertRow(0);
    tr.className = "warn";
    const td = tr.insertCell();
    td.colSpan = 5;
    td.textContent = r.message;
  }
  out.append(tbl);
  renderAnalytic(r, body.totals);
  renderCombos(r, body.totals);
  barData = { labels: entries.map((e) => chemHTML(labelOf(e))), values: entries.map((e) => e.c) };
  lastPoint = r;
  fillCompDist(r, body.totals);
  if (!$("graphs").hidden) plotComp();
  plotBars();
  status("ponto calculado.");
}

async function runMC() {
  status("Monte Carlo…");
  const r = await api("/api/mc", {
    totals: totals(),
    kinds: kinds(),
    sd: parseFloat($("mc-sd").value),
    n: 300,
    seed: 0,
    ...calcOpts(),
  });
  Object.assign(names, r.names);
  const out = $("mc-result");
  out.textContent = "";
  const h2 = document.createElement("h2");
  h2.textContent = "Incerteza (Monte Carlo)";
  out.append(h2);
  if (r.pH) {
    const p = document.createElement("p");
    p.textContent =
      `pH = ${fmt(r.pH.mean)} ± ${fmt(r.pH.std)} (1σ, σ log β = ${r.sd_logbeta}, ` +
      `${r.n_ok} de ${r.n_ok + r.n_fail} simulações convergiram)`;
    out.append(p);
  }
  const rows = Object.entries(r.species)
    .sort((a, b) => b[1].mean - a[1].mean)
    .map(([code, s]) => [chem(names[code] || code), fmt(s.mean), fmt(s.std)]);
  out.append(table(["espécie", "média (mol/L)", "σ (mol/L)"], rows));
  status("Monte Carlo pronto.");
}

async function showVersion() {
  let back = "?";
  try {
    back = (await api("/api/version")).version;
  } catch (e) {
    back = "indisponível";
    banner("error", "API fora do ar: os cálculos não funcionarão.", [],
      "rode 'docker compose -p cheqmath-v2 logs api --tail 40' para ver o motivo; " +
      "se for erro na planilha, corrija-a e reconstrua a imagem (atualizar_docker.bat, opção [1])");
  }
  const tag = $("version");
  tag.textContent = back === FRONT_VERSION ? `v${FRONT_VERSION}` : `frontend v${FRONT_VERSION} ≠ backend v${back}`;
  if (back !== FRONT_VERSION) tag.style.color = "#fca5a5";
}

// ---- janela "Equilíbrios considerados" ------------------------------------------------
const KIND_TXT = { ABB: "ácido-base", complex: "complexo", S0: "sólido (S0)" };

function currentComponents() {
  const set = new Set([PROTON]);
  document.querySelectorAll("#comp-list .row").forEach((row) => {
    const code = row.dataset.code === OH ? PROTON : row.dataset.code;
    if (code !== WATER) set.add(code);
  });
  return set;
}

// Espécies que entram no cálculo com os componentes e tipos atuais, agrupadas pelos
// componentes que contêm (sem água; H⁺ só define o grupo quando é o único).
function candidateGroups() {
  const comps = currentComponents();
  const ks = new Set(kinds());
  const groups = new Map();
  Object.entries(nuOf).forEach(([code, nu]) => {
    const info = speciesInfo[code];
    if (!info || !ks.has(info.kind)) return;
    const cs = nu.map(([c]) => c).filter((c) => c !== WATER);
    if (!cs.every((c) => comps.has(c))) return;
    let key = cs.filter((c) => c !== PROTON).sort();
    if (!key.length) key = [PROTON];
    const label = key.map((c) => names[c] || c).join(" + ");   // texto (legenda do grupo)
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label).push(code);
  });
  return [...groups.entries()].sort((a, b) => a[0].localeCompare(b[0]));
}

function updateEqLink() {
  // conta só as excluídas que entrariam no sistema atual (componentes adicionados)
  const possible = new Set(candidateGroups().flatMap(([, codes]) => codes));
  const n = [...excluded].filter((c) => possible.has(c)).length;
  $("eq-link").textContent = n ? `Equilíbrios considerados: ${n} espécie(s) excluída(s)` : "Equilíbrios considerados: todos";
  syncS0Box();
}

function buildEqDialog() {
  const body = $("eq-body");
  body.textContent = "";
  const groups = candidateGroups();
  if (!groups.length) {
    const p = document.createElement("p");
    p.className = "hint";
    p.textContent = "Adicione componentes para ver os equilíbrios.";
    body.append(p);
    return;
  }
  groups.forEach(([label, codes]) => {
    const fs = document.createElement("fieldset");
    const lg = document.createElement("legend");
    const gbox = document.createElement("input");
    gbox.type = "checkbox";
    lg.append(gbox, ` ${label}`);
    fs.append(lg);
    const boxes = codes.map((code) => {
      const info = speciesInfo[code];
      const lab = document.createElement("label");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = !excluded.has(code);
      cb.dataset.code = code;
      const nm = document.createElement("span");
      nm.innerHTML = ` ${chemHTML(info.name)}`;
      lab.append(cb, nm);
      const small = document.createElement("span");
      small.className = "hint";
      small.textContent = ` ${KIND_TXT[info.kind] || info.kind}, log K = ${dec(info.log_beta, 2)}`;
      lab.append(small);
      fs.append(lab);
      cb.addEventListener("change", () => {
        if (cb.checked) excluded.delete(code); else excluded.add(code);
        syncGroup();
        updateEqLink();
      });
      return cb;
    });
    const syncGroup = () => {
      const on = boxes.filter((b) => b.checked).length;
      gbox.checked = on === boxes.length;
      gbox.indeterminate = on > 0 && on < boxes.length;
    };
    gbox.addEventListener("change", () => {
      boxes.forEach((b) => {
        b.checked = gbox.checked;
        if (gbox.checked) excluded.delete(b.dataset.code); else excluded.add(b.dataset.code);
      });
      syncGroup();
      updateEqLink();
    });
    syncGroup();
    body.append(fs);
  });
}

function setupEqDialog() {
  const dlg = $("eq-dialog");
  $("eq-link").addEventListener("click", (e) => {
    buildEqDialog();
    dlg.showModal();
  });
  $("eq-close").addEventListener("click", () => dlg.close());
  $("eq-all").addEventListener("click", () => {
    excluded.clear();
    buildEqDialog();
    updateEqLink();
  });
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
}

function setupHelp() {
  const dlg = $("act-help");
  $("act-help-link").addEventListener("click", (e) => {
    e.preventDefault();
    dlg.showModal();
  });
  // clique fora da caixa fecha o pop-up
  dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
}

// Seleção feita na página de matrizes (outra aba): substitui as exclusões desta página.
window.addEventListener("storage", (e) => {
  if (e.key !== "cheqmath.exclude" || !e.newValue) return;
  let list = [];
  try { list = JSON.parse(e.newValue).list || []; } catch (err) { return; }
  excluded.clear();
  list.forEach((c) => excluded.add(c));
  updateEqLink();
  status("seleção de espécies alterada na página de matrizes — clique em Calcular nessa Condição.");
});

async function init() {
  setupHelp();
  setupEqDialog();
  $("mat-link").addEventListener("click", openMatrices);
  window.name = "cheqmath-principal";
  document.querySelector('input[name=kind][value="S0"]').addEventListener("change", (e) => {
    solidCodes().forEach((c) => (e.target.checked ? excluded.delete(c) : excluded.add(c)));
    updateEqLink();
  });
  $("comp-dist").addEventListener("change", plotComp);
  $("comp-log").addEventListener("change", plotComp);
  await showVersion();
  checkImport();
  if (OPENED_AS_FILE) {
    status("Esta pagina precisa ser aberta pelo Docker: http://localhost:8091 (nao pelo arquivo index.html).", true);
    return;
  }
  try {
    // nomes de todos os componentes (para tabelas de resultado, mesmo fora do filtro atual)
    (await api("/api/components")).items.forEach((c) => { names[c.code] = c.name; });
    (await api("/api/species")).items.forEach((s) => {
      nuOf[s.code] = s.nu;
      speciesInfo[s.code] = { name: s.name, kind: s.kind, log_beta: s.log_beta, cap_of: s.cap_of };
    });
    buildCategoryBox((await api("/api/categories")).items);
    updateCategorySummary();
    await loadComponents();
    $("btn-add").addEventListener("click", addSelected);
    $("act-model").addEventListener("change", () => {
      const m = activityModel();
      $("dh-a").disabled = m !== "dh_ext";
      $("dh-I").disabled = m === "ideal";
    });
    $("btn-graphs").addEventListener("click", toggleGraphs);
    ["bar-log", "bar-min", "bar-max"].forEach((id) => $(id).addEventListener("change", plotBars));
    ["curve-log", "curve-xmin", "curve-xmax", "curve-ymin", "curve-ymax"].forEach((id) =>
      $(id).addEventListener("change", plotCurve));
    // trocar o componente recalcula a curva (as frações dependem do total de referência)
    $("ref").addEventListener("change", () => {
      if (curveData) runCurve().catch((e) => status(e.message, true));
    });
    $("btn-curve").addEventListener("click", () => runCurve().catch((e) => status(e.message, true)));
    $("btn-point").addEventListener("click", () => runPoint().catch((e) => status(e.message, true)));
    $("btn-mc").addEventListener("click", () => runMC().catch((e) => status(e.message, true)));
    status("pronto: escolha categorias, adicione componentes e informe os totais.");
  } catch (e) {
    status(`não foi possível carregar a API: ${e.message}`, true);
  }
}

init();
