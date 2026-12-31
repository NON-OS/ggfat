// Switching panels, the rail that goes with them, and keyboard shortcuts.
import { $, $$ } from "./dom.js";
import { loadSetup } from "./setup.js";
import { loadKept } from "./kept.js";

const ORDER = ["agent", "chat", "council", "setup"];

export function openTab(name) {
  $$("[data-tab]").forEach((x) => x.classList.toggle("on", x.dataset.tab === name));
  $$(".tab").forEach((t) => t.classList.toggle("on", t.id === "tab-" + name));
  $$(".list").forEach((l) => (l.hidden = l.dataset.for !== name));
  document.body.classList.remove("rail");
  localStorage.setItem("nl.tab", name);
  if (name === "setup") { loadSetup(); loadKept(); }
}
$$("[data-tab]").forEach((b) => (b.onclick = () => openTab(b.dataset.tab)));
$("#pulse").onclick = () => openTab("setup");
$("#railOpen").onclick = () => document.body.classList.toggle("rail");
const closeRail = () => document.body.classList.remove("rail");
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeRail(); });
document.addEventListener("pointerdown", (e) => { if (!e.target.closest("#rail, #railOpen, dialog")) closeRail(); });
const last = localStorage.getItem("nl.tab");
openTab(ORDER.includes(last) ? last : "agent");

export function enterSends(ta, form) {
  ta.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      form.requestSubmit();
    }
  });
}
document.addEventListener("keydown", (e) => {
  if (!(e.metaKey || e.ctrlKey)) return;
  const name = ORDER[Number(e.key) - 1];
  if (name) {
    e.preventDefault();
    openTab(name);
  }
});
