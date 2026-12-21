// Dark / light theme: remembered per browser, applied before the page paints, switched from the sidebar.
(() => {
  const KEY = "theme", root = document.documentElement;
  // phones get the tablet layout, scaled to fit, until there is a real phone layout
  if (Math.min(screen.width, screen.height) < 600) document.querySelector("meta[name=viewport]")?.setAttribute("content", "width=820");
  const get = () => { try { return localStorage.getItem(KEY) === "light" ? "light" : "dark"; } catch { return "dark"; } };
  let button = null;
  // line icons in the sidebar's own style (stroke follows the text colour, so both themes and hover states just work)
  const ICON = (d) => `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
  const MOON = ICON('<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>');
  const SUN = ICON('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>');

  // the article reader is a sandboxed iframe, so its theme has to travel inside its document
  const reader = (f, light) => {
    const s = f.getAttribute("srcdoc") || "", t = s.replace(/^(<!doctype html>)<html[^>]*>/i, `$1<html${light ? ' data-theme="light"' : ""}>`);
    if (t !== s) f.setAttribute("srcdoc", t);
  };

  function apply(theme) {
    const light = theme === "light";
    root.dataset.theme = theme;
    document.body?.classList.toggle("dark", !light);
    document.querySelectorAll("iframe.reader").forEach((f) => reader(f, light));
    if (button) {
      button.innerHTML = (light ? SUN : MOON) + `<span>${light ? "Light theme" : "Dark theme"}</span>`;
      button.setAttribute("aria-label", `Switch to ${light ? "dark" : "light"} theme`);
      button.dataset.theme = theme;
    }
    try { window.setEditorTheme?.(); } catch {}  // Monaco may not be loaded yet
  }

  apply(get());
  addEventListener("storage", (e) => { if (e.key === KEY) apply(get()); });

  const mount = () => {
    const nav = document.querySelector("#main_tabs > .tab-nav");
    if (!nav) return;
    if (!button) {
      button = Object.assign(document.createElement("div"), { className: "theme-toggle", tabIndex: 0 });  // not a <button>: routing.js treats every nav button as a page
      button.setAttribute("role", "button");
      const flip = () => {
        const next = get() === "light" ? "dark" : "light";
        try { localStorage.setItem(KEY, next); } catch {}
        apply(next);
      };
      button.addEventListener("click", flip);
      button.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); flip(); } });
      apply(get());
    }
    if (button.parentElement !== nav) nav.appendChild(button);
    document.querySelectorAll("iframe.reader").forEach((f) => reader(f, get() === "light"));
  };
  new MutationObserver(mount).observe(document.documentElement, { childList: true, subtree: true });
  // opening another topic swaps srcdoc on the same iframe, which adds no node, so watch that attribute too (reader() only writes on a change, so no loop)
  new MutationObserver((ms) => ms.forEach((m) => reader(m.target, get() === "light"))).observe(document.documentElement, { attributes: true, attributeFilter: ["srcdoc"], subtree: true });
  addEventListener("DOMContentLoaded", () => { apply(get()); mount(); });

  // Gradio re-scopes every rule inside a media query to the page wrapper, so media queries cannot reach what sits outside it (the sidebar
  // button, toasts, XP pop-ups). Those are styled from these two attributes instead.
  for (const [name, query] of [["data-narrow", "(max-width: 900px)"], ["data-phone", "(max-width: 640px)"]]) {
    const m = matchMedia(query), sync = () => root.toggleAttribute(name, m.matches);
    sync();
    m.addEventListener("change", sync);
  }
})();
