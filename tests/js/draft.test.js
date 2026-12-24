// Run with: node tests/js/draft.test.js   (tests/test_symbols_js.py does it for pytest)
const assert = require("node:assert/strict");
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
console.log("draft: all passed");
