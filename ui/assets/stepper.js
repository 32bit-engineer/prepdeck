// Step-through diagrams: code on the left, the data on the right, Prev / Next / Play. The frames come from resources/visuals/<pattern>.json
// (the format is documented in api/visuals.py). window.Stepper.mount(element, visual) draws one.
(() => {
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text !== undefined) n.textContent = text; return n; };
  const NS = "http://www.w3.org/2000/svg";
  const svg = (tag, attrs = {}, text) => { const n = document.createElementNS(NS, tag); for (const k in attrs) n.setAttribute(k, attrs[k]); if (text !== undefined) n.textContent = text; return n; };
  const mark = (m, k) => (m && m[k] ? " m-" + m[k] : "");

  const draw = {
    array(w) {
      const box = el("div", "sp-array"), cells = w.cells || [], marks = w.marks || {}, ptr = {};
      for (const [name, at] of Object.entries(w.pointers || {})) (ptr[at] = ptr[at] || []).push(name);
      const [a, b] = w.window || [1, 0];
      if (w.label) box.append(el("span", "sp-label", w.label));
      const row = el("div", "sp-cells");
      cells.forEach((v, i) => {
        const c = el("div", "sp-col" + (i >= a && i <= b ? " in-window" : ""));
        c.append(el("div", "sp-cell" + mark(marks, i), String(v)), el("div", "sp-idx", w.index === false ? "" : String(i)), el("div", "sp-ptr", (ptr[i] || []).join(" ")));
        row.append(c);
      });
      box.append(row);
      return box;
    },
    vars(w) {
      const box = el("div", "sp-vars");
      for (const [k, v] of Object.entries(w.items || {})) { const i = el("span", "sp-var"); i.append(el("b", "", k), el("span", "", String(v))); box.append(i); }
      return box;
    },
    stack(w) {
      const box = el("div", "sp-stack"), queue = w.kind === "queue", marks = w.marks || {};
      box.append(el("span", "sp-label", w.label || (queue ? "queue" : "stack")));
      const row = el("div", "sp-pipe" + (queue ? " queue" : ""));
      (w.items || []).forEach((v, i) => row.append(el("div", "sp-cell" + mark(marks, i), String(v))));
      if (!(w.items || []).length) row.append(el("div", "sp-empty", "empty"));
      box.append(el("span", "sp-end", queue ? "front → back" : "bottom → top"), row);
      return box;
    },
    linked(w) {
      const box = el("div", "sp-linked"), vals = w.values || [], marks = w.marks || {}, ptr = {};
      for (const [name, at] of Object.entries(w.pointers || {})) (ptr[at] = ptr[at] || []).push(name);
      vals.forEach((v, i) => {
        const n = el("div", "sp-col");
        n.append(el("div", "sp-cell" + mark(marks, i), String(v)), el("div", "sp-ptr", (ptr[i] || []).join(" ")));
        box.append(n);
        box.append(el("span", "sp-arrow", i < vals.length - 1 ? "→" : w.cycle === undefined ? "→ null" : "↺ " + w.cycle));
      });
      return box;
    },
    grid(w) {
      const box = el("div", "sp-grid"), marks = w.marks || {}, rows = w.cells || [], h = w.headers || {};
      if (w.label) box.append(el("span", "sp-label", w.label));
      const t = el("div", "sp-table");
      const cols = Math.max(0, ...rows.map((r) => r.length));
      t.style.gridTemplateColumns = `repeat(${cols + (h.rows ? 1 : 0)}, minmax(1.75rem, 2.5rem))`;
      if (h.cols) { if (h.rows) t.append(el("div", "sp-head")); h.cols.forEach((c) => t.append(el("div", "sp-head", String(c)))); }
      rows.forEach((r, i) => { if (h.rows) t.append(el("div", "sp-head", String(h.rows[i] ?? ""))); r.forEach((v, j) => t.append(el("div", "sp-cell" + mark(marks, i + "," + j), String(v)))); });
      box.append(t);
      return box;
    },
    intervals(w) {
      const box = el("div", "sp-intervals"), items = w.items || [], marks = w.marks || {}, max = w.max || Math.max(1, ...items.map((x) => x[1]));
      items.forEach((it, i) => {
        const row = el("div", "sp-lane"), bar = el("div", "sp-bar" + mark(marks, i), `[${it[0]}, ${it[1]}]`);
        bar.style.left = (100 * it[0]) / max + "%"; bar.style.width = Math.max(6, (100 * (it[1] - it[0])) / max) + "%";
        row.append(bar); box.append(row);
      });
      return box;
    },
    tree(w) {
      const marks = w.marks || {}, pos = [], edges = [];
      const width = (n) => {
        if (!n) return 0;
        const k = n.kids || [], live = k.filter(Boolean);
        n._w = live.length ? k.reduce((s, c) => s + (c ? width(c) : live.length ? 0.6 : 0), 0) : 1;
        return n._w;
      };
      let depth = 0;
      const place = (n, x0, y, parent) => {
        const k = n.kids || [], cx = x0 + n._w / 2;
        pos.push({ n, x: cx, y }); depth = Math.max(depth, y);
        if (parent) edges.push([parent, { x: cx, y }, n.edge]);
        let at = x0;
        for (const c of k) { if (c) { place(c, at, y + 1, { x: cx, y }); at += c._w; } else at += 0.6; }
      };
      if (!w.root) return el("div");
      width(w.root); place(w.root, 0, 0);
      const X = 56, Y = 52, W = Math.max(1, w.root._w) * X + 20, H = (depth + 1) * Y + 10;
      const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "sp-svg", role: "img" });
      s.style.maxWidth = Math.min(W * 1.2, 440) + "px";
      for (const [p, c, label] of edges) {
        s.append(svg("line", { x1: 10 + p.x * X, y1: 20 + p.y * Y, x2: 10 + c.x * X, y2: 20 + c.y * Y, class: "sp-edge" }));
        if (label) { const left = c.x < p.x; s.append(svg("text", { x: 10 + (p.x + c.x) * X / 2 + (left ? -5 : 5), y: 20 + (p.y + c.y) * Y / 2 + 3, class: "sp-elabel", "text-anchor": left ? "end" : "start" }, label)); }
      }
      for (const { n, x, y } of pos) {
        const g = svg("g", { class: "sp-node" + mark(marks, n.id) });
        const t = String(n.v ?? ""), wide = t.length > 2, bw = Math.max(28, t.length * 7.4 + 14);
        g.append(wide ? svg("rect", { x: 10 + x * X - bw / 2, y: 20 + y * Y - 13, width: bw, height: 26, rx: 13 }) : svg("circle", { cx: 10 + x * X, cy: 20 + y * Y, r: 14 }), svg("text", { x: 10 + x * X, y: 20 + y * Y + 4, "text-anchor": "middle" }, t));
        s.append(g);
      }
      return s;
    },
    graph(w) {
      const marks = w.marks || {}, em = w.edgeMarks || {}, nodes = Object.fromEntries((w.nodes || []).map((n) => [n.id, n]));
      const W = 340, H = 200, P = 26, at = (n) => [P + n.x * (W - 2 * P), P + n.y * (H - 2 * P)];
      const s = svg("svg", { viewBox: `0 0 ${W} ${H}`, class: "sp-svg", role: "img" });
      if (w.directed) {
        const d = svg("defs"), m = svg("marker", { id: "sp-arrow", viewBox: "0 0 10 10", refX: 9, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto-start-reverse" });
        m.append(svg("path", { d: "M0 0L10 5L0 10z", class: "sp-head-fill" })); d.append(m); s.append(d);
      }
      for (const [a, b] of w.edges || []) {
        const [x1, y1] = at(nodes[a]), [x2, y2] = at(nodes[b]), k = a + "-" + b, len = Math.hypot(x2 - x1, y2 - y1) || 1, tx = (x2 - x1) / len, ty = (y2 - y1) / len, r = w.directed ? 17 : 0;
        const l = svg("line", { x1, y1, x2: x2 - tx * r, y2: y2 - ty * r, class: "sp-edge" + mark(em, k) });
        if (w.directed) l.setAttribute("marker-end", "url(#sp-arrow)");
        s.append(l);
        const wt = (w.weights || {})[k];
        if (wt !== undefined) s.append(svg("text", { x: (x1 + x2) / 2 + 4, y: (y1 + y2) / 2 - 4, class: "sp-elabel" }, String(wt)));
      }
      for (const n of w.nodes || []) {
        const [x, y] = at(n), g = svg("g", { class: "sp-node" + mark(marks, n.id) });
        g.append(svg("circle", { cx: x, cy: y, r: 15 }), svg("text", { x, y: y + 4, "text-anchor": "middle" }, String(n.label ?? n.id)));
        if (n.note !== undefined) g.append(svg("text", { x, y: y + 29, "text-anchor": "middle", class: "sp-note" }, String(n.note)));
        s.append(g);
      }
      return s;
    },
  };

  function mount(root, visual) {
    root.replaceChildren();
    const steps = visual.steps || [];
    let at = 0, timer = 0;
    const bar = el("div", "sp-bar-top"), prev = el("button", "sp-btn", "Prev"), next = el("button", "sp-btn", "Next"), play = el("button", "sp-btn sp-play", "Play");
    for (const b of [prev, next, play]) b.type = "button";
    const range = el("input", "sp-range"); range.type = "range"; range.min = 0; range.max = steps.length - 1; range.value = 0; range.setAttribute("aria-label", "Step");
    const count = el("span", "sp-count");
    bar.append(prev, next, play, range, count);
    const body = el("div", "sp-body"), code = el("pre", "sp-code"), stage = el("div", "sp-stage"), scene = el("div", "sp-scene"), note = el("p", "sp-note-text");
    note.setAttribute("aria-live", "polite");
    (visual.code || []).forEach((line, i) => { const l = el("span", "sp-line"); l.dataset.n = i + 1; l.append(el("i", "", String(i + 1)), el("span", "", line || " ")); code.append(l); });
    stage.append(scene, note);
    body.append(code, stage);
    root.append(bar, body);

    const show = (i) => {
      at = Math.max(0, Math.min(steps.length - 1, i));
      const s = steps[at];
      code.querySelectorAll(".sp-line").forEach((l) => l.classList.toggle("on", Number(l.dataset.n) === s.line));
      scene.replaceChildren(...(s.scene || []).map((w) => (draw[w.type] ? draw[w.type](w) : el("div"))));
      note.textContent = s.note || "";
      range.value = at; count.textContent = `${at + 1} / ${steps.length}`;
      prev.disabled = at === 0; next.disabled = at === steps.length - 1;
      const on = code.querySelector(".sp-line.on");
      if (on) { const top = on.offsetTop - code.clientHeight / 2; code.scrollTop = Math.max(0, top); }
    };
    const stop = () => { clearInterval(timer); timer = 0; play.textContent = "Play"; };
    prev.onclick = () => { stop(); show(at - 1); };
    next.onclick = () => { stop(); show(at + 1); };
    range.oninput = () => { stop(); show(Number(range.value)); };
    play.onclick = () => {
      if (timer) return stop();
      if (at === steps.length - 1) show(0);
      play.textContent = "Pause";
      timer = setInterval(() => { if (at >= steps.length - 1) stop(); else show(at + 1); }, 1400);
    };
    root.addEventListener("keydown", (e) => { if (e.key === "ArrowRight") { stop(); show(at + 1); } else if (e.key === "ArrowLeft") { stop(); show(at - 1); } });
    root.tabIndex = 0;
    show(0);
    return { stop };
  }
  window.Stepper = { mount };
})();
