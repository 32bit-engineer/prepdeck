// What the editor knows about a variable of a library type: Run with  node tests/js/stdlib.test.js
const assert = require("node:assert/strict");
const S = require("../../ui/assets/symbols.js");
const Lib = require("../../ui/assets/stdlib.js");

// the type of the thing before the last `.` (the cursor is the |), and the names the library offers on it
function at(lang, code) {
  const cursor = code.indexOf("|"), text = code.replace("|", "");
  const project = S.build([{ name: "main", lang, text }]);
  const line = text.slice(text.lastIndexOf("\n", cursor - 1) + 1, cursor);
  const r = S.receiver(lang, line);
  assert.ok(r, "no receiver in: " + line);
  const ctx = { lang, project, file: "main", text, offset: cursor, encl: S.enclosing(project, "main", text, cursor) };
  const t = r.literal || S.deref(S.resolve(ctx, r.segs), r.accessor);
  if (!t) return { type: null, names: [] };
  const m = t.dims > 0 ? new Map([["length", 1]]) : Lib.members(lang, t.base);
  return { type: t.base + (t.args.length ? "<" + t.args.map((a) => a.base).join(",") + ">" : "") + "[]".repeat(t.dims || 0), isClass: t.isClass, names: m ? [...m.entries()].filter(([, v]) => (v.static || false) === !!t.isClass || v === 1).map(([k]) => k) : [] };
}
const has = (r, ...names) => names.forEach((n) => assert.ok(r.names.includes(n), `${n} missing from ${r.type}: ${r.names.slice(0, 12)}`));

// --- Java
let r = at("java", `class A { void f() { String s = "abc"; s.| } }`);
assert.equal(r.type, "String"); has(r, "length", "trim", "substring", "charAt", "split");
r = at("java", `class A { void f() { String s = "abc"; s.trim().| } }`);
assert.equal(r.type, "String", "a call returns its declared type");
r = at("java", `class A { void f() { String s = "a,b"; s.split(",")[0].| } }`);
assert.equal(r.type, "String", "an element of the array a call returns");
r = at("java", `class A { void f() { String s = "a,b"; s.toCharArray().| } }`);
assert.equal(r.type, "char[]"); has(r, "length");
r = at("java", `class A { void f() { List<String> xs = new ArrayList<>(); xs.| } }`);
assert.equal(r.type, "List<String>"); has(r, "add", "get", "size", "stream", "forEach", "sort", "isEmpty", "contains", "iterator", "toString", "equals");
r = at("java", `class A { void f() { List<String> xs = new ArrayList<>(); xs.get(0).| } }`);
assert.equal(r.type, "String");
r = at("java", `class A { void f() { var xs = new ArrayList<Integer>(); xs.| } }`);
assert.equal(r.type, "ArrayList<Integer>"); has(r, "add", "get", "ensureCapacity");
r = at("java", `class A { void f() { Map<String, List<Integer>> m = new HashMap<>(); m.get("k").| } }`);
assert.equal(r.type, "List<Integer>"); has(r, "add", "get");
r = at("java", `class A { void f() { Map<String, Integer> m = new HashMap<>(); m.entrySet().iterator().next().| } }`);
assert.equal(r.type, "Entry<String,Integer>"); has(r, "getKey", "getValue");
r = at("java", `class A { void f() { Map<String, Integer> m = new TreeMap<>(); for (Map.Entry<String, Integer> e : m.entrySet()) { e.| } } }`);
has(r, "getKey", "getValue");
r = at("java", `class A { void f() { Map<String, Integer> m = new TreeMap<>(); m.keySet().stream().| } }`);
assert.equal(r.type, "Stream<String>"); has(r, "filter", "map", "collect", "count");
r = at("java", `class A { void f() { Deque<int[]> q = new ArrayDeque<>(); q.poll().| } }`);
assert.equal(r.type, "int[]");
r = at("java", `class A { void f() { PriorityQueue<Integer> pq = new PriorityQueue<>(); pq.| } }`);
has(r, "offer", "poll", "peek", "add", "size");
r = at("java", `class A { void f() { StringBuilder sb = new StringBuilder(); sb.append("x").| } }`);
assert.equal(r.type, "StringBuilder"); has(r, "append", "reverse", "toString", "length");
r = at("java", `class A { void f() { Optional<String> o = Optional.of("x"); o.| } }`);
has(r, "isPresent", "orElse", "get", "map");
r = at("java", `class A { void f() { int[] a = new int[3]; a.| } }`);
assert.equal(r.type, "int[]"); has(r, "length");
r = at("java", `class A { void f() { Math.| } }`);
assert.equal(r.isClass, true); has(r, "max", "abs", "sqrt", "PI");
assert.ok(!r.names.includes("equals"), "no instance members on a class name");
r = at("java", `class A { void f() { Arrays.| } }`); has(r, "sort", "asList", "fill", "toString");
r = at("java", `class A { void f() { Collections.| } }`); has(r, "sort", "reverse", "max", "unmodifiableList");
r = at("java", `class A { void f() { Integer.| } }`); has(r, "parseInt", "MAX_VALUE", "toBinaryString");
r = at("java", `class A { void f() { Integer n = 5; n.| } }`); has(r, "intValue", "compareTo", "equals");
r = at("java", `class A { void f() { System.out.| } }`); assert.equal(r.type, "PrintStream"); has(r, "println", "printf");
r = at("java", `class A { void f() { "abc".| } }`); has(r, "length", "toUpperCase");
r = at("java", `class A { void f() { Scanner sc = new Scanner(System.in); sc.| } }`); has(r, "nextInt", "nextLine", "hasNext");
r = at("java", `class A { void f() { LocalDateTime t = LocalDateTime.now(); t.| } }`); has(r, "plusDays", "isBefore", "getHour");
r = at("java", `class A { void f() throws Exception { try { } catch (RuntimeException ex) { ex.| } } }`); has(r, "getMessage", "printStackTrace");
r = at("java", `class A { void f() { Set<Integer> seen = new HashSet<>(); seen.| } }`); has(r, "add", "contains", "remove", "size");
r = at("java", `class A { void f() { TreeMap<Integer, String> t = new TreeMap<>(); t.firstEntry().| } }`); has(r, "getKey", "getValue");
r = at("java", `class A { void f() { List<List<Integer>> g = new ArrayList<>(); g.get(0).| } }`); assert.equal(r.type, "List<Integer>");
r = at("java", `class Seat { int n; } class A { void f() { List<Seat> seats = new ArrayList<>(); seats.get(0).| } }`);
assert.equal(r.type, "Seat");  // a library container of the candidate's own class still leads to that class

// --- Python
r = at("python", `s = "abc"\ns.|`); assert.equal(r.type, "str"); has(r, "split", "strip", "join", "startswith", "upper");
r = at("python", `s = "a b"\ns.split()[0].|`); assert.equal(r.type, "str");
r = at("python", `xs = [1, 2]\nxs.|`); assert.equal(r.type, "list"); has(r, "append", "pop", "sort", "extend");
r = at("python", `def f(xs: List[int]):\n    xs.|`); assert.equal(r.type, "List<int>"); has(r, "append", "sort");
r = at("python", `def f(m: Dict[str, int]):\n    m.items().|`); has(r, "append");
r = at("python", `def f(m: Dict[str, int]):\n    m.|`); has(r, "get", "items", "keys", "values", "setdefault", "pop");
r = at("python", `d = {}\nd.|`); assert.equal(r.type, "dict"); has(r, "get", "update");
r = at("python", `s = set()\ns.|`); has(r, "add", "discard", "union");
r = at("python", `from collections import deque\nq = deque()\nq.|`); has(r, "append", "popleft", "appendleft");
r = at("python", `import math\nmath.|`); assert.equal(r.isClass, true); has(r, "sqrt", "floor", "pi", "gcd");
r = at("python", `import heapq\nheapq.|`); has(r, "heappush", "heappop", "nlargest");
r = at("python", `import random\nrandom.|`); has(r, "randint", "choice", "shuffle");
r = at("python", `import re\nre.|`); has(r, "compile", "match", "sub", "findall");
r = at("python", `import re\nm = re.match("a", "b")\nm.|`); has(r, "group", "start", "end");
r = at("python", `x = 5\nx.|`); assert.equal(r.type, "int"); has(r, "bit_length");
r = at("python", `from collections import Counter\nc = Counter("abc")\nc.|`); has(r, "most_common");
r = at("python", `"a,b".|`); has(r, "split", "join");
r = at("python", `with open("f") as fh:\n    pass\nname = "x"\nname.|`); has(r, "lower");

// --- C++
r = at("cpp", `int main() { std::string s = "abc"; s.| }`); assert.equal(r.type, "string"); has(r, "size", "substr", "find", "push_back", "c_str", "length", "empty");
r = at("cpp", `int main() { string s; s.substr(1, 2).| }`); assert.equal(r.type, "string");
r = at("cpp", `int main() { vector<int> v; v.| }`); assert.equal(r.type, "vector<int>"); has(r, "push_back", "size", "begin", "end", "back", "emplace_back", "empty", "erase", "resize");
r = at("cpp", `int main() { vector<string> v; v.back().| }`); assert.equal(r.type, "string");
r = at("cpp", `int main() { vector<vector<int>> g; g[0].| }`); assert.equal(r.type, "vector<int>");
r = at("cpp", `int main() { unordered_map<string, int> m; m.| }`); has(r, "find", "count", "insert", "erase", "size", "at", "emplace", "begin");
r = at("cpp", `int main() { map<string, int> m; auto it = m.find("a"); it->| }`); has(r, "first", "second");
r = at("cpp", `int main() { map<string, int> m; for (auto& kv : m) { kv.| } }`); has(r, "first", "second");
r = at("cpp", `int main() { pair<int, string> p; p.| }`); has(r, "first", "second");
r = at("cpp", `int main() { pair<int, string> p; p.second.| }`); assert.equal(r.type, "string");
r = at("cpp", `int main() { queue<int> q; q.| }`); has(r, "push", "pop", "front", "back", "empty", "size");
r = at("cpp", `int main() { stack<int> st; st.| }`); has(r, "push", "pop", "top", "empty");
r = at("cpp", `int main() { priority_queue<int> pq; pq.| }`); has(r, "push", "pop", "top", "empty", "size");
r = at("cpp", `int main() { set<int> s; s.| }`); has(r, "insert", "find", "count", "erase", "lower_bound");
r = at("cpp", `int main() { shared_ptr<string> p; p->| }`); assert.equal(r.type, "string");
r = at("cpp", `int main() { unique_ptr<vector<int>> p; p->| }`); has(r, "push_back");
r = at("cpp", `int main() { optional<int> o; o.| }`); has(r, "has_value", "value", "value_or");
r = at("cpp", `int main() { deque<int> d; d.| }`); has(r, "push_front", "pop_front", "push_back");
r = at("cpp", `int main() { std::cout.| }`); has(r, "flush");
r = at("cpp", `int main() { string s = "x"; s.size() > 0 && s.| }`); has(r, "empty");

// --- C: there are no members on its types; names without a dot come from the function table
assert.ok(Lib.C_FUNCS.printf && Lib.C_FUNCS.strlen && Lib.C_FUNCS.malloc && Lib.C_FUNCS.qsort);
assert.ok(Lib.CPP_FUNCS.sort && Lib.CPP_FUNCS.to_string && Lib.CPP_NAMES.some(([n]) => n === "vector"));
console.log("stdlib: all passed");
