// Graded interviews, only when the candidate agreed on the start page: count leaving the window, big pastes and leaving full screen, and say so kindly.
// Only a kind and a number are sent (api/integrity.py). What was pasted never leaves this page, and nothing here can end an interview.
(() => {
  const val = (id) => document.querySelector(`#${id} textarea`)?.value || "";
  const PASTE = 200, SHORT = 3;  // characters; seconds: a permission question of the browser is not leaving
  let attempt = "", on = false, left = 0, copied = "", told = 0, full = false;
  const running = () => on && val("attempt_ref") === attempt && val("session_state") === "active" && location.hash === "#session";
  const send = (kind, amount) => fetch("/integrity", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ attempt, kind, amount }) })
    .then((r) => { if (r.status === 409) on = false; }).catch(() => {});

  const note = document.createElement("div");
  note.id = "conduct_note";
  note.setAttribute("role", "status");
  let hide = 0;
  const say = (text) => {
    if (Date.now() - told < 60000) return;  // a reminder, not a nag
    told = Date.now();
    note.textContent = text;
    clearTimeout(hide);
    hide = setTimeout(() => { note.textContent = ""; }, 8000);
  };

  const check = () => {
    const here = !document.hidden && document.hasFocus();  // still true when a frame of this page, such as the diagram, has the focus
    if (!here) { if (!left && running()) left = Date.now(); return; }
    const away = left && Math.round((Date.now() - left) / 1000);
    left = 0;
    if (away < SHORT || !running()) return;
    send("away", away);
    say("Welcome back. Leaving the window is noted, and that is all. In a live interview, say what you are looking up.");
  };
  for (const e of ["blur", "focus"]) addEventListener(e, () => setTimeout(check));
  document.addEventListener("visibilitychange", check);

  addEventListener("copy", (e) => { copied = e.clipboardData?.getData("text/plain") || String(getSelection()); });
  addEventListener("cut", (e) => { copied = e.clipboardData?.getData("text/plain") || String(getSelection()); });
  const plain = (s) => s.replace(/\s+/g, " ").trim();
  document.addEventListener("paste", (e) => {
    const text = e.clipboardData?.getData("text/plain") || "";
    if (text.length < PASTE || plain(text) === plain(copied) || !running()) return;  // moving your own code around is not a paste
    send("paste", text.length);
    say("That was a large paste. It is fine if you can explain every line of it.");
  }, true);

  const button = document.createElement("button");
  button.type = "button";
  button.id = "full_btn";
  button.className = "icon-btn";
  button.title = "Full screen";
  button.setAttribute("aria-label", "Full screen");
  button.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>';
  button.onclick = () => document.documentElement.requestFullscreen().catch(() => {});
  document.addEventListener("fullscreenchange", () => {
    const was = full;
    full = !!document.fullscreenElement;
    if (!was || full || !running()) return;
    send("fullscreen", 1);
    say("You left full screen. The button at the top brings it back, if you want it.");
  });

  setInterval(async () => {
    if (!note.isConnected) document.body.appendChild(note);
    const now = val("session_state") === "active" && val("session_mode") === "interview" && !val("intro_state") ? val("attempt_ref") : "";  // it counts from the end of the introduction
    const head = document.getElementById("session_head");
    if (head && !button.isConnected) (head.querySelector("#interview_timer")?.parentNode || head).appendChild(button);
    button.hidden = !running() || !document.fullscreenEnabled || !!document.fullscreenElement;
    if (now === attempt) return;
    attempt = now;
    on = false;
    left = 0;
    if (!now) { if (document.fullscreenElement && val("session_state") !== "starting") document.exitFullscreen(); return; }
    on = !!(await fetch("/integrity?attempt=" + encodeURIComponent(now)).then((r) => r.json()).catch(() => ({}))).on;
  }, 500);
})();
