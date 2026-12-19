// Run with: node tests/js/symbols.test.js   (tests/test_symbols_js.py does it for pytest)
const assert = require("node:assert/strict");
const S = require("../../ui/assets/symbols.js");

// a project: [{name, lang, text}]; `at` marks the cursor with |
function ask(files, current, accessorLang) {
  const f = files.find((x) => x.name === current), cursor = f.text.indexOf("|");
  assert.ok(cursor >= 0, "no cursor");
  const text = f.text.replace("|", ""), lang = f.lang;
  const all = files.map((x) => (x === f ? { ...x, text } : { ...x, text: x.text.replace("|", "") }));
  const project = S.build(all);
  const line = text.slice(text.lastIndexOf("\n", cursor - 1) + 1, cursor);
  const r = S.receiver(lang, line);
  if (!r) return { names: [] };
  const ctx = { lang, project, file: current, text, offset: cursor, encl: S.enclosing(project, current, text, cursor) };
  const t = r.literal || S.deref(S.resolve(ctx, r.segs), r.accessor);
  if (!t) return { names: null };
  const cls = S.lookup(ctx, t.base);
  const m = cls && S.members(project, cls);
  return { type: t.base, isClass: t.isClass, names: m ? [...new Set([...m.fields.keys(), ...m.methods.keys()])].sort() : null, cls, m };
}

const seatJava = `public class Seat {
    public String seatNo;
    public boolean occupied;
    private int secret;
    public Seat(String seatNo) { this.seatNo = seatNo; }
    public void occupy() { this.occupied = true; }
    public boolean isFree() { return !this.occupied; }
}`;
const java = (hall) => [{ name: "Seat.java", lang: "java", text: seatJava }, { name: "Hall.java", lang: "java", text: hall }];

// --- Java: the example from the request
const hall = `public class Hall {
    public String movieId;
    public List<Seat> seats;
    public int availableSeats() {
        int count = 0;
        for (Seat seat : seats) {
            if (!seat.|
        }
    }
}`;
let r = ask(java(hall), "Hall.java");
assert.equal(r.type, "Seat");
assert.deepEqual(r.names, ["isFree", "occupied", "occupy", "seatNo", "secret"]);
assert.ok(r.m.fields.get("secret").priv, "private is flagged so the editor can hide it from other classes");

r = ask(java(hall.replace("seat.|", "seats.get(0).|")), "Hall.java");
assert.equal(r.type, "Seat", "an element of List<Seat>");
r = ask(java(hall.replace("seat.|", "new Seat(\"A1\").|")), "Hall.java");
assert.equal(r.type, "Seat");
r = ask(java(hall.replace("for (Seat seat : seats) {", "var first = seats.get(0);\n        {").replace("seat.|", "first.|")), "Hall.java");
assert.equal(r.type, "Seat", "var takes the type of its right-hand side");
r = ask(java(hall.replace("seat.|", "this.seats.get(1).|")), "Hall.java");
assert.equal(r.type, "Seat", "this.field.get()");
r = ask(java(hall.replace("seat.|", "Seat.|")), "Hall.java");
assert.ok(r.isClass, "a class name on its own is a static access");

// inheritance, interfaces, enums, records, a method's return type
const shapes = [{ name: "A.java", lang: "java", text: `abstract class Shape { protected String name; abstract double area(); }
class Circle extends Shape { double r; double area() { return r; } Circle grow() { return this; } }
enum Color { RED, GREEN(1); Color() {} Color(int x) {} }
record Point(int x, int y) { int sum() { return x + y; } }
class Main { void f(Circle c, Point p) { c.grow().| } }` }];
r = ask(shapes, "A.java");
assert.deepEqual(r.names, ["area", "grow", "name", "r"], "own and inherited members");
r = ask([{ ...shapes[0], text: shapes[0].text.replace("c.grow().|", "p.|") }], "A.java");
assert.deepEqual(r.names, ["sum", "x", "y"], "a record's components");
r = ask([{ ...shapes[0], text: shapes[0].text.replace("c.grow().|", "Color.|") }], "A.java");
assert.deepEqual(r.names, ["GREEN", "RED"], "enum constants");

// code that is still being typed: unclosed braces must not hide the class
r = ask(java("public class Hall {\n  List<Seat> seats;\n  void f() {\n    for (Seat s : seats) { s.|"), "Hall.java");
assert.equal(r.type, "Seat");
// comments and strings do not declare anything
r = ask(java(`public class Hall { void f() { // Seat ghost = null;\n String t = "Seat ghost2"; ghost.| } }`), "Hall.java");
assert.equal(r.names, null);

// --- Python
const py = (main) => [
  { name: "seat.py", lang: "python", text: `class Seat:\n    kind = "std"\n    def __init__(self, seat_no: str):\n        self.seat_no = seat_no\n        self.occupied = False\n\n    def occupy(self) -> None:\n        self.occupied = True\n\n    @property\n    def label(self) -> str:\n        return self.seat_no\n\n    @staticmethod\n    def make(n):\n        return Seat(n)\n` },
  { name: "hall.py", lang: "python", text: `from typing import List\nfrom seat import Seat\n\nclass Hall:\n    def __init__(self):\n        self.seats: List[Seat] = []\n        self.vip = [Seat("v")]\n        self.title = "x"\n\n    def free(self):\n        count = 0\n${main}\n` },
];
r = ask(py("        for seat in self.seats:\n            seat.|"), "hall.py");
assert.equal(r.type, "Seat");
assert.deepEqual(r.names, ["__init__", "kind", "label", "make", "occupied", "occupy", "seat_no"].sort());
r = ask(py("        s = Seat('a')\n        s.|"), "hall.py");
assert.equal(r.type, "Seat");
r = ask(py("        self.vip[0].|"), "hall.py");
assert.equal(r.type, "Seat", "an element of a list built from Seat(...)");
r = ask(py("        self.seats[0].|"), "hall.py");
assert.equal(r.type, "Seat", "an element of List[Seat]");
r = ask(py("        def f(x: Seat):\n            x.|"), "hall.py");
assert.equal(r.type, "Seat", "an annotated parameter");
r = ask(py("        self.title.|"), "hall.py");
assert.equal(r.type, "str", "a string attribute is a str");
r = ask(py("        Seat.make(3).|"), "hall.py");
assert.equal(r.names, null, "an unannotated return type is not guessed");
r = ask(py("        Seat.|"), "hall.py");
assert.ok(r.isClass);

// --- C++: fields and methods in a header, a pointer, a vector of objects, shared_ptr, ->, ::
const cpp = (main) => [
  { name: "Seat.h", lang: "cpp", text: `#pragma once\n#include <string>\nclass Seat {\npublic:\n    std::string seatNo;\n    bool occupied = false;\n    Seat(std::string n) : seatNo(n) {}\n    void occupy() { occupied = true; }\n    bool isFree() const;\n    static int count;\nprivate:\n    int secret;\n};\nstruct Row { std::vector<Seat> seats; Seat* first; };\n` },
  { name: "Hall.cpp", lang: "cpp", text: `#include "Seat.h"\nclass Hall {\npublic:\n    std::vector<Seat> seats;\n    std::shared_ptr<Seat> best;\n    int available() {\n        int n = 0;\n${main}\n        return n;\n    }\n};\n` },
];
r = ask(cpp("        for (auto& s : seats) { s.|"), "Hall.cpp");
assert.equal(r.type, "Seat");
assert.deepEqual(r.names, ["count", "isFree", "occupied", "occupy", "seatNo", "secret"]);
r = ask(cpp("        Seat* p = &seats[0];\n        p->|"), "Hall.cpp");
assert.equal(r.type, "Seat", "-> on a pointer");
r = ask(cpp("        best->|"), "Hall.cpp");
assert.equal(r.type, "Seat", "-> on a shared_ptr<Seat>");
r = ask(cpp("        seats[0].|"), "Hall.cpp");
assert.equal(r.type, "Seat", "an element of vector<Seat>");
r = ask(cpp("        for (const Seat& s : seats) { s.|"), "Hall.cpp");
assert.equal(r.type, "Seat");
r = ask(cpp("        Seat::|"), "Hall.cpp");
assert.ok(r.isClass);
r = ask(cpp("        Row row; row.first->|"), "Hall.cpp");
assert.equal(r.type, "Seat", "a field that is a pointer");
// out-of-class definition: private members are visible inside Seat::method
const out = ask([...cpp("        n++;"), { name: "Seat.cpp", lang: "cpp", text: `#include "Seat.h"\nbool Seat::isFree() const {\n    return this->|;\n}\n` }], "Seat.cpp");
assert.equal(out.type, "Seat", "this inside Seat::isFree is a Seat");

// --- C: structs and typedefs
const c = [
  { name: "seat.h", lang: "c", text: `typedef struct Seat { char* no; int occupied; } Seat;\ntypedef struct { Seat* seats; int n; } Hall;\n` },
  { name: "main.c", lang: "c", text: `#include "seat.h"\nint count(Hall* h) {\n    Seat s;\n    s.|\n}\n` },
];
r = ask(c, "main.c");
assert.deepEqual(r.names, ["no", "occupied"]);
r = ask([c[0], { ...c[1], text: c[1].text.replace("Seat s;\n    s.|", "h->seats[0].|") }], "main.c");
assert.equal(r.type, "Seat", "h->seats[0]. through a typedef'd anonymous struct");

// --- names declared in a file
assert.deepEqual([...S.declared("python", "import os\nfrom a import b, c as d\ndef f(x, y: int):\n    z = 1\n    for i, j in w: pass\n", 0, 0).keys()].sort(), ["b", "d", "f", "i", "j", "os", "x", "y", "z"]);
assert.ok(S.declared("cpp", "int main() { int total = 0, other = 2; Seat* s = nullptr; }", 0, 0).has("total"));
assert.ok(S.declared("cpp", "int main() { int total = 0, other = 2; Seat* s = nullptr; }", 0, 0).has("other"));
assert.ok(S.declared("cpp", "int main() { int total = 0, other = 2; Seat* s = nullptr; }", 0, 0).has("s"));
console.log("symbols: all passed");
