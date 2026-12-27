// Beside the agent's log: the files it touched and what the project's own tests said.
import { $ } from "./dom.js";
import { esc } from "./markdown.js";

const files = new Map();
const lines = (text) => (text ? text.split("\n").length : 0);
const count = (n, sign, name) => (n ? `<em class="${name}">${sign}${n}</em>` : "");

export function resetInspector() {
  files.clear();
  for (const id of ["#planPin", "#checkPin", "#filePin"]) $(id).hidden = true;
}

// One edit or new file. A click on it goes to the step that made the last change.
export function touched(name, args, label, card) {
  const file = files.get(label) || { added: 0, removed: 0 };
  file.added += lines(name === "edit_file" ? args.new : args.content);
  file.removed += name === "edit_file" ? lines(args.old) : 0;
  files.set(label, { ...file, card });
  const pin = $("#filePin");
  pin.hidden = false;
  $("summary", pin).innerHTML = `Files changed <b>${files.size}</b>`;
  $("ul", pin).replaceChildren(...[...files].map(([path, f]) => {
    const row = document.createElement("li");
    row.innerHTML = `<button type="button" title="${esc(path)}"><span>${esc(path)}</span>${count(f.added, "+", "plus")}${count(f.removed, "−", "minus")}</button>`;
    $("button", row).onclick = () => f.card.scrollIntoView({ block: "center" });
    return row;
  }));
}

export function checked(verdict, title, detail) {
  const pin = $("#checkPin");
  pin.className = `pin ${verdict}`;
  pin.innerHTML = `<h3>${esc(title)}</h3><p class="fine">${esc(detail)}</p>`;
  pin.hidden = false;
}

// A diff as coloured lines. The text comes from git or from the model, so it is escaped.
export function diffLines(text) {
  return text.split("\n").filter((l) => !/^(index |--- |\+\+\+ |new file mode)/.test(l)).map((l) => {
    const kind = l.startsWith("diff --git") ? "file" : l[0] === "+" ? "add" : l[0] === "-" ? "del" : "";
    return `<span class="${kind}">${esc(kind === "file" ? l.replace(/^diff --git a\/.* b\//, "") : l) || " "}</span>`;
  }).join("");
}
