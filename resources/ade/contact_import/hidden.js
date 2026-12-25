import { importContacts } from "./importer.js";
import { ContactStore } from "./store.js";
import { ImportError } from "./errors.js";

const check = (name, fn) => {
  try {
    fn();
    console.log(`\n@@ PASS ${name}`);
  } catch {
    console.log(`\n@@ FAIL ${name}`);
  }
};
const assert = (ok) => { if (!ok) throw new Error("no"); };
const run = (text, store = new ContactStore()) => ({ store, result: importContacts(store, text) });
const FILE = "name,email,company\nAnn,ann@x.example,Acme\nBo,bo@x.example,\n";

check("adds_valid", () => { const { store, result } = run(FILE); assert(result.added === 2 && store.size === 2 && store.find("ann@x.example").company === "Acme" && !result.errors.length); });
check("bad_rows", () => {
  const { store, result } = run("name,email\nAnn,ann@x.example\nBo,nope\n,cy@x.example\nDi,di@x.example\n");
  assert(store.size === 2 && result.added === 2);
  assert(JSON.stringify(result.errors.map((e) => e.line)) === "[3,4]" && result.errors.every((e) => e.reason));
});
check("twice", () => { const { store, result } = run(FILE); assert(result.added === 2); assert(importContacts(store, FILE).added === 0 && store.size === 2); });
check("email_case", () => {
  const { store } = run("name,email\nAnn,Ann@X.example\n");
  assert(store.size === 1);
  assert(importContacts(store, "name,email\nAnn,ann@x.example\n").added === 0);
});
check("dup_in_file", () => { const { store, result } = run("name,email\nAnn,ann@x.example\nAnn,ann@x.example\n"); assert(store.size === 1 && result.added === 1); });
check("column_order", () => { const { store } = run("Email,Company,Name\nann@x.example,Acme,Ann\n"); const ann = store.find("ann@x.example"); assert(ann.name === "Ann" && ann.company === "Acme"); });
check("quoted", () => { const { store } = run('name,email,company\n"Lee, Ann",ann@x.example,"Acme, Inc."\n'); const ann = store.find("ann@x.example"); assert(ann.name === "Lee, Ann" && ann.company === "Acme, Inc."); });
check("keeps_existing", () => {
  const store = new ContactStore();
  store.save({ name: "Ann Lee", email: "ann@x.example", company: "Acme" });
  importContacts(store, "name,email\nAnn,ann@x.example\nBo,bo@x.example\n");
  assert(store.size === 2 && store.find("ann@x.example").company === "Acme");
});
check("no_email_column", () => {
  const store = new ContactStore();
  let refused = false;
  try { importContacts(store, "product,price\nChair,40\n"); } catch (e) { refused = e instanceof ImportError; }
  assert(refused && store.size === 0);
});
