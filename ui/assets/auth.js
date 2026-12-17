// Keeps the session alive: refreshes the 10-minute JWT before it runs out, retries a request that got a 401 once, and goes back
// to /login only when the server says the 1-day refresh token has expired (a dropped connection is retried, not a logout). Also shows who is signed in, with a Log out button, in the sidebar.
(() => {
  const toLogin = () => { if (location.pathname !== "/login") location.replace("/login?next=" + encodeURIComponent(location.pathname + location.hash)); };
  let timer = 0, inflight = null, email = "";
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
    if (res.status !== 401 || /^https?:\/\//.test(url) && !url.startsWith(location.origin) || url.includes("/auth/") || (init && init.body && typeof init.body !== "string")) return res;
    await refresh();
    return realFetch(input, init);
  };

  async function start() {
    let r = await realFetch("/auth/me", { credentials: "same-origin" });
    if (r.status === 401) { await refresh(); r = await realFetch("/auth/me", { credentials: "same-origin" }); }
    if (!r.ok) return;
    const me = await r.json();
    email = me.email;
    schedule(me.exp - Date.now() / 1000);
    mount();
  }

  const box = document.createElement("div");
  box.className = "acct";
  box.innerHTML = '<span class="acct-mail"></span><button type="button" class="acct-out">Log out</button>';
  box.querySelector(".acct-out").onclick = async () => {
    await realFetch("/auth/logout", { method: "POST", credentials: "same-origin" }).catch(() => {});
    location.replace("/login");
  };
  function mount() {
    const wait = setInterval(() => {
      const nav = document.querySelector("#main_tabs > .tab-nav");
      if (!nav) return;
      box.querySelector(".acct-mail").textContent = email;
      box.querySelector(".acct-mail").title = email;
      nav.appendChild(box);
    }, 500);
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) realFetch("/auth/me", { credentials: "same-origin" }).then((r) => (r.status === 401 ? refresh() : r.json().then((m) => schedule(m.exp - Date.now() / 1000)))).catch(() => {}); });

  start().catch(() => {});
})();
