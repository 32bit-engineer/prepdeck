// Level, XP and streak in the sidebar on every page, plus a popup when something is earned.
(() => {
  const KEY = "game.seen";
  let state = null, timer = 0, loading = false, again = false;
  const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls || "", textContent: text ?? "" });

  const hud = el("a", "game-hud");
  hud.href = "#achievements";
  hud.innerHTML = '<span class="hud-level"></span><span class="hud-main"><b></b><span class="hud-bar"><i></i></span><small></small></span><span class="hud-row"><span class="hud-streak"></span><span class="hud-quests"></span></span>';
  const render = () => {
    const nav = document.querySelector("#main_tabs > .tab-nav");
    if (!nav || !state) return;
    if (hud.parentElement !== nav) nav.appendChild(hud);
  };
  const fill = (s) => {
    const q = s.quests.filter((x) => x.have >= x.need).length, set = (sel, t) => { hud.querySelector(sel).textContent = t; };
    set(".hud-level", s.level);
    set("b", s.name);
    set("small", s.next ? `${s.to_go} XP to ${s.next}` : `${s.xp} XP`);
    set(".hud-streak", `${s.streak} day streak`);
    set(".hud-quests", `${q}/${s.quests.length} quests`);
    hud.querySelector(".hud-bar i").style.width = s.percent + "%";
    hud.setAttribute("aria-label", `Level ${s.level}, ${s.name}. ${s.xp} XP. Open achievements.`);
  };

  let stack = null;
  const pop = (kind, title, detail) => {
    if (!stack) { stack = el("div", "game-pops"); stack.setAttribute("role", "status"); document.body.appendChild(stack); }
    const p = el("div", `game-pop ${kind}`);
    p.append(el("b", "", title), el("span", "", detail));
    stack.appendChild(p);
    setTimeout(() => p.classList.add("out"), kind === "xp" ? 2800 : 5200);
    setTimeout(() => p.remove(), kind === "xp" ? 2800 : 5200);
  };

  const announce = (s) => {
    const got = s.badges.filter((b) => b.have >= b.need).map((b) => b.name);
    let seen = null;
    try { seen = JSON.parse(localStorage.getItem(KEY)); } catch { /* first visit */ }
    if (seen && Array.isArray(seen.badges)) {  // nothing to celebrate on the very first visit
      if (s.xp > seen.xp) pop("xp", `+${s.xp - seen.xp} XP`, s.next ? `${s.to_go} to ${s.next}` : "Top rank");
      if (s.level > seen.level) pop("level", `Level ${s.level}`, `You are now ${s.name}`);
      got.filter((n) => !seen.badges.includes(n)).slice(0, 3).forEach((n) => pop("badge", "Badge unlocked", n));
    }
    try { localStorage.setItem(KEY, JSON.stringify({ xp: s.xp, level: s.level, badges: got })); } catch { /* private mode */ }
  };

  const refresh = async () => {
    if (loading) { again = true; return; }
    loading = true;
    try {
      const r = await fetch("/game/state", { cache: "no-store" });
      if (r.ok) { state = await r.json(); fill(state); render(); announce(state); }
    } catch { /* server restarting */ }
    loading = false;
    if (again) { again = false; refresh(); }
  };
  const soon = () => { clearTimeout(timer); timer = setTimeout(refresh, 250); };
  document.addEventListener("app:idle", soon);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) soon(); });
  new MutationObserver(render).observe(document.documentElement, { childList: true, subtree: true });
  soon();
})();
