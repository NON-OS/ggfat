// Sidebar: the model list, memory and battery readouts, and Tor status.
import { api, unit } from "./api.js";
import { $, $$, state } from "./dom.js";
import { esc } from "./markdown.js";

export async function loadModels() {
  state.models = await api("/api/models");
  const keys = Object.keys(state.models);
  state.current = localStorage.getItem("nl.model");
  const usable = (k) => state.models[k]?.installed && !state.models[k].too_big;
  if (!usable(state.current)) state.current = keys.find(usable) || keys[0];

  const box = $("#models");
  box.innerHTML = "";
  // the engine's big model goes first so it is never below the fold; the default stays the first in models.json
  const ordered = Object.entries(state.models).sort(([, a], [, b]) => (b.engine === "nonos") - (a.engine === "nonos"));
  for (const [k, m] of ordered) {
    const b = document.createElement("button");
    b.className = "model" + (m.installed && !m.too_big ? "" : " missing") + (m.engine === "nonos" ? " engine" : "");
    b.dataset.key = k;
    b.innerHTML = `<b>${esc(m.label)}</b><small>${esc(m.note)}</small>
      <div class="tags"><span class="tag">${m.ram_gb} GB</span><span class="tag">${m.here?.write ? `${m.here.write} tok/s here` : `~${m.tok_s} on an M5`}</span>${m.too_big ? '<span class="tag big">too big for this computer</span>' : ""}${m.uncensored ? '<span class="tag unc">uncensored</span>' : ""}${m.engine === "nonos" ? '<span class="tag unc">nønos engine</span>' : ""}</div>`;
    b.title = m.too_big ? m.too_big : m.installed ? "Use this model for chat" : "Not downloaded. Run scripts/setup.sh";
    b.onclick = () => {
      if (!m.installed || m.too_big || state.busy) return;
      state.current = k;
      localStorage.setItem("nl.model", k);
      paintModels();
      api("/api/load", { model: k });
    };
    box.appendChild(b);
  }
  const options = Object.entries(state.models)
    .filter(([, m]) => m.installed && !m.too_big)
    .map(([k, m]) => `<option value="${k}">${esc(m.label)}</option>`)
    .join("");
  for (const sel of ["#cDrafter", "#cJudge", "#aModel"]) $(sel).innerHTML = options;
  // Council: the smaller model drafts, the bigger one judges.
  const bySize = keys.filter(usable).sort((a, b) => state.models[a].ram_gb - state.models[b].ram_gb);
  if (bySize.length) {
    $("#cDrafter").value = bySize[0];
    $("#cJudge").value = bySize[bySize.length - 1];
    $("#aModel").value = bySize[bySize.length - 1];
  }
  paintModels();
}
export function paintModels(st) {
  $$(".model").forEach((b) => {
    const k = b.dataset.key;
    b.classList.toggle("on", !!st && st.model === k && st.state === "ready");
    b.classList.toggle("loading", !!st && st.model === k && (st.state === "loading" || st.state === "warming"));
    b.classList.toggle("picked", k === state.current);
  });
}

// Battery: what the Mac draws, how full it is, and how hard the dashboard runs it.
export function paintPower(pw) {
  const b = pw && pw.battery;
  $("#powerStat").hidden = !b;
  if (!b) return;
  const heat = pw.thermal_name ? `, ${pw.thermal_name}` : "";
  $("#powerProf").textContent = ({ plugged: "charger", battery: "battery", saver: "saver" }[pw.profile] || "--") + heat;
  $("#powerProf").dataset.heat = pw.thermal ?? "";
  $("#powerTxt").innerHTML = unit(b.percent ?? "--", "%") + (b.watts ? ` <small>${b.watts} W</small>` : "");
  $("#powerBar").style.width = (b.percent || 0) + "%";
  $("#powerStat").classList.toggle("lowbat", pw.profile === "saver");
  const bits = [];
  if (b.on_ac) bits.push(b.charging ? "charging" : "on the charger");
  else if (b.minutes_left) bits.push(`${Math.floor(b.minutes_left / 60)} h ${b.minutes_left % 60} min left`);
  if (pw.idle_unload_min) bits.push(`model sleeps after ${pw.idle_unload_min} idle min`);
  if (b.health_pct) bits.push(`health ${b.health_pct} %`);
  $("#powerSub").textContent = pw.note || bits.join(" · ");
}

export async function poll() {
  try {
    const s = await api("/api/status");
    const pct = Math.min(100, (s.memory.used_gb / s.memory.total_gb) * 100);
    $("#ramBar").style.width = pct + "%";
    $("#ramTxt").innerHTML = `${s.memory.used_gb} of ${s.memory.total_gb} GB`;
    $("#rss").textContent = s.model_rss_gb ? s.model_rss_gb : "--";
    $("#toks").textContent = s.tok_s ? s.tok_s : "--";
    $("#state").textContent = s.model ? `${s.model} · ${s.state}` : "idle";
    $("#state").className = { ready: "ok", error: "bad", loading: "warn", warming: "warn" }[s.state] || "";
    $("#sandbox").textContent = s.sandbox.replace(/^\/Users\/[^/]+/, "~");
    $("#aFolder").placeholder = "Project folder, or empty for a new one";
    $("#sandbox").title = s.sandbox;
    $("#footState").textContent = s.model ? `${state.models[s.model]?.label || s.model}${s.state === "ready" ? "" : `, ${s.state}`}` : "No model loaded";

    $("#torOn").checked = s.tor.enabled;
    $("#torOn").disabled = !!s.tor.tor_only;
    $("#torOnly").checked = !!s.tor.tor_only;
    $("#torRun").textContent = s.tor.running ? "running" : "not running";
    $("#torRun").className = s.tor.running ? "ok" : "bad";
    $("#torBadge").textContent = !s.tor.running ? "Tor off" : s.tor.enabled ? "Tor on" : "Tor standby";
    if (s.tor.at && !torDetail) {
      $("#torIp").textContent = s.tor.ok ? `${s.tor.ip}${s.tor.is_tor ? "" : " NOT TOR"}` : "check failed";
      $("#torIp").className = s.tor.ok && s.tor.is_tor ? "ok" : "bad";
    }
    paintPower(s.power);
    state.heat = s.power?.thermal ?? 0;
    if (document.activeElement !== $("#wattLimit")) $("#wattLimit").value = String(s.watt_limit || 0);
    const route = s.tor.enabled && s.tor.running ? "through Tor" : "direct, Tor is off";
    $("#cWebTxt").textContent = s.tor.enabled && s.tor.running ? "Read links via Tor" : "Read links, direct";
    $("#cWeb").parentElement.title = `Reads any link or domain you mention, ${route}. Sites see your IP when it is direct.`;
    const hb = $("#histBadge");
    if (hb && s.chats_key === "file") { hb.title = "Encrypted with AES-256-GCM. The key is in the file chats.key next to the chats, readable by you only, because there is no system keychain here or it refused the key."; }
    paintModels(s);
  } catch {
    $("#state").textContent = "dashboard offline";
    $("#state").className = "bad";
  }
}

// Tor. The detailed endpoints are optional: older servers only have /api/tor.
let torDetail = false;
export async function torStatus() {
  const t = await api("/api/tor/status").catch(() => ({ missing: true }));
  if (t.missing) return;
  torDetail = true;
  $("#torBoot").textContent = t.bootstrap == null ? "unknown" : `${t.bootstrap}% built`;
  $("#torBoot").className = t.bootstrap === 100 ? "ok" : "warn";
  if (t.exit_ip) {
    $("#torIp").textContent = `${t.exit_ip}${t.exit_country ? " · " + t.exit_country : ""}`;
    $("#torIp").className = t.is_tor === false ? "bad" : "ok";
  }
  $("#torIso").textContent = t.isolation ? "one circuit per task" : "shared";
  if (!t.control_port && t.bootstrap == null) { $("#torBoot").textContent = "no control port"; $("#torBoot").className = "warn"; $("#torBoot").title = "Add ControlPort 9051 and CookieAuthentication 1 to torrc to see build progress and exit country"; }
  $("#torIso").className = t.isolation ? "ok" : "warn";
}
$("#wattLimit").onchange = async (e) => {
  const answer = await api("/api/power", { watts: e.target.value === "cool" ? "cool" : Number(e.target.value) });
  if (answer.error) $("#powerSub").textContent = answer.error;
  poll();
};
$("#unload").onclick = () => api("/api/unload", {});
$("#torOn").onchange = (e) => api("/api/tor", { enabled: e.target.checked });
$("#torOnly").onchange = (e) => api("/api/tor", { tor_only: e.target.checked }).then(poll);
$("#torCheck").onclick = async () => {
  $("#torIp").textContent = "checking...";
  await api("/api/tor", { check: true });
  torDetail = false;
  await poll();
  torStatus();
};
$("#torLeak").onclick = async () => {
  const out = $("#torLeakOut");
  out.innerHTML = "<li>running...</li>";
  const r = await api("/api/tor/leaktest", {});
  if (r.missing) return (out.innerHTML = "<li class='fail'>this server has no leak test yet</li>");
  out.innerHTML = (r.checks || [])
    .map((c) => `<li class="${c.pass ? "pass" : "fail"}" title="${esc(c.detail || "")}">${esc(c.check || c.name)}</li>`)
    .join("");
};
$("#torNew").onclick = async () => {
  const r = await api("/api/tor/newnym", {});
  $("#torIp").textContent = r.missing ? "not available" : r.ok ? "new circuits, check again" : r.error || "refused";
};
