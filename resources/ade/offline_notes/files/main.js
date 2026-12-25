// Press Run to check your work. These checks are a start, not the whole story: add your own.
import { Disk } from "./disk.js";
import { Notebook } from "./notebook.js";
import { Server } from "./server.js";

const results = [];
const check = async (name, fn) => {
  try {
    await fn();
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
await check("a note is saved", async () => {
  const server = new Server(), book = new Notebook(server, new Disk());
  await book.write("n1", "Pump is broken");
  equal(server.notes.get("n1").text, "Pump is broken");
});
await check("without a connection the text stays", async () => {
  const server = new Server(), book = new Notebook(server, new Disk());
  server.online = false;
  await book.write("n1", "Pump is broken");
  equal(book.read("n1"), "Pump is broken");
  equal(book.waiting, 1);
});
await check("it is sent later", async () => {
  const server = new Server(), book = new Notebook(server, new Disk());
  server.online = false;
  await book.write("n1", "Pump is broken");
  server.online = true;
  await book.sync();
  equal(server.notes.get("n1")?.text, "Pump is broken");
});
console.log(`${results.filter(Boolean).length}/${results.length} tests passed`);
