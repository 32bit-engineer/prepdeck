// Runs the debug statements of a multi-file JavaScript project with every class in scope. argv: the project's files, then debug.js is run.
import fs from "node:fs";
import vm from "node:vm";
import { pathToFileURL } from "node:url";

function report(e) {
    const frames = String((e && e.stack) || "").split("\n").filter((l) => /^\s+at /.test(l) && !/node:|project\.mjs/.test(l)).slice(0, 5);
    console.log(`${(e && e.name) || "Error"}: ${(e && e.message) || e}`);
    frames.forEach((l) => console.log(l));
    process.exitCode = 1;
}
try {
    for (const name of process.argv.slice(2)) {
        const ns = await import(pathToFileURL(name).href);
        for (const [k, v] of Object.entries(ns)) {
            if (k !== "default") globalThis[k] = v;
            else if (typeof v === "function" && v.name) globalThis[v.name] = v;  // module.exports = Seat
            else if (v && typeof v === "object") Object.assign(globalThis, v);   // module.exports = { Seat, Hall }
        }
    }
    vm.runInThisContext(fs.readFileSync("debug.js", "utf8"), { filename: "debug.js" });
} catch (e) { report(e); }
