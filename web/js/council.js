// The council panel: one model drafts, another reviews, shown as a flow.
import { stream } from "./api.js";
import { $, $$, painter, state } from "./dom.js";
import { md } from "./markdown.js";
import { enterSends } from "./tabs.js";

// The reasoning goes above the text, so a pane is never empty while its model works.
function pane(box) {
  box.innerHTML = '<details class="think" open hidden><summary>Reasoning</summary><div></div></details><div class="out"></div>';
  const think = $(".think", box), thought = $("div", think), out = $(".out", box);
  let text = "";
  const words = painter(() => { out.innerHTML = md(text); });
  return {
    think(piece) { think.hidden = false; thought.append(piece); thought.scrollTop = thought.scrollHeight; },
    write(piece) { if (!text) think.open = false; text += piece; words.soon(); },
    end: words.now,
  };
}

export function flow(step) {
  const order = ["draft", "swap", "judge"];
  $$("#cFlow b").forEach((b) => {
    const i = order.indexOf(b.dataset.s), at = order.indexOf(step);
    b.className = step === "done" || i < at ? "done" : i === at ? "on" : "";
  });
}
let abort = null;
$("#councilForm").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("#councilIn").value.trim();
  if (!text) return;
  if (state.busy) return void ($("#councilStatus").textContent = "the model is busy with a chat: stop it first");
  state.busy = true;
  let writing = false;
  $("#cDrafterName").textContent = $("#cDrafter").value;
  $("#cJudgeName").textContent = $("#cJudge").value;
  const draft = pane($("#cDraft")), final = pane($("#cFinal"));
  $("#councilStop").hidden = false;
  abort = new AbortController();
  flow("draft");
  try {
    await stream("/api/council", { drafter: $("#cDrafter").value, judge: $("#cJudge").value, messages: [{ role: "user", content: text }] }, (ev) => {
      if (ev.kind === "status") {
        $("#councilStatus").textContent = ev.text + "...";
        if (/^loading/.test(ev.text) && writing) flow("swap");
        if (/checking/.test(ev.text)) flow("judge");
      }
      if (ev.kind === "draft_think") draft.think(ev.text);
      if (ev.kind === "draft") { writing = true; draft.write(ev.text); }
      if (ev.kind === "think") final.think(ev.text);
      if (ev.kind === "text") final.write(ev.text);
      if (ev.kind === "done") { $("#councilStatus").textContent = "done"; flow("done"); }
      if (ev.kind === "error") $("#councilStatus").textContent = "error: " + ev.text;
    }, abort.signal);
  } catch (err) {
    $("#councilStatus").textContent = err.name === "AbortError" ? "stopped" : "error: " + err.message;
  } finally {
    draft.end();
    final.end();
    state.busy = false;
    abort = null;
    $("#councilStop").hidden = true;
  }
};
$("#councilStop").onclick = () => abort?.abort();
enterSends($("#councilIn"), $("#councilForm"));
