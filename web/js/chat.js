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
// A line below the messages, for what the status line would overwrite a moment later.
function tell(text) {
  if ($("#log > .ending:last-child")?.textContent === text) return;
  const line = document.createElement("div");
  line.className = "ending";
  line.textContent = text;
  $("#log").append(line);
  log.keepUp();
}
// One save after the other: each needs to know the version that the one before it left on the disk.
let saving = Promise.resolve();
export const saveChat = (writing = "") => (saving = saving.then(() => save(state.chat, writing)).catch(() => {}));
async function save(chat, writing) {
  if (!chat.length || chat !== state.chat) return;      // another chat is open by now, or this one was deleted
  const messages = writing ? [...chat, { role: "assistant", content: writing, model: state.current }] : chat;
  let r = await api("/api/chats/save", { id: state.chatId, updated: state.chatId ? chat.updated : undefined, messages }).catch(() => null);
  if (r?.gone) return tell("This chat was deleted in another window. What you write here now is not saved.");
  if (r?.changed && chat === state.chat) {              // two windows with one chat: neither may lose what the other wrote
    r = await api("/api/chats/save", { messages }).catch(() => null);
    if (r?.id) tell("This chat went on in another window. This one is kept as a copy of its own.");
  }
  if (!r || r.missing || r.error) return tell(`Not saved: ${r?.error || "GGFAT does not answer"}`);
  chat.updated = r.updated;
  if (chat !== state.chat) return;
  const known = state.chatId === r.id;
  state.chatId = r.id;
  localStorage.setItem("nl.chatId", r.id);
  if (!writing || !known) loadHistory();
}
export async function loadHistory() {
  const r = await api("/api/chats").catch(() => null);
  if (!r || r.missing) return ($("#chatHistory").hidden = true);
  if (r.error) {
    $("#chatHistory").hidden = false;
    return void ($("#histList").innerHTML = `<li class="none">${esc(r.error)}</li>`);
  }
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
  if (c.id === state.chatId) await dropChat();
  const r = await api("/api/chats/delete", { id: c.id });
  if (r.error) return void ($("#chatStatus").textContent = `not deleted: ${r.error}`);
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
// Whether another chat can be opened now. While an answer is being written, the status line says what to do.
function free() {
  document.body.classList.remove("rail");
  if (state.busy) tell(answering ? "Still answering here: press Stop first." : "The council is at work: stop it first.");
  return !state.busy;
}
// Ends the open chat at once, also in the middle of an answer. Nothing of it is saved any more.
export async function dropChat() {
  chatAbort?.abort();
  next.splice(0);
  keepNext();
  state.chat = []; state.chatId = null;
  localStorage.removeItem("nl.chatId");
  renderChat(); renderHistory();
  $("#chatStatus").textContent = "";
  await saving;
}
export async function openChat(id) {
  if (!free()) return;
  const c = await api("/api/chats/" + id).catch(() => null);
  if (!c || c.missing) return loadHistory();
  if (state.busy) return;                                // a question was sent while this chat was on its way
  state.chat = c.messages; state.chatId = id;
  state.chat.updated = c.updated;
  localStorage.setItem("nl.chatId", id);
  renderChat(); renderHistory();
  $("#chatStatus").textContent = "";
}
export function startNewChat() {
  if (!free()) return;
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
const keepNext = () => sessionStorage.setItem("nl.next", JSON.stringify(next.map((q) => q.text)));      // a reload puts them in the text field
const back = (texts) => { $("#chatIn").value = [...texts, $("#chatIn").value].filter(Boolean).join("\n\n"); };
back(JSON.parse(sessionStorage.getItem("nl.next") || "[]"));
keepNext();
addEventListener("beforeunload", (e) => { if (answering) e.preventDefault(); });
$("#chatForm").onsubmit = (e) => {
  e.preventDefault();
  const typed = $("#chatIn").value.trim();
  if ((!typed && !hasFiles()) || (!answering && !free())) return;
  const text = takeFiles(typed || "Tell me what is in this file.");
  $("#chatIn").value = "";
  const question = bubble("user", shown({ role: "user", content: text }), "You");
  log.down();
  if (!answering) return void answer(text, question);
  question.classList.add("waiting");
  $(".stamp", question).textContent = "next";
  next.push({ text, question });
  keepNext();
};
// The next question in the queue. After a stop or an error the questions go back to the text field, for the user to decide.
function goOn(ended) {
  if (ended && next.length) {
    const waiting = next.splice(0);
    back(waiting.map((q) => q.text));
    waiting.forEach((q) => q.question.remove());
  }
  const q = next.shift();
  keepNext();
  if (!q) return;
  q.question.classList.remove("waiting");
  $(".stamp", q.question).textContent = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  answer(q.text, q.question);
}
async function answer(text, question) {
  state.busy = answering = true;
  $("#chatStop").hidden = false;
  const chat = state.chat;
  chat.push({ role: "user", content: text });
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
  let kept = performance.now(), failed = "", ending = "";
  const paint = painter(() => {
    if (chat !== state.chat) return;
    if (said && performance.now() - kept > 15000) { kept = performance.now(); saveChat(said); }      // a closed tab keeps the most of it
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
    if (ev.kind === "status") wait(ev.text);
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
    if (ev.kind === "done" && ev.cut) ending = said ? "cut off: this is the longest answer GGFAT asks for. Write “go on” for the rest" : "it used up the whole length on thinking. Ask again without Deep think";
    if (ev.kind === "forgot") ending = `this chat is longer than the model can hold: the first ${ev.messages} messages were left out`;
    if (ev.kind === "error") failed = ev.text;
    if (ev.kind !== "think" && ev.kind !== "text") log.keepUp();
  };
  chatAbort = new AbortController();
  try {
    await stream("/api/chat", {
      model,
      think: $("#cThink").checked,
      web: $("#cWeb").checked,
      messages: chat.map(({ role, content }) => ({ role, content })),
    }, onEvent, chatAbort.signal);
  } catch (err) {
    if (err.name !== "AbortError") failed = String(err);
  }
  clearInterval(ticking);
  paint.now();
  d.classList.remove("streaming");
  d.dataset.raw = said;
  const stopped = chatAbort.signal.aborted;
  if ((stopped || failed) && chat === state.chat) $("#chatStatus").textContent = stopped ? "stopped" : "";
  if (failed || ending) {
    const why = document.createElement("div");
    why.className = "ending";
    why.textContent = failed ? `${said ? "it ended here: " : ""}${failed}` : ending;
    d.append(why);
  }
  if (failed && !said) d.classList.add("err");
  if (!said && !failed && !ending) body.textContent = stopped ? "stopped before the first word" : "the model gave no answer";
  if (chat === state.chat) {
    if (said) chat.push({ role: "assistant", content: said, model });
    else if (failed) {                    // asked again with every later question, it would fail them too
      chat.pop();
      back([split(text).words.trim()]);
      if (!chat.length && state.chatId) { await saving; await api("/api/chats/delete", { id: state.chatId }).catch(() => {}); state.chatId = null; localStorage.removeItem("nl.chatId"); loadHistory(); }
    }
    await saveChat();
  }
  const ended = stopped || failed;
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
