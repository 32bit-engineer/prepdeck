// Level and XP in the sidebar and the drawer, plus a message when something is earned.
(() => {
  const KEY = "game.seen";
  let timer = 0, loading = false, again = false;
  const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls || "", textContent: text ?? "" });

  const fill = (s) => document.querySelectorAll(".game-hud-slot").forEach((slot) => {
    if (!slot.firstChild) slot.innerHTML = '<a href="#achievements"><span class="hud-top"><b></b><small></small></span><span class="hud-bar"><i></i></span><small></small></a>';
    const a = slot.firstChild, [level, next] = a.querySelectorAll("small");
    a.querySelector("b").textContent = s.name;
    level.textContent = `Level ${s.level}`;
    next.textContent = s.next ? `${s.to_go.toLocaleString("en-US")} XP to level ${s.level + 1}` : `${s.xp.toLocaleString("en-US")} XP`;
    a.querySelector(".hud-bar i").style.width = s.percent + "%";
    a.setAttribute("aria-label", `Level ${s.level}, ${s.name}. ${s.xp} XP. Open achievements.`);
  });

  // one message at a time: XP earned while it is up is added to it
  let stack = null, xp = 0, notes = [], out = 0;
  const pop = (more, lines) => {
    if (!stack) { stack = el("div", "game-pops"); stack.setAttribute("role", "status"); document.body.appendChild(stack); }
    xp += more; notes.push(...lines);
    const p = el("div", "game-pop", xp ? `+${xp} XP` : notes[0]);
    p.append(...notes.slice(xp ? 0 : 1).map((t) => el("span", "", t)));
    stack.replaceChildren(p);
    clearTimeout(out);
    out = setTimeout(() => { stack.replaceChildren(); xp = 0; notes = []; }, 4000);
  };

  const announce = (s, who) => {
    const got = s.badges.filter((b) => b.have >= b.need).map((b) => b.name);
    let seen = null;
    try { seen = JSON.parse(localStorage.getItem(KEY)); } catch { /* first visit */ }
    if (seen && seen.who === who && Array.isArray(seen.badges)) {  // nothing to celebrate on a first visit, or when someone else signs in
      const lines = s.level > seen.level ? [`Level ${s.level}: ${s.name}`] : [];
      lines.push(...got.filter((n) => !seen.badges.includes(n)).slice(0, 3).map((n) => `New badge: ${n}`));
      const said = !lines.length && [...document.querySelectorAll(".page .quiz, .page .result")].some((q) => q.offsetParent);  // the quiz shows its own points
      if ((s.xp > seen.xp || lines.length) && !said) pop(Math.max(0, s.xp - seen.xp), lines);
    }
    try { localStorage.setItem(KEY, JSON.stringify({ who, xp: s.xp, level: s.level, badges: got })); } catch { /* private mode */ }
  };

  const refresh = async () => {
    if (loading) { again = true; return; }
    loading = true;
    try {
      const who = await window.account, r = await fetch("/game/state", { cache: "no-store" });
      if (r.ok) { const s = await r.json(); fill(s); announce(s, who); }
    } catch { /* server restarting */ }
    loading = false;
    if (again) { again = false; refresh(); }
  };
  const soon = () => { clearTimeout(timer); timer = setTimeout(refresh, 250); };
  document.addEventListener("app:idle", soon);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) soon(); });
  soon();
})();
