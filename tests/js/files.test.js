// Renaming a Java file renames its class where it is code, and leaves strings, characters and comments alone.
const assert = require("node:assert"), fs = require("node:fs"), path = require("node:path");
const line = fs.readFileSync(path.join(__dirname, "../../ui/assets/editor.js"), "utf8").match(/^  const swapName = .*$/m)[0];
const swapName = new Function(line + " return swapName;")();
const was = `public class Solution { // Solution
  /* a Solution */ Solution() { say("a \\" Solution"); char q = '"'; } Solution next; SolutionList all; }`;
assert.equal(swapName(was, "Solution", "Garage"), `public class Garage { // Solution
  /* a Solution */ Garage() { say("a \\" Solution"); char q = '"'; } Garage next; SolutionList all; }`);
