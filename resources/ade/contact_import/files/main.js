// Press Run to check your work. These checks are a start, not the whole story: add your own.
import { importContacts } from "./importer.js";
import { ContactStore } from "./store.js";

const results = [];
const check = (name, fn) => {
  try {
    fn();
    results.push(true);
    console.log(`PASS  ${name}`);
  } catch (e) {
    results.push(false);
    console.log(`FAIL  ${name}: ${e.message}`);
  }
};
const equal = (got, want) => {
  if (got !== want) throw new Error(`got ${got}, expected ${want}`);
};

check("a contact can be saved and found", () => {
  const store = new ContactStore();
  store.save({ name: "Ann", email: "ann@x.example" });
  equal(store.find("ANN@x.example").name, "Ann");
});
check("contacts are imported", () => {
  const store = new ContactStore();
  equal(importContacts(store, "name,email,company\nAnn,ann@x.example,Acme\nBo,bo@x.example,\n").added, 2);
  equal(store.size, 2);
});
check("a bad row does not stop the others", () => {
  const store = new ContactStore();
  importContacts(store, "name,email\nAnn,not-an-email\nBo,bo@x.example\n");
  equal(store.size, 1);
});
console.log(`${results.filter(Boolean).length}/${results.length} tests passed`);
