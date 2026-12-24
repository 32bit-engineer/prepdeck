// Dark / light theme: remembered per browser, switched from the sidebar. (first.html sets it before the first paint.)
(() => {
  const KEY = "theme", root = document.documentElement;
  const get = () => { try { return localStorage.getItem(KEY) === "light" ? "light" : "dark"; } catch { return "dark"; } };
  // The article reader is a sandboxed iframe, so its theme has to travel inside its document. The server sends a holder (archive.reader) and the
  // frame enters the page once, complete: changing the document of a frame that still loads can leave Chrome with an empty one.
  const reader = (holder, light) => {
    const { doc, src } = holder.dataset;
    const what = src ? src + (light ? "?theme=light" : "") : light ? doc.replace("<html", '<html data-theme="light"') : doc;
    if (holder.shown === what && holder.firstElementChild) return;
    const f = document.createElement("iframe");
    f.className = "reader";
    f.title = "Article";
    f.setAttribute("sandbox", "allow-popups allow-popups-to-escape-sandbox");  // fixed here, never taken from the page: no scripts, no access to this site
    f.referrerPolicy = "no-referrer";
    f.setAttribute(src ? "src" : "srcdoc", what);
    holder.shown = what;
    holder.classList.remove("ready");  // the placeholder shows until the article has drawn, then the article fades in
    const ready = () => holder.shown === what && holder.classList.add("ready");
    f.addEventListener("load", ready, { once: true });
    setTimeout(ready, 5000);  // a frame that never reports (a blocked or very slow page) still shows what it has
    holder.replaceChildren(f);
  };

  function apply(theme) {
    const light = theme === "light";
    root.dataset.theme = theme;
    document.body?.classList.toggle("dark", !light);
    document.querySelectorAll(".reader-holder").forEach((h) => reader(h, light));
    document.querySelectorAll(".theme-toggle").forEach((b) => { b.title = `Switch to ${light ? "dark" : "light"} mode`; b.setAttribute("aria-label", b.title); });
    try { window.setEditorTheme?.(); } catch {}  // Monaco may not be loaded yet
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
  const mount = () => {
    if (!named && document.querySelector(".theme-toggle")) { named = true; apply(get()); }
    document.querySelectorAll(".reader-holder").forEach((h) => reader(h, get() === "light"));
  };
  new MutationObserver(mount).observe(document.documentElement, { childList: true, subtree: true });
  // opening another topic can swap data-doc on the same holder, which adds no node, so watch that attribute too (reader() only writes on a change, so no loop)
  new MutationObserver((ms) => ms.forEach((m) => m.target.matches(".reader-holder") && reader(m.target, get() === "light"))).observe(document.documentElement, { attributes: true, attributeFilter: ["data-doc", "data-src"], subtree: true });
  addEventListener("DOMContentLoaded", () => { apply(get()); mount(); });

  // Gradio re-scopes every rule inside a media query to the page wrapper, so media queries cannot reach what sits outside it (the sidebar
  // button, toasts, XP pop-ups, dialogs). Those are styled from these two attributes instead.
  for (const [name, query] of [["data-narrow", "(max-width: 900px)"], ["data-phone", "(max-width: 640px)"]]) {
    const m = matchMedia(query), sync = () => root.toggleAttribute(name, m.matches);
    sync();
    m.addEventListener("change", sync);
  }
})();
