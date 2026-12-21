const FRONT_VERSION = "3.0.0-dev"; // mesma versão de APP_VERSION em backend/app/main.py
const $ = (id) => document.getElementById(id);
const OPENED_AS_FILE = location.protocol === "file:";
const ALL = "__all__";
const PROTON = "0002";
const WATER = "0001";
const WATER_CONC = 55.6; // mol/L, água pura (usada só para exibição)
const nuOf = {}; // código da espécie → [[componente, ν], ...]
const speciesInfo = {}; // código da espécie → {name, kind, log_beta, cap_of, ref, minteq}
const SOLID_KINDS = ["S0", "Ks"];
const excluded = new Set(); // espécies retiradas do cálculo pelo usuário (janela de equilíbrios)
const smilesOf = {}; // código do componente → SMILES (coluna SMILES da aba components)
let names = {};

function status(msg, isError = false) {
  const el = $("status");
  el.textContent = msg;
  el.className = isError ? "error" : "";
}

const API_DOWN = "A API não está respondendo (o container da API não subiu ou caiu). Veja o motivo com: docker compose -p cheqmath-v3 logs api --tail 40";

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
      li.textContent = `… e mais ${lines.length - 15}. Lista completa: docker compose -p cheqmath-v3 logs api`;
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
  if (model === "dh_ext") {
    o.ion_size = parseFloat($("dh-a").value) || 4.5;
    o.db_ion_sizes = $("dh-db").checked;
  }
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

function solidMode() {
  return document.querySelector("input[name=solid-mode]:checked")?.value || "S0";
}

// pH fixo: H⁺ deixa de ser incógnita (a_H⁺ = 10^−pH); os totais de H⁺/OH⁻ informados não entram
// e o T_H⁺ necessário para manter o pH sai em implied_totals.
function fixedPH() {
  if (!$("ph-fix").checked) return null;
  const v = parseFloat($("ph-fix-val").value);
  if (!Number.isFinite(v)) throw new Error("Informe um valor numérico de pH fixo.");
  return v;
}

function calcTotals() {
  const t = totals();
  if ($("ph-fix").checked) delete t[PROTON];
  return t;
}

function fixedOpts() {
  const ph = fixedPH();
  return ph === null ? {} : { fixed_ph: ph };
}

function syncFixedPH() {
  const on = $("ph-fix").checked;
  $("ph-fix-val").disabled = !on;
  $("ph-fix-hint").hidden = !on;
  document.querySelector(".ph-fix").classList.toggle("on", on);
  document.body.classList.toggle("ph-fixed", on);
  $("btn-point").textContent = on ? "Calcular no pH fixo" : "Calcular nessa Condição";
}

function setupFixedPH() {
  $("ph-fix").addEventListener("change", syncFixedPH);
  $("ph-fix-val").addEventListener("keydown", (e) => { if (e.key === "Enter") $("btn-point").click(); });
  syncFixedPH();
}

// Temperatura do cálculo (°C, 0–60; v3)
function temperature() {
  const v = parseFloat($("temp").value);
  if (!Number.isFinite(v) || v < 0 || v > 60) throw new Error("Temperatura deve estar entre 0 e 60 °C.");
  return v;
}

function calcOpts() {
  return { ...activityOpts(), exclude: [...excluded], solid_mode: solidMode(), temperature: temperature() };
}

// Balanço de carga (Método XXI): falta de eletrólitos = −Σ z_j T_j (totais informados);
// q_x c_x = −Σ q_i [i] (espécies dissolvidas no equilíbrio). q_x c_x > 0: falta cátion; < 0: falta ânion.
function renderChargeBalance(r) {
  const cb = r.charge_balance;
  if (!cb) return;
  const sgn = (x) => (x > 0 ? "+" : "") + fmt(x);
  const kind = (x) => (x > 0 ? "falta cátion" : x < 0 ? "falta ânion" : "solução neutra");
  const line = document.createElement("div");
  line.className = "charge-line";
  line.innerHTML = `falta de eletrólitos = ${sgn(cb.electrolyte_deficit)} mol/L   ·   ` +
    `q<sub>x</sub>c<sub>x</sub> = ${sgn(cb.qxcx)} mol/L <span class="hint">(${kind(cb.qxcx)})</span>`;
  line.title = "Falta de eletrólitos: −Σ z·T dos totais analíticos informados (carga dos contraíons não informados). " +
    "q_x c_x: −Σ q_i [i] das espécies dissolvidas no equilíbrio (balanço de carga com o íon ausente x). " +
    "Sem pH fixo os dois coincidem; com pH fixo a diferença é o ácido/base forte acrescentado para manter o pH." +
    ((cb.no_charge || []).length ? ` Componentes sem carga na base (contados como 0): ${cb.no_charge.join(", ")}.` : "");
  $("summary").append(line);
}

// Avisos devolvidos pela API (ex.: espécies sem ΔrH° fora de 25 °C)
function tempNote(r) {
  const t = r?.temperature;
  if (!t || Math.abs(t.t_C - 25) < 1e-9) return "";
  return `${dec(t.t_C, 1)} °C (pKw = ${dec(t.pKw, 3)})`;
}

// Os sólidos (S0 e Ks) entram sempre na lista de tipos; a caixa "Sólidos (S0 / Ks)" funciona como
// atalho que exclui/inclui todos os sólidos (eles aparecem em "espécies excluídas").
function kinds() {
  const ks = [...document.querySelectorAll("input[name=kind]:checked")].map((x) => x.value)
    .filter((k) => !SOLID_KINDS.includes(k));
  return [...ks, ...SOLID_KINDS];
}

function solidCodes() {
  return Object.entries(speciesInfo).filter(([, i]) => SOLID_KINDS.includes(i.kind)).map(([c]) => c);
}

function syncS0Box() {
  const box = document.querySelector('input[name=kind][value="S0"]');
  const sc = possibleSolids().map((x) => x.code);
  if (box && sc.length) box.checked = !sc.every((c) => excluded.has(c));
}

// Hidroxila: a concentração informada entra como T_H⁺ negativo (OH⁻ = −H⁺ no balanço de prótons).
const OH = "__OH__";

// Unidade de concentração escolhida em cada componente; a API recebe sempre mol/L.
const UNITS = { "mol/L": 1, "mmol/L": 1e-3, "µmol/L": 1e-6 };
const UNIT_KEY = "cheqmath.unit";   // última unidade usada (padrão das próximas linhas)

function defaultUnit() {
  try { const u = localStorage.getItem(UNIT_KEY); if (u in UNITS) return u; } catch (e) { /* sem storage */ }
  return "mol/L";
}

function rowUnit(row) {
  const u = row.querySelector("select.unit")?.value;
  return u in UNITS ? u : "mol/L";
}

// total de uma linha em mol/L (null se vazio)
function rowTotal(row) {
  const num = row.querySelector("input[type=number]");
  if (num.value === "") return null;
  return parseFloat(num.value) * UNITS[rowUnit(row)];
}

function totals() {
  const out = {};
  document.querySelectorAll("#comp-list .row").forEach((row) => {
    const v = rowTotal(row);
    if (v === null) return;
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

// Busca: o texto digitado é comparado (sem acentos, sem maiúsculas, ignorando sinais de
// carga e pontuação) ao nome e ao código; cada palavra digitada deve aparecer. Primeiro os
// que começam pelo termo, depois os que o contêm. Setas ↑/↓ navegam, Enter/clique adiciona.
let compItems = [];                       // [{value, text, key}]
const combo = { list: [], active: -1 };

function normKey(s) {
  return String(s ?? "")
    .normalize("NFD").replace(/[\u0300-\u036f]/g, "")
    .replace(/[⁰¹²³⁴⁵⁶⁷⁸⁹]/g, (d) => "⁰¹²³⁴⁵⁶⁷⁸⁹".indexOf(d))
    .replace(/[₀₁₂₃₄₅₆₇₈₉]/g, (d) => "₀₁₂₃₄₅₆₇₈₉".indexOf(d))
    .replace(/[⁺⁻]/g, "")
    .toLowerCase();
}
const squash = (s) => s.replace(/[^a-z0-9]/g, "");

// Sinônimos de busca (nomes em português, fórmulas usuais, abreviações). Chave: nome do
// componente sem acentos/maiúsculas; elementos são reconhecidos pelo símbolo no início do nome.
const ELEMENTS = {
  H: "hidrogenio hydrogen proton", Li: "litio lithium", Be: "berilio beryllium", Na: "sodio sodium",
  Mg: "magnesio magnesium", Al: "aluminio aluminum aluminium", K: "potassio potassium", Ca: "calcio calcium",
  Sc: "escandio scandium", Ti: "titanio titanium", V: "vanadio vanadium", Cr: "cromo chromium",
  Mn: "manganes manganese", Fe: "ferro iron", Co: "cobalto cobalt", Ni: "niquel nickel", Cu: "cobre copper",
  Zn: "zinco zinc", Ga: "galio gallium", Rb: "rubidio rubidium", Sr: "estroncio strontium", Y: "itrio yttrium",
  Zr: "zirconio zirconium", Pd: "paladio palladium", Ag: "prata silver", Cd: "cadmio cadmium",
  In: "indio indium", Sn: "estanho tin", Sb: "antimonio antimony", Cs: "cesio cesium", Ba: "bario barium",
  La: "lantanio lanthanum", Ce: "cerio cerium", Pr: "praseodimio praseodymium", Nd: "neodimio neodymium",
  Sm: "samario samarium", Eu: "europio europium", Gd: "gadolinio gadolinium", Tb: "terbio terbium",
  Dy: "disprosio dysprosium", Ho: "holmio holmium", Er: "erbio erbium", Tm: "tulio thulium",
  Yb: "iterbio ytterbium", Lu: "lutecio lutetium", Hf: "hafnio hafnium", Au: "ouro gold",
  Hg: "mercurio mercury", Tl: "talio thallium", Pb: "chumbo lead", Bi: "bismuto bismuth", Ra: "radio radium",
  Th: "torio thorium", U: "uranio uranium", Np: "netunio neptunium", Pu: "plutonio plutonium",
  Am: "americio americium", Cm: "curio curium", Bk: "berquelio berkelium", Cf: "californio californium",
};
const SYNONYMS = {
  "acetate": "acetato acido acetico ac oac ch3coo", "ammonia": "amonia amonio nh3 nh4",
  "aniline": "anilina", "alanine": "alanina ala", "arginine": "arginina arg", "asparagine": "asparagina asn",
  "aspartate": "aspartato acido aspartico asp", "aminophenol (para)": "aminofenol",
  "aso4(3-)": "arseniato arsenato arsenate", "h3aso3": "arsenito arsenite acido arsenioso",
  "benzoic acid": "acido benzoico benzoato", "bipyridine - 2,2": "bipiridina bipy bpy",
  "borate": "borato acido borico h3bo3", "bromide": "brometo br", "buam": "butilamina butylamine",
  "butyrate(-)": "butirato acido butirico", "carbonate": "carbonato co3 hco3 bicarbonato co2",
  "catechol(2-)": "catecol pirocatecol", "chloride": "cloreto cl", "chlorite": "clorito clo2",
  "chromate": "cromato cro4 dicromato", "citrate": "citrato acido citrico cit",
  "clo4(-)": "perclorato perchlorate", "cn(-)": "cianeto cyanide hcn", "cystein": "cisteina cys",
  "diethylammonia": "dietilamina diethylamine", "dimethylammia": "dimetilamina dimethylamine",
  "dtpa(5-)": "dtpa pentetato", "edta": "edta etilenodiaminotetraacetato y4", "egta(4-)": "egta",
  "ethanolamine": "etanolamina monoetanolamina", "ethylammonia": "etilamina ethylamine",
  "ethylenediamine": "etilenodiamina en", "fluoride": "fluoreto f hf", "formate": "formiato acido formico",
  "fumarate": "fumarato acido fumarico", "glutamate": "glutamato acido glutamico glu",
  "glutarate(2-)": "glutarato acido glutarico", "glycine": "glicina gly glicinato",
  "glycolate": "glicolato acido glicolico", "glyphosate": "glifosato",
  "glyphosate (minteq, glyphos(2-))": "glifosato", "guanidine": "guanidina", "h(+)": "proton hidrogenio acido",
  "h4sio4": "silicato acido silicico silica sio2", "hedta(3-)": "hedta", "hemimelitate": "hemimelitato",
  "hexylam": "hexilamina hexylamine", "hse(-)": "seleneto selenide h2se", "hseo3(-)": "selenito selenite",
  "hydroquinone": "hidroquinona", "hydroxilammina": "hidroxilamina hydroxylamine nh2oh",
  "hypochlorite": "hipoclorito clo ocl", "hystidine": "histidina his", "i(-)": "iodeto iodide",
  "ibutyrate(-)": "isobutirato", "imidoacetate": "iminodiacetato ida", "iphthalate(2-)": "isoftalato",
  "ipram": "isopropilamina", "isoleucine": "isoleucina ile", "ivalerate(-)": "isovalerato",
  "lactate": "lactato acido latico", "leucine": "leucina leu", "lysine": "lisina lys",
  "malate": "malato acido malico", "maleate": "maleato acido maleico", "malonate(2-)": "malonato acido malonico",
  "methionine": "metionina met", "methylammonia": "metilamina methylamine", "methylorange": "alaranjado de metila metilorange",
  "moo4(2-)": "molibdato molybdate", "n2 (aq)": "nitrogenio", "n3(-)": "azida azide",
  "nicotine": "nicotina", "nitrate": "nitrato no3", "nitrite": "nitrito no2", "nitrophenol-p": "nitrofenol",
  "nta(3-)": "nta nitrilotriacetato", "o2 (aq)": "oxigenio oxygen", "obr(-)": "hipobromito",
  "ocn(-)": "cianato cyanate", "oxalate": "oxalato acido oxalico c2o4 ox", "phaco(-)": "fenilacetato",
  "phenantroline - 1,10": "fenantrolina phen ortofenantrolina",
  "phenolate": "fenol fenolato phenol", "phenylalanine": "fenilalanina phe", "phosphate": "fosfato po4 hpo4 h2po4 acido fosforico",
  "phtalate": "ftalato biftalato phthalate", "piperazine": "piperazina", "piperidine": "piperidina",
  "piridine": "piridina pyridine py", "proline": "prolina pro", "propionate(-)": "propionato acido propionico",
  "pram": "propilamina", "pyrophosphate": "pirofosfato p2o7 difosfato", "s(0)": "enxofre sulfur",
  "s2o3(2-)": "tiossulfato thiosulfate", "sal(2-)": "salicilato acido salicilico", "scn(-)": "tiocianato thiocyanate",
  "seo4(2-)": "selenato selenate", "serine": "serina ser", "succinate(2-)": "succinato acido succinico",
  "sulphate": "sulfato sulfate so4", "sulphide": "sulfeto sulfide h2s hs", "sulphite": "sulfito sulfite so3",
  "tartarate": "tartarato acido tartarico", "threonine": "treonina thr", "triethanolamine": "trietanolamina tea",
  "triethylammonia": "trietilamina", "trimeam": "trimetilamina", "tris": "tris trometamol tham",
  "tryptophan": "triptofano trp", "tyrosine": "tirosina tyr", "valine": "valina val", "valerate(-)": "valerato",
  "wo4(2-)": "tungstato tungstate", "water": "agua h2o", "uo2(2+)": "uranila uranyl", "vo(2+)": "vanadila vanadyl",
  "2picol": "2-picolina 2-metilpiridina", "3picol": "3-picolina", "4picol": "4-picolina",
  "mes(-)": "mes tampao", "mops(-)": "mops tampao", "hepes": "hepes tampao", "pfos(-)": "pfos perfluoro",
  "sb(oh)2(+)": "antimonio", "sb(oh)5 (aq)": "antimonio", "ti(oh)3(+)": "titanio",
};
const ROMAN = { i: 1, ii: 2, iii: 3, iv: 4, v: 5, vi: 6 };

function searchSynonyms(name) {
  const n = normKey(name).trim();
  const extra = [SYNONYMS[n] || ""];
  const t = String(name).trim();
  // íon simples: "Cu (2+)", "Cd(II)", "K+", "H(+)"  → nome do elemento + "cu2", "cu 2"
  const m = /^([A-Z][a-z]?)\s*(?:\(\s*([IV]+|\d*)\s*[+-]?\s*\)|(\d*)\+)$/.exec(t);
  if (m && ELEMENTS[m[1]]) {
    const raw = (m[2] ?? m[3] ?? "").toLowerCase();
    const z = ROMAN[raw] ?? (raw === "" ? 1 : +raw);
    extra.push(ELEMENTS[m[1]], `${m[1]}${z} ${m[1]} ${z}`.toLowerCase());
  } else {
    // oxo/hidroxo-cátions e dímeros: "UO2(2+)", "Sb(OH)2(+)", "Hg2(2+)" → só o nome do elemento
    const o = /^([A-Z][a-z]?)(?:O\d?|\(OH\)|2).*\(/.exec(t);
    if (o && ELEMENTS[o[1]]) extra.push(ELEMENTS[o[1]]);
  }
  return extra.join(" ");
}


async function loadComponents() {
  const params = selectedCategories().map((c) => `categories=${encodeURIComponent(c)}`).join("&");
  const items = (await api(`/api/components${params ? "?" + params : ""}`)).items;
  items.forEach((c) => { names[c.code] = c.name; });
  const out = [];
  const add = (value, text) => out.push({ value, text, key: normKey(text + " " + value + " " + searchSynonyms(text)) });
  // H⁺ e OH⁻ sempre no início; demais componentes em ordem alfabética (vinda da API)
  const proton = items.find((c) => c.code === PROTON);
  if (proton) add(PROTON, proton.name);
  add(OH, "Hidroxila (OH⁻)");
  items.filter((c) => !c.is_solvent && c.code !== PROTON).forEach((c) => add(c.code, c.name));
  compItems = out;
  if (document.activeElement === $("comp-search")) renderCombo();
}

function filterComponents(query) {
  // ordem: (1) nome/código começa pelo termo; (2) cada palavra no início de uma palavra
  // do nome/sinônimos; (3) cada palavra em qualquer posição (ou termo sem espaços/pontuação)
  const q = normKey(query).trim();
  if (!q) return compItems.slice();
  const words = q.split(/\s+/);
  const esc = (w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const wordRx = words.map((w) => new RegExp("(^|[^a-z0-9])" + esc(w)));
  const sq = squash(q);
  const tiers = [[], [], []];
  compItems.forEach((it) => {
    const name = normKey(it.text), code = normKey(it.value);
    if (name.startsWith(q) || code.startsWith(q)) tiers[0].push(it);
    else if (wordRx.every((rx) => rx.test(it.key))) tiers[1].push(it);
    else if (words.every((w) => it.key.includes(w)) || (sq.length > 1 && squash(it.key).includes(sq))) tiers[2].push(it);
  });
  return tiers.flat();
}

function markMatch(text, query) {
  // destaca a primeira ocorrência do termo (comparação sem acentos, mesmo comprimento)
  const frag = document.createDocumentFragment();
  const q = normKey(query).trim();
  const plain = String(text).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  const i = q && plain.length === String(text).length ? plain.indexOf(q) : -1;
  if (i < 0) { frag.append(text); return frag; }
  const b = document.createElement("mark");
  b.textContent = text.slice(i, i + q.length);
  frag.append(text.slice(0, i), b, text.slice(i + q.length));
  return frag;
}

function addedCodes() {
  return new Set([...document.querySelectorAll("#comp-list .row")].map((r) => r.dataset.code));
}

function renderCombo() {
  const query = $("comp-search").value;
  const ul = $("comp-options");
  combo.list = filterComponents(query);
  ul.textContent = "";
  const used = addedCodes();
  const MAX = 300;
  combo.list.slice(0, MAX).forEach((it, i) => {
    const li = document.createElement("li");
    li.role = "option";
    li.dataset.i = i;
    if (used.has(it.value)) li.classList.add("used");
    const name = document.createElement("span");
    name.append(markMatch(it.text, query));
    const code = document.createElement("span");
    code.className = "code";
    code.textContent = used.has(it.value) ? "✓ na lista" : it.value;
    li.append(name, code);
    li.addEventListener("mousedown", (e) => { e.preventDefault(); pickCombo(i); });
    ul.append(li);
  });
  if (!combo.list.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = "nenhum componente encontrado" +
      (selectedCategories().length ? " nas categorias marcadas" : "");
    ul.append(li);
  } else if (combo.list.length > MAX) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = `… mais ${combo.list.length - MAX}; refine a busca`;
    ul.append(li);
  }
  combo.active = combo.list.length && query.trim() ? 0 : -1;
  highlightCombo();
  // só abre com o foco na busca: após adicionar, o foco vai para o campo do total (addRow)
  // e a lista não pode reabrir sem que um blur volte a fechá-la
  openCombo(document.activeElement === $("comp-search"));
}

function highlightCombo() {
  const lis = $("comp-options").querySelectorAll("li[data-i]");
  lis.forEach((li) => li.classList.toggle("active", +li.dataset.i === combo.active));
  const cur = lis[combo.active];
  if (cur) cur.scrollIntoView({ block: "nearest" });
}

function openCombo(open) {
  $("comp-options").hidden = !open;
  $("comp-search").setAttribute("aria-expanded", open ? "true" : "false");
}

function pickCombo(i) {
  const it = combo.list[i];
  if (!it) return;
  $("comp").value = it.value;
  $("comp").dispatchEvent(new Event("change"));
  addSelected();
  $("comp-search").value = "";
  renderCombo();
}

function setupCombo() {
  const inp = $("comp-search");
  inp.addEventListener("input", renderCombo);
  inp.addEventListener("focus", renderCombo);
  inp.addEventListener("blur", () => openCombo(false));
  // clique fora da caixa de busca fecha a lista (garantia além do blur)
  document.addEventListener("mousedown", (e) => {
    if (!$("comp-combo").contains(e.target)) openCombo(false);
  });
  inp.addEventListener("keydown", (e) => {
    const n = Math.min(combo.list.length, 300);
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if ($("comp-options").hidden) return renderCombo();
      combo.active = n ? (combo.active + 1) % n : -1; highlightCombo();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      combo.active = n ? (combo.active - 1 + n) % n : -1; highlightCombo();
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (combo.active >= 0) pickCombo(combo.active);
      else if (n === 1) pickCombo(0);
    } else if (e.key === "Escape") {
      if (inp.value) { inp.value = ""; renderCombo(); } else { openCombo(false); }
    }
  });
}

function addSelected() {
  const sel = $("comp");
  let code = sel.value;
  if (!code) {
    // botão Adicionar com texto digitado: usa o primeiro resultado da busca
    const hits = filterComponents($("comp-search").value);
    if ($("comp-search").value.trim() && hits.length) code = hits[0].value;
  }
  if (!code) return status("Digite parte do nome ou do código e escolha um componente.", true);
  sel.value = "";
  if (document.querySelector(`#comp-list .row[data-code="${code}"]`)) {
    return status("Este componente já está na lista de totais.", true);
  }
  addRow(code, "", true);
  $("comp-search").value = "";
  refreshStructSelect(code);
}

function addRow(code, value, focus, unit) {
  const row = document.createElement("div");
  row.className = "row";
  row.dataset.code = code;
  const label = document.createElement("span");
  label.textContent = code === OH ? "Hidroxila (OH⁻)" : names[code] || code;
  const num = document.createElement("input");
  num.type = "number";
  num.step = "any";
  if (value !== "" && value !== null && value !== undefined) num.value = value;
  num.addEventListener("input", refreshRefSelect);
  // unidade: o número digitado é lido nessa unidade (trocar a unidade não converte o número)
  const sel = document.createElement("select");
  sel.className = "unit";
  sel.title = "unidade da concentração total deste componente";
  Object.keys(UNITS).forEach((u) => sel.add(new Option(u, u)));
  sel.value = unit in UNITS ? unit : defaultUnit();
  num.placeholder = sel.value;
  sel.addEventListener("change", () => {
    num.placeholder = sel.value;
    try { localStorage.setItem(UNIT_KEY, sel.value); } catch (e) { /* sem storage */ }
  });
  const rm = document.createElement("button");
  rm.type = "button";
  rm.className = "rm";
  rm.textContent = "✕";
  rm.title = "remover";
  rm.addEventListener("click", () => { row.remove(); refreshRefSelect(); onComponentsChanged(); });
  row.append(label, num, sel, rm);
  $("comp-list").append(row);
  if (focus) num.focus();
  refreshRefSelect();
  onComponentsChanged();
}

function onComponentsChanged() {
  buildSolidsBox();
  updateEqLink();
  refreshStructSelect();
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
  syncLogLabels();
  const traces = series
    .filter((s) => s.y.some((v) => v > 1e-8))
    .map((s) => ({ x: d.ph, y: log ? s.y.map((v) => (v > 0 ? Math.log10(v) : null)) : s.y, mode: "lines", name: s.name }));
  const yaxis = { title: log ? "log α (fração do total)" : "fração do total α", type: "linear" };
  if (log) yaxis.range = [-8, 0.2]; else yaxis.range = [0, 1.02];
  const xaxis = { title: "pH" };
  const x0 = parseFloat($("curve-xmin").value), x1 = parseFloat($("curve-xmax").value);
  if (Number.isFinite(x0) && Number.isFinite(x1)) {
    if (x1 > x0) xaxis.range = [x0, x1];
    else return status("Intervalo de pH inválido: pH máx deve ser maior que pH mín.", true);
  }
  const y0 = parseFloat($("curve-ymin").value), y1 = parseFloat($("curve-ymax").value);
  if (Number.isFinite(y0) && Number.isFinite(y1)) {
    if (y1 > y0) yaxis.range = [y0, y1];
    else return status("Intervalo de y inválido: y máx deve ser maior que y mín.", true);
  }
  Plotly.newPlot("plot-dist", traces, {
    title: `Fração de ${chemHTML(names[d.ref] || d.ref)} por espécie`,
    xaxis,
    yaxis,
    legend: { orientation: "h", y: -0.25 },   // legenda embaixo: a área do gráfico não é espremida
    margin: { t: 40, b: 100 },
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
  if (tempNote(data)) msg += ` ${tempNote(data)}.`;
  (data.warnings || []).forEach((w) => { msg += " " + w; });
  status(msg, !!(data.warnings || []).length);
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
let lastExport = null;   // última condição calculada (exportação CSV)
let lastAnalytic = {};   // concentrações analíticas da última condição (exportação CSV)
const EXPORT_KEY = "cheqmath.export";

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
  const trace = {
    x: items.map((i) => i.label), type: "bar",
    text: items.map((i) => `${(100 * i.v / tot).toFixed(1).replace(".", ",")} %`), textposition: "outside",
  };
  const yaxis = { title: log ? `log(ν·c) (mol/L de ${names[j] || j})` : `ν·c (mol/L de ${names[j] || j})`, type: "linear" };
  if (log) {
    const b = logBars(items.map((i) => i.v), NaN);
    Object.assign(trace, { y: b.y, base: b.base, customdata: b.lv,
      hovertemplate: "%{x}<br>log(ν·c) = %{customdata:.3f}<br>%{text}<extra></extra>" });
  } else {
    Object.assign(trace, { y: items.map((i) => i.v), hovertemplate: "%{x}<br>%{y:.4g} mol/L<br>%{text}<extra></extra>" });
    yaxis.exponentformat = "e";
  }
  Plotly.newPlot("plot-comp", [trace], {
    title: `Espécies de ${chemHTML(names[j] || j)} em solução (total dissolvido ${fmt(tot)} mol/L)`,
    xaxis: { tickangle: -45, automargin: true },
    yaxis,
    margin: { t: 40, b: 120 },
  }, { responsive: true });
}

// Escala log: os gráficos mostram log10 do valor (eixo linear), não potências de 10.
const LOG_FLOOR = -30;
const log10s = (v) => (v > 0 ? Math.max(Math.log10(v), LOG_FLOOR) : null);

function syncLogLabels() {
  document.querySelectorAll(".ylab").forEach((e) => { e.textContent = $("bar-log").checked ? "log c" : "y"; });
  document.querySelectorAll(".ylab-c").forEach((e) => { e.textContent = $("curve-log").checked ? "log α" : "α"; });
}

// barras em log: base abaixo do menor log, para as barras crescerem para cima
function logBars(vals, lo) {
  const lv = vals.map(log10s);
  const finite = lv.filter((v) => v !== null);
  const base = Number.isFinite(lo) ? lo : Math.floor(Math.min(...finite)) - 1;
  return { y: lv.map((v) => (v === null ? 0 : v - base)), base, lv };
}

function plotBars() {
  if (!barData) return;
  syncLogLabels();
  const log = $("bar-log").checked;
  const lo = parseFloat($("bar-min").value);
  const hi = parseFloat($("bar-max").value);
  const trace = { x: barData.labels, type: "bar", name: "concentração" };
  const yaxis = { title: log ? "log c (c em mol/L)" : "concentração (mol/L)", type: "linear" };
  if (log) {
    const b = logBars(barData.values, lo);
    Object.assign(trace, { y: b.y, base: b.base, customdata: b.lv,
      hovertemplate: "%{x}<br>log c = %{customdata:.3f}<extra></extra>" });
    if (Number.isFinite(hi)) yaxis.range = [b.base, hi];
  } else {
    trace.y = barData.values;
    yaxis.exponentformat = "e";
    if (Number.isFinite(lo) && Number.isFinite(hi)) {
      if (hi <= lo) status("Intervalo inválido: y máx deve ser maior que y mín.", true);
      else yaxis.range = [lo, hi];
    }
  }
  Plotly.newPlot("plot-bar", [trace], {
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
  lastAnalytic = {};
  const inSolids = {};
  Object.entries(r.solids || {}).forEach(([code, m]) => {
    (nuOf[code] || []).forEach(([j, nu]) => { inSolids[j] = (inSolids[j] || 0) + nu * m; });
  });
  // Somas com sinais (ex.: H⁺: [H⁺] − [OH⁻] + [HSCN] + …) se cancelam e deixam resíduo de arredondamento
  // (~10⁻¹⁵ dos termos). Valor menor que 10⁻¹⁰ × Σ|termos| é mostrado como 0.
  const REL = 1e-10;
  const snap = (v, scale) => (Math.abs(v) <= REL * scale ? 0 : v);
  const solScale = {};
  const inSolution = (j) => {
    let s = r.free[j] ?? 0;
    let a = Math.abs(s);
    Object.entries(r.species).forEach(([code, c]) => {
      const nu = Object.fromEntries(nuOf[code] || []);
      s += (nu[j] || 0) * c;
      a += Math.abs((nu[j] || 0) * c);
    });
    solScale[j] = a;
    return snap(s, a);
  };
  const rows = comps.map((j) => {
    const sol = inSolution(j);
    const sld = inSolids[j] || 0;
    const scale = solScale[j] + Math.abs(sld);
    let total = tots[j] ?? r.implied_totals?.[j] ?? sol + sld;
    if (!(j in tots)) total = snap(total, scale);   // T_H+ não informado = 0 (ruído numérico)
    lastAnalytic[j] = { total, sol, sld: snap(sld, scale) };
    return [chem(names[j] || j), fmt(total), fmt(sol), fmt(snap(sld, scale))];
  });
  const box = $("analytic");
  box.textContent = "";
  box.append(table(["componente", "total", "em solução", "nos sólidos"], rows));
  renderSaturation(r);
}

// Sólidos do sistema: SI = log(IAP/K). S0: IAP = a(espécie pouco solúvel)/S0; Ks: IAP = Π a_j^ν
// (dissolução) comparado a Ks. Valores no equilíbrio e na solução hipotética sem precipitação.
function renderSaturation(r) {
  const sbox = $("solids");
  sbox.textContent = "";
  const sat = (r.saturation || []).slice();
  if (!sat.length) {
    const p = document.createElement("p");
    p.className = "hint";
    p.textContent = "Nenhum sólido no cálculo com os componentes e equilíbrios atuais (sólidos desmarcados não entram).";
    sbox.append(p);
    return;
  }
  const L = (x) => (x === null || x === undefined ? "—" : dec(x, 3));
  const state = (x) => {
    if (x.SI === null || x.SI === undefined) return "—";
    if (x.m > 1e-15) return "precipitado";
    if (x.SI > 0.005) return "supersat.";
    return x.SI > -0.005 ? "saturado" : "subsat.";
  };
  const key = (x) => (x.m > 1e-15 ? 1e6 : 0) + (x.SI ?? -1e6);
  sat.sort((a, b) => key(b) - key(a));
  const solidName = (x) => (/\(s\)\s*$/i.test(x.name) || x.kind === "Ks" ? x.name : `${x.name}(s)`);
  const nameCell = (x) => ({ html: `${chemHTML(solidName(x))} <span class="tag">${x.kind === "S0" ? "S₀" : "Ks"}</span>` +
    (x.target ? `<br><span class="hint">alvo: ${chemHTML(x.target)}</span>` : "") });
  const t = table(["sólido", "log K", "log IAP", "SI", "SI sem precip.", "m (mol/L)", "estado"], sat.map((x) => [
    nameCell(x), L(x.log_K), L(x.log_value), L(x.SI), L(x.SI_noprec), fmt(x.m), state(x),
  ]));
  t.classList.add("sat-table");
  [...t.tBodies[0].rows].forEach((tr, i) => {
    const si = sat[i].SI;
    if (si !== null && si !== undefined) tr.cells[3].className = si > 0.005 ? "si-pos" : (si > -0.005 ? "si-zero" : "");
  });
  const h = document.createElement("h3");
  h.textContent = "Sólidos possíveis";
  sbox.append(h, t);
  const p = document.createElement("p");
  p.className = "hint";
  p.innerHTML = "SI = log(IAP/K). S<sub>0</sub>: log K = log S<sub>0</sub> e IAP = a(espécie pouco solúvel, “alvo”). " +
    "K<sub>s</sub>: log K = log K<sub>s</sub> (dissolução) e IAP = Π a<sub>j</sub><sup>ν</sup> (água: a = 1). " +
    "SI &lt; 0: subsaturado; SI = 0: saturado (sólido presente); SI &gt; 0: supersaturado. " +
    "“SI sem precipitação”: a mesma solução calculada sem nenhum sólido.";
  sbox.append(p);
}

// Abre a página de matrizes de entrada com a condição atual (mesmo corpo do cálculo do ponto).
function openMatrices() {
  let body;
  try { body = { totals: calcTotals(), kinds: kinds(), ...calcOpts(), ...fixedOpts() }; } catch (e) { return status(e.message, true); }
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
  const body = { totals: calcTotals(), kinds: kinds(), ...calcOpts(), ...fixedOpts() };
  status("calculando…");
  const r = await api("/api/speciate", body);
  Object.assign(names, r.names);
  lastExport = { body, r, units: rowUnitsByCode() };
  $("btn-export").disabled = false;
  const out = $("point-result");
  out.textContent = "";
  const lbl = MODEL_LABEL[r.activity_model];
  if (body.fixed_ph !== undefined) {
    const tH = r.implied_totals?.[PROTON];
    $("summary").textContent = `pH = ${dec(body.fixed_ph, 2)} (fixo)   ·   ` +
      (Number.isFinite(tH) ? `T(H⁺) necessário = ${fmt(tH)} mol/L   ·   ` : "") +
      `I = ${fmt(r.ionic_strength)} mol/L` + (tempNote(r) ? `   ·   ${tempNote(r)}` : "");
    $("summary").title = "T_H⁺: prótons a adicionar (positivo, ácido) ou retirar (negativo, base) para manter o pH, " +
      "contados em relação às formas dos componentes (balanço de prótons).";
  } else {
    $("summary").textContent = `pH = ${fmt(r.ph)}   ·   I = ${fmt(r.ionic_strength)} mol/L` +
      (tempNote(r) ? `   ·   ${tempNote(r)}` : "");
    $("summary").title = "";
  }
  renderChargeBalance(r);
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
  // clique numa linha: estrutura do componente livre ou da espécie (se houver SMILES)
  const shown = entries.filter((e) => !e.solid);
  [...tbl.tBodies[0].rows].forEach((tr) => {
    const e = shown[tr.sectionRowIndex - (r.converged ? 0 : 1)];
    if (!e) return;
    const key = e.free ? `C:${e.code}` : `S:${e.code}`;
    if (structSmiles(key)[0]) {
      tr.classList.add("has-struct");
      tr.title = "clique para ver a estrutura";
      tr.addEventListener("click", () => { refreshStructSelect(key); $("struct-view").scrollIntoView({ block: "nearest", behavior: "smooth" }); });
    }
  });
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
    ...fixedOpts(),
    totals: calcTotals(),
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
  h2.textContent = "Incerteza (Monte Carlo)" + (tempNote(r) ? ` — ${tempNote(r)}` : "");
  out.append(h2);
  (r.warnings || []).forEach((w) => {
    const p = document.createElement("p");
    p.className = "warn-msg";
    p.textContent = w;
    out.append(p);
  });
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
      "rode 'docker compose -p cheqmath-v3 logs api --tail 40' para ver o motivo; " +
      "se for erro na planilha, corrija-a e reconstrua a imagem (atualizar_docker.bat, opção [1])");
  }
  const tag = $("version");
  tag.textContent = back === FRONT_VERSION ? `v${FRONT_VERSION}` : `frontend v${FRONT_VERSION} ≠ backend v${back}`;
  if (back !== FRONT_VERSION) tag.style.color = "#fca5a5";
}

// ---- janela "Equilíbrios considerados" ------------------------------------------------
const KIND_TXT = { ABB: "ácido-base", complex: "complexo", S0: "sólido (S0)", Ks: "sólido (Ks)" };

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
    if (!info || !ks.has(info.kind) || SOLID_KINDS.includes(info.kind)) return;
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

// ---- caixa "Sólidos considerados" ---------------------------------------------------------
// Sólidos cujos componentes (sem a água) estão todos no sistema. Para cada estequiometria (sem
// água) com S0 e Ks, só a forma escolhida em "precipitação por" entra; a outra aparece apagada.
function solidKey(code) {
  return (nuOf[code] || []).filter(([j]) => j !== WATER).map(([j, n]) => `${j}:${n}`).sort().join("|");
}

function possibleSolids() {
  const comps = currentComponents();
  const out = [];
  Object.entries(speciesInfo).forEach(([code, info]) => {
    if (!SOLID_KINDS.includes(info.kind)) return;
    const cs = (nuOf[code] || []).map(([c]) => c).filter((c) => c !== WATER);
    if (!cs.length || !cs.every((c) => comps.has(c))) return;
    if (info.kind === "S0" && (excluded.has(info.cap_of) || !(info.cap_of in speciesInfo))) {
      out.push({ code, info, inactive: "espécie alvo excluída" });
      return;
    }
    out.push({ code, info, inactive: null });
  });
  const mode = solidMode();
  const other = mode === "S0" ? "Ks" : "S0";
  const withMode = new Set(out.filter((x) => x.info.kind === mode).map((x) => solidKey(x.code)));
  out.forEach((x) => {
    if (!x.inactive && x.info.kind === other && withMode.has(solidKey(x.code))) {
      x.inactive = `substituído pelo ${mode === "S0" ? "S₀" : "Ks"}`;
    }
  });
  out.sort((a, b) => a.info.name.localeCompare(b.info.name));
  return out;
}

function buildSolidsBox() {
  const list = $("solids-list");
  if (!list) return;
  list.textContent = "";
  const sols = possibleSolids();
  const active = sols.filter((x) => !x.inactive);
  const on = active.filter((x) => !excluded.has(x.code)).length;
  $("solids-count").textContent = sols.length ? `(${on} de ${active.length})` : "";
  if (!sols.length) {
    const p = document.createElement("p");
    p.className = "hint";
    p.textContent = currentComponents().size > 1 ? "Nenhum sólido na base para estes componentes."
      : "Adicione componentes para ver os sólidos possíveis.";
    list.append(p);
    return;
  }
  sols.forEach(({ code, info, inactive }) => {
    const lab = document.createElement("label");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = !excluded.has(code) && !inactive;
    cb.disabled = !!inactive;
    const nm = document.createElement("span");
    nm.innerHTML = ` ${chemHTML(info.name)}`;
    const tag = document.createElement("span");
    tag.className = "tag";
    tag.textContent = info.kind === "S0" ? "S₀" : "Ks";
    const small = document.createElement("span");
    small.className = "hint";
    const lk = info.kind === "S0" ? `log S₀ = ${dec(info.log_beta, 2)}` : `log Ks = ${dec(-info.log_beta, 2)}`;
    small.textContent = ` ${lk}${info.ref ? ` (${info.ref})` : ""}${inactive ? ` — ${inactive}` : ""}`;
    lab.append(cb, nm, tag, small);
    if (inactive) lab.classList.add("off");
    cb.addEventListener("change", () => {
      if (cb.checked) excluded.delete(code); else excluded.add(code);
      buildSolidsBox();
      syncS0Box();
    });
    list.append(lab);
  });
}

function setupSolidsBox() {
  document.querySelectorAll("input[name=solid-mode]").forEach((r) => r.addEventListener("change", buildSolidsBox));
  $("solids-all").addEventListener("click", () => {
    possibleSolids().forEach((x) => excluded.delete(x.code));
    buildSolidsBox(); syncS0Box();
  });
  $("solids-none").addEventListener("click", () => {
    possibleSolids().forEach((x) => excluded.add(x.code));
    buildSolidsBox(); syncS0Box();
  });
}

// ---- estrutura 2D (RDKit no servidor, SVG) ------------------------------------------------------
// Mostra o componente escolhido em "Estrutura 2D" (lista: componentes da condição e o da lista
// suspensa). Zoom pela roda do mouse e pelos botões (sobre o viewBox), arrastar move o desenho.
const struct = { base: null, vb: null, drawer: null, code: null };

// opções: "C:código" (componente) e "S:código" (espécie com SMILES do sistema atual)
function structChoices() {
  const comps = [];
  const add = (code) => { if (code && code !== OH && code !== WATER && !comps.includes(code)) comps.push(code); };
  add($("comp").value);
  document.querySelectorAll("#comp-list .row").forEach((r) => add(r.dataset.code));
  const sp = candidateGroups().flatMap(([, codes]) => codes).filter((c) => speciesInfo[c]?.smiles);
  sp.sort((a, b) => speciesInfo[a].name.localeCompare(speciesInfo[b].name));
  return { comps, sp };
}

function structSmiles(key) {
  if (!key) return [null, null];
  const [t, code] = [key.slice(0, 1), key.slice(2)];
  if (t === "C") return [smilesOf[code], names[code] || code];
  const i = speciesInfo[code];
  return [i?.smiles, i?.name || code];
}

function refreshStructSelect(prefer) {
  const sel = $("struct-sel");
  let cur = prefer || sel.value;
  if (cur && !cur.includes(":")) cur = `C:${cur}`;
  sel.textContent = "";
  const { comps, sp } = structChoices();
  if (!comps.length) {
    const o = document.createElement("option");
    o.value = ""; o.textContent = "— nenhum componente —";
    sel.append(o);
  }
  const group = (label, items) => {
    if (!items.length) return;
    const g = document.createElement("optgroup");
    g.label = label;
    items.forEach(([v, t]) => { const o = document.createElement("option"); o.value = v; o.textContent = t; g.append(o); });
    sel.append(g);
  };
  group("componentes", comps.map((c) => [`C:${c}`, (names[c] || c) + (smilesOf[c] ? "" : " (sem SMILES)")]));
  group("espécies (com SMILES)", sp.map((c) => [`S:${c}`, speciesInfo[c].name]));
  if ([...sel.options].some((o) => o.value === cur)) sel.value = cur;
  drawStructure(sel.value);
}

function setViewBox(vb) {
  struct.vb = vb;
  $("struct-svg").setAttribute("viewBox", vb.join(" "));
}

function drawStructure(key) {
  const [smi, label] = structSmiles(key);
  const code = key;
  const svg = $("struct-svg");
  const msg = $("struct-msg");
  svg.textContent = "";
  svg.removeAttribute("viewBox");
  svg.removeAttribute("style");
  struct.base = null;
  struct.code = code || null;
  $("struct-smiles").textContent = "";
  if (!code) { msg.textContent = "Escolha um componente."; msg.hidden = false; return; }
  if (!smi) { msg.textContent = `${label}: sem SMILES na planilha (coluna SMILES).`; msg.hidden = false; return; }
  $("struct-smiles").textContent = `SMILES: ${smi}`;
  msg.textContent = "desenhando…"; msg.hidden = false;
  const token = (struct.token = (struct.token || 0) + 1);
  fetch(`/api/depict?smiles=${encodeURIComponent(smi)}&w=400&h=300`)
    .then(async (r) => {
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || `HTTP ${r.status}`);
      return r.text();
    })
    .then((txt) => {
      if (token !== struct.token) return;                  // outra estrutura já foi pedida
      const doc = new DOMParser().parseFromString(txt, "image/svg+xml");
      const src = doc.documentElement;
      const vb = (src.getAttribute("viewBox") || "0 0 400 300").split(/[ ,]+/).map(Number);
      svg.textContent = "";
      [...src.childNodes].forEach((n) => svg.appendChild(document.importNode(n, true)));
      svg.style.width = "100%"; svg.style.height = "100%";
      struct.base = vb;
      setViewBox(vb.slice());
      msg.hidden = true;
    })
    .catch((e) => {
      if (token !== struct.token) return;
      msg.textContent = `não foi possível desenhar ${smi}: ${e.message}`; msg.hidden = false;
    });
}

function zoomStructure(f, cx, cy) {
  if (!struct.vb) return;
  const [x, y, w, h] = struct.vb;
  const px = cx ?? x + w / 2, py = cy ?? y + h / 2;
  const nw = Math.min(Math.max(w / f, struct.base[2] / 20), struct.base[2] * 6);
  const k = nw / w;
  setViewBox([px - (px - x) * k, py - (py - y) * k, w * k, h * k]);
}

function svgPoint(ev) {
  const svg = $("struct-svg");
  const r = svg.getBoundingClientRect();
  const [x, y, w, h] = struct.vb;
  const s = Math.max(w / r.width, h / r.height);              // preserveAspectRatio meet
  const ox = x - (r.width * s - w) / 2, oy = y - (r.height * s - h) / 2;
  return [ox + (ev.clientX - r.left) * s, oy + (ev.clientY - r.top) * s, s];
}

function setupStructure() {
  $("struct-sel").addEventListener("change", (e) => drawStructure(e.target.value));
  $("comp").addEventListener("change", () => { if ($("comp").value) refreshStructSelect($("comp").value); });
  $("struct-in").addEventListener("click", () => zoomStructure(1.25));
  $("struct-out").addEventListener("click", () => zoomStructure(0.8));
  $("struct-fit").addEventListener("click", () => { if (struct.base) setViewBox(struct.base.slice()); });
  $("struct-svgdl").addEventListener("click", () => {
    const svg = $("struct-svg");
    if (!struct.base) return;
    const clone = svg.cloneNode(true);
    clone.setAttribute("viewBox", struct.base.join(" "));
    clone.setAttribute("width", Math.round(struct.base[2] * 3));
    clone.setAttribute("height", Math.round(struct.base[3] * 3));
    clone.removeAttribute("style");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([new XMLSerializer().serializeToString(clone)], { type: "image/svg+xml" }));
    a.download = `${String(structSmiles(struct.code)[1] || "estrutura").replace(/[^A-Za-z0-9._ -]+/g, "_")}.svg`;
    a.click();
  });
  const view = $("struct-view");
  view.addEventListener("wheel", (ev) => {
    if (!struct.vb) return;
    ev.preventDefault();
    const [px, py] = svgPoint(ev);
    zoomStructure(ev.deltaY < 0 ? 1.15 : 1 / 1.15, px, py);
  }, { passive: false });
  view.addEventListener("dblclick", () => { if (struct.base) setViewBox(struct.base.slice()); });
  let drag = null;
  view.addEventListener("pointerdown", (ev) => {
    if (!struct.vb) return;
    drag = { x: ev.clientX, y: ev.clientY, vb: struct.vb.slice(), s: svgPoint(ev)[2] };
    view.setPointerCapture(ev.pointerId);
    view.classList.add("drag");
  });
  view.addEventListener("pointermove", (ev) => {
    if (!drag) return;
    const [x, y, w, h] = drag.vb;
    setViewBox([x - (ev.clientX - drag.x) * drag.s, y - (ev.clientY - drag.y) * drag.s, w, h]);
  });
  const end = () => { drag = null; view.classList.remove("drag"); };
  view.addEventListener("pointerup", end);
  view.addEventListener("pointercancel", end);
  // clicar num componente da lista de totais mostra a estrutura
  $("comp-list").addEventListener("click", (ev) => {
    const row = ev.target.closest(".row");
    if (row && !ev.target.closest("button") && row.dataset.code !== OH) refreshStructSelect(row.dataset.code);
  });
}

// ---- salvar / importar condições -------------------------------------------------------------
const COND_FORMAT = "cheqmath-condicoes";

function collectConditions() {
  const comps = [];
  document.querySelectorAll("#comp-list .row").forEach((row) => {
    const v = row.querySelector("input[type=number]").value;
    // total sempre em mol/L (compatível com arquivos antigos); value + unit = o que foi digitado
    comps.push({ code: row.dataset.code, name: row.dataset.code === OH ? "Hidroxila (OH⁻)" : (names[row.dataset.code] || row.dataset.code),
      total: rowTotal(row), value: v === "" ? null : parseFloat(v), unit: rowUnit(row) });
  });
  const val = (id) => $(id).value;
  const chk = (id) => $(id).checked;
  return {
    format: COND_FORMAT, format_version: 1, app_version: FRONT_VERSION,
    saved_at: new Date().toISOString(),
    categories: selectedCategories(),
    components: comps,
    activity: { model: activityModel(), ion_size: val("dh-a"), ionic_strength: val("dh-I"), db_ion_sizes: chk("dh-db") },
    kinds: [...document.querySelectorAll("input[name=kind]")].filter((x) => x.checked).map((x) => x.value),
    solid_mode: solidMode(),
    temperature: val("temp"),
    fixed_ph: { on: chk("ph-fix"), value: val("ph-fix-val") },
    // só as exclusões que valem para os componentes atuais (espécies dissolvidas e sólidos possíveis)
    excluded: (() => {
      const rel = new Set([...candidateGroups().flatMap(([, codes]) => codes), ...possibleSolids().map((x) => x.code)]);
      return [...excluded].filter((c) => rel.has(c)).map((c) => ({ code: c, name: speciesInfo[c]?.name || c }));
    })(),
    curve: { ph_min: val("ph-min"), ph_max: val("ph-max"), ph_points: val("ph-points"), ref: val("ref"),
      log: chk("curve-log"), xmin: val("curve-xmin"), xmax: val("curve-xmax"), ymin: val("curve-ymin"), ymax: val("curve-ymax") },
    bar: { log: chk("bar-log"), min: val("bar-min"), max: val("bar-max") },
    comp_dist: { comp: val("comp-dist"), log: chk("comp-log") },
    mc_sd: val("mc-sd"),
  };
}

function saveConditions() {
  const data = collectConditions();
  if (!data.components.length) return status("Nada a salvar: adicione componentes.", true);
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const fname = `cheqmath_condicoes_${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}_${pad(d.getHours())}${pad(d.getMinutes())}.json`;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: "application/json" }));
  a.download = fname;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  status(`condições salvas em ${fname} (pasta de downloads).`);
}

async function applyConditions(data) {
  if (!data || data.format !== COND_FORMAT) throw new Error("arquivo não é de condições do ChEqMath (formato desconhecido)");
  const warn = [];
  // categorias
  const cats = new Set(data.categories || []);
  document.querySelectorAll("#cat-box input[type=checkbox]").forEach((b) => {
    b.checked = cats.size ? cats.has(b.value) : b.value === ALL;
  });
  if (![...document.querySelectorAll("#cat-box input[type=checkbox]")].some((b) => b.checked)) {
    document.querySelector(`#cat-box input[value="${ALL}"]`).checked = true;
  }
  updateCategorySummary();
  await loadComponents();
  // componentes e totais
  $("comp-list").textContent = "";
  (data.components || []).forEach((c) => {
    if (c.code !== OH && !(c.code in names)) { warn.push(`componente ${c.name} (${c.code}) não existe na base atual`); return; }
    if (c.unit in UNITS && c.value !== undefined) addRow(c.code, c.value ?? "", false, c.unit);
    else addRow(c.code, c.total ?? "", false, "mol/L");
  });
  // atividade
  const a = data.activity || {};
  if (a.model) $("act-model").value = a.model;
  $("act-model").dispatchEvent(new Event("change"));
  if (a.ion_size !== undefined) $("dh-a").value = a.ion_size;
  if (a.ionic_strength !== undefined) $("dh-I").value = a.ionic_strength;
  if (a.db_ion_sizes !== undefined) $("dh-db").checked = !!a.db_ion_sizes;
  // tipos e modo dos sólidos
  if (Array.isArray(data.kinds)) {
    document.querySelectorAll("input[name=kind]").forEach((x) => { x.checked = data.kinds.includes(x.value); });
  }
  if (data.fixed_ph) {
    $("ph-fix").checked = !!data.fixed_ph.on;
    if (data.fixed_ph.value !== undefined && data.fixed_ph.value !== "") $("ph-fix-val").value = data.fixed_ph.value;
  } else {
    $("ph-fix").checked = false;
  }
  syncFixedPH();
  $("temp").value = data.temperature !== undefined && data.temperature !== "" ? data.temperature : 25;
  const mode = data.solid_mode === "Ks" ? "Ks" : "S0";
  document.querySelector(`input[name=solid-mode][value="${mode}"]`).checked = true;
  // exclusões
  excluded.clear();
  (data.excluded || []).forEach((e) => {
    const code = typeof e === "string" ? e : e.code;
    if (code in speciesInfo) excluded.add(code);
    else warn.push(`espécie excluída ${e.name || code} não existe na base atual`);
  });
  // gráficos e Monte Carlo
  const setv = (id, v) => { if (v !== undefined && v !== null) $(id).value = v; };
  const setc = (id, v) => { if (v !== undefined) $(id).checked = !!v; };
  const cv = data.curve || {};
  setv("ph-min", cv.ph_min); setv("ph-max", cv.ph_max); setv("ph-points", cv.ph_points);
  setc("curve-log", cv.log); setv("curve-xmin", cv.xmin); setv("curve-xmax", cv.xmax);
  setv("curve-ymin", cv.ymin); setv("curve-ymax", cv.ymax);
  if (cv.ref && [...$("ref").options].some((o) => o.value === cv.ref)) $("ref").value = cv.ref;
  const bv = data.bar || {};
  setc("bar-log", bv.log); setv("bar-min", bv.min); setv("bar-max", bv.max);
  setc("comp-log", (data.comp_dist || {}).log);
  setv("mc-sd", data.mc_sd);
  buildSolidsBox();
  updateEqLink();
  try { localStorage.setItem("cheqmath.exclude", JSON.stringify({ list: [...excluded], t: Date.now() })); } catch (e) { /* sem storage */ }
  return warn;
}

function setupConditions() {
  $("cond-save").addEventListener("click", saveConditions);
  $("cond-load").addEventListener("click", () => { $("cond-file").value = ""; $("cond-file").click(); });
  $("cond-file").addEventListener("change", async (ev) => {
    const f = ev.target.files[0];
    if (!f) return;
    try {
      const data = JSON.parse(await f.text());
      const warn = await applyConditions(data);
      warn.forEach((w) => console.warn(`[ChEqMath] importar condições: ${w}`));
      const cd = (data.comp_dist || {}).comp;
      if (Object.keys(totals()).length) {
        await runPoint();
        if (cd && [...$("comp-dist").options].some((o) => o.value === cd)) { $("comp-dist").value = cd; plotComp(); }
      }
      status(`condições importadas de ${f.name}` + (warn.length ? ` — ${warn.length} aviso(s): ${warn.join("; ")}` : " e recalculadas."),
        warn.length > 0);
    } catch (e) {
      status(`não foi possível importar ${f.name}: ${e.message}`, true);
    }
  });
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
      small.textContent = ` ${KIND_TXT[info.kind] || info.kind}, log K = ${dec(info.log_beta, 2)}` +
        (info.ref ? ` (${info.ref})` : "") + (info.minteq ? " · MINTEQ" : "");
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
  dlg.addEventListener("close", buildSolidsBox);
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
  buildSolidsBox();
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
    buildSolidsBox();
  });
  setupSolidsBox();
  setupConditions();
  setupStructure();
  $("comp-dist").addEventListener("change", plotComp);
  $("comp-log").addEventListener("change", plotComp);
  await showVersion();
  checkImport();
  if (OPENED_AS_FILE) {
    status("Esta pagina precisa ser aberta pelo Docker: http://localhost:8092 (nao pelo arquivo index.html).", true);
    return;
  }
  try {
    // nomes de todos os componentes (para tabelas de resultado, mesmo fora do filtro atual)
    (await api("/api/components")).items.forEach((c) => {
      names[c.code] = c.name;
      if (c.smiles_form || c.smiles) smilesOf[c.code] = c.smiles_form || c.smiles;   // forma do componente (carga z)
    });
    (await api("/api/species")).items.forEach((s) => {
      nuOf[s.code] = s.nu;
      speciesInfo[s.code] = { name: s.name, kind: s.kind, log_beta: s.log_beta, cap_of: s.cap_of,
        ref: s.ref, minteq: s.minteq, smiles: s.smiles };
    });
    buildCategoryBox((await api("/api/categories")).items);
    updateCategorySummary();
    await loadComponents();
    refreshStructSelect();
    $("btn-add").addEventListener("click", addSelected);
    setupCombo();
    setupFixedPH();
    $("act-model").addEventListener("change", () => {
      const m = activityModel();
      $("dh-a").disabled = m !== "dh_ext";
      $("dh-db").disabled = m !== "dh_ext";
      $("dh-I").disabled = m === "ideal";
    });
    $("btn-graphs").addEventListener("click", toggleGraphs);
    $("btn-export").addEventListener("click", exportPoint);
    $("btn-export-new").addEventListener("click", newExportSeries);
    updateExportHint();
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


// ---------- exportação (CSV em colunas: variável | condição 1 | condição 2 | …) ----------
// Cada "Exportar" acrescenta uma coluna com a condição calculada à série guardada no navegador e
// baixa o CSV da série inteira. A série continua enquanto o conjunto de componentes for o mesmo;
// com outros componentes, começa uma série nova. Linhas casadas pelo rótulo (variável ausente = vazio).
// CSV para Excel em português: separador ";", vírgula decimal, UTF-8 com BOM.

function rowUnitsByCode() {
  const u = {};
  document.querySelectorAll("#comp-list .row").forEach((row) => { u[row.dataset.code] = rowUnit(row); });
  return u;
}

function loadSeries() {
  try { return JSON.parse(localStorage.getItem(EXPORT_KEY)) || null; } catch (e) { return null; }
}

function saveSeries(sr) {
  try { localStorage.setItem(EXPORT_KEY, JSON.stringify(sr)); } catch (e) { /* sem storage */ }
}

function updateExportHint() {
  const sr = loadSeries();
  const n = sr ? sr.cols.length : 0;
  $("export-hint").textContent = n ? `série com ${n} condição(ões) exportada(s)` : "nenhuma condição exportada";
}

function newExportSeries() {
  try { localStorage.removeItem(EXPORT_KEY); } catch (e) { /* sem storage */ }
  updateExportHint();
  status("série de exportação zerada: o próximo Exportar começa na coluna 1.");
}

// [rótulo, valor] da condição calculada (entradas e saídas)
function pointRows() {
  const { body, r } = lastExport;
  const nm = (c) => (c === OH ? "OH⁻" : names[c] || c);
  const rows = [];
  const add = (k, v) => rows.push([k, v]);
  const model = { ideal: "ideal (γ = 1)", dh_ext: "Debye-Hückel estendida", davies: "Davies" }[r.activity_model] || r.activity_model;
  add("ENTRADA", "");
  add("temperatura (°C)", body.temperature ?? 25);
  add("modelo de atividade", model);
  if (body.activity === "dh_ext") add("å padrão (Å)", body.ion_size);
  add("I fixa (mol/L)", body.ionic_strength ?? "");
  add("pH fixo", body.fixed_ph ?? "");
  add("sólidos com S0 e Ks: usa", body.solid_mode);
  add("tipos de equilíbrio", (body.kinds || []).join(", "));
  add("espécies excluídas (nº)", (body.exclude || []).length);
  document.querySelectorAll("#comp-list .row").forEach((row) => {
    const v = rowTotal(row);
    add(`total ${nm(row.dataset.code)} (mol/L)`, v === null ? "" : v);
  });
  add("SAÍDA", "");
  add("pH", r.ph);
  add("I (mol/L)", r.ionic_strength);
  if (body.fixed_ph !== undefined && r.implied_totals?.[PROTON] !== undefined) add("T(H⁺) necessário (mol/L)", r.implied_totals[PROTON]);
  if (r.charge_balance) {
    add("falta de eletrólitos (mol/L)", r.charge_balance.electrolyte_deficit);
    add("qxcx (mol/L)", r.charge_balance.qxcx);
  }
  add("resíduo máximo", r.residual);
  Object.entries(lastAnalytic).forEach(([j, a]) => {
    add(`${nm(j)}: em solução (mol/L)`, a.sol);
    add(`${nm(j)}: nos sólidos (mol/L)`, a.sld);
  });
  const conc = { ...r.free, ...r.species };
  Object.keys(conc).filter((c) => c !== WATER).forEach((c) => {
    add(`[${nm(c)}] (mol/L)`, conc[c]);
    add(`log γ ${nm(c)}`, r.log_gamma?.[c] ?? 0);
  });
  (r.saturation || []).forEach((x) => {
    add(`SI ${x.name}`, x.SI ?? "");
    add(`m ${x.name} (mol/L)`, x.m ?? 0);
  });
  return rows;
}

function csvCell(v) {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "number") return Number.isFinite(v) ? String(Number(v.toPrecision(10))).replace(".", ",").replace("e", "E") : "";
  const t = String(v);
  return /[;"\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
}

function exportPoint() {
  if (!lastExport) return status("Calcule uma condição antes de exportar.", true);
  const key = Object.keys(lastExport.units).sort().join(",");
  let sr = loadSeries();
  let msg = "";
  if (!sr || sr.key !== key) {
    if (sr) msg = "componentes diferentes da série anterior: começou uma série nova. ";
    sr = { key, labels: [], cols: [], stamps: [] };
  }
  const rows = pointRows();
  const col = {};
  rows.forEach(([k, v]) => {
    if (!sr.labels.includes(k)) sr.labels.push(k);
    col[k] = v;
  });
  sr.cols.push(col);
  sr.stamps.push(new Date().toLocaleString("pt-BR"));
  saveSeries(sr);
  const header = ["variável", ...sr.cols.map((_, i) => `condição ${i + 1}`)];
  const lines = [header.map(csvCell).join(";"),
    ["data/hora", ...sr.stamps].map(csvCell).join(";"),
    ...sr.labels.map((k) => [k, ...sr.cols.map((c) => (k in c ? c[k] : ""))].map(csvCell).join(";"))];
  const d = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const fname = `cheqmath_exportacao_${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}_${pad(d.getHours())}${pad(d.getMinutes())}.csv`;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }));
  a.download = fname;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  updateExportHint();
  status(`${msg}exportado: condição ${sr.cols.length} em ${fname} (pasta de downloads).`);
}
