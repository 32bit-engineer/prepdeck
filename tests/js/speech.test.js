// How the browser voice is fed. Run with  node tests/js/speech.test.js
const assert = require("node:assert/strict");
const source = require("node:fs").readFileSync(require("node:path").join(__dirname, "../../ui/assets/voice.js"), "utf8");
const line = (name) => source.split("\n").find((l) => l.trim().startsWith(`const ${name} =`));
const { plain, sentences } = new Function(`${line("plain")}\n${line("sentences")}\nreturn { plain, sentences };`)();

assert.deepEqual(sentences(plain("Good start. Is it O(n)? Try 3.5 next!")), ["Good start.", "Is it O(n)?", "Try 3.5 next!"]);
assert.deepEqual(sentences(plain("**Think about**\n- the empty input\n- duplicates")), ["Think about.", "the empty input.", "duplicates"]);
console.log("speech: all passed");
