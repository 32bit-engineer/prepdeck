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
  // the pressed topic or saved item is marked at once; the server's answer (a moment later) draws the same mark
  const list = b.matches(".learn-menu button, .saved-row .open") && b.closest(".learn-menu, .saved-list");
  if (list) { list.querySelectorAll("[aria-current]").forEach((x) => x.removeAttribute("aria-current")); b.setAttribute("aria-current", "true"); }
  if (b.dataset.bridge === "learn_bridge") return goTopic(b.dataset.key);
  // only a running interview is worth a warning: a practice problem is autosaved and replaced freely
  const running = ["starting", "active", "grading"].includes(document.querySelector("#session_state textarea")?.value) && document.querySelector("#session_mode textarea")?.value !== "practice";
  const ask = b.dataset.confirm || (running && b.dataset.guard);
  if (ask && b.dataset.armed && Date.now() - b.dataset.armed < 600) return;  // a double click only asks
  if (ask && !b.dataset.armed) {
    const label = b.textContent;
    b.dataset.armed = Date.now();
    b.textContent = ask;
    setTimeout(() => { delete b.dataset.armed; b.textContent = label; }, 3000);
    return;
  }
  if (!post(b.dataset.bridge, b.dataset.act, b.dataset.key, b.dataset.go, b.dataset.first)) {
    if (b.tagName === "A") location.href = b.href;  // a page that was never opened cannot take the message; the link's own address can
    return;
  }
  remember(b.dataset.bridge, b.dataset.act, b.dataset.key);
});

function post(bridge, act, key, go, first) {
  const box = () => document.querySelector(`#${bridge} textarea`);
  const send = () => {
    box().value = JSON.stringify({ act, key, t: Date.now() });
    box().dispatchEvent(new Event("input", { bubbles: true }));
    setTimeout(() => document.getElementById(bridge + "_go")?.click(), 60);
  };
  if (box() && !(go && first)) {
    send();
    if (go) setTimeout(() => { location.hash = go; }, 60);
  } else if (go) {
    // data-first, or a page that was never opened (its contents do not exist yet): open it, then post once it has loaded, or its own refresh draws over the answer.
    location.hash = go;
    whenOpen(() => box() && document.getElementById(bridge + "_go"), send);
  } else return false;
  if (LISTS[bridge] && innerWidth <= 900) act === "open" ? leaveList(bridge) : backToList(bridge);
  return true;
}

// On a narrow screen what opens takes the place of the list; going back shows the list where it was left.
const LISTS = { learn_bridge: ".learn-menu", saved_bridge: ".saved-list" }, listAt = {};
const listShown = (bridge) => document.querySelector(LISTS[bridge])?.checkVisibility();
function leaveList(bridge) {
  if (listShown(bridge)) listAt[bridge] = scrollY;
  scrollTo(0, 0);
}
function backToList(bridge) {
  let tries = 100;
  const t = setInterval(() => {
    if (!listShown(bridge) && --tries) return;
    clearInterval(t);
    if (tries) scrollTo(0, listAt[bridge] || 0);
  }, 30);
}

// Learn: the open topic is part of the address (#learn/solid/open-closed), so Back, a reload and a link lead to it.
let topic = "", onLearn = false, groups = [];  // the topic on screen or asked for; Learn is the page on screen; which groups were open in the list
function goTopic(key) {
  if (key) {
    const list = location.hash === "#learn", again = location.hash === "#learn/" + key;
    if (again) topic = "";  // Try again
    else location.hash = "#learn/" + key;
    if (list) { history.replaceState({ list: true }, ""); groups = [...document.querySelectorAll(".learn-menu details")].map((d) => d.open); }
  } else if (history.state?.list) return history.back();
  else history.replaceState(null, "", "#learn");
  followTopic();
}
function followTopic() {
  const [page, ...rest] = location.hash.slice(1).split("/"), key = rest.join("/"), was = onLearn;
  onLearn = page === "learn";
  if (!onLearn || key === topic) return;
  topic = key;
  const send = () => { if (key === topic) post("learn_bridge", key ? "open" : "home", key); };
  if (was) return send();
  window.cover?.(() => location.hash !== "#learn" + (key && "/" + key) || document.querySelector(key ? `.topic-open[data-topic="${CSS.escape(key)}"]` : ".learn-next"), { now: true });
  whenOpen(() => document.querySelector("#learn_bridge textarea") && document.getElementById("learn_bridge_go"), send);  // after the page's own refresh, which would draw over it
}
addEventListener("popstate", followTopic);
addEventListener("hashchange", followTopic);

// Runs `then` once `there()` is true and the server has answered what that page asked for (busy.js says app:idle); 2.5 s after it appears at the latest.
function whenOpen(there, then) {
  let tries = 100, seen = 0;
  const idle = () => { if (seen) finish(); };
  const finish = () => { clearInterval(t); document.removeEventListener("app:idle", idle); if (there()) then(); };
  const t = setInterval(() => {
    if (!seen && there()) seen = Date.now();
    if (seen ? Date.now() - seen > 2500 : !--tries) finish();
  }, 100);
  document.addEventListener("app:idle", idle);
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

// A page opened inside a tab (a ladder, a list) is remembered for this browser tab, and reopened after a reload.
// [view, bridge, the acts that open it, the acts that close it]
const VIEWS = [
  ["ladder", "problems_bridge", ["ladder"], ["home"]],
  ["list", "problems_bridge", ["list_open"], ["list_home", "list_delete"]],
];
function remember(bridge, act, key) {
  for (const [view, br, opens, closes] of VIEWS) {
    if (br !== bridge) continue;
    if (opens.includes(act)) sessionStorage.setItem("view:" + view, JSON.stringify({ act, key }));
    else if (closes.includes(act)) sessionStorage.removeItem("view:" + view);
  }
}
window.reopenViews = () => {
  followTopic();
  const todo = VIEWS.map(([view, bridge]) => [bridge, JSON.parse(sessionStorage.getItem("view:" + view) || "null")]).filter(([, v]) => v);
  if (!todo.length) return;
  // one after another: two views may share a bridge
  todo.forEach(([bridge, v], i) => whenOpen(() => document.querySelector(`#${bridge} textarea`) && document.getElementById(bridge + "_go"), () => setTimeout(() => post(bridge, v.act, v.key), i * 400)));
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
    if (!v.name.trim()) missing.push("A name");
    if (!v.role.trim()) missing.push("A role");
    if (Object.values(v.levels).some((x) => !x)) missing.push("A level in all four areas");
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
    b.dataset.key = JSON.stringify(b.matches(".pa-ai") ? { plan: f.dataset.plan, change: val(f, 'textarea[name="change"]') } : {
      plan: f.dataset.plan, name: val(f, 'input[name="name"]'), minutes: parseInt(val(f, 'input[name="new-minutes"]:checked'), 10),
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

// Edit profile: whatever leads away asks first when typed changes would be lost.
(() => {
  const form = () => { const f = document.getElementById("profile_form"); return f?.checkVisibility() ? f : null; };
  const typed = (f) => JSON.stringify([...f.querySelectorAll("textarea, input:not([type=checkbox], [type=file])")].map((x) => x.value));
  let before = "";
  window.profileOpened = () => setTimeout(() => { const f = form(); before = f ? typed(f) : ""; }, 100);
  const unsaved = () => { const f = form(); return !!f && !!before && typed(f) !== before; };
  const leave = async () => {
    const yes = await window.ask({ title: "Leave without saving?", text: "Your changes to your profile are not saved.", yes: "Leave without saving", no: "Keep editing" });
    if (yes) before = "";
    return yes;
  };
  window.addEventListener("click", async (e) => {
    const b = e.target.closest?.("#profile_cancel, .acct-out");
    if (!b || !unsaved()) return;
    e.stopImmediatePropagation();
    e.preventDefault();
    if (await leave()) window.press(b);
  }, true);
  // routing.js asks before it changes the page (a link, Back, a typed address): the form stays until the answer
  window.staysHere = () => {
    if (location.hash === "#profile" && !location.search || !unsaved()) return false;
    history.pushState(null, "", "/#profile");
    leave().then((yes) => { if (yes) history.back(); });
    return true;
  };
  window.addEventListener("beforeunload", (e) => { if (unsaved()) e.preventDefault(); });
})();

// Profiles: /?profile=name#profile is someone's page, /#profile is your own. Links to them change the page in place, and Back returns to the person before.
(() => {
  const asked = () => new URLSearchParams(location.search).get("profile") || "";
  const named = (a) => a.getAttribute("href").startsWith("/?");
  let last = asked();
  const follow = () => {
    const name = asked(), open = location.hash === "#profile" && document.getElementById("profile_page")?.offsetParent;
    if (open && name !== last) { window.cover(); post("profile_bridge", "open", name); }  // a page not open yet reads the address itself
    last = name;
  };
  window.addEventListener("popstate", follow, true);
  document.addEventListener("click", (e) => {
    const a = e.target.closest?.('a[href^="#"], a[href^="/?profile="]');  // "#page" means "/#page" (Gradio sets a base address): with ?profile= in the address that would be a reload
    if (a && fresh(e) && a.target !== "_blank" && (named(a) || asked())) {
      e.preventDefault();
      history.pushState(null, "", named(a) ? a.getAttribute("href") : "/" + a.getAttribute("href"));
      follow();
      window.dispatchEvent(new PopStateEvent("popstate"));
    }
    if (e.target.closest?.("a[data-people]")) whenOpen(() => document.querySelector("#achievements_side label:last-of-type"), () => document.querySelector("#achievements_side label:last-of-type input").click());
  }, true);
})();

document.addEventListener("click", (e) => { if (e.target.closest?.("[data-retry]")) location.reload(); });

// Models: a name that is cut off shows in full on hover.
document.addEventListener("mouseover", (e) => { if (e.target.matches?.(".role-card input")) e.target.title = e.target.value; });

// Learn: the search box filters the topic list as you type; a group with a match opens.
const filterTopics = (nav) => {
  const q = document.querySelector("#learn_search input").value.trim().toLowerCase();
  let any = false;
  nav.querySelectorAll("details").forEach((d) => {
    let hit = false;
    d.querySelectorAll("button").forEach((b) => { b.hidden = !!q && !b.textContent.toLowerCase().includes(q); hit ||= !b.hidden; });
    d.hidden = !hit; any ||= hit;
    if (q) d.open = hit; else if (!d.querySelector("[aria-current]")) d.open = false;
  });
  nav.querySelector(".none").hidden = any;
};
document.addEventListener("input", (e) => { if (e.target.matches?.("#learn_search input")) filterTopics(document.querySelector(".learn-menu")); });
new MutationObserver(() => {  // the server drew the list again: the words are still in the box
  const nav = document.querySelector(".learn-menu:not([data-ready])");
  if (!nav) return;
  nav.dataset.ready = "1";
  if (!nav.querySelector("[aria-current]")) nav.querySelectorAll("details").forEach((d, i) => { d.open = !!groups[i]; });
  if (document.querySelector("#learn_search input")?.value.trim()) filterTopics(nav);
}).observe(document.documentElement, { childList: true, subtree: true });

// Someone on the keyboard keeps their place: when the control they used goes away, focus moves to the page's title,
// and back to that control once it is on screen again (Edit profile and Cancel, a topic and Back).
(() => {
  const gone = [], shown = (el) => el.isConnected && el.checkVisibility({ visibilityProperty: true });
  let keys = false, last = null;
  const check = () => {
    if (!keys || !last || document.activeElement !== document.body || document.querySelector("dialog[open]") || shown(last)) return;
    let to = null;
    while (gone.length && !to) { const el = gone.pop(); if (shown(el)) to = el; }
    if (!to) {
      to = [...document.querySelectorAll(".gradio-container :is(h1, h2)")].find((h) => shown(h) && !h.closest("nav, dialog"));
      gone.push(last);
      if (to) to.tabIndex = -1;
    }
    last = to;
    to?.focus();
  };
  const soon = () => [150, 600, 1500].forEach((ms) => setTimeout(check, ms));
  addEventListener("keydown", (e) => { keys = true; if (e.key === "Enter" || e.key === " ") soon(); }, true);
  addEventListener("pointerdown", () => { keys = false; }, true);
  addEventListener("focusin", (e) => { last = e.target; });
  addEventListener("popstate", soon);
})();

// Boxes, tables and arrows drawn with characters fall apart when their lines wrap: those scroll sideways instead (style.css).
setInterval(() => {
  for (const pre of document.querySelectorAll("#problem_description pre")) pre.toggleAttribute("data-drawn", /[\u2500-\u257f]|\+-{2,}|-{2,}\+|^\s*\|.*\|\s*$/m.test(pre.textContent));
}, 500);
