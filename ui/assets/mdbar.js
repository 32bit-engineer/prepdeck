// The editor for a shared solution: a second Monaco (Markdown) over a hidden gradio textbox, and the toolbar that writes into it.
// Without Monaco (offline) the plain textbox stays and the toolbar works on that.
(() => {
  const box = () => document.querySelector("#share_notes textarea");
  const shell = () => document.getElementById("post_editor");
  const say = (t) => { const s = document.querySelector("#md_bar .md-msg"); if (s) s.textContent = t; };
  const push = (ta, value) => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(ta, value);
    ta.dispatchEvent(new Event("input", { bubbles: true }));
  };
  let editor = null, last = "";

  // the text being written, by character offset, whichever of the two is showing
  const doc = () => {
    if (!editor) {
      const t = box();
      return {
        text: t.value, from: t.selectionStart, to: t.selectionEnd,
        replace(from, to, text) { t.focus(); t.setRangeText(text, from, to, "end"); t.dispatchEvent(new Event("input", { bubbles: true })); },
        select(from, to) { t.focus(); t.setSelectionRange(from, to); },
      };
    }
    const m = editor.getModel(), s = editor.getSelection();
    const range = (from, to) => window.monaco.Range.fromPositions(m.getPositionAt(from), m.getPositionAt(to));
    return {
      text: m.getValue(), from: m.getOffsetAt(s.getStartPosition()), to: m.getOffsetAt(s.getEndPosition()),
      replace(from, to, text) { editor.pushUndoStop(); editor.executeEdits("toolbar", [{ range: range(from, to), text, forceMoveMarkers: true }]); editor.pushUndoStop(); editor.focus(); },
      select(from, to) { editor.setSelection(range(from, to)); editor.focus(); },
    };
  };

  // wrap the selection (or a stand-in word) and leave it selected
  function wrap(before, after, stand) {
    const d = doc(), inner = d.text.slice(d.from, d.to) || stand;
    d.replace(d.from, d.to, before + inner + after);
    doc().select(d.from + before.length, d.from + before.length + inner.length);
  }
  // put a mark in front of every line the selection touches
  function lines(mark) {
    const d = doc(), start = d.text.lastIndexOf("\n", d.from - 1) + 1;
    const end = d.text.indexOf("\n", d.to), stop = end < 0 ? d.text.length : end;
    d.replace(start, stop, d.text.slice(start, stop).split("\n").map((l, i) => mark(i) + l).join("\n"));
  }
  // a block of its own, on fresh lines
  function block(before, inner, after) {
    const d = doc(), gap = d.from && d.text[d.from - 1] !== "\n" ? "\n\n" : "";
    d.replace(d.from, d.to, gap + before + inner + after);
    doc().select(d.from + gap.length + before.length, d.from + gap.length + before.length + inner.length);
  }
  const fence = () => document.querySelector("#code_lang textarea")?.value === "c" ? "c"
    : window.LANG_OF[document.querySelector("#lang_select input")?.value] || "";

  const actions = {
    heading: () => lines(() => "## "),
    bold: () => wrap("**", "**", "bold text"),
    italic: () => wrap("*", "*", "italic text"),
    inline: () => wrap("`", "`", "code"),
    link() {
      const d = doc(), label = d.text.slice(d.from, d.to) || "link text";
      d.replace(d.from, d.to, `[${label}](https://)`);
      doc().select(d.from + label.length + 3, d.from + label.length + 11);  // the address, ready to be typed over
    },
    list: () => lines(() => "- "),
    numbers: () => lines((i) => `${i + 1}. `),
    tasks: () => lines(() => "- [ ] "),
    quote: () => lines(() => "> "),
    table: () => block("| ", "Column", " | Column |\n|---|---|\n|  |  |\n"),
    code: () => { const d = doc(); block("```" + fence() + "\n", d.text.slice(d.from, d.to) || "code", "\n```\n"); },
    mycode: () => block("```" + fence() + "\n", (document.querySelector("#code textarea")?.value || "").replace(/\s+$/, ""), "\n```\n"),
    image() {
      const pick = Object.assign(document.createElement("input"), { type: "file", accept: "image/png,image/jpeg,image/gif,image/webp" });
      pick.onchange = () => upload(pick.files[0]);
      pick.click();
    },
    preview: () => preview(!shell().classList.contains("previewing")),
  };

  function preview(on) {
    shell().classList.toggle("previewing", on);
    document.querySelector("#md_bar [data-md=preview]").setAttribute("aria-pressed", String(on));
    if (on) document.getElementById("preview_go").click();
  }
  function act(name) {
    if (!box()) return;
    if (name !== "preview" && shell().classList.contains("previewing")) preview(false);
    actions[name]();
  }

  async function upload(file) {
    if (!file) return;
    if (file.size > 2 * 1024 * 1024) return say("Pictures can be 2 MB at most.");
    say("Uploading...");
    try {
      const r = await fetch("/community/image", { method: "POST", credentials: "same-origin", headers: { "Content-Type": file.type || "image/png" }, body: file });
      const data = await r.json();
      if (!r.ok) return say(data.error || "Could not upload it.");
      const d = doc(), alt = file.name.replace(/\.\w+$/, "").replace(/[\[\]]/g, "");
      d.replace(d.from, d.to, `![${alt}](${data.url})`);
      say("");
    } catch { say("Could not upload it. Try again."); }
  }

  document.addEventListener("click", (e) => {
    const b = e.target.closest("#md_bar [data-md]");
    if (b) act(b.dataset.md);
  }, true);

  document.addEventListener("keydown", (e) => {
    const name = (e.metaKey || e.ctrlKey) && !e.altKey && { b: "bold", i: "italic", k: "link" }[e.key.toLowerCase()];
    if (name && e.target.closest?.("#share_notes, #post_monaco")) { e.preventDefault(); e.stopPropagation(); act(name); }
  }, true);

  // Escape closes the editor (the draft stays); a refused post points at the title when that is what is missing, until it is typed in
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && shell()?.getClientRects().length && !e.defaultPrevented) document.getElementById("post_close")?.click(); });
  const title = () => document.querySelector("#post_title :is(input, textarea)");
  const refused = () => document.querySelector("#post_note .bad");
  document.addEventListener("app:idle", () => { if (!shell()?.getClientRects().length) return; const t = title(), on = /title/i.test(refused()?.textContent || ""); if (on && !t.hasAttribute("aria-invalid")) t.focus(); t?.toggleAttribute("aria-invalid", on); });
  document.addEventListener("input", (e) => { if (e.target === title() || e.target.closest?.("#share_notes, #post_monaco")) { refused()?.remove(); title()?.removeAttribute("aria-invalid"); } });

  // a picture pasted into the text is uploaded too
  document.addEventListener("paste", (e) => {
    const file = e.target.closest?.("#share_notes, #post_monaco") && [...e.clipboardData.files].find((f) => f.type.startsWith("image/"));
    if (file) { e.preventDefault(); e.stopPropagation(); upload(file); }
  }, true);

  setInterval(() => {
    const host = document.getElementById("post_monaco");
    if (!host || !box()) return;
    if (!shell().getClientRects().length) {  // closed: it opens on the text next time, not the preview
      const eye = document.querySelector("#md_bar [data-md=preview][aria-pressed=true]");
      if (eye) { shell().classList.remove("previewing"); eye.setAttribute("aria-pressed", "false"); }
      return;
    }
    shell().setAttribute("role", "dialog");
    shell().setAttribute("aria-label", "Write a solution");
    if (!editor) {
      if (!window.monaco?.editor) return;  // loaded by the code editor, which also defines the two themes
      // gradio wraps HTML in .prose, whose span colour rule wipes out Monaco's colours
      for (let n = host; n; n = n.parentElement) n.classList.remove("prose");
      last = box().value;
      editor = window.monaco.editor.create(host, {
        value: last, language: "markdown", theme: document.documentElement.dataset.theme === "light" ? "quietLight" : "quiet",
        automaticLayout: true, wordWrap: "on", minimap: { enabled: false }, overviewRulerLanes: 0, overviewRulerBorder: false, hideCursorInOverviewRuler: true, fontSize: 14, lineHeight: 22, scrollBeyondLastLine: false,
        quickSuggestions: false, wordBasedSuggestions: "off", padding: { top: 10 }, fixedOverflowWidgets: true,
        fontFamily: '"IBM Plex Mono", ui-monospace, Menlo, monospace', ariaLabel: "Your post",
      });
      editor.onDidChangeModelContent(() => { last = editor.getValue(); push(box(), last); });
      return;
    }
    shell().classList.add("has-monaco");  // gradio writes the class list anew each time it opens
    if (box().value !== last) { last = box().value; editor.setValue(last); }  // the server filled or cleared it
  }, 200);
})();
