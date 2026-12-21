// Keeps the session alive: refreshes the 10-minute JWT before it runs out, retries a request that got a 401 once, and goes back
// to /login only when the server says the 1-day refresh token has expired (a dropped connection is retried, not a logout). Also shows who is signed in, with a Log out button, in the sidebar.
(() => {
  const toLogin = () => { if (location.pathname !== "/login") location.replace("/login?next=" + encodeURIComponent(location.pathname + location.hash)); };
  let timer = 0, inflight = null, email = "", username = "";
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

  window.fetch = async (input, init) => {
    const res = await realFetch(input, init);
    const url = typeof input === "string" ? input : input.url || "";
    if (res.status !== 401 || !email || /^https?:\/\//.test(url) && !url.startsWith(location.origin) || url.includes("/auth/") || (init && init.body && typeof init.body !== "string")) return res;
    await refresh();
    return realFetch(input, init);
  };

  async function start() {
    let r = await realFetch("/auth/me", { credentials: "same-origin" });
    if (r.status === 401) {  // try the refresh cookie; without one this is simply a visitor, who gets a way in and stays on the page
      if ((await realFetch("/auth/refresh", { method: "POST", credentials: "same-origin" })).ok) r = await realFetch("/auth/me", { credentials: "same-origin" });
      if (r.status === 401) return visitor();
    }
    if (!r.ok) return;
    const me = await r.json();
    email = me.email;
    username = me.username;
    schedule(me.exp - Date.now() / 1000);
    mount();
    if (!username) askName();
  }

  // accounts made before usernames: a dialog that stays until one is saved (the server enforces it where the name is used)
  function askName() {
    const dlg = document.createElement("dialog");
    dlg.id = "name_dialog";
    dlg.setAttribute("aria-labelledby", "name_title");
    dlg.innerHTML = '<form><h2 id="name_title">Choose a username</h2><p>It is shown on the solutions you share. 3 to 20 letters and digits.</p>' +
      '<input name="username" aria-label="Username" autocomplete="nickname" autocapitalize="off" spellcheck="false" minlength="3" maxlength="20" pattern="[A-Za-z0-9]{3,20}" title="3 to 20 letters and digits" required autofocus>' +
      '<p class="bad" role="alert"></p><button class="save">Save</button><button type="button" class="leave">Log out</button></form>';
    const say = (t) => { dlg.querySelector(".bad").textContent = t; };
    dlg.addEventListener("cancel", (e) => e.preventDefault());  // Escape
    dlg.addEventListener("close", () => { if (!username) dlg.showModal(); });  // a browser may close it anyway on a second Escape
    dlg.addEventListener("keydown", (e) => e.stopPropagation());  // the page's shortcuts wait too
    dlg.querySelector(".leave").onclick = () => box.querySelector(".acct-out").click();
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
        box.querySelector(".acct-mail").textContent = data.username || email;
      } catch { say("Could not save it. Check your connection and try again."); }
    };
    document.body.appendChild(dlg);
    dlg.showModal();
  }

  // after the Profile page changes the name
  window.refreshAccount = () => realFetch("/auth/me", { credentials: "same-origin" }).then((r) => r.ok && r.json()).then((me) => {
    if (me) { username = me.username; box.querySelector(".acct-mail").textContent = username || me.email; }
  }).catch(() => {});

  function visitor() {
    box.innerHTML = '<span class="acct-mail">Browsing as a guest</span><a class="acct-in" href="/login">Sign in</a>';
    mount("Guest");
  }

  const box = document.createElement("div");
  box.className = "acct";
  box.innerHTML = '<span class="acct-mail"></span><button type="button" class="acct-out">Log out</button>';
  box.querySelector(".acct-out").onclick = async () => {
    await realFetch("/auth/logout", { method: "POST", credentials: "same-origin" }).catch(() => {});
    location.replace("/login");
  };
  function mount(guest) {
    const wait = setInterval(() => {
      const nav = document.querySelector("#main_tabs > .tab-nav");
      if (!nav) return;
      box.querySelector(".acct-mail").textContent = guest ? "Browsing as a guest" : username || email;
      box.querySelector(".acct-mail").title = email;
      nav.appendChild(box);
    }, 500);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden && email) realFetch("/auth/me", { credentials: "same-origin" }).then((r) => (r.status === 401 ? refresh() : r.json().then((m) => schedule(m.exp - Date.now() / 1000)))).catch(() => {}); });

  start().catch(() => {});
})();
