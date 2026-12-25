// The open page lives in the URL (#history, #progress, ...), so refresh, Back/Forward and bookmarks work.
// The Interview tab holds two pages: #interview is the home form, #session is the problem being solved.
(() => {
  // Gradio's own tab buttons (off screen) switch the page; the links in the sidebar (ui/nav.py) only change the hash.
  const tabs = () => [...document.querySelectorAll("#main_tabs > .tab-wrapper > .tab-container:not(.visually-hidden) button")];
  const links = () => document.querySelectorAll("a[data-page]");  // sidebar, bottom bar, drawer
  const val = (id) => document.querySelector(`#${id} textarea, #${id} input`)?.value || "";
  const put = (id, v) => { const box = document.querySelector(`#${id} textarea, #${id} input`); if (box) { box.value = v; box.dispatchEvent(new Event("input", { bubbles: true })); } return box; };
  const slug = (b) => b.textContent.trim().toLowerCase();
  // Where a practice session was opened from, so finishing it (or Back) lands on the same page, scrolled to the same place.
  const BACK = "practiceReturn";
  const panel = () => [...document.querySelectorAll("#main_tabs > .tabitem")].find((t) => t.offsetParent);
  const remember = () => {
    const p = panel(), tops = [];
    p?.querySelectorAll("*").forEach((el, i) => { if (el.scrollTop > 0) tops.push([i, el.scrollTop]); });
    sessionStorage.setItem(BACK, JSON.stringify({ hash: location.hash, y: window.scrollY, tops }));
  };
  const saved = () => { try { return JSON.parse(sessionStorage.getItem(BACK)); } catch { return null; } };
  const restore = (b) => {
    let stop = false;
    const quit = () => { stop = true; };
    window.addEventListener("wheel", quit, { once: true, passive: true });
    window.addEventListener("touchstart", quit, { once: true, passive: true });
    for (const wait of [0, 150, 400, 900, 1600]) setTimeout(() => {
      if (stop) return;
      const els = panel()?.querySelectorAll("*") || [];
      for (const [i, top] of b.tops || []) if (els[i]) els[i].scrollTop = top;
      window.scrollTo(0, b.y || 0);
    }, wait);
  };
  // an open problem needs the width of a small laptop: the sidebar is an icon rail meanwhile
  const html = document.documentElement, RAIL = "data-nav-collapsed";
  let railed = false;
  const rail = (on) => {
    if (on && innerWidth > 900 && innerWidth <= 1100 && !html.hasAttribute(RAIL)) { html.setAttribute(RAIL, ""); railed = true; }
    else if (!on && railed) { html.removeAttribute(RAIL); railed = false; }
  };
  document.addEventListener("click", (e) => { if (e.target.closest?.("#nav_toggle")) railed = false; }, true);
  window.goBack = () => {
    const b = saved();
    const hash = val("session_mode") === "interview" ? "#interview" : b?.hash && b.hash !== "#session" ? b.hash : "#problems";
    if (location.hash === hash) show();
    else location.hash = hash || "#";
  };
  // ---- opening a problem. The workspace is shown at once, under the loader, and the server fills it in one event (open_stored, ui/coding.py).
  // The page only changes here, on the click, so an answer that comes late can never pull anyone back; asking again replaces what was asked before.
  let opening = null;  // what to go back to if it fails
  let asked = "";  // the request for a stored problem sent last; the server names it in its answer (#opened), so an earlier one is never shown for it
  let ahead = false;  // this page load opens a problem, and has not asked for it yet
  const begin = (word) => {
    opening ||= { state: val("session_state"), from: location.hash };
    put("session_state", "starting");
    if (location.hash !== "#session") location.hash = "#session"; else light(lit());
    window.cover(problemReady, { word, now: true });
  };
  window.openFailed = () => {  // the server has already said why
    asked = "";
    const o = opening;
    opening = null;
    const kept = val("attempt_ref");  // empty once the server has cleared the workspace: what was open is no longer here
    put("session_state", kept && o?.state || "");
    if (location.hash === "#session" && o && (!kept || o.from !== "#session")) window.goBack();
    window.uncover();
  };
  const running = () => ["starting", "active", "grading"].includes(val("session_state")) && val("session_mode") === "interview" && !opening;
  window.openPractice = async (url) => {
    const u = new URL(url, location.origin), q = u.searchParams, resume = q.get("resume") || "";
    if (!document.querySelector("#practice_bridge textarea")) { location.href = url; return; }
    if (running() && !(resume && resume === val("attempt_ref")) && !(await window.ask({ title: "Leave your interview?", text: "It is still running. Your chat and code are saved, and Interview shows the way back.", yes: "Open the problem" }))) return;
    if (location.hash !== "#session") remember();
    asked = String(Date.now());
    put("practice_bridge", JSON.stringify({ problem: q.get("retry") || decodeURIComponent(u.pathname.split("/problem/")[1] || ""), resume, fresh: q.has("fresh"), t: asked }));
    begin("Loading");
    setTimeout(() => document.getElementById("practice_bridge_go").click(), 30);
  };
  // links to a problem open it in place instead of reloading the page
  document.addEventListener("click", (e) => {
    const a = e.target.closest?.('a[href*="retry="], a[href*="resume="], a[href^="/problem/"]');
    if (!a || a.target === "_blank" || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
    e.preventDefault();
    window.openPractice(a.getAttribute("href"));
  }, true);
  // ---- what is on screen: the page, its light in the navigation, its title, and the loader until it is complete
  // the whole workspace, not the last problem's: the server has begun the attempt, and the editor and the test cases show it
  const problemReady = (idle) => {
    const s = val("session_state");
    if (location.hash !== "#session") return idle > 80;
    if (ahead || s === "starting" || (asked && val("opened") !== asked)) return false;
    if (s !== "active") return idle > 80;
    if (val("intro_state")) {  // the introduction has the screen, and the problem behind it is not to be seen yet
      if (!document.body.hasAttribute("data-intro")) return false;
      opening = null;
      return true;
    }
    window.syncCases();
    if (!window.editorReady()) return false;
    opening = null;
    return true;
  };
  // the problem is here and its editor is still being downloaded: that ends by itself (editor.js gives up after 12 s)
  window.editorComing = () => location.hash === "#session" && val("session_state") === "active" && (!asked || val("opened") === asked);
  const slugOf = (h) => (h || "").replace(/^#/, "") || "dashboard";
  // the selected entry stays in view in a low window, also when the level card takes room from the list or Admin joins it
  const inView = (a) => a?.scrollIntoView({ block: "nearest" });
  const low = new ResizeObserver(() => inView(document.querySelector(".side-pages a.selected")));
  const light = (page) => {
    if (document.body.dataset.page !== page) {  // the top bar says where this is
      document.body.dataset.page = page;
      const a = [...links()].find((x) => x.dataset.page === page && x.closest(".side-group"));
      document.querySelector(".crumb span")?.replaceChildren(a?.closest(".side-group").querySelector("h2")?.textContent || "");
      document.querySelector(".crumb b")?.replaceChildren(a?.title || "");
    }
    links().forEach((a) => {
      const on = a.dataset.page === page;
      if (a.classList.contains("selected") === on) return;
      a.classList.toggle("selected", on);
      on ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current");
      if (on && a.closest(".side-pages")) inView(a);
    });
  };
  // the page a problem belongs to: an interview to Interview, practice to the page it was opened from, or Problems when it came from a link
  const lit = () => {
    if (val("session_mode") === "interview") return "interview";
    const from = slugOf(saved()?.hash).split("/")[0];
    return !saved() || from === "session" || from === "interview" ? "problems" : from;
  };
  const title = (name) => { const t = name ? `${name} · Prepdeck` : "Prepdeck"; if (document.title !== t) document.title = t; };
  // pages with nothing for a guest: the server refuses their events (ui/account.py GUEST_EVENTS), so they are not asked for
  const LOCKED = {
    profile: "Your profile shows how ready you are, round by round.",
    admin: "This page is for the people who run this site.",
  };
  const guest = () => document.documentElement.hasAttribute("data-guest");
  // the view chosen on Problems is part of the address, so a reload, Back and a link lead to it
  const PARTS = { roadmap: "Roadmap", patterns: "Patterns", all: "All problems", design: "Design", lists: "Lists" };
  window.problemsView = (now) => PARTS[location.hash.split("/")[1]] || now;
  // the filters of All problems are kept for a reload: Gradio starts with empty ones, so the first visit sends these along
  const FILTERS = "problemFilters";
  addEventListener("pagehide", () => {
    const [search, difficulty, tag] = [...document.querySelectorAll("#problems_filters input, #problems_filters textarea")].map((x) => x.value);
    if (tag) sessionStorage.setItem(FILTERS, JSON.stringify({ search, difficulty, tag, page: +(document.querySelector("#problems_all [data-page-now]")?.dataset.pageNow || 0) }));
  });
  window.problemsKept = () => { const kept = sessionStorage.getItem(FILTERS) || ""; sessionStorage.removeItem(FILTERS); return kept; };
  // a lesson starts at its title, wherever the roadmap was scrolled to, and is part of Patterns: Gradio changes the tab without an event
  document.addEventListener("click", (e) => {
    if (!e.target.closest?.('[data-act="ladder"]')) return;
    window.scrollTo(0, 0);
    if (location.hash.startsWith("#problems/")) { history.replaceState(null, "", "#problems/patterns"); sessionStorage.setItem("lastPage", location.hash); }
  });
  // a row of tabs that goes on past its edge fades there
  const TABS = ".segmented .wrap, .choice .wrap, .tabset, #ide .tab-wrapper";
  const fade = (row) => {
    const more = row.scrollWidth - row.clientWidth > 2 ? (row.scrollLeft > 2 ? "start " : "") + (row.scrollLeft + row.clientWidth < row.scrollWidth - 2 ? "end" : "") : "";
    if ((row.dataset.more || "") !== more) row.dataset.more = more;
  };
  document.addEventListener("scroll", (e) => { if (e.target.matches?.(TABS)) fade(e.target); }, true);
  const wide = new ResizeObserver((all) => all.forEach((x) => fade(x.target)));
  document.addEventListener("app:idle", () => document.querySelectorAll(TABS).forEach((row) => wide.observe(row)));
  document.addEventListener("change", (e) => {
    const key = e.target.closest?.("#problems_view") && Object.keys(PARTS).find((k) => PARTS[k] === e.target.closest("label").textContent.trim());
    if (key && location.hash.startsWith("#problems")) { history.replaceState(null, "", "#problems/" + key); sessionStorage.setItem("lastPage", location.hash); }
  });
  // History: the list, or the problem in the address (#history/12), which takes the list's place
  let listTop = 0;
  const openHistory = (id) => {
    const had = document.body.dataset.history || "";
    if (id && !had) listTop = window.scrollY;
    if (id) document.body.dataset.history = id; else delete document.body.dataset.history;
    if (!id) { if (had) requestAnimationFrame(() => window.scrollTo(0, listTop)); return; }
    window.scrollTo(0, 0);
    window.cover((idle) => location.hash !== "#history/" + id || (!!document.querySelector(`#history_detail [data-problem="${CSS.escape(id)}"]`) && idle > 80), { now: true });
    const t = setInterval(() => {
      if (document.body.dataset.history !== id) return clearInterval(t);
      if (!document.getElementById("history_go")) return;
      clearInterval(t);
      document.getElementById("history_go").click();  // it reads the id from the page itself (ui/history.py)
    }, 30);
  };
  const seen = new Set();
  // The introduction before an interview has the screen to itself (intro.js). Set together with the view: a moment later, the problem would flash first.
  const introduce = () => {
    const now = location.hash === "#session" && val("session_mode") === "interview" && val("intro_state");
    if (now) document.body.dataset.intro = now; else delete document.body.dataset.intro;
    return now;
  };
  const show = () => {
    if (window.staysHere?.()) return;
    const hash = location.hash.slice(1), was = document.body.dataset.view, session = hash === "session";
    document.body.dataset.view = session ? "session" : "home";
    introduce();
    window.clearToasts?.();
    if (session !== (was === "session")) rail(session);
    if (was === "session" && !session) { const b = saved(); if (b && b.hash === location.hash) restore(b); }
    const [want, part] = session ? ["interview"] : hash.split("/");
    const locked = guest() && LOCKED[want];
    document.body.toggleAttribute("data-locked", !!locked);
    if (locked) {
      let box = document.getElementById("guest_page");
      if (!box) document.getElementById("main_tabs").appendChild(box = Object.assign(document.createElement("div"), { id: "guest_page", className: "empty" }));
      box.innerHTML = '<b aria-hidden="true"><i></i><i></i><i></i></b><h3>Sign in to keep your work</h3><p></p><a class="cta">Sign in</a>';
      box.querySelector("p").textContent = locked;
      const who = want === "profile" && new URLSearchParams(location.search).get("profile");  // a shared link; only a real username is repeated here
      if (/^[a-z0-9]{3,20}$/i.test(who || "")) {
        box.querySelector("h3").textContent = `Sign in to see ${who}'s profile`;
        box.querySelector("p").textContent = "It shows what they have solved and shared.";
      }
      box.querySelector("a").href = "/login?next=" + encodeURIComponent("/#" + want);
      light(want); title("Sign in"); window.uncover();
      return;
    }
    const all = tabs(), known = all.find((t) => slug(t) === want), b = known || all.find((t) => slug(t) === "dashboard");
    if (!b) return;
    if (!known && hash) history.replaceState(null, "", "#dashboard");
    if (session) {
      if (was !== "session" && val("session_state") === "starting") window.cover(problemReady, { word: "Loading", now: true });
    } else {
      // Gradio builds a page the first time it is opened, and its parts arrive one by one: they stay covered until all are there
      const page = slug(b), first = !seen.has(page);
      seen.add(page);
      if (first && !(want === "history" && part)) window.cover((idle) => idle > 40, { first: true });
      title(b.textContent.trim());
    }
    if (want === "history") openHistory(part || "");
    if (!b.classList.contains("selected")) b.click();
    else if (part && want === "problems") document.querySelectorAll("#problems_view label").forEach((l) => { if (l.textContent.trim() === PARTS[part] && !l.classList.contains("selected")) l.click(); });
    light(session ? lit() : slug(b));
    setTimeout(() => panel()?.querySelectorAll(".segmented label.selected").forEach((l) => { const row = l.parentElement; if (row.scrollWidth > row.clientWidth) row.scrollLeft = l.offsetLeft - (row.clientWidth - l.offsetWidth) / 2; }), 300);  // the chosen tab is in view on a phone
  };
  document.addEventListener("click", (e) => {
    if (!e.target.closest?.(".skip")) return;
    e.preventDefault();
    const p = panel();
    if (p) { p.tabIndex = -1; p.focus(); }
  });
  window.addEventListener("popstate", show);
  window.addEventListener("hashchange", show);
  // A reload keeps you where you were. The page is in the URL; when the URL has none (a bare address, or a sign-in that dropped it) the last one is used.
  const LAST = "lastPage", ACTIVE = "activeAttempt", ENDED = "endedInterview";
  const attempt = sessionStorage.getItem(ACTIVE), query = new URLSearchParams(location.search);
  // What this page load should open: the problem of a link, or, after a reload, the one that was open (it is saved on the server as you work).
  const first = query.has("retry") || query.has("resume") ? location.href : location.hash === "#session" && attempt ? "/?resume=" + encodeURIComponent(attempt) : "";
  if (query.get("back")) sessionStorage.setItem(BACK, JSON.stringify({ hash: "#" + query.get("back") }));
  const last = sessionStorage.getItem(LAST);
  if (first) {
    if (query.toString() && !query.get("back")) sessionStorage.removeItem(BACK);  // opened by link: leaving it leads to Problems
    history.replaceState(null, "", location.pathname + "#session");
  } else if (location.search || location.hash === "#session" || !location.hash) {
    const who = ["", "#profile"].includes(location.hash) && query.get("profile");  // a shared profile: the name is part of the address
    history.replaceState(null, "", who ? `${location.pathname}?profile=${encodeURIComponent(who)}#profile` : location.pathname + (location.hash === "#session" ? (sessionStorage.getItem(ENDED) ? "#history" : "#interview") : location.hash || (last && last !== "#session" ? last : "")));
  }
  const keepPage = () => { if (location.hash !== "#session") sessionStorage.setItem(LAST, location.hash); };
  window.addEventListener("hashchange", keepPage);
  window.addEventListener("popstate", keepPage);
  // which problem is open: the server says it in a hidden box, and it is kept until the interview is over
  let sawActive = false, told = "";
  // The server refuses to save ("12", or "12 newer"): the interview was ended in another browser, the practice went on there, or the attempt was deleted. A second look, because ending it here refuses late saves too.
  let refusals = 0;
  setInterval(async () => {
    const [id, newer] = val("refused").split(" ");
    refusals = id && id === val("attempt_ref") && val("session_state") === "active" && !document.querySelector(".load[data-on]") ? refusals + 1 : 0;
    if (id && val("session_state") !== "active") put("refused", "");  // or it would speak up when a failed grading reopens the interview
    if (refusals !== 3) return;
    const interview = val("session_mode") === "interview";
    put("session_state", "finished");  // read-only from here on (editor.js)
    if (newer) {
      if (await window.ask({ title: "Continued in another browser", text: "There is newer code for this problem, so what you write here is no longer saved. Loading the newer code replaces what you see here.", yes: "Load the newer code", no: "Stay here" })) window.openPractice("/?resume=" + id);
      return;
    }
    if (await window.ask(interview ? { title: "This interview has ended", text: "It was ended in another browser or tab. What you wrote here after that is not saved.", yes: "Open History", no: "Stay here" }
      : { title: "This attempt was deleted", text: "What you write here is no longer saved. Open the problem again to go on with it.", yes: "Open Problems", no: "Stay here" })) location.hash = interview ? "history" : "problems";
  }, 500);
  // the same attempt opened in another tab of this browser: this one stops, or each would overwrite what the other saves
  const tabsOf = new BroadcastChannel("attempt");
  tabsOf.onmessage = async (e) => {
    if (e.data !== val("attempt_ref") || val("session_state") !== "active") return;
    put("session_state", ""); put("attempt_ref", ""); told = "";
    if (location.hash === "#session") window.goBack();
    if (await window.ask({ title: "Continued in another tab", text: "This problem is now open in another tab, so it was closed here.", yes: "Use this tab instead", no: "OK" })) window.openPractice("/?resume=" + e.data);
  };
  setInterval(() => {
    const s = val("session_state"), id = val("attempt_ref");
    if (s === "starting") sessionStorage.removeItem(ENDED);  // a reload now belongs to the new interview, not to the one before it
    if (s === "active" && opening && location.hash !== "#session") opening = null;  // it opened after you had left
    if (s === "active" && id) { if (id !== told) tabsOf.postMessage((told = id)); sessionStorage.setItem(ACTIVE, id); sessionStorage.removeItem(ENDED); sawActive = true; }
    else if (sawActive && ["grading", "finished", ""].includes(s)) {
      if (s && val("session_mode") === "interview") sessionStorage.setItem(ENDED, id);  // a reload leads to its feedback; if grading fails it is active again
      sessionStorage.removeItem(ACTIVE);
      sawActive = false;
    }
  }, 500);
  // An interview takes over the screen (no sidebar) until it is ended; a practice problem is just a page, so the page it was opened from stays lit.
  setInterval(() => {
    const s = val("session_state"), mode = val("session_mode"), inSession = location.hash === "#session", interview = inSession && mode === "interview";
    document.body.toggleAttribute("data-focus", interview && s === "active");
    document.body.toggleAttribute("data-practice", inSession && mode === "practice");
    document.body.toggleAttribute("data-interview", interview);
    const intro = introduce();
    if (!inSession) return;
    light(lit());
    if (intro) title("Introduction");
    else if (s === "active") title(document.querySelector("#problem_description :is(h1, h2, h3)")?.textContent.trim());
  }, 250);
  ahead = !!first;
  window.cover((idle) => document.body.hasAttribute("data-view") && (first ? problemReady(idle) : idle > 80), { now: true });
  const reopen = () => {
    const t = setInterval(() => {
      if (!document.getElementById("practice_bridge_go")) return;
      clearInterval(t);
      const u = new URL(first, location.origin);
      asked = String(Date.now());
      put("practice_bridge", JSON.stringify({ problem: u.searchParams.get("retry") || "", resume: u.searchParams.get("resume") || "", fresh: u.searchParams.has("fresh"), t: asked }));
      opening = { state: "", from: "" };
      put("session_state", "starting");
      ahead = false;
      setTimeout(() => document.getElementById("practice_bridge_go").click(), 30);
    }, 30);
  };
  const wait = setInterval(async () => {
    if (!tabs().length) return;
    clearInterval(wait);
    await window.account;  // a guest does not get every page
    show(); keepPage(); window.reopenViews?.();
    document.querySelectorAll(".side-pages, .side-pages > *").forEach((x) => low.observe(x));
    if (first) reopen();
  }, 50);

  // The interview that is open in this tab, on the Interview page.
  const state = () => val("session_state");
  const CARDS = {
    starting: ["Your problem is being prepared", "Open it"],
    active: ["Your interview is running", "Continue"],
    grading: ["Your interview is being graded", "Open it"],
    finished: ["Your last interview is finished", "View feedback"],
  };
  const set = (el, text) => { if (el.textContent !== text) el.textContent = text; };
  setInterval(() => {
    const card = document.getElementById("resume_card");
    if (!card) return;
    const t = document.querySelector("#session_mode textarea")?.value === "practice" ? null : CARDS[state()];  // a practice problem is not an interview to go back to
    if (card.hidden !== !t) card.hidden = !t;
    const old = document.getElementById("unfinished");
    if (old && old.hidden !== !!t) old.hidden = !!t;  // the same interview, as the server knows it
    if (!t) return;
    const clock = document.getElementById("interview_timer");
    set(card.querySelector("b"), t[0]);
    set(card.querySelector("span"), [document.getElementById("session_name")?.textContent, state() === "active" && clock && !clock.hidden && (clock.textContent === "Time is up" ? "time is up" : `${clock.textContent} left`)].filter(Boolean).join(", "));
    set(card.querySelector("a"), t[1]);
  }, 250);
  // Generate a problem / Next problem: the loader from the click on. A running interview is only replaced after a question.
  document.addEventListener("click", async (e) => {
    const b = e.target.closest?.("#start_btn, #next_btn");
    if (!b || b.disabled) return;
    if (!running() || b.id === "next_btn" || window.sure === b) asked = "";
    if (b.id === "next_btn") return void begin(b.classList.contains("to-build") ? "Opening the codebase" : b.classList.contains("to-review") ? "Handing in your code" : "Writing your problem");
    if (!running() || window.sure === b) { put("session_mode", "interview"); return void begin(document.querySelector('#interview_type_select input[value="ade"]:checked') ? "Preparing your interview" : "Writing your problem"); }
    e.stopImmediatePropagation();
    e.preventDefault();
    if (state() !== "active") { location.hash = "#session"; return; }  // still being prepared or graded: show that
    if (await window.ask({ title: "Start a new interview?", text: "The one you left is still running. Its chat and code stay in History, but it will not be graded.", yes: "Start a new one" })) window.press(b);
  }, true);
})();
