// Autocomplete for the Monaco editor in Java, Python, C++ and C: names declared in the code, the members of the candidate's own classes (in any file),
// the library classes (Java, with auto-import), and snippets. JavaScript already gets all of this from Monaco's own service (see editor.js).
// The reading of classes and types is in symbols.js; what's here is the library knowledge and the suggestion lists.
// shortcut: the variable's type comes from a regex over its declaration, so chained calls get generic suggestions; a Java language server if that's not enough.
window.setupComplete = (monaco) => {
  const coll = "add addAll contains isEmpty size clear remove stream forEach toArray";
  const list = coll + " get set indexOf lastIndexOf subList sort";
  const deque = coll + " offer offerFirst offerLast poll pollFirst pollLast peek peekFirst peekLast push pop addFirst addLast removeFirst removeLast";
  const map = "put get getOrDefault containsKey containsValue putIfAbsent computeIfAbsent computeIfPresent merge remove keySet values entrySet size isEmpty clear forEach";
  const set = coll + " containsAll retainAll removeAll";
  const sb = "append toString length charAt setCharAt insert deleteCharAt delete reverse setLength indexOf";
  const types = {
    "java.util": {
      List: list, ArrayList: list, LinkedList: list + " " + deque, Deque: deque, ArrayDeque: deque,
      Queue: coll + " offer poll peek", PriorityQueue: coll + " offer poll peek", Stack: list + " push pop peek empty",
      Map: map, HashMap: map, LinkedHashMap: map,
      TreeMap: map + " firstKey lastKey floorKey ceilingKey lowerKey higherKey firstEntry lastEntry pollFirstEntry pollLastEntry headMap tailMap",
      Set: set, HashSet: set, LinkedHashSet: set, TreeSet: set + " first last floor ceiling lower higher pollFirst pollLast headSet tailSet",
      Iterator: "hasNext next remove", Arrays: "sort fill asList toString deepToString copyOf copyOfRange binarySearch stream equals",
      Collections: "sort reverse reverseOrder swap max min emptyList nCopies frequency unmodifiableList",
      Comparator: "comparing comparingInt naturalOrder reverseOrder", Objects: "equals hash requireNonNull isNull nonNull",
      Random: "nextInt nextLong nextDouble nextBoolean", Optional: "of empty ofNullable isPresent isEmpty get orElse orElseThrow ifPresent map", UUID: "randomUUID toString",
    },
    "java.util.stream": { Collectors: "toList toSet toMap groupingBy counting joining", IntStream: "range rangeClosed of" },
    "java.util.concurrent": { ConcurrentHashMap: map, CompletableFuture: "supplyAsync runAsync thenApply thenAccept join", ExecutorService: "submit execute shutdown awaitTermination", Executors: "newFixedThreadPool newCachedThreadPool newSingleThreadExecutor", TimeUnit: "" },
    "java.util.concurrent.atomic": { AtomicInteger: "get set incrementAndGet getAndIncrement addAndGet compareAndSet", AtomicLong: "get set incrementAndGet getAndIncrement addAndGet compareAndSet" },
    "java.util.concurrent.locks": { ReentrantLock: "lock unlock tryLock", ReentrantReadWriteLock: "readLock writeLock" },
    "java.time": { Instant: "now plusSeconds toEpochMilli isBefore isAfter", LocalDate: "now of plusDays isBefore isAfter", LocalDateTime: "now plusMinutes plusHours isBefore isAfter", Duration: "between ofSeconds ofMinutes toMillis" },
    "": {
      String: "length charAt substring indexOf lastIndexOf contains startsWith endsWith equals equalsIgnoreCase compareTo split trim strip isEmpty isBlank toCharArray toLowerCase toUpperCase replace repeat chars valueOf join format",
      StringBuilder: sb, Math: "abs max min pow sqrt floor ceil round random floorMod",
      Integer: "parseInt valueOf compare MAX_VALUE MIN_VALUE toBinaryString bitCount", Long: "parseLong valueOf compare MAX_VALUE MIN_VALUE",
      Double: "parseDouble valueOf compare MAX_VALUE MIN_VALUE", Character: "isDigit isLetter isLetterOrDigit isUpperCase isLowerCase toLowerCase toUpperCase getNumericValue",
      Boolean: "parseBoolean TRUE FALSE", System: "out currentTimeMillis nanoTime arraycopy", Thread: "sleep start join currentThread",
    },
  };
  const methods = {}, packages = {};
  for (const [pkg, classes] of Object.entries(types))
    for (const [name, m] of Object.entries(classes)) { methods[name] = [...new Set(m.split(" ").filter(Boolean))]; packages[name] = pkg; }
  Object.assign(methods, { TreeNode: ["val", "left", "right"], ListNode: ["val", "next"] });
  const where = {
    "java.util": "Optional OptionalInt OptionalDouble Random Scanner UUID BitSet Objects Arrays Collections StringJoiner Comparator Iterator ListIterator Collection Queue Deque SortedSet NavigableSet SortedMap NavigableMap EnumMap WeakHashMap IdentityHashMap Hashtable Vector Stack LinkedList ArrayDeque PriorityQueue TreeSet TreeMap LinkedHashSet LinkedHashMap Set Map List ArrayList HashMap HashSet",
    "java.util.stream": "Stream IntStream LongStream DoubleStream Collectors", "java.util.function": "Function BiFunction Supplier Consumer BiConsumer Predicate UnaryOperator BinaryOperator",
    "java.util.concurrent": "ExecutorService Executors Future CompletableFuture TimeUnit ConcurrentHashMap BlockingQueue LinkedBlockingQueue ConcurrentLinkedQueue Callable",
    "java.util.concurrent.atomic": "AtomicInteger AtomicLong AtomicBoolean AtomicReference", "java.util.concurrent.locks": "ReentrantLock",
    "java.time": "LocalDate LocalDateTime LocalTime Instant Duration", "java.time.format": "DateTimeFormatter", "java.math": "BigInteger BigDecimal", "java.util.regex": "Pattern Matcher",
    "java.io": "File", "java.nio.file": "Files Path Paths",
  };
  for (const [pkg, names] of Object.entries(where)) for (const n of names.split(" ")) if (!packages[n]) packages[n] = pkg;
  const javaTypes = () => [...new Set([...Object.keys(methods), ...(window.Stdlib ? window.Stdlib.table("java").keys() : [])])].filter((n) => !/(?:Exception|Error)$/.test(n) || packages[n] !== undefined || ["Exception", "RuntimeException", "Error"].includes(n));

  const snippets = {
    sout: "System.out.println(${1});", psvm: "public static void main(String[] args) {\n\t${0}\n}",
    fori: "for (int ${1:i} = 0; ${1:i} < ${2:n}; ${1:i}++) {\n\t${0}\n}", foreach: "for (${1:var} ${2:x} : ${3:items}) {\n\t${0}\n}",
    "while": "while (${1:condition}) {\n\t${0}\n}", "if": "if (${1:condition}) {\n\t${0}\n}", ifelse: "if (${1:condition}) {\n\t${2}\n} else {\n\t${0}\n}",
    "try": "try {\n\t${1}\n} catch (${2:Exception} e) {\n\t${0}\n}", "switch": "switch (${1:value}) {\n\tcase ${2} -> ${3};\n\tdefault -> ${0};\n}",
    method: "public ${1:void} ${2:name}(${3}) {\n\t${0}\n}", "class": "class ${1:Name} {\n\t${0}\n}",
    "interface": "interface ${1:Name} {\n\t${0}\n}", "enum": "enum ${1:Name} {\n\t${0}\n}", record: "record ${1:Name}(${2}) {}",
  };
  const keywords = "abstract boolean break byte case catch char continue default do double else extends final finally float for implements import instanceof int long new null private protected public return short static super this throw throws true false var void".split(" ");

  // ---- what the other languages know about their library types, by name only
  const py = {
    str: "capitalize casefold center count encode endswith find format index isalnum isalpha isdigit islower isspace isupper join ljust lower lstrip partition replace rfind rjust rsplit rstrip split splitlines startswith strip swapcase title upper zfill",
    list: "append clear copy count extend index insert pop remove reverse sort", dict: "clear copy fromkeys get items keys pop popitem setdefault update values",
    set: "add clear copy difference discard intersection isdisjoint issubset issuperset pop remove union update", tuple: "count index",
    deque: "append appendleft clear count extend extendleft pop popleft remove reverse rotate", int: "bit_length to_bytes", float: "is_integer hex",
  };
  const cpp = {
    string: "append at back c_str capacity clear compare empty end erase find front insert length pop_back push_back replace size substr data resize rfind",
    vector: "at back begin clear emplace_back empty end erase front insert pop_back push_back resize size reserve capacity data",
    deque: "at back begin clear emplace_back emplace_front empty end erase front insert pop_back pop_front push_back push_front size",
    list: "back begin clear empty end erase front insert pop_back pop_front push_back push_front remove size sort reverse",
    map: "at begin clear count emplace empty end erase find insert size lower_bound upper_bound", set: "begin clear count emplace empty end erase find insert size lower_bound upper_bound",
    queue: "back emplace empty front pop push size", stack: "emplace empty pop push size top", priority_queue: "emplace empty pop push size top",
    pair: "first second", optional: "has_value value value_or reset", shared_ptr: "get reset use_count", unique_ptr: "get release reset",
  };
  cpp.unordered_map = cpp.map; cpp.unordered_set = cpp.set; cpp.multimap = cpp.map; cpp.multiset = cpp.set; cpp.array = cpp.vector;
  const PY_KEYWORDS = "False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield".split(" ");
  const PY_BUILTINS = "print len range int str float bool list dict set tuple sorted reversed enumerate zip map filter sum min max abs any all isinstance input open type super round divmod chr ord hex bin id iter next repr".split(" ");
  const C_KEYWORDS = "auto break case char const continue default do double else enum extern float for goto if inline int long register return short signed sizeof static struct switch typedef union unsigned void volatile while bool true false NULL".split(" ");
  const CPP_KEYWORDS = C_KEYWORDS.concat("class namespace new delete public private protected virtual override final template typename using try catch throw nullptr this operator explicit constexpr noexcept static_cast dynamic_cast const_cast reinterpret_cast".split(" "));
  const CPP_NAMES = "std::string std::vector std::map std::unordered_map std::set std::unordered_set std::queue std::stack std::deque std::pair std::shared_ptr std::unique_ptr std::make_shared std::make_unique std::cout std::cin std::endl std::sort std::min std::max std::move".split(" ");
  const snippets2 = {
    python: { def: "def ${1:name}(${2:self}):\n\t${0:pass}", "class": "class ${1:Name}:\n\tdef __init__(self${2}):\n\t\t${0:pass}", "for": "for ${1:item} in ${2:items}:\n\t${0}", "if": "if ${1:condition}:\n\t${0}", main: "if __name__ == \"__main__\":\n\t${0}", "try": "try:\n\t${1}\nexcept ${2:Exception} as e:\n\t${0}" },
    cpp: { main: "int main() {\n\t${0}\n\treturn 0;\n}", "for": "for (int ${1:i} = 0; ${1:i} < ${2:n}; ${1:i}++) {\n\t${0}\n}", "while": "while (${1:condition}) {\n\t${0}\n}", "class": "class ${1:Name} {\npublic:\n\t${0}\n};", "struct": "struct ${1:Name} {\n\t${0}\n};", cout: "std::cout << ${1} << std::endl;" },
    c: { main: "int main(void) {\n\t${0}\n\treturn 0;\n}", "for": "for (int ${1:i} = 0; ${1:i} < ${2:n}; ${1:i}++) {\n\t${0}\n}", "while": "while (${1:condition}) {\n\t${0}\n}", "struct": "typedef struct {\n\t${0}\n} ${1:Name};", printf: "printf(\"${1}\\n\"${2});" },
  };

  const nameOf = (model) => decodeURIComponent(model.uri.path.replace(/^\//, "")) || "main";
  const family = (lang) => (lang === "c" || lang === "cpp" ? "c" : lang);  // C and C++ share headers; no other languages mix
  const cached = new Map();
  const projectOf = (lang) => {  // the files of this language in the editor, read again only when one of them changed
    const models = monaco.editor.getModels().filter((m) => family(m.getLanguageId()) === family(lang));
    const key = models.map((m) => m.uri.toString() + ":" + m.getVersionId() + ":" + m.getLanguageId()).join("|"), hit = cached.get(family(lang));
    if (hit && hit.key === key) return hit.project;
    const project = window.Symbols.build(models.map((m) => ({ name: nameOf(m), lang: m.getLanguageId(), text: m.getValue() })));
    cached.set(family(lang), { key, project });
    return project;
  };

  const sigOf = (v) => (v.params || []).filter((p, i, all) => all.indexOf(p) === i).map((p) => `(${p})`).join(" ");
  const memberItems = (ctx, cls, isClass, range, K, snip) => {
    const m = window.Symbols.members(ctx.project, cls), inside = new Set(ctx.encl.map((c) => c.name)), out = [];
    const lang = ctx.lang, visible = (v, name) => !(v.priv && !inside.has(v.from)) && !(lang === "python" && /^__\w+__$/.test(name))
      && !(lang === "python" && /^__/.test(name) && !inside.has(v.from)) && !(isClass && (lang === "java" || lang === "cpp") && !v.static);
    const rank = (v, name) => (/^_/.test(name) ? "2_" : v.from === cls.name ? "0_" : "1_");
    m.methods.forEach((v, name) => {
      if (!visible(v, name)) return;
      const empty = (v.params || []).every((p) => !p);
      out.push({ label: { label: name, detail: v.params && v.params.length ? ` ${sigOf(v) || "()"}` : "()", description: (v.ret || "").replace(/\s+/g, " ").trim() }, kind: K.Method, range,
        insertText: name + (empty ? "()" : "($0)"), insertTextRules: snip, detail: `${(v.ret || "").trim()} (${v.from})`.replace(/^ \(/, "("), sortText: rank(v, name) + name });
    });
    m.fields.forEach((v, name) => {
      if (m.methods.has(name) && lang === "java" || !visible(v, name)) return;
      out.push({ label: name, kind: lang === "java" && cls.kind === "enum" && v.static ? K.EnumMember : K.Field, range, insertText: name, detail: `${(v.type || "").trim()} (${v.from})`.replace(/^ \(/, "("), sortText: rank(v, name) + name });
    });
    return out;
  };
  const libraryItems = (lang, t, range, K, snip) => {
    const Lib = window.Stdlib, tparams = Lib ? Lib.paramsOf(lang, t.base) : [];
    const text = (a) => a.base + (a.args.length ? "<" + a.args.map(text).join(", ") + ">" : "") + "[]".repeat(a.dims || 0);
    const shown = (x) => (x || "").replace(/\b[A-Z]\b/g, (p) => { const i = tparams.indexOf(p); return i >= 0 && t.args[i] ? text(t.args[i]) : p; });  // List<Seat>: get() gives Seat, not E
    const label = (m) => ({ label: m.name, detail: m.params ? ` (${shown(m.params).split(",").map((x) => x.trim()).filter(Boolean).join(", ")})` : "", description: shown(m.ret) });
    if (t.dims > 0) return [{ label: "length", kind: K.Field, range, insertText: "length", detail: "int", sortText: "0_length" }];
    const all = Lib && Lib.members(lang, t.base);
    if (all) {
      const out = [];
      all.forEach((m, name) => {
        if (!!m.static !== !!t.isClass) return;  // `Math.` lists statics only, `list.` lists what a list has
        if (lang === "python" && /^__/.test(name)) return;
        out.push(m.field
          ? { label: { label: name, description: shown(m.ret) }, kind: m.static && /^[A-Z_0-9]+$/.test(name) ? K.Constant : K.Field, range, insertText: name, detail: shown(m.ret), sortText: "0_" + name }
          : { label: label(m), kind: K.Method, range, insertText: name + (m.params ? "($0)" : "()"), insertTextRules: snip, detail: shown(m.ret), sortText: "0_" + name });
      });
      if (out.length) return out;
    }
    const table = lang === "python" ? py : lang === "java" ? Object.fromEntries(Object.entries(methods).map(([k, v]) => [k, v.join(" ")])) : cpp;
    const names = table[t.base];
    if (!names) return null;
    return (Array.isArray(names) ? names : names.split(" ")).filter(Boolean).map((n) => ({ label: n, kind: K.Method, range, insertText: n + "($0)", insertTextRules: snip, detail: t.base }));
  };
  // what is in `std::`, and the C and C++ functions that are usable without a dot
  const stdItems = (range, K, snip) => {
    const Lib = window.Stdlib, out = [];
    Lib.CPP_NAMES.forEach(([n, ret]) => out.push({ label: { label: n, description: ret || "" }, kind: ret ? K.Variable : K.Class, range, insertText: n, sortText: "0_" + n }));
    Object.entries(Lib.CPP_FUNCS).forEach(([n, sig]) => sig && out.push({ label: { label: n, detail: " " + sig.replace(/:[^:)]*$/, ""), description: (/:([^:)]*)$/.exec(sig) || [])[1] || "" }, kind: K.Function, range, insertText: n + "($0)", insertTextRules: snip, sortText: "1_" + n }));
    return out;
  };
  const cFunctionItems = (lang, range, K, snip) => {
    const Lib = window.Stdlib, out = [], seen = new Set();
    for (const [n, sig] of Object.entries(Lib.C_FUNCS)) { seen.add(n); out.push({ label: { label: n, detail: " " + sig.replace(/:[^:)]*$/, ""), description: (/:([^:)]*)$/.exec(sig) || [])[1] || "" }, kind: K.Function, range, insertText: n + "($0)", insertTextRules: snip, detail: "C library", sortText: "3_" + n }); }
    if (lang === "cpp") for (const [n, sig] of Object.entries(Lib.CPP_FUNCS)) if (sig && !seen.has(n)) out.push({ label: { label: n, detail: " " + sig.replace(/:[^:)]*$/, ""), description: (/:([^:)]*)$/.exec(sig) || [])[1] || "" }, kind: K.Function, range, insertText: n + "($0)", insertTextRules: snip, detail: "std", sortText: "3_" + n });
    Lib.C_NAMES.forEach((n) => { if (!seen.has(n)) out.push({ label: n, kind: K.Constant, range, insertText: n, sortText: "4_" + n }); });
    return out;
  };
  const importEditFor = (model, ctx, cls) => {  // a class from another file needs an import (Python) or an include (C, C++)
    const code = model.getValue(), lang = ctx.lang;
    if (cls.file === ctx.file) return [];
    if (lang === "python") {
      if (!/\.py$/.test(cls.file)) return [];
      const mod = cls.file.replace(/\.py$/, "");
      if (new RegExp(`^\\s*from\\s+${mod}\\s+import\\s+.*\\b${cls.name}\\b`, "m").test(code) || new RegExp(`^\\s*import\\s+${mod}\\b`, "m").test(code)) return [];
      const lines = code.split("\n");
      let at = 1;
      lines.forEach((l, i) => { if (i < 40 && /^(from|import)\s/.test(l)) at = i + 2; });
      return [{ range: new monaco.Range(at, 1, at, 1), text: `from ${mod} import ${cls.name}\n` }];
    }
    if ((lang === "cpp" || lang === "c") && /\.(h|hpp|hh|hxx)$/.test(cls.file)) {
      if (new RegExp(`#\\s*include\\s*"${cls.file.replace(/\./g, "\\.")}"`).test(code)) return [];
      const lines = code.split("\n");
      let at = 1;
      lines.forEach((l, i) => { if (/^\s*#\s*include/.test(l)) at = i + 2; });
      return [{ range: new monaco.Range(at, 1, at, 1), text: `#include "${cls.file}"\n` }];
    }
    return [];
  };

  const pyImportEdit = (model, name) => {  // `math` typed without importing it: add `import math` after the other imports
    const code = model.getValue();
    if (new RegExp(`^\\s*(?:import\\s+[\\w., ]*\\b${name}\\b|from\\s+${name}\\b)`, "m").test(code)) return [];
    let at = 1;
    code.split("\n").forEach((l, i) => { if (i < 40 && /^(from|import)\s/.test(l)) at = i + 2; });
    return [{ range: new monaco.Range(at, 1, at, 1), text: `import ${name}\n` }];
  };
  const importEdits = (model, name) => {
    const pkg = packages[name], code = model.getValue();
    if (!pkg || new RegExp(`import\\s+${pkg.replace(/\./g, "\\.")}\\.(\\*|${name})\\s*;`).test(code)) return [];
    const lines = code.split("\n"), at = lines.findIndex((l) => /^\s*package\s/.test(l)) + 2;
    return [{ range: new monaco.Range(at, 1, at, 1), text: `import ${pkg}.${name};\n` }];
  };
  // shortcut: a variable's library type comes from the declaration `Type name` or `name = new Type`; chained library calls beyond the common ones get generic suggestions
  const typeOf = (code, name) => {
    if (methods[name]) return name;
    const decl = new RegExp(`\\b([A-Z]\\w*)\\s*(?:<[^;(){}=]*>)?\\s+${name}\\b`).exec(code) || new RegExp(`\\b${name}\\s*=\\s*new\\s+([A-Z]\\w*)`).exec(code);
    return decl && decl[1];
  };
  const statement = new Set(["return", "else", "case", "throw", "new", "assert", "yield", "package", "import", "do"]);

  const provide = (lang) => (model, position) => {
    const word = model.getWordUntilPosition(position), at = model.getWordAtPosition(position) || word;
    const range = new monaco.Range(position.lineNumber, word.startColumn, position.lineNumber, word.endColumn);
    const before = model.getLineContent(position.lineNumber).slice(0, word.startColumn - 1);
    const K = monaco.languages.CompletionItemKind, snip = monaco.languages.CompletionItemInsertTextRule.InsertAsSnippet;
    if (lang === "java" && /^\s*import\s/.test(before)) return { suggestions: [] };
    if (lang === "java" && before.endsWith("System.out.")) return { suggestions: ["println", "print", "printf"].map((m) => ({ label: m, kind: K.Method, range, insertText: m + "($0)", insertTextRules: snip })) };
    const Sym = window.Symbols, project = projectOf(lang), file = nameOf(model), text = model.getValue();
    const offset = model.getOffsetAt({ lineNumber: position.lineNumber, column: word.startColumn });
    const ctx = { lang, project, file, text, offset, encl: Sym.enclosing(project, file, text, offset) };

    const r = Sym.receiver(lang, before);
    if (r && lang === "cpp" && r.accessor === "::" && r.segs && r.segs.length === 1 && r.segs[0].name === "std") return { suggestions: stdItems(range, K, snip) };
    if (r) {
      let t = null;
      try { t = r.literal || Sym.deref(Sym.resolve(ctx, r.segs), r.accessor); } catch (e) { t = null; }
      if (!t && lang === "java" && r.segs && r.segs.length === 1) { const base = typeOf(text, r.segs[0].name); if (base) t = { base, args: [], dims: 0, isClass: !!methods[r.segs[0].name] }; }
      const cls = t && Sym.lookup(ctx, t.base);
      if (cls) return { suggestions: memberItems(ctx, cls, !!t.isClass, range, K, snip) };
      const lib = t && libraryItems(lang, t, range, K, snip);  // t.isClass: Math. and math. list statics, a variable lists what its type has
      if (lib) return { suggestions: lib };
      // the type is not known: offer every member of the candidate's classes, and Java's usual suspects
      const seen = new Set(), all = [];
      for (const c of project.classes) for (const i of memberItems(ctx, c, false, range, K, snip)) { const key = (i.label.label || i.label); if (!seen.has(key)) { seen.add(key); all.push({ ...i, sortText: "1_" + key }); } }
      if (lang === "java") for (const n of new Set(["length", ...methods.String, ...methods.ArrayList, ...methods.HashMap])) if (!seen.has(n)) all.push({ label: n, kind: K.Method, range, insertText: n + "($0)", insertTextRules: snip, sortText: "2_" + n });
      return { suggestions: all };
    }
    if (lang === "cpp" && /::\s*$/.test(before)) return { suggestions: [] };
    if (lang === "python" && window.Stdlib) {  // `import ma|` and `from math import |`
      const L = window.Stdlib, mods = [...L.table("python").values()].filter((t) => /^[a-z_]+$/.test(t.name) && [...t.members.values()].some((m) => m.static)).map((t) => t.name);
      let m;
      if ((m = /^\s*from\s+([\w.]+)\s+import\s+(?:[\w, ]*,\s*)?$/.exec(before))) {
        const lib = L.find("python", m[1]);
        if (lib) return { suggestions: [...lib.members.values()].filter((x) => x.static).map((x) => ({ label: x.name, kind: x.field ? K.Constant : K.Function, range, insertText: x.name, detail: x.ret || "" })) };
      }
      if (/^\s*(?:import|from)\s+[\w., ]*$/.test(before) && !/^\s*from\s+[\w.]+\s+import\b/.test(before)) return { suggestions: mods.map((n) => ({ label: n, kind: K.Module, range, insertText: n })) };
    }

    // no dot: the names declared in this file, then the project's own classes, then the language's own words
    const to = model.getOffsetAt({ lineNumber: position.lineNumber, column: at.endColumn });
    const skip = new Set(lang === "java" ? keywords : lang === "python" ? PY_KEYWORDS : lang === "cpp" ? CPP_KEYWORDS : C_KEYWORDS);
    const out = [];
    window.Symbols.declared(lang, text, offset, to, skip).forEach((isFn, name) => out.push(isFn
      ? { label: name, kind: K.Method, range, insertText: name + "($0)", insertTextRules: snip, detail: "in this file", sortText: "0_" + name }
      : { label: name, kind: K.Variable, range, insertText: name, detail: "in this file", sortText: "0_" + name }));
    const named = new Set(out.map((i) => i.label));
    for (const c of project.classes) {
      if (named.has(c.name) || (lang === "java" && methods[c.name])) continue;
      named.add(c.name);
      out.push({ label: c.name, kind: c.kind === "enum" ? K.Enum : c.kind === "interface" ? K.Interface : K.Class, range, insertText: c.name, detail: c.file === file ? "in this file" : c.file, sortText: "0_" + c.name, additionalTextEdits: importEditFor(model, ctx, c) });
    }
    if (lang === "java") {
      out.push(...javaTypes().filter((c) => !named.has(c)).map((c) => ({ label: c, kind: K.Class, range, insertText: c, detail: packages[c] || "", additionalTextEdits: importEdits(model, c) })),
        ...Object.entries(snippets).map(([label, body]) => ({ label, kind: K.Snippet, range, insertText: body, insertTextRules: snip, detail: "snippet" })),
        ...keywords.map((k) => ({ label: k, kind: K.Keyword, range, insertText: k })));
    } else {
      const words = lang === "python" ? PY_KEYWORDS : lang === "cpp" ? CPP_KEYWORDS : C_KEYWORDS;
      out.push(...words.filter((w) => !named.has(w)).map((w) => ({ label: w, kind: K.Keyword, range, insertText: w })),
        ...(lang === "python" ? PY_BUILTINS.map((b) => ({ label: b, kind: K.Function, range, insertText: b + "($0)", insertTextRules: snip, detail: "built-in" })) : []),
        ...(lang === "cpp" ? CPP_NAMES.map((n) => ({ label: n, kind: K.Class, range, insertText: n, detail: "std" })) : []),
        ...(lang === "cpp" || lang === "c" ? cFunctionItems(lang, range, K, snip) : []),
        ...(lang === "cpp" ? window.Stdlib.CPP_NAMES.filter(([n]) => !named.has(n)).map(([n, ret]) => ({ label: n, kind: ret ? K.Variable : K.Class, range, insertText: n, detail: "std", sortText: "2_" + n })) : []),
        ...(lang === "python" && window.Stdlib ? [...window.Stdlib.table("python").values()].filter((t) => /^[a-z_]+$/.test(t.name) && [...t.members.values()].some((m) => m.static)).map((t) => ({ label: t.name, kind: K.Module, range, insertText: t.name, detail: "module", sortText: "2_" + t.name, additionalTextEdits: pyImportEdit(model, t.name) })) : []),
        ...Object.entries(snippets2[lang]).map(([label, body]) => ({ label, kind: K.Snippet, range, insertText: body, insertTextRules: snip, detail: "snippet" })));
    }
    return { suggestions: out };
  };

  // JavaScript: Monaco's own TypeScript service already knows classes and types. It only reads the files that are open unless told to read them all,
  // and only follows `require("./seat")` or `import "./seat.js"` between files when it is told how modules are found.
  const ts = monaco.typescript || monaco.languages.typescript;
  if (ts) {
    ts.javascriptDefaults.setEagerModelSync(true);
    ts.javascriptDefaults.setCompilerOptions({ allowJs: true, allowNonTsExtensions: true, checkJs: false, target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS, moduleResolution: ts.ModuleResolutionKind.NodeJs });
  }

  return [
    monaco.languages.registerCompletionItemProvider("java", { triggerCharacters: ["."], provideCompletionItems: provide("java") }),
    monaco.languages.registerCompletionItemProvider("python", { triggerCharacters: ["."], provideCompletionItems: provide("python") }),
    monaco.languages.registerCompletionItemProvider("cpp", { triggerCharacters: [".", ">", ":"], provideCompletionItems: provide("cpp") }),
    monaco.languages.registerCompletionItemProvider("c", { triggerCharacters: [".", ">"], provideCompletionItems: provide("c") }),
  ];
};
window.setupJavaComplete = window.setupComplete;
