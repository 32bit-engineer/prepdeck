// LeetCode-style workspace: drag the gutters to resize, drag a panel's title bar onto another panel to swap them.
(() => {
  const PANELS = ["panel_problem", "panel_code", "panel_console", "panel_chat"];
  const DEFAULT = { slots: { panel_problem: "a", panel_code: "b", panel_console: "c", panel_chat: "d" }, c1: 27, c2: 25, r1: 58 };
  let state = structuredClone(DEFAULT);
  try {
    const saved = JSON.parse(localStorage.getItem("layout"));
    if (saved && PANELS.map((p) => saved.slots[p]).sort().join() === "a,b,c,d") state = { ...state, ...saved };
  } catch {}
  state.min = state.min || {}; state.closed = state.closed || {};
  const save = () => localStorage.setItem("layout", JSON.stringify(state));
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const shown = (id) => { const e = document.getElementById(id); return !!e && getComputedStyle(e).display !== "none"; };

  function apply(ide) {
    const slots = { ...state.slots }, console_ = shown("panel_console");
    if (!console_) {  // no tests panel (HLD etc): whoever sits in c takes its slot, and b gets the full height
      const inC = PANELS.find((p) => slots[p] === "c");
      [slots[inC], slots.panel_console] = [slots.panel_console, "c"];
    }
    ide.toggleAttribute("data-noconsole", !console_);
    const full = PANELS.includes(state.full) && shown(state.full) ? state.full : null;
    ide.toggleAttribute("data-full", !!full);
    // a minimized or closed panel shrinks to its title bar, and the neighbouring panels take the space
    const size = { c1: state.c1 + "%", c2: state.c2 + "%", r1: state.r1 + "%" }, bar = "2.5rem";
    for (const p of PANELS) {
      const e = document.getElementById(p);
      if (!e) continue;
      if (e.dataset.slot !== slots[p]) e.dataset.slot = slots[p];
      const closed = !!state.closed[p], collapsed = (closed || !!state.min[p]) && !full, column = slots[p] === "a" || slots[p] === "d";
      e.classList.toggle("is-full", p === full);
      e.classList.toggle("closed", closed && !full);
      e.classList.toggle("minimized", collapsed);
      e.classList.toggle("minimized-column", collapsed && column);
      e.dataset.title ||= e.querySelector(".panel-title")?.textContent.trim() || "";
      if (collapsed) {
        if (slots[p] === "a") size.c1 = bar;
        else if (slots[p] === "d") size.c2 = bar;
        else if (console_) size.r1 = slots[p] === "b" ? bar : (size.r1 === bar ? size.r1 : `calc(100% - ${bar} - 6px)`);
      }
      const lights = e.querySelector(".lights");
      if (lights) {
        lights.querySelector(".min")?.setAttribute("aria-pressed", String(!!state.min[p]));
        lights.querySelector(".full")?.setAttribute("aria-pressed", String(p === full));
      }
    }
    for (const k in size) ide.style.setProperty("--" + k, size[k]);
  }

  // red closes (click the empty panel to bring it back), yellow folds it to its title bar, green fills the workspace
  document.addEventListener("click", (e) => {
    const closedPanel = e.target.closest?.("#ide > .closed");
    const light = e.target.closest?.(".light");
    const id = (light || closedPanel)?.closest("#ide > [data-slot]")?.id;
    if (!id) return;
    if (!light) state.closed[id] = false;
    else if (light.classList.contains("close")) state.closed[id] = true;
    else if (light.classList.contains("min")) state.min[id] = !state.min[id];
    else state.full = state.full === id ? null : id;
    apply(document.getElementById("ide"));
    save();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.full) { state.full = null; apply(document.getElementById("ide")); save(); }
  });

  function gutter(ide, name, label, move) {
    const g = document.createElement("div");
    g.className = "gutter gutter-" + name;
    g.tabIndex = 0;
    g.setAttribute("role", "separator");
    g.setAttribute("aria-label", label);
    g.onpointerdown = (e) => { g.setPointerCapture(e.pointerId); document.body.classList.add("dragging"); e.preventDefault(); };
    g.onpointermove = (e) => {
      if (!g.hasPointerCapture(e.pointerId)) return;
      const r = ide.getBoundingClientRect();
      move(((e.clientX - r.left) / r.width) * 100, ((e.clientY - r.top) / r.height) * 100);
      apply(ide);
    };
    g.onlostpointercapture = () => { document.body.classList.remove("dragging"); save(); };
    g.ondblclick = () => { Object.assign(state, { c1: DEFAULT.c1, c2: DEFAULT.c2, r1: DEFAULT.r1 }); apply(ide); save(); };
    g.onkeydown = (e) => {
      const d = { ArrowLeft: [-2, 0], ArrowRight: [2, 0], ArrowUp: [0, -2], ArrowDown: [0, 2] }[e.key];
      if (!d) return;
      e.preventDefault();
      const now = { x: [state.c1, 0], y: [100 - state.c2, 0], s: [0, state.r1] }[name];
      move(now[0] + d[0], now[1] + d[1]); apply(ide); save();
    };
    ide.appendChild(g);
  }

  let dragged = null;
  const panelAt = (e) => document.elementFromPoint(e.clientX, e.clientY)?.closest("#ide > [data-slot]");
  document.addEventListener("pointerdown", (e) => {
    const head = e.target.closest?.("#ide .panel-head");
    if (!head || e.button || e.target.closest("button")) return;
    dragged = head.closest("#ide > [data-slot]");
    dragged.classList.add("panel-dragged");
    document.body.classList.add("dragging");
    e.preventDefault();
  });
  document.addEventListener("pointermove", (e) => {
    if (!dragged) return;
    const over = panelAt(e);
    document.querySelectorAll(".panel-target").forEach((p) => p !== over && p.classList.remove("panel-target"));
    if (over && over !== dragged) over.classList.add("panel-target");
  });
  const drop = (e) => {
    if (!dragged) return;
    const over = e.type === "pointerup" && panelAt(e);
    if (over && over !== dragged) {
      const s = state.slots;
      [s[dragged.id], s[over.id]] = [s[over.id], s[dragged.id]];
      apply(document.getElementById("ide"));
      save();
    }
    document.querySelectorAll(".panel-target, .panel-dragged").forEach((p) => p.classList.remove("panel-target", "panel-dragged"));
    document.body.classList.remove("dragging");
    dragged = null;
  };
  document.addEventListener("pointerup", drop);
  document.addEventListener("pointercancel", drop);

  // gradio 4 submits a multi-line textbox on Shift+Enter; we want the opposite
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.isComposing || !e.target.matches?.("#msg textarea")) return;
    e.stopPropagation();
    if (!e.shiftKey) { e.preventDefault(); document.getElementById("send_btn")?.click(); }
  }, true);

  // Save and exit / End the interview sit at the right end of the Code panel's title bar instead of a row of their own.
  const placeBar = () => {
    const bar = document.getElementById("session_bar"), head = document.querySelector("#panel_code .panel-head");
    if (!bar || !head) return;
    const r = head.getBoundingClientRect(), shown = r.width > 0 && getComputedStyle(head.closest("#ide") || head).display !== "none";
    bar.classList.toggle("in-head", shown);
    if (!shown) return;
    bar.style.top = Math.round(r.top + (r.height - 32) / 2) + "px";
    bar.style.right = Math.round(window.innerWidth - r.right + 34) + "px";
    bar.style.visibility = r.bottom < 0 || r.top > window.innerHeight ? "hidden" : "";  // not floating over other content once its title bar has scrolled away
  };
  // The bar is fixed to the window, so it has to follow every scroll and resize, not wait for the timer (it lagged and slid along the page).
  let queued = false;
  const follow = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; placeBar(); }); } };
  addEventListener("scroll", follow, { capture: true, passive: true });
  addEventListener("resize", follow);
  setInterval(placeBar, 200);
  setInterval(() => {
    const ide = document.getElementById("ide");
    if (!ide) return;
    for (const [id, tip] of [["format_btn", "Format code"], ["reset_btn", "Reset code"]]) {
      const b = document.getElementById(id);
      if (b && !b.title) b.title = tip;
    }
    if (!ide.querySelector(".gutter")) {
      gutter(ide, "x", "Resize left column", (x) => { state.c1 = clamp(x, 15, 85 - state.c2); });
      gutter(ide, "y", "Resize right column", (x) => { state.c2 = clamp(100 - x, 15, 85 - state.c1); });
      gutter(ide, "s", "Resize code and tests", (x, y) => { state.r1 = clamp(y, 20, 85); });
    }
    apply(ide);
  }, 250);
})();

// Collapsible sidebar. On narrow screens it is already icons only (see style.css).
(() => {
  const root = document.documentElement;
  const b = document.createElement("button");
  b.type = "button";
  b.id = "nav_toggle";
  b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/></svg>';
  const set = (collapsed) => {
    root.toggleAttribute("data-nav-collapsed", collapsed);
    b.title = collapsed ? "Expand sidebar" : "Collapse sidebar";
    b.setAttribute("aria-label", b.title);
    b.setAttribute("aria-expanded", String(!collapsed));
    localStorage.setItem("navCollapsed", collapsed ? "1" : "");
  };
  b.onclick = () => set(!root.hasAttribute("data-nav-collapsed"));
  set(localStorage.getItem("navCollapsed") === "1");
  const wait = setInterval(() => {
    const nav = document.querySelector("#main_tabs > .tab-nav");
    if (!nav) return;
    clearInterval(wait);
    nav.querySelectorAll("button").forEach((t) => { t.title = t.textContent.trim(); });
    document.body.appendChild(b);
  }, 100);
})();
