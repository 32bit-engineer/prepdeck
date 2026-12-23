// Roadmap (in the Problems tab): joins the pattern boxes with arrows, opens the side panel for the chosen pattern, and runs its diagram on your own input.
(() => {
  const KEY = "roadmap.node";
  const get = () => sessionStorage.getItem(KEY) || "";
  const set = (v) => (v ? sessionStorage.setItem(KEY, v) : sessionStorage.removeItem(KEY));
  const NS = "http://www.w3.org/2000/svg";
  let raf = 0, watching = null;

  // The tree sits on a fixed canvas: boxes and arrows have set positions (api/roadmap.py), so nothing moves. You can pan and zoom the view, not the nodes.
  const view = { k: 1, x: 0, y: 0, manual: false };
  const hover = { name: "" };
  const MIN = 0.3, MAX = 1.4;
  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
  const place = (vp, st) => {
    // The canvas is as tall as the whole graph, so nothing is cut off and the page scrolls past it; only sideways does it pan, when zoomed in.
    const W = +st.dataset.w, H = +st.dataset.h, vw = vp.clientWidth, slack = 40;
    view.x = W * view.k <= vw ? (vw - W * view.k) / 2 : clamp(view.x, vw - W * view.k - slack, slack);
    view.y = 0;
    vp.style.height = Math.ceil(H * view.k) + "px";
    st.style.transform = `translate(${view.x}px, 0) scale(${view.k})`;
  };
  // never smaller than readable: a narrower window pans sideways instead
  const fit = (vp, st, least = 0.85) => { view.k = clamp(Math.min(1, (vp.clientWidth - 8) / +st.dataset.w), least, 1); view.manual = false; view.x = 0; view.y = 0; };
  const zoom = (vp, st, to, cx, cy) => {
    to = clamp(to, MIN, MAX);
    const px = (cx - view.x) / view.k;
    view.k = to; view.x = cx - px * to; view.manual = true;
    place(vp, st);
  };
  const center = (vp, st, name) => {
    const n = st.querySelector(`.rm-node[data-node="${CSS.escape(name)}"]`);
    if (!n) return;
    const cx = (n.offsetLeft + n.offsetWidth / 2) * view.k;
    if (+st.dataset.w * view.k > vp.clientWidth) view.x = vp.clientWidth / 2 - cx;
    place(vp, st);
  };

  // The arrows of the focused pattern (hovered, else chosen) light up; everything else steps back.
  const focus = (st) => {
    const f = hover.name || get(), near = new Set();
    st.dataset.focus = f ? "1" : "";
    st.querySelectorAll(".rm-line").forEach((l) => {
      const on = !!f && (l.dataset.a === f || l.dataset.b === f);
      if (on) { near.add(l.dataset.a); near.add(l.dataset.b); }
      if (l.classList.contains("on") !== on) { l.classList.toggle("on", on); l.setAttribute("marker-end", `url(#rm-arrow${on ? "-on" : ""})`); }
    });
    st.querySelectorAll(".rm-node").forEach((n) => n.classList.toggle("near", !!f && near.has(n.dataset.node) && n.dataset.node !== f));
  };

  // The diagram: ask the server to simulate the inputs, then hand the frames to the stepper.
  const run = async (art, reset) => {
    const sec = art.querySelector(".rm-try");
    if (!sec) return;
    const host = sec.querySelector(".rm-visual"), err = sec.querySelector(".rm-err"), inputs = [...sec.querySelectorAll("input")];
    if (reset) inputs.forEach((i) => { i.value = i.defaultValue; });
    const q = new URLSearchParams(inputs.map((i) => [i.name, i.value]));
    err.hidden = true;
    try {
      const r = await fetch(`/roadmap/sim/${encodeURIComponent(sec.dataset.slug)}?${q}`), v = await r.json();
      if (!r.ok) { err.textContent = v.error || "That input could not be drawn."; err.hidden = false; return; }
      host.dataset.state = "ready";
      window.Stepper.mount(host, v);
    } catch {
      err.textContent = "Could not reach the app. Check your connection and try again."; err.hidden = false;
    }
  };

  const layout = () => {
    raf = 0;
    const wrap = document.querySelector(".rm-wrap");
    if (!wrap || !wrap.offsetParent) return;
    const vp = wrap.querySelector(".rm-view"), st = vp.querySelector(".rm-stage"), chosen = get();
    const art = chosen ? [...wrap.querySelectorAll(".rm-article")].find((a) => a.dataset.for === chosen) : null;
    const had = wrap.classList.contains("has-panel"), width = vp.clientWidth;
    wrap.classList.toggle("has-panel", !!art);
    wrap.querySelectorAll(".rm-node").forEach((n) => { const on = !!art && n.dataset.node === chosen; n.classList.toggle("selected", on); n.setAttribute("aria-pressed", on); });
    wrap.querySelectorAll(".rm-article").forEach((a) => { a.hidden = a !== art; });
    if (art && !art.dataset.ran) { art.dataset.ran = "1"; run(art); }
    if (!st.dataset.ready || (!view.manual && vp.clientWidth !== width) || had !== !!art) {
      if (!view.manual || !st.dataset.ready) fit(vp, st);
      st.dataset.ready = "1";
    }
    place(vp, st);
    if (art && had !== !!art) center(vp, st, chosen);
    focus(st);
    if (watching !== vp && window.ResizeObserver) { watching = vp; new ResizeObserver(() => schedule()).observe(vp); }
  };
  const schedule = () => { if (!raf) raf = requestAnimationFrame(layout); };

  document.addEventListener("click", (e) => {
    const dash = e.target.closest?.("[data-roadmap]");
    if (dash) set(dash.dataset.roadmap);  // a link from the Dashboard: the roadmap opens with that pattern selected
    const node = e.target.closest?.(".rm-node");
    if (node) {
      const was = get() === node.dataset.node;
      set(was ? "" : node.dataset.node);
      layout();
      if (!was) {
        const panel = document.querySelector(".rm-panel");
        panel?.scrollTo({ top: 0 });
        if (innerWidth <= 1000) setTimeout(() => panel?.scrollIntoView({ block: "start", behavior: "smooth" }), 80);  // stacked layout: the panel is below the map
      }
      return;
    }
    const z = e.target.closest?.("[data-zoom]");
    if (z) {
      const vp = z.closest(".rm-view"), st = vp.querySelector(".rm-stage");
      if (z.dataset.zoom === "fit") { fit(vp, st, MIN); view.manual = true; place(vp, st); }
      else zoom(vp, st, view.k * (z.dataset.zoom === "in" ? 1.2 : 1 / 1.2), vp.clientWidth / 2, vp.clientHeight / 2);
      return;
    }
    if (e.target.closest?.(".rm-close")) { set(""); layout(); return; }
    const go = e.target.closest?.(".rm-run, .rm-reset");
    if (go) run(go.closest(".rm-article"), go.classList.contains("rm-reset"));
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.matches?.(".rm-inputs input")) { e.preventDefault(); run(e.target.closest(".rm-article")); }
    if (e.key === "Escape" && get() && document.querySelector(".rm-wrap")?.offsetParent && !e.target.matches?.("input, textarea")) { set(""); layout(); }
  });
  document.addEventListener("pointerover", (e) => { const n = e.target.closest?.(".rm-node"); const name = n ? n.dataset.node : ""; if (name !== hover.name) { hover.name = name; const st = document.querySelector(".rm-stage"); if (st) focus(st); } });
  document.addEventListener("wheel", (e) => {
    const vp = e.target.closest?.(".rm-view");
    if (!vp || !(e.ctrlKey || e.metaKey)) return;
    e.preventDefault();
    const r = vp.getBoundingClientRect();
    zoom(vp, vp.querySelector(".rm-stage"), view.k * Math.exp(-e.deltaY * 0.0025), e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });
  let drag = null;
  document.addEventListener("pointerdown", (e) => {
    const vp = e.target.closest?.(".rm-view");
    if (!vp || e.button || e.target.closest(".rm-node, .rm-tools")) return;
    drag = { vp, x: e.clientX, ox: view.x };
    vp.classList.add("panning");
  });
  document.addEventListener("pointermove", (e) => {
    if (!drag) return;
    view.x = drag.ox + e.clientX - drag.x; view.manual = true;
    place(drag.vp, drag.vp.querySelector(".rm-stage"));
  });
  const stop = () => { if (drag) { drag.vp.classList.remove("panning"); drag = null; } };
  document.addEventListener("pointerup", stop); document.addEventListener("pointercancel", stop);
  new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true });
  addEventListener("resize", schedule);
})();
