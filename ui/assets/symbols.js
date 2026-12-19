// Reads the classes in the candidate's files (Java, Python, C++, C) so a dot, `->` or `::` can list the members of their own classes, wherever
// the class lives. No Monaco in here: it takes text and returns plain objects, so it can be tested with node (tests/js/symbols.test.js).
// shortcut: regexes and brace matching, not a parser. Types come from declarations in the same file, so an unusual construct simply gets no
// suggestions; a language server is the upgrade if that stops being enough.
(function (root) {
  "use strict";
  const STATEMENT = new Set(["return", "else", "case", "throw", "new", "assert", "yield", "package", "import", "do", "goto", "delete", "typedef", "using",
    "namespace", "public", "private", "protected", "static", "final", "const", "extends", "implements", "throws", "in", "is", "not", "and", "or", "from", "as", "def", "class"]);
  const blank = (m) => m.replace(/[^\n]/g, " ");
  const STRIP_PY = /#[^\n]*|"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'/g;
  const STRIP_C = /\/\/[^\n]*|\/\*[\s\S]*?\*\/|"""[\s\S]*?"""|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'/g;
  // comments and strings become spaces, so every offset and line stays where it was
  const strip = (lang, text) => text.replace(lang === "python" ? STRIP_PY : STRIP_C, blank);
  const isCode = (lang) => lang === "java" || lang === "python" || lang === "cpp" || lang === "c";

  function match(s, i, open, close) {  // the index of the bracket that closes the one at i; s.length when the code is not finished
    let d = 0;
    for (let k = i; k < s.length; k++) {
      if (s[k] === open) d++;
      else if (s[k] === close && --d === 0) return k;
    }
    return s.length;
  }
  function splitTop(str, sep = ",") {
    const out = [];
    let d = 0, from = 0;
    for (let i = 0; i < str.length; i++) {
      const c = str[i];
      if ("([{<".includes(c)) d++;
      else if (")]}>".includes(c)) { if (!(c === ">" && str[i - 1] === "-")) d = Math.max(0, d - 1); }
      else if (c === sep && d === 0) { out.push(str.slice(from, i)); from = i + 1; }
    }
    out.push(str.slice(from));
    return out;
  }

  // "Map<String, List<Seat>>[]" -> {base: "Map", args: [{String}, {List, args: [{Seat}]}], dims: 1}
  function parseType(raw, lang) {
    let s = String(raw || "").replace(/["']/g, "").trim();
    s = s.replace(/\b(?:final|const|volatile|static|struct|class|enum|union|typename|unsigned|signed|mutable|register|inline|extern|virtual|restrict)\b/g, " ")
      .replace(/\bstd::/g, "").replace(/[*&]+/g, " ").replace(/\s+/g, " ").trim();
    if (!s) return null;
    let dims = 0;
    if (lang !== "python") for (let m; (m = /\[\s*\d*\s*\]$/.exec(s)); ) { dims++; s = s.slice(0, m.index).trim(); }
    const g = s.search(/[<[]/);
    const base = (g < 0 ? s : s.slice(0, g)).trim().split(/::|\./).pop();
    let args = [];
    if (g >= 0) {
      const inner = s.slice(g + 1, s.lastIndexOf(s[g] === "<" ? ">" : "]"));
      args = splitTop(inner).map((a) => parseType(a, lang)).filter(Boolean);
    }
    return /^[A-Za-z_$][\w$]*$/.test(base) && !STATEMENT.has(base) ? { base, args, dims } : null;
  }

  // ------------------------------------------------------------------ Java and C++: classes with members in braces

  // Calls handle(header, endsWith) for each declaration at the top level of a class body ("{" for a body, ";" for a plain declaration).
  function walk(s, open, close, enumLike, handle) {
    let depth = 0, par = 0, start = open + 1, hold = false, enumPhase = enumLike;
    for (let i = open + 1; i < close; i++) {
      const ch = s[i];
      if (ch === "(" || ch === "[") par++;
      else if (ch === ")" || ch === "]") par = Math.max(0, par - 1);
      else if (par > 0) continue;
      else if (ch === "{") {
        if (depth === 0) {
          const h = s.slice(start, i);
          if (enumPhase || h.includes("=")) hold = true;  // an enum constant's body, an array or anonymous class initialiser: the declaration goes on to the ;
          else { handle(h, "{"); hold = false; }
        }
        depth++;
      } else if (ch === "}") {
        depth = Math.max(0, depth - 1);
        if (depth === 0 && !hold) start = i + 1;
      } else if (ch === ";" && depth === 0) {
        handle(s.slice(start, i), ";", enumPhase);
        enumPhase = false; hold = false; start = i + 1;
      }
    }
    if (enumPhase && start < close) handle(s.slice(start, close), ";", true);
  }
  const newClass = (name, kind, file, lang, start, end, bases) => ({ name, kind, file, lang, start, end, bases, fields: new Map(), methods: new Map() });
  const addMethod = (cls, name, ret, params, flags) => { if (!cls.methods.has(name)) cls.methods.set(name, { ret, params: [], ...flags }); cls.methods.get(name).params.push(params); };
  const paramsOf = (h) => { const i = h.indexOf("("); return h.slice(i + 1, match(h, i, "(", ")")).replace(/\s+/g, " ").trim(); };
  const enumConstants = (cls, h) => {
    for (const item of splitTop(h)) {
      const m = /^\s*(?:@\w+\s*)*([A-Za-z_]\w*)/.exec(item);
      if (m) cls.fields.set(m[1], { type: cls.name, static: true });
    }
  };

  const JAVA_MODS = /^(?:(?:public|private|protected|static|final|abstract|synchronized|native|default|strictfp|transient|volatile|sealed|non-sealed)\s+)+/;
  function readJavaType(h) {
    const m = /^[A-Za-z_$][\w$.]*/.exec(h);
    if (!m) return null;
    let i = m[0].length;
    const sp = /^\s*/.exec(h.slice(i))[0].length;
    if (h[i + sp] === "<") i = match(h, i + sp, "<", ">") + 1;
    for (let d; (d = /^\s*\[\s*\]/.exec(h.slice(i))); ) i += d[0].length;
    return { text: h.slice(0, i).replace(/\s+/g, ""), end: i };
  }
  function javaMember(h, cls) {
    h = h.replace(/@[\w.]+(\s*\([^)]*\))?/g, " ").trim();
    const mods = (JAVA_MODS.exec(h) || [""])[0];
    const flags = { priv: /\bprivate\b/.test(mods), static: /\bstatic\b/.test(mods) };
    h = h.slice(mods.length).trim();
    if (!h || /^(class|interface|enum|record)\b/.test(h)) return;
    if (h[0] === "<") h = h.slice(match(h, 0, "<", ">") + 1).trim();  // a generic method: <T> T pick(...)
    const t = readJavaType(h);
    if (!t) return;
    const eq = h.indexOf("="), par = h.indexOf("(");
    if (par >= 0 && (eq < 0 || par < eq)) {
      const rest = h.slice(t.end).trim();
      if (rest[0] === "(") return;  // a constructor
      const name = /^([A-Za-z_]\w*)\s*\(/.exec(rest);
      if (name) addMethod(cls, name[1], t.text, paramsOf(rest), flags);
      return;
    }
    for (const d of splitTop(h.slice(t.end))) {
      const m = /^\s*([A-Za-z_]\w*)\s*((?:\[\s*\]\s*)*)/.exec(d);
      if (m) cls.fields.set(m[1], { type: t.text + m[2].replace(/\s+/g, ""), ...flags, static: flags.static || cls.kind === "interface" });
    }
  }
  function scanJava(text, file) {
    const s = strip("java", text), out = [];
    const head = /\b(class|interface|enum|record)\s+([A-Za-z_]\w*)\s*(?:<[^{()]*>)?\s*(\([^)]*\))?\s*((?:extends|implements|permits)\b[^{]*)?\{/g;
    for (let m; (m = head.exec(s)); ) {
      const open = m.index + m[0].length - 1, close = match(s, open, "{", "}");
      const bases = (m[4] || "").replace(/\b(?:extends|implements|permits)\b/g, ",").split(",").map((b) => b.replace(/<.*$/, "").trim().split(".").pop()).filter(Boolean);
      const cls = newClass(m[2], m[1], file, "java", open, close, bases);
      if (m[1] === "record" && m[3]) {
        for (const c of splitTop(m[3].slice(1, -1))) {
          const t = readJavaType(c.replace(/@[\w.]+(\s*\([^)]*\))?/g, " ").trim()), n = t && /^\s*([A-Za-z_]\w*)/.exec(c.replace(/@[\w.]+(\s*\([^)]*\))?/g, " ").trim().slice(t.end));
          if (n) { cls.fields.set(n[1], { type: t.text, priv: true }); addMethod(cls, n[1], t.text, "", {}); }  // the field is private, the accessor is not
        }
      }
      walk(s, open, close, m[1] === "enum", (h, end, isConstants) => (isConstants ? enumConstants(cls, h) : javaMember(h, cls)));
      out.push(cls);
    }
    return out;
  }

  const CPP_SPECIFIERS = /\b(?:virtual|static|inline|explicit|constexpr|extern|friend|mutable|thread_local|consteval|constinit)\b/g;
  function cppMember(h, cls, st) {
    h = h.replace(/\btemplate\s*<[^;{(]*?>\s*/g, " ").replace(/\[\[[^\]]*\]\]/g, " ");
    for (let m; (m = /^\s*(public|private|protected)\s*:/.exec(h)); ) { st.access = m[1]; h = h.slice(m[0].length); }
    h = h.trim();
    if (!h || /^(using|typedef|friend|static_assert|enum|class|struct|union|namespace)\b/.test(h)) return;
    const flags = { priv: st.access !== "public", static: /\bstatic\b/.test(h) };
    h = h.replace(CPP_SPECIFIERS, " ").trim();
    const eq = h.indexOf("="), par = h.indexOf("(");
    if (par >= 0 && (eq < 0 || par < eq)) {
      const before = h.slice(0, par).trim(), m = /^(.*?)([A-Za-z_]\w*)$/s.exec(before);
      if (m && m[1].trim() && !/operator|~/.test(before)) addMethod(cls, m[2], m[1], paramsOf(h), flags);  // no type before the name: a constructor
      return;
    }
    const parts = splitTop(h), first = parts[0].replace(/\s*=.*$/s, "").replace(/\{.*$/s, "").replace(/(?<!:):(?!:).*$/s, "").trim();
    const m = /^(.*?)([A-Za-z_]\w*)\s*((?:\[[^\]]*\]\s*)*)$/s.exec(first);
    if (!m || !m[1].trim()) return;
    const base = m[1].replace(/[*&\s]+$/, "");
    cls.fields.set(m[2], { type: m[1] + m[3].replace(/\s+/g, ""), ...flags });
    for (const d of parts.slice(1)) {
      const n = /^\s*([*&\s]*)([A-Za-z_]\w*)/.exec(d);
      if (n) cls.fields.set(n[2], { type: base + n[1], ...flags });
    }
  }
  function scanC(text, file, lang) {
    const s = strip(lang, text), out = [];
    const add = (name, kind, open, bases, aliases) => {
      const close = match(s, open, "{", "}");
      const cls = newClass(name, kind, file, lang, open, close, bases);
      const st = { access: kind === "class" ? "private" : "public" };
      if (kind === "enum") enumConstants(cls, s.slice(open + 1, close).replace(/=[^,]*/g, ""));
      else walk(s, open, close, false, (h) => cppMember(h, cls, st));
      out.push(cls);
      for (const a of aliases) out.push({ ...cls, name: a });
    };
    const aliasAfter = (open) => {  // typedef struct Tag { ... } Alias;
      const close = match(s, open, "{", "}"), m = /^\s*([A-Za-z_]\w*)\s*;/.exec(s.slice(close + 1));
      return m ? [m[1]] : [];
    };
    const typedefd = (idx) => /\btypedef\s+$/.test(s.slice(Math.max(0, idx - 20), idx));
    const named = /\b(class|struct|union|enum)\s+(?:(?:class|struct)\s+)?([A-Za-z_]\w*)\s*(?:final\s*)?(?::\s*([^{;]*?))?\{/g;
    for (let m; (m = named.exec(s)); ) {
      const open = m.index + m[0].length - 1, bases = (m[3] || "").split(",").map((b) => b.replace(/\b(?:public|private|protected|virtual)\b/g, "").replace(/<.*$/, "").trim().split("::").pop()).filter(Boolean);
      add(m[2], m[1] === "union" ? "struct" : m[1], open, m[1] === "enum" ? [] : bases, typedefd(m.index) ? aliasAfter(open) : []);
    }
    const anonymous = /\btypedef\s+(struct|union|enum)\s*\{/g;
    for (let m; (m = anonymous.exec(s)); ) {
      const open = m.index + m[0].length - 1, alias = aliasAfter(open);
      if (alias.length) add(alias[0], m[1] === "union" ? "struct" : m[1], open, [], []);
    }
    return out;
  }

  // ------------------------------------------------------------------ Python: classes by indentation

  function splitParams(text) {  // "self, a: int, b=2" -> [{name, type}]
    return splitTop(text).map((p) => p.trim()).filter(Boolean).map((p) => {
      const m = /^\*{0,2}([A-Za-z_]\w*)\s*(?::\s*([^=]+?))?\s*(?:=.*)?$/s.exec(p);
      return m ? { name: m[1], type: m[2] && m[2].trim() } : null;
    }).filter(Boolean);
  }
  function inferPy(rhs, known) {  // what kind of value a right-hand side builds, when it says so
    const r = (rhs || "").trim();
    if (!r) return null;
    let m;
    if ((m = /^([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\(/.exec(r))) {
      const name = m[1].split(".").pop();
      if (name === "list" || name === "set" || name === "dict" || name === "deque") return { base: name, args: [], dims: 0 };
      return /^[A-Z]/.test(name) ? { base: name, args: [], dims: 0 } : null;
    }
    if ((m = /^\[\s*([A-Z]\w*)\s*\(/.exec(r))) return { base: "list", args: [{ base: m[1], args: [], dims: 0 }], dims: 0 };
    if (/^\[/.test(r)) return { base: "list", args: [], dims: 0 };
    if (/^\{/.test(r)) return { base: /^\{\s*(?:[^:}]+:|\})/.test(r) ? "dict" : "set", args: [], dims: 0 };
    if (/^["']/.test(r)) return { base: "str", args: [], dims: 0 };
    if (/^-?\d+\.\d*/.test(r)) return { base: "float", args: [], dims: 0 };
    if (/^-?\d+\b/.test(r)) return { base: "int", args: [], dims: 0 };
    if (/^(True|False)\b/.test(r)) return { base: "bool", args: [], dims: 0 };
    if (/^[A-Za-z_]\w*$/.test(r) && known && known[r]) return parseType(known[r], "python");
    return null;
  }
  function scanPython(text, file) {
    const s = strip("python", text), L = s.split("\n"), O = text.split("\n"), starts = [];
    for (let p = 0, i = 0; i < L.length; i++) { starts.push(p); p += L[i].length + 1; }
    const indent = (l) => l.length - l.trimStart().length, out = [];
    for (let i = 0; i < L.length; i++) {
      const m = /^(\s*)class\s+([A-Za-z_]\w*)\s*(?:\(([^)]*)\))?\s*:/.exec(L[i]);
      if (!m) continue;
      const base = m[1].length;
      let j = i + 1;
      while (j < L.length && (!L[j].trim() || indent(L[j]) > base)) j++;
      while (j > i + 1 && !L[j - 1].trim()) j--;
      const bases = (m[3] || "").split(",").map((b) => b.trim().replace(/\(.*$/, "").split(".").pop()).filter((b) => /^[A-Za-z_]\w*$/.test(b) && b !== "object");
      const cls = newClass(m[2], "class", file, "python", starts[i], j > i + 1 ? starts[j - 1] + L[j - 1].length : starts[i] + L[i].length, bases);
      const first = L.slice(i + 1, j).find((l) => l.trim());
      const mi = first ? indent(first) : base + 1;
      let decos = [];
      for (let k = i + 1; k < j; k++) {
        const line = L[k];
        if (!line.trim() || indent(line) !== mi) continue;
        let d;
        if ((d = /^\s*@\s*([\w.]+)/.exec(line))) { decos.push(d[1].split(".").pop()); continue; }
        if (/^\s*class\s/.test(line)) { while (k + 1 < j && (!L[k + 1].trim() || indent(L[k + 1]) > mi)) k++; decos = []; continue; }
        if ((d = /^\s*(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(/.exec(line))) {
          let sig = O[k], e = k;
          while ((sig.match(/\(/g) || []).length > (sig.match(/\)/g) || []).length && e + 1 < j) sig += " " + O[++e].trim();
          const open = sig.indexOf("("), close = match(sig, open, "(", ")");
          const static_ = decos.includes("staticmethod"), params = splitParams(sig.slice(open + 1, close)), shown = static_ ? params : params.slice(1);
          const ret = (/^\s*->\s*([^:]+):/.exec(sig.slice(close + 1)) || [])[1];
          const known = {};
          for (const p of params) if (p.type) known[p.name] = p.type;
          const text_ = shown.map((p) => p.name + (p.type ? ": " + p.type : "")).join(", ");
          if (decos.includes("property")) cls.fields.set(d[1], { type: ret || "", priv: false });
          else addMethod(cls, d[1], ret ? ret.trim() : "", text_, { static: static_, priv: false });
          let b = e + 1;
          for (; b < j && (!L[b].trim() || indent(L[b]) > mi); b++) {
            const a = /^\s*self\.([A-Za-z_]\w*)\s*(?::\s*([^=]+?))?\s*=(?!=)/.exec(L[b]);
            if (!a || cls.fields.get(a[1])?.type) continue;
            const type = a[2] ? a[2].trim() : null, rhs = O[b].slice(L[b].indexOf("=", a.index + a[0].length - 1) + 1);
            const t = type ? null : inferPy(rhs, known);
            cls.fields.set(a[1], { type: type || (t ? t.base + (t.args.length ? "[" + t.args.map((x) => x.base).join(",") + "]" : "") : ""), priv: false });
          }
          k = b - 1; decos = [];
          continue;
        }
        if ((d = /^\s*([A-Za-z_]\w*)\s*(?::\s*([^=]+?))?\s*(=(?!=)\s*(.*))?$/.exec(line)) && (d[2] || d[3])) {
          const t = d[2] ? null : inferPy(O[k].slice(L[k].indexOf("=") + 1), null);
          cls.fields.set(d[1], { type: d[2] ? d[2].trim() : t ? t.base : "", static: true, priv: false });
        }
        decos = [];
      }
      out.push(cls);
    }
    return out;
  }

  const scan = (lang, text, file) => (lang === "java" ? scanJava(text, file) : lang === "python" ? scanPython(text, file) : lang === "cpp" || lang === "c" ? scanC(text, file, lang) : []);

  // files: [{name, lang, text}] -> every class in them
  function build(files) {
    const classes = [], byName = new Map();
    for (const f of files) {
      if (!isCode(f.lang)) continue;
      for (const c of scan(f.lang, f.text, f.name)) { classes.push(c); if (!byName.has(c.name)) byName.set(c.name, c); }
    }
    return { classes, byName };
  }

  // a class's own members and what it inherits: Map name -> member
  function members(project, cls, seen = new Set()) {
    const out = { fields: new Map(), methods: new Map() };
    if (!cls || seen.has(cls)) return out;
    seen.add(cls);
    for (const b of cls.bases) {
      const base = project.byName.get(b);
      if (!base) continue;
      const inherited = members(project, base, seen);
      inherited.fields.forEach((v, k) => out.fields.set(k, { ...v, from: v.from || base.name }));
      inherited.methods.forEach((v, k) => out.methods.set(k, { ...v, from: v.from || base.name }));
    }
    cls.fields.forEach((v, k) => out.fields.set(k, { ...v, from: cls.name }));
    cls.methods.forEach((v, k) => out.methods.set(k, { ...v, from: cls.name }));
    return out;
  }

  // the classes whose body holds the offset, innermost first; for C++ also the class named in `Seat::occupy(...) {`
  function enclosing(project, file, text, offset) {
    const hit = project.classes.filter((c) => c.file === file && c.start <= offset && offset <= c.end).sort((a, b) => (a.end - a.start) - (b.end - b.start));
    const lang = hit[0] ? hit[0].lang : null;
    if (!hit.length || lang === "cpp") {
      const before = strip("cpp", text.slice(0, offset));
      let q = null;
      for (let m, re = /\b([A-Za-z_]\w*)\s*::\s*~?[A-Za-z_]\w*\s*\([^;{}]*\)[^;{}]*\{/g; (m = re.exec(before)); ) q = m;
      if (q) {
        const depth = (before.slice(q.index + q[0].length - 1).match(/\{/g) || []).length - (before.slice(q.index + q[0].length - 1).match(/\}/g) || []).length;
        const c = depth > 0 && project.byName.get(q[1]);
        if (c) hit.unshift(c);
      }
    }
    return hit;
  }

  // ------------------------------------------------------------------ what is in front of the cursor

  const CALL = String.raw`\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)`, INDEX = String.raw`\[[^\[\]]*\]`;
  const LINK = String.raw`[\w$]+(?:\s*(?:${CALL}|${INDEX}))*`;
  const CHAIN_END = new RegExp(String.raw`(?:new\s+)?${LINK}(?:\s*(?:\.|->|::)\s*${LINK})*$`);
  const CHAIN_START = new RegExp(String.raw`^\s*(?:new\s+)?${LINK}(?:\s*(?:\.|->|::)\s*${LINK})*`);

  function segments(chain) {  // "new Seat(1).seats[0].get(2)" -> [{name, call, index, ctor}]
    const out = [], re = new RegExp(String.raw`\s*(?:(new)\s+)?([\w$]+)((?:\s*(?:${CALL}|${INDEX}))*)\s*(?:\.|->|::|$)`, "y");
    let at = 0;
    while (at < chain.length) {
      re.lastIndex = at;
      const m = re.exec(chain);
      if (!m || m[0].length === 0) return null;
      out.push({ name: m[2], ctor: !!m[1], call: /^\s*\(/.test(m[3]), index: (m[3].match(/\[[^\]]*\]/g) || []).length });
      at = re.lastIndex;
    }
    return out.length ? out : null;
  }
  // the expression before the accessor at the end of `before`: {chain, accessor} or null
  function receiver(lang, before) {
    const acc = lang === "cpp" || lang === "c" ? /(\.|->|::)\s*$/.exec(before) : /(\.)\s*$/.exec(before);
    if (!acc) return null;
    const tail = before.slice(Math.max(0, acc.index - 240), acc.index);
    const lit = /(["'])(?:\\.|(?!\1).)*\1\s*$/.exec(tail);
    if (lit && lang === "python") return { literal: { base: "str", args: [], dims: 0 }, accessor: acc[1] };
    if (lit && lit[1] === '"' && (lang === "java" || lang === "cpp")) return { literal: { base: lang === "java" ? "String" : "string", args: [], dims: 0 }, accessor: acc[1] };
    if (lang === "python" && /\]\s*$/.test(tail) && !CHAIN_END.test(tail)) return { literal: { base: "list", args: [], dims: 0 }, accessor: acc[1] };
    const m = CHAIN_END.exec(tail);
    const segs = m && segments(m[0]);
    return segs ? { segs, accessor: acc[1] } : null;
  }

  const ELEMENT_FIRST = new Set(["get", "getfirst", "getlast", "peek", "peekfirst", "peeklast", "poll", "pollfirst", "polllast", "pop", "remove", "element", "first", "last", "floor", "ceiling", "lower",
    "higher", "next", "orelse", "orelsethrow", "orelseget", "at", "front", "back", "top", "value", "front", "back", "get_or_none", "popleft", "popitem"]);
  const MAP_VALUE = new Set(["get", "getordefault", "remove", "put", "putifabsent", "computeifabsent", "computeifpresent", "merge", "at", "setdefault", "pop"]);
  const SMART = new Set(["shared_ptr", "unique_ptr", "weak_ptr", "optional", "Optional", "iterator", "reference_wrapper"]);

  function applyIndex(t, n, lang) {  // t[0] n times: an array, a list or map's element, or (C, C++) the thing a pointer points to
    for (let i = 0; i < n && t; i++) {
      if (t.dims > 0) t = { ...t, dims: t.dims - 1 };
      else if (t.args.length) t = t.args.length > 1 && /map|dict|Dict/.test(t.base) ? t.args[1] : t.args[0];
      else if (lang === "cpp" || lang === "c") continue;
      else return null;
    }
    return t;
  }
  const T = (base, args = []) => ({ base, args, dims: 0 });
  const STREAMS = { cout: "ostream", cerr: "ostream", clog: "ostream", cin: "istream" };
  function iterElement(t, lang) {  // what a for loop hands out: a map gives its pairs (C++) or keys (Python), anything else its elements
    if (t && t.args.length > 1 && /map|Map|dict|Dict/.test(t.base)) return lang === "python" ? t.args[0] : T("pair", t.args);
    return applyIndex(t, 1, lang);
  }
  const Lib = () => root.Stdlib || (typeof require !== "undefined" ? require("./stdlib.js") : null);  // what the language's own library has (stdlib.js)
  function builtinStep(t, seg) {  // what a call on a library type returns, when it is about the element type
    const n = seg.name.toLowerCase(), a = t.args;
    if (!a.length) return null;
    const isMap = a.length > 1 && /map|Map|dict|Dict/.test(t.base);
    if (seg.call) {
      if (isMap) {
        if (MAP_VALUE.has(n)) return a[1];
        if (n === "keyset") return T("Set", [a[0]]);
        if (n === "values") return T("Collection", [a[1]]);
        if (n === "entryset") return T("Set", [T("Entry", a)]);
        if (n === "find" || n === "begin" || n === "end") return T("map_iterator", a);
        if (/key$/.test(n)) return a[0];
        if (n === "keys") return T("list", [a[0]]);
        if (n === "items") return T("list", [T("tuple", a)]);
        return null;
      }
      if (t.base === "Entry") return n === "getkey" ? a[0] : n === "getvalue" ? a[1] : null;
      if (ELEMENT_FIRST.has(n)) return a[0];
      if (n === "iterator" || n === "begin" || n === "end" || n === "find") return T("iterator", a);
      return null;
    }
    if (t.base === "pair" || t.base === "tuple") return n === "first" ? a[0] : n === "second" ? a[1] : null;
    return null;
  }
  function deref(t, accessor) {  // `->` on a pointer-like, and `.` on an Optional-like, both mean the thing inside
    if (!t) return t;
    if (accessor === "->" && t.base === "map_iterator") return T("pair", t.args);
    if (accessor === "->" && SMART.has(t.base) && t.args.length) return t.args[0];
    return t;
  }

  // ------------------------------------------------------------------ resolving a name or an expression to a type

  const regexEscape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  function lastBefore(text, re, offset) {  // the match nearest above the cursor, else the first one anywhere
    let best = null, first = null;
    for (let m; (m = re.exec(text)); ) {
      if (!first) first = m;
      if (m.index < offset) best = m;
      if (m[0].length === 0) re.lastIndex++;
    }
    return best || first;
  }
  function varType(ctx, name, depth) {
    const { lang, text } = ctx, s = strip(lang, text);
    let m;
    if (lang === "java") {
      m = lastBefore(s, new RegExp(String.raw`(?:^|[^\w$.])((?:final\s+)?[A-Za-z_$][\w$.]*(?:\s*<[^;(){}=]*>)?(?:\s*\[\s*\])*)\s+${regexEscape(name)}\b\s*(?=[=;,):\[])`, "g"), ctx.offset);
      if (!m) return null;
      const t = parseType(m[1], lang);
      if (t && t.base === "var") {
        const rhs = /^\s*=\s*([^;]*)/.exec(s.slice(m.index + m[0].length - 1));
        return rhs ? exprType(ctx, rhs[1], depth + 1) : null;
      }
      return t;
    }
    if (lang === "python") {
      const O = text;
      m = lastBefore(O, new RegExp(String.raw`(?:^|[(,\s])${regexEscape(name)}\s*:\s*([^=,)\n]+?)\s*(?:=|,|\)|:|$)`, "gm"), ctx.offset);
      if (m && !/^\s*(?:if|elif|else|while|for|try|with|class)\b/.test(O.slice(O.lastIndexOf("\n", m.index) + 1, m.index + 1))) return parseType(m[1], lang);
      const assign = lastBefore(s, new RegExp(String.raw`^[ \t]*${regexEscape(name)}\s*=(?!=)[ \t]*(.*)$`, "gm"), ctx.offset);
      if (assign) return exprType(ctx, O.slice(assign.index + assign[0].indexOf("=") + 1, assign.index + assign[0].length), depth + 1);
      const loop = lastBefore(s, new RegExp(String.raw`^[ \t]*for\s+(?:[\w, ()]*[\s,(])?${regexEscape(name)}\s+in\s+(.+?)\s*:\s*$`, "gm"), ctx.offset);
      if (loop) return iterElement(exprType(ctx, O.slice(loop.index + loop[0].indexOf(" in ") + 4, loop.index + loop[0].lastIndexOf(":")), depth + 1), lang);
      const w = lastBefore(s, new RegExp(String.raw`\bwith\s+(.+?)\s+as\s+${regexEscape(name)}\b`, "g"), ctx.offset);
      return w ? exprType(ctx, O.slice(w.index + 5, w.index + 5 + w[1].length), depth + 1) : null;
    }
    // C and C++
    const loop = lastBefore(s, new RegExp(String.raw`for\s*\(\s*((?:const\s+)?[A-Za-z_][\w:]*(?:\s*<[^;(){}=]*>)?)\s*[*&]*\s*${regexEscape(name)}\s*:\s*([^)]+)\)`, "g"), ctx.offset);
    const decl = lastBefore(s, new RegExp(String.raw`(?:^|[^\w$:.>])((?:const\s+|struct\s+|unsigned\s+)*[A-Za-z_][\w:]*(?:\s*<[^;(){}=]*>)?)(?:\s+[*&]*\s*|\s*[*&]+\s*)(?:const\s+)?${regexEscape(name)}\b\s*(?=[=;,)\[({:])`, "g"), ctx.offset);
    const inLoop = loop && decl && decl.index >= loop.index && decl.index < loop.index + loop[0].length;  // `for (auto& s : seats)` also looks like a declaration of s
    const pick = inLoop ? loop : loop && decl ? (loop.index > decl.index ? loop : decl) : loop || decl;
    if (!pick) return null;
    const t = parseType(pick[1], lang);
    if (t && t.base === "auto") {
      if (pick === loop) return iterElement(exprType(ctx, pick[2], depth + 1), lang);
      const rhs = /^\s*=\s*([^;]*)/.exec(s.slice(pick.index + pick[0].length - 1));
      return rhs ? exprType(ctx, rhs[1], depth + 1) : null;
    }
    return t;
  }
  function literalType(lang, r) {
    if (lang === "python") return null;  // inferPy knows Python's
    if (/^"/.test(r)) return T(lang === "java" ? "String" : lang === "cpp" ? "string" : "char", []);
    if (lang === "java" || lang === "cpp" || lang === "c") {
      if (/^'/.test(r)) return T("char");
      if (/^-?\d+\.\d*(?:[fF])?\b|^-?\d+[eE]/.test(r)) return T("double");
      if (/^-?\d+[lL]\b/.test(r)) return T("long");
      if (/^-?\d+\b/.test(r)) return T("int");
      if (/^(true|false)\b/.test(r)) return T(lang === "java" ? "boolean" : "bool");
    }
    let m;
    if (lang === "java" && (m = /^new\s+([A-Za-z_$][\w$.]*)\s*((?:\[[^\]]*\]\s*)+)/.exec(r))) return { base: m[1].split(".").pop(), args: [], dims: (m[2].match(/\[/g) || []).length };
    if (lang === "java" && (m = /^new\s+([A-Za-z_$][\w$.]*)\s*(<[^()]*>)?\s*\(/.exec(r)) && m[2]) return parseType(m[1] + m[2], lang);  // new ArrayList<String>(): the arguments come with it
    return null;
  }
  function exprType(ctx, rhs, depth = 0) {  // the type of a short expression: new Seat(), seats.get(0), make_shared<Seat>(...), "abc", [Seat()]
    if (depth > 4 || !rhs) return null;
    { const lit = literalType(ctx.lang, rhs.trim()); if (lit) return lit; }
    if (ctx.lang === "python") { const p = inferPy(rhs, null); if (p) return p; }
    const mk = /^\s*(?:std::)?make_(shared|unique)\s*<\s*([^>]+)>/.exec(rhs);
    if (mk) return T(mk[1] === "shared" ? "shared_ptr" : "unique_ptr", [parseType(mk[2], ctx.lang)].filter(Boolean));
    const m = CHAIN_START.exec(rhs);
    const segs = m && segments(m[0].trim());
    return segs ? resolve(ctx, segs, depth + 1) : null;
  }
  function lookup(ctx, name) {
    const p = ctx.project, here = [...p.classes].filter((c) => c.name === name);
    return here.find((c) => c.file === ctx.file) || here[0] || null;
  }
  function typeOfMember(ctx, cls, seg) {
    const m = members(ctx.project, cls);
    if (seg.call) { const meth = m.methods.get(seg.name); return meth ? parseType(meth.ret, cls.lang) : null; }
    const f = m.fields.get(seg.name);
    return f ? parseType(f.type, cls.lang) : null;
  }
  function resolve(ctx, segs, depth = 0) {  // the type an expression has: {base, args, dims, isClass?} or null
    if (depth > 4 || !segs || !segs.length) return null;
    if (ctx.lang === "cpp" && segs[0].name === "std" && segs.length > 1) segs = segs.slice(1);  // std::cout is cout
    const s0 = segs[0], enc = ctx.encl[0];
    let t = null, isClass = false;
    if ((s0.name === "this" || s0.name === "self") && !s0.call && enc) t = T(enc.name);
    else if (s0.name === "super" && enc && enc.bases[0]) t = T(enc.bases[0]);
    else if (s0.ctor || (s0.call && lookup(ctx, s0.name))) t = T(s0.name);
    else if (s0.call) {
      const own = enc && members(ctx.project, enc).methods.get(s0.name);
      if (own) t = parseType(own.ret, enc.lang);
      else if (ctx.lang === "python") { const f = new RegExp(String.raw`^[ \t]*(?:async\s+)?def\s+${regexEscape(s0.name)}\s*\([^)]*\)\s*->\s*([^:]+):`, "m").exec(ctx.text); t = f ? parseType(f[1], "python") : null; }
      else if (ctx.lang === "cpp" || ctx.lang === "c") { const f = new RegExp(String.raw`(?:^|[;}\s])([A-Za-z_][\w:<>,\s*&]*?)[\s*&]+${regexEscape(s0.name)}\s*\(`, "m").exec(strip(ctx.lang, ctx.text)); t = f ? parseType(f[1], ctx.lang) : null; }
    } else {
      t = varType(ctx, s0.name, depth);
      if (!t && enc) {
        const f = members(ctx.project, enc).fields.get(s0.name);
        if (f) t = parseType(f.type, enc.lang);
      }
      if (!t && lookup(ctx, s0.name)) { t = T(s0.name); isClass = true; }
      if (!t && ctx.lang === "cpp" && STREAMS[s0.name]) t = T(STREAMS[s0.name]);  // cout, cin: objects the library provides
      if (!t && Lib() && Lib().find(ctx.lang, s0.name) && (ctx.lang !== "python" || /^[a-z]/.test(s0.name))) { t = T(s0.name); isClass = true; }  // Math, Arrays, Collections; math, heapq
    }
    t = applyIndex(t, s0.index, ctx.lang);
    for (let i = 1; i < segs.length && t; i++) {
      const cls = lookup(ctx, t.base);
      const seg = segs[i];
      const lib = !cls && Lib() ? Lib().step(ctx.lang, t, seg, parseType) : null;
      const next = cls ? typeOfMember(ctx, cls, seg) : lib || builtinStep(t, seg);
      t = applyIndex(next, seg.index, ctx.lang);
      isClass = false;
    }
    return t ? { ...t, isClass } : null;
  }

  // ------------------------------------------------------------------ names declared in the file (variables, parameters, functions)

  const KEYWORDS_SKIP = new Set(["if", "else", "while", "for", "switch", "return", "sizeof", "new", "delete", "case", "do", "throw", "catch", "try", "and", "or", "not", "in", "is", "lambda", "print"]);
  function declared(lang, text, cutFrom, cutTo, extraSkip) {  // Map name -> true when it is a function. The word being typed (cutFrom..cutTo) is left out.
    const code = text.slice(0, cutFrom) + " " + text.slice(cutTo), s = strip(lang, code), found = new Map();
    const add = (n, fn) => { if (n && !STATEMENT.has(n) && !KEYWORDS_SKIP.has(n) && !(extraSkip && extraSkip.has(n)) && !found.has(n)) found.set(n, !!fn); };
    if (lang === "python") {
      for (const m of s.matchAll(/^[ \t]*(?:async\s+)?def\s+([A-Za-z_]\w*)\s*\(([^)]*)\)/gm)) { add(m[1], true); for (const p of splitParams(m[2])) add(p.name); }
      for (const m of s.matchAll(/^[ \t]*([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*(?::[^=\n]+)?=(?!=)/gm)) m[1].split(",").forEach((n) => add(n.trim()));
      for (const m of s.matchAll(/\bfor\s+([\w, ()]+?)\s+in\b/g)) m[1].replace(/[()]/g, "").split(",").forEach((n) => add(n.trim()));
      for (const m of s.matchAll(/\b(?:as)\s+([A-Za-z_]\w*)/g)) add(m[1]);
      for (const m of s.matchAll(/^[ \t]*from\s+[\w.]+\s+import\s+([^\n]+)/gm)) m[1].split(",").forEach((n) => add(n.trim().split(/\s+as\s+/).pop().replace(/[()]/g, "")));
      for (const m of s.matchAll(/^[ \t]*import\s+([^\n]+)/gm)) m[1].split(",").forEach((n) => add(n.trim().split(/\s+as\s+/).pop().split(".")[0]));
      return found;
    }
    const type = String.raw`[A-Za-z_][\w:.]*(?:\s*<[^;(){}=]*>)?(?:\s*\[\s*\])*`;
    for (const m of s.matchAll(new RegExp(String.raw`\b(${type})(?:\s+[*&]*\s*|\s*[*&]+\s*)([A-Za-z_]\w*)\s*(?=([=;,):(\[]))`, "g"))) {
      if (!STATEMENT.has(m[1]) || m[1] === "static" || m[1] === "final" || m[1] === "const") add(m[2], m[3] === "(");
    }
    for (const m of s.matchAll(/,\s*[*&]*([A-Za-z_]\w*)\s*=(?!=)/g)) add(m[1]);
    for (const m of s.matchAll(/^[ \t]*#\s*define\s+([A-Za-z_]\w*)/gm)) add(m[1]);
    return found;
  }

  const api = { strip, parseType, scan, build, members, enclosing, receiver, segments, resolve, exprType, declared, lookup, deref };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Symbols = api;
})(typeof window !== "undefined" ? window : globalThis);
