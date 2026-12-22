// The open page lives in the URL (#history, #progress, ...), so refresh, Back/Forward and bookmarks work.
// The Interview tab holds two pages: #interview is the home form, #session is the problem being solved.
(() => {
  const tabs = () => [...document.querySelectorAll("#main_tabs > .tab-nav button")];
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
  window.goBack = () => {
    const b = saved();
    const hash = b?.hash || "#interview";
    if (location.hash === hash) show();
    else location.hash = hash || "#";
  };
  window.openPractice = (url) => {
    const u = new URL(url, location.origin), q = u.searchParams, id = u.pathname.match(/^\/problem\/(\d+)$/);
    const box = document.querySelector("#practice_bridge textarea");
    const s = document.querySelector("#session_state textarea")?.value || "";
    if (!box) { location.href = url; return; }
    if (s === "starting" || s === "grading") { location.hash = "#interview"; return; }  // the home page explains why it has to wait
    remember();
    window.__allowStart = true;
    box.value = JSON.stringify({ retry: id ? id[1] : q.get("retry") || "", resume: q.get("resume") || "", t: Date.now() });
    box.dispatchEvent(new Event("input", { bubbles: true }));
    setTimeout(() => document.getElementById("practice_bridge_go")?.click(), 60);
  };
  window.pressStart = () => {
    let tries = 40;
    const t = setInterval(() => {
      const b = document.getElementById("start_btn");
      if (b && ["Practice this problem", "Resume as practice"].includes(b.textContent.trim()) && !b.disabled) { clearInterval(t); b.click(); }
      else if (!--tries) clearInterval(t);
    }, 100);
  };
  // links to a stored problem open it in place instead of reloading the page
  document.addEventListener("click", (e) => {
    const a = e.target.closest?.('a[href*="retry="], a[href*="resume="], a[href^="/problem/"]:not([data-bridge])');
    if (!a || a.target === "_blank" || e.metaKey || e.ctrlKey || e.shiftKey || e.button) return;
    e.preventDefault();
    window.openPractice(a.getAttribute("href"));
  }, true);
  const show = () => {
    const hash = location.hash.slice(1);
    const was = document.body.dataset.view;
    document.body.dataset.view = hash === "session" ? "session" : "home";
    if (was === "session" && hash !== "session") { const b = saved(); if (b && b.hash === location.hash) restore(b); }
    const want = (hash === "session" ? "interview" : hash) || (/[?&](retry|resume)=/.test(location.search) ? "interview" : "");
    const all = tabs(), b = all.find((t) => slug(t) === want) || all[0];
    if (b && !b.classList.contains("selected")) b.click();
  };
  // Each sidebar page is also a real link laid over its button, so the browser's own right-click menu and Ctrl/Cmd-click open it in a new tab.
  const href = (b) => location.pathname + (b === tabs()[0] ? "" : "#" + slug(b));
  const linkTabs = () => tabs().forEach((b) => {
    let a = b.querySelector("a.tab-link");
    if (!a) { a = Object.assign(document.createElement("a"), { className: "tab-link", tabIndex: -1 }); a.setAttribute("aria-hidden", "true"); b.append(a); }
    if (a.getAttribute("href") !== href(b)) a.setAttribute("href", href(b));
  });
  new MutationObserver(linkTabs).observe(document.body, { childList: true, subtree: true });
  document.addEventListener("click", (e) => {
    const l = e.target.closest?.("a.tab-link");
    if (l && !(e.metaKey || e.ctrlKey || e.shiftKey || e.button)) e.preventDefault();  // a plain click is the button's job
    const b = e.target.closest?.("#main_tabs > .tab-nav button");
    if (!b || !e.isTrusted) return;
    const hash = b === tabs()[0] ? "" : "#" + slug(b);
    if (hash !== location.hash) history.pushState(null, "", location.pathname + location.search + hash);
    sessionStorage.setItem("lastPage", hash);
    document.body.dataset.view = "home";
  }, true);
  window.addEventListener("popstate", show);
  window.addEventListener("hashchange", show);
  // A reload keeps you where you were. The page is in the URL; when the URL has none (a bare address, or a sign-in that dropped it) the last one is used.
  const LAST = "lastPage", ACTIVE = "activeAttempt";
  const attempt = sessionStorage.getItem(ACTIVE);
  if (location.hash === "#session") {
    // an open problem is saved on the server as you work (code, tests, chat, language): reopen it as practice, like Resume does
    if (attempt && !/[?&](retry|resume)=/.test(location.search)) { location.replace(location.pathname + "?resume=" + encodeURIComponent(attempt) + "#interview"); return; }
    history.replaceState(null, "", location.pathname + location.search + "#interview");
  } else if (!location.hash && !/[?&](retry|resume)=/.test(location.search)) {
    const last = sessionStorage.getItem(LAST);
    if (last && last !== "#session") history.replaceState(null, "", location.pathname + location.search + last);
  }
  // Reopening a problem (after a reload, or from a link) passes through the Interview home form for a moment. Keep the page blank
  // until the problem itself is on screen, so nothing else flashes first. The timeout is only for a reopen that fails.
  if (/[?&](retry|resume)=/.test(location.search)) {
    const root = document.documentElement, clear = () => { delete root.dataset.resuming; window.removeEventListener("hashchange", onHash); };
    const onHash = () => { if (location.hash === "#session") clear(); };
    root.dataset.resuming = "1";
    window.addEventListener("hashchange", onHash);
    setTimeout(clear, 12000);
  }
  const keepPage = () => { if (location.hash !== "#session") sessionStorage.setItem(LAST, location.hash); };
  window.addEventListener("hashchange", keepPage);
  window.addEventListener("popstate", keepPage);
  // which problem is open: the server says it in a hidden box, and it is kept until the interview is over
  let sawActive = false;
  setInterval(() => {
    const s = document.querySelector("#session_state textarea")?.value || "", id = document.querySelector("#attempt_ref textarea")?.value || "";
    if (s === "active" && id) { sessionStorage.setItem(ACTIVE, id); sawActive = true; }
    else if (sawActive && (s === "finished" || s === "")) { sessionStorage.removeItem(ACTIVE); sawActive = false; }
  }, 500);
  // An interview takes over the screen (no sidebar) until it is ended; a practice problem is just a page, so the tab it was opened from stays lit.
  const slugOf = (h) => (h || "").replace(/^#/, "") || "dashboard";
  setInterval(() => {
    const s = document.querySelector("#session_state textarea")?.value || "", mode = document.querySelector("#session_mode textarea")?.value || "";
    const inSession = location.hash === "#session", active = s === "active" || s === "starting";
    const focus = inSession && active && mode === "interview", practice = inSession && mode === "practice";
    document.body.toggleAttribute("data-focus", focus);
    document.body.toggleAttribute("data-practice", practice);
    document.body.toggleAttribute("data-interview", inSession && mode === "interview");
    const from = practice ? slugOf(saved()?.hash) : "";
    tabs().forEach((t) => t.classList.toggle("origin", practice && slug(t) === (from === "session" || from === "interview" ? "problems" : from)));
  }, 250);
  // Between pressing Generate and the problem being ready, show one calm loading screen instead of empty panels (and, for an interview, without the sidebar).
  const preparing = () => {
    const on = location.hash === "#session" && (document.querySelector("#session_state textarea")?.value || "") === "starting";
    document.body.toggleAttribute("data-preparing", on);
    if (on && document.querySelector("#session_mode textarea")?.value === "interview") document.body.setAttribute("data-focus", "");
    requestAnimationFrame(preparing);
  };
  preparing();
  const wait = setInterval(() => { if (tabs().length) { clearInterval(wait); show(); keepPage(); window.reopenViews?.(); } }, 100);

  // "Resume" card on the home page, and a second click before a running interview is replaced.
  const state = () => document.querySelector("#session_state textarea")?.value || "";
  const CARDS = {
    starting: ["Your problem is being prepared.", "Open it"],
    active: ["You have a problem open.", "Go back to it"],
    grading: ["Your interview is being graded.", "Open it"],
    finished: ["Your last interview is finished.", "View feedback"],
  };
  let armedUntil = 0, note = "";
  const set = (el, text) => { if (el.textContent !== text) el.textContent = text; };
  setInterval(() => {
    const card = document.getElementById("resume_card");
    if (!card) return;
    const t = document.querySelector("#session_mode textarea")?.value === "practice" ? null : CARDS[state()];  // a practice problem is not an interview to go back to
    card.hidden = !t;
    if (!t) return;
    set(card.querySelector("span"), t[0]);
    set(card.querySelector("a"), t[1]);
    set(card.querySelector("p"), Date.now() < armedUntil ? note : "");
  }, 250);
  document.addEventListener("click", (e) => {
    if (!e.target.closest?.("#start_btn")) return;
    const s = state();
    if (!["starting", "active", "grading"].includes(s)) return;
    if (s === "active" && (Date.now() < armedUntil || window.__allowStart || document.querySelector("#session_mode textarea")?.value === "practice")) { armedUntil = 0; window.__allowStart = false; return; }  // practice is never a running interview to protect
    e.stopImmediatePropagation();
    e.preventDefault();
    note = {
      starting: "You can start another interview once this one is ready.",
      grading: "Wait for the grade to finish before starting another interview.",
      active: "Starting a new interview leaves this one, and code you have not sent or submitted will be lost. Click again to go ahead.",
    }[s];
    armedUntil = Date.now() + 6000;
  }, true);
})();
