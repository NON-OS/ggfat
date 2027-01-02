// The agent panel: start a task, watch each tool call, approve, stop or undo.
import { api, clock } from "./api.js";
import { $, state, follower, painter } from "./dom.js";
import { esc, md } from "./markdown.js";
import { checked as showChecked, diffLines, resetInspector, touched } from "./inspector.js";
import { planning, quiet } from "./planning.js";
import { onProjectJob, onProjectPlan, projectRunning, startProject, stopProject } from "./project.js";
import { loadSessions, onDeleteSession, onOpenSession } from "./sessions.js";
import { enterSends } from "./tabs.js";

export const ACT = {
  tree: (a) => ["MAP", a.path && a.path !== "." ? a.path : "project"],
  search: (a) => ["SEARCH", a.pattern],
  read_files: (a) => ["READ", (a.paths || []).map((p) => short(p)).join(", ")],
  read_file: (a) => ["READ", `${short(a.path)}${a.start ? `  lines ${a.start}-${a.end || ""}` : ""}`],
  edit_file: (a) => ["EDIT", short(a.path)],
  write_file: (a) => ["CREATE", `${short(a.path)}  ${(a.content || "").split("\n").length} lines`],
  run: (a) => ["RUN", a.command],
  web_fetch: (a) => ["FETCH", a.url],
  get_repo: (a) => ["GET REPO", a.url],
  find_symbol: (a) => ["FIND", a.name],
  outline: (a) => ["OUTLINE", short(a.path)],
  list_dir: (a) => ["LIST", short(a.path)],
  skill: (a) => ["SKILL", a.name],
  plan: (a) => ["PLAN", `${(a.steps || []).length} steps`],
  note: (a) => ["NOTE", a.text],
};
export function short(p) {
  const folder = $("#aFolder").value.trim().replace(/^~/, "");
  let s = String(p || "").replace(/^.*\/local-ai\/workspace\//, "");
  if (folder.length > 1) {
    const i = s.indexOf(folder);
    if (i >= 0) s = s.slice(i + folder.length).replace(/^\//, "");
  }
  return s || ".";
}
export function argsText(name, a) {
  if (name === "run") return a.command;
  if (name === "write_file") return `${a.path}\n--- the whole file, ${(a.content || "").length} characters\n${a.content || ""}`;
  if (name === "edit_file") return `${a.path}\n--- old\n${a.old || ""}\n+++ new\n${a.new || ""}`;
  if (name === "read_file") return a.path;
  if (name === "web_fetch" || name === "get_repo") return a.url;
  return JSON.stringify(a, null, 2);
}
export function summarize(name, text) {
  const lines = text.split("\n");
  if (text.startsWith("ERROR") || /^(refused|blocked)/i.test(text)) return ["bad", lines[0]];
  if (name === "run") {
    const m = /^exit (-?\d+)/.exec(text);
    const code = m ? +m[1] : null;
    return [code === 0 ? "ok" : code === null ? "" : "bad", `${m ? "exit " + m[1] + " · " : ""}${lines.length - 1} lines of output`];
  }
  if (name === "read_file") return ["", lines[0]];
  if (name === "search") return ["", `${text === "(no matches)" ? 0 : lines.length} matches`];
  if (name === "tree") return ["", `${lines.length} entries`];
  return ["ok", lines[0].slice(0, 140)];
}
const steps = follower($("#agentLog"));
export const keepUp = steps.keepUp;
export function addCard(cls, html) {
  const log = $("#agentLog");
  const d = document.createElement("div");
  d.className = "card " + cls;
  d.innerHTML = html;
  log.appendChild(d);
  keepUp();
  return d;
}

$("#aFolder").value = localStorage.getItem("nl.folder") || "";
// Starting points that make a small model do well: one goal, a way to check it, and what to leave alone.
// Text in [brackets] is for you to fill in; it is selected when you pick one.
const STARTERS = [
  ["Fix failing tests", "Run the tests, find out why they fail and fix the cause in the code. Do not change the tests unless one is plainly wrong; if so, say which and why.", "Find the cause, fix the code, leave the tests alone"],
  ["Fix a bug", "Bug: [what happens, and what should happen instead]. First write a test that shows the bug, then fix it. Keep the change small.", "A test that shows it, then the smallest fix"],
  ["Add a feature", "Add this feature: [what it does, and one example of using it]. Follow the style of the code around it, cover it with tests and update the README if users will notice.", "In the project's own style, with tests"],
  ["Understand the project", "Explain this project to a new developer: what it does, the main parts and how they talk to each other, how to run and test it, and the three riskiest places to change. Change no files.", "What it does, how it fits together, where it is fragile"],
  ["Review the code", "Review [file or folder] for real bugs: wrong results, crashes, races, security holes. For each one give the file and line, the input that triggers it, and the fix. Change no files.", "Real bugs with the input that triggers them"],
  ["Clean up", "Refactor [file or folder] so it is easier to read, without changing what it does. Work in small steps and run the tests after each one.", "Easier to read, same behaviour, tested at each step"],
];
function idle() {
  $("#agentBar").hidden = $("#taint").hidden = true;
  resetInspector();
  $("#agentUndo").hidden = true;
  $("#agentLog").innerHTML = `<div class="hero"><h1>What are we<br>building?</h1>
    <p>It maps your code, does the work and runs your own tests. Its commands are locked to one folder, and every change can be undone.</p>
    <div class="starters">${STARTERS.map(([name, , about]) => `<button type="button"><b>${esc(name)}</b><span>${esc(about)}</span></button>`).join("")}</div></div>`;
  $("#agentLog").querySelectorAll(".starters button").forEach((b, i) => (b.onclick = () => {
    const box = $("#agentIn"), text = STARTERS[i][1], from = text.indexOf("[");
    box.value = text;
    box.focus();
    if (from >= 0) box.setSelectionRange(from, text.indexOf("]") + 1);
  }));
}
idle();
$("#aNet").value = localStorage.getItem("nl.net") || "off";

let lastTask = "", followId = "";
// Up arrow in an empty box brings back the last task, to rerun or tweak it
$("#agentIn").addEventListener("keydown", (e) => {
  if (e.key === "ArrowUp" && !e.target.value && lastTask) { e.preventDefault(); e.target.value = lastTask; }
});

// After a job, the next task continues in the same project and knows what was done, until "new project"
const followBar = document.createElement("div");
followBar.className = "followbar";
followBar.hidden = true;
$("#agentForm").prepend(followBar);
const home = (f) => String(f || "").replace(/^\/(?:Users|home)\/[^/]+/, "~");
// `on`: continue unless told otherwise. After a reload it is the other way round: the next task is most likely a new one.
function offerFollowUp(id, folder, on = true) {
  if (!folder || /\/workspace\/?$/.test(folder)) return;   // small talk: no project to continue
  followId = on ? id : "";
  followBar.innerHTML = on
    ? `<span title="${esc(home(folder))}">Your next task continues in <b>${esc(folder.replace(/\/+$/, "").split("/").pop())}</b></span><button type="button" class="ghost">Start fresh</button>`
    : `<span>Your next task starts in a folder of its own</span><button type="button" class="ghost">Continue in ${esc(folder.replace(/\/+$/, "").split("/").pop())}</button>`;
  followBar.hidden = false;
  $("button", followBar).onclick = () => { offerFollowUp(id, folder, !on); $("#agentIn").focus(); };
}

// A task that was cut off goes on from what GGFAT recorded of it: same task, same folder, same internet setting
function offerAgain(id, folder) {
  const card = addCard("note", `<div class="lbl">Not finished</div>The files are as it left them. <button type="button" class="ghost">Carry on with this task</button>`);
  $("button", card).onclick = async () => {
    const r = await api("/api/agent/start", { follow: id, again: true, model: $("#aModel").value, auto: $("#aAuto").checked, brain: $("#aDeep").checked ? "qwen38fn" : "" });
    if (r.error) return void addCard("error", esc(r.error));
    $("button", card).remove();
    followBar.hidden = true;
    watch(r.id, performance.now(), r.folder || folder);
  };
}

let events = null;                       // the open event stream: only one session is on screen
let ticker = 0;
function leave() {
  events?.close();
  events = null;
  clearInterval(ticker);
}
$("#sessNew").onclick = () => {
  if (state.job) return void addCard("error", "A task is running. Stop it first, or write to it below.");
  leave();
  followId = "";
  followBar.hidden = true;
  state.lastJob = null;
  idle();
  loadSessions();
  $("#agentIn").focus();
};
onOpenSession((s) => {
  if (state.job && state.job !== s.id) return void addCard("error", "A task is running. Open another session when it is done.");
  if (state.job === s.id) return;
  taskCard(s.task, s.folder, s.net, false);
  watch(s.id, performance.now() - (s.ended - s.started) * 1000, s.folder, false);
  loadSessions();
});

onDeleteSession((id) => {               // null: every task went
  if (id && id !== state.lastJob) return;
  leave();
  followId = "";
  followBar.hidden = true;
  state.lastJob = null;
  idle();
});

function taskCard(task, folder, net, isFollowUp) {
  resetInspector();
  $("#agentLog").innerHTML = ""; steps.down();
  $("#taint").hidden = true;
  const [head, ...rest] = task.split("\n\n");           // the first paragraph says what it is, the rest can wait
  return addCard("task", `<div class="lbl">${isFollowUp ? "Follow-up" : "Task"} in <span class="where">${esc(home(folder) || "new folder")}</span>${net === "tor" ? ", internet via Tor" : ""}</div><div>${esc(head)}</div>${rest.length ? `<details class="res"><summary>The whole task</summary><pre>${esc(rest.join("\n\n"))}</pre></details>` : ""}`);
}

const idlePlaceholder = $("#agentIn").placeholder;
$("#agentForm").onsubmit = async (e) => {
  e.preventDefault();
  const task = $("#agentIn").value.trim();
  if (!task) return;
  if (state.job) {                       // a job is running: the message goes to it, read at its next step
    const r = await api("/api/agent/say", { id: state.job, text: task });
    if (r.error) return void addCard("error", esc(r.error));
    $("#agentIn").value = "";
    return;
  }
  const folder = $("#aFolder").value.trim();
  const net = $("#aNet").value;
  localStorage.setItem("nl.folder", folder);
  localStorage.setItem("nl.net", net);
  if ($("#aBig").checked) {
    const failed = await startProject({ goal: task, model: $("#aModel").value, auto: $("#aAuto").checked, folder, net, brain: $("#aDeep").checked ? "qwen38fn" : "" });
    if (failed) return void addCard("error", esc(failed));
    $("#agentIn").value = "";
    $("#aBig").checked = false;
    followBar.hidden = true;
    return;
  }
  const prior = followId;
  const card = taskCard(task, folder, net, prior);
  const brain = $("#aDeep").checked ? "qwen38fn" : "";
  const r = await api("/api/agent/start", { task, model: $("#aModel").value, auto: $("#aAuto").checked, folder, net, follow: prior, brain });
  if (r.error) return void addCard("error", esc(r.error));
  lastTask = task;                       // the task now sits in the log; the box is free for the next one
  $("#agentIn").value = "";
  followBar.hidden = true;
  if (r.folder) $(".where", card).textContent = home(r.folder);
  watch(r.id, performance.now(), r.folder);
};

// Reloading the page does not lose a running job: it is shown again from its first event and followed live
api("/api/agent/current").then((c) => {
  if (!c || c.missing) return;
  if (c.running && !state.job) {
    const j = c.running;
    taskCard(j.task, j.folder, j.net, false);
    watch(j.id, performance.now() - (Date.now() / 1000 - j.started) * 1000, j.folder);
  } else if (c.last) {
    const j = c.last;                     // reload must not lose the log: replay the finished job, then offer follow-up
    taskCard(j.task, j.folder, j.net, false);
    watch(j.id, performance.now() - (j.ended - j.started) * 1000, j.folder, false, false);
  }
});

function watch(id, t0, folder, live = true, follow = true) {
  leave();
  state.lastJob = id;
  loadSessions();
  if (live) {
    state.job = id;
    $("#agentGo").textContent = "Send";
    $("#agentIn").placeholder = "Tell the running agent something: it reads it at its next step";
    $("#agentKill").hidden = false;
    $("#agentForm").classList.add("running");
  }
  $("#agentUndo").hidden = true;
  let cooling = null, rests = 0, rested = 0;
  let card = null, thought = null, said = "", step = 0, action = "starting", tStep = t0, lastName = "", edits = 0, runs = 0, checked = "";
  let heard = performance.now(), written = 0;
  let cut = false;                     // it ended before it was done, by an error or by the user
  let ending = ["✓", "finished"];      // what the tab and the bar say once the task is over
  const bar = $("#agentBar");
  bar.hidden = false;
  const title = (mark) => { if (live) document.title = mark ? `${mark} GGFAT` : "GGFAT"; };
  const paint = (live = true) => {
    bar.innerHTML = `${live ? '<span class="pulse"></span>' : ""}<b>Step ${step || "–"}</b><span class="act">${esc([action, live ? quiet((performance.now() - heard) / 1000) : ""].filter(Boolean).join(" · "))}</span>
      ${checked}<span>${edits} edits · ${runs} runs</span><span>${clock((performance.now() - t0) / 1000)}</span>`;
  };
  ticker = setInterval(paint, 500);
  paint(live);
  if (!live) clearInterval(ticker);

  const words = painter(() => { if (thought) thought.innerHTML = md(said); keepUp(); });
  const es = events = new EventSource("/api/agent/events/" + id);
  es.onerror = () => {                     // GGFAT was started again and does not know this task any more
    if (es.readyState === EventSource.CLOSED && events === es) es.onmessage({ data: JSON.stringify({ kind: "error", text: "GGFAT was closed while this task ran" }) }), es.onmessage({ data: '{"kind":"done"}' });
  };
  es.onmessage = (m) => {
    const x = JSON.parse(m.data);
    heard = performance.now();
    if (x.kind !== "token") words.now();
    switch (x.kind) {
      case "step":
        step = x.n;
        if (step === 1 && live) loadSessions();
        tStep = performance.now();
        action = "thinking";
        written = 0;
        title("●");
        if (card && !thought && $(".what", card)?.textContent === "thinking…") $(".what", card).textContent = "no action";
        card = addCard("step", `<div class="hd"><span class="n">${x.n}</span><span class="what">thinking…</span><span class="time"></span></div>`);
        thought = null;
        break;
      case "reading":
        action = `reading ${x.total.toLocaleString()} tokens · ${Math.round((100 * x.done) / x.total)}%`;
        break;
      case "token":
        written += x.text.length;
        if (x.part === "tool") { action = `writing the next action, ${written.toLocaleString()} characters so far`; break; }
        action = "thinking";
        if (!card) break;
        if (!thought) {
          thought = document.createElement("div");
          thought.className = x.part === "think" ? "thought dim" : "thought";
          card.appendChild(thought);
          said = "";
        }
        said += x.text;
        words.soon();
        break;
      case "tool": {
        if (!card) break;
        const [verb, what] = (ACT[x.name] || ((a) => [x.name, JSON.stringify(a)]))(x.args);
        lastName = x.name;
        action = `${verb.toLowerCase()} ${what}`.slice(0, 120);
        if (x.name === "edit_file" || x.name === "write_file") edits++;
        if (x.name === "run") runs++;
        $(".what", card).innerHTML = `<span class="verb v-${esc(x.name)}">${esc(verb)}</span> <code>${esc(what)}</code>`;
        if (x.name === "edit_file" || x.name === "write_file") touched(x.name, x.args, short(x.args.path), card);
        if (x.name === "edit_file") {
          const d = document.createElement("pre");
          d.className = "diff";
          d.innerHTML = [
            ...(x.args.old || "").split("\n").map((l) => `<span class="del">- ${esc(l)}</span>`),
            ...(x.args.new || "").split("\n").map((l) => `<span class="add">+ ${esc(l)}</span>`),
          ].join("");
          card.appendChild(d);
        }
        break;
      }
      case "taint":
        $("#taint").hidden = false;
        $("#taintWhy").textContent = (x.reason ? `Step ${x.step}: ${x.reason}.` : "The agent read content from outside your folder.") + " Commands and edits need your click again for the rest of this task.";
        break;
      case "approve": {
        action = "waiting for you";
        title("❗");
        const why = x.why === "tainted" ? `<div class="why">asking because this task read outside content: ${esc(x.taint || "web page")}</div>` : "";
        const d = addCard("approve", `<b>Allow ${esc((ACT[x.name] || (() => [x.name]))(x.args)[0].toLowerCase())}?</b>${why}<pre tabindex="0">${esc(argsText(x.name, x.args))}</pre>
          <div class="row"><button class="yes">Allow</button><button class="ghost no">Refuse</button></div>`);
        if (!live) { $(".row", d).remove(); break; }      // an old session: that question is long answered
        const answer = (ok) => {
          api("/api/agent/approve", { id, approval: x.id, ok });
          $(".row", d).textContent = ok ? "allowed" : "refused";
        };
        d.dataset.asked = x.id;
        $(".yes", d).onclick = () => answer(true);
        $(".no", d).onclick = () => answer(false);
        break;                             // never focus it: someone may be typing, and the next space would allow it
      }
      case "answered": {                   // in another window, or before this page was loaded again
        const row = $(`[data-asked="${CSS.escape(x.id)}"] .row`);
        if (row) row.textContent = x.ok ? "allowed" : "refused";
        break;
      }
      case "result": {
        if (!card) break;
        const [cls, sum] = summarize(lastName, x.text);
        const det = document.createElement("details");
        det.className = "res " + cls;
        det.innerHTML = `<summary>${esc(sum)}</summary><pre>${esc(x.text)}</pre>`;
        det.open = cls === "bad";
        card.appendChild(det);
        card.classList.add(cls || "done");
        $(".time", card).textContent = ((performance.now() - tStep) / 1000).toFixed(1) + "s";
        action = "thinking";
        keepUp();
        break;
      }
      case "final":
        if (card && thought && !$("details", card)) card.remove();
        addCard("final", `<div class="lbl">Done in ${clock((performance.now() - t0) / 1000)}, ${step} steps</div>${md(x.text)}`);
        break;
      case "plan": {
        const items = (x.steps || []).map((t) => {
          const done = /^\s*\[x\]/i.test(t);
          return `<div class="plan-item ${done ? "done" : ""}"><i>${done ? "\u2713" : ""}</i>${esc(t.replace(/^\s*\[[ x]\]\s*/i, ""))}</div>`;
        }).join("");
        const pin = $("#planPin"), n = (x.steps || []).filter((t) => /^\s*\[x\]/i.test(t)).length;
        $("summary", pin).innerHTML = `Plan <b>${n} / ${(x.steps || []).length}</b>`;
        $("div", pin).innerHTML = items;
        pin.hidden = !items;
        pin.open = live;
        card = thought = null;
        break;
      }
      case "note":
        if (x.text) addCard("note", `<div class="lbl">Note</div>${esc(x.text)}`);
        card = thought = null;
        break;
      case "briefing":
        addCard("note", `<div class="lbl">Read in</div>${esc(x.files)} source files mapped${x.sessions ? `, ${x.sessions} earlier session${x.sessions === 1 ? "" : "s"} in this folder remembered` : ""}`);
        break;
      case "verifying":
        action = "running your tests";
        addCard("note", `<div class="lbl">${x.before ? "Before the first change" : "Checking its work"}</div>running your project's own tests`);
        break;
      case "gate": {
        const say = { pass: ["ok", "Tests pass", "GGFAT ran them itself"], fail: ["bad", "Tests fail", live ? "sent back to the agent to fix" : ""],
          skipped: ["", "Not checked", "you approve every command in this task, so the tests were not run"],
          none: ["", "Not checked", "no tests found in this project"] }[x.verdict];
        showChecked(x.verdict, say[1], say[2]);
        checked = `<span class="gate ${x.verdict}">${say[1]}</span>`;
        ending = x.verdict === "fail" ? ["✕", "ended, tests fail"] : ["✓", "finished"];
        const c = addCard(`gate ${say[0]}`, `<div class="lbl">${say[1]}</div>${esc(say[2])}`);
        if (x.text) c.insertAdjacentHTML("beforeend", `<details class="res"><summary>output</summary><pre>${esc(x.text)}</pre></details>`);
        card = thought = null;
        break;
      }
      case "escalate":
        addCard("escalate", `<div class="lbl">Thinking harder</div>loading the 180B for this ${x.phase === "review" ? "review" : "hard step"}, then back to the fast model`);
        action = "thinking harder (180B)";
        card = thought = null;
        break;
      case "extended":
        addCard("changes", `<div class="lbl">Still going</div>more work to do, carrying on autonomously`);
        break;
      case "ask_continue": {
        if (!live) break;
        const c = addCard("ask", `<div class="lbl">${x.steps} steps done</div>Not finished yet. Keep going?<div class="row"><button type="button" class="go">Keep going</button><button type="button" class="ghost">Stop here</button></div>`);
        c.dataset.asked = x.id;
        const ans = (ok) => { api("/api/agent/approve", { id, approval: x.id, ok }); c.querySelector(".row").innerHTML = ok ? "carrying on" : "stopped"; };
        c.querySelector(".go").onclick = () => ans(true);
        c.querySelector(".ghost").onclick = () => ans(false);
        break;
      }
      case "said":
        addCard("task", `<div class="lbl">You, while it works</div><div>${esc(x.text)}</div>`);
        break;
      case "review":
        addCard("changes", x.why === "files" ? `<div class="lbl">${x.count} files not read yet</div>it wanted to hand over, so GGFAT sent it back to them<pre>${esc(x.text)}</pre>`
          : x.why === "lines" ? `<div class="lbl">Checking its findings</div>GGFAT showed it the real code on every line it named`
          : x.why === "second" ? `<div class="lbl">Second look at ${x.count} findings</div>a fresh reader with only the code and the findings says which ones do not stand`
          : x.why === "doubted" ? `<div class="lbl">${x.count} findings doubted</div>${x.count ? `it decides which of these to take out<pre>${esc(x.text)}</pre>` : "the second reader would keep them all"}`
          : `<div class="lbl">Self-review</div>rereading everything it wrote against a senior engineer's checklist, then fixing and testing again`);
        action = "reviewing";
        break;
      case "late":
        addCard("changes", `<div class="lbl">Changed after the last check</div>${esc(x.text)}`);
        break;
      case "noundo":
        addCard("changes", `<div class="lbl">No undo for step ${x.step}</div>${esc(x.why)}`);
        break;
      case "leftovers":
        addCard("changes", `<div class="lbl">Left over in the new code</div><pre>${esc(x.text)}</pre>`);
        break;
      case "stalled":
        addCard("changes", `<div class="lbl">Going in circles</div>it repeated itself without changing a file, so GGFAT stepped in`);
        break;
      case "restarted":
        addCard("changes", `<div class="lbl">Model started again</div>${esc(x.text)}. The task goes on from this step`);
        break;
      case "cool":                       // one line for the whole task, moved along: a hot day has dozens of rests
        rests += 1;
        rested += x.seconds;
        cooling ||= addCard("changes", "");
        cooling.innerHTML = `<div class="lbl">Cooling</div>the machine is hot: rested ${rests} time${rests === 1 ? "" : "s"}, ${clock(rested)} in all`;
        $("#agentLog").appendChild(cooling);
        action = `cooling for ${x.seconds} s`;
        break;
      case "redacted":
        addCard("changes", `<div class="lbl">Secrets hidden</div>${x.count} secret${x.count === 1 ? "" : "s"} in ${esc(x.name)} output masked before the model saw them`);
        break;
      case "changes":
        addCard("changes", `<details class="res"><summary>All changes as one diff</summary><pre class="diff">${diffLines(x.text)}</pre></details>`);
        break;
      case "undo":
        addCard("changes", `undone: every file is as it was before step ${esc(x.step)}. Commits made in git stay`);
        break;
      case "error":
        if (card && !thought && $(".what", card)?.textContent === "thinking…") card.remove();     // that step never came
        addCard("error", `<div class="lbl">It stopped with an error</div>${esc(x.text || "no reason was recorded")}`);
        cut = true;
        ending = ["✕", `failed: ${x.text || "no reason was recorded"}`.slice(0, 160)];
        break;
      case "stopped":
        addCard("error", "stopped by you");
        cut = true;
        ending = ["■", "stopped"];
        break;
      case "done":
        leave();
        loadSessions();
        state.job = null;
        $("#planPin").open = false;
        $("#agentGo").textContent = "Start";
        $("#agentIn").placeholder = idlePlaceholder;
        $("#agentKill").hidden = true;
        $("#agentForm").classList.remove("running");
        $("#agentUndo").hidden = edits + runs === 0;   // nothing changed, nothing to undo
        action = ending[1];
        title(ending[0]);
        if (!projectRunning()) offerFollowUp(id, folder, follow);
        if (cut && !projectRunning()) offerAgain(id, folder);
        paint(false);
        break;
    }
  };
}
onProjectPlan((project) => {
  if (state.job) return;
  if (!$("#agentLog .planning")) {                    // the page was loaded again, or the last task was on screen
    if (project.status !== "planning") return;
    leave();
    taskCard(project.goal, project.root, project.net, false);
    addCard("note planning", "");
    $("#agentBar").hidden = $("#agentUndo").hidden = true;
  }
  $("#agentLog .planning").innerHTML = planning(project);
  keepUp();
});
onProjectJob((stone, project) => {
  taskCard(stone.title, project.root, project.net, false);
  watch(stone.job, performance.now(), project.root);
});
$("#agentKill").onclick = () => projectRunning() ? stopProject() : state.job && api("/api/agent/stop", { id: state.job });
$("#agentUndo").onclick = async () => {
  if (!state.lastJob) return;
  const r = await api("/api/agent/undo", { id: state.lastJob });
  addCard(r.error ? "error" : "changes", esc(r.error || r.text));
};
enterSends($("#agentIn"), $("#agentForm"));
