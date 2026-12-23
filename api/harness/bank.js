// Feeds the problem bank's JSON cases (cases.tsv: args<TAB>expected) into a Solution method.
// argv: method, ordering (0 exact / 1 outer order free / 2 inner order free too), quiet|all, kinds (comma separated Java kinds of the parameters).
const fs = require("fs"), vm = require("vm");
const [method, orderingArg, mode, kindsArg] = process.argv.slice(2);
const ordering = Number(orderingArg), quiet = mode === "quiet", TIMEOUT = 3000;
const kinds = kindsArg ? kindsArg.split(",") : [];
const out = (s) => process.stdout.write(s + "\n");
const describe = (e) => {
    const frames = String((e && e.stack) || "").split("\n").filter((l) => /^\s+at /.test(l) && !/node:|vm\.js|bootstrap|<anonymous_script>/.test(l)).slice(0, 3).map((l) => "        " + l.trim());
    return [`      ${(e && e.name) || "Error"}: ${(e && e.message) || e}`, ...frames];
};
const ctx = vm.createContext({ console, require, setTimeout, Buffer });
const load = (file, src) => vm.runInContext(src === undefined ? fs.readFileSync(file, "utf8") : src, ctx, { filename: file });
try { load("prelude.js"); load("solution.js"); }
catch (e) { out("ERROR  The code failed before any test ran"); describe(e).forEach((l) => out(l)); process.exit(0); }
// everything that touches the candidate's objects runs inside their context
load("bootstrap", `globalThis.__run = (method, kinds, argsJson) => {
    const list = (v) => { let head = null; for (let k = (v || []).length - 1; k >= 0; k--) head = new ListNode(v[k], head); return head; };
    const tree = (v) => {
        if (!v || !v.length || v[0] === null) return null;
        const root = new TreeNode(v[0]), q = [root]; let k = 1;
        for (let i = 0; i < q.length && k < v.length; i++) {
            const n = q[i];
            if (k < v.length) { if (v[k] !== null) { n.left = new TreeNode(v[k]); q.push(n.left); } k++; }
            if (k < v.length) { if (v[k] !== null) { n.right = new TreeNode(v[k]); q.push(n.right); } k++; }
        }
        return root;
    };
    const conv = (v, kind) => kind === "TreeNode" ? tree(v) : kind === "ListNode" ? list(v) : kind === "ListNode[]" ? v.map(list) : v;
    const plain = (o) => {
        if (o instanceof ListNode) { const a = []; for (let n = o; n && a.length < 1e6; n = n.next) a.push(n.val); return a; }
        if (o instanceof TreeNode) { const a = [], q = [o]; for (let i = 0; i < q.length && a.length < 1e6; i++) { const n = q[i]; a.push(n ? n.val : null); if (n) q.push(n.left, n.right); } while (a.length && a[a.length - 1] === null) a.pop(); return a; }
        if (Array.isArray(o)) return o.map(plain);
        if (o instanceof Set) return [...o].map(plain).sort();
        return o === undefined ? null : o;
    };
    let fn;
    if (typeof Solution !== "undefined" && typeof Solution.prototype[method] === "function") { const s = new Solution(); fn = s[method].bind(s); }
    else { try { fn = (0, eval)(method); } catch (e) {} }
    if (typeof fn !== "function") throw new Error("Solution has no method " + method);
    const args = JSON.parse(argsJson).map((v, i) => conv(v, kinds[i]));
    return JSON.stringify(plain(fn(...args)));
};`);
const text = (o) => JSON.stringify(o);
const cut = (t) => (t.length > 400 ? t.slice(0, 400) + " ..." : t);
const same = (a, b) => {
    if (a === null || b === null) { const o = a === null ? b : a; return o === null || (Array.isArray(o) && !o.length); }
    if (typeof a === "number" && typeof b === "number") return (Number.isInteger(a) && Number.isInteger(b)) ? a === b : a === b || Math.abs(a - b) <= 1e-5 * Math.max(1, Math.abs(b));
    if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => same(x, b[i]));
    return a === b;
};
// depth 3: only the lists inside are free
const unordered = (o, depth) => (depth === 0 || !Array.isArray(o) ? o : depth === 3 ? o.map((x) => unordered(x, 1)) : o.map((x) => unordered(x, depth - 1)).sort((x, y) => (text(x) < text(y) ? -1 : text(x) > text(y) ? 1 : 0)));
const lines = fs.readFileSync("cases.tsv", "utf8").split("\n").filter(Boolean);
let passed = 0, shown = 0;
lines.forEach((line, i) => {
    const n = i + 1, tab = line.indexOf("\t"), rawArgs = line.slice(0, tab), expected = JSON.parse(line.slice(tab + 1));
    const call = cut(method + "(" + rawArgs.slice(1, -1) + ")");
    try {
        ctx.__args = rawArgs; ctx.__kinds = kinds; ctx.__method = method;
        const got = JSON.parse(vm.runInContext("__run(__method, __kinds, __args)", ctx, { timeout: TIMEOUT, filename: "call" }) ?? "null");
        const ok = same(unordered(got, ordering), unordered(expected, ordering));
        if (ok) passed++;
        if (ok && !quiet) out(`PASS  Test ${n}  ${call}  ->  ${cut(text(got))}`);
        if (!ok && (!quiet || shown++ < 3)) out(`FAIL  Test ${n}  ${call}\n      expected: ${cut(text(expected))}\n      got:      ${cut(text(got))}`);
    } catch (e) {
        if (e && e.code === "ERR_SCRIPT_EXECUTION_TIMEOUT") { out(`TIMEOUT  Test ${n}  ${call}\n      took longer than 3s. Infinite loop, or too slow. Remaining tests skipped.`); process.exit(0); }
        if (!quiet || shown++ < 3) {
            out(`ERROR  Test ${n}  ${call}`);
            describe(e).forEach((l) => out(l));
        }
    }
});
out(`\n${passed}/${lines.length} tests passed`);
