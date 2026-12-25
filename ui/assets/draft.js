// The code of an open problem is saved on the server as it changes. While the connection is down it is not, and when it is back Gradio
// reloads the page, so what the editor held is kept in this tab and put back after that reload.
// A chat message that is typed but not sent is never on the server, so it is kept here too, for any reload.
const drafts = {
  hash: (text) => { let h = 0; for (const c of text.trim()) h = (Math.imul(h, 31) + c.codePointAt(0)) | 0; return h; },
  // what to keep, from what was kept and what the editor holds now: however the code got there (typed, reset, another language)
  // shortcut: remembers the last 3000 states (over ten minutes of typing without a pause); offline for longer than that, the server's code wins
  next(kept, now) {
    const same = kept && kept.attempt === now.attempt && kept.lang === now.lang;
    if (same && kept.code === now.code) return kept;
    return { ...now, seen: [...(same ? kept.seen : []), drafts.hash(now.code)].slice(-3000) };
  },
  // the kept code goes back only into its own attempt and language, and only over something this tab had before it: anything else is newer
  wins: (kept, now) => !!kept?.code.trim() && kept.attempt === now.attempt && kept.lang === now.lang && kept.code !== now.code && !!kept.seen?.includes(drafts.hash(now.code)),
  // the unsent message to put back after a reload: only in its own attempt and on its own side of the introduction, and never over something already typed
  message: (kept, now) => (kept && kept.attempt === now.attempt && !kept.intro === !now.intro && !now.text.trim() ? kept.text : ""),
};
if (typeof module !== "undefined") module.exports = drafts;
else (() => {
  const DRAFT = "draft", LOST = "draft.lost", MESSAGE = "draft.message";
  const val = (id) => document.querySelector(`#${id} textarea, #${id} input`)?.value || "";
  const send = window.fetch;
  window.fetch = (input, init) => {  // only a page that lost the server asks for app_id
    if (String(input?.url || input).endsWith("/app_id")) sessionStorage.setItem(LOST, "1");
    return send(input, init);
  };
  let kept = JSON.parse(sessionStorage.getItem(DRAFT) || "null"), restore = !!sessionStorage.getItem(LOST), tries = 120;
  setInterval(() => {
    const now = val("session_state") === "active" && { attempt: val("attempt_ref"), lang: val("code_lang"), code: val("code") };
    if (!now || !now.attempt || !now.code) { if (restore && !--tries) { restore = false; sessionStorage.removeItem(LOST); } return; }
    if (restore) {
      restore = false;
      sessionStorage.removeItem(LOST);
      if (drafts.wins(kept, now)) {
        const box = document.querySelector("#code textarea");
        box.value = now.code = kept.code;
        box.dispatchEvent(new Event("input", { bubbles: true }));
      }
    }
    const next = drafts.next(kept, now);
    if (next !== kept) sessionStorage.setItem(DRAFT, JSON.stringify(kept = next));
  }, 250);
  let unsent = JSON.parse(sessionStorage.getItem(MESSAGE) || "null"), fresh = true;
  setInterval(() => {
    const intro = !!val("intro_state"), box = document.querySelector(intro ? "#intro_answer" : "#msg textarea");  // the introduction has a field of its own (intro.js)
    const now = { attempt: val("attempt_ref"), intro, text: box?.value || "" };
    if (!box || box.disabled || !now.attempt || val("session_state") !== "active") return;
    const back = fresh && drafts.message(unsent, now);
    if (back) {  // and look again: the page empties the field once more while it is still loading
      box.value = back;
      box.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    fresh = false;
    if (unsent?.attempt === now.attempt && !unsent.intro === !intro && unsent.text === now.text) return;
    unsent = now;
    now.text ? sessionStorage.setItem(MESSAGE, JSON.stringify(now)) : sessionStorage.removeItem(MESSAGE);
  }, 250);
})();
