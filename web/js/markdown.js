// A small, safe markdown renderer: escape everything first, then add back a known subset.
export function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}
// Formulas as models write them, in LaTeX, turned into plain signs: 569 \\times 0.35 becomes 569 × 0.35.
const SIGNS = { times: "×", cdot: "·", div: "÷", pm: "±", approx: "≈", le: "≤", leq: "≤", ge: "≥", geq: "≥", ne: "≠", neq: "≠", equiv: "≡", infty: "∞",
  sum: "∑", prod: "∏", int: "∫", partial: "∂", nabla: "∇", to: "→", rightarrow: "→", Rightarrow: "⇒", implies: "⇒", iff: "⇔", in: "∈", notin: "∉", cup: "∪",
  cap: "∩", subset: "⊂", forall: "∀", exists: "∃", ldots: "…", cdots: "…", dots: "…", circ: "°", alpha: "α", beta: "β", gamma: "γ", delta: "δ", epsilon: "ε",
  theta: "θ", lambda: "λ", mu: "μ", pi: "π", rho: "ρ", sigma: "σ", tau: "τ", phi: "φ", omega: "ω", Delta: "Δ", Sigma: "Σ", Omega: "Ω", quad: " ", qquad: "  ",
  left: "", right: "", displaystyle: "", big: "", Big: "" };
const part = (s) => (/^[\w.,%\u0370-\u03ff]*$/.test(s) ? s : `(${s})`);
export function tex(src) {
  let s = esc(src.trim()).replace(/\\(?:begin|end)\{\w+\*?\}/g, "").replace(/&amp;/g, " ").replace(/\\\\/g, "\n");
  for (let before = ""; before !== s;) {          // from the innermost braces outwards
    before = s;
    s = s.replace(/\\(?:text|mathrm|mathbf|mathit|operatorname|boxed|textbf)\s*\{([^{}]*)\}/g, "$1")
      .replace(/\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, (_, a, b) => `${part(a)}/${part(b)}`)
      .replace(/\\sqrt\s*\{([^{}]*)\}/g, (_, a) => `√${part(a)}`)
      .replace(/\^\s*\\circ/g, "°")
      .replace(/\^\{([^{}]*)\}/g, "<sup>$1</sup>").replace(/_\{([^{}]*)\}/g, "<sub>$1</sub>");
  }
  return s.replace(/\^(\w)/g, "<sup>$1</sup>").replace(/_(\w)/g, "<sub>$1</sub>").replace(/\\([A-Za-z]+)/g, (_, name) => SIGNS[name] ?? name)
    .replace(/\\[,;:! ]/g, " ").replace(/\\([%$#{}_])/g, "$1").trim().replace(/\s*\n\s*/g, "<br>");
}
// `code` first, so that nothing in it is taken for a formula. A single $ is one only when it holds more than an amount of money
const FORMULA = /(`[^`\n]+`)|\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([^\n]+?)\\\)|\$(?=\S)([^$\n]*[\\^_=][^$\n]*)(?<=\S)\$/g;

const LISTS = [["ul", /^\s*[-*]\s+(.*)/], ["ol", /^\s*\d+[.)]\s+(.*)/]];
const RULE = /^\s*([-*_])(\s*\1){2,}\s*$/;            // a line between two parts: --- or * * *
const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
const row = (line, tag) => `<tr>${cells(line).map((c) => `<${tag}>${c}</${tag}>`).join("")}</tr>`;

export function md(src) {
  const blocks = [];
  src = src.replace(/\u0000/g, "").replace(/```(\w*)[^\n]*\n?([\s\S]*?)(```|$)/g, (_, lang, code) => {
    blocks.push(`<pre><span class="lang">${esc(lang || "text")}</span><button type="button" class="copycode">Copy</button><code>${esc(code.replace(/\n$/, ""))}</code></pre>`);
    return `\n\u0000${blocks.length - 1}\u0000\n`;
  });
  src = src.replace(FORMULA, (all, code, own, square, round, single) => {
    if (code) return all;
    const alone = own ?? square;
    blocks.push(`<span class="math${alone ? " alone" : ""}">${tex(alone ?? round ?? single)}</span>`);
    return `\u0000${blocks.length - 1}\u0000`;
  });
  const lines = esc(src)
    .replace(/`([^`\n]+)`/g, (_, code) => `\u0000${blocks.push(`<code>${code}</code>`) - 1}\u0000`)
    .replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
    .split("\n");
  const out = [];
  let list = "";
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const [kind, shape] = LISTS.find(([, re]) => re.test(line) && !RULE.test(line)) || ["", null];
    if (kind !== list) {
      if (list) out.push(`</${list}>`);
      if (kind) out.push(`<${kind}>`);
      list = kind;
    }
    if (kind) {
      const number = kind === "ol" ? ` value="${parseInt(line, 10)}"` : "";    // a gap between items must not restart at 1
      out.push(`<li${number}>${line.match(shape)[1]}</li>`);
      continue;
    }
    if (line.includes("|") && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$/.test(lines[i + 1] || "")) {
      const rows = [row(line, "th")];
      for (i += 2; i < lines.length && lines[i].includes("|"); i++) rows.push(row(lines[i], "td"));
      i--;
      out.push(`<div class="scroll"><table>${rows.join("")}</table></div>`);
      continue;
    }
    const heading = line.match(/^#{1,4}\s+(.*)/), quote = line.match(/^&gt;\s?(.*)/);
    if (RULE.test(line)) out.push("<hr>");
    else if (heading) out.push(`<h2>${heading[1]}</h2>`);
    else if (quote) out.push(`<blockquote>${quote[1]}</blockquote>`);
    else if (/^\u0000\d+\u0000$/.test(line) && blocks[parseInt(line.slice(1), 10)]?.startsWith("<pre")) out.push(line);
    else if (line.trim()) out.push(`<p>${line}</p>`);
  }
  if (list) out.push(`</${list}>`);
  return out.join("").replace(/\u0000(\d+)\u0000/g, (_, i) => blocks[+i] ?? "");
}
document.addEventListener("click", (e) => {
  if (!e.target.matches(".copycode")) return;
  navigator.clipboard.writeText(e.target.parentElement.querySelector("code").textContent);
  e.target.textContent = "Copied";
  setTimeout(() => (e.target.textContent = "Copy"), 1200);
});
