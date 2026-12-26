// The workspace: drag the gutters to resize, drag a panel's title bar onto another panel to swap them, expand one over the others. Up to 900 px one panel is shown at a time.
(() => {
  const PANELS = ["panel_problem", "panel_code", "panel_console", "panel_chat"];
  const DEFAULT = { slots: { panel_problem: "a", panel_code: "b", panel_console: "c", panel_chat: "d" }, c1: 31, c2: 24, r1: 58 };
  let state = structuredClone(DEFAULT);
  try {
    const saved = JSON.parse(localStorage.getItem("layout"));
    if (saved && PANELS.map((p) => saved.slots[p]).sort().join() === "a,b,c,d") state = { ...state, ...saved };
  } catch {}
  state.full = null; delete state.min; delete state.closed;
  let show = "problem", attempt = "";
  const save = () => localStorage.setItem("layout", JSON.stringify(state));
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const shown = (id) => { const e = document.getElementById(id); return !!e && !e.classList.contains("off"); };

  function apply(ide) {
    const slots = { ...state.slots }, console_ = shown("panel_console");
    if (!console_) {  // no tests panel (HLD etc): whoever sits in c takes its slot, and b gets the full height
      const inC = PANELS.find((p) => slots[p] === "c");
      [slots[inC], slots.panel_console] = [slots.panel_console, "c"];
    }
    ide.toggleAttribute("data-noconsole", !console_);
    const full = PANELS.includes(state.full) && shown(state.full) ? state.full : null;
    ide.toggleAttribute("data-full", !!full);
    for (const p of PANELS) {
      const e = document.getElementById(p);
      if (!e) continue;
      if (e.dataset.slot !== slots[p]) e.dataset.slot = slots[p];
      e.classList.toggle("is-full", p === full);
      const b = e.querySelector(".expand");
      if (b && b.getAttribute("aria-pressed") !== String(p === full)) {
        b.setAttribute("aria-pressed", String(p === full));
        b.title = (p === full ? "Shrink " : "Expand ") + (e.querySelector(".panel-title")?.textContent || "");
        b.setAttribute("aria-label", b.title);
      }
    }
    // The code never gets narrower than its toolbar, whatever was dragged or saved on a wider screen.
    const w = ide.clientWidth, least = w < 1100 ? 200 : 240, middle = 360, text = w > 920 && w < 1100 ? 356 : least;  // 356: the four tabs of the problem side by side
    const first = ide.querySelector(".handed-in") ? Math.max(state.c1, 48) : state.c1;  // a review is about the changes in the first column, not about notes
    let c1 = Math.max(text, (first * w) / 100), c2 = Math.max(least, (state.c2 * w) / 100);
    const over = c1 + c2 + 12 + middle - w;
    if (over > 0 && w) { const a = c1 - text, d = c2 - least; if (a + d) { c1 -= (over * a) / (a + d); c2 -= (over * d) / (a + d); } }
    for (const [k, v] of [["--c1", c1 + "px"], ["--c2", c2 + "px"], ["--r1", state.r1 + "%"]]) if (w && ide.style.getPropertyValue(k) !== v) ide.style.setProperty(k, v);
    // one panel at a time: a new problem starts with its text
    const now = document.querySelector("#attempt_ref textarea")?.value || "";
    if (now !== attempt) { attempt = now; show = "problem"; }
    if (!console_ && show === "console") show = "code";
    if (ide.dataset.show !== show) ide.dataset.show = show;
    document.querySelectorAll("#panel_tabs button").forEach((b) => {
      b.setAttribute("aria-selected", String(b.dataset.show === show));
      if (b.dataset.show === "console") b.hidden = !console_;
      if (b.dataset.show === "code") b.textContent = document.querySelector("#panel_code .panel-title")?.textContent || "Code";
    });
    const head = document.getElementById("session_name"), name = document.querySelector("#intro_state textarea")?.value ? "Introduction" : (document.querySelector("#problem_description :is(h1, h2)") || document.querySelector("#problem_meta .kind"))?.textContent.trim() || "";
    if (head && head.textContent !== name) head.textContent = name;
  }

  const ideOf = () => document.getElementById("ide");
  const showPanel = (k) => { show = k; if (ideOf()) apply(ideOf()); };
  document.addEventListener("click", (e) => {
    const tab = e.target.closest?.("#panel_tabs button");
    if (tab) return showPanel(tab.dataset.show);
    if (e.target.closest?.("#run_bar button, #debug_btn")) showPanel("console");
    if (e.target.closest?.("#session_back")) {  // the same as Save and exit; an interview goes on, and its page shows the way back
      const exit = document.getElementById("exit_btn");
      if (exit?.offsetParent || (exit && document.body.hasAttribute("data-practice"))) exit.click(); else window.goBack();
      return;
    }
    const id = e.target.closest?.(".expand")?.closest("#ide > [data-slot]")?.id;
    if (id) { state.full = state.full === id ? null : id; apply(ideOf()); }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.full) { state.full = null; apply(ideOf()); }
    const tab = e.target.closest?.("#panel_tabs button"), step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (tab && step) { const all = [...tab.parentNode.children].filter((b) => !b.hidden), to = all[(all.indexOf(tab) + step + all.length) % all.length]; to.focus(); showPanel(to.dataset.show); }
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
      const w = ide.clientWidth, at = (k) => (parseFloat(ide.style.getPropertyValue(k)) / w) * 100;
      const now = { x: [at("--c1"), 0], y: [100 - at("--c2"), 0], s: [0, state.r1] }[name];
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

  setInterval(() => {
    const ide = document.getElementById("ide");
    if (!ide) return;
    for (const [id, tip] of [["format_btn", "Format code"], ["reset_btn", "Reset code"]]) {
      const b = document.getElementById(id);
      if (b && !b.title) b.title = tip;
    }
    if (!ide.querySelector(".gutter")) {
      gutter(ide, "x", "Resize left column", (x) => { state.c1 = clamp(x, 10, 80 - state.c2); });
      gutter(ide, "y", "Resize right column", (x) => { state.c2 = clamp(100 - x, 10, 80 - state.c1); });
      gutter(ide, "s", "Resize code and tests", (x, y) => { state.r1 = clamp(y, 20, 85); });
      new ResizeObserver(() => apply(ide)).observe(ide);  // also fires when the workspace is shown, before it is painted
    }
    if (ide.offsetParent) apply(ide);
  }, 250);
  addEventListener("resize", () => ideOf() && apply(ideOf()));
})();

// New interview: the bar says what is chosen, and Resume opens the place to attach one.
(() => {
  const pick = (id) => document.querySelector(`#${id} label.selected`)?.textContent.trim() || "";
  let type = "";
  setInterval(() => {
    const out = document.getElementById("iv_summary");
    if (!out?.offsetParent) return;
    const kind = pick("interview_type_select"), level = pick("difficulty_select"), count = pick("count_select").match(/\d( to \d)?/)?.[0] || "1", topics = [...document.querySelectorAll("#topic_select .token span")].map((t) => t.textContent.trim()).filter((t) => t && t !== "Random");
    const grill = document.getElementById("grill_box"), fits = ["Surprise me", "Coding", "System design"].includes(kind) || (kind === "Low-level design" && !document.querySelector("#timed input")?.checked);  // a timed LLD assistant asks nothing
    grill?.toggleAttribute("hidden", !fits);
    const grillOn = fits && grill?.querySelector("#grill input")?.checked;
    const text = [kind, `${count} problem${count === "1" ? "" : "s"}`, level === "Random" ? "any difficulty" : level, topics.length > 2 ? `${topics.length} topics` : topics.join(" and ") || "any topic", document.querySelector("#timed input")?.checked && `${document.querySelector("#minutes input[type=number]")?.value || 45} minutes`, grillOn && `${pick("grill_level").split(" ")[0]} grilling`].filter(Boolean).join(", ");
    const said = kind === "Build with AI" ? [kind, document.querySelector("#ade_role textarea, #ade_role input")?.value.trim() || "Software Engineer", "warmup and build round"].join(", ") : text;
    if (out.textContent !== said) out.textContent = said;
    document.querySelectorAll(".tip[data-for]").forEach((t) => document.querySelector(`${t.dataset.for} input`)?.setAttribute("aria-describedby", t.id));
    const resume = document.getElementById("iv_resume"), head = resume?.querySelector("button.label-wrap");
    resume?.toggleAttribute("hidden", !["Resume", "Build with AI"].includes(kind));
    if (kind !== type) { type = kind; if (kind === "Resume" && head && !head.classList.contains("open")) head.click(); }
  }, 250);
  // typing in a list that filters replaces the chosen value instead of adding to it
  document.addEventListener("focusin", (e) => { if (e.target.matches?.('input[role="listbox"], input[role="combobox"]') && !e.target.readOnly) setTimeout(() => e.target.select()); });
})();

// A tip (utils/ui.py): more about a control while it is pointed at, focused with the keyboard or tapped. It can be pointed at itself, and Escape closes it.
(() => {
  let open = null, timer = 0;
  const hide = () => { clearTimeout(timer); if (open?.isConnected && open.matches(":popover-open")) open.hidePopover(); open = null; };
  const find = (el) => { const tip = [...document.querySelectorAll(".tip[data-for]")].find((t) => el.closest?.(t.dataset.for)); return tip && [tip, el.closest(tip.dataset.for)]; };
  const show = (tip, at) => {
    clearTimeout(timer);
    if (open === tip) return;
    hide();
    if (!at.isConnected || !tip.isConnected) return;
    open = tip;
    tip.showPopover();
    const r = at.getBoundingClientRect(), w = tip.offsetWidth, h = tip.offsetHeight, under = r.bottom + 8;
    const beside = h > 160 && r.right + w + 28 < innerWidth;  // a tall one would cover the options below
    tip.style.left = `${beside ? r.right + 12 : Math.max(16, Math.min(r.left, innerWidth - w - 16))}px`;
    tip.style.top = `${beside ? Math.max(8, Math.min(r.top - h / 2, innerHeight - h - 8)) : under + h < innerHeight - 8 ? under : Math.max(8, r.top - h - 8)}px`;
  };
  document.addEventListener("pointerover", (e) => {
    if (e.pointerType === "touch") return;
    if (open?.contains(e.target)) return clearTimeout(timer);
    const hit = find(e.target);
    clearTimeout(timer);
    timer = hit ? setTimeout(show, 120, ...hit) : open ? setTimeout(hide, 200) : 0;
  });
  document.addEventListener("click", (e) => { const hit = e.pointerType === "touch" && find(e.target); if (hit) show(...hit); });
  document.addEventListener("pointerdown", (e) => { if (e.pointerType === "touch" && !open?.contains(e.target)) hide(); });
  document.addEventListener("focusin", (e) => { const hit = e.target.matches?.(":focus-visible") && find(e.target); hit ? show(...hit) : hide(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") hide(); });
  addEventListener("scroll", hide, { passive: true });
})();

// The button at the top of the sidebar: collapses it, or on a tablet (where it is icons only) opens the drawer. A phone has Menu in its bottom bar.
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
  const drawer = () => document.querySelector(".drawer");
  const name = () => { if (root.hasAttribute("data-narrow")) { b.title = "Menu"; b.setAttribute("aria-label", "Menu"); b.removeAttribute("aria-expanded"); } else set(root.hasAttribute("data-nav-collapsed")); };
  b.onclick = () => (root.hasAttribute("data-narrow") ? drawer().showModal() : set(!root.hasAttribute("data-nav-collapsed")));
  matchMedia("(max-width: 900px)").addEventListener("change", () => { drawer()?.close(); setTimeout(name); });
  document.addEventListener("click", (e) => {
    if (e.target.closest?.(".nav-menu")) drawer().showModal();
    else if (e.target.matches?.(".drawer") || e.target.closest?.(".drawer :is(a, .drawer-close)")) drawer().close();  // the drawer itself is only hit outside its panel
  });
  set(localStorage.getItem("navCollapsed") === "1");
  const wait = setInterval(() => {
    const nav = document.querySelector(".side");
    if (!nav) return;
    clearInterval(wait);
    document.body.appendChild(b);
    name();
  }, 100);
})();
