// A big project: its milestones, how each one ended, and the buttons to stop it or carry on.
import { api } from "./api.js";
import { $, state } from "./dom.js";
import { esc } from "./markdown.js";

const POLL_MS = 2000;
const PLAN_MS = 1000;
const GOAL_CHARS = 240;            // the task card has all of it
const MARK = { open: "", running: "•", done: "✓", untested: "✓", failed: "✕", stopped: "■" };
const SAY = { planning: "planning", running: "running", done: "done", failed: "stuck", stopped: "stopped" };
let shown = null;
let timer = 0;
let follow = () => {};
let plan = () => {};

export const projectRunning = () => Boolean(shown) && (shown.status === "planning" || shown.status === "running");
export function onProjectJob(fn) { follow = fn; }
export function onProjectPlan(fn) { plan = fn; }

function render() {
  const pin = $("#projectPin");
  pin.hidden = !shown;
  if (!shown) return;
  const stones = shown.milestones, n = stones.filter((m) => m.status === "done" || m.status === "untested").length;
  $("summary", pin).innerHTML = `Project <b>${stones.length ? `${n} / ${stones.length}` : ""}</b> ${SAY[shown.status]}`;
  $(".stones", pin).innerHTML = `<p>${esc(shown.goal.length > GOAL_CHARS ? `${shown.goal.slice(0, GOAL_CHARS)}…` : shown.goal)}</p>`
    + (shown.why ? `<p class="why">${esc(shown.why)}</p>` : "")
    + stones.map((m) => `<div class="stone ${esc(m.status)}" title="${esc(m.check)}"><i>${MARK[m.status]}</i><span>${esc(m.title)}${m.status === "untested" ? " <small>(not tested)</small>" : ""}</span></div>`).join("");
  const go = $(".go", pin);
  go.hidden = shown.status === "done";
  go.textContent = projectRunning() ? "Stop project" : "Carry on";
  $("#agentGo").disabled = shown.status === "planning";
}

async function refresh() {
  clearTimeout(timer);
  const answer = await api("/api/project/current").catch((e) => ({ error: e.message }));
  if (answer.error) {
    if (projectRunning()) timer = setTimeout(refresh, POLL_MS);     // the server is restarting: ask again
    return;
  }
  const planned = shown?.status === "planning";
  shown = answer.project || null;
  render();
  if (shown && (planned || shown.status === "planning")) plan(shown);
  const now = shown?.milestones.find((m) => m.status === "running");
  if (projectRunning() && now?.job && !state.job && now.job !== state.lastJob) follow(now, shown);
  if (projectRunning()) timer = setTimeout(refresh, shown.status === "planning" ? PLAN_MS : POLL_MS);
}

// Returns an error message, or "" when the project has started.
export async function startProject(request) {
  const answer = await api("/api/project/start", request);
  if (answer.error) return answer.error;
  $("#projectPin").open = true;
  await refresh();
  return "";
}
export async function stopProject() {
  await api("/api/project/stop", { id: shown.id });
  await refresh();
}
$("#projectPin .go").onclick = async () => {
  if (projectRunning()) return stopProject();
  const answer = await api("/api/project/resume", { id: shown.id });
  await refresh();
  if (answer.error) $(".stones", $("#projectPin")).insertAdjacentHTML("afterbegin", `<p class="why">${esc(answer.error)}</p>`);
};
refresh();
