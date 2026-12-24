// The search in the top bar (Cmd K or Ctrl K): pages, actions, every problem in the bank, and the Learn topics. A result is a real link, so routing.js opens it like any other.
(() => {
  const mac = /Mac|iPhone|iPad/.test(navigator.platform);
  let box, input, list, said, at = 0, timer, asked = 0, last = [];
  const pages = () => [...document.querySelectorAll(".side-group a[data-page]:not([hidden])")].filter((a) => a.closest(".side")).map((a) => ({
    label: a.dataset.page === "interview" ? "New interview" : a.title, note: a.closest(".side-group").querySelector("h2")?.textContent || "", href: a.getAttribute("href") }));
  const actions = () => [
    { label: "Mystery problem", note: "Practice", href: "/problem/mystery" },
    { label: document.documentElement.dataset.theme === "light" ? "Switch to dark mode" : "Switch to light mode", note: "Appearance", run: () => document.querySelector(".theme-toggle").click() },
  ];
  const mark = (i) => {
    const all = list.querySelectorAll("[role=option]");
    input.setAttribute("aria-expanded", String(!!all.length));
    if (!all.length) return input.removeAttribute("aria-activedescendant");
    at = (i + all.length) % all.length;
    all.forEach((o, n) => o.setAttribute("aria-selected", String(n === at)));
    input.setAttribute("aria-activedescendant", all[at].id);
    all[at].scrollIntoView({ block: "nearest" });
  };
  const draw = (groups, none, chosen) => {
    list.replaceChildren();
    let n = 0, start = 0;
    for (const [name, items] of groups) {
      if (!items.length) continue;
      const group = Object.assign(document.createElement("div"), { role: "group", ariaLabel: name });
      group.append(Object.assign(document.createElement("h3"), { textContent: name, ariaHidden: "true" }));  // the group carries the name
      for (const it of items) {
        const o = document.createElement(it.href ? "a" : "button");
        if (it.href) o.href = it.href; else o.type = "button";
        if (chosen && it.href === chosen) start = n;
        Object.assign(o, { id: `find_${n++}`, role: "option", tabIndex: -1 });
        o.append(Object.assign(document.createElement("span"), { textContent: it.label }), Object.assign(document.createElement("small"), { textContent: it.note }));
        o.addEventListener("click", () => { box.close(); it.run?.(); });
        group.append(o);
      }
      list.append(group);
    }
    said.textContent = n ? "" : none;
    mark(start);
  };
  const find = () => {
    const text = input.value.trim(), low = text.toLowerCase(), mine = ++asked;
    const near = [...pages(), ...actions()].filter((i) => i.label.toLowerCase().includes(low));
    clearTimeout(timer);
    if (!text) return draw([["Go to", near]]);
    // what was found before and still has the words stays, so the list does not blink with every letter
    draw([["Go to", near], ...last.map(([name, items]) => [name, items.filter((i) => i.label.toLowerCase().includes(low))])], "Searching");
    timer = setTimeout(async () => {
      let found = null;
      try { const r = await fetch("/search?q=" + encodeURIComponent(text)); if (r.ok) found = await r.json(); } catch {}
      if (mine !== asked || !box.open) return;  // an answer to what was typed before
      last = found ? [["Problems", found.problems.map((p) => ({ label: `${p.num}. ${p.title}`, note: p.difficulty, href: "/problem/" + encodeURIComponent(p.slug) }))],
        ["Learn", found.topics.map((t) => ({ label: t.title, note: t.group, href: "#learn/" + t.key }))]] : [];
      draw([["Go to", near], ...last], found ? "Nothing with that name. Try a problem title, its number, a topic or a page." : "The search did not answer. Try again.",
        list.querySelector("[aria-selected=true]")?.getAttribute("href"));
    }, 140);
  };
  const open = () => {
    if (!box) {
      box = document.createElement("dialog");
      box.className = "palette";
      box.setAttribute("aria-label", "Search");
      box.innerHTML = '<input type="text" enterkeyhint="go" role="combobox" aria-label="Search problems, topics and pages" aria-expanded="true" aria-controls="find_list" aria-autocomplete="list" autocomplete="off" spellcheck="false" placeholder="Search problems, topics and pages"><div id="find_list" role="listbox" aria-label="Results"></div><p role="status"></p>';
      [input, list, said] = box.children;
      input.addEventListener("input", find);
      list.addEventListener("pointermove", (e) => {  // one lit row, for the mouse and the keys alike
        const o = e.target.closest("[role=option]");
        if (o && o.ariaSelected !== "true") mark([...list.querySelectorAll("[role=option]")].indexOf(o));
      });
      box.addEventListener("click", (e) => { if (e.target === box) box.close(); });
      box.addEventListener("keydown", (e) => {
        if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); mark(at + (e.key === "ArrowDown" ? 1 : -1)); }
        else if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); list.querySelector("[aria-selected=true]")?.click(); }
      });
      document.body.append(box);
    }
    document.querySelector(".drawer[open]")?.close();
    input.value = "";
    find();
    box.showModal();
    input.focus();
  };
  document.addEventListener("click", (e) => { if (e.target.closest?.(".find")) open(); });
  // not in an open problem: the shortcut belongs to its editor, and an interview is not left by a shortcut
  document.addEventListener("keydown", (e) => {
    if (e.key?.toLowerCase() !== "k" || !(e.metaKey || e.ctrlKey) || e.shiftKey || e.altKey || e.defaultPrevented) return;
    if (document.body.dataset.view !== "home" || document.querySelector("dialog[open]:not(.drawer, .palette)") || e.target.closest?.(".monaco-editor, #post_editor")) return;
    e.preventDefault();
    box?.open ? box.close() : open();
  });
  const wait = setInterval(() => {
    const keys = document.querySelectorAll(".find kbd");
    if (!keys.length) return;
    clearInterval(wait);
    keys.forEach((k) => { k.textContent = mac ? "Cmd K" : "Ctrl K"; });
  }, 100);
})();
