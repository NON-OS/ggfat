// The agent's sessions: every job still kept, with how it ended. Click one to read it again or carry on from it.
import { api } from "./api.js";
import { ago } from "./chat.js";
import { $, $$, state } from "./dom.js";
import { esc } from "./markdown.js";

const LABEL = { running: "running", verified: "tests pass", failed: "tests fail", stopped: "stopped", error: "error", done: "done" };
let all = [];
let open = () => {};

export function onOpenSession(fn) { open = fn; }
export const sessions = () => all;
export const openSession = (s) => open(s);
export async function loadSessions() {
  try {
    const answer = await api("/api/agent/sessions");
    if (!answer.sessions) throw new Error(answer.error || "the server does not know this request");
    all = answer.sessions;
    render();
  } catch (e) {
    $("#sessList").innerHTML = `<li class="none">cannot list the sessions: ${esc(e.message)}</li>`;
  }
}
const project = (f) => (/\/local-ai\/workspace\//.test(f) ? "new project" : String(f).replace(/\/+$/, "").split("/").pop());
function render() {
  const want = $("#sessFind").value.trim().toLowerCase();
  const rows = all.filter((s) => !want || `${s.task} ${s.folder}`.toLowerCase().includes(want));
  $("#sessList").innerHTML = rows.length
    ? rows.map((s) => `<li><button type="button" data-id="${esc(s.id)}" class="${s.id === state.lastJob ? "on" : ""}" title="${esc(s.task)}">
        <span class="t">${esc(s.task.split("\n")[0])}</span>
        <span class="m"><i class="st ${esc(s.status)}">${LABEL[s.status] || esc(s.status)}</i><span>${esc(project(s.folder))}</span><span>${ago(s.started)}</span></span></button></li>`).join("")
    : `<li class="none">${all.length ? "No match" : "Your tasks will be listed here"}</li>`;
  $$("#sessList button").forEach((b) => (b.onclick = () => open(all.find((s) => s.id === b.dataset.id))));
}
$("#sessFind").addEventListener("input", render);
loadSessions();
