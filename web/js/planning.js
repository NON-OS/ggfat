// What a project shows before its first milestone runs: what the model does, for how long, and the milestones it has named.
import { clock } from "./api.js";
import { esc } from "./markdown.js";

const QUIET_S = 20;
export const quiet = (s) => s >= QUIET_S ? `nothing new for ${clock(s)}` : "";

export function planning(project) {
  if (project.status !== "planning") return `<div class="lbl">Planning ended</div>${esc(project.why || "the plan is ready")}`;
  const now = project.now || { doing: "starting", seconds: 0, quiet: 0, titles: [] };
  return `<div class="lbl">Planning · ${clock(now.seconds)}</div><div class="now"><span class="pulse"></span>${esc([now.doing, quiet(now.quiet)].filter(Boolean).join(" · "))}</div>`
    + (now.titles.length ? `<ol>${now.titles.map((t) => `<li>${esc(t)}</li>`).join("")}</ol>` : "");
}
