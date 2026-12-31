// The chat panel: messages, encrypted history, read links and streaming answers.
import { api, clock, stream } from "./api.js";
import { ask, renameInPlace } from "./ask.js";
import { $, $$, follower, painter, state } from "./dom.js";
import { esc, md } from "./markdown.js";
import { enterSends } from "./tabs.js";
import { hasFiles, split, takeFiles } from "./attach.js";

export const SUGGESTIONS = [
  "Explain how this dashboard keeps my data on my computer",
  "Write a Rust function that parses an ELF header",
  "Read nonos.software and tell me what it is",
  "Roast my monthly AI subscriptions",
];
const log = follower($("#log"));
const modelName = (key) => state.models[key]?.label || key || "AI";
export function bubble(role, html, label, after) {
  $(".empty", $("#log"))?.remove();
  const d = document.createElement("div");
  d.className = "msg " + role;
  d.innerHTML = `<div class="who"><span>${esc(label)}</span><span class="stamp">${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>${
    role === "ai" ? '<button class="copy" type="button">Copy</button>' : ""
  }</div><div class="body">${html}</div>`;
  $(".copy", d)?.addEventListener("click", (e) => {
    navigator.clipboard.writeText(d.dataset.raw || $(".body", d).innerText);
    e.target.textContent = "Copied";
    setTimeout(() => (e.target.textContent = "Copy"), 1200);
  });
  if (after) after.after(d); else $("#log").appendChild(d);
  log.keepUp();
  return d;
}
const shown = (m) => {
  if (m.role !== "user") return md(m.content);
  const { words, labels } = split(m.content);
  return md(words) + labels;
};
export function renderChat() {
  const box = $("#log");
  box.innerHTML = "";
  if (!state.chat.length) {
    box.innerHTML = `<div class="hero empty"><h1>Your AI.<br>Your machine.</h1>
      <p>Nothing you type here leaves this computer. Ask anything.</p>
      <div class="starters">${SUGGESTIONS.map((s) => `<button type="button">${esc(s)}</button>`).join("")}</div></div>`;
    $$(".starters button", box).forEach((b) => (b.onclick = () => { $("#chatIn").value = b.textContent; $("#chatIn").focus(); }));
    return;
  }
  for (const m of state.chat) {
    const d = bubble(m.role === "user" ? "user" : "ai", shown(m), m.role === "user" ? "You" : modelName(m.model));
    d.dataset.raw = m.content;
  }
  log.down();
}
// Chats are saved on this computer by the server, encrypted (AES-256-GCM).
// The browser keeps only which chat is open.
export async function saveChat() {
  if (!state.chat.length) return;
  const r = await api("/api/chats/save", { id: state.chatId, messages: state.chat }).catch(() => null);
  if (!r || r.missing || r.error) return;
  state.chatId = r.id;
  localStorage.setItem("nl.chatId", r.id);
  loadHistory();
}
export async function loadHistory() {
  const r = await api("/api/chats").catch(() => null);
  if (!r || r.missing) return ($("#chatHistory").hidden = true);
  state.chats = r.chats;
  renderHistory();
}
export function ago(t) {
  const s = Date.now() / 1000 - t;
  if (s < 3600) return Math.max(1, Math.round(s / 60)) + "m";
  if (s < 86400) return Math.round(s / 3600) + "h";
  return Math.round(s / 86400) + "d";
}
async function remove(c) {
  const yes = await ask({ title: "Delete this chat?", text: `“${c.title}” and the signed receipts of its answers are deleted from this computer. This cannot be undone.`, yes: "Delete" });
  if (!yes) return;
  const r = await api("/api/chats/delete", { id: c.id });
  if (r.error) return void ($("#chatStatus").textContent = `not deleted: ${r.error}`);
  if (c.id === state.chatId) startNewChat();
  loadHistory();
}
async function download(c) {
  const chat = await api("/api/chats/" + c.id);
  const text = `# ${chat.title}\n\n` + chat.messages.map((m) => `**${m.role === "user" ? "You" : modelName(m.model)}**\n\n${m.content}\n`).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
  a.download = (chat.title.replace(/[^\p{L}\p{N} _-]/gu, "").trim() || "chat") + ".md";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
export function renderHistory() {
  if ($("#histList input")) return;                     // a name is being typed: leave the list alone
  const q = $("#histFind").value.trim().toLowerCase();
  const list = state.chats.filter((c) => !q || c.title.toLowerCase().includes(q));
  const ul = $("#histList");
  ul.innerHTML = list.length ? "" : `<li class="none">${q ? "No match" : "Nothing saved yet"}</li>`;
  for (const c of list) {
    const li = document.createElement("li");
    li.className = c.id === state.chatId ? "on" : "";
    li.innerHTML = `<button type="button" class="open"><span class="t">${esc(c.title)}</span><span class="m"><span>${c.count} message${c.count === 1 ? "" : "s"}</span><span></span><span>${ago(c.updated)}</span></span></button>
      <span class="tools"><button type="button" class="save" title="Download as a text file" aria-label="download this chat">↓</button><button type="button" class="name" title="Rename" aria-label="rename this chat">✎</button><button type="button" class="x" title="Delete" aria-label="delete this chat">✕</button></span>`;
    $(".open", li).onclick = () => openChat(c.id);
    $(".save", li).onclick = () => download(c);
    $(".name", li).onclick = () => renameInPlace($(".open", li), c.title, (title) => api("/api/chats/rename", { id: c.id, title }), loadHistory);
    $(".x", li).onclick = () => remove(c);
    ul.appendChild(li);
  }
}
export async function openChat(id) {
  if (state.busy) return;
  const c = await api("/api/chats/" + id).catch(() => null);
  if (!c || c.missing) return loadHistory();
  state.chat = c.messages; state.chatId = id;
  localStorage.setItem("nl.chatId", id);
  renderChat(); renderHistory();
  $("#chatStatus").textContent = "";
}
export function startNewChat() {
  if (state.busy) return;
  state.chat = []; state.chatId = null;
  localStorage.removeItem("nl.chatId");
  renderChat(); renderHistory();
  $("#chatStatus").textContent = "";
  $("#chatIn").focus();
}
$("#histNew").onclick = startNewChat;
$("#histFind").oninput = renderHistory;
// One-time move of a chat kept by older versions in the browser's own storage.
export async function migrateOldChat() {
  const old = JSON.parse(localStorage.getItem("nl.chat") || "[]");
  if (!old.length) return;
  const r = await api("/api/chats/save", { messages: old }).catch(() => null);
  if (r && r.id) localStorage.removeItem("nl.chat");
}

let chatAbort = null, answering = false;
const next = [];                          // questions sent while the model still writes, answered in turn
$("#chatForm").onsubmit = (e) => {
  e.preventDefault();
  const typed = $("#chatIn").value.trim();
  if ((!typed && !hasFiles()) || (state.busy && !answering)) return;
  const text = takeFiles(typed || "Tell me what is in this file.");
  $("#chatIn").value = "";
  const question = bubble("user", shown({ role: "user", content: text }), "You");
  log.down();
  if (!answering) return void answer(text, question);
  question.classList.add("waiting");
  $(".stamp", question).textContent = "next";
  next.push({ text, question });
};
// The next question in the queue. After a stop or an error the questions go back to the text field, for the user to decide.
function goOn(ended) {
  if (ended && next.length) {
    const waiting = next.splice(0);
    $("#chatIn").value = [...waiting.map((q) => q.text), $("#chatIn").value].filter(Boolean).join("\n\n");
    waiting.forEach((q) => q.question.remove());
  }
  const q = next.shift();
  if (!q) return;
  q.question.classList.remove("waiting");
  $(".stamp", q.question).textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  answer(q.text, q.question);
}
async function answer(text, question) {
  state.busy = answering = true;
  $("#chatStop").hidden = false;
  state.chat.push({ role: "user", content: text });
  await saveChat();                       // a closed tab or a crash must not lose the question

  const model = state.current;
  const d = bubble("ai", "", modelName(model), question);
  const body = $(".body", d);
  d.classList.add("streaming");
  let said = "", think = "", thinkEl = null, srcEl = null, n = 0, t0 = 0;
  // a slow computer reads for minutes before the first word: say what it does and for how long
  const asked = performance.now();
  let ticking = 0;
  const wait = (what) => {
    clearInterval(ticking);
    const paint = () => { const s = (performance.now() - asked) / 1000; $("#chatStatus").textContent = `${what}${s > 5 ? ` · ${clock(s)}` : "..."}`; };
    paint();
    ticking = setInterval(paint, 1000);
  };
  const live = (what) => {
    const s = (performance.now() - t0) / 1000;
    $("#chatStatus").textContent = `${what} · ${n} tokens · ${s > 0.5 ? (n / s).toFixed(1) : "…"} tok/s`;
  };
  const paint = painter(() => {
    if (said) body.innerHTML = md(said);
    const box = thinkEl && $("div", thinkEl);
    if (box && box.textContent.length !== think.length) {
      box.textContent = think;
      box.scrollTop = box.scrollHeight;
    }
    live(said ? "writing" : "thinking");
    log.keepUp();
  });
  const onEvent = (ev) => {
    if (ev.kind === "status" && ev.text !== "signing receipt") wait(ev.text);
    if (ev.kind === "reading" && ev.total > 0 && ev.done < ev.total) {
      const left = ev.done > 0 && ev.seconds > 0 ? (ev.seconds / ev.done) * (ev.total - ev.done) : 0;
      wait(`reading ${ev.total.toLocaleString()} tokens${ev.done > 0 ? ` · ${Math.round((100 * ev.done) / ev.total)}%` : ""}${left > 60 ? ` · about ${Math.round(left / 60)} min left` : left > 5 ? ` · about ${Math.round(left)} s left` : ""}`);
    }
    if (ev.kind === "think" || ev.kind === "text" || ev.kind === "done" || ev.kind === "error") clearInterval(ticking);
    if (ev.kind === "source") {
      if (!srcEl) { srcEl = document.createElement("div"); srcEl.className = "sources"; d.insertBefore(srcEl, body); }
      const c = document.createElement("span");
      c.textContent = ev.error ? `✕ ${ev.url}` : `read ${ev.url}${ev.of > ev.chars ? `, the ${Math.max(1, Math.round((100 * ev.chars) / ev.of))}% that fits your question` : ""}`;
      if (ev.error) { c.className = "bad"; c.title = ev.error; }
      srcEl.appendChild(c);
    }
    if (ev.kind === "think") {
      t0 ||= performance.now();
      n++;
      think += ev.text;
      if (!thinkEl) {
        thinkEl = document.createElement("details");
        thinkEl.className = "think";
        thinkEl.open = true;
        thinkEl.innerHTML = "<summary>Reasoning</summary><div></div>";
        d.insertBefore(thinkEl, body);
      }
      paint.soon();
    }
    if (ev.kind === "text") {
      t0 ||= performance.now();
      n++;
      if (thinkEl?.open && !said) thinkEl.open = false;
      said += ev.text;
      paint.soon();
    }
    if (ev.kind !== "think" && ev.kind !== "text") paint.now();
    if (ev.kind === "done") $("#chatStatus").textContent = `${ev.tok_s} tok/s · ${n} tokens${state.heat >= 2 ? " · slower, the computer is hot" : ""}`;
    if (ev.kind === "error") { d.classList.add("err"); body.textContent = ev.text; }
    if (ev.kind !== "think" && ev.kind !== "text") log.keepUp();
  };
  chatAbort = new AbortController();
  try {
    await stream("/api/chat", {
      model,
      think: $("#cThink").checked,
      web: $("#cWeb").checked,
      messages: state.chat.map(({ role, content }) => ({ role, content })),
    }, onEvent, chatAbort.signal);
  } catch (err) {
    if (err.name !== "AbortError") { d.classList.add("err"); body.textContent = String(err); }
  }
  clearInterval(ticking);
  paint.now();
  d.classList.remove("streaming");
  d.dataset.raw = said;
  if (said) { state.chat.push({ role: "assistant", content: said, model }); saveChat(); }
  else if (!d.classList.contains("err")) body.textContent = "stopped before the first word";
  const ended = chatAbort.signal.aborted || d.classList.contains("err");
  state.busy = answering = false;
  $("#chatStop").hidden = true;
  chatAbort = null;
  goOn(ended);
}
$("#chatStop").onclick = () => chatAbort?.abort();
enterSends($("#chatIn"), $("#chatForm"));
// Loading takes a while on a slow computer: start with the first letter, not when the question is sent.
let soon = 0;
$("#chatIn").addEventListener("input", () => {
  if (state.busy || !state.current || performance.now() < soon) return;
  soon = performance.now() + 60000;
  api("/api/load", { model: state.current, if_idle: true }).catch(() => {});
});
