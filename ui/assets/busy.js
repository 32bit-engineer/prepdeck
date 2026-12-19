// Loading feedback for every action: a bar across the top while the server is working, and a spinner on the button that was clicked.
// Gradio sends each event to /queue/join and reports the end of it on the /queue/data stream, so those two are watched.
(() => {
  const pending = new Set(), finished = new Set();
  let joining = 0, clicked = null, clickedAt = 0, button = null, showTimer = 0, hideTimer = 0, bar = null, quiet = false;
  // Sending a chat message is quiet: the typing bubble in the chat is its only loader, so no top bar and no spinner on Send until the chat is idle again.
  const hush = () => { quiet = true; setTimeout(() => { if (!joining && !pending.size) quiet = false; }, 1500); };

  const paint = (on) => {
    if (!bar) { bar = Object.assign(document.createElement("div"), { id: "busy_bar" }); bar.setAttribute("aria-hidden", "true"); document.body.appendChild(bar); }
    bar.classList.toggle("on", on);
    document.querySelectorAll(".is-busy").forEach((b) => { if (!on || b !== button) { b.classList.remove("is-busy"); b.removeAttribute("aria-busy"); } });
    if (on && button?.isConnected) { button.classList.add("is-busy"); button.setAttribute("aria-busy", "true"); }
    if (!on) button = null;
  };
  const sync = () => {
    if (joining || pending.size) {
      clearTimeout(hideTimer); hideTimer = 0;
      if (!showTimer) showTimer = setTimeout(() => { if ((joining || pending.size) && !quiet) paint(true); }, 120);
    } else if (!hideTimer) {  // chained events leave short gaps between them
      hideTimer = setTimeout(() => { hideTimer = 0; clearTimeout(showTimer); showTimer = 0; paint(false); quiet = false; document.dispatchEvent(new Event("app:idle")); }, 350);
    }
  };
  const note = (line) => {
    if (!line.startsWith("data:")) return;
    let m; try { m = JSON.parse(line.slice(5)); } catch { return; }
    if (m.msg === "process_completed" && m.event_id) {
      if (!pending.delete(m.event_id)) finished.add(m.event_id);
      sync();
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
    pending.clear(); finished.clear(); sync();  // the stream closes once nothing is left to run
  };

  const send = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = typeof input === "string" ? input : input.url || String(input);
    if (url.includes("/queue/join")) {
      if (clicked && Date.now() - clickedAt < 1500) { button = clicked; clicked = null; }
      joining++; sync();
      try {
        const res = await send(input, init);
        if (res.ok) {
          const id = (await res.clone().json().catch(() => ({}))).event_id;
          if (id && !finished.delete(id)) pending.add(id);
        }
        return res;
      } finally { joining--; sync(); }
    }
    const res = await send(input, init);
    if (url.includes("/queue/data") && res.ok && res.body) watch(res.clone().body);
    return res;
  };

  document.addEventListener("click", (e) => {
    const b = e.target.closest?.("button");
    if (!b || !e.isTrusted || b.closest(".tab-nav") || b.matches(".light, #nav_toggle, .pf-fill, #format_btn, .case-x, .case-plus, .case-pick")) return;
    clicked = b; clickedAt = Date.now();
    if (b.id === "send_btn") hush();
  }, true);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && e.target.closest?.("#msg")) { clicked = document.getElementById("send_btn"); clickedAt = Date.now(); hush(); }
  }, true);
})();
