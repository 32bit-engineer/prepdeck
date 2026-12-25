// "Add to list" buttons (anywhere in the app) open one shared dialog.
(() => {
  const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls || "", textContent: text ?? "" });
  let dialog = null, ref = "";

  const build = () => {
    dialog = el("dialog", "list-dialog");
    dialog.setAttribute("aria-labelledby", "list_dialog_title");
    dialog.innerHTML = `<div class="ld-head"><div><h3 id="list_dialog_title">Add to a list</h3><p></p></div></div>
      <div class="ld-items"></div>
      <form class="ld-new"><input type="text" maxlength="60" placeholder="New list, e.g. Revise before Friday" aria-label="New list name"><button type="submit" class="primary">Create and add</button></form>
      <p class="ld-error" role="alert"></p>
      <div class="ld-foot"><a href="#problems">Your lists are on the Problems page</a><button type="button" class="ld-done">Done</button></div>`;
    dialog.querySelector(".ld-done").onclick = () => dialog.close();
    dialog.querySelector(".ld-foot a").onclick = () => dialog.close();
    dialog.querySelector("form").onsubmit = async (e) => {
      e.preventDefault();
      const input = dialog.querySelector(".ld-new input");
      if (await send({ name: input.value })) input.value = "";
    };
    dialog.addEventListener("close", () => {  // the My lists view may be on screen behind the dialog
      const view = document.getElementById("problems_lists");
      if (view?.offsetParent) view.querySelector('[data-act="list_refresh"]')?.click();
    });
    (document.querySelector(".gradio-container") || document.body).appendChild(dialog);  // the app styles are scoped to it
  };

  const show = (lists) => {
    const box = dialog.querySelector(".ld-items");
    box.replaceChildren(...lists.map((l) => {
      const row = el("label", "ld-item"), check = el("input");
      check.type = "checkbox";
      check.checked = l.has;
      check.onchange = async () => { if (!(await send({ list_id: l.id, on: check.checked }))) check.checked = !check.checked; };
      row.append(check, el("span", "", l.name), el("u", "", String(l.count)));
      return row;
    }));
    if (!lists.length) box.appendChild(el("p", "ld-empty", "You have no lists yet. Name your first one below."));
  };

  const call = async (request) => {
    const error = dialog.querySelector(".ld-error");
    error.textContent = "";
    try {
      const r = await request, data = await r.json();
      if (r.status === 401) throw new Error("Sign in to keep lists.");
      if (!r.ok) throw new Error(data.error || "That didn't work. Try again.");
      show(data);
      return true;
    } catch (e) {
      error.textContent = e instanceof TypeError ? "Can't reach the app. Is it still running?" : e.message;
      return false;
    }
  };
  const send = (body) => call(fetch("/lists", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ref, ...body }) }));

  document.addEventListener("click", (e) => {
    const b = e.target.closest?.("button[data-list]");
    if (!b) return;
    if (!dialog) build();
    ref = b.dataset.list;
    dialog.querySelector(".ld-head p").textContent = b.dataset.title;
    dialog.querySelector(".ld-items").replaceChildren();
    dialog.showModal();
    call(fetch("/lists?ref=" + encodeURIComponent(ref), { cache: "no-store" }));
  });
})();
