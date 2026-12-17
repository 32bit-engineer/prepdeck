// "Format code": a small Java pretty-printer. It only re-lays out whitespace: indent, spaces around operators and after commas,
// one statement per line, braces on the same line, "} else {". Strings, comments and text blocks are kept exactly as written.
// Safety net: if the result differs from the input in anything but whitespace, the original text is returned unchanged.
(() => {
  const IND = 4, CONT = 2;  // 4 spaces per level; a statement continued on the next line (or inside parentheses) goes in 2 levels
  const KEYWORDS = new Set("abstract assert boolean break byte case catch char class continue default do double else enum extends final finally float for if implements import instanceof int interface long native new package private protected public return short static strictfp super switch synchronized this throw throws transient try void volatile while yield".split(" "));
  const MODS = new Set("public private protected static final abstract synchronized native transient volatile default".split(" "));
  const SPACE_PAREN = new Set(["if", "for", "while", "switch", "catch", "synchronized", "try", "return", "throw", "assert", "case", "yield"]);
  const PRIMITIVE = new Set(["int", "long", "double", "float", "char", "byte", "short", "boolean"]);
  const LITERALS = new Set(["this", "super", "true", "false", "null"]);
  const BIN = new Set(["=", "==", "!=", "<=", ">=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", ">>>=", "&&", "||", "&", "|", "^", "?", ":", "->", "<<", ">>", ">>>", "<", ">", "*", "/", "%", "+", "-"]);
  const OPS = ["<<=", "->", "::", "++", "--", "&&", "||", "==", "!=", "<=", "<<", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "..."];
  const OPCHAR = /[-+&|<>=!*/%^~?:]/;
  const word = (k) => k.type === "id" || k.type === "kw" || k.type === "num" || k.type === "string";

  function tokenize(src) {
    const out = [];
    let i = 0, nl = 0, ws = false;
    const push = (type, text) => { out.push({ type, text, nl, ws }); nl = 0; ws = false; i += text.length; };
    while (i < src.length) {
      const c = src[i];
      if (c === "\n") { nl++; ws = true; i++; continue; }
      if (/\s/.test(c)) { ws = true; i++; continue; }
      if (src.startsWith("//", i)) { const e = src.indexOf("\n", i); push("line", src.slice(i, e < 0 ? src.length : e).replace(/\s+$/, "")); continue; }
      if (src.startsWith("/*", i)) { const e = src.indexOf("*/", i + 2); push("block", src.slice(i, e < 0 ? src.length : e + 2)); continue; }
      if (src.startsWith('"""', i)) { const e = src.indexOf('"""', i + 3); push("string", src.slice(i, e < 0 ? src.length : e + 3)); continue; }
      if (c === '"' || c === "'") {
        let j = i + 1;
        while (j < src.length && src[j] !== c && src[j] !== "\n") j += src[j] === "\\" ? 2 : 1;
        push("string", src.slice(i, Math.min(j + 1, src.length)));
        continue;
      }
      if (/\d/.test(c) || (c === "." && /\d/.test(src[i + 1] || ""))) {
        const m = src.slice(i).match(/^(?:0[xX][\da-fA-F_]+|0[bB][01_]+|(?:\d[\d_]*(?:\.(?!\.)[\d_]*)?|\.\d[\d_]*)(?:[eE][+-]?\d+)?)[lLfFdD]?/);
        push("num", m[0]);
        continue;
      }
      const id = src.slice(i).match(/^[\p{L}_$][\p{L}\p{N}_$]*/u);
      if (id) { push(KEYWORDS.has(id[0]) ? "kw" : "id", id[0]); continue; }
      if (c === ">") { push("punct", ">"); continue; }  // always split: generics and shifts are told apart in markGenerics
      push("punct", OPS.find((o) => src.startsWith(o, i)) || c);
    }
    return out;
  }

  // Which < > pairs are generics (Map<String, List<Integer>>, <T> void f(), new ArrayList<>()) and which are comparisons or shifts.
  function markGenerics(t) {
    for (let i = 0; i < t.length; i++) {
      if (t[i].text !== "<") continue;
      const p = t[i - 1];
      const opens = !p || (p.type === "id" && /^[A-Z]/.test(p.text)) || (p.type === "kw" && MODS.has(p.text)) || p.text === "." || ["{", "}", ";"].includes(p.text);
      if (!opens) continue;
      let depth = 0, j = i;
      for (; j < t.length; j++) {
        const x = t[j].text;
        if (x === "<") depth++;
        else if (x === ">") { if (--depth === 0) break; }
        else if (!(t[j].type === "id" || t[j].type === "kw" || [",", "?", ".", "[", "]", "&"].includes(x))) { j = t.length; break; }
      }
      if (j >= t.length) continue;
      const after = t[j + 1];
      if (after && !(word(after) || ["(", ")", ">", "[", ".", "::", ",", ";", "{", "..."].includes(after.text))) continue;
      let d = 0;
      for (let k = i; k <= j; k++) {
        if (t[k].text === "<") { t[k].generic = true; d++; }
        else if (t[k].text === ">") { t[k].generic = true; if (--d === 0) break; }
      }
    }
    const out = [];  // the other > glue together: >=, >>, >>=, >>>, >>>=
    for (let i = 0; i < t.length; i++) {
      if (t[i].text === ">" && !t[i].generic) {
        let text = ">", k = i + 1;
        while (k < t.length && !t[k].ws && !t[k].generic && (t[k].text === ">" || t[k].text === "=") && !text.endsWith("=") && text.length < 4) text += t[k++].text;
        out.push({ ...t[i], text });
        i = k - 1;
      } else out.push(t[i]);
    }
    return out;
  }

  function format(src) {
    const t = markGenerics(tokenize(src.replace(/\r\n?/g, "\n")));
    const lines = [];
    const stack = [];            // open brackets: { c, indent (of the line it opened on), init, sw, inCase, afterKw, empty }
    const ternary = [0], forParen = [false];
    let cur = "", lineIndent = 0, stmtIndent = 0, pending = false, prev = null, genericDepth = 0, caseLabel = false, lastParen = null;
    const top = () => stack[stack.length - 1];
    const flush = () => { if (cur !== "") lines.push(" ".repeat(lineIndent * IND) + cur); cur = ""; };
    const operandBefore = (a) => !!a && ((word(a) && (a.type !== "kw" || LITERALS.has(a.text))) || (a.text === ")" && !a.cast) || a.text === "]" || (a.generic && a.text === ">") || !!a.postfix);
    const isBin = (k) => k.bin === true;

    const isCast = (entry, closeAt) => {
      const inner = t.slice(entry.start + 1, closeAt), p = t[entry.start - 1], n = t[closeAt + 1];
      if (!inner.length || !n) return false;
      if (!inner.every((k) => k.type === "id" || (k.type === "kw" && PRIMITIVE.has(k.text)) || [".", "<", ">", ",", "?", "[", "]"].includes(k.text))) return false;
      if (!(PRIMITIVE.has(inner[0].text) || /^[A-Z]/.test(inner[0].text))) return false;
      if (p && (p.type === "id" || [")", "]"].includes(p.text) || (p.generic && p.text === ">") || (p.type === "kw" && SPACE_PAREN.has(p.text) && p.text !== "return" && p.text !== "case" && p.text !== "yield" && p.text !== "throw"))) return false;
      if (p && p.type === "kw" && !LITERALS.has(p.text) && !["return", "case", "yield", "throw", "else", "do"].includes(p.text)) return false;
      return word(n) || n.text === "(" || n.text === "!" || n.text === "~" || ((n.text === "-" || n.text === "+") && inner.length === 1 && PRIMITIVE.has(inner[0].text));
    };

    const spaceBetween = (a, b) => {
      const x = a.text, y = b.text;
      if (a.type === "line" || a.type === "block" || b.type === "line" || b.type === "block") return true;
      let r;
      if (y === "," || y === ";" || y === ")" || y === "]" || y === "." || y === "::" || y === "..." || b.postfix || (b.generic && (y === ">" || (y === "<" && a.type !== "kw"))) || b.label) r = false;
      else if (x === "." || x === "::" || x === "(" || x === "[" || x === "@" || x === "!" || x === "~" || a.unary || a.prefix || (a.generic && x === "<")) r = false;
      else if (a.generic && x === ">") r = word(b) || y === "&" || isBin(b);
      else if (x === "{") r = !(a.init || y === "}");
      else if (y === "}") r = !b.initClose;
      else if (y === "{") r = true;
      else if (y === "(") {
        if (a.type === "kw" && !LITERALS.has(x)) r = SPACE_PAREN.has(x);
        else if (x === ")") r = !!a.cast;
        else if (a.type === "id" || x === "]" || a.generic || LITERALS.has(x)) r = false;
        else r = true;  // after an operator, comma, ...
      } else if (y === "[") r = false;
      else if (isBin(a) || isBin(b) || x === "," || x === ";" || x === ":" || x === "}" || x === ")") r = true;
      else r = true;
      // never glue two operator characters into a different operator (a - -b, i + ++j)
      if (!r && OPCHAR.test(x.slice(-1)) && OPCHAR.test(y[0]) && !a.generic && !(a.generic && b.generic) && !(["!", "~"].includes(x) && ["!", "~"].includes(y))) r = true;
      return r;
    };

    const contentIndent = (tok, next) => {
      const s = top();
      if (!s) return 0;
      if (s.c !== "{" || s.init) return s.indent + CONT;
      const label = tok.text === "case" || (tok.text === "default" && next && (next.text === ":" || next.text === "->"));
      return s.indent + 1 + (s.sw && s.inCase && !label ? 1 : 0);
    };

    for (let i = 0; i < t.length; i++) {
      const tok = t[i], next = t[i + 1], x = tok.text;
      const isCloser = tok.type === "punct" && (x === "}" || x === ")" || x === "]");
      const entry = isCloser ? stack.pop() || null : null;

      // ---- what kind of token is this
      if (tok.type === "punct") {
        if (x === "-" || x === "+") tok.unary = !operandBefore(prev) || !!(prev && prev.cast);
        if (x === "++" || x === "--") { if (operandBefore(prev)) tok.postfix = true; else tok.prefix = true; }
        if (x === "<" && tok.generic) genericDepth++;
        if (x === ">" && tok.generic) genericDepth--;
        if (BIN.has(x) && !tok.unary && !tok.generic) tok.bin = true;
        if (x === "*" && prev && prev.text === ".") tok.bin = false;  // import a.b.*;
        if (x === "?") { if (genericDepth > 0) tok.bin = false; else ternary[ternary.length - 1]++; }
        if (x === ":") {
          if (ternary[ternary.length - 1] > 0) ternary[ternary.length - 1]--;
          else if (forParen[forParen.length - 1]) tok.bin = true;
          else { tok.bin = false; tok.label = true; }
        }
        if (x === ")" && entry) {
          tok.cast = entry.c === "(" && isCast(entry, i);
          tok.ctl = ["if", "for", "while"].includes(entry.afterKw);
          lastParen = entry;
        }
        if (x === "}" && entry && entry.init) tok.initClose = true;
      }

      // ---- comments
      if (tok.type === "line" || tok.type === "block") {
        const own = !prev || tok.nl > 0 || prev.type === "line";
        if (own) {
          flush();
          if (tok.nl > 1 && lines.length && lines[lines.length - 1] !== "") lines.push("");
          lineIndent = pending || !prev ? contentIndent(tok, next) : stack.length && top().c === "{" && !top().init ? top().indent + 1 : (top() ? top().indent + CONT : stmtIndent + CONT);
          if (!stack.length && !pending && prev) lineIndent = stmtIndent + CONT;
        } else cur += tok.type === "line" ? "  " : " ";
        if (tok.type === "block" && tok.text.includes("\n")) {
          cur += tok.text.split("\n").map((l, k) => (k === 0 ? l : /^\s*\*/.test(l) ? " ".repeat(lineIndent * IND) + " " + l.trim() : l.replace(/\s+$/, ""))).join("\n");
        } else cur += tok.text;
        pending = tok.type === "line" || (own && tok.type === "block") || (tok.type === "block" && !!next && next.nl > 0);
        prev = tok;
        continue;
      }

      // ---- does this token start a new line?
      const joins = prev && ((x === "{" && !(prev.text === "=" || prev.text === "]" || prev.text === "," || prev.text === "{")) || (prev.text === "}" && !prev.initClose && ["else", "catch", "finally"].includes(x)) || (prev.text === "}" && x === "while" && prev.doWhile) || [";", ","].includes(x) || (prev.type === "line" ? false : false));
      const forced = pending;
      const kept = tok.nl > 0 && !joins && !forced;
      if (forced || kept) {
        flush();
        if (tok.nl > 1 && lines.length && lines[lines.length - 1] !== "") lines.push("");
        if (isCloser && entry) lineIndent = entry.indent;
        else if (forced) { lineIndent = contentIndent(tok, next); stmtIndent = lineIndent; }
        else if (prev && ((prev.text === ")" && prev.ctl) || (prev.text === "else" && x !== "{" && x !== "if"))) { lineIndent = stmtIndent + 1; stmtIndent = lineIndent; }  // if (x)\n    stmt;
        else lineIndent = top() && !(top().c === "{" && !top().init) ? top().indent + CONT : stmtIndent + CONT;
        if (isCloser && !entry) lineIndent = 0;
      } else if (cur !== "") {
        if (spaceBetween(prev, tok)) cur += " ";
      } else lineIndent = 0;
      pending = false;
      cur += x;

      // ---- what this token changes
      if (x === "{" || x === "(" || x === "[") {
        const init = x === "{" && !!prev && (prev.text === "=" || prev.text === "]" || prev.text === "," || (prev.text === "{" && !!top()?.init));
        const e = { c: x, indent: lineIndent, init, sw: x === "{" && !init && !!prev && prev.text === ")" && !!lastParen && lastParen.afterKw === "switch", inCase: false, afterKw: prev && prev.type === "kw" ? prev.text : "", start: i };
        if (x === "{" && prev && prev.text === "do") e.doWhile = true;
        tok.init = init;
        stack.push(e);
        if (x === "(") { ternary.push(0); forParen.push(!!prev && prev.text === "for"); }
        if (x === "{" && !init) {
          if (next && next.text === "}" && next.type === "punct") e.empty = true;
          else pending = true;
        }
      } else if (x === ")") {
        ternary.pop(); forParen.pop();
      } else if (x === ";") {
        const s = top();
        if (!s || (s.c === "{" && !s.init)) pending = true;
        caseLabel = false;
      } else if (x === "}") {
        if (entry && entry.doWhile) tok.doWhile = true;
        if (entry && !entry.init && !entry.empty) {
          const stays = next && (["else", "catch", "finally", ")", ",", ";", "."].includes(next.text) || (next.text === "while" && entry.doWhile));
          if (!stays) pending = true;
        } else if (entry && entry.empty) {
          const stays = next && ["else", "catch", "finally", ")", ",", ";", "."].includes(next.text);
          if (!stays && !(entry.init)) pending = true;
        }
      } else if (x === ":" && tok.label && !caseLabel) {
        pending = true;  // a statement label: the statement goes on its own line
      } else if (x === ":" && tok.label && caseLabel) {
        caseLabel = false;
        const sw = top();
        if (sw && sw.sw) sw.inCase = true;
        if (!(next && next.text === "{")) pending = true;
      } else if (x === "case" || (x === "default" && next && next.text === ":")) {
        caseLabel = true;
      } else if (x === "->") caseLabel = false;
      prev = tok;
    }
    flush();
    const clean = [];  // no blank line at the top or right before }
    for (let i = 0; i < lines.length; i++) {
      if (lines[i] === "" && (!clean.length || /^\s*\}/.test(lines[i + 1] || ""))) continue;
      clean.push(lines[i]);
    }
    while (clean.length && clean[clean.length - 1] === "") clean.pop();
    return clean.join("\n") + "\n";
  }

  const squash = (s) => s.replace(/\s+/g, "");
  function formatJava(text) {
    try {
      const out = format(text);
      return squash(out) === squash(text) ? out : text;  // only whitespace may change
    } catch (e) {
      console.warn("Format code failed:", e);
      return text;
    }
  }
  if (typeof window !== "undefined") window.formatJava = formatJava;
  if (typeof module !== "undefined") module.exports = { formatJava, format };
})();
