// Dark / light theme: remembered per browser, switched from the sidebar. (first.html sets it before the first paint.)
(() => {
  const KEY = "theme", root = document.documentElement;
  const get = () => { try { return localStorage.getItem(KEY) === "light" ? "light" : "dark"; } catch { return "dark"; } };
  function apply(theme) {
    const light = theme === "light";
    root.toggleAttribute("data-switching", true);  // first.html: every colour changes at once, nothing fades behind the rest
    root.dataset.theme = theme;
    document.body?.classList.toggle("dark", !light);
    document.querySelectorAll(".theme-toggle").forEach((b) => { b.title = `Switch to ${light ? "dark" : "light"} mode`; b.setAttribute("aria-label", b.title); });
    try { window.setEditorTheme?.(); } catch {}  // Monaco may not be loaded yet
    getComputedStyle(root).color;  // takes the new colours in while nothing may fade
    requestAnimationFrame(() => root.toggleAttribute("data-switching", false));
  }

  apply(get());
  addEventListener("storage", (e) => { if (e.key === KEY) apply(get()); });

  document.addEventListener("click", (e) => {
    if (!e.target.closest?.(".theme-toggle")) return;
    const next = get() === "light" ? "dark" : "light";
    try { localStorage.setItem(KEY, next); } catch {}
    apply(next);
  });
  let named = false;
  const mount = () => { if (!named && document.querySelector(".theme-toggle")) { named = true; apply(get()); } };
  new MutationObserver(mount).observe(document.documentElement, { childList: true, subtree: true });
  addEventListener("DOMContentLoaded", () => { apply(get()); mount(); });

  // Gradio re-scopes every rule inside a media query to the page wrapper, so media queries cannot reach what sits outside it (the sidebar
  // button, toasts, XP pop-ups, dialogs). Those are styled from these two attributes instead.
  for (const [name, query] of [["data-narrow", "(max-width: 900px)"], ["data-phone", "(max-width: 640px)"]]) {
    const m = matchMedia(query), sync = () => root.toggleAttribute(name, m.matches);
    sync();
    m.addEventListener("change", sync);
  }
})();
