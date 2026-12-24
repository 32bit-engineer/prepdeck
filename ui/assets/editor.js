// Monaco (VS Code's editor) and the draw.io canvas. Each mirrors its value into a hidden gradio textbox,
// which is what the Python side reads and writes.
(() => {
  const MONACO = "https://cdn.jsdelivr.net/npm/monaco-editor@0.52.2/min/vs";
  const DRAWIO = "https://embed.diagrams.net";
  const box = (id) => document.querySelector(`#${id} textarea`);
  const push = (ta, value) => {
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(ta, value);
    ta.dispatchEvent(new Event("input", { bubbles: true }));
  };

  // LLD mode keeps several files in the one `code` box, each under a "// File: Name.ext" line, whatever the language (api/runner.py splits the same way).
  // A file can have any name and extension: letters, digits, _ . - and no folders, 64 characters at most.
  const NAME = /^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$/, MAX_FILES = 40;
  const MARK = /^\/\/ ?File: ?([A-Za-z0-9_][A-Za-z0-9_.-]{0,63})[ \t]*$/;
  const EXT = { java: "java", python: "py", javascript: "js", cpp: "cpp", c: "c" };
  const defaultName = (text) => {
    const l = box("code_lang")?.value || "java";
    if (l !== "java") return "main." + (EXT[l] || "txt");  // the file a program starts from
    const m = text.match(/^\s*public\s+(?:(?:final|abstract|sealed)\s+)*(?:class|interface|enum|record)\s+(\w+)/m);
    return (m ? m[1] : "Solution") + ".java";
  };
  const parse = (text) => {
    const found = [], pre = [];
    let cur = null;
    for (const line of text.split("\n")) {
      const m = line.match(MARK);
      if (m) { cur = { name: m[1], lines: [] }; found.push(cur); } else (cur ? cur.lines : pre).push(line);
    }
    if (!found.length) return [{ name: defaultName(text), text }];
    const files = found.map((f) => ({ name: f.name, text: f.lines.join("\n").replace(/^\n+|\n+$/g, "") + "\n" }));
    const head = pre.join("\n");
    if (head.trim()) files.unshift({ name: defaultName(head), text: head });
    return files;
  };
  const el = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls || "", textContent: text ?? "" });

  const THEME = {
    base: "vs-dark", inherit: true,
    rules: [
      { token: "comment", foreground: "8c9698", fontStyle: "italic" }, { token: "keyword", foreground: "8fa6d6" },
      { token: "string", foreground: "9bb99c" }, { token: "number", foreground: "c8a77a" },
      { token: "type", foreground: "b9b4c9" }, { token: "type.identifier", foreground: "b9b4c9" }, { token: "annotation", foreground: "c8a77a" },
    ],
    colors: {
      "editor.background": "#171a1b", "editor.foreground": "#d5d7dc", "editorLineNumber.foreground": "#8c9698", "editorLineNumber.activeForeground": "#d5d7dc",
      "editor.lineHighlightBackground": "#1d2122", "editor.lineHighlightBorder": "#1d2122", "editor.selectionBackground": "#1f4450", "editor.inactiveSelectionBackground": "#1b3139",
      "editorCursor.foreground": "#d5d7dc", "editorBracketHighlight.foreground1": "#a3acae", "editorBracketHighlight.foreground2": "#8fa6d6", "editorBracketHighlight.foreground3": "#c8a77a", "editorIndentGuide.background1": "#2b3132", "editorIndentGuide.activeBackground1": "#394041",
      "editorWidget.background": "#1d2122", "editorWidget.border": "#394041", "editorSuggestWidget.background": "#1d2122", "editorSuggestWidget.border": "#394041",
      "editorSuggestWidget.selectedBackground": "#2b3132", "scrollbarSlider.background": "#34353b88", "scrollbarSlider.hoverBackground": "#494b52aa",
    },
  };

  const LIGHT = {
    base: "vs", inherit: true,
    rules: [
      { token: "comment", foreground: "59646a", fontStyle: "italic" }, { token: "keyword", foreground: "3b5fa8" },
      { token: "string", foreground: "3f7a4a" }, { token: "number", foreground: "9a6a12" },
      { token: "type", foreground: "6a4fa0" }, { token: "type.identifier", foreground: "6a4fa0" }, { token: "annotation", foreground: "9a6a12" },
    ],
    colors: {
      "editor.background": "#ffffff", "editor.foreground": "#14191b", "editorLineNumber.foreground": "#6a7579", "editorLineNumber.activeForeground": "#14191b",
      "editor.lineHighlightBackground": "#f3f6f7", "editor.lineHighlightBorder": "#f3f6f7", "editor.selectionBackground": "#cde5ec", "editor.inactiveSelectionBackground": "#e4f0f3",
      "editorCursor.foreground": "#14191b", "editorBracketHighlight.foreground1": "#59646a", "editorBracketHighlight.foreground2": "#3b5fa8", "editorBracketHighlight.foreground3": "#9a6a12", "editorIndentGuide.background1": "#e6e6ea", "editorIndentGuide.activeBackground1": "#cfcfd6",
      "editorWidget.background": "#ffffff", "editorWidget.border": "#e4e9ea", "editorSuggestWidget.background": "#ffffff", "editorSuggestWidget.border": "#e4e9ea",
      "editorSuggestWidget.selectedBackground": "#ebeff0", "scrollbarSlider.background": "#c9c9d088", "scrollbarSlider.hoverBackground": "#aeaeb7aa",
    },
  };
  window.setEditorTheme = () => window.monaco?.editor?.setTheme(document.documentElement.dataset.theme === "light" ? "quietLight" : "quiet");

  let editor, loading = false, last = "", applying = false, ideMode = false, over = false;
  let files = [], open = [], active = null;  // files: {name, model}; open: names with a tab
  const $ = (id) => document.getElementById(id);
  // gradio wraps HTML in .prose, whose span color rule wipes out Monaco's syntax colors
  const unprose = () => { for (let n = $("monaco"); n; n = n.parentElement) if (n.classList.contains("prose")) n.classList.remove("prose"); };
  const lang = () => box("code_lang")?.value || "java";
  let byExt;
  const langFor = (name) => {  // Monaco's own list of which extensions belong to which language
    const ext = (/\.[^.]+$/.exec(name) || [""])[0].toLowerCase();
    if (ext === ".h") return lang() === "c" ? "c" : "cpp";  // a header belongs to whichever of C and C++ is being written
    if (!byExt) {
      byExt = new Map();
      for (const l of window.monaco.languages.getLanguages()) for (const e of l.extensions || []) if (!byExt.has(e)) byExt.set(e, l.id);
    }
    return byExt.get(ext) || "plaintext";
  };
  const LABELS = { java: "Java", python: "Python", javascript: "JavaScript", cpp: "C++", c: "C", plaintext: "Plain text", json: "JSON", markdown: "Markdown", typescript: "TypeScript", xml: "XML", yaml: "YAML", html: "HTML", css: "CSS", sql: "SQL" };
  const uri = (name) => window.monaco.Uri.file("/" + name);  // a real path per file, so `import "./seat.js"` finds its file
  const plain = () => files.length === 1 && (!ideMode || files[0].name === defaultName(files[0].model.getValue()));
  const serialize = () => (plain() ? files[0].model.getValue() : files.map((f) => `// File: ${f.name}\n${f.model.getValue().replace(/\n+$/, "")}\n`).join("\n"));
  const sync = () => { last = serialize(); push(box("code"), last); };
  const current = () => files.find((f) => f.name === active);

  const listen = (f) => f.model.onDidChangeContent(() => { if (applying) return; followClass(f); sync(); });
  function followClass(f) {  // the only file is named after its class: change the class name and the file goes with it, or Java would refuse it
    const name = defaultName(f.model.getValue());
    if (!ideMode || files.length > 1 || !f.own || name === f.name || !NAME.test(name)) return;
    open = open.map((n) => (n === f.name ? name : n));
    if (active === f.name) active = name;
    f.name = name;
    render();
  }
  function addFile(name, text) {
    const f = { name, own: name === defaultName(text), model: window.monaco.editor.createModel(text, ideMode ? langFor(name) : lang(), name ? uri(name) : undefined) };
    listen(f);
    files.push(f);
    return f;
  }
  function show(name) {
    const f = files.find((x) => x.name === name);
    if (!f) return;
    if (name === active && editor.getModel() === f.model) { render(); editor.focus(); return; }
    active = name;
    if (!open.includes(name)) open.push(name);
    editor.setModel(f.model);
    render();
    editor.focus();
  }
  function setBundle(text) {  // the server changed the code: starter, reset
    applying = true;
    if (over) editor.updateOptions({ readOnly: (over = false) });  // it would refuse the server's text too; follow() closes it again
    const parsed = ideMode ? parse(text) : [{ name: "", text }];
    const old = new Map(files.map((f) => [f.name, f]));
    files = [];
    for (const p of parsed) {
      const keep = old.get(p.name);
      if (!keep) { addFile(p.name, p.text); continue; }
      files.push(keep);
      old.delete(p.name);
      if (keep.model.getValue() !== p.text) {
        if (keep.model === editor.getModel()) { editor.pushUndoStop(); editor.executeEdits("server", [{ range: keep.model.getFullModelRange(), text: p.text }]); editor.pushUndoStop(); }
        else keep.model.setValue(p.text);
      }
    }
    open = open.filter((n) => files.some((f) => f.name === n));
    if (!files.some((f) => f.name === active)) active = files[0].name;
    if (!open.includes(active)) open.push(active);
    if (editor.getModel() !== current().model) editor.setModel(current().model);
    old.forEach((f) => f.model.dispose());
    applying = false;
    render();
  }
  function setMode(on) {
    ideMode = on;
    $("ide_shell").dataset.ide = on ? "1" : "";
    document.getElementById("ide")?.setAttribute("data-mode", on ? "ide" : "");
    setBundle(box("code").value);
    editor.updateOptions({ minimap: { enabled: false } });
    files.forEach((f) => window.monaco.editor.setModelLanguage(f.model, on ? langFor(f.name) : lang()));
  }

  // --- explorer and tabs ---
  const nameError = (name, except) => {
    if (!NAME.test(name) || /\.$/.test(name)) return "Use letters, digits, _ . - (up to 64), like Order.java or data.json";
    if (/\.java$/.test(name) && !/^[A-Za-z_]\w*\.java$/.test(name)) return "Use a Java class name, like Order.java";
    if (files.some((f) => f.name.toLowerCase() === name.toLowerCase() && f.name !== except)) return `${name} already exists`;
    if (!except && files.length >= MAX_FILES) return `A project can have up to ${MAX_FILES} files`;
    return "";
  };
  function ask(row, initial, done) {  // an inline name box, so no browser prompt
    const input = Object.assign(el("input", "ide-name"), { type: "text", value: initial, spellcheck: false, ariaLabel: "File name" });
    const note = el("span", "ide-err");
    row.replaceChildren(input, note);
    input.focus();
    input.setSelectionRange(0, initial.replace(/\.[^.]*$/, "").length);
    let finished = false;
    const finish = (commit) => {
      if (finished) return;
      let name = input.value.trim();
      if (commit && name && !name.includes(".")) name += "." + (EXT[lang()] || "txt");
      finished = true;  // before done(): re-rendering removes the input, which fires blur
      const err = commit && name ? done(name) : "";
      if (err) { finished = false; note.textContent = err; return; }
      render();
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") finish(true); else if (e.key === "Escape") finish(false); });
    input.addEventListener("blur", () => finish(false));
  }
  const FIRST = { java: "NewClass.java", python: "new_module.py", javascript: "newModule.js", cpp: "NewClass.cpp", c: "new_file.c" };
  const stub = (name) => {  // what a new file starts with: a class for code, nothing for data
    const ext = ((/\.([^.]+)$/.exec(name) || [])[1] || "").toLowerCase(), base = name.replace(/\.[^.]*$/, "");
    const cls = base.replace(/(^|[_.-])([a-z])/g, (m, a, c) => c.toUpperCase()).replace(/[^A-Za-z0-9_]/g, "") || "Main";
    if (ext === "java") return `public class ${base} {\n    \n}\n`;
    if (ext === "py") return `class ${cls}:\n    def __init__(self):\n        pass\n`;
    if (ext === "mjs") return `export default class ${cls} {\n  constructor() {\n  }\n}\n`;
    if (ext === "js" || ext === "cjs") return `class ${cls} {\n  constructor() {\n  }\n}\n\nmodule.exports = ${cls};\n`;
    if (["h", "hpp", "hh", "hxx"].includes(ext)) return lang() === "c" ? `#ifndef ${cls.toUpperCase()}_H\n#define ${cls.toUpperCase()}_H\n\n\n\n#endif\n` : `#pragma once\n\nclass ${cls} {\npublic:\n    \n};\n`;
    if (["cpp", "cc", "cxx"].includes(ext)) { const h = files.find((f) => [".h", ".hpp", ".hh", ".hxx"].some((e) => f.name === base + e)); return h ? `#include "${h.name}"\n\n` : ""; }
    return "";
  };
  function create(row) {
    if (over) return;
    ask(row, FIRST[lang()] || "new_file.txt", (name) => {
      const err = nameError(name);
      if (err) return err;
      if (files.length === 1 && !MARK.test(files[0].model.getValue())) files[0].name = defaultName(files[0].model.getValue());
      addFile(name, stub(name));
      show(name);
      sync();
      return "";
    });
  }
  // A Java file and its public class share a name, so renaming the file renames the class too, everywhere it is used. Strings and comments stay.
  const swapName = (text, from, to) => text.replace(new RegExp(`"(?:\\\\.|[^"\\\\\\n])*"|'(?:\\\\.|[^'\\\\\\n])*'|//.*|/\\*[\\s\\S]*?\\*/|\\b${from}\\b`, "g"), (m) => (m === from ? to : m));
  function renameClass(f, name) {
    const [from, to] = [f.name, name].map((n) => (/^(\w+)\.java$/.exec(n) || [])[1]);
    if (!from || !to || !new RegExp(`\\b(?:class|interface|enum|record)\\s+${from}\\b`).test(f.model.getValue())) return;
    applying = true;
    for (const x of files.filter((x) => x.name.endsWith(".java"))) {
      const now = x.model.getValue(), next = swapName(now, from, to);
      if (next !== now) x.model.pushEditOperations([], [{ range: x.model.getFullModelRange(), text: next }], () => null);
    }
    applying = false;
  }
  function rename(f, row) {
    if (over) return;
    ask(row, f.name, (name) => {
      if (name === f.name) return "";
      const err = nameError(name, f.name);
      if (err) return err;
      open = open.map((n) => (n === f.name ? name : n));
      if (active === f.name) active = name;
      renameClass(f, name);
      const old = f.model, fresh = window.monaco.editor.createModel(old.getValue(), langFor(name), uri(name));
      if (editor.getModel() === old) editor.setModel(fresh);
      old.dispose();
      f.model = fresh;
      f.name = name;
      f.own = name === defaultName(fresh.getValue());
      listen(f);
      sync();
      return "";
    });
  }
  function remove(f) {
    if (over || files.length < 2) return;
    files = files.filter((x) => x !== f);
    open = open.filter((n) => n !== f.name);
    if (active === f.name) active = open[open.length - 1] || files[0].name;
    f.model.dispose();
    if (active) show(active); else render();
    sync();
  }
  function close(names) {
    open = open.filter((n) => !names.includes(n));
    if (!open.includes(active)) active = open[open.length - 1] || null;
    if (active) return show(active);
    editor.setModel(null);
    render();
  }
  // Rename and Delete sit behind one button at the end of the row, so a click on a file's name can only open it.
  let menu;
  function fileMenu(f, row, button) {
    menu?.remove();
    menu = el("div", "ide-menu");
    menu.popover = "auto";
    const item = (text, run) => { const b = el("button", "", text); b.type = "button"; b.onclick = run; menu.append(b); return b; };
    item("Rename", () => { menu.hidePopover(); rename(f, row); });
    const rm = item("Delete", () => {
      if (rm.dataset.armed) { menu.hidePopover(); return remove(f); }
      rm.dataset.armed = "1"; rm.textContent = "Delete for good?";
    });
    rm.disabled = files.length < 2;
    if (rm.disabled) rm.title = "The last file cannot be deleted";
    menu.addEventListener("toggle", (e) => { button.ariaExpanded = String(e.newState === "open"); });
    $("ide_shell").append(menu);
    menu.showPopover();
    const at = button.getBoundingClientRect();
    menu.style.left = `${Math.min(at.left, innerWidth - menu.offsetWidth - 8)}px`;
    menu.style.top = `${at.bottom + 4 + menu.offsetHeight > innerHeight ? at.top - menu.offsetHeight - 4 : at.bottom + 4}px`;
    menu.firstChild.focus();
  }
  const WIDTH = 184;
  function sizeFiles(px, keep = true) {
    const w = Math.round(Math.max(112, Math.min(px, $("ide_shell").clientWidth * 0.6 || px)));
    $("ide_shell").style.setProperty("--files", `${w}px`);
    $("ide_size").ariaValueNow = w;
    if (keep) localStorage.setItem("fileListWidth", w);
  }
  function startSizing() {
    const g = $("ide_size"), left = () => $("ide_shell").getBoundingClientRect().left;
    sizeFiles(Number(localStorage.getItem("fileListWidth")) || WIDTH, false);
    g.onpointerdown = (e) => { g.setPointerCapture(e.pointerId); e.preventDefault(); };
    g.onpointermove = (e) => { if (g.hasPointerCapture(e.pointerId)) sizeFiles(e.clientX - left()); };
    g.ondblclick = () => sizeFiles(WIDTH);
    g.onkeydown = (e) => { const d = { ArrowLeft: -16, ArrowRight: 16 }[e.key]; if (d) { e.preventDefault(); sizeFiles($("ide_files").offsetWidth + d); } };
  }
  function render() {
    if (!ideMode) return;
    const list = $("ide_filelist"), tabs = $("ide_tabs");
    list.replaceChildren(...files.map((f) => {
      const row = el("li", f.name === active ? "on" : "");
      row.dataset.name = f.name;
      const pick = el("button", "ide-file", f.name);
      pick.type = "button"; pick.title = f.name;
      pick.onclick = () => show(f.name);
      const more = el("button", "ide-x");
      more.type = "button"; more.title = "Rename or delete"; more.ariaLabel = `Rename or delete ${f.name}`; more.ariaHasPopup = "true"; more.ariaExpanded = "false";
      more.onclick = () => fileMenu(f, row, more);
      row.append(pick, more);
      return row;
    }));
    tabs.replaceChildren(...open.map((name) => {
      const tab = el("div", "ide-tab" + (name === active ? " on" : ""));
      tab.setAttribute("role", "tab");
      const b = el("button", "", name); b.type = "button"; b.onclick = () => show(name);
      const x = el("button", "ide-close", "×"); x.type = "button"; x.ariaLabel = `Close ${name}`;
      x.onclick = () => close([name]);
      tab.append(b, x);
      return tab;
    }));
    $("ide_close_all").hidden = open.length < 2;
    $("ide_empty").hidden = !!active;
    const id = current() ? current().model.getLanguageId() : lang();
    $("ide_info").textContent = `${files.length} file${files.length === 1 ? "" : "s"}   ${LABELS[id] || id}   UTF-8   4 spaces`;
  }

  let failed = false;
  function startMonaco() {
    loading = true;
    const s = document.createElement("script");
    s.src = MONACO + "/loader.js";  // if this fails (offline), the plain textarea stays
    s.onerror = () => { failed = true; };
    s.onload = () => {
      window.require.config({ paths: { vs: MONACO } });
      window.require(["vs/editor/editor.main"], () => {
        const monaco = window.monaco;
        window.setupComplete(monaco);
        monaco.editor.defineTheme("quiet", THEME);
        monaco.editor.defineTheme("quietLight", LIGHT);
        const ta = box("code");
        last = ta.value;
        document.getElementById("panel_code").classList.add("has-monaco");
        unprose();
        editor = monaco.editor.create($("monaco"), {
          ariaLabel: "Code editor. Press Escape, then Tab to leave it.",
          model: null, automaticLayout: true, fixedOverflowWidgets: true, theme: document.documentElement.dataset.theme === "light" ? "quietLight" : "quiet",
          minimap: { enabled: false }, fontSize: 13, tabSize: 4, scrollBeyondLastLine: false, renderLineHighlight: "line", padding: { top: 8 }, overviewRulerLanes: 0, overviewRulerBorder: false, hideCursorInOverviewRuler: true,
          fontFamily: '"IBM Plex Mono", ui-monospace, Menlo, monospace',
        });
        ideMode = box("code_mode")?.value === "ide";
        const model = monaco.editor.createModel(last, lang());
        files = [{ name: "", model }];
        model.onDidChangeContent(() => { if (!applying) sync(); });
        editor.setModel(model);
        // the list is rebuilt on every click, so a double click has to be caught on the list itself
        $("ide_filelist").ondblclick = (e) => { const li = e.target.closest("li[data-name]"), f = li && files.find((x) => x.name === li.dataset.name); if (f) rename(f, li); };
        $("ide_close_all").onclick = () => close(open);
        startSizing();
        $("ide_new").onclick = () => { const row = el("li", "adding"); $("ide_filelist").appendChild(row); create(row); };
        editor.onDidChangeCursorPosition((e) => { $("ide_pos").textContent = `Ln ${e.position.lineNumber}, Col ${e.position.column}`; });
        // Format code: the Format button, Shift+Alt+F and the right-click "Format Document" all use the same formatter
        monaco.languages.registerDocumentFormattingEditProvider("java", {
          provideDocumentFormattingEdits: (m) => [{ range: m.getFullModelRange(), text: window.formatJava(m.getValue()) }],
        });
        // the other languages: Monaco formats JavaScript itself; Python gets whitespace clean-up, C and C++ get re-indented by brace depth
        const whole = (m, text) => [{ range: m.getFullModelRange(), text }];
        const tidy = (t) => t.replace(/[ \t]+$/gm, "").replace(/\n{3,}/g, "\n\n").replace(/\s*$/, "\n");
        monaco.languages.registerDocumentFormattingEditProvider("python", {
          provideDocumentFormattingEdits: (m) => whole(m, tidy(m.getValue().replace(/\t/g, "    "))),
        });
        const indentC = (text) => {
          let depth = 0, inBlock = false;
          const out = text.replace(/\t/g, "    ").split("\n").map((raw) => {
            const line = raw.trim();
            if (!line) return "";
            const wasBlock = inBlock;
            const bare = line.replace(/"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/g, '""').replace(/\/\/.*$/, "").replace(/\/\*.*?\*\//g, "");
            if (!inBlock && bare.includes("/*")) inBlock = true;
            if (inBlock && line.includes("*/")) inBlock = false;
            if (wasBlock) return " ".repeat(4 * depth + 1) + line;
            if (line.startsWith("#")) return line;
            const code = inBlock ? bare.slice(0, bare.indexOf("/*")) : bare;
            const closes = (code.match(/}/g) || []).length, opens = (code.match(/{/g) || []).length;
            const lead = /^}/.test(line) ? 1 : 0;
            const label = /^(public|private|protected)\s*:/.test(line) ? 1 : 0;
            const level = Math.max(0, depth - lead - label);
            depth = Math.max(0, depth + opens - closes);
            return " ".repeat(4 * level) + line;
          });
          return tidy(out.join("\n"));
        };
        ["c", "cpp"].forEach((id) => monaco.languages.registerDocumentFormattingEditProvider(id, {
          provideDocumentFormattingEdits: (m) => whole(m, indentC(m.getValue())),
        }));
        window.formatCode = () => editor.getAction("editor.action.formatDocument")?.run();
        // run without leaving the keyboard
        // Tab indents; right after Escape it moves on to the next control, as it does everywhere else
        let leaving = false;
        editor.addCommand(monaco.KeyCode.Escape, () => { leaving = true; },
          "!suggestWidgetVisible && !findWidgetVisible && !parameterHintsVisible && !inSnippetMode && !renameInputVisible && !editorHasMultipleSelections");
        editor.onKeyDown((k) => {
          if (k.keyCode === monaco.KeyCode.Tab && leaving) k.stopPropagation();  // past the editor's own keys, so the browser moves the focus
          else if (k.keyCode !== monaco.KeyCode.Shift) leaving = false;
        });
        editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.Enter, () => [...document.querySelectorAll("#play_btn, #run_tests_btn")].find((b) => b.offsetParent && !b.disabled)?.click());
        if (ideMode) setMode(true);
      });
    };
    document.head.appendChild(s);
  }

  let frame, drawn = null, ready = () => {};
  function startDrawio(host) {
    frame = document.createElement("iframe");
    frame.title = "Architecture diagram editor";
    frame.src = DRAWIO + "/?embed=1&proto=json&spin=1&noSaveBtn=1&noExitBtn=1&saveAndExit=0&libraries=1";
    host.appendChild(frame);
    const note = el("p", "draw-note", "Loading the drawing tool...");
    host.appendChild(note);
    ready = () => { host.setAttribute("data-ready", ""); note.remove(); };
    setTimeout(() => {
      if (!note.isConnected) return;
      const again = el("button", "secondary sm", "Try again");
      again.type = "button";
      again.onclick = () => { frame.remove(); note.remove(); startDrawio(host); };
      note.replaceChildren(el("span", "", "The drawing tool (diagrams.net) could not be reached. You can describe your design in the notes below; it is graded the same way."), again);
    }, 12000);
  }
  window.addEventListener("message", (e) => {
    if (!frame || e.origin !== DRAWIO || e.source !== frame.contentWindow) return;
    let msg;
    try { msg = JSON.parse(e.data); } catch { return; }
    if (msg.event === "init") { ready(); loadDiagram(); }
    else if (msg.event === "autosave" || msg.event === "save") { drawn = msg.xml; push(box("diagram_xml"), msg.xml); }
  });
  function loadDiagram() {
    drawn = box("diagram_xml").value || "";
    frame.contentWindow.postMessage(JSON.stringify({ action: "load", autosave: 1, xml: drawn }), DRAWIO);
  }

  window.LANG_OF = { Java: "java", Python: "python", "C++": "cpp", JavaScript: "javascript", C: "c" };  // the names in the language menu
  let astray = 0;
  const follow = () => {
    const col = document.getElementById("panel_code");
    if (!loading && col && col.offsetParent && box("code")) startMonaco();
    const host = document.getElementById("drawio");
    if (!frame && host && host.offsetParent && box("diagram_xml")) startDrawio(host);
    if (drawn !== null && (box("diagram_xml")?.value || "") !== drawn) loadDiagram();  // the server cleared it for a new interview
    // the language menu says another language than the code is in, and no change is under way (it failed, was refused or was dropped): put it back
    const menu = window.LANG_OF[document.querySelector("#lang_select input")?.value], wrong = menu && location.hash === "#session" && box("session_state")?.value === "active" && box("code_lang")?.value in FIRST && menu !== box("code_lang").value;
    astray = wrong && !document.querySelector("#ide_shell[data-wait]") ? astray + 1 : 0;
    if (astray && astray % 4 === 0) document.getElementById("menu_back")?.click();  // again until it works: Gradio ignores it while it reconnects
    const ended = ["grading", "finished"].includes(box("session_state")?.value);  // an interview is over: what is graded stays as it is
    document.body.toggleAttribute("data-over", ended);
    document.querySelectorAll("#cases_root textarea, #tests_box textarea, #code textarea").forEach((t) => { t.readOnly = ended; });
    document.querySelectorAll("#drawio, .attempt-only").forEach((x) => { x.inert = ended; });
    if (!editor) return;
    unprose();
    const status = $("ide_status"), notes = !document.getElementById("lang_select")?.offsetParent;
    if (status.hidden !== (notes && !ideMode)) { status.hidden = notes && !ideMode; document.getElementById("format_btn")?.toggleAttribute("hidden", notes && !ideMode); }
    if (!ideMode && $("ide_info").textContent) $("ide_info").textContent = "";
    const ta = box("code"), wantIde = box("code_mode")?.value === "ide";
    if (wantIde !== ideMode) { last = ta.value; setMode(wantIde); }
    else if (ta && ta.value !== last) { last = ta.value; setBundle(last); }
    for (const f of files) {
      const want = ideMode ? langFor(f.name) : box("code_lang")?.value;
      if (want && f.model.getLanguageId() !== want) window.monaco.editor.setModelLanguage(f.model, want);
    }
    if (ended !== over) editor.updateOptions({ readOnly: (over = ended) });
  };
  setInterval(follow, 250);
  // fetched ahead once the first page has settled, so the first problem does not wait for it
  document.addEventListener("app:idle", () => setTimeout(() => { if (!loading && box("code")) startMonaco(); }, 1500), { once: true });
  // for the page loader: true once the editor shows the code the server sent (or there is no editor to wait for)
  window.editorReady = () => {
    if (!document.getElementById("panel_code")?.offsetParent) return true;
    follow();
    // painted, not only set: Monaco draws new text in the next frame
    return failed || (!!editor && (!!document.querySelector("#monaco .view-lines")?.textContent.trim() || !editor.getModel()?.getLinesContent().slice(0, 10).join("").trim()));
  };
})();
