// Learn and Saved: what you read has an address of its own (#learn/solid/open-closed, #saved/12), so Back, a reload and a link lead to it.
// Its page (ui/reader.py) takes the place of the list it was opened from (style.css, body[data-reading]); the list stays as it was left.
(() => {
  const BRIDGE = { learn: "learn_bridge", saved: "saved_bridge" }, WIDE = 1160;  // from this width on the outline stands beside the text (style.css)
  const left = {};  // how far down each list was
  let now = "", before = location.hash;  // what is being read; the address before this one
  const focus = (el) => el?.focus({ preventScroll: true });  // what is read next to a keyboard or a screen reader: the title, a heading, the link you came from
  const asked = () => { const [page, ...rest] = location.hash.slice(1).split("/"), key = rest.join("/"); return BRIDGE[page] && key ? [page, key] : null; };
  const find = ([page, key]) => document.querySelector(`#${page}_view .read[data-key="${CSS.escape(key)}"]`);

  const follow = () => {
    const to = asked(), was = now, from = before, body = document.body;
    before = location.hash;
    now = to ? to.join("/") : "";
    if (now === was) return;
    if (!to) {  // back to the list, or on to another page
      delete body.dataset.reading;
      delete body.dataset.waiting;
      const page = was.split("/")[0];
      if (location.hash === "#" + page) requestAnimationFrame(() => { scrollTo(0, left[page] || 0); focus(document.querySelector(`:is(.kept, .syllabus) a[href="#${CSS.escape(was)}"]`)); });
      return;
    }
    if (from === "#" + to[0]) { left[to[0]] = scrollY; history.replaceState({ list: true }, ""); }  // the list is one step back
    body.dataset.reading = to[0];
    const there = find(to);
    if (there && !there.hasAttribute("data-again")) arrived(there);
    else { body.dataset.waiting = ""; ask(); }
    scrollTo(0, 0);
  };
  const ask = () => {
    const mine = now, to = asked();
    const go = () => {
      if (now !== mine) return true;
      const title = document.querySelector(`#${to[0]}_page .reader-wait h1`);
      if (!title || !document.getElementById(BRIDGE[to[0]] + "_go")) return false;  // the page itself is still being built
      title.textContent = document.querySelector(`a[href="#${CSS.escape(mine)}"] b`)?.textContent || "";
      focus(title);
      post(BRIDGE[to[0]], "open", to[1]);
      return true;
    };
    if (go()) return;
    const t = setInterval(() => go() && clearInterval(t), 30);
  };
  const arrived = (read) => {
    delete document.body.dataset.waiting;
    const title = read.querySelector("h1");
    document.title = `${title.textContent} · Probeora`;
    if (!read.contains(document.activeElement)) focus(title);
    mark();
    if (!read.hasAttribute("data-again")) return;
    const mine = now;  // the text is on its way: ask until it is there, for a minute at most
    let tries = 20;
    const t = setInterval(() => { if (now !== mine || !--tries || !find(asked())?.hasAttribute("data-again")) clearInterval(t); else ask(); }, 3000);
  };
  const leave = () => (history.state?.list ? history.back() : location.replace(`${location.pathname}${location.search}#${now.split("/")[0]}`));

  new MutationObserver(() => {
    document.querySelectorAll(".reader-view .read:not([data-ready])").forEach((read) => {
      read.dataset.ready = "";
      if (innerWidth >= WIDE) read.querySelectorAll(".read-toc").forEach((d) => { d.open = true; });
      if (now && find(asked()) === read) arrived(read);
    });
    document.querySelectorAll(".reader-view [data-gone]:not([data-ready])").forEach((gone) => {
      gone.dataset.ready = "";
      if (now && gone.closest(`#${now.split("/")[0]}_view`)) leave();
    });
    const home = document.querySelector(".learn-home:not([data-ready])");
    if (home) { home.dataset.ready = ""; filter(); }  // the server drew the list again: the words are still in the box
  }).observe(document.documentElement, { childList: true, subtree: true });

  // the title moves into the bar once it is out of sight, and "On this page" shows where you are
  const mark = () => {
    const read = now && find(asked()), bar = read && read.querySelector(".read-bar").getBoundingClientRect().bottom;
    if (!read) return;
    read.toggleAttribute("data-past", read.querySelector("h1").getBoundingClientRect().bottom < bar);
    const links = [...read.querySelectorAll(".read-toc a")], end = innerHeight + scrollY >= document.documentElement.scrollHeight - 2;
    let on = null;
    for (const a of links) if (end || heading(a)?.getBoundingClientRect().top < bar + 40) on = a;
    for (const a of links) if ((a === on) !== a.hasAttribute("aria-current")) a === on ? a.setAttribute("aria-current", "true") : a.removeAttribute("aria-current");
    const list = on?.closest("nav");  // a long outline scrolls by itself
    if (list && list.scrollHeight > list.clientHeight) list.scrollTop = on.offsetTop - list.clientHeight / 2;
  };
  const heading = (a) => a.closest(".read").querySelector(`[id="${CSS.escape(a.dataset.to)}"]`);
  let frame = 0;
  addEventListener("scroll", () => { if (now) frame ||= requestAnimationFrame(() => { frame = 0; mark(); }); }, { passive: true });

  document.addEventListener("click", (e) => {
    if (e.target.closest?.("[data-ask-again]")) { document.body.dataset.waiting = ""; return ask(); }
    const a = e.target.closest?.(".read a");
    if (!a || !fresh(e)) return;
    if (a.matches(".back") && history.state?.list) { e.preventDefault(); history.back(); }
    if (!a.dataset.to) return;
    e.preventDefault();  // the address stays the article's
    const to = heading(a);
    if (!to) return;
    to.scrollIntoView();
    to.tabIndex = -1;
    focus(to);
  });

  // Learn: the search box leaves the topics with those words, and all topics of a section with that name
  const filter = () => {
    const home = document.querySelector(".learn-home"), q = document.querySelector("#learn_search input")?.value.trim().toLowerCase() || "";
    if (!home) return;
    let any = false;
    home.querySelectorAll(".syllabus > section").forEach((s) => {
      const all = s.querySelector("h2").textContent.toLowerCase().includes(q);
      let hit = false;
      s.querySelectorAll("li").forEach((li) => { li.hidden = !all && !li.textContent.toLowerCase().includes(q); hit ||= !li.hidden; });
      s.hidden = !hit;
      any ||= hit;
    });
    home.querySelector(".lead").hidden = !!q;
    home.querySelector(".none").hidden = any;
  };
  document.addEventListener("input", (e) => { if (e.target.matches?.("#learn_search input")) filter(); });

  window.followReading = follow;  // routing.js, on the first page
  addEventListener("popstate", follow);
  addEventListener("hashchange", follow);
})();
