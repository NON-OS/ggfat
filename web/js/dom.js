// DOM helpers and the page state every panel shares.
export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];
export const state = {
  models: {},
  current: null,
  chat: [],
  chatId: null,
  chats: [],
  busy: false,
  heat: 0,               // 0 cool to 4, as macOS reports it
  job: null,
  lastJob: null,
};
// A list that grows at the bottom stays there until the user scrolls up, and follows again once they are back down.
export function follower(el) {
  let follow = true, last = 0;
  const away = () => el.scrollHeight - el.scrollTop - el.clientHeight;
  // before the scroll itself: a word that arrives in between must not pull the list back down
  el.addEventListener("wheel", (e) => { if (e.deltaY < 0) follow = false; requestAnimationFrame(() => { if (away() < 4) follow = true; }); }, { passive: true });
  // the scroll bar, a finger, the keys. A list that got shorter also moves up, but it is still at its end
  el.addEventListener("scroll", () => { follow = el.scrollTop < last ? away() < 4 : follow || away() < 80; last = el.scrollTop; }, { passive: true });
  const down = () => { follow = true; el.scrollTop = el.scrollHeight; last = el.scrollTop; };
  return { down, keepUp: () => { if (follow) down(); } };
}

// Draws at most four times a second, however fast the words come. Every drawing goes over the whole answer and costs power,
// which on a warm laptop the model has to go without. now() draws what is still waiting.
export function painter(draw) {
  let timer = 0, last = 0;
  const now = () => {
    if (!timer) return;
    clearTimeout(timer);
    timer = 0;
    last = performance.now();
    draw();
  };
  return { soon() { timer ||= setTimeout(now, Math.max(0, last + 250 - performance.now())); }, now };
}
