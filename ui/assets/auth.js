// Keeps the session alive: refreshes the 10-minute JWT before it runs out, retries a request that got a 401 once, and goes back
// to /login only when the server says the 1-day refresh token has expired (a dropped connection is retried, not a logout). Also shows who is signed in, in the sidebar and the drawer (ui/nav.py).
(() => {
  const toLogin = () => { if (location.pathname !== "/login") location.replace("/login?ended=1&next=" + encodeURIComponent(location.pathname + location.search + location.hash)); };
  let timer = 0, inflight = null, email = "", username = "", admin = false;
  const realFetch = window.fetch.bind(window);

  function refresh() {  // one refresh at a time per tab; the cookies carry the tokens
    inflight ||= realFetch("/auth/refresh", { method: "POST", credentials: "same-origin" })
      .then(async (r) => {
        if (r.status === 401) { toLogin(); throw new Error("expired"); }  // the refresh token's day is over
        if (!r.ok) throw new Error("retry");
        const t = await r.json(); schedule(t.expires_in); return true;
      })
      .catch((e) => { if (e.message !== "expired") schedule(75); throw e; })  // server busy or offline: try again shortly
      .finally(() => { inflight = null; });
    return inflight;
  }
  function schedule(seconds) {
    clearTimeout(timer);
    timer = setTimeout(() => refresh().catch(() => {}), Math.max(5, seconds - 60) * 1000);
  }

  // earlier versions let Gradio record every call (searches, results) in this browser
  try { Object.keys(localStorage).filter((k) => k.startsWith("gradio:run-history")).forEach((k) => localStorage.removeItem(k)); } catch { /* storage is off */ }

  window.fetch = async (input, init) => {
    const res = await realFetch(input, init);
    const url = typeof input === "string" ? input : input.url || "";
    if (res.status !== 401 || !email || /^https?:\/\//.test(url) && !url.startsWith(location.origin) || url.includes("/auth/") || (init && init.body && typeof init.body !== "string")) return res;
    await refresh();
    return realFetch(input, init);
  };

  // back to this page after signing in; an open problem has no address of its own, so the server names it (account.bring_work)
  document.addEventListener("click", (e) => {
    const a = e.target.closest?.('a[href^="/login"]');
    if (!a) return;
    const to = new URL(a.href);
    to.searchParams.set("next", location.pathname + location.search + location.hash);
    a.href = to.pathname + to.search;
    a.target = "_self";  // Gradio opens links in a toast in a new tab
  }, true);

  async function start() {
    let r = await realFetch("/auth/me", { credentials: "same-origin" });
    if (r.status === 401) {  // try the refresh cookie; without one this is simply a visitor, who gets a way in and stays on the page
      if ((await realFetch("/auth/refresh", { method: "POST", credentials: "same-origin" })).ok) r = await realFetch("/auth/me", { credentials: "same-origin" });
      if (r.status === 401) return visitor();
    }
    if (!r.ok) return null;
    const me = await r.json();
    email = me.email;
    username = me.username;
    admin = !!me.admin;
    schedule(me.exp - Date.now() / 1000);
    // what this tab remembers (open page, open problem, unsent code) belongs to one account
    const before = sessionStorage.getItem("account");
    if (before && before !== email) forget();
    sessionStorage.setItem("account", email);
    mount();
    if (!username) askName();
    return email;
  }

  // accounts made before usernames: a dialog that stays until one is saved (the server enforces it where the name is used)
  function askName() {
    const dlg = document.createElement("dialog");
    dlg.id = "name_dialog";
    dlg.setAttribute("aria-labelledby", "name_title");
    dlg.innerHTML = '<form><h2 id="name_title">Choose a username</h2><p>It is shown on the solutions you share. 3 to 20 letters and digits.</p>' +
      '<input name="username" aria-label="Username" autocomplete="nickname" autocapitalize="off" spellcheck="false" minlength="3" maxlength="20" pattern="[A-Za-z0-9]{3,20}" title="3 to 20 letters and digits" required autofocus>' +
      '<p class="bad" role="alert"></p><button class="save primary">Save</button><button type="button" class="leave">Log out</button></form>';
    const say = (t) => { dlg.querySelector(".bad").textContent = t; };
    dlg.addEventListener("cancel", (e) => e.preventDefault());  // Escape
    dlg.addEventListener("close", () => { if (!username) dlg.showModal(); });  // a browser may close it anyway on a second Escape
    dlg.addEventListener("keydown", (e) => e.stopPropagation());  // the page's shortcuts wait too
    dlg.querySelector(".leave").onclick = logout;
    dlg.querySelector("form").onsubmit = async (e) => {
      e.preventDefault();
      const post = () => realFetch("/auth/username", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: dlg.querySelector("input").value }) });
      try {
        let r = await post();
        if (r.status === 401) { await refresh(); r = await post(); }
        const data = await r.json();
        if (!r.ok && !(r.status === 409 && data.error.startsWith("You already"))) return say(data.error);
        username = data.username || "set";  // already chosen in another tab
        dlg.close(); dlg.remove();
        paint();
      } catch { say("Could not save it. Check your connection and try again."); }
    };
    document.body.appendChild(dlg);
    dlg.showModal();
  }

  // after the Profile page changes the name
  window.refreshAccount = () => realFetch("/auth/me", { credentials: "same-origin" }).then((r) => r.ok && r.json()).then((me) => {
    if (me) { username = me.username; paint(); }
  }).catch(() => {});

  function visitor() {
    document.documentElement.toggleAttribute("data-guest", true);
    mount();
    return "guest";
  }

  const forget = () => { sessionStorage.clear(); localStorage.removeItem("game.seen"); };
  async function logout() {
    await realFetch("/auth/logout", { method: "POST", credentials: "same-origin" }).catch(() => {});
    forget();
    addEventListener("pagehide", () => sessionStorage.clear());  // the page still runs until /login answers, and writes the open problem and the filters again
    location.replace("/login");
  }
  document.addEventListener("click", (e) => { if (e.target.closest?.(".acct-out")) logout(); });
  function paint() {
    const name = username || email || "Guest";
    document.querySelectorAll(".acct-name").forEach((a) => {
      a.querySelector("span").textContent = name;
      a.querySelector("i").textContent = name[0];
      a.title = email || "Browsing as a guest";
    });
  }
  function mount() {
    const wait = setInterval(() => {
      if (!document.querySelector(".acct-name")) return;
      clearInterval(wait);
      paint();
      document.querySelectorAll('[data-page="admin"]').forEach((a) => { a.hidden = !admin; });  // only the link: the server checks every admin request
    }, 100);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && email) realFetch("/auth/me", { credentials: "same-origin" }).then((r) => (r.status === 401 ? refresh() : r.json().then((m) => schedule(m.exp - Date.now() / 1000)))).catch(() => {}); });

  window.account = start().catch(() => null);  // who is here: an e-mail address, "guest", or null when it could not be asked
})();
