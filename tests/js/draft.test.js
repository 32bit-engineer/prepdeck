// Run with: node tests/js/draft.test.js   (tests/test_symbols_js.py does it for pytest)
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const { next, wins, message } = require("../../ui/assets/draft.js");

const at = (code, lang = "java", attempt = "7") => ({ attempt, lang, code });
const after = (...states) => states.reduce((kept, now) => next(kept, now), null);

// typed while the connection was down: the server still has an earlier state
assert.ok(wins(after(at("start"), at("start a"), at("start ab")), at("start")));
// nothing new, or nothing worth keeping
assert.ok(!wins(after(at("start"), at("start a")), at("start a")));
assert.ok(!wins(after(at("start"), at("  ")), at("start")));
assert.ok(!wins(null, at("start")));
// Reset code: what the editor held is the starter, so deleted lines do not come back
const reset = after(at("start"), at("start mine"), at("start"));
assert.equal(reset.code, "start");
assert.ok(!wins(reset, at("start")));
// another language: the Java code never lands in the Python editor, nor in another attempt
const python = after(at("java code"), at("java code 2"), at("python start", "python"));
assert.equal(python.code, "python start");
assert.ok(!wins(python, at("java code")));
assert.ok(!wins(after(at("java code"), at("java code 2")), at("python start", "python")));
assert.ok(!wins(after(at("a"), at("b")), at("a", "java", "8")));
// changed somewhere else in the meantime: that is newer
assert.ok(!wins(after(at("start"), at("start a")), at("from the other computer")));
// a draft kept by the version before this one has no history
assert.ok(!wins({ attempt: "7", code: "old" }, at("start")));
// an unsent chat message comes back in its own attempt, and never over newer text
assert.equal(message({ attempt: "7", text: "half" }, { attempt: "7", text: "" }), "half");
assert.equal(message({ attempt: "7", text: "half" }, { attempt: "8", text: "" }), "");
assert.equal(message({ attempt: "7", text: "half" }, { attempt: "7", text: "new" }), "");
assert.equal(message(null, { attempt: "7", text: "" }), "");
// an unsent answer comes back in the introduction only: not in the interview after it, nor the other way round
assert.equal(message({ attempt: "7", intro: true, text: "half" }, { attempt: "7", intro: true, text: "" }), "half");
assert.equal(message({ attempt: "7", intro: true, text: "half" }, { attempt: "7", intro: false, text: "" }), "");
assert.equal(message({ attempt: "7", intro: false, text: "half" }, { attempt: "7", intro: true, text: "" }), "");

// the page itself, with one field: what is typed but not sent is put back until it stays, as the page empties the field once more while it is still loading
function page(intro, stored) {
  const store = { "draft.message": JSON.stringify(stored) }, rounds = [], field = { value: "", dispatchEvent() {} };
  const at = { session_state: "active", attempt_ref: "7", intro_state: intro ? "open" : "" }, mine = intro ? "#intro_answer" : "#msg textarea";
  const document = { querySelector: (q) => (q === mine ? field : { value: at[q.match(/^#(\w+)/)[1]] || "" }) };
  const sessionStorage = { getItem: (k) => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: (k) => { delete store[k]; } };
  vm.runInNewContext(fs.readFileSync(require.resolve("../../ui/assets/draft.js"), "utf8"), { document, sessionStorage, window: {}, Event: class {}, setInterval: (f) => rounds.push(f) });
  return { field, store, round: () => rounds.forEach((f) => f()) };
}
for (const intro of [true, false]) {
  const { field, store, round } = page(intro, { attempt: "7", intro, text: "half" });
  round();
  assert.equal(field.value, "half");
  field.value = "";  // the page, still loading
  round();
  assert.equal(field.value, "half");
  round();
  field.value = "";  // sent, or deleted
  round(); round();
  assert.equal(field.value, "");
  assert.equal(store["draft.message"], undefined);
}
// not from the introduction into the interview after it
const later = page(false, { attempt: "7", intro: true, text: "half" });
later.round(); later.round();
assert.equal(later.field.value, "");
console.log("draft: all passed");
