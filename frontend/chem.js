// Formatação de fórmulas químicas: números após símbolo/")" viram subíndices e a carga entre
// parênteses no fim vira superíndice. Ex.: "Cd(NH3)2(+2)" → Cd(NH₃)₂²⁺, "OH(-)" → OH⁻,
// "CdCl2(0)" → CdCl₂, "AgCl(0)(s)" → AgCl(s). Nomes comuns ("ammonia", "Cd(II)") ficam iguais.
(function () {
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const CHARGE = /\(([+-]?)(\d*)([+-]?)\)$/;

  function chargeText(m) {
    const [, pre, digits, post] = m;
    const sign = pre || post;
    if (!sign) return digits === "0" || digits === "" ? "" : null;   // (0): neutro
    if (pre && post) return null;
    const n = digits === "" || digits === "1" ? "" : digits;
    return n + (sign === "-" ? "−" : "+");
  }

  function token(t) {
    let suffix = "";
    const s = t.match(/^(.*?)(\(s\))$/i);          // sólido: "(s)" no fim
    if (s && s[1]) { t = s[1]; suffix = "(s)"; }
    let sup = "";
    const m = t.match(CHARGE);
    if (m && m.index > 0) {
      const c = chargeText(m);
      if (c !== null) { t = t.slice(0, m.index); sup = c; }
    }
    // subíndices: dígitos logo após letra ou ")"
    const body = esc(t).replace(/([A-Za-z)\]])(\d+)/g, "$1<sub>$2</sub>");
    return body + (sup ? `<sup>${sup}</sup>` : "") + suffix;
  }

  window.chemHTML = function (name) {
    if (name === null || name === undefined) return "";
    return String(name).split(" ").map(token).join(" ");
  };
})();
