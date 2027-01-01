// The agent's tasks: every one still kept, with how it ended. Open, rename or delete them.
import { api } from "./api.js";
import { ask, renameInPlace } from "./ask.js";
import { ago } from "./chat.js";
import { $, state } from "./dom.js";
import { esc } from "./markdown.js";

const LABEL = { running: "running", verified: "tests pass", failed: "tests fail", stopped: "stopped", error: "error", done: "done" };
let all = [];
let open = () => {};
let deleted = () => {};

export function onOpenSession(fn) { open = fn; }
export function onDeleteSession(fn) { deleted = fn; }
export const afterDelete = (id) => deleted(id);          // null: all of them
export const sessions = () => all;
export const openSession = (s) => open(s);
export const nameOf = (s) => s.title || s.task.split("\n")[0];
export async function loadSessions() {
  try {
    const answer = await api("/api/agent/sessions");
    if (!answer.sessions) throw new Error(answer.error || "the server does not know this request");
    all = answer.sessions;
    render();
  } catch (e) {
    $("#sessList").innerHTML = `<li class="none">cannot list the tasks: ${esc(e.message)}</li>`;
  }
}
const project = (f) => String(f).replace(/\/+$/, "").split("/").pop();

async function remove(s) {
  const shared = all.some((o) => o.id !== s.id && o.folder === s.folder);
  const yes = await ask({
    title: "Delete this task?",
    text: `“${nameOf(s).slice(0, 90)}” goes for good, with its log, receipts, project memory${shared ? "" : " and undo history"}. The files it made stay.`,
    yes: "Delete",
    more: s.made && !shared ? `Also delete the folder ${project(s.folder)} and everything in it` : "",
  });
  if (!yes) return;
  const r = await api("/api/agent/delete", { id: s.id, files: yes.more });
  if (r.error) await ask({ title: "Not deleted", text: r.error, yes: "OK" });
  else deleted(s.id);
  loadSessions();
}
function row(s) {
  const li = document.createElement("li");
  li.className = s.id === state.lastJob ? "on" : "";
  li.innerHTML = `<button type="button" class="open" title="${esc(s.task)}"><span class="t">${esc(nameOf(s))}</span>
    <span class="m"><i class="st ${esc(s.status)}">${LABEL[s.status] || esc(s.status)}</i><span>${esc(project(s.folder))}</span><span>${ago(s.started)}</span></span></button>
    <span class="tools"><button type="button" class="name" title="Rename" aria-label="rename this task">✎</button><button type="button" class="x" title="Delete" aria-label="delete this task">✕</button></span>`;
  $(".open", li).onclick = () => open(s);
  $(".name", li).onclick = () => renameInPlace($(".open", li), nameOf(s), (title) => api("/api/agent/rename", { id: s.id, title }), loadSessions);
  $(".x", li).onclick = () => remove(s);
  $(".tools", li).hidden = s.status === "running";
  return li;
}
function render() {
  if ($("#sessList input")) return;                     // a name is being typed: leave the list alone
  const want = $("#sessFind").value.trim().toLowerCase();
  const rows = all.filter((s) => !want || `${s.title} ${s.task} ${s.folder}`.toLowerCase().includes(want));
  $("#sessList").replaceChildren(...rows.map(row));
  if (!rows.length) $("#sessList").innerHTML = `<li class="none">${all.length ? "No match" : "Your tasks will be listed here"}</li>`;
}
const DAYS = 1;
$("#sessClean").onclick = async () => {
  const old = await api("/api/agent/clean", { days: DAYS, look: true });
  if (old.error || !old.sessions) return void await ask({ title: "Nothing to clean up", text: old.error || "No task ended more than a day ago, or they belong to a project you can still carry on.", yes: "OK" });
  const names = old.folders.slice(0, 12).join(", ") + (old.folders.length > 12 ? ` and ${old.folders.length - 12} more` : "");
  const yes = await ask({
    title: `Delete ${old.sessions} old ${old.sessions === 1 ? "task" : "tasks"}?`,
    text: "Every task that ended more than a day ago goes for good, with its log, receipts, project memory and undo history. Folders that were yours before always stay, and so does a project you can still carry on.",
    yes: "Delete",
    more: old.folders.length ? `Also delete the folders GGFAT made for them, with everything in them: ${names}` : "",
  });
  if (!yes) return;
  const gone = await api("/api/agent/clean", { days: DAYS, look: false, files: yes.more });
  if (gone.error) await ask({ title: "Not deleted", text: gone.error, yes: "OK" });
  await loadSessions();
  if (state.lastJob && !all.some((s) => s.id === state.lastJob)) deleted(state.lastJob);
};
$("#sessFind").addEventListener("input", render);
loadSessions();
