// Runs `call => expected` tests (both sides JavaScript expressions) from tests.json. The call is made on new Solution().
const fs = require("fs"), vm = require("vm");
const TIMEOUT = 3000;
const ctx = vm.createContext({ console, require, setTimeout, Buffer });
const load = (file) => vm.runInContext(fs.readFileSync(file, "utf8"), ctx, { filename: file });
const out = (s) => process.stdout.write(s + "\n");
const describe = (e) => {
    const frames = String((e && e.stack) || "").split("\n").filter((l) => /^\s+at /.test(l) && !/node:|vm\.js|bootstrap|<anonymous_script>/.test(l)).slice(0, 3).map((l) => "        " + l.trim());
    return [`      ${(e && e.name) || "Error"}: ${(e && e.message) || e}`, ...frames];
};
try { load("prelude.js"); load("solution.js"); }
catch (e) { out("ERROR  The code failed before any test ran"); describe(e).forEach((l) => out(l)); process.exit(0); }
const tests = JSON.parse(fs.readFileSync("tests.json", "utf8"));
// a value as JSON, with list and tree nodes shown as arrays
vm.runInContext(`globalThis.__plain = (o) => {
    if (o instanceof ListNode) { const a = []; for (let n = o; n && a.length < 1e6; n = n.next) a.push(n.val); return a; }
    if (o instanceof TreeNode) { const a = [], q = [o]; for (let i = 0; i < q.length && a.length < 1e6; i++) { const n = q[i]; a.push(n ? n.val : null); if (n) q.push(n.left, n.right); } while (a.length && a[a.length - 1] === null) a.pop(); return a; }
    if (Array.isArray(o)) return o.map(globalThis.__plain);
    if (o === undefined) return null;
    return o;
}`, ctx);
const same = (a, b) => {
    if (a === null || b === null) { const o = a === null ? b : a; return o === null || (Array.isArray(o) && !o.length); }
    if (typeof a === "number" && typeof b === "number") return a === b || Math.abs(a - b) <= 1e-5 * Math.max(1, Math.abs(b));
    if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => same(x, b[i]));
    return JSON.stringify(a) === JSON.stringify(b);
};
let passed = 0;
tests.forEach(([call, expected], i) => {
    const n = i + 1;
    try {
        ctx.__call = "new Solution()." + call; ctx.__want = expected;
        const got = JSON.parse(vm.runInContext("JSON.stringify(__plain(eval(__call)))", ctx, { timeout: TIMEOUT, filename: "test" }) || "null");
        const want = JSON.parse(vm.runInContext("JSON.stringify(__plain(eval(__want)))", ctx, { timeout: TIMEOUT, filename: "test" }) || "null");
        if (same(got, want)) { passed++; out(`PASS  Test ${n}  ${call}  ->  ${JSON.stringify(got)}`); }
        else out(`FAIL  Test ${n}  ${call}\n      expected: ${JSON.stringify(want)}\n      got:      ${JSON.stringify(got)}`);
    } catch (e) {
        if (e && e.code === "ERR_SCRIPT_EXECUTION_TIMEOUT") { out(`TIMEOUT  Test ${n}  ${call}\n      took longer than 3s. Infinite loop, or too slow. Remaining tests skipped.`); process.exit(0); }
        out(`ERROR  Test ${n}  ${call}`);
        describe(e).forEach((l) => out(l));
    }
});
out(`\n${passed}/${tests.length} tests passed`);
