// Quiz keyboard: 1-4 (or A-D) answers, Enter goes on.
document.addEventListener("keydown", (e) => {
  if (e.repeat || e.metaKey || e.ctrlKey || e.altKey || e.target.closest?.("input, textarea, select, button, [contenteditable]")) return;
  const quiz = document.querySelector(".page .quiz");
  if (!quiz || !quiz.offsetParent) return;
  const i = "1234".indexOf(e.key) >= 0 ? "1234".indexOf(e.key) : "abcd".indexOf(e.key.toLowerCase());
  const b = e.key === "Enter" ? quiz.querySelector('[data-act="next"]') : e.key.length === 1 && i >= 0 ? quiz.querySelectorAll("button.opt")[i] : null;
  if (b) { e.preventDefault(); b.click(); }
});

// Buttons and links inside gr.HTML talk to Python through a hidden textbox + button: data-bridge names the pair.
// A link (Solve) also has a real href, so Ctrl/Cmd-click, middle-click and the browser's right-click menu open it in a new tab.
const fresh = (e) => !(e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button);
document.addEventListener("click", (e) => {
  const b = e.target.closest?.("[data-bridge]");
  if (!b) return;
  if (b.tagName === "A") { if (!fresh(e)) return; e.preventDefault(); }
  // only a running interview is worth a warning: a practice problem is autosaved and replaced freely
  const running = ["starting", "active", "grading"].includes(document.querySelector("#session_state textarea")?.value) && document.querySelector("#session_mode textarea")?.value !== "practice";
  const ask = b.dataset.confirm || (running && b.dataset.guard);
  if (ask && !b.dataset.armed) {
    const label = b.textContent;
    b.dataset.armed = "1";
    b.textContent = ask;
    setTimeout(() => { delete b.dataset.armed; b.textContent = label; }, 3000);
    return;
  }
  if (!post(b.dataset.bridge, b.dataset.act, b.dataset.key, b.dataset.go, b.dataset.first)) return;
  remember(b.dataset.bridge, b.dataset.act, b.dataset.key);
});

function post(bridge, act, key, go, first) {
  const box = document.querySelector(`#${bridge} textarea`);
  if (!box) return false;
  box.value = JSON.stringify({ act, key, t: Date.now() });
  box.dispatchEvent(new Event("input", { bubbles: true }));
  // data-first: open the other tab, then post once it has loaded, or the tab's own refresh draws over the answer.
  if (go && first) location.hash = go;
  setTimeout(() => {
    document.getElementById(bridge + "_go")?.click();
    if (go && !first) location.hash = go;
  }, first ? 700 : 60);
  // On a narrow screen the list and the page it opens are stacked, so bring the opened page into view.
  const cols = { learn_bridge: "#learn_cols", saved_bridge: "#saved_cols" }[bridge];
  if (cols && act === "open" && innerWidth <= 900) setTimeout(() => document.querySelector(cols)?.scrollIntoView({ block: "start", behavior: "smooth" }), 900);
  return true;
}

// Plan > Import from Excel: the chosen sheet is sent as it is (a content type a form cannot send, so another site cannot post one),
// and the Plan page then redraws and reports through the usual bridge.
const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
document.addEventListener("change", async (e) => {
  const input = e.target.closest?.("[data-plan-import]");
  const file = input?.files[0];
  if (!file) return;
  input.value = "";
  let reply;
  try {
    const r = await fetch("/plan/import", { method: "POST", credentials: "same-origin", headers: { "Content-Type": XLSX }, body: file });
    reply = await r.json().catch(() => ({}));
    if (!r.ok) reply = { error: reply.error || "The sheet could not be imported." };
  } catch { reply = { error: "The sheet could not be sent. Check your connection and try again." }; }
  if (reply.error) post("plan_bridge", "import_failed", reply.error);
  else post("plan_bridge", "imported", String(reply.tasks));
});

// A page opened inside a tab (a ladder, a list, a Learn topic) is remembered for this browser tab, and reopened after a reload.
// [view, bridge, the acts that open it, the acts that close it]
const VIEWS = [
  ["ladder", "problems_bridge", ["ladder"], ["home"]],
  ["list", "problems_bridge", ["list_open"], ["list_home", "list_delete"]],
  ["topic", "learn_bridge", ["open"], ["home"]],
];
function remember(bridge, act, key) {
  for (const [view, br, opens, closes] of VIEWS) {
    if (br !== bridge) continue;
    if (opens.includes(act)) sessionStorage.setItem("view:" + view, JSON.stringify({ act, key }));
    else if (closes.includes(act)) sessionStorage.removeItem("view:" + view);
  }
}
window.reopenViews = () => {
  const todo = VIEWS.map(([view, bridge]) => [bridge, JSON.parse(sessionStorage.getItem("view:" + view) || "null")]).filter(([, v]) => v);
  if (!todo.length) return;
  let tries = 60;
  const t = setInterval(() => {
    if (todo.every(([bridge]) => document.querySelector(`#${bridge} textarea`) && document.getElementById(bridge + "_go")) || !--tries) {
      clearInterval(t);
      todo.forEach(([bridge, v], i) => setTimeout(() => post(bridge, v.act, v.key), 700 + i * 400));
    }
  }, 150);
};

// A new tab opened from a link needs to know which page "Back" leads to: add it just before the browser reads the href.
const withBack = (e) => {
  const a = e.target.closest?.('a[href^="/problem/"]');
  if (!a) return;
  const u = new URL(a.href);
  if (location.hash.length > 1) u.searchParams.set("back", location.hash.slice(1)); else u.searchParams.delete("back");
  a.setAttribute("href", u.pathname + u.search);
};
document.addEventListener("mousedown", withBack, true);
document.addEventListener("focusin", withBack, true);

document.addEventListener("click", (e) => {
  const b = e.target.closest?.('[data-act="list_create"]');
  if (b) b.dataset.key = b.parentElement.querySelector("input").value;
}, true);
document.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.isComposing && e.target.matches?.(".list-new input")) e.target.parentElement.querySelector("button").click();
});

// The plan forms are plain HTML: keep the summary live, and hand their values to Python as one JSON object.
(() => {
  const val = (f, sel) => f.querySelector(sel)?.value || "";
  const read = (f) => {
    const length = val(f, 'input[name="length"]:checked'), levels = {};
    for (const k of ["dsa", "lld", "hld", "behavioral"]) levels[k] = val(f, `input[name="level-${k}"]:checked`);
    return {
      name: val(f, 'input[name="name"]'), role: val(f, 'input[name="role"]'), companies: val(f, 'input[name="companies"]'),
      experience: val(f, 'input[name="experience"]:checked'), notes: val(f, 'textarea[name="notes"]'), levels,
      days: length === "custom" ? parseInt(val(f, 'input[name="days"]'), 10) || 0 : parseInt(length, 10),
      minutes: parseInt(val(f, 'input[name="minutes"]:checked'), 10),
      weekdays: [...f.querySelectorAll('input[name="weekday"]:checked')].map((x) => x.value),
    };
  };
  const update = (f) => {
    const v = read(f), names = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], day = new Date();
    f.querySelector(".pf-custom").hidden = val(f, 'input[name="length"]:checked') !== "custom";
    let study = 0, last = null;
    for (let n = 0; n < Math.min(v.days, 1095); n++, day.setDate(day.getDate() + 1))
      if (v.weekdays.includes(names[day.getDay()])) { study++; last = new Date(day); }
    const set = (k, t) => { f.querySelector(`[data-sum="${k}"]`).textContent = t; };
    set("days", study);
    set("hours", Math.round((study * v.minutes) / 60));
    set("week", v.weekdays.length);
    set("end", last ? last.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "-");
    const missing = [];
    if (!v.name.trim()) missing.push("A name for the plan");
    if (!v.role.trim()) missing.push("The role you are preparing for");
    if (Object.values(v.levels).some((x) => !x)) missing.push("Your level in each of the four areas");
    else if (Object.values(v.levels).every((x) => x === "skip")) missing.push("At least one area that isn't skipped");
    if (!study) missing.push("At least one study day");
    const box = f.querySelector(".pf-missing");
    box.hidden = !missing.length;
    box.querySelector("ul").replaceChildren(...missing.map((t) => Object.assign(document.createElement("li"), { textContent: t })));
    f.querySelector(".pf-create").disabled = !!missing.length;
  };
  const changed = (e) => { const f = e.target.closest?.(".plan-form"); if (f) update(f); };
  document.addEventListener("input", changed);
  document.addEventListener("change", changed);
  new MutationObserver(() => document.querySelectorAll(".plan-form:not([data-ready])").forEach((f) => { f.dataset.ready = "1"; update(f); }))
    .observe(document.documentElement, { childList: true, subtree: true });
  document.addEventListener("click", (e) => {
    const fill = e.target.closest?.(".pf-fill");
    if (fill) {
      const input = fill.closest(".plan-form").querySelector('input[name="role"]');
      input.value = fill.dataset.fill;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      return;
    }
    const b = e.target.closest?.(".pf-create, .pa-save, .pa-ai");
    if (!b) return;
    if (b.matches(".pf-create")) { b.dataset.key = JSON.stringify(read(b.closest(".plan-form"))); return; }
    const f = b.closest(".plan-adjust");
    b.dataset.key = JSON.stringify(b.matches(".pa-ai") ? { change: val(f, 'textarea[name="change"]') } : {
      name: val(f, 'input[name="name"]'), minutes: parseInt(val(f, 'input[name="minutes"]:checked'), 10),
      weekdays: [...f.querySelectorAll('input[name="weekday"]:checked')].map((x) => x.value),
    });
  }, true);
})();

// Copy button on highlighted code blocks (ui/history.py)
document.addEventListener("click", (e) => {
  const b = e.target.closest?.("button.copy-code");
  if (!b) return;
  const done = (text) => { b.textContent = text; setTimeout(() => { b.textContent = "Copy"; }, 1500); };
  // the clipboard only exists on https and localhost: elsewhere say so instead of doing nothing
  (navigator.clipboard?.writeText(b.parentElement.querySelector("code").textContent) ?? Promise.reject()).then(() => done("Copied"), () => done("Copy failed"));
});
