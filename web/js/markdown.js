// A small, safe markdown renderer: escape everything first, then add back a known subset.
export function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}
const LISTS = [["ul", /^\s*[-*]\s+(.*)/], ["ol", /^\s*\d+[.)]\s+(.*)/]];
const cells = (line) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
const row = (line, tag) => `<tr>${cells(line).map((c) => `<${tag}>${c}</${tag}>`).join("")}</tr>`;

export function md(src) {
  const blocks = [];
  src = src.replace(/\u0000/g, "").replace(/```(\w*)[^\n]*\n?([\s\S]*?)(```|$)/g, (_, lang, code) => {
    blocks.push(`<pre><span class="lang">${esc(lang || "text")}</span><button type="button" class="copycode">Copy</button><code>${esc(code.replace(/\n$/, ""))}</code></pre>`);
    return `\n\u0000${blocks.length - 1}\u0000\n`;
  });
  const lines = esc(src)
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
    .split("\n");
  const out = [];
  let list = "";
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const [kind, shape] = LISTS.find(([, re]) => re.test(line)) || ["", null];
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
    if (heading) out.push(`<h2>${heading[1]}</h2>`);
    else if (quote) out.push(`<blockquote>${quote[1]}</blockquote>`);
    else if (/^\u0000\d+\u0000$/.test(line)) out.push(line);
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
