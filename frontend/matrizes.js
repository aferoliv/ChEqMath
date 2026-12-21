// Página "matrizes de entrada": lê a condição gravada pela página principal (localStorage)
// e mostra os componentes, N_q (espécies dissolvidas) e N_c (sólidos) devolvidos por /api/matrices.
const $ = (id) => document.getElementById(id);
const KIND = { ABB: "ácido-base", complex: "complexo", S0: "sólido (S0)", Ks: "sólido (Ks)" };
let data = null;
let body = null;
const excl = new Set(); // espécies (e sólidos) fora do cálculo; sincronizado com a página principal

// Grava a seleção para a página principal (evento "storage" na outra aba).
function saveSelection() {
  const list = [...excl];
  try {
    localStorage.setItem("cheqmath.exclude", JSON.stringify({ list, t: Date.now() }));
    body.exclude = list;
    localStorage.setItem("cheqmath.matrices", JSON.stringify(body));
  } catch (e) { /* sem storage */ }
  updateStatus();
}

function selBox(tr, code, disabled, title) {
  const td = tr.insertCell();
  td.className = "sel";
  const cb = document.createElement("input");
  cb.type = "checkbox";
  cb.checked = !excl.has(code) && !disabled;
  cb.disabled = !!disabled;
  if (title) cb.title = title;
  td.append(cb);
  cb.addEventListener("change", () => {
    if (cb.checked) excl.delete(code); else excl.add(code);
    tr.classList.toggle("off", !cb.checked);
    if (code in solidTargets || Object.values(solidTargets).includes(code)) renderNc();
    saveSelection();
  });
  tr.classList.toggle("off", !cb.checked);
  return cb;
}

const solidTargets = {}; // código do sólido → código da espécie alvo

function allBox(th, codes, rerender) {
  const cb = document.createElement("input");
  cb.type = "checkbox";
  cb.title = "marcar/desmarcar todas";
  cb.checked = codes.every((c) => !excl.has(c));
  cb.addEventListener("change", () => {
    codes.forEach((c) => (cb.checked ? excl.delete(c) : excl.add(c)));
    rerender();
    saveSelection();
  });
  th.append(cb);
}

// número de carga: 2+, 1−, 0 (o CSV continua com o inteiro com sinal)
function chargeNumber(z) {
  if (z === null || z === undefined) return "?";
  if (z === 0) return "0";
  return `${Math.abs(z)}${z > 0 ? "+" : "−"}`;
}

function dec(x, n) {
  if (x === null || x === undefined) return "—";
  if (Math.abs(x) < 0.5 * 10 ** -n) x = 0;   // evita "−0,000"
  return x.toFixed(n).replace(".", ",").replace("-", "−");
}

function fmt(x) {
  if (x === null || x === undefined) return "—";
  if (x === 0) return "0";
  if (Math.abs(x) >= 0.001 && Math.abs(x) < 1e4) return x.toPrecision(4).replace(".", ",");
  return x.toExponential(3).replace(".", ",").replace("e", " × 10^");
}

function cell(tr, text, cls, html) {
  const td = tr.insertCell();
  if (html) td.innerHTML = chemHTML(text); else td.textContent = text;
  if (cls) td.className = cls;
  return td;
}

function header(t, cols) {
  const tr = t.createTHead().insertRow();
  cols.forEach(([text, cls]) => {
    const th = document.createElement("th");
    th.innerHTML = chemHTML(text);
    if (cls) th.className = cls;
    tr.append(th);
  });
}

function nuCell(tr, v, first) {
  const cls = [v ? (v < 0 ? "neg" : "") : "zero", first ? "sep" : ""].filter(Boolean).join(" ");
  cell(tr, v ? String(v).replace("-", "−") : "0", cls);
}

function renderComps() {
  const t = document.createElement("table");
  header(t, [["código"], ["componente", "row-h"], ["z"], ["T (mol/L)"], ["papel"]]);
  const tb = t.createTBody();
  data.components.forEach((c) => {
    const tr = tb.insertRow();
    cell(tr, c.code); cell(tr, c.name, "row-h", true);
    cell(tr, chargeNumber(c.z));
    cell(tr, c.total === null ? "—" : fmt(c.total)); cell(tr, c.role);
  });
  $("mat-comps").replaceChildren(t);
}

// temperatura da condição (°C; 25 quando a API não informa)
function tC() {
  return data.temperature?.t_C ?? 25;
}

function renderNq() {
  const comps = data.components;
  const t = document.createElement("table");
  header(t, [[""], ["espécie", "row-h"], ["tipo"], ["z"],
    ...comps.map((c, k) => [c.name, k === 0 ? "sep" : ""]),
    [tC() === 25 ? "log β (planilha)" : `log β (${String(tC()).replace(".", ",")} °C)`, "sep"], ["log β_ef"]]);
  const tb = t.createTBody();
  allBox(t.tHead.rows[0].cells[0], data.species.map((s) => s.code), () => { renderNq(); renderNc(); });
  data.species.forEach((s) => {
    const tr = tb.insertRow();
    selBox(tr, s.code);
    cell(tr, s.name, "row-h", true); cell(tr, KIND[s.kind] || s.kind);
    cell(tr, chargeNumber(s.z));
    comps.forEach((c, k) => nuCell(tr, s.nu[c.code] || 0, k === 0));
    cell(tr, dec(s.log_beta, 3), "sep");
    cell(tr, dec(s.log_beta_ef, 3) + (s.water_ref ? " *" : ""));
  });
  $("mat-nq").replaceChildren(t);
  if (data.species.some((s) => s.water_ref)) {
    const p = document.createElement("p");
    p.className = "hint";
    p.textContent = "* constante referida à água a 55,6 mol/L, convertida para a convenção a(água) = 1.";
    $("mat-nq").append(p);
  }
}

function renderNc() {
  const box = $("mat-nc");
  if (!data.solids.length) {
    box.innerHTML = '<p class="hint">Nenhum sólido (S0 ou Ks) no sistema.</p>';
    return;
  }
  const comps = data.components;
  const t = document.createElement("table");
  header(t, [[""], ["sólido", "row-h"], ["tipo"], ["espécie alvo (aq)", "row-h"],
    ...comps.map((c, k) => [c.name, k === 0 ? "sep" : ""]), ["log S₀", "sep"], ["log Ks"]]);
  const tb = t.createTBody();
  allBox(t.tHead.rows[0].cells[0], data.solids.map((s) => s.code), renderNc);
  data.solids.forEach((s) => {
    const tr = tb.insertRow();
    solidTargets[s.code] = s.cap_of;
    const tgtOff = excl.has(s.cap_of);
    selBox(tr, s.code, tgtOff, tgtOff ? "a espécie alvo foi desmarcada: o sólido não entra no cálculo" : "");
    if (tgtOff) tr.classList.add("off");
    cell(tr, s.name, "row-h", true); cell(tr, s.kind === "Ks" ? "Ks" : "S₀"); cell(tr, s.target || "—", "row-h", true);
    comps.forEach((c, k) => nuCell(tr, s.nu[c.code] || 0, k === 0));
    cell(tr, s.log_S0 === null ? "—" : dec(s.log_S0, 3), "sep");
    cell(tr, s.log_Ks === null ? "—" : dec(s.log_Ks, 3));
  });
  box.replaceChildren(t);
  const p = document.createElement("p");
  p.className = "hint";
  p.textContent = "S₀: solubilidade intrínseca (atividade de saturação da espécie dissolvida alvo); saturação: " +
    "a(alvo)/S₀ = 1. Ks: produto de solubilidade (dissolução); saturação: Π a_j^ν = Ks (água: a = 1). " +
    `Sólido com as duas formas: usa ${data.solid_mode === "Ks" ? "Ks" : "S₀"} (opção da página principal).`;
  box.append(p);
}

function updateStatus() {
  if (!data) return;
  const nameOf = {};
  data.species.forEach((s) => { nameOf[s.code] = s.name; });
  data.solids.forEach((s) => { nameOf[s.code] = (s.name.match(/\(s\)\s*$/i) || s.name.includes(" — ")) ? s.name : `${s.name}(s)`; });
  const ex = [...excl].filter((c) => c in nameOf);
  $("mat-ex").innerHTML = ex.length
    ? ex.map((c) => chemHTML(nameOf[c])).join(", ")
    : '<p class="hint">Nenhuma — todas as espécies possíveis entram no cálculo.</p>';
  const nOn = data.species.filter((s) => !excl.has(s.code)).length;
  const sOn = data.solids.filter((s) => !excl.has(s.code) && !excl.has(s.cap_of)).length;
  const model = { ideal: "γ = 1", dh_ext: "Debye-Huckel Extendida", davies: "Davies" }[data.activity_model] || data.activity_model;
  $("mat-status").textContent = `${data.components.length} componentes · ${nOn} de ${data.species.length} espécies dissolvidas · ` +
    `${sOn} de ${data.solids.length} sólido(s) no cálculo · tipos: ${data.kinds.map((k) => KIND[k] || k).join(", ")} · ` +
    `atividade: ${model} · ${String(tC()).replace(".", ",")} °C` +
    ((data.temperature?.no_dh || []).length ? ` (${data.temperature.no_dh.length} espécie(s) sem ΔrH° ficam com log K de 25 °C)` : "") +
    `. A seleção vale na página principal ao clicar em Calcular.`;
}

function csv(kind) {
  const comps = data.components;
  const rows = [];
  if (kind === "nq") {
    rows.push(["no_calculo", "especie", "tipo", "z", ...comps.map((c) => c.name), "logK_planilha", "logK_ef"]);
    data.species.forEach((s) => rows.push([excl.has(s.code) ? "nao" : "sim", s.name, s.kind, s.z,
      ...comps.map((c) => s.nu[c.code] || 0), s.log_beta, s.log_beta_ef]));
  } else {
    rows.push(["no_calculo", "solido", "tipo", "alvo", ...comps.map((c) => c.name), "logS0", "logKs"]);
    data.solids.forEach((s) => rows.push([excl.has(s.code) || excl.has(s.cap_of) ? "nao" : "sim", s.name, s.kind,
      s.target ?? "", ...comps.map((c) => s.nu[c.code] || 0), s.log_S0 ?? "", s.log_Ks ?? ""]));
  }
  const text = rows.map((r) => r.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(";")).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["﻿" + text], { type: "text/csv;charset=utf-8" }));
  a.download = kind === "nq" ? "matriz_Nq.csv" : "matriz_Nc.csv";
  a.click();
}

// Volta para a aba principal (que abriu esta) sem abrir outra; fecha esta aba.
function goBack() {
  if (window.opener && !window.opener.closed) {
    window.opener.focus();
    window.close();
  } else {
    window.location.href = "index.html";
  }
}

async function init() {
  $("btn-back").addEventListener("click", goBack);
  try { body = JSON.parse(localStorage.getItem("cheqmath.matrices")); } catch (e) { body = null; }
  if (!body || !body.totals || !Object.keys(body.totals).length) {
    $("mat-status").textContent = "Nenhuma condição recebida. Na página principal, adicione componentes e clique em " +
      "“Ver matrizes de entrada”.";
    return;
  }
  const req = { ...body, exclude: [] };   // pede todas as espécies; a seleção fica em `excl`
  try {
    const r = await fetch("/api/matrices", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
    data = await r.json();
  } catch (e) {
    $("mat-status").textContent = `Não foi possível obter as matrizes: ${e.message}`;
    return;
  }
  (body.exclude || []).forEach((c) => excl.add(c));
  renderComps(); renderNq(); renderNc(); updateStatus();
  $("csv-nq").addEventListener("click", () => csv("nq"));
  $("csv-nc").addEventListener("click", () => csv("nc"));
}

init();
