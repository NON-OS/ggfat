// Files added to a chat message: picked, dropped or pasted. Their text travels inside the message.
import { api } from "./api.js";
import { $ } from "./dom.js";
import { esc } from "./markdown.js";

const MOST = 60000;                    // characters of all files together: a good half of a 32k context
const FILE_RE = /\n*<file name="([^"]*)">\n[\s\S]*?\n<\/file>/g;
let files = [];

const say = (text) => ($("#chatStatus").textContent = text);
const base64 = (file) => new Promise((ok, no) => {
  const r = new FileReader();
  r.onload = () => ok(r.result.split(",")[1] || "");
  r.onerror = () => no(r.error);
  r.readAsDataURL(file);
});
async function textOf(file) {
  if (file.type.startsWith("image/")) throw new Error("the models here read text, not pictures");
  if (file.type === "application/pdf" || /\.pdf$/i.test(file.name)) {
    if (file.size > 20 * 2 ** 20) throw new Error("over 20 MB");
    const r = await api("/api/file-text", { data: await base64(file) });
    if (r.missing || r.error) throw new Error(r.error || "restart GGFAT to read PDFs");
    return r.text;
  }
  if (file.size > 5 * 2 ** 20) throw new Error("over 5 MB");
  const text = await file.text();
  if (text.includes("\0")) throw new Error("not a text file");
  return text;
}
export async function addFiles(list) {
  for (const file of list) {
    const name = file.name.replace(/["<>\n\r]/g, "_");
    say(`reading ${name}...`);
    try {
      const all = (await textOf(file)).replaceAll("</file", "<\\/file");
      const room = MOST - files.reduce((n, f) => n + f.text.length, 0);
      if (room < 1000) throw new Error("no room for more in one message");
      files.push({ name, text: all.slice(0, room), of: all.length });
      say(all.length > room ? `${name} is long: only its first ${room.toLocaleString()} of ${all.length.toLocaleString()} characters are used` : "");
    } catch (e) { say(`${name}: ${e.message}`); }
  }
  paint();
}
function paint() {
  const box = $("#chatFiles");
  box.hidden = !files.length;
  box.innerHTML = "";
  files.forEach((f, i) => {
    const b = document.createElement("button");
    b.type = "button";
    b.title = "Remove";
    b.textContent = `${f.name} ✕`;
    b.onclick = () => { files.splice(i, 1); paint(); };
    box.appendChild(b);
  });
}
// the message with its files, and an empty tray for the next one
export function takeFiles(text) {
  const out = text + files.map((f) => `\n\n<file name="${f.name}">\n${f.text}${f.of > f.text.length ? `\n[cut here: the first ${f.text.length} of ${f.of} characters]` : ""}\n</file>`).join("");
  files = [];
  paint();
  return out;
}
export const hasFiles = () => files.length > 0;
// what a person sees: the words, and a label for each file
export function split(content) {
  const names = [...content.matchAll(FILE_RE)].map((m) => m[1]);
  return { words: content.replace(FILE_RE, ""), labels: names.length ? `<div class="sources">${names.map((n) => `<span>${esc(n)}</span>`).join("")}</div>` : "" };
}

$("#chatAdd").onclick = () => $("#chatPick").click();
$("#chatPick").onchange = (e) => { addFiles([...e.target.files]); e.target.value = ""; };
$("#chatIn").addEventListener("paste", (e) => { if (e.clipboardData.files.length) { e.preventDefault(); addFiles([...e.clipboardData.files]); } });
const panel = $("#tab-chat");
panel.addEventListener("dragover", (e) => { if (e.dataTransfer.types.includes("Files")) e.preventDefault(); });
panel.addEventListener("drop", (e) => { if (e.dataTransfer.files.length) { e.preventDefault(); addFiles([...e.dataTransfer.files]); } });
