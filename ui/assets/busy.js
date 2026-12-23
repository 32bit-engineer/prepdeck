// Everything that says "wait". The page loader (ui/assets/first.html) covers the content until the final page is in place; a pressed control says that it is working.
// Gradio sends each event to /queue/join and reports the end of it on the /queue/data stream, so those two are watched.
(() => {
  const running = new Map(), finished = new Set(), root = document.documentElement;  // running: every event on its way -> { el: what shows its sign (or null), at }
  let clicked = null, clickedAt = 0, hideTimer = 0, lastBusy = 0, heard = 0, streams = 0;  // heard: the last word from the server

  // ---- the page loader. window.cover(ready, { word, now }), called at the click: shown after 200 ms (at once with now), for at least 300 ms, until ready(idle) is true.
  // first = the page is new here.  idle = ms since the last event ended; a page is there once its own events have ended. In HTML, data-load on a button or link does the same
  const load = document.querySelector(".load"), word = load.querySelector("span");
  let job = null, timer = 0, lost = false, since = 1, ended = 0;  // since: when the loader came up; on a fresh page that is the first paint
  // a button pressed before the loader came up (a plan being written for a minute) is not what this page waits for
  const counts = (r) => !(r.el && job && r.at < job.at);
  const idleFor = () => ([...running.values()].some(counts) ? 0 : performance.now() - lastBusy);
  // The last resort, for an event whose end was missed: every request was answered, the server has been silent for 8 s, and by all other signs the page is there.
  const silent = (now) => now - heard > 8000 && [...running.keys()].every((k) => typeof k === "string") && job.ready(Infinity) && !!document.querySelector("#main_tabs")
    && ![...document.querySelectorAll("#main_tabs .failed")].some((x) => x.offsetParent);
  const show = () => { if (!load.hasAttribute("data-on")) since = performance.now(); job.shown = since; load.dataset.on = ""; };
  const tick = () => {
    if (!document.body.hasAttribute("data-view")) lastBusy = performance.now();  // the app itself is still on its way
    const now = performance.now(), age = now - job.at, idle = idleFor();
    // an event that failed never makes the page ready: after four idle seconds show what there is (thirty while the editor is being downloaded: the plain text box is there meanwhile)
    if ((age >= 200 || (job.first && ended > job.at)) && (job.ready(idle) || idle > (window.editorComing() ? 30000 : 4000) || silent(now)) && (!job.shown || now - job.shown >= 300)) { if (lost) window.pageFailed(job.first); window.uncover(); return; }  // Gradio sends nothing more once it was cut off
    if (!job.shown && age >= 200) show();
    word.textContent = age > 10000 && job.word === "Loading" ? "Still working on it" : job.word;
    timer = setTimeout(tick, 30);
  };
  window.cover = (ready = (idle) => idle > 80, { word: text = "Loading", now = false, first = false } = {}) => {
    clearTimeout(timer);
    document.querySelectorAll(".page-failed").forEach((x) => x.remove());
    job = { ready, first, word: text, at: performance.now(), shown: 0 };
    lastBusy = performance.now();
    load.toggleAttribute("data-say", text !== "Loading");
    // a page being built for the first time stays covered from the start, but only a slow one shows the bars
    load.toggleAttribute("data-blank", first);
    if (now || load.hasAttribute("data-on")) show();
    tick();
  };
  // a page whose first request failed says so where its contents would be
  window.pageFailed = (first = false) => {
    const page = [...document.querySelectorAll("#main_tabs > .tabitem")].find((t) => t.offsetParent);
    if (!page || page.querySelector(".page-failed") || [...page.querySelectorAll(".failed")].some((x) => x.offsetParent) || (!first && page.innerText.length > 300)) return;  // what was loaded before is still good
    page.insertAdjacentHTML("beforeend", `<div class="page page-failed"${first ? " data-first" : ""}><div class="empty"><b aria-hidden="true"><i></i><i></i><i></i></b><h3>This page could not be loaded</h3><p>Your work is safe.</p><button type="button" class="primary">Try again</button></div></div>`);
    page.querySelector(".page-failed button").onclick = () => location.reload();
  };
  // turning a page starts at its top
  document.addEventListener("click", (e) => {
    const pager = e.target.closest?.(".pager button")?.closest(".pager");
    if (pager && e.isTrusted) document.addEventListener("app:idle", () => { const r = pager.parentElement.getBoundingClientRect(); if (r.top < 0) window.scrollBy(0, r.top - 16); }, { once: true });
    const clear = e.target.closest?.("[data-clear]"), box = clear && document.querySelector(`#${clear.dataset.clear} :is(input, textarea)`);
    if (box) { box.value = ""; box.dispatchEvent(new Event("input", { bubbles: true })); box.focus(); }
  });
  window.uncover = () => { clearTimeout(timer); job = null; delete load.dataset.on; delete load.dataset.blank; };

  // ---- the pressed control says it is working once its event takes 300 ms, until the event and those that follow from it have ended.
  // A button takes a word or, without one that fits, the bars; a tab or the language menu puts the bars over what it fills.
  const WORDS = { run: "Running", submit: "Submitting", compile: "Compiling", save: "Saving", share: "Sharing", test: "Testing", delete: "Deleting", remove: "Removing", refresh: "Refreshing", generate: "Working", reset: "Resetting", show: "Loading", follow: "Saving", unfollow: "Saving", create: "Creating", get: "Reading", import: "Importing",
    draft: "Drafting", review: "Reviewing", update: "Updating", rewrite: "Rewriting", find: "Reading", end: "Ending", change: "Uploading", upload: "Uploading" };
  const PLACES = { lang_select: "#ide_shell", community_tab: "#community_tab" };
  const signs = new Map();  // control -> { n: its running events, on, timer }
  const isPlace = (el) => !el.matches("button, label");
  const console_ = () => {  // a new result is on its way: the old one steps back
    const result = document.getElementById("run_view");
    if (result) wait(result, [...signs].some(([el, s]) => s.on && el.closest("#panel_console")));
  };
  const wait = (el, on) => {
    el.toggleAttribute("data-wait", on);
    const bars = el.querySelector(":scope > .bars");
    if (on && !bars) el.insertAdjacentHTML("beforeend", '<b class="bars" aria-hidden="true"><i></i><i></i><i></i></b>');
    else if (!on) bars?.remove();
  };
  const sign = (el, on) => {
    if (isPlace(el)) return wait(el, on);
    if (on) {
      el.setAttribute("aria-busy", "true");
      el.dataset.busy = WORDS[el.textContent.trim().split(/\s/)[0].toLowerCase()] || "";
      el.toggleAttribute("data-beside", !el.dataset.busy && (el.offsetHeight > 56 || !el.matches("label") && ["left", "start"].includes(getComputedStyle(el).textAlign)));  // a card keeps its contents
    } else ["aria-busy", "data-busy", "data-beside"].forEach((a) => el.removeAttribute(a));
    console_();
  };
  const begin = (key, el) => {
    const now = heard = performance.now();
    if (el && !signs.has(el)) signs.set(el, { n: 0, at: now });
    const s = signs.get(el), r = { el, at: s ? s.at : now };
    running.set(key, r);
    if (counts(r)) lastBusy = now;
    clearTimeout(hideTimer);
    if (!el) return;
    s.n++;
    clearTimeout(s.timer);
    if (!s.on) s.timer = setTimeout(() => { s.on = true; sign(el, true); }, 300);
  };
  const end = (key) => {
    if (!running.has(key)) return;
    const r = running.get(key), el = r.el, s = signs.get(el);
    running.delete(key);
    heard = performance.now();
    if (counts(r)) lastBusy = heard;
    if (s && !--s.n) {  // chained events leave short gaps between them
      clearTimeout(s.timer);
      if (s.on) s.timer = setTimeout(() => { signs.delete(el); sign(el, false); }, 350);
      else signs.delete(el);
    }
    clearTimeout(hideTimer);
    if (!running.size) hideTimer = setTimeout(() => document.dispatchEvent(new Event("app:idle")), 350);
  };
  // Whose event is this? What was just pressed; one that follows from another (.then) belongs to the same button.
  const owners = new Map();  // Gradio's id of the control -> the button
  const ownerOf = (body) => {
    let m; try { m = JSON.parse(body); } catch { return null; }
    const { dependencies = [], components = [] } = window.gradio_config || {};
    const event = dependencies.find((d) => d.id === m.fn_index)?.targets.find((t) => t[0] === m.trigger_id)?.[1];
    if (!event) return owners.get(m.trigger_id) || null;
    if (!["click", "select", "input", "submit", "upload"].includes(event)) return null;  // it was not started by hand
    owners.delete(m.trigger_id);
    const place = PLACES[components.find((c) => c.id === m.trigger_id)?.props?.elem_id];
    if (place) return document.querySelector(place);
    const el = clicked && Date.now() - clickedAt < 1500 ? clicked : null;
    clicked = null;
    if (el) owners.set(m.trigger_id, el);
    return el;
  };
  const note = (line) => {
    if (!line.startsWith("data:")) return;
    let m; try { m = JSON.parse(line.slice(5)); } catch { return; }
    if (m.msg !== "heartbeat") heard = performance.now();
    if (m.msg === "process_completed" && m.event_id) {
      ended = performance.now();
      if (running.has(m.event_id)) end(m.event_id); else finished.add(m.event_id);
    }
  };
  const watch = async (body) => {
    const reader = body.getReader(), decoder = new TextDecoder();
    let text = "";
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        text += decoder.decode(value, { stream: true });
        const lines = text.split("\n");
        text = lines.pop();
        lines.forEach(note);
      }
    } catch { /* stream aborted */ }
    // The stream closes once nothing is left to run. `finished` stays: the answer to a request may come after its end was told here, and it must not wait for that again.
    if (!--streams) [...running.keys()].filter((k) => typeof k === "string").forEach(end);
  };

  const send = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input.url || String(input);
    if (url.includes("/queue/join") && window.quietNext) window.quietNext = false;  // a voice call talking to the server: not something to wait for
    else if (url.includes("/queue/join")) {
      const key = {}, el = ownerOf(init?.body);
      begin(key, el);
      try {
        const res = await send(input, init);
        lost = false;
        if (res.ok) {
          const id = (await res.clone().json().catch(() => ({}))).event_id;
          if (id && !finished.delete(id)) begin(id, el);
        } else if (res.status >= 500) {  // the server broke down: said in words, and Gradio would show the parser's complaint
          if (job && location.hash !== "#session") { window.pageFailed(job.first); window.uncover(); }
          const json = (res.headers.get("content-type") || "").includes("json");
          return json ? res : new Response(JSON.stringify({ detail: "Something went wrong. Try again." }), { status: res.status, headers: { "Content-Type": "application/json" } });
        }
        return res;
      } catch (e) {  // the server was not reached: Gradio's own .failure does not run for that
        lost = true;
        if (job && location.hash === "#session") window.openFailed();
        else if (job) window.pageFailed(job.first);
        throw e;
      } finally { end(key); }
    }
    const el = url.includes("/run/predict") && ownerOf(init?.body);  // an event outside the queue: only the pressed control waits for it
    if (el) { const key = {}; begin(key, el); try { return await send(input, init); } finally { end(key); } }
    if (/\/(upload|plan\/import)(\?|$)/.test(url)) {  // the file itself; the event that uses it comes after
      const key = {}, el = clicked;
      begin(key, el);
      try { return await send(input, init); } finally { end(key); if (el) { clicked = el; clickedAt = Date.now(); } }
    }
    if (!url.includes("/queue/data")) return send(input, init);
    streams++;
    const res = await send(input, init).catch((e) => { streams--; throw e; });
    if (res.ok && res.body) watch(res.clone().body); else streams--;
    return res;
  };

  document.addEventListener("click", (e) => {
    const b = e.target.closest?.("button, label:has(> input[type=radio])");
    // pressed by hand, or for you: a keyboard answer in the quiz, the clock that ends the interview
    if (!b || !(e.isTrusted || window.sure === b || b.matches("[data-bridge], #end_btn")) || b.closest(".tab-container") || b.matches(".light, .icon-btn, #nav_toggle, .pf-fill, #format_btn, .case-x, .case-plus, .case-pick")) return;
    clicked = b.id === "send_btn" ? null : b; clickedAt = Date.now();  // the bars in the chat are the sign of a message
  }, true);
  document.addEventListener("click", (e) => { if (e.isTrusted && e.target.closest?.("[data-load]") && !e.metaKey && !e.ctrlKey && !e.shiftKey) window.cover(); });
  document.addEventListener("change", (e) => {
    if (e.target.type === "file") { clicked = e.target.closest("label") || e.target.parentElement.querySelector(":scope > button"); clickedAt = Date.now(); }
  }, true);

  // ---- toasts: the same message is shown once, XP pop-ups sit below them, and what belongs to the last page leaves with it
  let height = 0, newest = 0;
  // Gradio closes a box when the time of its first message is over: the close waits until the newest has had its time as well
  const later = window.setTimeout;
  window.setTimeout = (fn, ms, ...rest) => {
    if (!(ms >= 1000 && /\.onclose\b/.test(fn))) return later(fn, ms, ...rest);
    const close = () => { const left = newest + ms - Date.now(); left > 50 ? later(close, left) : fn(); };
    return later(close, ms);
  };
  const toasts = () => {
    const wrap = document.querySelector(".toast-wrap"), now = Date.now();
    if (wrap && !wrap.dataset.seen) { wrap.dataset.seen = "1"; new MutationObserver(toasts).observe(wrap, { childList: true, subtree: true }); }  // before it is painted, so a repeat never flashes
    wrap?.querySelectorAll(".toast-body").forEach((t) => {
      const seen = new Set();
      t.querySelectorAll(".toast-message-item").forEach((m) => { if (!m.dataset.at) m.dataset.at = t.dataset.at = newest = now; const text = m.textContent.trim(); m.classList.toggle("again", seen.has(text)); seen.add(text); });
    });
    const h = wrap?.offsetHeight ? wrap.offsetHeight + 8 : 0;
    if (h !== height) root.style.setProperty("--toasts", (height = h) + "px");
  };
  setInterval(toasts, 150);
  window.clearToasts = () => document.querySelectorAll(".toast-body").forEach((t) => { if (Date.now() - (t.dataset.at || Date.now()) > 1000) t.querySelector(".toast-close")?.click(); });
})();
