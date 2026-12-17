// Runs the candidate's JavaScript. argv: script | debug. `debug` runs solution.js, then debug.js in the same scope.
const fs = require("fs"), vm = require("vm");
const mode = process.argv[2];
const ctx = vm.createContext({ console, require, process, setTimeout, setInterval, clearTimeout, clearInterval, setImmediate, Buffer, TextEncoder, TextDecoder, URL, structuredClone });
const load = (file) => vm.runInContext(fs.readFileSync(file, "utf8"), ctx, { filename: file });
function report(e) {
    const frames = String((e && e.stack) || "").split("\n").filter((l) => /^\s+at /.test(l) && !/node:|vm\.js|run\.js/.test(l)).slice(0, 5);
    console.log(`${(e && e.name) || "Error"}: ${(e && e.message) || e}`);
    frames.forEach((l) => console.log(l));
    process.exitCode = 1;
}
try {
    load("prelude.js");
    load("solution.js");
    if (mode === "debug") load("debug.js");
} catch (e) { report(e); }
