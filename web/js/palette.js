// The command palette: every panel, session, chat, model and action, from the keyboard.
import { api } from "./api.js";
import { openChat, startNewChat } from "./chat.js";
import { $, $$, state } from "./dom.js";
import { esc } from "./markdown.js";
import { openSession, sessions } from "./sessions.js";
import { openTab } from "./tabs.js";
import { setTheme } from "./theme.js";

const MOST = 40;
let found = [];
let at = 0;

function commands() {
  const press = (id) => () => $(id).click();
  const shown = (id) => !$(id).hidden;
  return [
    ["New agent task", "agent", () => { openTab("agent"); $("#sessNew").click(); }],
    ["New chat", "chat", () => { openTab("chat"); startNewChat(); }],
    ...(shown("#agentKill") ? [["Stop the agent", "agent", press("#agentKill")]] : []),
    ...(shown("#agentUndo") ? [["Undo the agent's last change", "agent", press("#agentUndo")]] : []),
    ...[["Agent", "agent"], ["Chat", "chat"], ["Council", "council"], ["Machine", "setup"]].map(([name, tab]) => [`Go to ${name}`, "panel", () => openTab(tab)]),
    ...Object.entries(state.models).filter(([, m]) => m.installed).map(([key, m]) => [`Use ${m.label}`, "model", () => $(`.model[data-key="${CSS.escape(key)}"]`).click()]),
    ["Unload the model", "machine", () => api("/api/unload", {})],
    ...["rosa", "white", "dark", "black"].map((name) => [`Theme: ${name}`, "theme", () => setTheme(name)]),
    ...sessions().map((s) => [s.task.split("\n")[0], "session", () => { openTab("agent"); openSession(s); }]),
    ...state.chats.map((c) => [c.title, "saved chat", () => { openTab("chat"); openChat(c.id); }]),
  ];
}
function paint() {
  $("#paletteList").innerHTML = found.map(([name, kind], i) => `<li role="option" aria-selected="${i === at}"><span>${esc(name)}</span><small>${kind}</small></li>`).join("")
    || `<li><span>Nothing matches</span></li>`;
  $$("#paletteList li").forEach((row, i) => (row.onclick = () => run(i)));
  $("#paletteList [aria-selected=true]")?.scrollIntoView({ block: "nearest" });
}
function search() {
  const words = $("#paletteIn").value.toLowerCase().split(/\s+/).filter(Boolean);
  found = commands().filter(([name, kind]) => words.every((w) => `${name} ${kind}`.toLowerCase().includes(w))).slice(0, MOST);
  at = 0;
  paint();
}
function run(i) {
  if (!found[i]) return;
  $("#palette").close();
  found[i][2]();
}
function open() {
  if ($("#palette").open) return $("#palette").close();
  $("#paletteIn").value = "";
  search();
  $("#palette").showModal();
}
$("#paletteOpen").onclick = open;
$("#paletteIn").oninput = search;
$("#palette").onclick = (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); };
$("#paletteIn").onkeydown = (e) => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    if (found.length) at = (at + (e.key === "ArrowDown" ? 1 : found.length - 1)) % found.length;
    paint();
  }
  if (e.key === "Enter") { e.preventDefault(); run(at); }
};
document.addEventListener("keydown", (e) => {
  if ((e.metaKey || e.ctrlKey) && !e.shiftKey && e.key.toLowerCase() === "k") { e.preventDefault(); open(); }
});
