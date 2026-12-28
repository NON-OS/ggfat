// What GGFAT keeps on this computer, and deleting all of it.
import { api } from "./api.js";
import { ask } from "./ask.js";
import { loadHistory, startNewChat } from "./chat.js";
import { $ } from "./dom.js";
import { afterDelete, loadSessions } from "./sessions.js";

const big = (n) => (n < 1e6 ? `${Math.ceil(n / 1e3)} KB` : n < 1e9 ? `${(n / 1e6).toFixed(1)} MB` : `${(n / 1e9).toFixed(1)} GB`);

export async function loadKept() {
  const k = await api("/api/kept").catch(() => null);
  if (!k || k.missing) return;
  $("#keptChats").textContent = `${k.chats} · ${big(k.chats_bytes)}`;
  $("#keptTasks").textContent = `${k.sessions} · ${big(k.sessions_bytes)}`;
  $("#keptUndo").textContent = big(k.undo_bytes);
  $("#keptReceipts").textContent = `${k.receipts} · ${big(k.receipts_bytes)}`;
}
$("#wipeChats").onclick = async () => {
  if (!await ask({ title: "Delete all chats?", text: "Every chat and the signed receipts of its answers are deleted from this computer. This cannot be undone.", yes: "Delete all chats" })) return;
  await api("/api/chats/delete-all", {});
  startNewChat();
  loadHistory();
  loadKept();
};
$("#wipeTasks").onclick = async () => {
  if (!await ask({ title: "Delete all tasks?", text: "Every task goes, with its log, receipts, project memory and undo history. The folders with the work stay. This cannot be undone.", yes: "Delete all tasks" })) return;
  const r = await api("/api/agent/delete-all", {});
  if (r.error) return void ($("#keptTasks").textContent = r.error);
  afterDelete(null);
  loadSessions();
  loadKept();
};
