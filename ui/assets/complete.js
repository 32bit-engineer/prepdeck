// Java autocomplete for the Monaco editor: classes (with auto-import), methods after a dot, and snippets.
// shortcut: the variable's type comes from a regex over its declaration, so chained calls get generic suggestions; a Java language server if that's not enough.
window.setupJavaComplete = (monaco) => {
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

  const snippets = {
    sout: "System.out.println(${1});", psvm: "public static void main(String[] args) {\n\t${0}\n}",
    fori: "for (int ${1:i} = 0; ${1:i} < ${2:n}; ${1:i}++) {\n\t${0}\n}", foreach: "for (${1:var} ${2:x} : ${3:items}) {\n\t${0}\n}",
    "while": "while (${1:condition}) {\n\t${0}\n}", "if": "if (${1:condition}) {\n\t${0}\n}", ifelse: "if (${1:condition}) {\n\t${2}\n} else {\n\t${0}\n}",
    "try": "try {\n\t${1}\n} catch (${2:Exception} e) {\n\t${0}\n}", "switch": "switch (${1:value}) {\n\tcase ${2} -> ${3};\n\tdefault -> ${0};\n}",
    method: "public ${1:void} ${2:name}(${3}) {\n\t${0}\n}", "class": "class ${1:Name} {\n\t${0}\n}",
    "interface": "interface ${1:Name} {\n\t${0}\n}", "enum": "enum ${1:Name} {\n\t${0}\n}", record: "record ${1:Name}(${2}) {}",
  };
  const keywords = "abstract boolean break byte case catch char continue default do double else extends final finally float for implements import instanceof int long new null private protected public return short static super this throw throws true false var void".split(" ");

  const importEdits = (model, name) => {
    const pkg = packages[name], code = model.getValue();
    if (!pkg || new RegExp(`import\\s+${pkg.replace(/\./g, "\\.")}\\.(\\*|${name})\\s*;`).test(code)) return [];
    const lines = code.split("\n"), at = lines.findIndex((l) => /^\s*package\s/.test(l)) + 2;
    return [{ range: new monaco.Range(at, 1, at, 1), text: `import ${pkg}.${name};\n` }];
  };
  const typeOf = (code, name) => {
    if (methods[name]) return name;
    const decl = new RegExp(`\\b([A-Z]\\w*)\\s*(?:<[^;(){}=]*>)?\\s+${name}\\b`).exec(code)
      || new RegExp(`\\b${name}\\s*=\\s*new\\s+([A-Z]\\w*)`).exec(code);
    return decl && decl[1];
  };

  return monaco.languages.registerCompletionItemProvider("java", {
    triggerCharacters: ["."],
    provideCompletionItems(model, position) {
      const word = model.getWordUntilPosition(position);
      const range = new monaco.Range(position.lineNumber, word.startColumn, position.lineNumber, word.endColumn);
      const before = model.getLineContent(position.lineNumber).slice(0, word.startColumn - 1);
      const K = monaco.languages.CompletionItemKind, snip = monaco.languages.CompletionItemInsertTextRule.InsertAsSnippet;
      const dot = /(\w+)(\[[^\]]*\])?\.$/.exec(before);
      if (before.endsWith(".")) {
        if (/^\s*import\s/.test(before)) return { suggestions: [] };
        if (before.endsWith("System.out.")) return { suggestions: ["println", "print", "printf"].map((m) => ({ label: m, kind: K.Method, range, insertText: m + "($0)", insertTextRules: snip })) };
        const type = dot && !dot[2] && typeOf(model.getValue(), dot[1]);
        const names = methods[type] || [...new Set(["length", ...methods.String, ...methods.ArrayList, ...methods.HashMap])];
        const fields = /^(val|left|right|next|out|[A-Z_]+)$/;
        return { suggestions: names.map((m) => fields.test(m)
          ? { label: m, kind: K.Field, range, insertText: m, detail: type }
          : { label: m, kind: K.Method, range, insertText: m + "($0)", insertTextRules: snip, detail: type || "" }) };
      }
      return { suggestions: [
        ...Object.keys(methods).map((c) => ({ label: c, kind: K.Class, range, insertText: c, detail: packages[c] || "", additionalTextEdits: importEdits(model, c) })),
        ...Object.entries(snippets).map(([label, body]) => ({ label, kind: K.Snippet, range, insertText: body, insertTextRules: snip, detail: "snippet" })),
        ...keywords.map((k) => ({ label: k, kind: K.Keyword, range, insertText: k })),
      ] };
    },
  });
};
