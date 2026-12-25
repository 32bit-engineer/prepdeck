// Test cases, LeetCode style: a tab per case with an x to delete it, a + after the last one, and the Input / Expected editable in place.
// The hidden #tests_box textarea ("call => expected" per line) stays the source of truth, so saving and Run tests need no extra wiring.
(() => {
  const SEP = " => ";
  const parse = (text) => text.split("\n").map((l) => l.trim().replace(/^`+|`+$/g, "").trim()).filter((l) => l && !/^(\/\/|#)/.test(l) && (l.includes(SEP) || l.endsWith("=>") || l.startsWith("=> ")))
    .map((l) => { const at = l.indexOf("=>"), call = l.slice(0, at).trim().replace(/^(?:\d+[.)]\s*|[-*]\s+)/, "").replace(/^`+|`+$/g, ""); return { call, expected: l.slice(at + 2).trim().replace(/;$/, "").replace(/^`+|`+$/g, "") }; });
  const oneLine = (v) => v.replace(/\s*\n\s*/g, " ");
  const X = '<svg viewBox="0 0 12 12" width="10" height="10" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M2.5 2.5l7 7M9.5 2.5l-7 7"/></svg>';
  const PLUS = '<svg viewBox="0 0 12 12" width="12" height="12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" aria-hidden="true"><path d="M6 2v8M2 6h8"/></svg>';
  const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");

  let cases = [], active = 0, shown = null, timer = 0;
  const box = () => document.querySelector("#tests_box textarea");

  function save() {  // write the cases back into the box, the way Gradio would see a person typing there
    const ta = box();
    if (!ta) return;
    shown = cases.map((c) => c.call + SEP + c.expected).join("\n");
    Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set.call(ta, shown);
    ta.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function flush() { if (timer) { clearTimeout(timer); timer = 0; save(); } }

  function draw(root, focus) {
    active = Math.max(0, Math.min(active, cases.length - 1));
    const c = cases[active];
    root.innerHTML =
      '<div class="case-bar" role="tablist" aria-label="Test cases">' +
      cases.map((_, i) => `<span class="case-tab${i === active ? " on" : ""}"><button type="button" role="tab" class="case-pick" data-i="${i}" aria-selected="${i === active}">Case ${i + 1}</button>` +
        `<button type="button" class="case-x" data-i="${i}" title="Delete case ${i + 1}" aria-label="Delete case ${i + 1}">${X}</button></span>`).join("") +
      `<button type="button" class="case-plus" title="Add test case" aria-label="Add test case">${PLUS}</button></div>` +
      (c ? `<label class="case-field"><span>Input</span><textarea rows="2" spellcheck="false" data-f="call" placeholder="method(arguments)">${esc(c.call)}</textarea></label>` +
           `<label class="case-field"><span>Expected</span><textarea rows="1" spellcheck="false" data-f="expected" placeholder="the value it should return">${esc(c.expected)}</textarea></label>`
         : `<p class="cases-empty">No test cases yet. Click + to add one${document.getElementById("gen_tests_btn")?.offsetParent ? ", or Generate tests" : ""}.</p>`);
    if (focus) root.querySelector('textarea[data-f="call"]')?.focus();
  }

  function add(root) {
    const last = cases[cases.length - 1];
    cases.push(last ? { ...last } : { call: "", expected: "" });  // start from a working case, so it is already in the right format
    active = cases.length - 1;
    save();
    draw(root, true);
  }

  document.addEventListener("click", (e) => {
    const text = e.target.closest?.("#tests_text_btn");
    if (text) text.setAttribute("aria-expanded", String(document.getElementById("tests_text").classList.toggle("open")));
    const root = e.target.closest?.("#cases_root");
    if (!root) return;
    const x = e.target.closest(".case-x"), pick = e.target.closest(".case-pick");
    if (x) {
      const i = +x.dataset.i;
      cases.splice(i, 1);
      if (active > i || active >= cases.length) active = Math.max(0, active - 1);
      save();
      draw(root);
    } else if (pick) { active = +pick.dataset.i; draw(root); }
    else if (e.target.closest(".case-plus")) add(root);
  });

  document.addEventListener("input", (e) => {
    const t = e.target;
    if (!t.matches?.("#cases_root textarea") || !cases[active]) return;
    cases[active][t.dataset.f] = oneLine(t.value);
    clearTimeout(timer);
    timer = setTimeout(flush, 250);
  });
  // leaving the field saves at once, so a click on Run tests right after typing already sees the new value
  document.addEventListener("focusout", (e) => { if (e.target.matches?.("#cases_root textarea")) flush(); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.matches?.("#cases_root textarea")) e.preventDefault();  // one line per value
  });

  // pick up changes made elsewhere: a new problem, Generate tests, the text box
  const follow = () => {
    const root = document.getElementById("cases_root"), ta = box();
    if (!root || !ta) return;
    if (ta.value !== shown || !root.firstChild) {
      if (root.contains(document.activeElement) && ta.value === shown) return;
      shown = ta.value;
      cases = parse(ta.value);
      draw(root);
    }
  };
  setInterval(follow, 250);
  window.syncCases = follow;
})();
