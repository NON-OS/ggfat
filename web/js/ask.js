// One question before something that cannot be undone.
import { $ } from "./dom.js";

// Resolves to null for no, or to { more } for yes, where `more` says whether the extra box was ticked.
export function ask({ title, text, yes, more = "" }) {
  const box = $("#ask");
  $("#askTitle").textContent = title;
  $("#askText").textContent = text;
  $("#askYes").textContent = yes;
  $("#askMore").hidden = !more;
  $("#askMore span").textContent = more;
  $("#askMore input").checked = false;
  box.returnValue = "no";
  box.showModal();
  return new Promise((done) => {
    box.onclose = () => done(box.returnValue === "yes" ? { more: $("#askMore input").checked } : null);
  });
}

// Turns a title in a list into a text box. `save` gets the new name, `end` runs either way.
export function renameInPlace(el, old, save, end) {
  const input = document.createElement("input");
  input.value = old;
  input.setAttribute("aria-label", "new name");
  el.replaceWith(input);
  input.focus();
  input.select();
  let over = false;
  const done = async (keep) => {
    if (over) return;                    // Enter also takes the focus away, which would save twice
    over = true;
    const name = input.value.trim();
    if (keep && name && name !== old) await save(name);
    input.remove();                      // a list does not redraw while a name is being typed in it
    end();
  };
  input.onkeydown = (e) => { e.stopPropagation(); if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); };
  input.onblur = () => done(true);
  input.onclick = (e) => e.stopPropagation();
}
